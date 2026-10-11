// The ship server routes the bridge UI calls today (core/pelorus_core/main.py):
// the entry queue, approve, dismiss, sign, the crew list for the signer
// picker, the quick event buttons with POST /v1/entries, and the master's
// page countersignature under /v1/logbooks, and the manual entry form
// (/v1/log-codes, /v1/entries/manual), and the checklists (/v1/checklists), and the master's orders (/v1/orders), and status, activity and notes. Errors arrive as {"detail": {"error": kind, "message", ...}}.

import { useSessionStore } from "../state/sessionStore";
import {
  AccountLocked,
  LoginRequired,
  PinRejected,
  ShipServerFault,
  ShipServerUnreachable,
  SignRefused,
  StaleRevision,
  ValidationRejected,
  type BridgeApi,
  type LoginResult,
} from "./client";
import type {
  AcknowledgeOrderRequest,
  Book,
  AssignedChecklist,
  ChecklistRun,
  CountersignRequest,
  CrewMember,
  UpdateStatus,
  FormBook,
  FormOptions,
  Voyage,
  VoyagePlanRequest,
  IssueOrderRequest,
  SensorFieldRequest,
  BridgeStatus,
  ActivityItem,
  OperationalNote,
  LicenseStatus,
  LogCode,
  RobOverview,
  CarbonQuotaRequest,
  CarbonWallet,
  HubView,
  Statusboard,
  TodoList,
  TodoSchedule,
  TodoScheduleRequest,
  TankStatus,
  LogbookPage,
  ManualEntryRequest,
  QuickEntryRequest,
  OrderStatus,
  TmsaElement,
  TmsaTag,
  TmsaTagRequest,
  QueuedEntry,
  SignRequest,
  SigningPolicy,
  SuggestedEvent,
  ValidationIssue,
  ValidationReport,
  NmeaSaveRequest,
  NmeaTestResult,
  NmeaView,
  VesselProfile,
  ManualFixView,
  ReportRequest,
} from "./types";

export type ShipEntriesApi = Pick<
  BridgeApi,
  | "getPendingEntries"
  | "validateEntry"
  | "approveEntry"
  | "dismissEntry"
  | "sendBackEntry"
  | "signEntry"
  | "getVesselProfile"
  | "saveVesselProfile"
  | "getNmea"
  | "saveNmea"
  | "testNmea"
  | "setNmeaOverride"
  | "getManualFix"
  | "setManualFix"
  | "clearManualFix"
  | "downloadReport"
  | "getCrew"
  | "login"
  | "logout"
  | "enrolFirstMaster"
  | "getUpdateStatus"
  | "checkForUpdate"
  | "installUpdate"
  | "enrolMember"
  | "setMemberActive"
  | "resetMemberPin"
  | "getSigningPolicy"
  | "getLicenseStatus"
  | "getTankRob"
  | "getTodos"
  | "getTodoSchedule"
  | "saveTodoSchedule"
  | "getStatusboard"
  | "getHub"
  | "getCarbonWallet"
  | "saveCarbonQuota"
  | "recordTankSounding"
  | "getSuggestedEvents"
  | "createQuickEntry"
  | "getLogCodes"
  | "getFormOptions"
  | "getVoyage"
  | "setVoyage"
  | "createManualEntry"
  | "getLogbookPage"
  | "countersignPage"
  | "getAssignedChecklists"
  | "startChecklist"
  | "getChecklistRun"
  | "completeChecklistItem"
  | "completeChecklistItems"
  | "markChecklistItemNotApplicable"
  | "completeChecklist"
  | "abandonChecklist"
  | "getOrders"
  | "acknowledgeOrder"
  | "issueOrder"
  | "getTmsaElements"
  | "getTmsaTags"
  | "tagTmsa"
  | "setSensorField"
  | "renameMember"
  | "changePin"
  | "getStatus"
  | "getRecentActivity"
  | "getOperationalNotes"
>;

const TIMEOUT_MS = 10_000;
/** A PDF of a long period takes the ship server a while. */
const PDF_TIMEOUT_MS = 120_000;

interface ErrorDetail {
  error?: string;
  message?: string;
  attempts_left?: number | null;
  locked_until?: string | null;
  issues?: ValidationIssue[];
}

function toError(status: number, body: unknown): Error {
  const raw = (body as { detail?: unknown } | null)?.detail;
  const d: ErrorDetail = raw && typeof raw === "object" && !Array.isArray(raw) ? (raw as ErrorDetail) : {};
  const message = d.message ?? `Ship server answered ${status}`;
  if (status === 401 && d.error === "login_required") return new LoginRequired(message);
  if (status === 401 && d.error === "invalid_pin") return new PinRejected("PIN not accepted", d.attempts_left ?? null);
  if (status === 423) return new AccountLocked(d.locked_until ? new Date(d.locked_until) : null);
  if (status === 409 && (d.error === "stale_revision" || d.error === "stale_page")) return new StaleRevision(message);
  if (status === 422 && (d.error === "validation_failed" || d.error === "acknowledgement_required"))
    return new ValidationRejected(d.issues ?? [], d.error === "acknowledgement_required", message);
  if (status >= 500) return new ShipServerFault(status);
  return new SignRefused(message);
}

/** The station's session token on every request; a 401 login_required ends the session here too. */
function headers(json: boolean): Record<string, string> {
  const token = useSessionStore.getState().token;
  return { ...(json ? { "Content-Type": "application/json" } : {}), ...(token ? { Authorization: `Bearer ${token}` } : {}) };
}

function failed(status: number, body: unknown): Error {
  const e = toError(status, body);
  if (e instanceof LoginRequired) useSessionStore.getState().signOut();
  return e;
}

export function httpEntriesApi(baseUrl: string, fetcher: typeof fetch = (...a) => fetch(...a)): ShipEntriesApi {
  const root = baseUrl.replace(/\/+$/, "");

  async function call<T>(method: "GET" | "POST" | "PATCH" | "PUT" | "DELETE", path: string, body?: unknown): Promise<T> {
    let res: Response;
    try {
      res = await fetcher(`${root}${path}`, {
        method,
        headers: headers(body !== undefined),
        body: body === undefined ? undefined : JSON.stringify(body),
        signal: AbortSignal.timeout(TIMEOUT_MS),
      });
    } catch {
      throw new ShipServerUnreachable();
    }
    if (res.status === 204) return undefined as T;
    const data: unknown = await res.json().catch(() => null);
    if (!res.ok) throw failed(res.status, data);
    return data as T;
  }

  async function callBlob(path: string, body: unknown): Promise<{ blob: Blob; filename: string }> {
    let res: Response;
    try {
      res = await fetcher(`${root}${path}`, {
        method: "POST",
        headers: headers(true),
        body: JSON.stringify(body),
        signal: AbortSignal.timeout(PDF_TIMEOUT_MS),
      });
    } catch {
      throw new ShipServerUnreachable();
    }
    if (!res.ok) throw failed(res.status, await res.json().catch(() => null));
    const named = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") ?? "");
    return { blob: await res.blob(), filename: named?.[1] ?? "pelorus-report.pdf" };
  }

  const run = (runId: string) => `/v1/checklists/runs/${encodeURIComponent(runId)}`;

  return {
    getPendingEntries: (officerId?: string) =>
      call<QueuedEntry[]>("GET", `/v1/entries/queue${officerId ? `?officer_id=${encodeURIComponent(officerId)}` : ""}`),
    validateEntry: (entryId) => call<ValidationReport>("POST", `/v1/entries/${encodeURIComponent(entryId)}/validate`),
    approveEntry: (entryId, revision, officerId, lateEntryReason) =>
      call<QueuedEntry>("POST", `/v1/entries/${encodeURIComponent(entryId)}/approve`, {
        revision,
        officer_id: officerId,
        ...(lateEntryReason?.trim() ? { late_entry_reason: lateEntryReason.trim() } : {}),
      }),
    sendBackEntry: (entryId, revision, officerId, reason) =>
      call<QueuedEntry>("POST", `/v1/entries/${encodeURIComponent(entryId)}/send-back`, { revision, officer_id: officerId, reason }),
    dismissEntry: (entryId, revision, officerId, reason) =>
      call<QueuedEntry>("POST", `/v1/entries/${encodeURIComponent(entryId)}/dismiss`, { revision, officer_id: officerId, reason }),
    signEntry: ({ entry_id, ...body }: SignRequest) => call<QueuedEntry>("POST", `/v1/entries/${encodeURIComponent(entry_id)}/sign`, body),
    getVesselProfile: () => call<VesselProfile>("GET", "/v1/vessel"),
    saveVesselProfile: (req) => call<VesselProfile>("PUT", "/v1/vessel", req),
    getNmea: () => call<NmeaView>("GET", "/v1/nmea"),
    saveNmea: (req: NmeaSaveRequest) => call<NmeaView>("PUT", "/v1/nmea", req),
    testNmea: (req: NmeaSaveRequest) => call<NmeaTestResult>("POST", "/v1/nmea/test", req),
    setNmeaOverride: (officerId: string, active: boolean) => call<NmeaView>("PUT", "/v1/nmea/override", { officer_id: officerId, active }),
    getManualFix: () => call<ManualFixView>("GET", "/v1/nav/manual"),
    setManualFix: (officerId, fix) => call<ManualFixView>("PUT", "/v1/nav/manual", { officer_id: officerId, ...fix }),
    clearManualFix: () => call<ManualFixView>("DELETE", "/v1/nav/manual"),
    downloadReport: ({ book, ...body }: ReportRequest) => callBlob(`/v1/reports/${encodeURIComponent(book)}.pdf`, body),
    getCrew: () => call<CrewMember[]>("GET", "/v1/auth/crew"),
    login: (userId, pin) => call<LoginResult>("POST", "/v1/auth/login", { user_id: userId, pin }),
    logout: () => call<void>("POST", "/v1/auth/logout"),
    enrolFirstMaster: (member, pin) => call<CrewMember>("POST", "/v1/auth/crew", { member, pin }),
    getSigningPolicy: () => call<SigningPolicy>("GET", "/v1/auth/policy"),
    getLicenseStatus: () => call<LicenseStatus>("GET", "/v1/license"),
    getTankRob: () => call<RobOverview>("GET", "/v1/tank-soundings"),
    getTodos: () => call<TodoList>("GET", "/v1/todos"),
    getTodoSchedule: () => call<TodoSchedule>("GET", "/v1/todos/schedule"),
    saveTodoSchedule: (req: TodoScheduleRequest) => call<TodoSchedule>("PUT", "/v1/todos/schedule", req),
    getStatusboard: () => call<Statusboard>("GET", "/v1/statusboard"),
    getHub: () => call<HubView>("GET", "/v1/hub"),
    getCarbonWallet: () => call<CarbonWallet>("GET", "/v1/emissions/live-wallet"),
    saveCarbonQuota: (req: CarbonQuotaRequest) => call<CarbonWallet>("PUT", "/v1/emissions/quota", req),
    recordTankSounding: (req) => call<TankStatus>("POST", "/v1/tank-soundings", req),
    getSuggestedEvents: () => call<SuggestedEvent[]>("GET", "/v1/quick-events"),
    createQuickEntry: (req: QuickEntryRequest) => call<QueuedEntry>("POST", "/v1/entries", req),
    getLogCodes: (book: FormBook) => call<LogCode[]>("GET", `/v1/log-codes?book=${encodeURIComponent(book)}`),
    getFormOptions: (book: FormBook, entryCode: string) =>
      call<FormOptions>("GET", `/v1/form-options?book=${encodeURIComponent(book)}&entry_code=${encodeURIComponent(entryCode)}`),
    getVoyage: () => call<Voyage>("GET", "/v1/voyage"),
    setVoyage: (req: VoyagePlanRequest) => call<Voyage>("PUT", "/v1/voyage", req),
    createManualEntry: (req: ManualEntryRequest) => call<QueuedEntry>("POST", "/v1/entries/manual", req),
    getLogbookPage: (book: Book, date: string, utcOffsetMin: number) =>
      call<LogbookPage>("GET", `/v1/logbooks/${encodeURIComponent(book)}/pages/${encodeURIComponent(date)}?tz=${utcOffsetMin}`),
    countersignPage: (req: CountersignRequest) => call<LogbookPage>("POST", "/v1/logbooks/countersign", req),
    getAssignedChecklists: () => call<AssignedChecklist[]>("GET", "/v1/checklists"),
    startChecklist: (templateId, officerId) =>
      call<ChecklistRun>("POST", `/v1/checklists/${encodeURIComponent(templateId)}/runs`, { officer_id: officerId }),
    getChecklistRun: (runId) => call<ChecklistRun>("GET", `/v1/checklists/runs/${encodeURIComponent(runId)}`),
    completeChecklistItem: (runId, itemId, officerId, note, answer = "") =>
      call<ChecklistRun>("POST", `${run(runId)}/items/${encodeURIComponent(itemId)}/complete`, { officer_id: officerId, note, answer }),
    completeChecklistItems: (runId, itemIds, officerId) =>
      call<ChecklistRun>("POST", `${run(runId)}/items/complete-many`, { officer_id: officerId, item_ids: itemIds }),
    markChecklistItemNotApplicable: (runId, itemId, officerId, reason) =>
      call<ChecklistRun>("POST", `${run(runId)}/items/${encodeURIComponent(itemId)}/not-applicable`, { officer_id: officerId, reason }),
    completeChecklist: (runId, officerId) => call<ChecklistRun>("POST", `${run(runId)}/complete`, { officer_id: officerId }),
    abandonChecklist: (runId, officerId, reason) => call<ChecklistRun>("POST", `${run(runId)}/abandon`, { officer_id: officerId, reason }),
    getOrders: () => call<OrderStatus[]>("GET", "/v1/orders"),
    acknowledgeOrder: ({ order_id, ...body }: AcknowledgeOrderRequest) =>
      call<OrderStatus>("POST", `/v1/orders/${encodeURIComponent(order_id)}/acknowledge`, body),
    issueOrder: (req: IssueOrderRequest) => call<OrderStatus>("POST", "/v1/orders", req),
    getTmsaElements: () => call<TmsaElement[]>("GET", "/v1/tmsa/elements"),
    getTmsaTags: (targetId: string) => call<TmsaTag[]>("GET", `/v1/tmsa/tags?target_id=${encodeURIComponent(targetId)}`),
    tagTmsa: (req: TmsaTagRequest) => call<TmsaTag>("POST", "/v1/tmsa/tags", req),
    setSensorField: ({ entry_id, field, revision, officer_id, value }: SensorFieldRequest) =>
      call<QueuedEntry>("PATCH", `/v1/entries/${encodeURIComponent(entry_id)}/fields/${encodeURIComponent(field)}`, {
        revision,
        officer_id,
        value,
      }),
    renameMember: (userId, pin, name) => call<CrewMember>("POST", `/v1/auth/crew/${encodeURIComponent(userId)}/name`, { pin, name }),
    changePin: (userId, currentPin, newPin) =>
      call<void>("POST", `/v1/auth/crew/${encodeURIComponent(userId)}/pin`, { current_pin: currentPin, new_pin: newPin }),
    enrolMember: ({ member, pin, master_id, master_pin }) =>
      call<CrewMember>("POST", "/v1/auth/crew", { member, pin, authorized_by: { user_id: master_id, pin: master_pin } }),
    setMemberActive: ({ user_id, active, master_id, master_pin }) =>
      call<CrewMember>("PATCH", `/v1/auth/crew/${encodeURIComponent(user_id)}`, {
        active,
        authorized_by: { user_id: master_id, pin: master_pin },
      }),
    resetMemberPin: ({ user_id, new_pin, master_id, master_pin }) =>
      call<void>("POST", `/v1/auth/crew/${encodeURIComponent(user_id)}/pin`, {
        new_pin,
        authorized_by: { user_id: master_id, pin: master_pin },
      }),
    getUpdateStatus: () => call<UpdateStatus>("GET", "/v1/system/update"),
    checkForUpdate: () => call<UpdateStatus>("POST", "/v1/system/update/check"),
    installUpdate: (req) => call<UpdateStatus>("POST", "/v1/system/update/apply", req),
    getStatus: () => call<BridgeStatus>("GET", "/v1/status"),
    getRecentActivity: () => call<ActivityItem[]>("GET", "/v1/activity"),
    getOperationalNotes: () => call<OperationalNote[]>("GET", "/v1/notes"),
  };
}
