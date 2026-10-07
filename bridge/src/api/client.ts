import type { ActivityItem, AssignedChecklist, BridgeStatus, OperationalNote, QueuedEntry, SignRequest, SuggestedEvent } from "./types";

/**
 * What the bridge UI needs from the ship server.
 *
 * core/ has no ship-side HTTP API for the UI yet (only the office sync
 * endpoints in core/pelorus_core/sync). Until it exists the app runs on
 * `mockBridgeApi` (./mock.ts). The FastAPI routes added later implement this
 * interface; components only ever see it through the hooks in ./queries.ts.
 */
export interface BridgeApi {
  /** True for the demo data layer: the UI says so wherever a check is not real (e.g. the PIN). */
  readonly isDemo: boolean;
  getStatus(): Promise<BridgeStatus>;
  getAssignedChecklists(): Promise<AssignedChecklist[]>;
  getPendingEntries(): Promise<QueuedEntry[]>;
  getSuggestedEvents(): Promise<SuggestedEvent[]>;
  /** PENDING -> APPROVED (core LogApproved). One tap, no PIN: approving does not lock the entry. */
  approveEntry(entryId: string, revision: number, officerId: string): Promise<QueuedEntry>;
  /** PENDING -> DISMISSED (core LogDismissed). The draft is kept with the reason; nothing is deleted. */
  dismissEntry(entryId: string, revision: number, officerId: string, reason: string): Promise<QueuedEntry>;
  getRecentActivity(): Promise<ActivityItem[]>;
  getOperationalNotes(): Promise<OperationalNote[]>;
  /** APPROVED -> SIGNED (core LogSigned). Needs the signer's PIN; a signed revision is locked. */
  signEntry(req: SignRequest): Promise<QueuedEntry>;
}

/** The ship server refused the PIN. `attemptsLeft` is null when the server does not say. */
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

/** The ship server did not answer. The UI keeps the last data it has and shows its age. */
export class ShipServerUnreachable extends Error {
  constructor(message = "Ship server unreachable") {
    super(message);
    this.name = "ShipServerUnreachable";
  }
}
