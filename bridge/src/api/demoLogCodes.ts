// DEMO DATA: a copy of the ship server's deck and engine log code table
// (core/pelorus_core/logcodes, GET /v1/log-codes) for the demo layer. With
// VITE_SHIP_API_URL set the form reads the ship server's own table, which a
// vessel may replace (PELORUS_LOG_CODES). Pelorus codes, not IMO codes.
//
// Regenerate from core/: python -m pelorus_core.logcodes

import type { LogCode } from "./types";

export const DEMO_LOG_CODES: LogCode[] = [
  {
    "book": "deck",
    "entry_code": "HOURLY_POS",
    "title": "Hourly position and weather",
    "source": "Pelorus deck log code (not an IMO code)",
    "remarks_required": false,
    "fields": [
      {
        "name": "latitude",
        "label": "Latitude",
        "kind": "number",
        "unit": "deg",
        "choices": [],
        "required": true,
        "minimum": -90.0,
        "maximum": 90.0,
        "nmea": "latitude"
      },
      {
        "name": "longitude",
        "label": "Longitude",
        "kind": "number",
        "unit": "deg",
        "choices": [],
        "required": true,
        "minimum": -180.0,
        "maximum": 180.0,
        "nmea": "longitude"
      },
      {
        "name": "course_deg",
        "label": "Course (COG)",
        "kind": "quantity",
        "unit": "deg",
        "choices": [],
        "required": true,
        "minimum": null,
        "maximum": 359.9,
        "nmea": "cog_deg"
      },
      {
        "name": "speed_kn",
        "label": "Speed (SOG)",
        "kind": "quantity",
        "unit": "kn",
        "choices": [],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": "sog_kn"
      },
      {
        "name": "heading_deg",
        "label": "Heading (gyro)",
        "kind": "quantity",
        "unit": "deg",
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": 359.9,
        "nmea": "heading_deg"
      },
      {
        "name": "depth_m",
        "label": "Depth (echo sounder)",
        "kind": "quantity",
        "unit": "m",
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": "depth_m"
      },
      {
        "name": "wind_dir_true_deg",
        "label": "Wind direction (true)",
        "kind": "quantity",
        "unit": "deg",
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": 359.9,
        "nmea": "wind_dir_true_deg"
      },
      {
        "name": "wind_force_bft",
        "label": "Wind force (Beaufort)",
        "kind": "choice",
        "unit": null,
        "choices": [
          "0",
          "1",
          "2",
          "3",
          "4",
          "5",
          "6",
          "7",
          "8",
          "9",
          "10",
          "11",
          "12"
        ],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "sea",
        "label": "Sea",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "swell",
        "label": "Swell",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "weather",
        "label": "Weather / cloud",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "visibility",
        "label": "Visibility",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "barometer_hpa",
        "label": "Barometer",
        "kind": "quantity",
        "unit": "hPa",
        "choices": [],
        "required": false,
        "minimum": 850.0,
        "maximum": 1100.0,
        "nmea": null
      },
      {
        "name": "air_temp_c",
        "label": "Air temperature",
        "kind": "number",
        "unit": "°C",
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "sea_temp_c",
        "label": "Sea temperature",
        "kind": "number",
        "unit": "°C",
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      }
    ]
  },
  {
    "book": "deck",
    "entry_code": "WATCH_HANDOVER",
    "title": "Watch handed over",
    "source": "Pelorus deck log code (not an IMO code)",
    "remarks_required": false,
    "fields": [
      {
        "name": "handed_over_by",
        "label": "Handed over by",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "taken_over_by",
        "label": "Taken over by",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "latitude",
        "label": "Latitude",
        "kind": "number",
        "unit": "deg",
        "choices": [],
        "required": true,
        "minimum": -90.0,
        "maximum": 90.0,
        "nmea": "latitude"
      },
      {
        "name": "longitude",
        "label": "Longitude",
        "kind": "number",
        "unit": "deg",
        "choices": [],
        "required": true,
        "minimum": -180.0,
        "maximum": 180.0,
        "nmea": "longitude"
      },
      {
        "name": "course_deg",
        "label": "Course (COG)",
        "kind": "quantity",
        "unit": "deg",
        "choices": [],
        "required": true,
        "minimum": null,
        "maximum": 359.9,
        "nmea": "cog_deg"
      },
      {
        "name": "speed_kn",
        "label": "Speed (SOG)",
        "kind": "quantity",
        "unit": "kn",
        "choices": [],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": "sog_kn"
      },
      {
        "name": "navigation_equipment",
        "label": "AIS / radar / ARPA status",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "nav_warnings_checked",
        "label": "NAVTEX / EGC warnings read",
        "kind": "flag",
        "unit": null,
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "checklist_ref",
        "label": "Form reference (company checklist)",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      }
    ]
  },
  {
    "book": "deck",
    "entry_code": "ANCHORING",
    "title": "Anchoring",
    "source": "Pelorus deck log code (not an IMO code)",
    "remarks_required": false,
    "fields": [
      {
        "name": "operation",
        "label": "Let go / brought up / aweigh",
        "kind": "choice",
        "unit": null,
        "choices": [
          "Let go",
          "Brought up",
          "Anchor aweigh"
        ],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "anchor",
        "label": "Anchor",
        "kind": "choice",
        "unit": null,
        "choices": [
          "Port",
          "Starboard",
          "Both"
        ],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "shackles",
        "label": "Cable",
        "kind": "quantity",
        "unit": "shackles",
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "depth_m",
        "label": "Depth (echo sounder)",
        "kind": "quantity",
        "unit": "m",
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": "depth_m"
      },
      {
        "name": "latitude",
        "label": "Latitude",
        "kind": "number",
        "unit": "deg",
        "choices": [],
        "required": true,
        "minimum": -90.0,
        "maximum": 90.0,
        "nmea": "latitude"
      },
      {
        "name": "longitude",
        "label": "Longitude",
        "kind": "number",
        "unit": "deg",
        "choices": [],
        "required": true,
        "minimum": -180.0,
        "maximum": 180.0,
        "nmea": "longitude"
      },
      {
        "name": "anchorage",
        "label": "Anchorage",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "checklist_ref",
        "label": "Form reference (company checklist)",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      }
    ]
  },
  {
    "book": "deck",
    "entry_code": "POB",
    "title": "Pilot on board",
    "source": "Pelorus deck log code (not an IMO code)",
    "remarks_required": false,
    "fields": [
      {
        "name": "pilot_name",
        "label": "Pilot name",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "pilot_station",
        "label": "Boarding place",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "latitude",
        "label": "Latitude",
        "kind": "number",
        "unit": "deg",
        "choices": [],
        "required": false,
        "minimum": -90.0,
        "maximum": 90.0,
        "nmea": "latitude"
      },
      {
        "name": "longitude",
        "label": "Longitude",
        "kind": "number",
        "unit": "deg",
        "choices": [],
        "required": false,
        "minimum": -180.0,
        "maximum": 180.0,
        "nmea": "longitude"
      },
      {
        "name": "sog",
        "label": "Speed (SOG)",
        "kind": "quantity",
        "unit": "kn",
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": "sog_kn"
      },
      {
        "name": "cog",
        "label": "Course (COG)",
        "kind": "quantity",
        "unit": "deg",
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": 359.9,
        "nmea": "cog_deg"
      },
      {
        "name": "heading",
        "label": "Heading",
        "kind": "quantity",
        "unit": "deg",
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": 359.9,
        "nmea": "heading_deg"
      }
    ]
  },
  {
    "book": "deck",
    "entry_code": "PILOT_AWAY",
    "title": "Pilot away",
    "source": "Pelorus deck log code (not an IMO code)",
    "remarks_required": false,
    "fields": [
      {
        "name": "pilot_name",
        "label": "Pilot name",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "latitude",
        "label": "Latitude",
        "kind": "number",
        "unit": "deg",
        "choices": [],
        "required": true,
        "minimum": -90.0,
        "maximum": 90.0,
        "nmea": "latitude"
      },
      {
        "name": "longitude",
        "label": "Longitude",
        "kind": "number",
        "unit": "deg",
        "choices": [],
        "required": true,
        "minimum": -180.0,
        "maximum": 180.0,
        "nmea": "longitude"
      },
      {
        "name": "sog",
        "label": "Speed (SOG)",
        "kind": "quantity",
        "unit": "kn",
        "choices": [],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": "sog_kn"
      },
      {
        "name": "cog",
        "label": "Course (COG)",
        "kind": "quantity",
        "unit": "deg",
        "choices": [],
        "required": true,
        "minimum": null,
        "maximum": 359.9,
        "nmea": "cog_deg"
      },
      {
        "name": "heading",
        "label": "Heading",
        "kind": "quantity",
        "unit": "deg",
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": 359.9,
        "nmea": "heading_deg"
      }
    ]
  },
  {
    "book": "deck",
    "entry_code": "TUG_OPS",
    "title": "Tugs",
    "source": "Pelorus deck log code (not an IMO code)",
    "remarks_required": false,
    "fields": [
      {
        "name": "operation",
        "label": "Made fast / cast off",
        "kind": "choice",
        "unit": null,
        "choices": [
          "Made fast",
          "Cast off"
        ],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "tug_name",
        "label": "Tug name",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "position_on_ship",
        "label": "Position on the ship (e.g. fwd, aft, starboard quarter)",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "bollard_pull_t",
        "label": "Bollard pull",
        "kind": "quantity",
        "unit": "t",
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      }
    ]
  },
  {
    "book": "deck",
    "entry_code": "BERTHING",
    "title": "Berthing",
    "source": "Pelorus deck log code (not an IMO code)",
    "remarks_required": false,
    "fields": [
      {
        "name": "operation",
        "label": "Operation",
        "kind": "choice",
        "unit": null,
        "choices": [
          "First line ashore",
          "All fast",
          "Singled up",
          "Last line let go",
          "Shifted along the berth"
        ],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "berth",
        "label": "Berth / terminal",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "alongside",
        "label": "Alongside",
        "kind": "choice",
        "unit": null,
        "choices": [
          "Port side to",
          "Starboard side to",
          "Stern to",
          "Moored to buoys"
        ],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "latitude",
        "label": "Latitude",
        "kind": "number",
        "unit": "deg",
        "choices": [],
        "required": true,
        "minimum": -90.0,
        "maximum": 90.0,
        "nmea": "latitude"
      },
      {
        "name": "longitude",
        "label": "Longitude",
        "kind": "number",
        "unit": "deg",
        "choices": [],
        "required": true,
        "minimum": -180.0,
        "maximum": 180.0,
        "nmea": "longitude"
      }
    ]
  },
  {
    "book": "deck",
    "entry_code": "CANAL_TRANSIT",
    "title": "Canal / river transit",
    "source": "Pelorus deck log code (not an IMO code)",
    "remarks_required": false,
    "fields": [
      {
        "name": "canal",
        "label": "Canal or waterway (e.g. Kiel Canal)",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "operation",
        "label": "Event",
        "kind": "choice",
        "unit": null,
        "choices": [
          "Entered",
          "Left",
          "Anchored / waiting",
          "Transit completed"
        ],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "pilot_name",
        "label": "Pilot name",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "latitude",
        "label": "Latitude",
        "kind": "number",
        "unit": "deg",
        "choices": [],
        "required": true,
        "minimum": -90.0,
        "maximum": 90.0,
        "nmea": "latitude"
      },
      {
        "name": "longitude",
        "label": "Longitude",
        "kind": "number",
        "unit": "deg",
        "choices": [],
        "required": true,
        "minimum": -180.0,
        "maximum": 180.0,
        "nmea": "longitude"
      }
    ]
  },
  {
    "book": "deck",
    "entry_code": "DRAFTS",
    "title": "Draft readings",
    "source": "Pelorus deck log code (not an IMO code)",
    "remarks_required": false,
    "fields": [
      {
        "name": "draft_fwd_m",
        "label": "Draft forward",
        "kind": "quantity",
        "unit": "m",
        "choices": [],
        "required": true,
        "minimum": null,
        "maximum": 30.0,
        "nmea": null
      },
      {
        "name": "draft_mid_m",
        "label": "Draft midships",
        "kind": "quantity",
        "unit": "m",
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": 30.0,
        "nmea": null
      },
      {
        "name": "draft_aft_m",
        "label": "Draft aft",
        "kind": "quantity",
        "unit": "m",
        "choices": [],
        "required": true,
        "minimum": null,
        "maximum": 30.0,
        "nmea": null
      },
      {
        "name": "occasion",
        "label": "Occasion",
        "kind": "choice",
        "unit": null,
        "choices": [
          "Departure",
          "Arrival",
          "Other"
        ],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      }
    ]
  },
  {
    "book": "deck",
    "entry_code": "WATCH_COMPOSITION",
    "title": "Watch composition",
    "source": "Pelorus deck log code (not an IMO code)",
    "remarks_required": false,
    "fields": [
      {
        "name": "bridge_team",
        "label": "Bridge team (names and posts)",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "reason",
        "label": "Reason for the change",
        "kind": "choice",
        "unit": null,
        "choices": [
          "Canal / strait passage",
          "Restricted visibility",
          "Manoeuvring",
          "Heavy traffic",
          "Return to normal",
          "Other"
        ],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "helmsman",
        "label": "Helmsman / steering mode",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      }
    ]
  },
  {
    "book": "deck",
    "entry_code": "CARGO_OPS",
    "title": "Cargo operation",
    "source": "Pelorus deck log code (not an IMO code)",
    "remarks_required": false,
    "fields": [
      {
        "name": "direction",
        "label": "Loading or discharging",
        "kind": "choice",
        "unit": null,
        "choices": [
          "Loading",
          "Discharging"
        ],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "port",
        "label": "Port",
        "kind": "location",
        "unit": null,
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "operation",
        "label": "Event",
        "kind": "choice",
        "unit": null,
        "choices": [
          "Cargo operation commenced",
          "Cargo operation completed",
          "Hatches opened",
          "Hatches closed"
        ],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "hatches",
        "label": "Hatch or tank numbers",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "cargo",
        "label": "Cargo",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "cargo_watch",
        "label": "Cargo watch officer",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      }
    ]
  },
  {
    "book": "deck",
    "entry_code": "BUNKER_OPS",
    "title": "Bunkering (times only)",
    "source": "Pelorus deck log code (not an IMO code); quantities and the operation itself are recorded in Oil Record Book Part I",
    "remarks_required": false,
    "author_roles": ["duty_engineer", "chief_engineer"],
    "fields": [
      {
        "name": "operation",
        "label": "Event",
        "kind": "choice",
        "unit": null,
        "choices": [
          "Bunkering commenced",
          "Bunkering completed"
        ],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "supplier",
        "label": "Barge or supplier",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "orb_ref",
        "label": "Oil Record Book Part I code / item",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "latitude",
        "label": "Latitude",
        "kind": "number",
        "unit": "deg",
        "choices": [],
        "required": true,
        "minimum": -90.0,
        "maximum": 90.0,
        "nmea": "latitude"
      },
      {
        "name": "longitude",
        "label": "Longitude",
        "kind": "number",
        "unit": "deg",
        "choices": [],
        "required": true,
        "minimum": -180.0,
        "maximum": 180.0,
        "nmea": "longitude"
      }
    ]
  },
  {
    "book": "deck",
    "entry_code": "NOTICE_SENT",
    "title": "Notice to the port",
    "source": "Pelorus deck log code (not an IMO code)",
    "remarks_required": false,
    "fields": [
      {
        "name": "authority",
        "label": "Sent to (port authority, agent, VTS)",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "notice",
        "label": "Notice",
        "kind": "choice",
        "unit": null,
        "choices": [
          "Arrival notice",
          "ETA update",
          "Departure notice",
          "Pre-arrival information",
          "Other"
        ],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "eta",
        "label": "ETA given (UTC)",
        "kind": "time",
        "unit": null,
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "via",
        "label": "Sent by",
        "kind": "choice",
        "unit": null,
        "choices": [
          "VHF",
          "E-mail",
          "Agent",
          "Port portal",
          "Other"
        ],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      }
    ]
  },
  {
    "book": "deck",
    "entry_code": "PASSAGE_PLAN",
    "title": "Passage plan approved",
    "source": "Pelorus deck log code (not an IMO code)",
    "remarks_required": false,
    "fields": [
      {
        "name": "plan_ref",
        "label": "Plan reference or version",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "from_port",
        "label": "From",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "to_port",
        "label": "To",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "approved_by",
        "label": "Approved by (master)",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      }
    ]
  },
  {
    "book": "deck",
    "entry_code": "TIME_ZONE_CHANGE",
    "title": "Ship's time changed",
    "source": "Pelorus deck log code (not an IMO code)",
    "remarks_required": false,
    "fields": [
      {
        "name": "from_offset_h",
        "label": "Old zone, hours from UTC",
        "kind": "number",
        "unit": "h",
        "choices": [],
        "required": true,
        "minimum": -14.0,
        "maximum": 14.0,
        "nmea": null
      },
      {
        "name": "to_offset_h",
        "label": "New zone, hours from UTC",
        "kind": "number",
        "unit": "h",
        "choices": [],
        "required": true,
        "minimum": -14.0,
        "maximum": 14.0,
        "nmea": null
      },
      {
        "name": "latitude",
        "label": "Latitude",
        "kind": "number",
        "unit": "deg",
        "choices": [],
        "required": true,
        "minimum": -90.0,
        "maximum": 90.0,
        "nmea": "latitude"
      },
      {
        "name": "longitude",
        "label": "Longitude",
        "kind": "number",
        "unit": "deg",
        "choices": [],
        "required": true,
        "minimum": -180.0,
        "maximum": 180.0,
        "nmea": "longitude"
      }
    ]
  },
  {
    "book": "deck",
    "entry_code": "VESSEL_STATUS",
    "title": "Vessel status",
    "source": "Pelorus deck log code (not an IMO code)",
    "remarks_required": false,
    "fields": [
      {
        "name": "status",
        "label": "Status",
        "kind": "choice",
        "unit": null,
        "choices": [
          "At sea",
          "At anchor",
          "Alongside",
          "Drifting",
          "In canal / river transit",
          "Other"
        ],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "place",
        "label": "Port, berth or anchorage",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "latitude",
        "label": "Latitude",
        "kind": "number",
        "unit": "deg",
        "choices": [],
        "required": true,
        "minimum": -90.0,
        "maximum": 90.0,
        "nmea": "latitude"
      },
      {
        "name": "longitude",
        "label": "Longitude",
        "kind": "number",
        "unit": "deg",
        "choices": [],
        "required": true,
        "minimum": -180.0,
        "maximum": 180.0,
        "nmea": "longitude"
      }
    ]
  },
  {
    "book": "deck",
    "entry_code": "DRILL",
    "title": "Safety drill",
    "source": "Pelorus deck log code (not an IMO code)",
    "remarks_required": false,
    "fields": [
      {
        "name": "drill_type",
        "label": "Drill",
        "kind": "choice",
        "unit": null,
        "choices": [
          "Fire",
          "Abandon ship",
          "Man overboard",
          "Security",
          "Enclosed space rescue",
          "Other"
        ],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "duration_min",
        "label": "Duration",
        "kind": "quantity",
        "unit": "min",
        "choices": [],
        "required": true,
        "minimum": null,
        "maximum": 600.0,
        "nmea": null
      },
      {
        "name": "participants",
        "label": "Participants (names or muster list station)",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "scenario",
        "label": "Scenario",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "boat_lowered",
        "label": "Lifeboat / rescue boat lowered",
        "kind": "flag",
        "unit": null,
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "result",
        "label": "Result and comments",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "latitude",
        "label": "Latitude",
        "kind": "number",
        "unit": "deg",
        "choices": [],
        "required": true,
        "minimum": -90.0,
        "maximum": 90.0,
        "nmea": "latitude"
      },
      {
        "name": "longitude",
        "label": "Longitude",
        "kind": "number",
        "unit": "deg",
        "choices": [],
        "required": true,
        "minimum": -180.0,
        "maximum": 180.0,
        "nmea": "longitude"
      }
    ]
  },
  {
    "book": "deck",
    "entry_code": "SAFETY_TEST",
    "title": "Safety test or inspection",
    "source": "Pelorus deck log code (not an IMO code)",
    "remarks_required": false,
    "fields": [
      {
        "name": "kind",
        "label": "Test or inspection",
        "kind": "choice",
        "unit": null,
        "choices": [
          "Steering gear test (pre-departure)",
          "Fire detection and alarm test",
          "LSA inspection (monthly)",
          "FFA inspection (monthly)",
          "Lifeboat / rescue boat lowering",
          "CO2 / fixed system check",
          "Other"
        ],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "result",
        "label": "Result",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "defects",
        "label": "Defects found and action",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      }
    ]
  },
  {
    "book": "deck",
    "entry_code": "STEERING_GEAR_TEST",
    "title": "Steering gear tested",
    "source": "Pelorus deck log code (not an IMO code)",
    "remarks_required": false,
    "fields": [
      {
        "name": "latitude",
        "label": "Latitude",
        "kind": "number",
        "unit": "deg",
        "choices": [],
        "required": false,
        "minimum": -90.0,
        "maximum": 90.0,
        "nmea": "latitude"
      },
      {
        "name": "longitude",
        "label": "Longitude",
        "kind": "number",
        "unit": "deg",
        "choices": [],
        "required": false,
        "minimum": -180.0,
        "maximum": 180.0,
        "nmea": "longitude"
      },
      {
        "name": "result",
        "label": "Result",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      }
    ]
  },
  {
    "book": "deck",
    "entry_code": "INCIDENT",
    "title": "Incident",
    "source": "Pelorus deck log code (not an IMO code)",
    "remarks_required": true,
    "fields": [
      {
        "name": "incident_type",
        "label": "Type",
        "kind": "choice",
        "unit": null,
        "choices": [
          "Collision",
          "Grounding",
          "Near miss",
          "Pollution",
          "Stowaway",
          "Illness / injury / death",
          "Machinery or equipment failure",
          "Other"
        ],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "reported_to",
        "label": "Reported to (company DPA, authority)",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "latitude",
        "label": "Latitude",
        "kind": "number",
        "unit": "deg",
        "choices": [],
        "required": true,
        "minimum": -90.0,
        "maximum": 90.0,
        "nmea": "latitude"
      },
      {
        "name": "longitude",
        "label": "Longitude",
        "kind": "number",
        "unit": "deg",
        "choices": [],
        "required": true,
        "minimum": -180.0,
        "maximum": 180.0,
        "nmea": "longitude"
      }
    ]
  },
  {
    "book": "deck",
    "entry_code": "VISIT",
    "title": "Crew change or visitor on board",
    "source": "Pelorus deck log code (not an IMO code)",
    "remarks_required": false,
    "fields": [
      {
        "name": "kind",
        "label": "Event",
        "kind": "choice",
        "unit": null,
        "choices": [
          "Crew sign on",
          "Crew sign off",
          "Visitor / contractor",
          "Pilot boarding party"
        ],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "names",
        "label": "Names and ranks, or company",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "location",
        "label": "Place",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      }
    ]
  },
  {
    "book": "deck",
    "entry_code": "INSPECTION",
    "title": "Inspection on board",
    "source": "Pelorus deck log code (not an IMO code)",
    "remarks_required": false,
    "fields": [
      {
        "name": "body",
        "label": "Inspecting body",
        "kind": "choice",
        "unit": null,
        "choices": [
          "Port State Control",
          "Flag State",
          "Class",
          "Vetting",
          "ISM internal audit",
          "Other"
        ],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "inspector",
        "label": "Inspector",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "result",
        "label": "Result (e.g. no deficiencies, number of deficiencies)",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "started_at",
        "label": "Started (UTC)",
        "kind": "time",
        "unit": null,
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "finished_at",
        "label": "Finished (UTC)",
        "kind": "time",
        "unit": null,
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      }
    ]
  },
  {
    "book": "deck",
    "entry_code": "ECDIS_SETTINGS",
    "title": "ECDIS safety setting changed",
    "source": "Pelorus deck log code (not an IMO code)",
    "remarks_required": false,
    "fields": [
      {
        "name": "parameter",
        "label": "Setting",
        "kind": "choice",
        "unit": null,
        "choices": [
          "Safety contour",
          "Safety depth",
          "Shallow contour",
          "Deep contour",
          "Cross-track limit",
          "Other"
        ],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "old_value",
        "label": "Old value",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "new_value",
        "label": "New value",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "reason",
        "label": "Reason",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      }
    ]
  },
  {
    "book": "engine",
    "entry_code": "ER_WATCH_HANDOVER",
    "title": "Engine room watch handed over",
    "source": "Pelorus engine log code (not an IMO code)",
    "remarks_required": false,
    "fields": [
      {
        "name": "duty_engineer",
        "label": "Duty engineer taking over",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "handed_over_by",
        "label": "Handed over by",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "er_mode",
        "label": "E/R mode",
        "kind": "choice",
        "unit": null,
        "choices": [
          "In port",
          "Standby",
          "Maneuvering",
          "Sea"
        ],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      }
    ]
  },
  {
    "book": "engine",
    "entry_code": "ME_OPS",
    "title": "Main engine",
    "source": "Pelorus engine log code (not an IMO code)",
    "remarks_required": false,
    "fields": [
      {
        "name": "operation",
        "label": "Start / stop / running",
        "kind": "choice",
        "unit": null,
        "choices": [
          "Start",
          "Stop",
          "Running"
        ],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "me_running_h",
        "label": "ME running hours (counter)",
        "kind": "quantity",
        "unit": "h",
        "choices": [],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "me_rpm",
        "label": "ME rpm",
        "kind": "number",
        "unit": "rpm",
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "me_load_pct",
        "label": "ME load",
        "kind": "quantity",
        "unit": "%",
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": 110.0,
        "nmea": null
      },
      {
        "name": "me_lo_press_bar",
        "label": "ME LO inlet pressure",
        "kind": "quantity",
        "unit": "bar",
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "me_lo_temp_c",
        "label": "ME LO inlet temperature",
        "kind": "number",
        "unit": "°C",
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      }
    ]
  },
  {
    "book": "engine",
    "entry_code": "AE_OPS",
    "title": "Auxiliary engine",
    "source": "Pelorus engine log code (not an IMO code)",
    "remarks_required": false,
    "fields": [
      {
        "name": "generator",
        "label": "Auxiliary engine (e.g. A/E No.2)",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "operation",
        "label": "Start / stop / running",
        "kind": "choice",
        "unit": null,
        "choices": [
          "Start",
          "Stop",
          "Running"
        ],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "ae_load_kw",
        "label": "Load",
        "kind": "quantity",
        "unit": "kW",
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "ae_running_h",
        "label": "Running hours (counter)",
        "kind": "quantity",
        "unit": "h",
        "choices": [],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      }
    ]
  },
  {
    "book": "engine",
    "entry_code": "FO_CHANGEOVER",
    "title": "Fuel oil changeover",
    "source": "Pelorus engine log code (not an IMO code); ECA record kept in the Annex VI record (MARPOL Annex VI reg. 14.6)",
    "remarks_required": false,
    "fields": [
      {
        "name": "from_fuel",
        "label": "From fuel",
        "kind": "choice",
        "unit": null,
        "choices": [
          "HFO",
          "VLSFO",
          "ULSFO",
          "MGO",
          "MDO"
        ],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "to_fuel",
        "label": "To fuel",
        "kind": "choice",
        "unit": null,
        "choices": [
          "HFO",
          "VLSFO",
          "ULSFO",
          "MGO",
          "MDO"
        ],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "sulphur_pct",
        "label": "Sulphur content of the new fuel",
        "kind": "quantity",
        "unit": "% m/m",
        "choices": [],
        "required": true,
        "minimum": null,
        "maximum": 5.0,
        "nmea": null
      },
      {
        "name": "reason",
        "label": "Reason",
        "kind": "choice",
        "unit": null,
        "choices": [
          "ECA entry",
          "ECA exit",
          "Port arrival",
          "Port departure",
          "Other"
        ],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "eca",
        "label": "ECA (e.g. North Sea, Baltic, North American)",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "egcs_in_use",
        "label": "Exhaust gas cleaning system in use",
        "kind": "flag",
        "unit": null,
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "latitude",
        "label": "Latitude",
        "kind": "number",
        "unit": "deg",
        "choices": [],
        "required": true,
        "minimum": -90.0,
        "maximum": 90.0,
        "nmea": "latitude"
      },
      {
        "name": "longitude",
        "label": "Longitude",
        "kind": "number",
        "unit": "deg",
        "choices": [],
        "required": true,
        "minimum": -180.0,
        "maximum": 180.0,
        "nmea": "longitude"
      }
    ]
  },
  {
    "book": "engine",
    "entry_code": "MARPOL_REF",
    "title": "MARPOL operation (see record book)",
    "source": "Pelorus engine log code (not an IMO code); the record itself is in the book named",
    "remarks_required": false,
    "fields": [
      {
        "name": "operation",
        "label": "Operation",
        "kind": "choice",
        "unit": null,
        "choices": [
          "Bunkering",
          "OWS operation",
          "Sludge disposal",
          "Sludge incineration",
          "Bilge water transfer",
          "Other"
        ],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "record_book",
        "label": "Recorded in",
        "kind": "choice",
        "unit": null,
        "choices": [
          "ORB Part I",
          "Annex VI record",
          "Garbage Record Book",
          "Ballast Water Record Book"
        ],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "record_ref",
        "label": "Code / item in that book (e.g. C 12.3)",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      }
    ]
  },
  {
    "book": "engine",
    "entry_code": "ER_TESTS_DRILLS",
    "title": "Engine room test, drill or training",
    "source": "Pelorus engine log code (not an IMO code)",
    "remarks_required": false,
    "fields": [
      {
        "name": "kind",
        "label": "Test / drill",
        "kind": "choice",
        "unit": null,
        "choices": [
          "Emergency generator test",
          "Steering gear test (pre-departure)",
          "Fire alarm test",
          "Drill",
          "Training",
          "Watch composition"
        ],
        "required": true,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "result",
        "label": "Result",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "drill_type",
        "label": "Drill / training subject",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      },
      {
        "name": "participants",
        "label": "Participants / watch members",
        "kind": "text",
        "unit": null,
        "choices": [],
        "required": false,
        "minimum": null,
        "maximum": null,
        "nmea": null
      }
    ]
  }
]
;
