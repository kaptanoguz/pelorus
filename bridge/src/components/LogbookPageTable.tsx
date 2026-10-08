import { useBridgeStatus, useLogbookPage } from "../api/queries";
import { formatClock, formatLogDate, formatZoneDescription, shipDate } from "../lib/format";
import { useNow } from "../lib/useNow";
import { useViewStore } from "../state/viewStore";
import { BOOKS } from "./CountersignPanel";
import { BookIcon } from "./icons";
import { Panel } from "./Panel";
import { BOOK_LABEL } from "./PinSignatureModal";
import { Tag, buttonSecondary } from "./ui";

/**
 * The entries of the selected logbook on the selected ship's day. The book and the day are the ones chosen in
 * the countersignature card (shared state), so changing the book there changes this table.
 */
export function LogbookPageTable({ withControls = false }: { withControls?: boolean }) {
  const now = useNow();
  const offset = useBridgeStatus().data?.vessel.ship_time_offset_min ?? 0;
  const book = useViewStore((s) => s.book);
  const setBook = useViewStore((s) => s.setBook);
  const daysBack = useViewStore((s) => s.daysBack);
  const setDaysBack = useViewStore((s) => s.setDaysBack);
  const date = shipDate(now, offset, -daysBack);
  const query = useLogbookPage(book, date, offset);

  return (
    <Panel title={`${BOOK_LABEL[book]}: ${formatLogDate(date)}`} icon={<BookIcon />} query={query} count={(p) => p.entries.length}>
      {(page) => (
        <div className="flex flex-col gap-3 px-2">
          {withControls && (
            <div className="flex flex-wrap items-center gap-3">
              <select
                aria-label="Book"
                value={book}
                onChange={(ev) => setBook(ev.target.value as typeof book)}
                className="min-h-touch rounded-xl border border-line bg-raised px-3 text-sm text-ink"
              >
                {BOOKS.map((b) => (
                  <option key={b} value={b}>
                    {BOOK_LABEL[b]}
                  </option>
                ))}
              </select>
              <button type="button" aria-label="Previous day" onClick={() => setDaysBack(daysBack + 1)} className={`${buttonSecondary} min-w-touch px-3`}>
                ‹
              </button>
              <button type="button" aria-label="Next day" disabled={daysBack === 0} onClick={() => setDaysBack(daysBack - 1)} className={`${buttonSecondary} min-w-touch px-3`}>
                ›
              </button>
            </div>
          )}
          <p className="font-mono text-xs text-muted">
            Ship's date {formatLogDate(date)} · {formatZoneDescription(offset)}
            {page.countersigned ? " · countersigned" : page.stale ? " · countersignature out of date" : ""}
          </p>
          {page.entries.length === 0 ? (
            <p className="text-sm text-muted">No entries in this book on this day.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="text-xs uppercase tracking-[0.06em] text-muted">
                  <tr>
                    <th className="py-2 pr-4 font-medium">Time</th>
                    <th className="py-2 pr-4 font-medium">Entry</th>
                    <th className="py-2 pr-4 font-medium">Code</th>
                    <th className="py-2 pr-4 font-medium">Status</th>
                    <th className="py-2 font-medium">Rev.</th>
                  </tr>
                </thead>
                <tbody>
                  {page.entries.map((e) => (
                    <tr key={e.entry_id} className="border-t border-line">
                      <td className="py-2 pr-4 font-mono text-ink">{formatClock(new Date(e.occurred_at), offset).slice(0, 5)}</td>
                      <td className="py-2 pr-4 text-ink">{e.title}</td>
                      <td className="py-2 pr-4 font-mono text-xs text-muted">{e.entry_code}</td>
                      <td className="py-2 pr-4">
                        <Tag tone={e.status === "signed" ? "ok" : e.status === "amended" ? "caution" : "accent"}>{e.status}</Tag>
                      </td>
                      <td className="py-2 font-mono text-xs text-muted">{e.revision}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </Panel>
  );
}
