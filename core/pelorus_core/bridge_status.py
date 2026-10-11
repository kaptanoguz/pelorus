"""What the bridge home screen reads from the ship server besides the entry queue.

Routes:

- ``GET /v1/status``: vessel particulars, the navigation snapshot of this
  moment and the office-sync state. The officer on watch is chosen on the
  station, not stored on the server (``officer_on_watch`` is always null).
- ``GET /v1/activity``: the newest events of the ship chain as plain lines
  (drafts, approvals, signatures, checklists, countersignatures, orders, soundings).
- ``GET /v1/notes``: operational notes. These are the master's orders in
  force (standing orders and the night order of the last two ship dates);
  there is no separate free-text store.

Nothing here writes. A broken NMEA feed answers with a snapshot whose status
says why; navigation is never shown from an old value.
"""

# No `from __future__ import annotations`: FastAPI reads the annotations at runtime.

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel

from .events import (
    ChecklistAbandoned,
    ChecklistCompleted,
    ChecklistStarted,
    EventEnvelope,
    LogApproved,
    LogCorrectionRequested,
    LogCreated,
    LogDismissed,
    LogSentBack,
    LogSigned,
    OrderAcknowledged,
    OrderIssued,
    OrderKind,
    PageCountersigned,
    TankSounded,
)
from .models import NmeaSnapshot
from .orders import OrderService

ACTIVITY_LIMIT = 30
# How many of the newest events are read for the feed: enough that quiet event types do not empty it.
ACTIVITY_WINDOW = 400


@dataclass(frozen=True)
class VesselInfo:
    name: str = "Pelorus ship"
    flag: str = ""
    vessel_type: str = ""
    ship_time_offset_min: int = 0
    call_sign: str = ""
    port_of_registry: str = ""
    mmsi: str = ""


class VesselView(BaseModel):
    name: str
    imo: str
    flag: str
    vessel_type: str
    ship_time_offset_min: int
    call_sign: str = ""
    port_of_registry: str = ""
    mmsi: str = ""


class SyncView(BaseModel):
    state: Literal["online", "offline", "halted"]
    last_success_at: datetime | None
    unsent_events: int
    detail: str | None


class StatusView(BaseModel):
    vessel: VesselView
    officer_on_watch: None = None
    nav: NmeaSnapshot
    sync: SyncView


class ActivityView(BaseModel):
    id: str
    # The record the line is about, when an officer can tag it as TMSA evidence (a log entry or an order).
    target_kind: Literal["entry", "order"] | None = None
    target_id: str | None = None
    at: datetime
    text: str
    tag: str
    tone: Literal["ok", "caution", "alarm"]


class NoteView(BaseModel):
    id: str
    title: str
    at: datetime
    text: str


def describe(env: EventEnvelope) -> ActivityView | None:
    """One feed line for an event, or None for events the feed does not show."""
    p = env.payload
    text: str
    tag: str
    tone: Literal["ok", "caution", "alarm"] = "ok"
    if isinstance(p, LogCreated):
        text, tag, tone = f"{p.entry.title} draft opened (pending approval)", p.entry.book.value.upper(), "caution"
    elif isinstance(p, LogApproved):
        text, tag = "Entry approved", "LOG"
    elif isinstance(p, LogSigned):
        text, tag = f"Entry signed by {p.signature.signer_name}", "LOG"
    elif isinstance(p, LogDismissed):
        text, tag, tone = f"Rejected, terminated: {p.reason}", "LOG", "caution"
    elif isinstance(p, LogSentBack):
        text, tag, tone = f"Rejected, sent back: {p.reason}", "LOG", "caution"
    elif isinstance(p, LogCorrectionRequested):
        text, tag, tone = f"Correction to {p.correction.field}", "LOG", "caution"
    elif isinstance(p, ChecklistStarted):
        text, tag = f"Checklist {p.template_id} started", "CHECKLIST"
    elif isinstance(p, ChecklistCompleted):
        text, tag = "Checklist completed", "CHECKLIST"
    elif isinstance(p, ChecklistAbandoned):
        text, tag, tone = f"Checklist abandoned: {p.reason}", "CHECKLIST", "caution"
    elif isinstance(p, PageCountersigned):
        text, tag = f"{p.book_type.value} page {p.date} countersigned by {p.master_name}", "COUNTERSIGN"
    elif isinstance(p, OrderIssued):
        text, tag = f"Order issued: {p.title}", "ORDERS"
    elif isinstance(p, OrderAcknowledged):
        text, tag = f"Order read by {p.officer_name}", "ORDERS"
    elif isinstance(p, TankSounded):
        text, tag = f"{p.tank_name} sounded", "TANKS"
    else:
        return None
    target_kind: Literal["entry", "order"] | None = None
    if isinstance(p, LogCreated | LogApproved | LogSigned):
        target_kind = "entry"
    elif isinstance(p, OrderIssued):
        target_kind = "order"
    return ActivityView(
        id=str(env.event_id),
        at=env.recorded_at,
        text=text,
        tag=tag,
        tone=tone,
        target_kind=target_kind,
        target_id=str(env.stream_id) if target_kind else None,
    )


def create_router(
    read_all: Callable[..., Any],
    head: Callable[[], tuple[int, str]],
    imo: str,
    vessel: VesselInfo | Callable[[], VesselInfo],
    snapshot_provider: Callable[[], NmeaSnapshot],
    orders: OrderService,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    sync_status: Callable[[], SyncView] | None = None,
) -> Any:
    from fastapi import APIRouter

    router = APIRouter(prefix="/v1", tags=["bridge status"])

    @router.get("/status", response_model=StatusView)
    def status() -> StatusView:
        try:
            nav = snapshot_provider()
        except Exception as e:  # noqa: BLE001
            nav = NmeaSnapshot.unavailable(f"snapshot failed: {e}", captured_at=clock())
        vessel_info = vessel() if callable(vessel) else vessel
        return StatusView(
            vessel=VesselView(
                name=vessel_info.name,
                imo=imo,
                flag=vessel_info.flag,
                vessel_type=vessel_info.vessel_type,
                ship_time_offset_min=vessel_info.ship_time_offset_min,
                call_sign=vessel_info.call_sign,
                port_of_registry=vessel_info.port_of_registry,
                mmsi=vessel_info.mmsi,
            ),
            nav=nav,
            # Without PELORUS_OFFICE_URL the ship server runs no office sync and cannot say more than this.
            sync=sync_status()
            if sync_status is not None
            else SyncView(
                state="offline",
                last_success_at=None,
                unsent_events=0,
                detail="Office sync is not reported by this ship server",
            ),
        )

    @router.get("/activity", response_model=list[ActivityView])
    def activity() -> list[ActivityView]:
        seq, _ = head()
        out: list[ActivityView] = []
        for env in reversed(list(read_all(after_sequence=max(0, seq - ACTIVITY_WINDOW)))):
            item = describe(env)
            if item is not None:
                out.append(item)
            if len(out) >= ACTIVITY_LIMIT:
                break
        return out

    @router.get("/notes", response_model=list[NoteView])
    def notes() -> list[NoteView]:
        today = clock().astimezone(UTC).date()
        oldest_night = today - timedelta(days=1)
        out: list[NoteView] = []
        for s in orders.list():
            o = s.order
            if s.superseded_by is not None:
                continue
            if o.kind is OrderKind.NIGHT and (o.valid_on is None or o.valid_on < oldest_night):
                continue
            out.append(NoteView(id=str(o.order_id), title=o.title, at=o.issued_at, text=o.text))
        return out

    return router
