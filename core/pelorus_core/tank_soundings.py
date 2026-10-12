"""Tank ROB / sounding tracking: HFO, MDO, diesel oil, fresh water and ballast.

Each tank is described once in a config file (``PELORUS_ROB_TANKS``, see
``RobConfig``): name, product, capacity, an optional sounding table (sounding
cm to volume m3, interpolated linearly) and optional alert thresholds. An
officer then records a reading, either the sounding (the volume comes from the
table) or the volume itself. A reading is a ``TankSounded`` event on the ship
chain: never edited, a wrong one is superseded by a new reading and both stay.

The overview compares each tank's latest reading with the one before it, so
the daily consumption (or a gain after bunkering or a transfer) shows without
anyone doing the sum. It also raises alerts:

- ``critical_low`` / ``low``: a tank, or the total of a product, at or under
  its threshold (m3; the config gives them, nothing is assumed)
- ``unexplained_gain``: a tank went up on a routine daily reading
- ``stale_reading``: no reading for ``stale_after_hours``

The figures are what the officer measured, calibration tables are the ship's
own; Pelorus does not check them against the tank plan. Thresholds are an aid,
not a bunker plan: the safe margin for a voyage is the master's decision.
"""

# No `from __future__ import annotations`: FastAPI reads the annotations at runtime.

import json
from collections.abc import Sequence
from datetime import timedelta
from pathlib import Path
from typing import Any, Literal, Self
from uuid import UUID, uuid4

from pydantic import AwareDatetime, Field, model_validator

from .auth.crew import CrewDirectory
from .auth.roles import Role
from .events import NewEvent, SoundingReason, TankProduct, TankSounded
from .logbook import Logbook, NotAuthorized
from .models import Model, Officer, Origin, Rank

FUTURE_TOLERANCE = timedelta(minutes=10)
LEVEL_EPS = 1e-9


class UnknownTank(KeyError):
    pass


class UnknownReading(KeyError):
    pass


class ReadingExists(Exception):
    pass


class Superseded(Exception):
    pass


# --- configuration ---------------------------------------------------------------------------------


class SoundingPoint(Model):
    sounding_cm: float = Field(ge=0)
    volume_m3: float = Field(ge=0)


class TankSpec(Model):
    tank_id: str = Field(pattern=r"^[A-Za-z0-9_.-]+$")
    name: str = Field(min_length=1)
    product: TankProduct
    capacity_m3: float = Field(gt=0)
    density_t_m3: float | None = Field(default=None, gt=0, description="Gives the ROB in tonnes as well.")
    sounding_table: tuple[SoundingPoint, ...] = Field(
        default=(), description="From the ship's calibration (sounding) table, both columns rising."
    )
    warn_below_m3: float | None = Field(default=None, ge=0)
    critical_below_m3: float | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        pts = self.sounding_table
        if any(b.sounding_cm <= a.sounding_cm or b.volume_m3 < a.volume_m3 for a, b in zip(pts, pts[1:], strict=False)):
            raise ValueError(f"{self.tank_id}: sounding table must rise in sounding and never fall in volume")
        if pts and pts[-1].volume_m3 > self.capacity_m3 * 1.005:
            raise ValueError(f"{self.tank_id}: sounding table goes above the tank capacity")
        lo, hi = self.critical_below_m3, self.warn_below_m3
        if lo is not None and hi is not None and lo > hi:
            raise ValueError(f"{self.tank_id}: critical threshold is above the warning threshold")
        return self

    def volume_at(self, sounding_cm: float) -> float:
        pts = self.sounding_table
        if not pts:
            raise ValueError(f"{self.name} has no sounding table; enter the volume")
        if not pts[0].sounding_cm <= sounding_cm <= pts[-1].sounding_cm:
            raise ValueError(
                f"sounding {sounding_cm:g} cm is outside the table of {self.name} "
                f"({pts[0].sounding_cm:g} to {pts[-1].sounding_cm:g} cm)"
            )
        for a, b in zip(pts, pts[1:], strict=False):
            if sounding_cm <= b.sounding_cm:
                f = (sounding_cm - a.sounding_cm) / (b.sounding_cm - a.sounding_cm)
                return round(a.volume_m3 + f * (b.volume_m3 - a.volume_m3), 3)
        return pts[-1].volume_m3  # single-point table


class ProductReserve(Model):
    """Thresholds on the total of all tanks of one product (m3)."""

    warn_below_m3: float | None = Field(default=None, ge=0)
    critical_below_m3: float | None = Field(default=None, ge=0)


class RobConfig(Model):
    tanks: tuple[TankSpec, ...] = ()
    reserves: dict[TankProduct, ProductReserve] = Field(default_factory=dict)
    unexplained_gain_m3: float = Field(
        default=0.5, ge=0, description="A rise bigger than this on a daily reading is flagged."
    )
    stale_after_hours: float = Field(default=30, gt=0)

    @model_validator(mode="after")
    def _unique(self) -> Self:
        ids = [t.tank_id for t in self.tanks]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate tank_id")
        return self

    def get(self, tank_id: str) -> TankSpec | None:
        return next((t for t in self.tanks if t.tank_id == tank_id), None)


def load_rob_config(path: str | Path) -> Self:
    return RobConfig.model_validate(json.loads(Path(path).read_text()))


# --- views -----------------------------------------------------------------------------------------


class RobAlert(Model):
    code: Literal["critical_low", "low", "unexplained_gain", "stale_reading"]
    severity: Literal["warning", "critical"]
    tank_id: str | None = None
    product: TankProduct | None = None
    message: str


class Reading(Model):
    reading_id: UUID
    measured_at: AwareDatetime
    sounding_cm: float | None
    rob_m3: float
    rob_t: float | None
    source: Literal["table", "entered"]
    reason: SoundingReason
    note: str | None
    recorded_by_name: str
    recorded_by_rank: Rank
    supersedes: UUID | None
    superseded_by: UUID | None = None


class Change(Model):
    """Latest reading against the one before it. ``change_m3`` is negative when the tank went down."""

    since_hours: float
    change_m3: float
    consumed_m3: float
    gained_m3: float


class TankStatus(Model):
    tank_id: str
    name: str
    product: TankProduct
    capacity_m3: float
    has_sounding_table: bool
    density_t_m3: float | None
    latest: Reading | None
    previous: Reading | None
    change: Change | None
    fill_percent: float | None
    level: Literal["ok", "low", "critical", "unknown"]
    age_hours: float | None


class ProductTotal(Model):
    product: TankProduct
    rob_m3: float
    rob_t: float | None
    capacity_m3: float
    tanks_without_reading: int
    level: Literal["ok", "low", "critical", "unknown"]


class RobOverview(Model):
    tanks: tuple[TankStatus, ...]
    products: tuple[ProductTotal, ...]
    alerts: tuple[RobAlert, ...]


# --- service ---------------------------------------------------------------------------------------


class TankSoundingService:
    def __init__(self, logbook: Logbook, config: RobConfig) -> None:
        self.logbook = logbook
        self.config = config

    # reading ---------------------------------------------------------------------------------------

    def _events(self) -> list[tuple[TankSounded, Any]]:
        out = []
        for stream in self.logbook.store.stream_ids("TankSounded"):
            for env in self.logbook.store.read_stream(stream):
                if isinstance(env.payload, TankSounded):
                    out.append((env.payload, env))
        return out

    def readings(self, tank_id: str, include_superseded: bool = False) -> list[Reading]:
        """Oldest first by measurement time."""
        if self.config.get(tank_id) is None:
            raise UnknownTank(tank_id)
        events = [e for e, _ in self._events()]
        replaced = {e.supersedes: e.reading_id for e in events if e.supersedes}
        rows = [
            Reading(
                reading_id=e.reading_id,
                measured_at=e.measured_at,
                sounding_cm=e.sounding_cm,
                rob_m3=e.rob_m3,
                rob_t=e.rob_t,
                source=e.source,
                reason=e.reason,
                note=e.note,
                recorded_by_name=e.recorded_by_name,
                recorded_by_rank=e.recorded_by_rank,
                supersedes=e.supersedes,
                superseded_by=replaced.get(e.reading_id),
            )
            for e in events
            if e.tank_id == tank_id
        ]
        if not include_superseded:
            rows = [r for r in rows if r.superseded_by is None]
        return sorted(rows, key=lambda r: r.measured_at)

    def overview(self) -> RobOverview:
        now = self.logbook.clock()
        cfg = self.config
        statuses: list[TankStatus] = []
        alerts: list[RobAlert] = []
        for spec in cfg.tanks:
            rows = self.readings(spec.tank_id)
            latest = rows[-1] if rows else None
            previous = rows[-2] if len(rows) > 1 else None
            change = None
            if latest and previous:
                d = round(latest.rob_m3 - previous.rob_m3, 3)
                change = Change(
                    since_hours=round((latest.measured_at - previous.measured_at).total_seconds() / 3600, 2),
                    change_m3=d,
                    consumed_m3=max(-d, 0.0),
                    gained_m3=max(d, 0.0),
                )
            level = _level(latest.rob_m3 if latest else None, spec.warn_below_m3, spec.critical_below_m3)
            age = round((now - latest.measured_at).total_seconds() / 3600, 2) if latest else None
            statuses.append(
                TankStatus(
                    tank_id=spec.tank_id,
                    name=spec.name,
                    product=spec.product,
                    capacity_m3=spec.capacity_m3,
                    has_sounding_table=bool(spec.sounding_table),
                    density_t_m3=spec.density_t_m3,
                    latest=latest,
                    previous=previous,
                    change=change,
                    fill_percent=round(100 * latest.rob_m3 / spec.capacity_m3, 1) if latest else None,
                    level=level,
                    age_hours=age,
                )
            )
            if level in ("low", "critical") and latest:
                alerts.append(_low_alert(level, f"{spec.name}: {latest.rob_m3:g} m3 left", spec.tank_id, spec.product))
            if (
                change
                and latest
                and latest.reason is SoundingReason.DAILY
                and change.gained_m3 > cfg.unexplained_gain_m3
            ):
                alerts.append(
                    RobAlert(
                        code="unexplained_gain",
                        severity="warning",
                        tank_id=spec.tank_id,
                        product=spec.product,
                        message=f"{spec.name} rose {change.gained_m3:g} m3 on a daily reading; "
                        "record the bunkering or transfer if there was one",
                    )
                )
            if age is None or age > cfg.stale_after_hours:
                msg = f"{spec.name}: never sounded" if age is None else f"{spec.name}: last sounded {age:.0f} h ago"
                alerts.append(
                    RobAlert(
                        code="stale_reading",
                        severity="warning",
                        tank_id=spec.tank_id,
                        product=spec.product,
                        message=msg,
                    )
                )
        totals = self._totals(statuses)
        for t in totals:
            if t.level in ("low", "critical"):
                alerts.append(
                    _low_alert(
                        t.level,
                        f"Total {t.product.value.upper().replace('_', ' ')}: {t.rob_m3:g} m3 left",
                        None,
                        t.product,
                    )
                )
        alerts.sort(key=lambda a: (a.severity != "critical", a.code))
        return RobOverview(tanks=tuple(statuses), products=tuple(totals), alerts=tuple(alerts))

    def _totals(self, statuses: Sequence[TankStatus]) -> list[ProductTotal]:
        out = []
        for product in dict.fromkeys(s.product for s in statuses):
            group = [s for s in statuses if s.product is product]
            rob = round(sum(s.latest.rob_m3 for s in group if s.latest), 3)
            tonnes = [s.latest.rob_t for s in group if s.latest]
            missing = sum(1 for s in group if s.latest is None)
            reserve = self.config.reserves.get(product, ProductReserve())
            out.append(
                ProductTotal(
                    product=product,
                    rob_m3=rob,
                    rob_t=round(sum(t for t in tonnes if t is not None), 3)
                    if tonnes and all(t is not None for t in tonnes)
                    else None,
                    capacity_m3=round(sum(s.capacity_m3 for s in group), 3),
                    tanks_without_reading=missing,
                    level="unknown"
                    if missing == len(group)
                    else _level(rob, reserve.warn_below_m3, reserve.critical_below_m3),
                )
            )
        return out

    # writing ---------------------------------------------------------------------------------------

    def record(
        self,
        officer: Officer,
        tank_id: str,
        sounding_cm: float | None = None,
        rob_m3: float | None = None,
        measured_at: AwareDatetime | None = None,
        reason: SoundingReason = SoundingReason.DAILY,
        note: str | None = None,
        supersedes: UUID | None = None,
        reading_id: UUID | None = None,
    ) -> TankStatus:
        if self.logbook.origin is not Origin.SHIP:
            raise NotAuthorized("tank soundings are recorded on board")
        spec = self.config.get(tank_id)
        if spec is None:
            raise UnknownTank(tank_id)
        now = self.logbook.clock()
        at = measured_at or now
        if at > now + FUTURE_TOLERANCE:
            raise ValueError("a sounding cannot be taken in the future")
        if sounding_cm is not None and spec.sounding_table:
            if rob_m3 is not None:
                raise ValueError("give the sounding or the volume, not both")
            volume, source = spec.volume_at(sounding_cm), "table"
        else:
            if rob_m3 is None:
                raise ValueError(f"{spec.name} has no sounding table; enter the volume in m3")
            volume, source = rob_m3, "entered"
        if volume < 0:
            raise ValueError("a volume cannot be negative")
        if volume > spec.capacity_m3 * 1.005:
            raise ValueError(f"{volume:g} m3 is more than the {spec.capacity_m3:g} m3 capacity of {spec.name}")
        reading_id = reading_id or uuid4()
        if self.logbook.store.stream_version(reading_id):
            raise ReadingExists(str(reading_id))
        if supersedes is not None:
            old = next((r for r in self.readings(tank_id, include_superseded=True) if r.reading_id == supersedes), None)
            if old is None:
                raise UnknownReading(str(supersedes))
            if old.superseded_by is not None:
                raise Superseded(f"reading {supersedes} was already replaced")
        event = TankSounded(
            reading_id=reading_id,
            tank_id=spec.tank_id,
            tank_name=spec.name,
            product=spec.product,
            measured_at=at,
            sounding_cm=sounding_cm,
            rob_m3=volume,
            density_t_m3=spec.density_t_m3,
            rob_t=round(volume * spec.density_t_m3, 3) if spec.density_t_m3 else None,
            source=source,
            reason=reason,
            note=(note or "").strip() or None,
            supersedes=supersedes,
            recorded_by=officer.officer_id,
            recorded_by_name=officer.name,
            recorded_by_rank=officer.rank,
        )
        self.logbook.store.append(
            NewEvent(
                event_id=uuid4(),
                stream_id=reading_id,
                vessel_imo=self.logbook.vessel_imo,
                actor_id=officer.officer_id,
                device_id=self.logbook.device_id,
                origin=Origin.SHIP,
                recorded_at=now,
                payload=event,
            ),
            0,
        )
        return next(t for t in self.overview().tanks if t.tank_id == tank_id)


def _level(
    rob: float | None, warn: float | None, critical: float | None
) -> Literal["ok", "low", "critical", "unknown"]:
    if rob is None:
        return "unknown"
    if critical is not None and rob <= critical + LEVEL_EPS:
        return "critical"
    if warn is not None and rob <= warn + LEVEL_EPS:
        return "low"
    return "ok"


def _low_alert(level: str, message: str, tank_id: str | None, product: TankProduct) -> RobAlert:
    critical = level == "critical"
    return RobAlert(
        code="critical_low" if critical else "low",
        severity="critical" if critical else "warning",
        tank_id=tank_id,
        product=product,
        message=message,
    )


# --- HTTP ------------------------------------------------------------------------------------------


class RecordBody(Model):
    officer_id: str = Field(min_length=1)
    tank_id: str = Field(min_length=1)
    sounding_cm: float | None = Field(default=None, ge=0)
    rob_m3: float | None = Field(default=None, ge=0)
    measured_at: AwareDatetime | None = None
    reason: SoundingReason = SoundingReason.DAILY
    note: str | None = Field(default=None, max_length=500)
    supersedes: UUID | None = None
    reading_id: UUID | None = None


def may_sound(roles: Sequence[Role], rank: Rank, product: TankProduct) -> bool:
    """Engineers sound every tank; the chief officer may also sound the fresh water tanks. Nobody else records ROB."""
    if Role.DUTY_ENGINEER in roles or Role.CHIEF_ENGINEER in roles:
        return True
    return rank is Rank.CHIEF_OFFICER and product is TankProduct.FRESH_WATER


def create_router(service: TankSoundingService, directory: CrewDirectory) -> Any:
    from fastapi import APIRouter, HTTPException

    router = APIRouter(prefix="/v1/tank-soundings", tags=["tank-soundings"])

    def err(status: int, kind: str, message: str) -> Exception:
        return HTTPException(status, {"error": kind, "message": message})

    @router.get("", response_model=RobOverview)
    def overview() -> RobOverview:
        return service.overview()

    @router.get("/tanks/{tank_id}/readings", response_model=list[Reading])
    def readings(tank_id: str, include_superseded: bool = False, limit: int = 60) -> list[Reading]:
        try:
            return service.readings(tank_id, include_superseded)[-max(1, min(limit, 500)) :][::-1]
        except UnknownTank as e:
            raise err(404, "unknown_tank", f"no tank {tank_id}") from e

    @router.post("", response_model=TankStatus, status_code=201)
    def record(body: RecordBody) -> TankStatus:
        cred = directory.get(body.officer_id)
        if cred is None or not cred.member.active:
            raise err(404, "unknown_user", f"no active crew member {body.officer_id}")
        spec = service.config.get(body.tank_id)
        if spec is None:
            raise err(404, "unknown_tank", f"no tank {body.tank_id}")
        if not may_sound(cred.member.roles, cred.member.rank, spec.product):
            raise err(403, "not_authorized", "engineers take soundings (the chief officer also for fresh water tanks)")
        try:
            return service.record(
                cred.member.officer(),
                body.tank_id,
                body.sounding_cm,
                body.rob_m3,
                body.measured_at,
                body.reason,
                body.note,
                body.supersedes,
                body.reading_id,
            )
        except UnknownTank as e:
            raise err(404, "unknown_tank", f"no tank {body.tank_id}") from e
        except UnknownReading as e:
            raise err(404, "unknown_reading", f"no reading {e}") from e
        except ReadingExists as e:
            raise err(409, "reading_exists", f"reading {e} already exists") from e
        except Superseded as e:
            raise err(409, "superseded", str(e)) from e
        except NotAuthorized as e:
            raise err(403, "not_authorized", str(e)) from e
        except ValueError as e:
            raise err(422, "invalid", str(e)) from e

    return router
