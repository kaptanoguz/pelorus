"""Oil Record Book Part II page (cargo and ballast operations, oil tankers),
after the form in MARPOL Annex I Appendix III. Codes A to R and items 1 to 85
come from ``marpol/orb_part_ii.py``."""

from __future__ import annotations

from ..models import Book
from .coded import CodedBookLayout


class OrbPartIILayout(CodedBookLayout):
    book = Book.ORB_PART_II
    book_title = "OIL RECORD BOOK PART II"
    form_note = (
        "Cargo/ballast operations (oil tankers). Codes and items after MARPOL Annex I, Appendix III, Part II."
        " Electronic record format designed in line with MEPC.312(74)."
    )
