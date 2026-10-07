import type { UseQueryResult } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { formatAge, formatClock } from "../lib/format";
import { useNow } from "../lib/useNow";

interface Props<T> {
  title: string;
  query: UseQueryResult<T>;
  count?: (data: T) => number;
  children: (data: T) => ReactNode;
  footnote?: ReactNode;
}

/**
 * Panel header, plus the three states every panel has: loading, data, and
 * "ship server unreachable" where the last data stays on screen with its age.
 */
export function Panel<T>({ title, query, count, children, footnote }: Props<T>) {
  const now = useNow();
  const { data, isError, isPending, dataUpdatedAt } = query;

  return (
    <div className="flex flex-col">
      <div className="sticky top-0 flex items-baseline justify-between border-b border-line bg-surface px-4 py-3">
        <h2 className="text-xs font-medium uppercase tracking-[0.14em] text-muted">{title}</h2>
        {data !== undefined && count && <span className="font-mono text-sm text-muted">{count(data)}</span>}
      </div>

      {isError && (
        <p role="status" className="border-b border-line px-4 py-2 text-sm text-caution">
          {data !== undefined
            ? `Ship server unreachable. Showing data from ${formatClock(new Date(dataUpdatedAt))}Z (${formatAge(dataUpdatedAt, now)} ago).`
            : "Ship server unreachable. Nothing cached yet."}
        </p>
      )}

      {isPending && !isError && <p className="px-4 py-3 text-sm text-muted">Loading…</p>}
      {data !== undefined && children(data)}
      {footnote && <p className="px-4 py-3 text-xs leading-relaxed text-muted">{footnote}</p>}
    </div>
  );
}
