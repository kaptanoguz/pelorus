from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from pelorus_core.auth import AuthService, CrewDirectory, PinHasher, SigningService
from pelorus_core.auth.session import SessionStore
from pelorus_core.main import ShipServices, ShipSettings, create_ship_app, settings_from_env

from .test_auth import CHIEF, DUTY, MASTER, OOW, PINS

TOKEN = "station-token-0123456789"


class ManualClock:
    def __init__(self) -> None:
        self.now = datetime(2026, 10, 7, 4, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


def _auth(tmp_path, name: str = "ship.sqlite") -> AuthService:
    directory = CrewDirectory(str(tmp_path / name))
    return AuthService(directory, PinHasher(time_cost=1, memory_cost_kib=8, parallelism=1))


@pytest.fixture
def auth(tmp_path):
    a = _auth(tmp_path)
    a.enrol(MASTER, PINS[MASTER.user_id], None)
    for m in (OOW, CHIEF):
        a.enrol(m, PINS[m.user_id], (MASTER.user_id, PINS[MASTER.user_id]))
    yield a
    a.directory.close()


def _client(logbook, auth: AuthService) -> TestClient:
    services = ShipServices(logbook=logbook, directory=auth.directory, auth=auth, signing=SigningService(logbook, auth))
    return TestClient(create_ship_app(services, ShipSettings(station_token=TOKEN, require_login=True)))


@pytest.fixture
def client(logbook, auth):
    return _client(logbook, auth)


def login(client, user=OOW.user_id, pin=None):
    return client.post("/v1/auth/login", json={"user_id": user, "pin": PINS[user] if pin is None else pin})


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_routes_need_a_session(client):
    r = client.get("/v1/entries/queue")
    assert r.status_code == 401 and r.json()["detail"]["error"] == "login_required"
    assert client.post("/v1/entries", json={}).status_code == 401
    assert client.get("/health").status_code == 200


def test_sign_in_screen_routes_stay_open(client):
    crew = client.get("/v1/auth/crew")
    assert crew.status_code == 200 and {m["user_id"] for m in crew.json()} == {
        MASTER.user_id,
        OOW.user_id,
        CHIEF.user_id,
    }
    # CORS preflight never carries the token.
    pre = client.options(
        "/v1/entries/queue",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"},
    )
    assert pre.status_code == 200


def test_login_opens_a_session_and_logout_ends_it(client):
    r = login(client)
    assert r.status_code == 200
    body = r.json()
    assert body["member"]["user_id"] == OOW.user_id and body["pin_change_required"] is False
    assert body["idle_timeout_min"] == 720
    token = body["token"]
    assert client.get("/v1/entries/queue", headers=bearer(token)).status_code == 200
    assert client.get("/v1/auth/session", headers=bearer(token)).json()["member"]["user_id"] == OOW.user_id
    assert client.post("/v1/auth/logout", headers=bearer(token)).status_code == 204
    assert client.get("/v1/entries/queue", headers=bearer(token)).status_code == 401


def test_every_crew_member_signs_in_with_their_own_pin(client):
    for m in (MASTER, OOW, CHIEF):
        assert login(client, m.user_id).status_code == 200
    # Someone else's PIN is a wrong PIN.
    assert login(client, OOW.user_id, PINS[CHIEF.user_id]).status_code == 401


def test_wrong_pin_counts_toward_the_same_lockout_as_signing(client):
    r = login(client, pin="0000")
    assert r.status_code == 401 and r.json()["detail"] == {
        "error": "invalid_pin",
        "message": "invalid user or PIN",
        "attempts_left": 4,
    }
    for _ in range(4):
        r = login(client, pin="0000")
    assert r.status_code == 423 and r.json()["detail"]["error"] == "locked"
    assert login(client).status_code == 423  # the right PIN waits for the lock to end
    assert login(client, "nobody", "4071").status_code == 401


def test_station_token_still_opens_the_routes(client):
    assert client.get("/v1/entries/queue", headers=bearer(TOKEN)).status_code == 200
    assert client.get("/v1/auth/session", headers=bearer(TOKEN)).status_code == 401  # not a person


def test_a_made_up_token_is_refused(client):
    assert client.get("/v1/entries/queue", headers=bearer("x" * 43)).status_code == 401
    assert client.get("/v1/entries/queue", headers={"Authorization": "Basic abc"}).status_code == 401


def test_session_ends_when_the_member_is_signed_off(client, auth):
    token = login(client).json()["token"]
    auth.update_member(OOW.user_id, (MASTER.user_id, PINS[MASTER.user_id]), active=False)
    assert client.get("/v1/entries/queue", headers=bearer(token)).status_code == 401
    assert login(client).status_code == 401


def test_session_ends_after_idle_time(auth):
    clock = ManualClock()
    store = SessionStore(auth, idle=timedelta(minutes=30), clock=clock)
    token, member, change = store.login(OOW.user_id, PINS[OOW.user_id])
    assert member.user_id == OOW.user_id and change is False
    clock.now += timedelta(minutes=29)
    assert store.member(token) is not None  # activity: the idle time starts again
    clock.now += timedelta(minutes=29)
    assert store.member(token) is not None
    clock.now += timedelta(minutes=31)
    assert store.member(token) is None
    assert store.member(token) is None


def test_temporary_pin_signs_in_but_must_be_changed(client, auth):
    auth.apply_assignment(DUTY, auth.hasher.hash("80462"), "assign-1")
    r = login(client, DUTY.user_id, "80462")
    assert r.status_code == 200 and r.json()["pin_change_required"] is True
    token = r.json()["token"]
    r = client.post(
        f"/v1/auth/crew/{DUTY.user_id}/pin",
        json={"current_pin": "80462", "new_pin": "730518"},
        headers=bearer(token),
    )
    assert r.status_code == 204
    assert client.get("/v1/auth/session", headers=bearer(token)).json()["pin_change_required"] is False


def test_first_master_can_be_enrolled_before_anyone_can_sign_in(logbook, tmp_path):
    auth = _auth(tmp_path, "fresh.sqlite")
    client = _client(logbook, auth)
    body = {"member": MASTER.model_dump(mode="json"), "pin": PINS[MASTER.user_id]}
    assert client.post("/v1/auth/crew", json=body).status_code == 201
    # From now on enrolling needs a session (and the master's PIN, as before).
    body = {
        "member": OOW.model_dump(mode="json"),
        "pin": PINS[OOW.user_id],
        "authorized_by": {"user_id": MASTER.user_id, "pin": PINS[MASTER.user_id]},
    }
    assert client.post("/v1/auth/crew", json=body).status_code == 401
    token = login(client, MASTER.user_id).json()["token"]
    assert client.post("/v1/auth/crew", json=body, headers=bearer(token)).status_code == 201
    auth.directory.close()


def test_login_is_on_by_default_in_a_ship_installation():
    assert settings_from_env({}).require_login is True
    # Switching login off is a test-install setting: ignored unless PELORUS_ENV=development.
    assert settings_from_env({"PELORUS_REQUIRE_LOGIN": "false"}).require_login is True
    off = {"PELORUS_REQUIRE_LOGIN": "false", "PELORUS_ENV": "development"}
    assert settings_from_env(off).require_login is False
    assert settings_from_env({"PELORUS_SESSION_IDLE_MIN": "90"}).session_idle == timedelta(minutes=90)


def test_without_require_login_nothing_changes(logbook, auth):
    services = ShipServices(logbook=logbook, directory=auth.directory, auth=auth, signing=SigningService(logbook, auth))
    client = TestClient(create_ship_app(services, ShipSettings(station_token=TOKEN)))
    assert client.get("/v1/entries/queue").status_code == 200
    assert client.post("/v1/auth/login", json={"user_id": OOW.user_id, "pin": PINS[OOW.user_id]}).status_code == 404
