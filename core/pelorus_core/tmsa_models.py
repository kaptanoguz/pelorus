"""TMSA 3 evidence mapping: which Pelorus records can stand as evidence for which TMSA element.

TMSA (Tanker Management and Self-Assessment, OCIMF) has 13 elements, each with four maturity stages. The element
titles below follow the published TMSA 3 structure; the one-line summaries are Pelorus's own wording, not OCIMF
text, and the KPIs are not reproduced. The stages are the company's own assessment and cannot be read off a
logbook, so nothing here computes a stage.

What this module does is a presence check: for a period, which signed records exist that a rule maps to an
element. The resulting percentage is **evidence coverage (internal)**. It is not a TMSA assessment, not a
SIRE/vetting result and not a statement of compliance with anything.

Rules are on Pelorus's own entry codes (``logcodes``), so an entry only counts as evidence when it is signed.
A rule is either *scored* (something that recurs within a month at sea or in port, e.g. watch handovers, monthly
LSA/FFA inspections) or *event-driven* (an incident, a bunkering, an inspection: nothing to show is not a gap).
Only scored rules enter the percentage.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, Field

from .events import OrderKind
from .models import Book, Model

DISCLAIMER = (
    "Evidence coverage (internal): a count of signed Pelorus records mapped to each TMSA element. "
    "It is not a TMSA assessment, stage or score."
)

# The four maturity stages. Assessed by the company against OCIMF's KPIs; Pelorus does not derive them.
TMSA_STAGES = (1, 2, 3, 4)


class TmsaElement(Model):
    number: int = Field(ge=1, le=13)
    title: str
    summary: str = Field(description="Pelorus's own one-line wording of what the element is about.")


TMSA_ELEMENTS: tuple[TmsaElement, ...] = (
    TmsaElement(
        number=1,
        title="Management, Leadership and Accountability",
        summary="Master's and company direction, standing instructions.",
    ),
    TmsaElement(
        number=2,
        title="Recruitment and Management of Shore-Based Personnel",
        summary="Shore staff selection, competence and training.",
    ),
    TmsaElement(
        number=3,
        title="Recruitment and Management of Vessel Personnel",
        summary="Crew competence, watchkeeping, handover and rest.",
    ),
    TmsaElement(
        number=4,
        title="Vessel Reliability and Maintenance, including Critical Equipment",
        summary="Machinery operation, tests and planned maintenance.",
    ),
    TmsaElement(
        number=5, title="Navigational Safety", summary="Passage planning, position monitoring, bridge equipment."
    ),
    TmsaElement(
        number=6,
        title="Cargo, Ballast, Tank Cleaning, Bunkering, Mooring and Anchoring Operations",
        summary="Cargo, ballast, bunker, berthing and anchoring records.",
    ),
    TmsaElement(number=7, title="Management of Change", summary="Planned changes to ship, procedures or crew."),
    TmsaElement(
        number=8,
        title="Incident Reporting, Investigation and Analysis",
        summary="Incidents, near misses and their follow-up.",
    ),
    TmsaElement(number=9, title="Safety Management", summary="Drills, safety equipment inspections, safety checks."),
    TmsaElement(
        number=10,
        title="Environmental and Energy Management",
        summary="MARPOL record books, fuel changeover, ballast water.",
    ),
    TmsaElement(
        number=11,
        title="Emergency Preparedness and Contingency Planning",
        summary="Emergency drills and equipment readiness.",
    ),
    TmsaElement(
        number=12, title="Measurement, Analysis and Improvement", summary="Inspections, audits and their findings."
    ),
    TmsaElement(number=13, title="Maritime Security", summary="Security drills, access control, security incidents."),
)

ELEMENT_BY_NUMBER: Mapping[int, TmsaElement] = {e.number: e for e in TMSA_ELEMENTS}


class RuleSource(StrEnum):
    ENTRY = "entry"
    ORDER = "order"


class EvidenceRule(Model):
    """One kind of record that counts as evidence for ``element``."""

    rule_id: str
    element: int = Field(ge=1, le=13)
    label: str
    source: RuleSource = RuleSource.ENTRY
    books: tuple[Book, ...] = ()
    entry_codes: tuple[str, ...] = Field(default=(), description="Empty: any entry of the books.")
    field: str | None = Field(default=None, description="Only entries whose field has one of ``any_of``.")
    any_of: tuple[str, ...] = ()
    order_kind: OrderKind | None = None
    scored: bool = True


def _e(
    rule_id: str,
    element: int,
    label: str,
    book: Book,
    *codes: str,
    scored: bool = True,
    field: str | None = None,
    any_of: tuple[str, ...] = (),
) -> EvidenceRule:
    return EvidenceRule(
        rule_id=rule_id,
        element=element,
        label=label,
        books=(book,),
        entry_codes=codes,
        scored=scored,
        field=field,
        any_of=any_of,
    )


_EMERGENCY_DRILLS = ("Fire", "Abandon ship", "Man overboard", "Enclosed space rescue")
_MARPOL_BOOKS = (Book.ORB_PART_I, Book.ORB_PART_II, Book.GARBAGE, Book.BALLAST_WATER, Book.ANNEX_VI, Book.CARGO_RECORD)

EVIDENCE_RULES: tuple[EvidenceRule, ...] = (
    # 1 leadership
    EvidenceRule(
        rule_id="standing_orders",
        element=1,
        label="Master's standing orders issued",
        source=RuleSource.ORDER,
        order_kind=OrderKind.MASTER_STANDING,
        scored=False,
    ),
    EvidenceRule(
        rule_id="night_orders",
        element=1,
        label="Night orders issued",
        source=RuleSource.ORDER,
        order_kind=OrderKind.NIGHT,
    ),
    # 3 vessel personnel
    _e("deck_handover", 3, "Deck watch handover", Book.DECK, "WATCH_HANDOVER"),
    _e("engine_handover", 3, "Engine room watch handover", Book.ENGINE, "ER_WATCH_HANDOVER"),
    _e(
        "crew_change",
        3,
        "Crew sign on / sign off",
        Book.DECK,
        "VISIT",
        scored=False,
        field="kind",
        any_of=("Crew sign on", "Crew sign off"),
    ),
    # 4 reliability and maintenance
    _e("engine_ops", 4, "Main and auxiliary engine operations", Book.ENGINE, "ME_OPS", "AE_OPS"),
    _e("er_tests", 4, "Engine room tests and drills", Book.ENGINE, "ER_TESTS_DRILLS", scored=False),
    _e("steering_test", 4, "Steering gear test", Book.DECK, "STEERING_GEAR_TEST", scored=False),
    # 5 navigational safety
    _e("hourly_pos", 5, "Hourly position and weather", Book.DECK, "HOURLY_POS"),
    _e("compass_obs", 5, "Compass observation", Book.COMPASS, "COMPASS_OBS"),
    _e("passage_plan", 5, "Passage plan", Book.DECK, "PASSAGE_PLAN", scored=False),
    _e("ecdis", 5, "ECDIS safety setting change", Book.DECK, "ECDIS_SETTINGS", scored=False),
    _e("pilotage", 5, "Pilot on board / pilot away", Book.DECK, "POB", "PILOT_AWAY", scored=False),
    _e("radar_use", 5, "Radar use", Book.RADAR, scored=False),
    # 6 cargo, ballast, bunkering, mooring, anchoring
    _e("cargo_ops", 6, "Cargo operations", Book.DECK, "CARGO_OPS", scored=False),
    _e("cargo_record", 6, "Cargo Record Book", Book.CARGO_RECORD, scored=False),
    _e("bunker_ops", 6, "Bunker operations", Book.DECK, "BUNKER_OPS", scored=False),
    _e("berthing", 6, "Berthing, tugs and anchoring", Book.DECK, "BERTHING", "TUG_OPS", "ANCHORING", scored=False),
    # 8 incidents
    _e("incident", 8, "Incident or near miss recorded", Book.DECK, "INCIDENT", scored=False),
    # 9 safety management
    _e("safety_test", 9, "Safety test or monthly LSA / FFA inspection", Book.DECK, "SAFETY_TEST"),
    _e("drill", 9, "Safety drill", Book.DECK, "DRILL"),
    # 10 environment
    EvidenceRule(
        rule_id="marpol_books", element=10, label="MARPOL record book entries", books=_MARPOL_BOOKS, scored=False
    ),
    _e(
        "fuel_changeover",
        10,
        "Fuel changeover and MARPOL reference",
        Book.ENGINE,
        "FO_CHANGEOVER",
        "MARPOL_REF",
        scored=False,
    ),
    # 11 emergency preparedness
    _e(
        "emergency_drill",
        11,
        "Fire, abandon ship, MOB or enclosed space drill",
        Book.DECK,
        "DRILL",
        field="drill_type",
        any_of=_EMERGENCY_DRILLS,
    ),
    _e(
        "boat_lowering",
        11,
        "Lifeboat / rescue boat lowering",
        Book.DECK,
        "SAFETY_TEST",
        scored=False,
        field="kind",
        any_of=("Lifeboat / rescue boat lowering",),
    ),
    # 12 measurement, analysis, improvement
    _e("inspection", 12, "Inspection or audit on board", Book.DECK, "INSPECTION", scored=False),
    # 13 maritime security
    _e(
        "security_drill",
        13,
        "Security drill",
        Book.DECK,
        "DRILL",
        scored=False,
        field="drill_type",
        any_of=("Security",),
    ),
    _e(
        "stowaway",
        13,
        "Stowaway incident",
        Book.DECK,
        "INCIDENT",
        scored=False,
        field="incident_type",
        any_of=("Stowaway",),
    ),
)


def _check_rules() -> None:
    ids = [r.rule_id for r in EVIDENCE_RULES]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate TMSA rule id")
    for r in EVIDENCE_RULES:
        if r.element not in ELEMENT_BY_NUMBER:
            raise ValueError(f"{r.rule_id}: unknown TMSA element {r.element}")


_check_rules()


# --- the pure evaluation ---------------------------------------------------------------


class Candidate(Model):
    """A signed record of the period (an entry, or an order) as the evaluation sees it."""

    kind: Literal["entry", "order"]
    ref_id: UUID
    title: str
    occurred_at: AwareDatetime
    book: Book | None = None
    entry_code: str | None = None
    fields: dict[str, str] = Field(default_factory=dict, description="Field values as text.")
    order_kind: OrderKind | None = None
    signed_by: str | None = None


class ManualTag(Model):
    tag_id: UUID
    target_id: UUID
    element: int
    note: str
    tagged_by_name: str
    tagged_at: AwareDatetime


class Evidence(Model):
    kind: Literal["entry", "order"]
    ref_id: UUID
    title: str
    occurred_at: AwareDatetime
    book: Book | None
    entry_code: str | None
    signed_by: str | None
    via: Literal["mapping", "manual"]
    rule_id: str | None = None
    rule_label: str | None = None
    tag_id: UUID | None = None
    tag_note: str | None = None
    tagged_by_name: str | None = None


class RuleStatus(Model):
    rule_id: str
    label: str
    scored: bool
    count: int
    met: bool


class ElementReadiness(Model):
    number: int
    title: str
    summary: str
    rules: tuple[RuleStatus, ...]
    coverage_pct: int | None = Field(
        description="Scored rules with at least one signed record, in percent. None: no scored rule for the element."
    )
    mapped_count: int = Field(description="Signed records matched by a mapping rule.")
    manual_count: int = Field(description="Records an officer tagged to this element.")
    latest: tuple[Evidence, ...] = Field(description="Newest evidence first.")


class TmsaReadiness(Model):
    vessel_id: str
    start: date
    end: date
    utc_offset_min: int
    disclaimer: str = DISCLAIMER
    overall_pct: int | None = Field(description="Mean of the elements that have a coverage figure.")
    elements: tuple[ElementReadiness, ...]
    last_received_at: AwareDatetime | None


def matches(rule: EvidenceRule, c: Candidate) -> bool:
    if rule.source is RuleSource.ORDER:
        return c.kind == "order" and (rule.order_kind is None or c.order_kind is rule.order_kind)
    if c.kind != "entry" or c.book not in rule.books:
        return False
    if rule.entry_codes and c.entry_code not in rule.entry_codes:
        return False
    return rule.field is None or c.fields.get(rule.field) in rule.any_of


def collect_evidence(candidates: Iterable[Candidate], tags: Iterable[ManualTag]) -> dict[int, list[Evidence]]:
    """Every piece of evidence per element, newest first. A record that two rules of one element match is
    listed once (the first rule); a manual tag is listed even when a rule already covers the record."""
    cands = list(candidates)
    by_id = {c.ref_id: c for c in cands}
    out: dict[int, list[Evidence]] = {e.number: [] for e in TMSA_ELEMENTS}
    seen: set[tuple[int, UUID]] = set()
    for c in cands:
        for r in EVIDENCE_RULES:
            if (r.element, c.ref_id) not in seen and matches(r, c):
                seen.add((r.element, c.ref_id))
                out[r.element].append(_evidence(c, "mapping", rule=r))
    for t in tags:
        c = by_id.get(t.target_id)
        if c is not None and t.element in out:
            out[t.element].append(_evidence(c, "manual", tag=t))
    for items in out.values():
        items.sort(key=lambda e: e.occurred_at, reverse=True)
    return out


def _evidence(
    c: Candidate, via: Literal["mapping", "manual"], rule: EvidenceRule | None = None, tag: ManualTag | None = None
) -> Evidence:
    return Evidence(
        kind=c.kind,
        ref_id=c.ref_id,
        title=c.title,
        occurred_at=c.occurred_at,
        book=c.book,
        entry_code=c.entry_code,
        signed_by=c.signed_by,
        via=via,
        rule_id=rule.rule_id if rule else None,
        rule_label=rule.label if rule else None,
        tag_id=tag.tag_id if tag else None,
        tag_note=(tag.note or None) if tag else None,
        tagged_by_name=tag.tagged_by_name if tag else None,
    )


def evaluate(
    candidates: Sequence[Candidate], tags: Sequence[ManualTag], latest: int = 5
) -> tuple[tuple[ElementReadiness, ...], int | None]:
    """The 13 elements with their rule status and coverage, and the overall figure."""
    cands = list(candidates)
    evidence = collect_evidence(cands, tags)
    elements: list[ElementReadiness] = []
    for el in TMSA_ELEMENTS:
        statuses = []
        for r in EVIDENCE_RULES:
            if r.element != el.number:
                continue
            n = sum(1 for c in cands if matches(r, c))
            statuses.append(RuleStatus(rule_id=r.rule_id, label=r.label, scored=r.scored, count=n, met=n > 0))
        scored = [s for s in statuses if s.scored]
        pct = round(100 * sum(s.met for s in scored) / len(scored)) if scored else None
        items = evidence[el.number]
        elements.append(
            ElementReadiness(
                number=el.number,
                title=el.title,
                summary=el.summary,
                rules=tuple(statuses),
                coverage_pct=pct,
                mapped_count=sum(1 for e in items if e.via == "mapping"),
                manual_count=sum(1 for e in items if e.via == "manual"),
                latest=tuple(items[:latest]),
            )
        )
    figures = [e.coverage_pct for e in elements if e.coverage_pct is not None]
    overall = round(sum(figures) / len(figures)) if figures else None
    return tuple(elements), overall
