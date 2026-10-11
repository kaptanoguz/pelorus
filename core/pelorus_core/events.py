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
from enum import StrEnum
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, SerializerFunctionWrapHandler, model_serializer, model_validator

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


class LogSentBack(Model):
    """The master or officer sent a pending or approved line back for rework. The line goes back to a
    pending draft (an approval is withdrawn); the reason stays on record."""

    event_type: Literal["LogSentBack"] = "LogSentBack"
    entry_id: UUID
    revision: int = Field(ge=1)
    sent_back_by: str = Field(min_length=1)
    sent_back_at: AwareDatetime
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
    answer: str = Field(default="", description="The value of a form item: yes/no, a number, a choice or text.")

    @model_serializer(mode="wrap")
    def _omit_empty_answer(self, handler: Any) -> Any:
        # Left out when empty, so items ticked before forms had answers keep their event hash.
        data = handler(self)
        if isinstance(data, dict) and data.get("answer") == "":
            data.pop("answer", None)
        return data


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


# --- Order stream (stream_id = order_id) -------------------------------------


class OrderKind(StrEnum):
    MASTER_STANDING = "master_standing"  # Master's / Bridge Standing Orders: stay in force until replaced
    NIGHT = "night"  # Night orders: one night, ``valid_on`` is the ship's date the night starts


class OrderIssued(Model):
    """The master issued an order. The text never changes; a new text is a new
    order that ``supersedes`` the old one. The master's PIN is verified on
    board before this is written (``orders.OrderService``)."""

    event_type: Literal["OrderIssued"] = "OrderIssued"
    order_id: UUID
    kind: OrderKind
    title: str = Field(min_length=3)
    text: str = Field(min_length=3)
    valid_on: Date | None = Field(default=None, description="Night orders: the ship's date the night starts.")
    supersedes: UUID | None = None
    issued_by: str = Field(min_length=1)
    issued_by_name: str = Field(min_length=1)
    issued_by_rank: Rank
    issued_at: AwareDatetime
    sign_hash: str = Field(pattern=SHA256_HEX)
    method: Literal["pin+sha256-chain"] = "pin+sha256-chain"

    @model_validator(mode="after")
    def _night_has_a_date(self) -> OrderIssued:
        if (self.kind is OrderKind.NIGHT) != (self.valid_on is not None):
            raise ValueError("a night order has valid_on, a standing order does not")
        return self


class OrderAcknowledged(Model):
    """An officer read the order and signed that they have. ``order_sign_hash``
    is the ``sign_hash`` of the ``OrderIssued`` they read, so an acknowledgement
    always names the exact text."""

    event_type: Literal["OrderAcknowledged"] = "OrderAcknowledged"
    order_id: UUID
    order_sign_hash: str = Field(pattern=SHA256_HEX)
    officer_id: str = Field(min_length=1)
    officer_name: str = Field(min_length=1)
    officer_rank: Rank
    signer_role: SignerRole
    acknowledged_at: AwareDatetime
    sign_hash: str = Field(pattern=SHA256_HEX)
    method: Literal["pin+sha256-chain"] = "pin+sha256-chain"


# --- Tank sounding stream (stream_id = reading_id) -----------------------------


class TankProduct(StrEnum):
    HFO = "hfo"
    MDO = "mdo"
    DIESEL_OIL = "diesel_oil"
    FRESH_WATER = "fresh_water"
    BALLAST = "ballast"


class SoundingReason(StrEnum):
    DAILY = "daily"  # the routine daily sounding
    BUNKER = "bunker"  # after bunkering
    TRANSFER = "transfer"  # after an internal transfer
    OTHER = "other"


class TankSounded(Model):
    """An officer recorded the content of one tank. Not a signed log entry: it is
    the ship's ROB figure at ``measured_at``. A wrong reading is never edited; a
    new reading ``supersedes`` it and both stay on the chain.

    ``source`` says where ``rob_m3`` came from: ``table`` (computed from the
    sounding through the tank's calibration table) or ``entered`` (typed in).
    """

    event_type: Literal["TankSounded"] = "TankSounded"
    reading_id: UUID
    tank_id: str = Field(min_length=1)
    tank_name: str = Field(min_length=1)
    product: TankProduct
    measured_at: AwareDatetime
    sounding_cm: float | None = Field(default=None, ge=0)
    rob_m3: float = Field(ge=0)
    density_t_m3: float | None = Field(default=None, gt=0)
    rob_t: float | None = Field(default=None, ge=0)
    source: Literal["table", "entered"]
    reason: SoundingReason
    note: str | None = Field(default=None, max_length=500)
    supersedes: UUID | None = None
    recorded_by: str = Field(min_length=1)
    recorded_by_name: str = Field(min_length=1)
    recorded_by_rank: Rank


# --- Voyage plan stream (stream_id = one per vessel) ---------------------------


class VoyagePort(Model):
    """A port of the voyage with what the ship does there. The plan only drives the entry forms' suggestions."""

    name: str = Field(min_length=1, max_length=120)
    purposes: tuple[Literal["load", "discharge", "bunker", "other"], ...] = Field(min_length=1)
    # Typed in per port, nothing computed. Left out of the serialised event while empty so a plan written before
    # they existed hashes exactly as it did.
    eta_at: AwareDatetime | None = None
    etd_at: AwareDatetime | None = None

    @model_serializer(mode="wrap")
    def _omit_empty_times(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data = handler(self)
        for k in ("eta_at", "etd_at"):
            if data.get(k) is None:
                data.pop(k, None)
        return data


class VoyagePlanned(Model):
    """The master or a deck officer sets the voyage plan: the ports in order and what is done at each.
    A later event replaces the plan; the earlier ones stay in the chain."""

    event_type: Literal["VoyagePlanned"] = "VoyagePlanned"
    voyage_no: str | None = Field(default=None, max_length=40)
    ports: tuple[VoyagePort, ...] = Field(min_length=1, max_length=40)
    planned_by: str = Field(min_length=1)
    planned_by_name: str = Field(min_length=1)
    planned_at: AwareDatetime
    # Added later. All manual: nothing is computed. They are left out of the serialised event while empty, so a
    # plan written before they existed hashes exactly as it did (the chain re-dumps every event to verify it).
    departure_at: AwareDatetime | None = None
    eta_at: AwareDatetime | None = None
    distance_nm: float | None = Field(default=None, ge=0, le=30000)

    @model_serializer(mode="wrap")
    def _omit_empty_schedule(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data = handler(self)
        for k in ("departure_at", "eta_at", "distance_nm"):
            if data.get(k) is None:
                data.pop(k, None)
        return data


# --- TMSA evidence tag stream (stream_id = tag_id) -----------------------------


class TmsaTagTarget(StrEnum):
    ENTRY = "entry"  # a log entry (target_id = entry_id)
    ORDER = "order"  # a master's order (target_id = order_id)


class TmsaTagged(Model):
    """An officer tagged a record on board as evidence for one TMSA element. The tag is its own event: the
    tagged entry or order is never touched, so its signature and hash stay as they were. A tag is the officer's
    own classification, not an assessment."""

    event_type: Literal["TmsaTagged"] = "TmsaTagged"
    tag_id: UUID
    target_kind: TmsaTagTarget
    target_id: UUID
    element: int = Field(ge=1, le=13)
    note: str = Field(default="", max_length=300)
    tagged_by: str = Field(min_length=1)
    tagged_by_name: str = Field(min_length=1)
    tagged_by_rank: Rank
    tagged_at: AwareDatetime


class TmsaTagRemoved(Model):
    """The tag no longer applies. It stays in the chain with who removed it and why."""

    event_type: Literal["TmsaTagRemoved"] = "TmsaTagRemoved"
    tag_id: UUID
    removed_by: str = Field(min_length=1)
    removed_by_name: str = Field(min_length=1)
    removed_at: AwareDatetime
    reason: str = Field(min_length=3, max_length=300)


LogEvent = LogCreated | LogApproved | LogDismissed | LogSentBack | LogCorrectionRequested | LogSigned
ChecklistEvent = (
    ChecklistStarted | ChecklistItemCompleted | ChecklistItemNotApplicable | ChecklistCompleted | ChecklistAbandoned
)
PageEvent = PageCountersigned
OrderEvent = OrderIssued | OrderAcknowledged
TankEvent = TankSounded
VoyageEvent = VoyagePlanned
TmsaEvent = TmsaTagged | TmsaTagRemoved
Payload = Annotated[
    LogEvent | ChecklistEvent | PageEvent | OrderEvent | TankEvent | VoyageEvent | TmsaEvent,
    Field(discriminator="event_type"),
]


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
