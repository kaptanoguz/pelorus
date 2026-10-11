import { useEffect, useState, type ReactNode } from "react";
import { useBridgeStatus } from "../api/queries";
import type { Officer, SyncStatus } from "../api/types";
import { formatAge } from "../lib/format";
import { useNow } from "../lib/useNow";
import { THEMES, THEME_LABEL, useThemeStore } from "../state/themeStore";
import { BookIcon, ChartIcon, CompassIcon, DocIcon, EditIcon, EngineIcon, GearIcon, HomeIcon, MoreIcon, PelorusMark, TankIcon, TaskIcon } from "./icons";
import { useViewStore, type View } from "../state/viewStore";
import { AccountModal } from "./AccountModal";
import { SegmentedControl, StatusBadge, type Health } from "./ui";

interface NavItem {
  label: string;
  icon: ReactNode;
  view: View;
}

const NAV: Record<View, NavItem> = {
  home: { label: "Home", icon: <HomeIcon />, view: "home" },
  voyage: { label: "Voyage", icon: <CompassIcon />, view: "voyage" },
  logbook: { label: "Logbook", icon: <BookIcon />, view: "logbook" },
  tasks: { label: "Tasks", icon: <TaskIcon />, view: "tasks" },
  orders: { label: "Orders", icon: <DocIcon />, view: "orders" },
  tanks: { label: "Tanks", icon: <TankIcon />, view: "tanks" },
  engine: { label: "Engine", icon: <EngineIcon />, view: "engine" },
  reports: { label: "Reports", icon: <ChartIcon />, view: "reports" },
  manual: { label: "Manual", icon: <EditIcon />, view: "manual" },
  settings: { label: "Settings", icon: <GearIcon />, view: "settings" },
};

/** Desktop top bar: everything. Mobile bottom bar: the first four, the rest under More. */
const TOPNAV: View[] = ["home", "voyage", "logbook", "tasks", "orders", "tanks", "engine", "reports", "manual"];
const BOTTOM: View[] = ["home", "voyage", "logbook", "tasks"];
const MORE: View[] = ["orders", "tanks", "engine", "reports", "manual", "settings"];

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

function HeaderStatus({ reachable, sync }: { reachable: boolean; sync: SyncStatus | undefined }) {
  const setView = useViewStore((s) => s.setView);
  const [health, word]: [Health, string] = !reachable
    ? ["alarm", "Offline"]
    : sync?.state === "halted"
      ? ["alarm", "Sync halted"]
      : sync?.state === "offline"
        ? ["caution", "Sync offline"]
        : ["ok", "Online"];
  return (
    <button
      type="button"
      onClick={() => setView("home")}
      aria-label={`System status: ${word}. Open system health`}
      className="flex min-h-[2.75rem] items-center rounded-xl border border-line bg-raised px-3"
    >
      <StatusBadge health={health}>{word}</StatusBadge>
    </button>
  );
}

function NavButton({ item, active, onSelect, layout }: { item: NavItem; active: boolean; onSelect: (v: View) => void; layout: "side" | "bottom" }) {
  const base = "transition-colors";
  const cls =
    layout === "side"
      ? `${base} flex min-h-[2.75rem] w-full items-center gap-3 whitespace-nowrap rounded-xl border px-3 text-sm font-medium ${
          active ? "border-accent/40 bg-accent/10 text-accent" : "border-transparent text-ink hover:bg-raised"
        }`
      : `${base} flex min-h-[3.5rem] flex-1 flex-col items-center justify-center gap-0.5 rounded-xl text-[0.7rem] font-medium ${
          active ? "bg-accent/10 text-accent" : "text-muted"
        }`;
  return (
    <button type="button" onClick={() => onSelect(item.view)} aria-current={active ? "page" : undefined} className={cls}>
      {item.icon}
      {item.label}
    </button>
  );
}

/** Bottom sheet with the screens that do not fit the bar, and the display mode. */
function MoreSheet({ view, onSelect, onClose }: { view: View; onSelect: (v: View) => void; onClose: () => void }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  const theme = useThemeStore((s) => s.theme);
  const setTheme = useThemeStore((s) => s.setTheme);
  return (
    <div className="fixed inset-0 z-40 flex items-end bg-canvas/70 lg:hidden" onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-label="More screens"
        onClick={(e) => e.stopPropagation()}
        className="flex w-full flex-col gap-4 rounded-t-2xl border-t border-line bg-surface p-4 pb-[calc(1rem+env(safe-area-inset-bottom))] shadow-card"
      >
        <ul className="grid grid-cols-1 gap-1">
          {MORE.map((v) => (
            <li key={v}>
              <button
                type="button"
                onClick={() => onSelect(v)}
                aria-current={view === v ? "page" : undefined}
                className={`flex min-h-[3.5rem] w-full items-center gap-3 rounded-xl px-4 text-base font-medium ${view === v ? "bg-accent/10 text-accent" : "text-ink"}`}
              >
                {NAV[v].icon}
                {NAV[v].label}
              </button>
            </li>
          ))}
        </ul>
        <div className="flex flex-col gap-2 border-t border-line pt-3">
          <span className="text-label uppercase text-muted">Display mode</span>
          <SegmentedControl label="Display mode" value={theme} onChange={setTheme} options={THEMES.map((t) => ({ value: t, label: THEME_LABEL[t] }))} />
        </div>
      </div>
    </div>
  );
}

/** Header, side navigation (desktop), bottom navigation (mobile) and footer around the screens. */
export function AppShell({ officer, notice, children }: { officer: Officer | null; notice?: ReactNode; children: ReactNode }) {
  const view = useViewStore((s) => s.view);
  const setView = useViewStore((s) => s.setView);
  const [account, setAccount] = useState(false);
  const [more, setMore] = useState(false);
  const q = useBridgeStatus();
  const now = useNow();
  const reachable = q.isSuccess && !q.isError;
  const vessel = q.data?.vessel;
  const theme = useThemeStore((st) => st.theme);
  const setTheme = useThemeStore((st) => st.setTheme);
  const select = (v: View) => {
    setView(v);
    setMore(false);
  };
  return (
    <div className="flex min-h-dvh bg-canvas text-ink">
      <aside className="sticky top-0 hidden h-dvh w-64 shrink-0 p-3 pr-0 lg:block">
        <div className="flex h-full flex-col gap-4 overflow-y-auto rounded-2xl border border-line bg-surface p-3 shadow-card">
          <div className="flex items-center gap-2.5 px-2 pt-2">
            <PelorusMark />
            <span className="text-lg font-semibold tracking-[0.25em] text-ink">PELORUS</span>
          </div>
          <nav aria-label="Sections" className="flex flex-1 flex-col">
            <ul className="flex flex-col gap-1">
              {TOPNAV.map((v) => (
                <li key={v}>
                  <NavButton item={NAV[v]} active={view === v} onSelect={select} layout="side" />
                </li>
              ))}
            </ul>
            <ul className="mt-auto flex flex-col gap-1 border-t border-line pt-3">
              <li>
                <NavButton item={NAV.settings} active={view === "settings"} onSelect={select} layout="side" />
              </li>
            </ul>
          </nav>
          <div className="flex flex-col gap-2 border-t border-line px-1 pt-3">
            <span className="text-label uppercase text-muted">Display mode</span>
            <SegmentedControl label="Display mode" value={theme} onChange={setTheme} options={THEMES.map((t) => ({ value: t, label: THEME_LABEL[t] }))} />
          </div>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-3 z-30 mx-3 mt-3 flex items-center gap-3 rounded-2xl border border-line bg-surface px-4 py-2 shadow-card lg:mx-6">
          <div className="flex items-center gap-2.5 lg:hidden">
            <PelorusMark />
            <span className="text-lg font-semibold tracking-[0.25em] text-ink">PELORUS</span>
          </div>
          <div className="hidden min-w-0 flex-col border-l border-line pl-4 leading-tight sm:flex lg:border-l-0 lg:pl-0">
            <span className="truncate text-sm font-semibold text-ink">{vessel?.name ?? "Vessel operations system"}</span>
            {vessel && (
              <span className="num truncate text-xs text-muted">
                IMO {vessel.imo}
                {vessel.flag ? ` · ${vessel.flag}` : ""}
              </span>
            )}
          </div>
          <div className="ml-auto flex items-center gap-2 sm:gap-4">
            <HeaderStatus reachable={reachable} sync={q.data?.sync} />
            <button
              type="button"
              onClick={() => setAccount(true)}
              aria-label="Account"
              className="flex items-center gap-3 rounded-xl px-1 hover:bg-raised"
            >
              <span className="flex h-11 w-11 items-center justify-center rounded-full bg-raised font-medium text-ink">
                {officer ? initials(officer.name) : "?"}
              </span>
              <span className="hidden flex-col text-left leading-tight md:flex">
                <span className="text-sm font-medium text-ink">{officer ? (RANK_SHORT[officer.rank] ?? officer.rank) : "Account"}</span>
                <span className="text-xs text-muted">{officer ? officer.name : "Choose the officer on watch"}</span>
              </span>
            </button>
          </div>
        </header>

        {!reachable && !q.isPending && (
          <p role="status" className="mx-3 mt-3 flex flex-wrap items-center gap-x-3 rounded-xl border border-caution/40 bg-caution/10 px-4 py-2 text-sm text-caution lg:mx-6">
            <span className="font-mono font-semibold uppercase">Offline mode</span>
            <span>Ship server unreachable{q.dataUpdatedAt ? ` · last data ${formatAge(q.dataUpdatedAt, now)} ago` : ""}.</span>
          </p>
        )}
        {notice}
        {account && <AccountModal onClose={() => setAccount(false)} />}
        {more && <MoreSheet view={view} onSelect={select} onClose={() => setMore(false)} />}

        <main className="flex-1 p-3 pb-24 lg:p-6 lg:pb-6">{children}</main>
        <footer className="flex justify-between px-6 py-4 pb-24 text-xs text-muted lg:pb-4">
          <span>© 2026 Pelorus. All rights reserved.</span>
          <span className="num">v{__APP_VERSION__}</span>
        </footer>
      </div>

      <nav aria-label="Screens" className="fixed inset-x-3 bottom-3 z-30 flex gap-1 rounded-2xl border border-line bg-surface p-1 pb-[calc(0.25rem+env(safe-area-inset-bottom))] shadow-card lg:hidden">
        {BOTTOM.map((v) => (
          <NavButton key={v} item={NAV[v]} active={view === v} onSelect={select} layout="bottom" />
        ))}
        <button
          type="button"
          onClick={() => setMore((m) => !m)}
          aria-expanded={more}
          aria-haspopup="dialog"
          className={`flex min-h-[3.5rem] flex-1 flex-col items-center justify-center gap-0.5 rounded-xl text-[0.7rem] font-medium ${
            MORE.includes(view) ? "bg-accent/10 text-accent" : "text-muted"
          }`}
        >
          <MoreIcon />
          More
        </button>
      </nav>
    </div>
  );
}
