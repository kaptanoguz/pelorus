// The dashboard cards. Approve, reject and sign go to the ship server when
// VITE_SHIP_API_URL is set, and so do the checklists (a card opens ./ChecklistDialog.tsx). Quick actions are
// in ./QuickEventsPanel.tsx.

import { useEffect, useRef, useState, type ReactNode } from "react";
import {
  useApproveEntry,
  useAssignedChecklists,
  useCrew,
  useDismissEntry,
  useSendBackEntry,
  useEntryValidation,
  useOperationalNotes,
  usePendingEntries,
  useRecentActivity,
  useSetSensorField,
} from "../api/queries";
import { useNow } from "../lib/useNow";
import { useViewStore } from "../state/viewStore";
import { useWatchStore } from "../state/watchStore";
import { useWatchOfficer } from "../state/useWatchOfficer";
import { ValidationRejected } from "../api/client";
import type { AssignedChecklist, FieldValue, Officer, QueuedEntry, SourceKind } from "../api/types";
import { formatClock, formatCoordinate, parseCoordinate } from "../lib/format";
import { ChecklistDialog } from "./ChecklistDialog";
import { RejectDialog } from "./RejectDialog";
import { TmsaTagDialog } from "./TmsaTagDialog";
import { CheckIcon, ClockIcon, DocIcon, InboxIcon, ListIcon, XIcon } from "./icons";
import { Panel } from "./Panel";
import { PinSignatureModal, RANK_LABEL } from "./PinSignatureModal";
import { LATE_REASON_MIN, ValidationAlert } from "./ValidationAlert";
import { ModalFrame, ProgressRing, Tag, buttonDanger, buttonPrimary, buttonSecondary, type Tone, fieldBase } from "./ui";

const SOURCE_LABEL: Record<SourceKind, string> = {
  officer: "Officer",
  checklist: "Checklist",
  quick_event: "Quick event",
  nmea0183: "NMEA 0183",
  nmea2000: "NMEA 2000",
  signalk: "Signal K",
  voice_note: "Voice note",
  constant: "Fixed",
};

const DATE_FMT = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
const hhmm = (iso: string) => formatClock(new Date(iso)).slice(0, 5);
const label = (key: string) => key.charAt(0).toUpperCase() + key.slice(1).replace(/_/g, " ");

// --- Watch tasks -------------------------------------------------------------

const PRIORITY_TONE: Record<AssignedChecklist["priority"], Tone> = { high: "alarm", medium: "caution", low: "info" };

/** "DUE IN 35 MIN" / "OVERDUE 2 H" from the checklist's due time; null when it has none. */
export function dueLabel(dueAt: string | null | undefined, now: Date): { text: string; tone: Tone } | null {
  if (!dueAt) return null;
  const min = Math.round((new Date(dueAt).getTime() - now.getTime()) / 60_000);
  const span = (m: number) => (m >= 120 ? `${Math.floor(m / 60)} H` : m >= 60 ? `${Math.floor(m / 60)} H ${m % 60} MIN` : `${m} MIN`);
  if (min < 0) return { text: `Overdue ${span(-min)}`, tone: "alarm" };
  return { text: `Due in ${span(min)}`, tone: min <= 60 ? "caution" : "info" };
}

export function TaskCard({ c, onOpen }: { c: AssignedChecklist; onOpen: (c: AssignedChecklist) => void }) {
  const now = useNow();
  const due = dueLabel(c.due_at, now);
  const done = c.run ? Object.values(c.run.items).filter((s) => s !== "open").length : 0;
  const percent = c.item_count ? (done / c.item_count) * 100 : 0;
  return (
    <li>
      <button
        type="button"
        onClick={() => onOpen(c)}
        aria-label={`${c.run ? "Continue" : "Start"} ${c.title}`}
        className="flex w-full gap-4 rounded-lg border border-line bg-surface p-4 text-left shadow-card transition-colors duration-100 hover:border-line-strong hover:bg-raised/60 focus-visible:shadow-focus focus-visible:outline-none"
      >
        <ProgressRing percent={percent} />
        <div className="flex min-w-0 flex-1 flex-col gap-2">
          <span className="font-semibold text-ink">{c.title}</span>
          <span className="flex flex-wrap gap-2">
            <Tag>{c.category}</Tag>
            <Tag tone={PRIORITY_TONE[c.priority]}>{c.priority}</Tag>
            <Tag tone={c.run ? "accent" : "info"}>{c.run ? "In progress" : "Not started"}</Tag>
            {due && <Tag tone={due.tone}>{due.text}</Tag>}
          </span>
          <span className="text-sm text-muted">{c.description}</span>
          <span className="num flex items-center gap-2 text-sm text-muted">
            <ClockIcon size={16} />
            {c.run ? `${done}/${c.item_count} done` : `${c.item_count} items · not started`}
            {c.due_at && ` · due ${hhmm(c.due_at)} UTC`}
          </span>
        </div>
      </button>
    </li>
  );
}

const HOME_FORMS = 4;

/** The home card: forms under way first, then the high priority ones. The whole set is under Tasks. */
export function TasksPanel() {
  const query = useAssignedChecklists();
  const officer = useWatchOfficer();
  const setView = useViewStore((s) => s.setView);
  const [open, setOpen] = useState<AssignedChecklist | null>(null);
  return (
    <>
      <Panel title="Watch tasks" icon={<ClockIcon />} query={query} count={(d) => d.filter((c) => c.run).length} empty="No bridge forms on this ship.">
        {(lists) => {
          const shown = [...lists]
            .sort((a, b) => Number(!!b.run) - Number(!!a.run) || Number(b.priority === "high") - Number(a.priority === "high"))
            .slice(0, HOME_FORMS);
          return (
            <div className="flex flex-col gap-3">
              <ul className="flex flex-col gap-3">
                {shown.map((c) => (
                  <TaskCard key={c.template_id} c={c} onOpen={setOpen} />
                ))}
              </ul>
              <button type="button" onClick={() => setView("tasks")} className={`${buttonSecondary} w-full`}>
                All bridge forms ({lists.length})
              </button>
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

// --- Pending approvals -------------------------------------------------------

function Row({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div className="grid grid-cols-[8rem_minmax(0,1fr)] items-center gap-3 border-b border-line py-2.5 text-sm last:border-b-0">
      <dt className="text-label uppercase text-muted">{name}</dt>
      <dd className="min-w-0 text-ink">{children}</dd>
    </div>
  );
}

const SENSOR_FIELDS: Record<string, { axis: "lat" | "lon" | null; max: number; hint: string }> = {
  latitude: { axis: "lat", max: 90, hint: "40.9712 or 40 58.27 N" },
  longitude: { axis: "lon", max: 180, hint: "29.0123 or 29 00.74 E" },
  sog: { axis: null, max: 100, hint: "knots" },
  cog: { axis: null, max: 360, hint: "degrees" },
  heading: { axis: null, max: 360, hint: "degrees" },
  // The names the manual entry forms use.
  speed_kn: { axis: null, max: 100, hint: "knots" },
  course_deg: { axis: null, max: 360, hint: "degrees" },
  heading_deg: { axis: null, max: 360, hint: "degrees" },
  depth_m: { axis: null, max: 12000, hint: "metres" },
  wind_dir_true_deg: { axis: null, max: 360, hint: "degrees" },
};
const NMEA_SOURCES: SourceKind[] = ["nmea0183", "nmea2000", "signalk"];

/** Typed text for a navigation field -> the number to send, or an error to show. */
export function parseSensorInput(name: string, text: string): { value: number } | { error: string } {
  const spec = SENSOR_FIELDS[name];
  if (!spec) return { error: "Not a navigation field" };
  if (spec.axis) {
    const v = parseCoordinate(text, spec.axis);
    return v === null ? { error: `Enter ${spec.hint}` } : { value: v };
  }
  const v = Number(text.trim().replace(",", "."));
  return text.trim() !== "" && Number.isFinite(v) && v >= 0 && v <= spec.max ? { value: v } : { error: `Enter a number from 0 to ${spec.max}` };
}

/** `--` of a sensor value on a pending draft: the officer reads the instrument and types the value in. */
function ManualSensorInput({ entry, name, unit, officer }: { entry: QueuedEntry; name: string; unit?: string | null; officer: Officer | null }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const save = useSetSensorField();
  if (!open) {
    return (
      <button
        type="button"
        onClick={() => setOpen(true)}
        title="No value from the NMEA feed. Click to enter it by hand."
        className="rounded border border-dashed border-accent px-3 py-1 font-mono text-accent hover:bg-accent/10"
      >
        --
      </button>
    );
  }
  const submit = async () => {
    const parsed = parseSensorInput(name, text);
    if ("error" in parsed) return setError(parsed.error);
    if (!officer) return setError("Choose the officer on watch first");
    setError(null);
    try {
      await save.mutateAsync({
        entry_id: entry.current.entry_id,
        field: name,
        revision: entry.revision,
        officer_id: officer.officer_id,
        value: parsed.value,
      });
      setOpen(false);
    } catch (e) {
      setError((e as Error).message);
    }
  };
  return (
    <form
      className="flex flex-wrap items-center gap-2"
      onSubmit={(ev) => {
        ev.preventDefault();
        void submit();
      }}
    >
      <input
        autoFocus
        aria-label={`${label(name)} by hand`}
        value={text}
        onChange={(ev) => setText(ev.target.value)}
        placeholder={SENSOR_FIELDS[name]?.hint}
        className={`${fieldBase} w-44 px-3 font-mono`}
      />
      {unit && <span className="text-muted">{unit}</span>}
      <button type="submit" disabled={save.isPending} className={`${buttonPrimary} px-4`}>
        Save
      </button>
      <button type="button" onClick={() => setOpen(false)} className={`${buttonSecondary} px-4`}>
        Cancel
      </button>
      {error && (
        <span role="alert" className="w-full text-sm text-alarm">
          {error}
        </span>
      )}
    </form>
  );
}

function FieldRow({ name, field, entry, officer }: { name: string; field: FieldValue; entry: QueuedEntry; officer: Officer | null }) {
  const manual = entry.status === "pending" && field.value == null && NMEA_SOURCES.includes(field.source) && name in SENSOR_FIELDS;
  // A position is read as degrees and minutes, never as 0.7583333333333333 deg.
  const axis = SENSOR_FIELDS[name]?.axis;
  return (
    <Row name={label(name)}>
      <span className="flex items-center justify-between gap-3">
        {manual ? (
          <ManualSensorInput entry={entry} name={name} unit={field.unit} officer={officer} />
        ) : (
          <span className="num min-w-0 break-words">
            {typeof field.value === "number" && axis ? (
              formatCoordinate(field.value, axis)
            ) : (
              <>
                {String(field.value ?? "—")}
                {field.unit ? ` ${field.unit}` : ""}
              </>
            )}
          </span>
        )}
        <span className="ml-auto shrink-0" title={field.source_ref ?? undefined}>
          <Tag>{SOURCE_LABEL[field.source]}</Tag>
        </span>
      </span>
    </Row>
  );
}

function PendingCard({
  entry,
  officer,
  onSign,
  onReject,
}: {
  entry: QueuedEntry;
  officer: Officer | null;
  onSign: (e: QueuedEntry) => void;
  onReject: (e: QueuedEntry) => void;
}) {
  const approve = useApproveEntry();
  const e = entry.current;
  const pending = entry.status === "pending";
  const ref = e.origin_ref.checklist_template_id
    ? `${e.origin_ref.checklist_template_id}${e.origin_ref.checklist_item_id ? ` / ${e.origin_ref.checklist_item_id}` : ""}`
    : null;

  // The ship server's rule check. A refusal from Approve carries the issues too
  // (the book may have moved on since the check), and those win.
  const validation = useEntryValidation(e.entry_id, entry.revision);
  const [reason, setReason] = useState("");
  const refused = approve.error instanceof ValidationRejected ? approve.error.issues : null;
  const issues = refused ?? validation.data?.issues ?? [];
  const hasErrors = issues.some((i) => i.severity === "error");
  const askReason = pending && issues.some((i) => i.severity === "warning");
  const reasonMissing = askReason && reason.trim().length < LATE_REASON_MIN;
  const blocked = !officer || approve.isPending || validation.isLoading || hasErrors || reasonMissing;

  const approveOnly = () =>
    officer &&
    approve.mutateAsync({
      entryId: e.entry_id,
      revision: entry.revision,
      officerId: officer.officer_id,
      lateEntryReason: askReason ? reason : undefined,
    });

  // Sign: check again first, so a line that broke a rule since the card was drawn never reaches the PIN dialog.
  const signChecked = async () => {
    const fresh = await validation.refetch();
    if (fresh.data?.issues.some((i) => i.severity === "error")) return;
    if (pending) {
      if (fresh.data?.issues.some((i) => i.severity === "warning") && reason.trim().length < LATE_REASON_MIN) return;
      const approved = await approveOnly()?.catch(() => null);
      if (approved) onSign(approved);
    } else {
      onSign(entry);
    }
  };

  return (
    <li className={`flex flex-col gap-4 rounded-lg border border-l-4 border-line bg-surface p-4 shadow-card ${pending ? "border-l-accent" : "border-l-ok"}`}>
      <div className="flex items-start justify-between gap-4">
        <div className="flex flex-col gap-2">
          <span className="text-lg font-semibold text-ink">{e.title}</span>
          <span className="flex flex-wrap gap-2">
            <Tag>{e.book.replace(/_/g, " ")}</Tag>
            <Tag>{e.entry_code}</Tag>
            <Tag tone={pending ? "accent" : "ok"}>{entry.status}</Tag>
          </span>
        </div>
        <span className="num shrink-0 text-right text-sm">
          {formatClock(new Date(e.occurred_at))} Z
          <span className="block font-sans text-xs text-muted">{DATE_FMT.format(new Date(e.occurred_at))}</span>
        </span>
      </div>

      <dl>
        {Object.entries(e.fields).map(([k, f]) => (
          <FieldRow key={k} name={k} field={f} entry={entry} officer={officer} />
        ))}
        {ref && (
          <Row name="Checklist ref">
            <span className="flex items-center gap-2 font-mono text-xs">
              <DocIcon size={16} className="shrink-0 text-muted" />
              <span className="break-all">{ref}</span>
            </span>
          </Row>
        )}
        {e.author_id !== "system" && <Row name="Completed by">{e.author_id}</Row>}
        {e.remarks && <Row name="Remarks">{e.remarks}</Row>}
      </dl>

      {entry.sent_back_reason && (
        <p role="note" className="rounded border border-caution/40 border-l-4 border-l-caution bg-caution/10 px-3 py-2 text-sm text-ink">
          Sent back by {entry.sent_back_by}: {entry.sent_back_reason}
        </p>
      )}
      {!pending && <p className="text-xs text-muted">Approved by {entry.approved_by}. Not locked until signed.</p>}
      <ValidationAlert
        issues={issues}
        reason={reason}
        onReasonChange={setReason}
        askReason={askReason}
        reasonOnRecord={validation.data?.late_entry_reason ?? entry.late_entry_reason}
      />
      {approve.isError && !refused && (
        <p role="alert" className="text-sm font-medium text-alarm">
          Not approved: {approve.error.message}
        </p>
      )}

      <div className="flex flex-wrap justify-end gap-3">
        <button type="button" disabled={!officer} onClick={() => onReject(entry)} className={buttonDanger}>
          Reject
        </button>
        {pending && (
          <>
            <button type="button" disabled={blocked} onClick={() => void approveOnly()} className={buttonSecondary}>
              {approve.isPending ? "Approving…" : "Approve"}
            </button>
          </>
        )}
        <button
          type="button"
          disabled={blocked}
          // Approval is one tap; the signature always goes through the PIN dialog.
          onClick={() => void signChecked()}
          className={`${buttonPrimary} flex items-center gap-2`}
        >
          <CheckIcon size={20} />
          {pending ? "Approve & Sign" : "Sign"}
        </button>
      </div>
    </li>
  );
}

/** Who approves and rejects at this station. The PIN dialog offers them as the signer. */
function WatchOfficerPicker() {
  const crew = useCrew();
  const officerId = useWatchStore((s) => s.officerId);
  const setOfficerId = useWatchStore((s) => s.setOfficerId);
  const active = (crew.data ?? []).filter((m) => m.active);
  return (
    <label className="mb-3 flex flex-wrap items-center gap-3 px-2 text-sm">
      <span className="text-label uppercase text-muted">Officer on watch</span>
      <select
        value={active.some((m) => m.user_id === officerId) ? (officerId ?? "") : ""}
        onChange={(ev) => setOfficerId(ev.target.value || null)}
        disabled={!crew.data}
        className={`${fieldBase} flex-1 px-3`}
      >
        <option value="">{crew.isError ? "Crew list unavailable" : "Choose officer"}</option>
        {active.map((m) => (
          <option key={m.user_id} value={m.user_id}>
            {m.name}, {RANK_LABEL[m.rank]}
          </option>
        ))}
      </select>
    </label>
  );
}

export function PendingQueuePanel() {
  const officer = useWatchOfficer();
  const crew = useCrew();
  // Each officer sees their own lines (the ship server filters); the master sees all. Nobody chosen yet: all.
  const query = usePendingEntries(officer?.officer_id);
  const dismiss = useDismissEntry();
  const sendBack = useSendBackEntry();
  const [signing, setSigning] = useState<QueuedEntry | null>(null);
  const [rejecting, setRejecting] = useState<QueuedEntry | null>(null);

  return (
    <>
      <Panel
        title="Pending approvals"
        icon={<InboxIcon />}
        query={query}
        count={(d) => d.length}
        footnote="A pending line is a draft. Approving puts it in the log; signing with the officer's PIN locks it. Sensor values only fill the draft; the source is shown on every value."
      >
        {(entries) => {
          // Until the crew list has arrived nobody is called unassigned.
          const known = new Set((crew.data ?? entries.map((e) => ({ user_id: e.current.author_id }))).map((m) => m.user_id));
          return (
          <>
            <WatchOfficerPicker />
            {entries.length === 0 ? (
              <p className="px-2 py-3 text-sm text-muted">Nothing waiting.</p>
            ) : (
              <>
                {[
                  { title: "", list: entries.filter((e) => known.has(e.current.author_id)) },
                  { title: "Unassigned", list: entries.filter((e) => !known.has(e.current.author_id)) },
                ].map(
                  (g) =>
                    g.list.length > 0 && (
                      <div key={g.title} className="flex flex-col gap-3">
                        {g.title && <h3 className="px-2 pt-2 text-label uppercase text-muted">{g.title}: no officer on record</h3>}
                        <ul className="flex flex-col gap-3">
                          {g.list.map((entry) => (
                            <PendingCard key={entry.current.entry_id} entry={entry} officer={officer} onSign={setSigning} onReject={setRejecting} />
                          ))}
                        </ul>
                      </div>
                    ),
                )}
              </>
            )}
          </>
          );
        }}
      </Panel>
      {signing && (
        <PinSignatureModal
          entryId={signing.current.entry_id}
          currentRevision={signing.revision}
          entry={signing.current}
          defaultSignerId={officer?.officer_id}
          onClose={() => setSigning(null)}
        />
      )}
      {rejecting && officer && (
        <RejectDialog
          entry={rejecting}
          onClose={() => setRejecting(null)}
          onSendBack={(reason) =>
            sendBack.mutateAsync({ entryId: rejecting.current.entry_id, revision: rejecting.revision, officerId: officer.officer_id, reason })
          }
          onTerminate={(reason) =>
            dismiss.mutateAsync({ entryId: rejecting.current.entry_id, revision: rejecting.revision, officerId: officer.officer_id, reason })
          }
        />
      )}
    </>
  );
}

/**
 * One waiting line in a dialog, opened from the logbook page: the same card as under Pending approvals (type in a
 * missing sensor value, approve, sign with the PIN, reject). It closes itself when the line is signed or dismissed.
 */
export function EntryActionModal({ entryId, onClose }: { entryId: string; onClose: () => void }) {
  const query = usePendingEntries();
  const officer = useWatchOfficer();
  const dismiss = useDismissEntry();
  const sendBack = useSendBackEntry();
  const [signing, setSigning] = useState<QueuedEntry | null>(null);
  const [rejecting, setRejecting] = useState<QueuedEntry | null>(null);
  const entry = query.data?.find((e) => e.current.entry_id === entryId);
  const seen = useRef(false);
  useEffect(() => {
    if (entry) seen.current = true;
    // It was waiting here and now is not: signed or dismissed. Nothing left to do in the dialog.
    else if (seen.current && query.isSuccess && !signing && !rejecting) onClose();
  }, [entry, query.isSuccess, signing, rejecting, onClose]);

  return (
    <>
      <ModalFrame labelledBy="entry-action-title" large>
        <div className="flex items-center justify-between gap-3">
          <h2 id="entry-action-title" className="text-sm font-semibold uppercase tracking-[0.06em] text-ink">
            Entry waiting for approval or signature
          </h2>
          <button type="button" aria-label="Close" onClick={onClose} className="rounded-lg p-2 text-muted hover:text-ink">
            <XIcon size={20} />
          </button>
        </div>
        <WatchOfficerPicker />
        {entry ? (
          <ul>
            <PendingCard entry={entry} officer={officer} onSign={setSigning} onReject={setRejecting} />
          </ul>
        ) : (
          <p className="text-sm text-muted">
            {query.isPending ? "Loading…" : "This line is not waiting here: it is signed, dismissed, or corrected after signing."}
          </p>
        )}
      </ModalFrame>
      {signing && (
        <PinSignatureModal
          entryId={signing.current.entry_id}
          currentRevision={signing.revision}
          entry={signing.current}
          defaultSignerId={officer?.officer_id}
          onClose={() => setSigning(null)}
        />
      )}
      {rejecting && officer && (
        <RejectDialog
          entry={rejecting}
          onClose={() => setRejecting(null)}
          onSendBack={(reason) =>
            sendBack.mutateAsync({ entryId: rejecting.current.entry_id, revision: rejecting.revision, officerId: officer.officer_id, reason })
          }
          onTerminate={(reason) =>
            dismiss.mutateAsync({ entryId: rejecting.current.entry_id, revision: rejecting.revision, officerId: officer.officer_id, reason })
          }
        />
      )}
    </>
  );
}

// --- Recent activity and notes ----------------------------------------------

const DOT_TONE = { ok: "bg-ok", caution: "bg-caution", alarm: "bg-alarm" } as const;

/** Opens the TMSA tag dialog for one feed line or note. */
function TmsaTagButton({ onClick, label }: { onClick: () => void; label: string }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={`Tag as TMSA evidence: ${label}`}
      className="min-h-touch shrink-0 rounded-lg border border-line px-3 text-xs font-medium text-muted hover:text-ink"
    >
      TMSA
    </button>
  );
}

type TagTarget = { kind: "entry" | "order"; id: string; label: string };

export function RecentActivityPanel() {
  const query = useRecentActivity();
  const [tagging, setTagging] = useState<TagTarget | null>(null);
  return (
    <>
    <Panel title="Recent activity" icon={<ListIcon />} query={query} empty="No recent activity.">
      {(items) => (
        <ul className="flex flex-col">
          {items.map((a) => (
            <li key={a.id} className="flex min-h-[2.75rem] items-center gap-4 border-b border-line px-2 last:border-b-0">
              <span className={`h-2.5 w-2.5 shrink-0 rounded-full ${DOT_TONE[a.tone]}`} aria-hidden="true" />
              <span className="num w-12 shrink-0 text-sm">{hhmm(a.at)}</span>
              <span className="min-w-0 flex-1 text-sm text-ink">{a.text}</span>
              <Tag>{a.tag}</Tag>
              {a.target_kind && a.target_id && (
                <TmsaTagButton label={a.text} onClick={() => setTagging({ kind: a.target_kind!, id: a.target_id!, label: a.text })} />
              )}
            </li>
          ))}
        </ul>
      )}
    </Panel>
      {tagging && <TmsaTagDialog kind={tagging.kind} targetId={tagging.id} label={tagging.label} onClose={() => setTagging(null)} />}
    </>
  );
}

export function OperationalNotesPanel() {
  const query = useOperationalNotes();
  const [tagging, setTagging] = useState<TagTarget | null>(null);
  return (
    <>
    <Panel title="Operational notes" icon={<DocIcon />} query={query} empty="No operational notes.">
      {(notes) => (
        <ul className="flex flex-col gap-3">
          {notes.map((n) => (
            <li key={n.id} className="flex gap-4 rounded-lg border border-line p-4">
              <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-raised text-muted">
                <DocIcon size={20} />
              </span>
              <span className="flex min-w-0 flex-col gap-1">
                <span className="font-semibold text-ink">{n.title}</span>
                <span className="font-mono text-xs text-muted">
                  {DATE_FMT.format(new Date(n.at))}, {hhmm(n.at)} Z
                </span>
                <span className="text-sm text-muted">{n.text}</span>
              </span>
              <span className="ml-auto self-start">
                <TmsaTagButton label={n.title} onClick={() => setTagging({ kind: "order", id: n.id, label: n.title })} />
              </span>
            </li>
          ))}
        </ul>
      )}
    </Panel>
      {tagging && <TmsaTagDialog kind={tagging.kind} targetId={tagging.id} label={tagging.label} onClose={() => setTagging(null)} />}
    </>
  );
}
