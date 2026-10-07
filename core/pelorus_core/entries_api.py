"""HTTP routes the bridge UI needs around signing: the queue of entries
waiting for approval or signature, and the one-tap approve and dismiss.

Signing itself is ``auth.api`` (``POST /v1/entries/{id}/sign``, PIN checked).
Approving and dismissing take no PIN (approving does not lock the entry),
but the officer must be an active crew member enrolled on board, and the
revision must be the one the officer saw. Errors use the same
``{"error": <kind>, "message": ...}`` shape as ``auth.api``:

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
from .logbook import Logbook, NotAuthorized
from .models import Officer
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
    def queue() -> list[EntryState]:
        """Drafts waiting for approval, and approved entries waiting for a signature."""
        return [s for s in logbook.entries() if s.status in (EntryStatus.PENDING, EntryStatus.APPROVED)]

    @router.post("/{entry_id}/approve", response_model=EntryState)
    def approve(entry_id: UUID, body: ApproveBody) -> EntryState:
        who = officer(body.officer_id)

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
        who = officer(body.officer_id)
        return act(entry_id, body.revision, lambda: logbook.dismiss(entry_id, who, body.reason))

    return router
