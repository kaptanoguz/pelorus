import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { bridgeApi, useChangePin, useCrew, useRenameMember } from "../api/queries";
import { useSessionStore } from "../state/sessionStore";
import { useWatchStore } from "../state/watchStore";
import { XIcon } from "./icons";
import { signMessage } from "./OrderReadModal";
import { PIN_MAX, PIN_MIN, RANK_LABEL } from "./PinSignatureModal";
import { ModalFrame, buttonPrimary, buttonSecondary } from "./ui";

const INPUT = "min-h-touch w-full rounded-xl border border-line bg-canvas px-3 text-base text-ink";
const ROLE_LABEL = { master: "Master", oow: "Officer of the watch", chief_engineer: "Chief engineer", duty_engineer: "Duty engineer" } as const;

function Field({ id, label, children }: { id: string; label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-xs font-medium uppercase tracking-[0.06em] text-muted">
        {label}
      </label>
      {children}
    </div>
  );
}

const pinOk = (p: string) => p.length >= PIN_MIN && p.length <= PIN_MAX && /^\d+$/.test(p);

/**
 * The account of whoever signed in on this station (demo data: whoever is on watch): name and rank as they
 * stand on the ship server, a name correction, a PIN change and sign-out. Name and PIN changes ask for the
 * member's own PIN; the ship server checks it.
 */
export function AccountModal({ onClose }: { onClose: () => void }) {
  const crew = useCrew();
  const rename = useRenameMember();
  const changePin = useChangePin();
  const officerId = useWatchStore((s) => s.officerId);
  const setOfficerId = useWatchStore((s) => s.setOfficerId);
  const sessionUser = useSessionStore((s) => s.userId);
  const endSession = useSessionStore((s) => s.signOut);
  const queryClient = useQueryClient();
  const members = (crew.data ?? []).filter((m) => m.active);
  // Signed in with a PIN: the account is that person's. Demo data has no sign-in; the station's pick stands.
  const me = members.find((m) => m.user_id === (sessionUser ?? officerId)) ?? null;

  const signOut = async () => {
    try {
      await bridgeApi.logout();
    } catch {
      // The server may already have ended it (idle, restart); sign out here either way.
    }
    endSession();
    setOfficerId(null);
    queryClient.clear();
    onClose();
  };

  const [name, setName] = useState("");
  const [namePin, setNamePin] = useState("");
  const [currentPin, setCurrentPin] = useState("");
  const [newPin, setNewPin] = useState("");
  const [repeatPin, setRepeatPin] = useState("");
  const [nameMsg, setNameMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [pinMsg, setPinMsg] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => setName(me?.name ?? ""), [me?.user_id, me?.name]);
  useEffect(() => {
    const onKey = (ev: KeyboardEvent) => ev.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const saveName = async () => {
    if (!me) return;
    setNameMsg(null);
    try {
      await rename.mutateAsync({ userId: me.user_id, pin: namePin, name: name.trim() });
      setNamePin("");
      setNameMsg({ ok: true, text: "Name saved. New signatures carry it; signatures already made keep the old one." });
    } catch (e) {
      setNamePin("");
      setNameMsg({ ok: false, text: signMessage(e, new Date()) });
    }
  };

  const savePin = async () => {
    if (!me) return;
    setPinMsg(null);
    if (newPin !== repeatPin) return setPinMsg({ ok: false, text: "The new PIN and its repeat differ." });
    try {
      await changePin.mutateAsync({ userId: me.user_id, currentPin, newPin });
      setCurrentPin("");
      setNewPin("");
      setRepeatPin("");
      setPinMsg({ ok: true, text: "PIN changed." });
    } catch (e) {
      setCurrentPin("");
      setPinMsg({ ok: false, text: signMessage(e, new Date()) });
    }
  };

  const msg = (m: { ok: boolean; text: string } | null) =>
    m && (
      <p role={m.ok ? "status" : "alert"} className={`rounded-lg px-3 py-2 text-sm ${m.ok ? "bg-ok/10 text-ok" : "bg-alarm/10 text-alarm"}`}>
        {m.text}
      </p>
    );

  return (
    <ModalFrame labelledBy="account-title" wide>
      <div className="flex items-start justify-between gap-4">
        <h2 id="account-title" className="text-sm font-semibold uppercase tracking-[0.06em] text-accent">
          Account
        </h2>
        <button type="button" aria-label="Close" onClick={onClose} className="flex min-h-touch min-w-touch items-center justify-center rounded-xl text-muted hover:text-ink">
          <XIcon />
        </button>
      </div>

      {sessionUser ? (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-raised px-4 py-3">
          <span className="text-sm text-ink">
            Signed in on this station as <span className="font-semibold">{me ? `${me.name}, ${RANK_LABEL[me.rank]}` : sessionUser}</span>
          </span>
          <button type="button" onClick={() => void signOut()} className={buttonSecondary}>
            Sign out
          </button>
        </div>
      ) : (
        <Field id="account-member" label="Signed in on this station as">
          <select id="account-member" value={officerId ?? ""} onChange={(ev) => setOfficerId(ev.target.value || null)} className={INPUT}>
            <option value="">Choose…</option>
            {members.map((m) => (
              <option key={m.user_id} value={m.user_id}>
                {m.name}, {RANK_LABEL[m.rank]}
              </option>
            ))}
          </select>
        </Field>
      )}

      {crew.isError && (
        <p role="alert" className="text-sm font-medium text-alarm">
          Crew list unavailable from the ship server.
        </p>
      )}

      {me && (
        <>
          <dl className="grid grid-cols-[7rem_minmax(0,1fr)] gap-x-3 gap-y-1 text-sm">
            <dt className="text-muted">Rank</dt>
            <dd className="text-ink">{RANK_LABEL[me.rank]}</dd>
            <dt className="text-muted">Roles</dt>
            <dd className="text-ink">{me.roles.map((r) => ROLE_LABEL[r]).join(", ") || "None"}</dd>
            <dt className="text-muted">User id</dt>
            <dd className="font-mono text-ink">{me.user_id}</dd>
          </dl>

          <form
            className="flex flex-col gap-3 border-t border-line pt-4"
            aria-label="Change name"
            onSubmit={(ev) => {
              ev.preventDefault();
              void saveName();
            }}
          >
            <Field id="account-name" label="Name on signatures">
              <input id="account-name" value={name} onChange={(ev) => setName(ev.target.value)} maxLength={80} className={INPUT} />
            </Field>
            <Field id="account-name-pin" label="Your PIN">
              <input id="account-name-pin" type="password" inputMode="numeric" autoComplete="off" maxLength={PIN_MAX} value={namePin} onChange={(ev) => setNamePin(ev.target.value)} className={`${INPUT} font-mono`} />
            </Field>
            {msg(nameMsg)}
            <button type="submit" disabled={rename.isPending || !name.trim() || name.trim() === me.name || !pinOk(namePin)} className={`${buttonPrimary} self-end`}>
              Save name
            </button>
          </form>

          <form
            className="flex flex-col gap-3 border-t border-line pt-4"
            aria-label="Change PIN"
            onSubmit={(ev) => {
              ev.preventDefault();
              void savePin();
            }}
          >
            <Field id="account-pin-current" label="Current PIN">
              <input id="account-pin-current" type="password" inputMode="numeric" autoComplete="off" maxLength={PIN_MAX} value={currentPin} onChange={(ev) => setCurrentPin(ev.target.value)} className={`${INPUT} font-mono`} />
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field id="account-pin-new" label={`New PIN (${PIN_MIN}–${PIN_MAX} digits)`}>
                <input id="account-pin-new" type="password" inputMode="numeric" autoComplete="off" maxLength={PIN_MAX} value={newPin} onChange={(ev) => setNewPin(ev.target.value)} className={`${INPUT} font-mono`} />
              </Field>
              <Field id="account-pin-repeat" label="Repeat new PIN">
                <input id="account-pin-repeat" type="password" inputMode="numeric" autoComplete="off" maxLength={PIN_MAX} value={repeatPin} onChange={(ev) => setRepeatPin(ev.target.value)} className={`${INPUT} font-mono`} />
              </Field>
            </div>
            {msg(pinMsg)}
            <button type="submit" disabled={changePin.isPending || !pinOk(currentPin) || !pinOk(newPin) || !pinOk(repeatPin)} className={`${buttonPrimary} self-end`}>
              Change PIN
            </button>
          </form>
        </>
      )}

      <button type="button" onClick={onClose} className={`${buttonSecondary} self-end`}>
        Close
      </button>
    </ModalFrame>
  );
}
