import type {
  AcknowledgeOrderRequest,
  ActivityItem,
  AssignedChecklist,
  BridgeStatus,
  ChecklistRun,
  Book,
  CountersignRequest,
  CrewMember,
  InstallUpdateRequest,
  UpdateStatus,
  FormBook,
  FormOptions,
  Voyage,
  VoyagePlanRequest,
  IssueOrderRequest,
  SensorFieldRequest,
  LicenseStatus,
  RobOverview,
  CarbonQuotaRequest,
  CarbonWallet,
  HubView,
  Statusboard,
  TodoList,
  TodoSchedule,
  TodoScheduleRequest,
  TankSoundingRequest,
  TankStatus,
  LogCode,
  LogbookPage,
  ManualEntryRequest,
  OperationalNote,
  OrderStatus,
  TmsaElement,
  TmsaTag,
  TmsaTagRequest,
  QueuedEntry,
  QuickEntryRequest,
  SignRequest,
  SigningPolicy,
  SuggestedEvent,
  ValidationIssue,
  ValidationReport,
  NmeaSaveRequest,
  NmeaTestResult,
  NmeaView,
  VesselProfile,
  VesselProfileRequest,
  ManualFixInput,
  ManualFixView,
  ReportRequest,
} from "./types";

/**
 * What the bridge UI needs from the ship server.
 *
 * Everything below comes from the ship server (core/pelorus_core/main.py)
 * through ./http.ts when VITE_SHIP_API_URL is set, status, activity and notes
 * included. Without it the whole interface is the demo layer (./mock.ts).
 * Components only ever see this interface through the hooks in ./queries.ts.
 */
/** The master's PIN, as the crew routes want it. */
export interface MasterAuth {
  master_id: string;
  master_pin: string;
}

export interface EnrolMemberRequest extends MasterAuth {
  member: CrewMember;
  pin: string;
}

export interface MemberActiveRequest extends MasterAuth {
  user_id: string;
  active: boolean;
}

export interface ResetPinRequest extends MasterAuth {
  user_id: string;
  new_pin: string;
}

/** What the ship server answers to a sign-in with a crew member's PIN (core auth/session.py). */
export interface LoginResult {
  token: string;
  member: CrewMember;
  pin_change_required: boolean;
  idle_timeout_min: number;
}

export interface BridgeApi {
  /** True when the entry queue is demo data. Signing is then refused: it is never checked in the browser. */
  readonly isDemo: boolean;
  getStatus(): Promise<BridgeStatus>;
  getAssignedChecklists(): Promise<AssignedChecklist[]>;
  /** Start the checklist, or get the run already open for it. */
  startChecklist(templateId: string, officerId: string): Promise<ChecklistRun>;
  getChecklistRun(runId: string): Promise<ChecklistRun>;
  /** Tick an item. A trigger item opens a PENDING log entry (`pending_entry_id`); `note` is its text. */
  /** `answer`: the value of a form item (yes / no, a number, a choice or text); empty for a plain check. */
  completeChecklistItem(runId: string, itemId: string, officerId: string, note: string, answer?: string): Promise<ChecklistRun>;
  /** Tick several plain checks at once ("everything in this section is in order"). */
  completeChecklistItems(runId: string, itemIds: string[], officerId: string): Promise<ChecklistRun>;
  markChecklistItemNotApplicable(runId: string, itemId: string, officerId: string, reason: string): Promise<ChecklistRun>;
  /** Needs every required item done. May open the completion log draft. */
  completeChecklist(runId: string, officerId: string): Promise<ChecklistRun>;
  abandonChecklist(runId: string, officerId: string, reason: string): Promise<ChecklistRun>;
  /** The queue; with `officerId` that officer's lines (core entries_api.queue). */
  getPendingEntries(officerId?: string): Promise<QueuedEntry[]>;
  getSuggestedEvents(): Promise<SuggestedEvent[]>;
  /** Quick event -> a PENDING draft with the navigation snapshot of this moment. Never queued offline. */
  createQuickEntry(req: QuickEntryRequest): Promise<QueuedEntry>;
  /** The deck or engine log codes and fields for the manual entry form (Pelorus codes, not IMO codes). */
  getLogCodes(book: FormBook): Promise<LogCode[]>;
  /** Pick lists (ports, tanks, crew) and the voyage plan's suggestion for one code's form. */
  getFormOptions(book: FormBook, entryCode: string): Promise<FormOptions>;
  /** The voyage plan with its steps, and the next step. */
  getVoyage(): Promise<Voyage>;
  /** Set the voyage plan (a deck officer or the master). The earlier plan stays in the chain. */
  setVoyage(req: VoyagePlanRequest): Promise<Voyage>;
  /** Manual entry form -> a PENDING draft. Mandatory fields are checked at approval. Never queued offline. */
  createManualEntry(req: ManualEntryRequest): Promise<QueuedEntry>;
  /** Every rule check on the ship server (core validation.py). Approve and sign answer 422 on the same issues. */
  validateEntry(entryId: string): Promise<ValidationReport>;
  /**
   * PENDING -> APPROVED (core LogApproved). One tap, no PIN: approving does not lock the entry.
   * A line older than the last approved one needs `lateEntryReason`, which goes on record.
   */
  approveEntry(entryId: string, revision: number, officerId: string, lateEntryReason?: string): Promise<QueuedEntry>;
  /** PENDING -> DISMISSED (core LogDismissed). The draft is kept with the reason; nothing is deleted. */
  dismissEntry(entryId: string, revision: number, officerId: string, reason: string): Promise<QueuedEntry>;
  /** Reject, one step back (core LogSentBack): the line returns to a pending draft, an approval is withdrawn. */
  sendBackEntry(entryId: string, revision: number, officerId: string, reason: string): Promise<QueuedEntry>;
  getRecentActivity(): Promise<ActivityItem[]>;
  getOperationalNotes(): Promise<OperationalNote[]>;
  /** APPROVED -> SIGNED (core LogSigned). Needs the signer's PIN; a signed revision is locked. */
  signEntry(req: SignRequest): Promise<QueuedEntry>;
  /** Crew enrolled on board. Names, ranks and roles only. */
  getCrew(): Promise<CrewMember[]>;
  getSigningPolicy(): Promise<SigningPolicy>;
  /** Tank ROB per tank, product totals and alerts (core tank_soundings.py). */
  getTankRob(): Promise<RobOverview>;
  /** Reminders due now and next, derived on the ship server from the schedule and the log. */
  getTodos(): Promise<TodoList>;
  getTodoSchedule(): Promise<TodoSchedule>;
  saveTodoSchedule(req: TodoScheduleRequest): Promise<TodoSchedule>;
  /** Engine running hours, fuel consumption and tank levels; only what the log and soundings hold. */
  getStatusboard(): Promise<Statusboard>;
  /** The log actions that fit the ship's present state (vessel status, open bunkering). */
  getHub(): Promise<HubView>;
  /** Internal CO2 estimate of the last 24 h of fuel use against the master's daily budget. */
  getCarbonWallet(): Promise<CarbonWallet>;
  saveCarbonQuota(req: CarbonQuotaRequest): Promise<CarbonWallet>;
  /** Record a sounding. Never queued offline: the ship server checks it against the tank. */
  recordTankSounding(req: TankSoundingRequest): Promise<TankStatus>;
  /** Licence state of the ship server. Read-only mode closes new records and signatures, never reading or PDF export. */
  getLicenseStatus(): Promise<LicenseStatus>;
  /** One book's page for a ship's date (YYYY-MM-DD) in the given zone: its entries and the master's countersignatures. */
  getLogbookPage(book: Book, date: string, utcOffsetMin: number): Promise<LogbookPage>;
  /**
   * The countersignature of a page (core PageCountersigned): the master's PIN, or the chief engineer's on the
   * engine log. Every entry must be signed.
   */
  countersignPage(req: CountersignRequest): Promise<LogbookPage>;
  /** The master's standing orders and night orders, newest first, replaced ones included (`superseded_by`). */
  getOrders(): Promise<OrderStatus[]>;
  /**
   * An officer of the watch signs with their PIN that they have read the order (core OrderAcknowledged).
   * 409 `superseded` / `already_acknowledged` arrive as SignRefused.
   */
  acknowledgeOrder(req: AcknowledgeOrderRequest): Promise<OrderStatus>;
  /** The 13 TMSA elements an officer can tag a record to. */
  getTmsaElements(): Promise<TmsaElement[]>;
  /** Tags on one log entry or order (active ones, newest first). */
  getTmsaTags(targetId: string): Promise<TmsaTag[]>;
  /** An officer tags an entry or order as evidence for a TMSA element, with their PIN. Never queued offline. */
  tagTmsa(req: TmsaTagRequest): Promise<TmsaTag>;
  /** The master issues a standing or night order with their PIN (core OrderIssued). A new text replaces the old one. */
  issueOrder(req: IssueOrderRequest): Promise<OrderStatus>;
  /** Manual fallback for a draft field the NMEA feed left empty. A new revision of the draft, source "officer". */
  setSensorField(req: SensorFieldRequest): Promise<QueuedEntry>;
  /** The vessel profile: name, flag, type, call sign, port of registry, MMSI, ship's time. */
  getVesselProfile(): Promise<VesselProfile>;
  /** The master saves the profile with their PIN. The IMO number does not change. */
  saveVesselProfile(req: VesselProfileRequest): Promise<VesselProfile>;
  /** The NMEA feed setting and its live state. */
  getNmea(): Promise<NmeaView>;
  /** The master saves the feed setting with their PIN; the ship server restarts its listener. */
  saveNmea(req: NmeaSaveRequest): Promise<NmeaView>;
  /** Open the given source for a few seconds without saving it (master PIN). */
  testNmea(req: NmeaSaveRequest): Promise<NmeaTestResult>;
  /** Cut off (or restore) sensor data: drafts take no NMEA value. Any active crew member, no PIN. */
  setNmeaOverride(officerId: string, active: boolean): Promise<NmeaView>;
  /** The position an officer typed in, standing in for a missing NMEA feed for a few hours. */
  getManualFix(): Promise<ManualFixView>;
  setManualFix(officerId: string, fix: ManualFixInput): Promise<ManualFixView>;
  clearManualFix(): Promise<ManualFixView>;
  /** The inspector PDF of one book for a period. Any crew member's PIN; no station token. */
  downloadReport(req: ReportRequest): Promise<{ blob: Blob; filename: string }>;
  /** What the updater found or is doing. */
  getUpdateStatus(): Promise<UpdateStatus>;
  /** Ask the updater to look for a newer signed release now. */
  checkForUpdate(): Promise<UpdateStatus>;
  /** The master installs the available release with their PIN. The server backs up its database first. */
  installUpdate(req: InstallUpdateRequest): Promise<UpdateStatus>;
  /** A member corrects their own name; their PIN is checked. */
  renameMember(userId: string, pin: string, name: string): Promise<CrewMember>;
  /** A member changes their own PIN with the current one. */
  changePin(userId: string, currentPin: string, newPin: string): Promise<void>;
  /** Open a session on this station with a crew member's own PIN. Wrong PIN and lockout as for signing. */
  login(userId: string, pin: string): Promise<LoginResult>;
  /** End this station's session on the ship server. */
  logout(): Promise<void>;
  /** A new installation: the master's account is the first one, made before anyone can sign in. */
  enrolFirstMaster(member: CrewMember, pin: string): Promise<CrewMember>;
  /** The master adds a crew member with a first PIN (core POST /v1/auth/crew). Roles follow the rank. */
  enrolMember(req: EnrolMemberRequest): Promise<CrewMember>;
  /** The master signs a member off or back on. */
  setMemberActive(req: MemberActiveRequest): Promise<CrewMember>;
  /** The master sets a new PIN for a member (also clears a lockout). */
  resetMemberPin(req: ResetPinRequest): Promise<void>;
}

/** 409 stale_revision / stale_page: the entry or page changed after it was opened. Nothing was written. */
export class StaleRevision extends Error {
  constructor(message = "The entry changed since it was opened") {
    super(message);
    this.name = "StaleRevision";
  }
}

/** 423 locked: too many wrong PINs in a row. `lockedUntil` comes from the ship server. */
export class AccountLocked extends Error {
  constructor(readonly lockedUntil: Date | null) {
    super("Signing locked after too many wrong PINs");
    this.name = "AccountLocked";
  }
}

/** 401 invalid_pin. `attemptsLeft` is null when the server does not say (unknown or inactive user). */
export class PinRejected extends Error {
  constructor(
    message: string,
    readonly attemptsLeft: number | null = null,
  ) {
    super(message);
    this.name = "PinRejected";
  }
}

/** The signer's rank may not sign this book (core logbook.NotAuthorized), or the transition is invalid. */
export class SignRefused extends Error {
  constructor(message: string) {
    super(message);
    this.name = "SignRefused";
  }
}

/**
 * 422 validation_failed / acknowledgement_required: the ship server's rule check refused the line.
 * A SignRefused, so every place that shows a refusal shows this one too.
 */
export class ValidationRejected extends SignRefused {
  constructor(
    readonly issues: ValidationIssue[],
    readonly acknowledgementRequired: boolean,
    message = issues.map((i) => i.message).join("; ") || "Rule violation",
  ) {
    super(message);
    this.name = "ValidationRejected";
  }
}

/** 401 login_required: no session, or it ended (idle, signed off, server restarted). Sign in again. */
export class LoginRequired extends Error {
  constructor(message = "Sign in with your PIN") {
    super(message);
    this.name = "LoginRequired";
  }
}

/** The ship server did not answer. The UI keeps the last data it has and shows its age. */
export class ShipServerUnreachable extends Error {
  constructor(message = "Ship server unreachable") {
    super(message);
    this.name = "ShipServerUnreachable";
  }
}

/** The ship server answered, but with a server error (5xx). Not a network problem: say so. */
export class ShipServerFault extends ShipServerUnreachable {
  constructor(readonly status: number) {
    super(`Ship server error (${status})`);
    this.name = "ShipServerFault";
  }
}
