"""HTTP routes for crew accounts and PIN signing, as an ``APIRouter``.

The ship-side application mounts it with ``app.include_router(create_router(...))``.
Signing is never queued offline by the UI: the request must reach this
server, which checks the PIN and the role before anything is written.

Errors carry ``{"error": <kind>, "message": ...}``:

- 401 ``invalid_pin`` with ``attempts_left`` (null for an unknown user)
- 423 ``locked`` with ``locked_until``
- 403 ``pin_change_required`` (the PIN is the temporary one from the office)
- 403 ``not_authorized`` (role may not sign this book, or master needed)
- 404 ``unknown_entry`` / ``unknown_user``
- 409 ``stale_revision`` / ``invalid_transition`` / ``already_enrolled``
- 422 ``invalid`` (weak PIN, incomplete entry, role not fit for rank)
- 422 ``validation_failed`` with ``issues`` (see ``validation.py``), checked
  before the PIN so a blocked line costs no attempt
"""

# No `from __future__ import annotations`: FastAPI reads the annotations at runtime.

from collections.abc import Callable
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from ..logbook import NotAuthorized
from ..models import Book, Rank, Signature
from ..projection import EntryState, InvalidTransition
from ..validation import ValidationFailed, ValidationService, validation_error
from .crew import CrewMember
from .roles import ROLE_RANKS, Role
from .service import AccountLocked, AuthService, InvalidPin, NotPermitted, PinChangeRequired
from .signing import SigningService, StaleRevision


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Credentials(_Body):
    user_id: str = Field(min_length=1)
    pin: str = Field(min_length=4, max_length=6)


class SignBody(_Body):
    """What the PinSignatureModal sends. ``revision`` is the one shown to the
    officer; ``role`` is optional when only one of their roles fits the book."""

    revision: int = Field(ge=1)
    signer_id: str = Field(min_length=1)
    pin: str = Field(min_length=4, max_length=6)
    role: Role | None = None


class EnrolBody(_Body):
    member: CrewMember
    pin: str
    authorized_by: Credentials | None = None


class UpdateMemberBody(_Body):
    authorized_by: Credentials
    roles: tuple[Role, ...] | None = None
    active: bool | None = None


class ChangePinBody(_Body):
    new_pin: str
    current_pin: str | None = None
    authorized_by: Credentials | None = None


class RenameBody(_Body):
    pin: str
    name: str = Field(min_length=1, max_length=80)


class SigningPolicy(BaseModel):
    role_ranks: dict[Role, list[Rank]]
    book_roles: dict[Book, list[Role]]


class SignResult(EntryState):
    """The entry after signing, plus the signature just written."""

    signature: Signature


def _err(status: int, kind: str, message: str, **extra: Any) -> Exception:
    from fastapi import HTTPException

    return HTTPException(status, {"error": kind, "message": message, **extra})


def _guard(fn: Callable[[], Any]) -> Any:
    """Map domain errors to HTTP errors in one place."""
    try:
        return fn()
    except InvalidPin as e:
        raise _err(401, "invalid_pin", str(e), attempts_left=e.attempts_left) from e
    except AccountLocked as e:
        raise _err(423, "locked", str(e), locked_until=e.until.isoformat()) from e
    except PinChangeRequired as e:
        raise _err(403, "pin_change_required", str(e)) from e
    except (NotAuthorized, NotPermitted) as e:
        raise _err(403, "not_authorized", str(e)) from e
    except StaleRevision as e:
        raise _err(409, "stale_revision", str(e)) from e
    except InvalidTransition as e:
        raise _err(409, "invalid_transition", str(e)) from e
    except ValueError as e:
        raise _err(422, "invalid", str(e)) from e


def _creds(c: Credentials | None) -> tuple[str, str] | None:
    return (c.user_id, c.pin) if c else None


def create_router(auth: AuthService, signing: SigningService, validation: ValidationService | None = None) -> Any:
    from fastapi import APIRouter

    router = APIRouter(prefix="/v1")

    @router.get("/auth/policy", response_model=SigningPolicy)
    def policy() -> SigningPolicy:
        return SigningPolicy(
            role_ranks={r: sorted(ranks) for r, ranks in ROLE_RANKS.items()},
            book_roles={b: sorted(roles) for b, roles in signing.policy.items()},
        )

    @router.get("/auth/crew", response_model=list[CrewMember])
    def crew() -> list[CrewMember]:
        return auth.directory.members()

    @router.post("/auth/crew", response_model=CrewMember, status_code=201)
    def enrol(body: EnrolBody) -> CrewMember:
        try:
            return _guard(lambda: auth.enrol(body.member, body.pin, _creds(body.authorized_by)))
        except KeyError as e:
            raise _err(409, "already_enrolled", f"{body.member.user_id} is already enrolled") from e

    @router.patch("/auth/crew/{user_id}", response_model=CrewMember)
    def update_member(user_id: str, body: UpdateMemberBody) -> CrewMember:
        try:
            return _guard(
                lambda: auth.update_member(user_id, _creds(body.authorized_by), body.roles, body.active)  # type: ignore[arg-type]
            )
        except KeyError as e:
            raise _err(404, "unknown_user", f"no crew member {user_id}") from e

    @router.post("/auth/crew/{user_id}/name", response_model=CrewMember)
    def rename(user_id: str, body: RenameBody) -> CrewMember:
        try:
            return _guard(lambda: auth.rename(user_id, body.pin, body.name))
        except KeyError as e:
            raise _err(404, "unknown_user", f"no crew member {user_id}") from e

    @router.post("/auth/crew/{user_id}/pin", status_code=204)
    def change_pin(user_id: str, body: ChangePinBody) -> None:
        try:
            _guard(lambda: auth.change_pin(user_id, body.new_pin, body.current_pin, _creds(body.authorized_by)))
        except KeyError as e:
            raise _err(404, "unknown_user", f"no crew member {user_id}") from e

    @router.post("/entries/{entry_id}/sign", response_model=SignResult)
    def sign(entry_id: UUID, body: SignBody) -> SignResult:
        if validation is not None:
            try:
                validation.require(entry_id, "sign")
            except KeyError as e:
                raise _err(404, "unknown_entry", f"no entry {entry_id}") from e
            except ValidationFailed as e:
                raise validation_error(e) from e
        try:
            state: EntryState = _guard(
                lambda: signing.sign(entry_id, body.signer_id, body.pin, body.role, body.revision)
            )
        except KeyError as e:
            raise _err(404, "unknown_entry", f"no entry {entry_id}") from e
        return SignResult(**dict(state), signature=state.signatures[-1])

    return router
