from __future__ import annotations

import io
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest

pytest.importorskip("reportlab")
pypdf = pytest.importorskip("pypdf")

from pelorus_core.events import EventEnvelope  # noqa: E402
from pelorus_core.hashing import ChainError  # noqa: E402
from pelorus_core.logbook import Logbook  # noqa: E402
from pelorus_core.marpol import MARPOL_CODES  # noqa: E402
from pelorus_core.models import Book, FieldValue, LogEntry, Officer, Origin, Rank, SourceKind  # noqa: E402
from pelorus_core.reports import (  # noqa: E402
    DeckLogLayout,
    ExportError,
    ReportRequest,
    VesselParticulars,
    render_report,
    seal_pages,
    verify_page,
)
from pelorus_core.reports.layout import value_html  # noqa: E402
from pelorus_core.sync.office import OfficeVessel  # noqa: E402
from pelorus_core.sync.protocol import ChainHead, PushBatch  # noqa: E402

from .conftest import IMO  # noqa: E402

DAY1 = datetime(2026, 10, 7, 0, 0, tzinfo=UTC)
VERIFY = "https://office.example.com/pelorus"
EXPORTED = datetime(2026, 10, 9, 8, 0, tzinfo=UTC)
SHIP = VesselParticulars(name="MV Kaptan Oğuz", imo=IMO, flag="Malta", call_sign="9HXY7", port_of_registry="Valletta")
MASTER = Officer(officer_id="MASTER-SAHIN", name="Oğuz Şahin", rank=Rank.MASTER)
THIRD = Officer(officer_id="3O-YILMAZ", name="İ. Yılmaz", rank=Rank.THIRD_OFFICER)


def fv(value, unit=None, source=SourceKind.OFFICER):
    return FieldValue(value=value, unit=unit, source=source)


def text_of(pdf: bytes) -> list[str]:
    return [p.extract_text() for p in pypdf.PdfReader(io.BytesIO(pdf)).pages]


def flat(s: str) -> str:
    return " ".join(s.split())


@pytest.fixture
def deck(logbook: Logbook, snapshot, second_officer):
    """Two days of deck log: hourly lines, a corrected and re-signed line,
    an unsigned draft, a dismissed draft and an office note."""

    def line(at: datetime, title: str = "Hourly position", **fields: FieldValue) -> LogEntry:
        return LogEntry(
            entry_id=uuid4(),
            vessel_imo=IMO,
            book=Book.DECK,
            entry_code="HOURLY_POSITION",
            title=title,
            occurred_at=at,
            fields=fields,
            author_id="2O-ALTUN",
            nmea_snapshot=snapshot,
        )

    def signed(entry: LogEntry, officer: Officer = second_officer) -> LogEntry:
        logbook.create(entry, entry.author_id)
        logbook.approve(entry.entry_id, officer)
        logbook.sign(entry.entry_id, officer)
        return entry

    ids = {}
    for h in range(24):
        e = signed(
            line(
                DAY1 + timedelta(hours=h),
                latitude=fv(40.9712 - h * 0.05, "deg", SourceKind.NMEA0183),
                longitude=fv(28.7891 - h * 0.07, "deg", SourceKind.NMEA0183),
                course_deg=fv(272.0, "deg", SourceKind.NMEA0183),
                speed_kn=fv(11.4, "kn", SourceKind.NMEA0183),
                wind_dir=fv("NW"),
                wind_force=fv(4),
                sea=fv("Moderate"),
                swell=fv("Low NW"),
                weather=fv("bc"),
                visibility=fv("Good"),
                barometer_hpa=fv(1013.2, "hPa"),
                air_temp_c=fv(18.5, "C"),
            ),
            THIRD if 8 <= h < 12 else second_officer,
        )
        ids[h] = e.entry_id

    # 04:00 line: speed corrected after signing, then re-signed.
    logbook.correct(ids[4], "fields.speed_kn", 12.1, "Log speed read instead of GPS speed", "2O-ALTUN")
    logbook.sign(ids[4], second_officer)
    # 05:00 line: corrected after signing, not yet re-signed.
    logbook.correct(ids[5], "remarks", "Course altered for traffic", "Remark omitted", "2O-ALTUN")

    draft = line(DAY1 + timedelta(hours=6, minutes=30), title="UNSIGNED DRAFT LINE")
    logbook.create(draft, "2O-ALTUN")
    dismissed = line(DAY1 + timedelta(hours=7, minutes=30), title="DISMISSED DRAFT LINE")
    logbook.create(dismissed, "2O-ALTUN")
    logbook.dismiss(dismissed.entry_id, second_officer, "Duplicate of 07:00 line")

    office = Logbook(logbook.store, IMO, device_id="office", origin=Origin.OFFICE, clock=logbook.clock)
    office.correct(ids[9], "fields.weather", "o", "Weather code per company form", "OFFICE-DPA")

    signed(line(DAY1 + timedelta(days=1, hours=0), title="Noon report day 2", steering_test=fv("Satisfactory")))
    return ids


@pytest.fixture
def orb(logbook: Logbook, snapshot, chief_engineer):
    def entry(code: str, at: datetime, remarks: str = "", **fields: FieldValue) -> LogEntry:
        return MARPOL_CODES.get(Book.ORB_PART_I, code).draft(
            entry_id=uuid4(),
            vessel_imo=IMO,
            occurred_at=at,
            author_id="CE-KAYA",
            nmea_snapshot=snapshot,
            fields=fields,
            remarks=remarks,
        )

    def signed(e: LogEntry) -> LogEntry:
        logbook.create(e, "CE-KAYA")
        logbook.approve(e.entry_id, chief_engineer)
        logbook.sign(e.entry_id, chief_engineer)
        return e

    inventory = signed(
        entry("C11", DAY1, tank=fv("Sludge tank 12P"), capacity_m3=fv(12.0, "m3"), retained_m3=fv(5.2, "m3"))
    )
    signed(
        entry(
            "C12.3",
            DAY1 + timedelta(hours=8),
            from_tanks=fv("Sludge tank 12P"),
            quantity_m3=fv(1.5, "m3"),
            retained_m3=fv(3.7, "m3"),
            operation_h=fv(4.0, "h"),
        )
    )
    signed(
        entry(
            "D15.1",
            DAY1 + timedelta(hours=10),
            quantity_m3=fv(3.0, "m3"),
            from_tank=fv("Bilge holding tank"),
            start_time=fv("2026-10-07T10:00:00+00:00"),
            stop_time=fv("2026-10-07T11:30:00+00:00"),
            start_position=fv("40°10.0'N 027°30.0'E"),
            end_position=fv("40°05.0'N 027°10.0'E"),
        )
    )
    signed(entry("I", DAY1 + timedelta(hours=12), remarks="15 ppm alarm tested, satisfactory"))
    logbook.correct(inventory.entry_id, "fields.retained_m3", 5.4, "Sounding re-taken at 0030", "CE-KAYA")
    logbook.sign(inventory.entry_id, chief_engineer)

    unsigned = entry(
        "C11.4",
        DAY1 + timedelta(hours=13),
        tank=fv("Sludge tank 12P"),
        collected_m3=fv(0.2, "m3"),
        source=fv("Purifier drain tank"),
    )
    unsigned = unsigned.model_copy(update={"remarks": "NOT SIGNED YET"})
    logbook.create(unsigned, "CE-KAYA")
    logbook.approve(unsigned.entry_id, chief_engineer)  # approved, never signed
    return inventory.entry_id


def deck_request(end: date = date(2026, 10, 8), **kw) -> ReportRequest:
    return ReportRequest(vessel_imo=IMO, book=Book.DECK, start=date(2026, 10, 7), end=end, **kw)


def orb_request(**kw) -> ReportRequest:
    return ReportRequest(vessel_imo=IMO, book=Book.ORB_PART_I, start=date(2026, 10, 7), end=date(2026, 10, 7), **kw)


def render(store, request, **kw):
    return render_report(store.read_all(), request, SHIP, VERIFY, master=MASTER, exported_at=EXPORTED, **kw)


# --- what is on record ------------------------------------------------------------


def test_unsigned_and_dismissed_drafts_are_not_printed_only_counted(store, deck):
    report = render(store, deck_request())
    text = "\n".join(text_of(report.pdf))
    assert "UNSIGNED DRAFT LINE" not in text
    assert "DISMISSED DRAFT LINE" not in text
    ex = report.data.excluded
    assert (ex.unsigned_drafts, ex.dismissed_drafts, ex.corrections_awaiting_signature) == (1, 1, 1)
    assert "1 unsigned draft(s), 1 dismissed draft(s), 1 correction(s) awaiting signature" in flat(text)


def test_approved_but_unsigned_orb_line_is_not_a_record(store, orb):
    report = render(store, orb_request())
    assert "NOT SIGNED YET" not in "\n".join(text_of(report.pdf))
    assert report.data.excluded.unsigned_drafts == 1
    assert [str(ln.entry_code.value) for ln in report.data.lines] == ["C11", "C12.3", "D15.1", "I"]


def test_correction_awaiting_signature_keeps_the_signed_revision(store, deck):
    data = seal_pages(store.read_all(), deck_request()).data
    line = next(ln for ln in data.lines if ln.entry_id == deck[5])
    assert line.correction_awaiting_signature and line.remarks.value == "" and line.revision == 1
    assert "awaits signature and is not shown" in flat("\n".join(text_of(render(store, deck_request()).pdf)))


# --- amended values ---------------------------------------------------------------


def test_amended_value_is_struck_through_with_reason(store, deck):
    report = render(store, deck_request())
    line = next(ln for ln in report.data.lines if ln.entry_id == deck[4])
    speed = line.field("speed_kn")
    assert (speed.value, speed.struck, speed.markers) == (12.1, (11.4,), (1,))
    assert speed.source is None  # a corrected value is the officer's, no longer the sensor's
    assert value_html(speed).startswith("<strike>11.4 kn</strike> 12.1 kn<super>1</super>")
    a = line.amendments[0]
    assert (a.original, a.amended, a.revision, a.author_id) == (11.4, 12.1, 2, "2O-ALTUN")
    assert [s.revision for s in line.signatures] == [1, 2]

    text = flat("\n".join(text_of(report.pdf)))
    assert "Reason: Log speed read instead of GPS speed" in text
    assert "11.4 12.1" in text  # the old value stays legible beside the new one
    assert "speed kn was 11.4 kn, now 12.1 kn" in text


def test_orb_correction_prints_old_and_new_quantity(store, orb):
    report = render(store, orb_request())
    text = flat(text_of(report.pdf)[0])
    # Circ.736/Rev.2: wrong entry struck, dated and signed, the corrected entry following.
    assert (
        "11.3 Total quantity of retention: 5.2 m³ Struck 07-OCT-2026 04:10 by CE-KAYA,"
        " signed M. Kaya (Chief Engineer) 07-OCT-2026, rev 2. Reason: Sounding re-taken at 0030"
        " Total quantity of retention: 5.4 m³"
    ) in text
    assert "Re-signed: M. Kaya, Chief Engineer" in text


def test_office_note_is_shown_apart_from_the_ship_record(store, deck):
    report = render(store, deck_request())
    line = next(ln for ln in report.data.lines if ln.entry_id == deck[9])
    assert line.field("weather").value == "bc"  # ship value stays
    assert line.office_notes[0].proposed == "o"
    assert "Office note, not part of the ship record" in flat("\n".join(text_of(report.pdf)))


# --- seals, QR and verification -----------------------------------------------------


def test_every_page_carries_its_seal_and_verification_link(store, deck):
    report = render(store, deck_request())
    pages = text_of(report.pdf)
    assert len(pages) == len(report.seals) >= 3
    assert len(set(report.seals)) == len(report.seals)
    for n, (page, seal, url) in enumerate(zip(pages, report.seals, report.urls, strict=True), start=1):
        compact = page.replace("\n", "").replace(" ", "")
        assert seal in compact
        assert f"Page {n} of {len(pages)}" in page
        assert url.startswith(f"{VERIFY}/v1/vessels/{IMO}/reports/verify?book=deck&")
        assert f"through={report.data.through.sequence}" in url and f"page={n}" in url and f"seal={seal}" in url
    reader = pypdf.PdfReader(io.BytesIO(report.pdf))
    assert reader.metadata.keywords.split() == report.seals


def test_seals_verify_against_the_office_mirror(store, deck, tmp_path, logbook, second_officer):
    report = render(store, deck_request())
    mirror = OfficeVessel(tmp_path / "office", IMO)
    events = list(store.read_all())
    for i in range(0, len(events), 100):
        mirror.receive(
            PushBatch(
                after=ChainHead(sequence=i, hash=events[i - 1].hash) if i else ChainHead.genesis(),
                events=tuple(events[i : i + 100]),
            )
        )

    req = deck_request(through_sequence=report.data.through.sequence)
    for n, seal in enumerate(report.seals, start=1):
        assert verify_page(mirror.iter_ship_events(), req, n, seal)
    assert not verify_page(mirror.iter_ship_events(), req, 1, report.seals[1])
    assert not verify_page(mirror.iter_ship_events(), req, 99, report.seals[0])

    # The ship keeps writing; the printed export still verifies at its chain point.
    logbook.correct(deck[0], "remarks", "Late remark", "Added on handover", "2O-ALTUN")
    assert verify_page(store.read_all(), req, 1, report.seals[0])
    assert render(store, deck_request()).seals[0] != report.seals[0]
    mirror.close()


def test_verification_needs_the_printed_chain_point(store, deck):
    with pytest.raises(ExportError):
        verify_page(store.read_all(), deck_request(), 1, "0" * 64)


def test_broken_chain_is_never_exported(store, deck):
    events = list(store.read_all())
    victim = events[3]
    entry = victim.payload.entry.model_copy(update={"title": "Edited behind the chain's back"})
    payload = {"event_type": "LogCreated", "entry": entry.model_dump(mode="json")}
    events[3] = EventEnvelope.model_validate({**victim.model_dump(mode="json"), "payload": payload})
    with pytest.raises(ChainError):
        render_report(events, deck_request(), SHIP, VERIFY)


def test_export_is_reproducible(store, orb):
    assert render(store, orb_request()).pdf == render(store, orb_request()).pdf


# --- layout -------------------------------------------------------------------------


def test_deck_log_starts_each_day_on_a_new_page_in_landscape(store, deck):
    report = render(store, deck_request())
    pages = text_of(report.pdf)
    reader = pypdf.PdfReader(io.BytesIO(report.pdf))
    assert all(float(p.mediabox.width) > float(p.mediabox.height) for p in reader.pages)
    assert "Thursday 08 October 2026" in pages[-1] and "Noon report day 2" in pages[-1]
    assert all("Noon report day 2" not in p for p in pages[:-1])
    assert all("Wednesday 07 October 2026" in p for p in pages[:-1])


def test_deck_signature_block_on_every_page_lists_watch_officers(store, deck):
    pages = [flat(p) for p in text_of(render(store, deck_request()).pdf)]
    for p in pages:
        assert "Officer of the watch (signed electronically)" in p
        assert "Master: Oğuz Şahin" in p
    assert any("İ. Yılmaz (Third Officer)" in p for p in pages)


def test_orb_page_is_portrait_with_master_signature_block(store, orb):
    report = render(store, orb_request())
    reader = pypdf.PdfReader(io.BytesIO(report.pdf))
    assert all(float(p.mediabox.height) > float(p.mediabox.width) for p in reader.pages)
    text = flat(text_of(report.pdf)[0])
    assert "Signature of master" in text and "Name Oğuz Şahin" in text
    assert "Officers in charge who signed on this page: M. Kaya (Chief Engineer)" in text
    for label in ("Date", "Code (letter)", "Item (number)", "Record of operations / signature of officer in charge"):
        assert label in text
    assert "15 ppm alarm tested, satisfactory" in text


def test_orb_prints_each_item_number_with_its_label(store, orb):
    text = flat(text_of(render(store, orb_request()).pdf)[0])
    for item, label in (
        ("11.1", "Identity of tank"),
        ("11.2", "Capacity of tank"),
        ("12.3", "Total time of incinerator operation"),
        ("15.1", "Position at start"),
    ):
        assert f"{item} {label}" in text, item
    assert "Start: 10:00" in text and "Stop: 11:30" in text
    assert "Start: 10:00; Stop" not in text  # every field on its own line


def test_sensor_values_carry_their_source_tag(store, deck):
    text = flat(text_of(render(store, deck_request()).pdf)[0])
    assert "272°[N]" in text.replace(" ", "")
    assert "40°58.3'N" in text


def test_empty_period_is_one_sealed_page(store, deck):
    request = ReportRequest(vessel_imo=IMO, book=Book.DECK, start=date(2026, 11, 1), end=date(2026, 11, 2))
    report = render(store, request)
    assert len(report.seals) == 1
    assert "No signed entries in this period." in text_of(report.pdf)[0]


def test_ship_time_zone_moves_the_day_boundary(store, deck):
    utc = seal_pages(store.read_all(), deck_request(end=date(2026, 10, 7))).data
    ship_time = seal_pages(store.read_all(), deck_request(end=date(2026, 10, 7), utc_offset_min=180)).data
    assert len(utc.lines) == 24
    assert len(ship_time.lines) == 21  # 21:00 UTC onwards is the next day at UTC+3
    assert deck_request(utc_offset_min=180).tz_label == "UTC+3"


def test_no_approval_claims_in_the_export(store, orb):
    text = flat("\n".join(text_of(render(store, orb_request()).pdf))).lower()
    for claim in ("class approved", "flag approved", "type approved", "replaces paper"):
        assert claim not in text


def test_books_without_a_layout_are_refused(store):
    request = ReportRequest(vessel_imo=IMO, book=Book.ANNEX_VI, start=date(2026, 10, 7), end=date(2026, 10, 7))
    with pytest.raises(ExportError, match="no inspector layout"):
        render(store, request)


def test_deck_layout_columns_fill_the_page_width():
    layout = DeckLogLayout()
    assert sum(layout.col_widths) == pytest.approx(layout.width)


# --- public verification endpoint ----------------------------------------------------


@pytest.fixture
def office_client(tmp_path, store):
    from fastapi.testclient import TestClient

    from pelorus_core.sync.office import RateLimiter, create_app

    app = create_app(
        tmp_path / "office", {IMO: "ship-token"}, "office-token", verify_limiter=RateLimiter(per_client=8, overall=50)
    )
    with TestClient(app) as client:

        def push():
            events = list(store.read_all())
            head = client.get(f"/v1/vessels/{IMO}/ship-chain/head", headers={"Authorization": "Bearer ship-token"})
            after = head.json()["sequence"]
            for i in range(after, len(events), 100):
                prev = {"sequence": i, "hash": events[i - 1].hash} if i else ChainHead.genesis().model_dump()
                batch = {"after": prev, "events": [e.model_dump(mode="json") for e in events[i : i + 100]]}
                r = client.post(
                    f"/v1/vessels/{IMO}/ship-chain", json=batch, headers={"Authorization": "Bearer ship-token"}
                )
                assert r.status_code == 200, r.text

        client.push = push
        yield client


def verify_path(report, page: int, seal: str | None = None) -> str:
    url = report.urls[page - 1]
    path = url[len(VERIFY) :]
    return path if seal is None else path.replace(f"seal={report.seals[page - 1]}", f"seal={seal}")


def test_public_verify_page_matches_without_a_token_and_shows_no_content(store, orb, office_client):
    report = render(store, orb_request())
    office_client.push()
    r = office_client.get(verify_path(report, 1))
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    body = r.json()
    assert body["result"] == "match" and body["pages"] == 1
    assert (body["vessel_imo"], body["book"], body["start"], body["page"]) == (IMO, "orb_part_i", "2026-10-07", 1)
    for leak in ("Kaya", "Sludge", "40°", "CE-KAYA", "m3"):
        assert leak not in r.text

    html = office_client.get(verify_path(report, 1), headers={"Accept": "text/html"})
    assert "Seal verified" in html.text and "Kaya" not in html.text


def test_public_verify_page_reports_a_wrong_seal(store, orb, office_client):
    report = render(store, orb_request())
    office_client.push()
    assert office_client.get(verify_path(report, 1, "f" * 64)).json()["result"] == "no_match"


def test_public_verify_page_is_unverifiable_before_the_office_has_the_chain(store, orb, office_client):
    report = render(store, orb_request())
    body = office_client.get(verify_path(report, 1)).json()
    assert body["result"] == "unverifiable" and "not received" in body["reason"]


def test_public_verify_page_is_rate_limited(store, orb, office_client):
    report = render(store, orb_request())
    codes = [office_client.get(verify_path(report, 1)).status_code for _ in range(10)]
    assert codes[:8] == [200] * 8 and codes[8:] == [429, 429]


def test_public_verify_rejects_unknown_vessels_and_bad_seals(store, orb, office_client):
    report = render(store, orb_request())
    assert office_client.get(verify_path(report, 1).replace(IMO, "1234567")).status_code == 404
    assert office_client.get(verify_path(report, 1, "not-a-seal")).status_code == 422


def test_check_page_is_unverifiable_when_the_chain_copy_is_broken(store, deck):
    from pelorus_core.reports.verify import check_page

    events = list(store.read_all())
    victim = events[0]
    entry = victim.payload.entry.model_copy(update={"title": "Edited"})
    payload = {"event_type": "LogCreated", "entry": entry.model_dump(mode="json")}
    events[0] = EventEnvelope.model_validate({**victim.model_dump(mode="json"), "payload": payload})
    req = deck_request(through_sequence=len(events))
    result = check_page(events, len(events), req, 1, "0" * 64)
    assert result.result == "unverifiable" and "hash check" in result.reason
