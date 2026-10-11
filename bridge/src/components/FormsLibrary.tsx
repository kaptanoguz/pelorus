import { useEffect, useState } from "react";
import { useAssignedChecklists, useHub } from "../api/queries";
import type { AssignedChecklist, ChecklistScope } from "../api/types";
import { useFormRequest } from "../state/formStore";
import { useWatchOfficer } from "../state/useWatchOfficer";
import { ChecklistDialog } from "./ChecklistDialog";
import { ClockIcon } from "./icons";
import { Panel } from "./Panel";
import { TaskCard } from "./panels";
import { SegmentedControl } from "./ui";

type Filter = "all" | Exclude<ChecklistScope, "any">;

const FILTERS: { value: Filter; label: string }[] = [
  { value: "all", label: "All" },
  { value: "sea", label: "At sea" },
  { value: "anchor", label: "At anchor" },
  { value: "port", label: "In port" },
];

/** The order the groups read in: a voyage from sailing to arrival, then the rest. */
const GROUP_ORDER = ["Voyage", "Watch", "Pilotage", "Navigation", "Weather", "Security", "Daily", "Radio", "Safety"];

const groupRank = (g: string) => (GROUP_ORDER.includes(g) ? GROUP_ORDER.indexOf(g) : GROUP_ORDER.length);

/** What the newest vessel status line says the ship is doing, as a form scope. */
export function scopeOfStatus(status: string | null | undefined): Filter | null {
  if (status === "At sea") return "sea";
  if (status === "At anchor") return "anchor";
  if (status === "Alongside") return "port";
  return null;
}

/**
 * Every bridge form of the ship as a card, in groups, with a filter for what the ship is doing. The filter starts
 * on the vessel status line of the deck log; "All" shows every form. A form that fits any time is in every filter.
 */
export function FormsLibrary() {
  const query = useAssignedChecklists();
  const hub = useHub();
  const officer = useWatchOfficer();
  const [picked, setPicked] = useState<Filter | null>(null);
  const [open, setOpen] = useState<AssignedChecklist | null>(null);
  const requested = useFormRequest((s) => s.templateId);
  const clearRequest = useFormRequest((s) => s.clear);
  const filter: Filter = picked ?? scopeOfStatus(hub.data?.status) ?? "all";

  // Another screen asked for one form (the manual entry form points at the form its line cites).
  useEffect(() => {
    if (!requested || !query.data) return;
    const wanted = query.data.find((c) => c.template_id === requested);
    if (wanted) setOpen(wanted);
    clearRequest();
  }, [requested, query.data, clearRequest]);

  return (
    <>
      <Panel
        title="Bridge forms"
        icon={<ClockIcon />}
        query={query}
        count={(d) => d.length}
        empty="No bridge forms on this ship."
        footnote="Pelorus forms made from the ship's own checklists, not official IMO forms. Completing one writes a pending deck log line; the officer approves and signs it."
      >
        {(lists) => {
          const shown = lists.filter((c) => filter === "all" || c.scope === "any" || c.scope === filter);
          const groups = [...new Set(shown.map((c) => c.category || "Other"))].sort((a, b) => groupRank(a) - groupRank(b) || a.localeCompare(b));
          return (
            <div className="flex flex-col gap-5 px-4 pb-4">
              <SegmentedControl label="Show forms for" options={FILTERS} value={filter} onChange={(v) => setPicked(v)} />
              {groups.map((g) => (
                <section key={g} aria-label={g} className="flex flex-col gap-3">
                  <h3 className="border-b-2 border-line pb-1 text-sm font-bold uppercase tracking-[0.08em] text-muted">{g}</h3>
                  <ul className="grid grid-cols-1 gap-3 xl:grid-cols-2">
                    {shown
                      .filter((c) => (c.category || "Other") === g)
                      .map((c) => (
                        <TaskCard key={c.template_id} c={c} onOpen={setOpen} />
                      ))}
                  </ul>
                </section>
              ))}
              {shown.length === 0 && <p className="text-sm text-muted">No form for this filter.</p>}
            </div>
          );
        }}
      </Panel>
      {open && (
        <ChecklistDialog
          templateId={open.template_id}
          title={open.title}
          runId={open.run?.run_id ?? null}
          officer={officer}
          onClose={() => setOpen(null)}
        />
      )}
    </>
  );
}
