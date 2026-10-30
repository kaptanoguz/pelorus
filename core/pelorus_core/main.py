"""The ship server: one FastAPI app for the bridge and engine-room stations.

It mounts the ship-side routers and nothing else:

- ``auth.api``: crew accounts and ``POST /v1/entries/{id}/sign`` (PIN, role)
- ``tank_soundings``: tank ROB readings and alerts under ``/v1/tank-soundings``
- ``tasks_router``: the bridge To-do reminders (``/v1/todos``) and the engine statusboard (``/v1/statusboard``)
- ``hub``: suggested log actions for the ship's state (``/v1/hub``); ``emissions``: the live carbon wallet
  (``/v1/emissions``)
- ``entries_api``: the approval queue, approve and dismiss
- ``validation``: ``POST /v1/entries/{id}/validate`` and
  ``GET /v1/validation/missing-watches``; approve and sign answer 422 on
  the same issues
- ``countersign``: the page countersignature (PIN; the master, or the
  chief engineer for the engine log) under ``/v1/logbooks``
- ``tmsa``: officers tag a log entry or order as evidence for a TMSA element, under ``/v1/tmsa``
- ``orders``: the master's standing and night orders, signed as read by each
  officer of the watch, under ``/v1/orders``
- ``quick_events``: the bridge quick-event buttons and ``POST /v1/entries``,
  which opens a pending draft with the navigation snapshot
- ``manual_entry``: the deck and engine log form, ``GET /v1/log-codes`` and
  ``POST /v1/entries/manual``
- ``bridge.api``: the engine-deck bridge under ``/engine-deck``, behind the
  station token (below)
- ``reports.api``: inspector PDF download under ``/v1/reports``, behind the
  station token, when the vessel particulars and the verify address are set

With ``PELORUS_OFFICE_URL`` and ``PELORUS_OFFICE_SYNC_TOKEN`` set the ship server also runs the ship end
of the office sync in a background thread (``sync.runner``). The office sync server
(``sync.office.create_app``) is a separate app run in the office; it is not mounted here.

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
- ``PELORUS_REQUIRE_LOGIN`` (default ``true``): every ``/v1`` route needs a session opened with a crew
  member's PIN (``auth.session``) or the station token. ``false`` leaves the routes open on the LAN, so it is
  honoured only with ``PELORUS_ENV=development`` (the same rule as the licence bypass); anywhere else it is
  ignored with a warning and login stays on.
- ``PELORUS_SESSION_IDLE_MIN``: minutes without a request after which a session ends (720).
- ``PELORUS_NMEA``: the navigation feed drafts take their snapshot from:
  ``udp:10110``, ``tcp:HOST:PORT``, ``signalk:HOST:PORT`` or
  ``serial:/dev/ttyUSB0:4800``. It is only the starting value: once the master saves the feed on the
  bridge (Settings > NMEA feed, ``/v1/nmea``) the saved setting wins. With no feed every draft records the
  snapshot as ``unavailable`` with that reason; no value is ever made up.
- ``PELORUS_QUICK_EVENTS``: JSON file replacing the default quick event table.
- ``PELORUS_LOG_CODES``: JSON file replacing the deck and engine log code table
  of the manual entry form (``logcodes``).
- ``PELORUS_ROB_TANKS``: JSON file describing the fuel, fresh water and ballast tanks for
  ``/v1/tank-soundings`` (``tank_soundings.RobConfig``). Unset, there are no tanks to sound.
- ``PELORUS_LICENSE_FILE``: the signed ``license.key`` (default ``license.key`` next to
  ``PELORUS_DB``); ``PELORUS_HOST_ROOT``: where the machine's ``/etc/machine-id`` and
  ``/sys`` are read for the hardware id (``/``). Without a valid licence the server
  runs read-only (``license_api``). ``PELORUS_BYPASS_LICENSE=true`` switches the check off
  only together with ``PELORUS_ENV=development`` (the production image pins ``production``);
  the bridge then shows a dev banner and PDFs carry a "DEV - LICENCE BYPASSED" stamp.
- ``PELORUS_VESSEL_NAME`` and ``PELORUS_VERIFY_URL`` (the office server's
  public address printed in each page's QR code): both set, ``/v1/reports``
  is mounted. ``PELORUS_FLAG``, ``PELORUS_CALL_SIGN``,
  ``PELORUS_PORT_OF_REGISTRY`` and ``PELORUS_MMSI`` go into the page header when set.
"""

# No `from __future__ import annotations`: FastAPI reads the annotations at runtime.

import hmac
import logging
import os
import socket
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from . import __version__
from .api_docs import api_docs_off
from .auth.api import create_router as auth_router
from .auth.crew import CrewDirectory
from .auth.service import AuthService
from .auth.session import DEFAULT_IDLE, SessionMiddleware, SessionStore
from .auth.session import create_router as session_router
from .auth.signing import SigningService
from .bridge.listener import EngineDeckBridge
from .bridge_status import SyncView, VesselInfo
from .bridge_status import create_router as status_router
from .checklist import ChecklistEngine, ChecklistTemplate
from .checklist_api import create_router as checklist_router
from .checklist_api import load_templates, template_problems
from .countersign import CountersignService
from .countersign import create_router as countersign_router
from .emissions import WalletService
from .emissions import create_router as emissions_router
from .entries_api import create_router as entries_router
from .form_options import FormOptionsService
from .hub import HubService
from .hub import create_router as hub_router
from .license_api import ReadOnlyMiddleware
from .license_api import create_router as license_router
from .license_validator import LicenseGuard, bypass_enabled, embedded_public_key, hardware_id
from .logbook import Logbook
from .logcodes import LOG_CODES, load_log_codes
from .maintenance import IntegrityMonitor
from .maintenance import create_router as integrity_router
from .manual_entry import create_router as manual_entry_router
from .marpol import CodeTable
from .models import NmeaSnapshot
from .nmea.service import NmeaService
from .nmea.service import create_router as nmea_router
from .orders import OrderService
from .orders import create_router as orders_router
from .quick_events import DEFAULT_QUICK_EVENTS, QuickEvent, load_quick_events
from .quick_events import create_router as quick_events_router
from .reports.api import create_router as reports_router
from .ship_profile import ShipProfileStore
from .ship_profile import create_router as ship_profile_router
from .store import SqliteEventStore
from .sync.runner import ShipSyncRunner
from .sync.ship import ShipSync
from .tank_soundings import RobConfig, TankSoundingService, load_rob_config
from .tank_soundings import create_router as tank_soundings_router
from .tasks_router import create_router as tasks_router
from .tasks_service import StatusboardService, TodoService
from .tmsa_router import TmsaService
from .tmsa_router import create_router as tmsa_router
from .update_api import UpdateService, http_call
from .update_api import create_router as update_router
from .validation import ValidationService
from .validation import create_router as validation_router
from .voyage import VoyageService
from .voyage import create_router as voyage_router

log = logging.getLogger(__name__)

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
    # Off for library and test use; app_from_env turns it on unless PELORUS_REQUIRE_LOGIN=false.
    require_login: bool = False
    session_idle: timedelta = DEFAULT_IDLE

    def __post_init__(self) -> None:
        for origin in self.cors_origins:
            if "*" in origin:
                raise ValueError("CORS origins must be listed one by one; '*' is not allowed")
        if self.station_token is not None and len(self.station_token) < 16:
            raise ValueError("the station token must be at least 16 characters")


# The QR code on an inspector PDF needs an address. Without PELORUS_VERIFY_URL it points nowhere on purpose:
# the page still prints and its hash still checks, only the online lookup says "unverifiable".
DEFAULT_VERIFY_URL = "https://office.invalid/pelorus"


def no_nmea_feed() -> NmeaSnapshot:
    return NmeaSnapshot.unavailable(
        "no NMEA feed configured on the ship server (PELORUS_NMEA)", captured_at=datetime.now(UTC)
    )


@dataclass
class ShipServices:
    logbook: Logbook
    directory: CrewDirectory
    auth: AuthService
    signing: SigningService
    bridge: EngineDeckBridge | None = None
    quick_events: Sequence[QuickEvent] = DEFAULT_QUICK_EVENTS
    log_codes: CodeTable = LOG_CODES
    checklists: Mapping[str, ChecklistTemplate] = field(default_factory=load_templates)
    snapshot_provider: Callable[[], NmeaSnapshot] = no_nmea_feed
    profile: Any = None  # ship_profile.ShipProfileStore; None: an in-memory one, nothing saved
    particulars_extra: dict[str, str] = field(default_factory=dict)  # call sign etc. from the environment
    verify_base_url: str = DEFAULT_VERIFY_URL  # where the PDF's QR code points; unreachable until the office is set up
    rob_config: RobConfig = field(default_factory=RobConfig)
    license: LicenseGuard | None = None  # None: not enforced (library and test use); app_from_env always sets it
    vessel: VesselInfo = field(default_factory=VesselInfo)
    closers: list[Any] = field(default_factory=list)
    updates: UpdateService | None = None  # None: the update routes answer "not set up"
    nmea: NmeaService | None = None  # None: no NMEA settings routes (tests that inject snapshot_provider)
    sync: ShipSyncRunner | None = None  # None: no office sync configured (PELORUS_OFFICE_URL unset)
    integrity: IntegrityMonitor | None = None  # None: no scheduled chain check or backup (library and test use)


def create_ship_app(services: ShipServices, settings: ShipSettings | None = None) -> Any:
    from fastapi import Depends, FastAPI, Header, HTTPException
    from fastapi.middleware.cors import CORSMiddleware

    from .bridge.api import create_router as engine_deck_router

    settings = settings or ShipSettings()

    profile = services.profile
    if profile is None:
        profile = ShipProfileStore(
            ":memory:", services.logbook.vessel_imo, services.vessel, services.particulars_extra
        )
        services.closers.append(profile)
    snapshot_provider = profile.snapshot_provider(services.snapshot_provider)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if services.integrity is not None:
            services.integrity.start()
        yield
        for c in services.closers:
            c.close()

    app = FastAPI(title=settings.title, version="1", lifespan=lifespan, **api_docs_off())

    if services.license is not None:
        # Added before CORS so it sits inside it: the 403 still carries the CORS headers.
        app.add_middleware(ReadOnlyMiddleware, guard=services.license)
        app.include_router(license_router(services.license))

    if settings.require_login:
        # Inside CORS too, so a 401 carries the CORS headers and the bridge can read it.
        sessions = SessionStore(services.auth, settings.session_idle)
        app.add_middleware(SessionMiddleware, sessions=sessions, station_token=settings.station_token)
        app.include_router(session_router(sessions))

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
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
        # Still "ok" when the chain check fails: the container must not be restarted over it; "integrity" says.
        out = {"status": "ok", "vessel_imo": services.logbook.vessel_imo}
        if services.integrity is not None:
            out["integrity"] = services.integrity.summary()
        return out

    if services.integrity is not None:
        app.include_router(integrity_router(services.integrity))

    validation = ValidationService(services.logbook, services.logbook.code_table, log_codes=services.log_codes)
    app.include_router(auth_router(services.auth, services.signing, validation))
    app.include_router(entries_router(services.logbook, services.directory, validation))
    app.include_router(validation_router(validation))
    app.include_router(countersign_router(CountersignService(services.logbook, services.auth)))
    order_service = OrderService(services.logbook, services.auth)
    app.include_router(orders_router(order_service))
    app.include_router(tmsa_router(TmsaService(services.logbook, services.auth)))
    app.include_router(
        status_router(
            services.logbook.store.read_all,
            services.logbook.store.head,
            services.logbook.vessel_imo,
            profile.vessel_info,
            snapshot_provider,
            order_service,
            services.logbook.clock,
            _sync_view(services.sync) if services.sync is not None else None,
        )
    )
    app.include_router(
        tank_soundings_router(TankSoundingService(services.logbook, services.rob_config), services.directory)
    )
    app.include_router(
        quick_events_router(services.logbook, services.directory, services.quick_events, snapshot_provider)
    )
    voyage_service = VoyageService(services.logbook)
    app.include_router(voyage_router(voyage_service, services.directory))
    rob_service = TankSoundingService(services.logbook, services.rob_config)
    statusboard = StatusboardService(services.logbook, rob_service, services.logbook.clock)
    app.include_router(
        tasks_router(TodoService(services.logbook, profile, voyage_service, rob_service), statusboard, services.auth)
    )
    app.include_router(hub_router(HubService(services.logbook)))
    app.include_router(emissions_router(WalletService(statusboard, profile), services.auth))
    checklist_engine = ChecklistEngine(services.logbook, services.checklists, snapshot_provider)
    form_options_service = FormOptionsService(
        services.logbook,
        services.directory,
        voyage_service,
        lambda: services.rob_config,
        lambda: [t.name for t in services.bridge.config.tanks.tanks] if services.bridge else [],
        checklist_engine,
    )
    app.include_router(
        manual_entry_router(
            services.logbook,
            services.directory,
            snapshot_provider,
            services.log_codes,
            services.logbook.code_table,
            form_options_service,
            validation.check,
        )
    )
    app.include_router(checklist_router(checklist_engine, services.directory))
    if services.bridge is not None:
        app.include_router(engine_deck_router(services.bridge), dependencies=[Depends(require_station)])
    # Report PDFs show record content. The bridge asks with a crew member's PIN (POST); scripts and the office
    # use the station token (GET).
    reports_args = (
        services.logbook.store.read_all,
        profile.particulars,
        services.verify_base_url,
        lambda: services.bridge.config.tanks if services.bridge else None,
        services.license.watermark if services.license else None,
    )
    app.include_router(reports_router(*reports_args, auth=services.auth))
    app.include_router(reports_router(*reports_args), dependencies=[Depends(require_station)])
    app.include_router(ship_profile_router(profile, services.auth, services.directory))
    if services.nmea is not None:
        app.include_router(nmea_router(services.nmea, services.auth, services.directory))
    app.include_router(
        update_router(services.updates or UpdateService(None, services.auth, __version__, None, None))
    )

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
    services = ShipServices(
        logbook=logbook,
        directory=directory,
        auth=auth,
        signing=SigningService(logbook, auth),
        bridge=EngineDeckBridge(logbook),
        closers=[store, directory],
    )
    services.license = _license_guard(env, imo, db, store)
    if env.get("PELORUS_QUICK_EVENTS"):
        services.quick_events = load_quick_events(env["PELORUS_QUICK_EVENTS"])
    if env.get("PELORUS_LOG_CODES"):
        services.log_codes = load_log_codes(env["PELORUS_LOG_CODES"])
    if env.get("PELORUS_ROB_TANKS"):
        services.rob_config = load_rob_config(env["PELORUS_ROB_TANKS"])
    if env.get("PELORUS_CHECKLISTS"):
        services.checklists = load_templates(env["PELORUS_CHECKLISTS"])
    problems = template_problems(dict(services.checklists), services.log_codes)
    if problems:
        raise RuntimeError("checklist templates do not fit the log codes: " + "; ".join(problems))
    services.vessel = VesselInfo(
        name=env.get("PELORUS_VESSEL_NAME") or VesselInfo.name,
        flag=env.get("PELORUS_FLAG") or "",
        vessel_type=env.get("PELORUS_VESSEL_TYPE") or "",
        ship_time_offset_min=int(env.get("PELORUS_UTC_OFFSET_MIN") or 0),
    )
    services.particulars_extra = {
        k: env.get(f"PELORUS_{k.upper()}") or ""
        for k in ("call_sign", "port_of_registry", "mmsi")
    }
    services.verify_base_url = env.get("PELORUS_VERIFY_URL") or DEFAULT_VERIFY_URL
    token = env.get("PELORUS_UPDATER_TOKEN", "")
    services.updates = UpdateService(
        store,
        auth,
        env.get("PELORUS_VERSION") or __version__,
        http_call(env.get("PELORUS_UPDATER_URL", "http://updater:8081"), token) if len(token) >= 16 else None,
        Path(db).resolve().parent / "backups" if db != ":memory:" else None,
    )
    services.profile = ShipProfileStore(db, imo, services.vessel, services.particulars_extra)
    services.closers.append(services.profile)
    if db != ":memory:" and (env.get("PELORUS_BACKUP") or "on").strip().lower() not in ("off", "false", "0", "no"):
        copy_dir = env.get("PELORUS_BACKUP_COPY_DIR")
        services.integrity = IntegrityMonitor(
            store,
            Path(env.get("PELORUS_BACKUP_DIR") or Path(db).resolve().parent / "backups"),
            Path(copy_dir) if copy_dir else None,
            verify_every=timedelta(hours=float(env.get("PELORUS_VERIFY_HOURS") or 6)),
            backup_every=timedelta(hours=float(env.get("PELORUS_BACKUP_HOURS") or 1)),
            keep=int(env.get("PELORUS_BACKUP_KEEP") or 24),
        )
        services.closers.insert(0, services.integrity)  # stop the thread before the store closes
    services.nmea = NmeaService(services.profile, env.get("PELORUS_NMEA", ""))
    services.snapshot_provider = services.nmea.snapshot
    services.closers.append(services.nmea)
    if env.get("PELORUS_OFFICE_URL"):
        services.sync = _office_sync(env, store, imo, db, auth)
        services.closers.append(services.sync)
    return services


def _office_sync(
    env: Mapping[str, str], store: SqliteEventStore, imo: str, db: str, auth: AuthService
) -> ShipSyncRunner:
    import httpx

    token = env.get("PELORUS_OFFICE_SYNC_TOKEN", "")
    if len(token) < 16:
        raise RuntimeError(
            "PELORUS_OFFICE_SYNC_TOKEN (16+ characters, this ship's token at the office) is required "
            "with PELORUS_OFFICE_URL"
        )
    http = httpx.Client(base_url=env["PELORUS_OFFICE_URL"].rstrip("/"), timeout=15.0)
    data_dir = os.path.dirname(os.path.abspath(db))
    cursor = ":memory:" if db == ":memory:" else os.path.join(data_dir, "office-cursor.sqlite")
    runner = ShipSyncRunner(
        ShipSync(store, http, imo, token, cursor_path=cursor, crew_applier=auth.apply_assignment),
        store,
        interval_s=float(env.get("PELORUS_OFFICE_SYNC_INTERVAL_S") or 60),
    )
    runner.start()
    return runner


def _sync_view(runner: ShipSyncRunner) -> Callable[[], Any]:
    def view() -> SyncView:
        s = runner.status()
        return SyncView(
            state=s.state,  # type: ignore[arg-type]
            last_success_at=s.last_success_at,
            unsent_events=s.unsent_events,
            detail=s.detail,
        )

    return view


def _license_guard(env: Mapping[str, str], imo: str, db: str, store: SqliteEventStore) -> LicenseGuard:
    data_dir = os.path.dirname(os.path.abspath(db))

    def newest_event_time() -> datetime | None:
        seq, _ = store.head()
        last = next(iter(store.read_all(after_sequence=seq - 1)), None) if seq else None
        return last.recorded_at if last else None

    root = Path(env.get("PELORUS_HOST_ROOT", "/"))
    return LicenseGuard(
        imo,
        env.get("PELORUS_LICENSE_FILE") or os.path.join(data_dir, "license.key"),
        embedded_public_key(),
        state_path=os.path.join(data_dir, "license.state"),
        hardware_id_provider=lambda: hardware_id(root),
        latest_event_time=newest_event_time,
        bypass=bypass_enabled(env),
    )


def _require_login(env: Mapping[str, str]) -> bool:
    off = (env.get("PELORUS_REQUIRE_LOGIN") or "true").strip().lower() in ("false", "0", "no")
    if off and (env.get("PELORUS_ENV") or "").strip().lower() != "development":
        log.warning("PELORUS_REQUIRE_LOGIN=false ignored: it only works with PELORUS_ENV=development")
        return True
    return not off


def settings_from_env(env: dict[str, str] | None = None) -> ShipSettings:
    env = dict(os.environ if env is None else env)
    raw = env.get("PELORUS_CORS_ORIGINS")
    origins = tuple(o.strip() for o in raw.split(",") if o.strip()) if raw is not None else DEV_ORIGINS
    return ShipSettings(
        cors_origins=origins,
        station_token=env.get("PELORUS_STATION_TOKEN") or None,
        require_login=_require_login(env),
        session_idle=timedelta(minutes=int(env.get("PELORUS_SESSION_IDLE_MIN") or 720)),
    )


def app_from_env() -> Any:
    """Factory for ``uvicorn --factory pelorus_core.main:app_from_env``."""
    return create_ship_app(services_from_env(), settings_from_env())
