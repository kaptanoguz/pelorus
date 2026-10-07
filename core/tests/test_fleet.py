# ruff: noqa: F811  (fixtures imported from other test modules are used as arguments)
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from pelorus_core.main_office import FleetVesselConfig, OfficeSettings, create_office_app, settings_from_env
from pelorus_core.models import Book
from pelorus_core.sync.ship import ShipSync

from .conftest import IMO
from .test_auth import OOW
from .test_countersign import DAY, countersign, page, signed
from .test_ship_app import approve, client, draft, services, sign  # noqa: F401

SHIP_TOKEN = "ship-sync-token-0123456789"
OFFICE_TOKEN = "office-token-0123456789"
OFFICE = {"Authorization": f"Bearer {OFFICE_TOKEN}"}
OTHER_IMO = "9000001"


@pytest.fixture
def office(tmp_path, clock):
    settings = OfficeSettings(
        data_dir=tmp_path / "office",
        office_token=OFFICE_TOKEN,
        fleet=(
            FleetVesselConfig(imo=IMO, name="MV Pelorus Trader", token=SHIP_TOKEN),
            FleetVesselConfig(imo=OTHER_IMO, name="MV Aegean Star", token=SHIP_TOKEN + "x"),
        ),
    )
    with TestClient(create_office_app(settings, clock=clock)) as c:
        yield c


@pytest.fixture
def push(store, office, tmp_path):
    s = ShipSync(store, office, IMO, SHIP_TOKEN, cursor_path=str(tmp_path / "sync.sqlite"))

    def _push() -> None:
        s.run()

    yield _push
    s.close()


def logbooks(office, imo=IMO, **params):
    q = {"book_type": "deck", "from": DAY, "to": DAY, **params}
    return office.get(f"/v1/fleet/vessels/{imo}/logbooks", params=q, headers=OFFICE)


def test_vessel_list_shows_the_mirror_head(office, client, draft, push):
    signed(client, draft)
    push()
    r = office.get("/v1/fleet/vessels", headers=OFFICE)
    assert r.status_code == 200
    by_id = {v["vessel_id"]: v for v in r.json()}
    assert [v["name"] for v in r.json()] == ["MV Aegean Star", "MV Pelorus Trader"]
    assert by_id[IMO]["mirror_head"]["sequence"] == 3 and by_id[IMO]["last_received_at"]
    assert by_id[OTHER_IMO]["mirror_head"]["sequence"] == 0 and by_id[OTHER_IMO]["last_received_at"] is None


def test_fleet_routes_need_the_office_token(office):
    assert office.get("/v1/fleet/vessels").status_code == 401
    assert office.get("/v1/fleet/vessels", headers={"Authorization": f"Bearer {SHIP_TOKEN}"}).status_code == 401
    assert logbooks(office, imo="1234567").status_code == 404


def test_signed_page_with_valid_countersignature(office, client, draft, push):
    ids = {signed(client, draft), signed(client, draft)}
    signed(client, draft, Book.ENGINE)  # another book
    assert countersign(client, page(client)).status_code == 200
    push()

    r = logbooks(office)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["mirror_head"]["sequence"] > 0
    (p,) = body["pages"]
    assert p["date"] == DAY and p["countersign_state"] == "valid" and p["unsigned_count"] == 0
    assert {e["entry_id"] for e in p["entries"]} == ids
    e = p["entries"][0]
    assert e["status"] == "signed" and e["signature"]["signer_rank"] == "second_officer"
    assert e["latitude"] == pytest.approx(40.9712) and e["nmea_status"] == "captured"
    assert p["countersignature"]["master_rank"] == "master"


def test_drafts_are_counted_but_shown_only_on_request(office, client, draft, push):
    signed(client, draft)
    draft()  # pending
    approve(client, draft())  # approved, not signed
    push()
    (p,) = logbooks(office).json()["pages"]
    assert len(p["entries"]) == 1 and p["unsigned_count"] == 2 and p["countersign_state"] == "none"
    (p,) = logbooks(office, signed_only=False).json()["pages"]
    assert sorted(e["status"] for e in p["entries"]) == ["approved", "pending", "signed"]


def test_correction_after_countersign_reads_stale_never_valid(office, client, draft, logbook, push):
    entry_id = signed(client, draft)
    assert countersign(client, page(client)).status_code == 200
    logbook.correct(entry_id, "fields.course", 275, "Course per ECDIS track", OOW.user_id)
    push()
    (p,) = logbooks(office).json()["pages"]
    assert p["countersign_state"] == "stale" and p["entries"] == [] and p["unsigned_count"] == 1

    assert sign(client, entry_id, revision=2).status_code == 200
    push()
    (p,) = logbooks(office).json()["pages"]
    assert p["countersign_state"] == "stale" and p["entries"][0]["revision"] == 2


def test_office_correction_is_counted_and_changes_nothing(office, client, draft, push):
    entry_id = signed(client, draft)
    push()
    r = office.post(
        f"/v1/vessels/{IMO}/corrections",
        headers=OFFICE,
        json={
            "entry_id": entry_id,
            "field": "fields.course",
            "amended_value": 275,
            "reason": "Per ECDIS",
            "author_id": "DPA",
        },
    )
    assert r.status_code == 201, r.text
    (e,) = logbooks(office).json()["pages"][0]["entries"]
    assert e["office_revisions"] == 1 and e["fields"]["course"]["value"] == 270
    push()  # the ship takes the revision and sends it back in its chain: still one
    (e,) = logbooks(office).json()["pages"][0]["entries"]
    assert e["office_revisions"] == 1 and e["fields"]["course"]["value"] == 270


def test_day_is_in_ship_time(office, client, draft, push):
    signed(client, draft)  # 04:00 UTC on 7 Oct = 23:00 on 6 Oct at UTC-5
    push()
    body = logbooks(office, **{"from": "2026-10-06", "to": DAY, "tz": -300}).json()
    assert [p["date"] for p in body["pages"]] == ["2026-10-06"]


def test_period_is_checked(office):
    assert logbooks(office, **{"from": DAY, "to": "2026-10-01"}).status_code == 422
    assert logbooks(office, **{"from": "2026-08-01", "to": DAY}).status_code == 422


def test_vessel_that_never_synced_reads_empty(office):
    r = logbooks(office, imo=OTHER_IMO)
    assert r.status_code == 200 and r.json()["pages"] == []


def test_mirror_is_opened_read_only(office, client, draft, push, tmp_path):
    from pelorus_core.fleet import _connect_ro

    signed(client, draft)
    push()
    db = _connect_ro(tmp_path / "office" / IMO / "ship-mirror.sqlite")
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        db.execute("CREATE TABLE x (y)")
    db.close()


def test_cors_is_listed_origins_only(office, tmp_path):
    with pytest.raises(ValueError, match=r"\*"):
        OfficeSettings(data_dir=tmp_path, office_token=OFFICE_TOKEN, fleet=(), cors_origins=("*",))
    r = office.options(
        "/v1/fleet/vessels",
        headers={"Origin": "http://localhost:5174", "Access-Control-Request-Method": "GET"},
    )
    assert r.headers["access-control-allow-origin"] == "http://localhost:5174"
    r = office.options(
        "/v1/fleet/vessels", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"}
    )
    assert "access-control-allow-origin" not in r.headers


def test_settings_from_env(tmp_path):
    fleet = tmp_path / "fleet.json"
    fleet.write_text(json.dumps([{"imo": IMO, "name": "MV Pelorus Trader", "token": SHIP_TOKEN}]))
    s = settings_from_env({"PELORUS_OFFICE_TOKEN": OFFICE_TOKEN, "PELORUS_FLEET": str(fleet)})
    assert s.vessel_names == {IMO: "MV Pelorus Trader"} and s.vessel_tokens == {IMO: SHIP_TOKEN}
    with pytest.raises(ValueError):
        settings_from_env({"PELORUS_OFFICE_TOKEN": "short", "PELORUS_FLEET": str(fleet)})
