"""Append-only event store on SQLite.

SQLite is the ship-local database: zero configuration, one file to back up.
UPDATE and DELETE on the events table are refused by triggers, so even a
direct SQL client cannot rewrite history without breaking the database's
own rules (and the hash chain would still show it).
"""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator, Sequence
from uuid import UUID

from .events import GENESIS_HASH, EventEnvelope, NewEvent
from .hashing import envelope_hash, verify_chain

_SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    sequence       INTEGER PRIMARY KEY,
    event_id       TEXT NOT NULL UNIQUE,
    stream_id      TEXT NOT NULL,
    stream_version INTEGER NOT NULL,
    event_type     TEXT NOT NULL,
    hash           TEXT NOT NULL UNIQUE,
    body           TEXT NOT NULL,
    UNIQUE (stream_id, stream_version)
);
CREATE INDEX IF NOT EXISTS events_stream ON events (stream_id, stream_version);
CREATE INDEX IF NOT EXISTS events_type ON events (event_type);
CREATE TRIGGER IF NOT EXISTS events_no_update BEFORE UPDATE ON events
BEGIN SELECT RAISE(ABORT, 'events are append-only'); END;
CREATE TRIGGER IF NOT EXISTS events_no_delete BEFORE DELETE ON events
BEGIN SELECT RAISE(ABORT, 'events are append-only'); END;
"""


_READ_BATCH = 1000


class ConcurrencyError(Exception):
    """The stream moved on since the writer read it."""


class IdempotencyConflict(Exception):
    """An event_id was reused for a different event."""


class SqliteEventStore:
    def __init__(self, path: str = ":memory:") -> None:
        self._db = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA busy_timeout=5000")  # bridge and engine room may write at the same moment
        self._db.execute("PRAGMA synchronous=FULL")
        self._db.executescript(_SCHEMA)
        # One connection serves every request thread. Reads share the writer's lock: an unlocked read on the
        # same connection sees a half-written transaction, or fails, while another thread appends.
        self._lock = threading.RLock()

    def close(self) -> None:
        self._db.close()

    def backup(self, dest: str) -> None:
        """A consistent copy of the whole ship database file (record, crew, settings) while it is in use."""
        with self._lock:
            target = sqlite3.connect(dest)
            try:
                self._db.backup(target)
            finally:
                target.close()

    def restore(self, envelopes: Sequence[EventEnvelope]) -> int:
        """Load an already sealed chain (e.g. the office mirror) into an EMPTY store, all or nothing.

        The chain is checked end to end first; a store that holds any event refuses, so a restore can never
        mix two histories. Returns the number of events written."""
        verify_chain(envelopes)
        with self._lock:
            if self.head()[0]:
                raise ValueError("restore needs an empty event store")
            self._db.execute("BEGIN IMMEDIATE")
            try:
                for env in envelopes:
                    self._db.execute(
                        "INSERT INTO events (sequence, event_id, stream_id, stream_version, event_type, hash, body)"
                        " VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (
                            env.sequence,
                            str(env.event_id),
                            str(env.stream_id),
                            env.stream_version,
                            env.payload.event_type,
                            env.hash,
                            env.model_dump_json(),
                        ),
                    )
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
        return len(envelopes)

    def append(self, new: NewEvent, expected_version: int) -> EventEnvelope:
        """Seal and append one event.

        ``expected_version`` is the stream version the writer based its
        decision on (0 for a new stream). Re-appending an event_id that is
        already stored with the same content returns the stored envelope.
        """
        return self.append_batch([(new, expected_version)])[0]

    def append_batch(self, batch: Sequence[tuple[NewEvent, int]]) -> list[EventEnvelope]:
        """Append several events in one transaction: all are stored or none."""
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                out = [self._append_one(new, expected) for new, expected in batch]
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
            return out

    def _append_one(self, new: NewEvent, expected_version: int) -> EventEnvelope:
        existing = self._by_event_id(new.event_id)
        if existing is not None:
            if _same_event(existing, new):
                return existing
            raise IdempotencyConflict(str(new.event_id))

        current = self.stream_version(new.stream_id)
        if current != expected_version:
            raise ConcurrencyError(f"stream {new.stream_id} at v{current}, expected v{expected_version}")

        last_sequence, prev_hash = self.head()
        sequence = last_sequence + 1

        body = new.model_dump(mode="json")
        body.update(sequence=sequence, stream_version=current + 1, prev_hash=prev_hash)
        body["hash"] = envelope_hash(body)
        env = EventEnvelope.model_validate(body)
        self._db.execute(
            "INSERT INTO events (sequence, event_id, stream_id, stream_version, event_type, hash, body)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                env.sequence,
                str(env.event_id),
                str(env.stream_id),
                env.stream_version,
                env.payload.event_type,
                env.hash,
                env.model_dump_json(),
            ),
        )
        return env

    def head(self) -> tuple[int, str]:
        """Sequence and hash of the last event; (0, genesis hash) when empty."""
        with self._lock:
            row = self._db.execute("SELECT sequence, hash FROM events ORDER BY sequence DESC LIMIT 1").fetchone()
        return (row[0], row[1]) if row else (0, GENESIS_HASH)

    def stream_version(self, stream_id: UUID) -> int:
        with self._lock:
            row = self._db.execute(
                "SELECT COALESCE(MAX(stream_version), 0) FROM events WHERE stream_id = ?", (str(stream_id),)
            ).fetchone()
        return row[0]

    def read_stream(self, stream_id: UUID) -> list[EventEnvelope]:
        with self._lock:
            rows = self._db.execute(
                "SELECT body FROM events WHERE stream_id = ? ORDER BY stream_version", (str(stream_id),)
            ).fetchall()
        return [EventEnvelope.model_validate_json(r[0]) for r in rows]

    def read_all(self, after_sequence: int = 0) -> Iterator[EventEnvelope]:
        # Read in batches, each under the lock, so a long export never holds up the writer or sees half a write.
        last = after_sequence
        while True:
            with self._lock:
                rows = self._db.execute(
                    "SELECT sequence, body FROM events WHERE sequence > ? ORDER BY sequence LIMIT ?",
                    (last, _READ_BATCH),
                ).fetchall()
            for _, body in rows:
                yield EventEnvelope.model_validate_json(body)
            if len(rows) < _READ_BATCH:
                return
            last = rows[-1][0]

    def stream_ids(self, first_event_type: str) -> list[UUID]:
        with self._lock:
            rows = self._db.execute(
                "SELECT stream_id FROM events WHERE stream_version = 1 AND event_type = ? ORDER BY sequence",
                (first_event_type,),
            ).fetchall()
        return [UUID(r[0]) for r in rows]

    def _by_event_id(self, event_id: UUID) -> EventEnvelope | None:
        with self._lock:
            row = self._db.execute("SELECT body FROM events WHERE event_id = ?", (str(event_id),)).fetchone()
        return EventEnvelope.model_validate_json(row[0]) if row else None


def _same_event(env: EventEnvelope, new: NewEvent) -> bool:
    stored = env.model_dump(mode="json", include=set(NewEvent.model_fields))
    return stored == new.model_dump(mode="json")
