"""Record models: LogEntry, Signature, CorrectionEvent and their parts.

Every model is frozen. A record is never edited in place; a change is a new
event (see ``events.py``) and the current state of an entry is a fold over
its events (see ``projection.py``).
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, TypeAdapter, model_serializer, model_validator

SHA256_HEX = r"^[0-9a-f]{64}$"
_AWARE: TypeAdapter[datetime] = TypeAdapter(AwareDatetime)

# A single field value. Kept scalar on purpose: a paper log line holds text
# and numbers, and a correction must be able to quote the old value exactly.
Scalar = bool | int | float | str | None


class Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Book(StrEnum):
    DECK = "deck"
    ENGINE = "engine"
    ORB_PART_I = "orb_part_i"
    ORB_PART_II = "orb_part_ii"
    GARBAGE = "garbage"
    BALLAST_WATER = "ballast_water"
    ANNEX_VI = "annex_vi"
    CARGO_RECORD = "cargo_record"
    COMPASS = "compass"  # compass observation (compass error) book
    RADAR = "radar"  # radar log: Part I operational log, Part II log of targets
    GMDSS = "gmdss"  # GMDSS radio log


class Origin(StrEnum):
    """Where an event was written. On conflict the ship record wins; an
    office correction is kept as a separate revision and never overwrites."""

    SHIP = "ship"
    OFFICE = "office"


class SourceKind(StrEnum):
    """Who or what filled a field. Shown next to the value on every line."""

    OFFICER = "officer"
    CHECKLIST = "checklist"
    QUICK_EVENT = "quick_event"
    NMEA0183 = "nmea0183"
    NMEA2000 = "nmea2000"
    SIGNALK = "signalk"
    VOICE_NOTE = "voice_note"
    CONSTANT = "constant"
    ENGINE_LOG = "engine_log"  # copied from an approved engine log line by the engine-deck bridge


class Rank(StrEnum):
    MASTER = "master"
    CHIEF_OFFICER = "chief_officer"
    SECOND_OFFICER = "second_officer"
    THIRD_OFFICER = "third_officer"
    CHIEF_ENGINEER = "chief_engineer"
    SECOND_ENGINEER = "second_engineer"
    THIRD_ENGINEER = "third_engineer"
    FOURTH_ENGINEER = "fourth_engineer"
    ELECTRO_TECHNICAL_OFFICER = "electro_technical_officer"
    CADET = "cadet"
    RATING = "rating"
    OFFICE_STAFF = "office_staff"


class SignerRole(StrEnum):
    """The capacity an officer signs in. Held on top of a rank (see
    ``auth.roles.ROLE_RANKS``); which roles may sign which book is
    ``auth.roles.ROLE_SIGNING_POLICY``."""

    MASTER = "master"
    OOW = "oow"
    CHIEF_ENGINEER = "chief_engineer"
    DUTY_ENGINEER = "duty_engineer"


class Officer(Model):
    officer_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    rank: Rank


class FieldValue(Model):
    value: Scalar
    unit: str | None = None
    source: SourceKind
    source_ref: str | None = Field(
        default=None,
        description="Device, sentence or checklist item the value came from, e.g. 'GPGGA @ bridge-gps-1'.",
    )


class NmeaSnapshot(Model):
    """Navigation and machinery data at the moment the draft was opened.

    Required on every LogEntry. When there is no usable data the snapshot says
    why instead of carrying old values, so the absence is on record too:
    ``no_feed`` (nothing received), ``no_fix`` (receiver reports no GNSS fix),
    ``invalid_checksum`` (the latest position sentence was corrupt) or
    ``unavailable`` (no listener configured, or any other reason).
    Sensor data only fills the draft; it is not the official record.
    """

    status: Literal["captured", "no_feed", "no_fix", "invalid_checksum", "unavailable"]
    captured_at: AwareDatetime | None = Field(
        default=None, description="System clock time when the snapshot was taken."
    )
    gps_utc: AwareDatetime | None = Field(default=None, description="UTC from the GNSS fix (RMC/ZDA) at capture.")
    system_clock_offset_s: float | None = Field(
        default=None,
        description="System clock minus GNSS UTC, in seconds (positive = system clock ahead). "
        "Kept as the last known value, with its age in offset_measured_at, when the feed is lost.",
    )
    offset_measured_at: AwareDatetime | None = Field(
        default=None, description="GNSS UTC at which system_clock_offset_s was measured."
    )
    feed: str | None = Field(default=None, description="e.g. 'nmea0183://bridge-gps-1', 'signalk://bridge-pc:3000'")
    reason: str | None = None
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    cog_deg: float | None = Field(default=None, ge=0, lt=360)
    sog_kn: float | None = Field(default=None, ge=0)
    heading_deg: float | None = Field(default=None, ge=0, lt=360)
    wind_dir_true_deg: float | None = Field(default=None, ge=0, lt=360)
    wind_speed_kn: float | None = Field(default=None, ge=0)
    depth_m: float | None = Field(default=None, ge=0)
    engine_hours: float | None = Field(default=None, ge=0)
    raw_sentences: tuple[str, ...] = ()

    @model_validator(mode="before")
    @classmethod
    def _derive_offset(cls, data: Any) -> Any:
        # With both clocks read at capture, the offset is derived, not typed in.
        if isinstance(data, dict) and data.get("gps_utc") and data.get("captured_at"):
            if data.get("system_clock_offset_s") is None:
                captured = _AWARE.validate_python(data["captured_at"])
                gps = _AWARE.validate_python(data["gps_utc"])
                data = {
                    **data,
                    "system_clock_offset_s": round((captured - gps).total_seconds(), 3),
                    "offset_measured_at": data.get("offset_measured_at") or data["gps_utc"],
                }
        return data

    @model_validator(mode="after")
    def _status_consistent(self) -> NmeaSnapshot:
        if self.status == "captured" and self.captured_at is None:
            raise ValueError("captured snapshot needs captured_at")
        if self.status != "captured" and not self.reason:
            raise ValueError(f"{self.status} snapshot needs a reason")
        if (self.system_clock_offset_s is None) != (self.offset_measured_at is None):
            raise ValueError("system_clock_offset_s and offset_measured_at go together")
        if self.gps_utc and self.captured_at and self.system_clock_offset_s is not None:
            measured = (self.captured_at - self.gps_utc).total_seconds()
            if abs(measured - self.system_clock_offset_s) > 0.001:
                raise ValueError("system_clock_offset_s does not match captured_at - gps_utc")
        return self

    @classmethod
    def unavailable(
        cls,
        reason: str,
        captured_at: datetime | None = None,
        last_offset_s: float | None = None,
        last_offset_measured_at: datetime | None = None,
        status: Literal["no_feed", "no_fix", "invalid_checksum", "unavailable"] = "unavailable",
    ) -> NmeaSnapshot:
        """No usable data. Records the system time and the last known clock offset, if any."""
        return cls(
            status=status,
            reason=reason,
            captured_at=captured_at,
            system_clock_offset_s=last_offset_s,
            offset_measured_at=last_offset_measured_at,
        )


class OriginRef(Model):
    """Why the entry exists, when it was not typed by hand."""

    kind: Literal["checklist_item", "checklist_completion", "quick_event", "voice_note", "engine_log", "manual"]
    checklist_run_id: UUID | None = None
    checklist_template_id: str | None = None
    checklist_item_id: str | None = None
    source_entry_id: UUID | None = Field(default=None, description="Engine log entry the draft was taken from.")
    source_revision: int | None = Field(default=None, ge=1, description="Revision of that entry.")

    @model_serializer(mode="wrap")
    def _omit_empty_source(self, handler: Any) -> Any:
        # Left out when empty, so entries written before these fields existed
        # keep their event hash and sign_hash.
        data = handler(self)
        if isinstance(data, dict):
            for k in ("source_entry_id", "source_revision"):
                if data.get(k) is None:
                    data.pop(k, None)
        return data


class LogEntry(Model):
    """The content of one log line at a given revision."""

    entry_id: UUID
    vessel_imo: str = Field(pattern=r"^\d{7}$")
    book: Book
    entry_code: str = Field(
        min_length=1,
        description="Book-specific code, e.g. ORB Part I 'C11.1', Garbage 'DISCHARGE_SEA', deck 'STEERING_GEAR_TEST'.",
    )
    title: str = Field(min_length=1)
    occurred_at: AwareDatetime
    fields: dict[str, FieldValue] = Field(default_factory=dict)
    remarks: str = ""
    author_id: str = Field(min_length=1)
    nmea_snapshot: NmeaSnapshot
    origin_ref: OriginRef = OriginRef(kind="manual")


class Signature(Model):
    """An officer's signature on one revision of an entry.

    ``sign_hash`` is SHA-256 over the canonical JSON of the signed revision,
    the signer, the time and the previous signature hash on the same entry
    (see ``hashing.signature_hash``). Phase 1 seals with the hash chain;
    a per-officer key signature is added in a later phase without changing
    this shape (``method`` and ``key_id``).

    ``method="pin+sha256-chain"`` means the signer's PIN was verified on board
    before the signature was written, and ``signer_role`` is the role they
    signed in. Both are then covered by ``sign_hash``.
    """

    entry_id: UUID
    revision: int = Field(ge=1)
    signer_id: str = Field(min_length=1)
    signer_name: str = Field(min_length=1)
    signer_rank: Rank
    signer_role: SignerRole | None = None
    signed_at: AwareDatetime
    prev_sign_hash: str | None = Field(default=None, pattern=SHA256_HEX)
    sign_hash: str = Field(pattern=SHA256_HEX)
    method: Literal["sha256-chain", "pin+sha256-chain"] = "sha256-chain"
    key_id: str | None = None


CORRECTABLE_TOP_LEVEL = ("remarks", "occurred_at", "entry_code", "title")


class CorrectionEvent(Model):
    """One amended value, with who, when, why and the value it replaces.

    ``field`` is either a key in ``LogEntry.fields`` (written ``fields.<key>``)
    or one of the top-level names in ``CORRECTABLE_TOP_LEVEL``.
    """

    correction_id: UUID
    entry_id: UUID
    base_revision: int = Field(ge=1, description="Revision the author was looking at.")
    field: str = Field(min_length=1)
    original_value: Scalar
    amended_value: Scalar
    amended_unit: str | None = None
    amendment_reason: str = Field(min_length=3)
    author_id: str = Field(min_length=1)
    corrected_at: AwareDatetime
    origin: Origin

    @model_validator(mode="after")
    def _valid(self) -> CorrectionEvent:
        if self.original_value == self.amended_value and type(self.original_value) is type(self.amended_value):
            raise ValueError("amended_value equals original_value")
        if not (self.field.startswith("fields.") and len(self.field) > 7) and self.field not in CORRECTABLE_TOP_LEVEL:
            raise ValueError(f"field must be 'fields.<key>' or one of {CORRECTABLE_TOP_LEVEL}")
        return self
