import type { ReactNode } from "react";
import { ErrorBoundary } from "./ErrorBoundary";

interface Props {
  /** Vessel, navigation and health cards. */
  statusBar: ReactNode;
  /** Checklists assigned to this watch. */
  tasks: ReactNode;
  /** Pending entries waiting for the officer. */
  queue: ReactNode;
  /** Context-sensitive quick actions. */
  quickEvents: ReactNode;
  /** Deck and engine log manual entry form. */
  entryForm: ReactNode;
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
 * Dashboard body: status row, then watch tasks | pending approvals | quick
 * actions, then the manual entry form, then recent activity | operational notes | master's countersignature. Columns from 1280 px,
 * stacked below. Each region fails on its own, so a broken card never
 * blanks the bridge screen.
 */
export function DashboardLayout({ statusBar, tasks, queue, quickEvents, entryForm, activity, notes, countersign, logbook }: Props) {
  return (
    <div className="flex flex-col gap-4 lg:gap-5">
      <Region label="Status">{statusBar}</Region>
      <div className="grid grid-cols-1 gap-4 lg:gap-5 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.5fr)_minmax(0,0.95fr)]">
        <Region label="Watch tasks">{tasks}</Region>
        <Region label="Pending approvals">{queue}</Region>
        <Region label="Quick actions">{quickEvents}</Region>
      </div>
      <Region label="Logbook page">{logbook}</Region>
      <Region label="Manual entry">{entryForm}</Region>
      <div className="grid grid-cols-1 gap-4 lg:gap-5 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)_minmax(0,0.95fr)]">
        <Region label="Recent activity">{activity}</Region>
        <Region label="Operational notes">{notes}</Region>
        <Region label="Master's countersignature">{countersign}</Region>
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
