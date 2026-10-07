"""Garbage Record Book page, after the form in MARPOL Annex V Appendix II as
amended by MEPC.277(70), laid out as a printed "Record of garbage discharges"
book (landscape): record number | date | time | position of the ship or port
or receiving ship | category | special or Polar Code area | distance from land
| discharge volume in m³ (to sea, to reception facility or ship, incinerated)
| exceptions (water depth if known, estimated loss or discharge) | signature
of officer, a comments line under the record, and the master's signature at
the foot of each completed page.

The category list A to K heads every page with the sea-discharge distances
of Annex V (``marpol.garbage.SEA_DISCHARGE``). Part I (categories A to I) and
Part II (cargo residues J and K, ships carrying solid bulk cargo) never share
a page. An accidental or other exceptional discharge or loss (regulation 7)
prints in the exceptions columns with the circumstances in its comments.

Record numbers run through each part of the export. Categories, operations
and field labels come from ``marpol/garbage.py``.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.platypus import Flowable, Table, TableStyle

from ..marpol.garbage import NOT_IN_SPECIAL_AREA, SEA_DISCHARGE, SPECIAL_AREAS, GarbageCategory, GarbageOperation
from ..models import Book
from .coded import CodedBookLayout
from .layout import (
    BOLD,
    HEAD,
    NOTE,
    RULE,
    SMALL,
    esc,
    fmt_date,
    fmt_scalar,
    fmt_time,
    footnotes,
    para,
    signature_text,
    value_html,
)
from .model import ReportData, ReportLine

_AMOUNT_COLUMN = {
    GarbageOperation.DISCHARGE_SEA.name: 7,
    GarbageOperation.DISCHARGE_RECEPTION.name: 8,
    GarbageOperation.INCINERATION.name: 9,
}
_LOSS = GarbageOperation.ACCIDENTAL_LOSS.name
_TOP_KEYS = frozenset(
    {"category", "amount_m3", "position", "port", "special_area", "distance_land_nm", "water_depth_m"}
)

_COLS = (
    ("Record no.", 12),
    ("Date", 19),
    ("Time<br/>(24 h)", 11),
    (
        "Position of the ship (latitude/longitude) or port if disposed of ashore or name of ship if discharged"
        " to another ship",
        None,
    ),
    ("Cat.", 9),
    ("Special / Polar area?", 18),
    ("Distance from land (nm)", 14),
    ("To sea", 14),
    ("To reception facility / ship", 17),
    ("Estimated amount incinerated", 17),
    ("Water depth, if known (m)", 14),
    ("Estimated loss / discharge (m³)", 16),
    ("Signature of officer", 40),
)

_PART_TITLE = {
    1: "Garbage discharges, Part 1: categories A to I",
    2: "Garbage discharges, Part 2: categories J and K (cargo residues)",
}

_AREAS = (*SPECIAL_AREAS, "Arctic area (Polar Code)")


def _distance(nm: float | None) -> str:
    if nm is None:
        return "No"
    return "Conditions" if nm == 0 else f"≥ {nm:g} nm"


def _part(line: ReportLine) -> int:
    v = line.field("category")
    try:
        return GarbageCategory[str(v.value)].part if v else 1
    except KeyError:
        return 1


_numbers_cache: dict[int, tuple[ReportData, dict[UUID, int]]] = {}


class GarbageLayout(CodedBookLayout):
    pagesize = landscape(A4)
    book = Book.GARBAGE
    book_title = "GARBAGE RECORD BOOK"
    form_note = (
        "Form after MARPOL Annex V, Appendix II (MEPC.277(70)). Electronic record format designed in line with"
        " MEPC.312(74)."
    )

    def __init__(self) -> None:
        fixed = sum(w for _, w in _COLS if w)
        self.col_widths = [(w if w else self.width / mm - fixed) * mm for _, w in _COLS]

    def _matrix(self) -> Flowable:
        cats = list(GarbageCategory)
        first = 30 * mm
        col = (self.width - first) / len(cats)
        rows = [
            [para("Garbage categories", HEAD)] + [para(f"<b>{c.name}</b> {esc(c.value)}", SMALL) for c in cats],
            [para("Discharge into sea outside special areas", SMALL)]
            + [para(_distance(SEA_DISCHARGE[c][0]), SMALL) for c in cats],
            [para("Discharge into sea inside special areas", SMALL)]
            + [para(_distance(SEA_DISCHARGE[c][1]), SMALL) for c in cats],
            [
                para(
                    "Distances from nearest land under Annex V reg. 4 and 6. Conditions: comminuted food waste,"
                    " ship en route, cleaning agents in wash water and cargo residues per the regulations."
                    " Special and Polar Code areas include, but are not limited to: "
                    + "; ".join(f"{n}. {esc(a)}" for n, a in enumerate(_AREAS, start=1))
                    + ". The quantity of each category is entered separately. Incineration and the disposal of"
                    " the resulting ashes are two separate operations. Exceptional discharges or losses of"
                    " garbage under regulation 7 of Annex V go in the exceptions columns, with comments.",
                    NOTE,
                )
            ]
            + [""] * len(cats),
        ]
        t = Table(rows, colWidths=[first] + [col] * len(cats))
        t.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("GRID", (0, 0), (-1, 2), 0.4, RULE),
                    ("SPAN", (0, 3), (-1, 3)),
                    ("LEFTPADDING", (0, 0), (-1, -1), 1.5),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 1.5),
                    ("TOPPADDING", (0, 0), (-1, -1), 0.8),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 0.8),
                ]
            )
        )
        return t

    def column_header(self) -> Flowable:
        n = len(_COLS)
        top = [para(name, HEAD) for name, _ in _COLS]
        top[7], top[10] = para("Discharge volume (m³)", HEAD), para("Exceptions", HEAD)
        for i in (8, 9, 11):
            top[i] = ""
        sub = [""] * n
        for i in (7, 8, 9, 10, 11):
            sub[i] = para(_COLS[i][0], HEAD)
        spans = [("SPAN", (i, 0), (i, 1)) for i in range(n) if i not in (7, 8, 9, 10, 11)]
        head = Table([top, sub], colWidths=self.col_widths)
        head.setStyle(
            TableStyle(
                [
                    *spans,
                    ("SPAN", (7, 0), (9, 0)),
                    ("SPAN", (10, 0), (11, 0)),
                    ("GRID", (0, 0), (-1, -1), 0.4, RULE),
                    ("BACKGROUND", (0, 0), (-1, -1), (0.92, 0.92, 0.92)),
                    ("BACKGROUND", (10, 0), (11, 1), (0.8, 0.8, 0.8)),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 1.5),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 1.5),
                ]
            )
        )
        t = Table([[self._matrix()], [head]], colWidths=[self.width])
        t.setStyle(
            TableStyle(
                [
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                    ("TOPPADDING", (0, 0), (-1, -1), 0),
                    ("BOTTOMPADDING", (0, 0), (-1, 0), 2),
                    ("BOTTOMPADDING", (0, 1), (-1, 1), 0),
                ]
            )
        )
        return t

    def line_flowable(self, line: ReportLine, data: ReportData) -> Flowable:
        tz = data.request.tz
        day = line.when.astimezone(tz).date()
        tpl = self._template(line.entry_code.value)

        def label(key: str) -> str:
            k = key[7:] if key.startswith("fields.") else key
            if tpl and k in tpl.fields:
                return tpl.fields[k].label
            return {"occurred_at": "Date/time", "remarks": "Remarks", "entry_code": "Operation"}.get(
                k, k.replace("_", " ")
            )

        def shown(lv) -> str:
            return value_html(lv, lambda x, u=lv.unit: fmt_scalar(x, u, tz))

        def number(lv) -> str:
            return value_html(lv, lambda x: fmt_scalar(x)) if lv else ""

        code = str(line.entry_code.value)
        cells = [""] * len(_COLS)
        cells[0] = para(str(self._numbers(data).get(line.entry_id, "")))
        cells[1] = para(value_html(line.occurred_at, lambda v: fmt_date(_when(v, tz))))
        cells[2] = para(value_html(line.occurred_at, lambda v: fmt_time(str(v), tz, day)))
        where = line.field("position", "port")
        cells[3] = para(value_html(where) if where else "")
        cells[4] = para(value_html(line.field("category")), BOLD)
        area = line.field("special_area")
        if area:
            cells[5] = para(value_html(area, lambda v: "No" if v == NOT_IN_SPECIAL_AREA else f"Yes: {v}"))
        cells[6] = para(number(line.field("distance_land_nm")))
        amount = line.field("amount_m3")
        if code in _AMOUNT_COLUMN:
            cells[_AMOUNT_COLUMN[code]] = para(number(amount))
        elif code == _LOSS:
            cells[10] = para(number(line.field("water_depth_m")))
            cells[11] = para(number(amount))
        cells[12] = [
            para(f"{'Signed' if s is line.signatures[0] else 'Re-signed'}: {signature_text(s, tz)}", SMALL)
            for s in line.signatures
        ]

        comments = [] if code in _AMOUNT_COLUMN else [f"<b>{value_html(line.title)}</b>"]
        comments += [f"{esc(label(v.key))}: {shown(v)}" for v in line.fields if v.key not in _TOP_KEYS]
        if line.remarks.value or line.remarks.struck:
            comments.append(value_html(line.remarks))
        notes = footnotes(line, data, label)
        rows = [cells]
        if comments or notes:
            rows.append(
                [para("", SMALL), [para("Comments: " + "; ".join(comments), SMALL)] + [para(n, NOTE) for n in notes]]
                + [""] * (len(_COLS) - 2)
            )
        t = Table(rows, colWidths=self.col_widths)
        t.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("GRID", (0, 0), (-1, -1), 0.4, RULE),
                    ("SPAN", (1, 1), (-1, 1)) if len(rows) > 1 else ("NOSPLIT", (0, 0), (-1, -1)),
                    ("LEFTPADDING", (0, 0), (-1, -1), 1.5),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 1.5),
                    ("TOPPADDING", (0, 0), (-1, -1), 0.8),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 0.8),
                ]
            )
        )
        return t

    def _numbers(self, data: ReportData) -> dict[UUID, int]:
        """Record number of each line: its place in its part, in print order."""
        hit = _numbers_cache.get(id(data))
        if hit is None or hit[0] is not data:
            if len(_numbers_cache) > 8:
                _numbers_cache.clear()
            count = {1: 0, 2: 0}
            numbers: dict[UUID, int] = {}
            for ln in self.ordered(data.lines):
                count[_part(ln)] += 1
                numbers[ln.entry_id] = count[_part(ln)]
            hit = (data, numbers)
            _numbers_cache[id(data)] = hit
        return hit[1]

    def ordered(self, lines: Sequence[ReportLine]) -> Sequence[ReportLine]:
        return sorted(super().ordered(lines), key=_part)  # stable: entry order within each part

    def break_key(self, line: ReportLine, data: ReportData) -> object:
        return _part(line)

    def page_heading(self, lines: Sequence[ReportLine], data: ReportData) -> str:
        return _PART_TITLE[_part(lines[0])] if lines else ""


def _when(v: object, tz) -> datetime:
    return datetime.fromisoformat(str(v)).astimezone(tz)
