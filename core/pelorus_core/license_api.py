"""Read-only mode on the ship server: the middleware that closes new records
and ``GET /v1/license`` for the bridge banner.

Closed when the guard says not writable: every request that is not a plain
read (``POST``, ``PUT``, ``PATCH``, ``DELETE``) answers ``403`` with
``{"detail": {"error": "license_read_only", ...}}``. Left open on purpose:
every ``GET``, the validation preview, and crew administration (accounts are
not log records). Reading history and downloading inspector PDFs never close.
"""

# No `from __future__ import annotations`: FastAPI reads the annotations at runtime.

import json
import re
from typing import Any

from .license_validator import LicenseGuard, LicenseStatus

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
OPEN_WRITES = (
    re.compile(r"^/v1/entries/[^/]+/validate$"),
    re.compile(r"^/v1/auth/crew(/|$)"),
    re.compile(r"^/v1/system/update(/|$)"),  # an unlicensed or lapsed copy must still be able to update
)


class ReadOnlyMiddleware:
    """Plain ASGI middleware, so streaming and CORS handling stay untouched."""

    def __init__(self, app: Any, guard: LicenseGuard) -> None:
        self.app, self.guard = app, guard

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if (
            scope["type"] != "http"
            or scope["method"] in SAFE_METHODS
            or any(r.match(scope["path"]) for r in OPEN_WRITES)
        ):
            await self.app(scope, receive, send)
            return
        status = self.guard.status()
        if status.writable:
            await self.app(scope, receive, send)
            return
        body = json.dumps(
            {
                "detail": {
                    "error": "license_read_only",
                    "message": status.message,
                    "license": json.loads(status.model_dump_json()),
                }
            }
        ).encode()
        await send(
            {
                "type": "http.response.start",
                "status": 403,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                    (b"cache-control", b"no-store"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})


def create_router(guard: LicenseGuard) -> Any:
    from fastapi import APIRouter

    router = APIRouter(prefix="/v1", tags=["license"])

    @router.get("/license", response_model=LicenseStatus)
    def license_status() -> LicenseStatus:
        return guard.status()

    return router
