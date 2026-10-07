import { NAV_STALE_MS, useBridgeStatus } from "./api/queries";
import { DashboardLayout } from "./components/DashboardLayout";
import { PendingQueuePanel, QuickEventsPanel, TasksPanel } from "./components/panels";
import { TopStatusBar } from "./components/TopStatusBar";
import { useNow } from "./lib/useNow";

function StatusBar() {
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
  return (
    <DashboardLayout
      statusBar={<StatusBar />}
      notice={
        <p className="border-b border-line bg-surface px-4 py-1.5 text-xs text-caution">
          Demo data. The bridge screen is not yet connected to the ship server; nothing here comes from a sensor or the log.
        </p>
      }
      tasks={<TasksPanel />}
      queue={<PendingQueuePanel />}
      quickEvents={<QuickEventsPanel />}
    />
  );
}
