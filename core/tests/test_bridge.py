import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from pelorus_core.bridge import (
    DEFAULT_RULES,
    BridgeConfig,
    CopyRule,
    EngineDeckBridge,
    FieldMap,
    Tank,
    TankKind,
    TankRegister,
)
from pelorus_core.bridge.api import create_router
from pelorus_core.hashing import verify_chain
from pelorus_core.logbook import Logbook, NotAuthorized
from pelorus_core.models import Book, FieldValue, LogEntry, Officer, Origin, OriginRef, Rank, SourceKind
from pelorus_core.projection import EntryStatus

from .conftest import IMO

TANKS = TankRegister(
    tanks=(
        Tank(tank_id="SLUDGE_P", name="Sludge tank (P)", kind=TankKind.SLUDGE, capacity_m3=12.5, iopp_item="3.1"),
        Tank(tank_id="SLUDGE_S", name="Sludge tank (S)", kind=TankKind.SLUDGE, capacity_m3=8.0, iopp_item="3.1"),
        Tank(tank_id="BILGE_HOLD", name="Bilge holding tank", kind=TankKind.BILGE_HOLDING, capacity_m3=20.0),
        Tank(tank_id="FO_SETT", name="FO settling tank", kind=TankKind.FUEL, capacity_m3=40.0),
    )
)


@pytest.fixture
def duty_engineer() -> Officer:
    return Officer(officer_id="2E-DEMIR", name="A. Demir", rank=Rank.SECOND_ENGINEER)


@pytest.fixture
def bridge(logbook) -> EngineDeckBridge:
    return EngineDeckBridge(logbook, BridgeConfig(rules=DEFAULT_RULES, tanks=TANKS))


@pytest.fixture
def engine_line(logbook, snapshot, duty_engineer):
    """Write an engine log line and approve it, as the duty engineer would."""

    def _write(code: str, approve: bool = True, **fields: tuple[object, str | None]) -> LogEntry:
        entry = LogEntry(
            entry_id=uuid4(),
            vessel_imo=IMO,
            book=Book.ENGINE,
            entry_code=code,
            title=code.replace("_", " ").title(),
            occurred_at=datetime(2026, 10, 7, 12, 0, tzinfo=UTC),
            fields={k: FieldValue(value=v, unit=u, source=SourceKind.OFFICER) for k, (v, u) in fields.items()},
            author_id=duty_engineer.officer_id,
            nmea_snapshot=snapshot,
        )
        logbook.create(entry, duty_engineer.officer_id)
        if approve:
            logbook.approve(entry.entry_id, duty_engineer)
        return entry

    return _write


NOON = {
    "me_rpm_avg": (84.2, "rpm"),
    "slip_pct": (6.1, "%"),
    "vlsfo_consumed_t": (28.4, "t"),
    "vlsfo_rob_t": (612.7, "t"),
    "fw_rob_t": (143.0, "t"),
    "jacket_cw_temp_c": (78.0, "C"),  # engine-room only, not in the deck line
}


def test_engine_noon_drafts_deck_line(bridge, engine_line, logbook):
    src = engine_line("NOON", **NOON)
    result = bridge.process()
    assert len(result.created) == 1 and result.issues == ()

    [pending] = [p for p in logbook.pending_queue() if p.current.book is Book.DECK]
    deck = pending.current
    assert deck.entry_id == result.created[0]
    assert deck.entry_code == "NOON_ENGINE"
    assert deck.occurred_at == src.occurred_at
    assert deck.nmea_snapshot == src.nmea_snapshot
    assert deck.author_id == "engine-deck-bridge"
    assert deck.origin_ref.kind == "engine_log"
    assert deck.origin_ref.source_entry_id == src.entry_id and deck.origin_ref.source_revision == 1
    assert set(deck.fields) == {"me_rpm_avg", "slip_pct", "vlsfo_consumed_t", "vlsfo_rob_t", "fw_rob_t"}
    rob = deck.fields["vlsfo_rob_t"]
    assert (rob.value, rob.unit, rob.source) == (612.7, "t", SourceKind.ENGINE_LOG)
    assert str(src.entry_id) in rob.source_ref and "rev 1" in rob.source_ref


def test_unapproved_engine_line_drafts_nothing(bridge, engine_line, logbook):
    engine_line("NOON", approve=False, **NOON)
    assert bridge.process().created == ()
    assert [p.current.book for p in logbook.pending_queue()] == [Book.ENGINE]


def test_other_engine_codes_and_books_are_ignored(bridge, engine_line, logbook, make_entry, second_officer):
    engine_line("ME_STARTED", me_rpm_avg=(30.0, "rpm"))
    deck = make_entry(Book.DECK, course=272)
    logbook.create(deck, second_officer.officer_id)
    logbook.approve(deck.entry_id, second_officer)
    assert bridge.process().created == ()


def test_deck_officer_approves_and_signs_the_draft(bridge, engine_line, logbook, second_officer, duty_engineer, store):
    engine_line("NOON", **NOON)
    [draft_id] = bridge.process().created
    with pytest.raises(NotAuthorized):
        logbook.sign(draft_id, duty_engineer)
    logbook.approve(draft_id, second_officer)
    signed = logbook.sign(draft_id, second_officer)
    assert signed.status is EntryStatus.SIGNED
    assert verify_chain(store.read_all()) == len(list(store.read_all()))


def test_each_approval_drafts_once(bridge, engine_line, logbook, store):
    engine_line("NOON", **NOON)
    assert len(bridge.process().created) == 1
    assert bridge.process().created == ()

    # A restart reads the log from the start; a second PC runs its own bridge.
    for again in (EngineDeckBridge(logbook, bridge.config), EngineDeckBridge(logbook, bridge.config)):
        assert again.process().created == ()
    assert len(store.stream_ids("LogCreated")) == 2


def test_dismissed_draft_is_not_drafted_again(bridge, engine_line, logbook, second_officer):
    engine_line("NOON", **NOON)
    [draft_id] = bridge.process().created
    logbook.dismiss(draft_id, second_officer, reason="Noon figures entered in the noon report line")
    assert EngineDeckBridge(logbook, bridge.config).process().created == ()
    assert logbook.state(draft_id).status is EntryStatus.DISMISSED


def test_wrong_unit_is_left_empty_with_the_reason(bridge, engine_line, logbook):
    engine_line("NOON", vlsfo_rob_t=(612700.0, "kg"), me_rpm_avg=(84.2, "rpm"))
    result = bridge.process()
    [issue] = result.issues
    assert "vlsfo_rob_t: unit must be 't'" in issue.problem
    deck = logbook.state(result.created[0]).current
    assert deck.fields["vlsfo_rob_t"].value is None
    assert "unit must be 't'" in deck.fields["vlsfo_rob_t"].source_ref
    assert deck.fields["me_rpm_avg"].value == 84.2


def test_weekly_soundings_draft_orb_inventory(bridge, engine_line, logbook, chief_engineer):
    src = engine_line(
        "WEEKLY_SOUNDINGS",
        SLUDGE_P=(4.3, "m3"),
        SLUDGE_S=(1.25, "m3"),
        BILGE_HOLD=(6.8, "m3"),
        FO_SETT=(31.0, "m3"),
    )
    result = bridge.process()
    assert result.issues == ()
    orb = [logbook.state(i).current for i in result.created]
    assert [e.book for e in orb] == [Book.ORB_PART_I] * 3

    c11 = {e.fields["tank"].value: e for e in orb if e.entry_code == "C11"}
    assert set(c11) == {"Sludge tank (P)", "Sludge tank (S)"}
    p = c11["Sludge tank (P)"]
    assert p.fields["capacity_m3"].value == 12.5 and p.fields["capacity_m3"].source is SourceKind.CONSTANT
    assert "IOPP Supplement 3.1" in p.fields["capacity_m3"].source_ref
    assert p.fields["retained_m3"].value == 4.3 and p.fields["retained_m3"].source is SourceKind.ENGINE_LOG
    assert p.origin_ref.source_entry_id == src.entry_id

    [code_i] = [e for e in orb if e.entry_code == "I"]
    assert "Bilge holding tank: 6.80 m3 of 20.00 m3" in code_i.remarks
    assert "2026-10-07 12:00 UTC" in code_i.remarks

    # The drafts pass the ORB code table: the chief engineer can approve and sign them.
    for e in orb:
        logbook.approve(e.entry_id, chief_engineer)
        logbook.sign(e.entry_id, chief_engineer)


def test_sounding_problems_are_reported_not_guessed(bridge, engine_line, logbook, chief_engineer):
    engine_line(
        "WEEKLY_SOUNDINGS",
        SLUDGE_P=(13.0, "m3"),  # more than the tank holds
        SLUDGE_S=(800.0, "l"),
        SLUDGE_X=(1.0, "m3"),  # not in the register
    )
    result = bridge.process()
    problems = sorted(i.problem for i in result.issues)
    assert problems == [
        "SLUDGE_P: 13.0 m3 is more than the tank holds (12.5 m3)",
        "SLUDGE_S: unit must be 'm3', got 'l'",
        "SLUDGE_X: not in the tank register",
    ]
    drafts = [logbook.state(i).current for i in result.created]
    assert [d.entry_code for d in drafts] == ["C11", "C11"]
    assert all(d.fields["retained_m3"].value is None for d in drafts)
    # An empty retained quantity cannot be approved until the engineer fills it in.
    with pytest.raises(ValueError, match="retained_m3: required"):
        logbook.approve(drafts[0].entry_id, chief_engineer)


def test_correction_after_signing_drafts_again_and_flags_the_old_draft(
    bridge, engine_line, logbook, duty_engineer, chief_engineer
):
    src = engine_line("NOON", **NOON)
    logbook.sign(src.entry_id, chief_engineer)
    [first] = bridge.process().created

    logbook.correct(src.entry_id, "fields.vlsfo_rob_t", 610.2, "Sounding table misread", duty_engineer.officer_id)
    assert bridge.process().created == ()  # a correction alone is not an approval
    [stale] = bridge.drafts()
    assert stale.stale and stale.source_current_revision == 2

    logbook.sign(src.entry_id, chief_engineer)
    [second] = bridge.process().created
    new = logbook.state(second).current
    assert new.fields["vlsfo_rob_t"].value == 610.2
    assert new.origin_ref.source_revision == 2
    assert f"supersedes {first}" in new.remarks
    assert logbook.state(first).status is EntryStatus.PENDING  # the officer dismisses it, not the bridge

    by_id = {d.entry_id: d for d in bridge.drafts()}
    assert by_id[first].stale and not by_id[second].stale


def test_since_skips_older_approvals(logbook, engine_line, clock):
    engine_line("NOON", **NOON)
    since = clock.now + timedelta(minutes=5)
    later = EngineDeckBridge(logbook, BridgeConfig(rules=DEFAULT_RULES, since=since))
    assert later.process().created == ()
    clock.now = since
    engine_line("NOON", **NOON)
    assert len(later.process().created) == 1


def test_bridge_runs_on_board_only(store, clock):
    office = Logbook(store, IMO, device_id="office", origin=Origin.OFFICE, clock=clock)
    with pytest.raises(NotAuthorized, match="on board"):
        EngineDeckBridge(office)


def test_custom_copy_rule(logbook, engine_line):
    rule = CopyRule(
        rule_id="engine_noon.cargo_heating",
        source_code="NOON",
        target_book=Book.DECK,
        target_code="CARGO_HEATING",
        target_title="Cargo heating",
        fields=(FieldMap(source="boiler_fo_t", target="heating_fo_t", unit="t"),),
    )
    bridge = EngineDeckBridge(logbook, BridgeConfig(rules=(*DEFAULT_RULES, rule)))
    engine_line("NOON", **NOON, boiler_fo_t=(2.1, "t"))
    created = [logbook.state(i).current for i in bridge.process().created]
    assert sorted(e.entry_code for e in created) == ["CARGO_HEATING", "NOON_ENGINE"]
    heating = next(e for e in created if e.entry_code == "CARGO_HEATING")
    assert heating.fields["heating_fo_t"].value == 2.1


def test_config_rejects_duplicates():
    with pytest.raises(ValueError, match="duplicate rule_id"):
        BridgeConfig(rules=(*DEFAULT_RULES, DEFAULT_RULES[0]))
    with pytest.raises(ValueError, match="duplicate tank_id"):
        TankRegister(tanks=(TANKS.tanks[0], TANKS.tanks[0]))


def test_run_loop_picks_up_new_approvals(bridge, engine_line, logbook):
    async def scenario():
        stop = asyncio.Event()
        task = asyncio.create_task(bridge.run(interval_s=0.01, stop=stop))
        await asyncio.to_thread(engine_line, "NOON", **NOON)
        for _ in range(200):
            if any(p.current.book is Book.DECK for p in logbook.pending_queue()):
                break
            await asyncio.sleep(0.01)
        stop.set()
        await task

    asyncio.run(scenario())
    assert [p.current.entry_code for p in logbook.pending_queue() if p.current.book is Book.DECK] == ["NOON_ENGINE"]


def test_api(bridge, engine_line, logbook, second_officer):
    app = FastAPI()
    app.include_router(create_router(bridge))
    client = TestClient(app)

    cfg = client.get("/engine-deck/config").json()
    assert [r["rule_id"] for r in cfg["rules"]] == ["engine_noon.deck_noon", "weekly_soundings.orb_inventory"]
    assert cfg["tanks"]["tanks"][0]["tank_id"] == "SLUDGE_P"

    engine_line("NOON", **NOON)
    engine_line("WEEKLY_SOUNDINGS", SLUDGE_P=(13.0, "m3"))
    r = client.post("/engine-deck/process")
    assert r.status_code == 200
    body = r.json()
    assert len(body["created"]) == 2 and body["cursor"] > 0
    assert body["issues"][0]["rule_id"] == "weekly_soundings.orb_inventory"

    drafts = client.get("/engine-deck/drafts", params={"status": "pending"}).json()
    assert sorted(d["entry_code"] for d in drafts) == ["C11", "NOON_ENGINE"]
    deck_id = next(d["entry_id"] for d in drafts if d["entry_code"] == "NOON_ENGINE")
    logbook.approve(UUID(deck_id), second_officer)
    assert [d["entry_code"] for d in client.get("/engine-deck/drafts", params={"status": "approved"}).json()] == [
        "NOON_ENGINE"
    ]
    assert client.get("/engine-deck/drafts", params={"stale": "true"}).json() == []
    assert len(client.get("/engine-deck/issues").json()) == 1


def test_origin_ref_without_source_keeps_its_old_shape():
    # Entries written before the bridge existed must hash exactly as before.
    assert OriginRef(kind="manual").model_dump(mode="json") == {
        "kind": "manual",
        "checklist_run_id": None,
        "checklist_template_id": None,
        "checklist_item_id": None,
    }
    ref = OriginRef(kind="engine_log", source_entry_id=uuid4(), source_revision=2)
    assert OriginRef.model_validate(ref.model_dump(mode="json")) == ref
