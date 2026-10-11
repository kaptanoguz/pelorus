import { useState } from "react";
import { useBridgeStatus, useOrders } from "../api/queries";
import type { OrderStatus } from "../api/types";
import { formatAge, formatClock, formatLogDate, formatZoneDescription, shipDate } from "../lib/format";
import { useNow } from "../lib/useNow";
import { useWatchStore } from "../state/watchStore";
import { CheckIcon, DocIcon } from "./icons";
import { IssueOrderForm } from "./IssueOrderForm";
import { OrderReadModal } from "./OrderReadModal";
import { RANK_LABEL } from "./PinSignatureModal";
import { Card, CardHeader, Tag, buttonPrimary, PageTitle, StateBlock } from "./ui";

/** "07-OCT-2026 21:40Z" or, with the ship's offset, "…21:40 ZD −3". */
const at = (iso: string, offset: number) =>
  `${formatLogDate(new Date(Date.parse(iso) + offset * 60_000).toISOString().slice(0, 10))} ${formatClock(new Date(iso), offset).slice(0, 5)} ${formatZoneDescription(offset)}`;

function ReadList({ status, offset }: { status: OrderStatus; offset: number }) {
  return (
    <div className="flex flex-col gap-2">
      <h4 className="text-label uppercase text-muted">
        Read {status.acknowledgements.length} of {status.acknowledgements.length + status.pending.length}
      </h4>
      <ul className="flex flex-col gap-1">
        {status.acknowledgements.map((a) => (
          <li key={a.officer_id} className="flex flex-wrap items-center gap-x-3 rounded border border-ok/40 bg-ok/10 px-3 py-2 text-sm">
            <span className="text-ok">
              <CheckIcon />
            </span>
            <span className="font-medium text-ink">{a.officer_name}</span>
            <span className="num ml-auto text-xs text-muted">{at(a.acknowledged_at, offset)}</span>
          </li>
        ))}
        {status.pending.map((p) => (
          <li key={p.officer_id} className="flex items-center gap-3 rounded border border-caution/40 bg-caution/10 px-3 py-2 text-sm">
            <span className="h-[22px] w-[22px] shrink-0 rounded-full border-2 border-caution" aria-hidden />
            <span className="font-medium text-ink">{p.officer_name}</span>
            <span className="ml-auto text-xs font-medium uppercase tracking-wide text-caution">Not read yet</span>
          </li>
        ))}
        {status.acknowledgements.length + status.pending.length === 0 && (
          <li className="text-sm text-muted">No officer of the watch is enrolled on board.</li>
        )}
      </ul>
    </div>
  );
}

function OrderCard({ status, offset, onRead }: { status: OrderStatus; offset: number; onRead: () => void }) {
  const o = status.order;
  const night = o.kind === "night";
  return (
    <Card className={`flex flex-col gap-4 border-l-4 p-5 ${night ? "border-l-primary" : "border-l-accent"}`}>
      <div className="flex flex-wrap items-center gap-3">
        <h3 className="text-lg font-semibold text-ink">{o.title}</h3>
        <Tag tone={night ? "info" : "accent"}>{night ? `Night order · ${formatLogDate(o.valid_on!)}` : "Standing order"}</Tag>
        {o.supersedes && <Tag tone="caution">Replaces earlier order</Tag>}
        {status.fully_acknowledged && <Tag tone="ok">Read by all</Tag>}
      </div>
      <p className="font-mono text-xs text-muted">
        {o.issued_by_name}, {RANK_LABEL[o.issued_by_rank]} · issued {at(o.issued_at, offset)} · {o.sign_hash.slice(0, 12)}
      </p>
      <p className="max-w-[68ch] whitespace-pre-wrap text-lg leading-8 text-ink-strong">{o.text}</p>
      <ReadList status={status} offset={offset} />
      {status.pending.length > 0 && (
        <button type="button" onClick={onRead} className={`${buttonPrimary} self-start`}>
          Read / Okudum
        </button>
      )}
    </Card>
  );
}

/**
 * The master's standing orders and the night orders, with who has signed that they have read them. A replaced
 * order is not offered for signing; it stays under "Replaced orders" with the text the officers signed.
 */
export function OrdersView() {
  const now = useNow();
  const offset = useBridgeStatus().data?.vessel.ship_time_offset_min ?? 0;
  const q = useOrders();
  const officerId = useWatchStore((s) => s.officerId);
  const [reading, setReading] = useState<string | null>(null);

  const all = q.data ?? [];
  const current = all.filter((s) => s.superseded_by === null);
  const standing = current.filter((s) => s.order.kind === "master_standing");
  // A night belongs to the ship's date it starts on; after midnight, yesterday's night order is still tonight's.
  const since = shipDate(now, offset, -1);
  const nights = current.filter((s) => s.order.kind === "night" && s.order.valid_on! >= since);
  const history = all.filter((s) => s.superseded_by !== null || (s.order.kind === "night" && s.order.valid_on! < since));
  const titleOf = (id: string | null) => all.find((s) => s.order.order_id === id)?.order;
  const target = all.find((s) => s.order.order_id === reading) ?? null;
  const unread = [...standing, ...nights].filter((s) => s.pending.length > 0).length;

  return (
    <div className="mx-auto flex max-w-4xl flex-col gap-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <PageTitle icon={<DocIcon />} sub="Standing orders in force and tonight's night order. Each officer on watch signs as read; a new text must be read again.">
          Master's &amp; night orders
        </PageTitle>
        {q.isSuccess && <Tag tone={unread ? "caution" : "ok"}>{unread ? `${unread} not read by all` : "Read by all"}</Tag>}
      </div>

      {q.isError && q.data !== undefined && (
        <p role="status" className="rounded border border-caution/40 bg-caution/10 px-3 py-2 text-sm text-caution">
          {`Ship server unreachable. Showing orders from ${formatClock(new Date(q.dataUpdatedAt))}Z (${formatAge(q.dataUpdatedAt, now)} ago). Reading cannot be signed now.`}
        </p>
      )}
      {q.isError && q.data === undefined && (
        <StateBlock kind="offline" title="Unable to retrieve orders." detail="Ship server unreachable. Nothing cached yet." onRetry={() => void q.refetch()} />
      )}
      {q.isPending && !q.isError && <StateBlock kind="loading" title="Loading orders…" />}

      {q.data !== undefined && (
        <>
          <IssueOrderForm current={current} tonight={shipDate(now, offset)} />
          <section aria-label="Night orders" className="flex flex-col gap-3">
            <h2 className="text-label uppercase text-muted">Tonight</h2>
            {nights.length === 0 ? (
              <Card className="p-5 text-sm text-muted">No night order issued for tonight.</Card>
            ) : (
              nights.map((s) => <OrderCard key={s.order.order_id} status={s} offset={offset} onRead={() => setReading(s.order.order_id)} />)
            )}
          </section>

          <section aria-label="Master's standing orders" className="flex flex-col gap-3">
            <h2 className="text-label uppercase text-muted">In force</h2>
            {standing.length === 0 ? (
              <Card className="p-5 text-sm text-muted">No standing order issued.</Card>
            ) : (
              standing.map((s) => <OrderCard key={s.order.order_id} status={s} offset={offset} onRead={() => setReading(s.order.order_id)} />)
            )}
          </section>

          {history.length > 0 && (
            <section aria-label="Replaced orders" className="flex flex-col gap-3">
              <Card>
                <CardHeader icon={<DocIcon />} title="Replaced orders" count={history.length} />
                <ul className="flex flex-col divide-y divide-line px-5 pb-3">
                  {history.map((s) => {
                    const newer = titleOf(s.superseded_by);
                    return (
                      <li key={s.order.order_id} className="py-3">
                        <details>
                          <summary className="flex min-h-touch cursor-pointer flex-wrap items-center gap-x-3 text-sm text-ink">
                            <span className="font-medium">{s.order.title}</span>
                            <span className="num text-xs text-muted">issued {at(s.order.issued_at, offset)}</span>
                            <span className="text-xs text-caution">
                              {newer ? `Replaced ${at(newer.issued_at, offset)}` : "Night over"}
                            </span>
                          </summary>
                          <p className="mt-2 max-w-[68ch] whitespace-pre-wrap text-base leading-7 text-ink">{s.order.text}</p>
                          <p className="mt-2 font-mono text-xs text-muted">
                            Signed as read by {s.acknowledgements.length ? s.acknowledgements.map((a) => a.officer_name).join(", ") : "nobody"}
                          </p>
                        </details>
                      </li>
                    );
                  })}
                </ul>
              </Card>
            </section>
          )}
        </>
      )}

      {target && <OrderReadModal status={target} defaultOfficerId={officerId} onClose={() => setReading(null)} />}
    </div>
  );
}
