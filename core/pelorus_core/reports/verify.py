"""The answer behind a page's QR code.

Public on purpose: an inspector scanning a page has no account. So the answer
says only whether the seal matches the page the office rebuilds from its
mirror of the ship chain, and for which vessel, book, period and page. It
never shows entries, names or positions. When the office cannot rebuild the
page (its copy of the chain fails the hash check, or has not reached the
printed chain point yet) the answer is "unverifiable", never "match".
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from html import escape
from typing import Literal

from ..events import EventEnvelope
from ..hashing import ChainError
from ..models import Book, Model
from .collect import ExportError
from .layout import LayoutError
from .model import ReportRequest
from .service import seal_pages


class PageVerification(Model):
    result: Literal["match", "no_match", "unverifiable"]
    reason: str
    vessel_imo: str
    book: Book
    start: date
    end: date
    page: int
    pages: int | None = None
    through_sequence: int


def check_page(
    events: Iterable[EventEnvelope], held_through: int, request: ReportRequest, page: int, seal: str
) -> PageVerification:
    """``held_through`` is the last ship chain event the office holds."""
    assert request.through_sequence is not None
    base = {
        "vessel_imo": request.vessel_imo,
        "book": request.book,
        "start": request.start,
        "end": request.end,
        "page": page,
        "through_sequence": request.through_sequence,
    }
    if request.through_sequence > held_through:
        return PageVerification(
            result="unverifiable", reason="The office has not received this part of the ship's record yet.", **base
        )
    try:
        seals = seal_pages(events, request).seals
    except ChainError:
        return PageVerification(
            result="unverifiable", reason="The office copy of the ship's record failed its hash check.", **base
        )
    except (ExportError, LayoutError):
        return PageVerification(result="unverifiable", reason="This export cannot be rebuilt by the office.", **base)
    if 1 <= page <= len(seals) and seals[page - 1] == seal:
        return PageVerification(
            result="match",
            reason="The page seal matches the ship's record held by the office.",
            pages=len(seals),
            **base,
        )
    return PageVerification(
        result="no_match",
        reason="The page seal does not match the ship's record for this vessel, period and page.",
        pages=len(seals),
        **base,
    )


_TITLES = {"match": "Seal verified", "no_match": "Seal does not match", "unverifiable": "Could not be verified"}


def verification_html(v: PageVerification) -> str:
    rows = [
        ("Vessel IMO", v.vessel_imo),
        ("Book", v.book.value.replace("_", " ").title()),
        ("Period", f"{v.start.isoformat()} to {v.end.isoformat()}"),
        ("Page", f"{v.page} of {v.pages}" if v.pages else str(v.page)),
        ("Ship chain point", f"event {v.through_sequence}"),
    ]
    table = "".join(f"<tr><th>{escape(k)}</th><td>{escape(val)}</td></tr>" for k, val in rows)
    return (
        "<!doctype html><html lang=en><meta charset=utf-8>"
        '<meta name=viewport content="width=device-width,initial-scale=1">'
        f"<title>Pelorus · {escape(_TITLES[v.result])}</title>"
        "<style>body{font:16px/1.4 system-ui,sans-serif;max-width:32rem;margin:2rem auto;padding:0 1rem}"
        "th{text-align:left;padding-right:1rem;font-weight:500;color:#555}</style>"
        f"<h1>{escape(_TITLES[v.result])}</h1><p>{escape(v.reason)}</p><table>{table}</table>"
        "<p><small>This check compares the page seal only. It does not show the record's content.</small></p>"
        "</html>"
    )
