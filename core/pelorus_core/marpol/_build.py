"""Short constructors for FieldSpec, so the code tables read like the forms."""

from __future__ import annotations

from .template import FieldKind, FieldSpec


def qty(label: str, item: str | None = None, unit: str = "m3", required: bool = True) -> FieldSpec:
    return FieldSpec(label=label, kind=FieldKind.QUANTITY, item=item, unit=unit, required=required)


def text(label: str, item: str | None = None, required: bool = True) -> FieldSpec:
    return FieldSpec(label=label, kind=FieldKind.TEXT, item=item, required=required)


def time(label: str, item: str | None = None, required: bool = True) -> FieldSpec:
    return FieldSpec(label=label, kind=FieldKind.TIME, item=item, required=required)


def flag(label: str, item: str | None = None, required: bool = True) -> FieldSpec:
    return FieldSpec(label=label, kind=FieldKind.FLAG, item=item, required=required)


def pos(label: str, item: str | None = None, required: bool = True) -> FieldSpec:
    return FieldSpec(label=label, kind=FieldKind.POSITION, item=item, required=required)


def loc(label: str, item: str | None = None, required: bool = True) -> FieldSpec:
    return FieldSpec(label=label, kind=FieldKind.LOCATION, item=item, required=required)


def choice(label: str, choices: tuple[str, ...], item: str | None = None, required: bool = True) -> FieldSpec:
    return FieldSpec(label=label, kind=FieldKind.CHOICE, item=item, choices=choices, required=required)
