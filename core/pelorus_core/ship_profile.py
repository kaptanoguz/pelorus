"""What the ship server knows about the ship besides its record, edited from the bridge.

Two small things live here, both in the ship database next to the event log but outside it:

- the **vessel profile** (name, flag, type, call sign, port of registry, MMSI, ship's time). The environment
  (``PELORUS_VESSEL_NAME`` and friends) gives the defaults; once the master saves the profile on the bridge the
  saved values win. The IMO number is the identity of the chain and is never edited here.
- the **manual navigation fix**: a position, course and speed typed by an officer when no NMEA feed is
  connected. It stands in for the feed for ``MANUAL_FIX_MAX_AGE`` and is marked as such everywhere it is
  used: the snapshot's ``feed`` is ``manual://<officer>``, so a draft opened from it shows where it came from.
  It never replaces a working NMEA feed.

Routes:

- ``GET /v1/vessel``: the profile and the IMO.
- ``PUT /v1/vessel``: save the profile. The master's PIN. 401/423 as on ``/v1/auth``.
- ``GET /v1/nav/manual``: the current manual fix, or null when none (or expired).
- ``PUT /v1/nav/manual``: set it. An active crew member keeping a watch (active, no PIN) enters it,
  without a PIN, like any other draft; it is only ever a draft source, never a signed record.
- ``DELETE /v1/nav/manual``: clear it (e.g. when the feed is back).
"""

# No `from __future__ import annotations`: FastAPI reads the annotations at runtime.

import sqlite3
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .bridge_status import VesselInfo
from .models import NmeaSnapshot

MANUAL_FIX_MAX_AGE = timedelta(hours=3)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS ship_settings (
    key        TEXT PRIMARY KEY,
    body       TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    updated_by TEXT NOT NULL
);
"""


class VesselProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=80)
    flag: str = Field(default="", max_length=40)
    vessel_type: str = Field(default="", max_length=60)
    call_sign: str = Field(default="", max_length=12)
    port_of_registry: str = Field(default="", max_length=60)
    mmsi: str = Field(default="", pattern=r"^(\d{9})?$", description="Nine digits, or empty.")
    ship_time_offset_min: int = Field(default=0, ge=-14 * 60, le=14 * 60)


class ManualFix(BaseModel):
    model_config = ConfigDict(extra="forbid")

    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    cog_deg: float | None = Field(default=None, ge=0, lt=360)
    sog_kn: float | None = Field(default=None, ge=0, le=60)
    heading_deg: float | None = Field(default=None, ge=0, lt=360)


class StoredFix(ManualFix):
    entered_at: datetime
    officer_id: str
    officer_name: str


class ProfileView(VesselProfile):
    imo: str
    updated_at: datetime | None = None
    updated_by: str | None = None


class FixView(BaseModel):
    fix: StoredFix | None
    max_age_min: int = int(MANUAL_FIX_MAX_AGE.total_seconds() // 60)


class ProfileBody(VesselProfile):
    officer_id: str = Field(min_length=1)
    pin: str = Field(min_length=4, max_length=6)


class FixBody(ManualFix):
    officer_id: str = Field(min_length=1)


class ShipProfileStore:
    """SQLite key/value rows ``vessel`` and ``manual_fix`` in the ship database."""

    def __init__(self, path: str, imo: str, defaults: VesselInfo, defaults_extra: dict[str, str] | None = None,
                 clock: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self._db = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA busy_timeout=5000")
        self._db.execute("PRAGMA synchronous=FULL")  # a power cut must not lose a committed change
        self._db.executescript(_SCHEMA)
        self._lock = threading.Lock()
        self.imo = imo
        self._defaults = defaults
        self._extra = defaults_extra or {}
        self._clock = clock

    def close(self) -> None:
        self._db.close()

    # --- profile -----------------------------------------------------------------

    def _row(self, key: str) -> tuple[str, str, str] | None:
        with self._lock:
            return self._db.execute(
                "SELECT body, updated_at, updated_by FROM ship_settings WHERE key = ?", (key,)
            ).fetchone()

    def read_setting(self, key: str) -> str | None:
        """Another module's JSON row in ``ship_settings`` (the NMEA feed settings)."""
        row = self._row(key)
        return row[0] if row else None

    def read_setting_meta(self, key: str) -> tuple[str, str] | None:
        """(updated_at, updated_by) of that row, or None when nothing was saved."""
        row = self._row(key)
        return (row[1], row[2]) if row else None

    def write_setting(self, key: str, body: str, officer_name: str) -> None:
        with self._lock:
            self._db.execute(
                "INSERT INTO ship_settings (key, body, updated_at, updated_by) VALUES (?, ?, ?, ?)"
                " ON CONFLICT(key) DO UPDATE SET body = excluded.body, updated_at = excluded.updated_at,"
                " updated_by = excluded.updated_by",
                (key, body, self._clock().isoformat(), officer_name),
            )

    def profile(self) -> ProfileView:
        row = self._row("vessel")
        if row:
            saved = VesselProfile.model_validate_json(row[0])
            return ProfileView(**saved.model_dump(), imo=self.imo, updated_at=datetime.fromisoformat(row[1]),
                               updated_by=row[2])
        d = self._defaults
        return ProfileView(
            name=d.name,
            flag=d.flag,
            vessel_type=d.vessel_type,
            call_sign=self._extra.get("call_sign", ""),
            port_of_registry=self._extra.get("port_of_registry", ""),
            mmsi=self._extra.get("mmsi", ""),
            ship_time_offset_min=d.ship_time_offset_min,
            imo=self.imo,
        )

    def save_profile(self, profile: VesselProfile, officer_name: str) -> ProfileView:
        with self._lock:
            self._db.execute(
                "INSERT INTO ship_settings (key, body, updated_at, updated_by) VALUES ('vessel', ?, ?, ?)"
                " ON CONFLICT(key) DO UPDATE SET body = excluded.body, updated_at = excluded.updated_at,"
                " updated_by = excluded.updated_by",
                (VesselProfile(**profile.model_dump()).model_dump_json(), self._clock().isoformat(), officer_name),
            )
        return self.profile()

    def vessel_info(self) -> VesselInfo:
        p = self.profile()
        return VesselInfo(name=p.name, flag=p.flag, vessel_type=p.vessel_type,
                          ship_time_offset_min=p.ship_time_offset_min, call_sign=p.call_sign,
                          port_of_registry=p.port_of_registry, mmsi=p.mmsi)

    def particulars(self) -> Any:
        """The page header of the inspector PDFs, from the profile as it is now."""
        from .reports import VesselParticulars

        p = self.profile()
        return VesselParticulars(name=p.name, imo=self.imo, flag=p.flag or None, call_sign=p.call_sign or None,
                                 port_of_registry=p.port_of_registry or None, mmsi=p.mmsi or None)

    # --- manual fix --------------------------------------------------------------

    def set_fix(self, fix: ManualFix, officer_id: str, officer_name: str) -> StoredFix:
        now = self._clock()
        stored = StoredFix(**fix.model_dump(), entered_at=now, officer_id=officer_id, officer_name=officer_name)
        with self._lock:
            self._db.execute(
                "INSERT INTO ship_settings (key, body, updated_at, updated_by) VALUES ('manual_fix', ?, ?, ?)"
                " ON CONFLICT(key) DO UPDATE SET body = excluded.body, updated_at = excluded.updated_at,"
                " updated_by = excluded.updated_by",
                (stored.model_dump_json(), now.isoformat(), officer_name),
            )
        return stored

    def clear_fix(self) -> None:
        with self._lock:
            self._db.execute("DELETE FROM ship_settings WHERE key = 'manual_fix'")

    def fix(self) -> StoredFix | None:
        row = self._row("manual_fix")
        if not row:
            return None
        stored = StoredFix.model_validate_json(row[0])
        return stored if self._clock() - stored.entered_at <= MANUAL_FIX_MAX_AGE else None

    def snapshot_provider(self, feed: Callable[[], NmeaSnapshot]) -> Callable[[], NmeaSnapshot]:
        """The feed's snapshot while it delivers; otherwise the manual fix, marked as manual."""

        def provider() -> NmeaSnapshot:
            snap = feed()
            if snap.status == "captured":
                return snap
            fix = self.fix()
            if fix is None:
                return snap
            return NmeaSnapshot(
                status="captured",
                captured_at=self._clock(),
                feed=f"manual://{fix.officer_name} {fix.entered_at.strftime('%H:%M')}Z",
                latitude=fix.latitude,
                longitude=fix.longitude,
                cog_deg=fix.cog_deg,
                sog_kn=fix.sog_kn,
                heading_deg=fix.heading_deg,
            )

        return provider


def create_router(store: ShipProfileStore, auth: Any, directory: Any) -> Any:
    from fastapi import APIRouter

    from .auth.api import _err, _guard

    router = APIRouter(prefix="/v1", tags=["ship profile"])

    @router.get("/vessel", response_model=ProfileView)
    def get_vessel() -> ProfileView:
        return store.profile()

    @router.put("/vessel", response_model=ProfileView)
    def put_vessel(body: ProfileBody) -> ProfileView:
        member = _guard(lambda: auth.verify_master(body.officer_id, body.pin))
        return store.save_profile(VesselProfile(**body.model_dump(exclude={"officer_id", "pin"})), member.name)

    @router.get("/nav/manual", response_model=FixView)
    def get_fix() -> FixView:
        return FixView(fix=store.fix())

    @router.put("/nav/manual", response_model=FixView)
    def put_fix(body: FixBody) -> FixView:
        cred = directory.get(body.officer_id)
        if cred is None or not cred.member.active:
            raise _err(404, "unknown_user", f"no active crew member {body.officer_id}")
        m = cred.member
        return FixView(fix=store.set_fix(ManualFix(**body.model_dump(exclude={"officer_id"})), m.user_id, m.name))

    @router.delete("/nav/manual", response_model=FixView)
    def delete_fix() -> FixView:
        store.clear_fix()
        return FixView(fix=None)

    return router
