// The sidebar screens other than Home, Orders and Tanks. Each reads the ship server through the same hooks as
// the dashboard cards; nothing here is demo data when VITE_SHIP_API_URL is set.

import { NAV_STALE_MS, useBridgeStatus, useVoyage, useLicenseStatus, useLogbookPage, useAssignedChecklists, usePendingEntries } from "../api/queries";
import { formatLogDate, formatShipDateTime, formatZoneDescription, shipDate } from "../lib/format";
import { useNow } from "../lib/useNow";
import { useViewStore } from "../state/viewStore";
import { BOOKS, CountersignPanel } from "./CountersignPanel";
import { CrewCard } from "./CrewCard";
import { DynamicLogEntryForm } from "./DynamicLogEntryForm";
import { ManualFixCard } from "./ManualFixCard";
import { ReportDownload } from "./ReportDownload";
import { VesselProfileCard } from "./VesselProfileCard";
import { VoyagePlanPanel } from "./VoyagePlanPanel";
import { LogbookPageTable } from "./LogbookPageTable";
import { OperationalNotesPanel, PendingQueuePanel, RecentActivityPanel, TasksPanel } from "./panels";
import { BOOK_LABEL } from "./PinSignatureModal";
import { ThemeToggle } from "./ThemeToggle";
import { UpdateCard } from "./UpdateCard";
import { TopStatusBar } from "./TopStatusBar";
import { Card, CardHeader, DataRow, Tag } from "./ui";
import { BookIcon, ChartIcon, CompassIcon, EditIcon, GearIcon, ShipIcon } from "./icons";
import type { Book } from "../api/types";

function Title({ icon, children, sub }: { icon: React.ReactNode; children: React.ReactNode; sub?: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-1">
      <div className="flex items-center gap-3">
        <span className="text-accent">{icon}</span>
        <h1 className="text-2xl font-semibold text-ink">{children}</h1>
      </div>
      {sub && <p className="max-w-3xl text-sm text-muted">{sub}</p>}
    </div>
  );
}

/** Voyage: where the ship is now (the ship server's navigation snapshot), vessel and recent events. */
export function VoyageView() {
  const now = useNow();
  const q = useBridgeStatus();
  const voyage = useVoyage();
  const v = q.data?.vessel;
  return (
    <div className="flex flex-col gap-5">
      <Title icon={<CompassIcon />} sub="Navigation now, the vessel and the voyage plan. Values come from the NMEA feed; nothing old is shown as current.">Voyage</Title>
      <TopStatusBar now={now} status={q.data} statusAt={q.dataUpdatedAt} serverReachable={q.isSuccess && !q.isError} navStaleMs={NAV_STALE_MS} voyage={voyage.data} />
      {v && (
        <Card>
          <CardHeader icon={<ShipIcon />} title="Vessel" />
          <dl className="grid grid-cols-1 gap-x-8 px-5 pb-4 md:grid-cols-2">
            {(
              [
                ["Name", v.name],
                ["IMO", v.imo],
                ["Flag", v.flag],
                ["Type", v.vessel_type],
                ["Call sign", v.call_sign],
                ["Ship's time", `${formatShipDateTime(now.getTime(), v.ship_time_offset_min)} (${formatZoneDescription(v.ship_time_offset_min)})`],
                ["Office sync", q.data!.sync.state + (q.data!.sync.detail ? `: ${q.data!.sync.detail}` : "")],
              ] as [string, string | undefined][]
            )
              .filter(([, val]) => val)
              .map(([k, val]) => (
                <DataRow key={k} label={k}>
                  {val}
                </DataRow>
              ))}
          </dl>
        </Card>
      )}
      <ManualFixCard />
      <VoyagePlanPanel />
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <RecentActivityPanel />
        <OperationalNotesPanel />
      </div>
    </div>
  );
}

/** Logbook: one book's day with its countersignature. */
export function LogbookView() {
  return (
    <div className="flex flex-col gap-5">
      <Title icon={<BookIcon />} sub="Every entry is signed first by the officer in charge, then countersigned by the Master (Chief Engineer for the engine log) on the page.">Logbook</Title>
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
        <LogbookPageTable withControls />
        <CountersignPanel />
      </div>
      <DynamicLogEntryForm />
    </div>
  );
}

/** Manual: the deck and engine entry form. Each field says whether its value came from a sensor or was typed. */
export function ManualView() {
  return (
    <div className="flex flex-col gap-5">
      <Title icon={<EditIcon />} sub="Open a draft by hand. NMEA values fill empty fields and are marked NMEA; anything you type is marked MANUAL. Nothing is in the log until an officer approves and signs it.">
        Manual entry
      </Title>
      <DynamicLogEntryForm />
    </div>
  );
}

/** Tasks: the checklists of this watch and the drafts waiting for approval or signature. */
export function TasksView() {
  return (
    <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.5fr)]">
      <TasksPanel />
      <PendingQueuePanel />
    </div>
  );
}

function BookRow({ book, date, offset }: { book: Book; date: string; offset: number }) {
  const q = useLogbookPage(book, date, offset);
  const setBook = useViewStore((s) => s.setBook);
  const setView = useViewStore((s) => s.setView);
  const p = q.data;
  return (
    <tr className="border-t border-line">
      <td className="py-2 pr-4 text-ink">{BOOK_LABEL[book]}</td>
      <td className="py-2 pr-4 font-mono">{p ? p.entries.length : "–"}</td>
      <td className="py-2 pr-4 font-mono">{p ? p.unsigned.length : "–"}</td>
      <td className="py-2 pr-4">
        {p ? p.entries.length === 0 ? <Tag>Empty</Tag> : p.countersigned ? <Tag tone="ok">Countersigned</Tag> : p.stale ? <Tag tone="caution">Out of date</Tag> : <Tag tone="accent">Open</Tag> : q.isError ? <Tag tone="alarm">No data</Tag> : null}
      </td>
      <td className="py-2">
        <button
          type="button"
          className="text-sm font-medium text-accent"
          onClick={() => {
            setBook(book);
            setView("logbook");
          }}
        >
          Open
        </button>
      </td>
    </tr>
  );
}

/** Reports: the state of every book for today's ship date, and the inspector PDF download (crew PIN, no token). */
export function ReportsView() {
  const now = useNow();
  const offset = useBridgeStatus().data?.vessel.ship_time_offset_min ?? 0;
  const date = shipDate(now, offset);
  return (
    <div className="flex flex-col gap-5">
      <Title icon={<ChartIcon />} sub="Only signed entries go into the official report.">Reports</Title>
      <Card>
        <CardHeader icon={<ChartIcon />} title={`Books on ${formatLogDate(date)}`} />
        <div className="overflow-x-auto px-5 pb-4">
          <table className="w-full text-left text-sm">
            <thead className="text-xs uppercase tracking-[0.06em] text-muted">
              <tr>
                <th className="py-2 pr-4 font-medium">Book</th>
                <th className="py-2 pr-4 font-medium">Entries</th>
                <th className="py-2 pr-4 font-medium">Unsigned</th>
                <th className="py-2 pr-4 font-medium">Page</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {BOOKS.map((b) => (
                <BookRow key={b} book={b} date={date} offset={offset} />
              ))}
            </tbody>
          </table>
        </div>
      </Card>
      <ReportDownload />
    </div>
  );
}

/** Settings: what this station is connected to. Accounts are changed under the account button in the header. */
export function SettingsView() {
  const licence = useLicenseStatus();
  const checklists = useAssignedChecklists();
  const pending = usePendingEntries();
  const rows: [string, string][] = [
    ["Ship server", import.meta.env.VITE_SHIP_API_URL || "not set: demo data"],
    ["Licence", licence.data ? `${licence.data.state}: ${licence.data.message}` : "–"],
    ["Checklists assigned", checklists.data ? String(checklists.data.length) : "–"],
    ["Drafts waiting", pending.data ? String(pending.data.length) : "–"],
    ["Version", __APP_VERSION__],
  ];
  return (
    <div className="mx-auto flex w-full max-w-3xl flex-col gap-5">
      <Title icon={<GearIcon />}>Settings</Title>
      <VesselProfileCard />
      <Card className="flex flex-col gap-3 p-5">
        <div className="flex items-center justify-between">
          <span className="text-sm text-ink">Day / night mode</span>
          <ThemeToggle />
        </div>
        <dl className="grid grid-cols-[10rem_minmax(0,1fr)] gap-y-2 text-sm">
          {rows.map(([k, v]) => (
            <div key={k} className="contents">
              <dt className="text-muted">{k}</dt>
              <dd className="break-words text-ink">{v}</dd>
            </div>
          ))}
        </dl>
      </Card>
      <CrewCard />
      <UpdateCard />
    </div>
  );
}
