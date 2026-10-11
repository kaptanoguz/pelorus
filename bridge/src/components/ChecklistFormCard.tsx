import { useMemo, useState } from "react";
import type { ChecklistRun, ChecklistRunItem } from "../api/types";
import { FlatBar } from "./FlatBar";
import { Tag, buttonPrimary, buttonSecondary, type Tone, fieldBase, fieldClass, fieldSurface } from "./ui";

const MIN_TEXT = 3;

export interface TickPayload {
  note: string;
  answer: string;
}

interface Props {
  run: ChecklistRun;
  /** The run is still in progress: open items can be answered. */
  open: boolean;
  /** An officer is chosen and no request is in flight. */
  canAct: boolean;
  onTick: (item: ChecklistRunItem, payload: TickPayload) => void;
  onNotApplicable: (item: ChecklistRunItem, reason: string) => void;
  onTickMany: (items: ChecklistRunItem[]) => void;
}

const STATUS_TONE: Record<ChecklistRunItem["status"], Tone> = { open: "info", done: "ok", not_applicable: "caution" };
const NO_SECTION = "Items";

/** Plain checks that "all in order" may tick together: no answer, no log line. */
const isBulk = (i: ChecklistRunItem) => i.status === "open" && (i.kind ?? "check") === "check" && !i.is_log_trigger;

function Node({ item, active }: { item: ChecklistRunItem; active: boolean }) {
  const base = "flex h-9 min-w-[2.75rem] shrink-0 items-center justify-center rounded-sm border px-1 font-mono text-sm font-bold";
  if (item.status === "done") return <span aria-hidden="true" className={`${base} border-ok bg-ok text-on-accent`}>✓</span>;
  if (item.status === "not_applicable") return <span aria-hidden="true" className={`${base} border-caution bg-caution text-on-accent`}>–</span>;
  return (
    <span aria-hidden="true" className={`${base} ${active ? "border-accent bg-accent text-on-accent" : "border-line-strong bg-raised text-muted"}`}>
      {item.item_id}
    </span>
  );
}

/** The recorded answer of a ticked item, as a short word or value. */
function Answer({ item }: { item: ChecklistRunItem }) {
  if (item.status === "not_applicable") return <Tag tone="caution">N/A</Tag>;
  if (item.status !== "done") return null;
  const kind = item.kind ?? "check";
  if (kind === "check") return <Tag tone="ok">Yes</Tag>;
  if (kind === "yes_no") return <Tag tone={item.answer === "no" ? "alarm" : "ok"}>{item.answer === "no" ? "No" : "Yes"}</Tag>;
  return (
    <span className="num max-w-[16rem] break-words rounded border border-line-strong bg-raised px-2 py-1 text-sm font-semibold">
      {item.answer}
      {item.unit ? ` ${item.unit}` : ""}
    </span>
  );
}

/**
 * A company form as one big card: the sections of the paper form in its order, each item answered on its own line.
 * A tick is written to the ship server at once (the server holds the run and its audit trail); this component
 * only gathers what the officer types. Rules (answers that fit, log lines, required items) stay on the server.
 */
export function ChecklistFormCard({ run, open, canAct, onTick, onNotApplicable, onTickMany }: Props) {
  const sections = useMemo(() => {
    const out: { title: string; items: ChecklistRunItem[] }[] = [];
    for (const item of run.items) {
      const title = item.section || NO_SECTION;
      const last = out[out.length - 1];
      if (last && last.title === title) last.items.push(item);
      else out.push({ title, items: [item] });
    }
    return out;
  }, [run.items]);

  // Sections that were finished when the card opened start folded; the officer opens or folds any of them.
  const [folded, setFolded] = useState<Set<string>>(
    () => new Set(sections.filter((s) => s.items.every((i) => i.status !== "open")).map((s) => s.title)),
  );
  const [asking, setAsking] = useState<{ id: string; kind: "na" | "result" } | null>(null);
  const [text, setText] = useState("");
  const [values, setValues] = useState<Record<string, string>>({});
  const [remarks, setRemarks] = useState<Record<string, string>>({});
  const [remarkOpen, setRemarkOpen] = useState<Set<string>>(new Set());

  // One step is in focus, as on the stepper checklist: the first open one unless the officer picked another.
  const [picked, setPicked] = useState<string | null>(null);
  const firstOpen = run.items.find((i) => i.status === "open")?.item_id ?? null;
  const pickedStillOpen = picked !== null && run.items.some((i) => i.item_id === picked && i.status === "open");
  const focus = open ? (pickedStillOpen ? picked : firstOpen) : null;

  const total = run.items.length;
  const finished = run.items.filter((i) => i.status !== "open").length;
  const left = run.items.filter((i) => i.required && i.status === "open").length;
  const toggle = (title: string) =>
    setFolded((old) => {
      const next = new Set(old);
      if (!next.delete(title)) next.add(title);
      return next;
    });
  const set = (id: string, v: string) => setValues((old) => ({ ...old, [id]: v }));
  const remarkOf = (id: string) => (remarks[id] ?? "").trim();
  const ask = (id: string, kind: "na" | "result") => {
    setAsking({ id, kind });
    setText("");
  };
  const tick = (item: ChecklistRunItem, answer: string) => {
    onTick(item, { note: remarkOf(item.item_id), answer });
    setAsking(null);
  };

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-col gap-2">
        <div className="flex flex-wrap items-baseline justify-between gap-x-4">
          <span className="num text-5xl font-bold">
            {focus ? `Step ${run.items.findIndex((i) => i.item_id === focus) + 1}` : finished}
            <span className="text-2xl text-muted"> / {total}</span>
          </span>
          <span className="text-sm font-bold uppercase tracking-[0.06em] text-muted">
            {left > 0 ? `${left} required left` : "All required items done"}
          </span>
        </div>
        <FlatBar percent={total ? (finished / total) * 100 : 0} label="Form progress" tone={left === 0 && finished > 0 ? "ok" : "primary"} />
      </div>

      {sections.map((sec) => {
        const done = sec.items.filter((i) => i.status !== "open").length;
        const isFolded = folded.has(sec.title);
        const bulk = sec.items.filter(isBulk);
        const panelId = `sec-${sec.title.replace(/\W+/g, "-").toLowerCase()}`;
        return (
          <section key={sec.title} aria-label={sec.title} className="flex flex-col gap-2">
            <div className="flex flex-wrap items-center gap-3 border-b border-line-strong pb-2">
              <button
                type="button"
                aria-expanded={!isFolded}
                aria-controls={panelId}
                onClick={() => toggle(sec.title)}
                className="flex min-h-touch min-w-0 flex-1 items-center gap-3 text-left"
              >
                <span aria-hidden="true" className="font-mono text-lg font-bold text-accent">{isFolded ? "+" : "−"}</span>
                <span className="text-lg font-bold text-ink">{sec.title}</span>
              </button>
              <span className="num text-sm font-semibold text-muted">
                {done}/{sec.items.length}
              </span>
              {open && bulk.length > 1 && (
                <button
                  type="button"
                  disabled={!canAct}
                  className={`${buttonSecondary} !min-h-[2.75rem] !px-4 !text-sm`}
                  onClick={() => onTickMany(bulk)}
                >
                  All in order ({bulk.length})
                </button>
              )}
            </div>
            {!isFolded && (
              <ol id={panelId} className="flex flex-col gap-2">
                {sec.items.map((item) => {
                  const kind = item.kind ?? "check";
                  const canTick = open && item.status === "open";
                  const value = values[item.item_id] ?? "";
                  const asked = asking?.id === item.item_id ? asking.kind : null;
                  const active = item.item_id === focus;
                  const block =
                    item.status === "done"
                      ? "border-ok/40 border-l-ok bg-surface opacity-70"
                      : item.status === "not_applicable"
                        ? "border-caution/40 border-l-caution bg-surface opacity-80"
                        : active
                          ? "border-accent border-l-accent bg-raised shadow-card"
                          : "border-line border-l-line-strong bg-surface";
                  return (
                    <li key={item.item_id} data-item={item.item_id} className={`flex gap-3 rounded border border-l-8 p-3 ${block}`}>
                      <Node item={item} active={active} />
                      <div className="flex min-w-0 flex-1 flex-col gap-2">
                        <div className="flex flex-wrap items-start justify-between gap-3">
                          <div className="flex min-w-0 flex-1 flex-col gap-0.5">
                            {canTick && !active ? (
                              <button type="button" onClick={() => setPicked(item.item_id)} className="min-h-[2.25rem] text-left font-medium text-muted">
                                {item.text}
                              </button>
                            ) : (
                              <span className={active ? "text-xl font-bold text-ink" : item.status === "done" ? "font-medium text-muted line-through decoration-ok/70" : item.status === "not_applicable" ? "font-medium text-muted line-through decoration-caution/70" : "font-medium text-ink"}>{item.text}</span>
                            )}
                            {item.hint && <span className="text-sm text-muted">{item.hint}</span>}
                            {!item.required && item.status === "open" && <span className="text-label uppercase text-muted">Optional</span>}
                          </div>
                          <Answer item={item} />
                        </div>
                        {item.note && item.status !== "open" && (
                          <span className="text-sm text-muted">
                            {item.status === "not_applicable" ? "Not applicable: " : "Remark: "}
                            {item.note}
                          </span>
                        )}

                        {canTick && (
                          <div className={`flex flex-col gap-2 ${active ? "" : "hidden"}`}>
                            {(kind === "text" || kind === "number") && (
                              <div className="flex flex-wrap items-center gap-2">
                                <input
                                  aria-label={`${item.text}${item.unit ? ` (${item.unit})` : ""}`}
                                  inputMode={kind === "number" ? "decimal" : undefined}
                                  value={value}
                                  disabled={!canAct}
                                  onChange={(ev) => set(item.item_id, ev.target.value)}
                                  className={`${fieldBase} min-w-0 flex-1 px-3 text-base`}
                                />
                                {item.unit && <span className="font-mono text-sm font-bold text-muted">{item.unit}</span>}
                                <button
                                  type="button"
                                  disabled={!canAct || value.trim() === ""}
                                  className={buttonPrimary}
                                  onClick={() => tick(item, value.trim())}
                                >
                                  Save
                                </button>
                              </div>
                            )}
                            {kind === "choice" && (
                              <div role="group" aria-label={item.text} className="flex flex-wrap gap-2">
                                {(item.choices ?? []).map((c) => (
                                  <button key={c} type="button" disabled={!canAct} className={buttonSecondary} onClick={() => tick(item, c)}>
                                    {c}
                                  </button>
                                ))}
                              </div>
                            )}
                            {(kind === "check" || kind === "yes_no") && asked === null && (
                              <div className="flex flex-wrap gap-2">
                                <button
                                  type="button"
                                  disabled={!canAct}
                                  className={buttonPrimary}
                                  onClick={() => (item.is_log_trigger ? ask(item.item_id, "result") : tick(item, kind === "yes_no" ? "yes" : ""))}
                                >
                                  {item.is_log_trigger ? "Done" : "Yes"}
                                </button>
                                {kind === "yes_no" && (
                                  <button type="button" disabled={!canAct} className={buttonSecondary} onClick={() => tick(item, "no")}>
                                    No
                                  </button>
                                )}
                                {!item.is_log_trigger && (
                                  <button type="button" disabled={!canAct} className={buttonSecondary} onClick={() => ask(item.item_id, "na")}>
                                    N/A
                                  </button>
                                )}
                              </div>
                            )}
                            {item.is_log_trigger && asked === null && (
                              <span className="text-sm text-muted">Writes a log line when ticked.</span>
                            )}

                            {asked && (
                              <form
                                className="flex flex-col gap-2 rounded border border-line bg-raised/40 p-3"
                                onSubmit={(ev) => {
                                  ev.preventDefault();
                                  if (text.trim().length < MIN_TEXT) return;
                                  if (asked === "na") onNotApplicable(item, text.trim());
                                  else onTick(item, { note: text.trim(), answer: "" });
                                  setAsking(null);
                                }}
                              >
                                <label htmlFor={`ask-${item.item_id}`} className="text-label uppercase text-muted">
                                  {asked === "na" ? "Reason it does not apply" : "Result (goes in the log line)"}
                                </label>
                                <textarea
                                  id={`ask-${item.item_id}`}
                                  autoFocus
                                  rows={2}
                                  value={text}
                                  onChange={(ev) => setText(ev.target.value)}
                                  className={`${fieldSurface} px-3 py-2 text-base`}
                                />
                                <div className="flex gap-2">
                                  <button type="button" className={buttonSecondary} onClick={() => setAsking(null)}>
                                    Back
                                  </button>
                                  <button type="submit" disabled={!canAct || text.trim().length < MIN_TEXT} className={buttonPrimary}>
                                    {asked === "na" ? "Mark N/A" : "Done"}
                                  </button>
                                </div>
                              </form>
                            )}

                            {!item.is_log_trigger && asked === null && (
                              <>
                                {remarkOpen.has(item.item_id) ? (
                                  <input
                                    aria-label={`Remark for ${item.item_id}`}
                                    placeholder="Remark (kept with the answer)"
                                    value={remarks[item.item_id] ?? ""}
                                    onChange={(ev) => setRemarks((old) => ({ ...old, [item.item_id]: ev.target.value }))}
                                    className={fieldClass}
                                  />
                                ) : (
                                  <button
                                    type="button"
                                    className="self-start text-sm font-medium text-accent underline"
                                    onClick={() => setRemarkOpen((old) => new Set(old).add(item.item_id))}
                                  >
                                    Add remark
                                  </button>
                                )}
                              </>
                            )}
                          </div>
                        )}
                        {item.status !== "open" && !canTick && <span className="sr-only">{item.status}</span>}
                      </div>
                    </li>
                  );
                })}
              </ol>
            )}
          </section>
        );
      })}

      {(run.form_note || run.master_verifies) && (
        <div className="flex flex-col gap-1 rounded border border-line bg-raised/60 p-3 text-sm text-muted">
          {run.form_note && <p>{run.form_note}</p>}
          {run.master_verifies && <p>Verified by the Master: the Master countersigns the deck log page the completion line sits on.</p>}
          <p>A Pelorus form made from the ship's own checklist. It is not an official IMO form.</p>
        </div>
      )}
    </div>
  );
}

export { STATUS_TONE };
