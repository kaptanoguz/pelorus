import { useState } from "react";
import type { ChecklistRun, ChecklistRunItem } from "../api/types";
import { NeonBar } from "./NeonBar";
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

function Node({ status, active }: { status: ChecklistRunItem["status"]; active: boolean }) {
  if (status === "done")
    return (
      <span aria-hidden="true" className="animate-node-pop flex h-6 w-6 items-center justify-center rounded-full bg-ok text-on-accent shadow-[0_0_10px_rgb(var(--c-ok)/0.55)]">
        <svg viewBox="0 0 16 16" width="12" height="12" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
          <path d="M3 8.5l3.2 3L13 4.5" />
        </svg>
      </span>
    );
  if (status === "not_applicable")
    return (
      <span aria-hidden="true" className="animate-node-pop flex h-6 w-6 items-center justify-center rounded-full border border-caution text-caution">
        <span className="h-0.5 w-2.5 rounded bg-caution" />
      </span>
    );
  return (
    <span
      aria-hidden="true"
      className={`flex h-6 w-6 items-center justify-center rounded-full border ${active ? "animate-glow-breathe border-accent" : "border-line"}`}
    >
      <span className={`h-2 w-2 rounded-full ${active ? "bg-accent" : "bg-line"}`} />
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
          <span className="font-sans text-3xl font-light tabular-nums text-ink">
            {open && focus ? `Step ${stepNo}` : `${finished}`}
            <span className="text-lg text-muted"> / {total}</span>
          </span>
          <span className="text-xs uppercase tracking-[0.06em] text-muted">{finished} of {total} finished</span>
        </div>
        <NeonBar percent={total ? (finished / total) * 100 : 0} label="Checklist progress" tone={finished === total && total > 0 ? "ok" : "accent"} />
      </div>
      <ol className="flex flex-col">
        {items.map((i, idx) => {
          const active = i.item_id === focus;
          const last = idx === items.length - 1;
          const canTick = open && i.status === "open";
          return (
            <li key={i.item_id} className="relative flex gap-4">
              <div className="flex flex-col items-center">
                <Node status={i.status} active={active} />
                {!last && <span aria-hidden="true" className={`my-1 w-px flex-1 transition-colors duration-500 ${i.status === "open" ? "bg-line" : "bg-ok/50"}`} />}
              </div>
              <div className="flex min-w-0 flex-1 flex-col pb-4">
                <div className="flex items-start justify-between gap-3">
                  {canTick ? (
                    <button
                      type="button"
                      aria-expanded={active}
                      onClick={() => setPicked(i.item_id)}
                      className={`min-h-[1.5rem] text-left transition-colors duration-300 ${active ? "text-lg font-medium text-ink" : "text-ink/70"}`}
                    >
                      {i.text}
                    </button>
                  ) : (
                    <span className="text-ink/80">{i.text}</span>
                  )}
                  {i.status !== "open" && <Tag tone={STATUS_TONE[i.status]}>{STATUS_LABEL[i.status]}</Tag>}
                </div>
                {i.note && <span className="mt-1 text-xs text-muted">{i.note}</span>}
                <div className={`grid transition-[grid-template-rows] duration-300 ease-out motion-reduce:transition-none ${active ? "grid-rows-[1fr]" : "grid-rows-[0fr]"}`}>
                  <div className={`overflow-hidden ${active ? "" : "invisible"}`}>
                    {canTick && (
                      <div className={`flex flex-col gap-3 pt-3 ${active ? "animate-step-in" : ""}`}>
                        {i.is_log_trigger && <span className="text-xs text-muted">Writes a log line when ticked.</span>}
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
              </div>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
