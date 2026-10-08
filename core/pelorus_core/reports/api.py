"""Ship-side download of an inspector PDF: ``GET /v1/reports/{book}.pdf``.

The PDF shows record content (entries, names, positions), so the ship app
mounts this router only behind the station token, like ``/engine-deck``.
The public verification answer lives on the office server
(``sync.office``) and never shows content.
"""

# No `from __future__ import annotations`: FastAPI reads the annotations at runtime.

from datetime import date
from typing import Annotated, Any

from ..events import EventEnvelope
from ..hashing import ChainError
from ..models import Book
from .collect import ExportError
from .layout import LayoutError
from .model import ReportRequest
from .service import LAYOUTS, render_report


def create_router(read_chain: Any, particulars: Any, verify_base_url: str, read_tanks: Any = None,
                  watermark: Any = None, auth: Any = None) -> Any:
    """``particulars`` is a ``VesselParticulars`` or a function returning one (the profile can change on board).
    With ``auth`` (an ``AuthService``) the router answers ``POST /v1/reports/{book}.pdf`` instead of the GET:
    the body carries ``officer_id`` and ``pin`` of any active crew member, so the bridge needs no station token.
    ``read_chain()`` returns the ship chain from the first event (``SqliteEventStore.read_all``);
    ``read_tanks()`` the ship's tank register for the tank plan page, or None;
    ``watermark()`` the text stamped across every page ("UNLICENSED COPY"), or None. Never blocks the download."""
    from fastapi import APIRouter, HTTPException, Query, Response

    router = APIRouter(prefix="/v1/reports", tags=["reports"])

    def make_pdf(book: Book, start: date, end: date, tz: int) -> Response:
        if book not in LAYOUTS:
            raise HTTPException(404, {"error": "no_layout", "message": f"no inspector layout for the {book} book"})
        vessel = particulars() if callable(particulars) else particulars
        try:
            request = ReportRequest(vessel_imo=vessel.imo, book=book, start=start, end=end, utc_offset_min=tz)
        except ValueError as e:
            raise HTTPException(422, {"error": "invalid", "message": "invalid period"}) from e
        events: list[EventEnvelope] = list(read_chain())
        try:
            tanks = read_tanks() if read_tanks else None
            report = render_report(events, request, vessel, verify_base_url, tanks=tanks,
                                   watermark=watermark() if watermark else None)
        except ChainError as e:
            raise HTTPException(409, {"error": "chain_broken", "message": str(e)}) from e
        except (ExportError, LayoutError) as e:
            raise HTTPException(422, {"error": "export", "message": str(e)}) from e
        name = f"{vessel.imo}-{book.value}-{start.isoformat()}-{end.isoformat()}.pdf"
        return Response(
            report.pdf,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="{name}"',
                "Cache-Control": "no-store",
                "X-Pelorus-Through": str(report.data.through.sequence),
            },
        )

    if auth is None:

        @router.get("/{book}.pdf", response_class=Response)
        def download(
            book: Book,
            start: Annotated[date, Query(alias="from")],
            end: Annotated[date, Query(alias="to")],
            tz: Annotated[int, Query(ge=-14 * 60, le=14 * 60)] = 0,
        ) -> Response:
            return make_pdf(book, start, end, tz)

    else:
        from pydantic import BaseModel, ConfigDict, Field

        from ..auth.api import _guard

        class DownloadBody(BaseModel):
            model_config = ConfigDict(extra="forbid", populate_by_name=True)

            officer_id: str = Field(min_length=1)
            pin: str = Field(min_length=4, max_length=6)
            start: date = Field(alias="from")
            end: date = Field(alias="to")
            tz: int = Field(default=0, ge=-14 * 60, le=14 * 60)

        @router.post("/{book}.pdf", response_class=Response)
        def download_with_pin(book: Book, body: DownloadBody) -> Response:
            _guard(lambda: auth.verify(body.officer_id, body.pin))
            return make_pdf(book, body.start, body.end, body.tz)

    return router
