import { useBridgeStatus, useLogbookPage, usePendingEntries } from "../api/queries";
import type { Book } from "../api/types";
import { FILLING_INSTRUCTIONS } from "../content/fillingInstructions";
import { formatLogDate, shipDate } from "../lib/format";
import { useNow } from "../lib/useNow";
import { useViewStore } from "../state/viewStore";
import { BOOKS, CountersignPanel } from "./CountersignPanel";
import { DynamicLogEntryForm } from "./DynamicLogEntryForm";
import { BookIcon, DocIcon } from "./icons";
import { LogbookPageTable } from "./LogbookPageTable";
import { BOOK_LABEL } from "./PinSignatureModal";
import { Card, CardHeader, Metric, PageTitle, StateBlock, Tag } from "./ui";

const SHORT: Record<Book, string> = {
  deck: "Deck log",
  engine: "Engine log",
  orb_part_i: "Oil Record Book I",
  orb_part_ii: "Oil Record Book II",
  garbage: "Garbage Record Book",
  ballast_water: "Ballast Water RB",
  annex_vi: "Annex VI",
  cargo_record: "Cargo Record Book",
  compass: "Compass",
  radar: "Radar",
  gmdss: "GMDSS",
};

/** One pill per record book, in a floating bar like the side menu. */
function BookBar() {
  const book = useViewStore((s) => s.book);
  const setBook = useViewStore((s) => s.setBook);
  return (
    <nav aria-label="Record books" className="overflow-x-auto rounded-2xl border border-line bg-surface p-1.5 shadow-card">
      <ul className="flex min-w-max gap-1">
        {BOOKS.map((b) => (
          <li key={b}>
            <button
              type="button"
              onClick={() => setBook(b)}
              aria-current={book === b ? "page" : undefined}
              className={`flex min-h-[2.75rem] items-center whitespace-nowrap rounded-xl border px-4 text-sm font-medium transition-colors ${
                book === b ? "border-accent/40 bg-accent/10 text-accent" : "border-transparent text-ink hover:bg-raised"
              }`}
            >
              {SHORT[b]}
            </button>
          </li>
        ))}
      </ul>
    </nav>
  );
}

/** The selected book on the ship's date of the page shown: counts that exist in the log, nothing else. */
function BookDashboard() {
  const now = useNow();
  const offset = useBridgeStatus().data?.vessel.ship_time_offset_min ?? 0;
  const book = useViewStore((s) => s.book);
  const daysBack = useViewStore((s) => s.daysBack);
  const date = shipDate(now, offset, -daysBack);
  const page = useLogbookPage(book, date, offset);
  const queue = usePendingEntries();
  const p = page.data;
  const drafts = queue.data?.filter((e) => e.current.book === book);
  const waiting = drafts?.filter((e) => e.status === "pending").length;
  const unsigned = drafts?.filter((e) => e.status === "approved").length;

  return (
    <Card>
      <CardHeader icon={<BookIcon />} title={`${SHORT[book]} · page status · ${formatLogDate(date)}`} />
      <div className="px-5 pb-5">
        {page.isPending && !page.isError && <StateBlock kind="loading" title={`Loading ${SHORT[book].toLowerCase()}…`} />}
        {page.isError && !p && (
          <StateBlock kind="offline" title="Unable to retrieve this page." detail="Ship server unreachable. Nothing cached yet." onRetry={() => void page.refetch()} />
        )}
        {p && (
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <Metric label="Entries on page" className="rounded-xl border border-line bg-raised/40 px-4 py-3">{p.entries.length}</Metric>
            <Metric label="Not signed" className="rounded-xl border border-line bg-raised/40 px-4 py-3">
              {p.unsigned.length}
            </Metric>
            <Metric label="Drafts waiting" className="rounded-xl border border-line bg-raised/40 px-4 py-3" sub={waiting !== undefined && unsigned !== undefined ? `${waiting} to approve · ${unsigned} to sign` : undefined}>
              {drafts ? drafts.length : "–"}
            </Metric>
            <div className="flex flex-col gap-1 rounded-xl border border-line bg-raised/40 px-4 py-3">
              <span className="text-label uppercase text-muted">Master's countersignature</span>
              <span className="pt-1">
                {p.entries.length === 0 ? (
                  <Tag>No entries</Tag>
                ) : p.countersigned ? (
                  <Tag tone="ok">Countersigned</Tag>
                ) : p.stale ? (
                  <Tag tone="caution">Re-sign needed</Tag>
                ) : (
                  <Tag tone="accent">Open</Tag>
                )}
              </span>
            </div>
          </div>
        )}
      </div>
    </Card>
  );
}

/** The filling rules of the selected book. Opens on demand, so the page stays quiet. */
export function FillingInstructions() {
  const book = useViewStore((s) => s.book);
  const info = FILLING_INSTRUCTIONS[book];
  return (
    <Card>
      <details className="group" key={book}>
        <summary className="flex min-h-touch cursor-pointer list-none items-center gap-3 px-5 py-4">
          <span className="text-accent">
            <DocIcon />
          </span>
          <h2 className="text-sm font-semibold uppercase tracking-[0.06em] text-ink">Filling instructions: {BOOK_LABEL[book]}</h2>
          <span className="ml-auto text-xs text-muted group-open:hidden">Show</span>
          <span className="ml-auto hidden text-xs text-muted group-open:inline">Hide</span>
        </summary>
        <div className="flex flex-col gap-3 px-5 pb-5">
          <p className="text-sm text-muted">{info.intro}</p>
          <ol className="flex flex-col divide-y divide-line">
            {info.rules.map((r, i) => (
              <li key={i} className="flex flex-col gap-1 py-2 text-sm">
                <span className="text-ink">{r.text}</span>
                <span className="flex flex-wrap items-center gap-2 font-mono text-xs text-muted">
                  {r.basis}
                  {r.unverified && <Tag tone="caution">Unverified</Tag>}
                </span>
              </li>
            ))}
          </ol>
          <p className="text-xs text-muted">
            These are Pelorus's working rules, not an official IMO form. Pelorus checks what it can when a draft is saved and again at approval and signature.
          </p>
        </div>
      </details>
    </Card>
  );
}

/** Logbook: pick a record book, see its page and state, countersign it, read how to fill it, open a draft. */
export function LogbookScreen() {
  return (
    <div className="flex flex-col gap-4">
      <PageTitle icon={<BookIcon />} sub="Every entry is signed first by the officer in charge, then countersigned by the Master (Chief Engineer for the engine log) on the page.">
        Logbook
      </PageTitle>
      <BookBar />
      <BookDashboard />
      <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
        <LogbookPageTable />
        <CountersignPanel bookSelect={false} />
      </div>
      <FillingInstructions />
      <DynamicLogEntryForm bookSelect={false} />
    </div>
  );
}
