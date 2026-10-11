"""Fleet log reading for the office dashboard: read-only, over the mirrors the
office sync service keeps (``sync.office``).

Every SQLite file is opened with ``mode=ro``: this module cannot write to a
mirror or to the office chain, whatever a route asks of it. Office
corrections go through ``POST /v1/vessels/{imo}/corrections`` on the sync
service and stay separate revisions.

A page is the one the master countersigns on board (``countersign``): one
book, one ship's date. Its countersignature state is worked out the same way
as on board, so a countersignature that no longer matches the page reads as
``stale`` here too, never as valid.
"""

# No `from __future__ import annotations`: FastAPI reads the annotations at runtime.

import hmac
import sqlite3
from collections import defaultdict
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Any
from uuid import UUID

from pydantic import AwareDatetime, Field

from .countersign import _tz, current_sign_hash, fold_page, page_entries, page_status, page_stream_id
from .events import (
    EventEnvelope,
    LogEvent,
    OrderAcknowledged,
    OrderIssued,
    PageCountersigned,
    TmsaTagged,
    TmsaTagRemoved,
)
from .models import Book, FieldValue, Model, Rank
from .projection import EntryState, EntryStatus, InvalidTransition, fold
from .sync.protocol import ChainHead
from .validation import MissingWatch, find_missing_watches

MAX_RANGE_DAYS = 31
_IN_CHUNK = 500


class CountersignState(StrEnum):
    NONE = "none"  # not countersigned
    VALID = "valid"  # the latest countersignature covers the page as it is now
    STALE = "stale"  # countersigned, but the page changed since: not valid
    INVALID = "invalid"  # the countersignature chain does not check out


class FleetVessel(Model):
    vessel_id: str = Field(description="IMO number.")
    name: str
    mirror_head: ChainHead
    last_received_at: AwareDatetime | None = Field(description="When the last ship event reached the office.")


class EntrySignature(Model):
    signer_name: str
    signer_rank: Rank
    signed_at: AwareDatetime
    sign_hash: str


class FleetEntry(Model):
    entry_id: UUID
    revision: int
    status: EntryStatus
    entry_code: str
    title: str
    occurred_at: AwareDatetime
    fields: dict[str, FieldValue]
    remarks: str
    latitude: float | None
    longitude: float | None
    nmea_status: str
    signature: EntrySignature | None = Field(description="Signature on the current revision; None if not signed.")
    office_revisions: int = Field(description="Office correction revisions kept beside the entry.")


class FleetPage(Model):
    date: date
    entries: tuple[FleetEntry, ...]
    unsigned_count: int = Field(description="Entries on the page waiting for the officer's signature.")
    countersign_state: CountersignState
    countersignature: PageCountersigned | None = Field(description="The latest countersignature, if any.")


class MissingWatchAlert(MissingWatch):
    ship_date: date = Field(description="The ship's date the watch belongs to.")
    after_last_sync: bool = Field(
        description="The watch ended after the last event the ship synced: the entry may only be unsynced."
    )


class FleetMissingWatches(Model):
    vessel_id: str
    start: date
    end: date
    utc_offset_min: int
    mirror_head: ChainHead
    last_received_at: AwareDatetime | None
    alerts: tuple[MissingWatchAlert, ...]


class FleetLogbook(Model):
    vessel_id: str
    book_type: Book
    start: date
    end: date
    utc_offset_min: int
    signed_only: bool
    mirror_head: ChainHead
    last_received_at: AwareDatetime | None
    pages: tuple[FleetPage, ...] = Field(description="Days with entries or a countersignature, oldest first.")


def _connect_ro(path: Path) -> sqlite3.Connection | None:
    if not path.exists():
        return None
    db = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, check_same_thread=False)
    db.execute("PRAGMA busy_timeout=5000")
    return db


def _chunks(items: Sequence[str]) -> Iterator[Sequence[str]]:
    for i in range(0, len(items), _IN_CHUNK):
        yield items[i : i + _IN_CHUNK]


class FleetReader:
    """Reads one vessel's mirror (``data_dir/<imo>/``). A vessel that has not
    synced yet reads as empty."""

    def __init__(self, data_dir: Path, vessel_imo: str) -> None:
        self.dir = data_dir / vessel_imo
        self.vessel_imo = vessel_imo

    @contextmanager
    def _open(self) -> Iterator[tuple[sqlite3.Connection | None, sqlite3.Connection | None]]:
        mirror = _connect_ro(self.dir / "ship-mirror.sqlite")
        office = _connect_ro(self.dir / "office.sqlite")
        try:
            yield mirror, office
        finally:
            for db in (mirror, office):
                if db is not None:
                    db.close()

    def head(self) -> tuple[ChainHead, datetime | None]:
        with self._open() as (mirror, _):
            return self._head(mirror)

    @staticmethod
    def _head(mirror: sqlite3.Connection | None) -> tuple[ChainHead, datetime | None]:
        if mirror is None:
            return ChainHead.genesis(), None
        row = mirror.execute("SELECT sequence, hash, received_at FROM ship_events ORDER BY sequence DESC LIMIT 1")
        r = row.fetchone()
        if r is None:
            return ChainHead.genesis(), None
        return ChainHead(sequence=r[0], hash=r[1]), datetime.fromisoformat(r[2])

    def events(self) -> list[EventEnvelope]:
        """The whole mirrored ship chain from sequence 1 (read-only), e.g. to rebuild an inspector export."""
        with self._open() as (mirror, _):
            if mirror is None:
                return []
            rows = mirror.execute("SELECT body FROM ship_events ORDER BY sequence").fetchall()
        return [EventEnvelope.model_validate_json(r[0]) for r in rows]

    def orders(self) -> list[tuple[OrderIssued, list[OrderAcknowledged]]]:
        """Every order in the mirror with the acknowledgements that name its exact
        text (``order_sign_hash``), oldest first."""
        with self._open() as (mirror, _):
            if mirror is None:
                return []
            rows = mirror.execute(
                "SELECT body FROM ship_events WHERE json_extract(body, '$.payload.event_type')"
                " IN ('OrderIssued', 'OrderAcknowledged') ORDER BY sequence"
            ).fetchall()
        issued: dict[UUID, OrderIssued] = {}
        acks: dict[UUID, list[OrderAcknowledged]] = defaultdict(list)
        for (body,) in rows:
            payload = EventEnvelope.model_validate_json(body).payload
            if isinstance(payload, OrderIssued):
                issued.setdefault(payload.order_id, payload)
            elif isinstance(payload, OrderAcknowledged):
                acks[payload.order_id].append(payload)
        return [(o, [a for a in acks[oid] if a.order_sign_hash == o.sign_hash]) for oid, o in issued.items()]

    def tmsa_events(self) -> list[TmsaTagged | TmsaTagRemoved]:
        """The TMSA evidence tags and removals in the mirror, oldest first."""
        with self._open() as (mirror, _):
            if mirror is None:
                return []
            rows = mirror.execute(
                "SELECT body FROM ship_events WHERE json_extract(body, '$.payload.event_type')"
                " IN ('TmsaTagged', 'TmsaTagRemoved') ORDER BY sequence"
            ).fetchall()
        return [EventEnvelope.model_validate_json(r[0]).payload for r in rows]  # type: ignore[misc]

    def logbook(self, book: Book, start: date, end: date, utc_offset_min: int, signed_only: bool) -> FleetLogbook:
        if end < start:
            raise ValueError("'to' is before 'from'")
        if (end - start).days + 1 > MAX_RANGE_DAYS:
            raise ValueError(f"at most {MAX_RANGE_DAYS} days at a time")
        days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
        with self._open() as (mirror, office):
            head, received = self._head(mirror)
            pages: list[FleetPage] = []
            if mirror is not None:
                states = self._states(mirror, book, start, end, utc_offset_min)
                pending = self._office_pending(office, states)
                for day in days:
                    page = self._page(mirror, states, pending, book, day, utc_offset_min, signed_only)
                    if page is not None:
                        pages.append(page)
        return FleetLogbook(
            vessel_id=self.vessel_imo,
            book_type=book,
            start=start,
            end=end,
            utc_offset_min=utc_offset_min,
            signed_only=signed_only,
            mirror_head=head,
            last_received_at=received,
            pages=tuple(pages),
        )

    def missing_watches(
        self, books: Sequence[Book], start: date, end: date, utc_offset_min: int, now: datetime
    ) -> FleetMissingWatches:
        """Watches (``validation.WATCHES``, ship's time) with no entry in the mirror,
        by the same rule the ship uses. Dismissed drafts do not count; watches not
        over at ``now`` are left out."""
        if end < start:
            raise ValueError("'to' is before 'from'")
        if (end - start).days + 1 > MAX_RANGE_DAYS:
            raise ValueError(f"at most {MAX_RANGE_DAYS} days at a time")
        days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
        alerts: list[MissingWatchAlert] = []
        with self._open() as (mirror, _):
            head, received = self._head(mirror)
            times: dict[Book, list[datetime]] = {b: [] for b in books}
            if mirror is not None:
                for b in books:
                    states = self._states(mirror, b, start, end, utc_offset_min)
                    times[b] = [s.current.occurred_at for s in states.values() if s.status is not EntryStatus.DISMISSED]
        for day in days:
            for m in find_missing_watches(times, day, utc_offset_min, now):
                alerts.append(
                    MissingWatchAlert(
                        **m.model_dump(), ship_date=day, after_last_sync=received is None or m.ends_at > received
                    )
                )
        alerts.sort(key=lambda a: (a.starts_at, a.book.value))
        return FleetMissingWatches(
            vessel_id=self.vessel_imo,
            start=start,
            end=end,
            utc_offset_min=utc_offset_min,
            mirror_head=head,
            last_received_at=received,
            alerts=tuple(alerts),
        )

    # --- internals -----------------------------------------------------------

    def _states(
        self, mirror: sqlite3.Connection, book: Book, start: date, end: date, utc_offset_min: int
    ) -> dict[UUID, EntryState]:
        """Entries of ``book`` that may fall in the period: created in it, or
        with ``occurred_at`` corrected since (the correction may move them in)."""
        tz = _tz(utc_offset_min)
        lo = datetime.combine(start, datetime.min.time(), tz)
        hi = datetime.combine(end + timedelta(days=1), datetime.min.time(), tz)
        created = mirror.execute(
            "SELECT stream_id, json_extract(body, '$.payload.entry.occurred_at') FROM ship_events"
            " WHERE json_extract(body, '$.payload.event_type') = 'LogCreated'"
            " AND json_extract(body, '$.payload.entry.book') = ?",
            (book.value,),
        ).fetchall()
        moved = {
            r[0]
            for r in mirror.execute(
                "SELECT DISTINCT stream_id FROM ship_events"
                " WHERE json_extract(body, '$.payload.event_type') = 'LogCorrectionRequested'"
                " AND json_extract(body, '$.payload.correction.field') = 'occurred_at'"
            )
        }
        candidates = [sid for sid, at in created if sid in moved or lo <= datetime.fromisoformat(at) < hi]
        events: dict[UUID, list[LogEvent]] = defaultdict(list)
        for chunk in _chunks(candidates):
            marks = ",".join("?" * len(chunk))
            for (body,) in mirror.execute(
                f"SELECT body FROM ship_events WHERE stream_id IN ({marks}) ORDER BY sequence", tuple(chunk)
            ):
                env = EventEnvelope.model_validate_json(body)
                events[env.stream_id].append(env.payload)  # type: ignore[arg-type]
        states = {sid: fold(evs) for sid, evs in events.items()}
        return {sid: s for sid, s in states.items() if s is not None}

    def _office_pending(self, office: sqlite3.Connection | None, states: Mapping[UUID, EntryState]) -> dict[UUID, int]:
        """Office corrections written but not yet back in the ship chain."""
        if office is None or not states:
            return {}
        out: dict[UUID, int] = defaultdict(int)
        ids = [str(i) for i in states]
        for chunk in _chunks(ids):
            marks = ",".join("?" * len(chunk))
            for (body,) in office.execute(f"SELECT body FROM events WHERE stream_id IN ({marks})", tuple(chunk)):
                env = EventEnvelope.model_validate_json(body)
                correction = getattr(env.payload, "correction", None)
                if correction is None:
                    continue
                known = {c.correction_id for c in states[env.stream_id].office_revisions}
                if correction.correction_id not in known:
                    out[env.stream_id] += 1
        return out

    def _page(
        self,
        mirror: sqlite3.Connection,
        states: Mapping[UUID, EntryState],
        pending: Mapping[UUID, int],
        book: Book,
        day: date,
        utc_offset_min: int,
        signed_only: bool,
    ) -> FleetPage | None:
        entries = page_entries(states.values(), book, day, utc_offset_min)
        stream = page_stream_id(self.vessel_imo, book, day, utc_offset_min)
        rows = mirror.execute(
            "SELECT body FROM ship_events WHERE stream_id = ? ORDER BY sequence", (str(stream),)
        ).fetchall()
        if not entries and not rows:
            return None
        raw = [EventEnvelope.model_validate_json(r[0]).payload for r in rows]
        try:
            history = fold_page(raw)  # type: ignore[arg-type]
        except InvalidTransition:
            status = None
        else:
            status = page_status(book, day, utc_offset_min, entries, history)
        if status is None:
            state, latest = CountersignState.INVALID, raw[-1] if raw else None
        elif status.countersigned:
            state, latest = CountersignState.VALID, status.countersignatures[-1]
        elif status.stale:
            state, latest = CountersignState.STALE, status.countersignatures[-1]
        else:
            state, latest = CountersignState.NONE, None
        shown = [states[e.entry_id] for e in entries]
        if signed_only:
            shown = [s for s in shown if current_sign_hash(s) is not None]
        return FleetPage(
            date=day,
            entries=tuple(_entry(s, pending.get(s.current.entry_id, 0)) for s in shown),
            unsigned_count=sum(1 for e in entries if e.status is not EntryStatus.SIGNED),
            countersign_state=state,
            countersignature=latest,  # type: ignore[arg-type]
        )


def _entry(s: EntryState, office_pending: int) -> FleetEntry:
    snap = s.current.nmea_snapshot
    sig = s.signatures[-1] if current_sign_hash(s) is not None else None
    return FleetEntry(
        entry_id=s.current.entry_id,
        revision=s.revision,
        status=s.status,
        entry_code=s.current.entry_code,
        title=s.current.title,
        occurred_at=s.current.occurred_at,
        fields=s.current.fields,
        remarks=s.current.remarks,
        latitude=snap.latitude,
        longitude=snap.longitude,
        nmea_status=snap.status,
        signature=EntrySignature(
            signer_name=sig.signer_name, signer_rank=sig.signer_rank, signed_at=sig.signed_at, sign_hash=sig.sign_hash
        )
        if sig
        else None,
        office_revisions=len(s.office_revisions) + office_pending,
    )


# --- HTTP --------------------------------------------------------------------


def create_router(
    data_dir: Path,
    vessel_names: Mapping[str, str],
    office_token: Any,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    particulars: Mapping[str, Any] | None = None,
    public_url: str | None = None,
) -> Any:
    """Read-only fleet routes for office staff, behind the office token:

    - ``GET /v1/fleet/vessels``
    - ``GET /v1/fleet/vessels/{vessel_id}/logbooks?book_type=&from=&to=&tz=&signed_only=``
    - ``GET /v1/fleet/vessels/{vessel_id}/missing-watches?from=&to=&tz=&book=``: watches
      with no entry, the day cut at the ship's ``tz`` (UTC offset, minutes)

    ``vessel_names`` maps each IMO number the office syncs with to its name.
    ``particulars`` maps an IMO number to its ``VesselParticulars`` (page header of the PDFs; the name
    alone when missing); ``public_url`` is the office address printed in the PDF QR codes (the
    request's own address when None). The inspection and PDF routes are in ``fleet_inspection``.
    """
    from typing import Annotated

    from fastapi import APIRouter, Depends, Header, HTTPException, Query

    from .office_login import credential

    office_cred = credential(office_token)

    def office_auth(authorization: str | None = Header(default=None)) -> None:
        scheme, _, token = (authorization or "").partition(" ")
        if scheme.lower() != "bearer" or not office_cred.accepts(token):
            raise HTTPException(401, {"error": "office_token", "message": "office token missing or wrong"})

    def reader(vessel_id: str) -> FleetReader:
        if vessel_id not in vessel_names:
            raise HTTPException(404, {"error": "unknown_vessel", "message": "unknown vessel"})
        return FleetReader(data_dir, vessel_id)

    router = APIRouter(prefix="/v1/fleet", tags=["fleet"], dependencies=[Depends(office_auth)])

    @router.get("/vessels", response_model=list[FleetVessel])
    def vessels() -> list[FleetVessel]:
        out = []
        for imo, name in sorted(vessel_names.items(), key=lambda kv: kv[1]):
            head, received = FleetReader(data_dir, imo).head()
            out.append(FleetVessel(vessel_id=imo, name=name, mirror_head=head, last_received_at=received))
        return out

    @router.get("/vessels/{vessel_id}/logbooks", response_model=FleetLogbook)
    def logbooks(
        r: Annotated[FleetReader, Depends(reader)],
        book_type: Book,
        start: Annotated[date, Query(alias="from")],
        end: Annotated[date, Query(alias="to")],
        tz: Annotated[int, Query(ge=-14 * 60, le=14 * 60)] = 0,
        signed_only: bool = True,
    ) -> FleetLogbook:
        try:
            return r.logbook(book_type, start, end, tz, signed_only)
        except ValueError as e:
            raise HTTPException(422, {"error": "invalid_period", "message": str(e)}) from e

    @router.get("/vessels/{vessel_id}/missing-watches", response_model=FleetMissingWatches)
    def missing_watches(
        r: Annotated[FleetReader, Depends(reader)],
        start: Annotated[date, Query(alias="from")],
        end: Annotated[date, Query(alias="to")],
        tz: Annotated[int, Query(ge=-14 * 60, le=14 * 60)] = 0,
        book: Annotated[list[Book] | None, Query()] = None,
    ) -> FleetMissingWatches:
        try:
            return r.missing_watches(book or (Book.DECK, Book.ENGINE), start, end, tz, clock())
        except ValueError as e:
            raise HTTPException(422, {"error": "invalid_period", "message": str(e)}) from e

    from .fleet_alerts import add_routes

    add_routes(router, reader, vessel_names, data_dir, clock)

    from .fleet_inspection import add_routes as add_inspection_routes

    add_inspection_routes(router, reader, vessel_names, particulars or {}, public_url, clock)

    from .tmsa_router import add_office_routes

    add_office_routes(router, reader)
    return router
