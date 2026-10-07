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
from .model import ReportRequest, VesselParticulars
from .service import LAYOUTS, render_report


def create_router(read_chain: Any, particulars: VesselParticulars, verify_base_url: str, read_tanks: Any = None,
                  watermark: Any = None) -> Any:
    """``read_chain()`` returns the ship chain from the first event (``SqliteEventStore.read_all``);
    ``read_tanks()`` the ship's tank register for the tank plan page, or None;
    ``watermark()`` the text stamped across every page ("UNLICENSED COPY"), or None. Never blocks the download."""
    from fastapi import APIRouter, HTTPException, Query, Response

    router = APIRouter(prefix="/v1/reports", tags=["reports"])

    @router.get("/{book}.pdf", response_class=Response)
    def download(
        book: Book,
        start: Annotated[date, Query(alias="from")],
        end: Annotated[date, Query(alias="to")],
        tz: Annotated[int, Query(ge=-14 * 60, le=14 * 60)] = 0,
    ) -> Response:
        if book not in LAYOUTS:
            raise HTTPException(404, {"error": "no_layout", "message": f"no inspector layout for the {book} book"})
        try:
            request = ReportRequest(vessel_imo=particulars.imo, book=book, start=start, end=end, utc_offset_min=tz)
        except ValueError as e:
            raise HTTPException(422, {"error": "invalid", "message": "invalid period"}) from e
        events: list[EventEnvelope] = list(read_chain())
        try:
            tanks = read_tanks() if read_tanks else None
            report = render_report(events, request, particulars, verify_base_url, tanks=tanks,
                                   watermark=watermark() if watermark else None)
        except ChainError as e:
            raise HTTPException(409, {"error": "chain_broken", "message": str(e)}) from e
        except (ExportError, LayoutError) as e:
            raise HTTPException(422, {"error": "export", "message": str(e)}) from e
        name = f"{particulars.imo}-{book.value}-{start.isoformat()}-{end.isoformat()}.pdf"
        return Response(
            report.pdf,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="{name}"',
                "Cache-Control": "no-store",
                "X-Pelorus-Through": str(report.data.through.sequence),
            },
        )

    return router
