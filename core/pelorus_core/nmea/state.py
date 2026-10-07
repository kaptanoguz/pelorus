"""Latest navigation values from one feed, and the snapshot taken from them.

``NavState.snapshot`` is the ``snapshot_provider`` the checklist engine and
the logbook UI call when a draft entry is opened. It never blocks on the
network: it reads what the listener threads have already delivered.

Clock offset. Each valid GNSS time (RMC with status A, or ZDA / Signal K
``navigation.datetime`` while a fix is held) is stored with the system clock
reading at receipt. At snapshot time the GNSS time is carried forward by the
monotonic clock, so ``captured_at - gps_utc`` is the system clock offset as
measured at receipt. It includes the receiver's output delay (usually well
under a second); ``raw_sentences`` keeps the sentence it was measured from.
When the feed drops, the snapshot is ``unavailable`` with the reason and
the last known offset and the GNSS time it was measured at.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from pelorus_core.models import NmeaSnapshot
from pelorus_core.nmea.parser import NmeaError, Reading, normalize_angle, parse_sentence
from pelorus_core.nmea.signalk import parse_signalk_delta

# Value slots, in the order their source lines appear in raw_sentences.
_SLOTS = ("position", "cog_deg", "sog_kn", "heading_deg", "wind_dir_true_deg", "wind_speed_kn", "depth_m")
_NON_NEGATIVE = ("sog_kn", "wind_speed_kn", "depth_m")


@dataclass(frozen=True)
class _Held:
    value: Any
    mono: float
    raw: str


@dataclass(frozen=True)
class _TimeFix:
    utc: datetime
    mono: float
    wall: datetime
    raw: str

    @property
    def offset_s(self) -> float:
        return round((self.wall - self.utc).total_seconds(), 3)


@dataclass(frozen=True)
class FeedStats:
    lines: int
    used: int
    ignored: int
    errors: int
    last_error: str | None


class NavState:
    """Thread-safe holder of the latest valid values from one feed."""

    def __init__(
        self,
        feed: str,
        *,
        max_fix_age_s: float = 10.0,
        max_value_age_s: float = 30.0,
        require_checksum: bool = True,
        wall: Callable[[], datetime] = lambda: datetime.now(UTC),
        mono: Callable[[], float] = time.monotonic,
    ) -> None:
        self.feed = feed
        self.max_fix_age_s = max_fix_age_s
        self.max_value_age_s = max_value_age_s
        self.require_checksum = require_checksum
        self._wall = wall
        self._mono = mono
        self._lock = threading.Lock()
        self._held: dict[str, _Held] = {}
        self._time: _TimeFix | None = None
        self._no_fix: tuple[str, float] | None = None
        self._lines = self._used = self._ignored = self._errors = 0
        self._last_error: str | None = None
        self._last_line_mono: float | None = None

    # --- input --------------------------------------------------------------

    def feed_line(self, line: str) -> None:
        """Take one line from any source: NMEA 0183 or a Signal K delta (JSON)."""
        line = line.strip()
        if not line:
            return
        mono, wall = self._mono(), self._wall()
        try:
            if line.startswith("{"):
                readings = parse_signalk_delta(line)
            else:
                reading = parse_sentence(line, require_checksum=self.require_checksum)
                readings = [reading] if reading else []
        except NmeaError as exc:
            with self._lock:
                self._lines += 1
                self._errors += 1
                self._last_error = str(exc)
                self._last_line_mono = mono
            return
        with self._lock:
            self._lines += 1
            self._last_line_mono = mono
            if not readings:
                self._ignored += 1
            for reading in readings:
                self._apply(reading, mono, wall)

    def _apply(self, r: Reading, mono: float, wall: datetime) -> None:
        self._used += 1
        if r.no_fix:
            self._no_fix = (r.no_fix, mono)
            self._held.pop("position", None)
            return
        for name in _NON_NEGATIVE:
            v = getattr(r, name)
            if v is not None and v < 0:
                self._errors += 1
                self._last_error = f"negative {name}: {r.raw}"
                return
        if r.latitude is not None and r.longitude is not None:
            self._held["position"] = _Held((r.latitude, r.longitude), mono, r.raw)
            self._no_fix = None
        if r.utc is not None and (r.sentence == "RMC" or self._fresh("position", mono, self.max_fix_age_s)):
            # RMC carries its own validity; ZDA and Signal K time are trusted only while a fix is held,
            # because a receiver without a fix may still send time from its own clock.
            self._time = _TimeFix(r.utc, mono, wall, r.raw)
        for name in ("cog_deg", "sog_kn", "heading_deg", "wind_dir_true_deg", "wind_speed_kn", "depth_m"):
            v = getattr(r, name)
            if v is not None:
                self._held[name] = _Held(v, mono, r.raw)
        if r.wind_angle_true_rel_deg is not None and self._fresh("heading_deg", mono, self.max_value_age_s):
            heading = self._held["heading_deg"].value
            self._held["wind_dir_true_deg"] = _Held(normalize_angle(heading + r.wind_angle_true_rel_deg), mono, r.raw)

    def _fresh(self, slot: str, now: float, max_age: float) -> bool:
        held = self._held.get(slot)
        return held is not None and now - held.mono <= max_age

    # --- output -------------------------------------------------------------

    def stats(self) -> FeedStats:
        with self._lock:
            return FeedStats(self._lines, self._used, self._ignored, self._errors, self._last_error)

    def snapshot(self) -> NmeaSnapshot:
        """The snapshot for a draft opened now. Never raises for a missing feed."""
        with self._lock:
            now_mono, now_wall = self._mono(), self._wall()
            fix = self._time
            last = {"last_offset_s": fix.offset_s, "last_offset_measured_at": fix.utc} if fix else {}

            if not self._fresh("position", now_mono, self.max_fix_age_s):
                return NmeaSnapshot.unavailable(self._why_no_fix(now_mono), captured_at=now_wall, **last)

            values: dict[str, Any] = {}
            raws: list[str] = []
            for slot in _SLOTS:
                max_age = self.max_fix_age_s if slot == "position" else self.max_value_age_s
                if not self._fresh(slot, now_mono, max_age):
                    continue
                held = self._held[slot]
                if slot == "position":
                    values["latitude"], values["longitude"] = held.value
                else:
                    values[slot] = held.value
                if held.raw not in raws:
                    raws.append(held.raw)

            if fix and now_mono - fix.mono <= self.max_fix_age_s:
                values["gps_utc"] = fix.utc + timedelta(seconds=now_mono - fix.mono)
                values["offset_measured_at"] = fix.utc
                if fix.raw not in raws:
                    raws.append(fix.raw)
            elif fix:
                values["system_clock_offset_s"] = fix.offset_s
                values["offset_measured_at"] = fix.utc

            return NmeaSnapshot(
                status="captured",
                captured_at=now_wall,
                feed=self.feed,
                raw_sentences=tuple(raws),
                **values,
            )

    def _why_no_fix(self, now: float) -> str:
        if self._last_line_mono is None:
            return f"no data received from {self.feed}"
        if self._no_fix is not None:
            reason, since = self._no_fix
            return f"no GNSS fix from {self.feed} ({reason}) for {now - since:.0f} s"
        held = self._held.get("position")
        if held is not None:
            return f"no position from {self.feed} for {now - held.mono:.0f} s"
        silent = now - self._last_line_mono
        if silent > self.max_fix_age_s:
            return f"{self.feed} silent for {silent:.0f} s"
        return f"no position sentence (RMC/GGA) from {self.feed}"
