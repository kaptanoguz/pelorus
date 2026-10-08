from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from pelorus_core.auth import SigningService
from pelorus_core.bridge_status import VesselInfo
from pelorus_core.main import ShipServices, create_ship_app, no_nmea_feed

from .test_auth import CHIEF, MASTER, OOW, PINS
from .test_quick_events import directory, press  # noqa: F401

# ruff: noqa: F811


@pytest.fixture
def client(logbook, directory):
    d, auth = directory
    services = ShipServices(
        logbook=logbook,
        directory=d,
        auth=auth,
        signing=SigningService(logbook, auth),
        snapshot_provider=no_nmea_feed,
        vessel=VesselInfo(name="MV TEST", flag="TUR", vessel_type="Tanker", ship_time_offset_min=180),
    )
    return TestClient(create_ship_app(services))


def test_status_carries_vessel_and_an_honest_nav_snapshot(client):
    body = client.get("/v1/status").json()
    assert body["vessel"] == {
        "name": "MV TEST",
        "imo": logbook_imo(client),
        "flag": "TUR",
        "vessel_type": "Tanker",
        "ship_time_offset_min": 180,
        "call_sign": "",
        "port_of_registry": "",
        "mmsi": "",
    }
    assert body["officer_on_watch"] is None
    assert body["nav"]["status"] == "unavailable" and body["nav"]["latitude"] is None
    assert body["sync"]["state"] == "offline"


def logbook_imo(client):
    return client.get("/health").json()["vessel_imo"]


def test_activity_lists_newest_first(client):
    assert client.get("/v1/activity").json() == []
    press(client, "PILOT_ON_BOARD")
    press(client, "STANDBY_ENGINE")
    items = client.get("/v1/activity").json()
    assert [i["text"] for i in items] == [
        "Stand by engine draft opened (pending approval)",
        "Pilot on board draft opened (pending approval)",
    ]
    assert items[0]["tag"] == "DECK" and items[0]["tone"] == "caution"


def test_notes_are_the_orders_in_force(client):
    assert client.get("/v1/notes").json() == []
    r = client.post(
        "/v1/orders",
        json={
            "kind": "master_standing",
            "title": "Bridge watch",
            "text": "Call the Master at once if in doubt.",
            "master_id": MASTER.user_id,
            "pin": PINS[MASTER.user_id],
        },
    )
    assert r.status_code == 201, r.text
    notes = client.get("/v1/notes").json()
    assert [(n["title"], n["text"]) for n in notes] == [("Bridge watch", "Call the Master at once if in doubt.")]
    assert client.get("/v1/activity").json()[0]["text"] == "Order issued: Bridge watch"


def draft_without_position(client):
    r = press(client, "PILOT_ON_BOARD", request_id=uuid4())
    assert r.status_code == 201
    return r.json()


def test_a_missing_sensor_value_can_be_entered_by_hand(client):
    d = draft_without_position(client)
    eid = d["current"]["entry_id"]
    assert d["current"]["fields"]["latitude"]["value"] is None
    url = f"/v1/entries/{eid}/fields/latitude"
    r = client.patch(url, json={"revision": 1, "officer_id": OOW.user_id, "value": 40.9712})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["revision"] == 2 and body["status"] == "pending"
    lat = body["current"]["fields"]["latitude"]
    assert (lat["value"], lat["unit"], lat["source"]) == (40.9712, "deg", "officer")
    # The snapshot stays as captured: the record still shows the sensor gave nothing.
    assert body["current"]["nmea_snapshot"]["status"] == "unavailable"
    assert body["corrections"][0]["amendment_reason"].startswith("Entered by hand")


@pytest.mark.parametrize(
    ("field", "value", "status"),
    [("latitude", 95, 422), ("sog", -1, 422), ("cog", 361, 422), ("remarks", 1, 422), ("nope", 1, 422)],
)
def test_manual_sensor_value_is_checked(client, field, value, status):
    d = draft_without_position(client)
    r = client.patch(
        f"/v1/entries/{d['current']['entry_id']}/fields/{field}",
        json={"revision": 1, "officer_id": OOW.user_id, "value": value},
    )
    assert r.status_code == status


def test_manual_sensor_value_refusals(client):
    d = draft_without_position(client)
    eid = d["current"]["entry_id"]
    url = f"/v1/entries/{eid}/fields/latitude"
    assert client.patch(url, json={"revision": 1, "officer_id": CHIEF.user_id, "value": 1}).status_code == 403
    assert client.patch(url, json={"revision": 9, "officer_id": OOW.user_id, "value": 1}).status_code == 409
    assert client.patch(url, json={"revision": 1, "officer_id": "NOBODY", "value": 1}).status_code == 404
    assert client.patch(url, json={"revision": 1, "officer_id": OOW.user_id, "value": 1}).status_code == 200
    # It is an officer value now: a second call is refused (changing a recorded value is another path).
    r = client.patch(url, json={"revision": 2, "officer_id": OOW.user_id, "value": 2})
    assert r.status_code == 422 and r.json()["detail"]["error"] == "invalid"
    # Not a pending draft any more.
    dismiss = {"revision": 2, "officer_id": OOW.user_id, "reason": "opened by mistake"}
    assert client.post(f"/v1/entries/{eid}/dismiss", json=dismiss).status_code == 200
    r = client.patch(f"/v1/entries/{eid}/fields/longitude", json={"revision": 2, "officer_id": OOW.user_id, "value": 1})
    assert r.status_code == 409


def test_a_member_renames_themselves_and_changes_their_pin(client):
    url = f"/v1/auth/crew/{OOW.user_id}"
    assert client.post(f"{url}/name", json={"pin": "0000", "name": "X"}).status_code in (401, 423)
    r = client.post(f"{url}/name", json={"pin": PINS[OOW.user_id], "name": "Jane Doe"})
    assert r.status_code == 200 and r.json()["name"] == "Jane Doe"
    assert client.post(f"{url}/name", json={"pin": PINS[OOW.user_id], "name": ""}).status_code == 422
    r = client.post(f"{url}/pin", json={"current_pin": PINS[OOW.user_id], "new_pin": "7351"})
    assert r.status_code == 204
    assert client.post(f"{url}/name", json={"pin": "7351", "name": "Jane D."}).status_code == 200
