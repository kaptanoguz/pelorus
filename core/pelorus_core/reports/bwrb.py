"""Ballast Water Record Book page in the coded form of resolution MEPC.369(80)
(codes A to H), laid out as the printed book: "Record of Ballast Water
Operations" with the name of the ship and IMO number, Date (dd-month-yyyy) |
Code (letter) | Item (number) | Record of operations / signature of officer in
charge, then the name and signature of the responsible officer and of the
master. With a tank register, a front page lists the ballast tanks and their
capacities and the total ballast water capacity. Codes and items come from
``marpol/ballast_water.py``."""

from __future__ import annotations

from collections.abc import Sequence

from ..bridge.rules import TankKind
from ..models import Book, Officer
from .coded import CodedBookLayout
from .layout import esc
from .model import ReportData, ReportLine


class BallastWaterLayout(CodedBookLayout):
    book = Book.BALLAST_WATER
    book_title = "BALLAST WATER RECORD BOOK"
    form_note = (
        "BWM Convention, Appendix II: coded form of MEPC.369(80), codes A to H; entries as per BWM.2/Circ.80."
        " Electronic record format designed in line with the MEPC.312(74) principles."
    )
    distinctive_letters = False
    date_header = "Date<br/>(dd-month-<br/>yyyy)"
    officers_label = "Name / signature of responsible officer(s), signed electronically"
    tank_plan_kinds = (TankKind.BALLAST,)
    tank_plan_title = "Ballast tanks and capacities"
    tank_plan_total = "Total ballast water capacity (m³)"

    def page_heading(self, lines: Sequence[ReportLine], data: ReportData) -> str:
        return "Record of Ballast Water Operations"

    def master_ink(self, master: Officer | None, days: str) -> str:
        name = f"<b>{esc(master.name)}</b> &nbsp; " if master else ""
        return f"{days}Name / Signature of Master: {name}________________________________"
