import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import {
  BOOKS,
  type Book,
  type CountersignState,
  type FleetApi,
  type FleetEntry,
  type FleetLogbook,
  type FleetPage,
  type FleetVessel,
  type VesselOverview,
} from "../api/fleet";
import {
  age,
  bookDate,
  fieldValue,
  isoDate,
  latLon,
  rankLabel,
  shipDateTime,
  shipTime,
  shortHash,
  zoneLabel,
} from "../lib/format";
import { OverdueCountersigns, UnreadOrders } from "./AlertSections";
import { MissingWatchAlerts } from "./MissingWatchAlerts";
import { CrewView } from "./CrewView";
import { InspectionView } from "./InspectionView";
import { TmsaDashboard } from "./TmsaDashboard";
import { useFleetOverview } from "./OfficeDashboardView";
import { ShoreDashboard } from "./ShoreDashboard";
import { NAV, ShoreLayout, type ShoreView } from "./ShoreLayout";
import { SAMPLE_META } from "../api/sample";
import { PdfButtons } from "./PdfButtons";
import { Empty, Stat } from "./ui";

// Fleet log: the office's read-only view of what each ship has synced.
// Left, the fleet; right, one vessel's book for a period, one group per page
// (one book, one ship's date) with the master's countersignature state.

const ZONES = Array.from({ length: 27 }, (_, i) => (i - 12) * 60);
const MAX_DAYS = 31;

type View = ShoreView;

interface Props {
  api: FleetApi;
  /** Injected for tests; the default range is the last seven days up to today. */
  now?: Date;
  onSignOut?: () => void;
  initialView?: View;
  /** True while the invented sample fleet is shown instead of the office server. */
  sample?: boolean;
  onSample?: (on: boolean) => void;
}

export function FleetDashboard({ api, now = new Date(), onSignOut, initialView = "overview", sample, onSample }: Props) {
  const vessels = useQuery({ queryKey: ["fleet", "vessels"], queryFn: () => api.getVessels(), refetchInterval: 60_000 });
  const [selected, setSelected] = useState<string | null>(null);
  const vesselId = selected ?? vessels.data?.[0]?.vessel_id ?? null;
  const vessel = vessels.data?.find((v) => v.vessel_id === vesselId) ?? null;

  const [view, setView] = useState<View>(initialView);
  const [book, setBook] = useState<Book>("deck");
  const [from, setFrom] = useState(() => isoDate(new Date(now.getTime() - 6 * 86_400_000)));
  const [to, setTo] = useState(() => isoDate(now));
  // Each ship keeps its own clock: the overview and the alerts cut the day by it.
  const [zones, setZones] = useState<Record<string, number>>({});
  const utcOffsetMin = (vesselId && zones[vesselId]) || 0;
  const setUtcOffsetMin = (z: number) => vesselId && setZones((all) => ({ ...all, [vesselId]: z }));
  const overview = useFleetOverview(api, zones);
  const [signedOnly, setSignedOnly] = useState(true);
  const [search, setSearch] = useState("");

  const days = Math.round((Date.parse(to) - Date.parse(from)) / 86_400_000) + 1;
  const rangeError = !from || !to ? "Choose both dates" : days < 1 ? "'To' is before 'From'" : days > MAX_DAYS ? `At most ${MAX_DAYS} days at a time` : null;

  const logbook = useQuery({
    queryKey: ["fleet", "logbook", vesselId, book, from, to, utcOffsetMin, signedOnly],
    queryFn: () => api.getLogbook({ vesselId: vesselId!, book, from, to, utcOffsetMin, signedOnly }),
    enabled: vesselId !== null && rangeError === null && view === "logbook",
  });

  const title = NAV.find((n) => n.id === view)?.label ?? "";

  return (
    <ShoreLayout
      view={view}
      onView={setView}
      sample={sample}
      onSample={onSample}
      onSignOut={onSignOut}
      fleet={
        <VesselSidebar
          vessels={vessels.data}
          loading={vessels.isPending}
          error={vessels.error}
          selected={vesselId}
          onSelect={setSelected}
          now={now}
          overview={overview.data?.vessels}
        />
      }
      header={
        <>
          <div className="flex items-start justify-between gap-6">
            <div>
              <h1 className="text-2xl font-semibold tracking-tight text-ink">
                {view === "overview" ? "Fleet overview" : title}
              </h1>
              <p className="mt-1 text-sm text-muted">
                {view === "overview"
                  ? "What each ship has synced, and what needs the office's attention."
                  : vessel
                    ? (
                        <>
                          {vessel.name} <span className="num ml-1">IMO {vessel.vessel_id}</span>
                        </>
                      )
                    : "No vessel selected"}
              </p>
            </div>
            {view === "logbook" && logbook.data && <MirrorLine log={logbook.data} now={now} />}
            {view === "logbook" && vesselId && !rangeError && (
              <PdfButtons
                api={api}
                vesselId={vesselId}
                book={book}
                from={from}
                to={to}
                utcOffsetMin={utcOffsetMin}
                label={BOOKS.find((b) => b.id === book)?.label ?? book}
              />
            )}
          </div>

          <div className={`mt-5 flex flex-wrap items-end gap-3 ${view === "overview" || view === "crew" ? "hidden" : ""}`}>
            {(view === "logbook" || view === "inspection") && (
              <Control label="Book">
                <select className={inputCls + " w-60"} value={book} onChange={(e) => setBook(e.target.value as Book)}>
                  {BOOKS.map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.label}
                    </option>
                  ))}
                </select>
              </Control>
            )}
            <Control label="From (ship's date)">
              <input type="date" className={inputCls} value={from} max={to} onChange={(e) => setFrom(e.target.value)} />
            </Control>
            <Control label="To">
              <input type="date" className={inputCls} value={to} min={from} onChange={(e) => setTo(e.target.value)} />
            </Control>
            <Control label="Ship's time">
              <select className={inputCls + " w-28"} value={utcOffsetMin} onChange={(e) => setUtcOffsetMin(Number(e.target.value))}>
                {ZONES.map((z) => (
                  <option key={z} value={z}>
                    {zoneLabel(z)}
                  </option>
                ))}
              </select>
            </Control>
            {view === "logbook" && (
              <>
                <Control label="Search">
                  <input
                    type="search"
                    className={inputCls + " w-56"}
                    placeholder="Code, entry, remarks, officer"
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                  />
                </Control>
                <label className="flex h-10 cursor-pointer select-none items-center gap-2 rounded-xl border border-line bg-surface px-3 text-sm shadow-card">
                  <input type="checkbox" className="accent-accent" checked={signedOnly} onChange={(e) => setSignedOnly(e.target.checked)} />
                  Signed entries only
                </label>
              </>
            )}
          </div>
          {rangeError && <p className="mt-2 text-sm text-alarm">{rangeError}</p>}
        </>
      }
    >
      {view === "overview" ? (
        <ShoreDashboard
          api={api}
          zones={zones}
          now={now}
          sample={sample}
          meta={sample ? SAMPLE_META : undefined}
          onUseSample={onSample ? () => onSample(true) : undefined}
          onOpenVessel={(id) => {
            setSelected(id);
            setView("alerts");
          }}
        />
      ) : vesselId === null ? (
        <Empty>{vessels.isPending ? "Loading the fleet…" : "No vessels are configured on the office server."}</Empty>
      ) : view === "crew" ? (
        <CrewView api={api} vesselId={vesselId} vesselName={vessel?.name ?? vesselId} />
      ) : rangeError ? null : view === "tmsa" ? (
        <TmsaDashboard api={api} vesselId={vesselId} from={from} to={to} utcOffsetMin={utcOffsetMin} />
      ) : view === "inspection" ? (
        <InspectionView api={api} vesselId={vesselId} book={book} from={from} to={to} utcOffsetMin={utcOffsetMin} now={now} />
      ) : view === "alerts" ? (
        <div className="min-h-0 flex-1 overflow-auto">
          <MissingWatchAlerts api={api} vesselId={vesselId} from={from} to={to} utcOffsetMin={utcOffsetMin} now={now} />
          <OverdueCountersigns api={api} vesselId={vesselId} from={from} to={to} utcOffsetMin={utcOffsetMin} now={now} />
          <UnreadOrders api={api} vesselId={vesselId} utcOffsetMin={utcOffsetMin} />
        </div>
      ) : logbook.isPending ? (
        <Empty>Loading {BOOKS.find((b) => b.id === book)?.label}…</Empty>
      ) : logbook.error ? (
        <Empty tone="alarm">{logbook.error.message}</Empty>
      ) : (
        <LogbookView log={logbook.data} search={search} />
      )}
    </ShoreLayout>
  );
}

const inputCls =
  "h-10 rounded-xl border border-line bg-surface px-3 text-sm text-ink shadow-card focus:border-accent focus:outline-none";

function Control({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="flex flex-col gap-1">
      <span className="text-xs font-medium text-muted">{label}</span>
      {children}
    </label>
  );
}

// --- sidebar ---------------------------------------------------------------

function VesselSidebar(props: {
  vessels: FleetVessel[] | undefined;
  loading: boolean;
  error: Error | null;
  selected: string | null;
  onSelect: (id: string) => void;
  now: Date;
  overview?: VesselOverview[];
}) {
  const [filter, setFilter] = useState("");
  const shown = (props.vessels ?? []).filter(
    (v) => !filter || v.name.toLowerCase().includes(filter.toLowerCase()) || v.vessel_id.includes(filter),
  );
  return (
    <>
      <p className="px-6 pb-2 text-xs font-medium text-muted">Fleet {props.vessels ? `· ${props.vessels.length}` : ""}</p>
      <div className="px-4 pb-3">
        <input
          type="search"
          aria-label="Filter vessels"
          placeholder="Vessel or IMO"
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
          className="h-9 w-full rounded-xl border border-line bg-canvas px-3 text-sm text-ink placeholder:text-muted focus:border-accent focus:outline-none"
        />
      </div>
      <nav className="min-h-0 flex-1 overflow-y-auto px-3" aria-label="Vessels">
        {props.loading && <p className="px-3 py-2 text-sm text-muted">Loading…</p>}
        {props.error && <p className="px-3 py-2 text-sm text-alarm">{props.error.message}</p>}
        {shown.map((v) => {
          const active = v.vessel_id === props.selected;
          const o = props.overview?.find((x) => x.vessel_id === v.vessel_id);
          return (
            <button
              key={v.vessel_id}
              type="button"
              aria-current={active ? "true" : undefined}
              onClick={() => props.onSelect(v.vessel_id)}
              className={`mb-1 flex w-full flex-col rounded-xl px-4 py-3.5 text-left transition-colors ${
                active ? "bg-raised ring-1 ring-line" : "hover:bg-raised/70"
              }`}
            >
              <span className="flex items-center justify-between gap-2">
                <span className="truncate text-sm font-medium text-ink">{v.name}</span>
                {o && o.urgent > 0 && (
                  <span className="num rounded-full bg-alarm-soft px-2 text-[11px] font-semibold text-alarm" title="Urgent alerts">
                    {o.urgent}
                  </span>
                )}
              </span>
              <span className="mt-0.5 flex justify-between text-[11px] text-muted">
                <span className="num">IMO {v.vessel_id}</span>
                <span className={`num ${o?.sync_stale ? "text-caution" : ""}`} title={v.last_received_at ?? "Never synced"}>
                  {o?.sync_stale && "stale · "}
                  {age(v.last_received_at, props.now)}
                </span>
              </span>
            </button>
          );
        })}
      </nav>
    </>
  );
}

// --- logbook ---------------------------------------------------------------

function MirrorLine({ log, now }: { log: FleetLogbook; now: Date }) {
  return (
    <p className="text-right text-xs text-muted">
      Office mirror through event <span className="font-mono text-ink">#{log.mirror_head.sequence}</span>
      <br />
      Last received <span className="font-mono text-ink">{age(log.last_received_at, now)}</span>
    </p>
  );
}

function matches(e: FleetEntry, q: string): boolean {
  if (!q) return true;
  const hay = [e.entry_code, e.title, e.remarks, e.signature?.signer_name ?? "", ...Object.keys(e.fields)]
    .join(" ")
    .toLowerCase();
  return hay.includes(q.toLowerCase());
}

function LogbookView({ log, search }: { log: FleetLogbook; search: string }) {
  const pages = useMemo(
    () => log.pages.map((p) => ({ ...p, entries: p.entries.filter((e) => matches(e, search.trim())) })),
    [log, search],
  );
  const stats = useMemo(() => {
    const count = (s: CountersignState) => log.pages.filter((p) => p.countersign_state === s).length;
    return {
      pages: log.pages.length,
      entries: log.pages.reduce((n, p) => n + p.entries.length, 0),
      unsigned: log.pages.reduce((n, p) => n + p.unsigned_count, 0),
      valid: count("valid"),
      notValid: count("stale") + count("invalid"),
      none: count("none"),
      officeRevisions: log.pages.reduce((n, p) => n + p.entries.reduce((m, e) => m + e.office_revisions, 0), 0),
    };
  }, [log]);

  return (
    <>
      <div className="mb-4 grid grid-cols-6 gap-3">
        <Stat label="Pages" value={stats.pages} />
        <Stat label={log.signed_only ? "Signed entries" : "Entries"} value={stats.entries} />
        <Stat label="Awaiting signature" value={stats.unsigned} tone={stats.unsigned ? "caution" : undefined} />
        <Stat label="Countersigned" value={stats.valid} tone={stats.valid ? "ok" : undefined} />
        <Stat label="Countersign not valid" value={stats.notValid} tone={stats.notValid ? "alarm" : undefined} />
        <Stat label="Office revisions" value={stats.officeRevisions} />
      </div>

      {log.pages.length === 0 ? (
        <Empty>
          No {BOOKS.find((b) => b.id === log.book_type)?.label} entries from {bookDate(log.start)} to {bookDate(log.end)} in
          the office mirror.
        </Empty>
      ) : (
        <div className="min-h-0 flex-1 overflow-auto rounded-lg border border-line bg-surface">
          <table className="w-full border-collapse text-sm">
            <thead className="sticky top-0 z-10 bg-canvas text-left text-xs text-muted shadow-[inset_0_-1px_0_theme(colors.line)]">
              <tr>
                <Th className="w-24">Time</Th>
                <Th className="w-36">Code</Th>
                <Th>Entry</Th>
                <Th>Data</Th>
                <Th className="w-40">Position</Th>
                <Th className="w-56">Signed by</Th>
                <Th className="w-28">Status</Th>
              </tr>
            </thead>
            {pages.map((p) => (
              <PageGroup key={p.date} page={p} utcOffsetMin={log.utc_offset_min} hidden={log.signed_only} />
            ))}
          </table>
        </div>
      )}
    </>
  );
}

function Th({ children, className = "" }: { children: React.ReactNode; className?: string }) {
  return <th className={`px-4 py-3.5 font-medium ${className}`}>{children}</th>;
}

function PageGroup({ page, utcOffsetMin, hidden }: { page: FleetPage; utcOffsetMin: number; hidden: boolean }) {
  return (
    <tbody>
      <tr className="border-t border-line bg-canvas/70">
        <td colSpan={7} className="px-3 py-2">
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
            <span className="font-mono text-sm font-medium">{bookDate(page.date)}</span>
            <span className="text-xs text-muted">{zoneLabel(utcOffsetMin)}</span>
            <CountersignBadge page={page} utcOffsetMin={utcOffsetMin} />
            {page.unsigned_count > 0 && (
              <span className="text-xs text-caution">
                {page.unsigned_count} {page.unsigned_count === 1 ? "entry" : "entries"} awaiting signature
                {hidden ? " (not shown)" : ""}
              </span>
            )}
          </div>
        </td>
      </tr>
      {page.entries.map((e) => (
        <EntryRow key={e.entry_id} e={e} utcOffsetMin={utcOffsetMin} />
      ))}
    </tbody>
  );
}

function CountersignBadge({ page, utcOffsetMin }: { page: FleetPage; utcOffsetMin: number }) {
  const cs = page.countersignature;
  switch (page.countersign_state) {
    case "valid":
      return (
        <span className="inline-flex items-center gap-2 rounded-full bg-ok-soft px-2 py-0.5 text-xs text-ok">
          <span className="font-medium">Countersigned</span>
          {cs && (
            <span className="text-ink">
              {cs.master_name}, {rankLabel(cs.master_rank)} · {shipDateTime(cs.signed_at, utcOffsetMin)} ·{" "}
              <span className="font-mono" title={cs.sign_hash}>
                {shortHash(cs.sign_hash)}
              </span>
            </span>
          )}
        </span>
      );
    case "stale":
      return (
        <span className="rounded-full bg-alarm-soft px-2 py-0.5 text-xs font-medium text-alarm" title={cs?.sign_hash}>
          Countersignature NOT VALID: page changed after the master signed
        </span>
      );
    case "invalid":
      return (
        <span className="rounded-full bg-alarm-soft px-2 py-0.5 text-xs font-medium text-alarm">
          Countersignature NOT VALID: hash chain does not check out
        </span>
      );
    default:
      return <span className="rounded-full bg-raised px-2 py-0.5 text-xs text-muted">Not countersigned</span>;
  }
}

const STATUS: Record<FleetEntry["status"], { label: string; cls: string }> = {
  signed: { label: "Signed", cls: "bg-ok-soft text-ok" },
  pending: { label: "Draft", cls: "bg-caution-soft text-caution" },
  approved: { label: "Approved", cls: "bg-caution-soft text-caution" },
  amended: { label: "Corrected", cls: "bg-caution-soft text-caution" },
  dismissed: { label: "Dismissed", cls: "bg-raised text-muted" },
};

function EntryRow({ e, utcOffsetMin }: { e: FleetEntry; utcOffsetMin: number }) {
  const fields = Object.entries(e.fields);
  const status = STATUS[e.status];
  return (
    <tr className="border-t border-line align-top hover:bg-accent-soft/40">
      <td className="num px-3 py-3.5">{shipTime(e.occurred_at, utcOffsetMin)}</td>
      <td className="px-4 py-3.5 font-mono text-xs text-info">{e.entry_code}</td>
      <td className="px-4 py-3.5">
        <p>{e.title}</p>
        {e.remarks && <p className="mt-0.5 text-xs text-muted">{e.remarks}</p>}
      </td>
      <td className="px-4 py-3.5">
        {fields.length === 0 ? (
          <span className="text-muted">—</span>
        ) : (
          <dl className="flex max-w-xl flex-wrap gap-x-4 gap-y-0.5 text-xs">
            {fields.map(([k, v]) => (
              <div key={k} className="flex gap-1.5">
                <dt className="text-muted">{k.replace(/_/g, " ")}</dt>
                <dd className="font-mono" title={v.source_ref ? `${v.source}: ${v.source_ref}` : v.source}>
                  {fieldValue(v)}
                </dd>
              </div>
            ))}
          </dl>
        )}
      </td>
      <td className="num whitespace-nowrap px-4 py-3.5 text-xs">
        {e.latitude !== null && e.longitude !== null ? (
          <>
            {latLon(e.latitude, "lat")}
            <br />
            {latLon(e.longitude, "lon")}
          </>
        ) : (
          <span className="text-muted" title="No position in the navigation snapshot">
            {e.nmea_status.replace(/_/g, " ")}
          </span>
        )}
      </td>
      <td className="px-4 py-3.5 text-xs">
        {e.signature ? (
          <>
            <p className="text-sm">{e.signature.signer_name}</p>
            <p className="text-muted">
              {rankLabel(e.signature.signer_rank)} · {shipDateTime(e.signature.signed_at, utcOffsetMin)}
            </p>
            <p className="font-mono text-muted" title={e.signature.sign_hash}>
              {shortHash(e.signature.sign_hash)}
            </p>
          </>
        ) : (
          <span className="text-muted">Not signed</span>
        )}
      </td>
      <td className="px-4 py-3.5">
        <span className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${status.cls}`}>{status.label}</span>
        <span className="ml-1 font-mono text-[11px] text-muted">r{e.revision}</span>
        {e.office_revisions > 0 && (
          <p className="mt-1 text-[11px] text-info" title="Office correction revisions kept beside the ship record">
            {e.office_revisions} office rev.
          </p>
        )}
      </td>
    </tr>
  );
}
