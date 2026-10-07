"""Wire models of the sync API and chain-segment verification."""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from pydantic import Field

from ..events import GENESIS_HASH, EventEnvelope
from ..hashing import ChainError, envelope_hash
from ..models import SHA256_HEX, Model, Scalar

API_PREFIX = "/v1/vessels/{imo}"
MAX_BATCH = 500


class ChainHead(Model):
    """The last event of a chain as the other side holds it. ``sequence=0``
    with the genesis hash means nothing yet."""

    sequence: int = Field(ge=0)
    hash: str = Field(pattern=SHA256_HEX)

    @classmethod
    def genesis(cls) -> ChainHead:
        return cls(sequence=0, hash=GENESIS_HASH)


class PushBatch(Model):
    """Ship events following ``after``, in sequence order."""

    after: ChainHead
    events: tuple[EventEnvelope, ...] = Field(max_length=MAX_BATCH)


class OfficeEventsPage(Model):
    events: tuple[EventEnvelope, ...]
    head: ChainHead


class Rejection(Model):
    event_id: UUID
    reason: str = Field(min_length=1)


class OfficeAck(Model):
    """The ship has dealt with every office event up to ``through_sequence``:
    appended to the ship chain, or rejected with a reason."""

    through_sequence: int = Field(ge=0)
    rejected: tuple[Rejection, ...] = ()


class CorrectionRequest(Model):
    """An office correction. The office never edits the ship's values; this
    becomes a separate office revision of the entry."""

    entry_id: UUID
    field: str
    amended_value: Scalar
    amended_unit: str | None = None
    reason: str = Field(min_length=3)
    author_id: str = Field(min_length=1)


def verify_segment(events: Sequence[EventEnvelope], after: ChainHead) -> ChainHead:
    """Check that ``events`` continue the chain right after ``after``:
    consecutive sequences, each ``prev_hash`` the hash before it, each hash
    recomputed from the content. Returns the new head."""
    head = after
    for env in events:
        if env.sequence != head.sequence + 1:
            raise ChainError(f"expected sequence {head.sequence + 1}, found {env.sequence}")
        if env.prev_hash != head.hash:
            raise ChainError(f"broken link at sequence {env.sequence}")
        if envelope_hash(env.model_dump(mode="json")) != env.hash:
            raise ChainError(f"hash mismatch at sequence {env.sequence}")
        head = ChainHead(sequence=env.sequence, hash=env.hash)
    return head
