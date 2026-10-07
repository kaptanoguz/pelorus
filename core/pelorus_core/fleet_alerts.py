"""Office alerts worked out from the mirrors, read-only (``fleet.FleetReader``).

Three kinds besides the missing watches in ``fleet``:

- **Countersignature overdue**: an engine log page (the chief engineer or the
  master countersigns it) with entries, still without a valid countersignature
  ``grace_hours`` after the ship's day ended. ``unsigned_entries`` means the
  officers' own signatures are still missing, so nobody can countersign yet.
- **Order unread**: an order in force that no officer has signed as read,
  ``unread_after_min`` after it was issued. The office sees only who *has*
  read an order: the crew roster is not synced, so it cannot say who is still
  pending. A part-read order raises no alert here; the ship's own Orders
  screen lists the readers still pending.
- **Sync stale**: the ship has sent nothing for ``sync_stale_hours``.

Every deadline that passed after the last event the ship synced is marked
``after_last_sync``: the ship may already have fixed it on board, so it is
shown as "not synced yet" and kept out of the urgent count.

Nothing here writes to a mirror. Days are cut by the ship's ``utc_offset_min``.
"""

# No `from __future__ import annotations`: FastAPI reads the annotations at runtime.

from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any

from pydantic import AwareDatetime, Field

from .countersign import _tz
from .events import OrderKind
from .fleet import (
    MAX_RANGE_DAYS,
    CountersignState,
    FleetReader,
    FleetVessel,
)
from .models import Book, Model

DEFAULT_GRACE_HOURS = 24
DEFAULT_UNREAD_AFTER_MIN = 120
DEFAULT_SYNC_STALE_HOURS = 24
OVERVIEW_DAYS = 7


class CountersignOverdue(Model):
    book: Book
    ship_date: date
    deadline: AwareDatetime = Field(description="End of the ship's day plus the grace period.")
    reason: str = Field(description="unsigned_entries | not_countersigned | stale | invalid")
    unsigned_count: int
    entry_count: int
    after_last_sync: bool


class FleetCountersignOverdue(Model):
    vessel_id: str
    start: date
    end: date
    utc_offset_min: int
    grace_hours: int
    last_received_at: AwareDatetime | None
    alerts: tuple[CountersignOverdue, ...]


class UnreadOrder(Model):
    order_id: str
    kind: OrderKind
    title: str
    valid_on: date | None
    issued_by_name: str
    issued_at: AwareDatetime
    due_at: AwareDatetime = Field(description="issued_at plus the unread threshold.")
    after_last_sync: bool


class FleetUnreadOrders(Model):
    vessel_id: str
    utc_offset_min: int
    unread_after_min: int
    last_received_at: AwareDatetime | None
    alerts: tuple[UnreadOrder, ...]


class VesselOverview(FleetVessel):
    utc_offset_min: int
    sync_stale: bool = Field(description="Nothing received for the threshold, or never.")
    missing_watches: int
    countersign_overdue: int
    unread_orders: int
    not_synced_yet: int = Field(description="Alerts whose deadline passed after the last sync: not counted as urgent.")
    urgent: int = Field(description="missing_watches + countersign_overdue + unread_orders, confirmed only.")


class FleetOverview(Model):
    generated_at: AwareDatetime
    days: int
    grace_hours: int
    unread_after_min: int
    sync_stale_hours: int
    vessels: tuple[VesselOverview, ...] = Field(description="Most urgent first.")


def countersign_overdue(
    r: FleetReader, start: date, end: date, utc_offset_min: int, now: datetime, grace_hours: int = DEFAULT_GRACE_HOURS
) -> FleetCountersignOverdue:
    log = r.logbook(Book.ENGINE, start, end, utc_offset_min, signed_only=False)
    tz = _tz(utc_offset_min)
    alerts: list[CountersignOverdue] = []
    for p in log.pages:
        if not p.entries or p.countersign_state is CountersignState.VALID:
            continue
        deadline = datetime.combine(p.date + timedelta(days=1), datetime.min.time(), tz) + timedelta(hours=grace_hours)
        if now < deadline:
            continue
        if p.unsigned_count:
            reason = "unsigned_entries"
        elif p.countersign_state is CountersignState.NONE:
            reason = "not_countersigned"
        else:
            reason = p.countersign_state.value
        alerts.append(
            CountersignOverdue(
                book=Book.ENGINE,
                ship_date=p.date,
                deadline=deadline,
                reason=reason,
                unsigned_count=p.unsigned_count,
                entry_count=len(p.entries),
                after_last_sync=log.last_received_at is None or deadline > log.last_received_at,
            )
        )
    return FleetCountersignOverdue(
        vessel_id=r.vessel_imo,
        start=start,
        end=end,
        utc_offset_min=utc_offset_min,
        grace_hours=grace_hours,
        last_received_at=log.last_received_at,
        alerts=tuple(alerts),
    )


def unread_orders(
    r: FleetReader, utc_offset_min: int, now: datetime, unread_after_min: int = DEFAULT_UNREAD_AFTER_MIN
) -> FleetUnreadOrders:
    _, received = r.head()
    orders = r.orders()
    replaced = {o.supersedes for o, _ in orders if o.supersedes}
    today = now.astimezone(_tz(utc_offset_min)).date()
    alerts: list[UnreadOrder] = []
    for o, acks in orders:
        if o.order_id in replaced or acks:
            continue
        # A night order belongs to the night that starts on valid_on: still current
        # on that date and the morning after.
        if o.kind is OrderKind.NIGHT and o.valid_on is not None and o.valid_on < today - timedelta(days=1):
            continue
        due = o.issued_at + timedelta(minutes=unread_after_min)
        if now < due:
            continue
        alerts.append(
            UnreadOrder(
                order_id=str(o.order_id),
                kind=o.kind,
                title=o.title,
                valid_on=o.valid_on,
                issued_by_name=o.issued_by_name,
                issued_at=o.issued_at,
                due_at=due,
                after_last_sync=received is None or due > received,
            )
        )
    alerts.sort(key=lambda a: a.issued_at)
    return FleetUnreadOrders(
        vessel_id=r.vessel_imo,
        utc_offset_min=utc_offset_min,
        unread_after_min=unread_after_min,
        last_received_at=received,
        alerts=tuple(alerts),
    )


def overview(
    data_dir: Path,
    vessel_names: Mapping[str, str],
    vessel_tz: Mapping[str, int],
    now: datetime,
    days: int = OVERVIEW_DAYS,
    grace_hours: int = DEFAULT_GRACE_HOURS,
    unread_after_min: int = DEFAULT_UNREAD_AFTER_MIN,
    sync_stale_hours: int = DEFAULT_SYNC_STALE_HOURS,
) -> FleetOverview:
    rows: list[VesselOverview] = []
    for imo, name in vessel_names.items():
        r = FleetReader(data_dir, imo)
        tz = vessel_tz.get(imo, 0)
        head, received = r.head()
        end = now.astimezone(_tz(tz)).date()
        start = end - timedelta(days=days - 1)
        watches = r.missing_watches((Book.DECK, Book.ENGINE), start, end, tz, now).alerts
        pages = countersign_overdue(r, start, end, tz, now, grace_hours).alerts
        orders = unread_orders(r, tz, now, unread_after_min).alerts
        confirmed = [len([a for a in g if not a.after_last_sync]) for g in (watches, pages, orders)]
        rows.append(
            VesselOverview(
                vessel_id=imo,
                name=name,
                mirror_head=head,
                last_received_at=received,
                utc_offset_min=tz,
                sync_stale=received is None or now - received > timedelta(hours=sync_stale_hours),
                missing_watches=confirmed[0],
                countersign_overdue=confirmed[1],
                unread_orders=confirmed[2],
                not_synced_yet=len(watches) + len(pages) + len(orders) - sum(confirmed),
                urgent=sum(confirmed),
            )
        )
    rows.sort(key=lambda v: (-v.urgent, not v.sync_stale, v.name))
    return FleetOverview(
        generated_at=now,
        days=days,
        grace_hours=grace_hours,
        unread_after_min=unread_after_min,
        sync_stale_hours=sync_stale_hours,
        vessels=tuple(rows),
    )


def parse_vessel_tz(items: list[str]) -> dict[str, int]:
    out: dict[str, int] = {}
    for item in items:
        imo, _, minutes = item.partition(":")
        try:
            value = int(minutes)
        except ValueError as e:
            raise ValueError(f"vessel_tz must read IMO:minutes, got {item!r}") from e
        if not -14 * 60 <= value <= 14 * 60:
            raise ValueError(f"UTC offset out of range for {imo}")
        out[imo] = value
    return out


def add_routes(
    router: Any,
    reader: Callable[..., FleetReader],
    vessel_names: Mapping[str, str],
    data_dir: Path,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> None:
    """GET only, on the fleet router (office token already required):

    - ``/overview?vessel_tz=IMO:minutes&days=&grace_hours=&unread_after_min=&sync_stale_hours=``
    - ``/vessels/{id}/countersign-overdue?from=&to=&tz=&grace_hours=``
    - ``/vessels/{id}/unread-orders?tz=&unread_after_min=``
    """
    from fastapi import Depends, HTTPException, Query

    def bad(e: ValueError) -> HTTPException:
        return HTTPException(422, {"error": "invalid_period", "message": str(e)})

    @router.get("/overview", response_model=FleetOverview)
    def fleet_overview(
        vessel_tz: Annotated[list[str] | None, Query()] = None,
        days: Annotated[int, Query(ge=1, le=MAX_RANGE_DAYS)] = OVERVIEW_DAYS,
        grace_hours: Annotated[int, Query(ge=0, le=24 * 14)] = DEFAULT_GRACE_HOURS,
        unread_after_min: Annotated[int, Query(ge=0, le=24 * 60)] = DEFAULT_UNREAD_AFTER_MIN,
        sync_stale_hours: Annotated[int, Query(ge=1, le=24 * 30)] = DEFAULT_SYNC_STALE_HOURS,
    ) -> FleetOverview:
        try:
            tz = parse_vessel_tz(vessel_tz or [])
        except ValueError as e:
            raise bad(e) from e
        return overview(data_dir, vessel_names, tz, clock(), days, grace_hours, unread_after_min, sync_stale_hours)

    @router.get("/vessels/{vessel_id}/countersign-overdue", response_model=FleetCountersignOverdue)
    def overdue(
        r: Annotated[FleetReader, Depends(reader)],
        start: Annotated[date, Query(alias="from")],
        end: Annotated[date, Query(alias="to")],
        tz: Annotated[int, Query(ge=-14 * 60, le=14 * 60)] = 0,
        grace_hours: Annotated[int, Query(ge=0, le=24 * 14)] = DEFAULT_GRACE_HOURS,
    ) -> FleetCountersignOverdue:
        try:
            return countersign_overdue(r, start, end, tz, clock(), grace_hours)
        except ValueError as e:
            raise bad(e) from e

    @router.get("/vessels/{vessel_id}/unread-orders", response_model=FleetUnreadOrders)
    def unread(
        r: Annotated[FleetReader, Depends(reader)],
        tz: Annotated[int, Query(ge=-14 * 60, le=14 * 60)] = 0,
        unread_after_min: Annotated[int, Query(ge=0, le=24 * 60)] = DEFAULT_UNREAD_AFTER_MIN,
    ) -> FleetUnreadOrders:
        return unread_orders(r, tz, clock(), unread_after_min)
