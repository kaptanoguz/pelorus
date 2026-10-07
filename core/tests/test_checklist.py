import pytest

from pelorus_core.checklist import ChecklistEngine, InvalidChecklistTransition, ItemStatus, RunStatus
from pelorus_core.hashing import verify_chain
from pelorus_core.models import NmeaSnapshot
from pelorus_core.projection import EntryStatus
from pelorus_core.store import ConcurrencyError


def test_trigger_item_drops_pending_entry(engine, logbook):
    run = engine.start("deck.pre_arrival", "2O-ALTUN")
    state, entry_id = engine.complete_item(run.run_id, "steering_gear_test", "2O-ALTUN", note="Both pumps OK")
    assert state.items["steering_gear_test"] is ItemStatus.DONE
    pending = logbook.pending_queue()
    assert [p.current.entry_id for p in pending] == [entry_id]
    entry = pending[0].current
    assert entry.entry_code == "STEERING_GEAR_TEST"
    assert entry.origin_ref.checklist_run_id == run.run_id
    assert entry.fields["latitude"].value == 40.9712
    assert entry.fields["latitude"].source == "nmea0183"
    assert "bridge-gps-1" in entry.fields["latitude"].source_ref
    assert entry.fields["result"].value == "Both pumps OK"
    assert entry.fields["result"].source == "checklist"
    assert entry.nmea_snapshot.status == "captured"


def test_non_trigger_item_writes_nothing(engine, logbook):
    run = engine.start("deck.pre_arrival", "2O-ALTUN")
    _, entry_id = engine.complete_item(run.run_id, "pilot_card", "2O-ALTUN")
    assert entry_id is None and logbook.pending_queue() == []


def test_completion_needs_required_items(engine):
    run = engine.start("deck.pre_arrival", "2O-ALTUN")
    engine.complete_item(run.run_id, "steering_gear_test", "2O-ALTUN")
    with pytest.raises(InvalidChecklistTransition, match="whistle_test, pilot_card"):
        engine.complete(run.run_id, "2O-ALTUN")


def test_full_run_then_officer_approves(engine, logbook, second_officer, store):
    run = engine.start("deck.pre_arrival", "2O-ALTUN")
    engine.complete_item(run.run_id, "steering_gear_test", "2O-ALTUN", note="OK")
    engine.complete_item(run.run_id, "whistle_test", "2O-ALTUN", note="OK")
    engine.complete_item(run.run_id, "pilot_card", "2O-ALTUN")
    engine.mark_not_applicable(run.run_id, "anchors_ready", "2O-ALTUN", reason="Berthing direct, no anchorage")
    state, completion_entry = engine.complete(run.run_id, "2O-ALTUN")
    assert state.status is RunStatus.COMPLETED
    assert len(logbook.pending_queue()) == 3

    comp = logbook.state(completion_entry).current
    assert comp.fields["checklist"].value == "deck.pre_arrival v1"
    assert comp.fields["sog"].unit == "kn"

    # "Approve" is the only thing the officer has to do to put it in the deck log.
    for p in logbook.pending_queue():
        logbook.approve(p.current.entry_id, second_officer)
        logbook.sign(p.current.entry_id, second_officer)
    assert logbook.pending_queue() == []
    assert len(logbook.entries(EntryStatus.SIGNED)) == 3
    assert verify_chain(store.read_all()) == len(list(store.read_all()))

    with pytest.raises(InvalidChecklistTransition, match="completed"):
        engine.complete_item(run.run_id, "anchors_ready", "2O-ALTUN")


def test_trigger_item_cannot_be_skipped(engine):
    run = engine.start("deck.pre_arrival", "2O-ALTUN")
    with pytest.raises(InvalidChecklistTransition, match="cannot be marked N/A"):
        engine.mark_not_applicable(run.run_id, "whistle_test", "2O-ALTUN", reason="no time")


def test_item_cannot_be_done_twice(engine):
    run = engine.start("deck.pre_arrival", "2O-ALTUN")
    engine.complete_item(run.run_id, "pilot_card", "2O-ALTUN")
    with pytest.raises(InvalidChecklistTransition, match="already done"):
        engine.complete_item(run.run_id, "pilot_card", "2O-ALTUN")


def test_no_gps_feed_is_on_record(logbook, pre_arrival):
    engine = ChecklistEngine(
        logbook, {pre_arrival.template_id: pre_arrival}, lambda: NmeaSnapshot.unavailable("GPS 1 no fix")
    )
    run = engine.start("deck.pre_arrival", "2O-ALTUN")
    _, entry_id = engine.complete_item(run.run_id, "steering_gear_test", "2O-ALTUN")
    entry = logbook.state(entry_id).current
    assert entry.fields["latitude"].value is None
    assert entry.fields["latitude"].source_ref == "unavailable: GPS 1 no fix"
    assert entry.nmea_snapshot.reason == "GPS 1 no fix"


def test_failed_log_write_rolls_back_item(engine, store, monkeypatch):
    run = engine.start("deck.pre_arrival", "2O-ALTUN")
    real = engine.logbook.prepare_create

    def stale(entry, actor_id):  # the log write fails inside the same transaction
        new, _ = real(entry, actor_id)
        return new, 99

    monkeypatch.setattr(engine.logbook, "prepare_create", stale)
    with pytest.raises(ConcurrencyError):
        engine.complete_item(run.run_id, "whistle_test", "2O-ALTUN")
    assert engine.run_state(run.run_id).items["whistle_test"] is ItemStatus.OPEN


def test_abandoned_run(engine):
    run = engine.start("deck.pre_arrival", "2O-ALTUN")
    s = engine.abandon(run.run_id, "2O-ALTUN", reason="Arrival cancelled, ordered to anchorage")
    assert s.status is RunStatus.ABANDONED
