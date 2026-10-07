import { useEffect, useState } from "react";
import { useChecklistRun, useChecklistStep, useCrew } from "../api/queries";
import type { ChecklistRun, ChecklistRunItem, Officer } from "../api/types";
import { ModalFrame, Tag, buttonPrimary, buttonSecondary, type Tone } from "./ui";

interface Props {
  /** The template to start, or the run already open for it. */
  templateId: string;
  title: string;
  runId: string | null;
  officer: Officer | null;
  onClose: () => void;
}

const STATUS_TONE: Record<ChecklistRunItem["status"], Tone> = { open: "info", done: "ok", not_applicable: "caution" };
const STATUS_LABEL: Record<ChecklistRunItem["status"], string> = { open: "Open", done: "Done", not_applicable: "N/A" };
const MIN_REASON = 3;

/**
 * A checklist run from the ship server. Each item is ticked on its own and written at once; an item that
 * writes a log line opens a pending draft, which is approved and signed from the queue like any other.
 * Nothing here is queued offline: a step the server does not answer fails and says so.
 */
export function ChecklistDialog({ templateId, title, runId, officer, onClose }: Props) {
  const step = useChecklistStep();
  const [startedId, setStartedId] = useState(runId);
  const run = useChecklistRun(startedId);
  const crew = useCrew();
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [asking, setAsking] = useState<{ item: ChecklistRunItem | null; kind: "note" | "na" | "abandon" } | null>(null);
  const [text, setText] = useState("");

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
      setAsking(null);
      setText("");
      setNotice(r.pending_entry_id ? "A draft was opened in Pending approvals." : (done?.(r) ?? null));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Not saved.");
    }
  }

  const busy = step.isPending;
  const left = data?.items.filter((i) => i.required && i.status === "open").length ?? 0;
  const noteValid = text.trim().length >= MIN_REASON;

  return (
    <ModalFrame labelledBy="checklist-title" wide>
      <div className="flex flex-col gap-1">
        <h2 id="checklist-title" className="text-sm font-semibold uppercase tracking-[0.06em] text-accent">
          Checklist
        </h2>
        <p className="text-lg font-semibold text-ink">{data?.title ?? title}</p>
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
          {busy ? "Starting…" : "Start checklist"}
        </button>
      ) : run.isPending ? (
        <p className="text-sm text-muted">Reading the checklist…</p>
      ) : run.isError ? (
        <p role="alert" className="text-sm font-medium text-alarm">
          {run.error instanceof Error ? run.error.message : "The checklist could not be read."}
        </p>
      ) : (
        data && (
          <ol className="flex flex-col gap-2">
            {data.items.map((i) => (
              <li key={i.item_id} className="flex flex-col gap-2 rounded-xl border border-line p-3">
                <div className="flex items-start justify-between gap-3">
                  <span className="text-ink">{i.text}</span>
                  <Tag tone={STATUS_TONE[i.status]}>{STATUS_LABEL[i.status]}</Tag>
                </div>
                {i.is_log_trigger && i.status === "open" && <span className="text-xs text-muted">Writes a log line when ticked.</span>}
                {i.note && <span className="text-xs text-muted">{i.note}</span>}
                {open && i.status === "open" && (
                  <div className="flex gap-2">
                    <button
                      type="button"
                      disabled={!officer || busy}
                      className={buttonPrimary}
                      onClick={() =>
                        i.is_log_trigger
                          ? (setAsking({ item: i, kind: "note" }), setText(""))
                          : go({ kind: "complete_item", runId: data.run_id, itemId: i.item_id, officerId, note: "" })
                      }
                    >
                      Done
                    </button>
                    {!i.is_log_trigger && (
                      <button
                        type="button"
                        disabled={!officer || busy}
                        className={buttonSecondary}
                        onClick={() => (setAsking({ item: i, kind: "na" }), setText(""))}
                      >
                        N/A
                      </button>
                    )}
                  </div>
                )}
              </li>
            ))}
          </ol>
        )
      )}

      {asking && data && (
        <form
          className="flex flex-col gap-3 rounded-xl border border-line bg-canvas p-4"
          onSubmit={(ev) => {
            ev.preventDefault();
            if (!noteValid || busy) return;
            const reason = text.trim();
            if (asking.kind === "abandon") return void go({ kind: "abandon", runId: data.run_id, officerId, reason });
            if (asking.kind === "na")
              return void go({ kind: "not_applicable", runId: data.run_id, itemId: asking.item!.item_id, officerId, reason });
            void go({ kind: "complete_item", runId: data.run_id, itemId: asking.item!.item_id, officerId, note: reason });
          }}
        >
          <label htmlFor="checklist-text" className="text-xs font-medium uppercase tracking-[0.06em] text-muted">
            {asking.kind === "note"
              ? "Result (goes in the log line)"
              : asking.kind === "na"
                ? "Reason it does not apply"
                : "Reason for stopping"}
          </label>
          <textarea
            id="checklist-text"
            autoFocus
            rows={2}
            value={text}
            disabled={busy}
            onChange={(ev) => setText(ev.target.value)}
            className="rounded-xl border border-line bg-surface px-4 py-3 text-base text-ink"
          />
          <div className="grid grid-cols-2 gap-3">
            <button type="button" disabled={busy} className={buttonSecondary} onClick={() => setAsking(null)}>
              Back
            </button>
            <button type="submit" disabled={!noteValid || busy} className={buttonPrimary}>
              {busy ? "Saving…" : asking.kind === "abandon" ? "Stop checklist" : asking.kind === "na" ? "Mark N/A" : "Done"}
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

      <div className="grid grid-cols-2 gap-3">
        {open && data ? (
          <>
            <button
              type="button"
              disabled={!officer || busy}
              className={buttonSecondary}
              onClick={() => (setAsking({ item: null, kind: "abandon" }), setText(""))}
            >
              Stop checklist
            </button>
            <button
              type="button"
              disabled={!officer || busy || left > 0}
              className={buttonPrimary}
              onClick={() => go({ kind: "complete", runId: data.run_id, officerId }, () => "Checklist completed.")}
            >
              {left > 0 ? `${left} required left` : "Complete checklist"}
            </button>
          </>
        ) : (
          <button type="button" onClick={onClose} className={`${buttonSecondary} col-span-2`}>
            Close
          </button>
        )}
      </div>
      {open && (
        <button type="button" onClick={onClose} disabled={busy} className="text-sm text-muted underline">
          Close, continue later
        </button>
      )}
    </ModalFrame>
  );
}
