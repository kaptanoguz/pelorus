"""Cargo Record Book code table: noxious liquid substances in bulk.

MARPOL Annex II, Appendix II, as revised by resolution MEPC.118(52): codes
A to K with items 1 to 37. One entry per code, each item a field that prints
under its number.

Operation rules, checked before approval: a discharge of tank washings or
ballast into the sea (codes F and H) meets Annex II regulation 13.2.2: en
route at not less than 7 knots (4 knots if not self-propelled), below the
waterline through the underwater discharge outlet, at least 12 nm from the
nearest land in water at least 25 m deep, and never in the Antarctic area
(regulation 13.8). A discharge that did not is booked under I with the
circumstances.

Codes A to K, items 1 to 37 and their labels were checked on 2026-10-07
against the "List of items to be recorded" of a printed Cargo Record Book.
That book's item 12 also reads "Place of loading"; MEPC.118(52) does not have
it there, so it is not a field.

Not modelled: the persistent floating products prewash areas added by
MEPC.315(74) (regulation 13.7.1.1, in force 1 January 2021).
"""

from __future__ import annotations

from enum import StrEnum

from ..models import Book, LogEntry
from ._build import choice, flag, loc, qty, text, time
from .template import EntryTemplate, Rule, required_if, value

SOURCE = "MARPOL Annex II App. II, Cargo Record Book (MEPC.118(52))"


class CargoRecordCode(StrEnum):
    A = "Loading of cargo"
    B = "Internal transfer of cargo"
    C = "Unloading of cargo"
    D = "Mandatory prewash in accordance with the ship's Procedures and Arrangements Manual"
    E = "Cleaning of cargo tanks except mandatory prewash"
    F = "Discharge into the sea of tank washings"
    G = "Ballasting of cargo tanks"
    H = "Discharge of ballast water from cargo tanks"
    I = "Accidental or other exceptional discharge"  # noqa: E741
    J = "Control by authorized surveyors"
    K = "Additional operational procedures and remarks"


class NlsCategory(StrEnum):
    """Annex II regulation 6 categories; OS = other substances."""

    X = "X"
    Y = "Y"
    Z = "Z"
    OS = "OS"


MIN_SPEED_KN = 7
MIN_SPEED_NOT_SELF_PROPELLED_KN = 4
MIN_DISTANCE_NM = 12
MIN_DEPTH_M = 25
_RECORD_AS_I = "; if it happened, record it under code I with the circumstances"

_CATEGORY = choice("Pollution category", tuple(c.value for c in NlsCategory))


def _t(code: CargoRecordCode, **kw) -> EntryTemplate:
    return EntryTemplate(
        book=Book.CARGO_RECORD, entry_code=code.name, title=code.value, code=code.name, source=SOURCE, **kw
    )


def _cargo(item: str) -> dict:
    return {"substance": text("Name of substance(s)", item), "category": _CATEGORY.model_copy(update={"item": item})}


def _sea_discharge(entry: LogEntry) -> list[str]:
    needed = ("speed_kn", "self_propelled", "below_waterline", "distance_land_nm", "depth_m", "antarctic")
    missing = [f"{n}: required for a discharge into the sea" for n in needed if value(entry, n) is None]
    if missing:
        return missing
    out = []
    if value(entry, "antarctic"):
        out.append(f"no discharge of noxious liquid substances in the Antarctic area (reg. 13.8){_RECORD_AS_I}")
    min_kn = MIN_SPEED_KN if value(entry, "self_propelled") else MIN_SPEED_NOT_SELF_PROPELLED_KN
    speed, nm, depth = value(entry, "speed_kn"), value(entry, "distance_land_nm"), value(entry, "depth_m")
    if speed < min_kn:  # type: ignore[operator]
        out.append(f"speed must be at least {min_kn} kn, got {speed:g} (reg. 13.2.2.1){_RECORD_AS_I}")
    if value(entry, "below_waterline") is not True:
        out.append(f"discharge must be below the waterline through the underwater outlet (reg. 13.2.2.2){_RECORD_AS_I}")
    if nm < MIN_DISTANCE_NM or depth < MIN_DEPTH_M:  # type: ignore[operator]
        out.append(
            f"must be at least {MIN_DISTANCE_NM} nm from land in at least {MIN_DEPTH_M} m of water, "
            f"got {nm:g} nm, {depth:g} m (reg. 13.2.2.3){_RECORD_AS_I}"
        )
    return out


def _ballast_rules(entry: LogEntry) -> list[str]:
    if value(entry, "destination") != "sea":
        return required_if("destination", "reception facility", "port")(entry)
    return _sea_discharge(entry)


def _sea(required: bool, speed_item: str) -> dict:
    return {
        "speed_kn": qty("Ship's speed during discharge", speed_item, unit="kn", required=required),
        "self_propelled": flag("Ship is self-propelled", required=required),
        "below_waterline": flag("Discharged below the waterline through the underwater outlet", required=required),
        "distance_land_nm": qty("Distance from nearest land", unit="nm", required=required),
        "depth_m": qty("Depth of water", unit="m", required=required),
        "antarctic": flag("In the Antarctic area", required=required),
    }


CARGO_RECORD = (
    _t(
        CargoRecordCode.A,
        fields={"place": loc("Place of loading", "1"), "tanks": text("Identity of tank(s)", "2"), **_cargo("2")},
    ),
    _t(
        CargoRecordCode.B,
        fields={
            **_cargo("3"),
            "from_tanks": text("Transferred from tank(s)", "4.1"),
            "to_tanks": text("Transferred to tank(s)", "4.2"),
            "emptied": flag("Tank(s) in 4.1 emptied", "5"),
            "retained_m3": qty("Quantity remaining in tank(s), if not emptied", "6", required=False),
        },
    ),
    _t(
        CargoRecordCode.C,
        fields={
            "place": loc("Place of unloading", "7"),
            "tanks": text("Identity of tank(s) unloaded", "8"),
            "emptied": flag("Tank(s) emptied", "9"),
            "stripping_per_pa_manual": flag(
                "Emptying and stripping performed per the P&A Manual (list, trim, stripping temperature)",
                "9.1",
                required=False,
            ),
            "retained_m3": qty("Quantity remaining in tank(s), if not emptied", "9.2", required=False),
            "prewash_required": flag("P&A Manual requires a prewash with disposal to a reception facility", "10"),
            "failure_time": time("Pumping/stripping system failure: time", "11.1", required=False),
            "failure_nature": text("Nature of the failure", "11.1", required=False),
            "failure_reason": text("Reasons for the failure", "11.2", required=False),
            "restored_time": time("Time system made operational", "11.3", required=False),
        },
        all_or_none=(("failure_time", "failure_nature", "failure_reason"),),
    ),
    _t(
        CargoRecordCode.D,
        fields={
            "place_of_loading": text("Place of loading", "12", required=False),
            "tanks": text("Identity of tank(s)", "12"),
            **_cargo("12"),
            "machines_per_tank": qty("Number of washing machines per tank", "13.1", unit="count"),
            "duration_h": qty("Duration of wash / washing cycles", "13.2", unit="h"),
            "temperature": choice("Hot or cold wash", ("hot", "cold"), "13.3"),
            "slops_to": choice(
                "Prewash slops transferred to",
                ("reception facility in unloading port", "reception facility elsewhere"),
                "14",
            ),
            "facility": loc("Port / reception facility", "14"),
        },
    ),
    _t(
        CargoRecordCode.E,
        fields={
            "time": time("Time of cleaning", "15"),
            "tanks": text("Identity of tank(s)", "15"),
            **_cargo("15"),
            "procedure": text("Washing procedure used", "15.1"),
            "cleaning_agents": text("Cleaning agent(s) and quantities", "15.2", required=False),
            "ventilation": text("Ventilation procedure: fans used and duration", "15.3", required=False),
            "washings_to": choice("Tank washings transferred", ("sea", "reception facility", "slops tank"), "16"),
            "washings_destination": text("Port or slops tank", "16", required=False),
        },
    ),
    _t(
        CargoRecordCode.F,
        fields={
            "tanks": text("Identity of tank(s)", "17"),
            "source": choice("Washings from", ("tank cleaning", "slops tank"), "17"),
            "quantity_m3": qty("Quantity discharged", "17"),
            "rate_m3_h": qty("Rate of discharge", "17", unit="m3/h"),
            "start_time": time("Pumping started", "18"),
            "stop_time": time("Pumping stopped", "18"),
            **_sea(required=True, speed_item="19"),
        },
    ),
    _t(
        CargoRecordCode.G,
        fields={"tanks": text("Identity of tank(s) ballasted", "20"), "start_time": time("Ballasting started", "21")},
    ),
    _t(
        CargoRecordCode.H,
        fields={
            "tanks": text("Identity of tank(s)", "22"),
            "destination": choice("Discharged", ("sea", "reception facility"), "23"),
            "port": loc("Port / reception facility", "23.2", required=False),
            "start_time": time("Discharge started", "24"),
            "stop_time": time("Discharge stopped", "24"),
            **_sea(required=False, speed_item="25"),
        },
    ),
    _t(
        CargoRecordCode.I,
        fields={
            "time": time("Time of occurrence", "26"),
            "quantity_m3": qty("Approximate quantity", "27"),
            **_cargo("27"),
            "circumstances": text("Circumstances of discharge or escape and general remarks", "28"),
        },
    ),
    _t(
        CargoRecordCode.J,
        fields={
            "port": loc("Port", "29"),
            "tanks": text("Identity of tank(s) discharged ashore", "30"),
            **_cargo("30"),
            "emptied": flag("Tank(s), pump(s) and piping system(s) emptied", "31"),
            "prewash_done": flag("Prewash carried out per the P&A Manual", "32"),
            "prewash_washings_ashore": flag("Prewash tank washings discharged ashore and tank emptied", "33"),
            "exemption_granted": flag("Exemption granted from mandatory prewash", "34"),
            "exemption_reasons": text("Reasons for exemption", "35", required=False),
            "surveyor": text("Name of authorized surveyor (signs the book)", "36"),
            "surveyor_organization": text("Organization, company or government agency", "37"),
        },
    ),
    _t(CargoRecordCode.K, remarks_required=True),
)

CARGO_RECORD_RULES: dict[tuple[Book, str], tuple[Rule, ...]] = {
    (Book.CARGO_RECORD, "B"): (required_if("emptied", False, "retained_m3"),),
    (Book.CARGO_RECORD, "C"): (
        required_if("emptied", False, "retained_m3"),
        required_if("emptied", True, "stripping_per_pa_manual"),
    ),
    (Book.CARGO_RECORD, "F"): (_sea_discharge,),
    (Book.CARGO_RECORD, "H"): (_ballast_rules,),
    (Book.CARGO_RECORD, "J"): (required_if("exemption_granted", True, "exemption_reasons"),),
}
