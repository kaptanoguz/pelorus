// The ship server's rule check on a pending or approved line (core validation.py).
// Errors block Approve and Sign; a chronology warning needs a written reason,
// which the ship server keeps on record with the approval.

import type { ValidationIssue } from "../api/types";
import { Tag } from "./ui";

export const LATE_REASON_MIN = 3;

export function ValidationAlert({
  issues,
  reason,
  onReasonChange,
  askReason,
  reasonOnRecord,
}: {
  issues: ValidationIssue[];
  reason: string;
  onReasonChange: (v: string) => void;
  /** The line is still pending: the reason is written here and sent with Approve. */
  askReason: boolean;
  reasonOnRecord?: string | null;
}) {
  const errors = issues.filter((i) => i.severity === "error");
  const warnings = issues.filter((i) => i.severity === "warning");
  if (errors.length === 0 && warnings.length === 0) return null;

  return (
    <div className="flex flex-col gap-3">
      {errors.length > 0 && (
        <div role="alert" aria-label="Rule violation" className="rounded-xl border border-alarm/40 bg-alarm/10 p-4 text-alarm">
          <p className="text-sm font-semibold uppercase tracking-wide">Rule violation · signing blocked</p>
          <ul className="mt-2 flex flex-col gap-1 text-sm">
            {errors.map((i, n) => (
              <li key={n} className="flex flex-wrap items-baseline gap-2">
                {i.item && <span className="font-mono text-xs">[{i.item}]</span>}
                <span>{i.message}</span>
              </li>
            ))}
          </ul>
          <p className="mt-2 text-xs">Correct the line, then approve and sign.</p>
        </div>
      )}
      {warnings.length > 0 && (
        <div role="status" aria-label="Late entry" className="rounded-xl border border-caution/40 bg-caution/10 p-4 text-caution">
          <span className="flex items-center gap-2">
            <Tag tone="caution">Late entry</Tag>
          </span>
          <ul className="mt-2 flex flex-col gap-1 text-sm">
            {warnings.map((i, n) => (
              <li key={n}>{i.message}</li>
            ))}
          </ul>
          {askReason ? (
            <label className="mt-3 flex flex-col gap-1 text-sm text-ink">
              Reason for the late entry (goes on record with the approval)
              <textarea
                value={reason}
                onChange={(ev) => onReasonChange(ev.target.value)}
                rows={2}
                maxLength={500}
                className="rounded-lg border border-line bg-raised p-2 text-ink"
              />
            </label>
          ) : (
            reasonOnRecord && <p className="mt-2 text-xs text-ink">Reason on record: {reasonOnRecord}</p>
          )}
        </div>
      )}
    </div>
  );
}
