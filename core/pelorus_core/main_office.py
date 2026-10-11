"""The office server: the sync service the ships push to, plus the read-only
fleet routes the office dashboard (``office/``) reads.

- ``sync.office.create_app``: ship chain mirror, office corrections, status,
  and the public QR verification page
- ``fleet``: ``GET /v1/fleet/vessels`` and
  ``GET /v1/fleet/vessels/{vessel_id}/logbooks`` and ``.../missing-watches``, behind the office token,
  opened read-only on the mirrors

Run in the office::

    PELORUS_OFFICE_DATA=/srv/pelorus PELORUS_OFFICE_TOKEN=... PELORUS_FLEET=fleet.json \\
        uvicorn --factory pelorus_core.main_office:app_from_env --port 8090

Settings (environment):

- ``PELORUS_OFFICE_DATA``: directory holding one folder per vessel (``pelorus-office``)
- ``PELORUS_OFFICE_PIN`` (optional, 6 to 12 digits): the office dashboard then signs in with this PIN instead of the
  token (``office_login``); the token keeps working for scripts.
- ``PELORUS_OFFICE_TOKEN`` (required, at least 16 characters): bearer token for office staff
- ``PELORUS_FLEET`` (required): JSON file, a list of
  ``{"imo": "9000001", "name": "MV Example", "token": "<the ship's sync token>"}``. Instead:
  ``PELORUS_FLEET_JSON`` (the same list inline), or, for one ship,
  ``PELORUS_VESSEL_IMO`` + ``PELORUS_VESSEL_NAME`` + ``PELORUS_OFFICE_SYNC_TOKEN``
- ``PELORUS_OFFICE_PUBLIC_URL`` (or ``PELORUS_VERIFY_URL``): the office address printed in the QR codes of the
  PDFs drawn here; without it the address the request came in on. In a fleet entry, ``flag``,
  ``call_sign``, ``port_of_registry`` and ``mmsi`` go into the page header (single-ship: ``PELORUS_FLAG``,
  ``PELORUS_CALL_SIGN``, ``PELORUS_PORT_OF_REGISTRY``, ``PELORUS_MMSI``).
- ``email`` in a fleet entry (single-ship: ``PELORUS_VESSEL_EMAIL``) and ``PELORUS_SMTP_HOST`` / ``_PORT`` /
  ``_USER`` / ``_PASSWORD`` / ``_FROM`` / ``_TLS`` (``mailer.py``): the mail to the ship when the office assigns a
  crew account (``crew_assign.py``). Without them the assignment still works and the dashboard says no mail went.
- ``PELORUS_OFFICE_CORS_ORIGINS``: comma-separated origins of the office
  dashboard. ``*`` is refused.
"""

# No `from __future__ import annotations`: FastAPI reads the annotations at runtime.

import json
import os
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .crew_assign import create_router as crew_router
from .fleet import create_router as fleet_router
from .mailer import Mailer, mailer_from_env
from .office_login import PIN_PATTERN, OfficeCredential
from .office_login import create_router as office_login_router
from .reports.model import VesselParticulars
from .sync.office import create_app as sync_app

OFFICE_DEV_ORIGINS: tuple[str, ...] = (
    "http://localhost:5174",
    "http://127.0.0.1:5174",
    "http://localhost:4174",
    "http://127.0.0.1:4174",
)


@dataclass(frozen=True)
class FleetVesselConfig:
    imo: str
    name: str
    token: str
    flag: str | None = None
    call_sign: str | None = None
    port_of_registry: str | None = None
    mmsi: str | None = None
    email: str | None = None  # where the office's notices for this ship go

    def __post_init__(self) -> None:
        if not re.fullmatch(r"\d{7}", self.imo):
            raise ValueError(f"IMO number must be 7 digits: {self.imo!r}")
        if not self.name.strip():
            raise ValueError(f"vessel {self.imo} needs a name")
        if len(self.token) < 16:
            raise ValueError(f"vessel {self.imo}: the sync token must be at least 16 characters")


@dataclass(frozen=True)
class OfficeSettings:
    data_dir: Path
    office_token: str
    fleet: Sequence[FleetVesselConfig]
    cors_origins: Sequence[str] = OFFICE_DEV_ORIGINS
    title: str = "Pelorus office server"
    public_url: str | None = None
    mailer: Mailer | None = None
    pin: str | None = None

    def __post_init__(self) -> None:
        for origin in self.cors_origins:
            if "*" in origin:
                raise ValueError("CORS origins must be listed one by one; '*' is not allowed")
        if len(self.office_token) < 16:
            raise ValueError("the office token must be at least 16 characters")
        if self.pin is not None and not PIN_PATTERN.fullmatch(self.pin):
            raise ValueError("PELORUS_OFFICE_PIN must be 6 to 12 digits")
        imos = [v.imo for v in self.fleet]
        if len(set(imos)) != len(imos):
            raise ValueError("a vessel is listed twice in the fleet")

    @property
    def vessel_tokens(self) -> Mapping[str, str]:
        return {v.imo: v.token for v in self.fleet}

    @property
    def vessel_names(self) -> Mapping[str, str]:
        return {v.imo: v.name for v in self.fleet}


def create_office_app(settings: OfficeSettings, clock: Callable[[], datetime] = lambda: datetime.now(UTC)) -> Any:
    from fastapi.middleware.cors import CORSMiddleware

    cred = OfficeCredential(settings.office_token, settings.pin, clock=clock)
    app = sync_app(settings.data_dir, settings.vessel_tokens, cred, clock=clock)
    app.include_router(office_login_router(cred))
    app.title = settings.title
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "Authorization"],
        expose_headers=["Content-Disposition"],
    )
    particulars = {
        v.imo: VesselParticulars(
            name=v.name, imo=v.imo, flag=v.flag, call_sign=v.call_sign, port_of_registry=v.port_of_registry,
            mmsi=v.mmsi,
        )
        for v in settings.fleet
    }
    app.include_router(
        fleet_router(
            settings.data_dir, settings.vessel_names, cred, clock, particulars, settings.public_url
        )
    )
    app.include_router(
        crew_router(
            settings.data_dir,
            settings.vessel_names,
            settings.vessel_tokens,
            {v.imo: v.email for v in settings.fleet if v.email},
            cred,
            settings.mailer,
            clock,
        )
    )
    return app


def settings_from_env(env: dict[str, str] | None = None) -> OfficeSettings:
    env = dict(os.environ if env is None else env)
    token = env.get("PELORUS_OFFICE_TOKEN")
    if not token:
        raise RuntimeError("PELORUS_OFFICE_TOKEN is required")
    fleet_file = env.get("PELORUS_FLEET")
    if fleet_file:
        vessels = _load(fleet_file)
    elif env.get("PELORUS_FLEET_JSON"):
        vessels = json.loads(env["PELORUS_FLEET_JSON"])
    elif env.get("PELORUS_VESSEL_IMO") and env.get("PELORUS_OFFICE_SYNC_TOKEN"):
        # One-ship installation (a test setup): the ship's own .env names the vessel and the sync token.
        vessels = [
            {
                "imo": env["PELORUS_VESSEL_IMO"],
                "name": env.get("PELORUS_VESSEL_NAME") or f"IMO {env['PELORUS_VESSEL_IMO']}",
                "token": env["PELORUS_OFFICE_SYNC_TOKEN"],
                "flag": env.get("PELORUS_FLAG"),
                "call_sign": env.get("PELORUS_CALL_SIGN"),
                "port_of_registry": env.get("PELORUS_PORT_OF_REGISTRY"),
                "mmsi": env.get("PELORUS_MMSI"),
                "email": env.get("PELORUS_VESSEL_EMAIL"),
            }
        ]
    else:
        raise RuntimeError("PELORUS_FLEET (fleet JSON file) is required")
    fleet = [
        FleetVesselConfig(
            imo=str(v["imo"]), name=v["name"], token=v["token"], flag=v.get("flag") or None,
            call_sign=v.get("call_sign") or None, port_of_registry=v.get("port_of_registry") or None,
            mmsi=v.get("mmsi") or None, email=v.get("email") or None,
        )
        for v in vessels
    ]
    origins = env.get("PELORUS_OFFICE_CORS_ORIGINS")
    return OfficeSettings(
        data_dir=Path(env.get("PELORUS_OFFICE_DATA", "pelorus-office")),
        office_token=token,
        fleet=fleet,
        cors_origins=tuple(o.strip() for o in origins.split(",") if o.strip()) if origins else OFFICE_DEV_ORIGINS,
        public_url=env.get("PELORUS_OFFICE_PUBLIC_URL") or env.get("PELORUS_VERIFY_URL") or None,
        mailer=mailer_from_env(env),
        pin=env.get("PELORUS_OFFICE_PIN") or None,
    )


def _load(path: str) -> list[dict[str, Any]]:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, list):
        raise ValueError("PELORUS_FLEET must hold a JSON list of vessels")
    return data


def app_from_env() -> Any:
    return create_office_app(settings_from_env())
