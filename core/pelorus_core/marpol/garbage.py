"""Garbage Record Book code table (MARPOL Annex V, Appendix II).

Categories A to K as amended by resolution MEPC.277(70) (in force 1 March
2018): Part I holds categories A to I, Part II (ships carrying solid bulk
cargo) holds the cargo residue categories J and K.

One entry per operation and category, as one line of the book: date/time
(``occurred_at``), position or port, category, estimated amount in m3, and
whether it went to sea, to a reception facility or was incinerated.

Operation rules, checked before approval:

- Discharge into the sea: the category matrix of Annex V regulations 3, 4
  and 6 (``SEA_DISCHARGE``), with distance from nearest land, en route, and
  inside or outside a special area. Position must be coordinates.
- Incineration: Annex VI regulation 16.2. PVC only in an incinerator with an
  IMO type approval certificate (16.2.6); no e-waste, as garbage containing
  more than traces of heavy metals (16.2.4).

A discharge or loss that breaks these rules is still recordable, under
``ACCIDENTAL_LOSS`` with the circumstances, as the book's separate table for
accidental or other exceptional discharges.
"""

from __future__ import annotations

from enum import StrEnum

from ..models import Book, LogEntry
from ._build import choice, flag, loc, pos, qty, text
from .template import EntryTemplate, Rule, value

SOURCE = "MARPOL Annex V App. II, Garbage Record Book (MEPC.277(70))"


class GarbageCategory(StrEnum):
    A = "Plastics"
    B = "Food wastes"
    C = "Domestic wastes"
    D = "Cooking oil"
    E = "Incinerator ashes"
    F = "Operational wastes"
    G = "Animal carcass(es)"
    H = "Fishing gear"
    I = "E-waste"  # noqa: E741
    J = "Cargo residues (non-HME)"
    K = "Cargo residues (HME)"

    @property
    def part(self) -> int:
        """Garbage Record Book part the category is recorded in."""
        return 2 if self in (GarbageCategory.J, GarbageCategory.K) else 1


class GarbageOperation(StrEnum):
    DISCHARGE_SEA = "Discharge into the sea"
    DISCHARGE_RECEPTION = "Discharge to reception facility or to other ships"
    INCINERATION = "Incineration"
    ACCIDENTAL_LOSS = "Accidental or other exceptional discharge or loss"


# Annex V regulation 1.14.
SPECIAL_AREAS = (
    "Mediterranean Sea",
    "Baltic Sea",
    "Black Sea",
    "Red Sea",
    "Gulfs area",
    "North Sea",
    "Antarctic area",
    "Wider Caribbean region",
)
NOT_IN_SPECIAL_AREA = "none"

# Minimum distance from nearest land in nm for a discharge into the sea, by
# category: (outside special areas, inside special areas). None = prohibited.
# Food waste B: the distance is for comminuted waste (<= 25 mm); uncomminuted
# needs 12 nm and is prohibited in special areas. Operational wastes F: only
# cleaning agents and additives in wash water that are not harmful to the
# marine environment (reg. 4.2, 4.3, 6.1.3). Animal carcasses G: 100 nm per
# the 2017 Guidelines (MEPC.295(71)). Cargo residues J in a special area:
# only under the conditions of reg. 6.1.2.
SEA_DISCHARGE: dict[GarbageCategory, tuple[float | None, float | None]] = {
    GarbageCategory.A: (None, None),
    GarbageCategory.B: (3, 12),
    GarbageCategory.C: (None, None),
    GarbageCategory.D: (None, None),
    GarbageCategory.E: (None, None),
    GarbageCategory.F: (0, 0),
    GarbageCategory.G: (100, None),
    GarbageCategory.H: (None, None),
    GarbageCategory.I: (None, None),
    GarbageCategory.J: (12, 12),
    GarbageCategory.K: (None, None),
}
_EN_ROUTE = {GarbageCategory.B, GarbageCategory.G, GarbageCategory.J}
_RECORD_AS_LOSS = "; if it happened, record it as ACCIDENTAL_LOSS with the circumstances"

_CATEGORY = choice("Category", tuple(c.name for c in GarbageCategory))


def _sea_discharge_rules(entry: LogEntry) -> list[str]:
    cat = GarbageCategory[value(entry, "category")]  # type: ignore[misc]
    in_sa = value(entry, "special_area") != NOT_IN_SPECIAL_AREA
    where = "inside a special area" if in_sa else "outside special areas"
    min_nm = SEA_DISCHARGE[cat][1 if in_sa else 0]
    if min_nm is None:
        return [f"{cat.name} {cat.value} may not be discharged into the sea {where} (Annex V){_RECORD_AS_LOSS}"]
    out = []
    if cat is GarbageCategory.B:
        comminuted = value(entry, "comminuted")
        if comminuted is None:
            out.append("comminuted: required for food waste")
        elif not comminuted:
            if in_sa:
                out.append(f"food waste must be comminuted to discharge {where} (reg. 6.1.1){_RECORD_AS_LOSS}")
            min_nm = 12
    if cat is GarbageCategory.F and value(entry, "wash_water_additives") is not True:
        out.append(
            "operational wastes may go into the sea only as cleaning agents or additives in wash water "
            f"(reg. 4.2, 4.3, 6.1.3){_RECORD_AS_LOSS}"
        )
    if cat is GarbageCategory.J and in_sa and value(entry, "reg_6_1_2_conditions") is not True:
        out.append(f"cargo residues {where} only under the conditions of reg. 6.1.2{_RECORD_AS_LOSS}")
    if cat in _EN_ROUTE and value(entry, "en_route") is not True:
        out.append(f"{cat.value} may be discharged only while the ship is en route{_RECORD_AS_LOSS}")
    distance = value(entry, "distance_land_nm")
    if isinstance(distance, int | float) and distance < min_nm:
        out.append(
            f"{cat.value} needs at least {min_nm:g} nm from nearest land {where}, got {distance:g}{_RECORD_AS_LOSS}"
        )
    return out


def _incineration_rules(entry: LogEntry) -> list[str]:
    cat = GarbageCategory[value(entry, "category")]  # type: ignore[misc]
    if cat is GarbageCategory.I:
        return [f"e-waste may not be incinerated on board (Annex VI reg. 16.2.4){_RECORD_AS_LOSS}"]
    if cat is GarbageCategory.A:
        pvc = value(entry, "contains_pvc")
        if pvc is None:
            return ["contains_pvc: required for plastics"]
        if pvc and value(entry, "incinerator_type_approved") is not True:
            return [
                "PVC may be incinerated only in an incinerator with an IMO type approval certificate "
                f"(Annex VI reg. 16.2.6){_RECORD_AS_LOSS}"
            ]
    return []


GARBAGE = (
    EntryTemplate(
        book=Book.GARBAGE,
        entry_code=GarbageOperation.DISCHARGE_SEA.name,
        title=GarbageOperation.DISCHARGE_SEA.value,
        source=SOURCE + "; Annex V reg. 3, 4, 6",
        fields={
            "category": _CATEGORY,
            "position": pos("Position of the ship"),
            "amount_m3": qty("Estimated amount discharged into sea"),
            "distance_land_nm": qty("Distance from nearest land", unit="nm"),
            "en_route": flag("Ship en route"),
            "special_area": choice("Special area", (NOT_IN_SPECIAL_AREA, *SPECIAL_AREAS)),
            "comminuted": flag("Food waste comminuted or ground (25 mm screen)", required=False),
            "wash_water_additives": flag(
                "Cleaning agents or additives in wash water, not harmful to the marine environment", required=False
            ),
            "reg_6_1_2_conditions": flag("Cargo residues in a special area: reg. 6.1.2 conditions met", required=False),
        },
    ),
    EntryTemplate(
        book=Book.GARBAGE,
        entry_code=GarbageOperation.DISCHARGE_RECEPTION.name,
        title=GarbageOperation.DISCHARGE_RECEPTION.value,
        source=SOURCE,
        fields={
            "category": _CATEGORY,
            "port": loc("Port, reception facility or receiving ship"),
            "amount_m3": qty("Estimated amount discharged to reception facility"),
            "receipt_ref": text("Reception facility receipt reference", required=False),
        },
    ),
    EntryTemplate(
        book=Book.GARBAGE,
        entry_code=GarbageOperation.INCINERATION.name,
        title=GarbageOperation.INCINERATION.value,
        source=SOURCE + "; Annex VI reg. 16",
        fields={
            "category": _CATEGORY,
            "position": loc("Position of the ship"),
            "amount_m3": qty("Estimated amount incinerated"),
            "incinerator_type_approved": flag("Incinerator holds an IMO type approval certificate"),
            "contains_pvc": flag("Contains PVC", required=False),
        },
    ),
    EntryTemplate(
        book=Book.GARBAGE,
        entry_code=GarbageOperation.ACCIDENTAL_LOSS.name,
        title=GarbageOperation.ACCIDENTAL_LOSS.value,
        source=SOURCE,
        fields={
            "category": _CATEGORY,
            "position": loc("Port or position of the ship"),
            "water_depth_m": qty("Depth of water, if known", unit="m", required=False),
            "amount_m3": qty("Estimated amount lost"),
            "circumstances": text("Reason for the discharge or loss and general remarks"),
        },
    ),
)

GARBAGE_RULES: dict[tuple[Book, str], tuple[Rule, ...]] = {
    (Book.GARBAGE, GarbageOperation.DISCHARGE_SEA.name): (_sea_discharge_rules,),
    (Book.GARBAGE, GarbageOperation.INCINERATION.name): (_incineration_rules,),
}
