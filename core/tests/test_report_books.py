"""Inspector PDF layouts for the engine log, ORB Part II, Garbage Record Book,
Ballast Water Record Book and Cargo Record Book: the same pagination, page
seals, QR links, corrections and signature blocks as the deck log and ORB I."""

from __future__ import annotations

import io
import os
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest

pytest.importorskip("reportlab")
pypdf = pytest.importorskip("pypdf")

from pelorus_core.bridge import Tank, TankKind, TankRegister  # noqa: E402
from pelorus_core.countersign import CountersignService, page_stream_id  # noqa: E402
from pelorus_core.events import CountersignedEntry, NewEvent, PageCountersigned  # noqa: E402
from pelorus_core.hashing import countersign_hash  # noqa: E402
from pelorus_core.logbook import Logbook  # noqa: E402
from pelorus_core.marpol import MARPOL_CODES, EntryTemplate, FieldKind  # noqa: E402
from pelorus_core.models import Book, FieldValue, LogEntry, Officer, Origin, Rank, SignerRole  # noqa: E402
from pelorus_core.reports import LAYOUTS, ReportRequest, render_report, verify_page  # noqa: E402

from .conftest import IMO  # noqa: E402
from .test_reports import EXPORTED, MASTER, SHIP, VERIFY, flat, fv, text_of  # noqa: E402

DAY = datetime(2026, 10, 7, 0, 0, tzinfo=UTC)
DUTY = Officer(officer_id="2E-DEMIR", name="A. Demir", rank=Rank.SECOND_ENGINEER)

# One code per book to print a corrected, re-signed line; its first required quantity is corrected.
CORRECTED = {
    Book.ORB_PART_I: "C11",
    Book.ORB_PART_II: "A",
    Book.CARGO_RECORD: "I",
    Book.BALLAST_WATER: "A",
    Book.GARBAGE: "DISCHARGE_RECEPTION",
}
# Codes whose operation rules need values a generic fill does not give.
SKIP = {
    Book.ORB_PART_II: {"H", "I"},
    Book.CARGO_RECORD: {"F", "H"},
    Book.BALLAST_WATER: {"C1"},
    Book.GARBAGE: {"DISCHARGE_SEA", "INCINERATION"},
}
CODED = (Book.ORB_PART_I, Book.ORB_PART_II, Book.CARGO_RECORD, Book.BALLAST_WATER)
MARPOL_BOOKS = (*CODED, Book.GARBAGE)


def filled(tpl: EntryTemplate, step: int) -> dict[str, FieldValue]:
    """Every field with a plausible value of its kind."""
    out: dict[str, FieldValue] = {}
    for name, spec in tpl.fields.items():
        v: object = {
            FieldKind.QUANTITY: 12.5,
            FieldKind.TEXT: f"{spec.label[:20]} text",
            FieldKind.TIME: (DAY + timedelta(minutes=20 * step)).isoformat(),
            FieldKind.FLAG: True,
            FieldKind.LOCATION: "Rotterdam",
            FieldKind.POSITION: "40°10.0'N 027°30.0'E",
        }.get(spec.kind)
        if spec.kind is FieldKind.CHOICE:
            v = spec.choices[0]
        out[name] = fv(v, spec.unit)
    return out


def request(book: Book, end: date = date(2026, 10, 8)) -> ReportRequest:
    return ReportRequest(vessel_imo=IMO, book=book, start=date(2026, 10, 7), end=end)


# Made-up tanks, three decimals as written in the book.
TANKS = TankRegister(
    tanks=(
        Tank(tank_id="1P", name="No. 1 cargo tank (P)", kind=TankKind.CARGO, capacity_m3=412.375),
        Tank(tank_id="1S", name="No. 1 cargo tank (S)", kind=TankKind.CARGO, capacity_m3=410.06),
        Tank(tank_id="SLOP-P", name="Slop tank (P)", kind=TankKind.SLOP, capacity_m3=95.125, depth_m=3.4),
        Tank(tank_id="SL1", name="Sludge tank", kind=TankKind.SLUDGE, capacity_m3=12.0),
    )
)


def render(store, book: Book, tanks=None, **kw):
    return render_report(
        store.read_all(), request(book, **kw), SHIP, VERIFY, master=MASTER, exported_at=EXPORTED, tanks=tanks
    )


def pages_of(store, book: Book) -> list[str]:
    return [flat(p) for p in text_of(render(store, book).pdf)]


@pytest.fixture
def books(logbook: Logbook, snapshot, second_officer, chief_engineer):
    """Every code of the four MARPOL/BWM books signed three times, plus one corrected line
    per book; and two days of engine log with a corrected noon line."""

    def signed(e: LogEntry, officer: Officer) -> LogEntry:
        logbook.create(e, e.author_id)
        logbook.approve(e.entry_id, officer)
        logbook.sign(e.entry_id, officer)
        return e

    corrected = {}
    for book in MARPOL_BOOKS:
        officer = second_officer if book in (Book.ORB_PART_II, Book.CARGO_RECORD) else chief_engineer
        # Three rounds so every book runs over more than one page.
        for n, tpl in enumerate(MARPOL_CODES.for_book(book) * 3):
            if tpl.entry_code in SKIP.get(book, ()):
                continue
            fields = filled(tpl, n)
            if book is Book.GARBAGE:
                fields["category"] = fv("J" if n == 3 else "B")
            remarks = "" if tpl.fields else "General remark for the record"
            e = tpl.draft(
                entry_id=uuid4(),
                vessel_imo=IMO,
                occurred_at=DAY + timedelta(minutes=20 * n),  # in signing order: no missed entries
                author_id=officer.officer_id,
                nmea_snapshot=snapshot,
                fields=fields,
                remarks=remarks,
            )
            signed(e, officer)
            if tpl.entry_code == CORRECTED[book] and book not in corrected:
                key = next(k for k, s in tpl.fields.items() if s.unit == "m3" and s.required)
                logbook.correct(e.entry_id, f"fields.{key}", 13.75, "Figure re-checked", officer.officer_id)
                logbook.sign(e.entry_id, officer)
                corrected[book] = tpl.fields[key].label

    def engine(at: datetime, code: str, title: str, **fields: FieldValue) -> LogEntry:
        return LogEntry(
            entry_id=uuid4(),
            vessel_imo=IMO,
            book=Book.ENGINE,
            entry_code=code,
            title=title,
            occurred_at=at,
            fields=fields,
            author_id=DUTY.officer_id,
            nmea_snapshot=snapshot,
        )

    for h in range(0, 24, 2):
        signed(
            engine(
                DAY + timedelta(hours=h),
                "WATCH_READINGS",
                "Watch readings",
                me_rpm_avg=fv(84.0, "rpm"),
                lo_inlet_pressure_bar=fv(4.2, "bar"),
                jcw_outlet_temp_c=fv(81.0, "C"),
            ),
            DUTY,
        )
    noon = signed(
        engine(
            DAY + timedelta(hours=12),
            "NOON",
            "Noon figures",
            me_rpm_avg=fv(84.2, "rpm"),
            me_running_h=fv(24.0, "h"),
            engine_distance_nm=fv(292.0, "nm"),
            slip_pct=fv(4.1, "%"),
            vlsfo_consumed_t=fv(24.1, "t"),
            vlsfo_rob_t=fv(612.7, "t"),
            fw_rob_t=fv(140.0, "t"),
        ),
        chief_engineer,
    )
    logbook.correct(noon.entry_id, "fields.vlsfo_consumed_t", 24.6, "Flow meter re-read", "CE-KAYA")
    logbook.sign(noon.entry_id, chief_engineer)
    signed(engine(DAY + timedelta(days=1, hours=8), "ME_STOPPED", "Main engine stopped"), DUTY)
    corrected[Book.ENGINE] = "vlsfo"
    return corrected


# --- every new book ----------------------------------------------------------------


@pytest.mark.parametrize("book", [Book.ENGINE, *MARPOL_BOOKS])
def test_every_page_is_sealed_chained_and_verifiable(store, books, book):
    report = render(store, book)
    pages = text_of(report.pdf)
    assert len(pages) == len(report.seals) == len(report.urls) >= 2
    assert len(set(report.seals)) == len(report.seals)
    for n, (page, seal, url) in enumerate(zip(pages, report.seals, report.urls, strict=True), start=1):
        assert seal in page.replace("\n", "").replace(" ", "")
        assert f"Page {n} of {len(pages)}" in page
        assert url.startswith(f"{VERIFY}/v1/vessels/{IMO}/reports/verify?book={book.value}&")
        if n > 1:
            assert f"Previous page seal {report.seals[n - 2][:16]}" in flat(page)
    assert pypdf.PdfReader(io.BytesIO(report.pdf)).metadata.keywords.split() == report.seals

    req = request(book).model_copy(update={"through_sequence": report.data.through.sequence})
    for n, seal in enumerate(report.seals, start=1):
        assert verify_page(store.read_all(), req, n, seal)
    assert not verify_page(store.read_all(), req, 1, report.seals[-1])


@pytest.mark.parametrize("book", [Book.ENGINE, *MARPOL_BOOKS])
def test_qr_code_on_every_page(store, books, book):
    report = render(store, book)
    for page, url in zip(pypdf.PdfReader(io.BytesIO(report.pdf)).pages, report.urls, strict=True):
        assert f"Verify:{url}" in "".join(page.extract_text().split())
        assert len(page.get_contents().get_data()) > 5_000  # the QR modules are drawn as vector squares


@pytest.mark.parametrize("book", CODED)
def test_correction_is_struck_dated_signed_and_followed_by_the_corrected_value(store, books, book):
    text = " ".join(pages_of(store, book))
    assert f"{books[book]}: 12.5 m³ Struck " in text
    assert "Reason: Figure re-checked" in text
    assert f"Reason: Figure re-checked {books[book]}: 13.75 m³" in text
    assert "Re-signed:" in text


def test_garbage_correction_is_struck_through_with_reason(store, books):
    text = " ".join(pages_of(store, Book.GARBAGE))
    assert f"{books[Book.GARBAGE]} was 12.5 m³, now 13.75 m³" in text
    assert "Reason: Figure re-checked" in text


@pytest.mark.parametrize("book", [Book.ENGINE, *MARPOL_BOOKS])
def test_no_approval_claims(store, books, book):
    text = " ".join(pages_of(store, book)).lower()
    for claim in ("class approved", "flag approved", "type approved", "imo approved", "replaces paper"):
        assert claim not in text


# Master's ink line and officers line at the foot of each page, as each printed book words them.
FOOT = {
    Book.ORB_PART_I: ("Signature of master", "Name Oğuz Şahin", "Officers in charge who signed on this page:"),
    Book.ORB_PART_II: ("Signature of Master ____", None, "Officers in charge who signed on this page:"),
    Book.CARGO_RECORD: ("Signature of master", "Name Oğuz Şahin", "Officers in charge who signed on this page:"),
    Book.BALLAST_WATER: (
        "Name / Signature of Master: Oğuz Şahin",
        None,
        "Name / signature of responsible officer(s), signed electronically:",
    ),
    Book.GARBAGE: ("Signature of master", "Name Oğuz Şahin", "Officers in charge who signed on this page:"),
}


@pytest.mark.parametrize("book", MARPOL_BOOKS)
def test_marpol_books_print_master_page_signature(store, books, book):
    report = render(store, book)
    reader = pypdf.PdfReader(io.BytesIO(report.pdf))
    portrait = [float(p.mediabox.height) > float(p.mediabox.width) for p in reader.pages]
    assert all(portrait) if book is not Book.GARBAGE else not any(portrait)
    ink, name, officers = FOOT[book]
    for page in pages_of(store, book):
        assert ink in page and (name is None or name in page) and officers in page
        assert "designed in line with" in page and "MEPC.312(74)" in page


@pytest.mark.parametrize("book", CODED)
def test_coded_books_print_letter_item_and_label_from_the_code_table(store, books, book):
    text = " ".join(pages_of(store, book))
    for label in ("Date", "Code (letter)", "Item (number)", "Record of operations / signature of officer in charge"):
        assert label in text
    for tpl in MARPOL_CODES.for_book(book):
        if tpl.entry_code in SKIP.get(book, ()):
            continue
        assert tpl.title in text, tpl.entry_code
        for spec in tpl.fields.values():
            assert f"{spec.label}:" in text, (tpl.entry_code, spec.label)
        items = [s.item for s in tpl.fields.values() if s.item]
        if items:
            assert f"{items[0]} {tpl.fields[next(k for k, s in tpl.fields.items() if s.item)].label}:" in text
    assert "General remark for the record" in text


def test_bwrb_uses_the_mepc_369_80_codes(store, books):
    text = " ".join(pages_of(store, Book.BALLAST_WATER))
    assert "MEPC.369(80)" in text
    assert "A.1 Start" in text and "G.3 Identity of tank(s)" in text


# --- garbage ---------------------------------------------------------------------------


def test_garbage_category_matrix_heads_every_page(store, books):
    for page in pages_of(store, Book.GARBAGE):
        assert "Garbage categories" in page
        for name in ("A Plastics", "B Food wastes", "I E-waste", "J Cargo residues (non-HME)", "K Cargo residues"):
            assert name in page
        assert "Discharge into sea outside special areas" in page and "≥ 3 nm" in page


def test_garbage_part_ii_cargo_residues_on_its_own_pages_after_part_i(store, books):
    pages = pages_of(store, Book.GARBAGE)
    parts = ["Part 2: categories J and K" in p for p in pages]
    assert parts == sorted(parts) and parts[-1] and not parts[0]
    assert all("Part 1: categories A to I" in p for p, part2 in zip(pages, parts, strict=True) if not part2)


def test_garbage_amount_goes_in_its_operation_column(store, books):
    report = render(store, Book.GARBAGE)
    text = " ".join(flat(p) for p in text_of(report.pdf))
    for head in (
        "Discharge volume (m³)",
        "To sea",
        "To reception facility / ship",
        "Estimated amount incinerated",
        "Exceptions",
        "Water depth, if known (m)",
        "Estimated loss / discharge (m³)",
        "Special / Polar area?",
        "Distance from land (nm)",
        "Record no.",
    ):
        assert head in text, head
    assert "Comments: Accidental or other exceptional discharge or loss" in text
    assert "Arctic area (Polar Code)" in text
    # Record numbers run through each part.
    first = flat(text_of(report.pdf)[0])
    assert " 1 07-OCT-2026 " in first and " 2 07-OCT-2026 " in first


# --- engine log --------------------------------------------------------------------------


def test_engine_log_is_landscape_one_day_per_page(store, books):
    report = render(store, Book.ENGINE)
    reader = pypdf.PdfReader(io.BytesIO(report.pdf))
    assert all(float(p.mediabox.width) > float(p.mediabox.height) for p in reader.pages)
    pages = [flat(p) for p in text_of(report.pdf)]
    assert "Thursday 08 October 2026" in pages[-1] and "Main engine stopped" in pages[-1]
    assert all("Main engine stopped" not in p for p in pages[:-1])


def test_engine_log_columns_and_readings_by_name(store, books):
    text = flat(text_of(render(store, Book.ENGINE).pdf)[0])
    for head in ("ME rpm", "ME run h", "Eng. dist. nm", "Slip %", "Consumed", "Remaining on board", "Readings"):
        assert head in text
    assert "lo inlet pressure bar: 4.2 bar" in text
    assert "jcw outlet temp c: 81 C" in text
    assert "VLSFO 612.7 t" in text and "FW 140 t" in text


def test_engine_log_correction_struck_through(store, books):
    text = flat(text_of(render(store, Book.ENGINE).pdf)[0])
    assert "VLSFO 24.1 t 24.6 t" in text
    assert "vlsfo consumed t was 24.1 t, now 24.6 t" in text
    assert "Reason: Flow meter re-read" in text


def test_engine_signature_block_duty_engineer_chief_engineer_and_master(store, books):
    for page in pages_of(store, Book.ENGINE):
        assert "Engineer of the watch (signed electronically)" in page
        assert "Chief Engineer: Signature" in page
        assert "Master: Oğuz Şahin" in page
    assert "A. Demir (Second Engineer)" in pages_of(store, Book.ENGINE)[0]


@pytest.mark.parametrize("book", list(LAYOUTS))
def test_layout_columns_fill_the_page_width(book):
    layout = LAYOUTS[book]
    if hasattr(layout, "columns_for"):
        for key in (None, 1, 2):
            assert sum(layout._col_widths(key)) == pytest.approx(layout.width)
    else:
        assert sum(layout.col_widths) == pytest.approx(layout.width)


@pytest.mark.skipif(not os.environ.get("PELORUS_SAMPLE_DIR"), reason="set PELORUS_SAMPLE_DIR to write sample PDFs")
def test_write_sample_pdfs(store, logbook, books):
    """07-OCT countersigned by the master in every book; 08-OCT (engine log) left for ink."""
    out = os.environ["PELORUS_SAMPLE_DIR"]
    tanks = TankRegister(
        tanks=(*TANKS.tanks, Tank(tank_id="FPT", name="Fore peak tank", kind=TankKind.BALLAST, capacity_m3=310.5))
    )
    for book in (Book.ENGINE, *MARPOL_BOOKS):
        countersign_page(logbook, book, date(2026, 10, 7))
        with open(os.path.join(out, f"{book.value.replace('_', '-')}-sample.pdf"), "wb") as f:
            f.write(render(store, book, tanks=tanks).pdf)


# --- MEPC.1/Circ.736/Rev.2 general guidance on ORB entries --------------------------


def test_missed_entry_prints_where_it_was_entered_with_both_dates(logbook, snapshot, chief_engineer, store):
    def signed(code: str, at: datetime, **fields: FieldValue) -> LogEntry:
        e = MARPOL_CODES.get(Book.ORB_PART_I, code).draft(
            entry_id=uuid4(), vessel_imo=IMO, occurred_at=at, author_id="CE-KAYA", nmea_snapshot=snapshot, fields=fields
        )
        logbook.create(e, "CE-KAYA")
        logbook.approve(e.entry_id, chief_engineer)
        logbook.sign(e.entry_id, chief_engineer)
        return e

    tank = {"tank": fv("Sludge tank 12P"), "capacity_m3": fv(12.0, "m3"), "retained_m3": fv(5.0, "m3")}
    signed("C11", DAY + timedelta(hours=8), **tank)
    signed("C11", DAY + timedelta(hours=2), **{**tank, "retained_m3": fv(4.5, "m3")})  # forgotten, entered later

    report = render(store, Book.ORB_PART_I)
    assert [str(ln.when.hour) for ln in report.data.lines] == ["2", "8"]  # data stays in operation order
    text = flat(text_of(report.pdf)[0])
    first, missed = text.index("5.0 m³"), text.index("Entry pertaining to an earlier missed operational entry")
    assert first < missed < text.index("4.5 m³")  # printed where it was entered, not moved back silently
    assert "07-OCT-2026 I Entry pertaining to an earlier missed operational entry, entered 07-OCT-2026" in text


def test_dates_are_english_whatever_the_locale(monkeypatch):
    import locale

    from pelorus_core.reports.layout import fmt_date

    try:
        monkeypatch.setattr(locale, "setlocale", locale.setlocale)
        locale.setlocale(locale.LC_TIME, "tr_TR.UTF-8")
    except locale.Error:
        pass
    try:
        assert fmt_date(date(2026, 10, 7)) == "07-OCT-2026"
        assert fmt_date(date(2026, 8, 1)) == "01-AUG-2026"
    finally:
        locale.setlocale(locale.LC_TIME, "C")


def test_volumes_keep_one_decimal():
    from pelorus_core.reports.layout import fmt_scalar

    assert fmt_scalar(15, "m3") == "15.0 m³"
    assert fmt_scalar(13.75, "m3") == "13.75 m³"
    assert fmt_scalar(4.0, "h") == "4 h"


@pytest.mark.parametrize("book", [*CODED, Book.GARBAGE])
def test_unused_space_at_the_page_foot_is_closed_with_one_line(store, books, book):
    assert LAYOUTS[book].close_blank_space
    assert not LAYOUTS[Book.DECK].close_blank_space and not LAYOUTS[Book.ENGINE].close_blank_space
    last = pypdf.PdfReader(io.BytesIO(render(store, book).pdf)).pages[-1]
    assert b" l\nS" in last.get_contents().get_data() or b" l S" in last.get_contents().get_data()


@pytest.mark.parametrize("book", CODED)
def test_entries_signed_in_operation_order_are_not_missed_entries(store, books, book):
    assert "missed operational entry" not in " ".join(pages_of(store, book))


# --- Cargo Record Book against the printed book ------------------------------------

# "List of items to be recorded" of a printed Cargo Record Book (photo, 2026-10-07): item -> label start.
PRINTED_CRB_ITEMS = {
    "A": ("1", "2"),
    "B": ("3", "4.1", "4.2", "5", "6"),
    "C": ("7", "8", "9", "9.1", "9.2", "10", "11.1", "11.2", "11.3"),
    "D": ("12", "13.1", "13.2", "13.3", "14"),
    "E": ("15", "15.1", "15.2", "15.3", "16"),
    "F": ("17", "18", "19"),
    "G": ("20", "21"),
    "H": ("22", "23", "23.2", "24", "25"),
    "I": ("26", "27", "28"),
    "J": ("29", "30", "31", "32", "33", "34", "35", "36", "37"),
    "K": (),
}


def test_cargo_record_codes_and_items_match_the_printed_list():
    for code, items in PRINTED_CRB_ITEMS.items():
        tpl = MARPOL_CODES.get(Book.CARGO_RECORD, code)
        assert {f.item for f in tpl.fields.values() if f.item} == set(items), code
    c = MARPOL_CODES.get(Book.CARGO_RECORD, "C").fields
    assert (c["emptied"].item, c["stripping_per_pa_manual"].item, c["retained_m3"].item) == ("9", "9.1", "9.2")


def test_cargo_record_unloading_emptied_needs_the_stripping_confirmation(logbook, snapshot, second_officer):
    from pelorus_core.marpol import TemplateViolation

    tpl = MARPOL_CODES.get(Book.CARGO_RECORD, "C")
    fields = {k: v for k, v in filled(tpl, 1).items() if k != "stripping_per_pa_manual"}
    e = tpl.draft(
        entry_id=uuid4(), vessel_imo=IMO, occurred_at=DAY, author_id="2O", nmea_snapshot=snapshot, fields=fields
    )
    logbook.create(e, "2O")
    with pytest.raises(TemplateViolation, match="stripping_per_pa_manual"):
        logbook.approve(e.entry_id, second_officer)


@pytest.mark.parametrize("book", CODED)
def test_coded_pages_name_the_vessel_as_the_form_does(store, books, book):
    for page in pages_of(store, book):
        assert "Name of ship MV Kaptan Oğuz" in page and "IMO 9876543" in page
        # The printed BWRB names the ship and IMO number only.
        assert ("Distinctive number or letters 9HXY7" in page) is (book is not Book.BALLAST_WATER)
        assert "Signature of" in page and "Master" in page.title()


def test_orb_part_ii_pages_carry_the_cargo_ballast_heading(store, books):
    assert all("Cargo/Ballast Operations (Oil Tankers)" in p for p in pages_of(store, Book.ORB_PART_II))
    assert all("Cargo/Ballast Operations" not in p for p in pages_of(store, Book.CARGO_RECORD))


@pytest.mark.parametrize("book", [Book.CARGO_RECORD, Book.ORB_PART_II])
def test_tank_plan_front_page_from_the_tank_register(store, books, book):
    report = render(store, book, tanks=TANKS)
    pages = [flat(p) for p in text_of(report.pdf)]
    assert len(pages) == len(report.seals) + 1  # the plan page is not a sealed page
    plan = pages[0]
    assert "Plan view of cargo and slop tanks" in plan
    assert "No. 1 cargo tank (P) 412.375" in plan and "No. 1 cargo tank (S) 410.060" in plan
    assert "Slop tank (P) 95.125" in plan and "Depth of slop tank(s) (m) Slop tank (P): 3.400" in plan
    assert "Sludge tank" not in plan
    assert "this page carries no seal" in plan and "Page 1 of" not in plan
    assert "Page 1 of" in pages[1]
    assert report.seals == render(store, book).seals  # the register does not change the sealed pages


def test_no_tank_plan_without_a_register_or_for_other_books(store, books):
    assert "Plan view" not in pages_of(store, Book.CARGO_RECORD)[0]
    report = render(store, Book.BALLAST_WATER, tanks=TANKS)
    assert len(text_of(report.pdf)) == len(report.seals)


def test_bwrb_front_page_lists_ballast_tanks_and_total_capacity(store, books):
    ballast = TankRegister(
        tanks=(
            *TANKS.tanks,
            Tank(tank_id="FPT", name="Fore peak tank", kind=TankKind.BALLAST, capacity_m3=310.5),
            Tank(tank_id="WB1P", name="No. 1 WBT (P)", kind=TankKind.BALLAST, capacity_m3=520.25),
        )
    )
    report = render(store, Book.BALLAST_WATER, tanks=ballast)
    pages = [flat(p) for p in text_of(report.pdf)]
    assert len(pages) == len(report.seals) + 1
    plan = pages[0]
    assert "Ballast tanks and capacities" in plan and "Fore peak tank 310.500" in plan
    assert "Total ballast water capacity (m³) 830.750" in plan
    assert "cargo tank" not in plan and "Depth of slop" not in plan
    assert "Record of Ballast Water Operations" in pages[1] and "Date (dd-month- yyyy)" in pages[1]


def test_printed_book_titles_and_items(store, books):
    bw = MARPOL_CODES.get(Book.BALLAST_WATER, "A")
    assert bw.title == "When ballast water is taken on board (ballasting operation)"
    b = MARPOL_CODES.get(Book.ORB_PART_II, "B").fields
    assert (b["from_tanks"].item, b["to_tanks"].item, b["quantity_m3"].item) == ("4.1", "4.2", "4.2")
    assert not b["quantity_m3"].required and not b["total_m3"].required
    place = MARPOL_CODES.get(Book.CARGO_RECORD, "D").fields["place_of_loading"]
    assert (place.item, place.kind, place.required) == ("12", FieldKind.TEXT, False)
    depth = MARPOL_CODES.get(Book.GARBAGE, "ACCIDENTAL_LOSS").fields["water_depth_m"]
    assert (depth.unit, depth.required) == ("m", False)
    text = " ".join(pages_of(store, Book.CARGO_RECORD))
    assert "12 Place of loading: Place of loading text" in text


# --- master's page countersignature ------------------------------------------


def countersign_page(
    logbook: Logbook, book: Book, day: date, master: Officer = MASTER, role: SignerRole = SignerRole.MASTER
) -> str:
    """Write a PageCountersigned the way ``CountersignService.countersign`` does, without the PIN step."""
    status = CountersignService(logbook, None).page(book, day, 0)  # type: ignore[arg-type]
    prev = status.countersignatures[-1].sign_hash if status.countersignatures else None
    refs = [(e.entry_id, e.revision, e.sign_hash or "") for e in status.entries]
    at = logbook.clock()
    event = PageCountersigned(
        book_type=book,
        date=day,
        master_id=master.officer_id,
        master_name=master.name,
        master_rank=master.rank,
        signer_role=role,
        signed_at=at,
        entries=tuple(CountersignedEntry(entry_id=i, revision=r, sign_hash=h) for i, r, h in refs),
        prev_sign_hash=prev,
        sign_hash=countersign_hash(book.value, day, 0, master.officer_id, at, refs, prev, role.value),
    )
    stream = page_stream_id(IMO, book, day, 0)
    logbook.store.append(
        NewEvent(
            event_id=uuid4(),
            stream_id=stream,
            vessel_imo=IMO,
            actor_id=master.officer_id,
            device_id="bridge-pc-1",
            origin=Origin.SHIP,
            recorded_at=at,
            payload=event,
        ),
        logbook.store.stream_version(stream),
    )
    return event.sign_hash


def nospace(s: str) -> str:
    return "".join(s.split())


@pytest.mark.parametrize("book", [*MARPOL_BOOKS, Book.ENGINE])
def test_countersigned_day_prints_the_masters_electronic_signature(store, logbook, books, book):
    before = render(store, book)
    h = countersign_page(logbook, book, date(2026, 10, 7))
    report = render(store, book)
    data = report.data
    assert [(c.day, c.valid) for c in data.countersignatures] == [(date(2026, 10, 7), True)]
    pages = [flat(p) for p in text_of(report.pdf)]
    seen_days = []
    for n, text in enumerate(pages):
        days = {ln.when.date() for ln in render_pages(store, book)[n]}
        seen_days.append(days)
        if date(2026, 10, 7) in days:
            assert "countersigned electronically (PIN) by Oğuz Şahin, Master" in text
            assert h in nospace(text)
            assert "NOT VALID" not in text
        else:
            assert "countersigned electronically" not in text
        if days - {date(2026, 10, 7)}:
            assert "Signature ____" in text or "Signature of master ____" in text  # 08-OCT is not countersigned
    if book is Book.ENGINE:
        assert any(date(2026, 10, 8) in d for d in seen_days)
    # The countersignature is in the seal of the pages it prints on, and the office rebuilds it.
    assert report.seals[0] != before.seals[0]
    req = request(book).model_copy(update={"through_sequence": data.through.sequence})
    assert all(verify_page(store.read_all(), req, n, s) for n, s in enumerate(report.seals, start=1))


def test_chief_engineer_countersignature_prints_on_the_engine_log(store, logbook, books, chief_engineer):
    h = countersign_page(logbook, Book.ENGINE, date(2026, 10, 7), chief_engineer, SignerRole.CHIEF_ENGINEER)
    report = render(store, Book.ENGINE)
    assert [(c.signer_role, c.valid) for c in report.data.countersignatures] == [(SignerRole.CHIEF_ENGINEER, True)]
    first = flat(text_of(report.pdf)[0])
    assert "Chief Engineer: countersigned electronically (PIN) by M. Kaya, Chief Engineer" in first
    assert h in nospace(first)
    assert "Master: countersigned" not in first
    assert "Master: " in first and "Signature ____" in first  # the master's line stays for ink


def test_correction_after_countersign_prints_as_not_valid(store, logbook, books, chief_engineer):
    book = Book.ORB_PART_I
    h = countersign_page(logbook, book, date(2026, 10, 7))
    line = render(store, book).data.lines[0]
    key = next(v.key for v in line.fields if isinstance(v.value, float))
    logbook.correct(line.entry_id, f"fields.{key}", 1.5, "Sounding re-taken", chief_engineer.officer_id)
    logbook.sign(line.entry_id, chief_engineer)
    report = render(store, book)
    assert [c.valid for c in report.data.countersignatures] == [False]
    first = flat(text_of(report.pdf)[0])
    assert "NOT VALID: master's countersignature of the 07-OCT-2026 page by Oğuz Şahin, Master" in first
    assert "countersigned electronically" not in first
    assert h in nospace(first)
    assert "Signature of master ____" in first  # the page waits for a valid signature
    # Countersigned again: valid, chained to the first.
    countersign_page(logbook, book, date(2026, 10, 7))
    assert [c.valid for c in render(store, book).data.countersignatures] == [True]


def test_unsigned_draft_after_countersign_makes_it_stale(store, logbook, books, snapshot, chief_engineer):
    countersign_page(logbook, Book.ORB_PART_I, date(2026, 10, 7))
    tpl = MARPOL_CODES.for_book(Book.ORB_PART_I)[0]
    e = tpl.draft(
        entry_id=uuid4(),
        vessel_imo=IMO,
        occurred_at=DAY + timedelta(hours=23),
        author_id=chief_engineer.officer_id,
        nmea_snapshot=snapshot,
        fields=filled(tpl, 0),
    )
    logbook.create(e, e.author_id)
    assert [c.valid for c in render(store, Book.ORB_PART_I).data.countersignatures] == [False]


def test_countersignature_in_another_zone_is_not_this_export(store, logbook, books):
    countersign_page(logbook, Book.ENGINE, date(2026, 10, 7))
    req = request(Book.ENGINE).model_copy(update={"utc_offset_min": 180})
    report = render_report(store.read_all(), req, SHIP, VERIFY, master=MASTER, exported_at=EXPORTED)
    assert report.data.countersignatures == ()


def render_pages(store, book: Book):
    from pelorus_core.reports.service import seal_pages

    return seal_pages(store.read_all(), request(book)).pages


# --- compass observation book --------------------------------------------------


def test_compass_observation_book(store, logbook, snapshot, second_officer):
    def observe(at: datetime, remarks: str = "", **fields: FieldValue) -> None:
        e = LogEntry(
            entry_id=uuid4(),
            vessel_imo=IMO,
            book=Book.COMPASS,
            entry_code="COMPASS_OBSERVATION",
            title="Compass observation",
            occurred_at=at,
            fields=fields,
            remarks=remarks,
            author_id=second_officer.officer_id,
            nmea_snapshot=snapshot,
        )
        logbook.create(e, e.author_id)
        logbook.approve(e.entry_id, second_officer)
        logbook.sign(e.entry_id, second_officer)

    observe(
        DAY + timedelta(hours=16, minutes=52),
        "Stbd repeater used",
        latitude=fv(50.15, "deg"),
        longitude=fv(-2.4217, "deg"),
        head_gyro=fv(255, "deg"),
        head_standard=fv(255, "deg"),
        head_steering=fv(255, "deg"),
        bearing_true=fv(256.2, "deg"),
        bearing_gyro=fv(256, "deg"),
        bearing_standard=fv(256, "deg"),
        object=fv("Sun"),
        error_gyro=fv(0.2, "deg"),
        error_standard=fv(0.4, "deg"),
        error_steering=fv(0, "deg"),
        variation=fv(-1, "deg"),
        deviation_standard=fv(1, "deg"),
        deviation_steering=fv(0, "deg"),
        heel=fv(0, "deg"),
    )
    observe(DAY + timedelta(hours=18), "Overcast sky", head_gyro=fv(239, "deg"), object=fv("No observation"))

    report = render(store, Book.COMPASS)
    reader = pypdf.PdfReader(io.BytesIO(report.pdf))
    assert float(reader.pages[0].mediabox.width) > float(reader.pages[0].mediabox.height)
    page = flat(text_of(report.pdf)[0])
    for head in ("COMPASS OBSERVATION BOOK", "G.M.T.", "Ship's position", "Ship's head", "Bearing", "Error"):
        assert head in page, head
    for head in ("Variation", "Deviation", "Heel", "Remarks", "Observer", "Object"):
        assert head in page, head
    assert "07-OCT-2026 1652 50°09.0'N 002°25.3'W 255° 255° 255° 256.2° 256° 256° Sun" in page
    assert "+0.2° +0.4° 0 −1° +1° 0 0 Stbd repeater used" in page
    assert "No observation" in page and "Overcast sky" in page
    assert "E. Altun (Second Officer)" in page and "designed in line with" in page
    countersign_page(logbook, Book.COMPASS, date(2026, 10, 7))
    signed = render(store, Book.COMPASS).pdf
    assert "countersigned electronically (PIN) by Oğuz Şahin" in flat(text_of(signed)[0])
    if out := os.environ.get("PELORUS_SAMPLE_DIR"):
        with open(os.path.join(out, "compass-sample.pdf"), "wb") as f:
            f.write(signed)


# --- radar log and GMDSS radio log ------------------------------------------------


def _bridge_entry(logbook, snapshot, officer, book, code, title, at, remarks="", **fields):
    e = LogEntry(
        entry_id=uuid4(),
        vessel_imo=IMO,
        book=book,
        entry_code=code,
        title=title,
        occurred_at=at,
        fields=fields,
        remarks=remarks,
        author_id=officer.officer_id,
        nmea_snapshot=snapshot,
    )
    logbook.create(e, e.author_id)
    logbook.approve(e.entry_id, officer)
    logbook.sign(e.entry_id, officer)


def test_radar_log_parts_i_and_ii(store, logbook, snapshot, second_officer):
    for n, h in enumerate((12, 16)):
        _bridge_entry(
            logbook,
            snapshot,
            second_officer,
            Book.RADAR,
            "RADAR_OPERATION",
            "Radar in use",
            DAY + timedelta(hours=h),
            voyage_no=fv("18/26"),
            watch=fv(f"{h:02d}00–{h + 4:02d}00"),
            hours_in_use=fv(4, "h"),
            area=fv("Cartagena anchorage"),
            weather_visibility=fv("N/3/2/c/6"),
            reasons=fv("T, P, WS, CN"),
            state_of_equipment=fv("Good condition"),
            equipment=fv("X band"),
            total_hours_run=fv(41200 + 4 * n, "h"),
        )
    _bridge_entry(
        logbook,
        snapshot,
        second_officer,
        Book.RADAR,
        "RADAR_TARGET",
        "Target",
        DAY + timedelta(hours=10, minutes=30),
        "Lost 14 m/r",
        target_nature=fv("ship"),
        description=fv("10,000 grt / beam-on / light"),
        range_good=fv("11 m"),
        sea_state=fv("moderate"),
        weather=fv("O'cast, wind 4, dry"),
        pm_reading=fv("1800 yds"),
    )
    report = render(store, Book.RADAR)
    pages = [flat(p) for p in text_of(report.pdf)]
    assert len(pages) == 2  # the parts never share a page
    one, two = pages
    assert "Part I. Operational log · Type of equipment: X band" in one
    for head in ("Voyage no.", "Watch", "Hours in use", "Area of use", "Weather and visibility", "State of equipment"):
        assert head in one, head
    assert "Reason for use, benefits obtained and limitations observed" in one and "WS collision warning" in one
    assert "18/26 07-OCT-2026 1200–1600 4 Cartagena anchorage N/3/2/c/6 T, P, WS, CN Good condition" in one
    assert "Total hours run: 41204 h" in one
    assert "Part II. Log of targets" in two and "Total hours run" not in two
    for head in ("Nature of target", "Land", "Buoy", "Measured range of echo", "Ident.*", "Sea state", "Rough"):
        assert head in two, head
    assert "Performance monitor reading" in two
    assert "07-OCT-2026 10:30 X 10,000 grt / beam-on / light 11 m X O'cast, wind 4, dry 1800 yds Lost 14 m/r" in two
    req = request(Book.RADAR).model_copy(update={"through_sequence": report.data.through.sequence})
    assert all(verify_page(store.read_all(), req, n, s) for n, s in enumerate(report.seals, start=1))
    if out := os.environ.get("PELORUS_SAMPLE_DIR"):
        countersign_page(logbook, Book.RADAR, date(2026, 10, 7))
        with open(os.path.join(out, "radar-sample.pdf"), "wb") as f:
            f.write(render(store, Book.RADAR).pdf)


def test_gmdss_radio_log(store, logbook, snapshot, second_officer):
    _bridge_entry(
        logbook,
        snapshot,
        second_officer,
        Book.GMDSS,
        "DSC_TEST",
        "Daily DSC test without radiation; batteries checked, printer paper adequate",
        DAY + timedelta(hours=8),
        frequency=fv("VHF DSC ch 70"),
    )
    _bridge_entry(
        logbook,
        snapshot,
        second_officer,
        Book.GMDSS,
        "TRAFFIC",
        "Navigational warning received",
        DAY + timedelta(hours=9, minutes=15),
        "Noon position 37°35'N 000°59'W",
        station_called=fv("All ships"),
        calling_station=fv("Cartagena Radio"),
        frequency=fv("VHF ch 16 / 10"),
    )
    ship = SHIP.model_copy(update={"mmsi": "123456789"})
    report = render_report(store.read_all(), request(Book.GMDSS), ship, VERIFY, master=MASTER, exported_at=EXPORTED)
    page = flat(text_of(report.pdf)[0])
    assert "GMDSS RADIO LOG BOOK · TELSİZ JURNALİ" in page and "MMSI 123456789" in page and "Call sign 9HXY7" in page
    for head in ("Tarih ve saat", "Date and time", "Aranan istasyon", "Station called", "Arayan istasyon"):
        assert head in page, head
    assert "Calling station" in page and "Events, notes" in page and "Frequency, channel" in page
    assert (
        "All ships Cartagena Radio Navigational warning received; Noon position 37°35'N 000°59'W VHF ch 16 / 10" in page
    )
    assert "Operators who signed on this page: E. Altun (Second Officer)" in page
    if out := os.environ.get("PELORUS_SAMPLE_DIR"):
        countersign_page(logbook, Book.GMDSS, date(2026, 10, 7))
        report = render_report(store.read_all(), request(Book.GMDSS), ship, VERIFY, master=MASTER, exported_at=EXPORTED)
        with open(os.path.join(out, "gmdss-sample.pdf"), "wb") as f:
            f.write(report.pdf)
