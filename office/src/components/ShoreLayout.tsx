import type { ReactNode } from "react";

// Pelorus Shore: the layout of the office app. A full-height sidebar (brand,
// the six views, the fleet list) beside a scrolling page. Daylight only; the
// ship-side night and industrial rules do not apply here. The view names are
// the office menu names, unchanged.

export type ShoreView = "overview" | "logbook" | "alerts" | "inspection" | "tmsa" | "crew";

const Icon = ({ d }: { d: string }) => (
  <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
    <path d={d} />
  </svg>
);

export const NAV: ReadonlyArray<{ id: ShoreView; label: string; icon: string }> = [
  { id: "overview", label: "Fleet overview", icon: "M4 13h6V4H4v9Zm0 7h6v-3H4v3Zm10 0h6v-9h-6v9Zm0-16v3h6V4h-6Z" },
  { id: "logbook", label: "Fleet log", icon: "M6 3h10a2 2 0 0 1 2 2v15l-3-2-3 2-3-2-3 2V5a2 2 0 0 1 2-2Zm2 5h6M8 12h6" },
  { id: "alerts", label: "Alerts", icon: "M12 4 3 19h18L12 4Zm0 6v4m0 3h.01" },
  { id: "inspection", label: "Inspection mode", icon: "M12 3 5 6v5c0 4.5 3 8 7 10 4-2 7-5.5 7-10V6l-7-3Zm-3 9 2 2 4-4" },
  { id: "tmsa", label: "TMSA evidence", icon: "M5 5h14v14H5V5Zm3 9 2-3 2 2 4-5" },
  { id: "crew", label: "Crew", icon: "M16 19v-1a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v1m12-9a3 3 0 1 0 0-6m4 15v-1a4 4 0 0 0-3-3.9M10 10a3 3 0 1 0 0-6 3 3 0 0 0 0 6Z" },
];

interface Props {
  view: ShoreView;
  onView: (v: ShoreView) => void;
  /** The fleet list that sits under the menu. */
  fleet: ReactNode;
  /** Page title block (and its controls) above the content. */
  header: ReactNode;
  sample?: boolean;
  onSample?: (on: boolean) => void;
  onSignOut?: () => void;
  children: ReactNode;
}

export function ShoreLayout({ view, onView, fleet, header, sample, onSample, onSignOut, children }: Props) {
  return (
    <div className="flex h-screen min-w-[1180px] bg-canvas">
      <aside className="z-10 flex w-72 shrink-0 flex-col border-r border-line bg-surface shadow-side">
        <div className="flex items-center gap-3 px-6 pb-5 pt-6">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-accent text-surface shadow-card" aria-hidden>
            <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
              <circle cx="12" cy="12" r="8.5" />
              <path d="m15.5 8.5-2 5-5 2 2-5 5-2Z" />
            </svg>
          </span>
          <div className="leading-tight">
            <p className="text-base font-semibold tracking-tight text-ink">Pelorus</p>
            <p className="text-xs text-muted">Shore</p>
          </div>
        </div>

        <div role="tablist" aria-label="View" aria-orientation="vertical" className="flex flex-col gap-0.5 px-3">
          {NAV.map((n) => (
            <button
              key={n.id}
              type="button"
              role="tab"
              aria-selected={view === n.id}
              onClick={() => onView(n.id)}
              className={`flex h-10 items-center gap-3 rounded-xl px-3 text-sm font-medium transition-colors ${
                view === n.id ? "bg-accent-soft text-accent-strong" : "text-muted hover:bg-raised hover:text-ink"
              }`}
            >
              <Icon d={n.icon} />
              {n.label}
            </button>
          ))}
        </div>

        <div className="mx-6 mt-5 border-t border-line" />
        <div className="flex min-h-0 flex-1 flex-col pt-4">{fleet}</div>

        <div className="border-t border-line p-4">
          {onSample && (
            <label className="mb-3 flex cursor-pointer select-none items-center justify-between gap-3 rounded-xl bg-raised px-3 py-2.5 text-sm">
              <span>
                <span className="block font-medium text-ink">Sample data</span>
                <span className="block text-xs text-muted">Invented fleet, not ship records</span>
              </span>
              <input type="checkbox" className="h-4 w-4 accent-accent" checked={!!sample} onChange={(e) => onSample(e.target.checked)} />
            </label>
          )}
          {onSignOut && (
            <button
              type="button"
              onClick={onSignOut}
              className="h-9 w-full rounded-xl border border-line text-sm text-muted transition-colors hover:bg-raised hover:text-ink"
            >
              Sign out
            </button>
          )}
        </div>
      </aside>

      <main className="flex min-w-0 flex-1 flex-col">
        {sample && (
          <div role="status" className="border-b border-caution-soft bg-caution-soft px-8 py-2 text-sm text-caution">
            <span className="font-semibold">Sample data.</span> Vessels, officers and entries on this screen are invented to show the
            layout. They are not ship records.
          </div>
        )}
        <header className="px-10 pb-2 pt-8">{header}</header>
        <section className="flex min-h-0 flex-1 flex-col overflow-y-auto px-10 pb-10 pt-4">{children}</section>
      </main>
    </div>
  );
}
