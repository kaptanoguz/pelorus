import type { Ref } from "react";
import type { CrewMember } from "../api/types";
import { fieldClass } from "./ui";

/**
 * Who is signing: one recessed select instead of a column of radio buttons.
 * Picking a name is only the first half of the job, so the caller moves the
 * cursor to the PIN field from `onChange`.
 */
export function SignerSelect({
  id,
  label,
  members,
  value,
  onChange,
  describe,
  selectRef,
  disabled,
  placeholder = "Choose your name",
}: {
  id?: string;
  label: string;
  members: CrewMember[];
  value: string | null;
  onChange: (userId: string) => void;
  describe: (m: CrewMember) => string;
  selectRef?: Ref<HTMLSelectElement>;
  disabled?: boolean;
  placeholder?: string;
}) {
  return (
    <select
      id={id}
      ref={selectRef}
      aria-label={label}
      value={value ?? ""}
      disabled={disabled}
      onChange={(ev) => onChange(ev.target.value)}
      className={fieldClass}
    >
      <option value="" disabled>
        {placeholder}
      </option>
      {members.map((m) => (
        <option key={m.user_id} value={m.user_id}>
          {describe(m)}
        </option>
      ))}
    </select>
  );
}

const KEY =
  "min-h-[4.5rem] rounded border border-line-strong bg-raised font-mono text-2xl font-medium text-ink transition-colors duration-100 hover:border-primary/60 active:bg-line disabled:opacity-40 focus-visible:shadow-focus focus-visible:outline-none";

/**
 * On-screen keypad for gloved hands on a touch tablet. Hidden where the
 * primary pointer is a mouse (a desktop or laptop has a keyboard); the PIN
 * field itself always takes the physical keyboard, and Enter signs.
 */
export function PinKeypad({
  disabled,
  onPress,
  onClear,
  onBack,
}: {
  disabled: boolean;
  onPress: (digit: string) => void;
  onClear: () => void;
  onBack: () => void;
}) {
  return (
    <div className="hidden grid-cols-3 gap-3 coarse:grid">
      {["1", "2", "3", "4", "5", "6", "7", "8", "9"].map((d) => (
        <button key={d} type="button" className={KEY} disabled={disabled} onClick={() => onPress(d)}>
          {d}
        </button>
      ))}
      <button type="button" className={`${KEY} font-sans text-base`} disabled={disabled} onClick={onClear}>
        Clear
      </button>
      <button type="button" className={KEY} disabled={disabled} onClick={() => onPress("0")}>
        0
      </button>
      <button type="button" aria-label="Delete last digit" className={`${KEY} font-sans text-xl`} disabled={disabled} onClick={onBack}>
        ⌫
      </button>
    </div>
  );
}

/** Enter in the PIN field signs; the caller's `submit` already refuses an invalid PIN. */
export const submitOnEnter = (submit: () => void) => (ev: { key: string; preventDefault: () => void }) => {
  if (ev.key !== "Enter") return;
  ev.preventDefault();
  submit();
};
