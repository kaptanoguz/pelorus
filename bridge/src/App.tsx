import { NAV_STALE_MS, useBridgeStatus } from "./api/queries";
import { AppShell } from "./components/AppShell";
import { DashboardLayout } from "./components/DashboardLayout";
import {
  OperationalNotesPanel,
  PendingQueuePanel,
  QuickEventsPanel,
  RecentActivityPanel,
  TasksPanel,
} from "./components/panels";
import { TopStatusBar } from "./components/TopStatusBar";
import { useNow } from "./lib/useNow";

function StatusRow() {
  const now = useNow();
  const q = useBridgeStatus();
  return (
    <TopStatusBar
      now={now}
      status={q.data}
      statusAt={q.dataUpdatedAt}
      serverReachable={q.isSuccess && !q.isError}
      navStaleMs={NAV_STALE_MS}
    />
  );
}

export function App() {
  const officer = useBridgeStatus().data?.officer_on_watch ?? null;
  return (
    <AppShell
      officer={officer}
      notice={
        <p className="border-b border-line bg-caution/10 px-5 py-1.5 text-xs text-caution">
          Demo data. The bridge screen is not yet connected to the ship server; nothing here comes from a sensor or the log.
        </p>
      }
    >
      <DashboardLayout
        statusBar={<StatusRow />}
        tasks={<TasksPanel />}
        queue={<PendingQueuePanel />}
        quickEvents={<QuickEventsPanel />}
        activity={<RecentActivityPanel />}
        notes={<OperationalNotesPanel />}
      />
    </AppShell>
  );
}
