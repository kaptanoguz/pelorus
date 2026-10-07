"""Garbage Record Book page, after the form in MARPOL Annex V Appendix II as
amended by MEPC.277(70): Date/Time | Position of the ship / remarks |
Category | Estimated amount discharged or incinerated (into sea, to
reception facility, incinerated) | Certification / signature, with the
master's signature at the foot of each completed page.

The category list A to K heads every page with the sea-discharge distances
of Annex V (``marpol.garbage.SEA_DISCHARGE``). Part I (categories A to I) and
Part II (cargo residues J and K, ships carrying solid bulk cargo) never share
a page. An accidental or other exceptional discharge or loss prints on the
same table with the amount lost and the reason in the remarks column.

Categories, operations and field labels come from ``marpol/garbage.py``.
"""

from __future__ import annotations

from collections.abc import Sequence

from reportlab.lib.units import mm
from reportlab.platypus import Flowable, Table, TableStyle

from ..marpol.garbage import SEA_DISCHARGE, GarbageCategory, GarbageOperation
from ..models import Book
from .coded import CodedBookLayout
from .layout import (
    BOLD,
    HEAD,
    NOTE,
    RULE,
    SMALL,
    esc,
    fmt_scalar,
    fmt_time,
    footnotes,
    para,
    signature_text,
    value_html,
)
from .model import ReportData, ReportLine

_AMOUNT_COLUMN = {
    GarbageOperation.DISCHARGE_SEA.name: 0,
    GarbageOperation.DISCHARGE_RECEPTION.name: 1,
    GarbageOperation.INCINERATION.name: 2,
}
_TOP_KEYS = frozenset({"category", "amount_m3", "position", "port"})

_COLS = (
    ("Date / time", 25),
    ("Position of the ship / remarks", None),
    ("Cat.", 10),
    ("Into sea m³", 15),
    ("To reception facility m³", 18),
    ("Incinerated m³", 16),
    ("Certification / signature", 40),
)

_PART_TITLE = {
    1: "Part I: all garbage other than cargo residues (categories A to I)",
    2: "Part II: cargo residues (categories J and K), ships carrying solid bulk cargo",
}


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


class GarbageLayout(CodedBookLayout):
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
        first = 26 * mm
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
                    " ship en route, cleaning agents in wash water and cargo residues per the regulations.",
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
        head = Table([[para(n, HEAD) for n, _ in _COLS]], colWidths=self.col_widths)
        head.setStyle(
            TableStyle(
                [
                    ("GRID", (0, 0), (-1, -1), 0.4, RULE),
                    ("BACKGROUND", (0, 0), (-1, -1), (0.92, 0.92, 0.92)),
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

        code = str(line.entry_code.value)
        where = line.field("position", "port")
        remarks = [value_html(where)] if where else []
        amounts = ["", "", ""]
        amount = line.field("amount_m3")
        if code in _AMOUNT_COLUMN:
            if amount:
                amounts[_AMOUNT_COLUMN[code]] = value_html(amount, lambda x: fmt_scalar(x))
        else:
            remarks.append(f"<b>{value_html(line.title)}</b>")
            if amount:
                remarks.append(f"{esc(label('amount_m3'))}: {shown(amount)}")
        remarks += [f"{esc(label(v.key))}: {shown(v)}" for v in line.fields if v.key not in _TOP_KEYS]
        if line.remarks.value or line.remarks.struck:
            remarks.append(value_html(line.remarks))

        row = [
            para(value_html(line.occurred_at, lambda v: fmt_time(str(v), tz))),
            [para("; ".join(remarks))] + [para(n, NOTE) for n in footnotes(line, data, label)],
            para(value_html(line.field("category")), BOLD),
            *(para(a) for a in amounts),
            [
                para(f"{'Signed' if s is line.signatures[0] else 'Re-signed'}: {signature_text(s, tz)}", SMALL)
                for s in line.signatures
            ],
        ]
        t = Table([row], colWidths=self.col_widths)
        t.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("GRID", (0, 0), (-1, -1), 0.4, RULE),
                    ("LEFTPADDING", (0, 0), (-1, -1), 1.5),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 1.5),
                    ("TOPPADDING", (0, 0), (-1, -1), 0.8),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 0.8),
                ]
            )
        )
        return t

    def ordered(self, lines: Sequence[ReportLine]) -> Sequence[ReportLine]:
        return sorted(super().ordered(lines), key=_part)  # stable: entry order within each part

    def break_key(self, line: ReportLine, data: ReportData) -> object:
        return _part(line)

    def page_heading(self, lines: Sequence[ReportLine], data: ReportData) -> str:
        return _PART_TITLE[_part(lines[0])] if lines else ""
