// First cut of the three work panels, read-only. Actions (start a checklist,
// approve and sign, open a quick event draft) are wired once the ship server
// exposes them.

import { useAssignedChecklists, usePendingEntries, useSuggestedEvents } from "../api/queries";
import type { FieldValue, SourceKind } from "../api/types";
import { formatClock } from "../lib/format";
import { Panel } from "./Panel";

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

export function PendingQueuePanel() {
  const query = usePendingEntries();
  return (
    <Panel
      title="Pending entries"
      query={query}
      count={(d) => d.length}
      footnote="A pending line is a draft. It joins the log when the officer approves it and is locked only when signed. Sensor values only fill the draft; the source is shown on every value."
    >
      {(entries) =>
        entries.length === 0 ? (
          <p className="px-4 py-3 text-sm text-muted">Nothing waiting.</p>
        ) : (
          <ul className="divide-y divide-line">
            {entries.map(({ current: e, status }) => (
              <li key={e.entry_id} className="flex flex-col gap-2 px-4 py-3">
                <div className="flex items-baseline justify-between gap-3">
                  <span className="text-ink">{e.title}</span>
                  <span className="shrink-0 font-mono text-sm text-muted">{formatClock(new Date(e.occurred_at))}Z</span>
                </div>
                <span className="text-xs uppercase tracking-wider text-caution">
                  {status} · {e.book} · {e.entry_code}
                </span>
                <dl className="flex flex-col gap-1">
                  {Object.entries(e.fields).map(([k, f]) => (
                    <FieldLine key={k} name={k} field={f} />
                  ))}
                </dl>
              </li>
            ))}
          </ul>
        )
      }
    </Panel>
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
