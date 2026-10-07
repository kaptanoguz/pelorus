"""A plain ruled book page: one row per signed entry under a two-level column
header, the officers who signed and the master's line at the foot.

The bridge's own books with no IMO form (compass, radar, GMDSS radio log)
print this way. A book names its columns; each column reads the line through
a function, so field keys stay in the book's module.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Flowable, Table, TableStyle

from ..models import Officer
from .layout import (
    BODY,
    HEAD,
    INK,
    MONO,
    NOTE,
    RULE,
    SMALL,
    BookLayout,
    esc,
    fmt_scalar,
    footnotes,
    master_signature,
    para,
    rank_label,
    value_html,
)
from .model import LineValue, ReportData, ReportLine

SUB_HEAD = ParagraphStyle("table_sub_head", parent=HEAD, fontSize=5.6, leading=6.6)

Cell = Callable[[ReportLine, ReportData], "str | list[Flowable]"]


@dataclass(frozen=True)
class Column:
    label: str
    width: float | None  # mm; None takes what is left (one per book)
    cell: Cell
    group: str = ""


def field(key: str, fmt: Callable | None = None) -> Cell:
    return lambda line, data: value_html(line.field(key), fmt)


def mark(key: str, value: str) -> Cell:
    """An "X" when the field holds this choice (Nature of target: Land, Ship, ...)."""

    def cell(line: ReportLine, data: ReportData) -> str:
        v = line.field(key)
        if v is None:
            return ""
        return value_html(v, lambda x: "X" if x == value else "")

    return cell


def signed_by(line: ReportLine, data: ReportData) -> list[Flowable]:
    s = line.signatures[-1]
    return [
        para(f"{esc(s.signer_name)} ({esc(rank_label(s.signer_rank))})", SMALL),
        para(f'rev {line.revision} · <font name="{MONO}">{s.sign_hash[:8]}</font>', NOTE),
    ]


def remarks(columns_keys: frozenset[str], title: bool = False, lead: str | None = None) -> Cell:
    """Fields no column reads, the remarks and the amendment notes; the ``lead`` field's value first."""

    def cell(line: ReportLine, data: ReportData) -> list[Flowable]:
        def label(key: str) -> str:
            k = key[7:] if key.startswith("fields.") else key
            return k.replace("_", " ").capitalize()

        parts = [f"<b>{value_html(line.title)}</b>"] if title else []
        if lead and (v := line.field(lead)) is not None:
            parts.append(value_html(v))
        parts += [
            f"{esc(label(v.key))}: {value_html(v, _scalar(v, data))}" for v in line.fields if v.key not in columns_keys
        ]
        if line.remarks.value or line.remarks.struck:
            parts.append(value_html(line.remarks))
        return [para("; ".join(parts))] + [para(n, NOTE) for n in footnotes(line, data, label)]

    return cell


def _scalar(v: LineValue, data: ReportData):
    return lambda x: fmt_scalar(x, v.unit, data.request.tz)


class TableBookLayout(BookLayout):
    pagesize = landscape(A4)
    close_blank_space = True
    officers_label = "Officers who signed on this page"
    columns: tuple[Column, ...] = ()

    def __init__(self) -> None:
        self._widths: dict[object, list[float]] = {}

    # --- columns, per part ------------------------------------------------------------

    def columns_for(self, key: object) -> tuple[Column, ...]:
        return self.columns

    def _col_widths(self, key: object) -> list[float]:
        if key not in self._widths:
            cols = self.columns_for(key)
            fixed = sum(c.width for c in cols if c.width)
            self._widths[key] = [(c.width if c.width else self.width / mm - fixed) * mm for c in cols]
        return self._widths[key]

    def column_header(self) -> Flowable:
        return self.column_header_for(None)

    def column_header_for(self, key: object) -> Flowable:
        cols = self.columns_for(key)
        n = len(cols)
        grouped = any(c.group for c in cols)
        top: list = [para(c.label, HEAD) for c in cols]
        cmds = [
            ("GRID", (0, 0), (-1, -1), 0.4, RULE),
            ("BACKGROUND", (0, 0), (-1, -1), (0.92, 0.92, 0.92)),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 1.2),
            ("RIGHTPADDING", (0, 0), (-1, -1), 1.2),
        ]
        rows = [top]
        if grouped:
            sub: list = [""] * n
            i = 0
            while i < n:
                g = cols[i].group
                j = i
                while j + 1 < n and g and cols[j + 1].group == g:
                    j += 1
                if g:
                    top[i] = para(esc(g), HEAD)
                    for x in range(i, j + 1):
                        if x > i:
                            top[x] = ""
                        sub[x] = para(cols[x].label, SUB_HEAD)
                    cmds.append(("SPAN", (i, 0), (j, 0)))
                else:
                    cmds.append(("SPAN", (i, 0), (i, 1)))
                i = j + 1
            rows.append(sub)
        t = Table(rows, colWidths=self._col_widths(key))
        t.setStyle(TableStyle(cmds))
        return t

    # --- lines -----------------------------------------------------------------------

    def line_flowable(self, line: ReportLine, data: ReportData) -> Flowable:
        key = self.break_key(line, data)
        row = []
        for c in self.columns_for(key):
            v = c.cell(line, data)
            row.append(para(v) if isinstance(v, str) else v)
        t = Table([row], colWidths=self._col_widths(key))
        t.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("GRID", (0, 0), (-1, -1), 0.4, RULE),
                    ("LEFTPADDING", (0, 0), (-1, -1), 1.2),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 1.2),
                    ("TOPPADDING", (0, 0), (-1, -1), 1),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
                ]
            )
        )
        return t

    # --- foot ------------------------------------------------------------------------

    def foot_lines(self, lines: Sequence[ReportLine], data: ReportData) -> list[str]:
        """Extra lines above the master's (radar: total hours run)."""
        return []

    def master_ink(self, master: Officer | None, days: str) -> str:
        return (
            f"{days}Master: "
            + (f"<b>{esc(master.name)}</b> &nbsp; " if master else "")
            + "Signature ____________________________ &nbsp; Date ______________"
        )

    def signature_block(self, lines: Sequence[ReportLine], data: ReportData, master: Officer | None) -> Flowable:
        names: list[str] = []
        for ln in lines:
            s = ln.signatures[-1]
            n = f"{s.signer_name} ({rank_label(s.signer_rank)})"
            if n not in names:
                names.append(n)
        rows = [[para(f"{esc(self.officers_label)}: " + (esc(", ".join(names)) or "—"), SMALL)]]
        rows += [[para(x, BODY)] for x in self.foot_lines(lines, data)]
        rows += [[para(m, BODY)] for m in master_signature(lines, data, lambda d: self.master_ink(master, d))]
        t = Table(rows, colWidths=[self.width])
        t.setStyle(
            TableStyle(
                [
                    ("BOX", (0, 0), (-1, -1), 0.6, INK),
                    ("TOPPADDING", (0, 1), (-1, -1), 6),
                    ("BOTTOMPADDING", (0, 1), (-1, -1), 5),
                ]
            )
        )
        return t
