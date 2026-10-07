"""Signal K delta reader: the way an NMEA 2000 network reaches Pelorus.

Pelorus does not talk to the CAN bus itself. An NMEA 2000 network reaches a
bridge PC through a gateway, and the gateway's output is read here:

- a gateway that converts NMEA 2000 PGNs to NMEA 0183 sentences (most
  multiplexers and many MFDs do) is read by ``parser.parse_sentence``;
- a Signal K server (for example on the bridge PC, fed by a USB or Wi-Fi
  NMEA 2000 gateway) streams JSON delta lines on its TCP port, which are
  read by ``parse_signalk_delta`` below.

Signal K values are SI (radians, m/s); they are converted to the units the
deck log uses (degrees, knots).
"""

from __future__ import annotations

import json
import math
from datetime import datetime
from typing import Any

from pelorus_core.nmea.parser import NmeaError, Reading, normalize_angle

_MS_TO_KN = 3600 / 1852


def _deg(rad: Any) -> float | None:
    if not isinstance(rad, int | float):
        return None
    return normalize_angle(math.degrees(rad))


def _kn(ms: Any) -> float | None:
    if not isinstance(ms, int | float):
        return None
    return round(ms * _MS_TO_KN, 2)


def _reading(path: str, value: Any, raw: str) -> Reading | None:
    if path == "navigation.position" and isinstance(value, dict):
        lat, lon = value.get("latitude"), value.get("longitude")
        if not isinstance(lat, int | float) or not isinstance(lon, int | float):
            return Reading("SK", raw, no_fix="Signal K position empty")
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise NmeaError(f"position out of range: {raw}")
        return Reading("SK", raw, latitude=round(lat, 6), longitude=round(lon, 6))
    if path == "navigation.datetime" and isinstance(value, str):
        utc = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if utc.tzinfo is None:
            raise NmeaError(f"navigation.datetime without zone: {raw}")
        return Reading("SK", raw, utc=utc)
    if path == "navigation.courseOverGroundTrue":
        return Reading("SK", raw, cog_deg=_deg(value))
    if path == "navigation.speedOverGround":
        return Reading("SK", raw, sog_kn=_kn(value))
    if path == "navigation.headingTrue":
        return Reading("SK", raw, heading_deg=_deg(value))
    if path == "environment.wind.directionTrue":
        return Reading("SK", raw, wind_dir_true_deg=_deg(value))
    if path == "environment.wind.speedTrue":
        return Reading("SK", raw, wind_speed_kn=_kn(value))
    if path == "environment.depth.belowTransducer" and isinstance(value, int | float):
        return Reading("SK", raw, depth_m=round(value, 2))
    return None


def parse_signalk_delta(line: str) -> list[Reading]:
    """Readings from one Signal K delta message. Unused paths are skipped."""
    try:
        delta = json.loads(line)
    except json.JSONDecodeError as exc:
        raise NmeaError(f"not JSON: {line[:80]}") from exc
    if not isinstance(delta, dict):
        return []
    readings: list[Reading] = []
    for update in delta.get("updates") or ():
        if not isinstance(update, dict):
            continue
        source = update.get("source")
        label = update.get("$source") or (source.get("label") if isinstance(source, dict) else None) or "signalk"
        stamp = update.get("timestamp", "")
        for item in update.get("values") or ():
            if not isinstance(item, dict) or "path" not in item:
                continue
            path, value = item["path"], item.get("value")
            raw = f"signalk {path}={json.dumps(value, separators=(',', ':'))} @{stamp} [{label}]"
            try:
                reading = _reading(path, value, raw)
            except ValueError as exc:
                raise NmeaError(f"bad value for {path}: {raw}") from exc
            if reading is not None:
                readings.append(reading)
    return readings
