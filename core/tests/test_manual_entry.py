# ruff: noqa: F811  (fixtures imported from test_ship_app are used as arguments)
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError

from pelorus_core.events import PageCountersigned
from pelorus_core.logcodes import LOG_CODES, log_code_table
from pelorus_core.marpol import EntryTemplate, FieldKind, FieldSpec
from pelorus_core.models import Book, Rank, SignerRole
from pelorus_core.validation import IssueCode, ValidationService

from .test_auth import CHIEF, MASTER, OOW
from .test_countersign import countersign, page
from .test_ship_app import approve, client, draft, services, sign  # noqa: F401


@pytest.fixture
def nav(services, snapshot):
    services.snapshot_provider = lambda: snapshot
    return snapshot


def submit(client, book: str, code: str, officer: str = OOW.user_id, request_id=None, **body):
    return client.post(
        "/v1/entries/manual",
        json={
            "book": book,
            "entry_code": code,
            "officer_id": officer,
            "request_id": str(request_id or uuid4()),
            **body,
        },
    )


def issues(client, entry_id: str) -> list[tuple[str, str | None]]:
    r = client.post(f"/v1/entries/{entry_id}/validate")
    assert r.status_code == 200, r.text
    return [(i["code"], i.get("field")) for i in r.json()["issues"]]


# --- the form ------------------------------------------------------------------------


def test_form_lists_the_codes_of_each_book(client):
    deck = client.get("/v1/log-codes", params={"book": "deck"}).json()
    assert [c["entry_code"] for c in deck] == [t.entry_code for t in LOG_CODES.for_book(Book.DECK)]
    assert {
        "HOURLY_POS",
        "WATCH_HANDOVER",
        "ANCHORING",
        "POB",
        "PILOT_AWAY",
        "TUG_OPS",
        "BERTHING",
        "CANAL_TRANSIT",
        "DRILL",
        "SAFETY_TEST",
        "INCIDENT",
        "INSPECTION",
        "ECDIS_SETTINGS",
    } <= {c["entry_code"] for c in deck}
    engine = client.get("/v1/log-codes", params={"book": "engine"}).json()
    assert [c["entry_code"] for c in engine] == [
        "ER_WATCH_HANDOVER",
        "ME_OPS",
        "AE_OPS",
        "FO_CHANGEOVER",
        "MARPOL_REF",
        "ER_TESTS_DRILLS",
    ]
    assert all("not an IMO code" in c["source"] for c in deck + engine)
    fo = next(c for c in engine if c["entry_code"] == "FO_CHANGEOVER")
    fields = {f["name"]: f for f in fo["fields"]}
    assert fields["sulphur_pct"]["required"] and fields["sulphur_pct"]["unit"] == "% m/m"
    assert fields["to_fuel"]["kind"] == "choice" and "VLSFO" in fields["to_fuel"]["choices"]
    assert fields["latitude"]["nmea"] == "latitude"
    assert client.get("/v1/log-codes", params={"book": "annex_vi"}).status_code == 200
    assert client.get("/v1/log-codes", params={"book": "orb_part_i"}).status_code == 200


def test_log_code_table_is_for_the_free_code_books_only():
    orb = EntryTemplate(book=Book.ORB_PART_I, entry_code="X", title="X", source="s")
    with pytest.raises(ValueError, match="deck, engine, compass, radar and GMDSS"):
        log_code_table([orb])
    bad = EntryTemplate(
        book=Book.DECK,
        entry_code="X",
        title="X",
        source="s",
        fields={"t": FieldSpec(label="t", kind=FieldKind.NUMBER, unit="°C", nmea="water_temp")},
    )
    with pytest.raises(ValueError, match="nmea must be one of"):
        log_code_table([bad])


# --- drafts --------------------------------------------------------------------------


def test_empty_nmea_fields_come_from_the_snapshot_and_typed_values_win(nav, client):
    r = submit(client, "deck", "HOURLY_POS", fields={"course_deg": 268, "sea": "Slight", "air_temp_c": -2.5})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "pending"
    f = body["current"]["fields"]
    assert f["course_deg"] == {"value": 268, "unit": "deg", "source": "officer", "source_ref": None}
    assert f["latitude"]["value"] == nav.latitude and f["latitude"]["source"] == "nmea0183"
    assert f["speed_kn"]["value"] == nav.sog_kn and f["speed_kn"]["unit"] == "kn"
    assert f["air_temp_c"]["value"] == -2.5  # signed number
    assert body["current"]["origin_ref"]["kind"] == "manual"
    assert body["current"]["title"] == "Hourly position and weather"
    assert issues(client, body["current"]["entry_id"]) == []


def test_without_a_fix_the_position_is_left_empty_and_blocks_approval(client):
    r = submit(client, "deck", "HOURLY_POS", fields={"course_deg": 268, "speed_kn": 11})
    assert r.status_code == 201
    entry = r.json()["current"]
    assert entry["fields"]["latitude"]["value"] is None
    assert entry["fields"]["latitude"]["source_ref"].startswith("unavailable:")
    assert ("missing_item", "latitude") in issues(client, entry["entry_id"])
    assert approve(client, entry["entry_id"]).status_code == 422


def test_same_request_id_returns_the_same_draft(nav, client):
    rid = uuid4()
    first = submit(client, "deck", "WATCH_HANDOVER", request_id=rid, fields={"taken_over_by": "C/O"})
    again = submit(client, "deck", "WATCH_HANDOVER", request_id=rid, fields={"taken_over_by": "C/O"})
    assert (first.status_code, again.status_code) == (201, 200)
    assert first.json()["current"]["entry_id"] == again.json()["current"]["entry_id"]
    other = submit(client, "deck", "HOURLY_POS", request_id=rid)
    assert other.status_code == 409 and other.json()["detail"]["error"] == "idempotency_conflict"


def test_refusals(nav, client):
    r = submit(client, "deck", "NO_SUCH_CODE")
    assert r.status_code == 404 and r.json()["detail"]["error"] == "unknown_code"
    r = submit(client, "deck", "HOURLY_POS", fields={"made_up": 1})
    assert r.status_code == 422 and "made_up: not a field" in r.json()["detail"]["message"]
    r = submit(client, "deck", "HOURLY_POS", fields={"course_deg": "west"})
    assert r.status_code == 422 and "expected a number" in r.json()["detail"]["message"]
    r = submit(client, "deck", "HOURLY_POS", fields={"latitude": 95})
    assert r.status_code == 422 and "at most 90" in r.json()["detail"]["message"]
    r = submit(client, "deck", "HOURLY_POS", fields={"longitude": -181})
    assert r.status_code == 422 and "at least -180" in r.json()["detail"]["message"]
    r = submit(client, "deck", "HOURLY_POS", officer=CHIEF.user_id)
    assert r.status_code == 403 and r.json()["detail"]["error"] == "not_authorized"
    r = submit(client, "deck", "HOURLY_POS", officer="NOBODY")
    assert r.status_code == 404 and r.json()["detail"]["error"] == "unknown_user"


def test_anchoring_needs_cable_and_depth_once_the_anchor_is_down(nav, client):
    r = submit(client, "deck", "ANCHORING", fields={"operation": "Let go", "anchor": "Starboard"})
    entry_id = r.json()["current"]["entry_id"]
    assert len(issues(client, entry_id)) == 2  # shackles; depth (no echo sounder in the snapshot)
    r = submit(
        client, "deck", "ANCHORING", fields={"operation": "Let go", "anchor": "Port", "shackles": 6, "depth_m": 32}
    )
    assert issues(client, r.json()["current"]["entry_id"]) == []
    r = submit(client, "deck", "ANCHORING", fields={"operation": "Anchor aweigh", "anchor": "Port"})
    assert issues(client, r.json()["current"]["entry_id"]) == []


def deck(client, code: str, **fields):
    r = submit(client, "deck", code, fields=fields)
    assert r.status_code == 201, r.text
    return r.json()["current"]["entry_id"]


def test_every_default_code_opens_a_draft_that_passes_when_complete(nav, client):
    # Fill every field of every deck and engine code from its own definition, then approve nothing:
    # the draft must open and validate clean.
    for book, officer in (("deck", OOW.user_id), ("engine", CHIEF.user_id)):
        for code in client.get("/v1/log-codes", params={"book": book}).json():
            fields = {}
            for f in code["fields"]:
                if f["nmea"]:
                    continue
                if f["kind"] == "choice":
                    fields[f["name"]] = f["choices"][0]
                elif f["kind"] in ("quantity", "number"):
                    fields[f["name"]] = f["minimum"] if f["minimum"] is not None else 1
                elif f["kind"] == "flag":
                    fields[f["name"]] = True
                elif f["kind"] == "time":
                    fields[f["name"]] = "2026-10-07T04:00:00+00:00"
                else:
                    fields[f["name"]] = "x"
            who = CHIEF.user_id if code["author_roles"] else officer  # engineers enter the bunkering line
            r = submit(client, book, code["entry_code"], officer=who, fields=fields, remarks="x")
            assert r.status_code == 201, (code["entry_code"], r.text)
            entry_id = r.json()["current"]["entry_id"]
            found = client.post(f"/v1/entries/{entry_id}/validate").json()["issues"]
            # Only the operation rules that fire on the first choice (e.g. ECA entry on a high sulphur fuel).
            assert [i for i in found if i["code"] != "operation_rule"] == [], (code["entry_code"], found)


def test_quick_event_pob_keeps_approving_and_takes_the_pilot_name(nav, client):

    r = client.post(
        "/v1/entries", json={"quick_event": "PILOT_ON_BOARD", "officer_id": OOW.user_id, "request_id": str(uuid4())}
    )
    assert r.status_code == 201, r.text
    entry_id = r.json()["current"]["entry_id"]
    assert issues(client, entry_id) == []
    assert approve(client, entry_id).status_code == 200
    named = deck(client, "POB", pilot_name="Capt. Lindqvist", pilot_station="Pilot station E")
    assert issues(client, named) == []


def test_deck_rules(nav, client):
    drill = deck(
        client, "DRILL", drill_type="Abandon ship", duration_min=40, participants="Muster list B", result="Satisfactory"
    )
    assert issues(client, drill) == [("operation_rule", None)]  # boat_lowered not answered
    ok = deck(
        client, "DRILL", drill_type="Abandon ship", duration_min=40, participants="B", result="OK", boat_lowered=False
    )
    assert issues(client, ok) == []
    failed = deck(client, "SAFETY_TEST", kind="Fire detection and alarm test", result="Zone 4 detector failed")
    assert issues(client, failed) == [("operation_rule", None)]
    passed = deck(client, "SAFETY_TEST", kind="Fire detection and alarm test", result="All zones OK")
    assert issues(client, passed) == []
    same = deck(client, "TIME_ZONE_CHANGE", from_offset_h=2, to_offset_h=2)
    assert issues(client, same) == [("operation_rule", None)]
    # An incident needs remarks.
    bare = deck(client, "INCIDENT", incident_type="Near miss")
    assert issues(client, bare) == [("missing_item", "remarks")]
    r = submit(
        client,
        "deck",
        "INCIDENT",
        fields={"incident_type": "Near miss"},
        remarks="Fishing vessel crossed ahead at 0.3 nm",
    )
    assert issues(client, r.json()["current"]["entry_id"]) == []


def test_engine_tests_and_aux_engine_rules(nav, client):
    ae = engine(client, "AE_OPS", generator="A/E No.2", operation="Running", ae_running_h=1200)
    assert issues(client, ae) == [("operation_rule", None)]
    drill = engine(client, "ER_TESTS_DRILLS", kind="Drill")
    assert len(issues(client, drill)) == 2  # subject and participants
    test = engine(client, "ER_TESTS_DRILLS", kind="Emergency generator test", result="On load 20 min, OK")
    assert issues(client, test) == []
    untested = engine(client, "ER_TESTS_DRILLS", kind="Fire alarm test")
    assert issues(client, untested) == [("operation_rule", None)]


def test_free_deck_codes_are_not_checked_against_the_table(client, draft):
    entry_id = draft()  # code HOURLY_POSITION (free), field "course"
    assert issues(client, entry_id) == []


# --- EngineLogValidator ----------------------------------------------------------------


def engine(client, code: str, **fields):
    r = submit(client, "engine", code, officer=CHIEF.user_id, fields=fields)
    assert r.status_code == 201, r.text
    return r.json()["current"]["entry_id"]


FO = {"from_fuel": "VLSFO", "to_fuel": "MGO", "sulphur_pct": 0.08, "reason": "ECA entry", "eca": "North Sea"}


def test_fuel_changeover_needs_fuel_and_sulphur(nav, client):
    entry_id = engine(client, "FO_CHANGEOVER", from_fuel="VLSFO", reason="ECA entry")
    found = issues(client, entry_id)
    assert ("missing_item", "to_fuel") in found and ("missing_item", "sulphur_pct") in found
    r = approve(client, entry_id, CHIEF.user_id)
    assert r.status_code == 422 and r.json()["detail"]["error"] == "validation_failed"

    ok = engine(client, "FO_CHANGEOVER", **FO)
    assert issues(client, ok) == []
    assert approve(client, ok, CHIEF.user_id).status_code == 200


def test_eca_entry_on_high_sulphur_fuel_is_refused_unless_egcs(nav, client):
    high = engine(client, "FO_CHANGEOVER", **{**FO, "to_fuel": "VLSFO", "from_fuel": "HFO", "sulphur_pct": 0.48})
    r = client.post(f"/v1/entries/{high}/validate").json()
    assert [i["code"] for i in r["issues"]] == ["operation_rule"]
    assert "ECA limit of 0.1% m/m" in r["issues"][0]["message"]
    scrubber = engine(
        client,
        "FO_CHANGEOVER",
        **{**FO, "to_fuel": "HFO", "from_fuel": "VLSFO", "sulphur_pct": 2.5, "egcs_in_use": True},
    )
    assert issues(client, scrubber) == []
    same = engine(client, "FO_CHANGEOVER", **{**FO, "from_fuel": "MGO"})
    assert issues(client, same) == [("operation_rule", None)]


def test_engine_operation_rules(nav, client):
    running = engine(client, "ME_OPS", operation="Running", me_running_h=41250.5, me_rpm=92)
    assert {m for _, m in issues(client, running)} == {None}  # the operation rule
    assert len(issues(client, running)) == 3  # load, LO pressure, LO temperature
    astern = engine(client, "ME_OPS", operation="Start", me_running_h=41250.5, me_rpm=-40)
    assert issues(client, astern) == []

    wrong_book = engine(client, "MARPOL_REF", operation="Bunkering", record_book="Annex VI record")
    msg = client.post(f"/v1/entries/{wrong_book}/validate").json()["issues"][0]["message"]
    assert msg == "Bunkering is recorded in the Oil Record Book Part I, not the Annex VI record"


def test_validator_alone(logbook, snapshot, clock):
    clock.now = datetime(2026, 10, 7, 12, 0, tzinfo=UTC)
    tpl = LOG_CODES.get(Book.ENGINE, "ER_WATCH_HANDOVER")
    e = tpl.draft(uuid4(), logbook.vessel_imo, clock.now - timedelta(hours=1), CHIEF.user_id, snapshot)
    logbook.create(e, CHIEF.user_id)
    report = ValidationService(logbook).check(e.entry_id)
    assert {i.field for i in report.issues if i.code is IssueCode.MISSING_ITEM} == {"duty_engineer", "er_mode"}


# --- chief engineer's countersignature ---------------------------------------------------


def signed_engine(nav, client) -> str:
    entry_id = engine(client, "ER_WATCH_HANDOVER", duty_engineer="2/E Yilmaz", er_mode="Sea")
    assert approve(client, entry_id, CHIEF.user_id).status_code == 200
    assert sign(client, entry_id, CHIEF.user_id).status_code == 200
    return entry_id


def test_chief_engineer_countersigns_the_engine_log(nav, client, draft):
    signed_engine(nav, client)
    day = nav.captured_at.date().isoformat()
    p = page(client, "engine", day)
    r = countersign(client, p, master=CHIEF.user_id)
    assert r.status_code == 200, r.text
    cs = r.json()["countersignatures"][-1]
    assert (
        cs["signer_role"] == "chief_engineer"
        and cs["master_id"] == CHIEF.user_id
        and cs["master_rank"] == "chief_engineer"
    )
    assert r.json()["countersigned"]


def test_chief_engineer_does_not_countersign_the_deck_log(client, draft):
    entry_id = draft()
    approve(client, entry_id)
    sign(client, entry_id)
    r = countersign(client, page(client), master=CHIEF.user_id)
    assert r.status_code == 403 and "only the master" in r.json()["detail"]["message"]


def test_master_still_countersigns_the_engine_log(nav, client):
    signed_engine(nav, client)
    p = page(client, "engine", nav.captured_at.date().isoformat())
    r = countersign(client, p, master=MASTER.user_id)
    assert r.status_code == 200 and r.json()["countersignatures"][-1]["signer_role"] == "master"


def test_event_refuses_a_chief_engineer_on_another_book():
    with pytest.raises(ValidationError, match="only the engine log"):
        PageCountersigned(
            book_type=Book.DECK,
            date=date(2026, 10, 7),
            master_id=CHIEF.user_id,
            master_name=CHIEF.name,
            master_rank=Rank.CHIEF_ENGINEER,
            signer_role=SignerRole.CHIEF_ENGINEER,
            signed_at=datetime(2026, 10, 7, 12, tzinfo=UTC),
            entries=({"entry_id": uuid4(), "revision": 1, "sign_hash": "a" * 64},),
            sign_hash="b" * 64,
        )


def test_vessel_status_is_a_deck_code(nav, client):
    codes = {c["entry_code"]: c for c in client.get("/v1/log-codes", params={"book": "deck"}).json()}
    status = {f["name"]: f for f in codes["VESSEL_STATUS"]["fields"]}["status"]
    assert status["required"] and "At sea" in status["choices"] and "Alongside" in status["choices"]
    bare = deck(client, "VESSEL_STATUS")
    assert ("missing_item", "status") in issues(client, bare)
    ok = deck(client, "VESSEL_STATUS", status="At anchor", place="Marmara anchorage")
    assert issues(client, ok) == []


def test_bunker_line_on_deck_is_times_only(nav, client):
    codes = {c["entry_code"]: c for c in client.get("/v1/log-codes", params={"book": "deck"}).json()}
    names = {f["name"] for f in codes["BUNKER_OPS"]["fields"]}
    assert "operation" in names and not {"quantity_m3", "quantity_t", "grade"} & names  # the amounts stay in ORB I
    bare = submit(client, "deck", "BUNKER_OPS", CHIEF.user_id, fields={})
    assert ("missing_item", "operation") in issues(client, bare.json()["current"]["entry_id"])
    assert codes["BUNKER_OPS"]["author_roles"] == ["duty_engineer", "chief_engineer"]
    assert codes["HOURLY_POS"]["author_roles"] == []
    r = submit(
        client,
        "deck",
        "BUNKER_OPS",
        CHIEF.user_id,
        fields={"operation": "Bunkering commenced", "supplier": "Barge Alpha"},
    )
    assert r.status_code == 201, r.text
    assert issues(client, r.json()["current"]["entry_id"]) == []


def test_bunker_line_is_entered_by_engineers_only(nav, client):
    fields = {"operation": "Bunkering commenced"}
    assert submit(client, "deck", "BUNKER_OPS", CHIEF.user_id, fields=fields).status_code == 201
    for who in (OOW, MASTER):
        r = submit(client, "deck", "BUNKER_OPS", who.user_id, fields=fields)
        assert r.status_code == 403 and r.json()["detail"]["error"] == "not_authorized", who
    # Other deck lines stay with the deck officers.
    assert submit(client, "deck", "VESSEL_STATUS", CHIEF.user_id, fields={"status": "At sea"}).status_code == 403


# --- missing values are flagged when the line is written, and can be filled in afterwards -------------


def test_missing_mandatory_value_is_listed_in_the_response_and_filled_in_later(client, services):
    from pelorus_core.models import NmeaSnapshot

    services.snapshot_provider = lambda: NmeaSnapshot.unavailable("no feed", captured_at=datetime.now(UTC))
    fields = {"latitude": 40.5, "longitude": 29.2, "course_deg": 90}
    r = submit(client, "deck", "HOURLY_POS", fields=fields)
    assert r.status_code == 201
    body = r.json()
    missing = [(i["code"], i["field"]) for i in body["validation"]["issues"] if i["severity"] == "error"]
    assert any(f and "speed_kn" in f for _, f in missing), missing
    eid = body["current"]["entry_id"]
    # Approval still refuses while it is missing (the #23 rule) ...
    assert approve(client, eid).status_code == 422
    # ... and the speed can be typed in on the pending draft afterwards.
    patch = client.patch(
        f"/v1/entries/{eid}/fields/speed_kn", json={"revision": 1, "officer_id": OOW.user_id, "value": 12.5}
    )
    assert patch.status_code == 200, patch.text
    assert patch.json()["current"]["fields"]["speed_kn"]["value"] == 12.5
    assert not any(f and "speed_kn" in f for _, f in issues(client, eid))
