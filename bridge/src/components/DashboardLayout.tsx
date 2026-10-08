import type { ReactNode } from "react";
import { ErrorBoundary } from "./ErrorBoundary";

interface Props {
  /** Vessel, navigation and health cards. */
  statusBar: ReactNode;
  /** Counts of what needs the officer. */
  summary: ReactNode;
  /** Shortcuts to the screens used most. */
  shortcuts: ReactNode;
  /** Checklists assigned to this watch. */
  tasks: ReactNode;
  /** Pending entries waiting for the officer. */
  queue: ReactNode;
  /** Context-sensitive quick actions. */
  quickEvents: ReactNode;
  /** Recent activity feed. */
  activity: ReactNode;
  /** Operational notes. */
  notes: ReactNode;
  /** The master's page countersignature. */
  countersign: ReactNode;
  /** The selected logbook's entries for the selected day (follows the countersignature card's book). */
  logbook: ReactNode;
}

/**
 * Home: what is happening on the ship (status row), what needs me (counts, shortcuts, tasks, approvals,
 * quick events), the logbook and its countersignature, then activity and notes. Columns from 1280 px,
 * stacked below. Each region fails on its own, so a broken card never
 * blanks the bridge screen.
 */
export function DashboardLayout({ statusBar, summary, shortcuts, tasks, queue, quickEvents, activity, notes, countersign, logbook }: Props) {
  return (
    <div className="flex flex-col gap-4 lg:gap-5">
      <Region label="Status">{statusBar}</Region>
      <Region label="Summary">{summary}</Region>
      <Region label="Shortcuts">{shortcuts}</Region>
      <div className="grid grid-cols-1 items-start gap-4 lg:gap-5 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.5fr)_minmax(0,0.95fr)]">
        <Region label="Watch tasks">{tasks}</Region>
        <Region label="Pending approvals">{queue}</Region>
        <Region label="Quick actions">{quickEvents}</Region>
      </div>
      <div className="grid grid-cols-1 items-start gap-4 lg:gap-5 xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
        <Region label="Recent logbook">{logbook}</Region>
        <Region label="Master's countersignature">{countersign}</Region>
      </div>
      <div className="grid grid-cols-1 items-start gap-4 lg:gap-5 xl:grid-cols-2">
        <Region label="Recent activity">{activity}</Region>
        <Region label="Operational notes">{notes}</Region>
      </div>
    </div>
  );
}

function Region({ label, children }: { label: string; children: ReactNode }) {
  return (
    <section aria-label={label} className="min-w-0">
      <ErrorBoundary label={label}>{children}</ErrorBoundary>
    </section>
  );
}
