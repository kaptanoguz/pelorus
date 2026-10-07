"""Inspector exports: a book and a period as a sealed PDF.

``render_report`` reads the ship chain, keeps only signed entries at their
last signed revision, lays them out like the paper book, seals every page
with SHA-256 and prints a QR code linking to the office mirror, where
``verify_page`` rebuilds the page from the mirrored chain and compares.
"""

from .bwrb import BallastWaterLayout
from .cargo_record import CargoRecordLayout
from .coded import CodedBookLayout
from .collect import ExportError, collect
from .deck_log import DeckLogLayout
from .engine_log import EngineLogLayout
from .garbage import GarbageLayout
from .layout import BookLayout, LayoutError
from .model import (
    Amendment,
    ChainPoint,
    Excluded,
    LineValue,
    OfficeNote,
    ReportData,
    ReportLine,
    ReportRequest,
    SignatureMark,
    VesselParticulars,
)
from .orb_part_i import OrbPartILayout
from .orb_part_ii import OrbPartIILayout
from .seal import SEAL_FORMAT, page_seals, verification_url
from .service import LAYOUTS, InspectorReport, SealedPages, render_report, seal_pages, verify_page
from .verify import PageVerification, check_page, verification_html

__all__ = [
    "LAYOUTS",
    "SEAL_FORMAT",
    "Amendment",
    "BallastWaterLayout",
    "BookLayout",
    "CargoRecordLayout",
    "ChainPoint",
    "CodedBookLayout",
    "DeckLogLayout",
    "EngineLogLayout",
    "Excluded",
    "ExportError",
    "GarbageLayout",
    "InspectorReport",
    "LayoutError",
    "LineValue",
    "OfficeNote",
    "OrbPartILayout",
    "OrbPartIILayout",
    "PageVerification",
    "ReportData",
    "ReportLine",
    "ReportRequest",
    "SealedPages",
    "SignatureMark",
    "VesselParticulars",
    "check_page",
    "collect",
    "page_seals",
    "render_report",
    "seal_pages",
    "verification_url",
    "verification_html",
    "verify_page",
]
