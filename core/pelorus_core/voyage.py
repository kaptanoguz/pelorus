"""The voyage plan and the suggestions the entry forms draw from it.

The master or a deck officer sets the ports in order and what is done at each
(load, discharge, bunker, other). The plan is a ``VoyagePlanned`` event; a new
plan replaces the old one and the old one stays in the chain. Nothing here
refuses an entry: the plan only decides what the form offers first.

Progress is read from the deck log's ``CARGO_OPS`` lines (direction, port,
operation), not stored: a cargo line that is not dismissed counts. Steps are
taken in the order of the plan, so after loading at A with no second loading
port planned, the next step is the discharge at C.

Routes:

- ``GET /v1/voyage``: the plan, its steps with their status and the next step
- ``PUT /v1/voyage``: set the plan (optional manual ``departure_at``, ``eta_at`` with zone, ``distance_nm``, and
  per port ``eta_at`` / ``etd_at``; nothing is computed).
  403 ``not_authorized`` (the officer does not keep the deck log),
  404 ``unknown_user``, 422 for a plan without ports
"""

# No `from __future__ import annotations`: FastAPI reads the annotations at runtime.

from collections.abc import Sequence
from datetime import datetime
from typing import Any, Literal
from uuid import UUID, uuid4, uuid5

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from .auth.crew import CrewDirectory
from .events import NewEvent, VoyagePlanned, VoyagePort
from .logbook import Logbook
from .models import Book
from .projection import EntryStatus

_PLAN_NS = UUID("c3b4a6e2-5d0f-4f7a-9a41-2b8f6d1e7c90")

LOADING, DISCHARGING = "Loading", "Discharging"
COMMENCED, COMPLETED = "Cargo operation commenced", "Cargo operation completed"
_DIRECTION_OF = {"load": LOADING, "discharge": DISCHARGING}

StepStatus = Literal["pending", "in_progress", "done"]


class PlanView(BaseModel):
    voyage_no: str | None
    ports: list[VoyagePort]
    planned_by_name: str
    planned_at: datetime
    departure_at: datetime | None = None
    eta_at: datetime | None = None
    distance_nm: float | None = None


class StepView(BaseModel):
    port: str
    purpose: Literal["load", "discharge", "bunker", "other"]
    direction: str | None = Field(description="Value of the cargo form's direction field for load and discharge.")
    status: StepStatus
    eta_at: datetime | None = None
    etd_at: datetime | None = None


class VoyageView(BaseModel):
    plan: PlanView | None
    steps: list[StepView]
    next: StepView | None = Field(description="First step of the plan that is not done, in plan order.")


class PlanBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    officer_id: str = Field(min_length=1)
    voyage_no: str | None = Field(default=None, max_length=40)
    ports: list[VoyagePort] = Field(min_length=1, max_length=40)
    departure_at: AwareDatetime | None = None
    eta_at: AwareDatetime | None = None
    distance_nm: float | None = Field(default=None, ge=0, le=30000)


def _norm(name: object) -> str:
    return " ".join(str(name or "").split()).casefold()


class VoyageService:
    def __init__(self, logbook: Logbook) -> None:
        self.logbook = logbook
        self.stream_id = uuid5(_PLAN_NS, logbook.vessel_imo)

    def plan(self) -> VoyagePlanned | None:
        plan = None
        for env in self.logbook.store.read_stream(self.stream_id):
            if isinstance(env.payload, VoyagePlanned):
                plan = env.payload
        return plan

    def set_plan(
        self,
        officer_id: str,
        officer_name: str,
        voyage_no: str | None,
        ports: Sequence[VoyagePort],
        departure_at: datetime | None = None,
        eta_at: datetime | None = None,
        distance_nm: float | None = None,
    ) -> None:
        cleaned = []
        for p in ports:
            name = " ".join(p.name.split())
            if name:
                cleaned.append(
                    VoyagePort(name=name, purposes=tuple(dict.fromkeys(p.purposes)), eta_at=p.eta_at, etd_at=p.etd_at)
                )
        if not cleaned:
            raise ValueError("a voyage plan needs at least one port")
        if departure_at and eta_at and eta_at < departure_at:
            raise ValueError("the ETA is before the departure")
        previous: VoyagePort | None = None
        for p in cleaned:
            if p.eta_at and p.etd_at and p.etd_at < p.eta_at:
                raise ValueError(f"{p.name}: the departure is before the ETA")
            if previous and previous.etd_at and p.eta_at and p.eta_at < previous.etd_at:
                raise ValueError(f"{p.name}: the ETA is before the departure from {previous.name}")
            previous = p
        version = self.logbook.store.stream_version(self.stream_id)
        at = self.logbook.clock()
        self.logbook.store.append(
            NewEvent(
                event_id=uuid4(),
                stream_id=self.stream_id,
                vessel_imo=self.logbook.vessel_imo,
                actor_id=officer_id,
                device_id=self.logbook.device_id,
                origin=self.logbook.origin,
                recorded_at=at,
                payload=VoyagePlanned(
                    voyage_no=(voyage_no or "").strip() or None,
                    ports=tuple(cleaned),
                    planned_by=officer_id,
                    planned_by_name=officer_name,
                    planned_at=at,
                    departure_at=departure_at,
                    eta_at=eta_at,
                    distance_nm=distance_nm,
                ),
            ),
            version,
        )

    def cargo_lines(self) -> list[tuple[str, str, str]]:
        """(direction, normalised port, operation) of every cargo line that is not dismissed."""
        out = []
        for s in self.logbook.entries():
            e = s.current
            if e.book is not Book.DECK or e.entry_code != "CARGO_OPS" or s.status is EntryStatus.DISMISSED:
                continue
            f = {k: v.value for k, v in e.fields.items()}
            if f.get("direction") and f.get("port") and f.get("operation"):
                out.append((str(f["direction"]), _norm(f["port"]), str(f["operation"])))
        return out

    def view(self) -> VoyageView:
        plan = self.plan()
        if plan is None:
            return VoyageView(plan=None, steps=[], next=None)
        lines = self.cargo_lines()
        steps: list[StepView] = []
        for p in plan.ports:
            for purpose in p.purposes:
                direction = _DIRECTION_OF.get(purpose)
                status: StepStatus = "pending"
                if direction:
                    ops = {op for d, port, op in lines if d == direction and port == _norm(p.name)}
                    status = "done" if COMPLETED in ops else "in_progress" if COMMENCED in ops else "pending"
                steps.append(
                    StepView(
                        port=p.name,
                        purpose=purpose,
                        direction=direction,
                        status=status,
                        eta_at=p.eta_at,
                        etd_at=p.etd_at,
                    )
                )
        nxt = next((s for s in steps if s.status != "done" and s.direction), None)
        return VoyageView(
            plan=PlanView(
                voyage_no=plan.voyage_no,
                ports=list(plan.ports),
                planned_by_name=plan.planned_by_name,
                planned_at=plan.planned_at,
                departure_at=plan.departure_at,
                eta_at=plan.eta_at,
                distance_nm=plan.distance_nm,
            ),
            steps=steps,
            next=nxt,
        )


def _err(status: int, kind: str, message: str) -> Exception:
    from fastapi import HTTPException

    return HTTPException(status, {"error": kind, "message": message})


def create_router(service: VoyageService, directory: CrewDirectory) -> Any:
    from fastapi import APIRouter

    router = APIRouter(prefix="/v1", tags=["voyage"])

    @router.get("/voyage", response_model=VoyageView)
    def get_voyage() -> VoyageView:
        return service.view()

    @router.put("/voyage", response_model=VoyageView)
    def put_voyage(body: PlanBody) -> VoyageView:
        cred = directory.get(body.officer_id)
        if cred is None or not cred.member.active:
            raise _err(404, "unknown_user", f"no active crew member {body.officer_id}")
        officer = cred.member.officer()
        if officer.rank not in service.logbook.signing_policy.get(Book.DECK, frozenset()):
            raise _err(403, "not_authorized", f"{officer.rank} does not keep the deck log")
        try:
            service.set_plan(
                officer.officer_id,
                officer.name,
                body.voyage_no,
                body.ports,
                body.departure_at,
                body.eta_at,
                body.distance_nm,
            )
        except ValueError as e:
            raise _err(422, "invalid", str(e)) from e
        return service.view()

    return router
