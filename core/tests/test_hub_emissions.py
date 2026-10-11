# ruff: noqa: F811  (fixtures imported from test_ship_app are used as arguments)
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from pelorus_core.main import ShipSettings, create_ship_app

from .test_auth import CHIEF, MASTER, OOW, PINS
from .test_manual_entry import submit
from .test_ship_app import TOKEN, services  # noqa: F401
from .test_tank_soundings import CONFIG, sound


@pytest.fixture
def client(services):
    services.rob_config = CONFIG
    return TestClient(create_ship_app(services, ShipSettings(station_token=TOKEN)))


def status(client, value):
    r = submit(client, "deck", "VESSEL_STATUS", fields={"status": value, "latitude": 37.0, "longitude": 23.0})
    assert r.status_code == 201, r.text


def hub(client):
    return client.get("/v1/hub").json()


def codes(h):
    return [(s["action"]["entry_code"] or s["action"]["view"]) for s in h["suggestions"]]


# --- hub --------------------------------------------------------------------------------------------


def test_without_a_status_the_hub_asks_for_one(client):
    h = hub(client)
    assert h["status"] is None and h["suggestions"][0]["action"]["entry_code"] == "VESSEL_STATUS"
    assert h["suggestions"][0]["emphasis"] == "primary" and len(h["suggestions"]) <= 4


@pytest.mark.parametrize(
    ("value", "first", "also"),
    [
        ("At sea", "HOURLY_POS", "ME_OPS"),
        ("At anchor", "ANCHORING", "AE_OPS"),
        ("Alongside", "CARGO_OPS", "DRAFTS"),
        ("In canal / river transit", "CANAL_TRANSIT", "HOURLY_POS"),
    ],
)
def test_suggestions_follow_the_vessel_status(client, value, first, also):
    status(client, value)
    h = hub(client)
    assert h["status"] == value and codes(h)[0] == first and also in codes(h) and len(codes(h)) <= 4


def test_the_newest_status_wins(client, clock):
    t = clock.now
    r = submit(
        client,
        "deck",
        "VESSEL_STATUS",
        fields={"status": "At anchor", "latitude": 1.0, "longitude": 2.0},
        occurred_at=t.isoformat(),
    )
    assert r.status_code == 201, r.text
    r = submit(
        client,
        "deck",
        "VESSEL_STATUS",
        fields={"status": "At sea", "latitude": 1.0, "longitude": 2.0},
        occurred_at=(t + timedelta(minutes=5)).isoformat(),
    )
    assert r.status_code == 201, r.text
    assert hub(client)["status"] == "At sea"


def test_open_bunkering_comes_first_until_it_is_completed(client, clock):
    status(client, "Alongside")
    t = clock.now
    f = {"latitude": 37.0, "longitude": 23.0}
    submit(
        client,
        "deck",
        "BUNKER_OPS",
        CHIEF.user_id,
        fields={"operation": "Bunkering commenced", **f},
        occurred_at=t.isoformat(),
    )
    h = hub(client)
    assert h["bunkering_open"] and h["suggestions"][0]["action"]["defaults"] == {"operation": "Bunkering completed"}
    assert "tanks" in codes(h)
    submit(
        client,
        "deck",
        "BUNKER_OPS",
        CHIEF.user_id,
        fields={"operation": "Bunkering completed", **f},
        occurred_at=(t + timedelta(hours=3)).isoformat(),
    )
    h = hub(client)
    assert not h["bunkering_open"] and codes(h)[0] == "CARGO_OPS"


# --- carbon wallet ----------------------------------------------------------------------------------


def two_mdo_readings(client, clock, a=31.0, b=28.0, reason="daily"):
    t0 = clock.now - timedelta(days=1, hours=2)
    sound(client, "MDO1", rob_m3=a, measured_at=t0.isoformat())
    sound(client, "MDO1", rob_m3=b, measured_at=(t0 + timedelta(hours=24)).isoformat(), reason=reason)


def wallet(client):
    r = client.get("/v1/emissions/live-wallet")
    assert r.status_code == 200, r.text
    return r.json()


def test_no_soundings_means_no_data_and_no_figure(client):
    w = wallet(client)
    assert w["level"] == "no_data" and w["used_t_co2_24h"] is None and w["percent"] is None
    assert w["label"] == "Internal estimate" and "MRV" in w["basis"]


def test_co2_is_fuel_tonnes_times_cf_and_the_quota_is_not_set_until_the_master_sets_it(client, clock):
    two_mdo_readings(client, clock)  # 3 m3 in 24 h x 0.89 t/m3? density 0.89 is not in the test tank: tonnes unknown
    w = wallet(client)
    assert w["level"] == "no_data" and any("density" in n for n in w["notes"])


def test_wallet_with_density_and_quota(client, services, clock):
    tank = next(t for t in CONFIG.tanks if t.tank_id == "MDO1")
    dens = type(tank)(**{**tank.model_dump(), "density_t_m3": 0.9})
    services.rob_config = type(CONFIG)(
        **{**CONFIG.model_dump(), "tanks": [dens if t.tank_id == "MDO1" else t for t in CONFIG.tanks]}
    )
    c = TestClient(create_ship_app(services, ShipSettings(station_token=TOKEN)))
    two_mdo_readings(c, clock)  # 3 m3 = 2.7 t of fuel
    w = wallet(c)
    p = w["products"][0]
    assert p["product"] == "mdo" and p["cf"] == 3.206 and p["fuel_t_per_24h"] == 2.7
    assert w["used_t_co2_24h"] == round(2.7 * 3.206, 2) == p["co2_t_per_24h"]
    assert w["level"] == "no_quota" and w["quota_t_co2_per_day"] is None and w["percent"] is None

    def put(user, pin, quota):
        return c.put("/v1/emissions/quota", json={"officer_id": user, "pin": pin, "daily_quota_t_co2": quota})

    assert put(OOW.user_id, PINS[OOW.user_id], 10).status_code == 403
    assert put(MASTER.user_id, "0000", 10).status_code == 401
    assert put(MASTER.user_id, PINS[MASTER.user_id], -5).status_code == 422
    w = put(MASTER.user_id, PINS[MASTER.user_id], 10).json()
    assert w["quota_t_co2_per_day"] == 10 and w["percent"] == 86.6 and w["level"] == "warn"
    assert w["remaining_t_co2"] == round(10 - w["used_t_co2_24h"], 2) and w["quota_set_by"] == MASTER.name
    assert put(MASTER.user_id, PINS[MASTER.user_id], 8).json()["level"] == "over"
    assert put(MASTER.user_id, PINS[MASTER.user_id], 20).json()["level"] == "ok"
    assert put(MASTER.user_id, PINS[MASTER.user_id], None).json()["level"] == "no_quota"
