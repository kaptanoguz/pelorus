"""Print the deck and engine log code table as ``GET /v1/log-codes`` returns it
(both books), e.g. to refresh the bridge UI's demo copy (``bridge/src/api/demoLogCodes.ts``)."""

import json

from ..manual_entry import code_view
from ..models import Book
from . import LOG_CODES

print(
    json.dumps(
        [code_view(t).model_dump(mode="json") for b in (Book.DECK, Book.ENGINE) for t in LOG_CODES.for_book(b)],
        indent=2,
        ensure_ascii=False,
    )
)
