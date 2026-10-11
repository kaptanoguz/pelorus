// Sample fleet for the Shore Dashboard preview. NOT ship data: invented
// vessels, officers and entries so the office screens are not empty before the
// first ship syncs. Every screen marks it as sample data. Read-only; nothing
// here touches the office server.

import {
  OfficeApiError,
  type Book,
  type CountersignOverdue,
  type CountersignState,
  type FleetApi,
  type FleetEntry,
  type FleetLogbook,
  type FleetOverview,
  type FleetPage,
  type FleetVessel,
  type Inspection,
  type InspectionEntry,
  type LogbookQuery,
  type MissingWatchAlert,
  type MissingWatchQuery,
  type TmsaReadiness,
  type UnreadOrder,
  type VesselOverview,
} from "./fleet";

export interface SampleVesselMeta {
  flag: string;
  type: string;
  route: string;
}

/** Fleet particulars that the office API does not carry yet; sample data only. */
export const SAMPLE_META: Record<string, SampleVesselMeta> = {
  "9420693": { flag: "Portugal", type: "Oil/chemical tanker", route: "Sines → Rotterdam" },
  "9000027": { flag: "Test vessel", type: "Test installation", route: "Port stay" },
  "9000039": { flag: "Test vessel", type: "Test installation", route: "Istanbul → Izmir" },
};

const HOUR = 3_600_000;
const DAY = 24 * HOUR;
const HASH = (seed: string) => {
  let h = 0x811c9dc5;
  const out: string[] = [];
  for (let i = 0; i < 8; i++) {
    for (const c of `${seed}:${i}`) h = Math.imul(h ^ c.charCodeAt(0), 0x01000193) >>> 0;
    out.push(h.toString(16).padStart(8, "0"));
  }
  return out.join("");
};

interface Ship {
  imo: string;
  name: string;
  /** Hours since the ship last synced. */
  syncAgeH: number;
  lat: number;
  lon: number;
  /** Degrees of longitude gained per hour under way. */
  dLon: number;
  dLat: number;
  course: number;
  sog: number;
  master: string;
  oow: string[];
  missing: Array<{ daysAgo: number; watch: string }>;
  overdue: Array<{ daysAgo: number; reason: CountersignOverdue["reason"] }>;
  unread: string[];
  headSeq: number;
}

const SHIPS: Ship[] = [
  {
    imo: "9420693", name: "Ada", syncAgeH: 0.2, lat: 38.62, lon: -10.1, dLat: 0.012, dLon: 0.016, course: 36, sog: 13.4,
    master: "Capt. R. Sezer", oow: ["C/O M. Demir", "2/O E. Altun", "3/O B. Kaya"],
    missing: [], overdue: [{ daysAgo: 2, reason: "not_countersigned" }], unread: [], headSeq: 4812,
  },
  {
    imo: "9000027", name: "Efe", syncAgeH: 31, lat: 36.12, lon: 14.52, dLat: 0, dLon: 0, course: 0, sog: 0,
    master: "Capt. A. Yilmaz", oow: ["C/O T. Aydin", "2/O S. Ozkan", "3/O K. Polat"],
    missing: [{ daysAgo: 2, watch: "20:00–24:00" }, { daysAgo: 1, watch: "04:00–08:00" }],
    overdue: [{ daysAgo: 3, reason: "unsigned_entries" }], unread: ["Master's standing orders"], headSeq: 1260,
  },
  {
    imo: "9000039", name: "Lady Ela", syncAgeH: 0.7, lat: 40.97, lon: 28.79, dLat: -0.004, dLon: -0.02, course: 258, sog: 11.2,
    master: "Capt. N. Korkmaz", oow: ["C/O H. Cetin", "2/O D. Arslan", "3/O U. Gunes"],
    missing: [], overdue: [], unread: [], headSeq: 2975,
  },
];

const iso = (ms: number) => new Date(ms).toISOString();
const ymd = (ms: number, offMin: number) => iso(ms + offMin * 60_000).slice(0, 10);
const startOfUtcDay = (ms: number) => Math.floor(ms / DAY) * DAY;

const ROTATION: Array<{ h: number; code: string; title: string; remarks: string }> = [
  { h: 0, code: "WATCH_HANDOVER", title: "Watch handover 20-24 to 00-04", remarks: "Lookout posted, steering gear checked." },
  { h: 2, code: "HOURLY_POSITION", title: "Hourly position", remarks: "" },
  { h: 4, code: "WATCH_HANDOVER", title: "Watch handover 00-04 to 04-08", remarks: "Traffic: two crossing fishing vessels, no action." },
  { h: 6, code: "HOURLY_POSITION", title: "Hourly position", remarks: "" },
  { h: 8, code: "WEATHER_OBS", title: "Weather observation", remarks: "Visibility good." },
  { h: 10, code: "HOURLY_POSITION", title: "Hourly position", remarks: "" },
  { h: 12, code: "NOON_POSITION", title: "Noon position", remarks: "Clocks unchanged." },
  { h: 14, code: "HOURLY_POSITION", title: "Hourly position", remarks: "" },
  { h: 16, code: "ENGINE_MOVEMENT", title: "Engine order: half ahead", remarks: "" },
  { h: 18, code: "HOURLY_POSITION", title: "Hourly position", remarks: "" },
];

function entriesForDay(ship: Ship, dayStart: number, now: number, book: Book, dayIdx: number): FleetEntry[] {
  if (book !== "deck" && book !== "engine") return [];
  const rows = book === "deck" ? ROTATION : ROTATION.filter((r) => r.h % 4 === 0).map((r) => ({
    ...r,
    code: r.h % 8 === 0 ? "ENGINE_ROUND" : "ENGINE_READINGS",
    title: r.h % 8 === 0 ? "Engine room round" : "Main engine readings",
    remarks: "",
  }));
  const out: FleetEntry[] = [];
  for (const r of rows) {
    const t = dayStart + r.h * HOUR;
    if (t > now - 20 * 60_000) continue;
    const hoursAgo = (now - t) / HOUR;
    const age = ship.sog ? hoursAgo : 0;
    const signed = hoursAgo > 14 || dayIdx > 0;
    const fields: FleetEntry["fields"] = ship.sog
      ? {
          course: { value: ship.course, unit: "deg", source: "nmea", source_ref: "GPRMC" },
          speed: { value: ship.sog, unit: "kn", source: "nmea", source_ref: "GPVTG" },
          ...(book === "engine" ? { rpm: { value: 92 + (r.h % 3), unit: "rpm", source: "officer", source_ref: null } } : {}),
        }
      : { course: { value: 0, unit: "deg", source: "officer", source_ref: null } };
    const status: FleetEntry["status"] = signed ? "signed" : r.h % 4 === 0 ? "approved" : "pending";
    const who = ship.oow[Math.floor(r.h / 4) % ship.oow.length] ?? "3/O Officer";
    out.push({
      entry_id: `${ship.imo}-${book}-${t}`,
      revision: 1,
      status,
      entry_code: r.code,
      title: r.title,
      occurred_at: iso(t),
      fields,
      remarks: r.remarks,
      latitude: Math.round((ship.lat - ship.dLat * age) * 1e4) / 1e4,
      longitude: Math.round((ship.lon - ship.dLon * age) * 1e4) / 1e4,
      nmea_status: "captured",
      signature: signed
        ? {
            signer_name: who.replace(/^[^ ]+ /, ""),
            signer_rank: who.startsWith("C/O") ? "chief_officer" : who.startsWith("2/O") ? "second_officer" : "third_officer",
            signed_at: iso(t + 15 * 60_000),
            sign_hash: HASH(`${ship.imo}${t}`),
          }
        : null,
      office_revisions: 0,
    });
  }
  return out;
}

function shipFor(id: string): Ship {
  const s = SHIPS.find((x) => x.imo === id);
  if (!s) throw new OfficeApiError("Unknown vessel", 404);
  return s;
}

export function createSampleFleetApi(now: Date = new Date()): FleetApi {
  const nowMs = now.getTime();
  const lastReceived = (s: Ship) => iso(nowMs - s.syncAgeH * HOUR);
  const vessel = (s: Ship): FleetVessel => ({
    vessel_id: s.imo,
    name: s.name,
    mirror_head: { sequence: s.headSeq, hash: HASH(s.imo) },
    last_received_at: lastReceived(s),
  });

  const missing = (s: Ship, q: MissingWatchQuery): MissingWatchAlert[] =>
    s.missing
      .map((m) => {
        const day = startOfUtcDay(nowMs) - m.daysAgo * DAY;
        const [a = 0, b = 0] = m.watch.split("–").map((x) => Number(x.slice(0, 2)));
        return {
          book: "deck" as Book,
          watch: m.watch,
          starts_at: iso(day + a * HOUR),
          ends_at: iso(day + b * HOUR),
          ship_date: ymd(day, q.utcOffsetMin),
          after_last_sync: false,
        };
      })
      .filter((m) => m.ship_date >= q.from && m.ship_date <= q.to);

  const overdue = (s: Ship): CountersignOverdue[] =>
    s.overdue.map((o) => {
      const day = startOfUtcDay(nowMs) - o.daysAgo * DAY;
      return {
        book: "deck" as Book,
        ship_date: ymd(day, 0),
        deadline: iso(day + 2 * DAY),
        reason: o.reason,
        unsigned_count: o.reason === "unsigned_entries" ? 3 : 0,
        entry_count: 10,
        after_last_sync: false,
      };
    });

  const unread = (s: Ship): UnreadOrder[] =>
    s.unread.map((title, i) => ({
      order_id: `${s.imo}-order-${i}`,
      kind: "master_standing" as const,
      title,
      valid_on: null,
      issued_by_name: s.master,
      issued_at: iso(nowMs - 9 * HOUR),
      due_at: iso(nowMs - 7 * HOUR),
      after_last_sync: false,
    }));

  const logbook = (q: LogbookQuery): FleetLogbook => {
    const s = shipFor(q.vesselId);
    const pages: FleetPage[] = [];
    const todayStart = startOfUtcDay(nowMs);
    for (let d = 0; d < 14; d++) {
      const dayStart = todayStart - d * DAY;
      const date = ymd(dayStart, 0);
      if (date < q.from || date > q.to) continue;
      const all = entriesForDay(s, dayStart, nowMs, q.book, d);
      if (all.length === 0) continue;
      const unsigned = all.filter((e) => e.status !== "signed");
      const state: CountersignState = d === 0 ? "none" : s.overdue.some((o) => o.daysAgo === d) ? "none" : "valid";
      pages.push({
        date,
        entries: q.signedOnly ? all.filter((e) => e.status === "signed") : all,
        unsigned_count: unsigned.length,
        countersign_state: state,
        countersignature:
          state === "valid"
            ? { master_name: s.master.replace("Capt. ", ""), master_rank: "master", signed_at: iso(dayStart + DAY + 2 * HOUR), sign_hash: HASH(`cs${s.imo}${date}`) }
            : null,
      });
    }
    return {
      vessel_id: s.imo,
      book_type: q.book,
      start: q.from,
      end: q.to,
      utc_offset_min: q.utcOffsetMin,
      signed_only: q.signedOnly,
      mirror_head: { sequence: s.headSeq, hash: HASH(s.imo) },
      last_received_at: lastReceived(s),
      pages: pages.filter((p) => p.entries.length > 0 || p.unsigned_count > 0),
    };
  };

  const notAvailable = (what: string) => new OfficeApiError(`${what} is not available for sample data`, 400);

  return {
    getVessels: async () => SHIPS.map(vessel),

    getOverview: async (zones) => {
      const vessels: VesselOverview[] = SHIPS.map((s) => {
        const mw = missing(s, { vesselId: s.imo, from: "0000-00-00", to: "9999-99-99", utcOffsetMin: zones[s.imo] ?? 0 }).length;
        const od = overdue(s).length;
        const uo = unread(s).length;
        return {
          ...vessel(s),
          utc_offset_min: zones[s.imo] ?? 0,
          sync_stale: s.syncAgeH > 24,
          missing_watches: mw,
          countersign_overdue: od,
          unread_orders: uo,
          not_synced_yet: s.syncAgeH > 24 ? 2 : 0,
          urgent: mw + od + uo,
        };
      });
      const o: FleetOverview = {
        generated_at: iso(nowMs),
        days: 7,
        grace_hours: 24,
        unread_after_min: 120,
        sync_stale_hours: 24,
        vessels,
      };
      return o;
    },

    getLogbook: async (q) => logbook(q),

    getMissingWatches: async (q) => {
      const s = shipFor(q.vesselId);
      return {
        vessel_id: s.imo,
        start: q.from,
        end: q.to,
        utc_offset_min: q.utcOffsetMin,
        mirror_head: { sequence: s.headSeq, hash: HASH(s.imo) },
        last_received_at: lastReceived(s),
        alerts: missing(s, q),
      };
    },

    getCountersignOverdue: async (q) => {
      const s = shipFor(q.vesselId);
      return {
        vessel_id: s.imo,
        start: q.from,
        end: q.to,
        utc_offset_min: q.utcOffsetMin,
        grace_hours: 24,
        last_received_at: lastReceived(s),
        alerts: overdue(s).filter((a) => a.ship_date >= q.from && a.ship_date <= q.to),
      };
    },

    getUnreadOrders: async (q) => {
      const s = shipFor(q.vesselId);
      return {
        vessel_id: s.imo,
        utc_offset_min: q.utcOffsetMin,
        unread_after_min: 120,
        last_received_at: lastReceived(s),
        alerts: unread(s),
      };
    },

    getInspection: async (q) => {
      const s = shipFor(q.vesselId);
      const log = logbook({ ...q, signedOnly: true });
      const pages = log.pages.map((p) => ({
        date: p.date,
        countersign_state: p.countersign_state,
        countersignature: p.countersignature ? { ...p.countersignature, signer_role: "master" } : null,
        unsigned_count: p.unsigned_count,
        entries: p.entries.map((e): InspectionEntry => ({
          entry_id: e.entry_id,
          status: e.status,
          revision: e.revision,
          entry_code: e.entry_code,
          title: e.title,
          occurred_at: e.occurred_at,
          fields: e.fields,
          remarks: e.remarks,
          latitude: e.latitude,
          longitude: e.longitude,
          nmea_status: e.nmea_status,
          created_by: "sample",
          created_by_name: e.signature?.signer_name ?? null,
          draft_source: "nmea",
          approved_by: "sample",
          approved_by_name: e.signature?.signer_name ?? null,
          late_entry_reason: null,
          signatures: e.signature
            ? [{
                revision: 1,
                signer_id: "sample",
                signer_name: e.signature.signer_name,
                signer_rank: e.signature.signer_rank,
                signer_role: "oow",
                signed_at: e.signature.signed_at,
                prev_sign_hash: null,
                sign_hash: e.signature.sign_hash,
                method: "pin",
              }]
            : [],
          signed_current_revision: true,
          corrections: 0,
          office_revisions: 0,
          trail: [],
        })),
      }));
      const entries = pages.reduce((n, p) => n + p.entries.length, 0);
      const ins: Inspection = {
        vessel_id: s.imo,
        vessel_name: s.name,
        book_type: q.book,
        start: q.from,
        end: q.to,
        utc_offset_min: q.utcOffsetMin,
        generated_at: iso(nowMs),
        read_only: true,
        chain: { ok: true, events: s.headSeq, head_sequence: s.headSeq, head_hash: HASH(s.imo), error: null, last_received_at: lastReceived(s) },
        totals: {
          pages: pages.length,
          signed_entries: entries,
          countersigned_pages: pages.filter((p) => p.countersign_state === "valid").length,
          countersign_not_valid_pages: 0,
          not_countersigned_pages: pages.filter((p) => p.countersign_state === "none").length,
          corrected_entries: 0,
          office_revisions: 0,
          awaiting_signature: pages.reduce((n, p) => n + p.unsigned_count, 0),
          dismissed_drafts: 0,
        },
        seals: null,
        pages,
      };
      return ins;
    },

    getPdf: async () => {
      throw notAvailable("PDF export");
    },

    getTmsaReadiness: async (q) => {
      const r: TmsaReadiness = {
        vessel_id: q.vesselId,
        start: q.from,
        end: q.to,
        utc_offset_min: q.utcOffsetMin,
        disclaimer: "Sample data. Evidence coverage (internal), not a TMSA assessment.",
        overall_pct: 62,
        last_received_at: lastReceived(shipFor(q.vesselId)),
        elements: [
          {
            number: 5,
            title: "Navigational safety",
            summary: "Sample: watch handovers and passage records with a signed entry.",
            rules: [
              { rule_id: "sample-handover", label: "Watch handover signed", scored: true, count: 18, met: true },
              { rule_id: "sample-voyage-plan", label: "Voyage plan on record", scored: true, count: 0, met: false },
            ],
            coverage_pct: 50,
            mapped_count: 18,
            manual_count: 0,
            latest: [],
          },
          {
            number: 10,
            title: "Environmental management",
            summary: "Sample: record book entries signed by the responsible officer.",
            rules: [{ rule_id: "sample-orb", label: "Oil Record Book entry signed", scored: true, count: 6, met: true }],
            coverage_pct: 100,
            mapped_count: 6,
            manual_count: 0,
            latest: [],
          },
        ],
      };
      return r;
    },
    getTmsaEvidence: async () => [],

    getCrew: async (vesselId) => {
      const s = shipFor(vesselId);
      return s.oow.map((n, i) => ({
        assignment_id: `${s.imo}-crew-${i}`,
        user_id: `sample-${i}`,
        name: n.replace(/^[^ ]+ /, ""),
        rank: i === 0 ? "chief_officer" : i === 1 ? "second_officer" : "third_officer",
        roles: ["oow"],
        created_at: iso(nowMs - 20 * DAY),
        status: "applied" as const,
        applied_at: iso(nowMs - 20 * DAY + HOUR),
        mail: "not_configured" as const,
        mail_error: null,
      }));
    },
    assignCrew: async () => {
      throw notAvailable("Crew assignment");
    },
  };
}
