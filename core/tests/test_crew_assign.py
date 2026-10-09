# ruff: noqa: F811  (fixtures imported from other test modules are used as arguments)
import pytest
from fastapi.testclient import TestClient

from pelorus_core.auth import PinChangeRequired
from pelorus_core.auth.crew import CrewDirectory
from pelorus_core.auth.service import AuthService, NotPermitted
from pelorus_core.mailer import Mailer, mailer_from_env
from pelorus_core.main_office import FleetVesselConfig, OfficeSettings, create_office_app
from pelorus_core.sync.ship import ShipSync

from .conftest import IMO
from .test_auth import MASTER
from .test_fleet import OFFICE, OFFICE_TOKEN, SHIP_TOKEN
from .test_ship_app import client, services  # noqa: F401

SHIP = {"Authorization": f"Bearer {SHIP_TOKEN}"}
NEW = {"user_id": "3O-DEMIR", "name": "A. Demir", "rank": "third_officer", "roles": ["oow"]}


class FakeMailer(Mailer):
    sent: list = []

    def send(self, to, subject, body):
        if self.host == "broken":
            raise OSError("smtp down")
        FakeMailer.sent.append((to, subject, body))


@pytest.fixture
def make_office(tmp_path, clock):
    def make(mailer=None, email="ship@example.com"):
        settings = OfficeSettings(
            data_dir=tmp_path / "office",
            office_token=OFFICE_TOKEN,
            fleet=(FleetVesselConfig(imo=IMO, name="MV Pelorus Trader", token=SHIP_TOKEN, email=email),),
            mailer=mailer,
        )
        return TestClient(create_office_app(settings, clock=clock))

    return make


@pytest.fixture
def office(make_office):
    with make_office() as c:
        yield c


def sync_crew(office, services, tmp_path, store):
    s = ShipSync(store, office, IMO, SHIP_TOKEN, cursor_path=":memory:", crew_applier=services.auth.apply_assignment)
    try:
        return s.pull_crew()
    finally:
        s.close()


def assign(office, body=NEW, imo=IMO):
    return office.post(f"/v1/fleet/vessels/{imo}/crew", json=body, headers=OFFICE)


def test_assignment_reaches_the_ship_with_a_temporary_pin_that_only_changes_the_pin(office, services, store, tmp_path):
    r = assign(office)
    assert r.status_code == 201
    pin = r.json()["temporary_pin"]
    assert len(pin) == 6 and r.json()["assignment"]["status"] == "waiting_for_ship"

    report = sync_crew(office, services, tmp_path, store)
    assert report.crew_applied == 1 and not report.crew_errors
    assert office.get(f"/v1/fleet/vessels/{IMO}/crew", headers=OFFICE).json()[0]["status"] == "applied"

    auth = services.auth
    with pytest.raises(PinChangeRequired):
        auth.verify("3O-DEMIR", pin)
    auth.change_pin("3O-DEMIR", "715284", current_pin=pin)
    assert auth.verify("3O-DEMIR", "715284").name == "A. Demir"


def test_the_clear_pin_is_not_stored_or_listed(office, services, store, tmp_path):
    pin = assign(office).json()["temporary_pin"]
    assert pin not in office.get(f"/v1/fleet/vessels/{IMO}/crew", headers=OFFICE).text
    waiting = office.get(f"/v1/vessels/{IMO}/crew-assignments", headers=SHIP).json()
    assert pin not in str(waiting) and waiting[0]["pin_hash"].startswith("$argon2id$")


def test_an_applied_assignment_is_not_applied_twice(office, services, store, tmp_path):
    pin = assign(office).json()["temporary_pin"]
    waiting = office.get(f"/v1/vessels/{IMO}/crew-assignments", headers=SHIP).json()[0]
    sync_crew(office, services, tmp_path, store)
    services.auth.change_pin("3O-DEMIR", "715284", current_pin=pin)
    # the ack was lost: the same assignment comes again
    from pelorus_core.auth.crew import CrewMember

    services.auth.apply_assignment(
        CrewMember.model_validate(waiting["member"]), waiting["pin_hash"], waiting["assignment_id"]
    )
    assert services.auth.verify("3O-DEMIR", "715284")


def test_reissue_replaces_the_waiting_assignment(office, services, store, tmp_path):
    first = assign(office).json()["temporary_pin"]
    second = assign(office).json()["temporary_pin"]
    assert len(office.get(f"/v1/fleet/vessels/{IMO}/crew", headers=OFFICE).json()) == 1
    sync_crew(office, services, tmp_path, store)
    from pelorus_core.auth.service import InvalidPin

    if first != second:
        with pytest.raises(InvalidPin):
            services.auth.change_pin("3O-DEMIR", "715284", current_pin=first)
    services.auth.change_pin("3O-DEMIR", "715284", current_pin=second)


def test_the_office_cannot_assign_a_master_or_touch_the_masters_account(office, services):
    for body in (
        {**NEW, "user_id": "MASTER2", "rank": "master", "roles": ["master"]},
        {**NEW, "user_id": "MASTER2", "roles": ["master"]},
    ):
        assert assign(office, body).status_code == 422
    from pelorus_core.auth.crew import CrewMember

    with pytest.raises(NotPermitted):
        services.auth.apply_assignment(
            CrewMember(user_id=MASTER.user_id, name="X", rank="third_officer", roles=("oow",)),
            "$argon2id$x",
            "a1",
        )


def test_a_ship_without_a_master_yet_takes_no_office_accounts(tmp_path):
    auth = AuthService(CrewDirectory(":memory:"))
    from pelorus_core.auth.crew import CrewMember

    with pytest.raises(NotPermitted):
        auth.apply_assignment(CrewMember(user_id="X1", name="X", rank="rating", roles=()), "$argon2id$x", "a1")


def test_role_must_fit_rank_and_user_id_shape(office):
    assert assign(office, {**NEW, "roles": ["chief_engineer"]}).status_code == 422
    assert assign(office, {**NEW, "user_id": "a b"}).status_code == 422


def test_staff_and_ship_tokens_are_not_interchangeable(office):
    assert office.post(f"/v1/fleet/vessels/{IMO}/crew", json=NEW, headers=SHIP).status_code == 401
    assert office.post(f"/v1/fleet/vessels/{IMO}/crew", json=NEW).status_code == 401
    assert office.get(f"/v1/vessels/{IMO}/crew-assignments", headers=OFFICE).status_code == 403
    assert office.get(f"/v1/vessels/{IMO}/crew-assignments").status_code == 401
    assert assign(office, imo="9999999").status_code == 404


def test_mail_names_the_person_and_carries_no_pin(make_office):
    FakeMailer.sent = []
    with make_office(FakeMailer(host="smtp", sender="o@x")) as office:
        r = assign(office)
        pin = r.json()["temporary_pin"]
        listed = office.get(f"/v1/fleet/vessels/{IMO}/crew", headers=OFFICE).json()
    to, subject, body = FakeMailer.sent[0]
    assert to == "ship@example.com" and "A. Demir" in subject and "3O-DEMIR" in body
    assert pin not in body and pin not in subject
    assert listed[0]["mail"] == "sent"


def test_a_failing_mail_is_recorded_and_the_assignment_still_stands(make_office):
    with make_office(FakeMailer(host="broken", sender="o@x")) as office:
        assert assign(office).status_code == 201
        listed = office.get(f"/v1/fleet/vessels/{IMO}/crew", headers=OFFICE).json()
    assert listed[0]["mail"] == "failed" and "smtp down" in listed[0]["mail_error"]


def test_mail_status_without_smtp_or_address(make_office):
    with make_office(None) as office:
        assign(office)
        assert office.get(f"/v1/fleet/vessels/{IMO}/crew", headers=OFFICE).json()[0]["mail"] == "not_configured"
    with make_office(FakeMailer(host="smtp", sender="o@x"), email=None) as office:
        assign(office)
        assert office.get(f"/v1/fleet/vessels/{IMO}/crew", headers=OFFICE).json()[0]["mail"] == "no_address"


def test_mailer_from_env():
    assert mailer_from_env({}) is None
    m = mailer_from_env({"PELORUS_SMTP_HOST": "h", "PELORUS_SMTP_USER": "u@x", "PELORUS_SMTP_TLS": "ssl"})
    assert (m.port, m.sender, m.tls) == (465, "u@x", "ssl")
    with pytest.raises(RuntimeError):
        mailer_from_env({"PELORUS_SMTP_HOST": "h"})


def test_a_temporary_pin_cannot_sign_through_the_api(office, services, client, store, tmp_path, draft=None):
    pin = assign(office).json()["temporary_pin"]
    sync_crew(office, services, tmp_path, store)
    r = client.post("/v1/auth/crew/3O-DEMIR/pin", json={"new_pin": "715284", "current_pin": "1"})
    assert r.status_code == 401  # a wrong current PIN is just wrong
    r = client.post(
        "/v1/entries/00000000-0000-0000-0000-000000000000/sign",
        json={"revision": 1, "signer_id": "3O-DEMIR", "pin": pin},
    )
    assert r.status_code in (403, 404)
    if r.status_code == 403:
        assert r.json()["detail"]["error"] == "pin_change_required"
    assert client.post("/v1/auth/crew/3O-DEMIR/pin", json={"new_pin": "715284", "current_pin": pin}).status_code == 204
