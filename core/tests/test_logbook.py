import pytest

from pelorus_core.logbook import Logbook, NotAuthorized
from pelorus_core.models import Origin
from pelorus_core.projection import EntryStatus, InvalidTransition


def test_pending_approve_sign(logbook, make_entry, second_officer):
    e = make_entry(course=270)
    assert logbook.create(e, "2O-ALTUN").status is EntryStatus.PENDING
    assert [s.current.entry_id for s in logbook.pending_queue()] == [e.entry_id]
    assert logbook.approve(e.entry_id, second_officer).status is EntryStatus.APPROVED
    assert logbook.pending_queue() == []
    signed = logbook.sign(e.entry_id, second_officer)
    assert signed.status is EntryStatus.SIGNED and signed.locked
    assert signed.signatures[0].revision == 1


def test_cannot_sign_unread_draft(logbook, make_entry, second_officer):
    e = make_entry(course=270)
    logbook.create(e, "voice-note")
    with pytest.raises(InvalidTransition, match="cannot sign a pending"):
        logbook.sign(e.entry_id, second_officer)


def test_rank_policy(logbook, make_entry, second_officer, chief_engineer):
    e = make_entry(course=270)
    logbook.create(e, "2O-ALTUN")
    logbook.approve(e.entry_id, second_officer)
    with pytest.raises(NotAuthorized):
        logbook.sign(e.entry_id, chief_engineer)


def test_correction_after_signing_keeps_history(logbook, make_entry, second_officer):
    e = make_entry(course=270)
    logbook.create(e, "2O-ALTUN")
    logbook.approve(e.entry_id, second_officer)
    logbook.sign(e.entry_id, second_officer)

    amended = logbook.correct(e.entry_id, "fields.course", 272, "Misread gyro repeater", "2O-ALTUN")
    assert amended.status is EntryStatus.AMENDED and amended.revision == 2
    c = amended.corrections[0]
    assert (c.original_value, c.amended_value, c.author_id) == (270, 272, "2O-ALTUN")
    assert amended.revisions[0].fields["course"].value == 270  # original stays readable
    assert amended.current.fields["course"].source == "officer"

    resigned = logbook.sign(e.entry_id, second_officer)
    assert resigned.status is EntryStatus.SIGNED
    assert resigned.signatures[1].prev_sign_hash == resigned.signatures[0].sign_hash
    assert resigned.signatures[1].sign_hash != resigned.signatures[0].sign_hash


def test_correct_top_level_time(logbook, make_entry, second_officer):
    e = make_entry(course=270)
    logbook.create(e, "2O-ALTUN")
    s = logbook.correct(e.entry_id, "occurred_at", "2026-10-07T04:05:00Z", "Logged at wrong minute", "2O-ALTUN")
    assert s.corrections[0].original_value == "2026-10-07T04:00:00Z"
    assert s.current.occurred_at.minute == 5


def test_office_correction_is_separate_revision(store, logbook, make_entry, second_officer, clock):
    e = make_entry(course=270)
    logbook.create(e, "2O-ALTUN")
    logbook.approve(e.entry_id, second_officer)
    logbook.sign(e.entry_id, second_officer)

    office = Logbook(store, logbook.vessel_imo, device_id="office-1", origin=Origin.OFFICE, clock=clock)
    s = office.correct(e.entry_id, "fields.course", 275, "Office track replay shows 275", "SUPT-DEMIR")
    assert s.status is EntryStatus.SIGNED  # ship record wins
    assert s.current.fields["course"].value == 270
    assert s.office_revisions[0].amended_value == 275
    with pytest.raises(NotAuthorized):
        office.sign(e.entry_id, second_officer)


def test_dismissed_draft_stays_on_record(logbook, make_entry, second_officer):
    e = make_entry(course=270)
    logbook.create(e, "voice-note")
    s = logbook.dismiss(e.entry_id, second_officer, "Voice transcript wrong, rewritten by hand")
    assert s.status is EntryStatus.DISMISSED and s.locked
    with pytest.raises(InvalidTransition):
        logbook.approve(e.entry_id, second_officer)
    assert logbook.entries(EntryStatus.DISMISSED)[0].dismissed_reason


def test_send_back_returns_an_approved_line_to_pending(logbook, make_entry, second_officer):
    e = make_entry(course=270)
    logbook.create(e, "2O-ALTUN")
    logbook.approve(e.entry_id, second_officer)
    s = logbook.send_back(e.entry_id, second_officer, "Course does not match the log")
    assert s.status is EntryStatus.PENDING and s.approved_by is None
    assert s.sent_back_reason == "Course does not match the log" and not s.locked
    with pytest.raises(InvalidTransition):
        logbook.sign(e.entry_id, second_officer)
    s = logbook.approve(e.entry_id, second_officer)
    assert s.status is EntryStatus.APPROVED and s.sent_back_reason is None
    # An approved line can also be terminated.
    assert logbook.dismiss(e.entry_id, second_officer, "Wrong vessel").status is EntryStatus.DISMISSED


def test_signed_entry_cannot_be_sent_back(logbook, make_entry, second_officer):
    e = make_entry(course=270)
    logbook.create(e, "2O-ALTUN")
    logbook.approve(e.entry_id, second_officer)
    logbook.sign(e.entry_id, second_officer)
    with pytest.raises(InvalidTransition):
        logbook.send_back(e.entry_id, second_officer, "too late")


def test_signed_entry_cannot_be_dismissed(logbook, make_entry, second_officer):
    e = make_entry(course=270)
    logbook.create(e, "2O-ALTUN")
    logbook.approve(e.entry_id, second_officer)
    logbook.sign(e.entry_id, second_officer)
    with pytest.raises(InvalidTransition):
        logbook.dismiss(e.entry_id, second_officer, "trying to delete")


def test_state_rebuilds_from_disk(tmp_path, make_entry, second_officer, clock):
    from pelorus_core.store import SqliteEventStore

    path = str(tmp_path / "ship.sqlite")
    lb = Logbook(SqliteEventStore(path), "9876543", "bridge-pc-1", clock=clock)
    e = make_entry(course=270)
    lb.create(e, "2O-ALTUN")
    lb.approve(e.entry_id, second_officer)
    before = lb.sign(e.entry_id, second_officer)
    lb.store.close()

    reopened = Logbook(SqliteEventStore(path), "9876543", "bridge-pc-1", clock=clock)
    assert reopened.state(e.entry_id) == before
