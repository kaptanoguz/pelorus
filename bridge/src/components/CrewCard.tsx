import { useState } from "react";
import { useCrew, useEnrolMember, useResetMemberPin, useSetMemberActive } from "../api/queries";
import type { CrewMember, Rank, SignerRole } from "../api/types";
import { INPUT, OfficerSelect, PinField, failText, useOfficerPin } from "./OfficerPin";
import { RANK_LABEL } from "./PinSignatureModal";
import { GearIcon } from "./icons";
import { Card, CardHeader, Tag, buttonPrimary, buttonSecondary } from "./ui";

/** The signing role a rank holds on board (core: auth.roles.ROLE_RANKS). Ranks without one only appear in lists. */
export function roleOfRank(rank: Rank): SignerRole[] {
  switch (rank) {
    case "master":
      return ["master"];
    case "chief_officer":
    case "second_officer":
    case "third_officer":
      return ["oow"];
    case "chief_engineer":
      return ["chief_engineer"];
    case "second_engineer":
    case "third_engineer":
    case "fourth_engineer":
      return ["duty_engineer"];
    default:
      return [];
  }
}

const RANKS = Object.keys(RANK_LABEL).filter((r) => r !== "office_staff") as Rank[];

/** A login id from the name: "Ali Veli" -> "ali.veli", made unique against the ids already on board. */
export function userIdFor(name: string, taken: string[]): string {
  const base =
    name
      .normalize("NFKD")
      .replace(/[̀-ͯ]/g, "")
      .replace(/ı/g, "i")
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, ".")
      .replace(/^\.+|\.+$/g, "") || "crew";
  const used = new Set(taken.map((t) => t.toLowerCase()));
  if (!used.has(base)) return base;
  for (let n = 2; ; n++) if (!used.has(`${base}${n}`)) return `${base}${n}`;
}

/**
 * Crew on board. Everyone sees the list; the master adds a member, signs one off or back on, and sets a new PIN,
 * each with the master's PIN. The signing role follows the rank. Accounts are never deleted: signed entries keep
 * pointing at them.
 */
export function CrewCard() {
  const crew = useCrew();
  const enrol = useEnrolMember();
  const setActive = useSetMemberActive();
  const resetPin = useResetMemberPin();
  const who = useOfficerPin("master");
  const [open, setOpen] = useState(false);
  const [target, setTarget] = useState<{ member: CrewMember; action: "pin" | "active" } | null>(null);
  const [form, setForm] = useState({ name: "", rank: "chief_officer" as Rank, pin: "" });
  const [newPin, setNewPin] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const members = crew.data ?? [];

  const done = (text: string) => {
    who.setPin("");
    setMsg({ ok: true, text });
  };
  const failed = (e: unknown, notDone: string) => {
    who.setPin("");
    setMsg({ ok: false, text: failText(e, notDone) });
  };

  const addValid = form.name.trim().length > 0 && /^\d{4,6}$/.test(form.pin) && who.complete;
  const addMember = async () => {
    if (!addValid || !who.officer) return;
    setMsg(null);
    const member: CrewMember = {
      user_id: userIdFor(form.name, members.map((m) => m.user_id)),
      name: form.name.trim(),
      rank: form.rank,
      roles: roleOfRank(form.rank),
      active: true,
    };
    try {
      await enrol.mutateAsync({ member, pin: form.pin, master_id: who.officer.user_id, master_pin: who.pin });
      setForm({ name: "", rank: form.rank, pin: "" });
      setOpen(false);
      done(`${member.name} (${RANK_LABEL[member.rank]}) added. Login ${member.user_id}.`);
    } catch (e) {
      failed(e, "Nobody was added.");
    }
  };

  const confirm = async () => {
    if (!target || !who.complete || !who.officer) return;
    setMsg(null);
    const { member, action } = target;
    const auth = { master_id: who.officer.user_id, master_pin: who.pin };
    try {
      if (action === "pin") {
        await resetPin.mutateAsync({ user_id: member.user_id, new_pin: newPin, ...auth });
        done(`New PIN set for ${member.name}.`);
      } else {
        await setActive.mutateAsync({ user_id: member.user_id, active: !member.active, ...auth });
        done(member.active ? `${member.name} signed off.` : `${member.name} signed on again.`);
      }
      setTarget(null);
      setNewPin("");
    } catch (e) {
      failed(e, action === "pin" ? "The PIN was not changed." : "Nothing was changed.");
    }
  };
  const confirmValid = who.complete && (target?.action !== "pin" || /^\d{4,6}$/.test(newPin));

  return (
    <Card>
      <CardHeader icon={<GearIcon />} title="Crew on board" count={members.filter((m) => m.active).length} />
      <div className="flex flex-col gap-3 px-4 pb-4">
        <ul className="divide-y divide-line text-sm">
          {members.map((m) => (
            <li key={m.user_id} className="flex flex-wrap items-center gap-3 py-2">
              <span className="font-medium text-ink">{m.name}</span>
              <span className="text-muted">{RANK_LABEL[m.rank]}</span>
              <span className="font-mono text-xs text-muted">{m.user_id}</span>
              {!m.active && <Tag tone="caution">Signed off</Tag>}
              <span className="ml-auto flex gap-2">
                <button type="button" className={`${buttonSecondary} px-3 text-xs`} onClick={() => { setMsg(null); setTarget({ member: m, action: "pin" }); }}>
                  New PIN
                </button>
                <button type="button" className={`${buttonSecondary} px-3 text-xs`} onClick={() => { setMsg(null); setTarget({ member: m, action: "active" }); }}>
                  {m.active ? "Sign off" : "Sign on"}
                </button>
              </span>
            </li>
          ))}
        </ul>

        {target && (
          <form
            aria-label="Confirm with the master's PIN"
            className="flex flex-col gap-3 rounded border border-line bg-raised/40 p-3"
            onSubmit={(ev) => {
              ev.preventDefault();
              void confirm();
            }}
          >
            <p className="text-sm text-ink">
              {target.action === "pin"
                ? `New PIN for ${target.member.name}`
                : `${target.member.active ? "Sign off" : "Sign on again"}: ${target.member.name}`}
            </p>
            {target.action === "pin" && (
              <label className="flex flex-col gap-1 text-label uppercase text-muted">
                New PIN (4 to 6 digits, not 1111 or 1234)
                <input type="password" inputMode="numeric" autoComplete="off" maxLength={6} value={newPin} onChange={(ev) => setNewPin(ev.target.value.replace(/\D/g, ""))} className={`${INPUT} font-mono tracking-widest`} />
              </label>
            )}
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <OfficerSelect state={who} label="Master" />
              <PinField state={who} />
            </div>
            <div className="flex gap-3">
              <button type="submit" disabled={!confirmValid} className={`${buttonPrimary} px-5 disabled:opacity-50`}>Confirm</button>
              <button type="button" className={`${buttonSecondary} px-5`} onClick={() => setTarget(null)}>Cancel</button>
            </div>
          </form>
        )}

        {!open ? (
          <div>
            <button type="button" className={`${buttonSecondary} px-5`} onClick={() => { setMsg(null); setOpen(true); }}>
              Add crew member
            </button>
          </div>
        ) : (
          <form
            aria-label="Add crew member"
            className="flex flex-col gap-3 rounded border border-line bg-raised/40 p-3"
            onSubmit={(ev) => {
              ev.preventDefault();
              void addMember();
            }}
          >
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <label className="flex flex-col gap-1 text-label uppercase text-muted">
                Name
                <input value={form.name} maxLength={80} onChange={(ev) => setForm((f) => ({ ...f, name: ev.target.value }))} className={INPUT} />
              </label>
              <label className="flex flex-col gap-1 text-label uppercase text-muted">
                Rank
                <select value={form.rank} onChange={(ev) => setForm((f) => ({ ...f, rank: ev.target.value as Rank }))} className={INPUT}>
                  {RANKS.map((r) => (
                    <option key={r} value={r}>{RANK_LABEL[r]}</option>
                  ))}
                </select>
              </label>
              <label className="flex flex-col gap-1 text-label uppercase text-muted">
                First PIN (4 to 6 digits, not 1111 or 1234)
                <input type="password" inputMode="numeric" autoComplete="off" maxLength={6} value={form.pin} onChange={(ev) => setForm((f) => ({ ...f, pin: ev.target.value.replace(/\D/g, "") }))} className={`${INPUT} font-mono tracking-widest`} />
              </label>
            </div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <OfficerSelect state={who} label="Master" />
              <PinField state={who} />
            </div>
            <div className="flex gap-3">
              <button type="submit" disabled={!addValid || enrol.isPending} className={`${buttonPrimary} px-5 disabled:opacity-50`}>
                {enrol.isPending ? "Adding…" : "Add"}
              </button>
              <button type="button" className={`${buttonSecondary} px-5`} onClick={() => setOpen(false)}>Cancel</button>
            </div>
          </form>
        )}
        {msg && (
          <p role="status" className={`text-sm ${msg.ok ? "text-ok" : "text-alarm"}`}>
            {msg.text}
          </p>
        )}
      </div>
    </Card>
  );
}
