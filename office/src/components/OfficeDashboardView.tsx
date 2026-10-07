import { useQuery } from "@tanstack/react-query";
import type { FleetApi, VesselOverview } from "../api/fleet";
import { age, zoneLabel } from "../lib/format";
import { Empty, Stat } from "./ui";

// Fleet overview: one row per ship with the last sync and the urgent alerts.
// "Urgent" counts only what the office can be sure of: missing watches,
// engine pages whose countersignature is overdue and orders nobody has read.
// A deadline that passed after the ship's last sync may already be fixed on
// board, so it is counted apart as "not synced yet". Read-only.

export function useFleetOverview(api: FleetApi, zones: Record<string, number>) {
  return useQuery({
    queryKey: ["fleet", "overview", zones],
    queryFn: () => api.getOverview(zones),
    refetchInterval: 60_000,
  });
}

interface Props {
  api: FleetApi;
  /** Ship's UTC offset in minutes by IMO number; a ship not listed is read in UTC. */
  zones: Record<string, number>;
  now: Date;
  onOpenVessel: (vesselId: string) => void;
}

export function OfficeDashboardView({ api, zones, now, onOpenVessel }: Props) {
  const q = useFleetOverview(api, zones);
  if (q.isPending) return <Empty>Loading the fleet…</Empty>;
  if (q.error) return <Empty tone="alarm">{q.error.message}</Empty>;

  const { vessels, days, grace_hours, unread_after_min, sync_stale_hours } = q.data;
  const sum = (f: (v: VesselOverview) => number) => vessels.reduce((n, v) => n + f(v), 0);
  const urgent = sum((v) => v.urgent);
  const stale = vessels.filter((v) => v.sync_stale).length;

  return (
    <>
      <div className="mb-4 grid grid-cols-4 gap-3">
        <Stat label="Urgent alerts" value={urgent} tone={urgent ? "alarm" : "ok"} />
        <Stat label="Ships with urgent alerts" value={vessels.filter((v) => v.urgent > 0).length} />
        <Stat label="Sync stale" value={stale} tone={stale ? "caution" : "ok"} />
        <Stat label="Not synced yet" value={sum((v) => v.not_synced_yet)} tone={sum((v) => v.not_synced_yet) ? "caution" : undefined} />
      </div>
      <p className="mb-3 text-xs text-muted">
        Last {days} ship's days · engine log pages overdue {grace_hours} h after the ship's day · orders unread{" "}
        {unread_after_min} min after issue · sync stale after {sync_stale_hours} h
      </p>

      {vessels.length === 0 ? (
        <Empty>No vessels are configured on the office server.</Empty>
      ) : (
        <div className="min-h-0 flex-1 overflow-auto rounded-lg border border-line bg-surface">
          <table className="w-full border-collapse text-sm">
            <thead className="sticky top-0 z-10 bg-raised text-left text-[11px] uppercase tracking-wider text-muted shadow-[inset_0_-1px_0_theme(colors.line)]">
              <tr>
                <th className="px-4 py-2 font-medium">Vessel</th>
                <th className="px-4 py-2 font-medium">Last sync</th>
                <th className="px-4 py-2 font-medium">Ship's time</th>
                <th className="px-4 py-2 text-right font-medium">Missing watches</th>
                <th className="px-4 py-2 text-right font-medium">Countersign overdue</th>
                <th className="px-4 py-2 text-right font-medium">Orders unread</th>
                <th className="px-4 py-2 text-right font-medium">Not synced yet</th>
                <th className="px-4 py-2 text-right font-medium">Urgent</th>
              </tr>
            </thead>
            <tbody>
              {vessels.map((v) => (
                <tr key={v.vessel_id} className="border-t border-line hover:bg-accent-soft/40">
                  <td className="px-4 py-2.5">
                    <button type="button" onClick={() => onOpenVessel(v.vessel_id)} className="text-left font-medium hover:underline">
                      {v.name}
                    </button>
                    <span className="ml-2 font-mono text-xs text-muted">IMO {v.vessel_id}</span>
                  </td>
                  <td className="px-4 py-2.5">
                    <span className="font-mono" title={v.last_received_at ?? "Never synced"}>
                      {age(v.last_received_at, now)}
                    </span>
                    {v.sync_stale && (
                      <span className="ml-2 rounded bg-caution-soft px-1.5 py-0.5 text-xs font-medium text-caution">Sync stale</span>
                    )}
                  </td>
                  <td className="px-4 py-2.5 font-mono text-xs">{zoneLabel(v.utc_offset_min)}</td>
                  <Count n={v.missing_watches} />
                  <Count n={v.countersign_overdue} />
                  <Count n={v.unread_orders} />
                  <Count n={v.not_synced_yet} tone="caution" />
                  <td className={`px-4 py-2.5 text-right font-mono font-semibold ${v.urgent ? "text-alarm" : "text-ok"}`}>
                    {v.urgent}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

function Count({ n, tone = "alarm" }: { n: number; tone?: "alarm" | "caution" }) {
  return (
    <td className={`px-4 py-2.5 text-right font-mono ${n === 0 ? "text-muted" : tone === "alarm" ? "text-alarm" : "text-caution"}`}>
      {n}
    </td>
  );
}
