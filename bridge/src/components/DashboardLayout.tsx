import type { ReactNode } from "react";
import { ErrorBoundary } from "./ErrorBoundary";

interface Props {
  statusBar: ReactNode;
  /** Checklists assigned to this watch. */
  tasks: ReactNode;
  /** Pending entries waiting for the officer. */
  queue: ReactNode;
  /** Context-sensitive quick events. */
  quickEvents: ReactNode;
  /** Optional one-line notice above the panels (e.g. demo data). */
  notice?: ReactNode;
}

/**
 * Bridge screen: status bar on top, then tasks | pending queue | quick events.
 * Three columns on a landscape tablet or bridge PC, stacked on a narrow
 * screen. Each region scrolls on its own and fails on its own.
 */
export function DashboardLayout({ statusBar, tasks, queue, quickEvents, notice }: Props) {
  return (
    <div className="flex min-h-dvh flex-col bg-canvas text-ink lg:h-dvh">
      <ErrorBoundary label="Status bar">{statusBar}</ErrorBoundary>
      {notice}
      <main className="grid flex-1 grid-cols-1 gap-px bg-line lg:min-h-0 lg:grid-cols-[minmax(17rem,1fr)_minmax(0,2fr)_minmax(15rem,1fr)]">
        <Region label="Watch tasks">{tasks}</Region>
        <Region label="Pending entries">{queue}</Region>
        <Region label="Quick events">{quickEvents}</Region>
      </main>
    </div>
  );
}

function Region({ label, children }: { label: string; children: ReactNode }) {
  return (
    <section aria-label={label} className="flex min-h-0 flex-col bg-canvas lg:overflow-y-auto">
      <ErrorBoundary label={label}>{children}</ErrorBoundary>
    </section>
  );
}
