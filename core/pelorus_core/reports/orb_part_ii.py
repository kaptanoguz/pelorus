"""Oil Record Book Part II page (cargo and ballast operations, oil tankers),
after the form in MARPOL Annex I Appendix III. Codes A to R and items 1 to 85
come from ``marpol/orb_part_ii.py``."""

from __future__ import annotations

from collections.abc import Sequence

from ..bridge.rules import TankKind
from ..models import Book, Officer
from .coded import CodedBookLayout
from .model import ReportData, ReportLine


class OrbPartIILayout(CodedBookLayout):
    book = Book.ORB_PART_II
    book_title = "OIL RECORD BOOK PART II"
    form_note = (
        "Cargo/ballast operations (oil tankers). Codes and items after MARPOL Annex I, Appendix III, Part II."
        " Electronic record format designed in line with MEPC.312(74)."
    )
    tank_plan_kinds = (TankKind.CARGO, TankKind.SLOP)

    def page_heading(self, lines: Sequence[ReportLine], data: ReportData) -> str:
        return "Cargo/Ballast Operations (Oil Tankers)"

    def master_ink(self, master: Officer | None, days: str) -> str:
        """The printed page has only "Signature of Master" at its foot."""
        return f"{days}Signature of Master ________________________________"
