"""Event types and the sealed event envelope.

The event log is the only thing that is stored. It is append-only: nothing
is updated or deleted. Each envelope carries the hash of the previous one,
so removing or editing any event breaks the chain (see ``hashing.verify_chain``).

``event_id`` is a UUID chosen by the writer and doubles as the idempotency
key: replaying the same event (for example during ship/office sync) is a
no-op, never a duplicate.
"""

from __future__ import annotations

from datetime import date as Date
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, model_serializer, model_validator

from .models import SHA256_HEX, Book, CorrectionEvent, LogEntry, Model, Origin, Rank, Signature, SignerRole

GENESIS_HASH = "0" * 64


# --- Log entry stream (stream_id = entry_id) ---------------------------------


class LogCreated(Model):
    """A draft line exists. From a checklist, sensor or voice note it is a
    Pending Entry until an officer approves it."""

    event_type: Literal["LogCreated"] = "LogCreated"
    entry: LogEntry


class LogApproved(Model):
    """The officer has read the pending line and accepted it into the book."""

    event_type: Literal["LogApproved"] = "LogApproved"
    entry_id: UUID
    revision: int = Field(ge=1)
    approved_by: str = Field(min_length=1)
    approved_at: AwareDatetime
    late_entry_reason: str | None = Field(
        default=None,
        min_length=3,
        description="Why the line is older than the last approved line in its book (see validation.py).",
    )

    @model_serializer(mode="wrap")
    def _omit_empty_reason(self, handler: Any) -> Any:
        # Left out when empty, so approvals written before the field existed keep their event hash.
        data = handler(self)
        if isinstance(data, dict) and data.get("late_entry_reason") is None:
            data.pop("late_entry_reason", None)
        return data


class LogDismissed(Model):
    """A pending line the officer did not accept. Kept on record with the reason."""

    event_type: Literal["LogDismissed"] = "LogDismissed"
    entry_id: UUID
    dismissed_by: str = Field(min_length=1)
    dismissed_at: AwareDatetime
    reason: str = Field(min_length=3)


class LogCorrectionRequested(Model):
    """A correction. From the ship it becomes the next revision of the entry;
    from the office it is kept as a separate office revision."""

    event_type: Literal["LogCorrectionRequested"] = "LogCorrectionRequested"
    correction: CorrectionEvent


class LogSigned(Model):
    """The responsible officer signed a revision. A signed revision is locked."""

    event_type: Literal["LogSigned"] = "LogSigned"
    signature: Signature


# --- Checklist run stream (stream_id = run_id) -------------------------------


class ChecklistStarted(Model):
    event_type: Literal["ChecklistStarted"] = "ChecklistStarted"
    run_id: UUID
    template_id: str
    template_version: int
    started_by: str
    started_at: AwareDatetime


class ChecklistItemCompleted(Model):
    event_type: Literal["ChecklistItemCompleted"] = "ChecklistItemCompleted"
    run_id: UUID
    item_id: str
    completed_by: str
    completed_at: AwareDatetime
    note: str = ""


class ChecklistItemNotApplicable(Model):
    event_type: Literal["ChecklistItemNotApplicable"] = "ChecklistItemNotApplicable"
    run_id: UUID
    item_id: str
    marked_by: str
    marked_at: AwareDatetime
    reason: str = Field(min_length=3)


class ChecklistCompleted(Model):
    event_type: Literal["ChecklistCompleted"] = "ChecklistCompleted"
    run_id: UUID
    completed_by: str
    completed_at: AwareDatetime


class ChecklistAbandoned(Model):
    event_type: Literal["ChecklistAbandoned"] = "ChecklistAbandoned"
    run_id: UUID
    abandoned_by: str
    abandoned_at: AwareDatetime
    reason: str = Field(min_length=3)


# --- Page countersignature stream (stream_id = countersign.page_stream_id) ---


class CountersignedEntry(Model):
    """One signed entry on the page, at the revision and signature the master saw."""

    entry_id: UUID
    revision: int = Field(ge=1)
    sign_hash: str = Field(pattern=SHA256_HEX)


class PageCountersigned(Model):
    """The countersignature of one book's page: every entry of that book
    dated on ``date`` in ship's time (``utc_offset_min``). The master
    countersigns any book; the chief engineer may countersign the engine log
    (``signer_role``). ``master_*`` name whoever countersigned; the names are
    kept so earlier events read and hash as before.

    The master's PIN is verified on board before this is written. ``sign_hash``
    covers the page scope, the master, the time and the ``sign_hash`` of every
    entry signature on the page (``hashing.countersign_hash``), so a later
    correction on the page shows as a countersignature that no longer matches.
    A countersignature after such a correction chains to the earlier one
    through ``prev_sign_hash``.
    """

    event_type: Literal["PageCountersigned"] = "PageCountersigned"
    book_type: Book
    date: Date
    utc_offset_min: int = Field(default=0, ge=-14 * 60, le=14 * 60)
    master_id: str = Field(min_length=1)
    master_name: str = Field(min_length=1)
    master_rank: Rank
    signer_role: Literal[SignerRole.MASTER, SignerRole.CHIEF_ENGINEER] = SignerRole.MASTER
    signed_at: AwareDatetime
    entries: tuple[CountersignedEntry, ...] = Field(min_length=1)
    prev_sign_hash: str | None = Field(default=None, pattern=SHA256_HEX)
    sign_hash: str = Field(pattern=SHA256_HEX)
    method: Literal["pin+sha256-chain"] = "pin+sha256-chain"

    @model_validator(mode="after")
    def _role_for_book(self) -> PageCountersigned:
        if self.signer_role is SignerRole.CHIEF_ENGINEER and self.book_type is not Book.ENGINE:
            raise ValueError("the chief engineer countersigns only the engine log")
        return self


LogEvent = LogCreated | LogApproved | LogDismissed | LogCorrectionRequested | LogSigned
ChecklistEvent = (
    ChecklistStarted | ChecklistItemCompleted | ChecklistItemNotApplicable | ChecklistCompleted | ChecklistAbandoned
)
PageEvent = PageCountersigned
Payload = Annotated[LogEvent | ChecklistEvent | PageEvent, Field(discriminator="event_type")]


class NewEvent(Model):
    """What a writer hands to the store. The store seals it into an envelope."""

    event_id: UUID
    stream_id: UUID
    vessel_imo: str = Field(pattern=r"^\d{7}$")
    actor_id: str = Field(min_length=1)
    device_id: str = Field(min_length=1)
    origin: Origin
    recorded_at: AwareDatetime
    payload: Payload


class EventEnvelope(Model):
    """A sealed, chained event as stored and synced."""

    sequence: int = Field(ge=1, description="Position in this store's chain.")
    event_id: UUID
    stream_id: UUID
    stream_version: int = Field(ge=1)
    vessel_imo: str = Field(pattern=r"^\d{7}$")
    actor_id: str
    device_id: str
    origin: Origin
    recorded_at: AwareDatetime
    payload: Payload
    prev_hash: str = Field(pattern=SHA256_HEX)
    hash: str = Field(pattern=SHA256_HEX)
