import { useEffect, useState } from "react";
import { ShipServerUnreachable, SignRefused } from "../api/client";
import { bridgeApi, useBridgeStatus, useCrew, useRecordTankSounding, useTankRob } from "../api/queries";
import type { RobLevel, SoundingReason, TankProduct, TankStatus } from "../api/types";
import { formatAge, formatShipDateTime } from "../lib/format";
import { useNow } from "../lib/useNow";
import { useWatchStore } from "../state/watchStore";
import { TankIcon } from "./icons";
import { ModalFrame, PageTitle, StateBlock, Tag, buttonPrimary, buttonSecondary, Card, type Tone, fieldBase } from "./ui";

const PRODUCT_LABEL: Record<TankProduct, string> = {
  hfo: "HFO",
  mdo: "MDO",
  diesel_oil: "Diesel oil",
  fresh_water: "Fresh water",
  ballast: "Ballast",
};
const PRODUCT_ORDER: TankProduct[] = ["hfo", "mdo", "diesel_oil", "fresh_water", "ballast"];
const REASON_LABEL: Record<SoundingReason, string> = {
  daily: "Daily sounding",
  bunker: "After bunkering",
  transfer: "After transfer",
  other: "Other",
};
const LEVEL: Record<RobLevel, { tone: Tone; label: string; bar: string; stripe: string }> = {
  ok: { tone: "ok", label: "OK", bar: "bg-ok", stripe: "border-l-ok" },
  low: { tone: "caution", label: "Low", bar: "bg-caution", stripe: "border-l-caution" },
  critical: { tone: "alarm", label: "Critical", bar: "bg-alarm", stripe: "border-l-alarm" },
  unknown: { tone: "info", label: "No reading", bar: "bg-line-strong", stripe: "border-l-line-strong" },
};

const m3 = (v: number) => `${v.toFixed(1)} m³`;

function Change({ tank }: { tank: TankStatus }) {
  const c = tank.change;
  if (!c) return <span className="text-muted">–</span>;
  if (c.consumed_m3 === 0 && c.gained_m3 === 0) return <span className="num text-muted">no change</span>;
  const down = c.change_m3 < 0;
  return (
    <span className={`num ${down ? "text-ink-strong" : "text-caution"}`}>
      {down ? `▼ ${c.consumed_m3.toFixed(1)} m³ used` : `▲ ${c.gained_m3.toFixed(1)} m³ gained`}
      <span className="block text-xs text-muted">over {c.since_hours.toFixed(c.since_hours >= 10 ? 0 : 1)} h</span>
    </span>
  );
}

/** Engineers sound every tank; the chief officer also the fresh water tanks (core tank_soundings.may_sound). */
function maySound(m: { rank: string; roles: string[] }, product: string): boolean {
  if (m.roles.includes("duty_engineer") || m.roles.includes("chief_engineer")) return true;
  return m.rank === "chief_officer" && product === "fresh_water";
}

function SoundModal({ tank, onClose }: { tank: TankStatus; onClose: () => void }) {
  const crew = useCrew();
  const record = useRecordTankSounding();
  const watchOfficer = useWatchStore((s) => s.officerId);
  const [officerId, setOfficerId] = useState<string | null>(watchOfficer);
  const [value, setValue] = useState("");
  const [reason, setReason] = useState<SoundingReason>("daily");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const bySounding = tank.has_sounding_table;
  const num = Number(value.replace(",", "."));
  const valid = value.trim() !== "" && Number.isFinite(num) && num >= 0 && !!officerId;

  useEffect(() => {
    const onKey = (ev: KeyboardEvent) => ev.key === "Escape" && !record.isPending && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [record.isPending, onClose]);

  const submit = async () => {
    if (!valid || record.isPending || !officerId) return;
    setError(null);
    try {
      await record.mutateAsync({
        officer_id: officerId,
        tank_id: tank.tank_id,
        ...(bySounding ? { sounding_cm: num } : { rob_m3: num }),
        reason,
        ...(note.trim() ? { note: note.trim() } : {}),
      });
      onClose();
    } catch (e) {
      setError(
        e instanceof SignRefused
          ? e.message
          : e instanceof ShipServerUnreachable
            ? "Ship server unreachable. Nothing was recorded."
            : "Recording failed. Nothing was recorded.",
      );
    }
  };

  const field = `${fieldBase} px-4 text-base`;
  return (
    <ModalFrame labelledBy="sound-title">
      <h2 id="sound-title" className="text-lg font-semibold text-ink">
        Sound {tank.name}
      </h2>
      <p className="text-sm text-muted">
        Capacity {m3(tank.capacity_m3)}
        {tank.latest ? ` · last ${m3(tank.latest.rob_m3)}` : ""}
      </p>
      <label className="flex flex-col gap-1 text-label uppercase text-muted">
        {bySounding ? "Sounding (cm); the volume comes from the tank table" : "Volume (m³)"}
        <input
          autoFocus
          inputMode="decimal"
          value={value}
          onChange={(e) => setValue(e.target.value)}
          className={`${field} num`}
        />
      </label>
      <label className="flex flex-col gap-1 text-label uppercase text-muted">
        Reason
        <select value={reason} onChange={(e) => setReason(e.target.value as SoundingReason)} className={field}>
          {(Object.keys(REASON_LABEL) as SoundingReason[]).map((r) => (
            <option key={r} value={r}>
              {REASON_LABEL[r]}
            </option>
          ))}
        </select>
      </label>
      <label className="flex flex-col gap-1 text-label uppercase text-muted">
        Recorded by
        <select value={officerId ?? ""} onChange={(e) => setOfficerId(e.target.value || null)} className={field}>
          <option value="">Choose officer</option>
          {(crew.data ?? [])
            .filter((m) => m.active && maySound(m, tank.product))
            .map((m) => (
              <option key={m.user_id} value={m.user_id}>
                {m.name}
              </option>
            ))}
        </select>
      </label>
      <label className="flex flex-col gap-1 text-label uppercase text-muted">
        Note (optional)
        <input value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} className={field} />
      </label>
      {error && (
        <p role="alert" className="rounded border border-alarm/40 bg-alarm/10 px-3 py-2 text-sm text-alarm">
          {error}
        </p>
      )}
      <div className="flex gap-3">
        <button type="button" onClick={onClose} disabled={record.isPending} className={`${buttonSecondary} flex-1`}>
          Cancel
        </button>
        <button type="button" onClick={submit} disabled={!valid || record.isPending} className={`${buttonPrimary} flex-1`}>
          Record
        </button>
      </div>
    </ModalFrame>
  );
}

/**
 * Tank ROB: fuel, fresh water and ballast tanks with the latest sounding, the change since the reading before,
 * and the ship server's alerts. The figures are what an officer recorded; nothing here is a sensor value.
 */
export function TankRobView() {
  const now = useNow();
  const q = useTankRob();
  const offset = useBridgeStatus().data?.vessel.ship_time_offset_min ?? 0;
  const [sounding, setSounding] = useState<string | null>(null);
  const data = q.data;
  const target = data?.tanks.find((t) => t.tank_id === sounding) ?? null;
  const groups = PRODUCT_ORDER.map((p) => ({ product: p, tanks: data?.tanks.filter((t) => t.product === p) ?? [] })).filter(
    (g) => g.tanks.length > 0,
  );

  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <PageTitle icon={<TankIcon />} sub="Remaining on board by tank, from the last sounding. Levels are not read from sensors.">
          Tanks
        </PageTitle>
        {data && data.alerts.some((a) => a.severity === "critical") && <Tag tone="alarm">Critical</Tag>}
      </div>

      {bridgeApi.isDemo && (
        <p className="rounded border border-caution/40 bg-caution/10 px-3 py-2 text-sm text-caution">
          Demo figures. Nothing here was sounded and nothing can be recorded.
        </p>
      )}
      {q.isError && data && (
        <p role="status" className="rounded border border-caution/40 bg-caution/10 px-3 py-2 text-sm text-caution">
          {`Ship server unreachable. Showing the readings from ${formatAge(q.dataUpdatedAt, now)} ago. Soundings cannot be recorded now.`}
        </p>
      )}
      {q.isError && !data && (
        <StateBlock kind="offline" title="Unable to retrieve tank readings." detail="Ship server unreachable. Nothing cached yet." onRetry={() => void q.refetch()} />
      )}
      {q.isPending && !q.isError && <StateBlock kind="loading" title="Loading tank readings…" />}

      {data && data.alerts.length > 0 && (
        <ul aria-label="Alerts" className="flex flex-col gap-2">
          {data.alerts.map((a, i) => (
            <li
              key={`${a.code}-${a.tank_id ?? a.product}-${i}`}
              role={a.severity === "critical" ? "alert" : undefined}
              className={`rounded border border-l-4 px-3 py-2 text-sm ${a.severity === "critical" ? "border-alarm/50 border-l-alarm bg-alarm/10 text-alarm" : "border-caution/50 border-l-caution bg-caution/10 text-caution"}`}
            >
              {a.message}
            </li>
          ))}
        </ul>
      )}

      {data && data.tanks.length === 0 && (
        <Card className="p-5 text-sm text-muted">No tanks are set up on the ship server (PELORUS_ROB_TANKS).</Card>
      )}

      {data && data.products.length > 0 && (
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
          {data.products.map((p) => (
            <Card key={p.product} className={`flex flex-col gap-1 border-l-4 p-4 ${LEVEL[p.level].stripe}`}>
              <span className="text-label uppercase text-muted">{PRODUCT_LABEL[p.product]} total</span>
              <span className="num text-xl">{m3(p.rob_m3)}</span>
              <span className="num text-xs text-muted">
                {p.rob_t !== null ? `${p.rob_t.toFixed(1)} t · ` : ""}of {m3(p.capacity_m3)}
                {p.tanks_without_reading > 0 ? ` · ${p.tanks_without_reading} not sounded` : ""}
              </span>
              <Tag tone={LEVEL[p.level].tone}>{LEVEL[p.level].label}</Tag>
            </Card>
          ))}
        </div>
      )}

      {groups.map((g) => (
        <section key={g.product} aria-label={PRODUCT_LABEL[g.product]} className="flex flex-col gap-2">
          <h2 className="text-label uppercase text-muted">{PRODUCT_LABEL[g.product]}</h2>
          <Card>
            <ul className="divide-y divide-line">
              {g.tanks.map((t) => (
                <li key={t.tank_id} className={`grid grid-cols-1 items-center gap-3 border-l-4 px-5 py-4 md:grid-cols-[1.4fr_1.6fr_1.2fr_1fr_auto] ${LEVEL[t.level].stripe}`}>
                  <div className="flex flex-col">
                    <span className="font-medium text-ink">{t.name}</span>
                    <span className="num text-xs text-muted">cap. {m3(t.capacity_m3)}</span>
                  </div>
                  <div className="flex flex-col gap-1">
                    <div
                      role="img"
                      aria-label={t.fill_percent === null ? "No reading" : `${t.fill_percent}% full`}
                      className="h-3 w-full overflow-hidden rounded-sm border border-line-strong bg-field"
                    >
                      <div className={`h-full ${LEVEL[t.level].bar}`} style={{ width: `${Math.min(100, t.fill_percent ?? 0)}%` }} />
                    </div>
                    <span className="num text-sm">
                      {t.latest ? `${m3(t.latest.rob_m3)}${t.latest.rob_t !== null ? ` · ${t.latest.rob_t.toFixed(1)} t` : ""} · ${t.fill_percent}%` : "Not sounded yet"}
                    </span>
                  </div>
                  <div className="text-sm text-muted">
                    {t.latest ? (
                      <>
                        <span className="num">{formatShipDateTime(t.latest.measured_at, offset)}</span>
                        <span className="num block text-xs">{formatAge(t.latest.measured_at, now)} ago</span>
                        <span className="block text-xs">
                          {t.latest.recorded_by_name}
                          {t.latest.sounding_cm !== null ? ` · ${t.latest.sounding_cm} cm` : ""} · {REASON_LABEL[t.latest.reason]}
                        </span>
                      </>
                    ) : (
                      "–"
                    )}
                  </div>
                  <div className="text-sm">
                    <Change tank={t} />
                  </div>
                  <div className="flex items-center gap-3 md:justify-end">
                    <Tag tone={LEVEL[t.level].tone}>{LEVEL[t.level].label}</Tag>
                    <button type="button" onClick={() => setSounding(t.tank_id)} className={`${buttonSecondary} px-4 text-sm`}>
                      Sound
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          </Card>
        </section>
      ))}

      {target && <SoundModal tank={target} onClose={() => setSounding(null)} />}
    </div>
  );
}
