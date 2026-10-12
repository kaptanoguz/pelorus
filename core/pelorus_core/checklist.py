"""Checklist engine: checklists as state machines that drop Pending Entries.

A checklist run moves

    NOT_STARTED --start--> IN_PROGRESS --complete--> COMPLETED
                           IN_PROGRESS --abandon---> ABANDONED

and each item moves OPEN -> DONE or OPEN -> NOT_APPLICABLE (with a reason).

When an item marked ``is_log_trigger`` is done (e.g. "Steering gear tested"),
or when a run whose template has a ``completion_log`` is completed (e.g. the
pre-arrival checklist), the engine writes a LogCreated event. That entry is
PENDING and shows in the PendingLogQueue; it joins the deck or engine log only
when the officer approves it, and is locked only when signed.

Runs are event-sourced on their own stream, so the checklist itself has the
same audit trail as the log.

An item is a plain check (done / not applicable) or, for the company forms
the bridge fills in, carries an answer: yes / no, a number, a choice or
free text (``kind``). Items are grouped by ``section`` so a long form reads
like the paper one. A completed run is referenced from the deck log line it
belongs to (watch handover, anchoring) by its ``form_ref``.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID, uuid4

from pydantic import AwareDatetime, Field, model_validator

from .events import (
    ChecklistAbandoned,
    ChecklistCompleted,
    ChecklistEvent,
    ChecklistItemCompleted,
    ChecklistItemNotApplicable,
    ChecklistStarted,
    NewEvent,
)
from .logbook import Logbook
from .models import Book, FieldValue, LogEntry, Model, NmeaSnapshot, OriginRef, Scalar, SourceKind

# --- templates ----------------------------------------------------------------

NMEA_KEYS = (
    "latitude",
    "longitude",
    "cog_deg",
    "sog_kn",
    "heading_deg",
    "wind_dir_true_deg",
    "wind_speed_kn",
    "depth_m",
    "engine_hours",
)


# What a completion line can take from the run itself.
RUN_KEYS = ("summary", "satisfactory", "exceptions", "run_ref")


class FieldBinding(Model):
    """Where a field in the pending entry gets its draft value."""

    source: str = Field(pattern=r"^(nmea|item_note|constant|run)$")
    key: str | None = Field(
        default=None,
        description="NmeaSnapshot attribute when source='nmea'; one of RUN_KEYS when source='run'.",
    )
    value: Scalar = None
    unit: str | None = None

    @model_validator(mode="after")
    def _valid(self) -> FieldBinding:
        if self.source == "nmea" and self.key not in NMEA_KEYS:
            raise ValueError(f"nmea binding key must be one of {NMEA_KEYS}")
        if self.source == "run" and self.key not in RUN_KEYS:
            raise ValueError(f"run binding key must be one of {RUN_KEYS}")
        return self


class LogTemplate(Model):
    book: Book
    entry_code: str = Field(min_length=1)
    title: str = Field(min_length=1)
    fields: dict[str, FieldBinding] = Field(default_factory=dict)
    remarks: str = ""


ItemKind = Literal["check", "yes_no", "text", "number", "choice"]


class ChecklistItem(Model):
    item_id: str = Field(min_length=1)
    text: str = Field(min_length=1)
    required: bool = True
    is_log_trigger: bool = False
    log_template: LogTemplate | None = None
    section: str = Field(default="", description="Heading of the group on the form this item sits under.")
    kind: ItemKind = Field(
        default="check",
        description="check: done / not applicable. yes_no, number, choice and text carry an answer.",
    )
    unit: str | None = Field(default=None, description="Unit of a number answer.")
    choices: tuple[str, ...] = ()
    hint: str = Field(default="", description="A line under the item: what to enter, or the condition it applies in.")

    @model_validator(mode="after")
    def _valid(self) -> ChecklistItem:
        if self.is_log_trigger and self.log_template is None:
            raise ValueError(f"item {self.item_id}: is_log_trigger needs a log_template")
        if (self.kind == "choice") != bool(self.choices):
            raise ValueError(f"item {self.item_id}: a choice needs choices, and only a choice has them")
        if self.unit is not None and self.kind != "number":
            raise ValueError(f"item {self.item_id}: only a number has a unit")
        if self.is_log_trigger and self.kind != "check":
            raise ValueError(f"item {self.item_id}: a log trigger is a plain check; its note is the result")
        return self


class ChecklistTemplate(Model):
    template_id: str = Field(min_length=1)
    version: int = Field(ge=1)
    title: str = Field(min_length=1)
    items: tuple[ChecklistItem, ...] = Field(min_length=1)
    completion_log: LogTemplate | None = None
    # Display only, for the bridge screen.
    category: str = ""
    description: str = ""
    priority: Literal["high", "medium", "low"] = "medium"
    scope: Literal["any", "sea", "anchor", "port"] = "any"
    form_note: str = Field(default="", description="The note printed at the foot of the company form.")
    master_verifies: bool = Field(default=False, description="The form is verified by the Master (page countersign).")
    logs_under: tuple[str, ...] = Field(
        default=(),
        description="Deck log codes whose line cites a completed run of this form (the form reference), "
        "e.g. WATCH_HANDOVER cites the change-of-watch form.",
    )

    @model_validator(mode="after")
    def _unique_items(self) -> ChecklistTemplate:
        ids = [i.item_id for i in self.items]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate item_id")
        return self

    def item(self, item_id: str) -> ChecklistItem:
        for i in self.items:
            if i.item_id == item_id:
                return i
        raise KeyError(item_id)


# --- run state machine --------------------------------------------------------


class RunStatus(StrEnum):
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    ABANDONED = "abandoned"


class ItemStatus(StrEnum):
    OPEN = "open"
    DONE = "done"
    NOT_APPLICABLE = "not_applicable"


class InvalidChecklistTransition(Exception):
    pass


class RunState(Model):
    run_id: UUID
    template_id: str
    template_version: int
    status: RunStatus
    items: dict[str, ItemStatus]
    notes: dict[str, str] = Field(default_factory=dict)
    answers: dict[str, str] = Field(default_factory=dict)
    started_by: str
    started_at: AwareDatetime
    finished_at: AwareDatetime | None = None


def check_answer(item: ChecklistItem, answer: str) -> str:
    """The answer as stored, or InvalidChecklistTransition if it does not fit the item."""
    answer = answer.strip()
    if item.kind == "check":
        if answer:
            raise InvalidChecklistTransition(f"item {item.item_id} takes no answer")
        return ""
    if not answer:
        raise InvalidChecklistTransition(f"item {item.item_id} needs an answer")
    if item.kind == "yes_no":
        answer = answer.lower()
        if answer not in ("yes", "no"):
            raise InvalidChecklistTransition(f"item {item.item_id}: answer yes or no")
    elif item.kind == "number":
        try:
            float(answer.replace(",", "."))
        except ValueError:
            raise InvalidChecklistTransition(f"item {item.item_id}: {answer!r} is not a number") from None
    elif item.kind == "choice" and answer not in item.choices:
        raise InvalidChecklistTransition(f"item {item.item_id}: choose one of {', '.join(item.choices)}")
    return answer


def run_values(template: ChecklistTemplate, state: RunState) -> dict[str, str]:
    """What a completion line can bind (RUN_KEYS): counts, whether anything failed, and the exceptions."""
    done = sum(1 for s in state.items.values() if s is ItemStatus.DONE)
    na = [i for i in template.items if state.items[i.item_id] is ItemStatus.NOT_APPLICABLE]
    no = [i for i in template.items if state.answers.get(i.item_id) == "no"]
    yes = done - len(no)
    summary = f"{yes} yes, {len(na)} N/A" + (f", {len(no)} no" if no else "")
    exceptions = [
        f"No: {i.text[:70]}" + (f" ({state.notes[i.item_id]})" if state.notes.get(i.item_id) else "") for i in no
    ]
    exceptions += [f"N/A: {i.text[:70]} ({state.notes.get(i.item_id, '')})" for i in na]
    return {
        "summary": summary,
        "satisfactory": "Defect found" if no else "Satisfactory",
        "exceptions": "; ".join(exceptions),
        "run_ref": str(state.run_id)[:8],
    }


def apply_run(template: ChecklistTemplate, state: RunState | None, event: ChecklistEvent) -> RunState:
    if state is None:
        if not isinstance(event, ChecklistStarted):
            raise InvalidChecklistTransition(f"{event.event_type} before ChecklistStarted")
        if (event.template_id, event.template_version) != (template.template_id, template.version):
            raise InvalidChecklistTransition("run was started from a different template version")
        return RunState(
            run_id=event.run_id,
            template_id=event.template_id,
            template_version=event.template_version,
            status=RunStatus.IN_PROGRESS,
            items={i.item_id: ItemStatus.OPEN for i in template.items},
            started_by=event.started_by,
            started_at=event.started_at,
        )
    if isinstance(event, ChecklistStarted):
        raise InvalidChecklistTransition("run already started")
    if state.status is not RunStatus.IN_PROGRESS:
        raise InvalidChecklistTransition(f"run is {state.status}")

    if isinstance(event, ChecklistItemCompleted | ChecklistItemNotApplicable):
        if event.item_id not in state.items:
            raise InvalidChecklistTransition(f"unknown item {event.item_id}")
        if state.items[event.item_id] is not ItemStatus.OPEN:
            raise InvalidChecklistTransition(f"item {event.item_id} is already {state.items[event.item_id]}")
        if isinstance(event, ChecklistItemCompleted):
            answer = check_answer(template.item(event.item_id), event.answer)
            return state.model_copy(
                update={
                    "items": {**state.items, event.item_id: ItemStatus.DONE},
                    "notes": {**state.notes, event.item_id: event.note},
                    "answers": {**state.answers, event.item_id: answer} if answer else state.answers,
                }
            )
        if template.item(event.item_id).is_log_trigger:
            # N/A on a trigger item would silently skip a log line: complete it, or abandon the run with a reason.
            raise InvalidChecklistTransition(f"item {event.item_id} writes a log entry and cannot be marked N/A")
        return state.model_copy(
            update={
                "items": {**state.items, event.item_id: ItemStatus.NOT_APPLICABLE},
                "notes": {**state.notes, event.item_id: event.reason},
            }
        )

    if isinstance(event, ChecklistCompleted):
        missing = [i.item_id for i in template.items if i.required and state.items[i.item_id] is ItemStatus.OPEN]
        if missing:
            raise InvalidChecklistTransition(f"required items still open: {', '.join(missing)}")
        return state.model_copy(update={"status": RunStatus.COMPLETED, "finished_at": event.completed_at})

    if isinstance(event, ChecklistAbandoned):
        return state.model_copy(update={"status": RunStatus.ABANDONED})

    raise InvalidChecklistTransition(f"unknown event {event!r}")


# --- engine -------------------------------------------------------------------


class ChecklistEngine:
    """Runs checklists and writes pending log entries through the Logbook."""

    def __init__(
        self,
        logbook: Logbook,
        templates: Mapping[str, ChecklistTemplate],
        snapshot_provider: Callable[[], NmeaSnapshot],
    ) -> None:
        self.logbook = logbook
        self.templates = templates
        self.snapshot_provider = snapshot_provider

    @property
    def store(self):
        return self.logbook.store

    def run_state(self, run_id: UUID) -> RunState:
        _, state, _ = self._load(run_id)
        assert state is not None
        return state

    def runs(self, template_id: str | None = None, status: RunStatus | None = None) -> list[RunState]:
        """Runs in start order, optionally of one template and in one status."""
        out = []
        for run_id in self.store.stream_ids("ChecklistStarted"):
            try:
                state = self.run_state(run_id)
            except (KeyError, InvalidChecklistTransition):
                continue  # a run of a template this ship no longer has, or of another version
            if (template_id is None or state.template_id == template_id) and (status is None or state.status is status):
                out.append(state)
        return out

    def start(self, template_id: str, actor_id: str) -> RunState:
        template = self.templates[template_id]
        run_id = uuid4()
        event = ChecklistStarted(
            run_id=run_id,
            template_id=template.template_id,
            template_version=template.version,
            started_by=actor_id,
            started_at=self.logbook.clock(),
        )
        state = apply_run(template, None, event)
        self._append(run_id, event, actor_id, expected_version=0)
        return state

    def complete_item(
        self, run_id: UUID, item_id: str, actor_id: str, note: str = "", answer: str = ""
    ) -> tuple[RunState, UUID | None]:
        """Mark an item done, with its answer if it is a form item. Returns the run state and the pending entry
        id, if the item triggers one."""
        template, state, version = self._load(run_id)
        now = self.logbook.clock()
        event = ChecklistItemCompleted(
            run_id=run_id, item_id=item_id, completed_by=actor_id, completed_at=now, note=note, answer=answer.strip()
        )
        new_state = apply_run(template, state, event)

        item = template.item(item_id)
        pending = None
        if item.is_log_trigger and item.log_template is not None:
            pending = self._pending_entry(
                item.log_template,
                actor_id,
                now,
                note,
                OriginRef(
                    kind="checklist_item",
                    checklist_run_id=run_id,
                    checklist_template_id=template.template_id,
                    checklist_item_id=item_id,
                ),
            )
        self._commit(run_id, event, actor_id, version, pending)
        return new_state, pending.entry_id if pending else None

    def complete_items(self, run_id: UUID, item_ids: list[str], actor_id: str) -> RunState:
        """Tick several plain checks at once ("everything in this section is in order"), in one transaction: all
        are stored or none. Items that carry an answer or write a log line are ticked one by one."""
        template, state, version = self._load(run_id)
        now = self.logbook.clock()
        batch = []
        for offset, item_id in enumerate(item_ids):
            item = template.item(item_id)
            if item.kind != "check" or item.is_log_trigger:
                raise InvalidChecklistTransition(f"item {item_id} must be ticked on its own")
            event = ChecklistItemCompleted(run_id=run_id, item_id=item_id, completed_by=actor_id, completed_at=now)
            state = apply_run(template, state, event)
            batch.append((self._new_event(run_id, event, actor_id), version + offset))
        if batch:
            self.store.append_batch(batch)
        assert state is not None
        return state

    def mark_not_applicable(self, run_id: UUID, item_id: str, actor_id: str, reason: str) -> RunState:
        template, state, version = self._load(run_id)
        event = ChecklistItemNotApplicable(
            run_id=run_id, item_id=item_id, marked_by=actor_id, marked_at=self.logbook.clock(), reason=reason
        )
        new_state = apply_run(template, state, event)
        self._append(run_id, event, actor_id, expected_version=version)
        return new_state

    def complete(self, run_id: UUID, actor_id: str) -> tuple[RunState, UUID | None]:
        """Complete the run. Returns the run state and the pending entry id, if the template writes one."""
        template, state, version = self._load(run_id)
        now = self.logbook.clock()
        event = ChecklistCompleted(run_id=run_id, completed_by=actor_id, completed_at=now)
        new_state = apply_run(template, state, event)

        pending = None
        if template.completion_log is not None:
            values = run_values(template, new_state)
            pending = self._pending_entry(
                template.completion_log,
                actor_id,
                now,
                "",
                OriginRef(
                    kind="checklist_completion", checklist_run_id=run_id, checklist_template_id=template.template_id
                ),
                values,
            )
        self._commit(run_id, event, actor_id, version, pending)
        return new_state, pending.entry_id if pending else None

    def abandon(self, run_id: UUID, actor_id: str, reason: str) -> RunState:
        template, state, version = self._load(run_id)
        event = ChecklistAbandoned(
            run_id=run_id, abandoned_by=actor_id, abandoned_at=self.logbook.clock(), reason=reason
        )
        new_state = apply_run(template, state, event)
        self._append(run_id, event, actor_id, expected_version=version)
        return new_state

    # --- internals -----------------------------------------------------------

    def _load(self, run_id: UUID) -> tuple[ChecklistTemplate, RunState | None, int]:
        history = self.store.read_stream(run_id)
        if not history:
            raise KeyError(run_id)
        first = history[0].payload
        assert isinstance(first, ChecklistStarted)
        template = self.templates[first.template_id]
        state = None
        for env in history:
            state = apply_run(template, state, env.payload)  # type: ignore[arg-type]
        return template, state, len(history)

    def _append(self, run_id: UUID, event: ChecklistEvent, actor_id: str, expected_version: int) -> None:
        self._commit(run_id, event, actor_id, expected_version, None)

    def _commit(
        self, run_id: UUID, event: ChecklistEvent, actor_id: str, expected_version: int, pending: LogEntry | None
    ) -> None:
        """Append the checklist event and its pending log entry in one transaction,
        so a completed trigger item can never exist without its log line."""
        batch = [(self._new_event(run_id, event, actor_id), expected_version)]
        if pending is not None:
            batch.append(self.logbook.prepare_create(pending, actor_id))
        self.store.append_batch(batch)

    def _new_event(self, run_id: UUID, event: ChecklistEvent, actor_id: str) -> NewEvent:
        return NewEvent(
            event_id=uuid4(),
            stream_id=run_id,
            vessel_imo=self.logbook.vessel_imo,
            actor_id=actor_id,
            device_id=self.logbook.device_id,
            origin=self.logbook.origin,
            recorded_at=self.logbook.clock(),
            payload=event,
        )

    def _pending_entry(
        self,
        tpl: LogTemplate,
        actor_id: str,
        occurred_at: datetime,
        note: str,
        origin_ref: OriginRef,
        run: Mapping[str, str] | None = None,
    ) -> LogEntry:
        snapshot = self.snapshot_provider()
        fields = {name: bind_field(b, snapshot, note, origin_ref, run) for name, b in tpl.fields.items()}
        entry = LogEntry(
            entry_id=uuid4(),
            vessel_imo=self.logbook.vessel_imo,
            book=tpl.book,
            entry_code=tpl.entry_code,
            title=tpl.title,
            occurred_at=occurred_at,
            fields=fields,
            remarks=" ".join(
                x
                for x in (tpl.remarks, f"Exceptions: {run['exceptions']}." if run and run.get("exceptions") else "")
                if x
            ),
            author_id=actor_id,
            nmea_snapshot=snapshot,
            origin_ref=origin_ref,
        )
        return entry


def bind_field(
    b: FieldBinding, snapshot: NmeaSnapshot, note: str, origin_ref: OriginRef, run: Mapping[str, str] | None = None
) -> FieldValue:
    if b.source == "nmea":
        if snapshot.status != "captured":
            return FieldValue(
                value=None, unit=b.unit, source=SourceKind.NMEA0183, source_ref=f"unavailable: {snapshot.reason}"
            )
        return FieldValue(
            value=getattr(snapshot, b.key),  # type: ignore[arg-type]
            unit=b.unit,
            source=_feed_kind(snapshot.feed),
            source_ref=f"{b.key} @ {snapshot.feed or 'unknown feed'} {snapshot.captured_at.isoformat()}",  # type: ignore[union-attr]
        )
    if b.source == "run":
        return FieldValue(
            value=(run or {}).get(b.key or "") or None,  # type: ignore[arg-type]
            unit=b.unit,
            source=SourceKind.CHECKLIST,
            source_ref=origin_ref.checklist_template_id,
        )
    if b.source == "item_note":
        return FieldValue(
            value=note or None, unit=b.unit, source=SourceKind.CHECKLIST, source_ref=origin_ref.checklist_item_id
        )
    return FieldValue(
        value=b.value, unit=b.unit, source=SourceKind.CONSTANT, source_ref=origin_ref.checklist_template_id
    )


def _feed_kind(feed: str | None) -> SourceKind:
    if feed and feed.startswith("signalk"):
        return SourceKind.SIGNALK
    if feed and feed.startswith("nmea2000"):
        return SourceKind.NMEA2000
    return SourceKind.NMEA0183
