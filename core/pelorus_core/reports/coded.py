"""Coded record book page: Date | Code (letter) | Item (number) | Record of
operations / signature of officer in charge, each item on its own line, the
officer's signature under each operation and the master's signature at the
foot of each completed page.

Oil Record Book Part I and II, the Cargo Record Book and the Ballast Water
Record Book (MEPC.369(80)) all print this way; a book layout only names its
book, title and form note. Code letters, item numbers and labels come from
the code tables in ``marpol/``, never from here.

Entries follow MEPC.1/Circ.736/Rev.2 (general guidance):

- dates dd-MONTH-yyyy (``fmt_date``), operations in the order executed,
  volumes in m³ with one decimal at least;
- a wrong value is struck through with a single line and stays legible, with
  the date and the signature of the correction beside it, and the corrected
  value on the next line;
- an entry signed after entries for later operations is a missed entry: it
  prints where it was entered, under "Entry pertaining to an earlier missed
  operational entry" with the entry date, then the operation with its own
  date (Example 21). It is never refused or moved silently;
- no empty lines between entries; the unused space at the foot of the page is
  closed with one line, then the master signs the page.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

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
    master_signature,
    para,
    rank_label,
    signature_text,
    value_html,
)
from .model import Amendment, ReportData, ReportLine

_COLS = (
    ("", 22),  # the layout's date_header
    ("Code<br/>(letter)", 14),
    ("Item<br/>(number)", 17),
    ("Record of operations / signature of officer in charge", None),
)


MISSED_ENTRY = "Entry pertaining to an earlier missed operational entry"


def _first_signed(line: ReportLine) -> datetime:
    return line.signatures[0].signed_at


def missed_entries(lines: Sequence[ReportLine]) -> frozenset[UUID]:
    """Lines (in operation time order) signed after a line for a later operation was signed."""
    late: set[UUID] = set()
    earliest_after: datetime | None = None
    for ln in reversed(lines):
        signed = _first_signed(ln)
        if earliest_after is not None and signed > earliest_after:
            late.add(ln.entry_id)
        earliest_after = signed if earliest_after is None else min(earliest_after, signed)
    return frozenset(late)


_missed_cache: dict[int, tuple[ReportData, frozenset[UUID]]] = {}


def _missed(data: ReportData) -> frozenset[UUID]:
    hit = _missed_cache.get(id(data))
    if hit is None or hit[0] is not data:
        if len(_missed_cache) > 8:
            _missed_cache.clear()
        hit = (data, missed_entries(data.lines))
        _missed_cache[id(data)] = hit
    return hit[1]


class CodedBookLayout(BookLayout):
    pagesize = A4
    book: Book
    close_blank_space = True
    form_particulars = True
    date_header = "Date"
    officers_label = "Officers in charge who signed on this page"

    def __init__(self) -> None:
        fixed = sum(w for _, w in _COLS if w)
        self.col_widths = [(w if w else self.width / mm - fixed) * mm for _, w in _COLS]

    def column_header(self) -> Flowable:
        t = Table([[para(n or self.date_header, HEAD) for n, _ in _COLS]], colWidths=self.col_widths)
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
        rows = []
        if line.entry_id in _missed(data):
            entered = line.signatures[0].signed_at.astimezone(tz)
            rows.append(
                [
                    para(fmt_date(entered)),
                    para("I" if self.book is Book.ORB_PART_I else "", BOLD),
                    "",
                    para(f"<b>{MISSED_ENTRY}</b>, entered {fmt_date(entered)} {entered:%H:%M}", BODY),
                ]
            )
        rows += [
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
        corrected: dict[str, list[str]] = {}
        for v in values:
            item = tpl.fields[v.key].item if tpl and v.key in tpl.fields else ""

            def shown(x, u=v.unit):
                return fmt_scalar(x, u, tz, day)

            amended = [a for a in line.amendments if a.key == f"fields.{v.key}"]
            if not amended:
                by_item.setdefault(item or "", []).append(f"{esc(label(v.key))}: {value_html(v, shown)}")
                continue
            # The wrong value struck through and dated/signed, the corrected value on the next line.
            out = corrected.setdefault(item or "", [])
            for a in amended:
                out.append(
                    f"<strike>{esc(label(v.key))}: {esc(shown(a.original))}</strike>"
                    f'<font size="6"> &nbsp; {self._correction_stamp(line, a, tz)}</font>'
                )
            current = v.model_copy(update={"struck": (), "markers": ()})
            out.append(f"{esc(label(v.key))}: {value_html(current, shown)}")
        for item in dict.fromkeys([*by_item, *corrected]):
            if item in by_item:
                rows.append(["", "", para(esc(item)), para("<br/>".join(by_item[item]))])
            for n, text in enumerate(corrected.get(item, ())):
                rows.append(["", "", para(esc(item)) if n == 0 and item not in by_item else "", para(text)])

        if line.remarks.value or line.remarks.struck:
            # A code with no items (ORB I code I, BWRB H, ...) is its remarks: no label.
            prefix = "" if tpl is not None and not tpl.fields else "Remarks: "
            rows.append(["", "", "", para(prefix + value_html(line.remarks))])
        # Corrections of a field print on its lines above; the rest (remarks, title, time) as notes.
        others = line.model_copy(
            update={"amendments": tuple(a for a in line.amendments if not a.key.startswith("fields."))}
        )
        for n in footnotes(others, data, label):
            rows.append(["", "", "", para(n, NOTE)])
        # Item rows each get a hairline; the signature(s) close the entry in a full-width row.
        item_rows = len(rows)
        sign_rows = []
        for s in line.signatures:
            word = "Signed" if s is line.signatures[0] else "Re-signed"
            sign_rows.append(len(rows))
            rows.append([para(f"{word}: {signature_text(s, tz)}", SMALL), "", "", ""])

        style = [
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LINEBEFORE", (1, 0), (-1, item_rows - 1), 0.4, RULE),
            ("BOX", (0, 0), (-1, -1), 0.4, RULE),
            ("TOPPADDING", (0, 0), (-1, -1), 0.8),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 0.8),
            ("LINEABOVE", (0, 1), (-1, item_rows - 1), 0.2, RULE),
        ]
        for r in sign_rows:
            style += [("SPAN", (0, r), (-1, r)), ("LINEABOVE", (0, r), (-1, r), 0.4, RULE)]
        t = Table(rows, colWidths=self.col_widths)
        t.setStyle(TableStyle(style))
        return t

    def ordered(self, lines: Sequence[ReportLine]) -> Sequence[ReportLine]:
        """Operations in the order executed; a missed entry where it was entered."""
        late = missed_entries(lines)
        if not late:
            return lines

        def key(ln: ReportLine) -> tuple[datetime, datetime]:
            if ln.entry_id not in late:
                return (ln.when, _first_signed(ln))
            # After the last operation already signed when this one was entered.
            before = [o.when for o in lines if o.entry_id not in late and _first_signed(o) < _first_signed(ln)]
            return (max(before, default=ln.when), _first_signed(ln))

        return sorted(lines, key=key)

    @staticmethod
    def _correction_stamp(line: ReportLine, a: Amendment, tz) -> str:
        t = a.corrected_at.astimezone(tz)
        s = next((s for s in line.signatures if s.revision >= a.revision), None)
        signed = (
            f", signed {esc(s.signer_name)} ({esc(rank_label(s.signer_rank))}) {fmt_date(s.signed_at.astimezone(tz))}"
            if s
            else ""
        )
        return (
            f"Struck {fmt_date(t)} {t:%H:%M} by {esc(a.author_id)}{signed}, rev {a.revision}. Reason: {esc(a.reason)}"
        )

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
            [para(f"{esc(self.officers_label)}: " + (esc(", ".join(officers)) or "—"), SMALL)],
            *([para(m, BODY)] for m in master_signature(lines, data, lambda days: self.master_ink(master, days))),
        ]
        t = Table(rows, colWidths=[self.width])
        t.setStyle(
            TableStyle(
                [
                    ("BOX", (0, 0), (-1, -1), 0.6, INK),
                    ("TOPPADDING", (0, 1), (-1, -1), 8),
                    ("BOTTOMPADDING", (0, 1), (-1, -1), 6),
                ]
            )
        )
        return t

    def master_ink(self, master: Officer | None, days: str) -> str:
        """The blank line for the master's signature in ink. ``days`` names the days it is for, or is empty."""
        return (
            days
            + "Signature of master ________________________________ &nbsp; Name "
            + (f"<b>{esc(master.name)}</b>" if master else "______________________")
            + " &nbsp; Date ______________"
        )


def _local(v: object, tz) -> datetime:
    return datetime.fromisoformat(str(v)).astimezone(tz)
