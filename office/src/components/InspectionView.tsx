import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { BOOKS, type FleetApi, type Book, type Inspection, type InspectionEntry, type InspectionPage } from "../api/fleet";
import { age, bookDate, fieldValue, latLon, rankLabel, shipDateTime, shortHash, zoneLabel } from "../lib/format";
import { PdfButtons } from "./PdfButtons";
import { Empty, Stat } from "./ui";

// Inspection mode: a read-only view for an auditor (PSC, flag, class, ISM
// internal audit, a vetting inspection). For one ship, one book and a period it
// shows what the record itself proves: the hash chain check of the office copy,
// the signed pages, who created, approved and signed each line, correction
// revisions, the countersignature state of every day and the page seals of the
// PDF. It states what the record shows. It does not rate the ship against any
// inspection scheme, and the office cannot change anything from here.

interface Props {
  api: FleetApi;
  vesselId: string;
  book: Book;
  from: string;
  to: string;
  utcOffsetMin: number;
  now: Date;
}

export function InspectionView({ api, vesselId, book, from, to, utcOffsetMin, now }: Props) {
  const [scope, setScope] = useState<"book" | "package">("book");
  const label = BOOKS.find((b) => b.id === book)?.label ?? book;
  const q = useQuery({
    queryKey: ["fleet", "inspection", vesselId, book, from, to, utcOffsetMin],
    queryFn: () => api.getInspection({ vesselId, book, from, to, utcOffsetMin, signedOnly: true }),
  });

  if (q.isPending) return <Empty>Checking the record…</Empty>;
  if (q.error) return <Empty tone="alarm">{q.error.message}</Empty>;
  const ins = q.data;

  return (
    <div className="min-h-0 flex-1 overflow-auto">
      <div className="mb-4 flex items-start justify-between gap-6 rounded-2xl border border-line bg-surface shadow-card px-4 py-3">
        <div>
          <p className="text-[11px] font-medium uppercase tracking-[0.14em] text-accent">Inspection mode · read-only</p>
          <p className="mt-1 text-sm">
            <span className="font-medium">{label}</span> · {bookDate(from)} to {bookDate(to)} · ship's time {zoneLabel(utcOffsetMin)}
          </p>
          <p className="mt-1 max-w-3xl text-xs text-muted">
            Shows what the ship's signed record proves. The office cannot change it here; a correction from the office is a separate
            revision. This view does not rate the ship against any inspection scheme.
          </p>
        </div>
        <div className="flex shrink-0 flex-col items-end gap-2">
          <div className="flex items-center gap-2">
            <label className="text-[11px] font-medium uppercase tracking-wider text-muted" htmlFor="pdf-scope">
              PDF of
            </label>
            <select
              id="pdf-scope"
              className="h-9 rounded-md border border-line bg-surface px-2.5 text-sm text-ink focus:border-accent focus:outline-none"
              value={scope}
              onChange={(e) => setScope(e.target.value as "book" | "package")}
            >
              <option value="book">This book ({label})</option>
              <option value="package">Inspection package (every book with signed entries)</option>
            </select>
          </div>
          <PdfButtons
            api={api}
            vesselId={vesselId}
            book={scope === "book" ? book : null}
            from={from}
            to={to}
            utcOffsetMin={utcOffsetMin}
            label={scope === "book" ? label : "inspection package"}
            disabled={!ins.chain.ok || (scope === "book" && !ins.seals)}
          />
        </div>
      </div>

      <ChainCard ins={ins} now={now} />

      {ins.totals && (
        <div className="mb-4 grid grid-cols-6 gap-3">
          <Stat label="Signed entries" value={ins.totals.signed_entries} />
          <Stat label="Countersigned days" value={ins.totals.countersigned_pages} tone={ins.totals.countersigned_pages ? "ok" : undefined} />
          <Stat label="Countersign not valid" value={ins.totals.countersign_not_valid_pages} tone={ins.totals.countersign_not_valid_pages ? "alarm" : undefined} />
          <Stat label="Not countersigned" value={ins.totals.not_countersigned_pages} tone={ins.totals.not_countersigned_pages ? "caution" : undefined} />
          <Stat label="Corrected entries" value={ins.totals.corrected_entries} />
          <Stat label="Awaiting signature" value={ins.totals.awaiting_signature} tone={ins.totals.awaiting_signature ? "caution" : undefined} />
        </div>
      )}

      {ins.chain.ok &&
        (ins.pages.length === 0 ? (
          <Empty>
            No {label} entries from {bookDate(from)} to {bookDate(to)} in the office copy.
          </Empty>
        ) : (
          <div className="space-y-3">
            {ins.pages.map((p) => (
              <PageCard key={p.date} page={p} utcOffsetMin={utcOffsetMin} />
            ))}
          </div>
        ))}

      {ins.seals && <Seals ins={ins} />}
    </div>
  );
}

function ChainCard({ ins, now }: { ins: Inspection; now: Date }) {
  const c = ins.chain;
  return (
    <div className={`mb-4 rounded-2xl border px-5 py-4 ${c.ok ? "border-line bg-surface" : "border-alarm bg-alarm-soft"}`} role="status">
      <div className="flex flex-wrap items-baseline gap-x-6 gap-y-1">
        <p className={`text-sm font-semibold ${c.ok ? "text-ok" : "text-alarm"}`}>
          {c.ok ? "Hash chain verified" : "Hash chain FAILED"}
        </p>
        <p className="text-xs text-muted">
          {c.ok
            ? `All ${c.events} events in the office copy link and hash correctly.`
            : `${c.error ?? "The office copy does not check out"}. Nothing below is shown as record.`}
        </p>
      </div>
      <p className="mt-1 font-mono text-xs text-muted">
        head #{c.head_sequence} <span title={c.head_hash}>{shortHash(c.head_hash)}</span> · last received from the ship{" "}
        {age(c.last_received_at, now)}
      </p>
    </div>
  );
}

const SIGN_STATE = {
  valid: ["Countersigned", "bg-ok-soft text-ok"],
  stale: ["Countersignature NOT VALID: page changed after signing", "bg-alarm-soft text-alarm"],
  invalid: ["Countersignature NOT VALID: hash chain does not check out", "bg-alarm-soft text-alarm"],
  none: ["Not countersigned", "bg-raised text-muted"],
} as const;

function PageCard({ page, utcOffsetMin }: { page: InspectionPage; utcOffsetMin: number }) {
  const [text, cls] = SIGN_STATE[page.countersign_state];
  const cs = page.countersignature;
  return (
    <section className="rounded-2xl border border-line bg-surface shadow-card">
      <header className="flex flex-wrap items-center gap-x-4 gap-y-1 border-b border-line bg-raised px-4 py-2">
        <span className="font-mono text-sm font-medium">{bookDate(page.date)}</span>
        <span className={`rounded px-2 py-0.5 text-xs font-medium ${cls}`}>{text}</span>
        {cs && (
          <span className="text-xs text-muted">
            {cs.master_name}, {rankLabel(cs.master_rank)} · {shipDateTime(cs.signed_at, utcOffsetMin)} ·{" "}
            <span className="font-mono" title={cs.sign_hash}>
              {shortHash(cs.sign_hash)}
            </span>
          </span>
        )}
        {page.unsigned_count > 0 && <span className="text-xs text-caution">{page.unsigned_count} awaiting signature (not shown)</span>}
      </header>
      <ul>
        {page.entries.map((e) => (
          <EntryItem key={e.entry_id} e={e} utcOffsetMin={utcOffsetMin} />
        ))}
      </ul>
    </section>
  );
}

function EntryItem({ e, utcOffsetMin }: { e: InspectionEntry; utcOffsetMin: number }) {
  const [open, setOpen] = useState(false);
  const sig = e.signatures[e.signatures.length - 1];
  const fields = Object.entries(e.fields);
  return (
    <li className="border-t border-line first:border-t-0">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
        className="flex w-full items-start gap-4 px-4 py-2.5 text-left text-sm hover:bg-accent-soft/40"
      >
        <span className="w-28 shrink-0 font-mono text-xs">{shipDateTime(e.occurred_at, utcOffsetMin)}</span>
        <span className="w-36 shrink-0 font-mono text-xs text-info">{e.entry_code}</span>
        <span className="min-w-0 flex-1">
          {e.title}
          {fields.length > 0 && (
            <span className="ml-3 font-mono text-xs text-muted">
              {fields.slice(0, 4).map(([k, v]) => `${k.replace(/_/g, " ")} ${fieldValue(v)}`).join(" · ")}
            </span>
          )}
        </span>
        <span className="shrink-0 text-right text-xs">
          {sig ? `${sig.signer_name}, ${rankLabel(sig.signer_rank)}` : "—"}
          {(e.corrections > 0 || e.office_revisions > 0) && (
            <span className="ml-2 rounded-full bg-caution-soft px-1.5 py-0.5 font-medium text-caution">
              r{e.revision}
              {e.office_revisions > 0 ? ` · ${e.office_revisions} office` : ""}
            </span>
          )}
        </span>
      </button>
      {open && <EntryDetail e={e} utcOffsetMin={utcOffsetMin} />}
    </li>
  );
}

const KIND: Record<string, string> = {
  created: "Created",
  approved: "Approved",
  dismissed: "Dismissed",
  corrected: "Corrected on board",
  office_correction: "Office correction",
  signed: "Signed",
};

function who(name: string | null, id: string): string {
  return name ? `${name} (${id})` : id;
}

function EntryDetail({ e, utcOffsetMin }: { e: InspectionEntry; utcOffsetMin: number }) {
  return (
    <div className="space-y-3 border-t border-line bg-canvas/60 px-4 py-3 text-xs">
      <dl className="grid grid-cols-[9rem_1fr] gap-x-4 gap-y-1">
        <dt className="text-muted">Entered by</dt>
        <dd>
          {who(e.created_by_name, e.created_by)} <span className="text-muted">· source {e.draft_source.replace(/_/g, " ")}</span>
        </dd>
        <dt className="text-muted">Approved by</dt>
        <dd>{e.approved_by ? who(e.approved_by_name, e.approved_by) : "—"}</dd>
        {e.late_entry_reason && (
          <>
            <dt className="text-muted">Late entry reason</dt>
            <dd>{e.late_entry_reason}</dd>
          </>
        )}
        <dt className="text-muted">Position</dt>
        <dd className="font-mono">
          {e.latitude !== null && e.longitude !== null
            ? `${latLon(e.latitude, "lat")} ${latLon(e.longitude, "lon")}`
            : e.nmea_status.replace(/_/g, " ")}
        </dd>
        {e.remarks && (
          <>
            <dt className="text-muted">Remarks</dt>
            <dd>{e.remarks}</dd>
          </>
        )}
        <dt className="text-muted">Data</dt>
        <dd className="font-mono">
          {Object.entries(e.fields)
            .map(([k, v]) => `${k.replace(/_/g, " ")}: ${fieldValue(v)} [${v.source}]`)
            .join(" · ") || "—"}
        </dd>
      </dl>

      <div>
        <p className="mb-1 font-medium uppercase tracking-wider text-muted">Signatures</p>
        <ul className="space-y-0.5">
          {e.signatures.map((s) => (
            <li key={s.sign_hash}>
              r{s.revision} · {s.signer_name}, {rankLabel(s.signer_rank)} · {shipDateTime(s.signed_at, utcOffsetMin)} ·{" "}
              <span className="font-mono" title={s.sign_hash}>
                {shortHash(s.sign_hash)}
              </span>{" "}
              <span className="text-muted">{s.method === "pin+sha256-chain" ? "PIN + hash chain" : "hash chain"}</span>
            </li>
          ))}
        </ul>
      </div>

      <div>
        <p className="mb-1 font-medium uppercase tracking-wider text-muted">Event trail (office copy of the ship chain)</p>
        <table className="w-full border-collapse">
          <tbody>
            {e.trail.map((t) => (
              <tr key={t.sequence} className="border-t border-line align-top">
                <td className="w-14 py-1 font-mono text-muted">#{t.sequence}</td>
                <td className="w-40 py-1">{KIND[t.kind] ?? t.kind}</td>
                <td className="w-44 py-1 font-mono">{shipDateTime(t.recorded_at, utcOffsetMin)}</td>
                <td className="w-48 py-1">{who(t.actor_name, t.actor_id)}</td>
                <td className="py-1">{t.detail}</td>
                <td className="w-28 py-1 text-right font-mono text-muted" title={t.event_hash}>
                  {shortHash(t.event_hash)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function Seals({ ins }: { ins: Inspection }) {
  const seals = ins.seals!;
  return (
    <details className="mt-4 rounded-2xl border border-line bg-surface shadow-card px-4 py-3 text-xs">
      <summary className="cursor-pointer text-sm font-medium">
        PDF page seals · {seals.pdf_pages} {seals.pdf_pages === 1 ? "page" : "pages"} · through event #{seals.through_sequence}
      </summary>
      <p className="mt-2 text-muted">
        The seals the PDF of this book and period carries, page by page, each chained to the one before. A page scanned from the PDF
        is checked against the office copy through its QR code.
      </p>
      <ol className="mt-2 space-y-0.5 font-mono">
        {seals.seals.map((s, i) => (
          <li key={s}>
            <span className="inline-block w-8 text-muted">{i + 1}</span>
            {s}
          </li>
        ))}
      </ol>
    </details>
  );
}
