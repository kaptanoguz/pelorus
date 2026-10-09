"""The ship server's NMEA feed as a setting: which source, on or off, and what it is delivering.

The listener and ``NavState`` stay as they are (``listener.py``, ``state.py``). This module owns the one running
instance: it starts it from the saved settings (or from ``PELORUS_NMEA`` while nothing has been saved), restarts
it when the master saves new settings, and reports the live state for the bridge's Settings screen.

Settings live in the ship database (``ship_settings`` row ``nmea``) beside the vessel profile. Routes:

- ``GET /v1/nmea``: the settings, the live status and the last few raw sentences. Anyone on the bridge reads.
- ``PUT /v1/nmea``: save and restart the listener. The master's PIN. 401/423/403 as on ``/v1/auth``.
- ``POST /v1/nmea/test``: open the given source for a few seconds without saving; the master's PIN.
- ``PUT /v1/nmea/override``: cut off sensor data (drafts take no NMEA value, positions are typed by hand) or
  restore it. Any active crew member, no PIN, the name and time are kept.

Nothing here makes a value up: with the feed off, unreachable or silent the snapshot says so (``no_feed``) and
the drafts record that. A serial source needs the device passed through to the container (see ``deploy/README.md``).
"""

# No `from __future__ import annotations`: FastAPI reads the annotations at runtime.

import re
import threading
import time
from collections import deque
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from pelorus_core.models import NmeaSnapshot
from pelorus_core.nmea.listener import (
    LineSource,
    NmeaListener,
    SerialSource,
    TcpSource,
    UdpSource,
    WebSocketSource,
)
from pelorus_core.nmea.state import NavState

BAUD_RATES = (1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200)
RECENT_LINES = 12
_HOST = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9.\-]*[A-Za-z0-9])?$|^[0-9A-Fa-f:]+$")
_DEVICE = re.compile(r"^/dev/[A-Za-z0-9._\-/]+$")
_DEFAULT_PORT = {"udp": 10110, "tcp": 10110, "signalk": 8375, "signalk_ws": 3000}

Kind = Literal["udp", "tcp", "signalk", "signalk_ws", "serial"]


class NmeaConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    enabled: bool = False
    kind: Kind = "udp"
    host: str = Field(default="", max_length=253, description="tcp / signalk: the multiplexer or Signal K server.")
    port: int = Field(default=10110, ge=1, le=65535, description="udp: port to listen on; tcp / signalk: server port.")
    device: str = Field(default="", max_length=120, description="serial: e.g. /dev/ttyUSB0.")
    baud: int = 4800

    @model_validator(mode="after")
    def _fits_kind(self) -> "NmeaConfig":
        if self.kind in ("tcp", "signalk", "signalk_ws") and not _HOST.match(self.host):
            raise ValueError("tcp and signalk need a host name or address")
        if self.kind == "serial":
            if not _DEVICE.match(self.device) or ".." in self.device:
                raise ValueError("serial needs a device under /dev, e.g. /dev/ttyUSB0")
            if self.baud not in BAUD_RATES:
                raise ValueError(f"baud must be one of {', '.join(map(str, BAUD_RATES))}")
        return self

    def feed(self) -> str:
        if self.kind == "udp":
            return f"nmea0183://udp:{self.port}"
        if self.kind == "serial":
            return f"nmea0183://serial:{self.device}"
        scheme = {"tcp": "nmea0183", "signalk": "signalk", "signalk_ws": "signalk-ws"}[self.kind]
        return f"{scheme}://{self.host}:{self.port}"

    def source(self) -> LineSource:
        if self.kind == "udp":
            return UdpSource(self.port)
        if self.kind == "serial":
            return SerialSource(self.device, self.baud)
        if self.kind == "signalk_ws":
            return WebSocketSource(self.host, self.port)
        return TcpSource(self.host, self.port)

    @classmethod
    def from_spec(cls, spec: str) -> "NmeaConfig":
        """The ``PELORUS_NMEA`` form: ``udp:10110``, ``tcp:HOST:PORT``, ``signalk:HOST:PORT``, ``serial:DEV:BAUD``."""
        kind, _, rest = spec.partition(":")
        if kind == "udp":
            return cls(enabled=True, kind="udp", port=int(rest or 10110))
        if kind in ("tcp", "signalk", "signalk_ws"):
            host, _, port = rest.rpartition(":")
            if not host:
                host, port = rest, str(_DEFAULT_PORT[kind])
            return cls(enabled=True, kind=kind, host=host, port=int(port))
        if kind == "serial":
            device, _, baud = rest.partition(":")
            return cls(enabled=True, kind="serial", device=device, baud=int(baud or 4800))
        raise RuntimeError(f"PELORUS_NMEA must start with udp:, tcp:, signalk: or serial:, not {spec!r}")


class RecentLine(BaseModel):
    at: datetime
    text: str


class NmeaStatus(BaseModel):
    """What the listener is doing now. ``state``: off, waiting (nothing received yet), receiving, silent."""

    state: Literal["off", "waiting", "receiving", "silent"]
    # What a draft opened now would get: captured, no_feed, no_fix, invalid_checksum or unavailable.
    nav_status: str
    reason: str | None = None
    feed: str | None = None
    last_line_at: datetime | None = None
    lines: int = 0
    used: int = 0
    rejected: int = 0
    last_error: str | None = None
    source_error: str | None = None


class Override(BaseModel):
    """Sensor data cut off by an officer: drafts take no NMEA value and positions are typed by hand."""

    active: bool = False
    by: str | None = None
    at: datetime | None = None


class NmeaView(BaseModel):
    config: NmeaConfig
    override: Override
    from_environment: bool = Field(description="True while nothing has been saved and PELORUS_NMEA is in force.")
    status: NmeaStatus
    recent: list[RecentLine]
    updated_at: datetime | None = None
    updated_by: str | None = None


class OverrideBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    active: bool
    officer_id: str = Field(min_length=1)


class TestResult(BaseModel):
    """What a trial connection saw. ``ok``: sentences arrived and the source raised no error."""

    ok: bool
    lines: int
    used: int
    rejected: int
    nav_status: str
    sample: list[str]
    error: str | None = None
    seconds: float


class NmeaBody(NmeaConfig):
    officer_id: str = Field(min_length=1)
    pin: str = Field(min_length=4, max_length=6)


class _Tap:
    """Sits between the listener and ``NavState``: remembers the last raw lines, then passes each on."""

    def __init__(self, nav: NavState, clock: Callable[[], datetime]) -> None:
        self.nav = nav
        self._clock = clock
        self.lines: deque[RecentLine] = deque(maxlen=RECENT_LINES)
        self.last_at: datetime | None = None

    def feed_line(self, line: str) -> None:
        self.last_at = self._clock()
        self.lines.append(RecentLine(at=self.last_at, text=line.strip()[:200]))
        self.nav.feed_line(line)


class _Running:
    def __init__(self, config: NmeaConfig, clock: Callable[[], datetime]) -> None:
        self.config = config
        self.nav = NavState(config.feed())
        self.tap = _Tap(self.nav, clock)
        self.listener = NmeaListener(self.tap, [config.source()])  # type: ignore[arg-type]
        self.listener.start()

    def stop(self) -> None:
        self.listener.stop()


class NmeaService:
    def __init__(
        self, store: Any, env_spec: str = "", clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    ) -> None:
        self._store = store
        self._env = NmeaConfig.from_spec(env_spec) if env_spec else None
        self._clock = clock
        self._lock = threading.Lock()
        self._running: _Running | None = None
        self._stopped = False
        self.test_seconds = 4.0
        self._start(self.config())

    def config(self) -> NmeaConfig:
        raw = self._store.read_setting("nmea")
        if raw:
            return NmeaConfig.model_validate_json(raw)
        return self._env or NmeaConfig()

    def _start(self, config: NmeaConfig) -> None:
        self._running = _Running(config, self._clock) if config.enabled else None

    def save(self, config: NmeaConfig, officer_name: str) -> None:
        with self._lock:
            if self._running:
                self._running.stop()
            self._store.write_setting("nmea", NmeaConfig(**config.model_dump()).model_dump_json(), officer_name)
            if not self._stopped:
                self._start(config)

    def override(self) -> Override:
        raw = self._store.read_setting("nmea_override")
        return Override.model_validate_json(raw) if raw else Override()

    def set_override(self, active: bool, officer_name: str) -> Override:
        value = Override(active=active, by=officer_name, at=self._clock())
        self._store.write_setting("nmea_override", value.model_dump_json(), officer_name)
        return value

    def test(self, config: NmeaConfig) -> TestResult:
        """Open the source for a few seconds without saving or touching the running feed."""
        running = self._running
        if running is not None and running.config == config.model_copy(update={"enabled": True}):
            status = self._status(running)  # the same source is already open (a UDP port can only be bound once)
            return TestResult(
                ok=status.lines > 0, lines=status.lines, used=status.used, rejected=status.rejected,
                nav_status=status.nav_status, sample=[ln.text for ln in list(running.tap.lines)[-5:]],
                error=status.source_error, seconds=0.0,
            )
        trial = _Running(config.model_copy(update={"enabled": True}), self._clock)
        started = time.monotonic()
        try:
            while time.monotonic() - started < self.test_seconds:
                seen = trial.nav.stats()
                if seen.lines >= 5 or (seen.used and trial.nav.snapshot().status == "captured"):
                    break
                time.sleep(0.1)
            stats, snap = trial.nav.stats(), trial.nav.snapshot()
            error = "; ".join(trial.listener.source_errors.values()) or None
            return TestResult(
                ok=stats.lines > 0 and error is None, lines=stats.lines, used=stats.used, rejected=stats.errors,
                nav_status=snap.status, sample=[ln.text for ln in list(trial.tap.lines)[-5:]], error=error,
                seconds=round(time.monotonic() - started, 1),
            )
        finally:
            trial.stop()

    def close(self) -> None:
        with self._lock:
            self._stopped = True
            if self._running:
                self._running.stop()
                self._running = None

    def snapshot(self) -> NmeaSnapshot:
        running = self._running
        ov = self.override()
        if ov.active and ov.at is not None:
            return NmeaSnapshot.unavailable(
                f"sensor data cut off by {ov.by} at {ov.at.strftime('%H:%MZ')}: manual entry only",
                captured_at=self._clock(),
            )
        if running is None:
            return NmeaSnapshot.unavailable("the NMEA feed is switched off in Settings", captured_at=self._clock())
        return running.nav.snapshot()

    def view(self) -> NmeaView:
        running = self._running
        row = self._store.read_setting_meta("nmea")
        updated_at, updated_by = (datetime.fromisoformat(row[0]), row[1]) if row else (None, None)
        recent = list(running.tap.lines)[::-1] if running else []
        return NmeaView(
            config=running.config if running else self.config(),
            override=self.override(),
            from_environment=row is None and self._env is not None,
            status=self._status(running),
            recent=recent,
            updated_at=updated_at,
            updated_by=updated_by,
        )

    def _status(self, running: _Running | None) -> NmeaStatus:
        if running is None:
            snap = self.snapshot()
            return NmeaStatus(state="off", nav_status=snap.status, reason=snap.reason)
        snap = running.nav.snapshot()
        stats = running.nav.stats()
        last = running.tap.last_at
        if last is None:
            state = "waiting"
        else:
            state = "receiving" if (self._clock() - last).total_seconds() <= running.nav.max_fix_age_s else "silent"
        errors = running.listener.source_errors
        return NmeaStatus(
            state=state,
            nav_status=snap.status,
            reason=snap.reason,
            feed=running.config.feed(),
            last_line_at=last,
            lines=stats.lines,
            used=stats.used,
            rejected=stats.errors,
            last_error=stats.last_error,
            source_error="; ".join(errors.values()) or None,
        )


def create_router(service: NmeaService, auth: Any, directory: Any) -> Any:
    from fastapi import APIRouter

    from pelorus_core.auth.api import _err, _guard

    router = APIRouter(prefix="/v1", tags=["nmea"])

    @router.get("/nmea", response_model=NmeaView)
    def get_nmea() -> NmeaView:
        return service.view()

    @router.put("/nmea", response_model=NmeaView)
    def put_nmea(body: NmeaBody) -> NmeaView:
        member = _guard(lambda: auth.verify_master(body.officer_id, body.pin))
        service.save(NmeaConfig(**body.model_dump(exclude={"officer_id", "pin"})), member.name)
        return service.view()

    @router.put("/nmea/override", response_model=NmeaView)
    def put_override(body: OverrideBody) -> NmeaView:
        # No PIN: cutting off a doubtful sensor must be one tap. Any active crew member; the name is on record.
        cred = directory.get(body.officer_id)
        if cred is None or not cred.member.active:
            raise _err(404, "unknown_user", f"no active crew member {body.officer_id}")
        service.set_override(body.active, cred.member.name)
        return service.view()

    @router.post("/nmea/test", response_model=TestResult)
    def test_nmea(body: NmeaBody) -> TestResult:
        _guard(lambda: auth.verify_master(body.officer_id, body.pin))
        return service.test(NmeaConfig(**body.model_dump(exclude={"officer_id", "pin"})))

    return router
