import { useEffect, useRef, useState } from "react";
import { PinRejected, ShipServerUnreachable, SignRefused } from "../api/client";
import type { Officer, QueuedEntry, Rank } from "../api/types";
import { formatClock } from "../lib/format";
import { XIcon } from "./icons";
import { ModalFrame, buttonPrimary, buttonSecondary } from "./ui";

export const PIN_MIN = 4;
export const PIN_MAX = 6;

const RANK_LABEL: Record<Rank, string> = {
  master: "Master",
  chief_officer: "Chief Officer",
  second_officer: "Second Officer",
  third_officer: "Third Officer",
  chief_engineer: "Chief Engineer",
  second_engineer: "Second Engineer",
  third_engineer: "Third Engineer",
  fourth_engineer: "Fourth Engineer",
  electro_technical_officer: "ETO",
  cadet: "Cadet",
  rating: "Rating",
  office_staff: "Office",
};

interface Props {
  entry: QueuedEntry;
  signer: Officer;
  /** Sends the PIN. Rejects with PinRejected, SignRefused or ShipServerUnreachable. */
  onSign: (pin: string) => Promise<unknown>;
  onClose: () => void;
  /** The PIN is checked by the demo layer, not by the ship server. Shown in the dialog. */
  demo: boolean;
  /** The PIN the demo layer accepts, shown in the demo notice. */
  demoPin?: string;
}

function errorText(e: unknown): string {
  if (e instanceof PinRejected) {
    return e.attemptsLeft == null ? `${e.message}. Try again.` : `${e.message}. ${e.attemptsLeft} attempts left.`;
  }
  if (e instanceof SignRefused) return e.message;
  if (e instanceof ShipServerUnreachable) return "Ship server unreachable. The entry is not signed; try again when the link is back.";
  return "Signing failed. The entry is not signed.";
}

/**
 * Signing dialog. Every signature needs the signer's 4-6 digit PIN, checked
 * by the ship server against the signer's role (RBAC). A signed revision is
 * locked; a later change is a correction with a new signature.
 */
export function PinSignatureModal({ entry, signer, onSign, onClose, demo, demoPin }: Props) {
  const [pin, setPin] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const e = entry.current;
  const valid = pin.length >= PIN_MIN && pin.length <= PIN_MAX;

  useEffect(() => input.current?.focus(), []);

  useEffect(() => {
    const onKey = (ev: KeyboardEvent) => ev.key === "Escape" && !busy && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [busy, onClose]);

  const press = (d: string) => {
    setError(null);
    setPin((p) => (p.length < PIN_MAX ? p + d : p));
    input.current?.focus();
  };

  const submit = async () => {
    if (!valid || busy) return;
    setBusy(true);
    setError(null);
    try {
      await onSign(pin);
      onClose();
    } catch (err) {
      setError(errorText(err));
      setPin("");
      input.current?.focus();
    } finally {
      setBusy(false);
    }
  };

  const key =
    "min-h-[4.5rem] rounded-xl border border-line bg-raised font-mono text-2xl font-medium text-ink active:bg-line disabled:opacity-40";

  return (
    <ModalFrame labelledBy="sign-title">
      <div className="flex items-start justify-between gap-4">
        <div className="flex flex-col gap-1">
          <h2 id="sign-title" className="text-sm font-semibold uppercase tracking-[0.06em] text-accent">
            Sign entry
          </h2>
          <p className="text-lg font-semibold text-ink">{e.title}</p>
          <p className="font-mono text-sm text-muted">
            {formatClock(new Date(e.occurred_at))}Z · {e.book} · {e.entry_code} · rev {entry.revision}
          </p>
        </div>
        <button
          type="button"
          aria-label="Close"
          onClick={onClose}
          disabled={busy}
          className="flex min-h-touch min-w-touch items-center justify-center rounded-xl text-muted hover:text-ink"
        >
          <XIcon />
        </button>
      </div>

      <div className="flex flex-col gap-1 rounded-xl bg-raised px-4 py-3 text-sm">
        <span className="text-ink">
          Signing as <span className="font-semibold">{signer.name}</span>, {RANK_LABEL[signer.rank]}
        </span>
        <span className="text-xs leading-relaxed text-muted">
          Signing locks revision {entry.revision}. A later change is a correction with its own signature; the signed
          values stay readable.
        </span>
      </div>

      {demo && (
        <p className="rounded-xl bg-caution/10 px-4 py-3 text-xs leading-relaxed text-caution">
          Demo: this PIN is checked in the browser against a fixed demo PIN, not by the ship server. No signature is
          written and no role check is real.{demoPin && ` Demo PIN: ${demoPin}.`}
        </p>
      )}

      <form
        onSubmit={(ev) => {
          ev.preventDefault();
          void submit();
        }}
        className="flex flex-col gap-4"
      >
        <label htmlFor="sign-pin" className="text-xs font-medium uppercase tracking-[0.06em] text-muted">
          PIN ({PIN_MIN}–{PIN_MAX} digits)
        </label>
        <input
          id="sign-pin"
          ref={input}
          type="password"
          inputMode="numeric"
          autoComplete="off"
          pattern={`\\d{${PIN_MIN},${PIN_MAX}}`}
          maxLength={PIN_MAX}
          value={pin}
          disabled={busy}
          onChange={(ev) => {
            setError(null);
            setPin(ev.target.value.replace(/\D/g, "").slice(0, PIN_MAX));
          }}
          className="min-h-touch-lg rounded-xl border border-line bg-canvas px-4 text-center font-mono text-3xl tracking-[0.6em] text-ink"
        />

        {error && (
          <p role="alert" className="text-sm font-medium text-alarm">
            {error}
          </p>
        )}

        {/* On-screen keypad: tablets on a rolling ship, gloves. */}
        <div className="grid grid-cols-3 gap-3">
          {["1", "2", "3", "4", "5", "6", "7", "8", "9"].map((d) => (
            <button key={d} type="button" className={key} disabled={busy} onClick={() => press(d)}>
              {d}
            </button>
          ))}
          <button
            type="button"
            className={`${key} font-sans text-base`}
            disabled={busy}
            onClick={() => {
              setPin("");
              setError(null);
            }}
          >
            Clear
          </button>
          <button type="button" className={key} disabled={busy} onClick={() => press("0")}>
            0
          </button>
          <button
            type="button"
            aria-label="Delete last digit"
            className={`${key} font-sans text-xl`}
            disabled={busy}
            onClick={() => setPin((p) => p.slice(0, -1))}
          >
            ⌫
          </button>
        </div>

        <div className="grid grid-cols-2 gap-3">
          <button type="button" onClick={onClose} disabled={busy} className={buttonSecondary}>
            Cancel
          </button>
          <button type="submit" disabled={!valid || busy} className={buttonPrimary}>
            {busy ? "Signing…" : "Sign"}
          </button>
        </div>
      </form>
    </ModalFrame>
  );
}
