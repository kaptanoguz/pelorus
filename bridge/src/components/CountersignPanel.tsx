import { useState } from "react";
import { useViewStore } from "../state/viewStore";
import { useBridgeStatus, useLogbookPage } from "../api/queries";
import type { Book, LogbookPage } from "../api/types";
import {
  formatClock,
  formatLogDate,
  formatZoneDescription,
  shipDate,
} from "../lib/format";
import { useNow } from "../lib/useNow";
import { CheckIcon, DocIcon } from "./icons";
import { Panel } from "./Panel";
import { EntryActionModal } from "./panels";
import { BOOK_LABEL, PinSignatureModal } from "./PinSignatureModal";
import { Tag, buttonPrimary, buttonSecondary } from "./ui";

export const BOOKS: Book[] = [
  "deck",
  "engine",
  "orb_part_i",
  "orb_part_ii",
  "garbage",
  "ballast_water",
  "annex_vi",
  "cargo_record",
  "compass",
  "radar",
  "gmdss",
];

/**
 * The master's review at the end of the day: one book's page for a ship's
 * date, and the "Countersign day" button that opens the PIN dialog in
 * countersign mode. The ship server refuses a page with unsigned entries.
 */
export function CountersignPanel({ bookSelect = true }: { bookSelect?: boolean }) {
  const now = useNow();
  const offset = useBridgeStatus().data?.vessel.ship_time_offset_min ?? 0;
  // The book and day are shared with the logbook table on the dashboard: choosing one here shows it there.
  const book = useViewStore((s) => s.book);
  const setBook = useViewStore((s) => s.setBook);
  const daysBack = useViewStore((s) => s.daysBack);
  const setDaysBack = useViewStore((s) => s.setDaysBack);
  // The page as the master read it when they pressed the button; a refetch does not change what they sign.
  const [opened, setOpened] = useState<LogbookPage | null>(null);
  // An unsigned line chosen from the warning: it opens in its own dialog.
  const [openEntry, setOpenEntry] = useState<string | null>(null);
  const date = shipDate(now, offset, -daysBack);
  const query = useLogbookPage(book, date, offset);

  return (
    <Panel
      title="Master's countersignature"
      icon={<DocIcon />}
      query={query}
      footnote="A page is one book's entries on one ship's date. Every entry must be signed by the officer in charge first."
    >
      {(page) => {
        const latest = page.countersignatures.at(-1);
        const signedCount = page.entries.length - page.unsigned.length;
        return (
          <div className="flex flex-col gap-4 px-2">
            <div className="flex flex-wrap items-center gap-3">
              {bookSelect && (
                <>
              <label className="sr-only" htmlFor="countersign-book">
                Book
              </label>
              <select
                id="countersign-book"
                value={book}
                onChange={(ev) => setBook(ev.target.value as Book)}
                className="min-h-touch rounded-xl border border-line bg-raised px-3 text-sm text-ink"
              >
                {BOOKS.map((b) => (
                  <option key={b} value={b}>
                    {BOOK_LABEL[b]}
                  </option>
                ))}
              </select>
                </>
              )}
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  aria-label="Previous day"
                  onClick={() => setDaysBack(daysBack + 1)}
                  className={`${buttonSecondary} min-w-touch px-3`}
                >
                  ‹
                </button>
                <span
                  className="font-mono text-sm text-ink"
                  data-testid="countersign-date"
                >
                  {formatLogDate(date)}
                </span>
                <button
                  type="button"
                  aria-label="Next day"
                  disabled={daysBack === 0}
                  onClick={() => setDaysBack(daysBack - 1)}
                  className={`${buttonSecondary} min-w-touch px-3`}
                >
                  ›
                </button>
                <span className="font-mono text-xs text-muted">
                  {formatZoneDescription(offset)}
                </span>
              </div>
            </div>

            <ol aria-label="Signing workflow" className="grid grid-cols-2 gap-2 text-sm">
              <li className="flex flex-col gap-1 rounded-xl border border-line p-3">
                <span className="text-xs font-medium uppercase tracking-[0.06em] text-muted">1 · Officer in charge signs</span>
                <span className={`font-mono text-lg ${page.unsigned.length ? "text-caution" : "text-ok"}`}>
                  {signedCount}/{page.entries.length}
                </span>
              </li>
              <li className="flex flex-col gap-1 rounded-xl border border-line p-3">
                <span className="text-xs font-medium uppercase tracking-[0.06em] text-muted">2 · Master countersigns</span>
                <span className={`font-mono text-lg ${page.countersigned ? "text-ok" : page.stale ? "text-caution" : "text-muted"}`}>
                  {page.countersigned ? "Done" : page.stale ? "Re-sign needed" : "Waiting"}
                </span>
              </li>
            </ol>

            <p className="text-sm text-ink">
              {page.entries.length === 0
                ? "No entries on this page."
                : `${signedCount} of ${page.entries.length} ${page.entries.length === 1 ? "entry" : "entries"} signed.`}
            </p>

            {page.unsigned.length > 0 && (
              <div className="flex flex-col gap-2 rounded-xl bg-caution/10 px-4 py-3 text-sm text-caution">
                <p>
                  {page.unsigned.length}{" "}
                  {page.unsigned.length === 1 ? "entry is" : "entries are"} not
                  signed yet. The page can be countersigned once the officer in
                  charge has signed them. Tap a line to approve or sign it.
                </p>
                <ul className="flex flex-col gap-1">
                  {page.entries
                    .filter((e) => page.unsigned.includes(e.entry_id))
                    .map((e) => (
                      <li key={e.entry_id}>
                        <button type="button" onClick={() => setOpenEntry(e.entry_id)} className="min-h-touch w-full rounded-lg border border-caution/40 px-3 text-left font-medium hover:bg-caution/10">
                          {e.title} · {e.status}
                        </button>
                      </li>
                    ))}
                </ul>
              </div>
            )}

            {latest && (
              <div className="flex flex-col gap-1 rounded-xl border border-line px-4 py-3">
                <span className="flex flex-wrap items-center gap-2">
                  {page.countersigned ? (
                    <Tag tone="ok">Countersigned</Tag>
                  ) : (
                    <Tag tone="caution">Out of date</Tag>
                  )}
                  <span className="text-sm text-ink">
                    {latest.master_name},{" "}
                    {formatLogDate(latest.signed_at.slice(0, 10))}{" "}
                    {formatClock(new Date(latest.signed_at)).slice(0, 5)}Z
                  </span>
                </span>
                <span className="font-mono text-xs text-muted">
                  {latest.sign_hash.slice(0, 16)}
                </span>
                {page.stale && (
                  <span className="text-xs text-caution">
                    The page changed after the countersignature (a correction or
                    a new entry). Countersign it again.
                  </span>
                )}
              </div>
            )}

            <button
              type="button"
              disabled={!page.can_countersign}
              onClick={() => setOpened(page)}
              className={`${buttonPrimary} flex items-center justify-center gap-2 self-end`}
            >
              <CheckIcon size={20} />
              Countersign day
            </button>

            {openEntry && <EntryActionModal entryId={openEntry} onClose={() => setOpenEntry(null)} />}
            {opened && (
              <PinSignatureModal
                page={opened}
                onClose={() => setOpened(null)}
              />
            )}
          </div>
        );
      }}
    </Panel>
  );
}
