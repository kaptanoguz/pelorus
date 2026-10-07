"""Page layout shared by every book: fonts, value formatting, pagination and
the page frame (header, body, signature block, seal footer with QR).

A book layout (``deck_log.py``, ``coded.py``, ...) only says how its column
header, one line and the page-end signature block look. Pages are filled
here by measuring each line, so the page split is decided before anything
is drawn and the seals can be computed over exactly what each page shows.
"""

from __future__ import annotations

import io
import os
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from xml.sax.saxutils import escape

import reportlab
from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Flowable, Paragraph, Table, TableStyle

from ..bridge.rules import Tank, TankKind, TankRegister
from ..models import Officer, Scalar, SignerRole
from .model import LineValue, ReportData, ReportLine, SignatureMark, VesselParticulars

# --- fonts and styles ----------------------------------------------------------------

# Bitstream Vera ships inside ReportLab, so a bridge PC needs no system fonts.
# It covers Turkish and the other Latin names found in crew lists (ğ, ş, ı, İ).
SANS, SANS_BOLD, SANS_ITALIC = "PelorusSans", "PelorusSans-Bold", "PelorusSans-Italic"
MONO = "Courier"


def register_fonts() -> None:
    if SANS in pdfmetrics.getRegisteredFontNames():
        return
    d = os.path.join(os.path.dirname(reportlab.__file__), "fonts")
    pdfmetrics.registerFont(TTFont(SANS, os.path.join(d, "Vera.ttf")))
    pdfmetrics.registerFont(TTFont(SANS_BOLD, os.path.join(d, "VeraBd.ttf")))
    pdfmetrics.registerFont(TTFont(SANS_ITALIC, os.path.join(d, "VeraIt.ttf")))
    pdfmetrics.registerFont(TTFont("PelorusSans-BoldItalic", os.path.join(d, "VeraBI.ttf")))
    pdfmetrics.registerFontFamily(
        SANS, normal=SANS, bold=SANS_BOLD, italic=SANS_ITALIC, boldItalic="PelorusSans-BoldItalic"
    )


register_fonts()

INK = colors.black
GREY = colors.Color(0.35, 0.35, 0.35)
RULE = colors.Color(0.55, 0.55, 0.55)

BODY = ParagraphStyle("body", fontName=SANS, fontSize=7, leading=8.4, textColor=INK)
BOLD = ParagraphStyle("bold", parent=BODY, fontName=SANS_BOLD)
SMALL = ParagraphStyle("small", parent=BODY, fontSize=6, leading=7.2)
NOTE = ParagraphStyle("note", parent=SMALL, textColor=GREY)
HEAD = ParagraphStyle("head", parent=BODY, fontName=SANS_BOLD, fontSize=6.5, leading=7.6)
TITLE = ParagraphStyle("title", parent=BODY, fontName=SANS_BOLD, fontSize=11, leading=13)
RIGHT = ParagraphStyle("right", parent=BODY, alignment=2)
RIGHT_NOTE = ParagraphStyle("right_note", parent=NOTE, alignment=2)
MONO_SMALL = ParagraphStyle("mono", parent=SMALL, fontName=MONO, fontSize=6.2, leading=7.4)

# Shown next to a value that did not come from the officer's hand.
SOURCE_TAGS = {
    "nmea0183": "N",
    "nmea2000": "N2",
    "signalk": "SK",
    "voice_note": "V",
    "checklist": "CL",
    "quick_event": "Q",
    "constant": "C",
    "engine_log": "EL",
}
SOURCE_LEGEND = (
    "N NMEA 0183, N2 NMEA 2000 via gateway, SK Signal K, V voice note, CL checklist, Q quick event,"
    " EL engine log, C constant"
)

UNITS = {"m3": "m³", "deg": "°"}

# --- formatting ------------------------------------------------------------------------


def esc(text: object) -> str:
    return escape(str(text))


def fmt_number(v: float) -> str:
    return f"{v:.3f}".rstrip("0").rstrip(".") if isinstance(v, float) else str(v)


def fmt_m3(v: float) -> str:
    """Volumes keep one decimal at least, as written in the record books: 15.0 m³, 13.75 m³."""
    s = fmt_number(float(v))
    return s if "." in s else s + ".0"


def fmt_time(iso: str, tz, ref_date=None) -> str:
    """'04:00' when on ``ref_date``, else '07-OCT-2026 04:00'."""
    t = datetime.fromisoformat(iso).astimezone(tz)
    hm = t.strftime("%H:%M")
    return hm if ref_date is not None and t.date() == ref_date else f"{fmt_date(t)} {hm}"


MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")


def fmt_date(t) -> str:
    """dd-MONTH-yyyy in English whatever the PC's locale, e.g. 07-OCT-2026 (MEPC.1/Circ.736/Rev.2)."""
    return f"{t.day:02d}-{MONTHS[t.month - 1]}-{t.year}"


def fmt_scalar(v: Scalar, unit: str | None = None, tz=None, ref_date=None) -> str:
    if v is None:
        return "—"
    if isinstance(v, bool):
        return "Yes" if v else "No"
    if isinstance(v, int | float):
        if unit == "m3":
            return f"{fmt_m3(v)} m³"
        u = UNITS.get(unit or "", unit or "")
        return fmt_number(v) + ("" if not u else (u if u == "°" else f" {u}"))
    if tz is not None and _looks_iso(v):
        return fmt_time(v, tz, ref_date)
    return v


def _looks_iso(s: str) -> bool:
    if len(s) < 16 or s[4] != "-" or "T" not in s:
        return False
    try:
        return datetime.fromisoformat(s).tzinfo is not None
    except ValueError:
        return False


Formatter = Callable[[Scalar], str]


def value_html(lv: LineValue | None, fmt: Formatter | None = None) -> str:
    """Struck-through earlier values, then the value on record, its markers and source tag.

    The earlier value stays legible under a single line, as on paper.
    """
    if lv is None:
        return ""
    f = fmt or (lambda v: fmt_scalar(v, lv.unit))
    parts = [f"<strike>{esc(f(old))}</strike>" for old in lv.struck]
    parts.append(esc(f(lv.value)))
    html = " ".join(parts)
    if lv.markers:
        html += "<super>" + ",".join(str(m) for m in lv.markers) + "</super>"
    if lv.source in SOURCE_TAGS:
        html += f' <font color="#595959" size="5.5">[{SOURCE_TAGS[lv.source]}]</font>'
    return html


def rank_label(rank: str) -> str:
    return rank.replace("_", " ").title()


def signature_text(s: SignatureMark, tz) -> str:
    t = s.signed_at.astimezone(tz)
    return (
        f"{esc(s.signer_name)}, {esc(rank_label(s.signer_rank))}, {fmt_date(t)} {t:%H:%M}"
        f' · rev {s.revision} · <font name="{MONO}">{s.sign_hash[:12]}</font>'
    )


_COUNTERSIGNER = {SignerRole.MASTER: "Master", SignerRole.CHIEF_ENGINEER: "Chief Engineer"}


def master_signature(
    lines: Sequence[ReportLine],
    data: ReportData,
    ink: Callable[[str], str],
    role: SignerRole = SignerRole.MASTER,
) -> list[str]:
    """The master's signature lines at the foot of a page (or, with ``role``,
    the chief engineer's on the engine log).

    A day whose page the master countersigned prints the electronic
    countersignature (name, rank, time, hash). A countersignature the page no
    longer matches prints as not valid. Any day on the page without a valid
    countersignature keeps the layout's blank line for a signature in ink:
    ``ink(days)``, where ``days`` names those days on a page that has others
    countersigned, else is empty.
    """
    tz = data.request.tz
    days = sorted({ln.when.astimezone(tz).date() for ln in lines})
    several = len(days) > 1
    out: list[str] = []
    signed: set = set()
    title = _COUNTERSIGNER[role]
    for c in data.countersignatures_for(lines):
        if c.signer_role is not role:
            continue
        t = c.signed_at.astimezone(tz)
        who = f"<b>{esc(c.master_name)}</b>, {esc(rank_label(c.master_rank))}"
        when = f"{fmt_date(t)} {t:%H:%M} ({esc(data.request.tz_label)})"
        h = f'<font name="{MONO}" size="5.5">{c.sign_hash}</font>'
        if c.valid:
            signed.add(c.day)
            out.append(
                f"{title}: countersigned electronically (PIN) by {who}"
                + (f" for {fmt_date(c.day)}" if several else "")
                + f" on {when}<br/>SHA-256 {h}"
            )
        else:
            out.append(
                f"<font color='#B00020'><b>NOT VALID:</b></font> {title.lower()}'s countersignature of the"
                f" {fmt_date(c.day)} page by {who} on {when} no longer matches the page; entries changed after"
                f" it was countersigned and the {title.lower()} must countersign again.<br/>SHA-256 {h}"
            )
    blank = [d for d in days if d not in signed]
    if blank or not days:
        out.append(ink(f"for {', '.join(fmt_date(d) for d in blank)} &nbsp; " if signed else ""))
    return out


def footnotes(line: ReportLine, data: ReportData, label: Callable[[str], str]) -> list[str]:
    """Amendments, a correction waiting for signature, and office notes, as small print under the line."""
    tz = data.request.tz
    out = []
    for a in line.amendments:
        t = a.corrected_at.astimezone(tz)
        fv = line.field(a.key[7:]) if a.key.startswith("fields.") else None
        unit = fv.unit if fv else None
        old, new = esc(fmt_scalar(a.original, unit, tz)), esc(fmt_scalar(a.amended, unit, tz))
        out.append(
            f"<super>{a.marker}</super> {esc(label(a.key))} was <strike>{old}</strike>, now {new}."
            f" Corrected {fmt_date(t)} {t:%H:%M} by {esc(a.author_id)}"
            f" (rev {a.revision}). Reason: {esc(a.reason)}"
        )
    if line.correction_awaiting_signature:
        out.append("A later correction to this entry awaits signature and is not shown.")
    for o in line.office_notes:
        t = o.corrected_at.astimezone(tz)
        out.append(
            f"<i>Office note, not part of the ship record: {esc(label(o.key))}"
            f" proposed as {esc(fmt_scalar(o.proposed, tz=tz))}"
            f" ({esc(o.author_id)}, {fmt_date(t)} {t:%H:%M}). Reason: {esc(o.reason)}</i>"
        )
    return out


def para(html: str, style: ParagraphStyle = BODY) -> Paragraph:
    return Paragraph(html, style)


# --- the book layout interface --------------------------------------------------------


class BookLayout:
    pagesize: tuple[float, float]
    margin: float = 12 * mm
    book_title: str
    form_note: str

    @property
    def width(self) -> float:
        return self.pagesize[0] - 2 * self.margin

    def column_header(self) -> Flowable:
        raise NotImplementedError

    def column_header_for(self, key: object) -> Flowable:
        """The column header of a page whose lines have this ``break_key``. A book in parts
        with different columns (radar Part I and II) overrides it."""
        return self.column_header()

    def line_flowable(self, line: ReportLine, data: ReportData) -> Flowable:
        raise NotImplementedError

    def signature_block(self, lines: Sequence[ReportLine], data: ReportData, master: Officer | None) -> Flowable:
        raise NotImplementedError

    def break_key(self, line: ReportLine, data: ReportData) -> object:
        """Lines with a different key start a new page (the deck log starts each day on a new page)."""
        return None

    def page_heading(self, lines: Sequence[ReportLine], data: ReportData) -> str:
        return ""

    # Close the unused space between the last entry and the signature block with one line, as on paper.
    close_blank_space: bool = False
    # Header names the vessel as the MARPOL forms do: "Name of ship", "Distinctive number or letters".
    form_particulars: bool = False
    # The header's second particulars line ("Distinctive number or letters"); the BWRB prints the IMO number only.
    distinctive_letters: bool = True
    # The GMDSS radio log names the ship's MMSI.
    show_mmsi: bool = False
    # Kinds of tank listed on a "Plan view of tanks" front page, when a tank register is given.
    tank_plan_kinds: tuple[str, ...] = ()
    tank_plan_title: str = "Plan view of cargo and slop tanks"
    # Label of a "total capacity" row on that page, if the form has one.
    tank_plan_total: str | None = None

    def ordered(self, lines: Sequence[ReportLine]) -> Sequence[ReportLine]:
        """Print order. Time order by default; a book with parts (Garbage I and II) groups them."""
        return lines


class LayoutError(Exception):
    pass


def _height(f: Flowable, width: float) -> float:
    return f.wrap(width, 10_000)[1]


# --- page frame --------------------------------------------------------------------------

QR_SIZE = 24 * mm
GAP = 2.5 * mm


@dataclass(frozen=True)
class PageInfo:
    number: int
    total: int
    seal: str
    prev_seal: str | None
    url: str


def _header(
    layout: BookLayout, data: ReportData, particulars: VesselParticulars, lines: Sequence[ReportLine]
) -> Flowable:
    r = data.request
    p = particulars
    vessel = (
        f"Name of ship <b>{esc(p.name)}</b> · IMO {p.imo}"
        + (f" · Flag {esc(p.flag)}" if p.flag else "")
        + (f"<br/>Distinctive number or letters <b>{esc(p.call_sign or '—')}</b>" if layout.distinctive_letters else "")
        if layout.form_particulars
        else None
    )
    vessel = vessel or " · ".join(
        x
        for x in (
            f"<b>{esc(p.name)}</b>",
            f"IMO {p.imo}",
            p.flag and f"Flag {esc(p.flag)}",
            p.call_sign and f"Call sign {esc(p.call_sign)}",
            layout.show_mmsi and f"MMSI {esc(p.mmsi or '—')}",
            p.port_of_registry and f"Port of registry {esc(p.port_of_registry)}",
        )
        if x
    )
    ex = data.excluded
    left_out = (
        f"Not shown (not records): {ex.unsigned_drafts} unsigned draft(s), {ex.dismissed_drafts} dismissed draft(s),"
        f" {ex.corrections_awaiting_signature} correction(s) awaiting signature."
    )
    heading = layout.page_heading(lines, data)
    period = f"Period {fmt_date(r.start)} to {fmt_date(r.end)}, times {r.tz_label}"
    t = Table(
        [
            [para(esc(layout.book_title), TITLE), para(vessel, RIGHT)],
            [para(esc(layout.form_note), NOTE), para(period + (f" · <b>{esc(heading)}</b>" if heading else ""), RIGHT)],
            ["", para(left_out, RIGHT_NOTE)],
        ],
        colWidths=[layout.width * 0.5, layout.width * 0.5],
    )
    t.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0.6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0.6),
                ("LINEBELOW", (0, -1), (-1, -1), 0.6, INK),
            ]
        )
    )
    return t


def _footer_text(layout: BookLayout, data: ReportData, page: PageInfo, exported_at: datetime) -> Flowable:
    tp = data.through
    lines = [
        para(f"<b>Page {page.number} of {page.total}</b> · Page seal (SHA-256):", SMALL),
        para(page.seal, MONO_SMALL),
        para(
            f"Previous page seal {page.prev_seal[:16] + '…' if page.prev_seal else 'none (first page)'}"
            f" · Ship chain through event {tp.sequence}, hash {tp.hash[:16]}…"
            f" · Exported {exported_at:%Y-%m-%d %H:%M} UTC",
            SMALL,
        ),
        para(f"Verify: {esc(page.url)}", NOTE),
        para(
            "Electronic record export. Only entries signed by the responsible officer are shown; drafts are not"
            " records. A struck-through value was replaced by a signed correction and stays legible. Source tags: "
            + SOURCE_LEGEND
            + ". Sensor data only fills the draft; the officer's signature makes the record.",
            NOTE,
        ),
    ]
    t = Table([[x] for x in lines], colWidths=[layout.width - QR_SIZE - GAP])
    t.setStyle(
        TableStyle(
            [
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0.3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0.3),
            ]
        )
    )
    return t


def _draw_qr(c: Canvas, url: str, x: float, y: float) -> None:
    w = QrCodeWidget(url, barLevel="M")
    x0, y0, x1, y1 = w.getBounds()
    d = Drawing(QR_SIZE, QR_SIZE, transform=[QR_SIZE / (x1 - x0), 0, 0, QR_SIZE / (y1 - y0), 0, 0])
    d.add(w)
    renderPDF.draw(d, c, x, y)


# Pages are split without the vessel's particulars, so the office can rebuild
# them (and their seals) from the chain alone. The header reserves room for
# long particulars; a header that still does not fit is refused at drawing.
_HEADER_RESERVE_PARTICULARS = VesselParticulars(
    name="M" * 40, imo="0000000", flag="F" * 30, call_sign="C" * 8, port_of_registry="P" * 30, mmsi="0" * 9
)


def _frame_heights(layout: BookLayout, data: ReportData) -> tuple[float, float]:
    dummy = PageInfo(999, 999, "0" * 64, "0" * 64, "https://x/" + "x" * 240)
    header = _height(_header(layout, data, _HEADER_RESERVE_PARTICULARS, ()), layout.width)
    footer_text = _footer_text(layout, data, dummy, datetime(2000, 1, 1))
    footer = max(QR_SIZE, _height(footer_text, layout.width - QR_SIZE - GAP))
    return header, footer


def paginate(layout: BookLayout, data: ReportData) -> list[list[ReportLine]]:
    """Split lines into pages. A line never splits across pages; a day change can force a page."""
    header_h, footer_h = _frame_heights(layout, data)
    frame_h = layout.pagesize[1] - 2 * layout.margin - header_h - footer_h - 3 * GAP
    heads: dict = {}

    def body_height(k: object) -> float:
        if k not in heads:
            heads[k] = frame_h - _height(layout.column_header_for(k), layout.width)
        return heads[k]

    body_h = 0.0

    pages: list[list[ReportLine]] = []
    current: list[ReportLine] = []
    used = 0.0
    key: object = object()
    for line in layout.ordered(data.lines):
        h = _height(layout.line_flowable(line, data), layout.width)
        k = layout.break_key(line, data)
        sig = _height(layout.signature_block([*current, line], data, None), layout.width)
        if current and (k != key or used + h + sig > body_h):
            pages.append(current)
            current, used = [], 0.0
            sig = _height(layout.signature_block([line], data, None), layout.width)
        if not current:
            body_h = body_height(k)
        if used + h + sig > body_h:
            raise LayoutError(f"entry {line.entry_id} is too long for one page")
        current.append(line)
        used += h
        key = k
    if current or not pages:
        pages.append(current)
    return pages


def _draw_watermark(c: Canvas, layout: BookLayout, text: str) -> None:
    page_w, page_h = layout.pagesize
    c.saveState()
    c.setFillColorRGB(0.8, 0.1, 0.1, alpha=0.18)
    c.setFont("Helvetica-Bold", 0.11 * page_w)
    c.translate(page_w / 2, page_h / 2)
    c.rotate(55 if page_h > page_w else 30)
    c.drawCentredString(0, 0, text)
    c.restoreState()


def draw_pdf(
    layout: BookLayout,
    data: ReportData,
    particulars: VesselParticulars,
    pages: Sequence[Sequence[ReportLine]],
    seals: Sequence[str],
    urls: Sequence[str],
    master: Officer | None,
    exported_at: datetime,
    tanks: TankRegister | None = None,
    watermark: str | None = None,
) -> bytes:
    buf = io.BytesIO()
    c = Canvas(buf, pagesize=layout.pagesize, invariant=1)
    r = data.request
    c.setTitle(f"{layout.book_title} · {particulars.name} · {r.start.isoformat()} to {r.end.isoformat()}")
    c.setAuthor("Pelorus")
    c.setCreator("Pelorus")
    c.setSubject(f"IMO {r.vessel_imo} · ship chain through event {data.through.sequence}")
    c.setKeywords(" ".join(seals))

    w, m = layout.width, layout.margin
    page_w, page_h = layout.pagesize
    header_reserve, _ = _frame_heights(layout, data)
    plan = [t for t in tanks.tanks if t.kind in layout.tank_plan_kinds] if tanks else []
    if plan:
        _draw_tank_plan(c, layout, data, particulars, plan, exported_at, watermark)
    for i, lines in enumerate(pages):
        info = PageInfo(i + 1, len(pages), seals[i], seals[i - 1] if i else None, urls[i])

        # header
        header = _header(layout, data, particulars, lines)
        hh = header.wrap(w, page_h)[1]
        if hh > header_reserve:
            raise LayoutError("vessel particulars too long for the page header")
        header.drawOn(c, m, page_h - m - hh)
        y = page_h - m - header_reserve - GAP

        # body
        head = layout.column_header_for(layout.break_key(lines[0], data)) if lines else layout.column_header()
        body = [head] + [layout.line_flowable(ln, data) for ln in lines]
        if not lines:
            body.append(para("No signed entries in this period.", NOTE))
        for f in body:
            y -= f.wrap(w, page_h)[1]
            f.drawOn(c, m, y)

        # footer: seal text left, QR right
        footer = _footer_text(layout, data, info, exported_at)
        fh = footer.wrap(w - QR_SIZE - GAP, page_h)[1]
        footer_h = max(QR_SIZE, fh)
        footer.drawOn(c, m, m + footer_h - fh)
        _draw_qr(c, info.url, page_w - m - QR_SIZE, m + footer_h - QR_SIZE)

        # signature block just above the footer
        sig = layout.signature_block(lines, data, master)
        sh = sig.wrap(w, page_h)[1]
        sy = m + footer_h + GAP
        if sy + sh > y:
            raise LayoutError(f"page {info.number}: signature block overlaps the entries")
        sig.drawOn(c, m, sy)
        if layout.close_blank_space and y - (sy + sh) > 2 * GAP:
            c.setStrokeColor(INK)
            c.setLineWidth(0.6)
            c.line(m, y - GAP, m + w, sy + sh + GAP)
        if watermark:
            _draw_watermark(c, layout, watermark)
        c.showPage()
    c.save()
    return buf.getvalue()


def _draw_tank_plan(
    c: Canvas,
    layout: BookLayout,
    data: ReportData,
    particulars: VesselParticulars,
    tanks: Sequence[Tank],
    exported_at: datetime,
    watermark: str | None = None,
) -> None:
    """Front page: identification and capacity of the tanks the form asks for (cargo and slop
    tanks with the depth of the slop tanks; ballast tanks with the total capacity).

    The tank register is ship configuration, not the ship chain, so this page is
    not sealed and says so. It is a table; the plan drawing itself is not drawn.
    """
    w, m = layout.width, layout.margin
    page_h = layout.pagesize[1]
    header = _header(layout, data, particulars, ())
    y = page_h - m - header.wrap(w, page_h)[1]
    header.drawOn(c, m, y)

    rows = [[para("Identification of tanks", HEAD), para("Capacity (m³)", HEAD)]]
    rows += [[para(esc(t.name)), para(f"{t.capacity_m3:.3f}")] for t in tanks]
    if TankKind.SLOP in layout.tank_plan_kinds:
        slops = [t for t in tanks if t.kind is TankKind.SLOP]
        depths = "<br/>".join(f"{esc(t.name)}: {f'{t.depth_m:.3f}' if t.depth_m is not None else '—'}" for t in slops)
        rows.append([para("Depth of slop tank(s) (m)", HEAD), para(depths or "—")])
    if layout.tank_plan_total:
        rows.append([para(esc(layout.tank_plan_total), HEAD), para(f"{sum(t.capacity_m3 for t in tanks):.3f}")])
    table = Table(rows, colWidths=[w * 0.45, w * 0.25])
    table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.4, RULE),
                ("BACKGROUND", (0, 0), (-1, 0), (0.92, 0.92, 0.92)),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ]
        )
    )
    body = [
        para(esc(layout.tank_plan_title), TITLE),
        para("Capacity of each tank, from the ship's tank register.", NOTE),
        table,
        para(
            f"Tank register as held on board at export, {exported_at:%Y-%m-%d %H:%M} UTC. Ship configuration,"
            " not part of the ship chain: this page carries no seal and is not counted in the sealed pages that"
            " follow. Tank names should read as in the ship's certificate. The plan drawing is not reproduced.",
            NOTE,
        ),
    ]
    y -= 3 * GAP
    for f in body:
        y -= f.wrap(w, page_h)[1] + GAP
        f.drawOn(c, m, y)
    if watermark:
        _draw_watermark(c, layout, watermark)
    c.showPage()
