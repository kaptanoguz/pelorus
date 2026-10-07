// The office server's read-only fleet routes (core/pelorus_core/fleet.py),
// behind the office token. Errors arrive as {"detail": {"error", "message"}}.

export type Book =
  | "deck"
  | "engine"
  | "orb_part_i"
  | "orb_part_ii"
  | "garbage"
  | "ballast_water"
  | "annex_vi"
  | "cargo_record"
  | "compass"
  | "radar"
  | "gmdss";

export const BOOKS: ReadonlyArray<{ id: Book; label: string }> = [
  { id: "deck", label: "Deck Log" },
  { id: "engine", label: "Engine Log" },
  { id: "orb_part_i", label: "Oil Record Book Part I" },
  { id: "orb_part_ii", label: "Oil Record Book Part II" },
  { id: "garbage", label: "Garbage Record Book" },
  { id: "ballast_water", label: "Ballast Water Record Book" },
  { id: "annex_vi", label: "Annex VI Record Book" },
  { id: "cargo_record", label: "Cargo Record Book" },
  { id: "compass", label: "Compass Observation Book" },
  { id: "radar", label: "Radar Log" },
  { id: "gmdss", label: "GMDSS Radio Log" },
];

export type EntryStatus = "pending" | "approved" | "signed" | "amended" | "dismissed";
export type CountersignState = "none" | "valid" | "stale" | "invalid";

export interface ChainHead {
  sequence: number;
  hash: string;
}

export interface FleetVessel {
  vessel_id: string;
  name: string;
  mirror_head: ChainHead;
  last_received_at: string | null;
}

export interface FieldValue {
  value: string | number | boolean | null;
  unit: string | null;
  source: string;
  source_ref: string | null;
}

export interface FleetEntry {
  entry_id: string;
  revision: number;
  status: EntryStatus;
  entry_code: string;
  title: string;
  occurred_at: string;
  fields: Record<string, FieldValue>;
  remarks: string;
  latitude: number | null;
  longitude: number | null;
  nmea_status: string;
  signature: { signer_name: string; signer_rank: string; signed_at: string; sign_hash: string } | null;
  office_revisions: number;
}

export interface Countersignature {
  master_name: string;
  master_rank: string;
  signed_at: string;
  sign_hash: string;
}

export interface FleetPage {
  date: string;
  entries: FleetEntry[];
  unsigned_count: number;
  countersign_state: CountersignState;
  countersignature: Countersignature | null;
}

export interface FleetLogbook {
  vessel_id: string;
  book_type: Book;
  start: string;
  end: string;
  utc_offset_min: number;
  signed_only: boolean;
  mirror_head: ChainHead;
  last_received_at: string | null;
  pages: FleetPage[];
}

export interface LogbookQuery {
  vesselId: string;
  book: Book;
  from: string; // YYYY-MM-DD, ship's date
  to: string;
  utcOffsetMin: number;
  signedOnly: boolean;
}

export interface MissingWatchAlert {
  book: Book;
  watch: string; // "04-08", ship's time
  starts_at: string;
  ends_at: string;
  ship_date: string; // YYYY-MM-DD, ship's date
  /** The watch ended after the last event the ship synced: the entry may only be unsynced. */
  after_last_sync: boolean;
}

export interface FleetMissingWatches {
  vessel_id: string;
  start: string;
  end: string;
  utc_offset_min: number;
  mirror_head: ChainHead;
  last_received_at: string | null;
  alerts: MissingWatchAlert[];
}

export interface MissingWatchQuery {
  vesselId: string;
  from: string; // YYYY-MM-DD, ship's date
  to: string;
  utcOffsetMin: number;
}

export interface CountersignOverdue {
  book: Book;
  ship_date: string; // YYYY-MM-DD, ship's date
  deadline: string;
  reason: "unsigned_entries" | "not_countersigned" | "stale" | "invalid";
  unsigned_count: number;
  entry_count: number;
  /** The deadline passed after the last event the ship synced: it may already be fixed on board. */
  after_last_sync: boolean;
}

export interface FleetCountersignOverdue {
  vessel_id: string;
  start: string;
  end: string;
  utc_offset_min: number;
  grace_hours: number;
  last_received_at: string | null;
  alerts: CountersignOverdue[];
}

export interface UnreadOrder {
  order_id: string;
  kind: "master_standing" | "night";
  title: string;
  valid_on: string | null;
  issued_by_name: string;
  issued_at: string;
  due_at: string;
  after_last_sync: boolean;
}

export interface FleetUnreadOrders {
  vessel_id: string;
  utc_offset_min: number;
  unread_after_min: number;
  last_received_at: string | null;
  alerts: UnreadOrder[];
}

export interface VesselOverview extends FleetVessel {
  utc_offset_min: number;
  sync_stale: boolean;
  missing_watches: number;
  countersign_overdue: number;
  unread_orders: number;
  not_synced_yet: number;
  urgent: number;
}

export interface FleetOverview {
  generated_at: string;
  days: number;
  grace_hours: number;
  unread_after_min: number;
  sync_stale_hours: number;
  vessels: VesselOverview[];
}

export interface FleetApi {
  getVessels(): Promise<FleetVessel[]>;
  /** Fleet-wide alert counts; `zones` maps IMO to the ship's UTC offset in minutes (default 0). */
  getOverview(zones: Record<string, number>): Promise<FleetOverview>;
  getCountersignOverdue(q: MissingWatchQuery): Promise<FleetCountersignOverdue>;
  getUnreadOrders(q: { vesselId: string; utcOffsetMin: number }): Promise<FleetUnreadOrders>;
  getLogbook(q: LogbookQuery): Promise<FleetLogbook>;
  getMissingWatches(q: MissingWatchQuery): Promise<FleetMissingWatches>;
}

export class OfficeApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

const TIMEOUT_MS = 15_000;

export function httpFleetApi(baseUrl: string, token: string, fetcher: typeof fetch = (...a) => fetch(...a)): FleetApi {
  const root = baseUrl.replace(/\/+$/, "");

  async function get<T>(path: string): Promise<T> {
    let res: Response;
    try {
      res = await fetcher(`${root}${path}`, {
        headers: { Authorization: `Bearer ${token}` },
        signal: AbortSignal.timeout(TIMEOUT_MS),
      });
    } catch {
      throw new OfficeApiError("Office server unreachable", 0);
    }
    const data: unknown = await res.json().catch(() => null);
    if (!res.ok) {
      const d = (data as { detail?: { message?: string } } | null)?.detail;
      throw new OfficeApiError(d?.message ?? `Office server answered ${res.status}`, res.status);
    }
    return data as T;
  }

  return {
    getVessels: () => get<FleetVessel[]>("/v1/fleet/vessels"),
    getOverview: (zones) => {
      const params = new URLSearchParams();
      for (const [imo, min] of Object.entries(zones)) params.append("vessel_tz", `${imo}:${min}`);
      return get<FleetOverview>(`/v1/fleet/overview?${params}`);
    },
    getCountersignOverdue: (q) => {
      const params = new URLSearchParams({ from: q.from, to: q.to, tz: String(q.utcOffsetMin) });
      return get<FleetCountersignOverdue>(
        `/v1/fleet/vessels/${encodeURIComponent(q.vesselId)}/countersign-overdue?${params}`,
      );
    },
    getUnreadOrders: (q) =>
      get<FleetUnreadOrders>(
        `/v1/fleet/vessels/${encodeURIComponent(q.vesselId)}/unread-orders?tz=${q.utcOffsetMin}`,
      ),
    getLogbook: (q) => {
      const params = new URLSearchParams({
        book_type: q.book,
        from: q.from,
        to: q.to,
        tz: String(q.utcOffsetMin),
        signed_only: String(q.signedOnly),
      });
      return get<FleetLogbook>(`/v1/fleet/vessels/${encodeURIComponent(q.vesselId)}/logbooks?${params}`);
    },
    getMissingWatches: (q) => {
      const params = new URLSearchParams({ from: q.from, to: q.to, tz: String(q.utcOffsetMin) });
      params.append("book", "deck");
      params.append("book", "engine");
      return get<FleetMissingWatches>(`/v1/fleet/vessels/${encodeURIComponent(q.vesselId)}/missing-watches?${params}`);
    },
  };
}
