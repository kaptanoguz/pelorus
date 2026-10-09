"""Signing in to the bridge screen: each crew member opens a session with their own PIN.

- ``POST /v1/auth/login`` ``{user_id, pin}``: the same PIN check and lockout as signing
  (``AuthService.verify``). A temporary PIN from the office opens a session too, flagged
  ``pin_change_required``, so the person can choose their own PIN; it still cannot sign anything.
- ``GET /v1/auth/session`` and ``POST /v1/auth/logout``.
- ``SessionMiddleware`` closes every other ``/v1`` route to a request without
  ``Authorization: Bearer <session>`` (or the station token, for scripts): ``401 login_required``.
  Left open, so the sign-in screen can be drawn: the crew list it picks from, the licence banner,
  and the login itself; and, while no account exists yet, enrolling the master (the first account).
  ``/health`` and the station-token ``/engine-deck`` routes are not under ``/v1``.

A session ends after ``idle`` without a request, at sign-out, when the member is signed off or
the server restarts (sessions are held in memory only; nothing about them is a record).
Only a SHA-256 of each token is kept.
"""

# No `from __future__ import annotations`: FastAPI reads the annotations at runtime.

import hashlib
import hmac
import json
import re
import secrets
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .crew import CrewMember
from .service import AuthService

DEFAULT_IDLE = timedelta(hours=12)

OPEN_PATHS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("POST", re.compile(r"^/v1/auth/login$")),
    ("GET", re.compile(r"^/v1/auth/crew$")),
    ("GET", re.compile(r"^/v1/license$")),
)


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@dataclass
class _Session:
    user_id: str
    last_seen: datetime


class SessionStore:
    def __init__(
        self,
        auth: AuthService,
        idle: timedelta = DEFAULT_IDLE,
        clock: Callable[[], datetime] = _utcnow,
    ) -> None:
        self.auth, self.idle, self.clock = auth, idle, clock
        self._sessions: dict[str, _Session] = {}
        self._lock = threading.Lock()

    def login(self, user_id: str, pin: str) -> tuple[str, CrewMember, bool]:
        """A new session token for the member, or the PIN check's error. The bool: the PIN is the
        office's temporary one and must be changed first."""
        member = self.auth.verify(user_id, pin, allow_temporary=True)
        cred = self.auth.directory.get(member.user_id)
        token = secrets.token_urlsafe(32)
        with self._lock:
            self._sessions[_digest(token)] = _Session(member.user_id, self.clock())
        return token, member, bool(cred and cred.pin_temporary)

    def member(self, token: str) -> CrewMember | None:
        """The member behind a live session, which counts as activity. ``None`` when it is unknown,
        idle too long, or the member was signed off since."""
        key, now = _digest(token), self.clock()
        with self._lock:
            s = self._sessions.get(key)
            if s is None:
                return None
            if now - s.last_seen > self.idle:
                del self._sessions[key]
                return None
            cred = self.auth.directory.get(s.user_id)
            if cred is None or not cred.member.active:
                del self._sessions[key]
                return None
            s.last_seen = now
            return cred.member

    def pin_change_required(self, user_id: str) -> bool:
        cred = self.auth.directory.get(user_id)
        return bool(cred and cred.pin_temporary)

    def logout(self, token: str) -> None:
        with self._lock:
            self._sessions.pop(_digest(token), None)


def bearer(headers: Any) -> str | None:
    """The token of an ``Authorization: Bearer ...`` header, from ASGI header pairs or a plain value."""
    if isinstance(headers, str | None):
        value = headers or ""
    else:
        value = next((v.decode("latin-1") for k, v in headers if k == b"authorization"), "")
    scheme, _, token = value.partition(" ")
    return token.strip() if scheme.lower() == "bearer" and token.strip() else None


class SessionMiddleware:
    """Plain ASGI middleware, like the licence one, so CORS and streaming stay untouched."""

    def __init__(self, app: Any, sessions: SessionStore, station_token: str | None = None) -> None:
        self.app, self.sessions, self.station_token = app, sessions, station_token

    def _allowed(self, scope: Any) -> bool:
        path, method = scope["path"], scope["method"]
        if not path.startswith("/v1/") or method == "OPTIONS":
            return True
        if any(m == method and r.match(path) for m, r in OPEN_PATHS):
            return True
        if method == "POST" and path == "/v1/auth/crew" and self.sessions.auth.directory.is_empty():
            return True  # a new installation: the master's own account is the first, and nobody can sign in yet
        token = bearer(scope.get("headers", []))
        if token is None:
            return False
        if self.station_token and hmac.compare_digest(token.encode(), self.station_token.encode()):
            return True
        return self.sessions.member(token) is not None

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http" or self._allowed(scope):
            await self.app(scope, receive, send)
            return
        body = json.dumps(
            {"detail": {"error": "login_required", "message": "Sign in with your PIN (session missing or expired)."}}
        ).encode()
        await send(
            {
                "type": "http.response.start",
                "status": 401,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                    (b"cache-control", b"no-store"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})


class LoginBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: str = Field(min_length=1)
    pin: str = Field(min_length=4, max_length=6)


class SessionView(BaseModel):
    member: CrewMember
    pin_change_required: bool
    idle_timeout_min: int


class LoginResult(SessionView):
    token: str


def create_router(sessions: SessionStore) -> Any:
    from fastapi import APIRouter, Header, HTTPException

    from .api import _guard

    router = APIRouter(prefix="/v1", tags=["auth"])
    idle_min = int(sessions.idle.total_seconds() // 60)

    @router.post("/auth/login", response_model=LoginResult)
    def login(body: LoginBody) -> LoginResult:
        token, member, change = _guard(lambda: sessions.login(body.user_id, body.pin))
        return LoginResult(token=token, member=member, pin_change_required=change, idle_timeout_min=idle_min)

    @router.get("/auth/session", response_model=SessionView)
    def session(authorization: str | None = Header(default=None)) -> SessionView:
        token = bearer(authorization)
        member = sessions.member(token) if token else None
        if member is None:
            raise HTTPException(401, {"error": "login_required", "message": "no session (station token or expired)"})
        return SessionView(
            member=member, pin_change_required=sessions.pin_change_required(member.user_id), idle_timeout_min=idle_min
        )

    @router.post("/auth/logout", status_code=204)
    def logout(authorization: str | None = Header(default=None)) -> None:
        token = bearer(authorization)
        if token:
            sessions.logout(token)

    return router
