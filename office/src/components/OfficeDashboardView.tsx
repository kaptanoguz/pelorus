import { useQuery } from "@tanstack/react-query";
import type { FleetApi } from "../api/fleet";

// Fleet overview data: one row per ship with the last sync and the urgent
// alerts. "Urgent" counts only what the office can be sure of: missing
// watches, engine pages whose countersignature is overdue and orders nobody
// has read. A deadline that passed after the ship's last sync may already be
// fixed on board, so it is counted apart as "not synced yet". Read-only.
// The screen itself is ShoreDashboard.

export function useFleetOverview(api: FleetApi, zones: Record<string, number>) {
  return useQuery({
    queryKey: ["fleet", "overview", zones],
    queryFn: () => api.getOverview(zones),
    refetchInterval: 60_000,
  });
}
