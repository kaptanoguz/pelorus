// Engine telemetry: running hours, fuel, sensors and tanks as large, quiet numbers with hairline bars. Every figure
// comes from the engine log, the tank soundings or the NMEA feed (GET /v1/statusboard, GET /v1/status); a figure
// nobody entered is shown as "No data", never estimated, and a log line that is still a draft says "Draft".

import { useState, type ReactNode } from "react";
import { useBridgeStatus, useLogCodes, useStatusboard } from "../api/queries";
import type { EngineHours, FuelProduct, NmeaSnapshot, RobLevel, TankLevel, TankProduct } from "../api/types";
import { formatAge, formatClock } from "../lib/format";
import { useNow } from "../lib/useNow";
import { useViewStore } from "../state/viewStore";
import { EntryForm } from "./DynamicLogEntryForm";
import { EngineIcon } from "./icons";
import { LiveCarbonWallet } from "./LiveCarbonWallet";
import { FlatBar, type BarTone } from "./FlatBar";
import { ModalFrame, PageTitle, StateBlock, Tag, buttonSecondary, type Tone } from "./ui";

const PRODUCT_LABEL: Record<TankProduct, string> = {
  hfo: "HFO",
  mdo: "MDO",
  diesel_oil: "Diesel oil",
  fresh_water: "Fresh water",
  ballast: "Ballast",
};
const PRODUCT_ORDER: TankProduct[] = ["hfo", "mdo", "diesel_oil", "fresh_water", "ballast"];
// Levels come from the ship server (ok / low / critical / unknown); normal is green, low amber, critical red.
const LEVEL_TONE: Record<RobLevel, BarTone> = { ok: "ok", low: "caution", critical: "alarm", unknown: "primary" };
const ENTRY_STATE: Record<EngineHours["entry_state"], { tone: Tone; label: string }> = {
  signed: { tone: "ok", label: "Signed" },
  approved: { tone: "info", label: "Approved" },
  amended: { tone: "info", label: "Amended" },
  pending: { tone: "caution", label: "Draft" },
};

const n1 = (v: number) => v.toLocaleString("en-GB", { minimumFractionDigits: 1, maximumFractionDigits: 1 });

/** The one look every block shares: solid panel, hard border, no transparency. */
function Block({ title, children, note }: { title: string; children: ReactNode; note?: ReactNode }) {
  return (
    <section aria-label={title} className="flex min-w-0 flex-col gap-4 rounded-lg border border-line bg-surface p-5 shadow-card sm:p-6">
      <h2 className="text-label uppercase text-ink">{title}</h2>
      {children}
      {note && <p className="text-xs text-muted">{note}</p>}
    </section>
  );
}

/** A figure in large bold type, its label small above and its context small below. */
function Figure({ label, value, unit, sub, tag, dataKey }: { label: string; value: ReactNode; unit?: string; sub?: ReactNode; tag?: ReactNode; dataKey?: string }) {
  return (
    <li className="flex min-w-0 flex-col gap-1" data-figure={dataKey}>
      <div className="flex items-center justify-between gap-2">
        <span className="truncate text-label uppercase text-muted">{label}</span>
        {tag}
      </div>
      <span className="num text-6xl font-bold leading-none tracking-tighter">
        {value}
        {unit && <span className="ml-1.5 text-base font-normal tracking-normal text-muted">{unit}</span>}
      </span>
      {sub && <span className="text-xs text-muted">{sub}</span>}
    </li>
  );
}

export function EngineTelemetry() {
  const query = useStatusboard();
  const status = useBridgeStatus();
  const setView = useViewStore((s) => s.setView);
  const now = useNow();
  const offset = status.data?.vessel.ship_time_offset_min ?? 0;
  const [logging, setLogging] = useState(false);
  const d = query.data;
  return (
    <div className="flex flex-col gap-5">
            <PageTitle icon={<EngineIcon />} sub="Hours, fuel, sensors and tanks. Figures come from the engine log, the tank soundings and the sensors; nothing is estimated.">
        Engine telemetry
      </PageTitle>
      {logging && <HoursModal onClose={() => setLogging(false)} />}
      {query.isPending && <StateBlock kind="loading" title="Reading the engine telemetry…" />}
      {query.isError && !d && <StateBlock kind="offline" title="Ship server unreachable. No telemetry now." onRetry={() => void query.refetch()} />}
      {d && d.alerts.length > 0 && (
        <ul className="flex flex-col gap-1.5" aria-label="Tank alerts">
          {d.alerts.map((a) => (
            <li key={a} className="rounded border border-caution/50 border-l-8 border-l-caution bg-caution/10 px-4 py-2 text-sm font-semibold text-ink">
              {a}
            </li>
          ))}
        </ul>
      )}
      <LiveCarbonWallet />
      {d && (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <div className="lg:col-span-7">
            <Block title="Running hours" note="From the engine log's main and auxiliary engine lines. Hours are typed in; they are not read from the engine.">
              {d.running_hours.length === 0 ? (
                <StateBlock kind="nodata" title="No running hours in the engine log yet." detail="Log the main engine or an auxiliary engine counter to start the board." />
              ) : (
                <ul className="grid grid-cols-1 gap-x-8 gap-y-6 sm:grid-cols-2">
                  {d.running_hours.map((h) => (
                    <HoursFigure key={h.unit} h={h} now={now} offset={offset} />
                  ))}
                </ul>
              )}
              <button type="button" onClick={() => setLogging(true)} className={`${buttonSecondary} w-fit`}>
                Log hours
              </button>
            </Block>
          </div>
          <div className="lg:col-span-5">
            <Block title="Fuel, per 24 h" note="Between the last two daily soundings of each fuel tank. After bunkering or a transfer the difference is not consumption, so those tanks are left out.">
              {d.fuel.length === 0 ? (
                <StateBlock kind="nodata" title="No consumption figure yet." detail="Needs two daily soundings of a fuel tank, the last one not after bunkering or a transfer." />
              ) : (
                <ul className="grid grid-cols-1 gap-x-8 gap-y-6 sm:grid-cols-2 lg:grid-cols-1 xl:grid-cols-2">
                  {d.fuel.map((f) => (
                    <FuelFigure key={f.product} f={f} />
                  ))}
                </ul>
              )}
              {d.fuel_note && <p className="text-xs text-muted">{d.fuel_note}</p>}
            </Block>
          </div>
          <div className="lg:col-span-12">
            <Block title="Sensors" note="From the NMEA feed, shown only while it is current. A sensor is never the official record.">
              <Sensors nav={status.data?.nav} />
            </Block>
          </div>
          <div className="lg:col-span-12">
            <Block title="Tanks">
              {d.tanks.length === 0 ? (
                <StateBlock kind="nodata" title="No tanks are set up on this ship server." detail="The tank list comes from the ROB tank file (PELORUS_ROB_TANKS)." />
              ) : (
                <div className="flex flex-col gap-6">
                  {PRODUCT_ORDER.filter((p) => d.tanks.some((t) => t.product === p)).map((p) => (
                    <section key={p} aria-label={PRODUCT_LABEL[p]} className="flex flex-col gap-3">
                      <h3 className="text-label uppercase text-muted">{PRODUCT_LABEL[p]}</h3>
                      <ul className="grid grid-cols-1 gap-x-8 gap-y-6 sm:grid-cols-2 xl:grid-cols-4">
                        {d.tanks.filter((t) => t.product === p).map((t) => (
                          <TankFigure key={t.tank_id} t={t} />
                        ))}
                      </ul>
                    </section>
                  ))}
                  <button type="button" onClick={() => setView("tanks")} className={`${buttonSecondary} w-fit`}>
                    Record a sounding
                  </button>
                </div>
              )}
            </Block>
          </div>
          <p className="num text-xs text-muted lg:col-span-12">
            Updated {formatClock(new Date(d.generated_at), offset).slice(0, 5)} LT · {formatAge(d.generated_at, now)} ago
          </p>
        </div>
      )}
    </div>
  );
}

function HoursFigure({ h, now, offset }: { h: EngineHours; now: Date; offset: number }) {
  const st = ENTRY_STATE[h.entry_state];
  return (
    <Figure
      dataKey={h.unit}
      label={h.unit}
      value={n1(h.hours)}
      unit="h"
      tag={<Tag tone={st.tone}>{st.label}</Tag>}
      sub={
        <>
          <span className="block">
            {h.per_24h !== null ? `${h.per_24h >= 0 ? "+" : ""}${n1(h.per_24h)} h per 24 h` : "No earlier reading to compare"}
            {h.delta_h !== null && h.over_h !== null ? ` (${n1(h.delta_h)} h in ${n1(h.over_h)} h)` : ""}
          </span>
          <span className="num block text-muted">
            Read {formatClock(new Date(h.recorded_at), offset).slice(0, 5)} LT · {formatAge(h.recorded_at, now)} ago
          </span>
        </>
      }
    />
  );
}

function FuelFigure({ f }: { f: FuelProduct }) {
  return (
    <Figure
      dataKey={f.product}
      label={PRODUCT_LABEL[f.product]}
      value={n1(f.per_24h_m3)}
      unit="m³"
      sub={
        <>
          <span className="num block text-muted">{f.per_24h_t !== null ? `${n1(f.per_24h_t)} t per 24 h` : "tonnes: density missing"}</span>
          {f.tanks.map((t) => (
            <span key={t.tank_id} className="flex justify-between gap-2">
              <span className="truncate">{t.name}</span>
              <span className="num shrink-0 text-muted">
                {n1(t.consumed_m3)} m³ in {n1(t.since_hours)} h
              </span>
            </span>
          ))}
        </>
      }
    />
  );
}

function TankFigure({ t }: { t: TankLevel }) {
  const pct = t.fill_percent;
  return (
    <li className="flex min-w-0 flex-col gap-2" data-tank={t.tank_id}>
      <div className="flex items-center justify-between gap-2">
        <span className="truncate text-sm text-ink">{t.name}</span>
        {t.level !== "ok" && t.level !== "unknown" && <Tag tone={t.level === "critical" ? "alarm" : "caution"}>{t.level}</Tag>}
      </div>
      {pct === null || t.rob_m3 === null ? (
        <span className="text-sm text-muted">No data: not sounded yet</span>
      ) : (
        <>
          <span className="num text-6xl font-bold leading-none tracking-tighter">
            {n1(pct)}
            <span className="ml-1 text-base font-normal tracking-normal text-muted">%</span>
          </span>
          <FlatBar percent={pct} label={`${t.name} fill`} tone={LEVEL_TONE[t.level]} />
          <span className="num text-xs text-muted">
            {n1(t.rob_m3)} of {n1(t.capacity_m3)} m³{t.age_hours !== null ? ` · sounded ${t.age_hours < 1 ? "just now" : `${Math.round(t.age_hours)} h ago`}` : ""}
          </span>
        </>
      )}
    </li>
  );
}

/** Speed, heading, wind and depth from the current NMEA snapshot; "No data" with the reason when the feed is not current. */
function Sensors({ nav }: { nav: NmeaSnapshot | undefined }) {
  if (!nav || nav.status !== "captured") {
    return <StateBlock kind="nodata" title="No sensor data." detail={nav?.reason ?? "No data from the ship server yet."} />;
  }
  const rows: { key: string; label: string; value: number | null | undefined; unit: string; digits: number; sub?: string }[] = [
    { key: "sog", label: "Speed over ground", value: nav.sog_kn, unit: "kn", digits: 1 },
    { key: "hdg", label: "Heading", value: nav.heading_deg, unit: "°", digits: 1 },
    { key: "wind", label: "Wind speed", value: nav.wind_speed_kn, unit: "kn", digits: 1, sub: nav.wind_dir_true_deg != null ? `from ${Math.round(nav.wind_dir_true_deg)}° true` : undefined },
    { key: "depth", label: "Depth", value: nav.depth_m, unit: "m", digits: 1 },
  ];
  return (
    <ul className="grid grid-cols-2 gap-x-8 gap-y-6 lg:grid-cols-4">
      {rows.map((r) => (
        <Figure
          key={r.key}
          dataKey={r.key}
          label={r.label}
          value={r.value == null ? <span className="text-3xl font-semibold tracking-normal text-muted">No data</span> : r.value.toFixed(r.digits)}
          unit={r.value == null ? undefined : r.unit}
          sub={r.sub ?? (r.value == null ? "Not in the feed" : nav.feed ? `Source ${nav.feed.split("://")[0]}` : undefined)}
        />
      ))}
    </ul>
  );
}

/** Opens a PENDING engine log line for the counter: main engine or an auxiliary engine. */
function HoursModal({ onClose }: { onClose: () => void }) {
  const codes = useLogCodes("engine");
  return (
    <ModalFrame labelledBy="hours-title" wide>
      <h2 id="hours-title" className="text-sm font-semibold uppercase tracking-[0.06em] text-accent">
        Log running hours
      </h2>
      {codes.isPending && <p className="text-sm text-muted">Loading…</p>}
      {codes.isError && (
        <p role="alert" className="text-sm font-medium text-alarm">
          Ship server unreachable. The form cannot be opened now.
        </p>
      )}
      {codes.data && (
        <EntryForm
          book="engine"
          codes={codes.data.filter((c) => c.entry_code === "ME_OPS" || c.entry_code === "AE_OPS")}
          initialCode="ME_OPS"
          onCancel={onClose}
          onOpened={onClose}
        />
      )}
    </ModalFrame>
  );
}
