"""Office inspection mode and PDF export: read-only, over the verified mirror.

- ``GET /v1/fleet/vessels/{id}/reports/{book}.pdf``: the same inspector PDF the ship draws
  (``reports``), rebuilt from the office mirror. The page seals do not depend on who draws
  the PDF, so a page printed here and one printed on board carry the same seal.
- ``GET /v1/fleet/vessels/{id}/inspection``: what an auditor looks at for one book and period:
  the hash chain check, every signed entry with who created, approved and signed it, correction
  revisions, the master's countersignature state per page and the page seals.
- ``GET /v1/fleet/vessels/{id}/inspection/package.pdf``: a cover sheet and the PDF of every book
  with signed entries in the period, in one file.

The office writes nothing here. Corrections stay on ``POST /v1/vessels/{imo}/corrections`` as
separate revisions. This is a view for audits (PSC, flag, class, ISM, vetting); it states what
the record shows and makes no claim of compliance with any scheme.
"""

# No `from __future__ import annotations`: FastAPI reads the annotations at runtime.

import io
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any
from uuid import UUID

from pydantic import AwareDatetime, Field

from .countersign import _tz, current_sign_hash, fold_page, page_entries, page_status, page_stream_id
from .events import (
    EventEnvelope,
    LogApproved,
    LogCorrectionRequested,
    LogCreated,
    LogDismissed,
    LogSentBack,
    LogSigned,
    PageCountersigned,
)
from .fleet import MAX_RANGE_DAYS, CountersignState, FleetReader
from .hashing import ChainError, verify_chain
from .models import Book, FieldValue, Model, Origin, Signature
from .projection import EntryState, EntryStatus, InvalidTransition, fold
from .reports.collect import ExportError
from .reports.layout import LayoutError, esc
from .reports.model import ReportRequest, VesselParticulars
from .reports.service import LAYOUTS, render_report, seal_pages

DISCLAIMER = (
    "Printed from the office copy of the ship's record. The ship's record is the master record; this copy "
    "does not replace it, and an entry is closed only by the authorised officer's signature. "
    "Pelorus design follows the electronic record principles of MEPC.312(74); no type approval or flag or class "
    "acceptance is claimed."
)


class ChainCheck(Model):
    ok: bool
    events: int = Field(description="Events in the office mirror, all checked.")
    head_sequence: int
    head_hash: str
    error: str | None = None
    last_received_at: AwareDatetime | None = None


class TrailItem(Model):
    """One chain event on an entry, as the office mirror holds it."""

    sequence: int
    kind: str = Field(description="created | approved | dismissed | sent_back | corrected | office_correction | signed")
    recorded_at: AwareDatetime
    origin: Origin
    actor_id: str
    actor_name: str | None = Field(description="Known when the same person signed something in this period.")
    device_id: str
    event_hash: str
    detail: str


class InspectionEntry(Model):
    entry_id: UUID
    status: EntryStatus
    revision: int
    entry_code: str
    title: str
    occurred_at: AwareDatetime
    fields: dict[str, FieldValue]
    remarks: str
    latitude: float | None
    longitude: float | None
    nmea_status: str
    created_by: str
    created_by_name: str | None
    draft_source: str = Field(description="How the draft came to be: manual, quick_event, checklist_item, ...")
    approved_by: str | None
    approved_by_name: str | None
    late_entry_reason: str | None
    signatures: tuple[Signature, ...] = Field(description="Every signature, oldest first; each covers its revision.")
    signed_current_revision: bool
    corrections: int = Field(description="Ship corrections (new revisions) after the first.")
    office_revisions: int
    trail: tuple[TrailItem, ...]


class InspectionPage(Model):
    date: date
    countersign_state: CountersignState
    countersignature: PageCountersigned | None
    unsigned_count: int
    entries: tuple[InspectionEntry, ...]


class InspectionTotals(Model):
    pages: int
    signed_entries: int
    countersigned_pages: int
    countersign_not_valid_pages: int
    not_countersigned_pages: int
    corrected_entries: int
    office_revisions: int
    awaiting_signature: int = Field(description="Drafts and corrections not signed yet; not part of the signed record.")
    dismissed_drafts: int


class InspectionSeals(Model):
    pdf_pages: int
    through_sequence: int
    seals: tuple[str, ...] = Field(description="Page seals in order; the last one closes the report.")


class Inspection(Model):
    vessel_id: str
    vessel_name: str
    book_type: Book
    start: date
    end: date
    utc_offset_min: int
    generated_at: AwareDatetime
    read_only: bool = True
    chain: ChainCheck
    totals: InspectionTotals | None = Field(description="None when the chain check failed: nothing is shown as record.")
    seals: InspectionSeals | None
    pages: tuple[InspectionPage, ...]


def _bad(e: Exception) -> Any:
    from fastapi import HTTPException

    return HTTPException(422, {"error": "invalid_period", "message": str(e)})


def check_chain(events: Sequence[EventEnvelope], received: datetime | None) -> ChainCheck:
    head_seq = events[-1].sequence if events else 0
    head_hash = events[-1].hash if events else "0" * 64
    try:
        verify_chain(events)
    except ChainError as e:
        return ChainCheck(
            ok=False,
            events=len(events),
            head_sequence=head_seq,
            head_hash=head_hash,
            error=str(e),
            last_received_at=received,
        )
    return ChainCheck(
        ok=True, events=len(events), head_sequence=head_seq, head_hash=head_hash, last_received_at=received
    )


def _check_period(start: date, end: date) -> None:
    if end < start:
        raise ValueError("'to' is before 'from'")
    if (end - start).days + 1 > MAX_RANGE_DAYS:
        raise ValueError(f"at most {MAX_RANGE_DAYS} days at a time")


def _describe(env: EventEnvelope) -> tuple[str, str]:
    p = env.payload
    if isinstance(p, LogCreated):
        e = p.entry
        return "created", f"Draft created, source {e.origin_ref.kind.replace('_', ' ')}"
    if isinstance(p, LogApproved):
        late = f", late entry: {p.late_entry_reason}" if p.late_entry_reason else ""
        return "approved", f"Approved revision {p.revision}{late}"
    if isinstance(p, LogDismissed):
        return "dismissed", f"Rejected, terminated: {p.reason}"
    if isinstance(p, LogSentBack):
        return "sent_back", f"Rejected, sent back for rework: {p.reason}"
    if isinstance(p, LogCorrectionRequested):
        c = p.correction
        kind = "office_correction" if c.origin is Origin.OFFICE else "corrected"
        who = "Office correction (separate revision)" if kind == "office_correction" else "Correction"
        return kind, f"{who} of {c.field}: {c.original_value!r} to {c.amended_value!r}. Reason: {c.amendment_reason}"
    if isinstance(p, LogSigned):
        s = p.signature
        return "signed", f"Signed revision {s.revision} as {s.signer_rank.value.replace('_', ' ')}"
    return env.payload.event_type, ""  # type: ignore[union-attr]


def _entry(state: EntryState, envs: Sequence[EventEnvelope], names: Mapping[str, str], pending: int) -> InspectionEntry:
    cur = state.current
    first = state.revisions[0]
    trail = []
    for env in envs:
        kind, detail = _describe(env)
        trail.append(
            TrailItem(
                sequence=env.sequence,
                kind=kind,
                recorded_at=env.recorded_at,
                origin=env.origin,
                actor_id=env.actor_id,
                actor_name=names.get(env.actor_id),
                device_id=env.device_id,
                event_hash=env.hash,
                detail=detail,
            )
        )
    return InspectionEntry(
        entry_id=cur.entry_id,
        status=state.status,
        revision=state.revision,
        entry_code=cur.entry_code,
        title=cur.title,
        occurred_at=cur.occurred_at,
        fields=cur.fields,
        remarks=cur.remarks,
        latitude=cur.nmea_snapshot.latitude,
        longitude=cur.nmea_snapshot.longitude,
        nmea_status=cur.nmea_snapshot.status,
        created_by=first.author_id,
        created_by_name=names.get(first.author_id),
        draft_source=first.origin_ref.kind,
        approved_by=state.approved_by,
        approved_by_name=names.get(state.approved_by) if state.approved_by else None,
        late_entry_reason=state.late_entry_reason,
        signatures=state.signatures,
        signed_current_revision=current_sign_hash(state) is not None,
        corrections=len(state.corrections),
        office_revisions=len(state.office_revisions) + pending,
        trail=tuple(trail),
    )


def build_inspection(
    reader: FleetReader, name: str, book: Book, start: date, end: date, utc_offset_min: int, now: datetime
) -> Inspection:
    _check_period(start, end)
    events = reader.events()
    _, received = reader.head()
    chain = check_chain(events, received)
    base: dict[str, Any] = dict(
        vessel_id=reader.vessel_imo,
        vessel_name=name,
        book_type=book,
        start=start,
        end=end,
        utc_offset_min=utc_offset_min,
        generated_at=now,
        chain=chain,
    )
    if not chain.ok:
        return Inspection(totals=None, seals=None, pages=(), **base)

    tz = _tz(utc_offset_min)
    lo = datetime.combine(start, datetime.min.time(), tz)
    hi = datetime.combine(end + timedelta(days=1), datetime.min.time(), tz)
    streams: dict[UUID, list[EventEnvelope]] = defaultdict(list)
    pages_raw: dict[UUID, list[PageCountersigned]] = defaultdict(list)
    for env in events:
        p = env.payload
        if isinstance(p, (LogCreated, LogApproved, LogDismissed, LogSentBack, LogCorrectionRequested, LogSigned)):
            streams[env.stream_id].append(env)
        elif isinstance(p, PageCountersigned):
            pages_raw[env.stream_id].append(p)

    states: dict[UUID, EntryState] = {}
    broken = 0
    for sid, envs in streams.items():
        first = envs[0].payload
        if not isinstance(first, LogCreated) or first.entry.book is not book:
            continue
        try:
            s = fold([e.payload for e in envs])  # type: ignore[misc]
        except InvalidTransition:
            broken += 1
            continue
        if s is not None:
            states[sid] = s

    names: dict[str, str] = {}
    for s in states.values():
        for sig in s.signatures:
            names[sig.signer_id] = sig.signer_name
    for hist in pages_raw.values():
        for cs in hist:
            names[cs.master_id] = cs.master_name

    with reader._open() as (_, office_db):  # office corrections written but not yet back in the ship chain
        pending = reader._office_pending(office_db, states)
    pending = {states[sid].current.entry_id: n for sid, n in pending.items()}
    by_id = {s.current.entry_id: (sid, s) for sid, s in states.items()}
    days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    in_period = [s for s in states.values() if lo <= s.current.occurred_at < hi]
    pages: list[InspectionPage] = []
    for day in days:
        entries = page_entries(in_period, book, day, utc_offset_min)
        raw = pages_raw.get(page_stream_id(reader.vessel_imo, book, day, utc_offset_min), [])
        if not entries and not raw:
            continue
        try:
            status = page_status(book, day, utc_offset_min, entries, fold_page(raw))
        except InvalidTransition:
            status = None
        if status is None:
            cs_state, latest = CountersignState.INVALID, raw[-1]
        elif status.countersigned:
            cs_state, latest = CountersignState.VALID, status.countersignatures[-1]
        elif status.stale:
            cs_state, latest = CountersignState.STALE, status.countersignatures[-1]
        else:
            cs_state, latest = CountersignState.NONE, None
        shown = [
            _entry(by_id[e.entry_id][1], streams[by_id[e.entry_id][0]], names, pending.get(e.entry_id, 0))
            for e in entries
            if by_id[e.entry_id][1].signatures
        ]
        pages.append(
            InspectionPage(
                date=day,
                countersign_state=cs_state,
                countersignature=latest,
                unsigned_count=sum(1 for e in entries if e.status is not EntryStatus.SIGNED),
                entries=tuple(shown),
            )
        )

    count = lambda st: sum(1 for p in pages if p.countersign_state is st)  # noqa: E731
    all_entries = [e for p in pages for e in p.entries]
    totals = InspectionTotals(
        pages=len(pages),
        signed_entries=len(all_entries),
        countersigned_pages=count(CountersignState.VALID),
        countersign_not_valid_pages=count(CountersignState.STALE) + count(CountersignState.INVALID),
        not_countersigned_pages=count(CountersignState.NONE),
        corrected_entries=sum(1 for e in all_entries if e.corrections),
        office_revisions=sum(e.office_revisions for e in all_entries),
        awaiting_signature=sum(p.unsigned_count for p in pages),
        dismissed_drafts=sum(1 for s in in_period if s.status is EntryStatus.DISMISSED),
    )
    seals = None
    if book in LAYOUTS and all_entries:
        try:
            req = ReportRequest(
                vessel_imo=reader.vessel_imo, book=book, start=start, end=end, utc_offset_min=utc_offset_min
            )
            sealed = seal_pages(events, req)
            seals = InspectionSeals(
                pdf_pages=len(sealed.pages), through_sequence=sealed.data.through.sequence, seals=tuple(sealed.seals)
            )
        except (ExportError, LayoutError, ChainError):
            seals = None
    return Inspection(totals=totals, seals=seals, pages=tuple(pages), **base)


def _cover_pdf(
    vessel: VesselParticulars,
    start: date,
    end: date,
    tz_label: str,
    chain: ChainCheck,
    now: datetime,
    rows: Sequence[tuple[str, Inspection]],
) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    st = getSampleStyleSheet()
    small = st["BodyText"].clone("small", fontSize=8, leading=10)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
        title=f"Inspection package {vessel.name}",
    )
    flow: list[Any] = [
        Paragraph("Inspection package", st["Title"]),
        Paragraph(
            f"<b>{esc(vessel.name)}</b> · IMO {vessel.imo}" + (f" · {esc(vessel.flag)}" if vessel.flag else ""),
            st["BodyText"],
        ),
        Paragraph(f"Period {start.isoformat()} to {end.isoformat()} (ship's date, {tz_label})", st["BodyText"]),
        Paragraph(f"Prepared {now:%Y-%m-%d %H:%M} UTC from the office copy of the ship's record", st["BodyText"]),
        Spacer(1, 6 * mm),
        Paragraph("Hash chain of the office copy", st["Heading3"]),
        Paragraph(
            f"Checked: all {chain.events} events link and hash correctly."
            if chain.ok
            else f"<b>FAILED</b>: {esc(chain.error)}. No book is included.",
            st["BodyText"],
        ),
        Paragraph(
            f"Chain head: event {chain.head_sequence}, <font name='Courier' size='7'>{chain.head_hash}</font>",
            st["BodyText"],
        ),
        Paragraph(
            f"Last event received from the ship: {chain.last_received_at:%Y-%m-%d %H:%M} UTC"
            if chain.last_received_at
            else "Last event received from the ship: never",
            st["BodyText"],
        ),
        Spacer(1, 6 * mm),
        Paragraph("Books in this package", st["Heading3"]),
    ]
    head = [
        "Book",
        "Pages",
        "Signed entries",
        "Countersigned days",
        "Not valid",
        "Not countersigned",
        "Awaiting signature",
    ]
    data: list[list[Any]] = [head]
    for label, ins in rows:
        t = ins.totals
        assert t is not None
        data.append(
            [
                label,
                ins.seals.pdf_pages if ins.seals else "-",
                t.signed_entries,
                t.countersigned_pages,
                t.countersign_not_valid_pages,
                t.not_countersigned_pages,
                t.awaiting_signature,
            ]
        )
    if len(data) == 1:
        flow.append(Paragraph("No book has signed entries in this period.", st["BodyText"]))
    else:
        table = Table(data, repeatRows=1)
        table.setStyle(
            TableStyle(
                [
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                    ("BACKGROUND", (0, 0), (-1, 0), colors.whitesmoke),
                    ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
                ]
            )
        )
        flow.append(table)
    flow += [
        Spacer(1, 4 * mm),
        Paragraph(
            "Every page that follows carries its own chained SHA-256 seal and a QR code to the office "
            "verification page, which answers match, no match or unverifiable and shows no record content. "
            "A day whose countersignature no longer matches the page is printed as NOT VALID. "
            "This cover sheet is not sealed.",
            small,
        ),
        Spacer(1, 3 * mm),
        Paragraph(DISCLAIMER, small),
    ]
    doc.build(flow)
    return buf.getvalue()


def add_routes(
    router: Any,
    reader: Callable[..., FleetReader],
    vessel_names: Mapping[str, str],
    particulars: Mapping[str, VesselParticulars],
    public_url: str | None,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> None:
    from fastapi import Depends, HTTPException, Query, Request, Response
    from pypdf import PdfReader, PdfWriter

    def vessel_of(r: FleetReader) -> VesselParticulars:
        return particulars.get(r.vessel_imo) or VesselParticulars(name=vessel_names[r.vessel_imo], imo=r.vessel_imo)

    def base_url(request: Request) -> str:
        return public_url or str(request.base_url).rstrip("/")

    def pdf_response(data: bytes, name: str, inline: bool, through: int) -> Response:
        return Response(
            data,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'{"inline" if inline else "attachment"}; filename="{name}"',
                "Cache-Control": "no-store",
                "X-Pelorus-Through": str(through),
            },
        )

    def render(
        events: Sequence[EventEnvelope], v: VesselParticulars, book: Book, start: date, end: date, tz: int, url: str
    ) -> Any:
        req = ReportRequest(vessel_imo=v.imo, book=book, start=start, end=end, utc_offset_min=tz)
        return render_report(events, req, v, url, exported_at=clock())

    @router.get("/vessels/{vessel_id}/reports/{book}.pdf", response_class=Response)
    def book_pdf(
        request: Request,
        r: Annotated[FleetReader, Depends(reader)],
        book: Book,
        start: Annotated[date, Query(alias="from")],
        end: Annotated[date, Query(alias="to")],
        tz: Annotated[int, Query(ge=-14 * 60, le=14 * 60)] = 0,
        inline: bool = False,
    ) -> Response:
        try:
            _check_period(start, end)
        except ValueError as e:
            raise _bad(e) from e
        if book not in LAYOUTS:
            raise HTTPException(
                404, {"error": "no_layout", "message": f"no inspector layout for the {book.value} book"}
            )
        events = r.events()
        try:
            report = render(events, vessel_of(r), book, start, end, tz, base_url(request))
        except ChainError as e:
            raise HTTPException(409, {"error": "chain_broken", "message": str(e)}) from e
        except (ExportError, LayoutError) as e:
            raise HTTPException(422, {"error": "export", "message": str(e)}) from e
        name = f"{r.vessel_imo}-{book.value}-{start.isoformat()}-{end.isoformat()}.pdf"
        return pdf_response(report.pdf, name, inline, report.data.through.sequence)

    @router.get("/vessels/{vessel_id}/inspection", response_model=Inspection)
    def inspection(
        r: Annotated[FleetReader, Depends(reader)],
        book_type: Book,
        start: Annotated[date, Query(alias="from")],
        end: Annotated[date, Query(alias="to")],
        tz: Annotated[int, Query(ge=-14 * 60, le=14 * 60)] = 0,
    ) -> Inspection:
        try:
            return build_inspection(r, vessel_names[r.vessel_imo], book_type, start, end, tz, clock())
        except ValueError as e:
            raise _bad(e) from e

    @router.get("/vessels/{vessel_id}/inspection/package.pdf", response_class=Response)
    def package(
        request: Request,
        r: Annotated[FleetReader, Depends(reader)],
        start: Annotated[date, Query(alias="from")],
        end: Annotated[date, Query(alias="to")],
        tz: Annotated[int, Query(ge=-14 * 60, le=14 * 60)] = 0,
        book: Annotated[list[Book] | None, Query()] = None,
        inline: bool = False,
    ) -> Response:
        try:
            _check_period(start, end)
        except ValueError as e:
            raise _bad(e) from e
        now = clock()
        v = vessel_of(r)
        events = r.events()
        _, received = r.head()
        chain = check_chain(events, received)
        if not chain.ok:
            raise HTTPException(409, {"error": "chain_broken", "message": chain.error})
        writer = PdfWriter()
        rows: list[tuple[str, Inspection]] = []
        pdfs: list[bytes] = []
        labels = {b: b.value.replace("_", " ").title() for b in Book}
        for b in book or [b for b in Book if b in LAYOUTS]:
            if b not in LAYOUTS:
                raise HTTPException(
                    404, {"error": "no_layout", "message": f"no inspector layout for the {b.value} book"}
                )
            ins = build_inspection(r, vessel_names[r.vessel_imo], b, start, end, tz, now)
            if ins.totals is None or ins.totals.signed_entries == 0:
                continue
            try:
                pdfs.append(render(events, v, b, start, end, tz, base_url(request)).pdf)
            except (ExportError, LayoutError) as e:
                raise HTTPException(422, {"error": "export", "message": str(e)}) from e
            rows.append((labels[b], ins))
        req = ReportRequest(vessel_imo=v.imo, book=Book.DECK, start=start, end=end, utc_offset_min=tz)
        for blob in [_cover_pdf(v, start, end, req.tz_label, chain, now, rows), *pdfs]:
            for page in PdfReader(io.BytesIO(blob)).pages:
                writer.add_page(page)
        out = io.BytesIO()
        writer.write(out)
        name = f"{r.vessel_imo}-inspection-{start.isoformat()}-{end.isoformat()}.pdf"
        return pdf_response(out.getvalue(), name, inline, chain.head_sequence)
