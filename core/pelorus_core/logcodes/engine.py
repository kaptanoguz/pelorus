"""Engine log codes for the manual entry form.

IMO prescribes no code table for the engine log; these are Pelorus's own
codes. Engine codes outside this table (the noon figures, weekly soundings)
stay free. The rules that go beyond a mandatory field (the ECA sulphur limit,
which book holds a MARPOL operation) are in ``validation.EngineLogValidator``.

``MARPOL_REF`` is a pointer only: bunkering, OWS and sludge operations are
recorded in the Oil Record Book Part I, and a fuel changeover for an ECA in
the Annex VI record (``FUEL_CHANGEOVER_BEFORE_ECA`` / ``_AFTER_ECA``). The
engine log line says that it happened and where the record is.
"""

from __future__ import annotations

from ..marpol.template import EntryTemplate, FieldKind, FieldSpec
from ..models import Book

SOURCE = "Pelorus engine log code (not an IMO code)"

ER_MODES = ("In port", "Standby", "Maneuvering", "Sea")
OPERATIONS = ("Start", "Stop", "Running")
FUELS = ("HFO", "VLSFO", "ULSFO", "MGO", "MDO")
CHANGEOVER_REASONS = ("ECA entry", "ECA exit", "Port arrival", "Port departure", "Other")
MARPOL_OPERATIONS = (
    "Bunkering",
    "OWS operation",
    "Sludge disposal",
    "Sludge incineration",
    "Bilge water transfer",
    "Other",
)
RECORD_BOOKS = ("ORB Part I", "Annex VI record", "Garbage Record Book", "Ballast Water Record Book")
TESTS = (
    "Emergency generator test",
    "Steering gear test (pre-departure)",
    "Fire alarm test",
    "Drill",
    "Training",
    "Watch composition",
)


def _running_hours(label: str) -> FieldSpec:
    return FieldSpec(label=label, kind=FieldKind.QUANTITY, unit="h")


ENGINE_LOG: tuple[EntryTemplate, ...] = (
    EntryTemplate(
        book=Book.ENGINE,
        entry_code="ER_WATCH_HANDOVER",
        title="Engine room watch handed over",
        source=SOURCE,
        fields={
            "duty_engineer": FieldSpec(label="Duty engineer taking over", kind=FieldKind.TEXT),
            "handed_over_by": FieldSpec(label="Handed over by", kind=FieldKind.TEXT, required=False),
            "er_mode": FieldSpec(label="E/R mode", kind=FieldKind.CHOICE, choices=ER_MODES),
        },
    ),
    EntryTemplate(
        book=Book.ENGINE,
        entry_code="ME_OPS",
        title="Main engine",
        source=SOURCE,
        fields={
            "operation": FieldSpec(label="Start / stop / running", kind=FieldKind.CHOICE, choices=OPERATIONS),
            "me_running_h": _running_hours("ME running hours (counter)"),
            # Signed: astern is negative.
            "me_rpm": FieldSpec(label="ME rpm", kind=FieldKind.NUMBER, unit="rpm", required=False),
            "me_load_pct": FieldSpec(label="ME load", kind=FieldKind.QUANTITY, unit="%", maximum=110, required=False),
            "me_lo_press_bar": FieldSpec(
                label="ME LO inlet pressure", kind=FieldKind.QUANTITY, unit="bar", required=False
            ),
            "me_lo_temp_c": FieldSpec(
                label="ME LO inlet temperature", kind=FieldKind.NUMBER, unit="°C", required=False
            ),
        },
    ),
    EntryTemplate(
        book=Book.ENGINE,
        entry_code="AE_OPS",
        title="Auxiliary engine",
        source=SOURCE,
        fields={
            "generator": FieldSpec(label="Auxiliary engine (e.g. A/E No.2)", kind=FieldKind.TEXT),
            "operation": FieldSpec(label="Start / stop / running", kind=FieldKind.CHOICE, choices=OPERATIONS),
            "ae_load_kw": FieldSpec(label="Load", kind=FieldKind.QUANTITY, unit="kW", required=False),
            "ae_running_h": _running_hours("Running hours (counter)"),
        },
    ),
    EntryTemplate(
        book=Book.ENGINE,
        entry_code="FO_CHANGEOVER",
        title="Fuel oil changeover",
        source=SOURCE + "; ECA record kept in the Annex VI record (MARPOL Annex VI reg. 14.6)",
        fields={
            "from_fuel": FieldSpec(label="From fuel", kind=FieldKind.CHOICE, choices=FUELS),
            "to_fuel": FieldSpec(label="To fuel", kind=FieldKind.CHOICE, choices=FUELS),
            "sulphur_pct": FieldSpec(
                label="Sulphur content of the new fuel", kind=FieldKind.QUANTITY, unit="% m/m", maximum=5
            ),
            "reason": FieldSpec(label="Reason", kind=FieldKind.CHOICE, choices=CHANGEOVER_REASONS),
            "eca": FieldSpec(label="ECA (e.g. North Sea, Baltic, North American)", kind=FieldKind.TEXT, required=False),
            "egcs_in_use": FieldSpec(label="Exhaust gas cleaning system in use", kind=FieldKind.FLAG, required=False),
            "latitude": FieldSpec(
                label="Latitude", kind=FieldKind.NUMBER, unit="deg", minimum=-90, maximum=90, nmea="latitude"
            ),
            "longitude": FieldSpec(
                label="Longitude", kind=FieldKind.NUMBER, unit="deg", minimum=-180, maximum=180, nmea="longitude"
            ),
        },
    ),
    EntryTemplate(
        book=Book.ENGINE,
        entry_code="MARPOL_REF",
        title="MARPOL operation (see record book)",
        source=SOURCE + "; the record itself is in the book named",
        fields={
            "operation": FieldSpec(label="Operation", kind=FieldKind.CHOICE, choices=MARPOL_OPERATIONS),
            "record_book": FieldSpec(label="Recorded in", kind=FieldKind.CHOICE, choices=RECORD_BOOKS),
            "record_ref": FieldSpec(
                label="Code / item in that book (e.g. C 12.3)", kind=FieldKind.TEXT, required=False
            ),
        },
    ),
    EntryTemplate(
        book=Book.ENGINE,
        entry_code="ER_TESTS_DRILLS",
        title="Engine room test, drill or training",
        source=SOURCE,
        fields={
            "kind": FieldSpec(label="Test / drill", kind=FieldKind.CHOICE, choices=TESTS),
            "result": FieldSpec(label="Result", kind=FieldKind.TEXT, required=False),
            "drill_type": FieldSpec(label="Drill / training subject", kind=FieldKind.TEXT, required=False),
            "participants": FieldSpec(label="Participants / watch members", kind=FieldKind.TEXT, required=False),
        },
    ),
)
