import type { AssignedChecklist, BridgeStatus, QueuedEntry, SuggestedEvent } from "./types";

/**
 * What the bridge UI needs from the ship server.
 *
 * core/ has no ship-side HTTP API for the UI yet (only the office sync
 * endpoints in core/pelorus_core/sync). Until it exists the app runs on
 * `mockBridgeApi` (./mock.ts). The FastAPI routes added later implement this
 * interface; components only ever see it through the hooks in ./queries.ts.
 */
export interface BridgeApi {
  getStatus(): Promise<BridgeStatus>;
  getAssignedChecklists(): Promise<AssignedChecklist[]>;
  getPendingEntries(): Promise<QueuedEntry[]>;
  getSuggestedEvents(): Promise<SuggestedEvent[]>;
}

/** The ship server did not answer. The UI keeps the last data it has and shows its age. */
export class ShipServerUnreachable extends Error {
  constructor(message = "Ship server unreachable") {
    super(message);
    this.name = "ShipServerUnreachable";
  }
}
