"""Ship server routes for the checklist engine, used by the bridge screen.

Templates come from ``pelorus_core/checklists/*.json`` (Pelorus's own
drafts) plus any directory named in ``PELORUS_CHECKLISTS``; a file there with
the same ``template_id`` replaces the built-in one. Items are fetched from the
server and ticked one by one; a trigger item opens a PENDING log entry in the
same transaction (see ``checklist.ChecklistEngine``).

Routes (officer must be active crew):

- ``GET /v1/checklists``: every template with its latest run in progress
- ``GET /v1/checklists/runs/{run_id}``: one run with its item texts
- ``POST /v1/checklists/{template_id}/runs``: start; an open run of the same
  template is returned (200) instead of a second one
- ``POST /v1/checklists/runs/{run_id}/items/{item_id}/complete``: ``note`` (remark) and, for a form item, its
  ``answer`` (yes / no, a number, a choice or text)
- ``POST /v1/checklists/runs/{run_id}/items/complete-many``: tick several plain checks at once
- ``POST /v1/checklists/runs/{run_id}/items/{item_id}/not-applicable``
- ``POST /v1/checklists/runs/{run_id}/complete``
- ``POST /v1/checklists/runs/{run_id}/abandon``

Errors: ``{"error": kind, "message": ...}``: 404 ``unknown_template`` /
``unknown_run`` / ``unknown_item`` / ``unknown_user``, 409
``invalid_transition`` / ``conflict``.
"""

# No `from __future__ import annotations`: FastAPI reads the annotations at runtime.

import json
from collections.abc import Iterable
from importlib import resources
from pathlib import Path
from typing import Any
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from .auth.crew import CrewDirectory
from .checklist import (
    ChecklistEngine,
    ChecklistTemplate,
    InvalidChecklistTransition,
    ItemStatus,
    LogTemplate,
    RunState,
    RunStatus,
)
from .logcodes import LOG_CODES
from .marpol import CodeTable
from .store import ConcurrencyError


def load_templates(directory: str | Path | None = None) -> dict[str, ChecklistTemplate]:
    """The built-in templates, then the ``*.json`` files of ``directory`` over them."""
    sources: list[str] = [
        f.read_text("utf-8")
        for f in sorted(resources.files("pelorus_core.checklists").iterdir(), key=lambda f: f.name)
        if f.name.endswith(".json")
    ]
    if directory is not None:
        sources += [p.read_text("utf-8") for p in sorted(Path(directory).glob("*.json"))]
    out: dict[str, ChecklistTemplate] = {}
    for text in sources:
        t = ChecklistTemplate.model_validate(json.loads(text))
        out[t.template_id] = t
    return out


def _log_templates(t: ChecklistTemplate) -> Iterable[LogTemplate]:
    for i in t.items:
        if i.log_template is not None:
            yield i.log_template
    if t.completion_log is not None:
        yield t.completion_log


def template_problems(templates: dict[str, ChecklistTemplate], codes: CodeTable = LOG_CODES) -> list[str]:
    """A log template that names a field its code does not have would fail at approval; find it at load."""
    out = []
    for t in templates.values():
        for lt in _log_templates(t):
            if (lt.book, lt.entry_code) not in codes:
                continue  # a code outside the table is free
            known = codes.get(lt.book, lt.entry_code).fields
            out += [f"{t.template_id}: {lt.entry_code} has no field {name}" for name in lt.fields if name not in known]
    return out


class ItemView(BaseModel):
    item_id: str
    text: str
    required: bool
    is_log_trigger: bool
    status: ItemStatus
    note: str = ""
    section: str = ""
    kind: str = "check"
    unit: str | None = None
    choices: list[str] = Field(default_factory=list)
    hint: str = ""
    answer: str = ""


class RunView(BaseModel):
    run_id: UUID
    template_id: str
    version: int
    title: str
    status: RunStatus
    started_by: str
    started_at: AwareDatetime
    items: list[ItemView]
    pending_entry_id: UUID | None = Field(default=None, description="The draft this step opened, if any.")
    category: str = ""
    description: str = ""
    scope: str = "any"
    form_note: str = ""
    master_verifies: bool = False


class RunSummary(BaseModel):
    run_id: UUID
    status: RunStatus
    items: dict[str, ItemStatus]


class ChecklistSummary(BaseModel):
    template_id: str
    version: int
    title: str
    due_at: AwareDatetime | None = None
    run: RunSummary | None
    item_count: int
    category: str
    priority: str
    description: str
    scope: str = "any"


class Officer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    officer_id: str = Field(min_length=1)


class ItemBody(Officer):
    note: str = ""
    answer: str = ""


class ManyBody(Officer):
    item_ids: list[str] = Field(min_length=1, max_length=200)


class ReasonBody(Officer):
    reason: str = Field(min_length=3)


def view(t: ChecklistTemplate, s: RunState, pending: UUID | None = None) -> RunView:
    return RunView(
        run_id=s.run_id,
        template_id=t.template_id,
        version=t.version,
        title=t.title,
        status=s.status,
        started_by=s.started_by,
        started_at=s.started_at,
        items=[
            ItemView(
                item_id=i.item_id,
                text=i.text,
                required=i.required,
                is_log_trigger=i.is_log_trigger,
                status=s.items[i.item_id],
                note=s.notes.get(i.item_id, ""),
                section=i.section,
                kind=i.kind,
                unit=i.unit,
                choices=list(i.choices),
                hint=i.hint,
                answer=s.answers.get(i.item_id, ""),
            )
            for i in t.items
        ],
        pending_entry_id=pending,
        category=t.category,
        description=t.description,
        scope=t.scope,
        form_note=t.form_note,
        master_verifies=t.master_verifies,
    )


def _err(status: int, kind: str, message: str) -> Exception:
    from fastapi import HTTPException

    return HTTPException(status, {"error": kind, "message": message})


def create_router(engine: ChecklistEngine, directory: CrewDirectory) -> Any:
    from fastapi import APIRouter, Response

    router = APIRouter(prefix="/v1/checklists", tags=["checklists"])

    def officer(officer_id: str) -> str:
        cred = directory.get(officer_id)
        if cred is None or not cred.member.active:
            raise _err(404, "unknown_user", f"no active crew member {officer_id}")
        return officer_id

    def run(run_id: UUID) -> tuple[ChecklistTemplate, RunState]:
        try:
            state = engine.run_state(run_id)
        except KeyError:
            raise _err(404, "unknown_run", f"no checklist run {run_id}") from None
        return engine.templates[state.template_id], state

    def step(run_id: UUID, action: Any, item_id: str | None = None) -> RunView:
        template, _ = run(run_id)
        if item_id is not None and all(i.item_id != item_id for i in template.items):
            raise _err(404, "unknown_item", f"the checklist has no item {item_id}")
        try:
            result = action()
        except InvalidChecklistTransition as e:
            raise _err(409, "invalid_transition", str(e)) from None
        except ConcurrencyError:
            raise _err(409, "conflict", "the run changed on another device; read it again") from None
        state, pending = result if isinstance(result, tuple) else (result, None)
        return view(template, state, pending)

    @router.get("", response_model=list[ChecklistSummary])
    def checklists() -> list[ChecklistSummary]:
        open_runs: dict[str, RunState] = {s.template_id: s for s in engine.runs(status=RunStatus.IN_PROGRESS)}
        return [
            ChecklistSummary(
                template_id=t.template_id,
                version=t.version,
                title=t.title,
                run=RunSummary(run_id=s.run_id, status=s.status, items=s.items)
                if (s := open_runs.get(t.template_id))
                else None,
                item_count=len(t.items),
                category=t.category,
                priority=t.priority,
                description=t.description,
                scope=t.scope,
            )
            for t in engine.templates.values()
        ]

    @router.get("/runs/{run_id}", response_model=RunView)
    def get_run(run_id: UUID) -> RunView:
        t, s = run(run_id)
        return view(t, s)

    @router.post("/{template_id}/runs", response_model=RunView, status_code=201)
    def start(template_id: str, body: Officer, response: Response) -> RunView:
        if template_id not in engine.templates:
            raise _err(404, "unknown_template", f"no checklist {template_id}")
        who = officer(body.officer_id)
        open_runs = engine.runs(template_id, RunStatus.IN_PROGRESS)
        if open_runs:
            response.status_code = 200
            return view(engine.templates[template_id], open_runs[-1])
        return view(engine.templates[template_id], engine.start(template_id, who))

    @router.post("/runs/{run_id}/items/{item_id}/complete", response_model=RunView)
    def complete_item(run_id: UUID, item_id: str, body: ItemBody) -> RunView:
        who = officer(body.officer_id)
        return step(
            run_id, lambda: engine.complete_item(run_id, item_id, who, body.note.strip(), body.answer.strip()), item_id
        )

    @router.post("/runs/{run_id}/items/complete-many", response_model=RunView)
    def complete_many(run_id: UUID, body: ManyBody) -> RunView:
        who = officer(body.officer_id)
        template, _ = run(run_id)
        unknown = [i for i in body.item_ids if all(t.item_id != i for t in template.items)]
        if unknown:
            raise _err(404, "unknown_item", f"the checklist has no item {unknown[0]}")
        return step(run_id, lambda: engine.complete_items(run_id, body.item_ids, who))

    @router.post("/runs/{run_id}/items/{item_id}/not-applicable", response_model=RunView)
    def not_applicable(run_id: UUID, item_id: str, body: ReasonBody) -> RunView:
        who = officer(body.officer_id)
        return step(run_id, lambda: engine.mark_not_applicable(run_id, item_id, who, body.reason.strip()), item_id)

    @router.post("/runs/{run_id}/complete", response_model=RunView)
    def complete(run_id: UUID, body: Officer) -> RunView:
        who = officer(body.officer_id)
        return step(run_id, lambda: engine.complete(run_id, who))

    @router.post("/runs/{run_id}/abandon", response_model=RunView)
    def abandon(run_id: UUID, body: ReasonBody) -> RunView:
        who = officer(body.officer_id)
        return step(run_id, lambda: engine.abandon(run_id, who, body.reason.strip()))

    return router


__all__ = ["create_router", "load_templates", "template_problems", "view"]
