"""Canonical JSON and SHA-256 helpers for the event chain and signatures."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from datetime import date, datetime
from typing import Any
from uuid import UUID

from .events import GENESIS_HASH, EventEnvelope
from .models import LogEntry


def canonical_json(data: Any) -> bytes:
    """Stable byte form: sorted keys, no whitespace, UTF-8."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()


def sha256_hex(data: Any) -> str:
    return hashlib.sha256(canonical_json(data)).hexdigest()


def envelope_hash(envelope_without_hash: dict[str, Any]) -> str:
    body = {k: v for k, v in envelope_without_hash.items() if k != "hash"}
    return sha256_hex(body)


def signature_hash(
    entry: LogEntry,
    revision: int,
    signer_id: str,
    signed_at: datetime,
    prev_sign_hash: str | None,
    signer_role: str | None = None,
    method: str = "sha256-chain",
) -> str:
    body: dict[str, Any] = {
        "entry": entry.model_dump(mode="json"),
        "revision": revision,
        "signer_id": signer_id,
        "signed_at": signed_at.isoformat(),
        "prev_sign_hash": prev_sign_hash,
    }
    # Added only when present, so Phase 1 signatures keep their hashes.
    if signer_role is not None:
        body["signer_role"] = signer_role
    if method != "sha256-chain":
        body["method"] = method
    return sha256_hex(body)


def countersign_hash(
    book_type: str,
    day: date,
    utc_offset_min: int,
    master_id: str,
    signed_at: datetime,
    entries: Iterable[tuple[UUID, int, str]],
    prev_sign_hash: str | None,
    signer_role: str = "master",
    method: str = "pin+sha256-chain",
) -> str:
    """The master's page countersignature: the page scope and the entry
    signatures on it, in the order given (``(entry_id, revision, sign_hash)``)."""
    return sha256_hex(
        {
            "kind": "page_countersignature",
            "book_type": book_type,
            "date": day.isoformat(),
            "utc_offset_min": utc_offset_min,
            "master_id": master_id,
            "signer_role": signer_role,
            "signed_at": signed_at.isoformat(),
            "entries": [[str(i), r, h] for i, r, h in entries],
            "prev_sign_hash": prev_sign_hash,
            "method": method,
        }
    )


class ChainError(Exception):
    pass


def verify_chain(envelopes: Iterable[EventEnvelope]) -> int:
    """Check sequence, links and hashes. Returns the number of events checked."""
    prev = GENESIS_HASH
    n = 0
    for n, env in enumerate(envelopes, start=1):
        if env.sequence != n:
            raise ChainError(f"sequence gap at {n}: found {env.sequence}")
        if env.prev_hash != prev:
            raise ChainError(f"broken link at sequence {n}")
        if envelope_hash(env.model_dump(mode="json")) != env.hash:
            raise ChainError(f"hash mismatch at sequence {n}")
        prev = env.hash
    return n
