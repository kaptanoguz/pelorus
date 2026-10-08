import { useState } from "react";
import { useSetVoyage, useVoyage } from "../api/queries";
import type { VoyagePort, VoyageStep } from "../api/types";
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
  const [ports, setPorts] = useState<VoyagePort[]>([]);
  const [error, setError] = useState<string | null>(null);

  const edit = (plan: { voyage_no: string | null; ports: VoyagePort[] } | null) => {
    setVoyageNo(plan?.voyage_no ?? "");
    setPorts(plan?.ports.length ? plan.ports.map((p) => ({ ...p })) : [{ name: "", purposes: ["load"] }]);
    setError(null);
    setEditing(true);
  };
  const patch = (i: number, p: Partial<VoyagePort>) => setPorts((old) => old.map((x, j) => (j === i ? { ...x, ...p } : x)));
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
    const clean = ports.map((p) => ({ ...p, name: p.name.trim() })).filter((p) => p.name);
    if (clean.length === 0) return setError("Add at least one port.");
    if (clean.some((p) => p.purposes.length === 0)) return setError("Every port needs at least one purpose.");
    setError(null);
    try {
      await save.mutateAsync({ officer_id: officer.officer_id, voyage_no: voyageNo.trim() || null, ports: clean });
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
            <button type="button" onClick={() => setPorts((old) => [...old, { name: "", purposes: ["discharge"] }])} className={`${buttonSecondary} self-start`}>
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
                <ol className="flex flex-col gap-2">
                  {v.steps.map((s, i) => (
                    <li key={i} className="flex flex-wrap items-center gap-3 rounded-xl border border-line px-4 py-2 text-sm">
                      <span className="font-mono text-muted">{i + 1}</span>
                      <span className="font-medium text-ink">{s.port}</span>
                      <span className="text-muted">{PURPOSES.find((p) => p.value === s.purpose)?.label}</span>
                      {s.direction && <Tag tone={STATUS_TONE[s.status]}>{STATUS_LABEL[s.status]}</Tag>}
                      {v.next === s && <Tag tone="accent">Next</Tag>}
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
