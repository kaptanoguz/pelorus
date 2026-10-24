"""What the manual entry form offers to pick instead of type.

The ship's own data fills the pick lists: the ports of the voyage plan and
the ports used before, the tanks of the tank list and those used before, the
crew on board. Which field takes which list is decided by the field's name
(the code tables use the same names across books). A pick list never
restricts a field except where the voyage plan has a next step (the cargo
form): the form shows the planned value first and lets the officer switch to
"not in the plan", so a late or unplanned call can still be entered.

Route: ``GET /v1/form-options?book=&entry_code=``.
"""

# No `from __future__ import annotations`: FastAPI reads the annotations at runtime.

from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel, Field

from .auth.crew import CrewDirectory
from .auth.roles import Role
from .checklist import ChecklistEngine, RunState, RunStatus
from .logbook import Logbook
from .models import Book
from .tank_groups import fixed_tanks
from .tank_soundings import RobConfig
from .voyage import COMMENCED, COMPLETED, DISCHARGING, LOADING, VoyageService

REF_FIELD = "checklist_ref"
PORT_FIELDS = frozenset({"port", "from_port", "to_port", "place_of_loading", "place"})
TANK_FIELDS = frozenset(
    {
        "tank",
        "tanks",
        "from_tank",
        "from_tanks",
        "to_tank",
        "to_tanks",
        "slop_tank",
        "slop_tanks",
        "fuel_tanks",
        "lube_tanks",
        "low_sulphur_tanks",
        "cleaning_water_tanks",
    }
)
CREW_FIELDS = frozenset(
    {
        "handed_over_by",
        "taken_over_by",
        "duty_engineer",
        "cargo_watch",
        "helmsman",
        "participants",
        "bridge_team",
        "approved_by",
        "port_official",
    }
)
# Person fields that only make sense for some roles. A field absent here lists every active crew member.
# The role set may depend on the book (a watch handover is deck or engine). Should nobody hold the roles
# (crew not assigned yet), the field falls back to everyone rather than offering an empty list.
_DECK_ROLES = frozenset({Role.OOW, Role.MASTER})
_ENGINE_ROLES = frozenset({Role.DUTY_ENGINEER, Role.CHIEF_ENGINEER})
_HANDOVER_ROLES: dict[Book, frozenset[Role]] = {Book.DECK: _DECK_ROLES, Book.ENGINE: _ENGINE_ROLES}
CREW_ROLE_FILTERS: dict[str, Callable[[Book], frozenset[Role] | None]] = {
    "handed_over_by": lambda book: _HANDOVER_ROLES.get(book),
    "taken_over_by": lambda book: _HANDOVER_ROLES.get(book),
    "duty_engineer": lambda book: _ENGINE_ROLES,
    "cargo_watch": lambda book: _DECK_ROLES,
    "approved_by": lambda book: frozenset({Role.MASTER}),
}
MULTI_FIELDS = frozenset(
    {
        "tanks",
        "from_tanks",
        "to_tanks",
        "slop_tanks",
        "fuel_tanks",
        "lube_tanks",
        "low_sulphur_tanks",
        "participants",
        "bridge_team",
        "cleaning_water_tanks",
    }
)


class FieldOptions(BaseModel):
    source: Literal["ports", "tanks", "crew", "choices", "checklists"]
    options: list[str]
    multi: bool = False
    all_options: list[str] = Field(
        default_factory=list,
        description="Wider list to switch to when the planned value is not the one (not in the plan).",
    )
    default: str | None = None
    templates: list[str] = Field(
        default_factory=list,
        description="Checklist templates this field cites (source 'checklists'), the one that fits the ship first.",
    )


class FormOptions(BaseModel):
    fields: dict[str, FieldOptions]
    hint: str | None = Field(default=None, description="One line on why the form offers what it does.")


def _uniq(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out = []
    for i in items:
        k = " ".join(i.split()).casefold()
        if k and k not in seen:
            seen.add(k)
            out.append(" ".join(i.split()))
    return out


class FormOptionsService:
    def __init__(
        self,
        logbook: Logbook,
        directory: CrewDirectory,
        voyage: VoyageService,
        rob_config: Callable[[], RobConfig],
        tank_names: Callable[[], list[str]] = lambda: [],
        checklists: ChecklistEngine | None = None,
    ) -> None:
        self.logbook = logbook
        self.directory = directory
        self.voyage = voyage
        self.rob_config = rob_config
        self.tank_names = tank_names
        self.checklists = checklists

    def _history(self, names: frozenset[str]) -> list[str]:
        seen: list[str] = []
        for s in self.logbook.entries():
            for k, v in s.current.fields.items():
                if k in names and isinstance(v.value, str):
                    seen.extend(p.strip() for p in v.value.split(",") if p.strip())
        return seen

    def ports(self) -> tuple[list[str], list[str]]:
        """(planned ports in plan order, every port known: planned first, then used before)."""
        view = self.voyage.view()
        planned = _uniq([p.name for p in view.plan.ports]) if view.plan else []
        return planned, _uniq([*planned, *self._history(PORT_FIELDS)])

    def tanks(self) -> list[str]:
        configured = [t.name for t in self.rob_config().tanks]
        return _uniq([*configured, *self.tank_names(), *self._history(TANK_FIELDS)])

    def crew(self, roles: frozenset[Role] | None = None) -> list[str]:
        active = [m for m in self.directory.members() if m.active]
        if roles:
            fitting = [m for m in active if roles & set(m.roles)]
            if fitting:
                return [m.name for m in fitting]
        return [m.name for m in active]

    def for_code(self, book: Book, entry_code: str, field_names: list[str]) -> FormOptions:
        planned, all_ports = self.ports()
        tanks = fixed_tanks(book, entry_code) or self.tanks()
        out: dict[str, FieldOptions] = {}
        for name in field_names:
            if name in PORT_FIELDS and all_ports:
                out[name] = FieldOptions(source="ports", options=all_ports)
            elif name in TANK_FIELDS and tanks:
                out[name] = FieldOptions(source="tanks", options=tanks, multi=name in MULTI_FIELDS)
            elif name in CREW_FIELDS:
                pick = CREW_ROLE_FILTERS.get(name)
                crew = self.crew(pick(book) if pick else None)
                if crew:
                    out[name] = FieldOptions(source="crew", options=crew, multi=name in MULTI_FIELDS)
        hint = None
        if book is Book.DECK and entry_code == "CARGO_OPS":
            hint = self._cargo(out, planned, all_ports)
        if book is Book.DECK and REF_FIELD in field_names:
            hint = self._form_refs(entry_code, out)
        return FormOptions(fields=out, hint=hint)

    def vessel_mode(self) -> Literal["sea", "anchor", "port"] | None:
        """What the last status line says the ship is doing: at sea, at anchor, or alongside. None if unknown."""
        for s in sorted(self.logbook.entries(), key=lambda s: s.current.occurred_at, reverse=True):
            e = s.current
            if e.book is not Book.DECK:
                continue
            if e.entry_code == "VESSEL_STATUS":
                status = e.fields.get("status")
                value = status.value if status else None
                return {"At sea": "sea", "At anchor": "anchor", "Alongside": "port"}.get(str(value))
            if e.entry_code == "ANCHORING":
                op = e.fields.get("operation")
                if op and op.value == "Let go":
                    return "anchor"
                if op and op.value == "Brought up":
                    return "sea"
        return None

    def _form_refs(self, entry_code: str, out: dict[str, FieldOptions]) -> str | None:
        """The completed company forms this deck line can cite (the form reference), newest first, the ones that
        fit what the ship is doing first. Seagoing and anchor forms are separate: a watch handed over at sea cites
        the change-of-watch form, one handed over at anchor cites the anchor watch form."""
        if self.checklists is None:
            return None
        templates = {t.template_id: t for t in self.checklists.templates.values() if entry_code in t.logs_under}
        if not templates:
            return None
        mode = self.vessel_mode()
        runs: list[tuple[RunState, str]] = [
            (r, f"{templates[r.template_id].title} · {r.finished_at:%d-%b-%Y %H:%M}Z · {str(r.run_id)[:8]}")
            for r in self.checklists.runs(status=RunStatus.COMPLETED)
            if r.template_id in templates and r.finished_at is not None
        ]
        runs.sort(key=lambda x: (templates[x[0].template_id].scope != mode, -x[0].finished_at.timestamp()))  # type: ignore[union-attr]
        fitting = [label for r, label in runs if templates[r.template_id].scope == mode]
        out[REF_FIELD] = FieldOptions(
            source="checklists",
            options=[label for _, label in runs[:12]],
            default=fitting[0] if fitting else None,
            templates=[t.template_id for t in sorted(templates.values(), key=lambda t: t.scope != mode)],
        )
        wanted = [t for t in templates.values() if mode is None or t.scope == mode]
        names = " or ".join(t.title for t in wanted)
        place = {"sea": "at sea", "anchor": "at anchor", "port": "alongside"}.get(mode or "", "")
        if fitting:
            return f"Form reference: {fitting[0].split(' · ')[0]} is completed. The ship is {place}." if place else None
        return (
            f"The ship is {place}: cite {names}. No completed one yet. Fill it under Tasks, then pick it here."
            if place
            else f"Cite the completed form ({names}) as the form reference, or leave it empty."
        )

    def _cargo(self, out: dict[str, FieldOptions], planned: list[str], all_ports: list[str]) -> str:
        view = self.voyage.view()
        if view.plan is None:
            return "No voyage plan yet. Set the ports under Voyage and this form will offer them in order."
        nxt = view.next
        if nxt is None:
            return "Every loading and discharge step of the voyage plan is done. Set a new plan for the next voyage."
        verb = "loading" if nxt.direction == LOADING else "discharging"
        done = [s for s in view.steps if s.status == "done" and s.direction]
        out["direction"] = FieldOptions(
            source="choices",
            options=[nxt.direction or LOADING],
            all_options=[LOADING, DISCHARGING],
            default=nxt.direction,
        )
        out["port"] = FieldOptions(
            source="ports",
            options=[nxt.port],
            all_options=all_ports,
            default=nxt.port,
        )
        out["operation"] = FieldOptions(
            source="choices",
            options=[COMPLETED] if nxt.status == "in_progress" else [COMMENCED],
            all_options=[COMMENCED, COMPLETED, "Hatches opened", "Hatches closed"],
            default=COMPLETED if nxt.status == "in_progress" else COMMENCED,
        )
        after = ", ".join(f"{s.direction.lower()} at {s.port}" for s in done) if done else None  # type: ignore[union-attr]
        state = "in progress" if nxt.status == "in_progress" else "next"
        return f"Voyage plan: {state} is {verb} at {nxt.port}." + (f" Done: {after}." if after else "")
