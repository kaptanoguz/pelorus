import { useQuery } from "@tanstack/react-query";
import type { CountersignOverdue, FleetApi } from "../api/fleet";
import { age, bookDate, shipDateTime, zoneLabel } from "../lib/format";
import { Empty } from "./ui";

// Alerts besides the missing watches, from the same read-only mirror:
// engine log pages without a valid countersignature once the grace period
// after the ship's day is over, and orders no officer has signed as read.
// The office cannot see who is still pending on an order (the crew roster is
// not synced), so a part-read order raises no alert here.

const REASON: Record<CountersignOverdue["reason"], string> = {
  unsigned_entries: "Entries still unsigned by the officer",
  not_countersigned: "Not countersigned",
  stale: "Page changed after countersignature: NOT VALID",
  invalid: "Countersignature chain does not check out: NOT VALID",
};

interface Props {
  api: FleetApi;
  vesselId: string;
  from: string;
  to: string;
  utcOffsetMin: number;
  now: Date;
}

export function OverdueCountersigns({ api, vesselId, from, to, utcOffsetMin, now }: Props) {
  const q = useQuery({
    queryKey: ["fleet", "countersign-overdue", vesselId, from, to, utcOffsetMin],
    queryFn: () => api.getCountersignOverdue({ vesselId, from, to, utcOffsetMin }),
    refetchInterval: 60_000,
  });
  return (
    <Section title="Countersignature overdue" note="Engine Log pages: chief engineer or master">
      {q.isPending ? (
        <Empty>Loading…</Empty>
      ) : q.error ? (
        <Empty tone="alarm">{q.error.message}</Empty>
      ) : q.data.alerts.length === 0 ? (
        <Empty>No Engine Log page is waiting for a countersignature past {q.data.grace_hours} h.</Empty>
      ) : (
        <table className="w-full border-collapse text-sm">
          <tbody>
            {q.data.alerts.map((a) => (
              <tr key={a.ship_date} className="border-t border-line first:border-t-0">
                <td className="w-36 px-4 py-2 font-mono">{bookDate(a.ship_date)}</td>
                <td className="px-4 py-2">
                  {REASON[a.reason]}
                  {a.unsigned_count > 0 && <span className="ml-1 text-muted">({a.unsigned_count} of {a.entry_count})</span>}
                </td>
                <td className="w-56 px-4 py-2 font-mono text-xs text-muted">
                  due {shipDateTime(a.deadline, utcOffsetMin)} {zoneLabel(utcOffsetMin)}
                </td>
                <td className={`w-36 px-4 py-2 ${a.after_last_sync ? "text-caution" : "text-alarm"}`}>
                  {a.after_last_sync ? "Not synced yet" : "Overdue"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <Foot>Last received {age(q.data?.last_received_at ?? null, now)}</Foot>
    </Section>
  );
}

export function UnreadOrders({ api, vesselId, utcOffsetMin }: Omit<Props, "from" | "to" | "now">) {
  const q = useQuery({
    queryKey: ["fleet", "unread-orders", vesselId, utcOffsetMin],
    queryFn: () => api.getUnreadOrders({ vesselId, utcOffsetMin }),
    refetchInterval: 60_000,
  });
  return (
    <Section title="Orders unread" note="Master's standing orders and night orders">
      {q.isPending ? (
        <Empty>Loading…</Empty>
      ) : q.error ? (
        <Empty tone="alarm">{q.error.message}</Empty>
      ) : q.data.alerts.length === 0 ? (
        <Empty>Every order in force has been read by an officer, or is inside {q.data.unread_after_min} min.</Empty>
      ) : (
        <table className="w-full border-collapse text-sm">
          <tbody>
            {q.data.alerts.map((a) => (
              <tr key={a.order_id} className="border-t border-line first:border-t-0">
                <td className="px-4 py-2">
                  {a.title}
                  <span className="ml-2 text-xs text-muted">
                    {a.kind === "night" ? `Night order ${a.valid_on ? bookDate(a.valid_on) : ""}` : "Standing order"}
                  </span>
                </td>
                <td className="w-72 px-4 py-2 font-mono text-xs text-muted">
                  issued {shipDateTime(a.issued_at, utcOffsetMin)} {zoneLabel(utcOffsetMin)} by {a.issued_by_name}
                </td>
                <td className={`w-36 px-4 py-2 ${a.after_last_sync ? "text-caution" : "text-alarm"}`}>
                  {a.after_last_sync ? "Not synced yet" : "Not read"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <Foot>No officer has signed these as read. The office cannot see who is still pending on a part-read order.</Foot>
    </Section>
  );
}

function Section({ title, note, children }: { title: string; note: string; children: React.ReactNode }) {
  return (
    <section className="mt-6" aria-label={title}>
      <h2 className="mb-2 text-sm font-semibold">
        {title} <span className="ml-2 text-xs font-normal text-muted">{note}</span>
      </h2>
      <div className="overflow-hidden rounded-2xl border border-line bg-surface shadow-card">{children}</div>
    </section>
  );
}

function Foot({ children }: { children: React.ReactNode }) {
  return <p className="border-t border-line px-4 py-1.5 text-[11px] text-muted">{children}</p>;
}
