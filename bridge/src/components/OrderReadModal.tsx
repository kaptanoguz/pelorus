import { useEffect, useMemo, useRef, useState } from "react";
import { AccountLocked, PinRejected, ShipServerUnreachable, SignRefused } from "../api/client";
import { bridgeApi, useAcknowledgeOrder, useCrew } from "../api/queries";
import type { OrderStatus } from "../api/types";
import { formatClock } from "../lib/format";
import { XIcon } from "./icons";
import { PIN_MAX, PIN_MIN, RANK_LABEL } from "./PinSignatureModal";
import { ModalFrame, buttonPrimary, buttonSecondary } from "./ui";

export function signMessage(e: unknown, now: Date): string {
  if (e instanceof PinRejected) {
    if (e.attemptsLeft == null) return "PIN not accepted.";
    return `PIN not accepted. ${e.attemptsLeft} ${e.attemptsLeft === 1 ? "attempt" : "attempts"} left before signing is locked.`;
  }
  if (e instanceof AccountLocked) {
    if (!e.lockedUntil) return "Too many wrong PINs. Signing is locked for 5 minutes.";
    const min = Math.max(1, Math.ceil((e.lockedUntil.getTime() - now.getTime()) / 60_000));
    return `Too many wrong PINs. Signing is locked until ${formatClock(e.lockedUntil).slice(0, 5)} Z (${min} min). Another officer can sign meanwhile.`;
  }
  if (e instanceof SignRefused) return e.message;
  if (e instanceof ShipServerUnreachable) return "Ship server unreachable. Nothing was signed; try again when the link is back.";
  return "Signing failed. Nothing was signed.";
}

/**
 * "I have read this order": an officer of the watch picks their name and enters their PIN. The ship server
 * checks the PIN and the OOW role and writes the signature over the exact order text; nothing is checked here.
 */
export function OrderReadModal({
  status,
  defaultOfficerId,
  onClose,
}: {
  status: OrderStatus;
  defaultOfficerId: string | null;
  onClose: () => void;
}) {
  const crew = useCrew();
  const ack = useAcknowledgeOrder();
  const input = useRef<HTMLInputElement>(null);
  const [officerId, setOfficerId] = useState<string | null>(defaultOfficerId);
  const [pin, setPin] = useState("");
  const [error, setError] = useState<string | null>(null);
  const busy = ack.isPending;

  // Only officers of the watch who have not signed this order yet.
  const readers = useMemo(() => {
    const open = new Set(status.pending.map((p) => p.officer_id));
    return (crew.data ?? []).filter((m) => m.active && m.roles.includes("oow") && open.has(m.user_id));
  }, [crew.data, status.pending]);
  const reader = readers.find((m) => m.user_id === officerId);
  const valid = !!reader && pin.length >= PIN_MIN && pin.length <= PIN_MAX;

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
    if (!valid || busy || !reader) return;
    setError(null);
    try {
      await ack.mutateAsync({ order_id: status.order.order_id, officer_id: reader.user_id, pin });
      onClose();
    } catch (err) {
      setError(signMessage(err, new Date()));
      setPin("");
      input.current?.focus();
    }
  };

  const key =
    "min-h-[4.5rem] rounded-xl border border-line bg-raised font-mono text-2xl font-medium text-ink active:bg-line disabled:opacity-40";

  return (
    <ModalFrame labelledBy="read-title">
      <div className="flex items-start justify-between gap-4">
        <div className="flex flex-col gap-1">
          <h2 id="read-title" className="text-sm font-semibold uppercase tracking-[0.06em] text-accent">
            Sign: I have read this order
          </h2>
          <p className="text-lg font-semibold text-ink">{status.order.title}</p>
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

      <fieldset className="flex flex-col gap-2" disabled={busy}>
        <legend className="mb-2 text-xs font-medium uppercase tracking-[0.06em] text-muted">Officer of the watch</legend>
        {crew.isPending ? (
          <p className="text-sm text-muted">Loading crew…</p>
        ) : crew.isError ? (
          <p role="alert" className="text-sm font-medium text-alarm">
            Crew list unavailable from the ship server. The order cannot be signed now.
          </p>
        ) : readers.length === 0 ? (
          <p className="text-sm text-muted">Every officer of the watch has already signed this order.</p>
        ) : (
          readers.map((m) => (
            <label
              key={m.user_id}
              className="flex min-h-touch cursor-pointer items-center gap-3 rounded-xl border border-line bg-raised px-4 has-[:checked]:border-accent"
            >
              <input
                type="radio"
                name="reader"
                checked={officerId === m.user_id}
                onChange={() => {
                  setOfficerId(m.user_id);
                  setError(null);
                }}
                className="h-5 w-5 accent-accent"
              />
              <span className="text-sm text-ink">
                <span className="font-semibold">{m.name}</span>, {RANK_LABEL[m.rank]}
              </span>
            </label>
          ))
        )}
        <span className="text-xs leading-relaxed text-muted">
          Your signature is on this exact text. If the Master replaces the order, you read the new one and sign again.
        </span>
      </fieldset>

      {bridgeApi.isDemo && (
        <p className="rounded-xl bg-caution/10 px-4 py-3 text-xs leading-relaxed text-caution">
          Demo data: this screen is not connected to the ship server, so nothing can be signed. A PIN is only ever checked by
          the ship server.
        </p>
      )}

      <form
        onSubmit={(ev) => {
          ev.preventDefault();
          void submit();
        }}
        className="flex flex-col gap-4"
      >
        <label htmlFor="read-pin" className="text-xs font-medium uppercase tracking-[0.06em] text-muted">
          PIN ({PIN_MIN}–{PIN_MAX} digits)
        </label>
        <input
          id="read-pin"
          ref={input}
          type="password"
          inputMode="numeric"
          autoComplete="off"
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
          <div role="alert" className="rounded-xl bg-alarm/10 px-4 py-3 text-sm font-medium text-alarm">
            {error}
          </div>
        )}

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
            {busy ? "Signing…" : "Read / Okudum"}
          </button>
        </div>
      </form>
    </ModalFrame>
  );
}
