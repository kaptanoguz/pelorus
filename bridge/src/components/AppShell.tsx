import type { ReactNode } from "react";
import type { Officer } from "../api/types";
import { BookIcon, ChartIcon, CompassIcon, DocIcon, GearIcon, HomeIcon, PelorusMark, TankIcon, TaskIcon } from "./icons";
import { useViewStore, type View } from "../state/viewStore";
import { ThemeToggle } from "./ThemeToggle";

const NAV: { label: string; icon: ReactNode; ready: boolean; view?: View }[] = [
  { label: "Home", icon: <HomeIcon />, ready: true, view: "home" },
  { label: "Orders", icon: <DocIcon />, ready: true, view: "orders" },
  { label: "Tanks", icon: <TankIcon />, ready: true, view: "tanks" },
  { label: "Voyage", icon: <CompassIcon />, ready: false },
  { label: "Logbook", icon: <BookIcon />, ready: false },
  { label: "Tasks", icon: <TaskIcon />, ready: false },
  { label: "Reports", icon: <ChartIcon />, ready: false },
  { label: "Settings", icon: <GearIcon />, ready: false },
];

const RANK_SHORT: Record<string, string> = {
  master: "Master",
  chief_officer: "C/O",
  second_officer: "2/O",
  third_officer: "3/O",
  chief_engineer: "C/E",
  second_engineer: "2/E",
  third_engineer: "3/E",
  fourth_engineer: "4/E",
};

function initials(name: string) {
  return name
    .split(/\s+/)
    .filter((w) => /^[A-Za-zÀ-ž]/.test(w))
    .slice(0, 2)
    .map((w) => w[0]!.toUpperCase())
    .join("");
}

/** Header, side navigation and footer around the dashboard. */
export function AppShell({ officer, notice, children }: { officer: Officer | null; notice?: ReactNode; children: ReactNode }) {
  const view = useViewStore((s) => s.view);
  const setView = useViewStore((s) => s.setView);
  return (
    <div className="flex min-h-dvh flex-col bg-canvas text-ink">
      <header className="flex flex-wrap items-center gap-4 border-b border-line bg-surface px-5 py-2">
        <div className="flex items-center gap-3">
          <PelorusMark />
          <span className="text-lg font-semibold tracking-[0.3em] text-ink">PELORUS</span>
        </div>
        <span className="hidden border-l border-line pl-4 text-xs uppercase tracking-[0.18em] text-muted md:block">
          Maritime operations system
        </span>
        <div className="ml-auto flex items-center gap-4">
          <ThemeToggle />
          {officer && (
            <div className="flex items-center gap-3">
              <span className="flex h-11 w-11 items-center justify-center rounded-full bg-raised font-medium text-ink">
                {initials(officer.name)}
              </span>
              <span className="hidden flex-col leading-tight sm:flex">
                <span className="text-sm font-medium text-ink">{RANK_SHORT[officer.rank] ?? officer.rank}</span>
                <span className="text-xs text-muted">{officer.name}</span>
              </span>
            </div>
          )}
        </div>
      </header>

      {notice}

      <nav aria-label="Screens" className="flex gap-2 border-b border-line bg-surface px-4 py-2 lg:hidden">
        {NAV.filter((n) => n.view).map((n) => (
          <button
            key={n.label}
            type="button"
            onClick={() => setView(n.view!)}
            aria-current={view === n.view ? "page" : undefined}
            className={`flex min-h-touch items-center gap-2 rounded-lg px-4 text-sm font-medium ${
              view === n.view ? "bg-accent/10 text-accent" : "text-ink"
            }`}
          >
            {n.icon}
            {n.label}
          </button>
        ))}
      </nav>

      <div className="flex flex-1">
        <nav aria-label="Sections" className="hidden w-48 shrink-0 flex-col justify-between border-r border-line bg-surface py-4 lg:flex">
          <ul className="flex flex-col gap-1 px-3">
            {NAV.map((n) => (
              <li key={n.label}>
                {n.view ? (
                  <button
                    type="button"
                    onClick={() => setView(n.view!)}
                    aria-current={view === n.view ? "page" : undefined}
                    className={`flex min-h-touch w-full items-center gap-3 rounded-lg px-4 text-sm font-medium ${
                      view === n.view ? "border-l-2 border-accent bg-accent/10 text-accent" : "text-ink hover:bg-raised"
                    }`}
                  >
                    {n.icon}
                    {n.label}
                  </button>
                ) : (
                  <span
                    aria-disabled
                    title="Not built yet"
                    className="flex min-h-touch items-center gap-3 rounded-lg px-4 text-sm font-medium text-muted opacity-60"
                  >
                    {n.icon}
                    {n.label}
                  </span>
                )}
              </li>
            ))}
          </ul>
          <p className="px-6 text-xs text-muted">v{__APP_VERSION__}</p>
        </nav>

        <div className="flex min-w-0 flex-1 flex-col">
          <main className="flex-1 p-4 lg:p-6">{children}</main>
          <footer className="border-t border-line px-6 py-4 text-xs text-muted">© 2026 Pelorus. All rights reserved.</footer>
        </div>
      </div>
    </div>
  );
}
