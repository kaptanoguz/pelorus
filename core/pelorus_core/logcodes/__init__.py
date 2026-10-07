"""Code tables for the deck and engine log manual entry form.

``LOG_CODES`` holds the Pelorus codes for both books (``deck.py``,
``engine.py``). The form (``GET /v1/log-codes?book=``) is built from it, and
``validation.DeckLogValidator`` / ``EngineLogValidator`` check entries with
these codes. Unlike the MARPOL books, the deck and engine log keep free codes:
an entry with a code not in this table (a quick event, a checklist line, the
engine noon figures) is not refused, it is only not checked against a template.

A vessel can replace the table with a JSON file (``PELORUS_LOG_CODES``: a list
of ``EntryTemplate`` objects, deck and engine only).
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path

from pydantic import TypeAdapter

from ..checklist import NMEA_KEYS
from ..marpol.template import CodeTable, EntryTemplate
from ..models import Book
from .deck import DECK_LOG
from .engine import ENGINE_LOG

FORM_BOOKS = frozenset({Book.DECK, Book.ENGINE})


def log_code_table(templates: Iterable[EntryTemplate]) -> CodeTable:
    templates = tuple(templates)
    for t in templates:
        if t.book not in FORM_BOOKS:
            raise ValueError(f"{t.entry_code}: the log code table is for the deck and engine log, not {t.book}")
        for name, spec in t.fields.items():
            if spec.nmea is not None and spec.nmea not in NMEA_KEYS:
                raise ValueError(f"{t.entry_code}.{name}: nmea must be one of {NMEA_KEYS}")
    return CodeTable(templates)


LOG_CODES = log_code_table((*DECK_LOG, *ENGINE_LOG))

_TABLE = TypeAdapter(list[EntryTemplate])


def load_log_codes(path: str | Path) -> CodeTable:
    return log_code_table(_TABLE.validate_python(json.loads(Path(path).read_text(encoding="utf-8"))))


__all__ = ["DECK_LOG", "ENGINE_LOG", "FORM_BOOKS", "LOG_CODES", "load_log_codes", "log_code_table"]
