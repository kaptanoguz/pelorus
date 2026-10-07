// The three work panels. Approve and sign work against the current data
// layer; starting a checklist and opening a quick event draft come next.

import { useState } from "react";
import { DEMO_PIN } from "../api/mock";
import { bridgeApi, useApproveEntry, useAssignedChecklists, useBridgeStatus, usePendingEntries, useSignEntry, useSuggestedEvents } from "../api/queries";
import type { FieldValue, Officer, QueuedEntry, SourceKind } from "../api/types";
import { formatClock } from "../lib/format";
import { Panel } from "./Panel";
import { PinSignatureModal } from "./PinSignatureModal";

const SOURCE_LABEL: Record<SourceKind, string> = {
  officer: "officer",
  checklist: "checklist",
  quick_event: "quick event",
  nmea0183: "NMEA 0183",
  nmea2000: "NMEA 2000",
  signalk: "Signal K",
  voice_note: "voice note",
  constant: "fixed",
};

export function TasksPanel() {
  const query = useAssignedChecklists();
  return (
    <Panel title="Watch tasks" query={query} count={(d) => d.length}>
      {(lists) => (
        <ul className="divide-y divide-line">
          {lists.map((c) => {
            const done = c.run ? Object.values(c.run.items).filter((s) => s !== "open").length : 0;
            return (
              <li key={c.template_id} className="flex min-h-touch-lg flex-col justify-center gap-1 px-4 py-3">
                <span className="text-ink">{c.title}</span>
                <span className="font-mono text-sm text-muted">
                  {c.run ? `${done}/${c.item_count} done` : `${c.item_count} items · not started`}
                  {c.due_at && ` · due ${formatClock(new Date(c.due_at))}Z`}
                </span>
              </li>
            );
          })}
        </ul>
      )}
    </Panel>
  );
}

function FieldLine({ name, field }: { name: string; field: FieldValue }) {
  return (
    <div className="grid grid-cols-[7rem_1fr] gap-x-3 text-sm">
      <dt className="text-muted">{name}</dt>
      <dd className="min-w-0">
        <span className="font-mono text-ink">
          {String(field.value ?? "—")}
          {field.unit ? ` ${field.unit}` : ""}
        </span>
        <span className="ml-2 text-xs text-muted" title={field.source_ref ?? undefined}>
          · {SOURCE_LABEL[field.source]}
        </span>
      </dd>
    </div>
  );
}

const actionButton =
  "min-h-touch min-w-[8rem] border px-5 font-medium disabled:cursor-not-allowed disabled:opacity-40";

function EntryActions({ entry, officer, onSign }: { entry: QueuedEntry; officer: Officer | null; onSign: () => void }) {
  const approve = useApproveEntry();
  const pending = entry.status === "pending";
  const approved = entry.status === "approved";

  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        {pending && (
          <button
            type="button"
            disabled={!officer || approve.isPending}
            onClick={() =>
              officer &&
              approve.mutate({ entryId: entry.current.entry_id, revision: entry.revision, officerId: officer.officer_id })
            }
            className={`${actionButton} border-line bg-raised text-ink`}
          >
            {approve.isPending ? "Approving…" : "Approve"}
          </button>
        )}
        <button
          type="button"
          disabled={!officer || !approved}
          title={pending ? "Approve the entry first" : undefined}
          onClick={onSign}
          className={`${actionButton} border-accent bg-raised text-accent`}
        >
          Sign…
        </button>
        {approved && <span className="text-xs text-muted">Approved by {entry.approved_by}. Not locked until signed.</span>}
      </div>
      {approve.isError && (
        <p role="alert" className="text-sm text-alarm">
          Not approved: {approve.error.message}
        </p>
      )}
    </div>
  );
}

export function PendingQueuePanel() {
  const query = usePendingEntries();
  const officer = useBridgeStatus().data?.officer_on_watch ?? null;
  const sign = useSignEntry();
  const [signing, setSigning] = useState<QueuedEntry | null>(null);

  return (
    <>
      <Panel
        title="Pending entries"
        query={query}
        count={(d) => d.length}
        footnote="A pending line is a draft. Approving puts it in the log; signing with the officer's PIN locks it. Sensor values only fill the draft; the source is shown on every value."
      >
        {(entries) =>
          entries.length === 0 ? (
            <p className="px-4 py-3 text-sm text-muted">Nothing waiting.</p>
          ) : (
            <ul className="divide-y divide-line">
              {entries.map((entry) => {
                const e = entry.current;
                return (
                  <li key={e.entry_id} className="flex flex-col gap-2 px-4 py-3">
                    <div className="flex items-baseline justify-between gap-3">
                      <span className="text-ink">{e.title}</span>
                      <span className="shrink-0 font-mono text-sm text-muted">{formatClock(new Date(e.occurred_at))}Z</span>
                    </div>
                    <span className="text-xs uppercase tracking-wider text-caution">
                      {entry.status} · {e.book} · {e.entry_code}
                    </span>
                    <dl className="flex flex-col gap-1">
                      {Object.entries(e.fields).map(([k, f]) => (
                        <FieldLine key={k} name={k} field={f} />
                      ))}
                    </dl>
                    <EntryActions entry={entry} officer={officer} onSign={() => setSigning(entry)} />
                  </li>
                );
              })}
            </ul>
          )
        }
      </Panel>
      {signing && officer && (
        <PinSignatureModal
          entry={signing}
          signer={officer}
          demo={bridgeApi.isDemo}
          demoPin={bridgeApi.isDemo ? DEMO_PIN : undefined}
          onClose={() => setSigning(null)}
          onSign={(pin) =>
            sign.mutateAsync({
              entry_id: signing.current.entry_id,
              revision: signing.revision,
              signer_id: officer.officer_id,
              pin,
            })
          }
        />
      )}
    </>
  );
}

export function QuickEventsPanel() {
  const query = useSuggestedEvents();
  return (
    <Panel
      title="Quick events"
      query={query}
      footnote="A quick event opens a pending draft for the officer to check and sign. Not yet wired to the ship server."
    >
      {(events) => (
        <div className="flex flex-col gap-3 p-4">
          {events.map((ev) => (
            <button
              key={ev.event_code}
              type="button"
              disabled
              className="flex min-h-touch-lg flex-col items-start justify-center border border-line bg-raised px-4 py-2 text-left disabled:cursor-not-allowed"
            >
              <span className="font-medium text-ink">{ev.label}</span>
              <span className="text-xs text-muted">{ev.reason}</span>
            </button>
          ))}
        </div>
      )}
    </Panel>
  );
}
