import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { BOOKS, type FleetApi, type TmsaElementReadiness, type TmsaEvidence } from "../api/fleet";
import { bookDate, shipDateTime, zoneLabel } from "../lib/format";
import { Empty } from "./ui";

// TMSA evidence view. For one ship and a period it lists the 13 TMSA elements with the signed records the ship
// has that map to each (a Pelorus rule) or that an officer tagged on board. The bar is evidence coverage
// (internal): the share of the element's recurring record types that have a signed record in the period.
// It is not a TMSA assessment, a stage, a vetting result or a statement of compliance, and it says so.

interface Props {
  api: FleetApi;
  vesselId: string;
  from: string;
  to: string;
  utcOffsetMin: number;
}

export function TmsaDashboard({ api, vesselId, from, to, utcOffsetMin }: Props) {
  const q = useQuery({
    queryKey: ["fleet", "tmsa", vesselId, from, to, utcOffsetMin],
    queryFn: () => api.getTmsaReadiness({ vesselId, from, to, utcOffsetMin }),
  });
  if (q.isPending) return <Empty>Collecting evidence…</Empty>;
  if (q.error) return <Empty tone="alarm">{q.error.message}</Empty>;
  const r = q.data;

  return (
    <div className="min-h-0 flex-1 overflow-auto">
      <div className="mb-4 flex items-start justify-between gap-6 rounded-2xl border border-line bg-surface shadow-card px-4 py-3">
        <div>
          <p className="text-[11px] font-medium uppercase tracking-[0.14em] text-accent">TMSA evidence · internal readiness</p>
          <p className="mt-1 text-sm">
            {bookDate(from)} to {bookDate(to)} · ship's time {zoneLabel(utcOffsetMin)} · signed records only
          </p>
          <p className="mt-1 max-w-3xl text-xs text-muted">
            Evidence coverage (internal), not a TMSA assessment: Pelorus counts signed records that map to each element. Stages and
            KPIs are the company's own assessment and are not scored here.
          </p>
        </div>
        <div className="shrink-0 text-right">
          <p className="text-[11px] uppercase tracking-wider text-muted">Evidence coverage</p>
          <p className="font-mono text-3xl">{r.overall_pct === null ? "—" : `${r.overall_pct}%`}</p>
        </div>
      </div>
      <ol className="flex flex-col gap-3">
        {r.elements.map((el) => (
          <ElementCard key={el.number} el={el} api={api} vesselId={vesselId} from={from} to={to} utcOffsetMin={utcOffsetMin} />
        ))}
      </ol>
    </div>
  );
}

function ElementCard({ el, api, vesselId, from, to, utcOffsetMin }: Props & { el: TmsaElementReadiness }) {
  const [open, setOpen] = useState(false);
  const all = useQuery({
    queryKey: ["fleet", "tmsa-evidence", vesselId, el.number, from, to, utcOffsetMin],
    queryFn: () => api.getTmsaEvidence({ vesselId, element: el.number, from, to, utcOffsetMin }),
    enabled: open,
  });
  const total = el.mapped_count + el.manual_count;
  const shown = open && all.data ? all.data : el.latest;

  return (
    <li className="rounded-2xl border border-line bg-surface shadow-card px-4 py-3" aria-label={`TMSA element ${el.number}`}>
      <div className="flex items-start gap-4">
        <span className="w-8 shrink-0 font-mono text-lg text-muted">{el.number}</span>
        <div className="min-w-0 flex-1">
          <p className="font-medium">{el.title}</p>
          <p className="text-xs text-muted">{el.summary}</p>
        </div>
        <div className="w-64 shrink-0">
          <Coverage el={el} />
          <p className="mt-1 text-right text-[11px] text-muted">
            {total} signed {total === 1 ? "record" : "records"}
            {el.manual_count > 0 && ` · ${el.manual_count} tagged by officers`}
          </p>
        </div>
      </div>

      {el.rules.length > 0 && (
        <ul className="mt-2 ml-12 flex flex-wrap gap-1.5">
          {el.rules.map((rule) => (
            <li
              key={rule.rule_id}
              title={rule.scored ? "Counted in the coverage figure" : "Event-driven: nothing to show is not a gap"}
              className={`rounded border px-2 py-0.5 text-[11px] ${
                rule.count > 0 ? "border-ok/40 text-ok" : rule.scored ? "border-caution/50 text-caution" : "border-line text-muted"
              }`}
            >
              {rule.label} · {rule.count}
            </li>
          ))}
        </ul>
      )}

      {shown.length > 0 && (
        <ul className="mt-3 ml-12 flex flex-col divide-y divide-line border-t border-line">
          {shown.map((e) => (
            <EvidenceRow key={`${e.ref_id}-${e.tag_id ?? e.rule_id}`} e={e} utcOffsetMin={utcOffsetMin} />
          ))}
        </ul>
      )}
      {total > el.latest.length && (
        <button
          type="button"
          onClick={() => setOpen((o) => !o)}
          className="mt-2 ml-12 text-xs font-medium text-accent hover:underline"
        >
          {open ? "Show latest only" : `Show all ${total}`}
        </button>
      )}
      {open && all.isPending && <p className="mt-2 ml-12 text-xs text-muted">Loading…</p>}
      {open && all.error && <p className="mt-2 ml-12 text-xs text-alarm">{all.error.message}</p>}
    </li>
  );
}

function Coverage({ el }: { el: TmsaElementReadiness }) {
  if (el.coverage_pct === null) {
    return (
      <p className="text-right text-xs text-muted">
        {el.rules.length === 0 ? "No shipboard record type mapped" : "Event-driven records, no coverage figure"}
      </p>
    );
  }
  const tone = el.coverage_pct >= 75 ? "bg-ok" : el.coverage_pct >= 40 ? "bg-caution" : "bg-alarm";
  return (
    <div className="flex items-center gap-2">
      <div
        role="progressbar"
        aria-label={`Evidence coverage, element ${el.number}`}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={el.coverage_pct}
        className="h-2 flex-1 overflow-hidden rounded-full bg-raised"
      >
        <div className={`h-full ${tone}`} style={{ width: `${el.coverage_pct}%` }} />
      </div>
      <span className="w-10 text-right font-mono text-sm">{el.coverage_pct}%</span>
    </div>
  );
}

function EvidenceRow({ e, utcOffsetMin }: { e: TmsaEvidence; utcOffsetMin: number }) {
  const where = e.kind === "order" ? "Master's order" : (BOOKS.find((b) => b.id === e.book)?.label ?? e.book);
  return (
    <li className="flex items-baseline gap-3 py-1.5 text-sm">
      <span className="w-40 shrink-0 font-mono text-xs text-muted">{shipDateTime(e.occurred_at, utcOffsetMin)}</span>
      <span className="min-w-0 flex-1">
        <span>{e.title}</span>
        <span className="ml-2 text-xs text-muted">
          {where}
          {e.entry_code && ` · ${e.entry_code}`}
          {e.signed_by && ` · signed ${e.signed_by}`}
        </span>
        {e.tag_note && <span className="block text-xs text-muted">“{e.tag_note}”</span>}
      </span>
      <span
        className={`shrink-0 rounded border px-1.5 py-0.5 text-[10px] uppercase tracking-wider ${
          e.via === "manual" ? "border-accent/50 text-accent" : "border-line text-muted"
        }`}
      >
        {e.via === "manual" ? `Tagged · ${e.tagged_by_name ?? "officer"}` : (e.rule_label ?? "Mapped")}
      </span>
    </li>
  );
}
