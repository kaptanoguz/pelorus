"""Crew accounts assigned by the office.

The office creates a person (name, rank, roles) and a temporary PIN for a ship. The ship picks the assignment up
in its next sync round, adds the account and asks for a new PIN at first use. What travels is the account and an
Argon2id hash of the temporary PIN; the clear PIN is shown to office staff once, when it is made, and is never
stored or mailed. The ship gets a mail naming the person (and no PIN) when the office has mail set up.

Office staff, behind the office token:

- ``POST /v1/fleet/vessels/{imo}/crew``: assign a person (or re-issue a PIN for the same ``user_id``); the answer
  carries ``temporary_pin`` once
- ``GET /v1/fleet/vessels/{imo}/crew``: assignments and whether the ship has applied them

The ship, behind its sync token:

- ``GET /v1/vessels/{imo}/crew-assignments``: waiting assignments
- ``POST /v1/vessels/{imo}/crew-assignments/ack``: the ids it applied

The office cannot assign the master role or the master rank: the master is enrolled on board.
"""

# No `from __future__ import annotations`: FastAPI reads the annotations at runtime.

import hmac
import secrets
import sqlite3
import threading
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from .auth.crew import CrewMember
from .auth.pin import PinHasher, WeakPin, check_pin_format
from .auth.roles import Role
from .mailer import Mailer
from .models import Rank

_SCHEMA = """
CREATE TABLE IF NOT EXISTS assignments (
    assignment_id TEXT PRIMARY KEY,
    imo           TEXT NOT NULL,
    user_id       TEXT NOT NULL,
    member        TEXT NOT NULL,
    pin_hash      TEXT NOT NULL,
    created_at    TEXT NOT NULL,
    applied_at    TEXT,
    superseded    INTEGER NOT NULL DEFAULT 0,
    mail_status   TEXT NOT NULL DEFAULT 'not_configured',
    mail_error    TEXT
);
CREATE INDEX IF NOT EXISTS assignments_imo ON assignments (imo, user_id);
"""


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AssignBody(_Body):
    user_id: str = Field(min_length=1, pattern=r"^[A-Za-z0-9._-]+$")
    name: str = Field(min_length=1, max_length=80)
    rank: Rank
    roles: tuple[Role, ...] = ()


class AssignmentView(BaseModel):
    assignment_id: str
    user_id: str
    name: str
    rank: Rank
    roles: tuple[Role, ...]
    created_at: datetime
    status: Literal["waiting_for_ship", "applied"]
    applied_at: datetime | None
    mail: Literal["sent", "failed", "not_configured", "no_address"]
    mail_error: str | None


class AssignResult(BaseModel):
    assignment: AssignmentView
    temporary_pin: str


class ShipAssignment(BaseModel):
    assignment_id: str
    member: CrewMember
    pin_hash: str


class AssignmentAck(_Body):
    assignment_ids: tuple[str, ...] = Field(max_length=100)


def temporary_pin() -> str:
    """Six random digits that pass the ship's PIN format rules."""
    while True:
        pin = "".join(secrets.choice("0123456789") for _ in range(6))
        try:
            check_pin_format(pin)
        except WeakPin:
            continue
        return pin


class AssignmentStore:
    def __init__(self, path: Path | str) -> None:
        self._db = sqlite3.connect(str(path), isolation_level=None, check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA busy_timeout=5000")
        self._db.execute("PRAGMA synchronous=FULL")  # a power cut must not lose a committed change
        self._db.executescript(_SCHEMA)
        self._lock = threading.Lock()

    def close(self) -> None:
        self._db.close()

    def add(self, imo: str, member: CrewMember, pin_hash: str, now: datetime) -> str:
        """A new assignment replaces every earlier one for the same person on this ship."""
        assignment_id = str(uuid4())
        with self._lock:
            self._db.execute(
                "UPDATE assignments SET superseded = 1 WHERE imo = ? AND user_id = ?", (imo, member.user_id)
            )
            self._db.execute(
                "INSERT INTO assignments (assignment_id, imo, user_id, member, pin_hash, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (assignment_id, imo, member.user_id, member.model_dump_json(), pin_hash, now.isoformat()),
            )
        return assignment_id

    def set_mail(self, assignment_id: str, status: str, error: str | None = None) -> None:
        with self._lock:
            self._db.execute(
                "UPDATE assignments SET mail_status = ?, mail_error = ? WHERE assignment_id = ?",
                (status, error, assignment_id),
            )

    def pending(self, imo: str) -> list[ShipAssignment]:
        with self._lock:
            rows = self._db.execute(
                "SELECT assignment_id, member, pin_hash FROM assignments "
                "WHERE imo = ? AND applied_at IS NULL AND superseded = 0 ORDER BY created_at",
                (imo,),
            ).fetchall()
        return [
            ShipAssignment(assignment_id=r[0], member=CrewMember.model_validate_json(r[1]), pin_hash=r[2]) for r in rows
        ]

    def ack(self, imo: str, ids: tuple[str, ...], now: datetime) -> None:
        with self._lock:
            for assignment_id in ids:
                self._db.execute(
                    "UPDATE assignments SET applied_at = ? WHERE imo = ? AND assignment_id = ? AND applied_at IS NULL",
                    (now.isoformat(), imo, assignment_id),
                )

    def views(self, imo: str) -> list[AssignmentView]:
        with self._lock:
            rows = self._db.execute(
                "SELECT assignment_id, member, created_at, applied_at, mail_status, mail_error FROM assignments "
                "WHERE imo = ? AND superseded = 0 ORDER BY created_at DESC",
                (imo,),
            ).fetchall()
        return [_view(*r) for r in rows]

    def view(self, assignment_id: str) -> AssignmentView:
        with self._lock:
            r = self._db.execute(
                "SELECT assignment_id, member, created_at, applied_at, mail_status, mail_error FROM assignments "
                "WHERE assignment_id = ?",
                (assignment_id,),
            ).fetchone()
        return _view(*r)


def _view(
    assignment_id: str, member: str, created_at: str, applied_at: str | None, mail: str, mail_error: str | None
) -> AssignmentView:
    m = CrewMember.model_validate_json(member)
    return AssignmentView(
        assignment_id=assignment_id,
        user_id=m.user_id,
        name=m.name,
        rank=m.rank,
        roles=m.roles,
        created_at=datetime.fromisoformat(created_at),
        status="applied" if applied_at else "waiting_for_ship",
        applied_at=datetime.fromisoformat(applied_at) if applied_at else None,
        mail=mail,  # type: ignore[arg-type]
        mail_error=mail_error,
    )


def notice_text(vessel_name: str, member: CrewMember, reissue: bool) -> tuple[str, str]:
    """Subject and body of the mail to the ship. No PIN in it."""
    what = "PIN reset" if reissue else "New crew account"
    roles = ", ".join(r.value for r in member.roles) or "none"
    subject = f"Pelorus: {what} for {member.name} on {vessel_name}"
    body = (
        f"The office has {'reset the PIN of' if reissue else 'assigned'} a Pelorus account for {vessel_name}.\n\n"
        f"Name: {member.name}\nUser ID: {member.user_id}\nRank: {member.rank.value}\nSigning roles: {roles}\n\n"
        "The account appears on board at the next office sync.\n"
        "The temporary PIN is not in this mail. The office gives it to the person separately.\n"
        "At first use the person must choose their own PIN (Account > Change PIN); until then the temporary PIN\n"
        "cannot sign anything.\n"
    )
    return subject, body


def create_router(
    data_dir: Path,
    vessel_names: Mapping[str, str],
    vessel_tokens: Mapping[str, str],
    vessel_emails: Mapping[str, str],
    office_token: Any,
    mailer: Mailer | None,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    hasher: PinHasher | None = None,
) -> Any:
    from typing import Annotated

    from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException

    data_dir.mkdir(parents=True, exist_ok=True)
    store = AssignmentStore(data_dir / "crew-assignments.sqlite")
    pin_hasher = hasher or PinHasher()

    def _bearer(authorization: str | None) -> bytes:
        scheme, _, token = (authorization or "").partition(" ")
        return token.encode() if scheme.lower() == "bearer" else b""

    from .office_login import credential

    office_cred = credential(office_token)

    def office_auth(authorization: str | None = Header(default=None)) -> None:
        if not office_cred.accepts(_bearer(authorization)):
            raise HTTPException(401, {"error": "office_token", "message": "office token missing or wrong"})

    def known(imo: str) -> str:
        if imo not in vessel_names:
            raise HTTPException(404, {"error": "unknown_vessel", "message": "unknown vessel"})
        return imo

    def ship_auth(imo: str, authorization: str | None = Header(default=None)) -> str:
        if imo not in vessel_tokens:
            raise HTTPException(404, "unknown vessel")
        presented = _bearer(authorization)
        if not presented:
            raise HTTPException(401, "missing bearer token")
        if not hmac.compare_digest(presented, vessel_tokens[imo].encode()):
            raise HTTPException(403, "bad vessel token")
        return imo

    ShipImo = Annotated[str, Depends(ship_auth)]
    router = APIRouter()
    staff = APIRouter(prefix="/v1/fleet/vessels/{imo}", tags=["crew"], dependencies=[Depends(office_auth)])

    @staff.get("/crew", response_model=list[AssignmentView])
    def list_assignments(imo: str) -> list[AssignmentView]:
        return store.views(known(imo))

    @staff.post("/crew", response_model=AssignResult, status_code=201)
    def assign(imo: str, body: AssignBody, background: BackgroundTasks) -> AssignResult:
        known(imo)
        if body.rank is Rank.MASTER or Role.MASTER in body.roles:
            raise HTTPException(
                422, {"error": "master_on_board", "message": "The master is enrolled on board, not by the office."}
            )
        try:
            member = CrewMember(user_id=body.user_id, name=body.name.strip(), rank=body.rank, roles=body.roles)
        except ValueError as e:
            raise HTTPException(422, {"error": "invalid", "message": str(e)}) from e
        reissue = any(v.user_id == member.user_id for v in store.views(imo))
        pin = temporary_pin()
        assignment_id = store.add(imo, member, pin_hasher.hash(pin), clock())
        address = vessel_emails.get(imo)
        if mailer is None:
            store.set_mail(assignment_id, "not_configured")
        elif not address:
            store.set_mail(assignment_id, "no_address")
        else:
            subject, text = notice_text(vessel_names[imo], member, reissue)

            def send() -> None:
                try:
                    mailer.send(address, subject, text)
                except Exception as e:  # noqa: BLE001 - a mail failure is recorded, never raised
                    store.set_mail(assignment_id, "failed", str(e)[:300])
                else:
                    store.set_mail(assignment_id, "sent")

            background.add_task(send)
        return AssignResult(assignment=store.view(assignment_id), temporary_pin=pin)

    ship = APIRouter(prefix="/v1/vessels/{imo}", tags=["crew"])

    @ship.get("/crew-assignments", response_model=list[ShipAssignment])
    def waiting(imo: ShipImo) -> list[ShipAssignment]:
        return store.pending(imo)

    @ship.post("/crew-assignments/ack", status_code=204)
    def ack(body: AssignmentAck, imo: ShipImo) -> None:
        store.ack(imo, body.assignment_ids, clock())

    router.include_router(staff)
    router.include_router(ship)
    router.store = store  # type: ignore[attr-defined]
    return router
