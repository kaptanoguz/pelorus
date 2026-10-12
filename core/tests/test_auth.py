import math
from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from pelorus_core.auth import (
    ROLE_RANKS,
    ROLE_SIGNING_POLICY,
    AccountLocked,
    AuthService,
    CrewDirectory,
    CrewMember,
    InvalidPin,
    NotPermitted,
    PinHasher,
    Role,
    SigningService,
    StaleRevision,
    WeakPin,
    check_pin_format,
)
from pelorus_core.auth.api import create_router
from pelorus_core.logbook import DEFAULT_SIGNING_POLICY, NotAuthorized
from pelorus_core.models import Book, Rank
from pelorus_core.projection import EntryStatus, InvalidTransition, fold

MASTER = CrewMember(user_id="MASTER-DEMIR", name="O. Demir", rank=Rank.MASTER, roles=(Role.MASTER,))
OOW = CrewMember(user_id="2O-ALTUN", name="E. Altun", rank=Rank.SECOND_OFFICER, roles=(Role.OOW,))
CHIEF = CrewMember(user_id="CE-KAYA", name="M. Kaya", rank=Rank.CHIEF_ENGINEER, roles=(Role.CHIEF_ENGINEER,))
DUTY = CrewMember(user_id="3E-SAHIN", name="A. Sahin", rank=Rank.THIRD_ENGINEER, roles=(Role.DUTY_ENGINEER,))
PINS = {MASTER.user_id: "4071", OOW.user_id: "258014", CHIEF.user_id: "9302", DUTY.user_id: "61537"}


@pytest.fixture
def directory(tmp_path):
    d = CrewDirectory(str(tmp_path / "ship.sqlite"))
    yield d
    d.close()


@pytest.fixture
def auth(directory, clock) -> AuthService:
    # Cheap Argon2 parameters keep the suite fast; production uses the defaults.
    svc = AuthService(directory, PinHasher(time_cost=1, memory_cost_kib=8, parallelism=1), clock=clock)
    svc.enrol(MASTER, PINS[MASTER.user_id], None)
    for m in (OOW, CHIEF, DUTY):
        svc.enrol(m, PINS[m.user_id], (MASTER.user_id, PINS[MASTER.user_id]))
    return svc


@pytest.fixture
def signing(logbook, auth) -> SigningService:
    return SigningService(logbook, auth)


@pytest.fixture
def approved(logbook, make_entry, second_officer):
    def _make(book: Book = Book.DECK):
        e = make_entry(book, course=270)
        logbook.create(e, "2O-ALTUN")
        logbook.approve(e.entry_id, second_officer)
        return e.entry_id

    return _make


# --- PIN format and hashing ----------------------------------------------------


@pytest.mark.parametrize("pin", ["4071", "25801", "258014"])
def test_pin_format_ok(pin):
    check_pin_format(pin)


@pytest.mark.parametrize("pin", ["123", "1234567", "12a4", "0000", "777777", "1234", "98765", "3456"])
def test_pin_format_rejected(pin):
    with pytest.raises(WeakPin):
        check_pin_format(pin)


def test_pin_stored_as_argon2id(auth, directory):
    cred = directory.get(OOW.user_id)
    assert cred.pin_hash.startswith("$argon2id$")
    assert PINS[OOW.user_id] not in cred.pin_hash


# --- verification and lockout ----------------------------------------------------


def test_verify(auth):
    assert auth.verify(OOW.user_id, PINS[OOW.user_id]) == OOW


def test_unknown_user_looks_like_wrong_pin(auth):
    with pytest.raises(InvalidPin) as e:
        auth.verify("NOBODY", "4071")
    assert e.value.attempts_left is None


def test_lockout_after_five_wrong_pins(auth, clock):
    for left in (4, 3, 2, 1):
        with pytest.raises(InvalidPin) as e:
            auth.verify(OOW.user_id, "9999")
        assert e.value.attempts_left == left
    with pytest.raises(AccountLocked):
        auth.verify(OOW.user_id, "9999")
    with pytest.raises(AccountLocked):  # the right PIN does not help while locked
        auth.verify(OOW.user_id, PINS[OOW.user_id])
    clock.now += timedelta(minutes=5)
    assert auth.verify(OOW.user_id, PINS[OOW.user_id]) == OOW


def _lock(auth, clock) -> timedelta:
    """Wrong PINs until the account locks; the time left on the lock."""
    for _ in range(5):
        with pytest.raises((InvalidPin, AccountLocked)):
            auth.verify(OOW.user_id, "9999")
    with pytest.raises(AccountLocked) as locked:
        auth.verify(OOW.user_id, "9999")
    # the test clock ticks 30 s per call; round up to whole minutes
    return timedelta(minutes=math.ceil((locked.value.until - clock.now).total_seconds() / 60))


def test_each_lockout_is_longer_up_to_one_hour(auth, clock):
    waits = []
    for _ in range(4):
        wait = _lock(auth, clock)
        waits.append(wait)
        clock.now += wait
    assert waits == [timedelta(minutes=5), timedelta(minutes=15), timedelta(hours=1), timedelta(hours=1)]


def test_right_pin_after_a_lockout_starts_again_at_five_minutes(auth, clock):
    wait = _lock(auth, clock)
    clock.now += wait
    wait = _lock(auth, clock)
    clock.now += wait
    auth.verify(OOW.user_id, PINS[OOW.user_id])
    assert _lock(auth, clock) == timedelta(minutes=5)


def test_master_reset_also_starts_the_ladder_again(auth, clock):
    wait = _lock(auth, clock)
    clock.now += wait
    auth.change_pin(OOW.user_id, "830261", authorized_by=(MASTER.user_id, PINS[MASTER.user_id]))
    assert _lock(auth, clock) == timedelta(minutes=5)


def test_right_pin_resets_the_count(auth):
    for _ in range(4):
        with pytest.raises(InvalidPin):
            auth.verify(OOW.user_id, "9999")
    auth.verify(OOW.user_id, PINS[OOW.user_id])
    with pytest.raises(InvalidPin) as e:
        auth.verify(OOW.user_id, "9999")
    assert e.value.attempts_left == 4


def test_master_reset_clears_lockout(auth):
    for _ in range(5):
        with pytest.raises((InvalidPin, AccountLocked)):
            auth.verify(OOW.user_id, "9999")
    auth.change_pin(OOW.user_id, "830261", authorized_by=(MASTER.user_id, PINS[MASTER.user_id]))
    assert auth.verify(OOW.user_id, "830261") == OOW


def test_change_own_pin_needs_current_pin(auth):
    with pytest.raises(InvalidPin):
        auth.change_pin(OOW.user_id, "830261", current_pin="9999")
    auth.change_pin(OOW.user_id, "830261", current_pin=PINS[OOW.user_id])
    assert auth.verify(OOW.user_id, "830261") == OOW
    with pytest.raises(NotPermitted):
        auth.change_pin(OOW.user_id, "830262")


def test_signed_off_member_cannot_verify(auth):
    auth.update_member(OOW.user_id, (MASTER.user_id, PINS[MASTER.user_id]), active=False)
    with pytest.raises(InvalidPin):
        auth.verify(OOW.user_id, PINS[OOW.user_id])


# --- crew accounts ------------------------------------------------------------------


def test_first_account_must_be_master(directory):
    svc = AuthService(directory, PinHasher(time_cost=1, memory_cost_kib=8, parallelism=1))
    with pytest.raises(NotPermitted):
        svc.enrol(OOW, "258014", None)
    svc.enrol(MASTER, "4071", None)


def test_only_master_enrols(auth):
    cadet = CrewMember(user_id="CDT-ER", name="B. Er", rank=Rank.CADET)
    with pytest.raises(NotPermitted):
        auth.enrol(cadet, "5082", None)
    with pytest.raises(NotPermitted):
        auth.enrol(cadet, "5082", (OOW.user_id, PINS[OOW.user_id]))
    auth.enrol(cadet, "5082", (MASTER.user_id, PINS[MASTER.user_id]))


def test_role_must_fit_rank():
    with pytest.raises(ValueError, match="cannot hold"):
        CrewMember(user_id="X", name="X", rank=Rank.SECOND_OFFICER, roles=(Role.DUTY_ENGINEER,))
    with pytest.raises(ValueError, match="cannot hold"):
        CrewMember(user_id="X", name="X", rank=Rank.CADET, roles=(Role.OOW,))


def test_master_keeps_own_master_role(auth):
    with pytest.raises(NotPermitted):
        auth.update_member(MASTER.user_id, (MASTER.user_id, PINS[MASTER.user_id]), roles=())


# --- policy ------------------------------------------------------------------------


def test_every_book_has_signers():
    assert set(ROLE_SIGNING_POLICY) == set(Book)


def test_role_policy_within_rank_policy():
    # A role can never grant a signature the rank policy would refuse.
    for book, roles in ROLE_SIGNING_POLICY.items():
        for role in roles:
            assert ROLE_RANKS[role] <= DEFAULT_SIGNING_POLICY[book], (book, role)


def test_deck_and_engine_split():
    assert ROLE_SIGNING_POLICY[Book.DECK] == {Role.OOW, Role.MASTER}
    assert ROLE_SIGNING_POLICY[Book.ENGINE] == {Role.DUTY_ENGINEER, Role.CHIEF_ENGINEER}


# --- signing ---------------------------------------------------------------------


def test_sign_with_pin_writes_signer_role_and_method(signing, approved, logbook, store):
    entry_id = approved()
    state = signing.sign(entry_id, OOW.user_id, PINS[OOW.user_id], expected_revision=1)
    assert state.status is EntryStatus.SIGNED and state.locked
    sig = state.signatures[-1]
    assert (sig.signer_id, sig.signer_rank, sig.signer_role, sig.method) == (
        OOW.user_id,
        Rank.SECOND_OFFICER,
        Role.OOW,
        "pin+sha256-chain",
    )
    last = store.read_stream(entry_id)[-1]
    assert last.actor_id == OOW.user_id
    # Replaying the stream re-checks the hash, role and method included.
    assert fold(e.payload for e in store.read_stream(entry_id)).signatures[-1] == sig


def test_tampered_role_breaks_sign_hash(signing, approved, store):
    entry_id = approved()
    signing.sign(entry_id, OOW.user_id, PINS[OOW.user_id])
    events = [e.payload for e in store.read_stream(entry_id)]
    sig = events[-1].signature
    events[-1] = events[-1].model_copy(update={"signature": sig.model_copy(update={"signer_role": Role.MASTER})})
    with pytest.raises(InvalidTransition, match="sign_hash"):
        fold(events)


def test_sign_hashes_are_unique(signing, approved):
    a = signing.sign(approved(), OOW.user_id, PINS[OOW.user_id]).signatures[-1].sign_hash
    b = signing.sign(approved(), OOW.user_id, PINS[OOW.user_id]).signatures[-1].sign_hash
    assert a != b


def test_wrong_pin_writes_nothing(signing, approved, store):
    entry_id = approved()
    before = len(store.read_stream(entry_id))
    with pytest.raises(InvalidPin):
        signing.sign(entry_id, OOW.user_id, "9999")
    assert len(store.read_stream(entry_id)) == before


def test_oow_cannot_sign_engine_log(signing, approved):
    with pytest.raises(NotAuthorized, match="engine"):
        signing.sign(approved(Book.ENGINE), OOW.user_id, PINS[OOW.user_id])


def test_engineers_sign_engine_log(signing, approved):
    s = signing.sign(approved(Book.ENGINE), DUTY.user_id, PINS[DUTY.user_id])
    assert s.signatures[-1].signer_role is Role.DUTY_ENGINEER
    with pytest.raises(NotAuthorized):
        signing.sign(approved(Book.DECK), CHIEF.user_id, PINS[CHIEF.user_id])


def test_master_signs_deck_but_not_engine_side_lines(signing, approved):
    s = signing.sign(approved(), MASTER.user_id, PINS[MASTER.user_id])
    assert (s.signatures[-1].signer_role, s.signatures[-1].signer_rank) == (Role.MASTER, Rank.MASTER)
    with pytest.raises(NotAuthorized):
        signing.sign(approved(Book.ENGINE), MASTER.user_id, PINS[MASTER.user_id])
    for book in (Book.ENGINE, Book.ORB_PART_I, Book.ANNEX_VI):
        assert Role.MASTER not in ROLE_SIGNING_POLICY[book]


def test_role_not_held(signing, approved):
    with pytest.raises(NotAuthorized, match="does not hold"):
        signing.sign(approved(), OOW.user_id, PINS[OOW.user_id], role=Role.MASTER)


def test_stale_revision(signing, approved, logbook):
    entry_id = approved()
    with pytest.raises(StaleRevision):
        signing.sign(entry_id, OOW.user_id, PINS[OOW.user_id], expected_revision=2)
    assert logbook.state(entry_id).status is EntryStatus.APPROVED


def test_pending_entry_cannot_be_signed(signing, logbook, make_entry):
    e = make_entry(course=270)
    logbook.create(e, "voice-note")
    with pytest.raises(InvalidTransition):
        signing.sign(e.entry_id, OOW.user_id, PINS[OOW.user_id])


# --- HTTP --------------------------------------------------------------------------


@pytest.fixture
def client(auth, signing):
    app = FastAPI()
    app.include_router(create_router(auth, signing))
    return TestClient(app)


def test_http_sign(client, approved):
    entry_id = approved()
    r = client.post(
        f"/v1/entries/{entry_id}/sign", json={"revision": 1, "signer_id": OOW.user_id, "pin": PINS[OOW.user_id]}
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "signed" and body["revision"] == 1
    assert body["signature"]["signer_role"] == "oow" and body["signature"]["method"] == "pin+sha256-chain"
    assert body["current"]["entry_id"] == str(entry_id)


def test_http_errors(client, approved):
    entry_id = approved()
    url = f"/v1/entries/{entry_id}/sign"
    r = client.post(url, json={"revision": 1, "signer_id": OOW.user_id, "pin": "9999"})
    assert r.status_code == 401 and r.json()["detail"]["attempts_left"] == 4
    r = client.post(url, json={"revision": 1, "signer_id": CHIEF.user_id, "pin": PINS[CHIEF.user_id]})
    assert r.status_code == 403 and r.json()["detail"]["error"] == "not_authorized"
    r = client.post(url, json={"revision": 3, "signer_id": OOW.user_id, "pin": PINS[OOW.user_id]})
    assert r.status_code == 409 and r.json()["detail"]["error"] == "stale_revision"
    good = {"revision": 1, "signer_id": OOW.user_id, "pin": PINS[OOW.user_id]}
    r = client.post(f"/v1/entries/{uuid4()}/sign", json=good)
    assert r.status_code == 404
    for _ in range(5):  # the right PIN above reset the count
        r = client.post(url, json={"revision": 1, "signer_id": OOW.user_id, "pin": "9999"})
    assert r.status_code == 423 and r.json()["detail"]["locked_until"]


def test_http_crew_and_policy(client):
    r = client.get("/v1/auth/crew")
    assert {m["user_id"] for m in r.json()} == set(PINS)
    assert "pin_hash" not in r.text
    policy = client.get("/v1/auth/policy").json()
    assert set(policy["book_roles"]["engine"]) == {"duty_engineer", "chief_engineer"}

    master = {"user_id": MASTER.user_id, "pin": PINS[MASTER.user_id]}
    new = {"user_id": "3O-CAN", "name": "D. Can", "rank": "third_officer", "roles": ["oow"]}
    assert client.post("/v1/auth/crew", json={"member": new, "pin": "1111"}).status_code == 403
    assert client.post("/v1/auth/crew", json={"member": new, "pin": "1111", "authorized_by": master}).status_code == 422
    assert client.post("/v1/auth/crew", json={"member": new, "pin": "7208", "authorized_by": master}).status_code == 201
    assert client.post("/v1/auth/crew", json={"member": new, "pin": "7208", "authorized_by": master}).status_code == 409

    r = client.patch("/v1/auth/crew/3O-CAN", json={"authorized_by": master, "active": False})
    assert r.status_code == 200 and r.json()["active"] is False
    r = client.post("/v1/auth/crew/3O-CAN/pin", json={"new_pin": "5093", "authorized_by": master})
    assert r.status_code == 204
