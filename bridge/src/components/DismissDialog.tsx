import { useEffect, useRef, useState } from "react";
import type { QueuedEntry } from "../api/types";
import { ModalFrame, buttonPrimary, buttonSecondary } from "./ui";

interface Props {
  entry: QueuedEntry;
  onDismiss: (reason: string) => Promise<unknown>;
  onClose: () => void;
}

/**
 * Dismissing a draft (core LogDismissed) keeps it on record with the reason;
 * nothing is deleted. A reason is required.
 */
export function DismissDialog({ entry, onDismiss, onClose }: Props) {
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

  return (
    <ModalFrame labelledBy="dismiss-title">
      <div className="flex flex-col gap-1">
        <h2 id="dismiss-title" className="text-sm font-semibold uppercase tracking-[0.06em] text-accent">
          Dismiss draft
        </h2>
        <p className="text-lg font-semibold text-ink">{entry.current.title}</p>
        <p className="text-xs leading-relaxed text-muted">
          The draft stays on record as dismissed, with your reason. It does not enter the log.
        </p>
      </div>
      <form
        className="flex flex-col gap-4"
        onSubmit={async (ev) => {
          ev.preventDefault();
          if (!valid || busy) return;
          setBusy(true);
          setError(null);
          try {
            await onDismiss(reason.trim());
            onClose();
          } catch (err) {
            setError(err instanceof Error ? err.message : "Not dismissed.");
          } finally {
            setBusy(false);
          }
        }}
      >
        <label htmlFor="dismiss-reason" className="text-xs font-medium uppercase tracking-[0.06em] text-muted">
          Reason
        </label>
        <textarea
          id="dismiss-reason"
          ref={field}
          rows={3}
          value={reason}
          disabled={busy}
          onChange={(ev) => setReason(ev.target.value)}
          className="rounded-xl border border-line bg-canvas px-4 py-3 text-base text-ink"
        />
        {error && (
          <p role="alert" className="text-sm font-medium text-alarm">
            {error}
          </p>
        )}
        <div className="grid grid-cols-2 gap-3">
          <button type="button" onClick={onClose} disabled={busy} className={buttonSecondary}>
            Cancel
          </button>
          <button type="submit" disabled={!valid || busy} className={buttonPrimary}>
            {busy ? "Dismissing…" : "Dismiss"}
          </button>
        </div>
      </form>
    </ModalFrame>
  );
}
