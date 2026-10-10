"""TMSA evidence: manual tags on board and the readiness view in the office.

On board (``TmsaService``, ``create_router``): an officer, with their PIN, tags a log entry or a master's order
as evidence for one TMSA element. The tag is a separate event (``TmsaTagged``); the tagged record is untouched,
so a signed entry stays exactly as signed. A wrong tag is removed with ``TmsaTagRemoved`` and a reason, never
deleted.

In the office (``add_office_routes``): read-only, from the ship mirror, signed records only. The mapping and the
percentages are ``tmsa_models``; they are evidence coverage (internal), never a TMSA assessment.

Routes (the repository's ``/v1`` prefix, not ``/api``):

- ship: ``GET /v1/tmsa/elements``, ``GET /v1/tmsa/tags?target_id=``, ``POST /v1/tmsa/tags``,
  ``POST /v1/tmsa/tags/{tag_id}/remove``
- office: ``GET /v1/fleet/vessels/{vessel_id}/tmsa-readiness?from=&to=&tz=`` and
  ``GET /v1/fleet/vessels/{vessel_id}/tmsa/elements/{number}/evidence?from=&to=&tz=``
"""

# No `from __future__ import annotations`: FastAPI reads the annotations at runtime.

from collections.abc import Callable
from datetime import date, datetime
from typing import Annotated, Any
from uuid import UUID, uuid4

from pydantic import AwareDatetime, Field

from .auth.service import AuthService
from .countersign import _tz
from .events import NewEvent, OrderIssued, TmsaTagged, TmsaTagRemoved, TmsaTagTarget
from .fleet import MAX_RANGE_DAYS, FleetReader
from .logbook import Logbook
from .models import Book, Model, Origin, Rank
from .projection import InvalidTransition
from .tmsa_models import (
    ELEMENT_BY_NUMBER,
    TMSA_ELEMENTS,
    Candidate,
    Evidence,
    ManualTag,
    TmsaElement,
    TmsaReadiness,
    collect_evidence,
    evaluate,
)


class UnknownTarget(KeyError):
    pass


class UnknownTag(KeyError):
    pass


class AlreadyTagged(Exception):
    pass


class TagRemoved(Exception):
    pass


class Tag(Model):
    tag_id: UUID
    target_kind: TmsaTagTarget
    target_id: UUID
    element: int
    element_title: str
    note: str
    tagged_by_name: str
    tagged_by_rank: Rank
    tagged_at: AwareDatetime
    removed: bool = False


def active_tags(events: list[TmsaTagged | TmsaTagRemoved]) -> list[TmsaTagged]:
    """The tags that were not removed, oldest first."""
    removed = {e.tag_id for e in events if isinstance(e, TmsaTagRemoved)}
    return [e for e in events if isinstance(e, TmsaTagged) and e.tag_id not in removed]


# --- on board -------------------------------------------------------------------


class TmsaService:
    def __init__(self, logbook: Logbook, auth: AuthService) -> None:
        self.logbook = logbook
        self.auth = auth

    def tags(self, target_id: UUID | None = None) -> list[Tag]:
        """Active tags, newest first; those of one record when ``target_id`` is given."""
        out = [_tag(t) for t in active_tags(self._events()) if target_id is None or t.target_id == target_id]
        out.sort(key=lambda t: t.tagged_at, reverse=True)
        return out

    def tag(
        self,
        user_id: str,
        pin: str,
        target_kind: TmsaTagTarget,
        target_id: UUID,
        element: int,
        note: str = "",
        tag_id: UUID | None = None,
    ) -> Tag:
        member = self.auth.verify(user_id, pin)
        if element not in ELEMENT_BY_NUMBER:
            raise ValueError(f"TMSA has no element {element}")
        self._ship_only()
        if not self._target_exists(target_kind, target_id):
            raise UnknownTarget(str(target_id))
        tag_id = tag_id or uuid4()
        if self.logbook.store.stream_version(tag_id):
            raise AlreadyTagged(f"tag {tag_id} already exists")
        if any(t.target_id == target_id and t.element == element for t in active_tags(self._events())):
            raise AlreadyTagged(f"this record is already tagged to element {element}")
        officer = member.officer()
        at = self.logbook.clock()
        event = TmsaTagged(
            tag_id=tag_id,
            target_kind=target_kind,
            target_id=target_id,
            element=element,
            note=note.strip(),
            tagged_by=officer.officer_id,
            tagged_by_name=officer.name,
            tagged_by_rank=officer.rank,
            tagged_at=at,
        )
        self._append(tag_id, event, officer.officer_id, 0, at)
        return _tag(event)

    def remove(self, tag_id: UUID, user_id: str, pin: str, reason: str) -> None:
        member = self.auth.verify(user_id, pin)
        self._ship_only()
        events = self._events()
        if not any(isinstance(e, TmsaTagged) and e.tag_id == tag_id for e in events):
            raise UnknownTag(str(tag_id))
        if any(isinstance(e, TmsaTagRemoved) and e.tag_id == tag_id for e in events):
            raise TagRemoved("this tag was already removed")
        officer = member.officer()
        at = self.logbook.clock()
        event = TmsaTagRemoved(
            tag_id=tag_id,
            removed_by=officer.officer_id,
            removed_by_name=officer.name,
            removed_at=at,
            reason=reason.strip(),
        )
        self._append(tag_id, event, officer.officer_id, self.logbook.store.stream_version(tag_id), at)

    # --- internals -----------------------------------------------------------

    def _events(self) -> list[TmsaTagged | TmsaTagRemoved]:
        out: list[TmsaTagged | TmsaTagRemoved] = []
        for stream in self.logbook.store.stream_ids("TmsaTagged"):
            for env in self.logbook.store.read_stream(stream):
                if not isinstance(env.payload, TmsaTagged | TmsaTagRemoved):
                    raise InvalidTransition("TMSA tag stream holds an event that does not belong to it")
                out.append(env.payload)
        return out

    def _target_exists(self, kind: TmsaTagTarget, target_id: UUID) -> bool:
        if not self.logbook.store.stream_version(target_id):
            return False
        head = self.logbook.store.read_stream(target_id)[0].payload
        return isinstance(head, OrderIssued) if kind is TmsaTagTarget.ORDER else head.event_type == "LogCreated"

    def _ship_only(self) -> None:
        from .logbook import NotAuthorized

        if self.logbook.origin is not Origin.SHIP:
            raise NotAuthorized("evidence is tagged on board")

    def _append(self, stream: UUID, payload: Any, actor: str, expected: int, at: datetime) -> None:
        self.logbook.store.append(
            NewEvent(
                event_id=uuid4(),
                stream_id=stream,
                vessel_imo=self.logbook.vessel_imo,
                actor_id=actor,
                device_id=self.logbook.device_id,
                origin=Origin.SHIP,
                recorded_at=at,
                payload=payload,
            ),
            expected,
        )


def _tag(t: TmsaTagged) -> Tag:
    return Tag(
        tag_id=t.tag_id,
        target_kind=t.target_kind,
        target_id=t.target_id,
        element=t.element,
        element_title=ELEMENT_BY_NUMBER[t.element].title,
        note=t.note,
        tagged_by_name=t.tagged_by_name,
        tagged_by_rank=t.tagged_by_rank,
        tagged_at=t.tagged_at,
    )


class TagBody(Model):
    target_kind: TmsaTagTarget
    target_id: UUID
    element: int = Field(ge=1, le=13)
    note: str = Field(default="", max_length=300)
    tag_id: UUID | None = Field(default=None, description="Client idempotency key; a retry gets 409 already_tagged.")
    officer_id: str = Field(min_length=1)
    pin: str = Field(min_length=4, max_length=6)


class RemoveBody(Model):
    reason: str = Field(min_length=3, max_length=300)
    officer_id: str = Field(min_length=1)
    pin: str = Field(min_length=4, max_length=6)


def create_router(service: TmsaService) -> Any:
    from fastapi import APIRouter

    from .auth.api import _err, _guard

    router = APIRouter(prefix="/v1/tmsa", tags=["tmsa"])

    def guard(fn: Callable[[], Any]) -> Any:
        try:
            return _guard(fn)
        except UnknownTarget as e:
            raise _err(404, "unknown_target", f"no such record {e}") from e
        except UnknownTag as e:
            raise _err(404, "unknown_tag", f"no tag {e}") from e
        except AlreadyTagged as e:
            raise _err(409, "already_tagged", str(e)) from e
        except TagRemoved as e:
            raise _err(409, "tag_removed", str(e)) from e

    @router.get("/elements", response_model=list[TmsaElement])
    def elements() -> list[TmsaElement]:
        return list(TMSA_ELEMENTS)

    @router.get("/tags", response_model=list[Tag])
    def tags(target_id: UUID | None = None) -> list[Tag]:
        return service.tags(target_id)

    @router.post("/tags", response_model=Tag, status_code=201)
    def tag(body: TagBody) -> Tag:
        return guard(
            lambda: service.tag(
                body.officer_id, body.pin, body.target_kind, body.target_id, body.element, body.note, body.tag_id
            )
        )

    @router.post("/tags/{tag_id}/remove", status_code=204)
    def remove(tag_id: UUID, body: RemoveBody) -> None:
        guard(lambda: service.remove(tag_id, body.officer_id, body.pin, body.reason))

    return router


# --- in the office ---------------------------------------------------------------


def build_candidates(r: FleetReader, start: date, end: date, utc_offset_min: int) -> list[Candidate]:
    """Signed entries (every book) and orders of the period, from the mirror. Raises ValueError on a bad period."""
    out: list[Candidate] = []
    for book in Book:
        log = r.logbook(book, start, end, utc_offset_min, signed_only=True)
        for page in log.pages:
            for e in page.entries:
                if e.signature is None:
                    continue
                out.append(
                    Candidate(
                        kind="entry",
                        ref_id=e.entry_id,
                        title=e.title,
                        occurred_at=e.occurred_at,
                        book=book,
                        entry_code=e.entry_code,
                        fields={k: str(v.value) for k, v in e.fields.items()},
                        signed_by=e.signature.signer_name,
                    )
                )
    tz = _tz(utc_offset_min)
    for order, _acks in r.orders():
        if start <= order.issued_at.astimezone(tz).date() <= end:
            out.append(
                Candidate(
                    kind="order",
                    ref_id=order.order_id,
                    title=order.title,
                    occurred_at=order.issued_at,
                    order_kind=order.kind,
                    signed_by=order.issued_by_name,
                )
            )
    return out


def manual_tags(r: FleetReader) -> list[ManualTag]:
    return [
        ManualTag(
            tag_id=t.tag_id,
            target_id=t.target_id,
            element=t.element,
            note=t.note,
            tagged_by_name=t.tagged_by_name,
            tagged_at=t.tagged_at,
        )
        for t in active_tags(r.tmsa_events())
    ]


def readiness(r: FleetReader, start: date, end: date, utc_offset_min: int) -> TmsaReadiness:
    candidates = build_candidates(r, start, end, utc_offset_min)
    elements, overall = evaluate(candidates, manual_tags(r))
    _, received = r.head()
    return TmsaReadiness(
        vessel_id=r.vessel_imo,
        start=start,
        end=end,
        utc_offset_min=utc_offset_min,
        overall_pct=overall,
        elements=elements,
        last_received_at=received,
    )


def element_evidence(r: FleetReader, number: int, start: date, end: date, utc_offset_min: int) -> list[Evidence]:
    return collect_evidence(build_candidates(r, start, end, utc_offset_min), manual_tags(r))[number]


def add_office_routes(router: Any, reader: Callable[..., FleetReader]) -> None:
    from fastapi import Depends, HTTPException, Query

    def period(start: date, end: date) -> None:
        if end < start:
            raise ValueError("'to' is before 'from'")
        if (end - start).days + 1 > MAX_RANGE_DAYS:
            raise ValueError(f"at most {MAX_RANGE_DAYS} days at a time")

    @router.get("/vessels/{vessel_id}/tmsa-readiness", response_model=TmsaReadiness)
    def tmsa_readiness(
        r: Annotated[FleetReader, Depends(reader)],
        start: Annotated[date, Query(alias="from")],
        end: Annotated[date, Query(alias="to")],
        tz: Annotated[int, Query(ge=-14 * 60, le=14 * 60)] = 0,
    ) -> TmsaReadiness:
        try:
            period(start, end)
            return readiness(r, start, end, tz)
        except ValueError as e:
            raise HTTPException(422, {"error": "invalid_period", "message": str(e)}) from e

    @router.get("/vessels/{vessel_id}/tmsa/elements/{number}/evidence", response_model=list[Evidence])
    def tmsa_evidence(
        r: Annotated[FleetReader, Depends(reader)],
        number: int,
        start: Annotated[date, Query(alias="from")],
        end: Annotated[date, Query(alias="to")],
        tz: Annotated[int, Query(ge=-14 * 60, le=14 * 60)] = 0,
    ) -> list[Evidence]:
        if number not in ELEMENT_BY_NUMBER:
            raise HTTPException(404, {"error": "unknown_element", "message": f"TMSA has no element {number}"})
        try:
            period(start, end)
            return element_evidence(r, number, start, end, tz)
        except ValueError as e:
            raise HTTPException(422, {"error": "invalid_period", "message": str(e)}) from e


__all__ = ["TmsaService", "add_office_routes", "create_router", "readiness"]
