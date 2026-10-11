import { useQueries } from "@tanstack/react-query";
import { useMemo } from "react";
import type { FleetApi, FleetEntry, VesselOverview } from "../api/fleet";
import type { SampleVesselMeta } from "../api/sample";
import { age, isoDate, latLon, shipTime, zoneLabel } from "../lib/format";
import { useFleetOverview } from "./OfficeDashboardView";
import { Badge, Empty, type BadgeTone } from "./ui";

// Fleet overview of Pelorus Shore: KPI cards, one card per ship, the alert
// breakdown and the latest deck log entries across the fleet. Read-only.

interface Props {
  api: FleetApi;
  /** Ship's UTC offset in minutes by IMO number; a ship not listed is read in UTC. */
  zones: Record<string, number>;
  now: Date;
  sample?: boolean;
  /** Flag and type are not in the office API yet; only the sample fleet has them. */
  meta?: Record<string, SampleVesselMeta>;
  onOpenVessel: (vesselId: string) => void;
  onUseSample?: () => void;
}

function status(v: VesselOverview): { tone: BadgeTone; label: string } {
  if (!v.last_received_at) return { tone: "info", label: "Never synced" };
  if (v.urgent > 0) return { tone: "alarm", label: `${v.urgent} urgent` };
  if (v.sync_stale) return { tone: "caution", label: "Sync stale" };
  return { tone: "ok", label: "All clear" };
}

export function ShoreDashboard({ api, zones, now, sample, meta = {}, onOpenVessel, onUseSample }: Props) {
  const q = useFleetOverview(api, zones);
  if (q.isPending) return <Empty>Loading the fleet…</Empty>;
  if (q.error) return <Empty tone="alarm">{q.error.message}</Empty>;

  const { vessels, days, grace_hours, unread_after_min, sync_stale_hours } = q.data;
  if (vessels.length === 0) {
    return (
      <Empty>
        <div className="text-center">
          <p>No vessels are configured on the office server.</p>
          {onUseSample && (
            <button
              type="button"
              onClick={onUseSample}
              className="mt-4 h-10 rounded-xl bg-accent px-5 text-sm font-medium text-surface shadow-card transition-colors hover:bg-accent-strong"
            >
              Preview with sample data
            </button>
          )}
        </div>
      </Empty>
    );
  }

  const sum = (f: (v: VesselOverview) => number) => vessels.reduce((n, v) => n + f(v), 0);
  const urgent = sum((v) => v.urgent);
  const stale = vessels.filter((v) => v.sync_stale).length;
  const pending = sum((v) => v.not_synced_yet);

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-4 gap-5">
        <Kpi label="Vessels" value={vessels.length} note="in the fleet" />
        <Kpi label="Urgent alerts" value={urgent} tone={urgent ? "alarm" : "ok"} note={`${vessels.filter((v) => v.urgent > 0).length} vessel(s) affected`} />
        <Kpi label="Sync stale" value={stale} tone={stale ? "caution" : "ok"} note={`no sync for ${sync_stale_hours} h`} />
        <Kpi label="Not synced yet" value={pending} tone={pending ? "caution" : undefined} note="may be fixed on board" />
      </div>

      <section aria-label="Vessels">
        <h2 className="mb-3 text-base font-semibold text-ink">Vessels</h2>
        <div className="grid grid-cols-3 gap-5">
          {vessels.map((v) => (
            <VesselCard key={v.vessel_id} v={v} now={now} meta={meta[v.vessel_id]} sample={sample} onOpen={() => onOpenVessel(v.vessel_id)} />
          ))}
        </div>
      </section>

      <Card title="Alerts by vessel" note={`Last ${days} ship's days · engine log pages overdue ${grace_hours} h after the ship's day · orders unread ${unread_after_min} min after issue`}>
        <table className="w-full border-collapse text-sm">
          <thead className="text-left text-xs text-muted">
            <tr>
              <Th>Vessel</Th>
              <Th>Last sync</Th>
              <Th>Ship's time</Th>
              <Th right>Missing watches</Th>
              <Th right>Countersign overdue</Th>
              <Th right>Orders unread</Th>
              <Th right>Not synced yet</Th>
              <Th right>Urgent</Th>
            </tr>
          </thead>
          <tbody>
            {vessels.map((v) => (
              <tr key={v.vessel_id} className="border-t border-line transition-colors hover:bg-canvas">
                <td className="px-6 py-4">
                  <button type="button" onClick={() => onOpenVessel(v.vessel_id)} className="text-left font-medium text-ink hover:text-accent">
                    {v.name}
                  </button>
                  <span className="num ml-2 text-xs text-muted">IMO {v.vessel_id}</span>
                </td>
                <td className="px-6 py-4">
                  <span className="num" title={v.last_received_at ?? "Never synced"}>
                    {age(v.last_received_at, now)}
                  </span>
                  {v.sync_stale && (
                    <span className="ml-2 align-middle">
                      <Badge tone="caution">Sync stale</Badge>
                    </span>
                  )}
                </td>
                <td className="num px-6 py-4 text-muted">{zoneLabel(v.utc_offset_min)}</td>
                <Count n={v.missing_watches} />
                <Count n={v.countersign_overdue} />
                <Count n={v.unread_orders} />
                <Count n={v.not_synced_yet} tone="caution" />
                <td className={`num px-6 py-4 text-right font-semibold ${v.urgent ? "text-alarm" : "text-ok"}`}>{v.urgent}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>

      <RecentEntries api={api} vessels={vessels} zones={zones} now={now} sample={sample} />
    </div>
  );
}

function Kpi({ label, value, note, tone }: { label: string; value: number; note: string; tone?: "ok" | "caution" | "alarm" }) {
  const color = tone === "ok" ? "text-ok" : tone === "caution" ? "text-caution" : tone === "alarm" ? "text-alarm" : "text-ink";
  return (
    <div className="rounded-2xl border border-line bg-surface p-6 shadow-card">
      <p className="text-sm font-medium text-muted">{label}</p>
      <p className={`num mt-3 text-4xl font-semibold tracking-tight ${color}`}>{value}</p>
      <p className="mt-2 text-xs text-muted">{note}</p>
    </div>
  );
}

function VesselCard({
  v,
  now,
  meta,
  sample,
  onOpen,
}: {
  v: VesselOverview;
  now: Date;
  meta?: SampleVesselMeta;
  sample?: boolean;
  onOpen: () => void;
}) {
  const s = status(v);
  return (
    <article className="flex flex-col rounded-2xl border border-line bg-surface p-6 shadow-card">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h3 className="text-lg font-semibold tracking-tight text-ink">{v.name}</h3>
          <p className="num mt-0.5 text-xs text-muted">IMO {v.vessel_id}</p>
        </div>
        <Badge tone={s.tone}>{s.label}</Badge>
      </div>
      {meta && (
        <p className="mt-3 text-sm text-muted">
          {meta.type} · {meta.flag}
          <span className="block">{meta.route}</span>
        </p>
      )}
      <dl className="mt-5 grid grid-cols-3 gap-3 border-t border-line pt-4 text-sm">
        <Mini label="Missing watches" n={v.missing_watches} />
        <Mini label="Countersign overdue" n={v.countersign_overdue} />
        <Mini label="Orders unread" n={v.unread_orders} />
      </dl>
      <div className="mt-5 flex items-center justify-between gap-3 text-xs text-muted">
        <span>
          Last sync <span className="num font-medium text-ink">{age(v.last_received_at, now)}</span>
          {sample ? <span className="ml-1">· sample</span> : null}
        </span>
        <button
          type="button"
          onClick={onOpen}
          aria-label={`Open alerts for IMO ${v.vessel_id}`}
          className="h-8 rounded-lg bg-accent-soft px-3 text-xs font-medium text-accent-strong transition-colors hover:bg-accent hover:text-surface"
        >
          Open alerts
        </button>
      </div>
    </article>
  );
}

function Mini({ label, n }: { label: string; n: number }) {
  return (
    <div>
      <dd className={`num text-xl font-semibold ${n ? "text-alarm" : "text-ink"}`}>{n}</dd>
      <dt className="mt-0.5 text-[11px] leading-tight text-muted">{label}</dt>
    </div>
  );
}

export function Card({ title, note, right, children }: { title: string; note?: string; right?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section className="overflow-hidden rounded-2xl border border-line bg-surface shadow-card">
      <header className="flex items-start justify-between gap-6 px-6 pb-4 pt-5">
        <div>
          <h2 className="text-base font-semibold text-ink">{title}</h2>
          {note && <p className="mt-1 text-xs text-muted">{note}</p>}
        </div>
        {right}
      </header>
      <div className="overflow-x-auto">{children}</div>
    </section>
  );
}

function Th({ children, right }: { children: React.ReactNode; right?: boolean }) {
  return <th className={`border-t border-line bg-canvas px-6 py-3 font-medium ${right ? "text-right" : ""}`}>{children}</th>;
}

function Count({ n, tone = "alarm" }: { n: number; tone?: "alarm" | "caution" }) {
  return (
    <td className={`num px-6 py-4 text-right ${n === 0 ? "text-muted" : tone === "alarm" ? "font-medium text-alarm" : "font-medium text-caution"}`}>{n}</td>
  );
}

// --- latest deck log entries across the fleet --------------------------------

const ENTRY_STATUS: Record<FleetEntry["status"], { label: string; tone: BadgeTone }> = {
  signed: { label: "Signed", tone: "ok" },
  pending: { label: "Draft", tone: "caution" },
  approved: { label: "Approved", tone: "accent" },
  amended: { label: "Corrected", tone: "caution" },
  dismissed: { label: "Dismissed", tone: "info" },
};

function RecentEntries({
  api,
  vessels,
  zones,
  now,
  sample,
}: {
  api: FleetApi;
  vessels: VesselOverview[];
  zones: Record<string, number>;
  now: Date;
  sample?: boolean;
}) {
  const from = isoDate(new Date(now.getTime() - 2 * 86_400_000));
  const to = isoDate(now);
  const results = useQueries({
    queries: vessels.slice(0, 12).map((v) => ({
      queryKey: ["fleet", "recent", v.vessel_id, from, to, zones[v.vessel_id] ?? 0],
      queryFn: () =>
        api.getLogbook({ vesselId: v.vessel_id, book: "deck", from, to, utcOffsetMin: zones[v.vessel_id] ?? 0, signedOnly: false }),
      refetchInterval: 60_000,
    })),
  });

  const rows = useMemo(() => {
    const all: Array<{ vessel: VesselOverview; entry: FleetEntry }> = [];
    results.forEach((r, i) => {
      for (const p of r.data?.pages ?? []) for (const entry of p.entries) if (vessels[i]) all.push({ vessel: vessels[i], entry });
    });
    return all.sort((a, b) => Date.parse(b.entry.occurred_at) - Date.parse(a.entry.occurred_at)).slice(0, 8);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [results.map((r) => r.dataUpdatedAt).join(","), vessels]);

  const loading = results.some((r) => r.isPending);
  return (
    <Card title="Latest deck log entries" note="Newest first across the fleet, as the ships last synced them" right={sample ? <Badge tone="caution">Sample data</Badge> : undefined}>
      {loading && rows.length === 0 ? (
        <p className="border-t border-line px-6 py-8 text-sm text-muted">Loading entries…</p>
      ) : rows.length === 0 ? (
        <p className="border-t border-line px-6 py-8 text-sm text-muted">No deck log entries in the office mirror for the last three days.</p>
      ) : (
        <table className="w-full border-collapse text-sm">
          <thead className="text-left text-xs text-muted">
            <tr>
              <Th>Time</Th>
              <Th>Vessel</Th>
              <Th>Entry</Th>
              <Th>Position</Th>
              <Th right>Speed</Th>
              <Th right>Course</Th>
              <Th>Status</Th>
            </tr>
          </thead>
          <tbody>
            {rows.map(({ vessel, entry: e }) => {
              const off = zones[vessel.vessel_id] ?? 0;
              const st = ENTRY_STATUS[e.status];
              const speed = e.fields.speed;
              const course = e.fields.course;
              return (
                <tr key={e.entry_id} className="border-t border-line transition-colors hover:bg-canvas">
                  <td className="num px-6 py-4 font-medium">{shipTime(e.occurred_at, off)}</td>
                  <td className="px-6 py-4">{vessel.name}</td>
                  <td className="px-6 py-4">
                    {e.title}
                    <span className="num ml-2 text-xs text-muted">{e.entry_code}</span>
                  </td>
                  <td className="num whitespace-nowrap px-6 py-4 text-xs text-muted">
                    {e.latitude !== null && e.longitude !== null ? `${latLon(e.latitude, "lat")} ${latLon(e.longitude, "lon")}` : "—"}
                  </td>
                  <td className="num px-6 py-4 text-right">{speed ? `${speed.value} kn` : "—"}</td>
                  <td className="num px-6 py-4 text-right">{course ? `${String(course.value).padStart(3, "0")}°` : "—"}</td>
                  <td className="px-6 py-4">
                    <Badge tone={st.tone}>{st.label}</Badge>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </Card>
  );
}
