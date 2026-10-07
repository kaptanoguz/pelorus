"""Page seals and the verification link.

Each page carries a SHA-256 seal over what it shows: the request, the chain
point the export was taken at, the count of drafts left out, the page number,
the page count, the lines on the page, the master's countersignatures of
the days on the page (when there are any) and the previous page's seal. Pages
are chained like the events, so a page removed, swapped or edited shows.

The seal is computed from report data, not from PDF bytes. The office keeps
a verified mirror of the ship chain, so it can rebuild the same pages and
seals from its mirror and compare (``service.verify_page``).
"""

from __future__ import annotations

from collections.abc import Sequence
from urllib.parse import urlencode

from ..events import GENESIS_HASH
from ..hashing import sha256_hex
from .model import ReportData, ReportLine

SEAL_FORMAT = "pelorus-report-page/1"


def page_seals(data: ReportData, pages: Sequence[Sequence[ReportLine]]) -> list[str]:
    request = data.request.model_dump(mode="json", exclude={"through_sequence"})
    prev = GENESIS_HASH
    seals: list[str] = []
    for n, lines in enumerate(pages, start=1):
        sealed = {
            "format": SEAL_FORMAT,
            "request": request,
            "through": data.through.model_dump(mode="json"),
            "excluded": data.excluded.model_dump(mode="json"),
            "page": n,
            "pages": len(pages),
            "prev_seal": prev,
            "lines": [ln.model_dump(mode="json") for ln in lines],
        }
        # Only when present, so pages exported before countersignatures existed keep their seals.
        if countersigns := data.countersignatures_for(lines):
            sealed["countersignatures"] = [c.model_dump(mode="json") for c in countersigns]
        seal = sha256_hex(sealed)
        seals.append(seal)
        prev = seal
    return seals


def verification_url(base_url: str, data: ReportData, page: int, seal: str) -> str:
    """Link printed in the page QR: the office mirror rebuilds the page and compares the seal."""
    r = data.request
    query = urlencode(
        {
            "book": r.book.value,
            "from": r.start.isoformat(),
            "to": r.end.isoformat(),
            "tz": r.utc_offset_min,
            "through": data.through.sequence,
            "page": page,
            "seal": seal,
        }
    )
    return f"{base_url.rstrip('/')}/v1/vessels/{r.vessel_imo}/reports/verify?{query}"
