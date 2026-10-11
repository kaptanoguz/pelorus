"""Office sign-in with a PIN instead of the long office token.

``PELORUS_OFFICE_PIN`` (6 to 12 digits) is set in the office server's environment. ``POST /v1/office/login``
checks it (Argon2id, escalating lockout) and hands back a session token that the office routes accept like the
office token. The token itself keeps working for scripts. Sessions live in memory: a restart signs everyone out.

There is one PIN for the whole office, so the lockout is global (behind the reverse proxy every client has the
same address): five wrong tries lock the login for 5 minutes, then 15 minutes, then an hour.
"""

import hmac
import re
import secrets
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

PIN_PATTERN = re.compile(r"^\d{6,12}$")
SESSION_HOURS = 12
MAX_FAILURES = 5
LOCK_STEPS = (timedelta(minutes=5), timedelta(minutes=15), timedelta(hours=1))


class Locked(Exception):
    def __init__(self, until: datetime) -> None:
        super().__init__("too many wrong PINs")
        self.until = until


class OfficeCredential:
    """What the office routes accept: the office token, or a session token from a PIN sign-in."""

    def __init__(
        self,
        token: str,
        pin: str | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        hasher: Any | None = None,
    ) -> None:
        if pin is not None and not PIN_PATTERN.fullmatch(pin):
            raise ValueError("the office PIN must be 6 to 12 digits")
        self._token = token.encode()
        self._clock = clock
        self._hasher = None
        self._pin_hash: str | None = None
        if pin is not None:
            from .auth.pin import PinHasher

            self._hasher = hasher or PinHasher()
            self._pin_hash = self._hasher.hash(pin)
        self._sessions: dict[str, datetime] = {}
        self._failures = 0
        self._lock_level = 0
        self._locked_until: datetime | None = None
        self._mutex = threading.Lock()

    @property
    def pin_enabled(self) -> bool:
        return self._pin_hash is not None

    def accepts(self, presented: str | bytes) -> bool:
        raw = presented.encode() if isinstance(presented, str) else presented
        if not raw:
            return False
        if hmac.compare_digest(raw, self._token):
            return True
        now = self._clock()
        with self._mutex:
            self._sessions = {t: e for t, e in self._sessions.items() if e > now}
            return any(hmac.compare_digest(raw, t.encode()) for t in self._sessions)

    def login(self, pin: str) -> tuple[str, datetime] | None:
        """A (session token, expiry) for the right PIN, None for a wrong one; ``Locked`` while locked."""
        if self._pin_hash is None or self._hasher is None:
            raise LookupError("PIN sign-in is not set up")
        now = self._clock()
        with self._mutex:
            if self._locked_until and self._locked_until > now:
                raise Locked(self._locked_until)
        ok = self._hasher.verify(self._pin_hash, pin)
        with self._mutex:
            if self._locked_until and self._locked_until > now:
                raise Locked(self._locked_until)
            if not ok:
                self._failures += 1
                if self._failures >= MAX_FAILURES:
                    step = LOCK_STEPS[min(self._lock_level, len(LOCK_STEPS) - 1)]
                    self._lock_level += 1
                    self._failures = 0
                    self._locked_until = now + step
                    raise Locked(self._locked_until)
                return None
            self._failures = 0
            self._lock_level = 0
            self._locked_until = None
            token = secrets.token_urlsafe(32)
            expires = now + timedelta(hours=SESSION_HOURS)
            self._sessions[token] = expires
            return token, expires

    def logout(self, presented: str) -> None:
        with self._mutex:
            self._sessions.pop(presented, None)

    def attempts_left(self) -> int:
        return MAX_FAILURES - self._failures


def credential(office_token: str | OfficeCredential) -> OfficeCredential:
    return office_token if isinstance(office_token, OfficeCredential) else OfficeCredential(office_token)


def create_router(cred: OfficeCredential) -> Any:
    """``GET /v1/office/auth`` (is PIN sign-in on?), ``POST /v1/office/login``, ``POST /v1/office/logout``."""
    from fastapi import APIRouter, Header, HTTPException
    from pydantic import BaseModel, Field

    class LoginRequest(BaseModel):
        pin: str = Field(min_length=1, max_length=64)

    router = APIRouter(prefix="/v1/office", tags=["office-auth"])

    @router.get("/auth")
    def auth_info() -> dict:
        return {"pin_login": cred.pin_enabled}

    @router.post("/login")
    def login(body: LoginRequest) -> dict:
        headers = {"Cache-Control": "no-store"}
        try:
            result = cred.login(body.pin)
        except LookupError as e:
            raise HTTPException(404, {"error": "pin_login_off", "message": "PIN sign-in is not set up"}) from e
        except Locked as e:
            raise HTTPException(
                423,
                {"error": "locked", "message": "Too many wrong PINs. Try later.", "locked_until": e.until.isoformat()},
                headers=headers,
            ) from e
        if result is None:
            raise HTTPException(
                401,
                {"error": "wrong_pin", "message": "Wrong PIN.", "attempts_left": cred.attempts_left()},
                headers=headers,
            )
        token, expires = result
        return {"token": token, "expires_at": expires.isoformat()}

    @router.post("/logout", status_code=204)
    def logout(authorization: str | None = Header(default=None)) -> None:
        scheme, _, token = (authorization or "").partition(" ")
        if scheme.lower() == "bearer":
            cred.logout(token)

    return router
