"""Routes of the bridge To-do list and the engine statusboard.

- ``GET /v1/todos``: reminders due now and next, derived from the schedule and the event log
- ``GET /v1/todos/schedule``: the reminder rules (defaults, or as the master saved them)
- ``PUT /v1/todos/schedule``: change times / switch rules off. The master's PIN. 401/423/403 as on ``/v1/auth``.
- ``DELETE /v1/todos/schedule``: back to the defaults. The master's PIN in the body.
- ``GET /v1/statusboard``: running hours, fuel consumption and tank levels, only from the log and tank soundings

The shapes are in ``tasks_models``; the rules in ``tasks_service``.
"""

# No `from __future__ import annotations`: FastAPI reads the annotations at runtime.

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .tasks_models import ScheduleBody, ScheduleView, Statusboard, TodoList
from .tasks_service import StatusboardService, TodoService, UnknownRule


class PinBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    officer_id: str = Field(min_length=1)
    pin: str = Field(min_length=4, max_length=6)


def create_router(todos: TodoService, board: StatusboardService, auth: Any) -> Any:
    from fastapi import APIRouter

    from pelorus_core.auth.api import _err, _guard

    router = APIRouter(prefix="/v1", tags=["tasks"])

    @router.get("/todos", response_model=TodoList)
    def get_todos() -> TodoList:
        return todos.todos()

    @router.get("/todos/schedule", response_model=ScheduleView)
    def get_schedule() -> ScheduleView:
        return todos.schedule()

    @router.put("/todos/schedule", response_model=ScheduleView)
    def put_schedule(body: ScheduleBody) -> ScheduleView:
        member = _guard(lambda: auth.verify_master(body.officer_id, body.pin))
        try:
            return todos.save_schedule(body.rules, member.name)
        except (UnknownRule, ValueError) as e:
            raise _err(422, "invalid", str(e)) from e

    @router.delete("/todos/schedule", response_model=ScheduleView)
    def delete_schedule(body: PinBody) -> ScheduleView:
        member = _guard(lambda: auth.verify_master(body.officer_id, body.pin))
        return todos.reset_schedule(member.name)

    @router.get("/statusboard", response_model=Statusboard)
    def get_statusboard() -> Statusboard:
        return board.board()

    return router
