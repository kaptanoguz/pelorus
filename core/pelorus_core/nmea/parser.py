"""NMEA 0183 sentence parser.

Only the sentences that fill a deck log draft are read: position, time,
course and speed, heading, true wind and depth. Any talker ID is accepted
(GP, GN, GL, HE, II, SD, WI, ...). Everything else is ignored, not rejected.

| Sentence | Gives |
|---|---|
| RMC | UTC date and time, position, COG, SOG; status V = no fix |
| GGA | position; fix quality 0 = no fix |
| ZDA | UTC date and time |
| VTG | COG (true), SOG |
| HDT, THS | true heading (THS mode V = not valid) |
| MWD | true wind direction (from north) and speed |
| MWV | true wind relative to the bow (reference T); turned into a direction with the heading |
| DPT, DBT | depth below transducer |
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from functools import reduce

_KMH_TO_KN = 1 / 1.852
_MS_TO_KN = 3600 / 1852


class NmeaError(ValueError):
    """A line that looks like NMEA but cannot be trusted (bad checksum, bad field).

    ``sentence`` is the sentence type (e.g. 'RMC') when it could still be read,
    so the caller can drop the values that sentence would have refreshed.
    """

    def __init__(self, message: str, sentence: str | None = None, bad_checksum: bool = False) -> None:
        super().__init__(message)
        self.sentence = sentence
        self.bad_checksum = bad_checksum


@dataclass(frozen=True)
class Reading:
    """What one sentence said. Fields the sentence does not carry are None."""

    sentence: str
    raw: str
    utc: datetime | None = None
    latitude: float | None = None
    longitude: float | None = None
    cog_deg: float | None = None
    sog_kn: float | None = None
    heading_deg: float | None = None
    wind_dir_true_deg: float | None = None
    wind_speed_kn: float | None = None
    wind_angle_true_rel_deg: float | None = None
    depth_m: float | None = None
    no_fix: str | None = None


def checksum(body: str) -> str:
    return f"{reduce(lambda acc, ch: acc ^ ord(ch), body, 0):02X}"


def parse_sentence(line: str, require_checksum: bool = True) -> Reading | None:
    """Parse one line. Returns None for sentence types Pelorus does not use.

    Raises ``NmeaError`` for a corrupt line, so the caller can count and log it.
    """
    raw = line.strip()
    # Some gateways prefix a tag block (\s:...*hh\) or a timestamp; keep from the '$'.
    start = raw.find("$")
    if start < 0:
        start = raw.find("!")
    if start < 0:
        raise NmeaError("no sentence start")
    raw = raw[start:]
    if raw.startswith("!"):
        return None  # AIS encapsulation; not used for the log draft
    body, star, given = raw[1:].partition("*")
    parts = body.split(",")
    address = parts[0]
    guess = address[-3:] if len(address) == 5 and address.isalnum() else None
    if star:
        if checksum(body) != given[:2].upper():
            raise NmeaError(f"checksum mismatch: {raw}", sentence=guess, bad_checksum=True)
    elif require_checksum:
        raise NmeaError(f"missing checksum: {raw}", sentence=guess, bad_checksum=True)
    if len(address) != 5 or address.startswith("P"):
        return None  # proprietary or query sentence
    kind = address[-3:]
    handler = _HANDLERS.get(kind)
    if handler is None:
        return None
    try:
        return handler(kind, raw, parts[1:])
    except (IndexError, ValueError) as exc:
        raise NmeaError(f"bad {kind} fields: {raw}", sentence=kind) from exc


# --- field helpers ----------------------------------------------------------


def _f(fields: list[str], i: int) -> float | None:
    if i >= len(fields) or fields[i] == "":
        return None
    return float(fields[i])


def _s(fields: list[str], i: int) -> str:
    return fields[i] if i < len(fields) else ""


def normalize_angle(value: float | None) -> float | None:
    if value is None:
        return None
    deg = round(value % 360.0, 2)
    return 0.0 if deg >= 360.0 else deg


def _latlon(fields: list[str], i: int) -> tuple[float | None, float | None]:
    lat_s, ns, lon_s, ew = _s(fields, i), _s(fields, i + 1), _s(fields, i + 2), _s(fields, i + 3)
    if not lat_s or not lon_s:
        return None, None
    lat = int(lat_s[:2]) + float(lat_s[2:]) / 60
    lon = int(lon_s[:3]) + float(lon_s[3:]) / 60
    if ns == "S":
        lat = -lat
    elif ns != "N":
        raise ValueError(f"bad hemisphere {ns!r}")
    if ew == "W":
        lon = -lon
    elif ew != "E":
        raise ValueError(f"bad hemisphere {ew!r}")
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("position out of range")
    return round(lat, 6), round(lon, 6)


def _time(hhmmss: str) -> time | None:
    if not hhmmss:
        return None
    whole, _, frac = hhmmss.partition(".")
    micro = int((frac + "000000")[:6]) if frac else 0
    return time(int(whole[0:2]), int(whole[2:4]), int(whole[4:6]), micro, tzinfo=UTC)


def _speed_to_kn(value: float | None, unit: str) -> float | None:
    if value is None:
        return None
    if unit == "N":
        return round(value, 2)
    if unit == "M":
        return round(value * _MS_TO_KN, 2)
    if unit == "K":
        return round(value * _KMH_TO_KN, 2)
    raise ValueError(f"unknown speed unit {unit!r}")


# --- sentences --------------------------------------------------------------


def _rmc(kind: str, raw: str, f: list[str]) -> Reading:
    # hhmmss.ss,A,llll.ll,a,yyyyy.yy,a,sog,cog,ddmmyy,var,E/W[,mode[,navstatus]]
    t, status, d = _time(_s(f, 0)), _s(f, 1), _s(f, 8)
    utc = None
    if t and d:
        utc = datetime.combine(date(2000 + int(d[4:6]), int(d[2:4]), int(d[0:2])), t)
    if status != "A" or _s(f, 11) == "N":
        return Reading(kind, raw, utc=utc, no_fix=f"RMC status {status or 'empty'}")
    lat, lon = _latlon(f, 2)
    return Reading(kind, raw, utc=utc, latitude=lat, longitude=lon, sog_kn=_f(f, 6), cog_deg=normalize_angle(_f(f, 7)))


def _gga(kind: str, raw: str, f: list[str]) -> Reading:
    # hhmmss.ss,llll.ll,a,yyyyy.yy,a,quality,sats,hdop,alt,M,geoid,M,age,station
    quality = _s(f, 5)
    if quality in ("", "0"):
        return Reading(kind, raw, no_fix="GGA fix quality 0")
    if quality == "6":
        # Dead reckoning: not a GNSS position; leave it to the officer.
        return Reading(kind, raw, no_fix="GGA fix quality 6 (dead reckoning)")
    lat, lon = _latlon(f, 1)
    return Reading(kind, raw, latitude=lat, longitude=lon)


def _zda(kind: str, raw: str, f: list[str]) -> Reading:
    # hhmmss.ss,dd,mm,yyyy,tz_h,tz_m
    t = _time(_s(f, 0))
    if not t or not _s(f, 3):
        return Reading(kind, raw)
    return Reading(kind, raw, utc=datetime.combine(date(int(f[3]), int(f[2]), int(f[1])), t))


def _vtg(kind: str, raw: str, f: list[str]) -> Reading:
    # cog_true,T,cog_mag,M,sog,N,sog,K[,mode]
    if _s(f, 8) == "N":
        return Reading(kind, raw)
    sog = _speed_to_kn(_f(f, 4), "N")
    if sog is None:
        sog = _speed_to_kn(_f(f, 6), "K")
    return Reading(kind, raw, cog_deg=normalize_angle(_f(f, 0)), sog_kn=sog)


def _hdt(kind: str, raw: str, f: list[str]) -> Reading:
    return Reading(kind, raw, heading_deg=normalize_angle(_f(f, 0)))


def _ths(kind: str, raw: str, f: list[str]) -> Reading:
    # heading,mode  (A autonomous, E estimated, M manual, S simulator, V not valid)
    if _s(f, 1) in ("V", "S"):
        return Reading(kind, raw)
    return Reading(kind, raw, heading_deg=normalize_angle(_f(f, 0)))


def _mwd(kind: str, raw: str, f: list[str]) -> Reading:
    # dir_true,T,dir_mag,M,speed,N,speed,M
    speed = _speed_to_kn(_f(f, 4), "N")
    if speed is None:
        speed = _speed_to_kn(_f(f, 6), "M")
    return Reading(kind, raw, wind_dir_true_deg=normalize_angle(_f(f, 0)), wind_speed_kn=speed)


def _mwv(kind: str, raw: str, f: list[str]) -> Reading:
    # angle,R/T,speed,unit,status. Apparent wind (R) is not what the log records.
    if _s(f, 1) != "T" or _s(f, 4) != "A":
        return Reading(kind, raw)
    return Reading(
        kind, raw, wind_angle_true_rel_deg=normalize_angle(_f(f, 0)), wind_speed_kn=_speed_to_kn(_f(f, 2), _s(f, 3))
    )


def _dpt(kind: str, raw: str, f: list[str]) -> Reading:
    # depth below transducer (m), offset, [max range]
    return Reading(kind, raw, depth_m=_f(f, 0))


def _dbt(kind: str, raw: str, f: list[str]) -> Reading:
    # feet,f,metres,M,fathoms,F
    depth = _f(f, 2)
    if depth is None and _f(f, 0) is not None:
        depth = round(_f(f, 0) * 0.3048, 2)  # type: ignore[operator]
    return Reading(kind, raw, depth_m=depth)


_HANDLERS = {
    "RMC": _rmc,
    "GGA": _gga,
    "ZDA": _zda,
    "VTG": _vtg,
    "HDT": _hdt,
    "THS": _ths,
    "MWD": _mwd,
    "MWV": _mwv,
    "DPT": _dpt,
    "DBT": _dbt,
}
