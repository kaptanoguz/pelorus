import { createSyncStoragePersister } from "@tanstack/query-sync-storage-persister";
import { QueryClient, useQuery } from "@tanstack/react-query";
import type { BridgeApi } from "./client";
import { mockBridgeApi } from "./mock";

// The only data source today; see ./mock.ts.
export const bridgeApi: BridgeApi = mockBridgeApi;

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

export const CACHE_MAX_AGE_MS = 24 * 60 * 60_000;
export const CACHE_BUSTER = "bridge-v1";

export const useBridgeStatus = () =>
  useQuery({ queryKey: ["status"], queryFn: () => bridgeApi.getStatus(), refetchInterval: 2_000, retry: false });

export const useAssignedChecklists = () =>
  useQuery({ queryKey: ["checklists", "assigned"], queryFn: () => bridgeApi.getAssignedChecklists(), refetchInterval: 15_000 });

export const usePendingEntries = () =>
  useQuery({ queryKey: ["entries", "pending"], queryFn: () => bridgeApi.getPendingEntries(), refetchInterval: 5_000 });

export const useSuggestedEvents = () =>
  useQuery({ queryKey: ["events", "suggested"], queryFn: () => bridgeApi.getSuggestedEvents(), refetchInterval: 15_000 });
