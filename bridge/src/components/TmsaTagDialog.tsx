import { useEffect, useRef, useState } from "react";
import { useTagTmsa, useTmsaElements, useTmsaTags } from "../api/queries";
import type { TmsaTarget } from "../api/types";
import { newRequestId } from "../lib/requestId";
import { INPUT, OfficerSelect, PinField, useOfficerPin } from "./OfficerPin";
import { signMessage } from "./OrderReadModal";
import { ModalFrame, buttonPrimary, buttonSecondary } from "./ui";

interface Props {
  kind: TmsaTarget;
  targetId: string;
  /** What the officer is tagging, as shown in the feed or the note. */
  label: string;
  onClose: () => void;
}

/**
 * An officer tags a log entry or an order as evidence for one TMSA element. The tag is written as its own event
 * with the officer's PIN; the record itself, and its signature, are not touched. It is the officer's own
 * classification, not an assessment.
 */
export function TmsaTagDialog({ kind, targetId, label, onClose }: Props) {
  const elements = useTmsaElements();
  const existing = useTmsaTags(targetId, true);
  const tag = useTagTmsa();
  const who = useOfficerPin();
  const [element, setElement] = useState(0);
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  // A press that got no answer keeps its id, so pressing again cannot tag twice.
  const tagId = useRef<string | null>(null);
  const select = useRef<HTMLSelectElement>(null);
  const busy = tag.isPending;
  const valid = element > 0 && who.complete;

  useEffect(() => select.current?.focus(), []);
  useEffect(() => {
    const onKey = (ev: KeyboardEvent) => ev.key === "Escape" && !busy && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [busy, onClose]);

  const submit = async () => {
    if (!valid || busy || !who.officer) return;
    setError(null);
    tagId.current ??= newRequestId();
    try {
      await tag.mutateAsync({
        target_kind: kind,
        target_id: targetId,
        element,
        note: note.trim(),
        tag_id: tagId.current,
        officer_id: who.officer.user_id,
        pin: who.pin,
      });
      onClose();
    } catch (err) {
      who.setPin("");
      setError(signMessage(err, new Date()));
    }
  };

  return (
    <ModalFrame labelledBy="tmsa-title">
      <div className="flex flex-col gap-1">
        <h2 id="tmsa-title" className="text-sm font-semibold uppercase tracking-[0.06em] text-accent">
          Tag as TMSA evidence
        </h2>
        <p className="text-lg font-semibold text-ink">{label}</p>
        <p className="text-xs leading-relaxed text-muted">
          The tag is saved as a separate record with your name. The {kind === "order" ? "order" : "entry"} itself does not change. The
          office sees it as an officer's tag, not as an assessment.
        </p>
        {(existing.data ?? []).length > 0 && (
          <p className="text-xs text-muted">
            Already tagged: {(existing.data ?? []).map((t) => `Element ${t.element}`).join(", ")}.
          </p>
        )}
      </div>
      <form
        aria-label="Tag as TMSA evidence"
        className="flex flex-col gap-4"
        onSubmit={(ev) => {
          ev.preventDefault();
          void submit();
        }}
      >
        <label className="flex flex-col gap-1 text-label uppercase text-muted">
          TMSA element
          <select
            ref={select}
            value={element}
            disabled={busy}
            onChange={(ev) => {
              setElement(Number(ev.target.value));
              tagId.current = null;
              setError(null);
            }}
            className={INPUT}
          >
            <option value={0}>Choose…</option>
            {(elements.data ?? []).map((e) => (
              <option key={e.number} value={e.number}>
                {e.number}. {e.title}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-label uppercase text-muted">
          Note (optional)
          <input value={note} maxLength={300} disabled={busy} onChange={(ev) => setNote(ev.target.value)} className={INPUT} />
        </label>
        <OfficerSelect state={who} />
        <PinField state={who} />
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
            {busy ? "Tagging…" : "Tag"}
          </button>
        </div>
      </form>
    </ModalFrame>
  );
}
