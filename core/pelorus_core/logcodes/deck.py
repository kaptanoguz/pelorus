"""Deck log codes for the manual entry form.

IMO prescribes no code table for the deck log; these are Pelorus's own codes,
like the quick events (SBE, POB, EOSP). The table: the watch (hourly
position, handover, composition), manoeuvring (anchoring, pilot, tugs,
berthing, canal transit, draft), operations (cargo, notices to the port,
passage plan, time zone change, vessel status), safety (drills, tests and inspections),
incidents, visits and inspections, ECDIS safety settings. Deck codes outside
this table (SBE, EOSP, checklist completion lines, the engine noon line)
stay free.

``POB`` and ``STEERING_GEAR_TEST`` are codes that already existed (a quick
event, a checklist line); their templates carry the fields those drafts
already have plus the new ones, all optional, so drafts opened before keep
approving. Nothing here is verified against the SOLAS, STCW or ISM text; a
row's ``source`` says "Pelorus deck log code" and the basis, where there is
one, is the comparison table in the project files, marked unverified.

Field keys are the ones the Deck Log PDF reads into its columns
(``reports/deck_log.py``); ``nmea`` names the snapshot value that fills the
draft when the officer leaves the field empty.
"""

from __future__ import annotations

from ..marpol.template import EntryTemplate, FieldKind, FieldSpec
from ..models import Book, SignerRole

SOURCE = "Pelorus deck log code (not an IMO code)"

BEAUFORT = tuple(str(n) for n in range(13))
ANCHOR_OPERATIONS = ("Let go", "Brought up", "Anchor aweigh")
ANCHORS = ("Port", "Starboard", "Both")
BERTHING_OPERATIONS = ("First line ashore", "All fast", "Singled up", "Last line let go", "Shifted along the berth")
ALONGSIDE = ("Port side to", "Starboard side to", "Stern to", "Moored to buoys")
TUG_OPERATIONS = ("Made fast", "Cast off")
CANAL_OPERATIONS = ("Entered", "Left", "Anchored / waiting", "Transit completed")
CARGO_DIRECTIONS = ("Loading", "Discharging")
CARGO_OPERATIONS = ("Cargo operation commenced", "Cargo operation completed", "Hatches opened", "Hatches closed")
DRILL_TYPES = ("Fire", "Abandon ship", "Man overboard", "Security", "Enclosed space rescue", "Other")
SAFETY_TESTS = (
    "Steering gear test (pre-departure)",
    "Fire detection and alarm test",
    "LSA inspection (monthly)",
    "FFA inspection (monthly)",
    "Lifeboat / rescue boat lowering",
    "CO2 / fixed system check",
    "Other",
)
INCIDENT_TYPES = (
    "Collision",
    "Grounding",
    "Near miss",
    "Pollution",
    "Stowaway",
    "Illness / injury / death",
    "Machinery or equipment failure",
    "Other",
)
INSPECTION_BODIES = ("Port State Control", "Flag State", "Class", "Vetting", "ISM internal audit", "Other")
VISIT_KINDS = ("Crew sign on", "Crew sign off", "Visitor / contractor", "Pilot boarding party")
NOTICE_KINDS = ("Arrival notice", "ETA update", "Departure notice", "Pre-arrival information", "Other")
NOTICE_VIA = ("VHF", "E-mail", "Agent", "Port portal", "Other")
WATCH_COMPOSITION_REASONS = (
    "Canal / strait passage",
    "Restricted visibility",
    "Manoeuvring",
    "Heavy traffic",
    "Return to normal",
    "Other",
)
VESSEL_STATUSES = ("At sea", "At anchor", "Alongside", "Drifting", "In canal / river transit", "Other")
BUNKER_OPERATIONS = ("Bunkering commenced", "Bunkering completed")
ECDIS_PARAMETERS = ("Safety contour", "Safety depth", "Shallow contour", "Deep contour", "Cross-track limit", "Other")


def _lat(required: bool = True) -> FieldSpec:
    return FieldSpec(
        label="Latitude", kind=FieldKind.NUMBER, unit="deg", minimum=-90, maximum=90, nmea="latitude", required=required
    )


def _lon(required: bool = True) -> FieldSpec:
    return FieldSpec(
        label="Longitude",
        kind=FieldKind.NUMBER,
        unit="deg",
        minimum=-180,
        maximum=180,
        nmea="longitude",
        required=required,
    )


def _nav(required: bool = True) -> dict[str, FieldSpec]:
    """Position, speed and course as the quick events record them (field names ``sog``, ``cog``, ``heading``);
    heading is never mandatory, not every ship has a gyro feed."""
    return {
        "latitude": _lat(required),
        "longitude": _lon(required),
        "sog": FieldSpec(label="Speed (SOG)", kind=FieldKind.QUANTITY, unit="kn", nmea="sog_kn", required=required),
        "cog": FieldSpec(
            label="Course (COG)", kind=FieldKind.QUANTITY, unit="deg", maximum=359.9, nmea="cog_deg", required=required
        ),
        "heading": FieldSpec(
            label="Heading", kind=FieldKind.QUANTITY, unit="deg", maximum=359.9, nmea="heading_deg", required=False
        ),
    }


def _form_ref() -> FieldSpec:
    """The completed company checklist this line cites (see ``form_options``): the watch handover at sea cites
    Change Of Watch At Sea, at anchor it cites Anchoring And Anchor Watch."""
    return FieldSpec(label="Form reference (company checklist)", kind=FieldKind.TEXT, required=False)


def _course() -> FieldSpec:
    return FieldSpec(label="Course (COG)", kind=FieldKind.QUANTITY, unit="deg", maximum=359.9, nmea="cog_deg")


def _speed() -> FieldSpec:
    return FieldSpec(label="Speed (SOG)", kind=FieldKind.QUANTITY, unit="kn", nmea="sog_kn")


DECK_LOG: tuple[EntryTemplate, ...] = (
    EntryTemplate(
        book=Book.DECK,
        entry_code="HOURLY_POS",
        title="Hourly position and weather",
        source=SOURCE,
        fields={
            "latitude": _lat(),
            "longitude": _lon(),
            "course_deg": _course(),
            "speed_kn": _speed(),
            "heading_deg": FieldSpec(
                label="Heading (gyro)",
                kind=FieldKind.QUANTITY,
                unit="deg",
                maximum=359.9,
                nmea="heading_deg",
                required=False,
            ),
            "depth_m": FieldSpec(
                label="Depth (echo sounder)", kind=FieldKind.QUANTITY, unit="m", nmea="depth_m", required=False
            ),
            "wind_dir_true_deg": FieldSpec(
                label="Wind direction (true)",
                kind=FieldKind.QUANTITY,
                unit="deg",
                maximum=359.9,
                nmea="wind_dir_true_deg",
                required=False,
            ),
            "wind_force_bft": FieldSpec(
                label="Wind force (Beaufort)", kind=FieldKind.CHOICE, choices=BEAUFORT, required=False
            ),
            "sea": FieldSpec(label="Sea", kind=FieldKind.TEXT, required=False),
            "swell": FieldSpec(label="Swell", kind=FieldKind.TEXT, required=False),
            "weather": FieldSpec(label="Weather / cloud", kind=FieldKind.TEXT, required=False),
            "visibility": FieldSpec(label="Visibility", kind=FieldKind.TEXT, required=False),
            "barometer_hpa": FieldSpec(
                label="Barometer", kind=FieldKind.QUANTITY, unit="hPa", minimum=850, maximum=1100, required=False
            ),
            "air_temp_c": FieldSpec(label="Air temperature", kind=FieldKind.NUMBER, unit="°C", required=False),
            "sea_temp_c": FieldSpec(label="Sea temperature", kind=FieldKind.NUMBER, unit="°C", required=False),
        },
    ),
    EntryTemplate(
        book=Book.DECK,
        entry_code="WATCH_HANDOVER",
        title="Watch handed over",
        source=SOURCE,
        fields={
            "handed_over_by": FieldSpec(label="Handed over by", kind=FieldKind.TEXT),
            "taken_over_by": FieldSpec(label="Taken over by", kind=FieldKind.TEXT),
            "latitude": _lat(),
            "longitude": _lon(),
            "course_deg": _course(),
            "speed_kn": _speed(),
            "navigation_equipment": FieldSpec(label="AIS / radar / ARPA status", kind=FieldKind.TEXT, required=False),
            "nav_warnings_checked": FieldSpec(label="NAVTEX / EGC warnings read", kind=FieldKind.FLAG, required=False),
            "checklist_ref": _form_ref(),
        },
    ),
    EntryTemplate(
        book=Book.DECK,
        entry_code="ANCHORING",
        title="Anchoring",
        source=SOURCE,
        fields={
            "operation": FieldSpec(
                label="Let go / brought up / aweigh", kind=FieldKind.CHOICE, choices=ANCHOR_OPERATIONS
            ),
            "anchor": FieldSpec(label="Anchor", kind=FieldKind.CHOICE, choices=ANCHORS),
            "shackles": FieldSpec(label="Cable", kind=FieldKind.QUANTITY, unit="shackles", required=False),
            "depth_m": FieldSpec(
                label="Depth (echo sounder)", kind=FieldKind.QUANTITY, unit="m", nmea="depth_m", required=False
            ),
            "latitude": _lat(),
            "longitude": _lon(),
            "anchorage": FieldSpec(label="Anchorage", kind=FieldKind.TEXT, required=False),
            "checklist_ref": _form_ref(),
        },
    ),
    # --- manoeuvring -----------------------------------------------------------------
    # Quick event POB: its draft carries latitude, longitude, sog, cog and heading.
    EntryTemplate(
        book=Book.DECK,
        entry_code="POB",
        title="Pilot on board",
        source=SOURCE,
        fields={
            "pilot_name": FieldSpec(label="Pilot name", kind=FieldKind.TEXT, required=False),
            "pilot_station": FieldSpec(label="Boarding place", kind=FieldKind.TEXT, required=False),
            **_nav(required=False),
        },
    ),
    EntryTemplate(
        book=Book.DECK,
        entry_code="PILOT_AWAY",
        title="Pilot away",
        source=SOURCE,
        fields={"pilot_name": FieldSpec(label="Pilot name", kind=FieldKind.TEXT, required=False), **_nav()},
    ),
    EntryTemplate(
        book=Book.DECK,
        entry_code="TUG_OPS",
        title="Tugs",
        source=SOURCE,
        fields={
            "operation": FieldSpec(label="Made fast / cast off", kind=FieldKind.CHOICE, choices=TUG_OPERATIONS),
            "tug_name": FieldSpec(label="Tug name", kind=FieldKind.TEXT),
            "position_on_ship": FieldSpec(
                label="Position on the ship (e.g. fwd, aft, starboard quarter)", kind=FieldKind.TEXT, required=False
            ),
            "bollard_pull_t": FieldSpec(label="Bollard pull", kind=FieldKind.QUANTITY, unit="t", required=False),
        },
    ),
    EntryTemplate(
        book=Book.DECK,
        entry_code="BERTHING",
        title="Berthing",
        source=SOURCE,
        fields={
            "operation": FieldSpec(label="Operation", kind=FieldKind.CHOICE, choices=BERTHING_OPERATIONS),
            "berth": FieldSpec(label="Berth / terminal", kind=FieldKind.TEXT),
            "alongside": FieldSpec(label="Alongside", kind=FieldKind.CHOICE, choices=ALONGSIDE, required=False),
            "latitude": _lat(),
            "longitude": _lon(),
        },
    ),
    EntryTemplate(
        book=Book.DECK,
        entry_code="CANAL_TRANSIT",
        title="Canal / river transit",
        source=SOURCE,
        fields={
            "canal": FieldSpec(label="Canal or waterway (e.g. Kiel Canal)", kind=FieldKind.TEXT),
            "operation": FieldSpec(label="Event", kind=FieldKind.CHOICE, choices=CANAL_OPERATIONS),
            "pilot_name": FieldSpec(label="Pilot name", kind=FieldKind.TEXT, required=False),
            "latitude": _lat(),
            "longitude": _lon(),
        },
    ),
    EntryTemplate(
        book=Book.DECK,
        entry_code="DRAFTS",
        title="Draft readings",
        source=SOURCE,
        fields={
            "draft_fwd_m": FieldSpec(label="Draft forward", kind=FieldKind.QUANTITY, unit="m", maximum=30),
            "draft_mid_m": FieldSpec(
                label="Draft midships", kind=FieldKind.QUANTITY, unit="m", maximum=30, required=False
            ),
            "draft_aft_m": FieldSpec(label="Draft aft", kind=FieldKind.QUANTITY, unit="m", maximum=30),
            "occasion": FieldSpec(label="Occasion", kind=FieldKind.CHOICE, choices=("Departure", "Arrival", "Other")),
        },
    ),
    EntryTemplate(
        book=Book.DECK,
        entry_code="WATCH_COMPOSITION",
        title="Watch composition",
        source=SOURCE,
        fields={
            "bridge_team": FieldSpec(label="Bridge team (names and posts)", kind=FieldKind.TEXT),
            "reason": FieldSpec(
                label="Reason for the change", kind=FieldKind.CHOICE, choices=WATCH_COMPOSITION_REASONS
            ),
            "helmsman": FieldSpec(label="Helmsman / steering mode", kind=FieldKind.TEXT, required=False),
        },
    ),
    # --- operations --------------------------------------------------------------------
    EntryTemplate(
        book=Book.DECK,
        entry_code="CARGO_OPS",
        title="Cargo operation",
        source=SOURCE,
        fields={
            "direction": FieldSpec(
                label="Loading or discharging", kind=FieldKind.CHOICE, choices=CARGO_DIRECTIONS, required=False
            ),
            "port": FieldSpec(label="Port", kind=FieldKind.LOCATION, required=False),
            "operation": FieldSpec(label="Event", kind=FieldKind.CHOICE, choices=CARGO_OPERATIONS),
            "hatches": FieldSpec(label="Hatch or tank numbers", kind=FieldKind.TEXT, required=False),
            "cargo": FieldSpec(label="Cargo", kind=FieldKind.TEXT, required=False),
            "cargo_watch": FieldSpec(label="Cargo watch officer", kind=FieldKind.TEXT, required=False),
        },
    ),
    EntryTemplate(
        book=Book.DECK,
        entry_code="BUNKER_OPS",
        title="Bunkering (times only)",
        source=SOURCE + "; quantities and the operation itself are recorded in Oil Record Book Part I",
        # Engineers enter the line (the machinery side runs bunkering); deck officers still sign the deck book.
        author_roles=(SignerRole.DUTY_ENGINEER, SignerRole.CHIEF_ENGINEER),
        fields={
            "operation": FieldSpec(label="Event", kind=FieldKind.CHOICE, choices=BUNKER_OPERATIONS),
            "supplier": FieldSpec(label="Barge or supplier", kind=FieldKind.TEXT, required=False),
            "orb_ref": FieldSpec(label="Oil Record Book Part I code / item", kind=FieldKind.TEXT, required=False),
            "latitude": _lat(),
            "longitude": _lon(),
        },
    ),
    EntryTemplate(
        book=Book.DECK,
        entry_code="NOTICE_SENT",
        title="Notice to the port",
        source=SOURCE,
        fields={
            "authority": FieldSpec(label="Sent to (port authority, agent, VTS)", kind=FieldKind.TEXT),
            "notice": FieldSpec(label="Notice", kind=FieldKind.CHOICE, choices=NOTICE_KINDS),
            "eta": FieldSpec(label="ETA given (UTC)", kind=FieldKind.TIME, required=False),
            "via": FieldSpec(label="Sent by", kind=FieldKind.CHOICE, choices=NOTICE_VIA, required=False),
        },
    ),
    EntryTemplate(
        book=Book.DECK,
        entry_code="PASSAGE_PLAN",
        title="Passage plan approved",
        source=SOURCE,
        fields={
            "plan_ref": FieldSpec(label="Plan reference or version", kind=FieldKind.TEXT),
            "from_port": FieldSpec(label="From", kind=FieldKind.TEXT),
            "to_port": FieldSpec(label="To", kind=FieldKind.TEXT),
            "approved_by": FieldSpec(label="Approved by (master)", kind=FieldKind.TEXT),
        },
    ),
    EntryTemplate(
        book=Book.DECK,
        entry_code="TIME_ZONE_CHANGE",
        title="Ship's time changed",
        source=SOURCE,
        fields={
            "from_offset_h": FieldSpec(
                label="Old zone, hours from UTC", kind=FieldKind.NUMBER, unit="h", minimum=-14, maximum=14
            ),
            "to_offset_h": FieldSpec(
                label="New zone, hours from UTC", kind=FieldKind.NUMBER, unit="h", minimum=-14, maximum=14
            ),
            "latitude": _lat(),
            "longitude": _lon(),
        },
    ),
    EntryTemplate(
        book=Book.DECK,
        entry_code="VESSEL_STATUS",
        title="Vessel status",
        source=SOURCE,
        fields={
            "status": FieldSpec(label="Status", kind=FieldKind.CHOICE, choices=VESSEL_STATUSES),
            "place": FieldSpec(label="Port, berth or anchorage", kind=FieldKind.TEXT, required=False),
            "latitude": _lat(),
            "longitude": _lon(),
        },
    ),
    # --- safety -------------------------------------------------------------------------
    EntryTemplate(
        book=Book.DECK,
        entry_code="DRILL",
        title="Safety drill",
        source=SOURCE,
        fields={
            "drill_type": FieldSpec(label="Drill", kind=FieldKind.CHOICE, choices=DRILL_TYPES),
            "duration_min": FieldSpec(label="Duration", kind=FieldKind.QUANTITY, unit="min", maximum=600),
            "participants": FieldSpec(label="Participants (names or muster list station)", kind=FieldKind.TEXT),
            "scenario": FieldSpec(label="Scenario", kind=FieldKind.TEXT, required=False),
            "boat_lowered": FieldSpec(label="Lifeboat / rescue boat lowered", kind=FieldKind.FLAG, required=False),
            "result": FieldSpec(label="Result and comments", kind=FieldKind.TEXT),
            "latitude": _lat(),
            "longitude": _lon(),
        },
    ),
    EntryTemplate(
        book=Book.DECK,
        entry_code="SAFETY_TEST",
        title="Safety test or inspection",
        source=SOURCE,
        fields={
            "kind": FieldSpec(label="Test or inspection", kind=FieldKind.CHOICE, choices=SAFETY_TESTS),
            "result": FieldSpec(label="Result", kind=FieldKind.TEXT),
            "defects": FieldSpec(label="Defects found and action", kind=FieldKind.TEXT, required=False),
        },
    ),
    # Checklist line (examples/pre-arrival-checklist.json): same fields as its draft.
    EntryTemplate(
        book=Book.DECK,
        entry_code="STEERING_GEAR_TEST",
        title="Steering gear tested",
        source=SOURCE,
        fields={
            "latitude": _lat(required=False),
            "longitude": _lon(required=False),
            "result": FieldSpec(label="Result", kind=FieldKind.TEXT),
        },
    ),
    # --- incidents, visits and inspections ---------------------------------------------------
    EntryTemplate(
        book=Book.DECK,
        entry_code="INCIDENT",
        title="Incident",
        source=SOURCE,
        remarks_required=True,
        fields={
            "incident_type": FieldSpec(label="Type", kind=FieldKind.CHOICE, choices=INCIDENT_TYPES),
            "reported_to": FieldSpec(label="Reported to (company DPA, authority)", kind=FieldKind.TEXT, required=False),
            "latitude": _lat(),
            "longitude": _lon(),
        },
    ),
    EntryTemplate(
        book=Book.DECK,
        entry_code="VISIT",
        title="Crew change or visitor on board",
        source=SOURCE,
        fields={
            "kind": FieldSpec(label="Event", kind=FieldKind.CHOICE, choices=VISIT_KINDS),
            "names": FieldSpec(label="Names and ranks, or company", kind=FieldKind.TEXT),
            "location": FieldSpec(label="Place", kind=FieldKind.TEXT, required=False),
        },
    ),
    EntryTemplate(
        book=Book.DECK,
        entry_code="INSPECTION",
        title="Inspection on board",
        source=SOURCE,
        fields={
            "body": FieldSpec(label="Inspecting body", kind=FieldKind.CHOICE, choices=INSPECTION_BODIES),
            "inspector": FieldSpec(label="Inspector", kind=FieldKind.TEXT, required=False),
            "result": FieldSpec(
                label="Result (e.g. no deficiencies, number of deficiencies)", kind=FieldKind.TEXT, required=False
            ),
            "started_at": FieldSpec(label="Started (UTC)", kind=FieldKind.TIME, required=False),
            "finished_at": FieldSpec(label="Finished (UTC)", kind=FieldKind.TIME, required=False),
        },
    ),
    EntryTemplate(
        book=Book.DECK,
        entry_code="ECDIS_SETTINGS",
        title="ECDIS safety setting changed",
        source=SOURCE,
        fields={
            "parameter": FieldSpec(label="Setting", kind=FieldKind.CHOICE, choices=ECDIS_PARAMETERS),
            "old_value": FieldSpec(label="Old value", kind=FieldKind.TEXT),
            "new_value": FieldSpec(label="New value", kind=FieldKind.TEXT),
            "reason": FieldSpec(label="Reason", kind=FieldKind.TEXT),
        },
    ),
)
