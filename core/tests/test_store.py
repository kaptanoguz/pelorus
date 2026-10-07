import sqlite3
from uuid import uuid4

import pytest

from pelorus_core.events import LogCreated, NewEvent
from pelorus_core.hashing import ChainError, verify_chain
from pelorus_core.models import Origin
from pelorus_core.store import ConcurrencyError, IdempotencyConflict, SqliteEventStore

from .conftest import IMO


def new_event(entry, clock, event_id=None):
    return NewEvent(
        event_id=event_id or uuid4(),
        stream_id=entry.entry_id,
        vessel_imo=IMO,
        actor_id="2O-ALTUN",
        device_id="bridge-pc-1",
        origin=Origin.SHIP,
        recorded_at=clock(),
        payload=LogCreated(entry=entry),
    )


def test_update_and_delete_are_refused(store, make_entry, clock):
    store.append(new_event(make_entry(course=270), clock), 0)
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        store._db.execute("UPDATE events SET body = '{}'")
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        store._db.execute("DELETE FROM events")


def test_replay_is_idempotent(store, make_entry, clock):
    ev = new_event(make_entry(course=270), clock)
    first = store.append(ev, 0)
    again = store.append(ev, 0)
    assert again == first
    assert len(list(store.read_all())) == 1


def test_reused_event_id_with_other_content_conflicts(store, make_entry, clock):
    ev = new_event(make_entry(course=270), clock)
    store.append(ev, 0)
    with pytest.raises(IdempotencyConflict):
        store.append(new_event(make_entry(course=90), clock, event_id=ev.event_id), 0)


def test_optimistic_concurrency(store, make_entry, clock):
    entry = make_entry(course=270)
    store.append(new_event(entry, clock), 0)
    with pytest.raises(ConcurrencyError):
        store.append(new_event(entry, clock), 0)


def test_batch_is_all_or_nothing(store, make_entry, clock):
    a, b = make_entry(course=1), make_entry(course=2)
    with pytest.raises(ConcurrencyError):
        store.append_batch([(new_event(a, clock), 0), (new_event(b, clock), 5)])
    assert list(store.read_all()) == []


def test_chain_verifies_and_survives_reopen(tmp_path, make_entry, clock):
    path = str(tmp_path / "ship.sqlite")
    s = SqliteEventStore(path)
    for i in range(5):
        s.append(new_event(make_entry(course=i), clock), 0)
    s.close()
    s = SqliteEventStore(path)
    assert verify_chain(s.read_all()) == 5
    s.close()


def test_tampering_breaks_the_chain(store, make_entry, clock):
    for i in range(3):
        store.append(new_event(make_entry(course=i), clock), 0)
    events = list(store.read_all())
    forged_entry = events[1].payload.entry.model_copy(update={"remarks": "forged"})
    events[1] = events[1].model_copy(update={"payload": LogCreated(entry=forged_entry)})
    with pytest.raises(ChainError, match="hash mismatch at sequence 2"):
        verify_chain(events)
    with pytest.raises(ChainError, match="sequence gap"):
        verify_chain([events[0], events[2]])


def test_genesis_and_busy_timeout(store, make_entry, clock):
    first = store.append(new_event(make_entry(course=1), clock), 0)
    assert first.sequence == 1 and first.prev_hash == "0" * 64
    assert store._db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert store._db.execute("PRAGMA busy_timeout").fetchone()[0] == 5000


def test_chain_detects_reordered_events(store, make_entry, clock):
    for i in range(3):
        store.append(new_event(make_entry(course=i), clock), 0)
    a, b, c = store.read_all()
    swapped = [a, c.model_copy(update={"sequence": 2}), b.model_copy(update={"sequence": 3})]
    with pytest.raises(ChainError, match="broken link at sequence 2"):
        verify_chain(swapped)
