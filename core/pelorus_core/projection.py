"""Entry state machine: the current state of a log entry is a fold over its events.

    (none) --LogCreated--> PENDING --LogApproved--> APPROVED --LogSigned--> SIGNED
                           PENDING --LogDismissed--> DISMISSED (terminal; "Terminate" on the bridge)
                           PENDING|APPROVED --LogSentBack--> PENDING (one step back; "Send back")
                           SIGNED  --ship correction--> AMENDED --LogSigned--> SIGNED

A ship correction on PENDING or APPROVED makes the next revision and keeps the
status. An office correction never changes the ship's values; it is kept as
an office revision beside the entry. Signing needs the officer to have
approved the line first, and always signs the current revision.

The same ``apply`` is used to check a new event before it is appended and to
rebuild state when reading, so the rules live in one place.
"""

from __future__ import annotations

from collections.abc import Iterable
from enum import StrEnum
from typing import Any

from pydantic import Field

from .events import (
    LogApproved,
    LogCorrectionRequested,
    LogCreated,
    LogDismissed,
    LogEvent,
    LogSentBack,
    LogSigned,
)
from .hashing import signature_hash
from .models import CorrectionEvent, FieldValue, LogEntry, Model, Origin, Scalar, Signature, SourceKind


class EntryStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    SIGNED = "signed"
    AMENDED = "amended"
    DISMISSED = "dismissed"


class InvalidTransition(Exception):
    pass


class EntryState(Model):
    status: EntryStatus
    revision: int
    current: LogEntry
    revisions: tuple[LogEntry, ...] = Field(description="Every ship revision, oldest first. Revision n is index n-1.")
    corrections: tuple[CorrectionEvent, ...] = ()
    office_revisions: tuple[CorrectionEvent, ...] = ()
    signatures: tuple[Signature, ...] = ()
    approved_by: str | None = None
    late_entry_reason: str | None = None
    dismissed_reason: str | None = None
    sent_back_by: str | None = None
    sent_back_reason: str | None = None

    @property
    def locked(self) -> bool:
        return self.status in (EntryStatus.SIGNED, EntryStatus.DISMISSED)


def current_value(entry: LogEntry, field: str) -> Scalar:
    if field.startswith("fields."):
        fv = entry.fields.get(field[7:])
        return None if fv is None else fv.value
    return entry.model_dump(mode="json")[field]


def _apply_correction(entry: LogEntry, c: CorrectionEvent) -> LogEntry:
    data: dict[str, Any] = entry.model_dump(mode="json")
    if c.field.startswith("fields."):
        key = c.field[7:]
        old = entry.fields.get(key)
        data["fields"][key] = FieldValue(
            value=c.amended_value,
            unit=c.amended_unit if c.amended_unit is not None else (old.unit if old else None),
            source=SourceKind.OFFICER,
            source_ref=f"correction {c.correction_id}",
        ).model_dump(mode="json")
    else:
        data[c.field] = c.amended_value
    return LogEntry.model_validate(data)


def apply(state: EntryState | None, event: LogEvent) -> EntryState:
    if state is None:
        if not isinstance(event, LogCreated):
            raise InvalidTransition(f"{event.event_type} before LogCreated")
        return EntryState(status=EntryStatus.PENDING, revision=1, current=event.entry, revisions=(event.entry,))

    if isinstance(event, LogCreated):
        raise InvalidTransition("entry already exists")
    entry_id = (
        event.correction.entry_id
        if isinstance(event, LogCorrectionRequested)
        else (event.signature.entry_id if isinstance(event, LogSigned) else event.entry_id)
    )
    if entry_id != state.current.entry_id:
        raise InvalidTransition("event is for a different entry")
    if state.status is EntryStatus.DISMISSED:
        raise InvalidTransition("entry was dismissed")

    if isinstance(event, LogApproved):
        if state.status is not EntryStatus.PENDING:
            raise InvalidTransition(f"cannot approve a {state.status} entry")
        if event.revision != state.revision:
            raise InvalidTransition(f"approval for revision {event.revision}, current is {state.revision}")
        return state.model_copy(
            update={
                "status": EntryStatus.APPROVED,
                "approved_by": event.approved_by,
                "late_entry_reason": event.late_entry_reason,
                "sent_back_by": None,
                "sent_back_reason": None,
            }
        )

    if isinstance(event, LogDismissed):
        if state.status not in (EntryStatus.PENDING, EntryStatus.APPROVED):
            raise InvalidTransition("only an unsigned entry can be rejected; correct a signed entry instead")
        return state.model_copy(update={"status": EntryStatus.DISMISSED, "dismissed_reason": event.reason})

    if isinstance(event, LogSentBack):
        if state.status not in (EntryStatus.PENDING, EntryStatus.APPROVED):
            raise InvalidTransition("only an unsigned entry can be sent back")
        if event.revision != state.revision:
            raise InvalidTransition(f"sent back at revision {event.revision}, current is {state.revision}")
        return state.model_copy(
            update={
                "status": EntryStatus.PENDING,
                "approved_by": None,
                "late_entry_reason": None,
                "sent_back_by": event.sent_back_by,
                "sent_back_reason": event.reason,
            }
        )

    if isinstance(event, LogCorrectionRequested):
        c = event.correction
        if c.origin is Origin.OFFICE:
            return state.model_copy(update={"office_revisions": (*state.office_revisions, c)})
        if c.base_revision != state.revision:
            raise InvalidTransition(f"correction based on revision {c.base_revision}, current is {state.revision}")
        if current_value(state.current, c.field) != c.original_value:
            raise InvalidTransition(f"original_value does not match current value of {c.field}")
        amended = _apply_correction(state.current, c)
        status = EntryStatus.AMENDED if state.status is EntryStatus.SIGNED else state.status
        return state.model_copy(
            update={
                "status": status,
                "revision": state.revision + 1,
                "current": amended,
                "revisions": (*state.revisions, amended),
                "corrections": (*state.corrections, c),
            }
        )

    if isinstance(event, LogSigned):
        s = event.signature
        if state.status not in (EntryStatus.APPROVED, EntryStatus.AMENDED):
            raise InvalidTransition(f"cannot sign a {state.status} entry")
        if s.revision != state.revision:
            raise InvalidTransition(f"signature for revision {s.revision}, current is {state.revision}")
        prev = state.signatures[-1].sign_hash if state.signatures else None
        if s.prev_sign_hash != prev:
            raise InvalidTransition("signature does not chain to the previous signature")
        if s.sign_hash != signature_hash(
            state.current, s.revision, s.signer_id, s.signed_at, prev, s.signer_role, s.method
        ):
            raise InvalidTransition("sign_hash does not match the signed revision")
        return state.model_copy(update={"status": EntryStatus.SIGNED, "signatures": (*state.signatures, s)})

    raise InvalidTransition(f"unknown event {event!r}")


def fold(events: Iterable[LogEvent]) -> EntryState | None:
    state: EntryState | None = None
    for e in events:
        state = apply(state, e)
    return state
