import { useState } from "react";
import type { ChecklistRun, ChecklistRunItem } from "../api/types";
import { FlatBar } from "./FlatBar";
import { Tag, buttonPrimary, buttonSecondary, type Tone } from "./ui";

const STATUS_TONE: Record<ChecklistRunItem["status"], Tone> = { open: "info", done: "ok", not_applicable: "caution" };
const STATUS_LABEL: Record<ChecklistRunItem["status"], string> = { open: "Open", done: "Done", not_applicable: "N/A" };

interface Props {
  items: ChecklistRun["items"];
  /** The run is still in progress: open steps can be ticked. */
  open: boolean;
  /** An officer is chosen and no request is in flight. */
  canAct: boolean;
  onDone: (item: ChecklistRunItem) => void;
  onNotApplicable: (item: ChecklistRunItem) => void;
}

function Node({ status, active, n }: { status: ChecklistRunItem["status"]; active: boolean; n: number }) {
  const base = "flex h-9 w-9 shrink-0 items-center justify-center border-2 font-mono text-base font-bold";
  if (status === "done") return <span aria-hidden="true" className={`${base} border-ok bg-ok text-on-accent`}>✓</span>;
  if (status === "not_applicable") return <span aria-hidden="true" className={`${base} border-caution bg-caution text-on-accent`}>–</span>;
  return (
    <span aria-hidden="true" className={`${base} ${active ? "border-accent bg-accent text-on-accent" : "border-line bg-raised text-muted"}`}>
      {n}
    </span>
  );
}

/**
 * A checklist as a timeline: one step is in focus and open, the rest are folded to one line. A ticked step
 * fills its node and the focus moves on to the next open step. Ticking and the log-line rules stay with the
 * server; this only shows them.
 */
export function SmartChecklist({ items, open, canAct, onDone, onNotApplicable }: Props) {
  const [picked, setPicked] = useState<string | null>(null);
  const firstOpen = items.find((i) => i.status === "open")?.item_id ?? null;
  const pickedStillOpen = picked !== null && items.some((i) => i.item_id === picked && i.status === "open");
  const focus = open ? (pickedStillOpen ? picked : firstOpen) : null;
  const total = items.length;
  const finished = items.filter((i) => i.status !== "open").length;
  const stepNo = focus ? items.findIndex((i) => i.item_id === focus) + 1 : total;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-2">
        <div className="flex items-baseline justify-between">
          <span className="font-sans text-5xl font-bold tabular-nums text-ink">
            {open && focus ? `Step ${stepNo}` : `${finished}`}
            <span className="text-2xl text-muted"> / {total}</span>
          </span>
          <span className="text-sm font-bold uppercase tracking-[0.06em] text-muted">{finished} of {total} finished</span>
        </div>
        <FlatBar percent={total ? (finished / total) * 100 : 0} label="Checklist progress" tone={finished === total && total > 0 ? "ok" : "accent"} />
      </div>
      <ol className="flex flex-col gap-2">
        {items.map((i, idx) => {
          const active = i.item_id === focus;
          const canTick = open && i.status === "open";
          const block =
            i.status === "done"
              ? "border-ok bg-surface"
              : i.status === "not_applicable"
                ? "border-caution bg-surface"
                : active
                  ? "border-accent bg-raised"
                  : "border-line bg-surface";
          return (
            <li key={i.item_id} className={`flex gap-3 border-2 border-l-8 p-3 ${block}`}>
              <Node status={i.status} active={active} n={idx + 1} />
              <div className="flex min-w-0 flex-1 flex-col gap-1">
                <div className="flex items-start justify-between gap-3">
                  {canTick ? (
                    <button
                      type="button"
                      aria-expanded={active}
                      onClick={() => setPicked(i.item_id)}
                      className={`min-h-[2.25rem] text-left ${active ? "text-xl font-bold text-ink" : "font-medium text-muted"}`}
                    >
                      {i.text}
                    </button>
                  ) : (
                    <span className="min-h-[2.25rem] pt-1 font-medium text-ink">{i.text}</span>
                  )}
                  {i.status !== "open" && <Tag tone={STATUS_TONE[i.status]}>{STATUS_LABEL[i.status]}</Tag>}
                </div>
                {i.note && <span className="text-sm text-muted">{i.note}</span>}
                {/* Only the step in focus shows its buttons; the others are hidden, not animated away. */}
                <div className={active ? "" : "hidden"}>
                  {canTick && (
                    <div className="flex flex-col gap-3 pt-2">
                      {i.is_log_trigger && <span className="text-sm text-muted">Writes a log line when ticked.</span>}
                      <div className="flex gap-2">
                        <button type="button" disabled={!canAct} className={buttonPrimary} onClick={() => onDone(i)}>
                          Done
                        </button>
                        {!i.is_log_trigger && (
                          <button type="button" disabled={!canAct} className={buttonSecondary} onClick={() => onNotApplicable(i)}>
                            N/A
                          </button>
                        )}
                      </div>
                    </div>
                  )}
                </div>
              </div>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
