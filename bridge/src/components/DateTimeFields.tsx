import { useEffect, useRef, useState } from "react";
import { joinLocal, parseTimeInput, splitLocal } from "../lib/format";
import { fieldClass } from "./ui";

/**
 * Date and time as two fields. The value stays "YYYY-MM-DDTHH:MM" (or "" when both are empty), the same string the
 * forms already held for a datetime-local input. The time field forgives how it is typed: "2210", "22.10" and "22:10"
 * all become "22:10" when the officer leaves the field; a time that is not one is marked and the form refuses it.
 * A time typed with no date takes `today` (in the zone the form works in) and shows it in the date field.
 */
export function DateTimeFields({
  id,
  label,
  ariaLabel,
  value,
  onChange,
  today,
}: {
  /** Id of the date field (a label elsewhere may point at it); the time field is `${id}-time`. */
  id: string;
  /** Visible label above both fields. Leave out when the caller draws its own label for `id`. */
  label?: string;
  ariaLabel?: string;
  value: string;
  onChange: (value: string) => void;
  today: string;
}) {
  const name = ariaLabel ?? label ?? "Date and time";
  const [date, setDate] = useState(() => splitLocal(value).date);
  const [time, setTime] = useState(() => splitLocal(value).time);
  const [touched, setTouched] = useState(false);
  // What this component last sent up: a different `value` came from outside (a reset), so the fields follow it.
  const sent = useRef(value);
  useEffect(() => {
    if (value === sent.current) return;
    const s = splitLocal(value);
    sent.current = value;
    setDate(s.date);
    setTime(s.time);
    setTouched(false);
  }, [value]);

  const emit = (d: string, t: string) => {
    const next = joinLocal(d, t, today);
    sent.current = next;
    onChange(next);
  };
  const timeBad = touched && time.trim() !== "" && parseTimeInput(time) === null;
  const leaveTime = () => {
    setTouched(true);
    const ok = parseTimeInput(time);
    if (!ok) return;
    setTime(ok);
    if (!date) setDate(today);
  };

  return (
    <div role="group" aria-label={name} className="flex flex-col gap-1">
      {label && (
        <label htmlFor={id} className="text-label uppercase text-muted">
          {label}
        </label>
      )}
      <div className="grid grid-cols-[minmax(0,1fr)_7.5rem] gap-2">
        <input
          id={id}
          type="date"
          aria-label={`${name}: date`}
          value={date}
          onChange={(ev) => {
            setDate(ev.target.value);
            emit(ev.target.value, time);
          }}
          className={fieldClass}
        />
        <input
          id={`${id}-time`}
          type="text"
          inputMode="decimal"
          autoComplete="off"
          maxLength={8}
          placeholder="HH:MM"
          aria-label={`${name}: time`}
          aria-invalid={timeBad || undefined}
          aria-describedby={timeBad ? `${id}-time-error` : undefined}
          value={time}
          onChange={(ev) => {
            setTouched(false);
            setTime(ev.target.value);
            emit(date, ev.target.value);
          }}
          onBlur={leaveTime}
          className={`${fieldClass} num text-center`}
        />
      </div>
      {timeBad && (
        <p id={`${id}-time-error`} role="alert" className="text-xs font-medium text-alarm">
          Time as HH:MM, for example 2210 or 22:10.
        </p>
      )}
    </div>
  );
}
