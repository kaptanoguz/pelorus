"""Oil Record Book code tables (MARPOL Annex I, Appendix III).

Part I (machinery space operations, all ships): codes A to I with item
numbers, as revised by resolution MEPC.187(59) (in force 1 January 2011).
Field split and wording of entries follow MEPC.1/Circ.736/Rev.2, "Guidance
for the recording of operations in the Oil Record Book Part I". MEPC.266(68)
(regulation 12, sludge tanks) did not change the form.

``entry_code`` is the code letter plus the item the line is booked under,
e.g. ``C12.3``. Items that the form records together on one line (13, 14
and 15 for a bilge discharge) are fields of one entry, each with its item.

Part II (cargo and ballast operations, oil tankers) is in ``orb_part_ii.py``.
"""

from __future__ import annotations

from enum import StrEnum

from ..models import Book
from ._build import flag, loc, pos, qty, text, time
from .template import EntryTemplate

SOURCE_I = "MARPOL Annex I App. III, ORB Part I (MEPC.187(59)); MEPC.1/Circ.736/Rev.2"


class OrbPartICode(StrEnum):
    """ORB Part I code letters and their headings."""

    A = "Ballasting or cleaning of oil fuel tanks"
    B = "Discharge of dirty ballast or cleaning water from oil fuel tanks referred to under section (A)"
    C = "Collection, transfer and disposal of oil residues (sludge)"
    D = "Non-automatic starting of discharge overboard, transfer or disposal otherwise of bilge water"
    E = "Automatic starting of discharge overboard, transfer or disposal otherwise of bilge water"
    F = "Condition of the oil filtering equipment"
    G = "Accidental or other exceptional discharges of oil"
    H = "Bunkering of fuel or bulk lubricating oil"
    I = "Additional operational procedures and general remarks"  # noqa: E741


def _p1(entry_code: str, title: str, item: str | None, **kw) -> EntryTemplate:
    return EntryTemplate(
        book=Book.ORB_PART_I, entry_code=entry_code, title=title, code=entry_code[0], item=item, source=SOURCE_I, **kw
    )


# Fields shared by the three bilge water lines (code D): items 13 and 14.
_D_13_14 = {
    "quantity_m3": qty("Quantity discharged or disposed of", "13"),
    "from_tank": text("Tank discharged from", "13"),
    "start_time": time("Start", "14"),
    "stop_time": time("Stop", "14"),
}

# Fields shared by the sludge disposal lines (code C item 12).
_C12 = {
    "from_tanks": text("Tank(s) emptied", "12"),
    "quantity_m3": qty("Quantity transferred or disposed of", "12"),
    "retained_m3": qty("Quantity retained in tank(s)", "12"),
}

ORB_PART_I = (
    _p1(
        "A",
        "Ballasting or cleaning of oil fuel tanks",
        None,
        fields={
            "tanks": text("Identity of tank(s) ballasted", "1"),
            "cleaned_since_oil": flag("Cleaned since they last contained oil", "2"),
            "previous_oil_type": text("Type of oil previously carried, if not cleaned", "2", required=False),
            "cleaning_start_time": time("Cleaning started", "3.1", required=False),
            "cleaning_start_position": loc("Position at start of cleaning", "3.1", required=False),
            "cleaning_end_time": time("Cleaning completed", "3.1", required=False),
            "cleaning_end_position": loc("Position at completion of cleaning", "3.1", required=False),
            "cleaning_method": text(
                "Tank(s) and method: rinsing through, steaming, chemicals (type and m3)", "3.2", required=False
            ),
            "cleaning_water_tanks": text("Tank(s) cleaning water was transferred to", "3.3", required=False),
            "cleaning_water_m3": qty("Cleaning water transferred", "3.3", required=False),
            "ballast_start_time": time("Ballasting started", "4.1", required=False),
            "ballast_start_position": loc("Position at start of ballasting", "4.1", required=False),
            "ballast_end_time": time("Ballasting completed", "4.1", required=False),
            "ballast_end_position": loc("Position at end of ballasting", "4.1", required=False),
            "ballast_m3": qty("Quantity of ballast, if tanks not cleaned", "4.2", required=False),
        },
        all_or_none=(
            ("cleaning_start_time", "cleaning_start_position", "cleaning_end_time", "cleaning_end_position"),
            ("cleaning_water_tanks", "cleaning_water_m3"),
            ("ballast_start_time", "ballast_start_position", "ballast_end_time", "ballast_end_position"),
        ),
    ),
    _p1(
        "B9.1",
        "Dirty ballast or cleaning water from oil fuel tanks discharged through 15 ppm equipment",
        "9.1",
        fields={
            "tanks": text("Identity of tank(s)", "5"),
            "start_position": pos("Position at start of discharge", "6"),
            "end_position": pos("Position on completion of discharge", "7"),
            "speed_kn": qty("Ship's speed during discharge", "8", unit="kn"),
            "quantity_m3": qty("Quantity discharged", "10"),
        },
    ),
    _p1(
        "B9.2",
        "Dirty ballast or cleaning water from oil fuel tanks discharged to reception facilities",
        "9.2",
        fields={
            "tanks": text("Identity of tank(s)", "5"),
            "port": loc("Port / reception facility", "9.2"),
            "quantity_m3": qty("Quantity discharged", "10"),
        },
    ),
    _p1(
        "C11",
        "Weekly inventory of oil residues (sludge) retained on board",
        "11",
        fields={
            "tank": text("Identity of tank", "11.1"),
            "capacity_m3": qty("Capacity of tank", "11.2"),
            "retained_m3": qty("Total quantity of retention", "11.3"),
        },
        not_greater=(("retained_m3", "capacity_m3"),),
    ),
    _p1(
        "C11.4",
        "Oil residue (sludge) collected by manual operation",
        "11.4",
        fields={
            "tank": text("Sludge tank collected to", "11.1"),
            "collected_m3": qty("Quantity collected by manual operation", "11.4"),
            "source": text("Collected from (e.g. purifier drain tank, drip trays)", "11.4"),
        },
    ),
    _p1(
        "C12.1",
        "Oil residue (sludge) discharged to reception facilities",
        "12.1",
        fields={**_C12, "port": loc("Port / reception facility", "12.1")},
    ),
    _p1(
        "C12.2",
        "Oil residue (sludge) transferred to another tank",
        "12.2",
        fields={
            **_C12,
            "to_tanks": text("Tank(s) transferred to", "12.2"),
            "to_tanks_total_m3": qty("Total content of receiving tank(s)", "12.2"),
        },
        not_greater=(("quantity_m3", "to_tanks_total_m3"),),
    ),
    _p1(
        "C12.3",
        "Oil residue (sludge) incinerated",
        "12.3",
        fields={**_C12, "operation_h": qty("Total time of incinerator operation", "12.3", unit="h")},
    ),
    _p1(
        "C12.4",
        "Oil residue (sludge) disposed of by other method",
        "12.4",
        fields={**_C12, "method": text("Method (e.g. burnt in boiler, evaporation)", "12.4")},
    ),
    _p1(
        "D15.1",
        "Bilge water discharged overboard through 15 ppm equipment",
        "15.1",
        fields={
            **_D_13_14,
            "start_position": pos("Position at start", "15.1"),
            "end_position": pos("Position at end", "15.1"),
        },
    ),
    _p1(
        "D15.2",
        "Bilge water discharged to reception facilities",
        "15.2",
        fields={**_D_13_14, "port": loc("Port / reception facility", "15.2")},
    ),
    _p1(
        "D15.3",
        "Bilge water transferred to holding or slop tank",
        "15.3",
        fields={
            **_D_13_14,
            "to_tank": text("Tank transferred to", "15.3"),
            "retained_m3": qty("Quantity retained in tank", "15.3"),
        },
        not_greater=(("quantity_m3", "retained_m3"),),
    ),
    _p1(
        "E16",
        "Bilge system put into automatic mode: discharge overboard through 15 ppm equipment",
        "16",
        fields={"time": time("Time put into automatic mode", "16"), "position": pos("Position", "16", required=False)},
    ),
    _p1(
        "E17",
        "Bilge system put into automatic mode: transfer to holding tank",
        "17",
        fields={"time": time("Time put into automatic mode", "17"), "to_tank": text("Holding tank", "17")},
    ),
    _p1(
        "E18",
        "Bilge system put into manual operation",
        "18",
        fields={"time": time("Time put into manual operation", "18")},
    ),
    _p1(
        "F19",
        "Oil filtering equipment failure",
        "19",
        fields={
            "failure_time": time("Time of system failure", "19"),
            "reason": text("Reasons for failure", "21", required=False),
        },
    ),
    _p1(
        "F20",
        "Oil filtering equipment made operational",
        "20",
        fields={
            "restored_time": time("Time system made operational", "20"),
            "reason": text("Reasons for failure", "21", required=False),
        },
    ),
    _p1(
        "G",
        "Accidental or other exceptional discharge of oil",
        None,
        fields={
            "time": time("Time of occurrence", "22"),
            "position": loc("Place or position of ship at time of occurrence", "23"),
            "quantity_m3": qty("Approximate quantity", "24"),
            "oil_type": text("Type of oil", "24"),
            "circumstances": text("Circumstances of discharge or escape, the reasons and general remarks", "25"),
        },
    ),
    _p1(
        "H26",
        "Bunkering of fuel or bulk lubricating oil",
        "26",
        fields={
            "place": loc("Place of bunkering", "26.1"),
            "start_time": time("Bunkering started", "26.2"),
            "stop_time": time("Bunkering completed", "26.2"),
            "fuel_grade": text("Type of fuel oil", "26.3", required=False),
            "fuel_t": qty("Fuel oil added", "26.3", unit="t", required=False),
            "fuel_tanks": text("Fuel oil tank(s)", "26.3", required=False),
            "fuel_tanks_total_t": qty("Total content of fuel oil tank(s)", "26.3", unit="t", required=False),
            "lube_grade": text("Type of lubricating oil", "26.4", required=False),
            "lube_t": qty("Lubricating oil added", "26.4", unit="t", required=False),
            "lube_tanks": text("Lubricating oil tank(s)", "26.4", required=False),
            "lube_tanks_total_t": qty("Total content of lubricating oil tank(s)", "26.4", unit="t", required=False),
        },
        all_or_none=(
            ("fuel_grade", "fuel_t", "fuel_tanks", "fuel_tanks_total_t"),
            ("lube_grade", "lube_t", "lube_tanks", "lube_tanks_total_t"),
        ),
        any_of=(("fuel_t", "lube_t"),),
    ),
    _p1("I", "Additional operational procedures and general remarks", None, remarks_required=True),
)

__all__ = ["ORB_PART_I", "OrbPartICode"]
