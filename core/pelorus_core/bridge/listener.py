"""The engine-deck bridge: follows the event log and drafts lines from
approved engine log entries.

It reads the store from a cursor, the way the sync reads it, instead of
hooking into a write: the bridge PC and the engine control room PC may both
write the same SQLite file, and a hook in one process never sees the other's
writes. ``process()`` is one pass; ``run()`` repeats it.

Triggers, on events written on board:

- ``LogApproved`` of an engine log line: drafts from that revision.
- ``LogSigned`` of a later revision (the line was corrected after approval
  and signed again): drafts from the new revision, noting in the remarks
  which earlier drafts it supersedes. The bridge never dismisses or corrects
  an earlier draft; the officer does.

Every draft's entry_id is derived from (rule, source entry, revision, key), so
a pass that runs twice, on two PCs, or after a restart that starts again from
the beginning of the log, writes each draft once. The drafts of one engine
line are written in one transaction.
"""

from __future__ import annotations

import asyncio
import threading
from uuid import UUID

from pydantic import Field

from ..events import LogApproved, LogSigned, NewEvent
from ..logbook import Logbook, NotAuthorized
from ..marpol import TemplateViolation
from ..models import Book, LogEntry, Model, Origin
from ..projection import EntryStatus
from ..store import ConcurrencyError
from .rules import DEFAULT_RULES, BridgeConfig, derive, draft_id

BRIDGE_ACTOR = "engine-deck-bridge"


class BridgeIssue(Model):
    source_entry_id: UUID
    source_revision: int
    rule_id: str
    problem: str


class BridgeResult(Model):
    created: tuple[UUID, ...] = ()
    issues: tuple[BridgeIssue, ...] = ()
    cursor: int = Field(description="Last event sequence read.")


class BridgedDraft(Model):
    entry_id: UUID
    book: Book
    entry_code: str
    status: EntryStatus
    source_entry_id: UUID
    source_revision: int
    source_current_revision: int
    stale: bool = Field(description="The engine line was corrected after this draft was taken from it.")


class EngineDeckBridge:
    def __init__(self, logbook: Logbook, config: BridgeConfig | None = None, actor_id: str = BRIDGE_ACTOR) -> None:
        if logbook.origin is not Origin.SHIP:
            raise NotAuthorized("the engine-deck bridge runs on board; the office does not draft entries")
        self.logbook = logbook
        self.config = config or BridgeConfig(rules=DEFAULT_RULES)
        self.actor_id = actor_id
        self.cursor = 0
        self.issues: list[BridgeIssue] = []
        self._lock = threading.Lock()

    @property
    def store(self):
        return self.logbook.store

    def process(self) -> BridgeResult:
        """Read events after the cursor and draft from every new engine approval."""
        with self._lock:
            created: list[UUID] = []
            issues: list[BridgeIssue] = []
            for env in self.store.read_all(self.cursor):
                p = env.payload
                if env.origin is Origin.SHIP and isinstance(p, LogApproved | LogSigned):
                    if self.config.since is None or env.recorded_at >= self.config.since:
                        entry_id, revision = (
                            (p.entry_id, p.revision)
                            if isinstance(p, LogApproved)
                            else (p.signature.entry_id, p.signature.revision)
                        )
                        c, i = self._bridge(entry_id, revision)
                        created += c
                        issues += i
                self.cursor = env.sequence
            self.issues += issues
            return BridgeResult(created=tuple(created), issues=tuple(issues), cursor=self.cursor)

    async def run(self, interval_s: float = 2.0, stop: asyncio.Event | None = None) -> None:
        stop = stop or asyncio.Event()
        while not stop.is_set():
            await asyncio.to_thread(self.process)
            try:
                await asyncio.wait_for(stop.wait(), interval_s)
            except TimeoutError:
                pass

    def drafts(self) -> list[BridgedDraft]:
        """Every line the bridge drafted, with its state and whether its engine line moved on."""
        out = []
        for s in self.logbook.entries():
            ref = s.revisions[0].origin_ref
            if ref.kind != "engine_log" or ref.source_entry_id is None or ref.source_revision is None:
                continue
            source_rev = self.logbook.state(ref.source_entry_id).revision
            out.append(
                BridgedDraft(
                    entry_id=s.current.entry_id,
                    book=s.current.book,
                    entry_code=s.current.entry_code,
                    status=s.status,
                    source_entry_id=ref.source_entry_id,
                    source_revision=ref.source_revision,
                    source_current_revision=source_rev,
                    stale=source_rev > ref.source_revision,
                )
            )
        return out

    # --- internals -----------------------------------------------------------

    def _bridge(self, entry_id: UUID, revision: int) -> tuple[list[UUID], list[BridgeIssue]]:
        state = self.logbook.state(entry_id)
        source = state.revisions[revision - 1]
        if source.book is not Book.ENGINE:
            return [], []
        created: list[UUID] = []
        issues: list[BridgeIssue] = []
        for rule in self.config.rules_for(source.entry_code):
            d = derive(rule, source, revision, self.config.tanks, self.actor_id)

            def issue(problem: str, rule=rule) -> BridgeIssue:
                return BridgeIssue(
                    source_entry_id=entry_id, source_revision=revision, rule_id=rule.rule_id, problem=problem
                )

            issues += [issue(p) for p in d.issues]
            batch: list[tuple[NewEvent, int]] = []
            for line in d.lines:
                if self.store.stream_version(line.entry.entry_id):
                    continue  # drafted before: this pass, another PC, or before a restart
                entry = self._note_superseded(rule.rule_id, line.key, line.entry, entry_id, revision)
                try:
                    batch.append(self.logbook.prepare_create(entry, self.actor_id))
                except TemplateViolation as e:
                    issues += [issue(p) for p in e.problems]
            if not batch:
                continue
            try:
                self.store.append_batch(batch)
            except ConcurrencyError:
                continue  # another bridge wrote the same drafts first; nothing is lost
            created += [new.stream_id for new, _ in batch]
        return created, issues

    def _note_superseded(self, rule_id: str, key: str, entry: LogEntry, source_id: UUID, revision: int) -> LogEntry:
        earlier = [
            str(i) for r in range(1, revision) if self.store.stream_version(i := draft_id(rule_id, source_id, r, key))
        ]
        if not earlier:
            return entry
        note = (
            f"Engine log line corrected after an earlier draft; supersedes {', '.join(earlier)}. "
            "Dismiss or correct the earlier line."
        )
        return entry.model_copy(update={"remarks": f"{entry.remarks} {note}".strip()})
