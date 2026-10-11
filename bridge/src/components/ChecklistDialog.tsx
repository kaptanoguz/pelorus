import { useEffect, useState } from "react";
import { useChecklistRun, useChecklistStep, useCrew } from "../api/queries";
import type { ChecklistRun, ChecklistRunItem, Officer } from "../api/types";
import { ChecklistFormCard, type TickPayload } from "./ChecklistFormCard";
import { ModalFrame, Tag, buttonPrimary, buttonSecondary } from "./ui";

interface Props {
  /** The template to start, or the run already open for it. */
  templateId: string;
  title: string;
  runId: string | null;
  officer: Officer | null;
  onClose: () => void;
}

const MIN_REASON = 3;
const SCOPE_LABEL = { any: "Any time", sea: "At sea", anchor: "At anchor", port: "In port" } as const;

/**
 * A company form from the ship server, opened as one big card. Each answer is written at once; an item that writes
 * a log line opens a pending draft, which is approved and signed from the queue like any other. Nothing here is
 * queued offline: a step the server does not answer fails and says so.
 */
export function ChecklistDialog({ templateId, title, runId, officer, onClose }: Props) {
  const step = useChecklistStep();
  const [startedId, setStartedId] = useState(runId);
  const run = useChecklistRun(startedId);
  const crew = useCrew();
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [stopping, setStopping] = useState(false);
  const [reason, setReason] = useState("");

  useEffect(() => {
    const onKey = (ev: KeyboardEvent) => ev.key === "Escape" && !step.isPending && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [step.isPending, onClose]);

  const data: ChecklistRun | undefined = run.data;
  const open = data?.status === "in_progress";
  const officerId = officer?.officer_id ?? "";
  const nameOf = (id: string) => crew.data?.find((m) => m.user_id === id)?.name ?? id;

  async function go(s: Parameters<typeof step.mutateAsync>[0], done?: (r: ChecklistRun) => string | null) {
    setError(null);
    setNotice(null);
    try {
      const r = await step.mutateAsync(s);
      setStartedId(r.run_id);
      setStopping(false);
      setReason("");
      setNotice(r.pending_entry_id ? "A draft was opened in Pending approvals." : (done?.(r) ?? null));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Not saved.");
    }
  }

  const busy = step.isPending;
  const left = data?.items.filter((i) => i.required && i.status === "open").length ?? 0;

  return (
    <ModalFrame labelledBy="checklist-title" xl>
      <div className="flex flex-col gap-1">
        <div className="flex flex-wrap items-center gap-2">
          <h2 id="checklist-title" className="text-sm font-semibold uppercase tracking-[0.06em] text-accent">
            Bridge form
          </h2>
          {data?.category && <Tag>{data.category}</Tag>}
          {data?.scope && data.scope !== "any" && <Tag tone="accent">{SCOPE_LABEL[data.scope]}</Tag>}
        </div>
        <p className="text-2xl font-bold text-ink">{data?.title ?? title}</p>
        {data?.description && <p className="text-sm text-muted">{data.description}</p>}
        {data && (
          <p className="text-xs text-muted">
            Started by {nameOf(data.started_by)} · {data.status.replace("_", " ")}
          </p>
        )}
      </div>

      {!officer && (
        <p role="alert" className="text-sm font-medium text-caution">
          Choose the officer on watch first. Every step is recorded under their name.
        </p>
      )}

      {startedId === null ? (
        <button
          type="button"
          disabled={!officer || busy}
          className={buttonPrimary}
          onClick={() => go({ kind: "start", templateId, officerId })}
        >
          {busy ? "Starting…" : "Start form"}
        </button>
      ) : run.isPending ? (
        <p className="text-sm text-muted">Reading the form…</p>
      ) : run.isError ? (
        <p role="alert" className="text-sm font-medium text-alarm">
          {run.error instanceof Error ? run.error.message : "The form could not be read."}
        </p>
      ) : (
        data && (
          <ChecklistFormCard
            run={data}
            open={open}
            canAct={!!officer && !busy}
            onTick={(item: ChecklistRunItem, p: TickPayload) =>
              void go({ kind: "complete_item", runId: data.run_id, itemId: item.item_id, officerId, note: p.note, answer: p.answer })
            }
            onNotApplicable={(item, why) => void go({ kind: "not_applicable", runId: data.run_id, itemId: item.item_id, officerId, reason: why })}
            onTickMany={(items) => void go({ kind: "complete_items", runId: data.run_id, itemIds: items.map((i) => i.item_id), officerId })}
          />
        )
      )}

      {stopping && data && (
        <form
          className="flex flex-col gap-3 rounded-xl border border-line bg-canvas p-4"
          onSubmit={(ev) => {
            ev.preventDefault();
            if (reason.trim().length >= MIN_REASON && !busy) void go({ kind: "abandon", runId: data.run_id, officerId, reason: reason.trim() });
          }}
        >
          <label htmlFor="checklist-stop" className="text-xs font-medium uppercase tracking-[0.06em] text-muted">
            Reason for stopping
          </label>
          <textarea
            id="checklist-stop"
            autoFocus
            rows={2}
            value={reason}
            disabled={busy}
            onChange={(ev) => setReason(ev.target.value)}
            className="rounded-xl border border-line bg-surface px-4 py-3 text-base text-ink"
          />
          <div className="grid grid-cols-2 gap-3">
            <button type="button" disabled={busy} className={buttonSecondary} onClick={() => setStopping(false)}>
              Back
            </button>
            <button type="submit" disabled={reason.trim().length < MIN_REASON || busy} className={buttonPrimary}>
              {busy ? "Saving…" : "Stop form"}
            </button>
          </div>
        </form>
      )}

      {error && (
        <p role="alert" className="text-sm font-medium text-alarm">
          {error}
        </p>
      )}
      {notice && (
        <p role="status" className="text-sm font-medium text-ok">
          {notice}
        </p>
      )}

      <div className="sticky -bottom-6 -mx-6 -mb-6 flex flex-col gap-2 border-t-2 border-line bg-surface px-6 py-4">
        {open && data ? (
          <div className="grid grid-cols-2 gap-3">
            <button type="button" disabled={!officer || busy} className={buttonSecondary} onClick={() => (setStopping(true), setReason(""))}>
              Stop form
            </button>
            <button
              type="button"
              disabled={!officer || busy || left > 0}
              className={buttonPrimary}
              onClick={() => go({ kind: "complete", runId: data.run_id, officerId }, () => "Form completed. The log line is in Pending approvals.")}
            >
              {left > 0 ? `${left} required left` : "Complete form"}
            </button>
          </div>
        ) : (
          <button type="button" onClick={onClose} className={`${buttonSecondary} w-full`}>
            Close
          </button>
        )}
        {open && (
          <button type="button" onClick={onClose} disabled={busy} className="text-sm text-muted underline">
            Close, continue later
          </button>
        )}
      </div>
    </ModalFrame>
  );
}
