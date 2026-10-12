from datetime import UTC, datetime, timedelta

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("argon2")

from fastapi.testclient import TestClient  # noqa: E402

from pelorus_core.auth.pin import PinHasher  # noqa: E402
from pelorus_core.main_office import FleetVesselConfig, OfficeSettings, create_office_app  # noqa: E402
from pelorus_core.office_login import OfficeCredential  # noqa: E402

TOKEN = "office-token-0123456789"
FAST = PinHasher(time_cost=1, memory_cost_kib=8, parallelism=1)


class Clock:
    def __init__(self):
        self.now = datetime(2026, 10, 11, 12, 0, tzinfo=UTC)

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def client(tmp_path, clock, monkeypatch):
    import pelorus_core.office_login as ol

    real = ol.OfficeCredential.__init__

    def init(self, token, pin=None, clock=clock, hasher=None):  # noqa: B008
        real(self, token, pin, clock=clock, hasher=hasher or FAST)

    monkeypatch.setattr(ol.OfficeCredential, "__init__", init)
    settings = OfficeSettings(
        data_dir=tmp_path,
        office_token=TOKEN,
        fleet=[FleetVesselConfig(imo="9000001", name="ADA", token="ship-token-0123456789")],
        pin="482915",
    )
    with TestClient(create_office_app(settings, clock=clock)) as c:
        yield c


def login(client, pin):
    return client.post("/v1/office/login", json={"pin": pin})


def test_pin_login_gives_a_session_that_opens_office_routes(client):
    assert client.get("/v1/office/auth").json() == {"pin_login": True}
    assert client.get("/v1/fleet/vessels").status_code == 401
    r = login(client, "482915")
    assert r.status_code == 200
    session = r.json()["token"]
    assert session != TOKEN
    assert client.get("/v1/fleet/vessels", headers={"Authorization": f"Bearer {session}"}).status_code == 200
    # the token still works, a made-up one does not
    assert client.get("/v1/fleet/vessels", headers={"Authorization": f"Bearer {TOKEN}"}).status_code == 200
    assert client.get("/v1/fleet/vessels", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_session_ends_after_twelve_hours_and_on_logout(client, clock):
    session = login(client, "482915").json()["token"]
    h = {"Authorization": f"Bearer {session}"}
    assert client.post("/v1/office/logout", headers=h).status_code == 204
    assert client.get("/v1/fleet/vessels", headers=h).status_code == 401
    session = login(client, "482915").json()["token"]
    clock.now += timedelta(hours=12, seconds=1)
    assert client.get("/v1/fleet/vessels", headers={"Authorization": f"Bearer {session}"}).status_code == 401


def test_wrong_pins_lock_the_login_in_steps(client, clock):
    for i in range(4):
        r = login(client, "000000")
        assert r.status_code == 401 and r.json()["detail"]["attempts_left"] == 4 - i
    r = login(client, "000000")
    assert r.status_code == 423 and "locked_until" in r.json()["detail"]
    assert login(client, "482915").status_code == 423  # even the right PIN waits
    clock.now += timedelta(minutes=5, seconds=1)
    for _ in range(5):
        r = login(client, "000000")
    assert r.status_code == 423
    clock.now += timedelta(minutes=5, seconds=1)
    assert login(client, "482915").status_code == 423  # second lock is 15 minutes
    clock.now += timedelta(minutes=11)
    assert login(client, "482915").status_code == 200


def test_pin_login_is_off_without_a_pin(tmp_path):
    settings = OfficeSettings(
        data_dir=tmp_path,
        office_token=TOKEN,
        fleet=[FleetVesselConfig(imo="9000001", name="ADA", token="ship-token-0123456789")],
    )
    with TestClient(create_office_app(settings)) as c:
        assert c.get("/v1/office/auth").json() == {"pin_login": False}
        assert c.post("/v1/office/login", json={"pin": "482915"}).status_code == 404


def test_pin_must_be_six_to_twelve_digits():
    for bad in ("12345", "1234567890123", "abcdef"):
        with pytest.raises(ValueError):
            OfficeCredential(TOKEN, bad, hasher=FAST)
