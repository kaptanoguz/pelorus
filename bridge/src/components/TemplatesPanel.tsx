// Quick templates: every entry code of a book as one tap. A tap opens that form in the Live logs column as a
// PENDING draft, with the same NMEA prefill and rules as the Manual screen.

import { useState } from "react";
import { useLogCodes } from "../api/queries";
import type { Book } from "../api/types";
import { useDraftStore } from "../state/draftStore";
import { BOOKS } from "./CountersignPanel";
import { ChevronIcon, DocIcon } from "./icons";
import { INPUT } from "./OfficerPin";
import { Panel } from "./Panel";
import { BOOK_LABEL } from "./PinSignatureModal";

export function TemplatesPanel() {
  const [book, setBook] = useState<Book>("deck");
  const query = useLogCodes(book);
  const openDraft = useDraftStore((s) => s.open);
  return (
    <Panel
      title="Templates"
      icon={<DocIcon />}
      query={query}
      count={(codes) => codes.length}
      empty="No entry codes for this book on the ship server."
      footnote="A template opens a pending draft in Live logs. Codes are Pelorus codes, not IMO codes."
    >
      {(codes) => (
        <div className="flex flex-col gap-3 px-4 pb-4">
          <label className="sr-only" htmlFor="template-book">
            Book
          </label>
          <select id="template-book" value={book} onChange={(ev) => setBook(ev.target.value as Book)} className={INPUT}>
            {BOOKS.map((b) => (
              <option key={b} value={b}>
                {BOOK_LABEL[b]}
              </option>
            ))}
          </select>
          <ul className="flex flex-col gap-1.5">
            {codes.map((c) => (
              <li key={c.entry_code}>
                <button
                  type="button"
                  onClick={() => openDraft({ book, entryCode: c.entry_code, label: c.title })}
                  className="flex min-h-touch w-full items-center gap-3 rounded-xl border border-line px-3 py-2 text-left hover:bg-raised"
                >
                  <span className="min-w-0 flex-1 truncate text-sm font-medium text-ink">{c.title}</span>
                  <span className="shrink-0 font-mono text-xs text-muted">{c.entry_code}</span>
                  <ChevronIcon className="shrink-0 text-muted" />
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Panel>
  );
}
