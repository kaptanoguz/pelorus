"""Entry forms for the Compass Observation Book, the Radar Log and the GMDSS Radio Log.

IMO prescribes no form for these books; the field keys below are the ones the
PDF layouts read (``reports/compass.py``, ``radar.py``, ``gmdss.py``), so a
line entered here prints in the right column. They are Pelorus codes, not IMO
codes. The books keep free codes: the table only builds the form and checks
mandatory fields at approval.
"""

from __future__ import annotations

from ..marpol.template import EntryTemplate, FieldKind, FieldSpec
from ..models import Book

SOURCE = "Pelorus book code (not an IMO code); fields follow the common printed book"

RADAR_REASONS = (
    "T Radar testing",
    "P Radar observer practice",
    "WS Collision warning against shipping",
    "WI Collision warning against ice",
    "WR Avoidance of rain squalls",
    "BY Position checking against buoys",
    "L Making landfall",
    "CN Coastal navigation, by landmarks",
    "PC Locating pilot cutter",
    "PN Navigation in pilotage waters",
    "EH Entering harbour",
    "B Berthing",
    "UB Unberthing",
    "LH Leaving harbour",
)
RADAR_STATE = ("Normal", "Degraded", "Out of order")
TARGET_NATURE = ("land", "ship", "buoy", "misc")
SEA_STATE = ("slight", "moderate", "rough")
GMDSS_TESTS = (
    "Daily test",
    "Weekly test: DSC",
    "Weekly test: EPIRB",
    "Weekly test: SART / AIS-SART",
    "Weekly test: VHF channel 70",
    "Monthly check: EPIRB",
    "Monthly check: batteries",
    "NAVTEX / EGC check",
    "Other",
)
GMDSS_TRAFFIC = ("Distress", "Urgency", "Safety", "Routine", "Test call", "Position report", "Other")


def _deg(label: str, required: bool = False) -> FieldSpec:
    return FieldSpec(label=label, kind=FieldKind.QUANTITY, unit="deg", maximum=359.9, required=required)


def _err(label: str, required: bool = False) -> FieldSpec:
    return FieldSpec(label=label, kind=FieldKind.NUMBER, unit="deg", minimum=-180, maximum=180, required=required)


BOOK_CODES: tuple[EntryTemplate, ...] = (
    EntryTemplate(
        book=Book.COMPASS,
        entry_code="COMPASS_OBS",
        title="Compass observation",
        source=SOURCE,
        fields={
            "latitude": FieldSpec(
                label="Latitude", kind=FieldKind.NUMBER, unit="deg", minimum=-90, maximum=90, nmea="latitude"
            ),
            "longitude": FieldSpec(
                label="Longitude", kind=FieldKind.NUMBER, unit="deg", minimum=-180, maximum=180, nmea="longitude"
            ),
            "head_gyro": _deg("Ship's head: gyro", True),
            "head_standard": _deg("Ship's head: standard compass", True),
            "head_steering": _deg("Ship's head: steering compass"),
            "bearing_true": _deg("Bearing: true"),
            "bearing_gyro": _deg("Bearing: gyro"),
            "bearing_standard": _deg("Bearing: standard compass"),
            "object": FieldSpec(label="Object observed (or why no observation)", kind=FieldKind.TEXT, required=False),
            "error_gyro": _err("Error: gyro"),
            "error_standard": _err("Error: standard compass"),
            "error_steering": _err("Error: steering compass"),
            "variation": _err("Variation"),
            "deviation_standard": _err("Deviation: standard compass"),
            "deviation_steering": _err("Deviation: steering compass"),
            "heel": _err("Heel"),
        },
        any_of=(("error_gyro", "error_standard", "error_steering", "object"),),
    ),
    EntryTemplate(
        book=Book.RADAR,
        entry_code="RADAR_USE",
        title="Radar log, Part I: operational log",
        source=SOURCE,
        fields={
            "voyage_no": FieldSpec(label="Voyage no.", kind=FieldKind.TEXT, required=False),
            "watch": FieldSpec(label="Watch", kind=FieldKind.TEXT, required=False),
            "hours_in_use": FieldSpec(label="Hours in use", kind=FieldKind.QUANTITY, unit="h", maximum=24),
            "area": FieldSpec(label="Area of use", kind=FieldKind.TEXT),
            "weather_visibility": FieldSpec(label="Weather and visibility", kind=FieldKind.TEXT),
            "reasons": FieldSpec(label="Reason for use", kind=FieldKind.CHOICE, choices=RADAR_REASONS),
            "state_of_equipment": FieldSpec(label="State of equipment", kind=FieldKind.CHOICE, choices=RADAR_STATE),
            "equipment": FieldSpec(label="Type of equipment", kind=FieldKind.TEXT, required=False),
            "total_hours_run": FieldSpec(
                label="Total hours run (hour meter)", kind=FieldKind.QUANTITY, unit="h", required=False
            ),
        },
    ),
    EntryTemplate(
        book=Book.RADAR,
        entry_code="RADAR_TARGET",
        title="Radar log, Part II: log of targets",
        source=SOURCE,
        fields={
            "target_nature": FieldSpec(label="Nature of target", kind=FieldKind.CHOICE, choices=TARGET_NATURE),
            "description": FieldSpec(label="Description or locality of target", kind=FieldKind.TEXT),
            "range_poor": FieldSpec(label="Range of echo: poor", kind=FieldKind.QUANTITY, unit="nm", required=False),
            "range_good": FieldSpec(label="Range of echo: good", kind=FieldKind.QUANTITY, unit="nm", required=False),
            "range_ident": FieldSpec(
                label="Range of echo: identifiable", kind=FieldKind.QUANTITY, unit="nm", required=False
            ),
            "sea_state": FieldSpec(label="Sea state", kind=FieldKind.CHOICE, choices=SEA_STATE, required=False),
            "weather": FieldSpec(label="Weather", kind=FieldKind.TEXT, required=False),
            "pm_reading": FieldSpec(label="Performance monitor reading", kind=FieldKind.TEXT, required=False),
        },
        any_of=(("range_poor", "range_good", "range_ident"),),
    ),
    EntryTemplate(
        book=Book.GMDSS,
        entry_code="GMDSS_TRAFFIC",
        title="Radio traffic or event",
        source=SOURCE,
        fields={
            "traffic": FieldSpec(label="Kind", kind=FieldKind.CHOICE, choices=GMDSS_TRAFFIC),
            "station_called": FieldSpec(label="Station called", kind=FieldKind.TEXT, required=False),
            "calling_station": FieldSpec(label="Calling station", kind=FieldKind.TEXT, required=False),
            "frequency": FieldSpec(label="Frequency or channel", kind=FieldKind.TEXT, required=False),
            "details": FieldSpec(label="Event, message, position", kind=FieldKind.TEXT),
        },
    ),
    EntryTemplate(
        book=Book.GMDSS,
        entry_code="GMDSS_TEST",
        title="Radio test or check",
        source=SOURCE,
        fields={
            "test": FieldSpec(label="Test or check", kind=FieldKind.CHOICE, choices=GMDSS_TESTS),
            "result": FieldSpec(label="Result", kind=FieldKind.CHOICE, choices=("Satisfactory", "Defect found")),
            "frequency": FieldSpec(label="Frequency or channel", kind=FieldKind.TEXT, required=False),
            "details": FieldSpec(label="Details, defect, action taken", kind=FieldKind.TEXT, required=False),
        },
    ),
)
