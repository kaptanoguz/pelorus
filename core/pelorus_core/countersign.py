"""The countersignature of a log book page.

A page is one book's entries dated on one day in ship's time (the same day
the inspector PDF puts on a deck log page). The master reviews the page and
countersigns it with their PIN; on the engine log the chief engineer may
countersign it instead (``COUNTERSIGN_ROLES``). One countersignature covers a
page as it stands, whoever gave it; the countersignature is a ``PageCountersigned``
event on the page's own stream in the ship chain, so it syncs to the office
mirror like every other event.

The master countersigns only a finished page: every entry on it signed by the
officer in charge. A correction on the page afterwards is never blocked; it
leaves the countersignature in place but no longer matching (``stale``), and
the master countersigns the page again, chained to the earlier one.

The PIN check is ``AuthService.verify``, the same as for an entry signature.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from datetime import UTC, date, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4, uuid5

from pydantic import AwareDatetime, Field

from .auth.roles import Role
from .auth.service import AuthService
from .events import CountersignedEntry, NewEvent, PageCountersigned
from .hashing import countersign_hash
from .logbook import Logbook, NotAuthorized
from .models import Book, Model, Origin
from .projection import EntryState, EntryStatus, InvalidTransition

# uuid5 namespace for page streams: one stream per vessel, book, day and zone.
PAGE_NAMESPACE = UUID("3f0c2a52-6a0e-5b8e-9a43-6d1f0e7c2b11")

# Who may countersign a page of each book. The master countersigns every book.
COUNTERSIGN_ROLES: dict[Book, frozenset[Role]] = {b: frozenset({Role.MASTER}) for b in Book}
COUNTERSIGN_ROLES[Book.ENGINE] = frozenset({Role.MASTER, Role.CHIEF_ENGINEER})


def countersign_role(book: Book, roles: Iterable[Role]) -> Role | None:
    """The role a crew member countersigns this book in: master first, else
    chief engineer where the book allows it; None if they may not."""
    held = COUNTERSIGN_ROLES.get(book, frozenset()) & set(roles)
    for role in (Role.MASTER, Role.CHIEF_ENGINEER):
        if role in held:
            return role
    return None


_UNSIGNED = (EntryStatus.PENDING, EntryStatus.APPROVED, EntryStatus.AMENDED)


def page_stream_id(vessel_imo: str, book: Book, day: date, utc_offset_min: int) -> UUID:
    return uuid5(PAGE_NAMESPACE, f"{vessel_imo}/{book.value}/{day.isoformat()}/{utc_offset_min}")


def _tz(utc_offset_min: int) -> timezone:
    return UTC if utc_offset_min == 0 else timezone(timedelta(minutes=utc_offset_min))


class PageEntry(Model):
    entry_id: UUID
    revision: int
    status: EntryStatus
    entry_code: str
    title: str
    occurred_at: AwareDatetime
    sign_hash: str | None = None


class PageStatus(Model):
    """One page as the master sees it before countersigning."""

    book_type: Book
    date: date
    utc_offset_min: int
    entries: tuple[PageEntry, ...]
    unsigned: tuple[UUID, ...] = Field(description="Entries still waiting for the officer's signature.")
    countersignatures: tuple[PageCountersigned, ...] = Field(description="Oldest first.")
    countersigned: bool = Field(description="The latest countersignature covers the page as it is now.")
    stale: bool = Field(description="Countersigned, but the page changed since.")
    can_countersign: bool


class PageNotReady(Exception):
    def __init__(self, unsigned: Sequence[UUID]) -> None:
        super().__init__(f"{len(unsigned)} entries on this page are not signed yet")
        self.unsigned = tuple(unsigned)


class EmptyPage(Exception):
    pass


class StalePage(Exception):
    """The page changed after the master opened it; nothing was countersigned."""


class AlreadyCountersigned(Exception):
    pass


def fold_page(events: Iterable[PageCountersigned]) -> tuple[PageCountersigned, ...]:
    """Check each countersignature's hash and its link to the one before."""
    out: list[PageCountersigned] = []
    for e in events:
        prev = out[-1].sign_hash if out else None
        if e.prev_sign_hash != prev:
            raise InvalidTransition("countersignature does not chain to the previous one")
        if e.sign_hash != _hash(e, prev):
            raise InvalidTransition("countersignature sign_hash does not match the page")
        out.append(e)
    return tuple(out)


def _hash(e: PageCountersigned, prev: str | None) -> str:
    return countersign_hash(
        e.book_type.value,
        e.date,
        e.utc_offset_min,
        e.master_id,
        e.signed_at,
        [(x.entry_id, x.revision, x.sign_hash) for x in e.entries],
        prev,
        e.signer_role.value,
        e.method,
    )


def _covers(cs: PageCountersigned, entries: Sequence[PageEntry]) -> bool:
    return {(x.entry_id, x.revision, x.sign_hash) for x in cs.entries} == {
        (e.entry_id, e.revision, e.sign_hash) for e in entries
    }


def page_entries(states: Iterable[EntryState], book: Book, day: date, utc_offset_min: int) -> tuple[PageEntry, ...]:
    """The entries on one page: ``book`` entries dated ``day`` in ship's time,
    dismissed drafts left out, in time order. Used on board and by the office
    reading the mirror, so both see the same page."""
    tz = _tz(utc_offset_min)
    on_page: list[EntryState] = [
        s
        for s in states
        if s.current.book is book
        and s.status is not EntryStatus.DISMISSED
        and s.current.occurred_at.astimezone(tz).date() == day
    ]
    on_page.sort(key=lambda s: s.current.occurred_at)  # stable: same time keeps chain order
    return tuple(
        PageEntry(
            entry_id=s.current.entry_id,
            revision=s.revision,
            status=s.status,
            entry_code=s.current.entry_code,
            title=s.current.title,
            occurred_at=s.current.occurred_at,
            sign_hash=current_sign_hash(s),
        )
        for s in on_page
    )


def current_sign_hash(s: EntryState) -> str | None:
    """The signature on the entry as it stands, or None if the current
    revision is not signed (a draft, or corrected after signing)."""
    if s.status is EntryStatus.SIGNED and s.signatures and s.signatures[-1].revision == s.revision:
        return s.signatures[-1].sign_hash
    return None


def page_status(
    book: Book,
    day: date,
    utc_offset_min: int,
    entries: tuple[PageEntry, ...],
    history: tuple[PageCountersigned, ...],
) -> PageStatus:
    unsigned = tuple(e.entry_id for e in entries if e.status in _UNSIGNED)
    latest = history[-1] if history else None
    countersigned = latest is not None and _covers(latest, entries)
    return PageStatus(
        book_type=book,
        date=day,
        utc_offset_min=utc_offset_min,
        entries=entries,
        unsigned=unsigned,
        countersignatures=history,
        countersigned=countersigned,
        stale=latest is not None and not countersigned,
        can_countersign=bool(entries) and not unsigned and not countersigned,
    )


class CountersignService:
    def __init__(self, logbook: Logbook, auth: AuthService) -> None:
        self.logbook = logbook
        self.auth = auth

    def page(self, book: Book, day: date, utc_offset_min: int = 0) -> PageStatus:
        entries = page_entries(self.logbook.entries(), book, day, utc_offset_min)
        return page_status(book, day, utc_offset_min, entries, self._history(book, day, utc_offset_min))

    def countersign(
        self,
        book: Book,
        day: date,
        utc_offset_min: int,
        user_id: str,
        pin: str,
        seen: Iterable[tuple[UUID, int]],
    ) -> PageStatus:
        """``seen`` is (entry_id, revision) of each entry shown to the master
        when they pressed Countersign; if the page has changed since, nothing
        is written."""
        member = self.auth.verify(user_id, pin)  # PIN first, as for an entry signature
        role = countersign_role(book, member.roles)
        if role is None:
            raise NotAuthorized(
                "only the master or the chief engineer countersigns an engine log page"
                if book is Book.ENGINE
                else "only the master countersigns a page"
            )
        if self.logbook.origin is not Origin.SHIP:
            raise NotAuthorized("pages are countersigned on board")
        stream = page_stream_id(self.logbook.vessel_imo, book, day, utc_offset_min)
        expected = self.logbook.store.stream_version(stream)
        status = self.page(book, day, utc_offset_min)
        if not status.entries:
            raise EmptyPage(f"no {book} entries on {day:%d-%b-%Y}".upper())
        if status.unsigned:
            raise PageNotReady(status.unsigned)
        if set(seen) != {(e.entry_id, e.revision) for e in status.entries}:
            raise StalePage("the page changed after it was opened; read it again")
        if status.countersigned:
            raise AlreadyCountersigned("this page is already countersigned as it stands")

        officer = member.officer()
        signed_at = self.logbook.clock()
        prev = status.countersignatures[-1].sign_hash if status.countersignatures else None
        refs = [(e.entry_id, e.revision, e.sign_hash or "") for e in status.entries]
        event = PageCountersigned(
            book_type=book,
            date=day,
            utc_offset_min=utc_offset_min,
            master_id=officer.officer_id,
            master_name=officer.name,
            master_rank=officer.rank,
            signer_role=role,
            signed_at=signed_at,
            entries=tuple(CountersignedEntry(entry_id=i, revision=r, sign_hash=h) for i, r, h in refs),
            prev_sign_hash=prev,
            sign_hash=countersign_hash(
                book.value, day, utc_offset_min, officer.officer_id, signed_at, refs, prev, role.value
            ),
        )
        self.logbook.store.append(
            NewEvent(
                event_id=uuid4(),
                stream_id=stream,
                vessel_imo=self.logbook.vessel_imo,
                actor_id=officer.officer_id,
                device_id=self.logbook.device_id,
                origin=Origin.SHIP,
                recorded_at=signed_at,
                payload=event,
            ),
            expected,
        )
        return self.page(book, day, utc_offset_min)

    # --- internals -----------------------------------------------------------

    def _history(self, book: Book, day: date, utc_offset_min: int) -> tuple[PageCountersigned, ...]:
        stream = page_stream_id(self.logbook.vessel_imo, book, day, utc_offset_min)
        return fold_page(e.payload for e in self.logbook.store.read_stream(stream))  # type: ignore[misc]


# --- HTTP --------------------------------------------------------------------


class _SeenEntry(Model):
    entry_id: UUID
    revision: int = Field(ge=1)


class CountersignBody(Model):
    """What the PinSignatureModal sends in countersign mode. ``entries`` are
    the entries (and revisions) shown on the page. ``master_id`` is whoever
    countersigns: the master, or the chief engineer on the engine log."""

    book_type: Book
    date: date
    utc_offset_min: int = Field(default=0, ge=-14 * 60, le=14 * 60)
    master_id: str = Field(min_length=1)
    pin: str = Field(min_length=4, max_length=6)
    entries: tuple[_SeenEntry, ...] = Field(min_length=1)


def create_router(service: CountersignService) -> Any:
    """``GET /v1/logbooks/{book}/pages/{date}?tz=<min>`` and ``POST /v1/logbooks/countersign``.

    Errors use the ``auth.api`` shape, plus:

    - 409 ``unsigned_entries`` with ``entries`` (ids still to be signed)
    - 409 ``stale_page`` / ``already_countersigned``
    - 422 ``empty_page``
    """
    from fastapi import APIRouter, Query

    from .auth.api import _err, _guard

    router = APIRouter(prefix="/v1/logbooks", tags=["countersign"])

    def guard(fn: Callable[[], PageStatus]) -> PageStatus:
        try:
            return _guard(fn)
        except PageNotReady as e:
            raise _err(409, "unsigned_entries", str(e), entries=[str(i) for i in e.unsigned]) from e
        except StalePage as e:
            raise _err(409, "stale_page", str(e)) from e
        except AlreadyCountersigned as e:
            raise _err(409, "already_countersigned", str(e)) from e
        except EmptyPage as e:
            raise _err(422, "empty_page", str(e)) from e

    @router.get("/{book}/pages/{day}", response_model=PageStatus)
    def page(book: Book, day: date, tz: int = Query(default=0, ge=-14 * 60, le=14 * 60)) -> PageStatus:
        return service.page(book, day, tz)

    @router.post("/countersign", response_model=PageStatus)
    def countersign(body: CountersignBody) -> PageStatus:
        return guard(
            lambda: service.countersign(
                body.book_type,
                body.date,
                body.utc_offset_min,
                body.master_id,
                body.pin,
                [(e.entry_id, e.revision) for e in body.entries],
            )
        )

    return router
