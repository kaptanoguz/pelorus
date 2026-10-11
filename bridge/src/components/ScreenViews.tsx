// The sidebar screens other than Home, Orders and Tanks. Each reads the ship server through the same hooks as
// the dashboard cards; nothing here is demo data when VITE_SHIP_API_URL is set.

import { NAV_STALE_MS, useBridgeStatus, useVoyage, useLicenseStatus, useLogbookPage, useAssignedChecklists, usePendingEntries } from "../api/queries";
import { formatLogDate, formatShipDateTime, formatZoneDescription, shipDate } from "../lib/format";
import { useNow } from "../lib/useNow";
import { useViewStore } from "../state/viewStore";
import { BOOKS } from "./CountersignPanel";
import { CrewCard } from "./CrewCard";
import { DynamicLogEntryForm } from "./DynamicLogEntryForm";
import { ManualFixCard } from "./ManualFixCard";
import { ReportDownload } from "./ReportDownload";
import { NmeaCard } from "./NmeaCard";
import { VesselProfileCard } from "./VesselProfileCard";
import { VoyagePlanPanel } from "./VoyagePlanPanel";
import { FormsLibrary } from "./FormsLibrary";
import { OperationalNotesPanel, PendingQueuePanel, RecentActivityPanel } from "./panels";
import { BOOK_LABEL } from "./PinSignatureModal";
import { ThemeToggle } from "./ThemeToggle";
import { UpdateCard } from "./UpdateCard";
import { TopStatusBar } from "./TopStatusBar";
import { Card, CardHeader, PageTitle, Tag, buttonSecondary } from "./ui";
import { ChartIcon, CompassIcon, EditIcon, GearIcon } from "./icons";
import type { Book } from "../api/types";

const NUM_ROWS = new Set(["IMO", "Call sign", "Ship's time"]);

/** Voyage: where the ship is now (the ship server's navigation snapshot), vessel and recent events. */
export function VoyageView() {
  const now = useNow();
  const q = useBridgeStatus();
  const voyage = useVoyage();
  const v = q.data?.vessel;
  return (
    <div className="flex flex-col gap-5">
      <PageTitle icon={<CompassIcon />} sub="Navigation now, the vessel and the voyage plan. Values come from the NMEA feed; nothing old is shown as current.">Voyage</PageTitle>
      <TopStatusBar now={now} status={q.data} statusAt={q.dataUpdatedAt} serverReachable={q.isSuccess && !q.isError} navStaleMs={NAV_STALE_MS} voyage={voyage.data} />
      {v && (
        <Card className="p-4">
          <dl className="grid grid-cols-2 gap-x-6 gap-y-2 text-sm sm:grid-cols-4">
            {[
              ["Vessel", v.name],
              ["IMO", v.imo],
              ["Flag", v.flag || "–"],
              ["Type", v.vessel_type || "–"],
              ["Call sign", v.call_sign || "–"],
              ["Ship's time", `${formatShipDateTime(now.getTime(), v.ship_time_offset_min)} (${formatZoneDescription(v.ship_time_offset_min)})`],
              ["Office sync", q.data!.sync.state + (q.data!.sync.detail ? `: ${q.data!.sync.detail}` : "")],
            ].map(([k, val]) => (
              <div key={k} className="flex flex-col">
                <dt className="text-label uppercase text-muted">{k}</dt>
                <dd className={NUM_ROWS.has(k as string) ? "num" : "text-ink"}>{val}</dd>
              </div>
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

/** Manual: the deck and engine entry form. Each field says whether its value came from a sensor or was typed. */
export function ManualView() {
  return (
    <div className="flex flex-col gap-5">
      <PageTitle icon={<EditIcon />} sub="Open a draft by hand. NMEA values fill empty fields and are marked NMEA; anything you type is marked MANUAL. Nothing is in the log until an officer approves and signs it.">
        Manual entry
      </PageTitle>
      <DynamicLogEntryForm />
    </div>
  );
}

/** Tasks: the bridge forms of the ship and the drafts waiting for approval or signature. */
export function TasksView() {
  return (
    <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
      <FormsLibrary />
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
    <tr className="border-t border-line even:bg-raised/30">
      <td className="border-r border-line px-3 py-2 text-ink">{BOOK_LABEL[book]}</td>
      <td className="num border-r border-line px-3 py-2 text-right">{p ? p.entries.length : "–"}</td>
      <td className="num border-r border-line px-3 py-2 text-right">{p ? p.unsigned.length : "–"}</td>
      <td className="border-r border-line px-3 py-2">
        {p ? p.entries.length === 0 ? <Tag>Empty</Tag> : p.countersigned ? <Tag tone="ok">Countersigned</Tag> : p.stale ? <Tag tone="caution">Out of date</Tag> : <Tag tone="accent">Open</Tag> : q.isError ? <Tag tone="alarm">No data</Tag> : null}
      </td>
      <td className="px-3 py-1.5 text-right">
        <button
          type="button"
          className={`${buttonSecondary} min-h-[2.5rem] px-4 text-sm`}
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
      <PageTitle icon={<ChartIcon />} sub="Only signed entries go into the official report.">Reports</PageTitle>
      <Card>
        <CardHeader icon={<ChartIcon />} title={`Books on ${formatLogDate(date)}`} />
        <div className="px-4 pb-4">
          <div className="overflow-x-auto rounded border border-line-strong">
          <table className="w-full border-collapse text-left text-sm">
            <thead className="bg-raised text-label uppercase text-muted">
              <tr>
                <th className="border-b-2 border-r border-line-strong px-3 py-2 font-semibold">Book</th>
                <th className="border-b-2 border-r border-line-strong px-3 py-2 text-right font-semibold">Entries</th>
                <th className="border-b-2 border-r border-line-strong px-3 py-2 text-right font-semibold">Unsigned</th>
                <th className="border-b-2 border-r border-line-strong px-3 py-2 font-semibold">Page</th>
                <th className="border-b-2 border-line-strong px-3 py-2" />
              </tr>
            </thead>
            <tbody>
              {BOOKS.map((b) => (
                <BookRow key={b} book={b} date={date} offset={offset} />
              ))}
            </tbody>
          </table>
          </div>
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
      <PageTitle icon={<GearIcon />}>Settings</PageTitle>
      <VesselProfileCard />
      <NmeaCard />
      <Card className="flex flex-col gap-3 p-4">
        <div className="flex items-center justify-between">
          <span className="text-sm text-ink">Day / night mode</span>
          <ThemeToggle />
        </div>
        <dl className="grid grid-cols-[11rem_minmax(0,1fr)] items-baseline gap-y-1.5 rounded border border-line bg-surface px-3 py-2 text-sm">
          {rows.map(([k, v]) => (
            <div key={k} className="contents">
              <dt className="text-label uppercase text-muted">{k}</dt>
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
