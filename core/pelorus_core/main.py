"""The ship server: one FastAPI app for the bridge and engine-room stations.

It mounts the ship-side routers and nothing else:

- ``auth.api``: crew accounts and ``POST /v1/entries/{id}/sign`` (PIN, role)
- ``entries_api``: the approval queue, approve and dismiss
- ``bridge.api``: the engine-deck bridge under ``/engine-deck``, behind the
  station token (below)

The office sync server (``sync.office.create_app``) is a separate app run in
the office; it is not mounted here.

Run on board::

    PELORUS_VESSEL_IMO=9000001 PELORUS_STATION_TOKEN=... \\
        uvicorn --factory pelorus_core.main:app_from_env --host 0.0.0.0 --port 8080

Settings (environment):

- ``PELORUS_VESSEL_IMO`` (required)
- ``PELORUS_DB``: SQLite file for the event log and crew table (``pelorus-ship.sqlite``)
- ``PELORUS_DEVICE_ID``: this server's device id (host name)
- ``PELORUS_CORS_ORIGINS``: comma-separated origins allowed to call the API
  from a browser (the local Vite dev and preview addresses). ``*`` is refused.
- ``PELORUS_STATION_TOKEN``: shared secret for ``/engine-deck``; unset, those
  routes answer 503.
"""

# No `from __future__ import annotations`: FastAPI reads the annotations at runtime.

import hmac
import os
import socket
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

from .auth.api import create_router as auth_router
from .auth.crew import CrewDirectory
from .auth.service import AuthService
from .auth.signing import SigningService
from .bridge.listener import EngineDeckBridge
from .entries_api import create_router as entries_router
from .logbook import Logbook
from .store import SqliteEventStore

DEV_ORIGINS: tuple[str, ...] = (
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:4173",
    "http://127.0.0.1:4173",
)


@dataclass(frozen=True)
class ShipSettings:
    cors_origins: Sequence[str] = DEV_ORIGINS
    station_token: str | None = None
    title: str = "Pelorus ship server"

    def __post_init__(self) -> None:
        for origin in self.cors_origins:
            if "*" in origin:
                raise ValueError("CORS origins must be listed one by one; '*' is not allowed")
        if self.station_token is not None and len(self.station_token) < 16:
            raise ValueError("the station token must be at least 16 characters")


@dataclass
class ShipServices:
    logbook: Logbook
    directory: CrewDirectory
    auth: AuthService
    signing: SigningService
    bridge: EngineDeckBridge | None = None
    closers: list[Any] = field(default_factory=list)


def create_ship_app(services: ShipServices, settings: ShipSettings | None = None) -> Any:
    from fastapi import Depends, FastAPI, Header, HTTPException
    from fastapi.middleware.cors import CORSMiddleware

    from .bridge.api import create_router as engine_deck_router

    settings = settings or ShipSettings()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        yield
        for c in services.closers:
            c.close()

    app = FastAPI(title=settings.title, version="1", lifespan=lifespan)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH"],
        allow_headers=["Content-Type", "Authorization"],
    )

    def require_station(authorization: str | None = Header(default=None)) -> None:
        if settings.station_token is None:
            raise HTTPException(
                503, {"error": "not_configured", "message": "PELORUS_STATION_TOKEN is not set on the ship server"}
            )
        scheme, _, token = (authorization or "").partition(" ")
        if scheme.lower() != "bearer" or not hmac.compare_digest(token.encode(), settings.station_token.encode()):
            raise HTTPException(401, {"error": "station_token", "message": "station token missing or wrong"})

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "vessel_imo": services.logbook.vessel_imo}

    app.include_router(auth_router(services.auth, services.signing))
    app.include_router(entries_router(services.logbook, services.directory))
    if services.bridge is not None:
        app.include_router(engine_deck_router(services.bridge), dependencies=[Depends(require_station)])

    return app


def services_from_env(env: dict[str, str] | None = None) -> ShipServices:
    env = dict(os.environ if env is None else env)
    imo = env.get("PELORUS_VESSEL_IMO")
    if not imo:
        raise RuntimeError("PELORUS_VESSEL_IMO is required")
    db = env.get("PELORUS_DB", "pelorus-ship.sqlite")
    store = SqliteEventStore(db)
    directory = CrewDirectory(db)
    logbook = Logbook(store, imo, device_id=env.get("PELORUS_DEVICE_ID") or socket.gethostname())
    auth = AuthService(directory)
    return ShipServices(
        logbook=logbook,
        directory=directory,
        auth=auth,
        signing=SigningService(logbook, auth),
        bridge=EngineDeckBridge(logbook),
        closers=[store, directory],
    )


def settings_from_env(env: dict[str, str] | None = None) -> ShipSettings:
    env = dict(os.environ if env is None else env)
    raw = env.get("PELORUS_CORS_ORIGINS")
    origins = tuple(o.strip() for o in raw.split(",") if o.strip()) if raw is not None else DEV_ORIGINS
    return ShipSettings(cors_origins=origins, station_token=env.get("PELORUS_STATION_TOKEN") or None)


def app_from_env() -> Any:
    """Factory for ``uvicorn --factory pelorus_core.main:app_from_env``."""
    return create_ship_app(services_from_env(), settings_from_env())
