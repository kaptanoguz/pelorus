import { createSyncStoragePersister } from "@tanstack/query-sync-storage-persister";
import { QueryClient, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { BridgeApi, EnrolMemberRequest, MemberActiveRequest, ResetPinRequest } from "./client";
import { httpEntriesApi } from "./http";
import { mockBridgeApi } from "./mock";
import type {
  AcknowledgeOrderRequest,
  Book,
  ChecklistRun,
  CountersignRequest,
  FormBook,
  VoyagePlanRequest,
  IssueOrderRequest,
  SensorFieldRequest,
  ManualEntryRequest,
  QueuedEntry,
  QuickEntryRequest,
  SignRequest,
  NmeaSaveRequest,
  VesselProfileRequest,
  ManualFixInput,
  InstallUpdateRequest,
  TmsaTagRequest,
} from "./types";

/** With VITE_SHIP_API_URL set every call goes to the ship server; without it the bridge shows demo data. */
export function makeBridgeApi(shipApiUrl: string | undefined): BridgeApi {
  if (!shipApiUrl) return mockBridgeApi;
  return { ...mockBridgeApi, ...httpEntriesApi(shipApiUrl), isDemo: false };
}

export const bridgeApi: BridgeApi = makeBridgeApi(import.meta.env.VITE_SHIP_API_URL);

/** Navigation values older than this are not shown as current. */
export const NAV_STALE_MS = 10_000;

export function makeQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        // The ship server is on the ship's LAN. The browser may report
        // "offline" (no internet) while the server is perfectly reachable,
        // so queries never pause on navigator.onLine.
        networkMode: "always",
        retry: 1,
        retryDelay: 1000,
        // Keep showing the last data when a refetch fails.
        staleTime: 5_000,
        gcTime: 24 * 60 * 60_000,
        refetchOnWindowFocus: true,
      },
    },
  });
}

/**
 * Keeps the query cache in localStorage, so after a reload with the ship
 * server down the screen still has the last checklists and pending entries,
 * shown with their age.
 */
export function makePersister(storage: Storage | undefined = globalThis.localStorage) {
  return createSyncStoragePersister({ storage, key: "pelorus.cache", throttleTime: 2_000 });
}

export const pendingKey = ["entries", "pending"] as const;

/** All book pages; signing an entry or countersigning invalidates them. */
export const pagesKey = ["logbook-page"] as const;

export const CACHE_MAX_AGE_MS = 24 * 60 * 60_000;
export const CACHE_BUSTER = "bridge-v1";

export const statusKey = ["status"] as const;

export const useBridgeStatus = () =>
  useQuery({ queryKey: statusKey, queryFn: () => bridgeApi.getStatus(), refetchInterval: 2_000, retry: false });

export const checklistsKey = ["checklists", "assigned"] as const;

export const useAssignedChecklists = () =>
  useQuery({ queryKey: checklistsKey, queryFn: () => bridgeApi.getAssignedChecklists(), refetchInterval: 15_000 });

export const useChecklistRun = (runId: string | null) =>
  useQuery({
    queryKey: ["checklists", "run", runId],
    queryFn: () => bridgeApi.getChecklistRun(runId!),
    enabled: runId !== null,
    refetchInterval: 10_000,
  });

type RunStep =
  | { kind: "start"; templateId: string; officerId: string }
  | { kind: "complete_item"; runId: string; itemId: string; officerId: string; note: string; answer?: string }
  | { kind: "complete_items"; runId: string; itemIds: string[]; officerId: string }
  | { kind: "not_applicable"; runId: string; itemId: string; officerId: string; reason: string }
  | { kind: "complete"; runId: string; officerId: string }
  | { kind: "abandon"; runId: string; officerId: string; reason: string };

function runStep(s: RunStep): Promise<ChecklistRun> {
  switch (s.kind) {
    case "start":
      return bridgeApi.startChecklist(s.templateId, s.officerId);
    case "complete_item":
      return bridgeApi.completeChecklistItem(s.runId, s.itemId, s.officerId, s.note, s.answer);
    case "complete_items":
      return bridgeApi.completeChecklistItems(s.runId, s.itemIds, s.officerId);
    case "not_applicable":
      return bridgeApi.markChecklistItemNotApplicable(s.runId, s.itemId, s.officerId, s.reason);
    case "complete":
      return bridgeApi.completeChecklist(s.runId, s.officerId);
    case "abandon":
      return bridgeApi.abandonChecklist(s.runId, s.officerId, s.reason);
  }
}

/**
 * One step of a checklist run. Like signing, never queued offline: with no answer from the ship server the
 * step fails and says so. A step that opens a draft puts the pending list up to date.
 */
export function useChecklistStep() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: runStep,
    retry: false,
    networkMode: "always",
    onSuccess: (run) => {
      client.setQueryData(["checklists", "run", run.run_id], run);
      return Promise.all([
        client.invalidateQueries({ queryKey: checklistsKey }),
        run.pending_entry_id ? client.invalidateQueries({ queryKey: pendingKey }) : undefined,
      ]);
    },
  });
}

/**
 * The queue of drafts waiting for approval or signature. `undefined`: the whole queue; an officer id: that
 * officer's lines (plus unowned ones; the master sees all).
 */
export const usePendingEntries = (officerId?: string) =>
  useQuery({
    queryKey: [...pendingKey, officerId ?? "all"],
    queryFn: () => bridgeApi.getPendingEntries(officerId),
    refetchInterval: 5_000,
  });

export const useSuggestedEvents = () =>
  useQuery({ queryKey: ["events", "suggested"], queryFn: () => bridgeApi.getSuggestedEvents(), refetchInterval: 15_000 });

export const validationKey = ["validation"] as const;

/** The ship server's rule check for one revision of an entry. Re-read when the revision changes. */
export const useEntryValidation = (entryId: string, revision: number) =>
  useQuery({
    queryKey: [...validationKey, entryId, revision],
    queryFn: () => bridgeApi.validateEntry(entryId),
    staleTime: 0,
    retry: false,
  });

export function useApproveEntry() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (v: { entryId: string; revision: number; officerId: string; lateEntryReason?: string }) =>
      bridgeApi.approveEntry(v.entryId, v.revision, v.officerId, v.lateEntryReason),
    onSuccess: () =>
      Promise.all([client.invalidateQueries({ queryKey: pendingKey }), client.invalidateQueries({ queryKey: validationKey })]),
  });
}

/**
 * Signing is never queued offline: it must reach the ship server and be
 * checked there. networkMode "always" keeps React Query from pausing the
 * request while the browser reports no internet; it fails instead.
 */
export function useSignEntry() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (req: SignRequest) => bridgeApi.signEntry(req),
    retry: false,
    networkMode: "always",
    onSuccess: () => Promise.all([client.invalidateQueries({ queryKey: pendingKey }), client.invalidateQueries({ queryKey: pagesKey })]),
  });
}

export const useLogbookPage = (book: Book, date: string, utcOffsetMin: number) =>
  useQuery({
    queryKey: [...pagesKey, book, date, utcOffsetMin],
    queryFn: () => bridgeApi.getLogbookPage(book, date, utcOffsetMin),
    refetchInterval: 15_000,
  });

/** The master's countersignature. Like signing, never queued offline. */
export function useCountersignPage() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (req: CountersignRequest) => bridgeApi.countersignPage(req),
    retry: false,
    networkMode: "always",
    onSuccess: () => client.invalidateQueries({ queryKey: pagesKey }),
  });
}

/**
 * Opens a quick event draft. Like signing, never queued offline: with no
 * answer from the ship server the press fails and says so. The new draft is
 * put in the pending list at once, then the list is read again.
 */
export function useCreateQuickEntry() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (req: QuickEntryRequest) => bridgeApi.createQuickEntry(req),
    retry: false,
    networkMode: "always",
    onSuccess: (entry) => showDraft(client, entry),
  });
}

function showDraft(client: ReturnType<typeof useQueryClient>, entry: QueuedEntry) {
  client.setQueriesData<QueuedEntry[]>({ queryKey: pendingKey }, (list) =>
    list && !list.some((e) => e.current.entry_id === entry.current.entry_id) ? [...list, entry] : list,
  );
  // A new draft can close a to-do and moves the engine statusboard's hours.
  void client.invalidateQueries({ queryKey: todosKey });
  void client.invalidateQueries({ queryKey: statusboardKey });
  // A vessel status or bunkering line changes what the hub suggests.
  void client.invalidateQueries({ queryKey: hubKey });
  return client.invalidateQueries({ queryKey: pendingKey });
}

/** The manual entry form's codes for one book. They change only when the vessel replaces its table. */
export const useLogCodes = (book: FormBook) =>
  useQuery({ queryKey: ["log-codes", book], queryFn: () => bridgeApi.getLogCodes(book), staleTime: 10 * 60_000 });

/** Opens a manual entry draft. Like quick events, never queued offline. */
export function useCreateManualEntry() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (req: ManualEntryRequest) => bridgeApi.createManualEntry(req),
    retry: false,
    networkMode: "always",
    onSuccess: (entry) => {
      void client.invalidateQueries({ queryKey: voyageKey });
      void client.invalidateQueries({ queryKey: ["form-options"] });
      return showDraft(client, entry);
    },
  });
}

export const useCrew = () => useQuery({ queryKey: ["crew"], queryFn: () => bridgeApi.getCrew(), staleTime: 60_000 });

export const useLicenseStatus = () =>
  useQuery({ queryKey: ["license"], queryFn: () => bridgeApi.getLicenseStatus(), refetchInterval: 60_000, retry: false });

export const tankRobKey = ["tank-rob"] as const;

export const useTankRob = () =>
  useQuery({ queryKey: tankRobKey, queryFn: () => bridgeApi.getTankRob(), refetchInterval: 30_000 });

export const todosKey = ["todos"] as const;

/** Reminders are recomputed on the ship server from the schedule and the log; polled so a due one changes colour. */
export const useTodos = () => useQuery({ queryKey: todosKey, queryFn: () => bridgeApi.getTodos(), refetchInterval: 20_000 });

export const todoScheduleKey = ["todos", "schedule"] as const;

export const useTodoSchedule = (enabled = true) =>
  useQuery({ queryKey: todoScheduleKey, queryFn: () => bridgeApi.getTodoSchedule(), enabled, staleTime: 60_000 });

export function useSaveTodoSchedule() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (req: import("./types").TodoScheduleRequest) => bridgeApi.saveTodoSchedule(req),
    retry: false,
    networkMode: "always",
    onSuccess: (v) => {
      client.setQueryData(todoScheduleKey, v);
      void client.invalidateQueries({ queryKey: todosKey });
    },
  });
}

export const hubKey = ["hub"] as const;

export const useHub = () => useQuery({ queryKey: hubKey, queryFn: () => bridgeApi.getHub(), refetchInterval: 20_000 });

export const walletKey = ["carbon-wallet"] as const;

export const useCarbonWallet = () =>
  useQuery({ queryKey: walletKey, queryFn: () => bridgeApi.getCarbonWallet(), refetchInterval: 60_000 });

export function useSaveCarbonQuota() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (req: import("./types").CarbonQuotaRequest) => bridgeApi.saveCarbonQuota(req),
    retry: false,
    networkMode: "always",
    onSuccess: (v) => client.setQueryData(walletKey, v),
  });
}

export const statusboardKey = ["statusboard"] as const;

export const useStatusboard = () =>
  useQuery({ queryKey: statusboardKey, queryFn: () => bridgeApi.getStatusboard(), refetchInterval: 30_000 });

/** Like signing, never queued offline: the ship server checks the reading against the tank. */
export function useRecordTankSounding() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (req: import("./types").TankSoundingRequest) => bridgeApi.recordTankSounding(req),
    retry: false,
    networkMode: "always",
    onSuccess: () => client.invalidateQueries({ queryKey: tankRobKey }),
  });
}

export const useSigningPolicy = () =>
  useQuery({ queryKey: ["signing-policy"], queryFn: () => bridgeApi.getSigningPolicy(), staleTime: 10 * 60_000 });

export function useDismissEntry() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (v: { entryId: string; revision: number; officerId: string; reason: string }) =>
      bridgeApi.dismissEntry(v.entryId, v.revision, v.officerId, v.reason),
    onSuccess: () => client.invalidateQueries({ queryKey: pendingKey }),
  });
}

export function useSendBackEntry() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (v: { entryId: string; revision: number; officerId: string; reason: string }) =>
      bridgeApi.sendBackEntry(v.entryId, v.revision, v.officerId, v.reason),
    onSuccess: () => client.invalidateQueries({ queryKey: pendingKey }),
  });
}

export const useRecentActivity = () =>
  useQuery({ queryKey: ["activity", "recent"], queryFn: () => bridgeApi.getRecentActivity(), refetchInterval: 15_000 });

export const useOperationalNotes = () =>
  useQuery({ queryKey: ["notes"], queryFn: () => bridgeApi.getOperationalNotes(), refetchInterval: 60_000 });

export const ordersKey = ["orders"] as const;

export const useOrders = () => useQuery({ queryKey: ordersKey, queryFn: () => bridgeApi.getOrders(), refetchInterval: 10_000 });

/** An officer signs "read". Like signing, never queued offline: it must reach the ship server and be checked there. */
export function useAcknowledgeOrder() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (req: AcknowledgeOrderRequest) => bridgeApi.acknowledgeOrder(req),
    retry: false,
    networkMode: "always",
    onSuccess: (status) => {
      client.setQueryData<import("./types").OrderStatus[]>(ordersKey, (list) =>
        list?.map((o) => (o.order.order_id === status.order.order_id ? status : o)),
      );
      return client.invalidateQueries({ queryKey: ordersKey });
    },
  });
}

export const tmsaElementsKey = ["tmsa", "elements"] as const;

/** The 13 TMSA elements; fixed, so fetched once. */
export const useTmsaElements = () =>
  useQuery({ queryKey: tmsaElementsKey, queryFn: () => bridgeApi.getTmsaElements(), staleTime: Infinity });

/** An officer tags a record as TMSA evidence with their PIN. Never queued offline. */
export function useTagTmsa() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (req: TmsaTagRequest) => bridgeApi.tagTmsa(req),
    retry: false,
    networkMode: "always",
    onSuccess: (_tag, req) => client.invalidateQueries({ queryKey: ["tmsa", "tags", req.target_id] }),
  });
}

export const useTmsaTags = (targetId: string, enabled: boolean) =>
  useQuery({ queryKey: ["tmsa", "tags", targetId], queryFn: () => bridgeApi.getTmsaTags(targetId), enabled });

/** The master signs an order with their PIN. Never queued offline. */
export function useIssueOrder() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (req: IssueOrderRequest) => bridgeApi.issueOrder(req),
    retry: false,
    networkMode: "always",
    onSuccess: () => Promise.all([client.invalidateQueries({ queryKey: ordersKey }), client.invalidateQueries({ queryKey: ["notes"] })]),
  });
}

/** A value typed by hand into a draft field the NMEA feed left empty: a new revision of the draft. */
export function useSetSensorField() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (req: SensorFieldRequest) => bridgeApi.setSensorField(req),
    retry: false,
    networkMode: "always",
    onSuccess: (entry) => {
      client.setQueriesData<QueuedEntry[]>({ queryKey: pendingKey }, (list) => list?.map((e) => (e.current.entry_id === entry.current.entry_id ? entry : e)));
      return Promise.all([client.invalidateQueries({ queryKey: pendingKey }), client.invalidateQueries({ queryKey: validationKey })]);
    },
  });
}

export function useRenameMember() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (v: { userId: string; pin: string; name: string }) => bridgeApi.renameMember(v.userId, v.pin, v.name),
    retry: false,
    networkMode: "always",
    onSuccess: () => client.invalidateQueries({ queryKey: ["crew"] }),
  });
}

function useCrewMutation<V>(fn: (v: V) => Promise<unknown>) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: fn,
    retry: false,
    networkMode: "always",
    onSuccess: () => client.invalidateQueries({ queryKey: ["crew"] }),
  });
}

export const useEnrolMember = () => useCrewMutation((v: EnrolMemberRequest) => bridgeApi.enrolMember(v));
export const useSetMemberActive = () => useCrewMutation((v: MemberActiveRequest) => bridgeApi.setMemberActive(v));
export const useResetMemberPin = () => useCrewMutation((v: ResetPinRequest) => bridgeApi.resetMemberPin(v));

export function useChangePin() {
  return useMutation({
    mutationFn: (v: { userId: string; currentPin: string; newPin: string }) => bridgeApi.changePin(v.userId, v.currentPin, v.newPin),
    retry: false,
    networkMode: "always",
  });
}

/** Pick lists and the voyage suggestion for one code's form. Re-read often: they follow the entries just made. */
export const useFormOptions = (book: FormBook, entryCode: string) =>
  useQuery({
    enabled: entryCode !== "",
    queryKey: ["form-options", book, entryCode],
    queryFn: () => bridgeApi.getFormOptions(book, entryCode),
    staleTime: 0,
    retry: false,
  });

export const voyageKey = ["voyage"] as const;

export const useVoyage = () => useQuery({ queryKey: voyageKey, queryFn: () => bridgeApi.getVoyage(), refetchInterval: 15_000 });

export function useSetVoyage() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (req: VoyagePlanRequest) => bridgeApi.setVoyage(req),
    retry: false,
    networkMode: "always",
    onSuccess: (v) => {
      client.setQueryData(voyageKey, v);
      return client.invalidateQueries({ queryKey: ["form-options"] });
    },
  });
}

export const updateKey = ["update-status"] as const;

/** Slow while idle; fast while an install runs, and through the restart when the server does not answer. */
export const useUpdateStatus = (fast: boolean) =>
  useQuery({
    queryKey: updateKey,
    queryFn: () => bridgeApi.getUpdateStatus(),
    refetchInterval: fast ? 2_000 : 5 * 60_000,
    retry: false,
  });

export function useCheckForUpdate() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => bridgeApi.checkForUpdate(),
    retry: false,
    networkMode: "always",
    onSuccess: (v) => client.setQueryData(updateKey, v),
  });
}

export function useInstallUpdate() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (req: InstallUpdateRequest) => bridgeApi.installUpdate(req),
    retry: false,
    networkMode: "always",
    onSuccess: (v) => client.setQueryData(updateKey, v),
  });
}

export const nmeaKey = ["nmea"] as const;
/** Live: the card shows whether sentences are arriving, so it polls while Settings is open. */
export const useNmea = () => useQuery({ queryKey: nmeaKey, queryFn: () => bridgeApi.getNmea(), refetchInterval: 2_000, retry: false });

/** The master saves the feed; the status poll picks up the new snapshot source. */
export function useSaveNmea() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (req: NmeaSaveRequest) => bridgeApi.saveNmea(req),
    retry: false,
    onSuccess: (v) => {
      client.setQueryData(nmeaKey, v);
      void client.invalidateQueries({ queryKey: statusKey });
    },
  });
}

/** One tap cuts off (or restores) the sensor data. */
export function useNmeaOverride() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ officerId, active }: { officerId: string; active: boolean }) => bridgeApi.setNmeaOverride(officerId, active),
    retry: false,
    onSuccess: (v) => {
      client.setQueryData(nmeaKey, v);
      void client.invalidateQueries({ queryKey: statusKey });
    },
  });
}

export const vesselKey = ["vessel-profile"] as const;
export const useVesselProfile = () => useQuery({ queryKey: vesselKey, queryFn: () => bridgeApi.getVesselProfile(), staleTime: 60_000 });

/** The master saves the profile; the status poll and every ship's-date view pick up the new name and zone. */
export function useSaveVesselProfile() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (req: VesselProfileRequest) => bridgeApi.saveVesselProfile(req),
    retry: false,
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: vesselKey });
      void client.invalidateQueries({ queryKey: statusKey });
      void client.invalidateQueries({ queryKey: pagesKey });
    },
  });
}

export const manualFixKey = ["manual-fix"] as const;
export const useManualFix = () => useQuery({ queryKey: manualFixKey, queryFn: () => bridgeApi.getManualFix(), refetchInterval: 30_000 });

export function useSetManualFix() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (v: { officerId: string; fix: ManualFixInput } | null) =>
      v ? bridgeApi.setManualFix(v.officerId, v.fix) : bridgeApi.clearManualFix(),
    retry: false,
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: manualFixKey });
      void client.invalidateQueries({ queryKey: statusKey });
    },
  });
}
