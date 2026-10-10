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

export interface TrailItem {
  sequence: number;
  kind: "created" | "approved" | "dismissed" | "corrected" | "office_correction" | "signed" | string;
  recorded_at: string;
  origin: string;
  actor_id: string;
  actor_name: string | null;
  device_id: string;
  event_hash: string;
  detail: string;
}

export interface InspectionSignature {
  revision: number;
  signer_id: string;
  signer_name: string;
  signer_rank: string;
  signer_role: string | null;
  signed_at: string;
  prev_sign_hash: string | null;
  sign_hash: string;
  method: string;
}

export interface InspectionEntry {
  entry_id: string;
  status: EntryStatus;
  revision: number;
  entry_code: string;
  title: string;
  occurred_at: string;
  fields: Record<string, FieldValue>;
  remarks: string;
  latitude: number | null;
  longitude: number | null;
  nmea_status: string;
  created_by: string;
  created_by_name: string | null;
  draft_source: string;
  approved_by: string | null;
  approved_by_name: string | null;
  late_entry_reason: string | null;
  signatures: InspectionSignature[];
  signed_current_revision: boolean;
  corrections: number;
  office_revisions: number;
  trail: TrailItem[];
}

export interface InspectionPage {
  date: string;
  countersign_state: CountersignState;
  countersignature: (Countersignature & { signer_role?: string }) | null;
  unsigned_count: number;
  entries: InspectionEntry[];
}

export interface Inspection {
  vessel_id: string;
  vessel_name: string;
  book_type: Book;
  start: string;
  end: string;
  utc_offset_min: number;
  generated_at: string;
  read_only: boolean;
  chain: {
    ok: boolean;
    events: number;
    head_sequence: number;
    head_hash: string;
    error: string | null;
    last_received_at: string | null;
  };
  totals: {
    pages: number;
    signed_entries: number;
    countersigned_pages: number;
    countersign_not_valid_pages: number;
    not_countersigned_pages: number;
    corrected_entries: number;
    office_revisions: number;
    awaiting_signature: number;
    dismissed_drafts: number;
  } | null;
  seals: { pdf_pages: number; through_sequence: number; seals: string[] } | null;
  pages: InspectionPage[];
}

export interface PdfFile {
  blob: Blob;
  filename: string;
}

export interface PdfQuery {
  vesselId: string;
  /** A single book's PDF, or the inspection package (every book with signed entries) when null. */
  book: Book | null;
  from: string;
  to: string;
  utcOffsetMin: number;
}

export type AssignableRank =
  | "chief_officer"
  | "second_officer"
  | "third_officer"
  | "chief_engineer"
  | "second_engineer"
  | "third_engineer"
  | "fourth_engineer"
  | "electro_technical_officer"
  | "cadet"
  | "rating";

export type SigningRole = "oow" | "chief_engineer" | "duty_engineer";

export interface CrewAssignmentInput {
  user_id: string;
  name: string;
  rank: AssignableRank;
  roles: SigningRole[];
}

export interface CrewAssignment {
  assignment_id: string;
  user_id: string;
  name: string;
  rank: string;
  roles: string[];
  created_at: string;
  status: "waiting_for_ship" | "applied";
  applied_at: string | null;
  mail: "sent" | "failed" | "not_configured" | "no_address";
  mail_error: string | null;
}

export interface CrewAssignResult {
  assignment: CrewAssignment;
  /** Shown once; the office server keeps only its hash and the mail to the ship never carries it. */
  temporary_pin: string;
}

// --- TMSA evidence coverage (core/pelorus_core/tmsa_models.py, tmsa_router.py) ---

export interface TmsaEvidence {
  kind: "entry" | "order";
  ref_id: string;
  title: string;
  occurred_at: string;
  book: Book | null;
  entry_code: string | null;
  signed_by: string | null;
  /** `mapping`: a Pelorus rule matched the record. `manual`: an officer tagged it on board. */
  via: "mapping" | "manual";
  rule_id: string | null;
  rule_label: string | null;
  tag_id: string | null;
  tag_note: string | null;
  tagged_by_name: string | null;
}

export interface TmsaRuleStatus {
  rule_id: string;
  label: string;
  scored: boolean;
  count: number;
  met: boolean;
}

export interface TmsaElementReadiness {
  number: number;
  title: string;
  summary: string;
  rules: TmsaRuleStatus[];
  /** Scored rules with a signed record, percent; null when the element has no scored rule. */
  coverage_pct: number | null;
  mapped_count: number;
  manual_count: number;
  latest: TmsaEvidence[];
}

export interface TmsaReadiness {
  vessel_id: string;
  start: string;
  end: string;
  utc_offset_min: number;
  disclaimer: string;
  overall_pct: number | null;
  elements: TmsaElementReadiness[];
  last_received_at: string | null;
}

export interface TmsaQuery {
  vesselId: string;
  from: string;
  to: string;
  utcOffsetMin: number;
}

export interface FleetApi {
  getTmsaReadiness(q: TmsaQuery): Promise<TmsaReadiness>;
  getTmsaEvidence(q: TmsaQuery & { element: number }): Promise<TmsaEvidence[]>;
  getCrew(vesselId: string): Promise<CrewAssignment[]>;
  assignCrew(vesselId: string, body: CrewAssignmentInput): Promise<CrewAssignResult>;
  getInspection(q: LogbookQuery): Promise<Inspection>;
  /** The inspector PDF drawn by the office server from its mirror. */
  getPdf(q: PdfQuery): Promise<PdfFile>;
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
const PDF_TIMEOUT_MS = 120_000; // a month of a busy book is a long PDF

export function httpFleetApi(baseUrl: string, token: string, fetcher: typeof fetch = (...a) => fetch(...a)): FleetApi {
  const root = baseUrl.replace(/\/+$/, "");

  async function get<T>(path: string, body?: unknown): Promise<T> {
    let res: Response;
    try {
      res = await fetcher(`${root}${path}`, {
        method: body === undefined ? "GET" : "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          ...(body === undefined ? {} : { "Content-Type": "application/json" }),
        },
        body: body === undefined ? undefined : JSON.stringify(body),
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

  async function pdf(path: string, fallbackName: string): Promise<PdfFile> {
    let res: Response;
    try {
      res = await fetcher(`${root}${path}`, {
        headers: { Authorization: `Bearer ${token}` },
        signal: AbortSignal.timeout(PDF_TIMEOUT_MS),
      });
    } catch {
      throw new OfficeApiError("Office server unreachable", 0);
    }
    if (!res.ok) {
      const data: unknown = await res.json().catch(() => null);
      const d = (data as { detail?: { message?: string } } | null)?.detail;
      throw new OfficeApiError(d?.message ?? `Office server answered ${res.status}`, res.status);
    }
    const named = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") ?? "")?.[1];
    return { blob: await res.blob(), filename: named ?? fallbackName };
  }

  const period = (q: TmsaQuery) => new URLSearchParams({ from: q.from, to: q.to, tz: String(q.utcOffsetMin) });

  return {
    getTmsaReadiness: (q) =>
      get<TmsaReadiness>(`/v1/fleet/vessels/${encodeURIComponent(q.vesselId)}/tmsa-readiness?${period(q)}`),
    getTmsaEvidence: (q) =>
      get<TmsaEvidence[]>(
        `/v1/fleet/vessels/${encodeURIComponent(q.vesselId)}/tmsa/elements/${q.element}/evidence?${period(q)}`,
      ),
    getCrew: (vesselId) => get<CrewAssignment[]>(`/v1/fleet/vessels/${encodeURIComponent(vesselId)}/crew`),
    assignCrew: (vesselId, body) =>
      get<CrewAssignResult>(`/v1/fleet/vessels/${encodeURIComponent(vesselId)}/crew`, body),
    getInspection: (q) => {
      const params = new URLSearchParams({ book_type: q.book, from: q.from, to: q.to, tz: String(q.utcOffsetMin) });
      return get<Inspection>(`/v1/fleet/vessels/${encodeURIComponent(q.vesselId)}/inspection?${params}`);
    },
    getPdf: (q) => {
      const params = new URLSearchParams({ from: q.from, to: q.to, tz: String(q.utcOffsetMin) });
      const v = encodeURIComponent(q.vesselId);
      return q.book
        ? pdf(`/v1/fleet/vessels/${v}/reports/${q.book}.pdf?${params}`, `${q.vesselId}-${q.book}.pdf`)
        : pdf(`/v1/fleet/vessels/${v}/inspection/package.pdf?${params}`, `${q.vesselId}-inspection.pdf`);
    },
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
