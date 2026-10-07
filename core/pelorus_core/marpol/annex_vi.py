"""MARPOL Annex VI record entries.

- Ozone-depleting substances, regulation 12.6: the ODS Record Book entries
  .1 to .5 (with .3.1 deliberate and .3.2 non-deliberate discharge).
- Fuel oil changeover, regulation 14.6: volume of low sulphur fuel oil in
  each tank, date, time and position when the changeover is completed before
  entering an emission control area, or started after leaving one.
- NOx Tier, regulation 13.5.3: tier and on/off status of marine diesel
  engines on entry into and exit from a NOx Tier III emission control area.

The date and time of each entry is ``LogEntry.occurred_at``.
"""

from __future__ import annotations

from ..models import Book
from ._build import choice, loc, pos, qty, text
from .template import EntryTemplate

ODS = "MARPOL Annex VI reg. 12.6"
FUEL = "MARPOL Annex VI reg. 14.6"
NOX = "MARPOL Annex VI reg. 13.5.3"


def _ods(entry_code: str, item: str, title: str, **extra) -> EntryTemplate:
    return EntryTemplate(
        book=Book.ANNEX_VI,
        entry_code=entry_code,
        title=title,
        item=item,
        source=ODS,
        fields={
            "substance": text("Substance (e.g. R-22)"),
            "quantity_kg": qty("Quantity", unit="kg"),
            **extra,
        },
    )


_EQUIPMENT = text("Equipment")

ANNEX_VI = (
    _ods("ODS_RECHARGE", "12.6.1", "Recharge of equipment containing ODS", equipment=_EQUIPMENT),
    _ods("ODS_REPAIR", "12.6.2", "Repair or maintenance of equipment containing ODS", equipment=_EQUIPMENT),
    _ods("ODS_DISCHARGE_DELIBERATE", "12.6.3.1", "Deliberate discharge of ODS to the atmosphere", equipment=_EQUIPMENT),
    _ods(
        "ODS_DISCHARGE_NON_DELIBERATE",
        "12.6.3.2",
        "Non-deliberate discharge of ODS to the atmosphere",
        equipment=_EQUIPMENT,
        circumstances=text("Circumstances"),
    ),
    _ods(
        "ODS_TO_RECEPTION",
        "12.6.4",
        "Discharge of ODS to land-based reception facilities",
        port=loc("Port / reception facility"),
    ),
    _ods("ODS_SUPPLY", "12.6.5", "Supply of ODS to the ship", port=loc("Port", required=False)),
    *(
        EntryTemplate(
            book=Book.ANNEX_VI,
            entry_code=code,
            title=title,
            item="14.6",
            source=FUEL,
            fields={
                "eca": text("Emission control area"),
                "position": pos("Position of the ship"),
                "low_sulphur_tanks": text("Volume of low sulphur fuel oil in each tank"),
                "low_sulphur_total_m3": qty("Total low sulphur fuel oil on board"),
            },
        )
        for code, title in (
            ("FUEL_CHANGEOVER_BEFORE_ECA", "Fuel oil changeover completed before entering an ECA"),
            ("FUEL_CHANGEOVER_AFTER_ECA", "Fuel oil changeover commenced after leaving an ECA"),
        )
    ),
    EntryTemplate(
        book=Book.ANNEX_VI,
        entry_code="NOX_TIER_ECA",
        title="Tier and on/off status of marine diesel engines at NOx Tier III ECA boundary",
        item="13.5.3",
        source=NOX,
        fields={
            "boundary": choice("Boundary", ("entry", "exit")),
            "eca": text("Emission control area"),
            "position": pos("Position of the ship"),
            "engine": text("Engine"),
            "tier": choice("Tier", ("II", "III")),
            "status": choice("Status", ("on", "off")),
        },
    ),
)
