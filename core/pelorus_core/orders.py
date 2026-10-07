"""Master's standing orders and night orders.

Not a log book page: the master issues an order with their PIN
(``OrderIssued``) and each officer of the watch signs with their PIN that they
have read it (``OrderAcknowledged``). The order text never changes; a new text
is a new order that supersedes the old one, and officers read it again. An
acknowledgement names the ``sign_hash`` of the order it read, so it always
points at the exact text.

Two kinds (``OrderKind``): the Master's / Bridge Standing Orders, which stay in
force until replaced, and a night order, which belongs to one night
(``valid_on`` is the ship's date the night starts). Who still has to read an
order is every active crew member holding the OOW role who has not signed it;
the master does not acknowledge their own order. These are Pelorus's own
records: the standing orders are the company's and the master's text, nothing
here checks them against SOLAS, STCW or the SMS.

Orders are issued and acknowledged on board and sync to the office with the
rest of the chain.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import Any
from uuid import UUID, uuid4

from pydantic import AwareDatetime, Field

from .auth.roles import Role
from .auth.service import AuthService
from .events import NewEvent, OrderAcknowledged, OrderIssued, OrderKind
from .hashing import order_ack_hash, order_hash
from .logbook import Logbook, NotAuthorized
from .models import Model, Origin
from .projection import InvalidTransition


class UnknownOrder(KeyError):
    pass


class AlreadyAcknowledged(Exception):
    pass


class Superseded(Exception):
    pass


class OrderExists(Exception):
    pass


class Acknowledgement(Model):
    officer_id: str
    officer_name: str
    acknowledged_at: AwareDatetime
    sign_hash: str


class PendingReader(Model):
    officer_id: str
    officer_name: str


class OrderStatus(Model):
    order: OrderIssued
    superseded_by: UUID | None
    acknowledgements: tuple[Acknowledgement, ...] = Field(description="Oldest first.")
    pending: tuple[PendingReader, ...] = Field(description="Officers of the watch who have not signed it yet.")
    fully_acknowledged: bool


class OrderService:
    def __init__(self, logbook: Logbook, auth: AuthService) -> None:
        self.logbook = logbook
        self.auth = auth

    def list(self, kind: OrderKind | None = None, valid_on: date | None = None) -> list[OrderStatus]:
        """Orders newest first. A standing order that was superseded is still listed (``superseded_by``)."""
        issued = self._issued()
        superseded_by = {i.supersedes: i.order_id for i, _ in issued if i.supersedes}
        out = [
            self._status(i, acks, superseded_by.get(i.order_id))
            for i, acks in issued
            if (kind is None or i.kind is kind) and (valid_on is None or i.valid_on == valid_on)
        ]
        out.sort(key=lambda s: s.order.issued_at, reverse=True)
        return out

    def get(self, order_id: UUID) -> OrderStatus:
        for s in self.list():
            if s.order.order_id == order_id:
                return s
        raise UnknownOrder(str(order_id))

    def issue(
        self,
        user_id: str,
        pin: str,
        kind: OrderKind,
        title: str,
        text: str,
        valid_on: date | None = None,
        supersedes: UUID | None = None,
        order_id: UUID | None = None,
    ) -> OrderStatus:
        member = self.auth.verify(user_id, pin)
        if Role.MASTER not in member.roles:
            raise NotAuthorized("only the master issues orders")
        self._ship_only()
        order_id = order_id or uuid4()
        if self.logbook.store.stream_version(order_id):
            raise OrderExists(str(order_id))
        if supersedes is not None:
            old = self.get(supersedes)  # raises UnknownOrder
            if old.order.kind is not kind:
                raise ValueError("an order is superseded by one of the same kind")
            if old.superseded_by is not None:
                raise Superseded(f"order {supersedes} was already superseded")
        officer = member.officer()
        issued_at = self.logbook.clock()
        title, text = title.strip(), text.strip()
        event = OrderIssued(
            order_id=order_id,
            kind=kind,
            title=title,
            text=text,
            valid_on=valid_on,
            supersedes=supersedes,
            issued_by=officer.officer_id,
            issued_by_name=officer.name,
            issued_by_rank=officer.rank,
            issued_at=issued_at,
            sign_hash=order_hash(
                order_id, kind.value, title, text, valid_on, supersedes, officer.officer_id, issued_at
            ),
        )
        self._append(order_id, event, officer.officer_id, 0, issued_at)
        return self.get(order_id)

    def acknowledge(self, order_id: UUID, user_id: str, pin: str) -> OrderStatus:
        member = self.auth.verify(user_id, pin)
        if Role.OOW not in member.roles:
            raise NotAuthorized("only an officer of the watch signs that they have read an order")
        self._ship_only()
        status = self.get(order_id)
        if status.superseded_by is not None:
            raise Superseded("this order was replaced; read the new one")
        if any(a.officer_id == member.user_id for a in status.acknowledgements):
            raise AlreadyAcknowledged("you have already signed this order")
        officer = member.officer()
        at = self.logbook.clock()
        event = OrderAcknowledged(
            order_id=order_id,
            order_sign_hash=status.order.sign_hash,
            officer_id=officer.officer_id,
            officer_name=officer.name,
            officer_rank=officer.rank,
            signer_role=Role.OOW,
            acknowledged_at=at,
            sign_hash=order_ack_hash(order_id, status.order.sign_hash, officer.officer_id, Role.OOW.value, at),
        )
        version = self.logbook.store.stream_version(order_id)
        self._append(order_id, event, officer.officer_id, version, at)
        return self.get(order_id)

    # --- internals -----------------------------------------------------------

    def _ship_only(self) -> None:
        if self.logbook.origin is not Origin.SHIP:
            raise NotAuthorized("orders are issued and signed on board")

    def _append(self, stream: UUID, payload: Any, actor: str, expected: int, at: AwareDatetime) -> None:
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

    def _issued(self) -> list[tuple[OrderIssued, list[OrderAcknowledged]]]:
        out: list[tuple[OrderIssued, list[OrderAcknowledged]]] = []
        for stream in self.logbook.store.stream_ids("OrderIssued"):
            events = [e.payload for e in self.logbook.store.read_stream(stream)]
            head = events[0]
            if not isinstance(head, OrderIssued):
                raise InvalidTransition("order stream does not start with OrderIssued")
            acks: list[OrderAcknowledged] = []
            for e in events[1:]:
                if not isinstance(e, OrderAcknowledged) or e.order_sign_hash != head.sign_hash:
                    raise InvalidTransition("order stream holds an event that does not belong to the order")
                acks.append(e)
            out.append((head, acks))
        return out

    def _status(self, order: OrderIssued, acks: list[OrderAcknowledged], superseded_by: UUID | None) -> OrderStatus:
        read = {a.officer_id for a in acks}
        pending = tuple(
            PendingReader(officer_id=m.user_id, officer_name=m.name)
            for m in self.auth.directory.members()
            if m.active and Role.OOW in m.roles and m.user_id not in read
        )
        return OrderStatus(
            order=order,
            superseded_by=superseded_by,
            acknowledgements=tuple(
                Acknowledgement(
                    officer_id=a.officer_id,
                    officer_name=a.officer_name,
                    acknowledged_at=a.acknowledged_at,
                    sign_hash=a.sign_hash,
                )
                for a in acks
            ),
            pending=pending,
            fully_acknowledged=not pending,
        )


# --- HTTP --------------------------------------------------------------------


class IssueBody(Model):
    kind: OrderKind
    title: str = Field(min_length=3, max_length=200)
    text: str = Field(min_length=3, max_length=20000)
    valid_on: date | None = None
    supersedes: UUID | None = None
    order_id: UUID | None = Field(default=None, description="Client idempotency key; a retry gets 409 order_exists.")
    master_id: str = Field(min_length=1)
    pin: str = Field(min_length=4, max_length=6)


class AcknowledgeBody(Model):
    officer_id: str = Field(min_length=1)
    pin: str = Field(min_length=4, max_length=6)


def create_router(service: OrderService) -> Any:
    """``GET /v1/orders?kind=&valid_on=``, ``POST /v1/orders``, ``POST /v1/orders/{id}/acknowledge``.

    Errors use the ``auth.api`` shape, plus 404 ``unknown_order``, 409
    ``order_exists`` / ``already_acknowledged`` / ``superseded``.
    """
    from fastapi import APIRouter

    from .auth.api import _err, _guard

    router = APIRouter(prefix="/v1/orders", tags=["orders"])

    def guard(fn: Callable[[], OrderStatus]) -> OrderStatus:
        try:
            return _guard(fn)
        except UnknownOrder as e:
            raise _err(404, "unknown_order", f"no order {e}") from e
        except OrderExists as e:
            raise _err(409, "order_exists", f"order {e} already exists") from e
        except AlreadyAcknowledged as e:
            raise _err(409, "already_acknowledged", str(e)) from e
        except Superseded as e:
            raise _err(409, "superseded", str(e)) from e

    @router.get("", response_model=list[OrderStatus])
    def orders(kind: OrderKind | None = None, valid_on: date | None = None) -> list[OrderStatus]:
        return service.list(kind, valid_on)

    @router.post("", response_model=OrderStatus, status_code=201)
    def issue(body: IssueBody) -> OrderStatus:
        return guard(
            lambda: service.issue(
                body.master_id,
                body.pin,
                body.kind,
                body.title,
                body.text,
                body.valid_on,
                body.supersedes,
                body.order_id,
            )
        )

    @router.post("/{order_id}/acknowledge", response_model=OrderStatus)
    def acknowledge(order_id: UUID, body: AcknowledgeBody) -> OrderStatus:
        return guard(lambda: service.acknowledge(order_id, body.officer_id, body.pin))

    return router
