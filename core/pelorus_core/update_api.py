"""Software update from the bridge: check for a new release, install it with the Master's PIN.

The ship server never touches Docker. It asks the updater service (``updater.py``, internal network, shared token)
and reports what it answers. Installing needs the Master's PIN; the ship server takes a backup of its database
first (``backups/`` next to the database, the last ``KEEP_BACKUPS`` kept) and the updater keeps the data volume as
it is. Nothing here is blocked by the licence: an unlicensed or lapsed copy can still be updated.

Routes:

- ``GET  /v1/system/update``: version, and what the updater last found or did.
- ``POST /v1/system/update/check``: ask the updater to look now. Any crew member may.
- ``POST /v1/system/update/apply``: the Master's PIN. 401/423 as on ``/v1/auth``, 409 if nothing newer is available.
"""

# No `from __future__ import annotations`: FastAPI reads the annotations at runtime.

import json
import logging
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

log = logging.getLogger("pelorus.update")
KEEP_BACKUPS = 5

Call = Callable[[str, str], dict[str, Any]]


class UpdaterUnavailable(Exception):
    pass


def http_call(base_url: str, token: str, timeout: float = 25) -> Call:
    def call(method: str, path: str) -> dict[str, Any]:
        req = urllib.request.Request(  # noqa: S310
            f"{base_url.rstrip('/')}{path}",
            method=method,
            data=b"" if method == "POST" else None,
            headers={"Authorization": f"Bearer {token}"},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310
                body: dict[str, Any] = json.loads(r.read())
                return body
        except (OSError, ValueError) as e:
            raise UpdaterUnavailable(str(e)) from e

    return call


class UpdateView(BaseModel):
    version: str
    state: str = Field(
        description="idle, up_to_date, available, applying, done, failed, rolled_back, check_failed or unavailable"
    )
    available: dict[str, Any] | None = None
    phase: str | None = None
    target: str | None = None
    error: str | None = None
    message: str | None = None
    checked_at: str | None = None
    configured: bool = True


class ApplyBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    officer_id: str = Field(min_length=1)
    pin: str = Field(min_length=4, max_length=6)


class UpdateService:
    def __init__(self, store: Any, auth: Any, version: str, call: Call | None, backup_dir: Path | None) -> None:
        self.store, self.auth, self.version, self._call, self.backup_dir = store, auth, version, call, backup_dir

    def _ask(self, method: str, path: str) -> UpdateView:
        if self._call is None:
            return UpdateView(
                version=self.version,
                state="unavailable",
                configured=False,
                message="Updates are not set up on this installation (no updater service).",
            )
        try:
            raw = self._call(method, path)
        except UpdaterUnavailable:
            return UpdateView(
                version=self.version,
                state="unavailable",
                message="The updater service is not running. Start it with: docker compose up -d updater",
            )
        raw.pop("current", None)
        raw.pop("updated_at", None)
        return UpdateView(version=self.version, **{k: v for k, v in raw.items() if k in UpdateView.model_fields})

    def status(self) -> UpdateView:
        return self._ask("GET", "/status")

    def check(self) -> UpdateView:
        return self._ask("POST", "/check")

    def backup(self) -> Path | None:
        if self.backup_dir is None:
            return None
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        dest = self.backup_dir / f"pelorus-{datetime.now(UTC):%Y%m%dT%H%M%SZ}-v{self.version}.sqlite"
        self.store.backup(str(dest))
        for old in sorted(self.backup_dir.glob("pelorus-*.sqlite"))[:-KEEP_BACKUPS]:
            old.unlink(missing_ok=True)
        return dest

    def apply(self) -> UpdateView:
        current = self.status()
        if current.state == "unavailable":
            return current
        if current.state == "applying":
            return current
        if current.state != "available" or not current.available:
            raise LookupError("no newer version is available; check for updates first")
        if current.available.get("blocked"):
            raise LookupError(str(current.available["blocked"]))
        self.backup()
        return self._ask("POST", "/apply")


def create_router(service: UpdateService) -> Any:
    from fastapi import APIRouter

    from .auth.api import _err, _guard

    router = APIRouter(prefix="/v1/system", tags=["update"])

    @router.get("/update", response_model=UpdateView)
    def get_update() -> UpdateView:
        return service.status()

    @router.post("/update/check", response_model=UpdateView)
    def check() -> UpdateView:
        return service.check()

    @router.post("/update/apply", response_model=UpdateView, status_code=202)
    def apply(body: ApplyBody) -> UpdateView:
        _guard(lambda: service.auth.verify_master(body.officer_id, body.pin))
        try:
            return service.apply()
        except LookupError as e:
            raise _err(409, "nothing_to_install", str(e)) from e

    return router
