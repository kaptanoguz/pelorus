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
    "entry_code": "HOURLY_POSITION",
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
];
