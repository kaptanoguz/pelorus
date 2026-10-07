"""Deck Log Book page.

IMO prescribes no form for the deck log book, so this follows the common
printed layout: one day per page, a line per event in time order with
course, speed, position and the weather columns, remarks on the right, and
the officers of the watch and the master signing at the foot of the page.

Deck entries keep free codes; the columns read these field keys when an
entry has them (first match wins), and every other field prints in the
remarks column with its name.
"""

from __future__ import annotations

from collections.abc import Sequence

from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.platypus import Flowable, Table, TableStyle

from ..models import Officer, Scalar
from .layout import (
    BODY,
    BOLD,
    GREY,
    HEAD,
    INK,
    MONO,
    NOTE,
    RULE,
    SMALL,
    BookLayout,
    esc,
    fmt_number,
    fmt_scalar,
    fmt_time,
    footnotes,
    master_signature,
    para,
    rank_label,
    value_html,
)
from .model import LineValue, ReportData, ReportLine

COURSE = ("course_deg", "course", "cog_deg", "cog", "heading_deg")
SPEED = ("speed_kn", "sog_kn", "sog", "speed")
POSITION = ("position",)
WIND_DIR = ("wind_dir", "wind_direction", "wind_dir_true_deg")
WIND_FORCE = ("wind_force", "wind_force_bft", "wind_speed_kn")
SEA = ("sea", "sea_state")
SWELL = ("swell",)
WEATHER = ("weather",)
VISIBILITY = ("visibility", "visibility_nm")
BAROMETER = ("barometer_hpa", "pressure_hpa", "barometer")
AIR_TEMP = ("air_temp_c", "air_temp")
COLUMN_KEYS = frozenset(
    (*COURSE, *SPEED, *POSITION, "latitude", "longitude", *WIND_DIR, *WIND_FORCE, *SEA, *SWELL, *WEATHER)
    + (*VISIBILITY, *BAROMETER, *AIR_TEMP)
)

LABELS = {
    "entry_code": "Code",
    "title": "Event",
    "occurred_at": "Time",
    "remarks": "Remarks",
    "latitude": "Latitude",
    "longitude": "Longitude",
}

WATCHES = ("0000–0400", "0400–0800", "0800–1200", "1200–1600", "1600–2000", "2000–2400")

# Column widths in mm; remarks take what is left of A4 landscape.
_COLS = (
    ("Time", 11),
    ("Event", 38),
    ("Course", 13),
    ("Speed kn", 12),
    ("Position", 27),
    ("Wind dir / force", 17),
    ("Sea / swell", 15),
    ("Weather", 15),
    ("Vis.", 11),
    ("Baro hPa", 13),
    ("Air °C", 10),
    ("Remarks", None),
    ("Signed", 20),
)


def label(key: str) -> str:
    k = key[7:] if key.startswith("fields.") else key
    return LABELS.get(k, k.replace("_", " "))


def _deg(v: Scalar) -> str:
    return f"{v:03.0f}°" if isinstance(v, int | float) and not isinstance(v, bool) else fmt_scalar(v)


def _plain(v: Scalar) -> str:
    return fmt_number(v) if isinstance(v, int | float) and not isinstance(v, bool) else fmt_scalar(v)


def _dm(v: Scalar, hemis: str, width: int) -> str:
    if not isinstance(v, int | float) or isinstance(v, bool):
        return fmt_scalar(v)
    a = abs(v)
    d = int(a)
    return f"{d:0{width}d}°{(a - d) * 60:04.1f}'{hemis[0] if v >= 0 else hemis[1]}"


class DeckLogLayout(BookLayout):
    pagesize = landscape(A4)
    book_title = "DECK LOG BOOK"
    form_note = "No IMO form is prescribed for the deck log; layout follows the common printed deck log."
    columns: tuple[tuple[str, float | None], ...] = _COLS
    watch_officer = "Officer of the watch (signed electronically)"

    def __init__(self) -> None:
        fixed = sum(w for _, w in self.columns if w)
        self.col_widths = [(w if w else self.width / mm - fixed) * mm for _, w in self.columns]

    def _style(self, header: bool = False) -> TableStyle:
        cmds = [
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 1.5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 1.5),
            ("TOPPADDING", (0, 0), (-1, -1), 1.2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 1.2),
            ("GRID", (0, 0), (-1, -1), 0.4, RULE),
        ]
        if header:
            cmds.append(("BACKGROUND", (0, 0), (-1, -1), (0.92, 0.92, 0.92)))
        return TableStyle(cmds)

    def column_header(self) -> Flowable:
        t = Table([[para(esc(name), HEAD) for name, _ in self.columns]], colWidths=self.col_widths)
        t.setStyle(self._style(header=True))
        return t

    def line_flowable(self, line: ReportLine, data: ReportData) -> Flowable:
        tz = data.request.tz
        f = line.field
        day = line.when.astimezone(tz).date()

        def cell(keys: tuple[str, ...], fmt=_plain) -> str:
            return value_html(f(*keys), fmt)

        position = value_html(f(*POSITION))
        if not position and (f("latitude") or f("longitude")):
            position = "<br/>".join(
                x
                for x in (
                    value_html(f("latitude"), lambda v: _dm(v, "NS", 2)),
                    value_html(f("longitude"), lambda v: _dm(v, "EW", 3)),
                )
                if x
            )
        wind = " / ".join(x for x in (cell(WIND_DIR, _deg), cell(WIND_FORCE)) if x)
        sea = " / ".join(x for x in (cell(SEA), cell(SWELL)) if x)

        other = [v for v in line.fields if v.key not in COLUMN_KEYS]
        remarks = [f"{esc(label(v.key))}: {value_html(v, tz_fmt(v, tz, day))}" for v in other]
        if line.remarks.value or line.remarks.struck:
            remarks.append(value_html(line.remarks))
        notes = footnotes(line, data, label)

        signed = line.signatures[-1]
        row = [
            para(value_html(line.occurred_at, lambda v: fmt_time(str(v), tz, day))),
            [
                para(value_html(line.title), BOLD),
                para(value_html(line.entry_code), NOTE),
            ],
            para(cell(COURSE, _deg)),
            para(cell(SPEED)),
            para(position),
            para(wind),
            para(sea),
            para(cell(WEATHER)),
            para(cell(VISIBILITY)),
            para(cell(BAROMETER)),
            para(cell(AIR_TEMP)),
            [para("; ".join(remarks))] + [para(n, NOTE) for n in notes],
            [
                para(esc(signed.signer_name), SMALL),
                para(f'rev {line.revision} · <font name="{MONO}">{signed.sign_hash[:8]}</font>', NOTE),
            ],
        ]
        t = Table([row], colWidths=self.col_widths)
        t.setStyle(self._style())
        return t

    def break_key(self, line: ReportLine, data: ReportData) -> object:
        return line.when.astimezone(data.request.tz).date()

    def page_heading(self, lines: Sequence[ReportLine], data: ReportData) -> str:
        if not lines:
            return ""
        return "Date " + lines[0].when.astimezone(data.request.tz).strftime("%A %d %B %Y")

    def signature_block(self, lines: Sequence[ReportLine], data: ReportData, master: Officer | None) -> Flowable:
        return self.watch_block(
            lines, data, master_signature(lines, data, lambda days: sign_line("Master", master, days))
        )

    def watch_block(self, lines: Sequence[ReportLine], data: ReportData, closing: Sequence[str]) -> Flowable:
        """Who signed in each watch, then the page-foot signature lines (``closing``)."""
        tz = data.request.tz
        by_watch: list[list[str]] = [[] for _ in WATCHES]
        for ln in lines:
            s = ln.signatures[-1]
            name = f"{s.signer_name} ({rank_label(s.signer_rank)})"
            names = by_watch[ln.when.astimezone(tz).hour // 4]
            if name not in names:
                names.append(name)
        col = (self.width - 34 * mm) / len(WATCHES)
        rows = [
            [para("Watch", HEAD)] + [para(w, HEAD) for w in WATCHES],
            [para(esc(self.watch_officer), SMALL)] + [para(esc(", ".join(n)) if n else "—", SMALL) for n in by_watch],
        ]
        rows += [[para(c, BODY)] + [""] * len(WATCHES) for c in closing]
        t = Table(rows, colWidths=[34 * mm] + [col] * len(WATCHES))
        cmds = [
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("GRID", (0, 0), (-1, 1), 0.4, RULE),
            ("BOX", (0, 0), (-1, -1), 0.6, INK),
            ("TOPPADDING", (0, 2), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 2), (-1, -1), 6),
            ("TEXTCOLOR", (0, 0), (-1, -1), GREY),
        ]
        cmds += [("SPAN", (0, r), (-1, r)) for r in range(2, len(rows))]
        t.setStyle(TableStyle(cmds))
        return t


def sign_line(role: str, officer: Officer | None, days: str = "") -> str:
    return (
        f"{esc(role)}: "
        + (f"<b>{esc(officer.name)}</b> &nbsp; " if officer else "")
        + days
        + "Signature ____________________________ &nbsp; Date ______________"
    )


def tz_fmt(v: LineValue, tz, day):
    return lambda x: fmt_scalar(x, v.unit, tz, day)
