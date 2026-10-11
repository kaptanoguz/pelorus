import { useEffect, useState, type ReactNode } from "react";
import { useLogCodes } from "../api/queries";
import { useLayoutMode } from "../lib/useLayoutMode";
import { useDraftStore, type DraftRequest } from "../state/draftStore";
import { CountersignPanel } from "./CountersignPanel";
import { EntryForm } from "./DynamicLogEntryForm";
import { ErrorBoundary } from "./ErrorBoundary";
import { LogbookPageTable } from "./LogbookPageTable";
import { OperationalNotesPanel, PendingQueuePanel, RecentActivityPanel, TasksPanel } from "./panels";
import { QuickEventsPanel } from "./QuickEventsPanel";
import { SmartHub } from "./SmartHub";
import { TemplatesPanel } from "./TemplatesPanel";
import { ToDoSidebar } from "./ToDoSidebar";
import { ModalFrame, SegmentedControl, StateBlock } from "./ui";

type LiveTab = "pending" | "logbook" | "activity" | "countersign";

const TABS: { value: LiveTab; label: string }[] = [
  { value: "pending", label: "Pending" },
  { value: "logbook", label: "Logbook" },
  { value: "activity", label: "Activity" },
  { value: "countersign", label: "Countersign" },
];

/**
 * The bridge in one view, so the officer changes no screen to work the watch: templates and quick actions on the
 * left, the live logs in the middle (a draft started from a template or a to-do opens its form here), the smart
 * to-do on the right. From 1280 px the three columns share the height and scroll on their own; from 1024 px the
 * to-do, quick actions and templates share the right column; below that they stack, the to-do first. Each region fails on its own, so a broken card never blanks the bridge screen.
 */
export function BridgeDashboard({ statusBar }: { statusBar: ReactNode }) {
  const mode = useLayoutMode();
  const quick = (
    <>
      <QuickEventsPanel />
      <TasksPanel />
      <TemplatesPanel />
    </>
  );
  return (
    <div className="flex flex-col gap-4 lg:h-[calc(100dvh-16.5rem)] lg:min-h-[30rem]">
      <Region label="Status">{statusBar}</Region>
      {mode === "wide" ? (
        <div className="grid min-h-0 flex-1 grid-cols-[minmax(0,0.9fr)_minmax(0,1.7fr)_minmax(0,1fr)] gap-5">
          <Column label="Templates and quick actions">{quick}</Column>
          <Column label="Live logs">
            <LiveLogs />
          </Column>
          <Column label="Smart to-do">
            <ToDoSidebar />
          </Column>
        </div>
      ) : mode === "mid" ? (
        <div className="grid min-h-0 flex-1 grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)] gap-5">
          <Column label="Live logs">
            <LiveLogs />
          </Column>
          <Column label="Smart to-do, templates and quick actions">
            <ToDoSidebar />
            {quick}
          </Column>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <Column label="Smart to-do">
            <ToDoSidebar />
          </Column>
          <Column label="Templates and quick actions">{quick}</Column>
          <Column label="Live logs" className="md:col-span-2">
            <LiveLogs />
          </Column>
        </div>
      )}
    </div>
  );
}

function Column({ label, className = "", children }: { label: string; className?: string; children: ReactNode }) {
  return (
    <section aria-label={label} className={`relative flex min-h-0 min-w-0 flex-col gap-4 md:max-h-[80dvh] md:overflow-y-auto md:pr-1 lg:max-h-none lg:overflow-y-auto lg:pr-1 ${className}`}>
      <ErrorBoundary label={label}>{children}</ErrorBoundary>
    </section>
  );
}

function Region({ label, children }: { label: string; children: ReactNode }) {
  return (
    <section aria-label={label} className="min-w-0">
      <ErrorBoundary label={label}>{children}</ErrorBoundary>
    </section>
  );
}

function LiveLogs() {
  const [tab, setTab] = useState<LiveTab>("pending");
  const request = useDraftStore((s) => s.request);
  const opened = useDraftStore((s) => s.opened);
  const setOpened = useDraftStore((s) => s.setOpened);
  // A draft that was just opened is checked and signed under Pending.
  useEffect(() => {
    if (opened) setTab("pending");
  }, [opened]);
  return (
    <>
      {request && <DraftForm key={request.nonce} request={request} />}
      {opened && !request && (
        <p role="status" className="flex items-start gap-3 rounded-xl bg-ok/10 px-4 py-3 text-sm text-ok">
          <span className="flex-1">{opened}</span>
          <button type="button" onClick={() => setOpened(null)} className="shrink-0 font-medium underline">
            Dismiss
          </button>
        </p>
      )}
      <ErrorBoundary label="Suggested workflows">
        <SmartHub />
      </ErrorBoundary>
      <SegmentedControl label="Live logs" options={TABS} value={tab} onChange={setTab} />
      {tab === "pending" && <PendingQueuePanel />}
      {tab === "logbook" && <LogbookPageTable />}
      {tab === "activity" && (
        <>
          <RecentActivityPanel />
          <OperationalNotesPanel />
        </>
      )}
      {tab === "countersign" && <CountersignPanel />}
    </>
  );
}

/** The form of the template or to-do that was tapped. Saving opens a PENDING draft; nothing is approved or signed here. */
function DraftForm({ request }: { request: DraftRequest }) {
  const codes = useLogCodes(request.book);
  const close = useDraftStore((s) => s.close);
  const setOpened = useDraftStore((s) => s.setOpened);
  const code = codes.data?.filter((c) => c.entry_code === request.entryCode);
  return (
    <ModalFrame labelledBy="draft-form-title" large>
      <h2 id="draft-form-title" className="text-sm font-semibold uppercase tracking-[0.06em] text-accent">
        New entry: {request.label}
      </h2>
      {codes.isPending && <p className="text-sm text-muted">Loading…</p>}
      {codes.isError && <StateBlock kind="offline" title="Ship server unreachable. The form cannot be opened now." onRetry={() => void codes.refetch()} />}
      {code && code.length === 0 && (
        <StateBlock kind="nodata" title={`The ship server has no ${request.entryCode} form.`} detail="Use the Manual screen to enter this line by hand." />
      )}
      {code && code.length > 0 && (
        <EntryForm
          book={request.book}
          codes={code}
          initialCode={request.entryCode}
          initialValues={request.defaults}
          onCancel={close}
          onOpened={(text, warnings = []) => setOpened(warnings.length ? `${text} ${warnings.join(" ")}` : text)}
        />
      )}
    </ModalFrame>
  );
}
