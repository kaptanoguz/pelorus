# ruff: noqa: F811  (fixtures imported from test_ship_app are used as arguments)
import json
from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from pelorus_core.license_validator import (
    LicenseError,
    LicenseGuard,
    LicensePayload,
    LicenseState,
    ReadOnlyReason,
    hardware_components,
    hardware_id,
    load_public_key,
    sign_license,
    verify_license,
)
from pelorus_core.main import ShipSettings, create_ship_app

from .test_ship_app import TOKEN, approve, draft, services, sign  # noqa: F401, I001

IMO = "9876543"
HW = "a" * 64
T0 = datetime(2026, 10, 7, 12, 0, tzinfo=UTC)


@pytest.fixture(scope="module")
def key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def pem(k) -> bytes:
    return k.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)


def payload(**kw) -> LicensePayload:
    base = dict(
        imo=IMO,
        hardware_id=HW,
        not_before=T0 - timedelta(days=1),
        expires_at=T0 + timedelta(days=100),
        issued_to="Test Ltd",
    )
    return LicensePayload(**{**base, **kw})


class Clock:
    def __init__(self, t=T0):
        self.t = t

    def __call__(self):
        return self.t


def make_guard(tmp_path, key, p: LicensePayload | None = None, clock=None, **kw):
    path = tmp_path / "license.key"
    if p is not None:
        path.write_bytes(sign_license(key, p))
    kw.setdefault("hardware_id_provider", lambda: HW)
    return LicenseGuard(
        IMO, path, pem(key), state_path=tmp_path / "license.state", clock=clock or Clock(), cache_seconds=0, **kw
    )


# --- file format ---------------------------------------------------------------------------------


def test_signed_licence_verifies_and_any_change_breaks_it(key):
    blob = sign_license(key, payload())
    assert verify_license(key.public_key(), blob) == payload()
    doc = json.loads(blob)
    doc["payload"]["expires_at"] = "2099-01-01T00:00:00Z"
    with pytest.raises(LicenseError) as e:
        verify_license(key.public_key(), json.dumps(doc).encode())
    assert e.value.reason is ReadOnlyReason.BAD_SIGNATURE


def test_licence_from_another_key_is_refused(key):
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    with pytest.raises(LicenseError) as e:
        verify_license(other.public_key(), sign_license(key, payload()))
    assert e.value.reason is ReadOnlyReason.BAD_SIGNATURE


@pytest.mark.parametrize("blob", [b"", b"nonsense", b'{"v":1}', b'{"v":2,"payload":{},"signature":"AA=="}', b"[1]"])
def test_malformed_files(key, blob):
    with pytest.raises(LicenseError) as e:
        verify_license(key.public_key(), blob)
    assert e.value.reason is ReadOnlyReason.MALFORMED


def test_keys_under_2048_bits_are_refused():
    small = rsa.generate_private_key(public_exponent=65537, key_size=1024)
    with pytest.raises(ValueError):
        load_public_key(pem(small))
    with pytest.raises(ValueError):
        sign_license(small, payload())


# --- states ---------------------------------------------------------------------------------------


def test_states_follow_the_clock(tmp_path, key):
    clock = Clock()
    g = make_guard(tmp_path, key, payload(grace_days=14), clock)
    expires = T0 + timedelta(days=100)
    s = g.status()
    assert (s.state, s.writable, s.days_left) == (LicenseState.ACTIVE, True, 100)
    clock.t = expires - timedelta(days=30)
    assert g.status().state is LicenseState.EXPIRING
    clock.t = expires + timedelta(days=1)
    s = g.status()
    assert (s.state, s.writable) == (LicenseState.GRACE, True) and s.days_left < 0
    clock.t = expires + timedelta(days=14, seconds=1)
    s = g.status()
    assert (s.state, s.writable, s.reason) == (LicenseState.READ_ONLY, False, ReadOnlyReason.EXPIRED)


def test_grace_comes_from_the_signed_licence(tmp_path, key):
    clock = Clock(T0 + timedelta(days=101))
    assert make_guard(tmp_path, key, payload(grace_days=0), clock).status().reason is ReadOnlyReason.EXPIRED


@pytest.mark.parametrize(
    ("p", "kw", "reason"),
    [
        (None, {}, ReadOnlyReason.MISSING),
        (payload(imo="1111111"), {}, ReadOnlyReason.WRONG_VESSEL),
        (payload(hardware_id="b" * 64), {}, ReadOnlyReason.WRONG_HARDWARE),
        (payload(), {"hardware_id_provider": lambda: None}, ReadOnlyReason.HARDWARE_UNAVAILABLE),
        (payload(not_before=T0 + timedelta(days=1)), {}, ReadOnlyReason.NOT_YET_VALID),
    ],
)
def test_read_only_reasons(tmp_path, key, p, kw, reason):
    s = make_guard(tmp_path, key, p, **kw).status()
    assert (s.state, s.writable, s.reason) == (LicenseState.READ_ONLY, False, reason)


def test_garbage_file_and_missing_public_key(tmp_path, key):
    g = make_guard(tmp_path, key)
    (tmp_path / "license.key").write_text("junk")
    assert g.status().reason is ReadOnlyReason.MALFORMED
    (tmp_path / "license.key").write_bytes(sign_license(key, payload()))
    assert g.status().writable
    nokey = LicenseGuard(IMO, tmp_path / "license.key", None, hardware_id_provider=lambda: HW, cache_seconds=0)
    assert nokey.status().reason is ReadOnlyReason.NO_PUBLIC_KEY


def test_replacing_the_file_is_picked_up_without_restart(tmp_path, key):
    g = make_guard(
        tmp_path, key, payload(expires_at=T0 + timedelta(days=1), grace_days=0), Clock(T0 + timedelta(days=2))
    )
    assert not g.status().writable
    (tmp_path / "license.key").write_bytes(sign_license(key, payload(expires_at=T0 + timedelta(days=365))))
    assert g.status().state is LicenseState.ACTIVE


# --- clock rollback ---------------------------------------------------------------------------------


def test_setting_the_clock_back_does_not_revive_an_expired_licence(tmp_path, key):
    clock = Clock(T0 + timedelta(days=200))
    g = make_guard(tmp_path, key, payload(), clock)
    assert not g.status().writable
    clock.t = T0  # clock set back to when the licence was good
    s = make_guard(tmp_path, key, None, clock).status()  # fresh process, same state file
    assert (s.writable, s.reason, s.clock_rollback) == (False, ReadOnlyReason.EXPIRED, True)


def test_newest_chain_event_is_a_floor_for_the_clock(tmp_path, key):
    clock = Clock(T0)
    g = make_guard(tmp_path, key, payload(grace_days=0), clock, latest_event_time=lambda: T0 + timedelta(days=150))
    s = g.status()
    assert (s.writable, s.clock_rollback) == (False, True)


def test_small_clock_differences_are_not_rollback(tmp_path, key):
    clock = Clock(T0)
    g = make_guard(tmp_path, key, payload(), clock, latest_event_time=lambda: T0 + timedelta(minutes=2))
    assert not g.status().clock_rollback


def test_tampered_clock_state_is_ignored(tmp_path, key):
    (tmp_path / "license.state").write_text(json.dumps({"last_seen": "2090-01-01T00:00:00+00:00", "mac": "00"}))
    assert make_guard(tmp_path, key, payload()).status().state is LicenseState.ACTIVE


def test_unwritable_state_file_never_stops_the_server(tmp_path, key):
    g = LicenseGuard(
        IMO,
        tmp_path / "license.key",
        pem(key),
        state_path=tmp_path / "nope" / "license.state",
        hardware_id_provider=lambda: HW,
        clock=Clock(),
        cache_seconds=0,
    )
    (tmp_path / "license.key").write_bytes(sign_license(key, payload()))
    assert g.status().writable


# --- hardware id ------------------------------------------------------------------------------------


def fake_root(tmp_path: Path, machine="abc\n", serial="SN1", macs=(("eth0", "aa:bb:cc:00:00:01"),)) -> Path:
    (tmp_path / "etc").mkdir(parents=True)
    (tmp_path / "etc/machine-id").write_text(machine)
    dmi = tmp_path / "sys/class/dmi/id"
    dmi.mkdir(parents=True)
    (dmi / "board_serial").write_text(serial)
    phys = tmp_path / "sys/devices/pci0000:00/0000:00:1f.6/net"
    virt = tmp_path / "sys/devices/virtual/net"
    (tmp_path / "sys/class/net").mkdir(parents=True)
    for name, addr in macs:
        d = (virt if name.startswith(("docker", "veth", "br-")) else phys) / name
        d.mkdir(parents=True)
        (d / "address").write_text(addr + "\n")
        (tmp_path / "sys/class/net" / name).symlink_to(d)
    return tmp_path


def test_hardware_id_uses_physical_nic_not_docker_bridges(tmp_path):
    root = fake_root(tmp_path, macs=(("docker0", "02:42:00:00:00:01"), ("eth0", "AA:BB:CC:00:00:01")))
    assert hardware_components(root) == {"machine_id": "abc", "board_serial": "SN1", "mac": "aa:bb:cc:00:00:01"}
    assert len(hardware_id(root)) == 64


def test_hardware_id_changes_with_the_machine_and_is_stable(tmp_path):
    a = hardware_id(fake_root(tmp_path / "a"))
    assert a == hardware_id(tmp_path / "a")
    assert a != hardware_id(fake_root(tmp_path / "b", machine="other"))
    assert hardware_id(tmp_path / "empty") is None


# --- read-only mode on the ship server ----------------------------------------------------------------


def app_with(services, guard):
    services.license = guard
    return TestClient(create_ship_app(services, ShipSettings(station_token=TOKEN)))


def test_without_a_licence_new_records_and_signatures_are_refused(services, draft, tmp_path, key):  # noqa: F811
    entry = draft()
    c = app_with(services, make_guard(tmp_path, key))
    for r in (
        approve(c, entry),
        sign(c, entry),
        c.post("/v1/entries", json={}),
        c.post("/v1/entries/manual", json={}),
        c.post("/v1/checklists/x/runs", json={}),
        c.post("/v1/orders", json={}),
        c.post("/engine-deck/process", json={}, headers={"Authorization": f"Bearer {TOKEN}"}),
    ):
        assert r.status_code == 403, r.request.url
        d = r.json()["detail"]
        assert d["error"] == "license_read_only" and d["license"]["reason"] == "missing"


def test_reading_validation_and_crew_stay_open_without_a_licence(services, draft, tmp_path, key):  # noqa: F811
    entry = draft()
    c = app_with(services, make_guard(tmp_path, key))
    assert c.get("/health").status_code == 200
    assert c.get("/v1/entries/queue").status_code == 200
    assert c.post(f"/v1/entries/{entry}/validate").status_code == 200
    assert c.get("/v1/auth/crew").status_code == 200
    s = c.get("/v1/license").json()
    assert (s["state"], s["writable"], s["reason"]) == ("read_only", False, "missing")


def test_the_403_carries_cors_headers(services, tmp_path, key):  # noqa: F811
    c = app_with(services, make_guard(tmp_path, key))
    r = c.post("/v1/entries", json={}, headers={"Origin": "http://localhost:5173"})
    assert r.status_code == 403 and r.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_valid_licence_lets_signing_through_and_expiry_closes_it_without_losing_data(services, draft, tmp_path, key):  # noqa: F811
    entry = draft()
    clock = Clock()
    c = app_with(services, make_guard(tmp_path, key, payload(grace_days=1), clock))
    assert approve(c, entry).status_code == 200
    assert sign(c, entry).status_code == 200
    clock.t = T0 + timedelta(days=102)
    other = draft()
    assert approve(c, other).status_code == 403
    queue = c.get("/v1/entries/queue")
    assert queue.status_code == 200
    assert services.logbook.store.head()[0] >= 3  # nothing deleted


def test_pdf_download_stays_open_and_is_watermarked_when_read_only(services, tmp_path, key):  # noqa: F811
    pytest.importorskip("reportlab")
    pypdf = pytest.importorskip("pypdf")
    from pelorus_core.reports import VesselParticulars

    services.particulars = VesselParticulars(name="MV Test", imo=services.logbook.vessel_imo)
    services.verify_base_url = "https://office.example.com/pelorus"
    url = "/v1/reports/deck.pdf?from=2026-10-07&to=2026-10-07"
    auth = {"Authorization": f"Bearer {TOKEN}"}
    guard = make_guard(tmp_path, key)
    c = app_with(services, guard)
    r = c.get(url, headers=auth)
    assert r.status_code == 200
    text = "".join(p.extract_text() for p in pypdf.PdfReader(BytesIO(r.content)).pages)
    assert "UNLICENSED COPY" in text
    (tmp_path / "license.key").write_bytes(sign_license(key, payload()))
    r2 = c.get(url, headers=auth)
    assert "UNLICENSED COPY" not in "".join(p.extract_text() for p in pypdf.PdfReader(BytesIO(r2.content)).pages)


def test_watermark_never_changes_the_page_seals(services, tmp_path):  # noqa: F811
    pytest.importorskip("reportlab")
    from pelorus_core.models import Book
    from pelorus_core.reports import VesselParticulars
    from pelorus_core.reports.model import ReportRequest
    from pelorus_core.reports.service import render_report

    req = ReportRequest(vessel_imo=services.logbook.vessel_imo, book=Book.DECK, start=T0.date(), end=T0.date())
    ship = VesselParticulars(name="MV Test", imo=services.logbook.vessel_imo)
    events = list(services.logbook.store.read_all())
    a = render_report(events, req, ship, "https://o.example/p", exported_at=T0)
    b = render_report(events, req, ship, "https://o.example/p", exported_at=T0, watermark="UNLICENSED COPY")
    assert a.seals == b.seals and a.pdf != b.pdf


# --- development bypass ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("env", "expected"),
    [
        ({"PELORUS_ENV": "development", "PELORUS_BYPASS_LICENSE": "true"}, True),
        ({"PELORUS_ENV": "development", "PELORUS_BYPASS_LICENSE": "1"}, True),
        ({"PELORUS_ENV": "production", "PELORUS_BYPASS_LICENSE": "true"}, False),
        ({"PELORUS_BYPASS_LICENSE": "true"}, False),
        ({"PELORUS_ENV": "development"}, False),
        ({"PELORUS_ENV": "development", "PELORUS_BYPASS_LICENSE": "false"}, False),
        ({}, False),
    ],
)
def test_bypass_needs_both_variables(env, expected, caplog):
    from pelorus_core.license_validator import bypass_enabled

    assert bypass_enabled(env) is expected
    if env.get("PELORUS_BYPASS_LICENSE") == "true" and not expected:
        assert "ignored" in caplog.text


def test_bypass_lets_records_through_and_marks_everything(services, draft, tmp_path):  # noqa: F811
    entry = draft()
    guard = LicenseGuard(IMO, tmp_path / "none.key", None, bypass=True, cache_seconds=0)
    c = app_with(services, guard)
    assert guard.status().state is LicenseState.BYPASS and guard.watermark() == "DEV - LICENCE BYPASSED"
    assert approve(c, entry).status_code == 200
    assert c.get("/v1/license").json()["state"] == "bypass"


def test_without_bypass_the_same_setup_is_read_only(services, draft, tmp_path):  # noqa: F811
    guard = LicenseGuard(IMO, tmp_path / "none.key", None, cache_seconds=0)
    assert approve(app_with(services, guard), draft()).status_code == 403


def test_production_image_pins_the_environment():
    root = Path(__file__).resolve().parents[2] / "deploy"
    assert "PELORUS_ENV=production" in (root / "backend.Dockerfile").read_text()
    assert "${PELORUS_ENV:-production}" in (root / "docker-compose.yml").read_text()
