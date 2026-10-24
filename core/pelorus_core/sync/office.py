"""Office end of the sync: a verified mirror of each ship chain, the office's
own chain of correction revisions, and the HTTP API both ends talk over.

Per vessel, under ``data_dir/<imo>/``:

- ``ship-mirror.sqlite``: the ship chain exactly as the ship sealed it.
  Append-only like the ship store; a batch is accepted only if it links to
  the mirror head and every hash checks out.
- ``office.sqlite``: an ordinary ``SqliteEventStore`` holding only events
  the office wrote (``origin=office``), in the office's own chain.

Run with ``uvicorn`` over ``create_app(...)``. TLS is the reverse proxy's job.
"""

# No `from __future__ import annotations` here: FastAPI reads the route
# annotations (including the local Annotated dependencies) at runtime.

import hmac
import sqlite3
import threading
import time
from collections import deque
from collections.abc import AsyncIterator, Callable, Iterator, Mapping
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime
from itertools import islice
from pathlib import Path
from typing import Annotated, Any
from uuid import UUID, uuid4

from ..api_docs import api_docs_off
from ..events import GENESIS_HASH, EventEnvelope, LogCorrectionRequested, NewEvent
from ..hashing import ChainError
from ..models import CORRECTABLE_TOP_LEVEL, SHA256_HEX, Book, CorrectionEvent, Origin
from ..projection import EntryState, apply, current_value, fold
from ..store import SqliteEventStore
from .protocol import (
    MAX_BATCH,
    ChainHead,
    CorrectionRequest,
    OfficeAck,
    OfficeEventsPage,
    PushBatch,
    Rejection,
    verify_segment,
)

_MIRROR_SCHEMA = """
CREATE TABLE IF NOT EXISTS ship_events (
    sequence  INTEGER PRIMARY KEY,
    event_id  TEXT NOT NULL UNIQUE,
    stream_id TEXT NOT NULL,
    hash      TEXT NOT NULL UNIQUE,
    body      TEXT NOT NULL,
    received_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ship_events_stream ON ship_events (stream_id, sequence);
CREATE TRIGGER IF NOT EXISTS ship_events_no_update BEFORE UPDATE ON ship_events
BEGIN SELECT RAISE(ABORT, 'mirror is append-only'); END;
CREATE TRIGGER IF NOT EXISTS ship_events_no_delete BEFORE DELETE ON ship_events
BEGIN SELECT RAISE(ABORT, 'mirror is append-only'); END;
CREATE TABLE IF NOT EXISTS office_ack (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    through_sequence INTEGER NOT NULL,
    acked_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS office_rejections (
    event_id TEXT PRIMARY KEY,
    reason   TEXT NOT NULL,
    received_at TEXT NOT NULL
);
"""


class ChainGap(Exception):
    """The batch starts after the mirror head; the ship should resend from the head."""


class ChainDiverged(Exception):
    """The ship's history and the mirror disagree on an event both hold.
    Never resolved automatically: a person has to look at it."""


def _utcnow() -> datetime:
    return datetime.now(UTC)


class OfficeVessel:
    def __init__(
        self, data_dir: Path, vessel_imo: str, device_id: str = "office", clock: Callable[[], datetime] = _utcnow
    ) -> None:
        data_dir.mkdir(parents=True, exist_ok=True)
        self.vessel_imo = vessel_imo
        self.device_id = device_id
        self.clock = clock
        self._db = sqlite3.connect(str(data_dir / "ship-mirror.sqlite"), isolation_level=None, check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA busy_timeout=5000")
        self._db.execute("PRAGMA synchronous=FULL")
        self._db.executescript(_MIRROR_SCHEMA)
        self.office = SqliteEventStore(str(data_dir / "office.sqlite"))
        self._lock = threading.Lock()

    def close(self) -> None:
        self._db.close()
        self.office.close()

    # --- ship chain mirror ---------------------------------------------------

    def ship_head(self) -> ChainHead:
        row = self._db.execute("SELECT sequence, hash FROM ship_events ORDER BY sequence DESC LIMIT 1").fetchone()
        return ChainHead(sequence=row[0], hash=row[1]) if row else ChainHead.genesis()

    def receive(self, batch: PushBatch) -> ChainHead:
        """Accept ship events that continue the mirror. Events the mirror
        already holds may be resent (a lost ack) and must match exactly."""
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                head = self._receive(batch)
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
            return head

    def _receive(self, batch: PushBatch) -> ChainHead:
        head = self.ship_head()
        if batch.after.sequence > head.sequence:
            raise ChainGap(f"mirror is at {head.sequence}, batch starts after {batch.after.sequence}")
        if self._hash_at(batch.after.sequence) != batch.after.hash:
            raise ChainDiverged(f"ship and office disagree at sequence {batch.after.sequence}")
        new_head = verify_segment(batch.events, batch.after)
        received_at = self.clock().isoformat()
        for env in batch.events:
            if env.sequence <= head.sequence:
                if self._hash_at(env.sequence) != env.hash:
                    raise ChainDiverged(f"ship and office disagree at sequence {env.sequence}")
                continue
            if env.vessel_imo != self.vessel_imo:
                raise ChainError(f"event {env.event_id} belongs to vessel {env.vessel_imo}")
            try:
                self._db.execute(
                    "INSERT INTO ship_events (sequence, event_id, stream_id, hash, body, received_at)"
                    " VALUES (?, ?, ?, ?, ?, ?)",
                    (env.sequence, str(env.event_id), str(env.stream_id), env.hash, env.model_dump_json(), received_at),
                )
            except sqlite3.IntegrityError as e:
                raise ChainError(f"event {env.event_id} at sequence {env.sequence}: {e}") from e
        return new_head if new_head.sequence > head.sequence else head

    def _hash_at(self, sequence: int) -> str | None:
        if sequence == 0:
            return GENESIS_HASH
        row = self._db.execute("SELECT hash FROM ship_events WHERE sequence = ?", (sequence,)).fetchone()
        return row[0] if row else None

    def ship_events(self, after: int = 0, limit: int = MAX_BATCH) -> list[EventEnvelope]:
        rows = self._db.execute(
            "SELECT body FROM ship_events WHERE sequence > ? ORDER BY sequence LIMIT ?", (after, limit)
        ).fetchall()
        return [EventEnvelope.model_validate_json(r[0]) for r in rows]

    def iter_ship_events(self) -> Iterator[EventEnvelope]:
        """The whole mirrored ship chain from sequence 1, read page by page
        (e.g. to rebuild an inspector export and check its page seals)."""
        after = 0
        while page := self.ship_events(after):
            yield from page
            after = page[-1].sequence

    def entry_state(self, entry_id: UUID) -> EntryState:
        """The entry as the ship holds it (the ship record wins)."""
        rows = self._db.execute(
            "SELECT body FROM ship_events WHERE stream_id = ? ORDER BY sequence", (str(entry_id),)
        ).fetchall()
        state = fold(EventEnvelope.model_validate_json(r[0]).payload for r in rows)  # type: ignore[misc]
        if state is None:
            raise KeyError(entry_id)
        return state

    # --- office chain --------------------------------------------------------

    def add_correction(self, req: CorrectionRequest) -> EventEnvelope:
        """Write an office correction revision against the entry as last
        received from the ship. It reaches the ship on its next sync."""
        if not req.field.startswith("fields.") and req.field not in CORRECTABLE_TOP_LEVEL:
            raise ValueError(f"field must be 'fields.<key>' or one of {CORRECTABLE_TOP_LEVEL}")
        with self._lock:
            state = self.entry_state(req.entry_id)
            correction = CorrectionEvent(
                correction_id=uuid4(),
                entry_id=req.entry_id,
                base_revision=state.revision,
                field=req.field,
                original_value=current_value(state.current, req.field),
                amended_value=req.amended_value,
                amended_unit=req.amended_unit,
                amendment_reason=req.reason,
                author_id=req.author_id,
                corrected_at=self.clock(),
                origin=Origin.OFFICE,
            )
            payload = LogCorrectionRequested(correction=correction)
            apply(state, payload)  # raises InvalidTransition before anything is written
            new = NewEvent(
                event_id=uuid4(),
                stream_id=req.entry_id,
                vessel_imo=self.vessel_imo,
                actor_id=req.author_id,
                device_id=self.device_id,
                origin=Origin.OFFICE,
                recorded_at=self.clock(),
                payload=payload,
            )
            return self.office.append(new, self.office.stream_version(req.entry_id))

    def office_head(self) -> ChainHead:
        sequence, hash_ = self.office.head()
        return ChainHead(sequence=sequence, hash=hash_)

    def office_events(self, after: int = 0, limit: int = MAX_BATCH) -> OfficeEventsPage:
        events = tuple(islice(self.office.read_all(after), min(limit, MAX_BATCH)))
        return OfficeEventsPage(events=events, head=self.office_head())

    def record_ack(self, ack: OfficeAck) -> None:
        if ack.through_sequence > self.office_head().sequence:
            raise ChainGap(f"ack through {ack.through_sequence}, office chain ends at {self.office_head().sequence}")
        now = self.clock().isoformat()
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                self._db.execute(
                    "INSERT INTO office_ack (id, through_sequence, acked_at) VALUES (1, ?, ?)"
                    " ON CONFLICT (id) DO UPDATE SET acked_at = excluded.acked_at,"
                    " through_sequence = MAX(through_sequence, excluded.through_sequence)",
                    (ack.through_sequence, now),
                )
                self._db.executemany(
                    "INSERT OR IGNORE INTO office_rejections (event_id, reason, received_at) VALUES (?, ?, ?)",
                    [(str(r.event_id), r.reason, now) for r in ack.rejected],
                )
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise

    def office_acked_through(self) -> int:
        row = self._db.execute("SELECT through_sequence FROM office_ack WHERE id = 1").fetchone()
        return row[0] if row else 0

    def rejections(self) -> list[Rejection]:
        rows = self._db.execute("SELECT event_id, reason FROM office_rejections ORDER BY received_at").fetchall()
        return [Rejection(event_id=UUID(r[0]), reason=r[1]) for r in rows]


class RateLimiter:
    """Sliding one-minute window, per client and overall. Guards the public
    verification endpoint against guessing and against load: each check
    rebuilds a whole export from the mirror."""

    def __init__(self, per_client: int, overall: int, clock: Callable[[], float] = time.monotonic) -> None:
        self.per_client = per_client
        self.overall = overall
        self.clock = clock
        self._hits: dict[str, deque[float]] = {}
        self._all: deque[float] = deque()
        self._lock = threading.Lock()

    def allow(self, client: str) -> bool:
        now = self.clock()
        with self._lock:
            for q in (self._all, *self._hits.values()):
                while q and q[0] <= now - 60:
                    q.popleft()
            self._hits = {k: q for k, q in self._hits.items() if q}
            mine = self._hits.setdefault(client, deque())
            if len(mine) >= self.per_client or len(self._all) >= self.overall:
                return False
            mine.append(now)
            self._all.append(now)
            return True


# --- HTTP API ----------------------------------------------------------------


def create_app(
    data_dir: Path,
    vessel_tokens: Mapping[str, str],
    office_token: Any,
    clock: Callable[[], datetime] = _utcnow,
    verify_limiter: RateLimiter | None = None,
):
    """The office sync service.

    ``vessel_tokens`` maps each vessel's IMO number to the bearer token its
    ship service presents; ``office_token`` is for office staff endpoints
    (corrections, status). Unknown vessels are 404.

    ``GET /v1/vessels/{imo}/reports/verify`` is the one public endpoint: the
    link in an inspector PDF's QR code. It answers match / no match /
    unverifiable for one page seal and shows no record content. It is rate
    limited per client address (behind a reverse proxy, limit there too).
    """
    from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
    from fastapi.responses import HTMLResponse, JSONResponse

    from ..projection import InvalidTransition

    limiter = verify_limiter or RateLimiter(per_client=20, overall=120)
    vessels: dict[str, OfficeVessel] = {}
    vessels_lock = threading.Lock()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        yield
        for v in vessels.values():
            v.close()

    app = FastAPI(title="Pelorus office sync", version="1", lifespan=lifespan, **api_docs_off())

    def vessel(imo: str) -> OfficeVessel:
        if imo not in vessel_tokens:
            raise HTTPException(404, "unknown vessel")
        with vessels_lock:
            if imo not in vessels:
                vessels[imo] = OfficeVessel(data_dir / imo, imo, clock=clock)
            return vessels[imo]

    def _bearer(authorization: str | None) -> str:
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(401, "missing bearer token")
        return authorization[7:]

    def ship_auth(imo: str, authorization: str | None = Header(default=None)) -> OfficeVessel:
        v = vessel(imo)
        if not hmac.compare_digest(_bearer(authorization), vessel_tokens[imo]):
            raise HTTPException(403, "bad vessel token")
        return v

    from ..office_login import credential

    office_cred = credential(office_token)

    def office_auth(imo: str, authorization: str | None = Header(default=None)) -> OfficeVessel:
        v = vessel(imo)
        if not office_cred.accepts(_bearer(authorization)):
            raise HTTPException(403, "bad office token")
        return v

    ShipVessel = Annotated[OfficeVessel, Depends(ship_auth)]
    OfficeStaff = Annotated[OfficeVessel, Depends(office_auth)]

    def conflict(kind: str, message: str, head: ChainHead) -> HTTPException:
        return HTTPException(409, {"error": kind, "message": message, "head": head.model_dump()})

    @app.get("/v1/vessels/{imo}/ship-chain/head", response_model=ChainHead)
    def get_ship_head(v: ShipVessel) -> ChainHead:
        return v.ship_head()

    @app.get("/v1/vessels/{imo}/ship-chain", response_model=list[EventEnvelope])
    def get_ship_events(
        v: ShipVessel,
        after: Annotated[int, Query(ge=0)] = 0,
        limit: Annotated[int, Query(ge=1, le=MAX_BATCH)] = MAX_BATCH,
    ) -> list[EventEnvelope]:
        """The mirrored ship chain, for rebuilding a ship whose own database was lost (``restore``)."""
        return v.ship_events(after, limit)

    @app.post("/v1/vessels/{imo}/ship-chain", response_model=ChainHead)
    def push_ship_events(batch: PushBatch, v: ShipVessel) -> ChainHead:
        try:
            return v.receive(batch)
        except ChainGap as e:
            raise conflict("gap", str(e), v.ship_head()) from e
        except ChainDiverged as e:
            raise conflict("diverged", str(e), v.ship_head()) from e
        except ChainError as e:
            raise HTTPException(422, {"error": "chain", "message": str(e)}) from e

    @app.get("/v1/vessels/{imo}/office-events", response_model=OfficeEventsPage)
    def get_office_events(
        v: ShipVessel,
        after: Annotated[int, Query(ge=0)] = 0,
        limit: Annotated[int, Query(ge=1, le=MAX_BATCH)] = MAX_BATCH,
    ) -> OfficeEventsPage:
        return v.office_events(after, limit)

    @app.post("/v1/vessels/{imo}/office-events/ack", status_code=204)
    def ack_office_events(ack: OfficeAck, v: ShipVessel) -> None:
        try:
            v.record_ack(ack)
        except ChainGap as e:
            raise conflict("gap", str(e), v.office_head()) from e

    @app.post("/v1/vessels/{imo}/corrections", response_model=EventEnvelope, status_code=201)
    def post_correction(req: CorrectionRequest, v: OfficeStaff) -> EventEnvelope:
        try:
            return v.add_correction(req)
        except KeyError as e:
            raise HTTPException(404, "entry not received from the ship") from e
        except (InvalidTransition, ValueError) as e:
            raise HTTPException(409, {"error": "rejected", "message": str(e)}) from e

    @app.get("/v1/vessels/{imo}/entries/{entry_id}", response_model=EntryState)
    def get_entry(entry_id: UUID, v: OfficeStaff) -> EntryState:
        try:
            return v.entry_state(entry_id)
        except KeyError as e:
            raise HTTPException(404, "entry not received from the ship") from e

    @app.get("/v1/vessels/{imo}/status")
    def get_status(v: OfficeStaff) -> dict:
        return {
            "ship_head": v.ship_head().model_dump(),
            "office_head": v.office_head().model_dump(),
            "office_acked_through": v.office_acked_through(),
            "rejected": [r.model_dump(mode="json") for r in v.rejections()],
        }

    @app.get("/v1/vessels/{imo}/reports/verify")
    def verify_report_page(
        request: Request,
        imo: str,
        book: Book,
        start: Annotated[date, Query(alias="from")],
        end: Annotated[date, Query(alias="to")],
        through: Annotated[int, Query(ge=1)],
        page: Annotated[int, Query(ge=1, le=10_000)],
        seal: Annotated[str, Query(pattern=SHA256_HEX)],
        tz: Annotated[int, Query(ge=-14 * 60, le=14 * 60)] = 0,
    ):
        client = request.client.host if request.client else "unknown"
        if not limiter.allow(client):
            raise HTTPException(429, "too many verification requests", headers={"Retry-After": "60"})
        v = vessel(imo)
        try:
            from ..reports import ReportRequest
            from ..reports.verify import check_page, verification_html
        except ImportError as e:
            raise HTTPException(503, "report verification is not installed on this server") from e
        try:
            req = ReportRequest(
                vessel_imo=imo, book=book, start=start, end=end, utc_offset_min=tz, through_sequence=through
            )
        except ValueError as e:
            raise HTTPException(422, "invalid period") from e
        result = check_page(v.iter_ship_events(), v.ship_head().sequence, req, page, seal)
        headers = {"Cache-Control": "no-store"}
        if "text/html" in request.headers.get("accept", ""):
            return HTMLResponse(verification_html(result), headers=headers)
        return JSONResponse(result.model_dump(mode="json"), headers=headers)

    return app
