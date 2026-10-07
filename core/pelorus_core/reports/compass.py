"""Compass Observation Book page.

IMO prescribes no form; this follows the common printed book ("Compass
Observation Book, Plain"), with both facing pages on one landscape sheet:
Date | G.M.T. | Ship's position (lat, long) | Ship's head (gyro, standard,
steering) | Bearing (true, gyro, standard) | Object | Error (gyro, standard,
steering) | Variation | Deviation (standard, steering) | Heel | Remarks |
Observer.

One entry per observation. The columns read these field keys; any other
field prints in the remarks with its name. When there is no bearing ("No
observation due to overcast sky"), the reason goes in ``object`` or the
remarks. Error, variation and deviation print signed, as the officer entered
them; nothing is calculated here.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC

from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Flowable, Table, TableStyle

from ..models import Book, Officer, Scalar
from .deck_log import _deg, _dm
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
    fmt_date,
    fmt_number,
    fmt_scalar,
    footnotes,
    master_signature,
    para,
    rank_label,
    value_html,
)
from .model import ReportData, ReportLine

SUB_HEAD = ParagraphStyle("compass_sub_head", parent=HEAD, fontSize=5.6, leading=6.6)

HEAD_KEYS = ("head_gyro", "head_standard", "head_steering")
BEARING_KEYS = ("bearing_true", "bearing_gyro", "bearing_standard")
ERROR_KEYS = ("error_gyro", "error_standard", "error_steering")
DEVIATION_KEYS = ("deviation_standard", "deviation_steering")
COLUMN_KEYS = frozenset(
    (*HEAD_KEYS, *BEARING_KEYS, *ERROR_KEYS, *DEVIATION_KEYS, "latitude", "longitude", "object", "variation", "heel")
)

# (group, column, width in mm); remarks take what is left.
_COLS = (
    ("", "Date", 19),
    ("", "G.M.T.", 10),
    ("Ship's position", "Lat", 16),
    ("Ship's position", "Long", 17),
    ("Ship's head", "Gyro", 9),
    ("Ship's head", "Standard", 12),
    ("Ship's head", "Steering", 12),
    ("Bearing", "True", 10),
    ("Bearing", "Gyro", 9),
    ("Bearing", "Standard", 12),
    ("", "Object", 18),
    ("Error", "Gyro", 9),
    ("Error", "Standard", 12),
    ("Error", "Steering", 12),
    ("", "Variation", 13),
    ("Deviation", "Standard", 12),
    ("Deviation", "Steering", 12),
    ("", "Heel", 8),
    ("", "Remarks", None),
    ("", "Observer", 24),
)


def _signed(v: Scalar) -> str:
    """+1, −0.3, 0: east positive, as written in the book."""
    if not isinstance(v, int | float) or isinstance(v, bool):
        return fmt_scalar(v)
    if v == 0:
        return "0"
    return ("+" if v > 0 else "−") + fmt_number(abs(float(v)) if isinstance(v, float) else abs(v)) + "°"


class CompassLayout(BookLayout):
    pagesize = landscape(A4)
    book = Book.COMPASS
    book_title = "COMPASS OBSERVATION BOOK"
    form_note = (
        "No IMO form is prescribed; layout follows the common printed compass observation book."
        " Error, variation and deviation as entered by the observer (+ east, − west)."
        " Electronic record format designed in line with MEPC.312(74)."
    )
    close_blank_space = True

    def __init__(self) -> None:
        fixed = sum(w for _, _, w in _COLS if w)
        self.col_widths = [(w if w else self.width / mm - fixed) * mm for _, _, w in _COLS]

    def column_header(self) -> Flowable:
        n = len(_COLS)
        top: list = [""] * n
        sub: list = [para(c, SUB_HEAD if g else HEAD) for g, c, _ in _COLS]
        cmds = [
            ("GRID", (0, 0), (-1, -1), 0.4, RULE),
            ("BACKGROUND", (0, 0), (-1, -1), (0.92, 0.92, 0.92)),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 1.2),
            ("RIGHTPADDING", (0, 0), (-1, -1), 1.2),
        ]
        i = 0
        while i < n:
            group = _COLS[i][0]
            j = i
            while j + 1 < n and group and _COLS[j + 1][0] == group:
                j += 1
            if group:
                top[i] = para(esc(group), HEAD)
                cmds.append(("SPAN", (i, 0), (j, 0)))
            else:
                top[i], sub[i] = sub[i], ""
                cmds.append(("SPAN", (i, 0), (i, 1)))
            i = j + 1
        t = Table([top, sub], colWidths=self.col_widths)
        t.setStyle(TableStyle(cmds))
        return t

    def line_flowable(self, line: ReportLine, data: ReportData) -> Flowable:
        f = line.field

        def cell(key: str, fmt=_deg) -> Flowable:
            return para(value_html(f(key), fmt))

        def label(key: str) -> str:
            k = key[7:] if key.startswith("fields.") else key
            return {"occurred_at": "G.M.T.", "remarks": "Remarks"}.get(k, k.replace("_", " "))

        gmt = line.when.astimezone(UTC)  # the book is kept in G.M.T. whatever the export zone
        remarks = [f"{esc(label(v.key))}: {value_html(v)}" for v in line.fields if v.key not in COLUMN_KEYS]
        if line.remarks.value or line.remarks.struck:
            remarks.append(value_html(line.remarks))
        s = line.signatures[-1]
        row = [
            para(value_html(line.occurred_at, lambda _: fmt_date(gmt))),
            para(value_html(line.occurred_at, lambda _: f"{gmt:%H%M}")),
            cell("latitude", lambda v: _dm(v, "NS", 2)),
            cell("longitude", lambda v: _dm(v, "EW", 3)),
            *(cell(k) for k in HEAD_KEYS),
            *(cell(k, lambda v: _deg(v) if isinstance(v, int) else fmt_scalar(v, "deg")) for k in BEARING_KEYS),
            para(value_html(f("object"))),
            *(cell(k, _signed) for k in ERROR_KEYS),
            cell("variation", _signed),
            *(cell(k, _signed) for k in DEVIATION_KEYS),
            cell("heel", _signed),
            [para("; ".join(remarks))] + [para(n, NOTE) for n in footnotes(line, data, label)],
            [
                para(f"{esc(s.signer_name)} ({esc(rank_label(s.signer_rank))})", SMALL),
                para(f'rev {line.revision} · <font name="{MONO}">{s.sign_hash[:8]}</font>', NOTE),
            ],
        ]
        t = Table([row], colWidths=self.col_widths)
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

    def signature_block(self, lines: Sequence[ReportLine], data: ReportData, master: Officer | None) -> Flowable:
        observers: list[str] = []
        for ln in lines:
            s = ln.signatures[-1]
            n = f"{s.signer_name} ({rank_label(s.signer_rank)})"
            if n not in observers:
                observers.append(n)
        ink = lambda days: (  # noqa: E731
            f"{days}Master: "
            + (f"<b>{esc(master.name)}</b> &nbsp; " if master else "")
            + "Signature ____________________________ &nbsp; Date ______________"
        )
        rows = [[para("Observers who signed on this page: " + (esc(", ".join(observers)) or "—"), SMALL)]]
        rows += [[para(m, BODY)] for m in master_signature(lines, data, ink)]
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
