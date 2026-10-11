import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { BOOKS, type Book, type FleetApi, type MissingWatchAlert } from "../api/fleet";
import { age, bookDate, zoneLabel } from "../lib/format";
import { Empty, Stat } from "./ui";

// Missing Watch Alerts: watches of the ship's day (six four-hour watches,
// ship's time) with no entry in the deck or engine log. The server works them
// out from the office mirror with the same rule the ship uses; this view only
// reads. A watch that ended after the last event the ship synced may only be
// unsynced, so it is marked "not synced yet" and not counted as missing.

const BOOK_LABEL = (b: Book) => BOOKS.find((x) => x.id === b)?.label ?? b;

/** "04-08" -> "04:00–08:00" */
function watchHours(watch: string): string {
  const [s, e] = watch.split("-");
  return `${s}:00–${e}:00`;
}

interface Props {
  api: FleetApi;
  vesselId: string;
  from: string;
  to: string;
  utcOffsetMin: number;
  now: Date;
}

export function MissingWatchAlerts({ api, vesselId, from, to, utcOffsetMin, now }: Props) {
  const q = useQuery({
    queryKey: ["fleet", "missing-watches", vesselId, from, to, utcOffsetMin],
    queryFn: () => api.getMissingWatches({ vesselId, from, to, utcOffsetMin }),
    refetchInterval: 60_000,
  });

  const groups = useMemo(() => {
    const byDay = new Map<string, MissingWatchAlert[]>();
    for (const a of q.data?.alerts ?? []) byDay.set(a.ship_date, [...(byDay.get(a.ship_date) ?? []), a]);
    return [...byDay.entries()].sort(([a], [b]) => (a < b ? 1 : -1));
  }, [q.data]);

  if (q.isPending) return <Empty>Loading missing watches…</Empty>;
  if (q.error) return <Empty tone="alarm">{q.error.message}</Empty>;

  const alerts = q.data.alerts;
  const confirmed = alerts.filter((a) => !a.after_last_sync);
  const unsynced = alerts.length - confirmed.length;
  const perBook = (b: Book) => confirmed.filter((a) => a.book === b).length;

  return (
    <>
      <div className="mb-4 grid grid-cols-4 gap-3">
        <Stat label="Missing watches" value={confirmed.length} tone={confirmed.length ? "alarm" : "ok"} />
        <Stat label="Deck Log" value={perBook("deck")} />
        <Stat label="Engine Log" value={perBook("engine")} />
        <Stat label="Not synced yet" value={unsynced} tone={unsynced ? "caution" : undefined} />
      </div>
      <p className="mb-3 text-xs text-muted">
        Ship's time {zoneLabel(q.data.utc_offset_min)} · watches 00-04 to 20-24 · last received{" "}
        <span className="font-mono text-ink">{age(q.data.last_received_at, now)}</span>
      </p>

      {groups.length === 0 ? (
        <Empty>
          Every finished watch from {bookDate(q.data.start)} to {bookDate(q.data.end)} has an entry.
        </Empty>
      ) : (
        <div className="min-h-0 flex-1 overflow-auto rounded-2xl border border-line bg-surface shadow-card">
          <table className="w-full border-collapse text-sm">
            <thead className="sticky top-0 z-10 bg-raised text-left text-[11px] uppercase tracking-wider text-muted shadow-[inset_0_-1px_0_theme(colors.line)]">
              <tr>
                <th className="w-36 px-4 py-2 font-medium">Ship's date</th>
                <th className="w-48 px-4 py-2 font-medium">Book</th>
                <th className="w-32 px-4 py-2 font-medium">Watch</th>
                <th className="px-4 py-2 font-medium">Status</th>
              </tr>
            </thead>
            <tbody>
              {groups.flatMap(([day, rows]) =>
                rows.map((a, i) => (
                  <tr key={`${day}-${a.book}-${a.watch}`} className="border-t border-line">
                    <td className="px-4 py-2 font-mono">{i === 0 ? bookDate(day) : ""}</td>
                    <td className="px-4 py-2">{BOOK_LABEL(a.book)}</td>
                    <td className="px-4 py-2 font-mono">
                      {watchHours(a.watch)}
                    </td>
                    <td className={`px-4 py-2 ${a.after_last_sync ? "text-caution" : "text-alarm"}`}>
                      {a.after_last_sync ? "Not synced yet" : "No entry"}
                    </td>
                  </tr>
                )),
              )}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
