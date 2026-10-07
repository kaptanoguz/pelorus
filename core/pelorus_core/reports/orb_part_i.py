"""Oil Record Book Part I page, as the form in MARPOL Annex I Appendix III
(MEPC.187(59)) prints it. Codes and items: ``marpol/orb.py``."""

from __future__ import annotations

from ..models import Book
from .coded import CodedBookLayout


class OrbPartILayout(CodedBookLayout):
    book = Book.ORB_PART_I
    book_title = "OIL RECORD BOOK PART I"
    form_note = (
        "Machinery space operations (all ships). Form: MARPOL Annex I, Appendix III (MEPC.187(59));"
        " entries per MEPC.1/Circ.736/Rev.2. Electronic record format designed in line with MEPC.312(74)."
    )
