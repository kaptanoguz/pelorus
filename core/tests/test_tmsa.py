# ruff: noqa: F811  (fixtures imported from other test modules are used as arguments)
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from pelorus_core.hashing import verify_chain
from pelorus_core.models import Book, FieldValue, LogEntry, SourceKind
from pelorus_core.tmsa_models import (
    EVIDENCE_RULES,
    TMSA_ELEMENTS,
    Candidate,
    ManualTag,
    evaluate,
)

from .conftest import IMO
from .test_auth import MASTER, OOW, PINS
from .test_countersign import DAY
from .test_fleet import OFFICE, office, push  # noqa: F401
from .test_ship_app import approve, client, services, sign  # noqa: F401


@pytest.fixture
def record(logbook, snapshot, second_officer):
    """A signed entry with the given code and fields."""

    def _make(code: str, book: Book = Book.DECK, **fields: object) -> str:
        e = LogEntry(
            entry_id=uuid4(),
            vessel_imo=IMO,
            book=book,
            entry_code=code,
            title=code.replace("_", " ").title(),
            occurred_at=datetime(2026, 10, 7, 4, 0, tzinfo=UTC),
            fields={k: FieldValue(value=v, source=SourceKind.OFFICER) for k, v in fields.items()},
            author_id=OOW.user_id,
            nmea_snapshot=snapshot,
        )
        logbook.create(e, OOW.user_id)
        logbook.approve(e.entry_id, second_officer)
        logbook.sign(e.entry_id, second_officer)
        return str(e.entry_id)

    return _make


def tag(client, target_id, element=9, kind="entry", officer=OOW.user_id, pin=None, **extra):
    return client.post(
        "/v1/tmsa/tags",
        json={
            "target_kind": kind,
            "target_id": target_id,
            "element": element,
            "officer_id": officer,
            "pin": PINS[officer] if pin is None else pin,
            **extra,
        },
    )


def readiness(office, **params):
    q = {"from": DAY, "to": DAY, **params}
    return office.get(f"/v1/fleet/vessels/{IMO}/tmsa-readiness", params=q, headers=OFFICE)


# --- the mapping ------------------------------------------------------------------


def test_thirteen_elements_in_order_and_every_rule_points_at_one():
    assert [e.number for e in TMSA_ELEMENTS] == list(range(1, 14))
    assert {r.element for r in EVIDENCE_RULES} <= set(range(1, 14))
    assert TMSA_ELEMENTS[7].title == "Incident Reporting, Investigation and Analysis"


def test_rule_codes_exist_in_the_code_tables():
    from pelorus_core.logcodes import LOG_CODES

    known = {t.key for t in LOG_CODES}
    for r in EVIDENCE_RULES:
        for code in r.entry_codes:
            assert (r.books[0], code) in known, f"{r.rule_id}: {code}"


def _cand(code, book=Book.DECK, **fields):
    return Candidate(
        kind="entry",
        ref_id=uuid4(),
        title=code,
        occurred_at=datetime(2026, 10, 7, tzinfo=UTC),
        book=book,
        entry_code=code,
        fields={k: str(v) for k, v in fields.items()},
        signed_by="E. Altun",
    )


def test_coverage_counts_scored_rules_only():
    elements, overall = evaluate([_cand("WATCH_HANDOVER"), _cand("INCIDENT", incident_type="Near miss")], [])
    by = {e.number: e for e in elements}
    assert by[3].coverage_pct == 50  # deck handover yes, engine handover no
    assert by[8].coverage_pct is None and by[8].mapped_count == 1  # incidents are event-driven: not a gap
    assert by[2].coverage_pct is None and by[2].rules == ()
    assert overall is not None and 0 <= overall <= 100


def test_field_rules_split_drills_between_elements():
    elements, _ = evaluate([_cand("DRILL", drill_type="Security")], [])
    by = {e.number: e for e in elements}
    assert by[13].mapped_count == 1 and by[9].mapped_count == 1  # security drill: security and safety management
    assert by[11].mapped_count == 0  # not an emergency-response drill
    elements, _ = evaluate([_cand("DRILL", drill_type="Fire")], [])
    assert {e.number: e for e in elements}[11].coverage_pct == 100


def test_manual_tag_adds_evidence_but_not_coverage():
    c = _cand("VISIT", kind="Visitor / contractor")
    tag_ = ManualTag(
        tag_id=uuid4(), target_id=c.ref_id, element=2, note="", tagged_by_name="X", tagged_at=c.occurred_at
    )
    elements, _ = evaluate([c], [tag_])
    e2 = elements[1]
    assert e2.manual_count == 1 and e2.coverage_pct is None and e2.latest[0].via == "manual"


# --- tagging on board -----------------------------------------------------------------


def test_tag_is_its_own_event_and_leaves_the_entry_alone(client, logbook, record):
    entry_id = record("INCIDENT", incident_type="Near miss")
    before = [e.hash for e in logbook.store.read_stream(UUID(entry_id))]
    r = tag(client, entry_id, element=8, note="Near miss, chain of events in the log")
    assert r.status_code == 201, r.text
    t = r.json()
    assert (
        t["element"] == 8 and t["element_title"].startswith("Incident Reporting") and t["tagged_by_name"] == "E. Altun"
    )
    after = [e.hash for e in logbook.store.read_stream(UUID(entry_id))]
    assert before == after
    envs = list(logbook.store.read_all())
    assert verify_chain(envs) == len(envs) and envs[-1].payload.event_type == "TmsaTagged"
    assert [x["tag_id"] for x in client.get("/v1/tmsa/tags", params={"target_id": entry_id}).json()] == [t["tag_id"]]


def test_tag_needs_pin_known_target_and_a_real_element(client, record, logbook):
    entry_id = record("DRILL", drill_type="Fire")
    n = len(list(logbook.store.read_all()))
    assert tag(client, entry_id, pin="1111").status_code == 401
    assert tag(client, str(uuid4())).status_code == 404
    assert tag(client, entry_id, element=14).status_code == 422
    assert tag(client, entry_id, kind="order").status_code == 404  # an entry is not an order
    assert len(list(logbook.store.read_all())) == n


def test_same_record_and_element_twice_is_refused_other_element_is_fine(client, record):
    entry_id = record("DRILL", drill_type="Fire")
    assert tag(client, entry_id, element=11).status_code == 201
    r = tag(client, entry_id, element=11)
    assert r.status_code == 409 and r.json()["detail"]["error"] == "already_tagged"
    assert tag(client, entry_id, element=13).status_code == 201


def test_removed_tag_stays_on_the_chain(client, record, logbook):
    entry_id = record("DRILL", drill_type="Fire")
    tag_id = tag(client, entry_id, element=11).json()["tag_id"]
    r = client.post(
        f"/v1/tmsa/tags/{tag_id}/remove",
        json={"reason": "Wrong element", "officer_id": OOW.user_id, "pin": PINS[OOW.user_id]},
    )
    assert r.status_code == 204
    assert client.get("/v1/tmsa/tags").json() == []
    kinds = [e.payload.event_type for e in logbook.store.read_all()]
    assert kinds[-2:] == ["TmsaTagged", "TmsaTagRemoved"]
    r = client.post(
        f"/v1/tmsa/tags/{tag_id}/remove", json={"reason": "Again", "officer_id": OOW.user_id, "pin": PINS[OOW.user_id]}
    )
    assert r.status_code == 409 and r.json()["detail"]["error"] == "tag_removed"


def test_an_order_can_be_tagged_and_activity_names_its_target(client, logbook):
    order = client.post(
        "/v1/orders",
        json={
            "kind": "master_standing",
            "title": "Bridge Standing Orders",
            "text": "Call me if in doubt.",
            "master_id": MASTER.user_id,
            "pin": PINS[MASTER.user_id],
        },
    ).json()["order"]["order_id"]
    assert tag(client, order, element=1, kind="order").status_code == 201
    feed = client.get("/v1/activity").json()
    issued = next(a for a in feed if a["text"].startswith("Order issued"))
    assert issued["target_kind"] == "order" and issued["target_id"] == order


# --- office -----------------------------------------------------------------------------


def test_office_readiness_from_signed_records_and_tags(office, client, record, push):
    record("WATCH_HANDOVER")
    record("HOURLY_POS")
    drill = record("DRILL", drill_type="Security")
    record("INCIDENT", incident_type="Stowaway")
    assert tag(client, drill, element=13, note="Security drill, ISPS").status_code == 201
    push()

    r = readiness(office)
    assert r.status_code == 200, r.text
    body = r.json()
    assert "not a TMSA assessment" in body["disclaimer"]
    by = {e["number"]: e for e in body["elements"]}
    assert len(by) == 13 and by[3]["coverage_pct"] == 50 and by[5]["mapped_count"] == 1
    assert by[13]["mapped_count"] == 2 and by[13]["manual_count"] == 1
    assert {e["via"] for e in by[13]["latest"]} == {"mapping", "manual"}

    r = office.get(
        f"/v1/fleet/vessels/{IMO}/tmsa/elements/13/evidence", params={"from": DAY, "to": DAY}, headers=OFFICE
    )
    assert r.status_code == 200 and len(r.json()) == 3
    assert (
        office.get(
            f"/v1/fleet/vessels/{IMO}/tmsa/elements/14/evidence", params={"from": DAY, "to": DAY}, headers=OFFICE
        ).status_code
        == 404
    )


def test_unsigned_records_and_removed_tags_are_not_evidence(office, client, record, logbook, make_entry, push):
    e = make_entry(Book.DECK)
    logbook.create(e, OOW.user_id)  # a draft, never signed
    done = record("DRILL", drill_type="Fire")
    tag_id = tag(client, done, element=11).json()["tag_id"]
    client.post(
        f"/v1/tmsa/tags/{tag_id}/remove",
        json={"reason": "Wrong element", "officer_id": OOW.user_id, "pin": PINS[OOW.user_id]},
    )
    push()
    by = {x["number"]: x for x in readiness(office).json()["elements"]}
    assert by[11]["manual_count"] == 0 and by[11]["mapped_count"] == 1
    assert sum(x["mapped_count"] for x in by.values()) == 2  # drill: elements 9 and 11; nothing from the draft


def test_readiness_needs_the_office_token_and_a_sane_period(office, push):
    assert office.get(f"/v1/fleet/vessels/{IMO}/tmsa-readiness", params={"from": DAY, "to": DAY}).status_code == 401
    assert readiness(office, **{"to": "2026-10-01"}).status_code == 422
    assert readiness(office, **{"to": "2026-12-31"}).status_code == 422
    assert (
        office.get(
            "/v1/fleet/vessels/1234567/tmsa-readiness", params={"from": DAY, "to": DAY}, headers=OFFICE
        ).status_code
        == 404
    )
    empty = readiness(office).json()
    assert empty["overall_pct"] == 0 and all(e["latest"] == [] for e in empty["elements"])
