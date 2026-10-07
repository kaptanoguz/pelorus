"""Validation engine: the checks an entry must pass before approval and signature.

``ValidationService.check`` returns a ``ValidationReport`` with structured
issues, so the bridge UI can show the officer exactly what is wrong before
the PIN dialog opens. Two severities:

- ``error`` blocks approval and signature (HTTP 422 ``validation_failed``):
  a missing mandatory item, an item filled without the items it goes with,
  a negative volume or mass, a garbage discharge that breaks the distance
  rule, a time in the future, an unknown code or field.
- ``warning`` is a chronological break: the entry is older than the latest
  approved entry in the same book. A late entry is not refused, because the
  book must show what happened; the officer approves it with a written
  reason, which goes on record in ``LogApproved.late_entry_reason``.

For the MARPOL books the mandatory items, linked items and operation rules
come from the code tables in ``marpol/`` (``EntryTemplate`` and the
``*_RULES`` dicts); nothing is added here. Deck and engine log keep free
codes: an entry with a code from the manual entry form (``logcodes/``) is
checked against its template by ``DeckLogValidator`` / ``EngineLogValidator``,
the engine one with its own operation rules (ECA sulphur limit, which record
book holds a MARPOL operation); any other deck or engine code gets only
chronology, time and the non-negative units.

``missing_watches`` lists the watches of a ship's day that have no entry in
the deck or engine log.
"""

# No `from __future__ import annotations`: FastAPI reads the annotations at runtime.

from collections.abc import Iterable, Mapping, Sequence
from datetime import date as Date
from datetime import datetime, time, timedelta, timezone
from enum import StrEnum
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field

from .logbook import Logbook
from .logcodes import LOG_CODES
from .marpol import MARPOL_CODES, CodeTable
from .marpol.template import EntryTemplate, FieldKind, Rule, required_if, value
from .models import Book, LogEntry, Model
from .projection import EntryState, EntryStatus

# Units whose values can never be negative in any book: volume, mass,
# distance, running hours. rpm and slip may be negative (astern), so not here.
NON_NEGATIVE_UNITS = frozenset({"m3", "m³", "t", "mt", "kg", "l", "L", "nm", "h"})

# Entries that count as the previous record for the chronology check.
_IN_BOOK = (EntryStatus.APPROVED, EntryStatus.SIGNED, EntryStatus.AMENDED)

WATCHES: tuple[tuple[int, int], ...] = ((0, 4), (4, 8), (8, 12), (12, 16), (16, 20), (20, 24))


class Severity(StrEnum):
    ERROR = "error"
    WARNING = "warning"


class IssueCode(StrEnum):
    CHRONOLOGY = "chronology"
    FUTURE_TIME = "future_time"
    MISSING_ITEM = "missing_item"
    LINKED_ITEMS = "linked_items"
    NEGATIVE_QUANTITY = "negative_quantity"
    EXCEEDS = "exceeds"
    INVALID_VALUE = "invalid_value"
    UNKNOWN_CODE = "unknown_code"
    UNKNOWN_FIELD = "unknown_field"
    OPERATION_RULE = "operation_rule"


class ValidationIssue(Model):
    severity: Severity
    code: IssueCode
    message: str
    field: str | None = None
    item: str | None = Field(default=None, description="Form item, e.g. '12' (ORB I code C) or '3.3'.")


class ValidationReport(Model):
    entry_id: UUID
    revision: int
    book: Book
    entry_code: str
    issues: tuple[ValidationIssue, ...] = ()
    late_entry_reason: str | None = Field(default=None, description="Reason already on record from approval.")

    @property
    def errors(self) -> list[ValidationIssue]:
        return [i for i in self.issues if i.severity is Severity.ERROR]

    @property
    def warnings(self) -> list[ValidationIssue]:
        return [i for i in self.issues if i.severity is Severity.WARNING]

    @property
    def ok(self) -> bool:
        return not self.errors


class ValidationFailed(ValueError):
    """Approval or signature refused. ``acknowledgement_required`` when only
    warnings stand and no reason was given."""

    def __init__(self, report: ValidationReport, acknowledgement_required: bool = False) -> None:
        self.report = report
        self.acknowledgement_required = acknowledgement_required
        shown = report.errors or report.warnings
        super().__init__("; ".join(i.message for i in shown))


class MissingWatch(Model):
    book: Book
    watch: str = Field(description="'04-08' etc., ship's time.")
    starts_at: AwareDatetime
    ends_at: AwareDatetime


def _issue(severity: Severity, code: IssueCode, message: str, **kw: Any) -> ValidationIssue:
    return ValidationIssue(severity=severity, code=code, message=message, **kw)


def _err(code: IssueCode, message: str, **kw: Any) -> ValidationIssue:
    return _issue(Severity.ERROR, code, message, **kw)


def _number(v: object) -> float | None:
    return v if isinstance(v, int | float) and not isinstance(v, bool) else None  # type: ignore[return-value]


def _item_name(tpl: EntryTemplate, item: str | None) -> str | None:
    if item is None:
        return None
    # ORB Part I/II items are numbered within a code letter: "C 12".
    return f"{tpl.code} {item}" if tpl.code and tpl.book in (Book.ORB_PART_I, Book.ORB_PART_II) else item


def _missing(tpl: EntryTemplate, name: str) -> str:
    spec = tpl.fields[name]
    item = _item_name(tpl, spec.item)
    return f"Missing mandatory item {item} ({spec.label})" if item else f"Missing mandatory field: {spec.label}"


def _label(tpl: EntryTemplate, name: str) -> str:
    spec = tpl.fields[name]
    item = _item_name(tpl, spec.item)
    return f"item {item} ({spec.label})" if item else spec.label


def template_issues(entry: LogEntry, table: CodeTable) -> list[ValidationIssue]:
    """Mandatory items, linked items, units and operation rules from the code table."""
    if entry.book not in table.books:
        return []
    try:
        tpl = table.get(entry.book, entry.entry_code)
    except KeyError:
        return [_err(IssueCode.UNKNOWN_CODE, f"No code {entry.entry_code!r} in the {entry.book} code table")]

    out: list[ValidationIssue] = []
    for name, fv in entry.fields.items():
        spec = tpl.fields.get(name)
        if spec is None:
            out.append(_err(IssueCode.UNKNOWN_FIELD, f"{name} is not a field of {entry.entry_code}", field=name))
            continue
        n = _number(fv.value)
        if spec.kind is FieldKind.QUANTITY and n is not None and n < 0:
            out.append(
                _err(
                    IssueCode.NEGATIVE_QUANTITY,
                    f"{_label(tpl, name)} must not be negative ({n:g} {spec.unit})",
                    field=name,
                    item=spec.item,
                )
            )
            continue
        out += [_err(IssueCode.INVALID_VALUE, p, field=name, item=spec.item) for p in spec.problems(name, fv)]

    for a, b in tpl.not_greater:
        va, vb = _number(_value(entry, a)), _number(_value(entry, b))
        if va is not None and vb is not None and va > vb:
            out.append(_err(IssueCode.EXCEEDS, f"{_label(tpl, a)} ({va:g}) exceeds {_label(tpl, b)} ({vb:g})", field=a))

    filled = {n for n, fv in entry.fields.items() if fv.value is not None}
    for name, spec in tpl.fields.items():
        if spec.required and name not in filled:
            out.append(_err(IssueCode.MISSING_ITEM, _missing(tpl, name), field=name, item=spec.item))
    for group in tpl.all_or_none:
        have = [n for n in group if n in filled]
        if have and len(have) != len(group):
            for name in group:
                if name not in filled:
                    out.append(
                        _err(
                            IssueCode.LINKED_ITEMS,
                            f"{_missing(tpl, name)}: required with {', '.join(_label(tpl, h) for h in have)}",
                            field=name,
                            item=tpl.fields[name].item,
                        )
                    )
    for group in tpl.any_of:
        if not filled.intersection(group):
            out.append(
                _err(IssueCode.MISSING_ITEM, "One of these is mandatory: " + ", ".join(_label(tpl, n) for n in group))
            )
    if tpl.remarks_required and not entry.remarks.strip():
        out.append(_err(IssueCode.MISSING_ITEM, "Remarks are mandatory for this code", field="remarks"))

    # Operation rules (garbage distance from land, ORB II, CRB, BWRB) read a
    # complete line, as in CodeTable.check.
    if not out:
        for rule in table.rules.get(tpl.key, ()):
            out += [_err(IssueCode.OPERATION_RULE, p) for p in rule(entry)]
    return out


def _value(entry: LogEntry, name: str) -> object:
    fv = entry.fields.get(name)
    return fv.value if fv else None


def unit_issues(entry: LogEntry, table: CodeTable | None) -> list[ValidationIssue]:
    """Negative volume, mass, distance or hours in the books without a code table."""
    if table is not None and entry.book in table.books:
        return []  # covered by template_issues, with the item number
    out = []
    for name, fv in entry.fields.items():
        n = _number(fv.value)
        if n is not None and n < 0 and fv.unit in NON_NEGATIVE_UNITS:
            out.append(_err(IssueCode.NEGATIVE_QUANTITY, f"{name} must not be negative ({n:g} {fv.unit})", field=name))
    return out


# --- deck and engine log codes ------------------------------------------------


class LogBookValidator:
    """Template check for one book's manual entry codes (``logcodes``), plus
    the book's operation rules (``rules``: code -> rules over a complete line).
    A code not in the table is left alone: the deck and engine log keep free codes."""

    book: Book
    rules: dict[str, tuple[Rule, ...]] = {}

    def __init__(self, table: CodeTable = LOG_CODES) -> None:
        self.table = table

    def covers(self, entry: LogEntry) -> bool:
        return entry.book is self.book and (entry.book, entry.entry_code) in self.table

    def issues(self, entry: LogEntry) -> list[ValidationIssue]:
        if not self.covers(entry):
            return []
        out = template_issues(entry, self.table)
        if not out:
            for rule in self.rules.get(entry.entry_code, ()):
                out += [_err(IssueCode.OPERATION_RULE, p) for p in rule(entry)]
        return out


def _zone_changes(entry: LogEntry) -> list[str]:
    a, b = _number(value(entry, "from_offset_h")), _number(value(entry, "to_offset_h"))
    return ["Old and new zone are the same"] if a is not None and a == b else []


def _drilled_boat(entry: LogEntry) -> list[str]:
    if value(entry, "drill_type") == "Abandon ship" and value(entry, "boat_lowered") is None:
        return ["boat_lowered: say whether a lifeboat or rescue boat was lowered, required for an abandon ship drill"]
    return []


def _failed_test_names_defects(entry: LogEntry) -> list[str]:
    # An inspection that found nothing says so in the result; a failed one must name the action taken.
    result = str(value(entry, "result") or "").lower()
    if any(w in result for w in ("fail", "defect", "not ok", "unserviceable")) and value(entry, "defects") is None:
        return ["defects: required when the result reports a failure or a defect"]
    return []


class DeckLogValidator(LogBookValidator):
    """Deck log codes: the template, and the rules below on a complete line:
    cable and depth once the anchor is down, a boat answer on an abandon ship
    drill, defects named when a test failed, a time zone change that changes the zone."""

    book = Book.DECK
    rules = {
        "ANCHORING": (
            required_if("operation", "Let go", "shackles", "depth_m"),
            required_if("operation", "Brought up", "shackles", "depth_m"),
        ),
        "DRILL": (_drilled_boat,),
        "SAFETY_TEST": (_failed_test_names_defects,),
        "TIME_ZONE_CHANGE": (_zone_changes,),
    }


# MARPOL Annex VI reg. 14.4: sulphur limit inside an emission control area.
ECA_SULPHUR_LIMIT_PCT = 0.10

# Operations whose record is the Oil Record Book Part I (MARPOL Annex I reg. 17).
_ORB_I_OPERATIONS = frozenset(
    {"Bunkering", "OWS operation", "Sludge disposal", "Sludge incineration", "Bilge water transfer"}
)


def _eca_sulphur(entry: LogEntry) -> list[str]:
    if value(entry, "reason") != "ECA entry" or value(entry, "egcs_in_use") is True:
        return []
    s = _number(value(entry, "sulphur_pct"))
    if s is not None and s > ECA_SULPHUR_LIMIT_PCT:
        return [
            f"Sulphur {s:g}% m/m is above the ECA limit of {ECA_SULPHUR_LIMIT_PCT:g}% m/m "
            "(MARPOL Annex VI reg. 14.4); enter ECA only on compliant fuel or with the EGCS in use"
        ]
    return []


def _changeover_changes_fuel(entry: LogEntry) -> list[str]:
    f, t = value(entry, "from_fuel"), value(entry, "to_fuel")
    return [f"From fuel and to fuel are both {f}"] if f is not None and f == t else []


def _marpol_record_book(entry: LogEntry) -> list[str]:
    op, book = value(entry, "operation"), value(entry, "record_book")
    if op in _ORB_I_OPERATIONS and book != "ORB Part I":
        return [f"{op} is recorded in the Oil Record Book Part I, not the {book}"]
    return []


_TESTS_WITH_RESULT = frozenset({"Emergency generator test", "Steering gear test (pre-departure)", "Fire alarm test"})


def _tests_need(entry: LogEntry) -> list[str]:
    kind = value(entry, "kind")
    out = []
    if kind in ("Drill", "Training") and value(entry, "drill_type") is None:
        out.append(f"Drill / training subject: required for {kind}")
    if kind in ("Drill", "Training", "Watch composition") and value(entry, "participants") is None:
        out.append(f"Participants / watch members: required for {kind}")
    if kind in _TESTS_WITH_RESULT and value(entry, "result") is None:
        out.append(f"Result: required for {kind}")
    return out


class EngineLogValidator(LogBookValidator):
    """Engine log codes: the template (fuel type and sulphur content are
    mandatory for ``FO_CHANGEOVER``, an E/R mode for ``ER_WATCH_HANDOVER``)
    and the rules below, checked on a complete line."""

    book = Book.ENGINE
    rules = {
        "ME_OPS": (required_if("operation", "Running", "me_rpm", "me_load_pct", "me_lo_press_bar", "me_lo_temp_c"),),
        "AE_OPS": (required_if("operation", "Running", "ae_load_kw"),),
        "FO_CHANGEOVER": (_changeover_changes_fuel, _eca_sulphur),
        "MARPOL_REF": (_marpol_record_book,),
        "ER_TESTS_DRILLS": (_tests_need,),
    }


class ValidationService:
    def __init__(
        self,
        logbook: Logbook,
        code_table: CodeTable | None = MARPOL_CODES,
        future_tolerance: timedelta = timedelta(minutes=10),
        log_codes: CodeTable = LOG_CODES,
    ) -> None:
        self.logbook = logbook
        self.code_table = code_table
        self.future_tolerance = future_tolerance
        self.log_validators: tuple[LogBookValidator, ...] = (DeckLogValidator(log_codes), EngineLogValidator(log_codes))

    def check(self, entry_id: UUID, others: Iterable[EntryState] | None = None) -> ValidationReport:
        state = self.logbook.state(entry_id)
        entry = state.current
        issues = self.chronology_issues(entry, self.logbook.entries() if others is None else others)
        if entry.occurred_at > self.logbook.clock() + self.future_tolerance:
            issues.append(
                _err(
                    IssueCode.FUTURE_TIME, f"Time {entry.occurred_at.isoformat()} is in the future", field="occurred_at"
                )
            )
        if self.code_table is not None:
            issues += template_issues(entry, self.code_table)
        covered = [v for v in self.log_validators if v.covers(entry)]
        for v in covered:
            issues += v.issues(entry)
        if not covered:
            issues += unit_issues(entry, self.code_table)
        return ValidationReport(
            entry_id=entry_id,
            revision=state.revision,
            book=entry.book,
            entry_code=entry.entry_code,
            issues=tuple(issues),
            late_entry_reason=state.late_entry_reason,
        )

    @staticmethod
    def chronology_issues(entry: LogEntry, others: Iterable[EntryState]) -> list[ValidationIssue]:
        """Warning when the entry is older than the latest approved entry in its book."""
        previous = [
            s.current
            for s in others
            if s.current.book is entry.book and s.current.entry_id != entry.entry_id and s.status in _IN_BOOK
        ]
        if not previous:
            return []
        latest = max(previous, key=lambda e: e.occurred_at)
        if entry.occurred_at >= latest.occurred_at:
            return []
        return [
            _issue(
                Severity.WARNING,
                IssueCode.CHRONOLOGY,
                f"Chronological error: {entry.occurred_at.isoformat()} is before the last approved "
                f"{entry.book} entry ({latest.entry_code} at {latest.occurred_at.isoformat()}). "
                "A late entry needs a written reason.",
                field="occurred_at",
            )
        ]

    def require(self, entry_id: UUID, stage: Literal["approve", "sign"], late_entry_reason: str | None = None) -> None:
        """Raise ValidationFailed unless the entry may be approved or signed.

        Errors always block. A chronology warning needs a reason at approval;
        at signature it was acknowledged when the entry was approved (a ship
        correction of a signed entry is re-signed without a new approval, so
        the warning is shown there but does not block).
        """
        report = self.check(entry_id)
        if report.errors:
            raise ValidationFailed(report)
        if stage == "approve" and report.warnings and not (late_entry_reason or "").strip():
            raise ValidationFailed(report, acknowledgement_required=True)

    def missing_watches(
        self,
        day: Date,
        utc_offset_min: int = 0,
        books: Sequence[Book] = (Book.DECK, Book.ENGINE),
        now: datetime | None = None,
    ) -> list[MissingWatch]:
        """Watches of the ship's day with no entry (dismissed drafts do not count).
        Watches not yet over at ``now`` are left out."""
        entries = [s.current for s in self.logbook.entries() if s.status is not EntryStatus.DISMISSED]
        times: dict[Book, list[datetime]] = {b: [e.occurred_at for e in entries if e.book is b] for b in books}
        return find_missing_watches(times, day, utc_offset_min, now or self.logbook.clock())


def find_missing_watches(
    times: Mapping[Book, Iterable[datetime]], day: Date, utc_offset_min: int, now: datetime
) -> list[MissingWatch]:
    """The one missing-watch rule, shared by the ship (``ValidationService``) and
    the office (``fleet.FleetReader``). ``times`` holds the ``occurred_at`` of the
    entries that count, per book to check. The ship's day is midnight to midnight
    at ``utc_offset_min``; the expected watches are ``WATCHES``. Watches not over
    at ``now`` are left out."""
    tz = timezone(timedelta(minutes=utc_offset_min))
    midnight = datetime.combine(day, time(0), tzinfo=tz)
    out = []
    for book, at in times.items():
        at = list(at)
        for start_h, end_h in WATCHES:
            start, end = midnight + timedelta(hours=start_h), midnight + timedelta(hours=end_h)
            if end > now:
                continue
            if not any(start <= t < end for t in at):
                out.append(MissingWatch(book=book, watch=f"{start_h:02d}-{end_h:02d}", starts_at=start, ends_at=end))
    return out


def validation_error(e: ValidationFailed) -> Exception:
    from fastapi import HTTPException

    return HTTPException(
        422,
        {
            "error": "acknowledgement_required" if e.acknowledgement_required else "validation_failed",
            "message": str(e),
            "issues": [i.model_dump(mode="json") for i in e.report.issues],
        },
    )


def create_router(service: ValidationService) -> Any:
    from fastapi import APIRouter, HTTPException, Query

    router = APIRouter(prefix="/v1", tags=["validation"])

    @router.post("/entries/{entry_id}/validate", response_model=ValidationReport)
    def validate(entry_id: UUID) -> ValidationReport:
        """Run every check. Always 200; approve and sign answer 422 on the same issues."""
        try:
            return service.check(entry_id)
        except KeyError as e:
            raise HTTPException(404, {"error": "unknown_entry", "message": f"no entry {entry_id}"}) from e

    @router.get("/validation/missing-watches", response_model=list[MissingWatch])
    def missing_watches(
        date: Date,
        tz: int = Query(default=0, ge=-14 * 60, le=14 * 60, description="Ship's time UTC offset, minutes."),
        book: Annotated[list[Book] | None, Query()] = None,
    ) -> list[MissingWatch]:
        return service.missing_watches(date, tz, book or (Book.DECK, Book.ENGINE))

    return router
