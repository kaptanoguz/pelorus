"""Entry templates: what an entry with a given book and code must carry.

An ``EntryTemplate`` is one row of a record book's code table, e.g. ORB Part I
code C item 12.3 "Sludge incinerated". It names the fields the line needs,
their units and the form item each one prints under, so the environmental
books are kept with fixed codes instead of free text.

Two levels of checking, because a draft is allowed to be incomplete:

- ``structure``: on create and on every correction. The code must exist for
  the book, no field outside the template, and every value present has the
  right type and unit. A Pending Entry from a checklist or a sensor feed may
  still have empty fields.
- ``complete``: on approve and sign. Every required field has a value, and
  the operation rules for the code hold (e.g. a garbage discharge into the
  sea meets the distance from land for its category). The officer cannot
  approve or sign a line the form would show half empty, or a routine
  operation line that describes a prohibited discharge.

A prohibited or accidental discharge is still recordable: it is booked under
the book's exceptional code (Garbage ``ACCIDENTAL_LOSS``, ORB ``G``, BWRB
``E``), which carries the circumstances instead of the operation rules.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from pydantic import AwareDatetime, Field, model_validator

from ..models import Book, FieldValue, LogEntry, Model, NmeaSnapshot, OriginRef, Scalar, SignerRole


class FieldKind(StrEnum):
    QUANTITY = "quantity"  # number >= 0 in the template's unit
    NUMBER = "number"  # signed number in the template's unit: latitude, temperature, rpm astern
    TEXT = "text"  # tank names, oil grade, method, circumstances
    CHOICE = "choice"  # one of the template's choices
    TIME = "time"  # ISO 8601 date-time with offset, e.g. "2026-10-07T04:00:00+00:00"
    FLAG = "flag"  # yes / no
    LOCATION = "location"  # port name, or position as written in the book
    POSITION = "position"  # coordinates only: "40°58.3'N 028°47.3'E" or "40.9712, 28.7891"


_DM = re.compile(
    r"^(\d{1,2})[°\s]\s*(\d{1,2}(?:\.\d+)?)['′]?\s*([NS])[\s,]+(\d{1,3})[°\s]\s*(\d{1,2}(?:\.\d+)?)['′]?\s*([EW])$"
)
_DEC = re.compile(r"^(-?\d{1,2}(?:\.\d+)?)\s*,\s*(-?\d{1,3}(?:\.\d+)?)$")


def parse_position(text: str) -> tuple[float, float] | None:
    """Latitude and longitude in decimal degrees, or None if not a position."""
    t = text.strip()
    if m := _DM.match(t):
        lat_d, lat_m, ns, lon_d, lon_m, ew = m.groups()
        if float(lat_m) >= 60 or float(lon_m) >= 60:
            return None
        lat = (int(lat_d) + float(lat_m) / 60) * (1 if ns == "N" else -1)
        lon = (int(lon_d) + float(lon_m) / 60) * (1 if ew == "E" else -1)
    elif m := _DEC.match(t):
        lat, lon = float(m[1]), float(m[2])
    else:
        return None
    return (lat, lon) if abs(lat) <= 90 and abs(lon) <= 180 else None


class FieldSpec(Model):
    label: str = Field(min_length=1)
    kind: FieldKind
    item: str | None = Field(default=None, description="Form item the value prints under, e.g. '11.2' or 'A.4'.")
    unit: str | None = None
    choices: tuple[str, ...] = ()
    required: bool = True
    minimum: float | None = Field(default=None, description="Lowest value allowed, for a quantity or a number.")
    maximum: float | None = Field(default=None, description="Highest value allowed, for a quantity or a number.")
    nmea: str | None = Field(
        default=None,
        description="NmeaSnapshot attribute that fills the draft when the officer leaves the field empty "
        "(deck and engine log forms). The sensor only drafts; the officer's value wins.",
    )

    @model_validator(mode="after")
    def _valid(self) -> FieldSpec:
        numeric = self.kind in (FieldKind.QUANTITY, FieldKind.NUMBER)
        if numeric != (self.unit is not None):
            raise ValueError("a quantity or number needs a unit, and only those have one")
        if (self.kind is FieldKind.CHOICE) != bool(self.choices):
            raise ValueError("a choice needs choices, and only a choice has them")
        if not numeric and (self.minimum is not None or self.maximum is not None):
            raise ValueError("only a quantity or number has a minimum or maximum")
        return self

    def problems(self, name: str, fv: FieldValue) -> list[str]:
        v = fv.value
        if v is None:
            return []
        k = self.kind
        if k is FieldKind.QUANTITY:
            if isinstance(v, bool) or not isinstance(v, int | float):
                return [f"{name}: expected a number in {self.unit}"]
            if v < 0:
                return [f"{name}: must not be negative"]
            if fv.unit != self.unit:
                return [f"{name}: unit must be {self.unit!r}, got {fv.unit!r}"]
            return self._range(name, v)
        if k is FieldKind.NUMBER:
            if isinstance(v, bool) or not isinstance(v, int | float):
                return [f"{name}: expected a number in {self.unit}"]
            if fv.unit != self.unit:
                return [f"{name}: unit must be {self.unit!r}, got {fv.unit!r}"]
            return self._range(name, v)
        if k is FieldKind.FLAG:
            return [] if isinstance(v, bool) else [f"{name}: expected yes/no"]
        if not isinstance(v, str) or not v.strip():
            return [f"{name}: expected text"]
        if k is FieldKind.CHOICE and v not in self.choices:
            return [f"{name}: must be one of {', '.join(self.choices)}"]
        if k is FieldKind.POSITION and parse_position(v) is None:
            return [f"{name}: expected a position, e.g. 40°58.3'N 028°47.3'E"]
        if k is FieldKind.TIME:
            try:
                t = datetime.fromisoformat(v)
            except ValueError:
                return [f"{name}: expected an ISO 8601 date-time"]
            if t.tzinfo is None:
                return [f"{name}: date-time needs a UTC offset"]
        return []

    def _range(self, name: str, v: float) -> list[str]:
        if self.minimum is not None and v < self.minimum:
            return [f"{name}: must be at least {self.minimum:g} {self.unit}"]
        if self.maximum is not None and v > self.maximum:
            return [f"{name}: must be at most {self.maximum:g} {self.unit}"]
        return []


class EntryTemplate(Model):
    book: Book
    entry_code: str = Field(min_length=1, description="Goes into LogEntry.entry_code.")
    title: str = Field(min_length=1)
    code: str | None = Field(default=None, description="The book's 'Code (letter)' column, e.g. 'C'.")
    item: str | None = Field(default=None, description="The book's 'Item (number)' column, e.g. '12.3'.")
    source: str = Field(
        min_length=1, description="IMO text the row is taken from, or for deck and engine log codes the Pelorus table."
    )
    fields: dict[str, FieldSpec] = Field(default_factory=dict)
    all_or_none: tuple[tuple[str, ...], ...] = Field(
        default=(), description="Groups of optional fields that are filled together or not at all."
    )
    any_of: tuple[tuple[str, ...], ...] = Field(
        default=(), description="Groups where at least one field must be filled before approval."
    )
    not_greater: tuple[tuple[str, str], ...] = Field(
        default=(), description="(a, b): when both are filled, a must not exceed b, e.g. retained <= capacity."
    )
    remarks_required: bool = False
    author_roles: tuple[SignerRole, ...] = Field(
        default=(),
        description="Roles that may enter the line, when narrower than who keeps the book. Empty: that book's roles.",
    )

    @model_validator(mode="after")
    def _names_known(self) -> EntryTemplate:
        named = [n for g in (*self.all_or_none, *self.any_of, *self.not_greater) for n in g]
        unknown = sorted(set(named) - set(self.fields))
        if unknown:
            raise ValueError(f"{self.entry_code}: unknown fields in groups: {unknown}")
        return self

    @property
    def key(self) -> tuple[Book, str]:
        return (self.book, self.entry_code)

    def structure_problems(self, entry: LogEntry) -> list[str]:
        out = [f"{n}: not a field of {self.entry_code}" for n in entry.fields if n not in self.fields]
        for name, fv in entry.fields.items():
            if name in self.fields:
                out += self.fields[name].problems(name, fv)
        for a, b in self.not_greater:
            va, vb = _num(entry, a), _num(entry, b)
            if va is not None and vb is not None and va > vb:
                out.append(f"{a} ({va}) exceeds {b} ({vb})")
        return out

    def completeness_problems(self, entry: LogEntry) -> list[str]:
        filled = {n for n, fv in entry.fields.items() if fv.value is not None}
        out = [f"{n}: required" for n, s in self.fields.items() if s.required and n not in filled]
        for group in self.all_or_none:
            have = [n for n in group if n in filled]
            if have and len(have) != len(group):
                out.append(f"{', '.join(sorted(set(group) - set(have)))}: required with {', '.join(have)}")
        for group in self.any_of:
            if not filled.intersection(group):
                out.append(f"one of {', '.join(group)}: required")
        if self.remarks_required and not entry.remarks.strip():
            out.append("remarks: required")
        return out

    def draft(
        self,
        entry_id: UUID,
        vessel_imo: str,
        occurred_at: AwareDatetime,
        author_id: str,
        nmea_snapshot: NmeaSnapshot,
        fields: Mapping[str, FieldValue] | None = None,
        remarks: str = "",
        origin_ref: OriginRef | None = None,
    ) -> LogEntry:
        """A LogEntry with this template's book, code and title."""
        return LogEntry(
            entry_id=entry_id,
            vessel_imo=vessel_imo,
            book=self.book,
            entry_code=self.entry_code,
            title=self.title,
            occurred_at=occurred_at,
            fields=dict(fields or {}),
            remarks=remarks,
            author_id=author_id,
            nmea_snapshot=nmea_snapshot,
            origin_ref=origin_ref or OriginRef(kind="manual"),
        )


def value(entry: LogEntry, name: str) -> Scalar:
    fv = entry.fields.get(name)
    return fv.value if fv else None


def _num(entry: LogEntry, name: str) -> float | None:
    fv = entry.fields.get(name)
    v: Scalar = fv.value if fv else None
    return v if isinstance(v, int | float) and not isinstance(v, bool) else None


# An operation rule: returns the problems with a complete entry, empty if none.
Rule = Callable[[LogEntry], list[str]]


def required_if(name: str, expected: Scalar, *needed: str, note: str = "") -> Rule:
    """A rule: when field ``name`` equals ``expected``, the ``needed`` fields must be filled."""

    def rule(entry: LogEntry) -> list[str]:
        if value(entry, name) != expected:
            return []
        return [f"{n}: required when {name} is {expected!r}{note}" for n in needed if value(entry, n) is None]

    return rule


class TemplateViolation(ValueError):
    def __init__(self, entry: LogEntry, problems: list[str]) -> None:
        self.problems = problems
        super().__init__(f"{entry.book} {entry.entry_code}: " + "; ".join(problems))


class CodeTable:
    """All templates, looked up by (book, entry_code).

    Books listed in ``books`` only accept codes from the table. Other books
    (deck and engine log, for now) keep free codes.
    """

    def __init__(
        self,
        templates: Iterable[EntryTemplate],
        rules: Mapping[tuple[Book, str], Sequence[Rule]] | None = None,
    ) -> None:
        self._by_key: dict[tuple[Book, str], EntryTemplate] = {}
        for t in templates:
            if t.key in self._by_key:
                raise ValueError(f"duplicate template {t.book} {t.entry_code}")
            self._by_key[t.key] = t
        self.books = frozenset(b for b, _ in self._by_key)
        self.rules = dict(rules or {})
        unknown = set(self.rules) - set(self._by_key)
        if unknown:
            raise ValueError(f"rules for unknown codes: {sorted(unknown)}")

    def __iter__(self):
        return iter(self._by_key.values())

    def __len__(self) -> int:
        return len(self._by_key)

    def __contains__(self, key: object) -> bool:
        return key in self._by_key

    def get(self, book: Book, entry_code: str) -> EntryTemplate:
        return self._by_key[(book, entry_code)]

    def for_book(self, book: Book) -> list[EntryTemplate]:
        return [t for t in self._by_key.values() if t.book is book]

    def check(self, entry: LogEntry, complete: bool = False) -> None:
        """Raise TemplateViolation if the entry does not fit its code."""
        if entry.book not in self.books:
            return
        tpl = self._by_key.get((entry.book, entry.entry_code))
        if tpl is None:
            raise TemplateViolation(entry, [f"no code {entry.entry_code!r} in the {entry.book} code table"])
        problems = tpl.structure_problems(entry)
        if complete:
            problems += tpl.completeness_problems(entry)
            if not problems:
                for rule in self.rules.get(tpl.key, ()):
                    problems += rule(entry)
        if problems:
            raise TemplateViolation(entry, problems)
