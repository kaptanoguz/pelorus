// DEMO DATA. Status, checklists, activity and notes have no
// ship server route yet, so the bridge app reads them from this in-memory
// stand-in. Nothing here is read from a sensor, the event store or the office.
// The entry queue, crew, quick events and the manual entry form's codes come from here too when
// VITE_SHIP_API_URL is not set (see ./queries.ts).
//
// Faults can be simulated from the address bar, for testing the degraded
// screens:  ?mock=server-down   ship server unreachable
//           ?mock=no-feed       NMEA no_feed (no values, reason shown)
//           ?mock=no-fix        receiver has no GNSS fix
//           ?mock=sync-offline  office link down, events queued
//           ?mock=sync-halted   ChainDiverged, sync stopped for inspection
// Several can be combined with commas.
//
// There is no demo PIN: a PIN is only ever checked by the ship server. On
// this layer signing is refused and the PIN dialog says why.

import { newRequestId } from "../lib/requestId";
import { ShipServerUnreachable, SignRefused, type BridgeApi } from "./client";
import { DEMO_LOG_CODES } from "./demoLogCodes";
import type {
  FormOptions,
  CarbonWallet,
  HubView,
  RobOverview,
  Statusboard,
  TodoList,
  TodoSchedule,
  ActivityItem,
  AssignedChecklist,
  ChecklistRun,
  ChecklistRunItem,
  BridgeStatus,
  CrewMember,
  FieldValue,
  LogbookPage,
  NmeaSnapshot,
  Officer,
  OperationalNote,
  OrderStatus,
  TmsaElement,
  TmsaTag,
  QueuedEntry,
  SigningPolicy,
  SuggestedEvent,
} from "./types";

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

/** The officer shown on the demo bridge station. */
export const DEMO_OFFICER: Officer = { officer_id: "demo-2o", name: "Second Officer (demo)", rank: "second_officer" };

export const DEMO_CREW: CrewMember[] = [
  { user_id: "demo-master", name: "Master (demo)", rank: "master", roles: ["master"], active: true },
  { user_id: DEMO_OFFICER.officer_id, name: DEMO_OFFICER.name, rank: DEMO_OFFICER.rank, roles: ["oow"], active: true },
  { user_id: "demo-ce", name: "Chief Engineer (demo)", rank: "chief_engineer", roles: ["chief_engineer"], active: true },
];

// core auth.roles.ROLE_SIGNING_POLICY.
const DECK: SigningPolicy["book_roles"]["deck"] = ["master", "oow"];
const ENGINE: SigningPolicy["book_roles"]["engine"] = ["chief_engineer", "duty_engineer", "master"];
const DEMO_POLICY: SigningPolicy = {
  role_ranks: {
    master: ["master"],
    oow: ["chief_officer", "second_officer", "third_officer"],
    chief_engineer: ["chief_engineer"],
    duty_engineer: ["second_engineer", "third_engineer", "fourth_engineer"],
  },
  book_roles: {
    deck: DECK,
    engine: ENGINE,
    orb_part_i: ENGINE,
    orb_part_ii: DECK,
    garbage: ["chief_engineer", "duty_engineer", "master", "oow"],
    ballast_water: ["chief_engineer", "duty_engineer", "master", "oow"],
    annex_vi: ENGINE,
    cargo_record: DECK,
    compass: DECK,
    radar: DECK,
    gmdss: DECK,
  },
};

export const DEMO_SIGN_REFUSED = "Demo data: signing needs the ship server. Nothing was signed.";
export const DEMO_ORDER_REFUSED = "Demo data: signing that you have read an order needs the ship server. Nothing was signed.";
const DEMO_OFFSET_MIN = 180;
export const DEMO_COUNTERSIGN_REFUSED = "Demo data: countersigning needs the ship server. Nothing was countersigned.";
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

// --- Demo checklists (same shape as core checklist_api; not the real templates) -------------------------------

interface DemoChecklist {
  template_id: string;
  title: string;
  category: string;
  priority: AssignedChecklist["priority"];
  description: string;
  due_min: number | null;
  scope?: AssignedChecklist["scope"];
  form_note?: string;
  master_verifies?: boolean;
  items: {
    item_id: string;
    text: string;
    is_log_trigger?: boolean;
    section?: string;
    kind?: ChecklistRunItem["kind"];
    unit?: string;
    choices?: string[];
    hint?: string;
    required?: boolean;
  }[];
}

const DEMO_CHECKLISTS: DemoChecklist[] = [
  {
    template_id: "deck.pre_arrival",
    title: "Preparation for arrival in port",
    category: "Voyage",
    priority: "high",
    scope: "sea",
    description: "Bridge checklist before arrival: passage plan, equipment, mooring, briefing.",
    due_min: 95,
    master_verifies: true,
    form_note: "Complete this list 2 hours before arrival, or at a suitable time before arrival.",
    items: [
      { item_id: "1.1", section: "Passage plan", text: "Passage plan updated with information received since departure" },
      { item_id: "1.2", section: "Passage plan", text: "Passage plan checked and approved by the Master" },
      { item_id: "1.3", section: "Passage plan", text: "Route displayed on ECDIS and/or other electronic navigation aids" },
      { item_id: "2.1", section: "Equipment checked, tested and synchronised", text: "Steering gear tested with each power unit singly and together", is_log_trigger: true },
      { item_id: "2.2", section: "Equipment checked, tested and synchronised", text: "Whistle tested", is_log_trigger: true },
      { item_id: "2.3", section: "Equipment checked, tested and synchronised", text: "Anchors, cables and winches ready" },
      { item_id: "3.1", section: "Before arrival", text: "Pilot card prepared" },
      { item_id: "3.2", section: "Before arrival", text: "Which side to the jetty", kind: "choice", choices: ["Port side", "Starboard side", "Not decided"], required: false },
      { item_id: "3.3", section: "Before arrival", text: "Size and number of shore connections", kind: "text", required: false },
      { item_id: "4.1", section: "Other checks", text: "Decision to proceed to the berth", kind: "yes_no" },
    ],
  },
  {
    template_id: "deck.change_of_watch_sea",
    title: "Change of watch at sea",
    category: "Watch",
    priority: "high",
    scope: "sea",
    description: "Checks the relieving officer makes before taking over the watch at sea.",
    due_min: null,
    form_note: "All checks are completed before the relieving officer takes over the watch. The deck log line cites this form.",
    items: [
      { item_id: "1.1", section: "Relieving officers satisfy themselves personally of", text: "Standing orders and night orders of the Master; present bridge watch composition" },
      { item_id: "1.2", section: "Relieving officers satisfy themselves personally of", text: "Sufficient time allowed for night vision to be established" },
      { item_id: "1.3", section: "Relieving officers satisfy themselves personally of", text: "GMDSS and the deck log up to date" },
      { item_id: "2.1", section: "Navigational situation", text: "GNSS operational condition checked against the position on connected equipment" },
      { item_id: "2.2", section: "Navigational situation", text: "BNWAS operational (in operation whenever the ship is under way at sea)" },
      { item_id: "2.3", section: "Navigational situation", text: "Steering gear tested at every manual steering position once per watch" },
    ],
  },
  {
    template_id: "safety.lsa_monthly",
    title: "Monthly LSA inspection",
    category: "Safety",
    priority: "medium",
    description: "Lifeboats, rescue boat, liferafts, lifejackets and immersion suits.",
    due_min: null,
    items: [
      { item_id: "lifeboats", text: "Lifeboats and davits inspected" },
      { item_id: "liferafts", text: "Liferafts and hydrostatic releases inspected" },
      { item_id: "lifejackets", text: "Lifejackets and immersion suits counted and inspected" },
    ],
  },
];

// --- Demo orders (text is invented; not the master's) -----------------------------------------------------

const DEMO_ORDER_BASE = { issued_by: "demo-master", issued_by_name: "Master (demo)", issued_by_rank: "master" as const };

const demoReading = (id: string, rob: number, hoursAgo: number, t: number | null = null) => ({
  reading_id: id, measured_at: new Date(Date.now() - hoursAgo * 3_600_000).toISOString(), sounding_cm: null, rob_m3: rob,
  rob_t: t, source: "entered" as const, reason: "daily" as const, note: null, recorded_by_name: "Demo officer",
  recorded_by_rank: "chief_engineer", supersedes: null, superseded_by: null,
});

/** Demo tanks: invented figures, labelled in the UI. Nothing here comes from a sounding. */
const DEMO_TANK_ROB: RobOverview = {
  tanks: [
    { tank_id: "HFO1P", name: "HFO service tank P", product: "hfo", capacity_m3: 160, has_sounding_table: false, density_t_m3: 0.99,
      latest: demoReading("d1", 38.2, 2, 37.8), previous: demoReading("d0", 51.7, 26, 51.2),
      change: { since_hours: 24, change_m3: -13.5, consumed_m3: 13.5, gained_m3: 0 }, fill_percent: 23.9, level: "low", age_hours: 2 },
    { tank_id: "MDO1", name: "MDO tank", product: "mdo", capacity_m3: 40, has_sounding_table: false, density_t_m3: null,
      latest: demoReading("d2", 31, 2), previous: demoReading("d3", 31.4, 26),
      change: { since_hours: 24, change_m3: -0.4, consumed_m3: 0.4, gained_m3: 0 }, fill_percent: 77.5, level: "ok", age_hours: 2 },
    { tank_id: "FW1", name: "Fresh water tank", product: "fresh_water", capacity_m3: 100, has_sounding_table: false, density_t_m3: null,
      latest: null, previous: null, change: null, fill_percent: null, level: "unknown", age_hours: null },
  ],
  products: [
    { product: "hfo", rob_m3: 38.2, rob_t: 37.8, capacity_m3: 160, tanks_without_reading: 0, level: "low" },
    { product: "mdo", rob_m3: 31, rob_t: null, capacity_m3: 40, tanks_without_reading: 0, level: "ok" },
    { product: "fresh_water", rob_m3: 0, rob_t: null, capacity_m3: 100, tanks_without_reading: 1, level: "unknown" },
  ],
  alerts: [
    { code: "low", severity: "warning", tank_id: "HFO1P", product: "hfo", message: "HFO service tank P: 38.2 m3 left" },
    { code: "stale_reading", severity: "warning", tank_id: "FW1", product: "fresh_water", message: "Fresh water tank: never sounded" },
  ],
};

function demoOrders(now: Date): OrderStatus[] {
  const at = (hoursAgo: number) => new Date(now.getTime() - hoursAgo * 3_600_000).toISOString();
  const tonight = new Date(now.getTime() + DEMO_OFFSET_MIN * 60_000).toISOString().slice(0, 10);
  const h = (c: string) => c.repeat(64);
  const pendingOow = { officer_id: DEMO_OFFICER.officer_id, officer_name: DEMO_OFFICER.name };
  return [
    {
      order: {
        ...DEMO_ORDER_BASE,
        order_id: "demo-order-night",
        kind: "night",
        title: "Night order (demo)",
        text: "Demo text.\nCall me if the CPA of any vessel is less than 2 nm, or if in any doubt.\nKeep the bridge door closed and the lookout posted.",
        valid_on: tonight,
        supersedes: null,
        issued_at: at(2),
        sign_hash: h("a"),
      },
      superseded_by: null,
      acknowledgements: [],
      pending: [pendingOow],
      fully_acknowledged: false,
    },
    {
      order: {
        ...DEMO_ORDER_BASE,
        order_id: "demo-order-standing",
        kind: "master_standing",
        title: "Master's standing orders (demo)",
        text: "Demo text.\n1. Call the Master at once if restricted visibility is expected.\n2. Keep a safe speed. Do not rely on a single position source.",
        valid_on: null,
        supersedes: "demo-order-standing-old",
        issued_at: at(30),
        sign_hash: h("b"),
      },
      superseded_by: null,
      acknowledgements: [],
      pending: [pendingOow],
      fully_acknowledged: false,
    },
    {
      order: {
        ...DEMO_ORDER_BASE,
        order_id: "demo-order-standing-old",
        kind: "master_standing",
        title: "Master's standing orders (demo)",
        text: "Demo text. Earlier wording.",
        valid_on: null,
        supersedes: null,
        issued_at: at(400),
        sign_hash: h("c"),
      },
      superseded_by: "demo-order-standing",
      acknowledgements: [],
      pending: [],
      fully_acknowledged: false,
    },
  ];
}

const runs = new Map<string, ChecklistRun>();

function newRun(t: DemoChecklist, officerId: string, now: Date): ChecklistRun {
  const run: ChecklistRun = {
    run_id: newRequestId(),
    template_id: t.template_id,
    version: 1,
    title: t.title,
    status: "in_progress",
    started_by: officerId,
    started_at: now.toISOString(),
    items: t.items.map((i) => ({
      item_id: i.item_id,
      text: i.text,
      required: i.required ?? true,
      is_log_trigger: !!i.is_log_trigger,
      status: "open",
      note: "",
      section: i.section ?? "",
      kind: i.kind ?? "check",
      unit: i.unit ?? null,
      choices: i.choices ?? [],
      hint: i.hint ?? "",
      answer: "",
    })),
    pending_entry_id: null,
    category: t.category,
    description: t.description,
    scope: t.scope ?? "any",
    form_note: t.form_note ?? "",
    master_verifies: !!t.master_verifies,
  };
  runs.set(run.run_id, run);
  return run;
}

function openRun(templateId: string): ChecklistRun | undefined {
  const t = DEMO_CHECKLISTS.find((c) => c.template_id === templateId)!;
  const existing = [...runs.values()].find((r) => r.template_id === templateId && r.status === "in_progress");
  if (existing || templateId !== "deck.pre_arrival" || demoRunTouched) return existing;
  // The pre-arrival run is under way from the start, with the passage plan done.
  demoRunTouched = true;
  const run = newRun(t, DEMO_OFFICER.officer_id, new Date(START - 20 * 60_000));
  for (const item of run.items.slice(0, 3)) item.status = "done";
  return run;
}
let demoRunTouched = false;

function findRun(runId: string): ChecklistRun {
  const run = runs.get(runId);
  if (!run) throw new SignRefused(`no checklist run ${runId}`);
  return run;
}

function editable(runId: string, itemId?: string): ChecklistRun {
  const run = findRun(runId);
  if (run.status !== "in_progress") throw new SignRefused(`run is ${run.status}`);
  if (itemId !== undefined) {
    const item = run.items.find((i) => i.item_id === itemId);
    if (!item) throw new SignRefused(`unknown item ${itemId}`);
    if (item.status !== "open") throw new SignRefused(`item ${itemId} is already ${item.status}`);
  }
  return run;
}

/** For tests: back to the initial demo queue. */
export function resetMockQueue(): void {
  entries = null;
  quickRequests.clear();
  runs.clear();
  demoRunTouched = false;
}

// Same buttons and Pelorus deck log codes as core quick_events.DEFAULT_QUICK_EVENTS.
const DEMO_EVENTS: (SuggestedEvent & { title?: string })[] = [
  {
    event_code: "STANDBY_ENGINE",
    label: "Standby engine",
    book: "deck",
    reason: "Records time, position and speed",
    entry_code: "SBE",
    title: "Stand by engine",
    enabled: true,
    disabled_reason: null,
  },
  {
    event_code: "PILOT_ON_BOARD",
    label: "Pilot on board",
    book: "deck",
    reason: "Records time, position and speed",
    entry_code: "POB",
    title: "Pilot on board",
    enabled: true,
    disabled_reason: null,
  },
  {
    event_code: "END_OF_SEA_PASSAGE",
    label: "End of sea passage",
    book: "deck",
    reason: "Records time, position and speed",
    entry_code: "EOSP",
    title: "End of sea passage",
    enabled: true,
    disabled_reason: null,
  },
  {
    event_code: "BUNKER_OPERATION",
    label: "Bunker operation",
    book: "orb_part_i",
    reason: "Oil Record Book Part I",
    entry_code: null,
    enabled: false,
    disabled_reason: "Bunkering is entered by the engine department in ORB Part I; not opened from the bridge.",
  },
  {
    event_code: "SAFETY_DRILL",
    label: "Safety drill",
    book: "deck",
    reason: "Fire / abandon ship / MOB",
    entry_code: null,
    enabled: false,
    disabled_reason: "The drill type has to be chosen first; this button does not open a draft yet.",
  },
];

// request_id -> entry_id, so a repeated request returns the same draft.
const quickRequests = new Map<string, string>();

const NAV_FIELDS: [string, keyof NmeaSnapshot, string][] = [
  ["latitude", "latitude", "deg"],
  ["longitude", "longitude", "deg"],
  ["sog", "sog_kn", "kn"],
  ["cog", "cog_deg", "deg"],
  ["heading", "heading_deg", "deg"],
];

function navFields(snap: NmeaSnapshot): Record<string, FieldValue> {
  return Object.fromEntries(
    NAV_FIELDS.map(([name, key, unit]): [string, FieldValue] =>
      snap.status === "captured"
        ? [
            name,
            {
              value: (snap[key] as number | null | undefined) ?? null,
              unit,
              source: "nmea0183",
              source_ref: `${key} @ ${snap.feed} ${snap.captured_at}`,
            },
          ]
        : [name, { value: null, unit, source: "nmea0183", source_ref: `unavailable: ${snap.reason}` }],
    ),
  );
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

/** Titles of the 13 TMSA 3 elements, for the demo only; the ship server serves the real list. */
const DEMO_TMSA_ELEMENTS: TmsaElement[] = [
  "Management, Leadership and Accountability",
  "Recruitment and Management of Shore-Based Personnel",
  "Recruitment and Management of Vessel Personnel",
  "Vessel Reliability and Maintenance, including Critical Equipment",
  "Navigational Safety",
  "Cargo, Ballast, Tank Cleaning, Bunkering, Mooring and Anchoring Operations",
  "Management of Change",
  "Incident Reporting, Investigation and Analysis",
  "Safety Management",
  "Environmental and Energy Management",
  "Emergency Preparedness and Contingency Planning",
  "Measurement, Analysis and Improvement",
  "Maritime Security",
].map((title, i) => ({ number: i + 1, title, summary: "" }));

export const mockBridgeApi: BridgeApi = {
  isDemo: true,

  dismissEntry: (entryId, revision, officerId, reason) =>
    respond(() =>
      update(entryId, revision, (e) => {
        if (e.status !== "pending" && e.status !== "approved") throw new SignRefused(`Entry is ${e.status}; only an unsigned line can be rejected`);
        if (reason.trim().length < 3) throw new SignRefused("Give a reason for dismissing");
        // Kept in the queue state as dismissed; nothing is deleted.
        return { ...e, status: "dismissed", approved_by: null, dismissed_by: officerId, dismissed_reason: reason.trim() };
      }),
    ),

  sendBackEntry: (entryId, revision, officerId, reason) =>
    respond(() =>
      update(entryId, revision, (e) => {
        if (e.status !== "pending" && e.status !== "approved") throw new SignRefused(`Entry is ${e.status}; only an unsigned line can be sent back`);
        if (reason.trim().length < 3) throw new SignRefused("Give a reason for sending it back");
        return { ...e, status: "pending", approved_by: null, sent_back_by: officerId, sent_back_reason: reason.trim() };
      }),
    ),

  // The rules run on the ship server only; demo data is never checked in the browser.
  validateEntry: (entryId) =>
    respond(() => {
      const found = queue().find((e) => e.current.entry_id === entryId);
      if (!found) throw new SignRefused("Entry not found");
      return { entry_id: entryId, revision: found.revision, book: found.current.book, entry_code: found.current.entry_code, issues: [] };
    }),

  approveEntry: (entryId, revision, officerId) =>
    respond(() =>
      update(entryId, revision, (e) => {
        if (e.status !== "pending") throw new SignRefused(`Entry is ${e.status}, not pending`);
        return { ...e, status: "approved", approved_by: officerId };
      }),
    ),

  // A PIN is never checked in the browser.
  signEntry: () =>
    respond(() => {
      throw new SignRefused(DEMO_SIGN_REFUSED);
    }),

  // The demo queue never holds signed entries, so a demo page is never ready.
  getLogbookPage: (book, date, utcOffsetMin) =>
    respond((): LogbookPage => {
      const day = queue().filter(
        (e) =>
          e.current.book === book &&
          e.status !== "dismissed" &&
          new Date(Date.parse(e.current.occurred_at) + utcOffsetMin * 60_000).toISOString().slice(0, 10) === date,
      );
      const unsigned = day.filter((e) => e.status !== "signed").map((e) => e.current.entry_id);
      return {
        book_type: book,
        date,
        utc_offset_min: utcOffsetMin,
        entries: day.map((e) => ({
          entry_id: e.current.entry_id,
          revision: e.revision,
          status: e.status,
          entry_code: e.current.entry_code,
          title: e.current.title,
          occurred_at: e.current.occurred_at,
          sign_hash: null,
        })),
        unsigned,
        countersignatures: [],
        countersigned: false,
        stale: false,
        can_countersign: day.length > 0 && unsigned.length === 0,
      };
    }),

  countersignPage: () =>
    respond(() => {
      throw new SignRefused(DEMO_COUNTERSIGN_REFUSED);
    }),

  getOrders: () => respond(() => demoOrders(new Date())),

  acknowledgeOrder: () =>
    respond(() => {
      throw new SignRefused(DEMO_ORDER_REFUSED);
    }),

  getTmsaElements: () => respond((): TmsaElement[] => DEMO_TMSA_ELEMENTS),

  getTmsaTags: () => respond((): TmsaTag[] => []),

  tagTmsa: () =>
    respond(() => {
      throw new SignRefused("Demo data cannot be tagged. Connect the ship server.");
    }),

  issueOrder: () =>
    respond(() => {
      throw new SignRefused(DEMO_ORDER_REFUSED);
    }),

  setSensorField: () =>
    respond(() => {
      throw new SignRefused("Demo data: nothing is saved without the ship server.");
    }),

  getVesselProfile: () =>
    respond(() => ({ name: "MV DEMO VESSEL", flag: "TUR", vessel_type: "Cargo vessel", call_sign: "", port_of_registry: "", mmsi: "", ship_time_offset_min: 180, imo: IMO })),

  saveVesselProfile: () =>
    respond(() => {
      throw new SignRefused("Demo data: the vessel profile is saved on the ship server.");
    }),

  getNmea: () =>
    respond(() => ({
      config: { enabled: false, kind: "udp" as const, host: "", port: 10110, device: "", baud: 4800 },
      override: { active: false },
      from_environment: false,
      status: { state: "off" as const, nav_status: "unavailable", reason: "Demo data: no ship server.", lines: 0, used: 0, rejected: 0 },
      recent: [],
    })),

  saveNmea: () =>
    respond(() => {
      throw new SignRefused("Demo data: the NMEA feed is set on the ship server.");
    }),

  testNmea: () =>
    respond(() => {
      throw new SignRefused("Demo data: the NMEA feed is tested on the ship server.");
    }),

  setNmeaOverride: () =>
    respond(() => {
      throw new SignRefused("Demo data: the NMEA feed is set on the ship server.");
    }),

  getManualFix: () => respond(() => ({ fix: null, max_age_min: 180 })),

  setManualFix: () =>
    respond(() => {
      throw new SignRefused("Demo data: a position is entered on the ship server.");
    }),

  clearManualFix: () => respond(() => ({ fix: null, max_age_min: 180 })),

  downloadReport: () =>
    respond(() => {
      throw new SignRefused("Demo data: reports are made by the ship server.");
    }),

  renameMember: () =>
    respond(() => {
      throw new SignRefused("Demo data: accounts are changed on the ship server.");
    }),

  changePin: () =>
    respond(() => {
      throw new SignRefused("Demo data: accounts are changed on the ship server.");
    }),

  login: () =>
    respond(() => {
      throw new SignRefused("Demo data: sign-in is checked by the ship server.");
    }),

  logout: () => respond(() => undefined),

  enrolFirstMaster: () =>
    respond(() => {
      throw new SignRefused("Demo data: accounts are changed on the ship server.");
    }),

  enrolMember: () =>
    respond(() => {
      throw new SignRefused("Demo data: accounts are changed on the ship server.");
    }),

  setMemberActive: () =>
    respond(() => {
      throw new SignRefused("Demo data: accounts are changed on the ship server.");
    }),

  resetMemberPin: () =>
    respond(() => {
      throw new SignRefused("Demo data: accounts are changed on the ship server.");
    }),

  getUpdateStatus: () =>
    respond(() => ({ version: "demo", state: "unavailable" as const, available: null, phase: null, target: null, error: null, message: "Demo data: updates are installed on the ship server.", checked_at: null, configured: false })),

  checkForUpdate: () =>
    respond(() => {
      throw new SignRefused("Demo data: updates are checked by the ship server.");
    }),

  installUpdate: () =>
    respond(() => {
      throw new SignRefused("Demo data: updates are installed on the ship server.");
    }),

  getCrew: () => respond(() => DEMO_CREW),

  getSigningPolicy: () => respond(() => DEMO_POLICY),
  getTankRob: () => respond(() => DEMO_TANK_ROB),
  // Demo has no log to derive reminders from, no engine log and no soundings history: it shows empty states.
  getTodos: () => respond((): TodoList => ({ generated_at: new Date().toISOString(), ship_time_offset_min: 0, items: [] })),
  getTodoSchedule: () => respond((): TodoSchedule => ({ rules: [], customised: false, updated_at: null, updated_by: null })),
  saveTodoSchedule: () =>
    respond(() => {
      throw new SignRefused("Demo data: reminder times are kept on the ship server.");
    }),
  getHub: () =>
    respond(
      (): HubView => ({
        status: null,
        status_at: null,
        place: null,
        bunkering_open: false,
        suggestions: [
          {
            suggestion_id: "set_status",
            title: "Set the vessel status",
            reason: "At sea, at anchor, alongside: the hub follows it",
            emphasis: "primary",
            action: { kind: "form", quick_event: null, book: "deck", entry_code: "VESSEL_STATUS", defaults: {}, view: null },
          },
        ],
      }),
    ),
  getCarbonWallet: () =>
    respond(
      (): CarbonWallet => ({
        label: "Internal estimate",
        basis: "Fuel from the last two daily tank soundings, scaled to 24 h, times the IMO default carbon factor. Not a DCS, MRV or ETS report.",
        generated_at: new Date().toISOString(),
        quota_t_co2_per_day: null,
        used_t_co2_24h: null,
        percent: null,
        remaining_t_co2: null,
        level: "no_data",
        products: [],
        notes: [],
        quota_set_by: null,
        quota_set_at: null,
      }),
    ),
  saveCarbonQuota: () =>
    respond(() => {
      throw new SignRefused("Demo data: the carbon budget is kept on the ship server.");
    }),
  getStatusboard: () =>
    respond(
      (): Statusboard => ({
        generated_at: new Date().toISOString(),
        running_hours: [],
        fuel: [],
        fuel_note: null,
        tanks: DEMO_TANK_ROB.tanks.map((t) => ({
          tank_id: t.tank_id,
          name: t.name,
          product: t.product,
          fill_percent: t.fill_percent,
          rob_m3: t.latest?.rob_m3 ?? null,
          capacity_m3: t.capacity_m3,
          level: t.level,
          age_hours: t.age_hours,
        })),
        alerts: [],
      }),
    ),
  recordTankSounding: () =>
    respond(() => {
      throw new SignRefused("Demo data: recording a sounding needs the ship server. Nothing was recorded.");
    }),
  getLicenseStatus: () =>
    respond(() => ({
      state: "active" as const,
      writable: true,
      reason: null,
      message: "Demo data; no licence is checked.",
      expires_at: null,
      grace_ends_at: null,
      days_left: null,
      clock_rollback: false,
    })),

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
    respond((): AssignedChecklist[] =>
      DEMO_CHECKLISTS.map((t) => {
        const run = openRun(t.template_id);
        return {
          template_id: t.template_id,
          version: 1,
          title: t.title,
          due_at: t.due_min === null ? null : new Date(START + t.due_min * 60_000).toISOString(),
          run: run
            ? { run_id: run.run_id, status: run.status, items: Object.fromEntries(run.items.map((i) => [i.item_id, i.status])) }
            : null,
          item_count: t.items.length,
          category: t.category,
          priority: t.priority,
          description: t.description,
          scope: t.scope ?? "any",
        };
      }),
    ),

  startChecklist: (templateId, officerId) =>
    respond(() => {
      const t = DEMO_CHECKLISTS.find((c) => c.template_id === templateId);
      if (!t) throw new SignRefused(`no checklist ${templateId}`);
      const run = openRun(templateId) ?? newRun(t, officerId, new Date());
      return { ...run };
    }),

  getChecklistRun: (runId) => respond(() => ({ ...findRun(runId) })),

  completeChecklistItem: (runId, itemId, _officerId, note, answer = "") =>
    respond(() => {
      const run = editable(runId, itemId);
      const item = run.items.find((i) => i.item_id === itemId)!;
      const kind = item.kind ?? "check";
      if (kind === "check" && answer) throw new SignRefused(`item ${itemId} takes no answer`);
      if (kind !== "check" && !answer.trim()) throw new SignRefused(`item ${itemId} needs an answer`);
      if (kind === "yes_no" && !["yes", "no"].includes(answer.toLowerCase())) throw new SignRefused("answer yes or no");
      if (kind === "number" && Number.isNaN(Number(answer.replace(",", ".")))) throw new SignRefused(`${answer} is not a number`);
      if (kind === "choice" && !(item.choices ?? []).includes(answer)) throw new SignRefused("choose one of the choices");
      item.status = "done";
      item.note = note;
      item.answer = kind === "yes_no" ? answer.toLowerCase() : answer.trim();
      return { ...run, items: run.items.map((i) => ({ ...i })), pending_entry_id: item.is_log_trigger ? newRequestId() : null };
    }),

  completeChecklistItems: (runId, itemIds, _officerId) =>
    respond(() => {
      const run = editable(runId);
      const picked = itemIds.map((id) => {
        const item = run.items.find((i) => i.item_id === id);
        if (!item) throw new SignRefused(`unknown item ${id}`);
        if (item.status !== "open") throw new SignRefused(`item ${id} is already ${item.status}`);
        if ((item.kind ?? "check") !== "check" || item.is_log_trigger) throw new SignRefused(`item ${id} must be ticked on its own`);
        return item;
      });
      for (const item of picked) item.status = "done";
      return { ...run, items: run.items.map((i) => ({ ...i })), pending_entry_id: null };
    }),

  markChecklistItemNotApplicable: (runId, itemId, _officerId, reason) =>
    respond(() => {
      const run = editable(runId, itemId);
      const item = run.items.find((i) => i.item_id === itemId)!;
      if (item.is_log_trigger) throw new SignRefused(`item ${itemId} writes a log entry and cannot be marked N/A`);
      if (reason.trim().length < 3) throw new SignRefused("a reason is needed");
      item.status = "not_applicable";
      item.note = reason;
      return { ...run, items: run.items.map((i) => ({ ...i })), pending_entry_id: null };
    }),

  completeChecklist: (runId) =>
    respond(() => {
      const run = editable(runId);
      const open = run.items.filter((i) => i.required && i.status === "open");
      if (open.length) throw new SignRefused(`required items still open: ${open.map((i) => i.item_id).join(", ")}`);
      run.status = "completed";
      return { ...run, pending_entry_id: null };
    }),

  abandonChecklist: (runId, _officerId, reason) =>
    respond(() => {
      const run = editable(runId);
      if (reason.trim().length < 3) throw new SignRefused("a reason is needed");
      run.status = "abandoned";
      return { ...run, pending_entry_id: null };
    }),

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

  getPendingEntries: () =>
    respond(() => queue().filter((e) => e.status === "pending" || e.status === "approved")),

  getSuggestedEvents: () => respond((): SuggestedEvent[] => DEMO_EVENTS.map(({ title: _title, ...ev }) => ev)),

  createQuickEntry: ({ quick_event, officer_id, request_id }) =>
    respond(() => {
      const known = quickRequests.get(request_id);
      const again = known && queue().find((e) => e.current.entry_id === known);
      if (again) return again;
      const ev = DEMO_EVENTS.find((e) => e.event_code === quick_event);
      if (!ev) throw new SignRefused(`No quick event ${quick_event}`);
      if (!ev.enabled) throw new SignRefused(ev.disabled_reason ?? "This quick event is disabled");
      const now = new Date();
      const snap = navSnapshot(now);
      const entry: QueuedEntry = {
        status: "pending",
        revision: 1,
        current: {
          entry_id: newRequestId(),
          vessel_imo: IMO,
          book: ev.book,
          entry_code: ev.entry_code!,
          title: ev.title!,
          occurred_at: now.toISOString(),
          fields: navFields(snap),
          remarks: "",
          author_id: officer_id,
          nmea_snapshot: snap,
          origin_ref: { kind: "quick_event" },
        },
      };
      quickRequests.set(request_id, entry.current.entry_id);
      queue().push(entry);
      return entry;
    }),

  getFormOptions: (book) =>
    respond((): FormOptions => {
      // Same fixed groups as core/pelorus_core/tank_groups.py: cargo tanks for CRB and ORB II, machinery tanks for ORB I.
      const cargo = ["1P", "1S", "2P", "2S", "3P", "3S", "4P", "4S", "5P", "5S", "6P", "6S", "Slop P", "Slop S"];
      const machinery = ["FW Tank 1", "FW Tank 2", "Tech FW Tank 1", "Tech FW Tank 2", "FO Tank 1", "FO Tank 2", "FO Tank 3", "FO Tank 4",
        "MGO Tank 1", "MGO Tank 2", "MGO Tank 3", "MGO Tank 4", "Sludge Tank", "Dirty Oil Tank", "Bilge Tank"];
      const options = book === "orb_part_i" ? machinery : book === "orb_part_ii" || book === "cargo_record" ? cargo : null;
      if (!options) return { fields: {}, hint: null };
      return { fields: { tanks: { source: "tanks" as const, options, multi: true, all_options: [], default: null, templates: [] } }, hint: null };
    }),
  getVoyage: () => respond(() => ({ plan: null, steps: [], next: null })),
  setVoyage: () =>
    respond(() => {
      throw new SignRefused("Demo data: the voyage plan is kept on the ship server.");
    }),

  getLogCodes: (book) => respond(() => DEMO_LOG_CODES.filter((c) => c.book === book)),

  createManualEntry: ({ book, entry_code, officer_id, request_id, occurred_at, fields, remarks }) =>
    respond(() => {
      const known = quickRequests.get(request_id);
      const again = known && queue().find((e) => e.current.entry_id === known);
      if (again) return again;
      const code = DEMO_LOG_CODES.find((c) => c.book === book && c.entry_code === entry_code);
      if (!code) throw new SignRefused(`No ${book} code ${entry_code}`);
      const now = new Date();
      const snap = navSnapshot(now);
      const values: Record<string, FieldValue> = {};
      for (const f of code.fields) {
        const typed = fields[f.name];
        if (typed !== undefined && typed !== null && typed !== "") {
          values[f.name] = { value: typed, unit: f.unit, source: "officer", source_ref: null };
        } else if (f.nmea) {
          const v = snap.status === "captured" ? ((snap[f.nmea as keyof NmeaSnapshot] as number | null | undefined) ?? null) : null;
          values[f.name] = {
            value: v,
            unit: f.unit,
            source: "nmea0183",
            source_ref: snap.status === "captured" ? `${f.nmea} @ ${snap.feed} ${snap.captured_at}` : `unavailable: ${snap.reason}`,
          };
        }
      }
      const entry: QueuedEntry = {
        status: "pending",
        revision: 1,
        current: {
          entry_id: newRequestId(),
          vessel_imo: IMO,
          book,
          entry_code,
          title: code.title,
          occurred_at: occurred_at ?? now.toISOString(),
          fields: values,
          remarks,
          author_id: officer_id,
          nmea_snapshot: snap,
          origin_ref: { kind: "manual" },
        },
      };
      quickRequests.set(request_id, entry.current.entry_id);
      queue().push(entry);
      return entry;
    }),
};
