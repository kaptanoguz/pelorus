"""Bridge rules: which approved engine log line drafts which deck or ORB line.

A rule never writes a record. It turns one revision of an approved engine log
entry into Pending Entries for another book, with every value marked
``source=engine_log`` and the engine line it came from in ``source_ref`` and
``origin_ref``. The officer of that book approves and signs the draft as
any other Pending Entry.

Two kinds of rule:

- ``CopyRule``: named fields are copied one to one, e.g. the engine noon
  figures (rpm, slip, consumption, ROB) into a deck log noon line.
- ``InventoryRule``: the weekly tank soundings become the ORB Part I weekly
  inventory: one ``C11`` line per sludge tank (IOPP Supplement 3.1) and one
  code ``I`` line for the bilge water holding tanks (IOPP Supplement 3.3),
  as in MEPC.1/Circ.736/Rev.2. Tank names and capacities come from the
  ship's tank register, not from the sounding.

A value that cannot be carried (wrong unit, more than the tank holds, a tank
not in the register) is left empty in the draft with the reason in
``source_ref``, and reported as an issue. An old or guessed value never
stands in for it.
"""

from __future__ import annotations

from datetime import UTC
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID, uuid5

from pydantic import AwareDatetime, Field, model_validator

from ..models import Book, FieldValue, LogEntry, Model, OriginRef, SourceKind

# Fixed namespace: a draft's entry_id is derived from (rule, source entry,
# revision, key), so the same approval can never draft the same line twice,
# whichever PC runs the bridge and however often it restarts.
BRIDGE_NAMESPACE = UUID("6f1c2a0e-5b7d-4c1e-9a43-2d8e7b0f9c11")


def draft_id(rule_id: str, source_entry_id: UUID, revision: int, key: str = "") -> UUID:
    return uuid5(BRIDGE_NAMESPACE, f"{rule_id}/{source_entry_id}/{revision}/{key}")


# --- tank register ------------------------------------------------------------


class TankKind(StrEnum):
    SLUDGE = "sludge"  # IOPP Supplement 3.1
    BILGE_HOLDING = "bilge_holding"  # IOPP Supplement 3.3
    FUEL = "fuel"
    LUBE = "lube"
    FRESH_WATER = "fresh_water"
    CARGO = "cargo"  # Cargo Record Book / ORB Part II tank plan
    SLOP = "slop"  # idem; the plan gives its depth
    BALLAST = "ballast"  # Ballast Water Record Book: ballast tanks and capacities
    OTHER = "other"


class Tank(Model):
    tank_id: str = Field(pattern=r"^[A-Za-z0-9_.-]+$", description="Field key in the engine sounding line.")
    name: str = Field(min_length=1, description="Tank name as in the IOPP Supplement, e.g. 'Sludge tank (P)'.")
    kind: TankKind
    capacity_m3: float = Field(gt=0)
    iopp_item: str | None = Field(default=None, description="IOPP Supplement item, e.g. '3.1'.")
    depth_m: float | None = Field(default=None, gt=0, description="Tank depth; the tank plan gives it for slop tanks.")


class TankRegister(Model):
    tanks: tuple[Tank, ...] = ()

    @model_validator(mode="after")
    def _unique(self) -> TankRegister:
        ids = [t.tank_id for t in self.tanks]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate tank_id")
        return self

    def get(self, tank_id: str) -> Tank | None:
        return next((t for t in self.tanks if t.tank_id == tank_id), None)


# --- rules --------------------------------------------------------------------


class FieldMap(Model):
    source: str = Field(min_length=1, description="Field of the engine log line.")
    target: str | None = Field(default=None, description="Field of the draft; same name when empty.")
    unit: str | None = Field(default=None, description="Unit the value must carry; checked when set.")


class CopyRule(Model):
    kind: Literal["copy"] = "copy"
    rule_id: str = Field(pattern=r"^[a-z0-9_.-]+$")
    source_code: str = Field(min_length=1, description="Engine log entry_code that triggers the rule.")
    target_book: Book
    target_code: str = Field(min_length=1)
    target_title: str = Field(min_length=1)
    fields: tuple[FieldMap, ...] = Field(min_length=1)


class InventoryRule(Model):
    kind: Literal["orb_inventory"] = "orb_inventory"
    rule_id: str = Field(pattern=r"^[a-z0-9_.-]+$")
    source_code: str = Field(min_length=1, description="Engine log entry_code of the weekly sounding line.")
    bilge_holding_to_code_i: bool = Field(
        default=True, description="Also draft the bilge water holding tank inventory under ORB code I."
    )


BridgeRule = Annotated[CopyRule | InventoryRule, Field(discriminator="kind")]


class BridgeConfig(Model):
    rules: tuple[BridgeRule, ...]
    tanks: TankRegister = TankRegister()
    since: AwareDatetime | None = Field(
        default=None,
        description="Only engine lines approved at or after this time are bridged; set when the bridge is "
        "commissioned so older approvals are not drafted again.",
    )

    @model_validator(mode="after")
    def _unique(self) -> BridgeConfig:
        ids = [r.rule_id for r in self.rules]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate rule_id")
        return self

    def rules_for(self, source_code: str) -> list[CopyRule | InventoryRule]:
        return [r for r in self.rules if r.source_code == source_code]


# Engine noon figures the deck log noon line repeats. A field the engineer
# did not fill (e.g. no HFO on board) is simply not in the draft.
NOON_FIELDS = (
    FieldMap(source="me_rpm_avg", unit="rpm"),
    FieldMap(source="me_running_h", unit="h"),
    FieldMap(source="engine_distance_nm", unit="nm"),
    FieldMap(source="slip_pct", unit="%"),
    FieldMap(source="hfo_consumed_t", unit="t"),
    FieldMap(source="vlsfo_consumed_t", unit="t"),
    FieldMap(source="mgo_consumed_t", unit="t"),
    FieldMap(source="cyl_oil_consumed_l", unit="l"),
    FieldMap(source="hfo_rob_t", unit="t"),
    FieldMap(source="vlsfo_rob_t", unit="t"),
    FieldMap(source="mgo_rob_t", unit="t"),
    FieldMap(source="lo_rob_l", unit="l"),
    FieldMap(source="fw_rob_t", unit="t"),
    FieldMap(source="fw_produced_t", unit="t"),
)

DEFAULT_RULES: tuple[CopyRule | InventoryRule, ...] = (
    CopyRule(
        rule_id="engine_noon.deck_noon",
        source_code="NOON",
        target_book=Book.DECK,
        target_code="NOON_ENGINE",
        target_title="Noon: engine figures",
        fields=NOON_FIELDS,
    ),
    InventoryRule(rule_id="weekly_soundings.orb_inventory", source_code="WEEKLY_SOUNDINGS"),
)


# --- derivation ---------------------------------------------------------------


class DraftLine(Model):
    key: str = Field(description="Tells apart the drafts of one rule and source line, e.g. the tank id.")
    entry: LogEntry


class Derivation(Model):
    lines: tuple[DraftLine, ...] = ()
    issues: tuple[str, ...] = ()


def _ref(source: LogEntry, revision: int, what: str) -> str:
    return f"engine log {source.entry_code} {source.entry_id} rev {revision}: {what}"


def _origin(source: LogEntry, revision: int) -> OriginRef:
    return OriginRef(kind="engine_log", source_entry_id=source.entry_id, source_revision=revision)


def _draft(
    rule_id: str,
    key: str,
    book: Book,
    code: str,
    title: str,
    source: LogEntry,
    revision: int,
    author_id: str,
    fields: dict[str, FieldValue],
    remarks: str = "",
) -> DraftLine:
    # Same moment as the engine line, and its nav snapshot: the draft
    # describes that moment, not the moment the bridge ran.
    entry = LogEntry(
        entry_id=draft_id(rule_id, source.entry_id, revision, key),
        vessel_imo=source.vessel_imo,
        book=book,
        entry_code=code,
        title=title,
        occurred_at=source.occurred_at,
        fields=fields,
        remarks=remarks,
        author_id=author_id,
        nmea_snapshot=source.nmea_snapshot,
        origin_ref=_origin(source, revision),
    )
    return DraftLine(key=key, entry=entry)


def derive(
    rule: CopyRule | InventoryRule, source: LogEntry, revision: int, tanks: TankRegister, author_id: str
) -> Derivation:
    if isinstance(rule, CopyRule):
        return _derive_copy(rule, source, revision, author_id)
    return _derive_inventory(rule, source, revision, tanks, author_id)


def _derive_copy(rule: CopyRule, source: LogEntry, revision: int, author_id: str) -> Derivation:
    fields: dict[str, FieldValue] = {}
    issues: list[str] = []
    for fm in rule.fields:
        fv = source.fields.get(fm.source)
        if fv is None or fv.value is None:
            continue
        target = fm.target or fm.source
        if fm.unit is not None and fv.unit != fm.unit:
            problem = f"{fm.source}: unit must be {fm.unit!r}, got {fv.unit!r}"
            issues.append(problem)
            fields[target] = FieldValue(
                value=None, unit=fm.unit, source=SourceKind.ENGINE_LOG, source_ref=_ref(source, revision, problem)
            )
            continue
        fields[target] = FieldValue(
            value=fv.value, unit=fv.unit, source=SourceKind.ENGINE_LOG, source_ref=_ref(source, revision, fm.source)
        )
    if not fields:
        return Derivation(issues=(f"no field of {rule.source_code} is mapped by {rule.rule_id}",))
    line = _draft(
        rule.rule_id,
        "",
        rule.target_book,
        rule.target_code,
        rule.target_title,
        source,
        revision,
        author_id,
        fields,
    )
    return Derivation(lines=(line,), issues=tuple(issues))


def _derive_inventory(
    rule: InventoryRule, source: LogEntry, revision: int, tanks: TankRegister, author_id: str
) -> Derivation:
    lines: list[DraftLine] = []
    issues: list[str] = []
    bilge: list[str] = []
    for tank_id, fv in source.fields.items():
        tank = tanks.get(tank_id)
        if tank is None:
            issues.append(f"{tank_id}: not in the tank register")
            continue
        if tank.kind not in (TankKind.SLUDGE, TankKind.BILGE_HOLDING):
            continue
        problem = _volume_problem(tank, fv)
        if problem:
            issues.append(problem)
        if tank.kind is TankKind.SLUDGE:
            register_ref = f"tank register: {tank.name}, IOPP Supplement {tank.iopp_item or '3.1'}"
            retained = FieldValue(
                value=None if problem else fv.value,
                unit="m3",
                source=SourceKind.ENGINE_LOG,
                source_ref=_ref(source, revision, problem or tank_id),
            )
            lines.append(
                _draft(
                    rule.rule_id,
                    tank_id,
                    Book.ORB_PART_I,
                    "C11",
                    "Weekly inventory of oil residues (sludge) retained on board",
                    source,
                    revision,
                    author_id,
                    {
                        "tank": FieldValue(value=tank.name, source=SourceKind.CONSTANT, source_ref=register_ref),
                        "capacity_m3": FieldValue(
                            value=tank.capacity_m3, unit="m3", source=SourceKind.CONSTANT, source_ref=register_ref
                        ),
                        "retained_m3": retained,
                    },
                )
            )
        elif not problem:
            bilge.append(f"{tank.name}: {float(fv.value):.2f} m3 of {tank.capacity_m3:.2f} m3")  # type: ignore[arg-type]
    if rule.bilge_holding_to_code_i and bilge:
        when = source.occurred_at.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")
        remarks = f"Weekly inventory of bilge water holding tanks (IOPP Supplement 3.3), {when}. " + "; ".join(bilge)
        lines.append(
            _draft(
                rule.rule_id,
                "bilge_holding",
                Book.ORB_PART_I,
                "I",
                "Weekly inventory of bilge water holding tanks",
                source,
                revision,
                author_id,
                {},
                remarks=remarks,
            )
        )
    return Derivation(lines=tuple(lines), issues=tuple(issues))


def _volume_problem(tank: Tank, fv: FieldValue) -> str | None:
    v = fv.value
    if isinstance(v, bool) or not isinstance(v, int | float):
        return f"{tank.tank_id}: expected a volume in m3"
    if fv.unit != "m3":
        return f"{tank.tank_id}: unit must be 'm3', got {fv.unit!r}"
    if v < 0:
        return f"{tank.tank_id}: volume must not be negative"
    if v > tank.capacity_m3:
        return f"{tank.tank_id}: {v} m3 is more than the tank holds ({tank.capacity_m3} m3)"
    return None
