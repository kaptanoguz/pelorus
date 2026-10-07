import { NAV_STALE_MS, bridgeApi, useBridgeStatus } from "./api/queries";
import { AppShell } from "./components/AppShell";
import { CountersignPanel } from "./components/CountersignPanel";
import { DashboardLayout } from "./components/DashboardLayout";
import { LicenseBanner } from "./components/LicenseBanner";
import { DynamicLogEntryForm } from "./components/DynamicLogEntryForm";
import { OperationalNotesPanel, PendingQueuePanel, RecentActivityPanel, TasksPanel } from "./components/panels";
import { OrdersView } from "./components/OrdersView";
import { TankRobView } from "./components/TankRobView";
import { QuickEventsPanel } from "./components/QuickEventsPanel";
import { TopStatusBar } from "./components/TopStatusBar";
import { useNow } from "./lib/useNow";
import { useWatchOfficer } from "./state/useWatchOfficer";
import { useViewStore } from "./state/viewStore";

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
  const officer = useWatchOfficer();
  const view = useViewStore((s) => s.view);
  return (
    <AppShell
      officer={officer}
      notice={
        <>
        <LicenseBanner />
        <p className="border-b border-line bg-caution/10 px-5 py-1.5 text-xs text-caution">
          {bridgeApi.isDemo
            ? "Demo data. The bridge screen is not connected to the ship server; nothing here comes from a sensor or the log, and nothing can be signed."
            : "Demo data except pending approvals, quick actions, manual entry, the countersignature and the orders. Status, checklists, activity and notes are not yet read from the ship server."}
        </p>
        </>
      }
    >
      {view === "orders" ? (
        <OrdersView />
      ) : view === "tanks" ? (
        <TankRobView />
      ) : (
        <DashboardLayout
          statusBar={<StatusRow />}
          tasks={<TasksPanel />}
          queue={<PendingQueuePanel />}
          quickEvents={<QuickEventsPanel />}
          entryForm={<DynamicLogEntryForm />}
          activity={<RecentActivityPanel />}
          notes={<OperationalNotesPanel />}
          countersign={<CountersignPanel />}
        />
      )}
    </AppShell>
  );
}
