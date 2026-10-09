"""Ship end of the sync: pull office revisions, push the ship chain.

One ``ShipSync.run()`` is one sync round, started whenever the link is up
(a timer, or the satcom link coming back). A dropped link mid-round loses
nothing:

- Push resumes from the office's mirror head, which is the acknowledgement.
- Pull resumes from the office cursor, which moves only after the office
  has received the ship's ack for the events up to it. Re-pulled events
  are already in the ship chain under the same ``event_id`` and are no-ops.

The cursor file holds nothing that is not recoverable: losing it means the
next round re-reads the office chain from the start and changes nothing.
"""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from itertools import islice
from typing import Any

import httpx

from ..auth.crew import CrewMember
from ..events import EventEnvelope, LogCorrectionRequested, NewEvent
from ..hashing import ChainError
from ..models import Origin
from ..projection import InvalidTransition, apply, fold
from ..store import ConcurrencyError, IdempotencyConflict, SqliteEventStore
from .protocol import MAX_BATCH, ChainHead, OfficeAck, OfficeEventsPage, PushBatch, Rejection, verify_segment


class SyncError(Exception):
    pass


class LinkDown(SyncError):
    """The office could not be reached or did not answer. Try again later."""


class ChainDiverged(SyncError):
    """The ship's history and the office mirror disagree. Never resolved
    automatically: a person has to look at it."""


@dataclass
class SyncReport:
    pushed: int = 0
    applied: int = 0
    rejected: list[Rejection] = field(default_factory=list)
    ship_head: ChainHead | None = None
    office_head: ChainHead | None = None
    crew_applied: int = 0
    crew_errors: list[str] = field(default_factory=list)


class ShipSync:
    def __init__(
        self,
        store: SqliteEventStore,
        http: httpx.Client,
        vessel_imo: str,
        token: str,
        cursor_path: str = ":memory:",
        batch_size: int = 200,
        crew_applier: Callable[[Any, str, str], None] | None = None,
    ) -> None:
        self.store = store
        self.http = http
        self.vessel_imo = vessel_imo
        self.batch_size = min(batch_size, MAX_BATCH)
        self.crew_applier = (
            crew_applier  # (CrewMember, temporary PIN hash, assignment id); None: the ship does not take accounts
        )
        self._auth = {"Authorization": f"Bearer {token}"}
        self._prefix = f"/v1/vessels/{vessel_imo}"
        self._db = sqlite3.connect(cursor_path, isolation_level=None, check_same_thread=False)
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS office_cursor ("
            " id INTEGER PRIMARY KEY CHECK (id = 1), sequence INTEGER NOT NULL, hash TEXT NOT NULL)"
        )

    def close(self) -> None:
        self._db.close()

    def run(self) -> SyncReport:
        """One round: pull office revisions first, so the push that follows
        already carries them back to the office in the ship chain."""
        report = SyncReport()
        self.pull(report)
        self.push(report)
        self.pull_crew(report)
        return report

    # --- crew accounts made by the office ------------------------------------

    def pull_crew(self, report: SyncReport | None = None) -> SyncReport:
        """Add the accounts the office assigned, then tell it which were applied. One that the ship refuses is
        left unacknowledged and shows up in the report; it never stops the log sync."""
        report = report or SyncReport()
        if self.crew_applier is None:
            return report
        try:
            waiting = self._request("GET", "/crew-assignments") or []
        except SyncError as e:
            if isinstance(e, LinkDown):
                raise
            report.crew_errors.append(str(e))  # an office without this feature, or a refused request
            return report
        applied: list[str] = []
        for item in waiting:
            try:
                self.crew_applier(CrewMember.model_validate(item["member"]), item["pin_hash"], item["assignment_id"])
            except Exception as e:  # noqa: BLE001 - one bad account must not stop the others
                report.crew_errors.append(f"{item.get('assignment_id')}: {e}")
            else:
                applied.append(item["assignment_id"])
        if applied:
            self._request("POST", "/crew-assignments/ack", json={"assignment_ids": applied})
            report.crew_applied += len(applied)
        return report

    # --- office -> ship ------------------------------------------------------

    def office_cursor(self) -> ChainHead:
        row = self._db.execute("SELECT sequence, hash FROM office_cursor WHERE id = 1").fetchone()
        return ChainHead(sequence=row[0], hash=row[1]) if row else ChainHead.genesis()

    def pull(self, report: SyncReport | None = None) -> SyncReport:
        report = report or SyncReport()
        cursor = self.office_cursor()
        while True:
            page = OfficeEventsPage.model_validate(
                self._request("GET", "/office-events", params={"after": cursor.sequence, "limit": self.batch_size})
            )
            report.office_head = page.head
            if not page.events:
                return report
            try:
                new_cursor = verify_segment(page.events, cursor)
            except ChainError as e:
                raise ChainDiverged(f"office chain does not continue from {cursor.sequence}: {e}") from e
            rejected = []
            for env in page.events:
                reason = self._apply_office_event(env)
                if reason is None:
                    report.applied += 1
                else:
                    rejected.append(Rejection(event_id=env.event_id, reason=reason))
            ack = OfficeAck(through_sequence=new_cursor.sequence, rejected=tuple(rejected))
            self._request("POST", "/office-events/ack", json=ack.model_dump(mode="json"))
            self._db.execute(
                "INSERT INTO office_cursor (id, sequence, hash) VALUES (1, ?, ?)"
                " ON CONFLICT (id) DO UPDATE SET sequence = excluded.sequence, hash = excluded.hash",
                (new_cursor.sequence, new_cursor.hash),
            )
            report.rejected.extend(rejected)
            cursor = new_cursor

    def _apply_office_event(self, env: EventEnvelope) -> str | None:
        """Append one office event to the ship chain. Returns the reason it
        was refused, or None. The ship record wins: anything that is not a
        well-formed office correction of an entry the ship can still annotate
        is refused, never forced in."""
        if env.origin is not Origin.OFFICE:
            return "office chain carries an event not written by the office"
        if env.vessel_imo != self.vessel_imo:
            return f"event belongs to vessel {env.vessel_imo}"
        payload = env.payload
        if not isinstance(payload, LogCorrectionRequested) or payload.correction.origin is not Origin.OFFICE:
            return f"the office may only add correction revisions, not {payload.event_type}"
        if payload.correction.entry_id != env.stream_id:
            return "correction and event are for different entries"
        new = NewEvent.model_validate(env.model_dump(include=set(NewEvent.model_fields)))
        for _ in range(5):
            history = self.store.read_stream(env.stream_id)
            if any(e.event_id == env.event_id for e in history):
                return None  # applied in an earlier round whose ack was lost
            try:
                apply(fold(e.payload for e in history), payload)  # type: ignore[misc]
                self.store.append(new, len(history))
                return None
            except InvalidTransition as e:
                return str(e)
            except IdempotencyConflict:
                return "event_id already used on board for another event"
            except ConcurrencyError:
                continue  # an officer wrote to the same entry meanwhile; re-read
        raise SyncError(f"entry {env.stream_id} kept changing while applying office event {env.event_id}")

    # --- ship -> office ------------------------------------------------------

    def push(self, report: SyncReport | None = None) -> SyncReport:
        report = report or SyncReport()
        head = ChainHead.model_validate(self._request("GET", "/ship-chain/head"))
        self._check_same_history(head)
        while True:
            events = tuple(islice(self.store.read_all(head.sequence), self.batch_size))
            if not events:
                report.ship_head = head
                return report
            batch = PushBatch(after=head, events=events)
            try:
                head = ChainHead.model_validate(
                    self._request("POST", "/ship-chain", json=batch.model_dump(mode="json"))
                )
            except _Conflict as e:
                if e.kind != "gap":
                    raise ChainDiverged(e.message) from e
                head = e.head  # the office has less than it said; resend from its real head
                self._check_same_history(head)
                continue
            report.pushed += len(events)

    def _check_same_history(self, office_head: ChainHead) -> None:
        local_seq, _ = self.store.head()
        if office_head.sequence > local_seq:
            raise ChainDiverged(f"office mirror is at sequence {office_head.sequence}, ship chain ends at {local_seq}")
        if office_head.sequence == 0:
            return
        ours = next(self.store.read_all(office_head.sequence - 1))
        if ours.hash != office_head.hash:
            raise ChainDiverged(f"ship and office disagree at sequence {office_head.sequence}")

    # --- transport -----------------------------------------------------------

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            resp = self.http.request(method, self._prefix + path, headers=self._auth, **kwargs)
        except httpx.TransportError as e:
            raise LinkDown(str(e)) from e
        if resp.status_code >= 500:
            raise LinkDown(f"office answered {resp.status_code}")
        if resp.status_code == 409:
            detail = resp.json().get("detail", {})
            if isinstance(detail, dict) and "head" in detail:
                raise _Conflict(detail.get("error", ""), detail.get("message", ""), ChainHead(**detail["head"]))
        if resp.status_code >= 400:
            raise SyncError(f"office refused {method} {path}: {resp.status_code} {resp.text}")
        return resp.json() if resp.content else None


class _Conflict(SyncError):
    def __init__(self, kind: str, message: str, head: ChainHead) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.head = head


def sync_until_done(
    sync: ShipSync,
    attempts: int = 5,
    first_delay_s: float = 2.0,
    sleep: Callable[[float], None] = time.sleep,
) -> SyncReport:
    """Run rounds until one completes, backing off while the link is down.
    A diverged chain or a refused request is raised at once: retrying will
    not fix it."""
    delay = first_delay_s
    for attempt in range(1, attempts + 1):
        try:
            return sync.run()
        except LinkDown:
            if attempt == attempts:
                raise
            sleep(delay)
            delay *= 2
    raise AssertionError("unreachable")
