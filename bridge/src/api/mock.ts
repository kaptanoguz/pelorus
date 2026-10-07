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
//
// SIGNING IS NOT REAL HERE. The PIN is compared with a fixed demo value in
// this file; no RBAC, no officer key, no event is written. The PIN dialog
// says so while this layer is in use (BridgeApi.isDemo).

import { PinRejected, ShipServerUnreachable, SignRefused, type BridgeApi } from "./client";
import type { ActivityItem, AssignedChecklist, BridgeStatus, NmeaSnapshot, Officer, OperationalNote, QueuedEntry, Rank, SuggestedEvent } from "./types";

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

/** The officer logged in on the demo bridge station, and the PIN the demo accepts. */
export const DEMO_OFFICER: Officer = { officer_id: "demo-2o", name: "Second Officer (demo)", rank: "second_officer" };
export const DEMO_PIN = "1234";

// core logbook.DEFAULT_SIGNING_POLICY for the deck log.
const DECK_SIGNERS: ReadonlySet<Rank> = new Set(["master", "chief_officer", "second_officer", "third_officer"]);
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

function pendingEntry(
  id: string,
  title: string,
  code: string,
  minutesAgo: number,
  origin: QueuedEntry["current"]["origin_ref"],
  fields: QueuedEntry["current"]["fields"],
  extra: { remarks?: string; author_id?: string } = {},
): QueuedEntry {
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
      remarks: extra.remarks ?? "",
      author_id: extra.author_id ?? "system",
      nmea_snapshot: navSnapshot(at),
      origin_ref: origin,
    },
  };
}

// In-memory queue, so approve and sign change what the panel shows.
let entries: QueuedEntry[] | null = null;

function queue(): QueuedEntry[] {
  entries ??= [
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
      { remarks: "No abnormalities.", author_id: "demo-2o" },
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
  ];
  return entries;
}

/** For tests: back to the initial demo queue. */
export function resetMockQueue(): void {
  entries = null;
}

function update(entryId: string, revision: number, change: (e: QueuedEntry) => QueuedEntry): QueuedEntry {
  const list = queue();
  const i = list.findIndex((e) => e.current.entry_id === entryId);
  const found = list[i];
  if (!found) throw new SignRefused("Entry not found");
  if (found.revision !== revision) throw new SignRefused(`Entry is now at revision ${found.revision}; reload and check it again`);
  const next = change(found);
  list[i] = next;
  return next;
}

export const mockBridgeApi: BridgeApi = {
  isDemo: true,

  dismissEntry: (entryId, revision, officerId, reason) =>
    respond(() =>
      update(entryId, revision, (e) => {
        if (e.status !== "pending") throw new SignRefused(`Entry is ${e.status}; only a pending draft can be dismissed`);
        if (reason.trim().length < 3) throw new SignRefused("Give a reason for dismissing");
        // Kept in the queue state as dismissed; nothing is deleted.
        return { ...e, status: "dismissed", approved_by: null, dismissed_by: officerId, dismissed_reason: reason.trim() }
      }),
    ),

  approveEntry: (entryId, revision, officerId) =>
    respond(() =>
      update(entryId, revision, (e) => {
        if (e.status !== "pending") throw new SignRefused(`Entry is ${e.status}, not pending`);
        return { ...e, status: "approved", approved_by: officerId };
      }),
    ),

  signEntry: ({ entry_id, revision, signer_id, pin }) =>
    respond(() =>
      update(entry_id, revision, (e) => {
        if (e.status !== "approved") throw new SignRefused("Approve the entry before signing it");
        if (signer_id !== DEMO_OFFICER.officer_id || !DECK_SIGNERS.has(DEMO_OFFICER.rank)) {
          throw new SignRefused("This rank may not sign the deck log");
        }
        if (pin !== DEMO_PIN) throw new PinRejected("PIN not accepted");
        return { ...e, status: "signed" };
      }),
    ),

  getStatus: () =>
    respond(() => {
      const now = new Date();
      return {
        vessel: { name: "MV DEMO VESSEL", imo: IMO, flag: "TUR", vessel_type: "Cargo vessel", ship_time_offset_min: 180 },
        officer_on_watch: DEMO_OFFICER,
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
        category: "Navigation",
        priority: "high",
        description: "Steering gear, whistle, pilot card and anchors before arrival.",
      },
      {
        template_id: "engine.round_check",
        version: 1,
        title: "Engine room round check",
        due_at: new Date(START + 140 * 60_000).toISOString(),
        run: null,
        item_count: 12,
        category: "Engine",
        priority: "medium",
        description: "Routine inspection and parameter check as per checklist.",
      },
    ]),

  getRecentActivity: () =>
    respond((): ActivityItem[] => {
      const t = (min: number) => new Date(START - min * 60_000).toISOString();
      return [
        { id: "a1", at: t(6), text: "Steering gear test completed (pending approval)", tag: "Deck", tone: "caution" },
        { id: "a2", at: t(21), text: "Position report logged", tag: "Navigation", tone: "ok" },
        { id: "a3", at: t(43), text: "Office sync completed", tag: "System", tone: "ok" },
        { id: "a4", at: t(78), text: "Noon engine data received", tag: "Engine", tone: "ok" },
        { id: "a5", at: t(113), text: "Waypoint WP12 passed", tag: "Navigation", tone: "ok" },
      ];
    }),

  getOperationalNotes: () =>
    respond((): OperationalNote[] => [
      {
        id: "n1",
        title: "Port approach preparation",
        at: new Date(START - 78 * 60_000).toISOString(),
        text: "Commenced port approach checklist.",
      },
      {
        id: "n2",
        title: "Weather observation",
        at: new Date(START - 210 * 60_000).toISOString(),
        text: "Moderate SW wind, sea state 2. No significant weather expected.",
      },
    ]),

  getPendingEntries: () => respond(() => queue().filter((e) => e.status === "pending" || e.status === "approved")),

  getSuggestedEvents: () =>
    respond((): SuggestedEvent[] => [
      { event_code: "STANDBY_ENGINE", label: "Standby engine", book: "deck", reason: "Triggers checklist and draft" },
      { event_code: "PILOT_ON_BOARD", label: "Pilot on board", book: "deck", reason: "Records position and time" },
      { event_code: "END_OF_SEA_PASSAGE", label: "End of sea passage", book: "deck", reason: "Port approach procedures" },
      { event_code: "BUNKER_OPERATION", label: "Bunker operation", book: "orb_part_i", reason: "Start bunkering workflow" },
      { event_code: "SAFETY_DRILL", label: "Safety drill", book: "deck", reason: "Fire / abandon ship / MOB" },
    ]),
};
