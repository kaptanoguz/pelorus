import { useEffect, useRef, useState } from "react";
import type { QueuedEntry } from "../api/types";
import { ModalFrame, buttonDanger, buttonSecondary, fieldSurface } from "./ui";

interface Props {
  entry: QueuedEntry;
  /** One step back (core LogSentBack): the line is a pending draft again. */
  onSendBack: (reason: string) => Promise<unknown>;
  /** The flow ends (core LogDismissed): the line stays on record as terminated and never enters the log. */
  onTerminate: (reason: string) => Promise<unknown>;
  onClose: () => void;
}

/**
 * Rejecting a line gives two ways out, both with a written reason that stays on record:
 * Send back (one step back, the officer reworks it) or Terminate (the flow ends). Nothing is deleted.
 */
export function RejectDialog({ entry, onSendBack, onTerminate, onClose }: Props) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  const valid = reason.trim().length >= 3;

  useEffect(() => field.current?.focus(), []);
  useEffect(() => {
    const onKey = (ev: KeyboardEvent) => ev.key === "Escape" && !busy && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [busy, onClose]);

  const run = async (action: (reason: string) => Promise<unknown>, failed: string) => {
    if (!valid || busy) return;
    setBusy(true);
    setError(null);
    try {
      await action(reason.trim());
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : failed);
    } finally {
      setBusy(false);
    }
  };

  return (
    <ModalFrame labelledBy="reject-title">
      <div className="flex flex-col gap-1">
        <h2 id="reject-title" className="text-sm font-semibold uppercase tracking-[0.06em] text-alarm">
          Reject entry
        </h2>
        <p className="text-lg font-semibold text-ink">{entry.current.title}</p>
        <p className="text-xs leading-relaxed text-muted">
          Write why. The reason stays on record either way. Send back returns the line to a pending draft for the officer to rework.
          Terminate ends the flow: the line never enters the log.
        </p>
      </div>
      <form
        className="flex flex-col gap-4"
        onSubmit={(ev) => {
          ev.preventDefault();
          void run(onSendBack, "Not sent back.");
        }}
      >
        <label htmlFor="reject-reason" className="text-label uppercase text-muted">
          Reason
        </label>
        <textarea
          id="reject-reason"
          ref={field}
          rows={3}
          value={reason}
          disabled={busy}
          onChange={(ev) => setReason(ev.target.value)}
          className={`${fieldSurface} px-4 py-3 text-base`}
        />
        {error && (
          <p role="alert" className="text-sm font-medium text-alarm">
            {error}
          </p>
        )}
        <div className="grid grid-cols-2 gap-3">
          <button type="submit" disabled={!valid || busy} className={buttonSecondary}>
            {busy ? "Working…" : "Send back"}
          </button>
          <button type="button" disabled={!valid || busy} onClick={() => void run(onTerminate, "Not terminated.")} className={buttonDanger}>
            Terminate
          </button>
        </div>
        <button type="button" onClick={onClose} disabled={busy} className="min-h-touch text-sm font-medium text-muted underline">
          Cancel
        </button>
      </form>
    </ModalFrame>
  );
}
