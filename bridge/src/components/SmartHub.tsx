// Smart hub: instead of a wall of icons, the three or four log actions that fit the ship's present state
// (the newest vessel status line, an open bunkering). The ship server chooses them (GET /v1/hub); a tap opens a
// PENDING draft in the Live logs column or the screen it belongs to. Nothing is approved or signed by a tap.

import { useHub } from "../api/queries";
import type { HubSuggestion } from "../api/types";
import { formatClock } from "../lib/format";
import { useDraftStore } from "../state/draftStore";
import { useViewStore, VIEWS, type View } from "../state/viewStore";
import { ChevronIcon } from "./icons";
import { BOOK_LABEL } from "./PinSignatureModal";
import { StateBlock } from "./ui";

export function SmartHub() {
  const q = useHub();
  const openDraft = useDraftStore((s) => s.open);
  const setView = useViewStore((s) => s.setView);

  const run = (s: HubSuggestion) => {
    const a = s.action;
    if (a.kind === "view" && (VIEWS as readonly string[]).includes(a.view ?? "")) setView(a.view as View);
    else if (a.kind === "form" && a.book && a.entry_code) openDraft({ book: a.book, entryCode: a.entry_code, defaults: a.defaults, label: s.title });
  };

  const hub = q.data;
  const [primary, ...rest] = hub?.suggestions ?? [];
  return (
    <section aria-label="Suggested workflows" className="shrink-0 border-2 border-line bg-surface p-4">
            <header className="mb-3 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h2 className="text-sm font-semibold uppercase tracking-[0.06em] text-ink">Suggested workflows</h2>
        {hub && (
          <p className="font-mono text-xs text-muted">
            {hub.bunkering_open ? "Bunkering open" : hub.status ? hub.status : "No vessel status entered"}
            {hub.place && !hub.bunkering_open ? ` · ${hub.place}` : ""}
            {hub.status_at && hub.status && !hub.bunkering_open ? ` · since ${formatClock(new Date(hub.status_at)).slice(0, 5)} Z` : ""}
          </p>
        )}
      </header>
      {q.isPending && <StateBlock kind="loading" title="Reading the ship's state…" />}
      {q.isError && !hub && <StateBlock kind="offline" title="Ship server unreachable. No suggestions now." onRetry={() => void q.refetch()} />}
      {primary && (
        <div className="flex flex-col gap-3">
          <HubCard s={primary} big onRun={run} />
          {rest.length > 0 && (
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              {rest.map((s) => (
                <HubCard key={s.suggestion_id} s={s} onRun={run} />
              ))}
            </div>
          )}
        </div>
      )}
      {hub && (
        <p className="mt-3 text-xs text-muted">
          Chosen from the vessel status line in the deck log. Pelorus's own selection, not a regulation. A tap opens a pending draft.
        </p>
      )}
    </section>
  );
}

function HubCard({ s, big = false, onRun }: { s: HubSuggestion; big?: boolean; onRun: (s: HubSuggestion) => void }) {
  const book = s.action.book ? BOOK_LABEL[s.action.book] : "Screen";
  return (
    <button
      type="button"
      data-suggestion={s.suggestion_id}
      onClick={() => onRun(s)}
      className={`flex w-full items-center gap-4 border-2 text-left ${
        big
          ? "min-h-[6rem] border-accent bg-accent px-5 py-4 text-on-accent active:bg-ink"
          : "min-h-touch-lg border-line bg-raised px-4 py-3 text-ink hover:border-accent active:bg-accent active:text-on-accent"
      }`}
    >
      <span className="flex min-w-0 flex-1 flex-col gap-0.5">
        <span className={`text-xs font-bold uppercase tracking-[0.1em] ${big ? "text-on-accent" : "text-muted"}`}>{book}</span>
        <span className={`font-bold leading-tight ${big ? "text-3xl" : "text-lg"}`}>{s.title}</span>
        <span className={`text-sm ${big ? "text-on-accent" : "text-muted"}`}>{s.reason}</span>
      </span>
      <ChevronIcon className={`shrink-0 ${big ? "text-on-accent" : "text-accent"}`} />
    </button>
  );
}
