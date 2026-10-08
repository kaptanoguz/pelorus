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
from .logbook import Logbook
from .models import Book
from .tank_soundings import RobConfig
from .voyage import COMMENCED, COMPLETED, DISCHARGING, LOADING, VoyageService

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
    source: Literal["ports", "tanks", "crew", "choices"]
    options: list[str]
    multi: bool = False
    all_options: list[str] = Field(
        default_factory=list,
        description="Wider list to switch to when the planned value is not the one (not in the plan).",
    )
    default: str | None = None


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
    ) -> None:
        self.logbook = logbook
        self.directory = directory
        self.voyage = voyage
        self.rob_config = rob_config
        self.tank_names = tank_names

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

    def crew(self) -> list[str]:
        return [m.name for m in self.directory.members() if m.active]

    def for_code(self, book: Book, entry_code: str, field_names: list[str]) -> FormOptions:
        planned, all_ports = self.ports()
        tanks, crew = self.tanks(), self.crew()
        out: dict[str, FieldOptions] = {}
        for name in field_names:
            if name in PORT_FIELDS and all_ports:
                out[name] = FieldOptions(source="ports", options=all_ports)
            elif name in TANK_FIELDS and tanks:
                out[name] = FieldOptions(source="tanks", options=tanks, multi=name in MULTI_FIELDS)
            elif name in CREW_FIELDS and crew:
                out[name] = FieldOptions(source="crew", options=crew, multi=name in MULTI_FIELDS)
        hint = None
        if book is Book.DECK and entry_code == "CARGO_OPS":
            hint = self._cargo(out, planned, all_ports)
        return FormOptions(fields=out, hint=hint)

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
