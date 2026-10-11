// Shapes the bridge UI reads. They mirror the Python models in
// core/pelorus_core (models.py, projection.py, checklist.py) and the JSON
// Schemas in core/schemas; field names are kept identical so a future ship
// API can return the core models as they are.

/** core: models.Book */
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

/** core: models.SourceKind. Shown next to every value. */
export type SourceKind = "officer" | "checklist" | "quick_event" | "nmea0183" | "nmea2000" | "signalk" | "voice_note" | "constant";

export type Scalar = boolean | number | string | null;

/** core: models.Rank */
export type Rank =
  | "master"
  | "chief_officer"
  | "second_officer"
  | "third_officer"
  | "chief_engineer"
  | "second_engineer"
  | "third_engineer"
  | "fourth_engineer"
  | "electro_technical_officer"
  | "cadet"
  | "rating"
  | "office_staff";

/** core: models.Officer */
export interface Officer {
  officer_id: string;
  name: string;
  rank: Rank;
}

/** core: models.FieldValue */
export interface FieldValue {
  value: Scalar;
  unit?: string | null;
  source: SourceKind;
  source_ref?: string | null;
}

/** core: models.NmeaSnapshot.status */
export type NmeaStatus = "captured" | "no_feed" | "no_fix" | "invalid_checksum" | "unavailable";

/**
 * core: models.NmeaSnapshot. When status is not "captured" the navigation
 * values are null and `reason` says why; the UI never shows an old value.
 */
export interface NmeaSnapshot {
  status: NmeaStatus;
  captured_at?: string | null;
  gps_utc?: string | null;
  system_clock_offset_s?: number | null;
  offset_measured_at?: string | null;
  feed?: string | null;
  reason?: string | null;
  latitude?: number | null;
  longitude?: number | null;
  cog_deg?: number | null;
  sog_kn?: number | null;
  heading_deg?: number | null;
  wind_dir_true_deg?: number | null;
  wind_speed_kn?: number | null;
  depth_m?: number | null;
  engine_hours?: number | null;
}

/** core: models.OriginRef */
export interface OriginRef {
  kind: "checklist_item" | "checklist_completion" | "quick_event" | "voice_note" | "manual";
  checklist_run_id?: string | null;
  checklist_template_id?: string | null;
  checklist_item_id?: string | null;
}

/** core: models.LogEntry */
export interface LogEntry {
  entry_id: string;
  vessel_imo: string;
  book: Book;
  entry_code: string;
  title: string;
  occurred_at: string;
  fields: Record<string, FieldValue>;
  remarks: string;
  author_id: string;
  nmea_snapshot: NmeaSnapshot;
  origin_ref: OriginRef;
}

/** core: projection.EntryStatus */
export type EntryStatus = "pending" | "approved" | "signed" | "amended" | "dismissed";

/** The slice of core projection.EntryState the queue needs. */
export interface QueuedEntry {
  /** Only on the answer to a manual entry: the rule check made while the line was written. */
  validation?: ValidationReport | null;
  status: EntryStatus;
  revision: number;
  current: LogEntry;
  approved_by?: string | null;
  /** Why a line older than the last approved one was approved anyway (core LogApproved.late_entry_reason). */
  late_entry_reason?: string | null;
  dismissed_by?: string | null;
  dismissed_reason?: string | null;
  /** Rejected with "Send back": who, and why (core projection.EntryState). Cleared by the next approval. */
  sent_back_by?: string | null;
  sent_back_reason?: string | null;
}

/** core: validation.ValidationIssue. An error blocks approval and signature; a warning needs a written reason. */
export interface ValidationIssue {
  severity: "error" | "warning";
  code:
    | "chronology"
    | "future_time"
    | "missing_item"
    | "linked_items"
    | "negative_quantity"
    | "exceeds"
    | "invalid_value"
    | "unknown_code"
    | "unknown_field"
    | "operation_rule";
  message: string;
  field?: string | null;
  item?: string | null;
}

/** core: validation.ValidationReport, from POST /v1/entries/{id}/validate. */
export interface ValidationReport {
  entry_id: string;
  revision: number;
  book: Book;
  entry_code: string;
  issues: ValidationIssue[];
  late_entry_reason?: string | null;
}

/** core: models.SignerRole. The capacity an officer signs in. */
export type SignerRole = "master" | "oow" | "chief_engineer" | "duty_engineer";

/** core: auth.crew.CrewMember, as GET /v1/auth/crew returns it. Never carries the PIN hash. */
export interface CrewMember {
  user_id: string;
  name: string;
  rank: Rank;
  roles: SignerRole[];
  active: boolean;
}

/** core: auth.api.SigningPolicy. Which role may sign which book. */
export interface SigningPolicy {
  role_ranks: Partial<Record<SignerRole, Rank[]>>;
  book_roles: Partial<Record<Book, SignerRole[]>>;
}

/**
 * POST /v1/entries/{entry_id}/sign. The PIN goes to the ship server, which
 * checks it and the signer's role (RBAC). `revision` is the one the officer
 * read; if the entry has moved on, nothing is signed (409 stale_revision).
 */
export interface SignRequest {
  entry_id: string;
  revision: number;
  signer_id: string;
  pin: string;
  role?: SignerRole;
}

/** core: countersign.PageEntry. One entry on a book page, at its current revision. */
export interface PageEntry {
  entry_id: string;
  revision: number;
  status: EntryStatus;
  entry_code: string;
  title: string;
  occurred_at: string;
  /** The officer's signature on this revision; null while unsigned. */
  sign_hash?: string | null;
}

/**
 * core: events.PageCountersigned. The countersignature of one page, PIN checked on board:
 * the master's, or on the engine log the chief engineer's (`signer_role`). `master_*` name whoever countersigned.
 */
export interface PageCountersignature {
  book_type: Book;
  /** Ship's date, YYYY-MM-DD. */
  date: string;
  utc_offset_min: number;
  master_id: string;
  master_name: string;
  master_rank: Rank;
  signer_role: "master" | "chief_engineer";
  signed_at: string;
  entries: { entry_id: string; revision: number; sign_hash: string }[];
  prev_sign_hash: string | null;
  sign_hash: string;
  method: "pin+sha256-chain";
}

/**
 * core: countersign.PageStatus, GET /v1/logbooks/{book}/pages/{date}?tz=.
 * A page is one book's entries on one day in ship's time. `stale`: the
 * latest countersignature no longer matches the page (a correction came after it).
 */
export interface LogbookPage {
  book_type: Book;
  date: string;
  utc_offset_min: number;
  entries: PageEntry[];
  unsigned: string[];
  countersignatures: PageCountersignature[];
  countersigned: boolean;
  stale: boolean;
  can_countersign: boolean;
}

/**
 * POST /v1/logbooks/countersign. `entries` are the entries and revisions the
 * master saw; if the page has changed since, nothing is written (409 stale_page).
 */
export interface CountersignRequest {
  book_type: Book;
  date: string;
  utc_offset_min: number;
  master_id: string;
  pin: string;
  entries: { entry_id: string; revision: number }[];
}

/** core: checklist.RunStatus / ItemStatus */
export type RunStatus = "in_progress" | "completed" | "abandoned";
export type ItemStatus = "open" | "done" | "not_applicable";

/** A checklist assigned to the current watch. Template fields from core: checklist.ChecklistTemplate. */
export interface AssignedChecklist {
  template_id: string;
  version: number;
  title: string;
  due_at: string | null;
  run: {
    run_id: string;
    status: RunStatus;
    items: Record<string, ItemStatus>;
  } | null;
  item_count: number;
  /** Display tags, from the template. */
  category: string;
  priority: "high" | "medium" | "low";
  description: string;
  /** When the form is used: any time, at sea, at anchor or in port. */
  scope: ChecklistScope;
}

export type ChecklistScope = "any" | "sea" | "anchor" | "port";

/** core: checklist_api.RunView. One run with the item texts; `pending_entry_id` is the draft the last step opened. */
export interface ChecklistRun {
  run_id: string;
  template_id: string;
  version: number;
  title: string;
  status: RunStatus;
  started_by: string;
  started_at: string;
  items: ChecklistRunItem[];
  pending_entry_id: string | null;
  category?: string;
  description?: string;
  scope?: ChecklistScope;
  /** The note printed at the foot of the company form. */
  form_note?: string;
  /** The Master verifies the form (page countersign). */
  master_verifies?: boolean;
}

/** check: done / not applicable. The others carry an answer (yes or no, a number, a choice, text). */
export type ChecklistItemKind = "check" | "yes_no" | "text" | "number" | "choice";

export interface ChecklistRunItem {
  item_id: string;
  text: string;
  required: boolean;
  /** Completing it opens a pending log entry; the note becomes its text. */
  is_log_trigger: boolean;
  status: ItemStatus;
  /** The remark of a ticked item, or the reason an item is not applicable. */
  note: string;
  /** Heading of the group on the company form. */
  section?: string;
  kind?: ChecklistItemKind;
  unit?: string | null;
  choices?: string[];
  hint?: string;
  answer?: string;
}

/**
 * Ship-to-office sync, as seen from the ship (core: sync.ship.ShipSync).
 * "halted" is ChainDiverged: sync stopped for manual inspection.
 */
export interface SyncStatus {
  state: "online" | "offline" | "halted";
  last_success_at: string | null;
  unsent_events: number;
  detail: string | null;
}

export interface Vessel {
  name: string;
  imo: string;
  /** Flag state, ISO 3166 alpha-3. */
  flag: string;
  vessel_type: string;
  /** Ship's time zone set by the master, in minutes east of UTC. Not the PC's time zone. */
  ship_time_offset_min: number;
  call_sign?: string;
  port_of_registry?: string;
  mmsi?: string;
}

/** The vessel profile the master edits (GET/PUT /v1/vessel). The IMO number is the chain's identity and is not editable. */
export interface VesselProfile {
  name: string;
  flag: string;
  vessel_type: string;
  call_sign: string;
  port_of_registry: string;
  mmsi: string;
  ship_time_offset_min: number;
  imo: string;
  updated_at?: string | null;
  updated_by?: string | null;
}

export type VesselProfileRequest = Omit<VesselProfile, "imo" | "updated_at" | "updated_by"> & { officer_id: string; pin: string };

/** The NMEA feed setting and what it is delivering (GET/PUT /v1/nmea). */
export type NmeaKind = "udp" | "tcp" | "signalk" | "signalk_ws" | "serial";

export interface NmeaConfig {
  enabled: boolean;
  kind: NmeaKind;
  host: string;
  port: number;
  device: string;
  baud: number;
}

export interface NmeaFeedStatus {
  state: "off" | "waiting" | "receiving" | "silent";
  nav_status: string;
  reason?: string | null;
  feed?: string | null;
  last_line_at?: string | null;
  lines: number;
  used: number;
  rejected: number;
  last_error?: string | null;
  source_error?: string | null;
}

export interface NmeaOverride {
  active: boolean;
  by?: string | null;
  at?: string | null;
}

export interface NmeaTestResult {
  ok: boolean;
  lines: number;
  used: number;
  rejected: number;
  nav_status: string;
  sample: string[];
  error?: string | null;
  seconds: number;
}

export interface NmeaView {
  config: NmeaConfig;
  override: NmeaOverride;
  from_environment: boolean;
  status: NmeaFeedStatus;
  recent: { at: string; text: string }[];
  updated_at?: string | null;
  updated_by?: string | null;
}

export type NmeaSaveRequest = NmeaConfig & { officer_id: string; pin: string };

/** A position, course and speed typed by an officer when no NMEA feed is connected. */
export interface ManualFixInput {
  latitude: number;
  longitude: number;
  cog_deg: number | null;
  sog_kn: number | null;
  heading_deg: number | null;
}

export interface ManualFix extends ManualFixInput {
  entered_at: string;
  officer_id: string;
  officer_name: string;
}

export interface ManualFixView {
  fix: ManualFix | null;
  max_age_min: number;
}

export interface ReportRequest {
  book: Book;
  from: string;
  to: string;
  tz: number;
  officer_id: string;
  pin: string;
}

/** Everything the top status bar shows, in one poll. */
export interface BridgeStatus {
  vessel: Vessel;
  /** Officer logged in on this bridge station. */
  officer_on_watch: Officer | null;
  nav: NmeaSnapshot;
  sync: SyncStatus;
}

/**
 * A quick event button (right panel), core quick_events.QuickEventView from
 * GET /v1/quick-events. Pressing one opens a pending draft, never a signed
 * entry. `entry_code` is a Pelorus deck log code (e.g. POB), not an IMO code.
 */
export interface SuggestedEvent {
  event_code: string;
  label: string;
  book: Book;
  reason: string;
  entry_code: string | null;
  /** False: shown but opens nothing; `disabled_reason` says why. */
  enabled: boolean;
  disabled_reason: string | null;
  /** Set: the button opens the manual entry form for this deck log code instead of a draft (bunkering, drills). */
  opens_form?: string | null;
}

/**
 * POST /v1/entries. `request_id` is the idempotency key: one per press,
 * reused only to retry that press, so a double press never opens two drafts.
 */
export interface QuickEntryRequest {
  quick_event: string;
  officer_id: string;
  request_id: string;
}

/** Every book has a manual entry form: deck, engine, compass, radar and GMDSS from the Pelorus table, the MARPOL books from MARPOL_CODES. */
export type FormBook = Book;

/** core: marpol.template.FieldKind */
export type LogFieldKind = "quantity" | "number" | "text" | "choice" | "time" | "flag" | "location" | "position";

/** core: manual_entry.LogFieldView. One field of the form. */
export interface LogField {
  name: string;
  label: string;
  kind: LogFieldKind;
  unit: string | null;
  choices: string[];
  /** Mandatory before approval; a draft may still be opened without it. */
  required: boolean;
  minimum: number | null;
  maximum: number | null;
  /** Filled by the ship server from this NMEA value when left empty. */
  nmea: string | null;
  /** The book's item the value prints under, e.g. "26.2" (record books). */
  item?: string | null;
}

/** core: manual_entry.LogCodeView, from GET /v1/log-codes?book=. A Pelorus code, not an IMO code. */
export interface LogCode {
  book: FormBook;
  entry_code: string;
  title: string;
  source: string;
  remarks_required: boolean;
  fields: LogField[];
  /** The book's "Code (letter)" and "Item (number)" columns, e.g. "H" and "26". */
  code?: string | null;
  item?: string | null;
  /** Roles that may enter this line when narrower than who keeps the book; empty or missing: whoever keeps the book. */
  author_roles?: SignerRole[];
}

/**
 * POST /v1/entries/manual. Opens a PENDING draft. `request_id` is the
 * idempotency key: one per submit, reused only to retry that submit.
 * Fields left out that name an NMEA value are filled by the ship server.
 */
export interface ManualEntryRequest {
  book: FormBook;
  entry_code: string;
  officer_id: string;
  request_id: string;
  /** ISO 8601 with offset; the ship server uses now when left out. */
  occurred_at?: string;
  fields: Record<string, Scalar>;
  remarks: string;
}

/** A line in the recent activity feed: what happened on board, newest first. */
export interface ActivityItem {
  id: string;
  at: string;
  text: string;
  /** Tag shown on the right, e.g. DECK, NAVIGATION, SYSTEM. */
  tag: string;
  tone: "ok" | "caution" | "alarm";
  /** The log entry or order the line is about, when an officer can tag it as TMSA evidence. */
  target_kind?: TmsaTarget | null;
  target_id?: string | null;
}

/** core: events.TmsaTagTarget. */
export type TmsaTarget = "entry" | "order";

/** core: tmsa_models.TmsaElement (OCIMF TMSA 3 element titles, Pelorus's own summaries). */
export interface TmsaElement {
  number: number;
  title: string;
  summary: string;
}

/** core: tmsa_router.Tag. A tag is its own event; the tagged record is not touched. */
export interface TmsaTag {
  tag_id: string;
  target_kind: TmsaTarget;
  target_id: string;
  element: number;
  element_title: string;
  note: string;
  tagged_by_name: string;
  tagged_at: string;
}

export interface TmsaTagRequest {
  target_kind: TmsaTarget;
  target_id: string;
  element: number;
  note: string;
  /** Idempotency key: a retry of the same press cannot tag twice. */
  tag_id: string;
  officer_id: string;
  pin: string;
}

/** A free-text operational note (master's or OOW's), not a log entry. */
export interface OperationalNote {
  id: string;
  title: string;
  at: string;
  text: string;
}

/** core: events.OrderKind. */
export type OrderKind = "master_standing" | "night";

/** core: events.OrderIssued, as GET /v1/orders returns it. The text never changes; a new text is a new order. */
export interface IssuedOrder {
  order_id: string;
  kind: OrderKind;
  title: string;
  text: string;
  /** Night orders: the ship's date (YYYY-MM-DD) the night starts. */
  valid_on: string | null;
  supersedes: string | null;
  issued_by: string;
  issued_by_name: string;
  issued_by_rank: Rank;
  issued_at: string;
  sign_hash: string;
}

/** core: orders.Acknowledgement. One officer's signed "read". */
export interface OrderAcknowledgement {
  officer_id: string;
  officer_name: string;
  acknowledged_at: string;
  sign_hash: string;
}

/** core: orders.PendingReader. An active officer of the watch who has not signed the order. */
export interface OrderPendingReader {
  officer_id: string;
  officer_name: string;
}

/** core: orders.OrderStatus. */
export interface OrderStatus {
  order: IssuedOrder;
  /** Set when a newer order replaced this one; officers read the new one. */
  superseded_by: string | null;
  acknowledgements: OrderAcknowledgement[];
  pending: OrderPendingReader[];
  fully_acknowledged: boolean;
}

/** POST /v1/orders/{order_id}/acknowledge. The PIN goes to the ship server, which checks it and the OOW role. */
export interface AcknowledgeOrderRequest {
  order_id: string;
  officer_id: string;
  pin: string;
}

/** GET /v1/license (core license_api.py). `writable` false = the ship server runs read-only: new records and signatures answer 403 license_read_only. */
export interface LicenseStatus {
  state: "active" | "expiring" | "grace" | "read_only" | "bypass";
  writable: boolean;
  reason: string | null;
  message: string;
  expires_at: string | null;
  grace_ends_at: string | null;
  days_left: number | null;
  clock_rollback: boolean;
}

/** core: tank_soundings (GET /v1/tank-soundings). Volumes in m3; the thresholds are the ship's own. */
export type TankProduct = "hfo" | "mdo" | "diesel_oil" | "fresh_water" | "ballast";
export type SoundingReason = "daily" | "bunker" | "transfer" | "other";
export type RobLevel = "ok" | "low" | "critical" | "unknown";

export interface TankReading {
  reading_id: string;
  measured_at: string;
  sounding_cm: number | null;
  rob_m3: number;
  rob_t: number | null;
  source: "table" | "entered";
  reason: SoundingReason;
  note: string | null;
  recorded_by_name: string;
  recorded_by_rank: string;
  supersedes: string | null;
  superseded_by: string | null;
}

export interface TankStatus {
  tank_id: string;
  name: string;
  product: TankProduct;
  capacity_m3: number;
  has_sounding_table: boolean;
  density_t_m3: number | null;
  latest: TankReading | null;
  previous: TankReading | null;
  /** Latest against the previous reading; `change_m3` is negative when the tank went down. */
  change: { since_hours: number; change_m3: number; consumed_m3: number; gained_m3: number } | null;
  fill_percent: number | null;
  level: RobLevel;
  age_hours: number | null;
}

export interface ProductTotal {
  product: TankProduct;
  rob_m3: number;
  rob_t: number | null;
  capacity_m3: number;
  tanks_without_reading: number;
  level: RobLevel;
}

export interface RobAlert {
  code: "critical_low" | "low" | "unexplained_gain" | "stale_reading";
  severity: "warning" | "critical";
  tank_id: string | null;
  product: TankProduct | null;
  message: string;
}

export interface RobOverview {
  tanks: TankStatus[];
  products: ProductTotal[];
  alerts: RobAlert[];
}

/** POST /v1/tank-soundings: the sounding (when the tank has a table) or the volume, not both. */
export interface TankSoundingRequest {
  officer_id: string;
  tank_id: string;
  sounding_cm?: number;
  rob_m3?: number;
  reason: SoundingReason;
  note?: string;
  supersedes?: string;
}

/** POST /v1/orders. The master's PIN is checked on the ship server; `supersedes` replaces an earlier order of the same kind. */
export interface IssueOrderRequest {
  kind: OrderKind;
  title: string;
  text: string;
  master_id: string;
  pin: string;
  /** Night orders: the ship's date (YYYY-MM-DD) the night starts. */
  valid_on?: string;
  supersedes?: string;
  /** Idempotency key: a retry of the same press returns 409 order_exists, never a second order. */
  order_id: string;
}

/** PATCH /v1/entries/{id}/fields/{name}: a draft value read off the instrument when the NMEA feed gave none. */
export interface SensorFieldRequest {
  entry_id: string;
  field: string;
  revision: number;
  officer_id: string;
  value: number;
}

/** GET /v1/form-options: a pick list for one field of a manual entry form (core form_options.py). */
export interface FieldOptions {
  source: "ports" | "tanks" | "crew" | "choices" | "checklists";
  options: string[];
  /** Several values may be picked; they are sent joined by ", ". */
  multi: boolean;
  /** Wider list for "not in the plan" (the cargo form only). */
  all_options: string[];
  default: string | null;
  /** Checklist templates a "checklists" field cites, the one that fits the ship first. */
  templates?: string[];
}

export interface FormOptions {
  fields: Record<string, FieldOptions>;
  hint: string | null;
}

/** core: events.VoyagePort. */
export interface VoyagePort {
  name: string;
  purposes: ("load" | "discharge" | "bunker" | "other")[];
  /** Typed per port (arrival, departure); nothing is computed. Plans written before these existed have none. */
  eta_at?: string | null;
  etd_at?: string | null;
}

export interface VoyageStep {
  port: string;
  purpose: VoyagePort["purposes"][number];
  direction: string | null;
  status: "pending" | "in_progress" | "done";
  eta_at?: string | null;
  etd_at?: string | null;
}

/** GET /v1/voyage: the plan, its steps and the first one not done. */
export interface Voyage {
  plan: {
    voyage_no: string | null;
    ports: VoyagePort[];
    planned_by_name: string;
    planned_at: string;
    /** Typed by the officer; nothing is computed. Plans written before these existed have none. */
    departure_at?: string | null;
    eta_at?: string | null;
    distance_nm?: number | null;
  } | null;
  steps: VoyageStep[];
  next: VoyageStep | null;
}

/** PUT /v1/voyage. */
export interface VoyagePlanRequest {
  officer_id: string;
  voyage_no: string | null;
  ports: VoyagePort[];
  departure_at?: string | null;
  eta_at?: string | null;
  distance_nm?: number | null;
}

/** core: update_api.UpdateView. What the updater service last found or did. */
export interface UpdateStatus {
  /** The version running now. */
  version: string;
  state:
    | "idle"
    | "up_to_date"
    | "available"
    | "applying"
    | "done"
    | "failed"
    | "rolled_back"
    | "check_failed"
    | "unavailable";
  available: { version: string; released_at: string; notes: string; blocked: string | null } | null;
  phase: string | null;
  target: string | null;
  error: string | null;
  message: string | null;
  checked_at: string | null;
  configured: boolean;
}

export interface InstallUpdateRequest {
  officer_id: string;
  pin: string;
}

// --- To-do reminders and the engine statusboard (GET /v1/todos, /v1/statusboard) ---------------------------

/** What tapping a to-do does. It only ever opens a PENDING draft or a screen; nothing is signed by a tap. */
export interface TodoAction {
  kind: "quick_event" | "form" | "view";
  quick_event: string | null;
  book: Book | null;
  entry_code: string | null;
  defaults: Record<string, string>;
  view: string | null;
}

export type TodoState = "upcoming" | "due" | "overdue" | "done";

export interface TodoItem {
  todo_id: string;
  rule_id: string | null;
  label: string;
  detail: string;
  state: TodoState;
  due_at: string;
  done_at: string | null;
  source: "schedule" | "voyage" | "tanks";
  book: Book | null;
  action: TodoAction;
}

export interface TodoList {
  generated_at: string;
  ship_time_offset_min: number;
  items: TodoItem[];
}

export interface ReminderRule {
  rule_id: string;
  label: string;
  detail: string;
  enabled: boolean;
  times: string[];
  every_hours: number | null;
  lead_min: number;
  grace_min: number;
}

export interface TodoSchedule {
  rules: ReminderRule[];
  customised: boolean;
  updated_at: string | null;
  updated_by: string | null;
}

/** PUT /v1/todos/schedule. The master's PIN is checked on the ship server. */
export interface TodoScheduleRequest {
  officer_id: string;
  pin: string;
  rules: { rule_id: string; enabled: boolean; times?: string[]; every_hours?: number | null }[];
}

export interface EngineHours {
  unit: string;
  hours: number;
  recorded_at: string;
  entry_id: string;
  entry_state: "pending" | "approved" | "signed" | "amended";
  delta_h: number | null;
  over_h: number | null;
  per_24h: number | null;
}

export interface FuelProduct {
  product: TankProduct;
  tanks: { tank_id: string; name: string; consumed_m3: number; consumed_t: number | null; since_hours: number }[];
  per_24h_m3: number;
  per_24h_t: number | null;
}

export interface TankLevel {
  tank_id: string;
  name: string;
  product: TankProduct;
  fill_percent: number | null;
  rob_m3: number | null;
  capacity_m3: number;
  level: RobLevel;
  age_hours: number | null;
}

export interface Statusboard {
  generated_at: string;
  running_hours: EngineHours[];
  fuel: FuelProduct[];
  fuel_note: string | null;
  tanks: TankLevel[];
  alerts: string[];
}

// --- Smart hub and live carbon wallet (GET /v1/hub, /v1/emissions/live-wallet) ------------------------------

export interface HubSuggestion {
  suggestion_id: string;
  title: string;
  reason: string;
  emphasis: "primary" | "normal";
  action: TodoAction;
}

export interface HubView {
  /** The newest vessel status line in the deck log, or null when none was entered. */
  status: string | null;
  status_at: string | null;
  place: string | null;
  bunkering_open: boolean;
  suggestions: HubSuggestion[];
}

export type WalletLevel = "no_quota" | "no_data" | "ok" | "warn" | "over";

export interface CarbonWallet {
  label: string;
  basis: string;
  generated_at: string;
  quota_t_co2_per_day: number | null;
  used_t_co2_24h: number | null;
  percent: number | null;
  remaining_t_co2: number | null;
  level: WalletLevel;
  products: { product: TankProduct; fuel_t_per_24h: number; cf: number; co2_t_per_24h: number }[];
  notes: string[];
  quota_set_by: string | null;
  quota_set_at: string | null;
}

/** PUT /v1/emissions/quota. The master's PIN is checked on the ship server; null clears the budget. */
export interface CarbonQuotaRequest {
  officer_id: string;
  pin: string;
  daily_quota_t_co2: number | null;
}
