import { NAV_STALE_MS, bridgeApi, useBridgeStatus } from "./api/queries";
import { AppShell } from "./components/AppShell";
import { BridgeDashboard } from "./components/BridgeDashboard";
import { EngineStatusboard } from "./components/EngineStatusboard";
import { LicenseBanner } from "./components/LicenseBanner";
import { LoginScreen } from "./components/LoginScreen";
import { ManualView, ReportsView, SettingsView, TasksView, VoyageView } from "./components/ScreenViews";
import { LogbookScreen } from "./components/LogbookScreen";
import { OrdersView } from "./components/OrdersView";
import { TankRobView } from "./components/TankRobView";
import { TopStatusBar } from "./components/TopStatusBar";
import { useNow } from "./lib/useNow";
import { useWatchOfficer } from "./state/useWatchOfficer";
import { useSessionStore } from "./state/sessionStore";
import { useViewStore } from "./state/viewStore";

function StatusRow({ compact = false }: { compact?: boolean }) {
  const now = useNow();
  const q = useBridgeStatus();
  return (
    <TopStatusBar
      onRetry={() => void q.refetch()}
      now={now}
      status={q.data}
      statusAt={q.dataUpdatedAt}
      serverReachable={q.isSuccess && !q.isError}
      navStaleMs={NAV_STALE_MS}
      compact={compact}
    />
  );
}

export function App() {
  const officer = useWatchOfficer();
  const view = useViewStore((s) => s.view);
  const signedIn = useSessionStore((s) => s.token !== null && !s.pinChangeRequired);
  // Demo data has no ship server to check a PIN against: the station opens without one.
  if (!bridgeApi.isDemo && !signedIn) return <LoginScreen />;
  return (
    <AppShell
      officer={officer}
      notice={
        <>
          <LicenseBanner />
          {bridgeApi.isDemo && (
            <p className="border-b border-line bg-caution/10 px-5 py-1.5 text-xs text-caution">
              Demo data. This screen is not connected to a ship server; nothing here comes from a sensor or the log, and nothing can be signed.
            </p>
          )}
        </>
      }
    >
      {view === "orders" ? (
        <OrdersView />
      ) : view === "tanks" ? (
        <TankRobView />
      ) : view === "engine" ? (
        <EngineStatusboard />
      ) : view === "voyage" ? (
        <VoyageView />
      ) : view === "logbook" ? (
        <LogbookScreen />
      ) : view === "tasks" ? (
        <TasksView />
      ) : view === "reports" ? (
        <ReportsView />
      ) : view === "manual" ? (
        <ManualView />
      ) : view === "settings" ? (
        <SettingsView />
      ) : (
        <BridgeDashboard statusBar={<StatusRow compact />} />
      )}
    </AppShell>
  );
}
