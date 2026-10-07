"""Deck log codes for the manual entry form.

IMO prescribes no code table for the deck log; these are Pelorus's own codes,
like the quick events (SBE, POB, EOSP). Three to start with: the hourly
position and weather line, the watch handover, and anchoring. Deck
codes outside this table (quick events, checklists, the engine noon line)
stay free.

Field keys are the ones the Deck Log PDF reads into its columns
(``reports/deck_log.py``); ``nmea`` names the snapshot value that fills the
draft when the officer leaves the field empty.
"""

from __future__ import annotations

from ..marpol.template import EntryTemplate, FieldKind, FieldSpec
from ..models import Book

SOURCE = "Pelorus deck log code (not an IMO code)"

BEAUFORT = tuple(str(n) for n in range(13))
ANCHOR_OPERATIONS = ("Let go", "Brought up", "Anchor aweigh")
ANCHORS = ("Port", "Starboard", "Both")


def _lat() -> FieldSpec:
    return FieldSpec(label="Latitude", kind=FieldKind.NUMBER, unit="deg", minimum=-90, maximum=90, nmea="latitude")


def _lon() -> FieldSpec:
    return FieldSpec(label="Longitude", kind=FieldKind.NUMBER, unit="deg", minimum=-180, maximum=180, nmea="longitude")


def _course() -> FieldSpec:
    return FieldSpec(label="Course (COG)", kind=FieldKind.QUANTITY, unit="deg", maximum=359.9, nmea="cog_deg")


def _speed() -> FieldSpec:
    return FieldSpec(label="Speed (SOG)", kind=FieldKind.QUANTITY, unit="kn", nmea="sog_kn")


DECK_LOG: tuple[EntryTemplate, ...] = (
    EntryTemplate(
        book=Book.DECK,
        entry_code="HOURLY_POS",
        title="Hourly position and weather",
        source=SOURCE,
        fields={
            "latitude": _lat(),
            "longitude": _lon(),
            "course_deg": _course(),
            "speed_kn": _speed(),
            "heading_deg": FieldSpec(
                label="Heading (gyro)",
                kind=FieldKind.QUANTITY,
                unit="deg",
                maximum=359.9,
                nmea="heading_deg",
                required=False,
            ),
            "depth_m": FieldSpec(
                label="Depth (echo sounder)", kind=FieldKind.QUANTITY, unit="m", nmea="depth_m", required=False
            ),
            "wind_dir_true_deg": FieldSpec(
                label="Wind direction (true)",
                kind=FieldKind.QUANTITY,
                unit="deg",
                maximum=359.9,
                nmea="wind_dir_true_deg",
                required=False,
            ),
            "wind_force_bft": FieldSpec(
                label="Wind force (Beaufort)", kind=FieldKind.CHOICE, choices=BEAUFORT, required=False
            ),
            "sea": FieldSpec(label="Sea", kind=FieldKind.TEXT, required=False),
            "swell": FieldSpec(label="Swell", kind=FieldKind.TEXT, required=False),
            "weather": FieldSpec(label="Weather / cloud", kind=FieldKind.TEXT, required=False),
            "visibility": FieldSpec(label="Visibility", kind=FieldKind.TEXT, required=False),
            "barometer_hpa": FieldSpec(
                label="Barometer", kind=FieldKind.QUANTITY, unit="hPa", minimum=850, maximum=1100, required=False
            ),
            "air_temp_c": FieldSpec(label="Air temperature", kind=FieldKind.NUMBER, unit="°C", required=False),
            "sea_temp_c": FieldSpec(label="Sea temperature", kind=FieldKind.NUMBER, unit="°C", required=False),
        },
    ),
    EntryTemplate(
        book=Book.DECK,
        entry_code="WATCH_HANDOVER",
        title="Watch handed over",
        source=SOURCE,
        fields={
            "handed_over_by": FieldSpec(label="Handed over by", kind=FieldKind.TEXT),
            "taken_over_by": FieldSpec(label="Taken over by", kind=FieldKind.TEXT),
            "latitude": _lat(),
            "longitude": _lon(),
            "course_deg": _course(),
            "speed_kn": _speed(),
            "navigation_equipment": FieldSpec(label="AIS / radar / ARPA status", kind=FieldKind.TEXT, required=False),
            "nav_warnings_checked": FieldSpec(label="NAVTEX / EGC warnings read", kind=FieldKind.FLAG, required=False),
        },
    ),
    EntryTemplate(
        book=Book.DECK,
        entry_code="ANCHORING",
        title="Anchoring",
        source=SOURCE,
        fields={
            "operation": FieldSpec(
                label="Let go / brought up / aweigh", kind=FieldKind.CHOICE, choices=ANCHOR_OPERATIONS
            ),
            "anchor": FieldSpec(label="Anchor", kind=FieldKind.CHOICE, choices=ANCHORS),
            "shackles": FieldSpec(label="Cable", kind=FieldKind.QUANTITY, unit="shackles", required=False),
            "depth_m": FieldSpec(
                label="Depth (echo sounder)", kind=FieldKind.QUANTITY, unit="m", nmea="depth_m", required=False
            ),
            "latitude": _lat(),
            "longitude": _lon(),
            "anchorage": FieldSpec(label="Anchorage", kind=FieldKind.TEXT, required=False),
        },
    ),
)
