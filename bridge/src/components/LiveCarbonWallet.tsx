// Live carbon wallet: an internal CO2 estimate of the last 24 h of fuel use against the daily budget the master
// typed in. It is not a DCS, MRV or ETS report and says nothing about CII; the card says so.

import { useState } from "react";
import { useCarbonWallet, useSaveCarbonQuota } from "../api/queries";
import type { CarbonWallet, WalletLevel } from "../api/types";
import { INPUT, OfficerSelect, PinField, failText, useOfficerPin } from "./OfficerPin";
import { GlassHalo, NeonBar, type NeonTone } from "./NeonBar";
import { ModalFrame, StateBlock, buttonPrimary, buttonSecondary } from "./ui";

const TONE: Record<WalletLevel, NeonTone> = { ok: "accent", warn: "caution", over: "alarm", no_quota: "accent", no_data: "accent" };
const WORD: Record<WalletLevel, string> = {
  ok: "Within budget",
  warn: "Close to the budget",
  over: "Over the budget",
  no_quota: "Quota not set",
  no_data: "No data",
};

const t2 = (v: number) => v.toLocaleString("en-GB", { minimumFractionDigits: 1, maximumFractionDigits: 1 });

export function LiveCarbonWallet() {
  const q = useCarbonWallet();
  const [editing, setEditing] = useState(false);
  const w = q.data;
  return (
    <section aria-label="Live carbon wallet" className="relative isolate overflow-hidden rounded-2xl border border-line bg-surface/50 p-5 backdrop-blur-xl sm:p-6">
      <GlassHalo />
      {editing && w && <QuotaDialog wallet={w} onClose={() => setEditing(false)} />}
      <header className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-semibold uppercase tracking-[0.06em] text-ink">Live carbon wallet</h2>
        <span className="rounded-md bg-raised px-2 py-1 text-xs font-medium uppercase tracking-wide text-muted">{w?.label ?? "Internal estimate"}</span>
      </header>
      {q.isPending && <StateBlock kind="loading" title="Reading the wallet…" />}
      {q.isError && !w && <StateBlock kind="offline" title="Ship server unreachable. No wallet now." onRetry={() => void q.refetch()} />}
      {w && (
        <div className="flex flex-col gap-4">
          <div className="flex flex-wrap items-end justify-between gap-x-8 gap-y-2">
            <p className="font-sans text-6xl font-light leading-none tracking-tight text-ink tabular-nums sm:text-7xl" aria-label="CO2 used">
              {w.used_t_co2_24h === null ? <span className="text-muted">No data</span> : t2(w.used_t_co2_24h)}
              {w.used_t_co2_24h !== null && <span className="ml-2 text-lg font-normal text-muted">t CO₂ per 24 h</span>}
            </p>
            <div className="flex flex-col items-end gap-1 text-right">
              <p className={`text-sm font-medium ${w.level === "over" ? "text-alarm" : w.level === "warn" ? "text-caution" : "text-muted"}`}>{WORD[w.level]}</p>
              <p className="font-mono text-sm text-muted">
                {w.quota_t_co2_per_day === null ? "Budget: not set" : `Budget ${t2(w.quota_t_co2_per_day)} t CO₂ per day`}
                {w.remaining_t_co2 !== null && w.remaining_t_co2 >= 0 ? ` · ${t2(w.remaining_t_co2)} left` : ""}
              </p>
            </div>
          </div>
          {w.percent !== null ? <NeonBar percent={w.percent} tone={TONE[w.level]} label="Share of the daily CO2 budget used" /> : <div className="h-[3px] w-full rounded-full bg-line/70" aria-hidden="true" />}
          <div className="flex flex-wrap items-center justify-between gap-3 text-xs text-muted">
            <span className="font-mono">{w.percent !== null ? `${t2(w.percent)} % of the budget` : w.level === "no_quota" ? "Master: set a daily budget to see the share" : "Needs two daily soundings with a density"}</span>
            <button type="button" onClick={() => setEditing(true)} className="flex min-h-[2.75rem] items-center rounded-lg border border-line bg-raised px-4 text-sm font-medium text-ink">
              {w.quota_t_co2_per_day === null ? "Set budget" : "Change budget"}
            </button>
          </div>
          {w.products.length > 0 && (
            <ul className="grid grid-cols-1 gap-x-8 gap-y-1 border-t border-line/70 pt-3 font-mono text-xs text-muted sm:grid-cols-2">
              {w.products.map((p) => (
                <li key={p.product} className="flex justify-between gap-3">
                  <span>{p.product.toUpperCase()} {t2(p.fuel_t_per_24h)} t × {p.cf.toFixed(3)}</span>
                  <span className="text-ink">{t2(p.co2_t_per_24h)} t CO₂</span>
                </li>
              ))}
            </ul>
          )}
          {w.notes.map((n) => (
            <p key={n} className="text-xs text-muted">{n}</p>
          ))}
          <p className="text-xs text-muted">
            {w.basis}
            {w.quota_set_by ? ` Budget set by ${w.quota_set_by}.` : ""}
          </p>
        </div>
      )}
    </section>
  );
}

function QuotaDialog({ wallet, onClose }: { wallet: CarbonWallet; onClose: () => void }) {
  const save = useSaveCarbonQuota();
  const who = useOfficerPin("master");
  const [text, setText] = useState(wallet.quota_t_co2_per_day === null ? "" : String(wallet.quota_t_co2_per_day));
  const [msg, setMsg] = useState<string | null>(null);
  const value = Number(text.replace(",", "."));
  const valid = text.trim() !== "" && Number.isFinite(value) && value > 0 && value <= 100000;

  async function submit(daily: number | null) {
    if (!who.complete || !who.officer) return;
    setMsg(null);
    try {
      await save.mutateAsync({ officer_id: who.officer.user_id, pin: who.pin, daily_quota_t_co2: daily });
      who.setPin("");
      onClose();
    } catch (e) {
      who.setPin("");
      setMsg(failText(e, "Nothing was saved."));
    }
  }

  return (
    <ModalFrame labelledBy="quota-title" wide>
      <h2 id="quota-title" className="text-sm font-semibold uppercase tracking-[0.06em] text-accent">
        Daily carbon budget
      </h2>
      <p className="text-sm text-muted">A planning figure for this ship, in tonnes of CO₂ per day. The master sets it; it is not a regulatory limit.</p>
      <label className="flex flex-col gap-1 text-xs font-medium text-muted">
        Budget, t CO₂ per day
        <input inputMode="decimal" value={text} onChange={(ev) => setText(ev.target.value)} className={`${INPUT} font-mono`} />
      </label>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <OfficerSelect state={who} label="Master" />
        <PinField state={who} />
      </div>
      {msg && (
        <p role="alert" className="text-sm font-medium text-alarm">
          {msg}
        </p>
      )}
      <div className="flex flex-wrap justify-end gap-3">
        <button type="button" onClick={onClose} className={buttonSecondary}>
          Cancel
        </button>
        {wallet.quota_t_co2_per_day !== null && (
          <button type="button" disabled={!who.complete || save.isPending} onClick={() => void submit(null)} className={buttonSecondary}>
            Clear budget
          </button>
        )}
        <button type="button" disabled={!valid || !who.complete || save.isPending} onClick={() => void submit(value)} className={buttonPrimary}>
          {save.isPending ? "Saving…" : "Save budget"}
        </button>
      </div>
    </ModalFrame>
  );
}
