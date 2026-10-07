"""Ballast Water Record Book page in the coded form of resolution MEPC.369(80)
(codes A to H). Codes and items come from ``marpol/ballast_water.py``."""

from __future__ import annotations

from ..models import Book
from .coded import CodedBookLayout


class BallastWaterLayout(CodedBookLayout):
    book = Book.BALLAST_WATER
    book_title = "BALLAST WATER RECORD BOOK"
    form_note = (
        "BWM Convention, Appendix II: coded form of MEPC.369(80), codes A to H."
        " Electronic record format designed in line with the MEPC.312(74) principles."
    )
