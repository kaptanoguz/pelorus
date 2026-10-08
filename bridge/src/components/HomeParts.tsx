import type { ReactNode } from "react";
import { useAssignedChecklists, usePendingEntries } from "../api/queries";
import { useWatchOfficer } from "../state/useWatchOfficer";
import { useViewStore, type View } from "../state/viewStore";
import { BookIcon, ChevronIcon, ClockIcon, CompassIcon, EditIcon, InboxIcon, TaskIcon } from "./icons";
import { Card, StatusBadge } from "./ui";

/** A count the officer acts on. Tapping it opens the screen where it is dealt with. */
function SummaryTile({ label, icon, count, state, to }: { label: string; icon: ReactNode; count: number | undefined; state: "loading" | "error" | "ok"; to: View }) {
  const setView = useViewStore((s) => s.setView);
  return (
    <button type="button" onClick={() => setView(to)} className="text-left" aria-label={`${label}: ${count ?? state}. Open`}>
      <Card className="flex h-full min-h-[5.5rem] items-center gap-4 p-4 hover:bg-raised">
        <span className="text-accent">{icon}</span>
        <span className="flex min-w-0 flex-col">
          <span className="text-xs font-medium uppercase tracking-[0.06em] text-muted">{label}</span>
          {count !== undefined ? (
            <span className={`font-mono text-3xl font-medium tabular-nums ${count > 0 ? "text-ink" : "text-muted"}`}>{count}</span>
          ) : (
            <StatusBadge health={state === "error" ? "unknown" : "syncing"}>{state === "error" ? "No data" : "Loading"}</StatusBadge>
          )}
        </span>
      </Card>
    </button>
  );
}

/** Today at a glance, from the same queries the cards below use. */
export function SummaryTiles() {
  const officer = useWatchOfficer();
  const tasks = useAssignedChecklists();
  const queue = usePendingEntries(officer?.officer_id);
  const waiting = queue.data?.filter((e) => e.status === "pending").length;
  const unsigned = queue.data?.filter((e) => e.status === "approved").length;
  const st = (q: { isError: boolean; data: unknown }) => (q.data !== undefined ? "ok" : q.isError ? "error" : "loading");
  return (
    <div className="grid grid-cols-3 gap-3 lg:gap-4">
      <SummaryTile label="Watch tasks" icon={<ClockIcon />} count={tasks.data?.length} state={st(tasks)} to="tasks" />
      <SummaryTile label="Pending approvals" icon={<InboxIcon />} count={waiting} state={st(queue)} to="tasks" />
      <SummaryTile label="Unsigned entries" icon={<EditIcon />} count={unsigned} state={st(queue)} to="tasks" />
    </div>
  );
}

const SHORTCUTS: { label: string; icon: ReactNode; to: View }[] = [
  { label: "Logbook", icon: <BookIcon />, to: "logbook" },
  { label: "Position", icon: <CompassIcon />, to: "voyage" },
  { label: "Checklists", icon: <TaskIcon />, to: "tasks" },
  { label: "Manual entry", icon: <EditIcon />, to: "manual" },
];

/** Where the officer goes most often; the draft-opening quick events are in their own card. */
export function Shortcuts() {
  const setView = useViewStore((s) => s.setView);
  return (
    <nav aria-label="Shortcuts" className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:gap-4">
      {SHORTCUTS.map((s) => (
        <button
          key={s.label}
          type="button"
          onClick={() => setView(s.to)}
          className="flex min-h-touch items-center gap-3 rounded-2xl border border-line bg-surface px-4 text-left font-medium text-ink shadow-card hover:bg-raised"
        >
          <span className="text-accent">{s.icon}</span>
          <span className="flex-1">{s.label}</span>
          <ChevronIcon size={18} className="text-muted" />
        </button>
      ))}
    </nav>
  );
}
