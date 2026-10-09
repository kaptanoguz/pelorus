// The sign-in screen of a bridge station: every crew member signs in with their own PIN (core auth/session.py).
// The ship server checks the PIN, with the same lockout as signing; nothing is checked in the browser.
// On a new installation, with nobody enrolled yet, it makes the master's account first.

import { useState } from "react";
import {
  AccountLocked,
  PinRejected,
  ShipServerUnreachable,
  SignRefused,
} from "../api/client";
import { bridgeApi, useCrew } from "../api/queries";
import type { CrewMember } from "../api/types";
import { formatClock } from "../lib/format";
import { useSessionStore } from "../state/sessionStore";
import { useWatchStore } from "../state/watchStore";
import { PelorusMark } from "./icons";
import { PIN_MAX, PIN_MIN, RANK_LABEL } from "./PinSignatureModal";
import { ThemeToggle } from "./ThemeToggle";
import { buttonPrimary, buttonSecondary } from "./ui";

const INPUT =
  "min-h-touch w-full rounded-xl border border-line bg-canvas px-3 text-base text-ink";
const KEY =
  "min-h-touch-lg rounded-xl border border-line bg-raised font-mono text-2xl text-ink active:bg-accent/20 disabled:opacity-40";
const pinOk = (p: string) =>
  p.length >= PIN_MIN && p.length <= PIN_MAX && /^\d+$/.test(p);

export function loginMessage(e: unknown, now: Date): string {
  if (e instanceof PinRejected) {
    if (e.attemptsLeft == null) return "Name or PIN not accepted.";
    return `PIN not accepted. ${e.attemptsLeft} ${e.attemptsLeft === 1 ? "attempt" : "attempts"} left before the account is locked.`;
  }
  if (e instanceof AccountLocked) {
    if (!e.lockedUntil)
      return "Too many wrong PINs. The account is locked for a while.";
    const min = Math.max(
      1,
      Math.ceil((e.lockedUntil.getTime() - now.getTime()) / 60_000),
    );
    return `Too many wrong PINs. Locked until ${formatClock(e.lockedUntil).slice(0, 5)} Z (${min} min). The master can set a new PIN.`;
  }
  if (e instanceof SignRefused) return e.message;
  if (e instanceof ShipServerUnreachable)
    return "Ship server unreachable. Check the network and try again.";
  return "Sign-in failed.";
}

function Keypad({
  onPress,
  onClear,
  onBack,
  disabled,
}: {
  onPress: (d: string) => void;
  onClear: () => void;
  onBack: () => void;
  disabled: boolean;
}) {
  return (
    <div className="grid grid-cols-3 gap-3">
      {["1", "2", "3", "4", "5", "6", "7", "8", "9"].map((d) => (
        <button
          key={d}
          type="button"
          className={KEY}
          disabled={disabled}
          onClick={() => onPress(d)}
        >
          {d}
        </button>
      ))}
      <button
        type="button"
        className={`${KEY} font-sans text-base`}
        disabled={disabled}
        onClick={onClear}
      >
        Clear
      </button>
      <button
        type="button"
        className={KEY}
        disabled={disabled}
        onClick={() => onPress("0")}
      >
        0
      </button>
      <button
        type="button"
        aria-label="Delete last digit"
        className={`${KEY} font-sans text-xl`}
        disabled={disabled}
        onClick={onBack}
      >
        ⌫
      </button>
    </div>
  );
}

function Frame({
  title,
  sub,
  children,
  wide = false,
}: {
  title: string;
  sub: string;
  children: React.ReactNode;
  wide?: boolean;
}) {
  return (
    <div className="flex min-h-screen flex-col bg-canvas text-ink">
      <header className="flex items-center justify-between gap-4 border-b border-line bg-surface px-5 py-3">
        <span className="flex items-center gap-3">
          <PelorusMark />
          <span className="text-lg font-semibold uppercase tracking-[0.3em]">
            Pelorus
          </span>
        </span>
        <ThemeToggle />
      </header>
      <main className="flex flex-1 items-start justify-center px-4 py-8">
        <section
          aria-labelledby="login-title"
          className={`flex w-full ${wide ? "max-w-4xl" : "max-w-md"} flex-col gap-5 rounded-2xl border border-line bg-surface p-6 shadow-card`}
        >
          <div>
            <h1
              id="login-title"
              className="text-sm font-semibold uppercase tracking-[0.06em] text-accent"
            >
              {title}
            </h1>
            <p className="mt-1 text-sm text-muted">{sub}</p>
          </div>
          {children}
        </section>
      </main>
      <footer className="px-5 py-3 text-xs text-muted">
        © 2026 Pelorus. All rights reserved.
      </footer>
    </div>
  );
}

function Alert({ text }: { text: string }) {
  return (
    <p
      role="alert"
      className="rounded-xl bg-alarm/10 px-4 py-3 text-sm font-medium text-alarm"
    >
      {text}
    </p>
  );
}

/** Pick your name, enter your PIN. */
function SignIn({
  members,
  onTemporaryPin,
}: {
  members: CrewMember[];
  onTemporaryPin: (pin: string) => void;
}) {
  const signIn = useSessionStore((s) => s.signIn);
  const setOfficerId = useWatchStore((s) => s.setOfficerId);
  const [userId, setUserId] = useState<string | null>(
    members.length === 1 ? members[0]!.user_id : null,
  );
  const [pin, setPin] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async () => {
    if (!userId || !pinOk(pin) || busy) return;
    setBusy(true);
    setError(null);
    try {
      const r = await bridgeApi.login(userId, pin);
      setOfficerId(r.member.user_id);
      if (r.pin_change_required) onTemporaryPin(pin);
      signIn(r.token, r.member.user_id, r.pin_change_required);
      window.scrollTo(0, 0);
    } catch (e) {
      setPin("");
      setError(loginMessage(e, new Date()));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Frame
      wide
      title="Sign in"
      sub="Choose your name and enter your own PIN. The same PIN signs your entries."
    >
      <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
        <fieldset className="flex flex-col gap-2" disabled={busy}>
          <legend className="mb-2 text-xs font-medium uppercase tracking-[0.06em] text-muted">
            Crew member
          </legend>
          <div className="flex max-h-[30rem] flex-col gap-2 overflow-y-auto">
            {members.map((m) => (
              <label
                key={m.user_id}
                className="flex min-h-touch cursor-pointer items-center gap-3 rounded-xl border border-line bg-raised px-4 has-[:checked]:border-accent"
              >
                <input
                  type="radio"
                  name="login-user"
                  value={m.user_id}
                  checked={userId === m.user_id}
                  onChange={() => {
                    setUserId(m.user_id);
                    setError(null);
                  }}
                  className="h-5 w-5 accent-accent"
                />
                <span className="text-sm text-ink">
                  <span className="font-semibold">{m.name}</span>,{" "}
                  {RANK_LABEL[m.rank]}
                </span>
              </label>
            ))}
          </div>
        </fieldset>
        <form
          className="flex flex-col gap-4"
          onSubmit={(ev) => {
            ev.preventDefault();
            void submit();
          }}
        >
          <label
            htmlFor="login-pin"
            className="text-xs font-medium uppercase tracking-[0.06em] text-muted"
          >
            PIN ({PIN_MIN}–{PIN_MAX} digits)
          </label>
          <input
            id="login-pin"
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
          {error && <Alert text={error} />}
          <Keypad
            disabled={busy}
            onPress={(d) => {
              setError(null);
              setPin((p) => (p + d).slice(0, PIN_MAX));
            }}
            onClear={() => setPin("")}
            onBack={() => setPin((p) => p.slice(0, -1))}
          />
          <button
            type="submit"
            disabled={!userId || !pinOk(pin) || busy}
            className={buttonPrimary}
          >
            {busy ? "Signing in…" : "Sign in"}
          </button>
        </form>
      </div>
    </Frame>
  );
}

/** The office gave a temporary PIN: the member chooses their own before the station opens. */
function ChooseOwnPin({
  member,
  temporaryPin,
}: {
  member: CrewMember | undefined;
  temporaryPin: string | null;
}) {
  const userId = useSessionStore((s) => s.userId);
  const pinChanged = useSessionStore((s) => s.pinChanged);
  const signOut = useSessionStore((s) => s.signOut);
  const [current, setCurrent] = useState(temporaryPin ?? "");
  const [next, setNext] = useState("");
  const [repeat, setRepeat] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async () => {
    if (!userId) return;
    if (next !== repeat) return setError("The new PIN and its repeat differ.");
    setBusy(true);
    setError(null);
    try {
      await bridgeApi.changePin(userId, current, next);
      pinChanged();
    } catch (e) {
      setError(loginMessage(e, new Date()));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Frame
      title="Choose your own PIN"
      sub={`${member ? `${member.name}: y` : "Y"}our PIN was set by the office. It cannot sign anything; choose your own PIN to continue.`}
    >
      <form
        className="flex flex-col gap-3"
        onSubmit={(ev) => {
          ev.preventDefault();
          void submit();
        }}
      >
        {temporaryPin === null && (
          <label className="flex flex-col gap-1 text-xs font-medium uppercase tracking-[0.06em] text-muted">
            PIN from the office
            <input
              type="password"
              inputMode="numeric"
              autoComplete="off"
              maxLength={PIN_MAX}
              value={current}
              onChange={(ev) => setCurrent(ev.target.value.replace(/\D/g, ""))}
              className={`${INPUT} font-mono`}
            />
          </label>
        )}
        <label className="flex flex-col gap-1 text-xs font-medium uppercase tracking-[0.06em] text-muted">
          New PIN ({PIN_MIN}–{PIN_MAX} digits, not 1111 or 1234)
          <input
            type="password"
            inputMode="numeric"
            autoComplete="off"
            maxLength={PIN_MAX}
            value={next}
            onChange={(ev) => setNext(ev.target.value.replace(/\D/g, ""))}
            className={`${INPUT} font-mono`}
          />
        </label>
        <label className="flex flex-col gap-1 text-xs font-medium uppercase tracking-[0.06em] text-muted">
          Repeat new PIN
          <input
            type="password"
            inputMode="numeric"
            autoComplete="off"
            maxLength={PIN_MAX}
            value={repeat}
            onChange={(ev) => setRepeat(ev.target.value.replace(/\D/g, ""))}
            className={`${INPUT} font-mono`}
          />
        </label>
        {error && <Alert text={error} />}
        <div className="grid grid-cols-2 gap-3">
          <button
            type="button"
            className={buttonSecondary}
            onClick={signOut}
            disabled={busy}
          >
            Cancel
          </button>
          <button
            type="submit"
            className={buttonPrimary}
            disabled={busy || !pinOk(current) || !pinOk(next) || !pinOk(repeat)}
          >
            {busy ? "Saving…" : "Save PIN"}
          </button>
        </div>
      </form>
    </Frame>
  );
}

/** A new installation: nobody is enrolled. The master's account is the first, and only it needs no authorization. */
function FirstMaster() {
  const signIn = useSessionStore((s) => s.signIn);
  const setOfficerId = useWatchStore((s) => s.setOfficerId);
  const crew = useCrew();
  const [name, setName] = useState("");
  const [userId, setUserId] = useState("master");
  const [pin, setPin] = useState("");
  const [repeat, setRepeat] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async () => {
    if (pin !== repeat) return setError("The PIN and its repeat differ.");
    setBusy(true);
    setError(null);
    try {
      const member = await bridgeApi.enrolFirstMaster(
        {
          user_id: userId.trim(),
          name: name.trim(),
          rank: "master",
          roles: ["master"],
          active: true,
        },
        pin,
      );
      const r = await bridgeApi.login(member.user_id, pin);
      setOfficerId(member.user_id);
      signIn(r.token, member.user_id, r.pin_change_required);
      void crew.refetch();
    } catch (e) {
      setError(loginMessage(e, new Date()));
    } finally {
      setBusy(false);
    }
  };

  const valid =
    name.trim() !== "" &&
    /^[A-Za-z0-9._-]+$/.test(userId.trim()) &&
    pinOk(pin) &&
    pinOk(repeat);
  return (
    <Frame
      title="First start: the master's account"
      sub="No crew member is enrolled on this ship server yet. The master's account comes first; the master then adds the officers and engineers under Settings."
    >
      <form
        className="flex flex-col gap-3"
        onSubmit={(ev) => {
          ev.preventDefault();
          if (valid) void submit();
        }}
      >
        <label className="flex flex-col gap-1 text-xs font-medium uppercase tracking-[0.06em] text-muted">
          Name (printed with the signature)
          <input
            value={name}
            maxLength={80}
            onChange={(ev) => setName(ev.target.value)}
            className={INPUT}
            placeholder="Capt. A. Demir"
          />
        </label>
        <label className="flex flex-col gap-1 text-xs font-medium uppercase tracking-[0.06em] text-muted">
          User id (letters, digits, dot, dash; fixed)
          <input
            value={userId}
            maxLength={40}
            onChange={(ev) => setUserId(ev.target.value)}
            className={`${INPUT} font-mono`}
          />
        </label>
        <div className="grid grid-cols-2 gap-3">
          <label className="flex flex-col gap-1 text-xs font-medium uppercase tracking-[0.06em] text-muted">
            PIN ({PIN_MIN}–{PIN_MAX} digits)
            <input
              type="password"
              inputMode="numeric"
              autoComplete="off"
              maxLength={PIN_MAX}
              value={pin}
              onChange={(ev) => setPin(ev.target.value.replace(/\D/g, ""))}
              className={`${INPUT} font-mono`}
            />
          </label>
          <label className="flex flex-col gap-1 text-xs font-medium uppercase tracking-[0.06em] text-muted">
            Repeat PIN
            <input
              type="password"
              inputMode="numeric"
              autoComplete="off"
              maxLength={PIN_MAX}
              value={repeat}
              onChange={(ev) => setRepeat(ev.target.value.replace(/\D/g, ""))}
              className={`${INPUT} font-mono`}
            />
          </label>
        </div>
        {error && <Alert text={error} />}
        <button
          type="submit"
          disabled={!valid || busy}
          className={buttonPrimary}
        >
          {busy ? "Creating…" : "Create the master's account"}
        </button>
      </form>
    </Frame>
  );
}

/** Shown instead of the station until someone has signed in (and, with an office PIN, chosen their own). */
export function LoginScreen() {
  const crew = useCrew();
  const token = useSessionStore((s) => s.token);
  const userId = useSessionStore((s) => s.userId);
  const [temporaryPin, setTemporaryPin] = useState<string | null>(null);
  const members = (crew.data ?? []).filter((m) => m.active);

  if (token)
    return (
      <ChooseOwnPin
        member={members.find((m) => m.user_id === userId)}
        temporaryPin={temporaryPin}
      />
    );
  if (crew.isPending)
    return (
      <Frame title="Sign in" sub="Loading the crew list from the ship server…">
        <span />
      </Frame>
    );
  if (crew.isError && !crew.data)
    return (
      <Frame
        title="Sign in"
        sub="The crew list could not be read from the ship server."
      >
        <Alert text={loginMessage(crew.error, new Date())} />
        <button
          type="button"
          className={buttonSecondary}
          onClick={() => void crew.refetch()}
        >
          Try again
        </button>
      </Frame>
    );
  if ((crew.data ?? []).length === 0) return <FirstMaster />;
  return <SignIn members={members} onTemporaryPin={setTemporaryPin} />;
}
