"""HTTP routes the bridge UI needs around signing: the queue of entries
waiting for approval or signature, and the one-tap approve and reject (send back, or dismiss = terminate).

Signing itself is ``auth.api`` (``POST /v1/entries/{id}/sign``, PIN checked).
Approving and dismissing take no PIN (approving does not lock the entry),
but the officer must be an active crew member enrolled on board, and the
revision must be the one the officer saw. Errors use the same
``{"error": <kind>, "message": ...}`` shape as ``auth.api``:

- 403 ``not_authorized``: approve, dismiss and send-back follow the signing table
  (``auth.roles.ROLE_SIGNING_POLICY``): the officer needs a role that keeps the entry's book
- 404 ``unknown_entry`` / ``unknown_user``
- 409 ``stale_revision`` / ``invalid_transition``
- 422 ``invalid`` (e.g. the entry is incomplete)
- 422 ``validation_failed`` / ``acknowledgement_required`` with ``issues``
  (see ``validation.py``): approve is refused on any error, and on a
  chronology warning until ``late_entry_reason`` is given
"""

# No `from __future__ import annotations`: FastAPI reads the annotations at runtime.

from collections.abc import Callable
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from .auth.crew import CrewDirectory
from .auth.roles import ROLE_SIGNING_POLICY, Role
from .logbook import Logbook, NotAuthorized
from .models import Book, Officer, SourceKind
from .projection import EntryState, EntryStatus, InvalidTransition
from .validation import ValidationFailed, ValidationService, validation_error


class ApproveBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision: int = Field(ge=1)
    officer_id: str = Field(min_length=1)

    late_entry_reason: str | None = Field(default=None, max_length=500)


class DismissBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision: int = Field(ge=1)
    officer_id: str = Field(min_length=1)
    reason: str = Field(min_length=3)


class SensorFieldBody(BaseModel):
    """A value the officer reads off the instrument when the NMEA feed gave none."""

    model_config = ConfigDict(extra="forbid")

    revision: int = Field(ge=1)
    officer_id: str = Field(min_length=1)
    value: float


# Range of the navigation fields a draft takes from the NMEA snapshot.
SENSOR_RANGES: dict[str, tuple[float, float]] = {
    "latitude": (-90, 90),
    "longitude": (-180, 180),
    "sog": (0, 100),
    "cog": (0, 360),
    "heading": (0, 360),
    # The names the manual entry forms use (log code tables bind them to the NMEA keys sog_kn, cog_deg, ...).
    "speed_kn": (0, 100),
    "course_deg": (0, 360),
    "heading_deg": (0, 360),
    "depth_m": (0, 12000),
    "wind_dir_true_deg": (0, 360),
}
_SENSOR_SOURCES = {SourceKind.NMEA0183, SourceKind.NMEA2000, SourceKind.SIGNALK}


def _err(status: int, kind: str, message: str) -> Exception:
    from fastapi import HTTPException

    return HTTPException(status, {"error": kind, "message": message})


def create_router(logbook: Logbook, directory: CrewDirectory, validation: ValidationService | None = None) -> Any:
    from fastapi import APIRouter

    router = APIRouter(prefix="/v1/entries", tags=["entries"])

    def officer(officer_id: str) -> Officer:
        cred = directory.get(officer_id)
        if cred is None or not cred.member.active:
            raise _err(404, "unknown_user", f"no active crew member {officer_id}")
        return cred.member.officer()

    def require_book_role(entry_id: UUID, officer_id: str, master_may: bool = False) -> None:
        """The officer must hold a role that may sign the entry's book (the same table as signing).

        The master is not in the engine-side tables: the master's part there is the final approve or reject,
        so ``master_may`` lets the master through for dismiss and send-back on any book."""
        try:
            book = logbook.state(entry_id).current.book
        except KeyError as e:
            raise _err(404, "unknown_entry", f"no entry {entry_id}") from e
        cred = directory.get(officer_id)
        roles = frozenset(cred.member.roles) if cred is not None else frozenset()
        if master_may and Role.MASTER in roles:
            return
        if not roles & ROLE_SIGNING_POLICY.get(book, frozenset()):
            raise _err(403, "not_authorized", f"no role of this officer keeps the {book} book")

    def act(entry_id: UUID, revision: int, fn: Callable[[], EntryState]) -> EntryState:
        try:
            state = logbook.state(entry_id)
        except KeyError as e:
            raise _err(404, "unknown_entry", f"no entry {entry_id}") from e
        if state.revision != revision:
            raise _err(409, "stale_revision", f"entry is at revision {state.revision}, not {revision}; read it again")
        try:
            return fn()
        except InvalidTransition as e:
            raise _err(409, "invalid_transition", str(e)) from e
        except NotAuthorized as e:
            raise _err(403, "not_authorized", str(e)) from e
        except ValueError as e:
            raise _err(422, "invalid", str(e)) from e

    @router.get("/queue", response_model=list[EntryState])
    def queue(officer_id: str | None = None) -> list[EntryState]:
        """Drafts waiting for approval, and approved entries waiting for a signature.

        With ``officer_id`` the list is that officer's: the lines they opened, plus lines nobody on board
        can be named as the author of (old drafts; the bridge shows them as unassigned). The master sees
        every line; the chief engineer every engine log line and their own. Without ``officer_id`` it is the
        whole queue (tools, the office). 404 ``unknown_user`` for someone not on board."""
        waiting = [s for s in logbook.entries() if s.status in (EntryStatus.PENDING, EntryStatus.APPROVED)]
        if officer_id is None:
            return waiting
        who = directory.get(officer_id)
        if who is None or not who.member.active:
            raise _err(404, "unknown_user", f"no active crew member {officer_id}")
        roles = who.member.roles
        if Role.MASTER in roles:
            return waiting
        return [
            s
            for s in waiting
            if s.current.author_id == officer_id
            or (Role.CHIEF_ENGINEER in roles and s.current.book is Book.ENGINE)
            or directory.get(s.current.author_id) is None
        ]

    @router.post("/{entry_id}/approve", response_model=EntryState)
    def approve(entry_id: UUID, body: ApproveBody) -> EntryState:
        who = officer(body.officer_id)
        require_book_role(entry_id, body.officer_id)

        def run() -> EntryState:
            if validation is not None:
                try:
                    validation.require(entry_id, "approve", body.late_entry_reason)
                except ValidationFailed as e:
                    raise validation_error(e) from e
            return logbook.approve(entry_id, who, body.late_entry_reason)

        return act(entry_id, body.revision, run)

    @router.post("/{entry_id}/dismiss", response_model=EntryState)
    def dismiss(entry_id: UUID, body: DismissBody) -> EntryState:
        """Reject, terminate ("Terminate" on the bridge): the flow ends, the line stays on record as dismissed."""
        who = officer(body.officer_id)
        require_book_role(entry_id, body.officer_id, master_may=True)
        return act(entry_id, body.revision, lambda: logbook.dismiss(entry_id, who, body.reason))

    @router.post("/{entry_id}/send-back", response_model=EntryState)
    def send_back(entry_id: UUID, body: DismissBody) -> EntryState:
        """Reject, one step back: the line returns to a pending draft with the reason on record."""
        who = officer(body.officer_id)
        require_book_role(entry_id, body.officer_id, master_may=True)
        return act(entry_id, body.revision, lambda: logbook.send_back(entry_id, who, body.reason))

    @router.patch("/{entry_id}/fields/{name}", response_model=EntryState)
    def set_sensor_field(entry_id: UUID, name: str, body: SensorFieldBody) -> EntryState:
        """Manual fallback for a draft field the NMEA feed did not fill.

        Writes a correction (a new revision of the draft, source ``officer``);
        the draft's NMEA snapshot is left as captured, so the record still
        shows that the sensor gave nothing. Only a PENDING draft, and only a
        field that names an NMEA value and has none.
        """
        who = officer(body.officer_id)
        try:
            state = logbook.state(entry_id)
        except KeyError as e:
            raise _err(404, "unknown_entry", f"no entry {entry_id}") from e
        if who.rank not in logbook.signing_policy.get(state.current.book, frozenset()):
            raise _err(403, "not_authorized", f"{who.rank} does not keep the {state.current.book} log")
        if state.status is not EntryStatus.PENDING:
            raise _err(409, "invalid_transition", "only a pending draft can be filled in")
        current = state.current.fields.get(name)
        if name not in SENSOR_RANGES or current is None or current.source not in _SENSOR_SOURCES:
            raise _err(422, "invalid", f"{name} is not a sensor field of this draft")
        if current.value is not None:
            raise _err(409, "has_sensor_value", f"{name} already has a sensor value")
        low, high = SENSOR_RANGES[name]
        if not (low <= body.value <= high):
            raise _err(422, "invalid", f"{name} must be between {low:g} and {high:g}")
        return act(
            entry_id,
            body.revision,
            lambda: logbook.correct(
                entry_id,
                f"fields.{name}",
                body.value,
                "Entered by hand: no value from the NMEA feed",
                who.officer_id,
                amended_unit=current.unit,
            ),
        )

    return router
