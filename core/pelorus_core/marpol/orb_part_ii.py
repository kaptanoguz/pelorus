"""Oil Record Book Part II code table: cargo and ballast operations, oil tankers.

MARPOL Annex I, Appendix III, Part II: codes A to R with items 1 to 85. Code J
(items 55-57) as re-worded by resolution MEPC.187(59). One entry per code,
each item a field that prints under its number.

Item numbers and labels are taken from a published copy of the form and
checked against MEPC.187(59) for code J only; check the rest against the
ship's own book.

Operation rules, checked before approval: a discharge of oily mixture from
the cargo area into the sea (H dirty ballast, I slop tank water) meets
Annex I regulation 34.1: outside special areas, more than 50 nm from the
nearest land, en route, instantaneous rate at most 30 litres per nautical
mile of oil content (as the ODMCS records it), oil discharge monitoring and control system operating. A discharge
that did not is booked under N with the circumstances.
"""

from __future__ import annotations

from enum import StrEnum

from ..models import Book, LogEntry
from ._build import choice, flag, loc, pos, qty, text, time
from .template import EntryTemplate, Rule, required_if, value

SOURCE = "MARPOL Annex I App. III, ORB Part II (MEPC.187(59) for code J)"


class OrbPartIICode(StrEnum):
    """ORB Part II code letters and their headings."""

    A = "Loading of oil cargo"
    B = "Internal transfer of oil cargo during voyage"
    C = "Unloading of oil cargo"
    D = "Crude oil washing (COW tankers only)"
    E = "Ballasting of cargo tanks"
    F = "Ballasting of dedicated clean ballast tanks (CBT tankers only)"
    G = "Cleaning of cargo tanks"
    H = "Discharge of dirty ballast"
    I = "Discharge of water from slop tanks into the sea"  # noqa: E741
    J = "Collection, transfer and disposal of residues and oily mixtures not otherwise dealt with"
    K = "Discharge of clean ballast contained in cargo tanks"
    L = "Discharge of ballast from dedicated clean ballast tanks (CBT tankers only)"
    M = "Condition of oil discharge monitoring and control system"
    N = "Accidental or other exceptional discharges of oil"
    O = "Additional operational procedures and general remarks"  # noqa: E741
    P = "Loading of ballast water"
    Q = "Re-allocation of ballast water within the ship"
    R = "Ballast water discharge to reception facility"


# Annex I regulation 1.11.
SPECIAL_AREAS = (
    "Mediterranean Sea",
    "Baltic Sea",
    "Black Sea",
    "Red Sea",
    "Gulfs area",
    "Gulf of Aden area",
    "Antarctic area",
    "North West European waters",
    "Oman area of the Arabian Sea",
    "Southern South African waters",
)
NOT_IN_SPECIAL_AREA = "none"
MAX_LITRES_PER_NM = 30
MIN_DISTANCE_NM = 50
_RECORD_AS_N = "; if it happened, record it under code N with the circumstances"


def _t(code: OrbPartIICode, **kw) -> EntryTemplate:
    return EntryTemplate(
        book=Book.ORB_PART_II, entry_code=code.name, title=code.value, code=code.name, source=SOURCE, **kw
    )


def _sea_discharge(entry: LogEntry) -> list[str]:
    needed = ("special_area", "distance_land_nm", "speed_kn", "odmcs_operated", "oil_rate_l_nm")
    missing = [f"{n}: required for a discharge into the sea" for n in needed if value(entry, n) is None]
    if missing:
        return missing
    out = []
    area = value(entry, "special_area")
    if area != NOT_IN_SPECIAL_AREA:
        out.append(f"no discharge of oily mixture from the cargo area in the {area} (reg. 34.2){_RECORD_AS_N}")
    nm = value(entry, "distance_land_nm")
    if nm <= MIN_DISTANCE_NM:  # type: ignore[operator]
        out.append(f"must be more than {MIN_DISTANCE_NM} nm from nearest land, got {nm:g} (reg. 34.1.3){_RECORD_AS_N}")
    if value(entry, "odmcs_operated") is not True:
        out.append(f"oil discharge monitoring and control system must be operating (reg. 34.1.6){_RECORD_AS_N}")
    if value(entry, "speed_kn") <= 0:  # type: ignore[operator]
        out.append(f"ship must be en route (reg. 34.1.2){_RECORD_AS_N}")
    rate = value(entry, "oil_rate_l_nm")
    if rate > MAX_LITRES_PER_NM:  # type: ignore[operator]
        out.append(
            f"instantaneous rate of discharge of oil content {rate:g} l/nm exceeds {MAX_LITRES_PER_NM} l/nm "
            f"(reg. 34.1.4){_RECORD_AS_N}"
        )
    return out


_H_SEA_LINE = ("start_time", "start_position", "end_time", "end_position", "effluent_checked")


def _dirty_ballast_rules(entry: LogEntry) -> list[str]:
    if not value(entry, "quantity_sea_m3"):
        return []  # all to slop tank or shore: no discharge into the sea
    missing = [f"{n}: required for a discharge into the sea" for n in _H_SEA_LINE if value(entry, n) is None]
    return missing + _sea_discharge(entry)


def _slop_rules(entry: LogEntry) -> list[str]:
    out = _sea_discharge(entry)
    if value(entry, "valves_closed") is not True:
        out.append("valves_closed: confirm all applicable valves closed and sea discharge valve secured (item 54)")
    return out


def _oil_rate(required: bool):
    return qty("Maximum instantaneous rate of discharge of oil content (ODMCS)", unit="l/nm", required=required)


def _sea(required: bool) -> dict:
    return {
        "distance_land_nm": qty("Distance from nearest land", unit="nm", required=required),
        "special_area": choice("Special area", (NOT_IN_SPECIAL_AREA, *SPECIAL_AREAS), required=required),
    }


ORB_PART_II = (
    _t(
        OrbPartIICode.A,
        fields={
            "place": loc("Place of loading", "1"),
            "oil_type": text("Type of oil loaded", "2"),
            "tanks": text("Identity of tank(s)", "2"),
            "quantity_m3": qty("Total quantity of oil loaded (m3 at 15 °C)", "3"),
            "total_on_board_m3": qty("Total content of all tanks (m3 at 15 °C)", "3", required=False),
        },
    ),
    _t(
        OrbPartIICode.B,
        fields={
            "from_tanks": text("Transferred from tank(s)", "4.1"),
            "to_tanks": text("Transferred to tank(s)", "4.2"),
            "quantity_m3": qty("Quantity transferred", "4.2", required=False),
            "total_m3": qty("Total quantity of tank(s)", "4.2", required=False),
            "emptied": flag("Tank(s) in 4 emptied", "5"),
            "retained_m3": qty("Quantity retained, if not emptied", "5", required=False),
        },
    ),
    _t(
        OrbPartIICode.C,
        fields={
            "place": loc("Place of unloading", "6"),
            "tanks": text("Identity of tank(s) unloaded", "7"),
            "emptied": flag("Tank(s) emptied", "8"),
            "retained_m3": qty("Quantity retained, if not emptied", "8", required=False),
        },
    ),
    _t(
        OrbPartIICode.D,
        fields={
            "location": loc("Port or ship's position", "9"),
            "tanks": text("Identity of tank(s) washed", "10"),
            "machines": qty("Number of machines in use", "11", unit="count"),
            "start_time": time("Washing started", "12"),
            "pattern": text("Washing pattern employed", "13"),
            "line_pressure_bar": qty("Washing line pressure", "14", unit="bar"),
            "end_time": time("Washing completed or stopped", "15"),
            "dryness_method": text("Method of establishing that tank(s) were dry", "16"),
        },
    ),
    _t(
        OrbPartIICode.E,
        fields={
            "start_position": loc("Position of ship at start of ballasting", "18"),
            "end_position": loc("Position of ship at end of ballasting", "18"),
            "tanks": text("Identity of tank(s) ballasted", "19"),
            "start_time": time("Ballasting started", "19"),
            "end_time": time("Ballasting completed", "19"),
            "quantity_m3": qty("Quantity of ballast received", "19"),
        },
    ),
    _t(
        OrbPartIICode.F,
        fields={
            "tanks": text("Identity of tank(s) ballasted", "20"),
            "flush_water_position": loc("Position when water for flushing was taken", "21"),
            "flush_position": loc("Position when pump(s) and lines were flushed to slop tank", "22"),
            "oily_water_to_slop_m3": qty("Quantity of oily water transferred to slop tank", "23"),
            "slop_tank": text("Slop tank", "23"),
            "additional_ballast_position": loc("Position when additional ballast taken", "24", required=False),
            "valves_closed_time": time("Time valves separating CBT from cargo lines closed", "25"),
            "valves_closed_position": loc("Position when valves closed", "25"),
            "clean_ballast_m3": qty("Quantity of clean ballast taken on board", "26"),
        },
    ),
    _t(
        OrbPartIICode.G,
        fields={
            "tanks": text("Identity of tank(s) cleaned", "27"),
            "location": loc("Port or ship's position", "28"),
            "duration_h": qty("Duration of cleaning", "29", unit="h"),
            "method": text("Method of cleaning (e.g. hot water, cold water, chemicals)", "30"),
            "washings_to": choice("Tank washings transferred to", ("reception facility", "slop tank"), "31"),
            "washings_destination": text("Port and facility, or slop tank(s)", "31"),
            "washings_m3": qty("Quantity transferred", "31"),
        },
    ),
    _t(
        OrbPartIICode.H,
        fields={
            "tanks": text("Identity of tank(s)", "32"),
            "start_time": time("Start of discharge into the sea", "33", required=False),
            "start_position": pos("Position at start of discharge", "33", required=False),
            "end_time": time("Completion of discharge", "34", required=False),
            "end_position": pos("Position on completion of discharge", "34", required=False),
            "quantity_sea_m3": qty("Quantity discharged into the sea", "35"),
            "speed_kn": qty("Ship's speed during discharge", "36", unit="kn", required=False),
            "odmcs_operated": flag("Oil discharge monitoring and control system in operation", "37", required=False),
            "effluent_checked": flag("Regular check kept on effluent and surface of water", "38", required=False),
            "to_slop_m3": qty("Oily water transferred to slop tank(s)", "39", required=False),
            "to_reception_m3": qty("Discharged to shore reception facilities", "40", required=False),
            "oil_rate_l_nm": _oil_rate(required=False),
            **_sea(required=False),
        },
    ),
    _t(
        OrbPartIICode.I,
        fields={
            "slop_tanks": text("Slop tank(s)", "41"),
            "settling_since_residues_h": qty("Settling time since last entry of residues", "42", unit="h"),
            "settling_since_discharge_h": qty("Settling time since last discharge", "43", unit="h", required=False),
            "start_time": time("Start of discharge", "44"),
            "start_position": pos("Position at start of discharge", "44"),
            "ullage_total_start_m": qty("Ullage of total contents at start", "45", unit="m"),
            "ullage_interface_start_m": qty("Ullage of oil/water interface at start", "46", unit="m"),
            "bulk_m3": qty("Bulk quantity discharged", "47"),
            "bulk_rate_m3_h": qty("Rate of discharge (bulk)", "47", unit="m3/h"),
            "final_m3": qty("Final quantity discharged", "48"),
            "final_rate_m3_h": qty("Rate of discharge (final)", "48", unit="m3/h"),
            "end_time": time("Completion of discharge", "49"),
            "end_position": pos("Position on completion of discharge", "49"),
            "odmcs_operated": flag("Oil discharge monitoring and control system in operation", "50"),
            "ullage_interface_end_m": qty("Ullage of oil/water interface on completion", "51", unit="m"),
            "speed_kn": qty("Ship's speed during discharge", "52", unit="kn"),
            "effluent_checked": flag("Regular check kept on effluent and surface of water", "53"),
            "valves_closed": flag("All applicable valves closed and sea discharge valve secured", "54"),
            "oil_rate_l_nm": _oil_rate(required=True),
            **_sea(required=True),
        },
    ),
    _t(
        OrbPartIICode.J,
        fields={
            "tanks": text("Identity of tank(s)", "55"),
            "quantity_m3": qty("Quantity disposed of from each tank", "56"),
            "method": choice(
                "Method of disposal",
                ("reception facility", "mixed with cargo", "transferred to another tank", "other"),
                "57",
            ),
            "method_detail": text("Port, tank or method", "57"),
        },
    ),
    _t(
        OrbPartIICode.K,
        fields={
            "start_position": pos("Position at start of discharge of clean ballast", "58"),
            "tanks": text("Identity of tank(s) discharged", "59"),
            "emptied": flag("Tank(s) empty on completion", "60"),
            "end_position": pos("Position on completion, if different", "61", required=False),
            "effluent_checked": flag("Regular check kept on effluent and surface of water", "62"),
        },
    ),
    _t(
        OrbPartIICode.L,
        fields={
            "tanks": text("Identity of tank(s) discharged", "63"),
            "start_time": time("Start of discharge", "64"),
            "start_position": loc("Position at start of discharge", "64"),
            "end_time": time("Completion of discharge", "65"),
            "end_position": loc("Position on completion of discharge", "65"),
            "quantity_m3": qty("Quantity discharged", "66"),
            "oil_contamination": flag("Any indication of oil contamination of the water", "67"),
            "oil_content_meter": flag("Discharge monitored by an oil content meter", "68"),
            "valves_closed_time": time("Time valves separating CBT from cargo lines closed", "69"),
            "valves_closed_position": loc("Position when valves closed", "69"),
        },
    ),
    _t(
        OrbPartIICode.M,
        fields={
            "failure_time": time("Time of system failure", "70"),
            "restored_time": time("Time system made operational", "71", required=False),
            "reason": text("Reasons for failure", "72"),
        },
    ),
    _t(
        OrbPartIICode.N,
        fields={
            "time": time("Time of occurrence", "73"),
            "location": loc("Port or ship's position at time of occurrence", "74"),
            "quantity_m3": qty("Approximate quantity", "75"),
            "oil_type": text("Type of oil", "75"),
            "circumstances": text("Circumstances of discharge or escape, the reasons and general remarks", "76"),
        },
    ),
    _t(OrbPartIICode.O, remarks_required=True),
    _t(
        OrbPartIICode.P,
        fields={
            "tanks": text("Identity of tank(s) ballasted", "77"),
            "location": loc("Position of ship when ballasted", "78"),
            "quantity_m3": qty("Total quantity of ballast loaded", "79"),
        },
    ),
    _t(OrbPartIICode.Q, fields={"reasons": text("Reasons for re-allocation", "81")}),
    _t(
        OrbPartIICode.R,
        fields={
            "port": loc("Port(s) where ballast water was discharged", "82"),
            "facility": text("Name or designation of reception facility", "83"),
            "quantity_m3": qty("Total quantity of ballast water discharged", "84"),
            "port_official": text("Port authority official (name; signature and stamp on the receipt)", "85"),
        },
    ),
)

ORB_PART_II_RULES: dict[tuple[Book, str], tuple[Rule, ...]] = {
    (Book.ORB_PART_II, "B"): (required_if("emptied", False, "retained_m3"),),
    (Book.ORB_PART_II, "C"): (required_if("emptied", False, "retained_m3"),),
    (Book.ORB_PART_II, "H"): (_dirty_ballast_rules,),
    (Book.ORB_PART_II, "I"): (_slop_rules,),
}
