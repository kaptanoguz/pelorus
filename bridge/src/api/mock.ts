// DEMO DATA. There is no ship-side HTTP API for the UI in core/ yet, so the
// bridge app runs on this in-memory stand-in. Nothing here is read from a
// sensor, the event store or the office. Replace with an HTTP BridgeApi when
// the FastAPI routes exist.
//
// Faults can be simulated from the address bar, for testing the degraded
// screens:  ?mock=server-down   ship server unreachable
//           ?mock=no-feed       NMEA no_feed (no values, reason shown)
//           ?mock=no-fix        receiver has no GNSS fix
//           ?mock=sync-offline  office link down, events queued
//           ?mock=sync-halted   ChainDiverged, sync stopped for inspection
// Several can be combined with commas.

import { ShipServerUnreachable, type BridgeApi } from "./client";
import type { AssignedChecklist, BridgeStatus, NmeaSnapshot, QueuedEntry, SuggestedEvent } from "./types";

export type MockFault = "server-down" | "no-feed" | "no-fix" | "sync-offline" | "sync-halted";

let faultOverride: Set<MockFault> | null = null;

/** For tests. `null` goes back to reading ?mock= from the address bar. */
export function setMockFaults(faults: MockFault[] | null): void {
  faultOverride = faults ? new Set(faults) : null;
}

function faults(): Set<MockFault> {
  if (faultOverride) return faultOverride;
  if (typeof location === "undefined") return new Set();
  const raw = new URLSearchParams(location.search).get("mock") ?? "";
  return new Set(raw.split(",").filter(Boolean) as MockFault[]);
}

const IMO = "9000001";
const START = Date.now();
const START_LAT = 36.512;
const START_LON = 27.204;
const SOG = 12.4;
const HDG = 47.0;

function navSnapshot(now: Date): NmeaSnapshot {
  const f = faults();
  if (f.has("no-feed")) {
    return { status: "no_feed", reason: "No sentences from nmea0183://bridge-gps-1 for 12 s", captured_at: now.toISOString() };
  }
  if (f.has("no-fix")) {
    return { status: "no_fix", reason: "GGA fix quality 0 from bridge-gps-1", captured_at: now.toISOString() };
  }
  // Dead reckoning from a fixed start, so the demo position moves.
  const hours = (now.getTime() - START) / 3_600_000;
  const dist = SOG * hours; // nautical miles
  const rad = (HDG * Math.PI) / 180;
  const lat = START_LAT + (dist * Math.cos(rad)) / 60;
  const lon = START_LON + (dist * Math.sin(rad)) / (60 * Math.cos((lat * Math.PI) / 180));
  return {
    status: "captured",
    captured_at: now.toISOString(),
    gps_utc: new Date(now.getTime() - 400).toISOString(),
    system_clock_offset_s: 0.4,
    offset_measured_at: new Date(now.getTime() - 400).toISOString(),
    feed: "nmea0183://bridge-gps-1",
    latitude: lat,
    longitude: lon,
    cog_deg: 46.2,
    sog_kn: SOG,
    heading_deg: HDG,
    wind_dir_true_deg: 320,
    wind_speed_kn: 18,
    depth_m: null,
  };
}

function syncStatus(now: Date): BridgeStatus["sync"] {
  const f = faults();
  if (f.has("sync-halted")) {
    return {
      state: "halted",
      last_success_at: new Date(now.getTime() - 3 * 3_600_000).toISOString(),
      unsent_events: 41,
      detail: "Ship and office disagree at sequence 1182. Sync stopped for manual inspection.",
    };
  }
  if (f.has("sync-offline")) {
    return {
      state: "offline",
      last_success_at: new Date(now.getTime() - 47 * 60_000).toISOString(),
      unsent_events: 12,
      detail: "Office link down. Records are kept on board and sent when the link returns.",
    };
  }
  return { state: "online", last_success_at: new Date(now.getTime() - 40_000).toISOString(), unsent_events: 0, detail: null };
}

async function respond<T>(make: () => T): Promise<T> {
  await new Promise((r) => setTimeout(r, 60));
  if (faults().has("server-down")) throw new ShipServerUnreachable();
  return make();
}

function pendingEntry(id: string, title: string, code: string, minutesAgo: number, origin: QueuedEntry["current"]["origin_ref"], fields: QueuedEntry["current"]["fields"]): QueuedEntry {
  const at = new Date(START - minutesAgo * 60_000);
  return {
    status: "pending",
    revision: 1,
    current: {
      entry_id: id,
      vessel_imo: IMO,
      book: "deck",
      entry_code: code,
      title,
      occurred_at: at.toISOString(),
      fields,
      remarks: "",
      author_id: "system",
      nmea_snapshot: navSnapshot(at),
      origin_ref: origin,
    },
  };
}

export const mockBridgeApi: BridgeApi = {
  getStatus: () =>
    respond(() => {
      const now = new Date();
      return {
        vessel: { name: "MV DEMO VESSEL", imo: IMO, ship_time_offset_min: 180 },
        nav: navSnapshot(now),
        sync: syncStatus(now),
      };
    }),

  getAssignedChecklists: () =>
    respond((): AssignedChecklist[] => [
      {
        template_id: "deck.pre_arrival",
        version: 1,
        title: "Pre-arrival navigation checklist",
        due_at: new Date(START + 95 * 60_000).toISOString(),
        run: {
          run_id: "5b0c6f0e-2c1e-4f55-9a43-0d1d7c9e1a01",
          status: "in_progress",
          items: { steering_gear_test: "done", whistle_test: "open", pilot_card: "open", anchors_ready: "open" },
        },
        item_count: 4,
      },
      { template_id: "deck.watch_handover", version: 1, title: "Watch handover", due_at: new Date(START + 4 * 60 * 60_000).toISOString(), run: null, item_count: 9 },
    ]),

  getPendingEntries: () =>
    respond((): QueuedEntry[] => [
      pendingEntry(
        "8d3b2a8c-6a9e-4c55-8a0b-1f6f2b1c0e11",
        "Steering gear tested before arrival",
        "STEERING_GEAR_TEST",
        6,
        { kind: "checklist_item", checklist_template_id: "deck.pre_arrival", checklist_item_id: "steering_gear_test" },
        {
          latitude: { value: 36.49, unit: "deg", source: "nmea0183", source_ref: "GPGGA @ bridge-gps-1" },
          longitude: { value: 27.18, unit: "deg", source: "nmea0183", source_ref: "GPGGA @ bridge-gps-1" },
          result: { value: "Both pumps tested, emergency comms OK", source: "checklist", source_ref: "deck.pre_arrival/steering_gear_test" },
        },
      ),
      pendingEntry(
        "0f9a7c11-3b2d-4c8e-9e61-2a7c5d4b9f22",
        "Hourly position",
        "HOURLY_POSITION",
        2,
        { kind: "manual" },
        {
          latitude: { value: 36.505, unit: "deg", source: "nmea0183", source_ref: "GPRMC @ bridge-gps-1" },
          longitude: { value: 27.196, unit: "deg", source: "nmea0183", source_ref: "GPRMC @ bridge-gps-1" },
          course: { value: 46.2, unit: "deg", source: "nmea0183", source_ref: "GPVTG @ bridge-gps-1" },
          speed: { value: 12.4, unit: "kn", source: "nmea0183", source_ref: "GPVTG @ bridge-gps-1" },
        },
      ),
    ]),

  getSuggestedEvents: () =>
    respond((): SuggestedEvent[] => [
      { event_code: "STANDBY_ENGINE", label: "Standby engine", book: "deck", reason: "Pre-arrival checklist in progress" },
      { event_code: "PILOT_ON_BOARD", label: "Pilot on board", book: "deck", reason: "Approaching pilot station" },
      { event_code: "END_OF_SEA_PASSAGE", label: "End of sea passage", book: "deck", reason: "Approaching port limits" },
    ]),
};
