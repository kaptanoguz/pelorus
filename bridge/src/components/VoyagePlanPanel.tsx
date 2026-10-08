import { useState } from "react";
import { useBridgeStatus, useSetVoyage, useVoyage } from "../api/queries";
import type { VoyagePort, VoyageStep } from "../api/types";
import { formatShipDateTime, isoToShipLocal, shipLocalToIso } from "../lib/format";
import { useWatchOfficer } from "../state/useWatchOfficer";
import { CompassIcon } from "./icons";
import { Panel } from "./Panel";
import { Tag, buttonPrimary, buttonSecondary, type Tone } from "./ui";

type Purpose = VoyagePort["purposes"][number];
const PURPOSES: { value: Purpose; label: string }[] = [
  { value: "load", label: "Load" },
  { value: "discharge", label: "Discharge" },
  { value: "bunker", label: "Bunker" },
  { value: "other", label: "Other" },
];
const STATUS_TONE: Record<VoyageStep["status"], Tone> = { done: "ok", in_progress: "caution", pending: "info" };
const STATUS_LABEL: Record<VoyageStep["status"], string> = { done: "Done", in_progress: "In progress", pending: "Planned" };
/** 52.3 -> "2 d 4 h". */
function formatHours(h: number): string {
  const total = Math.round(h);
  return total >= 48 ? `${Math.floor(total / 24)} d ${total % 24} h` : `${total} h`;
}
const INPUT = "min-h-touch w-full rounded-xl border border-line bg-canvas px-3 text-base text-ink";

/**
 * The voyage plan: the ports in order and what is done at each. The manual entry forms use it to offer the
 * next step first (loaded at A with no second loading port: discharge at C). It suggests; it never refuses an entry.
 */
export function VoyagePlanPanel() {
  const query = useVoyage();
  const save = useSetVoyage();
  const officer = useWatchOfficer();
  const [editing, setEditing] = useState(false);
  const [voyageNo, setVoyageNo] = useState("");
  type PortRow = { name: string; purposes: VoyagePort["purposes"]; eta: string; etd: string };
  const [ports, setPorts] = useState<PortRow[]>([]);
  const [error, setError] = useState<string | null>(null);
  const status = useBridgeStatus().data;
  const offset = status?.vessel.ship_time_offset_min ?? 0;
  const sog = status?.nav.status === "captured" ? status.nav.sog_kn : null;
  const [departure, setDeparture] = useState("");
  const [eta, setEta] = useState("");
  const [distance, setDistance] = useState("");

  type Plan = NonNullable<NonNullable<typeof query.data>["plan"]>;
  const edit = (plan: Plan | null) => {
    setDeparture(plan?.departure_at ? isoToShipLocal(plan.departure_at, offset) : "");
    setEta(plan?.eta_at ? isoToShipLocal(plan.eta_at, offset) : "");
    setDistance(plan?.distance_nm != null ? String(plan.distance_nm) : "");
    setVoyageNo(plan?.voyage_no ?? "");
    setPorts(
      plan?.ports.length
        ? plan.ports.map((p) => ({
            name: p.name,
            purposes: [...p.purposes],
            eta: p.eta_at ? isoToShipLocal(p.eta_at, offset) : "",
            etd: p.etd_at ? isoToShipLocal(p.etd_at, offset) : "",
          }))
        : [{ name: "", purposes: ["load"], eta: "", etd: "" }],
    );
    setError(null);
    setEditing(true);
  };
  const patch = (i: number, p: Partial<PortRow>) => setPorts((old) => old.map((x, j) => (j === i ? { ...x, ...p } : x)));
  const move = (i: number, d: -1 | 1) =>
    setPorts((old) => {
      const j = i + d;
      if (j < 0 || j >= old.length) return old;
      const next = [...old];
      [next[i], next[j]] = [next[j]!, next[i]!];
      return next;
    });

  const submit = async () => {
    if (!officer) return setError("Choose the officer on watch first (account button, top right).");
    const rows = ports.map((p) => ({ ...p, name: p.name.trim() })).filter((p) => p.name);
    if (rows.length === 0) return setError("Add at least one port.");
    if (rows.some((p) => p.purposes.length === 0)) return setError("Every port needs at least one purpose.");
    const clean: VoyagePort[] = [];
    let prevDeparts: string | null = null;
    let prevName = "";
    for (const p of rows) {
      const arr = p.eta ? shipLocalToIso(p.eta, offset) : null;
      const dep = p.etd ? shipLocalToIso(p.etd, offset) : null;
      if (p.eta && !arr) return setError(`${p.name}: enter the ETA as a date and time.`);
      if (p.etd && !dep) return setError(`${p.name}: enter the departure as a date and time.`);
      if (arr && dep && dep < arr) return setError(`${p.name}: the departure is before the ETA.`);
      if (arr && prevDeparts && arr < prevDeparts) return setError(`${p.name}: the ETA is before the departure from ${prevName}.`);
      clean.push({ name: p.name, purposes: p.purposes, eta_at: arr, etd_at: dep });
      if (dep) {
        prevDeparts = dep;
        prevName = p.name;
      }
    }
    const dep = departure ? shipLocalToIso(departure, offset) : null;
    const arr = eta ? shipLocalToIso(eta, offset) : null;
    const nm = distance.trim() === "" ? null : Number(distance.replace(",", "."));
    if (departure && !dep) return setError("Departure: enter a date and time.");
    if (eta && !arr) return setError("ETA: enter a date and time.");
    if (dep && arr && arr < dep) return setError("The ETA is before the departure.");
    if (nm !== null && (!Number.isFinite(nm) || nm < 0 || nm > 30000)) return setError("Distance: enter nautical miles, 0 to 30000.");
    setError(null);
    try {
      await save.mutateAsync({ officer_id: officer.officer_id, voyage_no: voyageNo.trim() || null, ports: clean, departure_at: dep, eta_at: arr, distance_nm: nm });
      setEditing(false);
    } catch (e) {
      setError((e as Error).message);
    }
  };

  return (
    <Panel
      title="Voyage plan"
      icon={<CompassIcon />}
      query={query}
      footnote="Ports in order, with what is done at each. The cargo form offers the next planned step first; a call that is not in the plan can still be entered."
    >
      {(v) =>
        editing ? (
          <form
            aria-label="Voyage plan"
            className="flex flex-col gap-4 px-2"
            onSubmit={(ev) => {
              ev.preventDefault();
              void submit();
            }}
          >
            <label className="flex flex-col gap-1 text-xs font-medium uppercase tracking-[0.06em] text-muted">
              Voyage no.
              <input value={voyageNo} onChange={(ev) => setVoyageNo(ev.target.value)} maxLength={40} className={INPUT} />
            </label>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <label className="flex flex-col gap-1 text-xs font-medium uppercase tracking-[0.06em] text-muted">
                Departure (ship's time)
                <input type="datetime-local" value={departure} onChange={(ev) => setDeparture(ev.target.value)} className={INPUT} />
              </label>
              <label className="flex flex-col gap-1 text-xs font-medium uppercase tracking-[0.06em] text-muted">
                ETA (ship's time)
                <input type="datetime-local" value={eta} onChange={(ev) => setEta(ev.target.value)} className={INPUT} />
              </label>
              <label className="flex flex-col gap-1 text-xs font-medium uppercase tracking-[0.06em] text-muted">
                Distance (nm)
                <input inputMode="decimal" value={distance} onChange={(ev) => setDistance(ev.target.value)} className={`${INPUT} font-mono`} />
              </label>
            </div>
            <p className="text-xs text-muted">
              Times are ship's time ({formatShipDateTime(Date.now(), offset).slice(-8)} now). The ETA is typed in; nothing is calculated for you.
              {sog != null && sog > 0.5 && Number(distance.replace(",", ".")) > 0 && (
                <> At the present {sog.toFixed(1)} kn the distance takes about {formatHours(Number(distance.replace(",", ".")) / sog)}. A hint only.</>
              )}
            </p>
            {ports.map((p, i) => (
              <div key={i} className="flex flex-col gap-2 rounded-xl border border-line p-3">
                <div className="flex gap-2">
                  <input
                    aria-label={`Port ${i + 1}`}
                    placeholder={`Port ${i + 1}`}
                    value={p.name}
                    maxLength={120}
                    onChange={(ev) => patch(i, { name: ev.target.value })}
                    className={INPUT}
                  />
                  <button type="button" aria-label="Move up" onClick={() => move(i, -1)} className={`${buttonSecondary} px-3`}>
                    ↑
                  </button>
                  <button type="button" aria-label="Move down" onClick={() => move(i, 1)} className={`${buttonSecondary} px-3`}>
                    ↓
                  </button>
                  <button
                    type="button"
                    aria-label="Remove port"
                    onClick={() => setPorts((old) => old.filter((_, j) => j !== i))}
                    className={`${buttonSecondary} px-3`}
                  >
                    ✕
                  </button>
                </div>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  <label className="flex flex-col gap-1 text-xs font-medium uppercase tracking-[0.06em] text-muted">
                    ETA (arrival)
                    <input aria-label={`ETA at port ${i + 1}`} type="datetime-local" value={p.eta} onChange={(ev) => patch(i, { eta: ev.target.value })} className={INPUT} />
                  </label>
                  <label className="flex flex-col gap-1 text-xs font-medium uppercase tracking-[0.06em] text-muted">
                    Departure
                    <input aria-label={`Departure from port ${i + 1}`} type="datetime-local" value={p.etd} onChange={(ev) => patch(i, { etd: ev.target.value })} className={INPUT} />
                  </label>
                </div>
                <div role="group" aria-label={`Purpose at port ${i + 1}`} className="flex flex-wrap gap-2">
                  {PURPOSES.map((x) => {
                    const on = p.purposes.includes(x.value);
                    return (
                      <button
                        key={x.value}
                        type="button"
                        aria-pressed={on}
                        onClick={() => patch(i, { purposes: on ? p.purposes.filter((y) => y !== x.value) : [...p.purposes, x.value] })}
                        className={`min-h-touch rounded-xl border px-4 text-sm ${on ? "border-accent bg-accent/15 text-accent" : "border-line bg-raised text-ink"}`}
                      >
                        {x.label}
                      </button>
                    );
                  })}
                </div>
              </div>
            ))}
            <button type="button" onClick={() => setPorts((old) => [...old, { name: "", purposes: ["discharge"], eta: "", etd: "" }])} className={`${buttonSecondary} self-start`}>
              Add port
            </button>
            {error && (
              <p role="alert" className="rounded-lg bg-alarm/10 px-3 py-2 text-sm text-alarm">
                {error}
              </p>
            )}
            <div className="flex justify-end gap-3">
              <button type="button" onClick={() => setEditing(false)} className={buttonSecondary}>
                Cancel
              </button>
              <button type="submit" disabled={save.isPending} className={buttonPrimary}>
                Save plan
              </button>
            </div>
          </form>
        ) : (
          <div className="flex flex-col gap-3 px-2">
            {v.plan ? (
              <>
                <p className="text-sm text-muted">
                  {v.plan.voyage_no ? `Voyage ${v.plan.voyage_no} · ` : ""}set by {v.plan.planned_by_name}
                </p>
                <dl className="grid grid-cols-1 gap-2 text-sm sm:grid-cols-3">
                  {(
                    [
                      ["Departure", v.plan.departure_at ? formatShipDateTime(v.plan.departure_at, offset) : "not entered"],
                      ["ETA", v.plan.eta_at ? formatShipDateTime(v.plan.eta_at, offset) : "not entered"],
                      ["Distance", v.plan.distance_nm != null ? `${v.plan.distance_nm} nm` : "not entered"],
                    ] as const
                  ).map(([k, val]) => (
                    <div key={k} className="flex flex-col">
                      <dt className="text-xs uppercase tracking-[0.06em] text-muted">{k}</dt>
                      <dd className="font-mono text-ink">{val}</dd>
                    </div>
                  ))}
                </dl>
                <ol className="flex flex-col gap-2">
                  {v.steps.map((s, i) => (
                    <li key={i} className="flex flex-wrap items-center gap-3 rounded-xl border border-line px-4 py-2 text-sm">
                      <span className="font-mono text-muted">{i + 1}</span>
                      <span className="font-medium text-ink">{s.port}</span>
                      <span className="text-muted">{PURPOSES.find((p) => p.value === s.purpose)?.label}</span>
                      {s.direction && <Tag tone={STATUS_TONE[s.status]}>{STATUS_LABEL[s.status]}</Tag>}
                      {v.next === s && <Tag tone="accent">Next</Tag>}
                      {(s.eta_at || s.etd_at) && (
                        <span className="ml-auto font-mono text-xs text-muted">
                          {s.eta_at && `ETA ${formatShipDateTime(s.eta_at, offset)}`}
                          {s.eta_at && s.etd_at && " · "}
                          {s.etd_at && `Dep ${formatShipDateTime(s.etd_at, offset)}`}
                        </span>
                      )}
                    </li>
                  ))}
                </ol>
              </>
            ) : (
              <p className="text-sm text-muted">No voyage plan yet.</p>
            )}
            <button type="button" onClick={() => edit(v.plan)} className={`${buttonPrimary} self-start`}>
              {v.plan ? "Edit plan" : "Set voyage plan"}
            </button>
          </div>
        )
      }
    </Panel>
  );
}
