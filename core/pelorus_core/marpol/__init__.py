"""Standard code tables for the environmental record books.

``MARPOL_CODES`` holds every template: Oil Record Book Part I and II, Cargo
Record Book, Garbage Record Book, Ballast Water Record Book and Annex VI
entries, with the
operation rules checked before approval. ``Logbook`` checks entries in those
books against it by default; the deck and engine log keep free codes.

Ballast water is under the BWM Convention, not MARPOL; it lives here with
the other environmental record books.
"""

from .annex_vi import ANNEX_VI
from .ballast_water import BALLAST_WATER, BALLAST_WATER_RULES, BallastWaterCode
from .cargo_record import CARGO_RECORD, CARGO_RECORD_RULES, CargoRecordCode, NlsCategory
from .garbage import GARBAGE, GARBAGE_RULES, SEA_DISCHARGE, SPECIAL_AREAS, GarbageCategory, GarbageOperation
from .orb import ORB_PART_I, OrbPartICode
from .orb_part_ii import ORB_PART_II, ORB_PART_II_RULES, OrbPartIICode
from .template import CodeTable, EntryTemplate, FieldKind, FieldSpec, Rule, TemplateViolation, parse_position

MARPOL_CODES = CodeTable(
    (*ORB_PART_I, *ORB_PART_II, *CARGO_RECORD, *GARBAGE, *BALLAST_WATER, *ANNEX_VI),
    rules={**ORB_PART_II_RULES, **CARGO_RECORD_RULES, **GARBAGE_RULES, **BALLAST_WATER_RULES},
)

__all__ = [
    "MARPOL_CODES",
    "BallastWaterCode",
    "CargoRecordCode",
    "CodeTable",
    "EntryTemplate",
    "FieldKind",
    "FieldSpec",
    "GarbageCategory",
    "GarbageOperation",
    "NlsCategory",
    "OrbPartICode",
    "OrbPartIICode",
    "Rule",
    "SEA_DISCHARGE",
    "SPECIAL_AREAS",
    "TemplateViolation",
    "parse_position",
]
