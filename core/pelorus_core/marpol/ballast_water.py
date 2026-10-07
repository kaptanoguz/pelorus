"""Ballast Water Record Book code table (BWM Convention, Appendix II).

Codes A to H of the coded form adopted by resolution MEPC.369(80) (in force
1 February 2025). Each line of the book is Date | Code (letter) | Item
(number) | Record of operations / signature of officer in charge; here one
entry per code, with each item as a field that prints under its number.
Code C has two forms (C.1 exchange, C.2 internal circulation / in-tank
treatment), so those are two entry codes.

Exchange (C1) is checked against regulation B-4.1: at least 200 nm from the
nearest land in water at least 200 m deep; where that is not possible, at
least 50 nm and 200 m with the reason in the remarks; or a designated
exchange area.

Code titles follow a printed book ("Ballast Water Management Convention,
Appendix II (as per BWM.2/Circ.80)"); item labels are short forms of its
item text.
"""

from __future__ import annotations

from enum import StrEnum

from ..models import Book, LogEntry
from ._build import choice, flag, loc, pos, qty, text, time
from .template import EntryTemplate, Rule, value

SOURCE = "BWM Convention App. II, Ballast Water Record Book (MEPC.369(80))"


class BallastWaterCode(StrEnum):
    A = "When ballast water is taken on board (ballasting operation)"
    B = "When ballast water is discharged into the aquatic environment (deballasting operation)"
    C = "Ballast water exchange, internal circulation or in-tank treatment"
    D = "Uptake or discharge of ballast water from/to a port-based or reception facility"
    E = "Accidental discharge/ingress or other exceptional uptake or discharge of ballast water"
    F = "Failures and inoperabilities of the ballast water management system"
    G = "Ballast tank cleaning/flushing, removal and disposal of sediments"
    H = "Additional operational procedures and general remarks"


def _t(entry_code: str, title: str, **kw) -> EntryTemplate:
    return EntryTemplate(
        book=Book.BALLAST_WATER, entry_code=entry_code, title=title, code=entry_code[0], source=SOURCE, **kw
    )


def _uptake_or_discharge(letter: str, verb: str) -> dict:
    return {
        "start_time": time("Start", f"{letter}.1"),
        "start_location": loc(f"Port of {verb} or latitude/longitude at start", f"{letter}.1"),
        "end_time": time("Completion", f"{letter}.2"),
        "end_location": loc(f"Port of {verb} or latitude/longitude at completion", f"{letter}.2"),
        "min_depth_m": qty(
            f"Minimum depth of water during {verb} (when at sea)", f"{letter}.2", unit="m", required=False
        ),
        "tanks": text("Identity of tank(s)", f"{letter}.3"),
        "volume_m3": qty(f"Estimated volume of {verb}", f"{letter}.4"),
        "retained_m3": qty("Final total quantity retained", f"{letter}.4"),
        "per_bwmp": flag("In accordance with the approved BWM Plan", f"{letter}.5"),
        "treatment_method": text("Ballast water treatment method", f"{letter}.6"),
    }


BALLAST_WATER = (
    _t("A", BallastWaterCode.A.value, fields=_uptake_or_discharge("A", "uptake")),
    _t("B", BallastWaterCode.B.value, fields=_uptake_or_discharge("B", "discharge")),
    _t(
        "C1",
        "Ballast water exchange",
        fields={
            "start_time": time("Start", "C.1.1"),
            "start_position": pos("Latitude/longitude at start", "C.1.1"),
            "end_time": time("Completion", "C.1.2"),
            "end_position": pos("Latitude/longitude at completion", "C.1.2"),
            "min_distance_land_nm": qty("Minimum distance from nearest land", "C.1.3", unit="nm", required=False),
            "min_depth_m": qty("Minimum depth of water", "C.1.3", unit="m", required=False),
            "exchange_area": text("Designated exchange area", "C.1.3", required=False),
            "per_bwmp": flag("In accordance with the approved BWM Plan", "C.1.4"),
            "exchange_method": choice("Exchange method", ("sequential", "flow-through", "dilution"), "C.1.4"),
            "tanks": text("Identity of tank(s)", "C.1.5"),
            "volume_m3": qty("Total quantity exchanged", "C.1.6"),
            "retained_m3": qty("Final quantity on board", "C.1.6"),
            "treatment_method": text("Treatment method for the water taken in", "C.1.7", required=False),
        },
        all_or_none=(("min_distance_land_nm", "min_depth_m"),),
        any_of=(("min_distance_land_nm", "exchange_area"),),
    ),
    _t(
        "C2",
        "Ballast water internal circulation for treatment or in-tank treatment",
        fields={
            "start_time": time("Start", "C.2.1"),
            "end_time": time("Completion", "C.2.2"),
            "tanks": text("Identity of tank(s), from and to", "C.2.3"),
            "volume_m3": qty("Total quantity treated", "C.2.4"),
            "treatment_method": text("Treatment method", "C.2.5"),
        },
    ),
    _t(
        "D",
        BallastWaterCode.D.value,
        fields={
            "start_time": time("Start", "D.1"),
            "facility": loc("Port-based or reception facility", "D.1"),
            "end_time": time("Completion", "D.2"),
            "operation": choice("Operation", ("uptake", "discharge"), "D.3"),
            "tanks": text("Identity of tank(s)", "D.4"),
            "volume_m3": qty("Total quantity", "D.5"),
            "retained_m3": qty("Final quantity retained", "D.5"),
            "per_bwmp": flag("In accordance with the approved BWM Plan", "D.6"),
            "treatment_method": text("Treatment method on board", "D.7", required=False),
        },
    ),
    _t(
        "E",
        BallastWaterCode.E.value,
        fields={
            "start_time": time("Start", "E.1"),
            "start_location": loc("Port or latitude/longitude", "E.1"),
            "end_time": time("Completion", "E.2", required=False),
            "operation": choice("Operation", ("ingress", "uptake", "discharge"), "E.3"),
            "tanks": text("Identity of tank(s)", "E.4"),
            "volume_m3": qty("Total quantity", "E.5"),
            "circumstances": text("Circumstances, reasons, treatment method and general remarks", "E.6"),
        },
    ),
    _t(
        "F",
        BallastWaterCode.F.value,
        fields={
            "failure_time": time("Time of failure or inoperability", "F.1"),
            "failure_location": loc("Port or latitude/longitude", "F.1"),
            "operation": choice("Operation affected", ("uptake", "discharge"), "F.2"),
            "description": text("Description of the failure (alarm, circumstances)", "F.3"),
            "restored_time": time("Time system restored", "F.4", required=False),
            "restored_location": loc("Port or latitude/longitude when restored", "F.4", required=False),
        },
        all_or_none=(("restored_time", "restored_location"),),
    ),
    _t(
        "G",
        BallastWaterCode.G.value,
        fields={
            "start_time": time("Start", "G.1"),
            "start_location": loc("Port or latitude/longitude at start", "G.1"),
            "end_time": time("Completion", "G.2"),
            "end_location": loc("Port or latitude/longitude at completion", "G.2"),
            "tanks": text("Identity of tank(s)", "G.3"),
            "sediment_to_facility_m3": qty("Sediment discharged to reception facility", "G.4", required=False),
            "facility": loc("Reception facility", "G.4", required=False),
            "sediment_to_sea_m3": qty("Sediment discharged to sea per BWM Plan", "G.5", required=False),
            "sea_distance_land_nm": qty("Distance from nearest land", "G.5", unit="nm", required=False),
            "sea_depth_m": qty("Depth of water", "G.5", unit="m", required=False),
        },
        all_or_none=(
            ("sediment_to_facility_m3", "facility"),
            ("sediment_to_sea_m3", "sea_distance_land_nm", "sea_depth_m"),
        ),
    ),
    _t("H", BallastWaterCode.H.value, remarks_required=True),
)


def _exchange_rules(entry: LogEntry) -> list[str]:
    if value(entry, "exchange_area"):
        return []
    nm, depth = value(entry, "min_distance_land_nm"), value(entry, "min_depth_m")
    if not isinstance(nm, int | float) or not isinstance(depth, int | float):
        return ["min_distance_land_nm and min_depth_m: required unless in a designated exchange area"]
    if nm < 50 or depth < 200:
        return [
            f"exchange needs at least 50 nm from land and 200 m depth (reg. B-4.1.2), got {nm:g} nm, {depth:g} m; "
            "if it happened, record it under code E with the circumstances"
        ]
    if nm < 200 and not entry.remarks.strip():
        return ["remarks: give the reason the exchange was not done 200 nm from land (reg. B-4.1.2)"]
    return []


BALLAST_WATER_RULES: dict[tuple[Book, str], tuple[Rule, ...]] = {(Book.BALLAST_WATER, "C1"): (_exchange_rules,)}
