import type { UseQueryResult } from "@tanstack/react-query";
import { ShipServerFault, ShipServerUnreachable } from "../api/client";
import type { ReactNode } from "react";
import { formatAge, formatClock } from "../lib/format";
import { useNow } from "../lib/useNow";
import { Card, CardHeader } from "./ui";

interface Props<T> {
  title: string;
  icon: ReactNode;
  query: UseQueryResult<T>;
  count?: (data: T) => number;
  children: (data: T) => ReactNode;
  footnote?: ReactNode;
}

/**
 * A dashboard card bound to one query, with the three states every card
 * has: loading, data, and "ship server unreachable" where the last data
 * stays on screen with its age.
 */
export function Panel<T>({ title, icon, query, count, children, footnote }: Props<T>) {
  const now = useNow();
  const { data, isError, isPending, dataUpdatedAt, error } = query;
  // What actually failed: no answer at all, an error inside the server, or a refusal. Not all "unreachable".
  const problem =
    error instanceof ShipServerFault
      ? `Ship server error (${error.status}); it answered, but could not read this`
      : error instanceof ShipServerUnreachable || !(error instanceof Error)
        ? "Ship server unreachable"
        : `Ship server refused this: ${error.message}`;

  return (
    <Card className="flex h-full flex-col">
      <CardHeader icon={icon} title={title} count={data !== undefined && count ? count(data) : undefined} />

      {isError && (
        <p role="status" className="mx-5 mb-3 rounded-lg bg-caution/10 px-3 py-2 text-sm text-caution">
          {data !== undefined
            ? `${problem}. Showing data from ${formatClock(new Date(dataUpdatedAt))}Z (${formatAge(dataUpdatedAt, now)} ago).`
            : `${problem}. Nothing cached yet.`}
        </p>
      )}

      {isPending && !isError && <p className="px-5 pb-5 text-sm text-muted">Loading…</p>}
      {data !== undefined && <div className="flex flex-1 flex-col px-3 pb-3">{children(data)}</div>}
      {footnote && <p className="px-5 pb-4 text-xs leading-relaxed text-muted">{footnote}</p>}
    </Card>
  );
}
