"""Radar log page, after the common printed radar log book.

IMO prescribes no form. The book has two parts, which never share a page:

- Part I, operational log: voyage no., date, watch, hours in use, area of use,
  weather and visibility, reason for use / benefits obtained / limitations
  observed (with the book's abbreviations: T radar testing, P observer
  practice, WS collision warning against shipping, ...), state of equipment;
  the type of equipment heads the page and the total hours run (hour meter)
  is at its foot.
- Part II, log of targets: date and time, nature of target (land, ship,
  buoy, misc.), description or locality, measured range of echo (poor, good,
  identifiable), sea state (slight, moderate, rough), weather, performance
  monitor reading, remarks.

One entry per line of the book: ``RADAR_TARGET`` entries go to Part II,
every other radar entry to Part I. The columns read the field keys below.
"""

from __future__ import annotations

from collections.abc import Sequence

from ..models import Book
from .layout import fmt_date, fmt_scalar, fmt_time, value_html
from .model import ReportData, ReportLine
from .table import Column, TableBookLayout, field, mark, remarks, signed_by

TARGET = "RADAR_TARGET"

# Part I
VOYAGE, WATCH, HOURS, AREA, WEATHER_VIS = "voyage_no", "watch", "hours_in_use", "area", "weather_visibility"
REASONS, STATE, EQUIPMENT, TOTAL_HOURS = "reasons", "state_of_equipment", "equipment", "total_hours_run"
# Part II
NATURE, DESCRIPTION, SEA, WEATHER, MONITOR = "target_nature", "description", "sea_state", "weather", "pm_reading"
RANGES = ("range_poor", "range_good", "range_ident")

REASON_CODES = (
    ("T", "Radar testing"),
    ("P", "Radar observer practice"),
    ("WS", "Collision warning against shipping"),
    ("WI", "Collision warning against ice"),
    ("WR", "Avoidance of rain squalls, etc."),
    ("BY", "Position checking against buoys"),
    ("L", "Making landfall"),
    ("CN", "Coastal navigation, by landmarks"),
    ("PC", "Locating pilot cutter"),
    ("PN", "Navigation in pilotage waters"),
    ("EH", "Entering harbour"),
    ("B", "Berthing"),
    ("UB", "Unberthing"),
    ("LH", "Leaving harbour"),
)


def _part(line: ReportLine) -> int:
    return 2 if str(line.entry_code.value) == TARGET else 1


def _date(line: ReportLine, data: ReportData) -> str:
    return value_html(line.occurred_at, lambda v: fmt_date(line.when.astimezone(data.request.tz)))


def _watch(line: ReportLine, data: ReportData) -> str:
    w = line.field(WATCH)
    return (
        value_html(w) if w else value_html(line.occurred_at, lambda v: f"{line.when.astimezone(data.request.tz):%H%M}")
    )


_PART_I_KEYS = frozenset({VOYAGE, WATCH, HOURS, AREA, WEATHER_VIS, REASONS, STATE, EQUIPMENT, TOTAL_HOURS})
_PART_II_KEYS = frozenset({NATURE, DESCRIPTION, SEA, WEATHER, MONITOR, *RANGES})

PART_I = (
    Column("Voyage no.", 15, field(VOYAGE)),
    Column("Date", 19, _date),
    Column("Watch", 18, _watch),
    Column("Hours in use", 13, field(HOURS, lambda v: fmt_scalar(v))),
    Column("Area of use", 40, field(AREA)),
    Column("Weather and visibility", 36, field(WEATHER_VIS)),
    Column("Reason for use, benefits obtained and limitations observed", None, remarks(_PART_I_KEYS, lead=REASONS)),
    Column("State of equipment", 44, field(STATE)),
    Column("Signed", 26, signed_by),
)

PART_II = (
    Column(
        "Date and time",
        22,
        lambda line, data: value_html(line.occurred_at, lambda v: fmt_time(str(v), data.request.tz)),
    ),
    Column("Land", 8, mark(NATURE, "land"), "Nature of target"),
    Column("Ship", 8, mark(NATURE, "ship"), "Nature of target"),
    Column("Buoy", 8, mark(NATURE, "buoy"), "Nature of target"),
    Column("Misc.", 8, mark(NATURE, "misc"), "Nature of target"),
    Column("Description or locality of target", 46, field(DESCRIPTION)),
    Column("Poor", 10, field("range_poor"), "Measured range of echo"),
    Column("Good", 10, field("range_good"), "Measured range of echo"),
    Column("Ident.*", 10, field("range_ident"), "Measured range of echo"),
    Column("Slight", 9, mark(SEA, "slight"), "Sea state"),
    Column("Mod.", 9, mark(SEA, "moderate"), "Sea state"),
    Column("Rough", 9, mark(SEA, "rough"), "Sea state"),
    Column("Weather", 30, field(WEATHER)),
    Column("Performance monitor reading", 22, field(MONITOR)),
    Column("Remarks", None, remarks(_PART_II_KEYS)),
    Column("Signed", 26, signed_by),
)

_HEADING = {1: "Part I. Operational log", 2: "Part II. Log of targets"}


class RadarLayout(TableBookLayout):
    book = Book.RADAR
    book_title = "RADAR LOG BOOK"
    form_note = (
        "No IMO form is prescribed; layout follows the common printed radar log (Part I operational log,"
        " Part II log of targets). Reasons for use: "
        + ", ".join(f"{c} {t.lower()}" for c, t in REASON_CODES)
        + ". *Identifiable with the charted features. Electronic record format designed in line with MEPC.312(74)."
    )

    def columns_for(self, key: object):
        return PART_II if key == 2 else PART_I

    def ordered(self, lines: Sequence[ReportLine]) -> Sequence[ReportLine]:
        return sorted(lines, key=_part)  # stable: time order within each part

    def break_key(self, line: ReportLine, data: ReportData) -> object:
        return _part(line)

    def page_heading(self, lines: Sequence[ReportLine], data: ReportData) -> str:
        if not lines:
            return ""
        kinds = list(dict.fromkeys(str(v.value) for ln in lines if (v := ln.field(EQUIPMENT)) is not None))
        return _HEADING[_part(lines[0])] + (f" · Type of equipment: {', '.join(kinds)}" if kinds else "")

    def foot_lines(self, lines: Sequence[ReportLine], data: ReportData) -> list[str]:
        if not lines or _part(lines[0]) != 1:
            return []
        total = next((v for ln in reversed(lines) if (v := ln.field(TOTAL_HOURS)) is not None), None)
        return ["Total hours run: " + (value_html(total, lambda v: fmt_scalar(v, "h")) if total else "______________")]
