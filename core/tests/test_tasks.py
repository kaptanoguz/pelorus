# ruff: noqa: F811  (fixtures imported from test_ship_app are used as arguments)
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from pelorus_core.main import ShipSettings, create_ship_app

from .test_auth import MASTER, OOW, PINS
from .test_manual_entry import submit
from .test_ship_app import TOKEN, services  # noqa: F401
from .test_tank_soundings import CONFIG, sound


@pytest.fixture
def client(services):
    services.rob_config = CONFIG
    return TestClient(create_ship_app(services, ShipSettings(station_token=TOKEN)))


def at(clock, hh, mm=0):
    clock.now = clock.now.replace(hour=hh, minute=mm, second=0)


def todos(client):
    out = {}
    for t in client.get("/v1/todos").json()["items"]:  # most urgent first
        out.setdefault(t["rule_id"] or t["todo_id"].split("@")[0], t)
    return out


def states(client, rule_id):
    return [i["state"] for i in client.get("/v1/todos").json()["items"] if i["rule_id"] == rule_id]


def master_put(client, rules, pin=None):
    return client.put(
        "/v1/todos/schedule", json={"officer_id": MASTER.user_id, "pin": pin or PINS[MASTER.user_id], "rules": rules}
    )


def test_a_rule_turns_due_then_overdue_and_the_next_one_is_listed(client, clock):
    at(clock, 8, 55)  # nine o'clock is 5 min away: GMDSS (lead 15) is already due
    items = client.get("/v1/todos").json()["items"]
    gm = [i for i in items if i["rule_id"] == "gmdss_daily"]
    assert [i["state"] for i in gm] == ["due", "upcoming"]
    assert gm[0]["action"] == {
        "kind": "form",
        "quick_event": None,
        "book": "gmdss",
        "entry_code": "GMDSS_TEST",
        "defaults": {"test": "Daily test"},
        "view": None,
    }
    at(clock, 11, 30)
    assert todos(client)["gmdss_daily"]["state"] == "overdue"


def test_a_matching_draft_closes_the_to_do_and_a_wrong_one_does_not(client, clock):
    at(clock, 11, 30)
    assert (
        submit(client, "gmdss", "GMDSS_TEST", fields={"test": "Weekly test: DSC", "result": "Satisfactory"}).status_code
        == 201
    )
    assert todos(client)["gmdss_daily"]["state"] == "overdue"
    r = submit(client, "gmdss", "GMDSS_TEST", fields={"test": "Daily test", "result": "Satisfactory"})
    assert r.status_code == 201, r.text
    done = [
        i for i in client.get("/v1/todos").json()["items"] if i["rule_id"] == "gmdss_daily" and i["state"] == "done"
    ]
    assert len(done) == 1 and done[0]["done_at"] is not None


def test_a_dismissed_draft_does_not_count(client, clock):
    at(clock, 9, 30)
    entry = submit(client, "deck", "HOURLY_POS", fields={}).json()
    eid = entry.get("entry_id") or entry["current"]["entry_id"]
    assert states(client, "hourly_position") == ["upcoming", "done"]
    r = client.post(
        f"/v1/entries/{eid}/dismiss", json={"officer_id": OOW.user_id, "reason": "wrong entry", "revision": 1}
    )
    assert r.status_code == 200, r.text
    assert states(client, "hourly_position")[0] in ("due", "overdue")


def test_end_of_sea_passage_follows_the_voyage_eta_by_hand(client, clock):
    at(clock, 10, 0)
    assert "eosp" not in todos(client)
    eta = (clock.now + timedelta(hours=2)).isoformat()
    r = client.put(
        "/v1/voyage",
        json={"officer_id": OOW.user_id, "ports": [{"name": "Piraeus", "purposes": ["bunker"]}], "eta_at": eta},
    )
    assert r.status_code == 200, r.text
    eosp = todos(client)["eosp"]
    assert eosp["state"] == "upcoming" and eosp["action"]["quick_event"] == "END_OF_SEA_PASSAGE"
    clock.now += timedelta(hours=2, minutes=40)
    assert todos(client)["eosp"]["state"] == "overdue"


def test_unsounded_tanks_make_a_to_do_that_opens_the_tanks_screen(client):
    t = todos(client)["tank_soundings"]
    assert t["state"] == "overdue" and t["action"] == {
        "kind": "view",
        "quick_event": None,
        "book": None,
        "entry_code": None,
        "defaults": {},
        "view": "tanks",
    }


def test_only_the_master_changes_the_schedule_and_only_times(client):
    rules = [{"rule_id": "gmdss_daily", "times": ["10:30", "22:00"]}, {"rule_id": "hourly_position", "enabled": False}]
    r = client.put("/v1/todos/schedule", json={"officer_id": OOW.user_id, "pin": PINS[OOW.user_id], "rules": rules})
    assert r.status_code == 403
    assert master_put(client, rules, pin="0000").status_code == 401
    r = master_put(client, rules)
    assert r.status_code == 200, r.text
    view = client.get("/v1/todos/schedule").json()
    by = {x["rule_id"]: x for x in view["rules"]}
    assert view["customised"] and view["updated_by"] == MASTER.name
    assert by["gmdss_daily"]["times"] == ["10:30", "22:00"] and by["hourly_position"]["enabled"] is False
    assert by["gmdss_daily"]["action"]["entry_code"] == "GMDSS_TEST"  # what it opens is not editable
    assert "hourly_position" not in {i["rule_id"] for i in client.get("/v1/todos").json()["items"]}
    assert master_put(client, [{"rule_id": "gmdss_daily", "times": ["25:00"]}]).status_code == 422
    assert master_put(client, [{"rule_id": "made_up"}]).status_code == 422
    r = client.request("DELETE", "/v1/todos/schedule", json={"officer_id": MASTER.user_id, "pin": PINS[MASTER.user_id]})
    assert r.status_code == 200 and r.json()["customised"] is True  # saved as 'no overrides'
    assert {x["rule_id"]: x for x in r.json()["rules"]}["hourly_position"]["enabled"] is True


# --- statusboard -----------------------------------------------------------------------------------------


def test_statusboard_is_empty_not_invented_without_data(client):
    b = client.get("/v1/statusboard").json()
    assert b["running_hours"] == [] and b["fuel"] == []
    assert all(t["rob_m3"] is None and t["fill_percent"] is None for t in b["tanks"])


def test_running_hours_come_from_the_engine_log(client, clock):
    from .test_auth import CHIEF

    t0 = datetime(2026, 10, 7, 0, 0, tzinfo=UTC)
    for code, h, when, extra in [
        ("ME_OPS", 41000.0, t0, {}),
        ("ME_OPS", 41012.0, t0 + timedelta(hours=12), {}),
        ("AE_OPS", 900.5, t0 + timedelta(hours=12), {"generator": "A/E No.2"}),
    ]:
        key = "me_running_h" if code == "ME_OPS" else "ae_running_h"
        r = submit(
            client,
            "engine",
            code,
            officer=CHIEF.user_id,
            fields={**extra, "operation": "Running", key: h},
            occurred_at=when.isoformat(),
        )
        assert r.status_code == 201, r.text
    rows = {r["unit"]: r for r in client.get("/v1/statusboard").json()["running_hours"]}
    me = rows["Main engine"]
    assert me["hours"] == 41012.0 and me["delta_h"] == 12.0 and me["over_h"] == 12.0 and me["per_24h"] == 24.0
    assert me["entry_state"] == "pending"
    ae = rows["A/E No.2"]
    assert ae["hours"] == 900.5 and ae["delta_h"] is None and ae["per_24h"] is None


def test_fuel_consumption_uses_two_daily_readings_and_skips_bunkering(client, clock):
    t0 = clock.now - timedelta(days=2)
    sound(client, "MDO1", rob_m3=30.0, measured_at=t0.isoformat())
    sound(client, "MDO1", rob_m3=27.0, measured_at=(t0 + timedelta(hours=24)).isoformat())
    sound(client, "HFO1S", rob_m3=100.0, measured_at=t0.isoformat())
    sound(client, "HFO1S", rob_m3=140.0, measured_at=(t0 + timedelta(hours=24)).isoformat(), reason="bunker")
    b = client.get("/v1/statusboard").json()
    mdo = next(f for f in b["fuel"] if f["product"] == "mdo")
    assert mdo["per_24h_m3"] == 3.0 and mdo["tanks"][0]["since_hours"] == 24.0
    assert not any(f["product"] == "hfo" for f in b["fuel"])
    assert "left out" in b["fuel_note"]
    tank = next(t for t in b["tanks"] if t["tank_id"] == "MDO1")
    assert tank["rob_m3"] == 27.0 and tank["fill_percent"] == 67.5
