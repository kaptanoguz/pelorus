"""Cargo Record Book page (noxious liquid substances in bulk), after the form
in MARPOL Annex II Appendix II. Codes A to K and items 1 to 37 come from
``marpol/cargo_record.py``."""

from __future__ import annotations

from ..bridge.rules import TankKind
from ..models import Book
from .coded import CodedBookLayout


class CargoRecordLayout(CodedBookLayout):
    book = Book.CARGO_RECORD
    book_title = "CARGO RECORD BOOK"
    form_note = (
        "Ships carrying noxious liquid substances in bulk. Codes and items after MARPOL Annex II,"
        " Appendix II (MEPC.118(52)). Electronic record format designed in line with MEPC.312(74)."
    )
    tank_plan_kinds = (TankKind.CARGO, TankKind.SLOP)
