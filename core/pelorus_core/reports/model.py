"""Report data: what one inspector export shows, before it is laid out.

Everything here comes from the ship chain, so the office mirror can rebuild
the same data and the same page seals (see ``seal.py``). Values are kept raw
(``Scalar``); turning them into text is the layout's job.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta, timezone
from uuid import UUID

from pydantic import AwareDatetime, Field, model_validator

from ..models import SHA256_HEX, Book, Model, Rank, Scalar, SignerRole


class ReportRequest(Model):
    """Which book, which days. ``start`` and ``end`` are inclusive dates in
    the zone given by ``utc_offset_min`` (ship's time; 0 = UTC)."""

    vessel_imo: str = Field(pattern=r"^\d{7}$")
    book: Book
    start: date
    end: date
    utc_offset_min: int = Field(default=0, ge=-14 * 60, le=14 * 60)
    through_sequence: int | None = Field(
        default=None, ge=0, description="Last chain event to include. None = the chain head at export."
    )

    @model_validator(mode="after")
    def _ordered(self) -> ReportRequest:
        if self.end < self.start:
            raise ValueError("end is before start")
        return self

    @property
    def tz(self) -> timezone:
        return UTC if self.utc_offset_min == 0 else timezone(timedelta(minutes=self.utc_offset_min))

    @property
    def tz_label(self) -> str:
        if self.utc_offset_min == 0:
            return "UTC"
        h, m = divmod(abs(self.utc_offset_min), 60)
        sign = "+" if self.utc_offset_min > 0 else "-"
        return f"UTC{sign}{h}" + (f":{m:02d}" if m else "")


class VesselParticulars(Model):
    """Printed in the page header. Not part of the seal: the IMO number is."""

    name: str = Field(min_length=1)
    imo: str = Field(pattern=r"^\d{7}$")
    flag: str | None = None
    call_sign: str | None = None
    port_of_registry: str | None = None
    mmsi: str | None = Field(default=None, pattern=r"^\d{9}$", description="Printed on the GMDSS radio log.")


class LineValue(Model):
    """One value on a printed line, with the values it replaced.

    ``struck`` lists earlier values, oldest first, that a signed correction
    replaced. They print struck through and stay legible. ``markers`` point
    at the line's ``amendments``.
    """

    key: str
    value: Scalar
    unit: str | None = None
    source: str | None = Field(default=None, description="SourceKind of the value; None for officer input.")
    struck: tuple[Scalar, ...] = ()
    markers: tuple[int, ...] = ()


class Amendment(Model):
    marker: int = Field(ge=1)
    key: str
    original: Scalar
    amended: Scalar
    reason: str
    author_id: str
    corrected_at: AwareDatetime
    revision: int = Field(ge=2, description="The revision the correction produced.")


class SignatureMark(Model):
    signer_id: str
    signer_name: str
    signer_rank: Rank
    signed_at: AwareDatetime
    revision: int
    sign_hash: str = Field(pattern=SHA256_HEX)


class OfficeNote(Model):
    """An office correction. Kept beside the ship record, never in it."""

    key: str
    proposed: Scalar
    reason: str
    author_id: str
    corrected_at: AwareDatetime


class ReportLine(Model):
    """One signed entry as it prints: the last signed revision."""

    entry_id: UUID
    entry_code: LineValue
    title: LineValue
    occurred_at: LineValue
    remarks: LineValue
    fields: tuple[LineValue, ...] = ()
    author_id: str
    revision: int
    amendments: tuple[Amendment, ...] = ()
    signatures: tuple[SignatureMark, ...]
    correction_awaiting_signature: bool = False
    office_notes: tuple[OfficeNote, ...] = ()

    @property
    def when(self) -> datetime:
        return datetime.fromisoformat(str(self.occurred_at.value))

    def field(self, *keys: str) -> LineValue | None:
        for k in keys:
            for v in self.fields:
                if v.key == k:
                    return v
        return None


class Excluded(Model):
    """Entries in the period that are not records and are not printed."""

    unsigned_drafts: int = 0
    dismissed_drafts: int = 0
    corrections_awaiting_signature: int = 0


class ChainPoint(Model):
    sequence: int = Field(ge=0)
    hash: str = Field(pattern=SHA256_HEX)


class Countersignature(Model):
    """The latest countersignature of one day's page (``PageCountersigned``):
    the master's, or on the engine log the chief engineer's (``signer_role``).

    ``valid`` is False when the page changed after it was countersigned (a
    correction, a later entry or a draft still waiting): it prints as no
    longer valid, never as a signature.
    """

    day: date
    master_id: str
    master_name: str
    master_rank: Rank
    signer_role: SignerRole = SignerRole.MASTER
    signed_at: AwareDatetime
    sign_hash: str = Field(pattern=SHA256_HEX)
    valid: bool


class ReportData(Model):
    request: ReportRequest
    through: ChainPoint
    lines: tuple[ReportLine, ...]
    excluded: Excluded
    countersignatures: tuple[Countersignature, ...] = ()

    def countersignatures_for(self, lines: Sequence[ReportLine]) -> tuple[Countersignature, ...]:
        """The countersignatures of the days the given lines fall on, oldest day first."""
        tz = self.request.tz
        days = {ln.when.astimezone(tz).date() for ln in lines}
        return tuple(c for c in self.countersignatures if c.day in days)
