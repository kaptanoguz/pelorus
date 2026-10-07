from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from pelorus_core.logbook import Logbook
from pelorus_core.marpol import (
    MARPOL_CODES,
    BallastWaterCode,
    CargoRecordCode,
    FieldKind,
    GarbageCategory,
    OrbPartICode,
    OrbPartIICode,
    TemplateViolation,
    parse_position,
)
from pelorus_core.models import Book, FieldValue, SourceKind
from pelorus_core.projection import EntryStatus

from .conftest import IMO

T0 = datetime(2026, 10, 7, 4, 0, tzinfo=UTC)


def fv(value, unit=None):
    return FieldValue(value=value, unit=unit, source=SourceKind.OFFICER)


@pytest.fixture
def draft(snapshot):
    def _draft(book: Book, code: str, remarks: str = "", **fields: FieldValue):
        return MARPOL_CODES.get(book, code).draft(
            entry_id=uuid4(),
            vessel_imo=IMO,
            occurred_at=T0,
            author_id="CE-KAYA",
            nmea_snapshot=snapshot,
            fields=fields,
            remarks=remarks,
        )

    return _draft


INCINERATED = {
    "from_tanks": fv("Sludge tank"),
    "quantity_m3": fv(1.5, "m3"),
    "retained_m3": fv(0.7, "m3"),
    "operation_h": fv(4.0, "h"),
}


# --- the tables -------------------------------------------------------------------


def test_every_orb_part_i_code_letter_has_a_template():
    letters = {t.code for t in MARPOL_CODES.for_book(Book.ORB_PART_I)}
    assert letters == {c.name for c in OrbPartICode}


def test_orb_part_i_fields_carry_their_form_item():
    for t in MARPOL_CODES.for_book(Book.ORB_PART_I):
        assert all(s.item for s in t.fields.values()), t.entry_code
        assert t.entry_code.startswith(t.code)


def test_orb_part_i_items_run_1_to_26():
    items = {s.item.split(".")[0] for t in MARPOL_CODES.for_book(Book.ORB_PART_I) for s in t.fields.values()}
    assert items == {str(n) for n in range(1, 27)}


def test_orb_part_ii_has_codes_a_to_r():
    assert [t.entry_code for t in MARPOL_CODES.for_book(Book.ORB_PART_II)] == [c.name for c in OrbPartIICode]
    assert "".join(c.name for c in OrbPartIICode) == "ABCDEFGHIJKLMNOPQR"


def test_garbage_categories_a_to_k_with_parts():
    assert [(c.name, c.value, c.part) for c in GarbageCategory] == [
        ("A", "Plastics", 1),
        ("B", "Food wastes", 1),
        ("C", "Domestic wastes", 1),
        ("D", "Cooking oil", 1),
        ("E", "Incinerator ashes", 1),
        ("F", "Operational wastes", 1),
        ("G", "Animal carcass(es)", 1),
        ("H", "Fishing gear", 1),
        ("I", "E-waste", 1),
        ("J", "Cargo residues (non-HME)", 2),
        ("K", "Cargo residues (HME)", 2),
    ]
    for t in MARPOL_CODES.for_book(Book.GARBAGE):
        assert t.fields["category"].choices == tuple("ABCDEFGHIJK")


def test_ballast_water_codes_a_to_h():
    codes = {t.code for t in MARPOL_CODES.for_book(Book.BALLAST_WATER)}
    assert codes == {c.name for c in BallastWaterCode} == set("ABCDEFGH")


def test_every_template_names_its_source_and_quantities_have_units():
    assert len(MARPOL_CODES) > 40
    for t in MARPOL_CODES:
        assert t.source
        for s in t.fields.values():
            assert (s.kind is FieldKind.QUANTITY) == (s.unit is not None)


# --- checking entries ----------------------------------------------------------------


def test_unknown_code_is_refused(logbook, draft, make_entry):
    entry = make_entry(Book.ORB_PART_I)  # entry_code HOURLY_POSITION
    with pytest.raises(TemplateViolation, match="no code 'HOURLY_POSITION'"):
        logbook.create(entry, "CE-KAYA")


def test_deck_log_keeps_free_codes(logbook, make_entry):
    assert logbook.create(make_entry(Book.DECK), "2O-ALTUN").status is EntryStatus.PENDING


def test_field_outside_the_template_is_refused(logbook, draft):
    with pytest.raises(TemplateViolation, match="colour: not a field of C12.3"):
        logbook.create(draft(Book.ORB_PART_I, "C12.3", **INCINERATED, colour=fv("black")), "CE-KAYA")


def test_wrong_unit_and_type_are_refused(logbook, draft):
    bad = {**INCINERATED, "quantity_m3": fv(1.5, "t"), "operation_h": fv("four", "h")}
    with pytest.raises(TemplateViolation) as e:
        logbook.create(draft(Book.ORB_PART_I, "C12.3", **bad), "CE-KAYA")
    assert e.value.problems == ["quantity_m3: unit must be 'm3', got 't'", "operation_h: expected a number in h"]


def test_retained_cannot_exceed_tank_capacity(logbook, draft):
    with pytest.raises(TemplateViolation, match=r"retained_m3 \(12.0\) exceeds capacity_m3 \(10.0\)"):
        logbook.create(
            draft(
                Book.ORB_PART_I,
                "C11",
                tank=fv("Sludge tank 1"),
                capacity_m3=fv(10.0, "m3"),
                retained_m3=fv(12.0, "m3"),
            ),
            "CE-KAYA",
        )


def test_time_needs_an_offset(logbook, draft):
    with pytest.raises(TemplateViolation, match="time: date-time needs a UTC offset"):
        logbook.create(draft(Book.ORB_PART_I, "E18", time=fv("2026-10-07T04:00:00")), "CE-KAYA")


def test_incomplete_draft_is_kept_but_cannot_be_approved_until_filled(logbook, draft, chief_engineer):
    partial = {k: v for k, v in INCINERATED.items() if k != "operation_h"}
    entry = draft(Book.ORB_PART_I, "C12.3", **partial)
    assert logbook.create(entry, "CE-KAYA").status is EntryStatus.PENDING

    with pytest.raises(TemplateViolation, match="operation_h: required"):
        logbook.approve(entry.entry_id, chief_engineer)

    logbook.correct(entry.entry_id, "fields.operation_h", 4.0, "incinerator hour meter read", "CE-KAYA", "h")
    logbook.approve(entry.entry_id, chief_engineer)
    state = logbook.sign(entry.entry_id, chief_engineer)
    assert state.status is EntryStatus.SIGNED
    assert state.current.fields["operation_h"].value == 4.0


def test_correction_cannot_break_the_template(logbook, draft, chief_engineer):
    entry = draft(Book.ORB_PART_I, "C12.3", **INCINERATED)
    logbook.create(entry, "CE-KAYA")
    with pytest.raises(TemplateViolation, match="quantity_m3: expected a number"):
        logbook.correct(entry.entry_id, "fields.quantity_m3", "a lot", "typo", "CE-KAYA")


def test_bunkering_needs_fuel_or_lube_and_each_group_complete(logbook, draft, chief_engineer):
    base = {
        "place": fv("Algeciras"),
        "start_time": fv("2026-10-07T04:00:00+00:00"),
        "stop_time": fv("2026-10-07T09:30:00+00:00"),
    }
    entry = draft(Book.ORB_PART_I, "H26", **base, fuel_t=fv(850.0, "t"))
    logbook.create(entry, "CE-KAYA")
    with pytest.raises(TemplateViolation) as e:
        logbook.approve(entry.entry_id, chief_engineer)
    assert e.value.problems == ["fuel_grade, fuel_tanks, fuel_tanks_total_t: required with fuel_t"]

    nothing = draft(Book.ORB_PART_I, "H26", **base)
    logbook.create(nothing, "CE-KAYA")
    with pytest.raises(TemplateViolation, match="one of fuel_t, lube_t: required"):
        logbook.approve(nothing.entry_id, chief_engineer)


def test_general_remarks_code_needs_remarks(logbook, draft, chief_engineer):
    empty = draft(Book.ORB_PART_I, "I")
    logbook.create(empty, "CE-KAYA")
    with pytest.raises(TemplateViolation, match="remarks: required"):
        logbook.approve(empty.entry_id, chief_engineer)

    note = draft(Book.ORB_PART_I, "I", remarks="Weekly inventory of tanks: see C11 entries.")
    logbook.create(note, "CE-KAYA")
    assert logbook.approve(note.entry_id, chief_engineer).status is EntryStatus.APPROVED


def test_garbage_line_with_category(logbook, draft, second_officer):
    entry = draft(Book.GARBAGE, "DISCHARGE_RECEPTION", category=fv("A"), port=fv("Rotterdam"), amount_m3=fv(0.8, "m3"))
    logbook.create(entry, "2O-ALTUN")
    logbook.approve(entry.entry_id, second_officer)
    assert logbook.sign(entry.entry_id, second_officer).status is EntryStatus.SIGNED

    with pytest.raises(TemplateViolation, match="category: must be one of A, B, C"):
        logbook.create(
            draft(Book.GARBAGE, "INCINERATION", category=fv("Z"), position=fv("x"), amount_m3=fv(1, "m3")), "2O-ALTUN"
        )


def test_ballast_water_uptake_full_line(logbook, draft, second_officer):
    entry = draft(
        Book.BALLAST_WATER,
        "A",
        start_time=fv("2026-10-07T04:00:00+00:00"),
        start_location=fv("Iskenderun"),
        end_time=fv("2026-10-07T07:00:00+00:00"),
        end_location=fv("Iskenderun"),
        tanks=fv("WBT 1P/1S, 2P/2S"),
        volume_m3=fv(4200.0, "m3"),
        retained_m3=fv(6800.0, "m3"),
        per_bwmp=fv(True),
        treatment_method=fv("UV, type-approved BWMS"),
    )
    logbook.create(entry, "2O-ALTUN")
    assert logbook.approve(entry.entry_id, second_officer).status is EntryStatus.APPROVED


def test_code_table_can_be_switched_off(store, clock, make_entry):
    free = Logbook(store, IMO, device_id="bridge-pc-1", clock=clock, code_table=None)
    assert free.create(make_entry(Book.ORB_PART_I), "CE-KAYA").status is EntryStatus.PENDING


# --- operation rules --------------------------------------------------------------


def sea(draft, category, nm, special_area="none", en_route=True, **extra):
    return draft(
        Book.GARBAGE,
        "DISCHARGE_SEA",
        category=fv(category),
        position=fv("36°12.4'N 029°05.1'E"),
        amount_m3=fv(0.4, "m3"),
        distance_land_nm=fv(nm, "nm"),
        en_route=fv(en_route),
        special_area=fv(special_area),
        **extra,
    )


def approve_problems(logbook, entry, officer):
    logbook.create(entry, officer.officer_id)
    try:
        logbook.approve(entry.entry_id, officer)
    except TemplateViolation as e:
        return e.problems
    return []


@pytest.mark.parametrize("category", list("ACDEHIK"))
def test_sea_discharge_prohibited_categories(logbook, draft, second_officer, category):
    problems = approve_problems(logbook, sea(draft, category, 200), second_officer)
    assert len(problems) == 1
    assert "may not be discharged into the sea" in problems[0] and "ACCIDENTAL_LOSS" in problems[0]


@pytest.mark.parametrize(
    ("category", "nm", "area", "extra", "ok"),
    [
        ("B", 3.5, "none", {"comminuted": True}, True),
        ("B", 3.5, "none", {"comminuted": False}, False),  # uncomminuted needs 12 nm
        ("B", 12.5, "none", {"comminuted": False}, True),
        ("B", 12.5, "Mediterranean Sea", {"comminuted": True}, True),
        ("B", 10.0, "Mediterranean Sea", {"comminuted": True}, False),
        ("B", 20.0, "Baltic Sea", {"comminuted": False}, False),  # must be comminuted in a special area
        ("B", 20.0, "none", {}, False),  # comminuted not stated
        ("G", 120.0, "none", {}, True),
        ("G", 60.0, "none", {}, False),
        ("G", 150.0, "North Sea", {}, False),
        ("J", 13.0, "none", {}, True),
        ("J", 13.0, "Red Sea", {}, False),
        ("J", 13.0, "Red Sea", {"reg_6_1_2_conditions": True}, True),
        ("F", 1.0, "none", {"wash_water_additives": True}, True),
        ("F", 30.0, "none", {}, False),
    ],
)
def test_sea_discharge_matrix(logbook, draft, second_officer, category, nm, area, extra, ok):
    entry = sea(draft, category, nm, area, **{k: fv(v) for k, v in extra.items()})
    assert (approve_problems(logbook, entry, second_officer) == []) is ok


def test_sea_discharge_needs_en_route_and_coordinates(logbook, draft, second_officer):
    assert (
        "only while the ship is en route"
        in approve_problems(logbook, sea(draft, "G", 120, en_route=False), second_officer)[0]
    )
    port = sea(draft, "J", 15).model_copy(
        update={"fields": {**sea(draft, "J", 15).fields, "position": fv("Iskenderun anchorage")}}
    )
    with pytest.raises(TemplateViolation, match="position: expected a position"):
        logbook.create(port, "2O-ALTUN")


def test_prohibited_discharge_is_still_recordable_as_accidental_loss(logbook, draft, second_officer):
    entry = draft(
        Book.GARBAGE,
        "ACCIDENTAL_LOSS",
        category=fv("A"),
        position=fv("36°12.4'N 029°05.1'E"),
        amount_m3=fv(0.1, "m3"),
        circumstances=fv("Plastic sheeting blown overboard during hatch cleaning"),
    )
    assert approve_problems(logbook, entry, second_officer) == []


def incinerated(draft, category, approved, **extra):
    return draft(
        Book.GARBAGE,
        "INCINERATION",
        category=fv(category),
        position=fv("At sea"),
        amount_m3=fv(0.2, "m3"),
        incinerator_type_approved=fv(approved),
        **{k: fv(v) for k, v in extra.items()},
    )


def test_incineration_rules(logbook, draft, second_officer):
    assert approve_problems(logbook, incinerated(draft, "A", True, contains_pvc=True), second_officer) == []
    assert approve_problems(logbook, incinerated(draft, "A", False, contains_pvc=False), second_officer) == []
    assert (
        "IMO type approval certificate"
        in approve_problems(logbook, incinerated(draft, "A", False, contains_pvc=True), second_officer)[0]
    )
    assert approve_problems(logbook, incinerated(draft, "A", True), second_officer) == [
        "contains_pvc: required for plastics"
    ]
    assert "reg. 16.2.4" in approve_problems(logbook, incinerated(draft, "I", True), second_officer)[0]
    assert approve_problems(logbook, incinerated(draft, "B", False), second_officer) == []


def exchange(draft, nm, depth, remarks="", **extra):
    return draft(
        Book.BALLAST_WATER,
        "C1",
        remarks=remarks,
        start_time=fv("2026-10-07T04:00:00+00:00"),
        start_position=fv("38°10.0'N 015°20.0'W"),
        end_time=fv("2026-10-07T10:00:00+00:00"),
        end_position=fv("38°40.0'N 014°30.0'W"),
        min_distance_land_nm=fv(nm, "nm"),
        min_depth_m=fv(depth, "m"),
        per_bwmp=fv(True),
        exchange_method=fv("sequential"),
        tanks=fv("WBT 3P/3S"),
        volume_m3=fv(2400.0, "m3"),
        retained_m3=fv(2400.0, "m3"),
        **extra,
    )


def test_ballast_water_exchange_distance(logbook, draft, second_officer):
    assert approve_problems(logbook, exchange(draft, 220, 3000), second_officer) == []
    assert approve_problems(logbook, exchange(draft, 80, 1500), second_officer) == [
        "remarks: give the reason the exchange was not done 200 nm from land (reg. B-4.1.2)"
    ]
    assert approve_problems(logbook, exchange(draft, 80, 1500, "Voyage never 200 nm from land"), second_officer) == []
    assert "reg. B-4.1.2" in approve_problems(logbook, exchange(draft, 30, 1500), second_officer)[0]


def test_tank_transfer_cannot_exceed_receiving_tank(logbook, draft):
    with pytest.raises(TemplateViolation, match=r"quantity_m3 \(5.0\) exceeds retained_m3 \(3.0\)"):
        logbook.create(
            draft(
                Book.ORB_PART_I,
                "D15.3",
                quantity_m3=fv(5.0, "m3"),
                from_tank=fv("Bilge well ER aft"),
                start_time=fv("2026-10-07T04:00:00+00:00"),
                stop_time=fv("2026-10-07T04:30:00+00:00"),
                to_tank=fv("Bilge holding tank"),
                retained_m3=fv(3.0, "m3"),
            ),
            "CE-KAYA",
        )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("40°58.3'N 028°47.3'E", (40.9717, 28.7883)),
        ("33 55.0S 018 25.5E", (-33.9167, 18.425)),
        ("40.9712, 28.7891", (40.9712, 28.7891)),
        ("40°61.0'N 028°47.3'E", None),
        ("95.0, 10.0", None),
        ("Rotterdam", None),
    ],
)
def test_parse_position(text, expected):
    got = parse_position(text)
    assert got == expected if expected is None else got == pytest.approx(expected, abs=1e-4)


# --- ORB Part II and Cargo Record Book --------------------------------------------


def _items(book):
    return {s.item.split(".")[0] for t in MARPOL_CODES.for_book(book) for s in t.fields.values() if s.item}


def test_orb_part_ii_items_run_1_to_85():
    assert _items(Book.ORB_PART_II) == {str(n) for n in range(1, 86)} - {"17", "80"}  # 17 and 80 are the remarks


def test_cargo_record_book_codes_a_to_k_items_1_to_37():
    assert [t.entry_code for t in MARPOL_CODES.for_book(Book.CARGO_RECORD)] == list("ABCDEFGHIJK")
    assert [c.name for c in CargoRecordCode] == list("ABCDEFGHIJK")
    assert _items(Book.CARGO_RECORD) == {str(n) for n in range(1, 38)}


def slop_discharge(draft, speed=12.0, oil_rate=12.0, nm=80.0, area="none", **extra):
    fields = dict(
        slop_tanks=fv("Slop P"),
        settling_since_residues_h=fv(30.0, "h"),
        start_time=fv("2026-10-07T04:00:00+00:00"),
        start_position=fv("35°10.0'N 020°00.0'E"),
        ullage_total_start_m=fv(2.1, "m"),
        ullage_interface_start_m=fv(12.4, "m"),
        bulk_m3=fv(450.0, "m3"),
        bulk_rate_m3_h=fv(300.0, "m3/h"),
        final_m3=fv(60.0, "m3"),
        final_rate_m3_h=fv(100.0, "m3/h"),
        oil_rate_l_nm=fv(oil_rate, "l/nm"),
        end_time=fv("2026-10-07T06:00:00+00:00"),
        end_position=fv("35°30.0'N 019°40.0'E"),
        odmcs_operated=fv(True),
        ullage_interface_end_m=fv(14.0, "m"),
        speed_kn=fv(speed, "kn"),
        effluent_checked=fv(True),
        valves_closed=fv(True),
        distance_land_nm=fv(nm, "nm"),
        special_area=fv(area),
    )
    fields.update({k: fv(*v) if isinstance(v, tuple) else fv(v) for k, v in extra.items()})
    return draft(Book.ORB_PART_II, "I", **fields)


def test_slop_tank_discharge_within_regulation_34(logbook, draft, second_officer):
    assert approve_problems(logbook, slop_discharge(draft), second_officer) == []


@pytest.mark.parametrize(
    ("kw", "expected"),
    [
        ({"area": "Black Sea"}, "in the Black Sea (reg. 34.2)"),
        ({"nm": 40.0}, "more than 50 nm"),
        ({"oil_rate": 34.0}, "oil content 34 l/nm exceeds 30 l/nm"),
        ({"speed": 0.0}, "en route"),
        ({"odmcs_operated": False}, "oil discharge monitoring and control system"),
        ({"valves_closed": False}, "item 54"),
    ],
)
def test_slop_tank_discharge_breaking_regulation_34(logbook, draft, second_officer, kw, expected):
    problems = approve_problems(logbook, slop_discharge(draft, **kw), second_officer)
    assert any(expected in p for p in problems), problems


def test_dirty_ballast_all_to_slop_needs_no_sea_fields(logbook, draft, second_officer):
    entry = draft(
        Book.ORB_PART_II,
        "H",
        tanks=fv("2C"),
        quantity_sea_m3=fv(0.0, "m3"),
        to_slop_m3=fv(800.0, "m3"),
    )
    assert approve_problems(logbook, entry, second_officer) == []

    to_sea = draft(Book.ORB_PART_II, "H", tanks=fv("2C"), quantity_sea_m3=fv(500.0, "m3"))
    problems = approve_problems(logbook, to_sea, second_officer)
    assert "start_position: required for a discharge into the sea" in problems
    assert "oil_rate_l_nm: required for a discharge into the sea" in problems


def test_unloading_not_emptied_needs_quantity_retained(logbook, draft, second_officer):
    entry = draft(Book.ORB_PART_II, "C", place=fv("Rotterdam"), tanks=fv("1-6 C/P/S"), emptied=fv(False))
    assert approve_problems(logbook, entry, second_officer) == ["retained_m3: required when emptied is False"]


def tank_washings(draft, speed=8.0, nm=14.0, depth=60.0, **extra):
    fields = dict(
        tanks=fv("4P"),
        source=fv("tank cleaning"),
        quantity_m3=fv(35.0, "m3"),
        rate_m3_h=fv(50.0, "m3/h"),
        start_time=fv("2026-10-07T04:00:00+00:00"),
        stop_time=fv("2026-10-07T05:00:00+00:00"),
        speed_kn=fv(speed, "kn"),
        self_propelled=fv(True),
        below_waterline=fv(True),
        distance_land_nm=fv(nm, "nm"),
        depth_m=fv(depth, "m"),
        antarctic=fv(False),
    )
    fields.update({k: fv(v) for k, v in extra.items()})
    return draft(Book.CARGO_RECORD, "F", **fields)


@pytest.mark.parametrize(
    ("kw", "expected"),
    [
        ({}, None),
        ({"speed": 6.0}, "at least 7 kn"),
        ({"speed": 5.0, "self_propelled": False}, None),
        ({"nm": 10.0}, "at least 12 nm from land in at least 25 m"),
        ({"depth": 20.0}, "at least 12 nm from land in at least 25 m"),
        ({"below_waterline": False}, "below the waterline"),
        ({"antarctic": True}, "Antarctic"),
    ],
)
def test_cargo_record_tank_washings_regulation_13(logbook, draft, second_officer, kw, expected):
    problems = approve_problems(logbook, tank_washings(draft, **kw), second_officer)
    if expected is None:
        assert problems == []
    else:
        assert any(expected in p and "code I" in p for p in problems), problems


def test_cargo_record_loading_and_signing(logbook, draft, second_officer):
    entry = draft(
        Book.CARGO_RECORD,
        "A",
        place=fv("Antwerp"),
        tanks=fv("3P, 3S"),
        substance=fv("Palm oil"),
        category=fv("Y"),
    )
    logbook.create(entry, "2O-ALTUN")
    logbook.approve(entry.entry_id, second_officer)
    assert logbook.sign(entry.entry_id, second_officer).status is EntryStatus.SIGNED
    with pytest.raises(TemplateViolation, match="category: must be one of X, Y, Z, OS"):
        logbook.create(
            draft(Book.CARGO_RECORD, "A", place=fv("x"), tanks=fv("1"), substance=fv("y"), category=fv("C")),
            "2O-ALTUN",
        )


def test_surveyor_exemption_needs_reasons(logbook, draft, second_officer):
    entry = draft(
        Book.CARGO_RECORD,
        "J",
        port=fv("Antwerp"),
        tanks=fv("3P"),
        substance=fv("Styrene monomer"),
        category=fv("Y"),
        emptied=fv(True),
        prewash_done=fv(False),
        prewash_washings_ashore=fv(False),
        exemption_granted=fv(True),
        surveyor=fv("J. Peeters"),
        surveyor_organization=fv("Port State Authority"),
    )
    assert approve_problems(logbook, entry, second_officer) == [
        "exemption_reasons: required when exemption_granted is True"
    ]
