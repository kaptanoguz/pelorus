"""Engine Log Book page.

IMO prescribes no form for the engine log, so this follows the common
printed engine log the way the deck log follows the deck book: one day per
page, a line per event in time order, the engineer of the watch per watch
and the chief engineer and master signing at the foot of the page.

Engine entries keep free codes. The fixed columns are the engine figures the
data model names (``bridge.rules.NOON_FIELDS``: rpm, running hours, engine
distance, slip, consumption and remaining on board); every other field
(pressures, temperatures, tank soundings) prints under "Readings" with the
name and unit it was entered with.
"""

from __future__ import annotations

from collections.abc import Sequence

from reportlab.platypus import Flowable, Table

from ..bridge.rules import NOON_FIELDS
from ..models import Officer, SignerRole
from .deck_log import DeckLogLayout, label, sign_line, tz_fmt
from .layout import (
    BOLD,
    MONO,
    NOTE,
    SMALL,
    esc,
    fmt_scalar,
    fmt_time,
    footnotes,
    master_signature,
    para,
    value_html,
)
from .model import ReportData, ReportLine

_NOON = tuple(f.source for f in NOON_FIELDS)
RPM = ("me_rpm_avg", "me_rpm")
RUNNING = ("me_running_h",)
DISTANCE = ("engine_distance_nm",)
SLIP = ("slip_pct",)
CONSUMED = tuple(k for k in _NOON if "_consumed_" in k)
ROB = tuple(k for k in _NOON if "_rob_" in k)
COLUMN_KEYS = frozenset((*RPM, *RUNNING, *DISTANCE, *SLIP, *CONSUMED, *ROB))

_SHORT = {"cyl": "Cyl. oil", "lo": "LO", "fw": "FW"}

_COLS = (
    ("Time", 11),
    ("Event", 40),
    ("ME rpm", 13),
    ("ME run h", 13),
    ("Eng. dist. nm", 14),
    ("Slip %", 11),
    ("Consumed", 30),
    ("Remaining on board", 30),
    ("Readings / remarks", None),
    ("Signed", 20),
)


def _short(key: str) -> str:
    head = key.split("_", 1)[0]
    return _SHORT.get(head, head.upper())


def _number(v) -> str:
    """The column header carries the unit."""
    return fmt_scalar(v)


class EngineLogLayout(DeckLogLayout):
    book_title = "ENGINE LOG BOOK"
    form_note = "No IMO form is prescribed for the engine log; layout follows the common printed engine log."
    columns = _COLS
    watch_officer = "Engineer of the watch (signed electronically)"

    def line_flowable(self, line: ReportLine, data: ReportData) -> Flowable:
        tz = data.request.tz
        f = line.field
        day = line.when.astimezone(tz).date()

        def listed(keys: tuple[str, ...]) -> str:
            return "<br/>".join(f"{esc(_short(v.key))} {value_html(v)}" for k in keys if (v := f(k)) is not None)

        other = [v for v in line.fields if v.key not in COLUMN_KEYS]
        readings = [f"{esc(label(v.key))}: {value_html(v, tz_fmt(v, tz, day))}" for v in other]
        if line.remarks.value or line.remarks.struck:
            readings.append(value_html(line.remarks))

        signed = line.signatures[-1]
        row = [
            para(value_html(line.occurred_at, lambda v: fmt_time(str(v), tz, day))),
            [para(value_html(line.title), BOLD), para(value_html(line.entry_code), NOTE)],
            para(value_html(f(*RPM), _number)),
            para(value_html(f(*RUNNING), _number)),
            para(value_html(f(*DISTANCE), _number)),
            para(value_html(f(*SLIP), _number)),
            para(listed(CONSUMED)),
            para(listed(ROB)),
            [para("; ".join(readings))] + [para(n, NOTE) for n in footnotes(line, data, label)],
            [
                para(esc(signed.signer_name), SMALL),
                para(f'rev {line.revision} · <font name="{MONO}">{signed.sign_hash[:8]}</font>', NOTE),
            ],
        ]
        t = Table([row], colWidths=self.col_widths)
        t.setStyle(self._style())
        return t

    def signature_block(self, lines: Sequence[ReportLine], data: ReportData, master: Officer | None) -> Flowable:
        return self.watch_block(
            lines,
            data,
            [
                *master_signature(
                    lines, data, lambda days: sign_line("Chief Engineer", None, days), SignerRole.CHIEF_ENGINEER
                ),
                *master_signature(lines, data, lambda days: sign_line("Master", master, days)),
            ],
        )
