"""From the ship chain to report data.

The chain is verified before anything is read from it; a broken chain is
never exported. Only signed entries print, at their last signed revision.
Pending, approved-but-unsigned and dismissed drafts are counted, not shown,
and a correction still waiting for its signature leaves the line at its last
signed revision with a note.
"""

from __future__ import annotations

from collections.abc import Iterable
from uuid import UUID

from ..events import GENESIS_HASH, EventEnvelope, LogCreated, LogEvent
from ..hashing import verify_chain
from ..models import CorrectionEvent, LogEntry, SourceKind
from ..projection import EntryState, EntryStatus, fold
from .model import (
    Amendment,
    ChainPoint,
    Excluded,
    LineValue,
    OfficeNote,
    ReportData,
    ReportLine,
    ReportRequest,
    SignatureMark,
)


class ExportError(Exception):
    pass


def collect(events: Iterable[EventEnvelope], request: ReportRequest) -> ReportData:
    envs: list[EventEnvelope] = []
    for env in events:
        if request.through_sequence is not None and env.sequence > request.through_sequence:
            break
        envs.append(env)
    verify_chain(envs)  # raises ChainError: a broken chain is not exported
    if request.through_sequence is not None and len(envs) != request.through_sequence:
        raise ExportError(f"chain holds {len(envs)} events, export asked through {request.through_sequence}")
    through = ChainPoint(sequence=len(envs), hash=envs[-1].hash if envs else GENESIS_HASH)

    streams: dict[UUID, list[LogEvent]] = {}
    for env in envs:
        if isinstance(env.payload, LogEvent) and env.vessel_imo == request.vessel_imo:
            streams.setdefault(env.stream_id, []).append(env.payload)  # type: ignore[arg-type]

    tz = request.tz
    lines: list[ReportLine] = []
    unsigned = dismissed = awaiting = 0
    for stream in streams.values():
        if not isinstance(stream[0], LogCreated) or stream[0].entry.book is not request.book:
            continue
        state = fold(stream)
        assert state is not None
        signed_rev = state.signatures[-1].revision if state.signatures else None
        shown = state.revisions[(signed_rev or state.revision) - 1]
        if not request.start <= shown.occurred_at.astimezone(tz).date() <= request.end:
            continue
        if state.status is EntryStatus.DISMISSED:
            dismissed += 1
        elif signed_rev is None:
            unsigned += 1
        else:
            if state.revision > signed_rev:
                awaiting += 1
            lines.append(_line(state, shown, signed_rev))

    lines.sort(key=lambda ln: ln.when)  # stable: same time keeps chain order
    return ReportData(
        request=request,
        through=through,
        lines=tuple(lines),
        excluded=Excluded(
            unsigned_drafts=unsigned, dismissed_drafts=dismissed, corrections_awaiting_signature=awaiting
        ),
    )


def _line(state: EntryState, shown: LogEntry, signed_rev: int) -> ReportLine:
    # Correction n produced revision n + 2; only those up to the signed revision are on record.
    applied = state.corrections[: signed_rev - 1]
    struck: dict[str, list] = {}
    markers: dict[str, list[int]] = {}
    amendments: list[Amendment] = []
    for n, c in enumerate(applied, start=1):
        struck.setdefault(c.field, []).append(c.original_value)
        markers.setdefault(c.field, []).append(n)
        amendments.append(_amendment(n, c, revision=n + 1))

    def top(name: str) -> LineValue:
        raw = shown.model_dump(mode="json")[name]
        return LineValue(key=name, value=raw, struck=tuple(struck.get(name, ())), markers=tuple(markers.get(name, ())))

    fields = tuple(
        LineValue(
            key=k,
            value=fv.value,
            unit=fv.unit,
            source=None if fv.source is SourceKind.OFFICER else fv.source.value,
            struck=tuple(struck.get(f"fields.{k}", ())),
            markers=tuple(markers.get(f"fields.{k}", ())),
        )
        for k, fv in shown.fields.items()
    )
    return ReportLine(
        entry_id=shown.entry_id,
        entry_code=top("entry_code"),
        title=top("title"),
        occurred_at=top("occurred_at"),
        remarks=top("remarks"),
        fields=fields,
        author_id=shown.author_id,
        revision=signed_rev,
        amendments=tuple(amendments),
        signatures=tuple(
            SignatureMark(
                signer_id=s.signer_id,
                signer_name=s.signer_name,
                signer_rank=s.signer_rank,
                signed_at=s.signed_at,
                revision=s.revision,
                sign_hash=s.sign_hash,
            )
            for s in state.signatures
        ),
        correction_awaiting_signature=state.revision > signed_rev,
        office_notes=tuple(
            OfficeNote(
                key=o.field,
                proposed=o.amended_value,
                reason=o.amendment_reason,
                author_id=o.author_id,
                corrected_at=o.corrected_at,
            )
            for o in state.office_revisions
        ),
    )


def _amendment(marker: int, c: CorrectionEvent, revision: int) -> Amendment:
    return Amendment(
        marker=marker,
        key=c.field,
        original=c.original_value,
        amended=c.amended_value,
        reason=c.amendment_reason,
        author_id=c.author_id,
        corrected_at=c.corrected_at,
        revision=revision,
    )


__all__ = ["ExportError", "collect"]
