from datetime import UTC, date, datetime, timedelta, timezone
from uuid import uuid4

import pytest

from pelorus_core.events import LogApproved
from pelorus_core.hashing import verify_chain
from pelorus_core.marpol import MARPOL_CODES
from pelorus_core.models import Book, FieldValue, SourceKind
from pelorus_core.validation import IssueCode, Severity, ValidationFailed, ValidationService

from .conftest import IMO
from .test_auth import PINS
from .test_ship_app import OOW, approve, client, services, sign  # noqa: F401

T0 = datetime(2026, 10, 7, 4, 0, tzinfo=UTC)


def fv(value, unit=None):
    return FieldValue(value=value, unit=unit, source=SourceKind.OFFICER)


@pytest.fixture
def validation(logbook, clock):
    clock.now = T0 + timedelta(hours=12)  # the lines below are all in the past
    return ValidationService(logbook)


@pytest.fixture
def deck(logbook, make_entry):
    def _make(at: datetime, **fields: FieldValue):
        e = make_entry(Book.DECK).model_copy(update={"occurred_at": at, "fields": fields})
        logbook.create(e, "2O-ALTUN")
        return e.entry_id

    return _make


@pytest.fixture
def marpol(logbook, snapshot):
    def _make(book: Book, code: str, at: datetime = T0, **fields: FieldValue):
        e = MARPOL_CODES.get(book, code).draft(
            entry_id=uuid4(), vessel_imo=IMO, occurred_at=at, author_id="CE-KAYA", nmea_snapshot=snapshot, fields=fields
        )
        logbook.create(e, "CE-KAYA")
        return e.entry_id

    return _make


def codes(report):
    return [(i.severity, i.code) for i in report.issues]


# --- chronology -------------------------------------------------------------------


def test_entry_older_than_last_approved_is_a_warning_not_an_error(validation, deck, logbook, second_officer):
    later = deck(T0 + timedelta(hours=2))
    logbook.approve(later, second_officer)
    late = deck(T0 + timedelta(hours=1))

    report = validation.check(late)
    assert report.ok
    assert codes(report) == [(Severity.WARNING, IssueCode.CHRONOLOGY)]
    assert report.issues[0].message.startswith("Chronological error")


def test_pending_drafts_and_other_books_do_not_count(validation, deck, marpol, logbook, chief_engineer):
    deck(T0 + timedelta(hours=3))  # pending, not approved
    orb = marpol(
        Book.ORB_PART_I,
        "C12.3",
        at=T0 + timedelta(hours=3),
        from_tanks=fv("Sludge tank"),
        quantity_m3=fv(1.5, "m3"),
        retained_m3=fv(0.7, "m3"),
        operation_h=fv(4.0, "h"),
    )
    logbook.approve(orb, chief_engineer)
    assert validation.check(deck(T0)).issues == ()


def test_late_entry_is_approved_with_a_reason_on_record(validation, deck, logbook, second_officer, store):
    logbook.approve(deck(T0 + timedelta(hours=2)), second_officer)
    late = deck(T0 + timedelta(hours=1))

    with pytest.raises(ValidationFailed) as e:
        validation.require(late, "approve")
    assert e.value.acknowledgement_required
    with pytest.raises(ValidationFailed):
        validation.require(late, "approve", "   ")

    validation.require(late, "approve", "Course alteration written after the pilot left")
    state = logbook.approve(late, second_officer, "Course alteration written after the pilot left")
    assert state.late_entry_reason == "Course alteration written after the pilot left"
    assert validation.check(late).late_entry_reason == state.late_entry_reason
    validation.require(late, "sign")  # acknowledged at approval
    assert verify_chain(store.read_all()) > 0


def test_approval_without_reason_keeps_the_old_event_shape():
    ev = LogApproved(entry_id=uuid4(), revision=1, approved_by="2O", approved_at=T0)
    assert "late_entry_reason" not in ev.model_dump(mode="json")


def test_future_time_is_an_error(validation, deck):
    report = validation.check(deck(T0 + timedelta(hours=20)))
    assert (Severity.ERROR, IssueCode.FUTURE_TIME) in codes(report)


# --- limits and mandatory items ---------------------------------------------------


def test_negative_volume_in_a_free_book_is_an_error(validation, deck):
    report = validation.check(deck(T0, fw_produced=fv(-3.0, "t"), rpm=fv(-40, "rpm")))
    assert codes(report) == [(Severity.ERROR, IssueCode.NEGATIVE_QUANTITY)]
    assert report.issues[0].field == "fw_produced"
    with pytest.raises(ValidationFailed) as e:
        validation.require(report.entry_id, "sign")
    assert not e.value.acknowledgement_required


def test_missing_mandatory_item_names_the_orb_item(validation, marpol):
    entry_id = marpol(
        Book.ORB_PART_I, "C12.3", from_tanks=fv("Sludge tank"), quantity_m3=fv(1.5, "m3"), retained_m3=fv(0.7, "m3")
    )
    report = validation.check(entry_id)
    assert codes(report) == [(Severity.ERROR, IssueCode.MISSING_ITEM)]
    issue = report.issues[0]
    assert issue.message == "Missing mandatory item C 12.3 (Total time of incinerator operation)"
    assert (issue.field, issue.item) == ("operation_h", "12.3")


def test_linked_items_come_from_the_table(validation, marpol):
    # ORB I code A: cleaning start/end time and position are filled together.
    entry_id = marpol(
        Book.ORB_PART_I,
        "A",
        tanks=fv("2P FO tank"),
        cleaned_since_oil=fv(True),
        cleaning_start_time=fv("2026-10-07T03:00:00+00:00"),
    )
    linked = [i for i in validation.check(entry_id).issues if i.code is IssueCode.LINKED_ITEMS]
    assert {i.field for i in linked} == {"cleaning_start_position", "cleaning_end_time", "cleaning_end_position"}
    assert all(i.item == "3.1" for i in linked)


def test_garbage_discharge_inside_distance_is_an_error(validation, marpol):
    entry_id = marpol(
        Book.GARBAGE,
        "DISCHARGE_SEA",
        category=fv("G"),
        position=fv("36°12.4'N 029°05.1'E"),
        amount_m3=fv(0.4, "m3"),
        distance_land_nm=fv(60.0, "nm"),
        en_route=fv(True),
        special_area=fv("none"),
    )
    report = validation.check(entry_id)
    assert codes(report) == [(Severity.ERROR, IssueCode.OPERATION_RULE)]
    assert "nm from nearest land" in report.issues[0].message


# --- missing watches --------------------------------------------------------------


def test_missing_watches_for_a_ship_day(validation, deck, clock):
    tz = timezone(timedelta(hours=3))
    for h in (1, 5, 9, 13, 17):  # nothing in 20-24
        deck(datetime(2026, 10, 7, h, 0, tzinfo=tz))
    clock.now = datetime(2026, 10, 8, 0, 30, tzinfo=tz)
    missing = validation.missing_watches(date(2026, 10, 7), 180, books=[Book.DECK])
    assert [(m.book, m.watch) for m in missing] == [(Book.DECK, "20-24")]
    # Watches not over yet are not listed.
    clock.now = datetime(2026, 10, 7, 10, 0, tzinfo=tz)
    assert validation.missing_watches(date(2026, 10, 7), 180, books=[Book.DECK]) == []


# --- HTTP -------------------------------------------------------------------------


def test_approve_answers_422_until_the_late_entry_has_a_reason(client, validation, deck, logbook, second_officer):  # noqa: F811
    logbook.approve(deck(T0 + timedelta(hours=2)), second_officer)
    late = str(deck(T0 + timedelta(hours=1)))

    r = approve(client, late)
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert detail["error"] == "acknowledgement_required"
    assert detail["issues"][0]["code"] == "chronology" and detail["issues"][0]["severity"] == "warning"

    r = client.post(
        f"/v1/entries/{late}/approve",
        json={"revision": 1, "officer_id": OOW.user_id, "late_entry_reason": "Written after the pilot left"},
    )
    assert r.status_code == 200 and r.json()["late_entry_reason"] == "Written after the pilot left"


def test_sign_is_blocked_before_the_pin_is_checked(client, validation, deck, logbook, second_officer):  # noqa: F811
    entry_id = deck(T0, ballast_m3=fv(-5.0, "m3"))
    logbook.approve(entry_id, second_officer)  # bypasses the HTTP check, as a pre-existing approval would

    r = sign(client, str(entry_id), pin="999999")
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert detail["error"] == "validation_failed"
    assert detail["issues"][0]["code"] == "negative_quantity"
    # No PIN attempt was spent: the right PIN still gets the same 422, not a lock.
    assert sign(client, str(entry_id), pin=PINS[OOW.user_id]).status_code == 422


def test_validate_endpoint_and_missing_watches(client, validation, deck):  # noqa: F811
    entry_id = deck(T0)
    r = client.post(f"/v1/entries/{entry_id}/validate")
    assert r.status_code == 200 and r.json()["issues"] == []
    assert client.post(f"/v1/entries/{uuid4()}/validate").status_code == 404

    r = client.get("/v1/validation/missing-watches", params={"date": "2026-10-06", "tz": 0, "book": "deck"})
    assert r.status_code == 200
    assert [m["watch"] for m in r.json()] == ["00-04", "04-08", "08-12", "12-16", "16-20", "20-24"]
