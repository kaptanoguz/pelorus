from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from pelorus_core.events import LogCorrectionRequested
from pelorus_core.hashing import ChainError, verify_chain
from pelorus_core.logbook import Logbook
from pelorus_core.models import Origin
from pelorus_core.projection import EntryStatus
from pelorus_core.store import SqliteEventStore
from pelorus_core.sync.office import OfficeVessel, create_app
from pelorus_core.sync.protocol import ChainHead, PushBatch, verify_segment
from pelorus_core.sync.ship import ChainDiverged, LinkDown, ShipSync, sync_until_done

from .conftest import IMO

SHIP_TOKEN = "ship-token"
OFFICE_TOKEN = "office-token"
OFFICE = {"Authorization": f"Bearer {OFFICE_TOKEN}"}
SHIP = {"Authorization": f"Bearer {SHIP_TOKEN}"}


class Flaky:
    """An httpx client whose link drops on chosen calls, before or after the
    office has handled the request."""

    def __init__(self, client: httpx.Client) -> None:
        self.client = client
        self.calls = 0
        self.drop_before: set[int] = set()
        self.drop_after: set[int] = set()

    def request(self, method, url, **kwargs):
        self.calls += 1
        if self.calls in self.drop_before:
            raise httpx.ConnectError("satcom link lost")
        resp = self.client.request(method, url, **kwargs)
        if self.calls in self.drop_after:
            raise httpx.ReadError("satcom link lost before the answer arrived")
        return resp


@pytest.fixture
def office_client(tmp_path, clock):
    app = create_app(tmp_path / "office", {IMO: SHIP_TOKEN}, OFFICE_TOKEN, clock=clock)
    with TestClient(app) as client:
        yield client


@pytest.fixture
def link(office_client) -> Flaky:
    return Flaky(office_client)


@pytest.fixture
def ship_sync(store, link, tmp_path):
    s = ShipSync(store, link, IMO, SHIP_TOKEN, cursor_path=str(tmp_path / "sync.sqlite"), batch_size=2)
    yield s
    s.close()


@pytest.fixture
def signed_entry(logbook, make_entry, second_officer):
    entry = make_entry(course=270, speed=11.4)
    logbook.create(entry, "2O-ALTUN")
    logbook.approve(entry.entry_id, second_officer)
    logbook.sign(entry.entry_id, second_officer)
    return entry


def mirror_head(office_client) -> dict:
    return office_client.get(f"/v1/vessels/{IMO}/status", headers=OFFICE).json()["ship_head"]


def office_correct(office_client, entry_id, field="fields.course", value=275, reason="Course per ECDIS track"):
    return office_client.post(
        f"/v1/vessels/{IMO}/corrections",
        headers=OFFICE,
        json={"entry_id": str(entry_id), "field": field, "amended_value": value, "reason": reason, "author_id": "DPA"},
    )


def ship_head(store) -> dict:
    seq, h = store.head()
    return {"sequence": seq, "hash": h}


# --- ship -> office ------------------------------------------------------------


def test_push_mirrors_the_ship_chain(store, ship_sync, office_client, signed_entry):
    report = ship_sync.run()
    assert report.pushed == 3
    assert mirror_head(office_client) == ship_head(store)
    office_state = office_client.get(f"/v1/vessels/{IMO}/entries/{signed_entry.entry_id}", headers=OFFICE).json()
    assert office_state["status"] == "signed"


def test_mirror_is_a_valid_chain_and_identical(store, ship_sync, office_client, tmp_path, signed_entry):
    ship_sync.run()
    v = OfficeVessel(tmp_path / "office" / IMO, IMO)
    assert verify_chain(v.ship_events()) == 3
    assert v.ship_events() == list(store.read_all())
    v.close()


def test_second_round_sends_nothing(ship_sync, signed_entry):
    ship_sync.run()
    assert ship_sync.run().pushed == 0


def test_dropped_link_mid_push_resumes(store, logbook, make_entry, ship_sync, link, office_client):
    for course in (90, 180, 270):
        logbook.create(make_entry(course=course), "2O-ALTUN")
    # calls: 1 GET office-events, 2 GET head, 3 POST batch (2 events), 4 POST batch -> link drops
    link.drop_before = {4}
    with pytest.raises(LinkDown):
        ship_sync.run()
    assert mirror_head(office_client)["sequence"] == 2
    report = ship_sync.run()
    assert report.pushed == 1
    assert mirror_head(office_client) == ship_head(store)


def test_lost_ack_is_not_a_duplicate(store, logbook, make_entry, ship_sync, link, office_client):
    for course in (90, 180, 270):
        logbook.create(make_entry(course=course), "2O-ALTUN")
    link.drop_after = {3}  # office stored the first batch, the ship never heard back
    with pytest.raises(LinkDown):
        ship_sync.run()
    assert mirror_head(office_client)["sequence"] == 2
    assert ship_sync.run().pushed == 1
    assert mirror_head(office_client) == ship_head(store)


def test_resent_overlap_is_accepted_if_identical(store, ship_sync, office_client, signed_entry):
    ship_sync.run()
    events = list(store.read_all())
    batch = PushBatch(after=ChainHead.genesis(), events=tuple(events))
    resp = office_client.post(f"/v1/vessels/{IMO}/ship-chain", headers=SHIP, json=batch.model_dump(mode="json"))
    assert resp.status_code == 200
    assert resp.json() == ship_head(store)


def test_tampered_batch_is_refused(store, office_client, signed_entry):
    events = [e.model_dump(mode="json") for e in store.read_all()]
    events[1]["actor_id"] = "SOMEONE-ELSE"
    body = {"after": ChainHead.genesis().model_dump(), "events": events}
    resp = office_client.post(f"/v1/vessels/{IMO}/ship-chain", headers=SHIP, json=body)
    assert resp.status_code == 422
    assert "hash mismatch at sequence 2" in resp.json()["detail"]["message"]
    assert mirror_head(office_client)["sequence"] == 0  # all or nothing


def test_batch_with_gap_is_refused(store, office_client, signed_entry):
    events = list(store.read_all())
    batch = PushBatch(after=ChainHead(sequence=1, hash=events[0].hash), events=tuple(events[1:]))
    resp = office_client.post(f"/v1/vessels/{IMO}/ship-chain", headers=SHIP, json=batch.model_dump(mode="json"))
    assert resp.status_code == 409
    assert resp.json()["detail"]["error"] == "gap"


def test_other_ship_history_is_diverged(tmp_path, clock, make_entry, ship_sync, link, signed_entry):
    ship_sync.run()
    # The ship's database is replaced by one with a different history (e.g. a
    # wrong backup restored). The office must not accept it as a continuation.
    other = SqliteEventStore(str(tmp_path / "other.sqlite"))
    other_book = Logbook(other, IMO, device_id="bridge-pc-1", clock=clock)
    for course in (1, 2, 3, 4):
        other_book.create(make_entry(course=course), "2O-ALTUN")
    impostor = ShipSync(other, link, IMO, SHIP_TOKEN)
    with pytest.raises(ChainDiverged):
        impostor.run()
    other.close()


def test_auth(office_client, signed_entry):
    assert office_client.get(f"/v1/vessels/{IMO}/ship-chain/head").status_code == 401
    bad = {"Authorization": "Bearer nope"}
    assert office_client.get(f"/v1/vessels/{IMO}/ship-chain/head", headers=bad).status_code == 403
    assert office_client.get("/v1/vessels/1234567/ship-chain/head", headers=SHIP).status_code == 404
    # A ship token cannot write office corrections.
    resp = office_client.post(
        f"/v1/vessels/{IMO}/corrections",
        headers=SHIP,
        json={"entry_id": str(uuid4()), "field": "remarks", "amended_value": "x", "reason": "xyz", "author_id": "x"},
    )
    assert resp.status_code == 403


# --- office -> ship ------------------------------------------------------------


def test_office_correction_reaches_the_ship_as_separate_revision(
    store, logbook, ship_sync, office_client, signed_entry
):
    ship_sync.run()
    resp = office_correct(office_client, signed_entry.entry_id)
    assert resp.status_code == 201
    office_event_id = resp.json()["event_id"]

    report = ship_sync.run()
    assert report.applied == 1
    state = logbook.state(signed_entry.entry_id)
    assert state.status is EntryStatus.SIGNED  # still locked, ship values untouched
    assert state.current.fields["course"].value == 270
    assert [c.amended_value for c in state.office_revisions] == [275]
    last = list(store.read_all())[-1]
    assert str(last.event_id) == office_event_id and last.origin is Origin.OFFICE
    # The same round pushed it back: the office sees it in the ship chain.
    assert report.pushed == 1
    assert mirror_head(office_client) == ship_head(store)
    status = office_client.get(f"/v1/vessels/{IMO}/status", headers=OFFICE).json()
    assert status["office_acked_through"] == 1 and status["rejected"] == []


def test_ship_record_wins_on_conflict(store, logbook, ship_sync, office_client, signed_entry):
    ship_sync.run()
    assert office_correct(office_client, signed_entry.entry_id, value=275).status_code == 201
    # Meanwhile on board the officer corrects the same field.
    logbook.correct(signed_entry.entry_id, "fields.course", 272, "Typo, course was 272", "2O-ALTUN")

    ship_sync.run()
    state = logbook.state(signed_entry.entry_id)
    assert state.current.fields["course"].value == 272
    assert state.revision == 2
    assert [c.original_value for c in state.office_revisions] == [270]  # what the office was looking at
    assert verify_chain(store.read_all()) == 5


def test_ship_rejects_office_correction_it_cannot_accept(
    store, logbook, make_entry, second_officer, ship_sync, office_client
):
    entry = make_entry(course=270)
    logbook.create(entry, "2O-ALTUN")
    ship_sync.run()
    assert office_correct(office_client, entry.entry_id).status_code == 201
    logbook.dismiss(entry.entry_id, second_officer, "Duplicate of the 0400 line")

    report = ship_sync.run()
    assert report.applied == 0
    assert [r.reason for r in report.rejected] == ["entry was dismissed"]
    assert not any(e.origin is Origin.OFFICE for e in store.read_all())
    status = office_client.get(f"/v1/vessels/{IMO}/status", headers=OFFICE).json()
    assert status["office_acked_through"] == 1
    assert status["rejected"][0]["reason"] == "entry was dismissed"
    assert ship_sync.run().rejected == []  # not pulled again


def test_lost_pull_ack_does_not_duplicate(store, ship_sync, link, office_client, signed_entry):
    ship_sync.run()
    office_correct(office_client, signed_entry.entry_id)
    link.drop_before = {link.calls + 2}  # 1 GET office-events, 2 POST ack -> link drops
    with pytest.raises(LinkDown):
        ship_sync.run()
    assert ship_sync.office_cursor().sequence == 0
    report = ship_sync.run()
    assert report.applied == 1  # already in the ship chain, counted as applied, not appended again
    office_events = [e for e in store.read_all() if e.origin is Origin.OFFICE]
    assert len(office_events) == 1
    assert ship_sync.office_cursor().sequence == 1


def test_lost_cursor_file_changes_nothing(store, link, office_client, tmp_path, signed_entry):
    first = ShipSync(store, link, IMO, SHIP_TOKEN)
    first.run()
    office_correct(office_client, signed_entry.entry_id)
    first.run()
    first.close()
    before = list(store.read_all())
    fresh = ShipSync(store, link, IMO, SHIP_TOKEN)  # cursor starts again from the office genesis
    report = fresh.run()
    assert report.pushed == 0
    assert list(store.read_all()) == before
    fresh.close()


def test_office_cannot_correct_an_entry_it_has_not_received(office_client):
    assert office_correct(office_client, uuid4()).status_code == 404


def test_office_correction_must_change_something(ship_sync, office_client, signed_entry):
    ship_sync.run()
    resp = office_correct(office_client, signed_entry.entry_id, value=270)
    assert resp.status_code == 409


def test_office_events_carry_office_origin(ship_sync, office_client, signed_entry):
    ship_sync.run()
    office_correct(office_client, signed_entry.entry_id)
    page = office_client.get(f"/v1/vessels/{IMO}/office-events", headers=SHIP).json()
    assert [e["origin"] for e in page["events"]] == ["office"]
    assert isinstance(LogCorrectionRequested.model_validate(page["events"][0]["payload"]), LogCorrectionRequested)


# --- helpers -------------------------------------------------------------------


def test_verify_segment_detects_a_broken_link(store, signed_entry):
    events = list(store.read_all())
    assert verify_segment(events[1:], ChainHead(sequence=1, hash=events[0].hash)).sequence == 3
    with pytest.raises(ChainError, match="broken link"):
        verify_segment(events[1:], ChainHead(sequence=1, hash="f" * 64))


def test_sync_until_done_backs_off_while_the_link_is_down(ship_sync, link, signed_entry):
    link.drop_before = {1, 2}
    waits: list[float] = []
    report = sync_until_done(ship_sync, attempts=4, first_delay_s=2.0, sleep=waits.append)
    assert waits == [2.0, 4.0]
    assert report.pushed == 3


def test_sync_until_done_gives_up(ship_sync, link):
    link.drop_before = set(range(1, 10))
    with pytest.raises(LinkDown):
        sync_until_done(ship_sync, attempts=3, sleep=lambda _: None)


def test_master_countersignature_reaches_the_office_mirror(
    store, logbook, ship_sync, office_client, tmp_path, signed_entry
):
    from datetime import date

    from pelorus_core.auth import AuthService, CrewDirectory, PinHasher
    from pelorus_core.countersign import CountersignService
    from pelorus_core.events import PageCountersigned
    from pelorus_core.models import Book

    from .test_auth import MASTER, PINS

    directory = CrewDirectory(str(tmp_path / "crew.sqlite"))
    auth = AuthService(directory, PinHasher(time_cost=1, memory_cost_kib=8, parallelism=1))
    auth.enrol(MASTER, PINS[MASTER.user_id], None)
    service = CountersignService(logbook, auth)
    page = service.page(Book.DECK, date(2026, 10, 7))
    seen = [(e.entry_id, e.revision) for e in page.entries]
    assert service.countersign(
        Book.DECK, date(2026, 10, 7), 0, MASTER.user_id, PINS[MASTER.user_id], seen
    ).countersigned
    directory.close()

    assert ship_sync.run().pushed == 4
    v = OfficeVessel(tmp_path / "office" / IMO, IMO)
    mirrored = v.ship_events()
    assert verify_chain(mirrored) == 4 and mirrored == list(store.read_all())
    assert isinstance(mirrored[-1].payload, PageCountersigned)
    v.close()
    assert ship_sync.run().pushed == 0  # event_id idempotency: nothing sent twice
