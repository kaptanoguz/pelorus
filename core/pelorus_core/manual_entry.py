"""Manual entry: the deck and engine log form.

The form is built from the log code table (``logcodes``): one code, its
fields with kind, unit, choices and whether they are mandatory. Submitting it
opens a PENDING draft like a quick event does; it joins the log when an
officer approves it and is locked when signed. Mandatory fields are checked
at approval (``validation``), so an officer can open a draft with gaps.

A field the officer leaves empty and that names an NMEA value (``nmea``) is
filled from the snapshot of this moment, with its source on the line. A
value the officer types always wins over the sensor.

Routes:

- ``GET /v1/log-codes?book=``: the codes and fields for the form (any book with a code table)
- ``GET /v1/form-options?book=&entry_code=``: pick lists for the form's fields (see ``form_options``)
- ``POST /v1/entries/manual``: open the draft. ``request_id`` is the
  client's idempotency key, as for quick events. Errors use the
  ``{"error": <kind>, "message": ...}`` shape: 404 ``unknown_code`` /
  ``unknown_user``, 403 ``not_authorized``, 409 ``idempotency_conflict``,
  422 ``invalid`` with ``problems``.
"""

# No `from __future__ import annotations`: FastAPI reads the annotations at runtime.

from collections.abc import Callable
from datetime import datetime
from typing import Any
from uuid import UUID, uuid5

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from .auth.crew import CrewDirectory
from .checklist import FieldBinding, bind_field
from .form_options import FormOptions, FormOptionsService
from .logbook import Logbook
from .logcodes import LOG_CODES
from .marpol.template import CodeTable, EntryTemplate, FieldKind
from .models import Book, FieldValue, NmeaSnapshot, OriginRef, Scalar, SignerRole, SourceKind
from .projection import EntryState
from .store import ConcurrencyError, IdempotencyConflict
from .validation import ValidationReport

# Namespace for draft ids derived from the client's request id (not the quick event one).
_ENTRY_NS = UUID("0b6f3e1c-7d2a-4c55-9e8b-41a6d0c3f7e2")


class LogFieldView(BaseModel):
    name: str
    label: str
    kind: FieldKind
    unit: str | None
    choices: list[str]
    required: bool
    minimum: float | None
    maximum: float | None
    nmea: str | None = Field(description="Filled from this NMEA value when left empty.")
    item: str | None = Field(default=None, description="Form item the value prints under, e.g. '26.2'.")


class LogCodeView(BaseModel):
    book: Book
    entry_code: str = Field(description="Pelorus code, not an IMO code.")
    title: str
    source: str
    remarks_required: bool
    fields: list[LogFieldView]
    code: str | None = Field(default=None, description="The book's 'Code (letter)' column, e.g. 'H'.")
    item: str | None = Field(default=None, description="The book's 'Item (number)' column, e.g. '26'.")
    author_roles: list[SignerRole] = Field(
        default_factory=list,
        description="Roles that may enter this line, when narrower than who keeps the book; empty: that book's roles.",
    )


def code_view(t: EntryTemplate) -> LogCodeView:
    return LogCodeView(
        book=t.book,
        entry_code=t.entry_code,
        title=t.title,
        source=t.source,
        remarks_required=t.remarks_required,
        code=t.code,
        item=t.item,
        author_roles=list(t.author_roles),
        fields=[
            LogFieldView(
                name=n,
                label=s.label,
                kind=s.kind,
                unit=s.unit,
                choices=list(s.choices),
                required=s.required,
                minimum=s.minimum,
                maximum=s.maximum,
                nmea=s.nmea,
                item=s.item,
            )
            for n, s in t.fields.items()
        ],
    )


class ManualEntryBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    book: Book
    entry_code: str = Field(min_length=1)
    officer_id: str = Field(min_length=1)
    request_id: UUID = Field(description="Client idempotency key: one per submit, reused on retry.")
    occurred_at: AwareDatetime | None = Field(default=None, description="When it happened; now if not given.")
    fields: dict[str, Scalar] = Field(default_factory=dict)
    remarks: str = ""


def _err(status: int, kind: str, message: str, **extra: Any) -> Exception:
    from fastapi import HTTPException

    return HTTPException(status, {"error": kind, "message": message, **extra})


def _blank(v: Scalar) -> bool:
    return v is None or (isinstance(v, str) and not v.strip())


class ManualEntryView(EntryState):
    """The new draft plus the rule check made at once: what is still missing is listed now, not at approval."""

    validation: ValidationReport | None = None


def draft_fields(tpl: EntryTemplate, typed: dict[str, Scalar], snap: NmeaSnapshot) -> dict[str, FieldValue]:
    """The officer's values with the template's units; NMEA for the empty ones that name a sensor value."""
    out: dict[str, FieldValue] = {}
    for name, value in typed.items():
        if name not in tpl.fields or _blank(value):
            if name not in tpl.fields:  # kept, so the structure check names it
                out[name] = FieldValue(value=value, source=SourceKind.OFFICER)
            continue
        v = value.strip() if isinstance(value, str) else value
        out[name] = FieldValue(value=v, unit=tpl.fields[name].unit, source=SourceKind.OFFICER)
    origin = OriginRef(kind="manual")
    for name, spec in tpl.fields.items():
        if name not in out and spec.nmea is not None:
            out[name] = bind_field(FieldBinding(source="nmea", key=spec.nmea, unit=spec.unit), snap, "", origin)
    return out


def create_router(
    logbook: Logbook,
    directory: CrewDirectory,
    snapshot_provider: Callable[[], NmeaSnapshot],
    codes: CodeTable = LOG_CODES,
    marpol: CodeTable | None = None,
    options: FormOptionsService | None = None,
    check: Callable[[UUID], ValidationReport] | None = None,
) -> Any:
    """``check`` runs the validation rules on a stored draft. It never blocks the record: the answer carries the
    issues (missing mandatory fields, chronology) so the form can show them while the event is being written."""
    from fastapi import APIRouter, Response

    router = APIRouter(prefix="/v1", tags=["manual entry"])

    def templates(book: Book) -> list[EntryTemplate]:
        return [*codes.for_book(book), *(marpol.for_book(book) if marpol else [])]

    def template(book: Book, entry_code: str) -> EntryTemplate | None:
        if (book, entry_code) in codes:
            return codes.get(book, entry_code)
        if marpol is not None and (book, entry_code) in marpol:
            return marpol.get(book, entry_code)
        return None

    def snapshot() -> NmeaSnapshot:
        try:
            return snapshot_provider()
        except Exception as e:  # noqa: BLE001
            return NmeaSnapshot.unavailable(f"snapshot failed: {e}", captured_at=logbook.clock())

    def replay(entry_id: UUID, body: ManualEntryBody, officer_id: str) -> EntryState | None:
        try:
            state = logbook.state(entry_id)
        except KeyError:
            return None
        first = logbook.store.read_stream(entry_id)[0].payload.entry  # type: ignore[union-attr]
        if (first.book, first.entry_code, first.author_id, first.origin_ref.kind) != (
            body.book,
            body.entry_code,
            officer_id,
            "manual",
        ):
            raise _err(409, "idempotency_conflict", "request_id was already used for another draft")
        return state

    @router.get("/log-codes", response_model=list[LogCodeView])
    def log_codes(book: Book) -> list[LogCodeView]:
        found = templates(book)
        if not found:
            raise _err(404, "unknown_book", f"no manual entry form for the {book} book")
        return [code_view(t) for t in found]

    @router.get("/form-options", response_model=FormOptions)
    def form_options(book: Book, entry_code: str) -> FormOptions:
        tpl = template(book, entry_code)
        if tpl is None:
            raise _err(404, "unknown_code", f"no {book} code {entry_code}")
        if options is None:
            return FormOptions(fields={})
        return options.for_code(book, entry_code, list(tpl.fields))

    def with_report(state: EntryState) -> ManualEntryView:
        report: ValidationReport | None = None
        if check is not None:
            try:
                report = check(state.current.entry_id)
            except Exception:  # noqa: BLE001 - the draft is saved; a failed check must not hide that
                report = None
        return ManualEntryView(**{k: getattr(state, k) for k in EntryState.model_fields}, validation=report)

    @router.post("/entries/manual", response_model=ManualEntryView, status_code=201)
    def create_entry(body: ManualEntryBody, response: Response) -> ManualEntryView:
        tpl = template(body.book, body.entry_code)
        if tpl is None:
            raise _err(404, "unknown_code", f"no {body.book} code {body.entry_code}")
        cred = directory.get(body.officer_id)
        if cred is None or not cred.member.active:
            raise _err(404, "unknown_user", f"no active crew member {body.officer_id}")
        officer = cred.member.officer()
        if tpl.author_roles:
            if not set(cred.member.roles) & set(tpl.author_roles):
                raise _err(
                    403,
                    "not_authorized",
                    f"{officer.rank} may not enter {tpl.entry_code}: {', '.join(tpl.author_roles)} only",
                )
        elif officer.rank not in logbook.signing_policy.get(body.book, frozenset()):
            raise _err(403, "not_authorized", f"{officer.rank} does not keep the {body.book} log")

        entry_id = uuid5(_ENTRY_NS, f"{logbook.vessel_imo}:{body.request_id}")
        existing = replay(entry_id, body, officer.officer_id)
        if existing is not None:
            response.status_code = 200
            return with_report(existing)

        snap = snapshot()
        occurred: datetime = body.occurred_at or snap.captured_at or logbook.clock()
        entry = tpl.draft(
            entry_id,
            logbook.vessel_imo,
            occurred,
            officer.officer_id,
            snap,
            fields=draft_fields(tpl, body.fields, snap),
            remarks=body.remarks.strip(),
        )
        problems = tpl.structure_problems(entry)
        if problems:
            raise _err(422, "invalid", "; ".join(problems), problems=problems)
        try:
            return with_report(logbook.create(entry, officer.officer_id, event_id=body.request_id))
        except (IdempotencyConflict, ConcurrencyError):
            existing = replay(entry_id, body, officer.officer_id)
            if existing is None:
                raise _err(409, "idempotency_conflict", "request_id was already used for another event") from None
            response.status_code = 200
            return with_report(existing)

    return router


__all__ = [
    "ManualEntryView",
    "LogCodeView",
    "LogFieldView",
    "ManualEntryBody",
    "code_view",
    "create_router",
    "draft_fields",
]
