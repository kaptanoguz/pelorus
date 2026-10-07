"""Inspector export: report data, pages, seals and the PDF in one call, and
the check the office runs when a QR code is scanned."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime

from ..bridge.rules import TankRegister
from ..events import EventEnvelope
from ..models import Book, Officer
from .bwrb import BallastWaterLayout
from .cargo_record import CargoRecordLayout
from .collect import ExportError, collect
from .compass import CompassLayout
from .deck_log import DeckLogLayout
from .engine_log import EngineLogLayout
from .garbage import GarbageLayout
from .gmdss import GmdssLayout
from .layout import BookLayout, draw_pdf, paginate
from .model import ReportData, ReportLine, ReportRequest, VesselParticulars
from .orb_part_i import OrbPartILayout
from .orb_part_ii import OrbPartIILayout
from .radar import RadarLayout
from .seal import page_seals, verification_url

# Annex VI entries have no layout yet.
LAYOUTS: Mapping[Book, BookLayout] = {
    Book.DECK: DeckLogLayout(),
    Book.ENGINE: EngineLogLayout(),
    Book.ORB_PART_I: OrbPartILayout(),
    Book.ORB_PART_II: OrbPartIILayout(),
    Book.GARBAGE: GarbageLayout(),
    Book.BALLAST_WATER: BallastWaterLayout(),
    Book.CARGO_RECORD: CargoRecordLayout(),
    Book.COMPASS: CompassLayout(),
    Book.RADAR: RadarLayout(),
    Book.GMDSS: GmdssLayout(),
}


@dataclass(frozen=True)
class SealedPages:
    data: ReportData
    pages: list[list[ReportLine]]
    seals: list[str]


@dataclass(frozen=True)
class InspectorReport:
    pdf: bytes
    data: ReportData
    seals: list[str]
    urls: list[str]


def layout_for(book: Book) -> BookLayout:
    try:
        return LAYOUTS[book]
    except KeyError:
        raise ExportError(f"no inspector layout for the {book} book yet") from None


def seal_pages(events: Iterable[EventEnvelope], request: ReportRequest) -> SealedPages:
    """Report data, its page split and the page seals, from the chain alone. No PDF is drawn."""
    layout = layout_for(request.book)
    data = collect(events, request)
    pages = paginate(layout, data)
    return SealedPages(data, pages, page_seals(data, pages))


def render_report(
    events: Iterable[EventEnvelope],
    request: ReportRequest,
    particulars: VesselParticulars,
    verify_base_url: str,
    master: Officer | None = None,
    exported_at: datetime | None = None,
    tanks: TankRegister | None = None,
    watermark: str | None = None,
) -> InspectorReport:
    """The inspector PDF for one book and period.

    ``events`` is the ship chain from the first event (``SqliteEventStore.read_all()``
    on board, or the office mirror). ``verify_base_url`` is the office mirror's
    public address printed in each page's QR code. ``tanks`` (the ship's tank
    register) adds the unsealed "Plan view of cargo and slop tanks" front page
    to the ORB Part II and Cargo Record Book. ``watermark`` is stamped across every page
    after the seals are computed, so it never changes a seal.
    """
    if particulars.imo != request.vessel_imo:
        raise ExportError("particulars are for another vessel")
    sealed = seal_pages(events, request)
    urls = [verification_url(verify_base_url, sealed.data, n, s) for n, s in enumerate(sealed.seals, start=1)]
    pdf = draw_pdf(
        layout_for(request.book),
        sealed.data,
        particulars,
        sealed.pages,
        sealed.seals,
        urls,
        master,
        exported_at or datetime.now(UTC),
        tanks,
        watermark,
    )
    return InspectorReport(pdf=pdf, data=sealed.data, seals=sealed.seals, urls=urls)


def verify_page(
    events: Iterable[EventEnvelope],
    request: ReportRequest,
    page: int,
    seal: str,
) -> bool:
    """Rebuild the export from a copy of the ship chain and compare one page seal.

    ``request.through_sequence`` must be the chain point printed on the page,
    so a chain that has grown since the export still gives the same pages.
    """
    if request.through_sequence is None:
        raise ExportError("verification needs the chain point the export was taken at")
    seals = seal_pages(events, request).seals
    return 1 <= page <= len(seals) and seals[page - 1] == seal
