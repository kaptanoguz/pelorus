# ruff: noqa: F811  (fixtures imported from test_ship_app are used as arguments)
from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from pelorus_core.hashing import verify_chain
from pelorus_core.main import ShipSettings, create_ship_app
from pelorus_core.tank_soundings import RobConfig, TankSpec

from .test_auth import CHIEF, OOW
from .test_ship_app import TOKEN, services  # noqa: F401

CONFIG = RobConfig.model_validate(
    {
        "tanks": [
            {
                "tank_id": "HFO1P",
                "name": "HFO service P",
                "product": "hfo",
                "capacity_m3": 160,
                "density_t_m3": 0.99,
                "sounding_table": [
                    {"sounding_cm": 0, "volume_m3": 0},
                    {"sounding_cm": 100, "volume_m3": 50},
                    {"sounding_cm": 200, "volume_m3": 150},
                ],
                "warn_below_m3": 40,
                "critical_below_m3": 20,
            },
            {"tank_id": "HFO1S", "name": "HFO service S", "product": "hfo", "capacity_m3": 160},
            {
                "tank_id": "MDO1",
                "name": "MDO tank",
                "product": "mdo",
                "capacity_m3": 40,
                "warn_below_m3": 10,
                "critical_below_m3": 5,
            },
            {"tank_id": "FW1", "name": "Fresh water", "product": "fresh_water", "capacity_m3": 100},
            {"tank_id": "WB1", "name": "Ballast 1P", "product": "ballast", "capacity_m3": 500},
        ],
        "reserves": {"hfo": {"warn_below_m3": 100, "critical_below_m3": 60}},
    }
)


@pytest.fixture
def client(services):
    services.rob_config = CONFIG
    return TestClient(create_ship_app(services, ShipSettings(station_token=TOKEN)))


def sound(client, tank="MDO1", officer=CHIEF.user_id, **kw):
    body = {"officer_id": officer, "tank_id": tank, **kw}
    return client.post("/v1/tank-soundings", json=body)


def tank(client, tank_id):
    return next(t for t in client.get("/v1/tank-soundings").json()["tanks"] if t["tank_id"] == tank_id)


def alerts(client):
    return client.get("/v1/tank-soundings").json()["alerts"]


# --- config -----------------------------------------------------------------------------------------


def test_sounding_table_is_interpolated_and_bounded():
    spec = CONFIG.get("HFO1P")
    assert spec.volume_at(0) == 0 and spec.volume_at(100) == 50 and spec.volume_at(150) == 100
    with pytest.raises(ValueError, match="outside the table"):
        spec.volume_at(201)
    with pytest.raises(ValueError, match="no sounding table"):
        CONFIG.get("MDO1").volume_at(10)


@pytest.mark.parametrize(
    "bad",
    [
        {"sounding_table": [{"sounding_cm": 10, "volume_m3": 5}, {"sounding_cm": 10, "volume_m3": 6}]},
        {"sounding_table": [{"sounding_cm": 10, "volume_m3": 6}, {"sounding_cm": 20, "volume_m3": 5}]},
        {"sounding_table": [{"sounding_cm": 0, "volume_m3": 200}]},
        {"warn_below_m3": 5, "critical_below_m3": 9},
    ],
)
def test_bad_tank_specs_are_refused(bad):
    with pytest.raises(ValidationError):
        TankSpec(tank_id="T", name="T", product="hfo", capacity_m3=100, **bad)


def test_duplicate_tank_ids_are_refused():
    t = {"tank_id": "A", "name": "A", "product": "hfo", "capacity_m3": 1}
    with pytest.raises(ValidationError):
        RobConfig.model_validate({"tanks": [t, t]})


# --- recording --------------------------------------------------------------------------------------


def test_sounding_through_the_table_and_volume_entered(client, logbook):
    r = sound(client, "HFO1P", sounding_cm=150)
    assert r.status_code == 201, r.text
    latest = r.json()["latest"]
    assert latest["rob_m3"] == 100 and latest["source"] == "table" and latest["rob_t"] == 99.0
    assert latest["recorded_by_name"] == CHIEF.name
    r = sound(client, "MDO1", rob_m3=22.5, note="after bunkering", reason="bunker")
    assert r.status_code == 201 and r.json()["latest"]["source"] == "entered" and r.json()["fill_percent"] == 56.2
    envs = list(logbook.store.read_all())
    assert verify_chain(envs) == len(envs) and envs[-1].payload.event_type == "TankSounded"


@pytest.mark.parametrize(
    ("tank_id", "body", "text"),
    [
        ("HFO1P", {"sounding_cm": 100, "rob_m3": 50}, "not both"),
        ("HFO1P", {"sounding_cm": 500}, "outside the table"),
        ("MDO1", {"sounding_cm": 10}, "no sounding table"),
        ("MDO1", {}, "enter the volume"),
        ("MDO1", {"rob_m3": 41}, "capacity"),
        ("MDO1", {"rob_m3": -1}, ""),
    ],
)
def test_bad_readings_write_nothing(client, logbook, tank_id, body, text):
    n = len(list(logbook.store.read_all()))
    r = sound(client, tank_id, **body)
    assert r.status_code == 422, r.text
    assert text in str(r.json())
    assert len(list(logbook.store.read_all())) == n


def test_unknown_tank_unknown_user_and_future_time(client):
    assert sound(client, "NOPE", rob_m3=1).status_code == 404
    assert sound(client, "MDO1", officer="GHOST", rob_m3=1).status_code == 404
    future = "2099-01-01T00:00:00Z"
    r = sound(client, "MDO1", rob_m3=1, measured_at=future)
    assert r.status_code == 422 and "future" in r.text


def test_same_reading_id_is_idempotent_conflict(client):
    rid = str(uuid4())
    assert sound(client, "MDO1", rob_m3=20, reading_id=rid).status_code == 201
    assert sound(client, "MDO1", rob_m3=20, reading_id=rid).status_code == 409


def test_a_wrong_reading_is_superseded_not_edited(client):
    first = sound(client, "MDO1", rob_m3=2).json()["latest"]
    r = sound(client, "MDO1", rob_m3=20, supersedes=first["reading_id"])
    assert r.status_code == 201 and r.json()["latest"]["rob_m3"] == 20 and r.json()["previous"] is None
    rows = client.get("/v1/tank-soundings/tanks/MDO1/readings?include_superseded=true").json()
    assert [x["rob_m3"] for x in rows] == [20, 2] and rows[1]["superseded_by"] == rows[0]["reading_id"]
    assert sound(client, "MDO1", rob_m3=21, supersedes=first["reading_id"]).status_code == 409
    assert sound(client, "MDO1", rob_m3=21, supersedes=str(uuid4())).status_code == 404
    assert sound(client, "FW1", rob_m3=21, supersedes=rows[0]["reading_id"]).status_code == 404


# --- comparison and alerts ---------------------------------------------------------------------------


def test_change_against_the_previous_reading(client):
    t0 = "2026-10-05T08:00:00Z"
    sound(client, "HFO1P", sounding_cm=200, measured_at=t0)
    r = sound(client, "HFO1P", sounding_cm=150, measured_at="2026-10-06T08:00:00Z")
    ch = r.json()["change"]
    assert ch == {"since_hours": 24.0, "change_m3": -50.0, "consumed_m3": 50.0, "gained_m3": 0.0}
    assert r.json()["previous"]["rob_m3"] == 150


def test_low_and_critical_levels_per_tank_and_per_product(client):
    sound(client, "MDO1", rob_m3=9)
    assert tank(client, "MDO1")["level"] == "low"
    sound(client, "MDO1", rob_m3=5)
    assert tank(client, "MDO1")["level"] == "critical"
    codes = {(a["code"], a["tank_id"]) for a in alerts(client)}
    assert ("critical_low", "MDO1") in codes
    sound(client, "HFO1P", sounding_cm=150)  # 100 m3
    sound(client, "HFO1S", rob_m3=30)
    hfo = next(p for p in client.get("/v1/tank-soundings").json()["products"] if p["product"] == "hfo")
    assert hfo["rob_m3"] == 130 and hfo["level"] == "ok"
    sound(client, "HFO1S", rob_m3=10)  # total 110
    sound(client, "HFO1P", sounding_cm=50)  # 25 m3 -> total 35, under the reserve
    out = client.get("/v1/tank-soundings").json()
    hfo = next(p for p in out["products"] if p["product"] == "hfo")
    assert hfo["level"] == "critical"
    assert any(a["code"] == "critical_low" and a["tank_id"] is None and a["product"] == "hfo" for a in out["alerts"])
    assert out["alerts"][0]["severity"] == "critical"


def test_unexplained_gain_only_on_a_daily_reading(client):
    sound(client, "FW1", rob_m3=50, measured_at="2026-10-05T08:00:00Z")
    sound(client, "FW1", rob_m3=60, measured_at="2026-10-06T08:00:00Z", reason="daily")
    assert any(a["code"] == "unexplained_gain" for a in alerts(client))
    sound(client, "FW1", rob_m3=70, measured_at="2026-10-06T09:00:00Z", reason="bunker")
    assert not any(a["code"] == "unexplained_gain" for a in alerts(client))


def test_stale_and_never_sounded_tanks_are_flagged(client, logbook):
    sound(client, "MDO1", rob_m3=20, measured_at=(logbook.clock() - timedelta(hours=40)).isoformat())
    msgs = {a["tank_id"]: a["message"] for a in alerts(client) if a["code"] == "stale_reading"}
    assert "last sounded" in msgs["MDO1"] and "never sounded" in msgs["FW1"]
    assert tank(client, "FW1")["level"] == "unknown" and tank(client, "FW1")["latest"] is None


def test_overview_without_config_is_empty(services):
    c = TestClient(create_ship_app(services, ShipSettings(station_token=TOKEN)))
    assert c.get("/v1/tank-soundings").json() == {"tanks": [], "products": [], "alerts": []}


def test_read_only_licence_blocks_recording_but_not_reading(client, services):

    from pelorus_core.license_validator import LicenseGuard

    services.license = LicenseGuard("9876543", "/nonexistent/license.key", None, cache_seconds=0)
    c = TestClient(create_ship_app(services, ShipSettings(station_token=TOKEN)))
    assert c.get("/v1/tank-soundings").status_code == 200
    r = c.post("/v1/tank-soundings", json={"officer_id": CHIEF.user_id, "tank_id": "MDO1", "rob_m3": 1})
    assert r.status_code == 403 and r.json()["detail"]["error"] == "license_read_only"


# --- who may sound -----------------------------------------------------------------------------------


def test_the_deck_officer_cannot_record_a_sounding(client):
    r = sound(client, officer=OOW.user_id, rob_m3=10)
    assert r.status_code == 403 and r.json()["detail"]["error"] == "not_authorized"
    assert tank(client, "MDO1")["latest"] is None


def test_the_chief_officer_may_sound_fresh_water_tanks_only(services, client):
    from pelorus_core.auth import CrewMember
    from pelorus_core.auth.roles import Role
    from pelorus_core.models import Rank

    mate = CrewMember(user_id="CO-ARSLAN", name="K. Arslan", rank=Rank.CHIEF_OFFICER, roles=(Role.OOW,))
    services.auth.enrol(mate, "7413", ("MASTER-DEMIR", "4071"))
    assert sound(client, "FW1", officer=mate.user_id, rob_m3=50).status_code == 201
    assert sound(client, "MDO1", officer=mate.user_id, rob_m3=10).status_code == 403
    assert sound(client, "FW1", officer=OOW.user_id, rob_m3=120).status_code == 403
