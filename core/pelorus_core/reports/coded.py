"""Coded record book page: Date | Code (letter) | Item (number) | Record of
operations / signature of officer in charge, each item on its own line, the
officer's signature under each operation and the master's signature at the
foot of each completed page.

Oil Record Book Part I and II, the Cargo Record Book and the Ballast Water
Record Book (MEPC.369(80)) all print this way; a book layout only names its
book, title and form note. Code letters, item numbers and labels come from
the code tables in ``marpol/``, never from here.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import Flowable, Table, TableStyle

from ..marpol import MARPOL_CODES
from ..marpol.template import EntryTemplate
from ..models import Book, Officer
from .layout import (
    BODY,
    BOLD,
    HEAD,
    INK,
    NOTE,
    RULE,
    SMALL,
    BookLayout,
    esc,
    fmt_date,
    fmt_scalar,
    footnotes,
    para,
    rank_label,
    signature_text,
    value_html,
)
from .model import ReportData, ReportLine

_COLS = (
    ("Date", 22),
    ("Code<br/>(letter)", 14),
    ("Item<br/>(number)", 17),
    ("Record of operations / signature of officer in charge", None),
)


class CodedBookLayout(BookLayout):
    pagesize = A4
    book: Book

    def __init__(self) -> None:
        fixed = sum(w for _, w in _COLS if w)
        self.col_widths = [(w if w else self.width / mm - fixed) * mm for _, w in _COLS]

    def column_header(self) -> Flowable:
        t = Table([[para(n, HEAD) for n, _ in _COLS]], colWidths=self.col_widths)
        t.setStyle(
            TableStyle(
                [
                    ("GRID", (0, 0), (-1, -1), 0.4, RULE),
                    ("BACKGROUND", (0, 0), (-1, -1), (0.92, 0.92, 0.92)),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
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
            return {"occurred_at": "Date/time", "remarks": "Remarks", "entry_code": "Code"}.get(k, k.replace("_", " "))

        code = value_html(line.entry_code, self._letter)
        rows = [
            [
                para(value_html(line.occurred_at, lambda v: fmt_date(_local(v, tz)))),
                para(code, BOLD),
                para(esc(tpl.item) if tpl and tpl.item else ""),
                para(value_html(line.title), BOLD),
            ]
        ]

        # One row per form item, in the template's order; fields sharing an item share the row.
        order = list(tpl.fields) if tpl else []
        values = sorted(line.fields, key=lambda v: order.index(v.key) if v.key in order else len(order))
        by_item: dict[str, list[str]] = {}
        for v in values:
            item = tpl.fields[v.key].item if tpl and v.key in tpl.fields else ""
            text = f"{esc(label(v.key))}: {value_html(v, lambda x, u=v.unit: fmt_scalar(x, u, tz, day))}"
            by_item.setdefault(item or "", []).append(text)
        for item, texts in by_item.items():
            rows.append(["", "", para(esc(item)), para("; ".join(texts))])

        if line.remarks.value or line.remarks.struck:
            # A code with no items (ORB I code I, BWRB H, ...) is its remarks: no label.
            prefix = "" if tpl is not None and not tpl.fields else "Remarks: "
            rows.append(["", "", "", para(prefix + value_html(line.remarks))])
        for n in footnotes(line, data, label):
            rows.append(["", "", "", para(n, NOTE)])
        for s in line.signatures:
            word = "Signed" if s is line.signatures[0] else "Re-signed"
            rows.append(["", "", "", para(f"{word}: {signature_text(s, tz)}", SMALL)])

        t = Table(rows, colWidths=self.col_widths)
        t.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LINEBEFORE", (1, 0), (-1, -1), 0.4, RULE),
                    ("BOX", (0, 0), (-1, -1), 0.4, RULE),
                    ("TOPPADDING", (0, 0), (-1, -1), 0.8),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 0.8),
                ]
            )
        )
        return t

    def _template(self, code: object) -> EntryTemplate | None:
        try:
            return MARPOL_CODES.get(self.book, str(code))
        except KeyError:
            return None

    def _letter(self, code: object) -> str:
        tpl = self._template(code)
        if tpl and tpl.code:
            return tpl.code
        return str(code)[0] if code else ""

    def signature_block(self, lines: Sequence[ReportLine], data: ReportData, master: Officer | None) -> Flowable:
        officers: list[str] = []
        for ln in lines:
            for s in ln.signatures:
                n = f"{s.signer_name} ({rank_label(s.signer_rank)})"
                if n not in officers:
                    officers.append(n)
        rows = [
            [para("Officers in charge who signed on this page: " + (esc(", ".join(officers)) or "—"), SMALL)],
            [
                para(
                    "Signature of master ________________________________ &nbsp; Name "
                    + (f"<b>{esc(master.name)}</b>" if master else "______________________")
                    + " &nbsp; Date ______________",
                    BODY,
                )
            ],
        ]
        t = Table(rows, colWidths=[self.width])
        t.setStyle(
            TableStyle(
                [
                    ("BOX", (0, 0), (-1, -1), 0.6, INK),
                    ("TOPPADDING", (0, 1), (-1, 1), 8),
                    ("BOTTOMPADDING", (0, 1), (-1, 1), 6),
                ]
            )
        )
        return t


def _local(v: object, tz) -> datetime:
    return datetime.fromisoformat(str(v)).astimezone(tz)
