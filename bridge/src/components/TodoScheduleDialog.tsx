// The master's reminder times (PUT /v1/todos/schedule). Only when a rule runs and at what times can change;
// what a rule opens is fixed on the ship server.

import { useEffect, useState } from "react";
import { useSaveTodoSchedule, useTodoSchedule } from "../api/queries";
import type { ReminderRule } from "../api/types";
import { INPUT, OfficerSelect, PinField, failText, useOfficerPin } from "./OfficerPin";
import { ModalFrame, buttonPrimary, buttonSecondary } from "./ui";

interface Row {
  enabled: boolean;
  /** "09:00, 21:00" or, for an hourly rule, "every 2 h". */
  text: string;
}

const HHMM = /^([01]\d|2[0-3]):[0-5]\d$/;

const rowOf = (r: ReminderRule): Row => ({ enabled: r.enabled, text: r.every_hours ? `every ${r.every_hours} h` : r.times.join(", ") });

/** "09:00, 21:00" -> {times}; "every 2 h" -> {every_hours}; anything else -> an error. */
export function parseRuleText(text: string): { times: string[]; every_hours: null } | { times: []; every_hours: number } | { error: string } {
  const every = /^every\s+(\d{1,2})\s*h$/i.exec(text.trim());
  if (every) {
    const n = Number(every[1]);
    return n >= 1 && n <= 12 ? { times: [], every_hours: n } : { error: "Every n hours: n from 1 to 12." };
  }
  const times = text.split(/[,\s]+/).filter(Boolean);
  if (times.length === 0) return { error: "Give a time (HH:MM) or 'every 2 h'." };
  const bad = times.find((t) => !HHMM.test(t));
  return bad ? { error: `'${bad}' is not a time of day (HH:MM, ship's time).` } : { times, every_hours: null };
}

export function TodoScheduleDialog({ onClose }: { onClose: () => void }) {
  const schedule = useTodoSchedule();
  const save = useSaveTodoSchedule();
  const who = useOfficerPin("master");
  const [rows, setRows] = useState<Record<string, Row>>({});
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => {
    if (schedule.data) setRows(Object.fromEntries(schedule.data.rules.map((r) => [r.rule_id, rowOf(r)])));
  }, [schedule.data]);

  const parsed = Object.entries(rows).map(([id, r]) => ({ id, r, p: parseRuleText(r.text) }));
  const invalid = parsed.find((x) => x.r.enabled && "error" in x.p);
  const canSave = !!schedule.data && !invalid && who.complete && !save.isPending;

  async function submit() {
    if (!canSave || !who.officer) return;
    setMsg(null);
    try {
      await save.mutateAsync({
        officer_id: who.officer.user_id,
        pin: who.pin,
        rules: parsed.map(({ id, r, p }) =>
          "error" in p ? { rule_id: id, enabled: false } : { rule_id: id, enabled: r.enabled, times: p.times, every_hours: p.every_hours },
        ),
      });
      who.setPin("");
      onClose();
    } catch (e) {
      who.setPin("");
      setMsg(failText(e, "Nothing was saved."));
    }
  }

  return (
    <ModalFrame labelledBy="todo-schedule-title" wide>
      <h2 id="todo-schedule-title" className="text-sm font-semibold uppercase tracking-[0.06em] text-accent">
        Reminder times
      </h2>
      <p className="text-sm text-muted">
        Ship's time. These are the ship's own working defaults, not regulatory intervals. Only the master changes them; what a reminder opens stays as it is.
      </p>
      {schedule.isPending && <p className="text-sm text-muted">Loading…</p>}
      {schedule.isError && (
        <p role="alert" className="text-sm font-medium text-alarm">
          Ship server unreachable. The times cannot be read now.
        </p>
      )}
      {schedule.data && (
        <ul className="flex flex-col gap-3">
          {schedule.data.rules.map((rule) => {
            const row = rows[rule.rule_id];
            if (!row) return null;
            const err = row.enabled ? parsed.find((x) => x.id === rule.rule_id)?.p : undefined;
            return (
              <li key={rule.rule_id} className="flex flex-col gap-1.5 rounded-xl border border-line p-3">
                <label className="flex min-h-touch items-center gap-3 font-medium text-ink">
                  <input
                    type="checkbox"
                    checked={row.enabled}
                    onChange={(ev) => setRows({ ...rows, [rule.rule_id]: { ...row, enabled: ev.target.checked } })}
                    className="h-5 w-5 accent-[var(--accent,currentColor)]"
                  />
                  {rule.label}
                  <span className="ml-auto text-xs font-normal text-muted">{rule.detail}</span>
                </label>
                <input
                  aria-label={`${rule.label}: times`}
                  value={row.text}
                  disabled={!row.enabled}
                  onChange={(ev) => setRows({ ...rows, [rule.rule_id]: { ...row, text: ev.target.value } })}
                  className={`${INPUT} font-mono disabled:opacity-50`}
                />
                {err && "error" in err && <p className="text-xs text-alarm">{err.error}</p>}
              </li>
            );
          })}
        </ul>
      )}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <OfficerSelect state={who} label="Master" />
        <PinField state={who} />
      </div>
      {msg && (
        <p role="alert" className="text-sm font-medium text-alarm">
          {msg}
        </p>
      )}
      <div className="flex justify-end gap-3">
        <button type="button" onClick={onClose} className={buttonSecondary}>
          Cancel
        </button>
        <button type="button" disabled={!canSave} onClick={() => void submit()} className={buttonPrimary}>
          {save.isPending ? "Saving…" : "Save times"}
        </button>
      </div>
    </ModalFrame>
  );
}
