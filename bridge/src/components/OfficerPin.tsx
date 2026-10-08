import { useState } from "react";
import { ShipServerFault, ShipServerUnreachable } from "../api/client";
import { useCrew } from "../api/queries";
import type { CrewMember, Rank } from "../api/types";
import { useWatchOfficer } from "../state/useWatchOfficer";
import { signMessage } from "./OrderReadModal";
import { PIN_MAX, PIN_MIN, RANK_LABEL } from "./PinSignatureModal";

export const INPUT = "min-h-touch w-full rounded-xl border border-line bg-canvas px-3 text-base text-ink";

/**
 * "Who and which PIN": an active crew member (the officer on watch is preselected) and their PIN. The ship
 * server checks the PIN; nothing is checked here. `roles` narrows the list (the master for the vessel profile).
 */
export function useOfficerPin(role?: "master") {
  const crew = useCrew();
  const watch = useWatchOfficer();
  const members: CrewMember[] = (crew.data ?? []).filter((m) => m.active && (!role || m.roles.includes(role)));
  const [picked, setPicked] = useState("");
  const [pin, setPin] = useState("");
  const chosen =
    members.find((m) => m.user_id === picked) ??
    members.find((m) => m.user_id === watch?.officer_id) ??
    (members.length === 1 ? members[0] : undefined);
  const complete = !!chosen && pin.length >= PIN_MIN && pin.length <= PIN_MAX;
  return { members, officer: chosen, setPicked, pin, setPin, complete };
}

export function OfficerSelect({ state, label = "Officer" }: { state: ReturnType<typeof useOfficerPin>; label?: string }) {
  return (
    <label className="flex flex-col gap-1 text-xs font-medium text-muted">
      {label}
      <select value={state.officer?.user_id ?? ""} onChange={(ev) => state.setPicked(ev.target.value)} className={INPUT}>
        <option value="">Choose…</option>
        {state.members.map((m) => (
          <option key={m.user_id} value={m.user_id}>
            {m.name} ({RANK_LABEL[m.rank as Rank]})
          </option>
        ))}
      </select>
    </label>
  );
}

export function PinField({ state }: { state: ReturnType<typeof useOfficerPin> }) {
  return (
    <label className="flex flex-col gap-1 text-xs font-medium text-muted">
      PIN
      <input
        type="password"
        inputMode="numeric"
        autoComplete="off"
        maxLength={PIN_MAX}
        value={state.pin}
        onChange={(ev) => state.setPin(ev.target.value.replace(/\D/g, ""))}
        className={`${INPUT} font-mono tracking-widest`}
      />
    </label>
  );
}

/** Why a PIN-checked action failed, in the operator's words; `notDone` says what did not happen. */
export function failText(e: unknown, notDone: string): string {
  if (e instanceof ShipServerFault) return `Ship server error (${e.status}). ${notDone}`;
  if (e instanceof ShipServerUnreachable) return `Ship server unreachable. ${notDone}`;
  return signMessage(e, new Date());
}
