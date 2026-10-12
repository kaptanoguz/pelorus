"""Logbook commands: create, approve, reject (send back / terminate), correct and sign entries.

Each command reads the entry's stream, checks the new event against the
entry state machine (``projection.apply``) and only then appends it.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID, uuid4

from .events import (
    LogApproved,
    LogCorrectionRequested,
    LogCreated,
    LogDismissed,
    LogEvent,
    LogSentBack,
    LogSigned,
    NewEvent,
)
from .hashing import signature_hash
from .marpol import MARPOL_CODES, CodeTable
from .models import Book, CorrectionEvent, LogEntry, Officer, Origin, Rank, Scalar, Signature, SignerRole
from .projection import EntryState, EntryStatus, apply, current_value, fold
from .store import SqliteEventStore

_DECK_OFFICERS = frozenset({Rank.MASTER, Rank.CHIEF_OFFICER, Rank.SECOND_OFFICER, Rank.THIRD_OFFICER})
_ENGINEERS = frozenset({Rank.CHIEF_ENGINEER, Rank.SECOND_ENGINEER, Rank.THIRD_ENGINEER, Rank.FOURTH_ENGINEER})

# Who may sign an entry in each book. Company SMS can tighten this per vessel.
# The master's countersignature of a completed page is a page-level event of
# its own (see ``countersign.py``), not an entry signature.
DEFAULT_SIGNING_POLICY: Mapping[Book, frozenset[Rank]] = {
    Book.DECK: _DECK_OFFICERS,
    Book.ENGINE: _ENGINEERS | {Rank.MASTER},
    Book.ORB_PART_I: _ENGINEERS | {Rank.MASTER},
    Book.ORB_PART_II: _DECK_OFFICERS,
    Book.GARBAGE: _DECK_OFFICERS | _ENGINEERS,
    Book.BALLAST_WATER: _DECK_OFFICERS | _ENGINEERS,
    Book.ANNEX_VI: _ENGINEERS | {Rank.MASTER},
    Book.CARGO_RECORD: _DECK_OFFICERS,
    Book.COMPASS: _DECK_OFFICERS,
    Book.RADAR: _DECK_OFFICERS,
    Book.GMDSS: _DECK_OFFICERS,
}


class NotAuthorized(Exception):
    pass


def _utcnow() -> datetime:
    return datetime.now(UTC)


class Logbook:
    def __init__(
        self,
        store: SqliteEventStore,
        vessel_imo: str,
        device_id: str,
        origin: Origin = Origin.SHIP,
        signing_policy: Mapping[Book, frozenset[Rank]] = DEFAULT_SIGNING_POLICY,
        clock: Callable[[], datetime] = _utcnow,
        code_table: CodeTable | None = MARPOL_CODES,
    ) -> None:
        self.store = store
        self.vessel_imo = vessel_imo
        self.device_id = device_id
        self.origin = origin
        self.signing_policy = signing_policy
        self.clock = clock
        self.code_table = code_table

    # --- reads ---------------------------------------------------------------

    def state(self, entry_id: UUID) -> EntryState:
        state = fold(e.payload for e in self.store.read_stream(entry_id))  # type: ignore[misc]
        if state is None:
            raise KeyError(entry_id)
        return state

    def entries(self, status: EntryStatus | None = None) -> list[EntryState]:
        states = [self.state(i) for i in self.store.stream_ids("LogCreated")]
        return [s for s in states if status is None or s.status is status]

    def pending_queue(self) -> list[EntryState]:
        """The PendingLogQueue: drafts waiting for the officer's 'Approve'.

        A view over the event log, not a separate mutable table, so a queue
        row cannot drift from the record it stands for.
        """
        return self.entries(EntryStatus.PENDING)

    # --- commands ------------------------------------------------------------

    def create(self, entry: LogEntry, actor_id: str, event_id: UUID | None = None) -> EntryState:
        new, expected = self.prepare_create(entry, actor_id, event_id)
        self.store.append(new, expected)
        return self.state(entry.entry_id)

    def prepare_create(self, entry: LogEntry, actor_id: str, event_id: UUID | None = None) -> tuple[NewEvent, int]:
        """Validate a new entry and return the event to append, for callers that
        append it together with other events in one transaction."""
        self._require_ship("created")
        if entry.vessel_imo != self.vessel_imo:
            raise ValueError("entry belongs to another vessel")
        new, expected, _ = self._prepare(entry.entry_id, LogCreated(entry=entry), actor_id, event_id)
        return new, expected

    def approve(self, entry_id: UUID, officer: Officer, late_entry_reason: str | None = None) -> EntryState:
        self._require_ship("approved")
        state = self.state(entry_id)
        self._check_codes(state.current, complete=True)
        return self._append(
            entry_id,
            LogApproved(
                entry_id=entry_id,
                revision=state.revision,
                approved_by=officer.officer_id,
                approved_at=self.clock(),
                late_entry_reason=(late_entry_reason or "").strip() or None,
            ),
            officer.officer_id,
        )

    def dismiss(self, entry_id: UUID, officer: Officer, reason: str) -> EntryState:
        self._require_ship("dismissed")
        return self._append(
            entry_id,
            LogDismissed(entry_id=entry_id, dismissed_by=officer.officer_id, dismissed_at=self.clock(), reason=reason),
            officer.officer_id,
        )

    def send_back(self, entry_id: UUID, officer: Officer, reason: str) -> EntryState:
        """One step back: the line returns to a pending draft, any approval is withdrawn."""
        self._require_ship("sent back")
        state = self.state(entry_id)
        return self._append(
            entry_id,
            LogSentBack(
                entry_id=entry_id,
                revision=state.revision,
                sent_back_by=officer.officer_id,
                sent_back_at=self.clock(),
                reason=reason,
            ),
            officer.officer_id,
        )

    def correct(
        self,
        entry_id: UUID,
        field: str,
        amended_value: Scalar,
        reason: str,
        author_id: str,
        amended_unit: str | None = None,
    ) -> EntryState:
        state = self.state(entry_id)
        correction = CorrectionEvent(
            correction_id=uuid4(),
            entry_id=entry_id,
            base_revision=state.revision,
            field=field,
            original_value=current_value(state.current, field),
            amended_value=amended_value,
            amended_unit=amended_unit,
            amendment_reason=reason,
            author_id=author_id,
            corrected_at=self.clock(),
            origin=self.origin,
        )
        return self._append(entry_id, LogCorrectionRequested(correction=correction), author_id)

    def sign(
        self,
        entry_id: UUID,
        officer: Officer,
        signer_role: SignerRole | None = None,
        method: Literal["sha256-chain", "pin+sha256-chain"] = "sha256-chain",
    ) -> EntryState:
        """Write the signature. Callers on board go through
        ``auth.SigningService``, which verifies the PIN and the role first."""
        self._require_ship("signed")
        state = self.state(entry_id)
        allowed = self.signing_policy.get(state.current.book, frozenset())
        if officer.rank not in allowed:
            raise NotAuthorized(f"{officer.rank} may not sign the {state.current.book} book")
        self._check_codes(state.current, complete=True)
        signed_at = self.clock()
        prev = state.signatures[-1].sign_hash if state.signatures else None
        signature = Signature(
            entry_id=entry_id,
            revision=state.revision,
            signer_id=officer.officer_id,
            signer_name=officer.name,
            signer_rank=officer.rank,
            signer_role=signer_role,
            signed_at=signed_at,
            prev_sign_hash=prev,
            sign_hash=signature_hash(
                state.current, state.revision, officer.officer_id, signed_at, prev, signer_role, method
            ),
            method=method,
        )
        return self._append(entry_id, LogSigned(signature=signature), officer.officer_id)

    # --- internals -----------------------------------------------------------

    def _require_ship(self, action: str) -> None:
        if self.origin is not Origin.SHIP:
            raise NotAuthorized(f"entries are {action} on board; the office can only add a correction revision")

    def _check_codes(self, entry: LogEntry, complete: bool) -> None:
        # A draft may have empty fields; approval and signature need them all.
        if self.code_table is not None:
            self.code_table.check(entry, complete=complete)

    def _append(self, entry_id: UUID, payload: LogEvent, actor_id: str, event_id: UUID | None = None) -> EntryState:
        new, expected, new_state = self._prepare(entry_id, payload, actor_id, event_id)
        self.store.append(new, expected)
        return new_state

    def _prepare(
        self, entry_id: UUID, payload: LogEvent, actor_id: str, event_id: UUID | None
    ) -> tuple[NewEvent, int, EntryState]:
        history = self.store.read_stream(entry_id)
        state = fold(e.payload for e in history)  # type: ignore[misc]
        new_state = apply(state, payload)  # raises InvalidTransition before anything is written
        if isinstance(payload, LogCreated | LogCorrectionRequested):
            self._check_codes(new_state.current, complete=False)
        return (
            NewEvent(
                event_id=event_id or uuid4(),
                stream_id=entry_id,
                vessel_imo=self.vessel_imo,
                actor_id=actor_id,
                device_id=self.device_id,
                origin=self.origin,
                recorded_at=self.clock(),
                payload=payload,
            ),
            len(history),
            new_state,
        )
