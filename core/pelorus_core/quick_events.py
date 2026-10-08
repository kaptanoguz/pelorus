"""Quick events: the bridge buttons that open a pending deck log draft.

Pressing "Pilot on board" writes one LogCreated event: a PENDING entry with
the navigation snapshot of that moment. It joins the log only when an
officer approves it and is locked only when signed, like every other draft.

The event codes below (``SBE``, ``POB``, ``EOSP``) are Pelorus's own deck log
codes, not IMO codes: IMO prescribes no code table for the deck log. A vessel
can replace the table with a JSON file (``PELORUS_QUICK_EVENTS``, a list of
``QuickEvent`` objects).

Routes:

- ``GET /v1/quick-events``: the buttons, with ``enabled`` and why not
- ``POST /v1/entries``: open the draft for one button. ``request_id`` is the
  client's idempotency key: the same key returns the same draft (200), never
  a second one. Errors use the ``{"error": <kind>, "message": ...}`` shape:
  404 ``unknown_event`` / ``unknown_user``, 403 ``not_authorized``,
  409 ``disabled`` / ``idempotency_conflict``.
"""

# No `from __future__ import annotations`: FastAPI reads the annotations at runtime.

import json
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any
from uuid import UUID, uuid5

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

from .auth.crew import CrewDirectory
from .checklist import FieldBinding, bind_field
from .logbook import Logbook
from .models import Book, LogEntry, Model, NmeaSnapshot, OriginRef
from .projection import EntryState
from .store import ConcurrencyError, IdempotencyConflict

_NAV = {
    "latitude": FieldBinding(source="nmea", key="latitude", unit="deg"),
    "longitude": FieldBinding(source="nmea", key="longitude", unit="deg"),
    "sog": FieldBinding(source="nmea", key="sog_kn", unit="kn"),
    "cog": FieldBinding(source="nmea", key="cog_deg", unit="deg"),
    "heading": FieldBinding(source="nmea", key="heading_deg", unit="deg"),
}

# Namespace for draft ids derived from the client's request id.
_ENTRY_NS = UUID("6f1d2c64-9a37-4b0e-8d52-3c1e7a90b4f1")


class QuickEvent(Model):
    """One button. ``disabled_reason`` set means the button is shown but opens nothing."""

    event_code: str = Field(pattern=r"^[A-Z][A-Z0-9_]*$", description="Button id, e.g. PILOT_ON_BOARD.")
    label: str = Field(min_length=1)
    reason: str = ""
    book: Book
    entry_code: str | None = Field(default=None, description="Pelorus deck log code, e.g. POB. Not an IMO code.")
    title: str | None = None
    fields: dict[str, FieldBinding] = Field(default_factory=dict)
    disabled_reason: str | None = None
    opens_form: str | None = Field(
        default=None,
        description="Deck log code whose manual entry form this button opens (the draft needs more than a click).",
    )

    @model_validator(mode="after")
    def _valid(self) -> "QuickEvent":
        if self.disabled_reason is None and not self.opens_form and not (self.entry_code and self.title):
            raise ValueError(f"{self.event_code}: an enabled quick event needs entry_code and title, or opens_form")
        for b in self.fields.values():
            if b.source == "item_note":
                raise ValueError(f"{self.event_code}: a quick event has no checklist note to bind")
        return self

    @property
    def enabled(self) -> bool:
        return self.disabled_reason is None


DEFAULT_QUICK_EVENTS: tuple[QuickEvent, ...] = (
    QuickEvent(
        event_code="STANDBY_ENGINE",
        label="Standby engine",
        reason="Records time, position and speed",
        book=Book.DECK,
        entry_code="SBE",
        title="Stand by engine",
        fields=_NAV,
    ),
    QuickEvent(
        event_code="PILOT_ON_BOARD",
        label="Pilot on board",
        reason="Records time, position and speed",
        book=Book.DECK,
        entry_code="POB",
        title="Pilot on board",
        fields=_NAV,
    ),
    QuickEvent(
        event_code="END_OF_SEA_PASSAGE",
        label="End of sea passage",
        reason="Records time, position and speed",
        book=Book.DECK,
        entry_code="EOSP",
        title="End of sea passage",
        fields=_NAV,
    ),
    QuickEvent(
        event_code="BUNKER_OPERATION",
        label="Bunker operation",
        reason="Deck log: bunkering commenced / completed",
        book=Book.DECK,
        opens_form="BUNKER_OPS",
    ),
    QuickEvent(
        event_code="SAFETY_DRILL",
        label="Safety drill",
        reason="Fire / abandon ship / MOB",
        book=Book.DECK,
        opens_form="DRILL",
    ),
)

_TABLE = TypeAdapter(list[QuickEvent])


def load_quick_events(path: str | Path) -> tuple[QuickEvent, ...]:
    events = tuple(_TABLE.validate_python(json.loads(Path(path).read_text(encoding="utf-8"))))
    codes = [e.event_code for e in events]
    if len(codes) != len(set(codes)):
        raise ValueError("duplicate event_code in quick event table")
    return events


class QuickEventView(BaseModel):
    event_code: str
    label: str
    reason: str
    book: Book
    entry_code: str | None
    enabled: bool
    disabled_reason: str | None
    opens_form: str | None = None


class QuickEntryBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quick_event: str = Field(min_length=1)
    officer_id: str = Field(min_length=1)
    request_id: UUID = Field(description="Client idempotency key: one per button press, reused on retry.")


def _err(status: int, kind: str, message: str) -> Exception:
    from fastapi import HTTPException

    return HTTPException(status, {"error": kind, "message": message})


def create_router(
    logbook: Logbook,
    directory: CrewDirectory,
    events: Sequence[QuickEvent],
    snapshot_provider: Callable[[], NmeaSnapshot],
) -> Any:
    from fastapi import APIRouter, Response

    router = APIRouter(prefix="/v1", tags=["quick events"])
    by_code = {e.event_code: e for e in events}

    def snapshot() -> NmeaSnapshot:
        # A broken feed never blocks the draft; the absence goes on record instead.
        try:
            return snapshot_provider()
        except Exception as e:  # noqa: BLE001
            return NmeaSnapshot.unavailable(f"snapshot failed: {e}", captured_at=logbook.clock())

    def replay(entry_id: UUID, ev: QuickEvent, officer_id: str) -> EntryState | None:
        try:
            state = logbook.state(entry_id)
        except KeyError:
            return None
        first = logbook.store.read_stream(entry_id)[0].payload.entry  # type: ignore[union-attr]
        if first.entry_code != ev.entry_code or first.author_id != officer_id or first.origin_ref.kind != "quick_event":
            raise _err(409, "idempotency_conflict", "request_id was already used for another draft")
        return state

    @router.get("/quick-events", response_model=list[QuickEventView])
    def list_events() -> list[QuickEventView]:
        return [
            QuickEventView(**e.model_dump(include=set(QuickEventView.model_fields) - {"enabled"}), enabled=e.enabled)
            for e in events
        ]

    @router.post("/entries", response_model=EntryState, status_code=201)
    def create_entry(body: QuickEntryBody, response: Response) -> EntryState:
        ev = by_code.get(body.quick_event)
        if ev is None:
            raise _err(404, "unknown_event", f"no quick event {body.quick_event}")
        if not ev.enabled:
            raise _err(409, "disabled", ev.disabled_reason or "this quick event is disabled")
        if ev.opens_form:
            raise _err(409, "form_required", f"{ev.label} needs details: open the {ev.opens_form} manual entry form")
        cred = directory.get(body.officer_id)
        if cred is None or not cred.member.active:
            raise _err(404, "unknown_user", f"no active crew member {body.officer_id}")
        officer = cred.member.officer()
        if officer.rank not in logbook.signing_policy.get(ev.book, frozenset()):
            raise _err(403, "not_authorized", f"{officer.rank} does not keep the {ev.book} log")

        entry_id = uuid5(_ENTRY_NS, f"{logbook.vessel_imo}:{body.request_id}")
        existing = replay(entry_id, ev, officer.officer_id)
        if existing is not None:
            response.status_code = 200
            return existing

        snap = snapshot()
        origin = OriginRef(kind="quick_event")
        entry = LogEntry(
            entry_id=entry_id,
            vessel_imo=logbook.vessel_imo,
            book=ev.book,
            entry_code=ev.entry_code,  # type: ignore[arg-type]
            title=ev.title,  # type: ignore[arg-type]
            occurred_at=snap.captured_at or logbook.clock(),
            fields={name: bind_field(b, snap, "", origin) for name, b in ev.fields.items()},
            author_id=officer.officer_id,
            nmea_snapshot=snap,
            origin_ref=origin,
        )
        try:
            return logbook.create(entry, officer.officer_id, event_id=body.request_id)
        except (IdempotencyConflict, ConcurrencyError):
            # The same press arrived twice at once; the first one won.
            existing = replay(entry_id, ev, officer.officer_id)
            if existing is None:
                raise _err(409, "idempotency_conflict", "request_id was already used for another event") from None
            response.status_code = 200
            return existing

    return router
