"""Data models of the bridge To-do list and the engine Statusboard.

Nothing here is stored as a record of its own. A to-do is *derived*: a reminder rule says when something is
due, and the event log says whether it was done (a draft of that kind exists since the due time). The
statusboard only shows figures that already live in the log (engine log hours, tank soundings); a figure
nobody has entered is absent, never estimated.
"""

# No `from __future__ import annotations`: FastAPI reads the annotations at runtime.

import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .events import TankProduct
from .models import Book

_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")

TodoState = Literal["upcoming", "due", "overdue", "done"]
TodoSource = Literal["schedule", "voyage", "tanks"]


class TodoAction(BaseModel):
    """What tapping a to-do does on the bridge. Always opens a PENDING draft or a screen; never signs."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["quick_event", "form", "view"]
    quick_event: str | None = Field(default=None, description="Quick event button id (kind quick_event).")
    book: Book | None = Field(default=None, description="Book of the manual entry form (kind form).")
    entry_code: str | None = None
    defaults: dict[str, str] = Field(default_factory=dict, description="Form values filled in when it opens.")
    view: str | None = Field(default=None, description="Bridge screen to open (kind view).")


class ReminderMatch(BaseModel):
    """Which log entry counts as 'done' for a rule."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    book: Book
    entry_code: str
    field: str | None = None
    equals: str | None = None


class ReminderRule(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    rule_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    label: str
    detail: str = ""
    enabled: bool = True
    times: tuple[str, ...] = Field(default=(), description="Ship's time, HH:MM, every day.")
    every_hours: int | None = Field(
        default=None, ge=1, le=12, description="Alternative to times: from 00:00 every n hours."
    )
    lead_min: int = Field(default=10, ge=0, le=120, description="The to-do turns 'due' this long before its time.")
    grace_min: int = Field(default=30, ge=0, le=720, description="After this long past its time it is 'overdue'.")
    match: ReminderMatch
    action: TodoAction

    @field_validator("times")
    @classmethod
    def _times(cls, v: tuple[str, ...]) -> tuple[str, ...]:
        for t in v:
            if not _HHMM.match(t):
                raise ValueError(f"'{t}' is not a time of day (HH:MM)")
        return tuple(sorted(set(v)))

    @model_validator(mode="after")
    def _one_schedule(self) -> "ReminderRule":
        if bool(self.times) == (self.every_hours is not None):
            raise ValueError(f"{self.rule_id}: give either times or every_hours")
        return self


class RuleOverride(BaseModel):
    """What the master may change on a default rule: whether it runs and when. Not what it opens."""

    model_config = ConfigDict(extra="forbid")

    rule_id: str
    enabled: bool = True
    times: tuple[str, ...] = ()
    every_hours: int | None = Field(default=None, ge=1, le=12)
    grace_min: int | None = Field(default=None, ge=0, le=720)


class TodoItem(BaseModel):
    todo_id: str = Field(description="Rule id plus the due time: stable for one occurrence.")
    rule_id: str | None = None
    label: str
    detail: str = ""
    state: TodoState
    due_at: datetime
    done_at: datetime | None = None
    source: TodoSource
    book: Book | None = None
    action: TodoAction


class TodoList(BaseModel):
    generated_at: datetime
    ship_time_offset_min: int
    items: list[TodoItem]


class ScheduleView(BaseModel):
    rules: list[ReminderRule]
    customised: bool
    updated_at: datetime | None = None
    updated_by: str | None = None


class ScheduleBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    officer_id: str = Field(min_length=1)
    pin: str = Field(min_length=4, max_length=6)
    rules: list[RuleOverride] = Field(max_length=40)


# --- statusboard ---------------------------------------------------------------------------------------

EntryStateName = Literal["pending", "approved", "signed", "amended"]


class EngineHours(BaseModel):
    unit: str = Field(description="'Main engine' or the auxiliary engine's name as typed in the log.")
    hours: float
    recorded_at: datetime
    entry_id: str
    entry_state: EntryStateName
    delta_h: float | None = Field(default=None, description="Counter change since the reading before.")
    over_h: float | None = Field(default=None, description="Hours between the two readings.")
    per_24h: float | None = Field(default=None, description="Counter change scaled to 24 h; only over 1 h or more.")


class FuelTankUse(BaseModel):
    tank_id: str
    name: str
    consumed_m3: float
    consumed_t: float | None
    since_hours: float


class FuelProduct(BaseModel):
    product: TankProduct
    tanks: list[FuelTankUse]
    per_24h_m3: float
    per_24h_t: float | None


class TankLevel(BaseModel):
    tank_id: str
    name: str
    product: TankProduct
    fill_percent: float | None
    rob_m3: float | None
    capacity_m3: float
    level: Literal["ok", "low", "critical", "unknown"]
    age_hours: float | None


class Statusboard(BaseModel):
    generated_at: datetime
    running_hours: list[EngineHours]
    fuel: list[FuelProduct]
    fuel_note: str | None = Field(default=None, description="Why a tank is not in the consumption figures.")
    tanks: list[TankLevel]
    alerts: list[str]
