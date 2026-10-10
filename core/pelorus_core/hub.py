"""Smart hub: the three or four log actions most useful for the ship's present state.

The state is read from the log, never guessed: the newest non-dismissed deck ``VESSEL_STATUS`` line (set by hand)
and whether the newest ``BUNKER_OPS`` line says bunkering commenced without a completed line after it. Which
actions go with which state is a Pelorus working choice, not a regulation; each suggestion only opens a PENDING
draft or a screen, like a to-do.

- ``GET /v1/hub``: the status, whether bunkering is open, and the suggestions
"""

# No `from __future__ import annotations`: FastAPI reads the annotations at runtime.

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel

from .logbook import Logbook
from .models import Book
from .tasks_models import TodoAction
from .tasks_service import HOURS_WINDOW, _live, recent_entries

BUNKER_OPEN = "Bunkering commenced"


class Suggestion(BaseModel):
    suggestion_id: str
    title: str
    reason: str
    emphasis: Literal["primary", "normal"] = "normal"
    action: TodoAction


class HubView(BaseModel):
    status: str | None
    status_at: datetime | None
    place: str | None
    bunkering_open: bool
    suggestions: list[Suggestion]


def _form(
    sid: str, title: str, reason: str, book: Book, code: str, defaults: dict[str, str] | None = None
) -> Suggestion:
    return Suggestion(
        suggestion_id=sid,
        title=title,
        reason=reason,
        action=TodoAction(kind="form", book=book, entry_code=code, defaults=defaults or {}),
    )


def _hourly() -> Suggestion:
    return _form("hourly_pos", "Hourly position", "Position and weather, deck log", Book.DECK, "HOURLY_POS")


def _handover() -> Suggestion:
    return _form("watch_handover", "Watch handover", "Deck log", Book.DECK, "WATCH_HANDOVER")


def _me() -> Suggestion:
    return _form("me_hours", "Main engine hours", "Engine log counter", Book.ENGINE, "ME_OPS")


def _ae() -> Suggestion:
    return _form("ae_hours", "Auxiliary engine hours", "Engine log counter", Book.ENGINE, "AE_OPS")


def _gmdss() -> Suggestion:
    return _form("gmdss_test", "Daily GMDSS test", "GMDSS log", Book.GMDSS, "GMDSS_TEST", {"test": "Daily test"})


BY_STATUS = {
    "At sea": lambda: [_hourly(), _handover(), _me(), _gmdss()],
    "At anchor": lambda: [
        _form("anchoring", "Anchoring", "Anchor position and details, deck log", Book.DECK, "ANCHORING"),
        _handover(),
        _hourly(),
        _ae(),
    ],
    "Alongside": lambda: [
        _form("cargo_ops", "Cargo operations", "Commenced / completed, deck log", Book.DECK, "CARGO_OPS"),
        _form(
            "bunker_start",
            "Bunkering commenced",
            "Times only; quantities go in the ORB",
            Book.DECK,
            "BUNKER_OPS",
            {"operation": BUNKER_OPEN},
        ),
        _form("drafts", "Drafts", "Arrival and departure drafts, deck log", Book.DECK, "DRAFTS"),
        _handover(),
    ],
    "Drifting": lambda: [_hourly(), _handover(), _me()],
    "In canal / river transit": lambda: [
        _form("canal", "Canal or river transit", "Deck log", Book.DECK, "CANAL_TRANSIT"),
        _hourly(),
        _handover(),
    ],
}


def _field(entry: Any, name: str) -> str | None:
    fv = entry.fields.get(name)
    return None if fv is None else str(fv.value)


class HubService:
    def __init__(self, logbook: Logbook) -> None:
        self.logbook = logbook

    def view(self) -> HubView:
        states = _live(recent_entries(self.logbook, HOURS_WINDOW))
        deck = sorted((s.current for s in states if s.current.book is Book.DECK), key=lambda e: e.occurred_at)
        status_line = next((e for e in reversed(deck) if e.entry_code == "VESSEL_STATUS" and _field(e, "status")), None)
        bunker = next((e for e in reversed(deck) if e.entry_code == "BUNKER_OPS" and _field(e, "operation")), None)
        status = _field(status_line, "status") if status_line else None
        bunkering = bunker is not None and _field(bunker, "operation") == BUNKER_OPEN
        if bunkering:
            picks = [
                _form(
                    "bunker_done",
                    "Complete bunkering",
                    "Bunkering is open; record the completed time",
                    Book.DECK,
                    "BUNKER_OPS",
                    {"operation": "Bunkering completed"},
                ).model_copy(update={"emphasis": "primary"}),
                Suggestion(
                    suggestion_id="sound_tanks",
                    title="Sound the tanks",
                    reason="Record the readings after bunkering",
                    action=TodoAction(kind="view", view="tanks"),
                ),
                _handover(),
            ]
        elif status in BY_STATUS:
            picks = BY_STATUS[status]()
        else:
            picks = [
                _form(
                    "set_status",
                    "Set the vessel status",
                    "At sea, at anchor, alongside: the hub follows it",
                    Book.DECK,
                    "VESSEL_STATUS",
                ),
                _handover(),
                _hourly(),
            ]
        if picks and picks[0].emphasis != "primary":
            picks[0] = picks[0].model_copy(update={"emphasis": "primary"})
        return HubView(
            status=status,
            status_at=status_line.occurred_at if status_line else None,
            place=_field(status_line, "place") if status_line else None,
            bunkering_open=bunkering,
            suggestions=picks[:4],
        )


def create_router(service: HubService) -> Any:
    from fastapi import APIRouter

    router = APIRouter(prefix="/v1", tags=["hub"])

    @router.get("/hub", response_model=HubView)
    def get_hub() -> HubView:
        return service.view()

    return router
