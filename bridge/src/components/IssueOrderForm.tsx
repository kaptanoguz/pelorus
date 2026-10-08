import { useRef, useState } from "react";
import { useCrew, useIssueOrder } from "../api/queries";
import type { OrderKind, OrderStatus } from "../api/types";
import { formatLogDate } from "../lib/format";
import { newRequestId } from "../lib/requestId";
import { signMessage } from "./OrderReadModal";
import { PIN_MAX, PIN_MIN } from "./PinSignatureModal";
import { Card, buttonPrimary } from "./ui";

const INPUT = "min-h-touch w-full rounded-xl border border-line bg-canvas px-3 text-base text-ink";

/**
 * The master writes an order and signs it with their own PIN. The ship server checks the PIN and the master role
 * and signs the exact text. An order of the same kind in force is replaced (officers must read the new one).
 */
export function IssueOrderForm({ current, tonight }: { current: OrderStatus[]; tonight: string }) {
  const crew = useCrew();
  const issue = useIssueOrder();
  const masters = (crew.data ?? []).filter((m) => m.active && m.roles.includes("master"));
  const [kind, setKind] = useState<OrderKind>("night");
  const [validOn, setValidOn] = useState(tonight);
  const [masterId, setMasterId] = useState("");
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [pin, setPin] = useState("");
  const [replace, setReplace] = useState(true);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  // A press that got no answer keeps its id, so pressing again cannot issue the order twice.
  const orderId = useRef<string | null>(null);

  const master = masters.find((m) => m.user_id === masterId) ?? (masters.length === 1 ? masters[0] : undefined);
  const inForce = current.find((s) => s.order.kind === kind && (kind === "master_standing" || s.order.valid_on === validOn));
  const valid = !!master && title.trim().length >= 3 && text.trim().length >= 3 && pin.length >= PIN_MIN && pin.length <= PIN_MAX;

  const submit = async () => {
    if (!valid || !master || issue.isPending) return;
    setMsg(null);
    orderId.current ??= newRequestId();
    try {
      await issue.mutateAsync({
        kind,
        title: title.trim(),
        text: text.trim(),
        master_id: master.user_id,
        pin,
        order_id: orderId.current,
        ...(kind === "night" ? { valid_on: validOn } : {}),
        ...(replace && inForce ? { supersedes: inForce.order.order_id } : {}),
      });
      orderId.current = null;
      setTitle("");
      setText("");
      setPin("");
      setMsg({ ok: true, text: "Order signed and published. Officers of the watch must sign that they have read it." });
    } catch (e) {
      setPin("");
      setMsg({ ok: false, text: signMessage(e, new Date()) });
    }
  };

  return (
    <Card className="p-5">
      <form
        aria-label="Issue an order"
        className="flex flex-col gap-4"
        onSubmit={(ev) => {
          ev.preventDefault();
          void submit();
        }}
      >
        <h2 className="text-xs font-medium uppercase tracking-[0.06em] text-muted">New order (Master)</h2>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <label className="flex flex-col gap-1 text-xs font-medium text-muted">
            Kind
            <select value={kind} onChange={(ev) => { setKind(ev.target.value as OrderKind); orderId.current = null; }} className={INPUT}>
              <option value="night">Night order</option>
              <option value="master_standing">Standing order</option>
            </select>
          </label>
          {kind === "night" && (
            <label className="flex flex-col gap-1 text-xs font-medium text-muted">
              Night starting on
              <input type="date" value={validOn} onChange={(ev) => setValidOn(ev.target.value)} className={INPUT} />
            </label>
          )}
        </div>
        <label className="flex flex-col gap-1 text-xs font-medium text-muted">
          Title
          <input value={title} maxLength={200} onChange={(ev) => setTitle(ev.target.value)} className={INPUT} />
        </label>
        <label className="flex flex-col gap-1 text-xs font-medium text-muted">
          Order
          <textarea
            rows={6}
            value={text}
            maxLength={20000}
            onChange={(ev) => setText(ev.target.value)}
            className="rounded-xl border border-line bg-canvas px-3 py-2 text-base text-ink"
          />
        </label>
        {inForce && (
          <label className="flex items-center gap-3 text-sm text-ink">
            <input type="checkbox" checked={replace} onChange={(ev) => setReplace(ev.target.checked)} className="h-5 w-5 accent-accent" />
            Replace “{inForce.order.title}”
            {inForce.order.valid_on ? ` (${formatLogDate(inForce.order.valid_on)})` : ""}
          </label>
        )}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <label className="flex flex-col gap-1 text-xs font-medium text-muted">
            Master
            <select value={master?.user_id ?? ""} onChange={(ev) => setMasterId(ev.target.value)} className={INPUT}>
              <option value="">Choose…</option>
              {masters.map((m) => (
                <option key={m.user_id} value={m.user_id}>
                  {m.name}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1 text-xs font-medium text-muted">
            Master's PIN
            <input
              type="password"
              inputMode="numeric"
              autoComplete="off"
              maxLength={PIN_MAX}
              value={pin}
              onChange={(ev) => setPin(ev.target.value)}
              className={`${INPUT} font-mono`}
            />
          </label>
        </div>
        {msg && (
          <p role={msg.ok ? "status" : "alert"} className={`rounded-lg px-3 py-2 text-sm ${msg.ok ? "bg-ok/10 text-ok" : "bg-alarm/10 text-alarm"}`}>
            {msg.text}
          </p>
        )}
        <button type="submit" disabled={!valid || issue.isPending} aria-busy={issue.isPending} className={`${buttonPrimary} self-end`}>
          {issue.isPending ? "Signing…" : "Sign and publish"}
        </button>
      </form>
    </Card>
  );
}
