import threading
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from pelorus_core.main import ShipSettings, create_ship_app
from pelorus_core.ship_profile import MANUAL_FIX_MAX_AGE

from .test_auth import MASTER, OOW, PINS
from .test_ship_app import TOKEN, services  # noqa: F401  (fixture)


def app(services):  # noqa: F811
    return TestClient(create_ship_app(services, ShipSettings(station_token=TOKEN)))


def test_profile_starts_from_the_environment_and_the_master_edits_it(services):  # noqa: F811
    c = app(services)
    first = c.get("/v1/vessel").json()
    assert first["imo"] == services.logbook.vessel_imo and first["updated_by"] is None
    body = {
        "name": "MV NEW NAME",
        "flag": "TUR",
        "vessel_type": "Bulk carrier",
        "call_sign": "TCAB",
        "port_of_registry": "Istanbul",
        "mmsi": "271000001",
        "ship_time_offset_min": 180,
    }
    assert c.put("/v1/vessel", json={**body, "officer_id": OOW.user_id, "pin": PINS[OOW.user_id]}).status_code == 403
    assert c.put("/v1/vessel", json={**body, "officer_id": MASTER.user_id, "pin": "0000"}).status_code == 401
    r = c.put("/v1/vessel", json={**body, "officer_id": MASTER.user_id, "pin": PINS[MASTER.user_id]})
    assert r.status_code == 200 and r.json()["updated_by"] == MASTER.name
    status = c.get("/v1/status").json()["vessel"]
    assert status["name"] == "MV NEW NAME" and status["call_sign"] == "TCAB" and status["ship_time_offset_min"] == 180
    assert status["imo"] == services.logbook.vessel_imo
    assert (
        c.put(
            "/v1/vessel", json={**body, "mmsi": "12", "officer_id": MASTER.user_id, "pin": PINS[MASTER.user_id]}
        ).status_code
        == 422
    )
    assert (
        c.put(
            "/v1/vessel", json={**body, "imo": "1", "officer_id": MASTER.user_id, "pin": PINS[MASTER.user_id]}
        ).status_code
        == 422
    )


def test_manual_fix_stands_in_for_a_missing_feed_and_is_marked(services):  # noqa: F811
    c = app(services)
    assert c.get("/v1/nav/manual").json()["fix"] is None
    assert c.get("/v1/status").json()["nav"]["status"] == "unavailable"
    fix = {
        "officer_id": OOW.user_id,
        "latitude": 40.5,
        "longitude": 29.25,
        "cog_deg": 90,
        "sog_kn": 12.5,
        "heading_deg": 91,
    }
    assert c.put("/v1/nav/manual", json={**fix, "officer_id": "nobody"}).status_code == 404
    assert c.put("/v1/nav/manual", json={**fix, "latitude": 91}).status_code == 422
    assert c.put("/v1/nav/manual", json=fix).status_code == 200
    nav = c.get("/v1/status").json()["nav"]
    assert nav["status"] == "captured" and nav["latitude"] == 40.5 and nav["sog_kn"] == 12.5
    assert nav["feed"].startswith("manual://") and OOW.name in nav["feed"]
    assert c.delete("/v1/nav/manual").json()["fix"] is None
    assert c.get("/v1/status").json()["nav"]["status"] == "unavailable"


def test_fix_older_than_the_limit_is_ignored():
    from pelorus_core.bridge_status import VesselInfo
    from pelorus_core.ship_profile import ManualFix, ShipProfileStore

    now = [datetime(2026, 10, 8, 8, 0, tzinfo=UTC)]
    store = ShipProfileStore(":memory:", "9000001", VesselInfo(), clock=lambda: now[0])
    store.set_fix(ManualFix(latitude=1, longitude=2), "x", "X")
    assert store.fix() is not None
    now[0] += MANUAL_FIX_MAX_AGE + timedelta(minutes=1)
    assert store.fix() is None


def test_reads_while_another_thread_writes_never_fail(services, make_entry):  # noqa: F811
    """The 500s on the test machine: one SQLite connection, reads racing a write."""
    store = services.logbook.store
    errors: list[BaseException] = []
    stop = threading.Event()

    def reader() -> None:
        while not stop.is_set():
            try:
                services.logbook.entries()
                list(store.read_all())
            except BaseException as e:  # noqa: BLE001
                errors.append(e)
                return

    threads = [threading.Thread(target=reader) for _ in range(4)]
    for t in threads:
        t.start()
    try:
        for _ in range(60):
            services.logbook.create(make_entry(), "2O-ALTUN")
    finally:
        stop.set()
        for t in threads:
            t.join()
    assert errors == []
