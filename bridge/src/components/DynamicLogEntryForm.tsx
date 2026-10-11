// Manual entry for the deck and engine log. "New entry" opens the form; the
// officer picks the book and the event code, and the fields come from the ship
// server's code table for that code (GET /v1/log-codes): one Pelorus code, its fields with kind, unit, choices and which are mandatory. Submitting
// opens a PENDING draft through POST /v1/entries/manual; it joins the log only
// when an officer approves it, and mandatory fields are checked then. A field
// left empty that names an NMEA value is filled by the ship server from the
// sensor snapshot of that moment; a typed value always wins.

import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { ShipServerUnreachable } from "../api/client";
import { useAssignedChecklists, useCreateManualEntry, useCrew, useFormOptions, useLogCodes, useSigningPolicy } from "../api/queries";
import type { FieldOptions, FormBook, LogCode, LogField, Scalar } from "../api/types";
import { formatClock, parseCoordinate } from "../lib/format";
import { newRequestId } from "../lib/requestId";
import { useFormRequest } from "../state/formStore";
import { useWatchOfficer } from "../state/useWatchOfficer";
import { useViewStore } from "../state/viewStore";
import { BOOKS } from "./CountersignPanel";
import { DocIcon } from "./icons";
import { Panel } from "./Panel";
import { BOOK_LABEL } from "./PinSignatureModal";
import { DateTimeFields } from "./DateTimeFields";
import { ModalFrame, buttonPrimary, buttonSecondary, fieldClass, fieldSensorClass, fieldSurface } from "./ui";

type Notice = { tone: "ok" | "alarm"; text: string };

const INPUT = fieldClass;

/** Typed text to the value sent, or an error for a number that is not one. Empty means "not entered". */
export function toValue(field: LogField, raw: string): { value?: Scalar; error?: string } {
  const t = raw.trim();
  if (t === "") return {};
  const axis = field.name === "latitude" ? "lat" : field.name === "longitude" ? "lon" : null;
  if (axis && (field.kind === "quantity" || field.kind === "number")) {
    const v = parseCoordinate(t, axis);
    const [pos, neg] = axis === "lat" ? ["N", "S"] : ["E", "W"];
    return v === null ? { error: `${field.label}: enter degrees and minutes, like ${axis === "lat" ? "23 12.2" : "045 30.0"} ${pos} (${pos}/${neg}, minutes below 60)` } : { value: v };
  }
  if (field.kind === "quantity" || field.kind === "number") {
    const n = Number(t.replace(",", "."));
    return Number.isFinite(n) ? { value: n } : { error: `${field.label}: enter a number` };
  }
  if (field.kind === "time") {
    // A datetime-local value ("2026-10-07T04:00") is UTC here, as for the entry time.
    const d = /^\d{4}-\d\d-\d\dT\d\d:\d\d$/.test(t) ? new Date(`${t}:00Z`) : new Date(NaN);
    return Number.isNaN(d.getTime()) ? { error: `${field.label}: enter a date and time` } : { value: d.toISOString() };
  }
  if (field.kind === "flag") return { value: t === "yes" };
  return { value: t };
}

/** Today's date in UTC ("2026-10-07"): what a time typed without a date means on these forms. */
const utcToday = () => new Date().toISOString().slice(0, 10);

/** "2026-10-07T04:00" typed as UTC -> ISO 8601 with offset. */
function utcIso(local: string): string | undefined {
  return local ? new Date(`${local}:00Z`).toISOString() : undefined;
}

/**
 * The manual entry panel follows the book chosen on the screen (the same choice as the countersignature card and
 * the logbook table): open the Oil Record Book and the form offers the Oil Record Book's codes, nothing else.
 */
export function DynamicLogEntryForm({ bookSelect = true }: { bookSelect?: boolean } = {}) {
  const book = useViewStore((s) => s.book);
  const setBook = useViewStore((s) => s.setBook);
  const [open, setOpen] = useState(false);
  const [opened, setOpened] = useState<string | null>(null);
  const [openedWarnings, setOpenedWarnings] = useState<string[]>([]);
  const [openedLate, setOpenedLate] = useState<string[]>([]);
  const query = useLogCodes(book);
  return (
    <Panel
      title={`Manual entry: ${BOOK_LABEL[book]}`}
      icon={<DocIcon />}
      query={query}
      footnote="Opens a pending draft. Fields marked NMEA are filled from the sensors when left empty; ports, tanks and names can be picked from what the ship already knows. The officer checks and signs the line. Codes are Pelorus codes, not IMO codes."
    >
      {(codes) => (
        <div className="flex flex-col gap-3 px-2">
          <div className="flex flex-wrap items-center gap-3">
            {bookSelect && (
              <>
            <label className="sr-only" htmlFor="entry-book">
              Book
            </label>
            <select
              id="entry-book"
              value={book}
              onChange={(ev) => {
                setBook(ev.target.value as FormBook);
                setOpen(false);
                setOpened(null);
              }}
              className={`${INPUT} max-w-xs`}
            >
              {BOOKS.map((b) => (
                <option key={b} value={b}>
                  {BOOK_LABEL[b]}
                </option>
              ))}
            </select>
              </>
            )}
            {!open && (
              <button
                type="button"
                disabled={codes.length === 0}
                onClick={() => {
                  setOpened(null);
                  setOpen(true);
                }}
                className={buttonPrimary}
              >
                New entry
              </button>
            )}
          </div>
          {opened && (
            <div
              role={openedWarnings.length ? "alert" : "status"}
              className={`flex flex-col gap-2 rounded border border-l-4 px-4 py-3 text-sm ${
                openedWarnings.length ? "border-alarm/40 bg-alarm/10 text-alarm" : openedLate.length ? "border-caution/40 bg-caution/10 text-caution" : "border-ok/30 bg-ok/10 text-ok"
              }`}
            >
              {openedWarnings.length > 0 && <p className="font-semibold uppercase tracking-wide">Wrong or incomplete entry · saved as a draft only</p>}
              <p>{opened}</p>
              {openedWarnings.length > 0 && (
                <ul className="list-disc pl-5">
                  {openedWarnings.map((w) => (
                    <li key={w}>{w}</li>
                  ))}
                </ul>
              )}
              {openedLate.length > 0 && (
                <div className="text-caution">
                  <p className="font-semibold">Late entry: a written reason is needed when it is approved.</p>
                  <ul className="list-disc pl-5">
                    {openedLate.map((w) => (
                      <li key={w}>{w}</li>
                    ))}
                  </ul>
                </div>
              )}
              <button type="button" onClick={() => setOpened(null)} className="min-h-[2.75rem] w-fit rounded border border-current px-4 font-medium">
                Dismiss
              </button>
            </div>
          )}
          {codes.length === 0 && <p className="text-sm text-muted">No entry codes for this book on the ship server.</p>}
          {open && (
            // A pop-up over the screen, so the page does not scroll to the form. Keyed by book: switching book
            // starts a new form, never carries values across.
            <EntryFormDialog
              key={book}
              title={`New entry: ${BOOK_LABEL[book]}`}
              book={book}
              codes={codes}
              onCancel={() => setOpen(false)}
              onOpened={(text, warnings = [], late = []) => {
                setOpened(text);
                setOpenedWarnings(warnings);
                setOpenedLate(late);
                setOpen(false);
              }}
            />
          )}
        </div>
      )}
    </Panel>
  );
}

interface EntryFormProps {
  book: FormBook;
  /** Code selected when the form opens (a quick action that needs details). */
  initialCode?: string;
  /** Field values typed in when the form opens, by field name. */
  initialValues?: Record<string, string>;
  codes: LogCode[];
  onCancel: () => void;
  /** The draft is open; `text` says so. */
  /** `warnings`: what the rule check found missing or wrong on the saved draft. It is saved either way. */
  onOpened: (text: string, warnings?: string[], late?: string[]) => void;
}

/** The entry form in a pop-up (Escape or Cancel closes it; nothing is saved until "Open draft"). */
export function EntryFormDialog({ title, ...props }: EntryFormProps & { title: string }) {
  const { onCancel } = props;
  useEffect(() => {
    const onKey = (ev: KeyboardEvent) => ev.key === "Escape" && onCancel();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onCancel]);
  return (
    <ModalFrame labelledBy="entry-dialog-title" large>
      <h2 id="entry-dialog-title" className="text-sm font-semibold uppercase tracking-[0.06em] text-accent">
        {title}
      </h2>
      <EntryForm {...props} />
    </ModalFrame>
  );
}

/** Fields in the order of the book's items: one group per item ("26.2"), in the order the table lists them. */
export function groupByItem(fields: LogField[]): { item: string; fields: LogField[] }[] {
  const groups: { item: string; fields: LogField[] }[] = [];
  for (const f of fields) {
    const item = f.item ?? "";
    const g = groups.find((x) => x.item === item);
    if (g) g.fields.push(f);
    else groups.push({ item, fields: [f] });
  }
  return groups;
}

export function EntryForm({ book, codes, initialCode, initialValues, onCancel, onOpened }: EntryFormProps) {
  const [codeId, setCodeId] = useState(codes.some((c) => c.entry_code === initialCode) ? initialCode! : (codes[0]?.entry_code ?? ""));
  const code = codes.find((c) => c.entry_code === codeId) ?? codes[0];
  const [values, setValues] = useState<Record<string, string>>(initialValues ?? {});
  const [remarks, setRemarks] = useState("");
  const [time, setTime] = useState("");
  const [notice, setNotice] = useState<Notice | null>(null);
  const [authorId, setAuthorId] = useState<string | null>(null);
  const crew = useCrew();
  const policy = useSigningPolicy();
  const watchOfficer = useWatchOfficer();
  const create = useCreateManualEntry();
  const optionsQuery = useFormOptions(book, code?.entry_code ?? "");
  const pickLists = optionsQuery.data?.fields;
  // The company forms this line cites (the form reference): a button opens each under Tasks.
  const formList = useAssignedChecklists();
  const requestForm = useFormRequest((s) => s.request);
  const setView = useViewStore((s) => s.setView);
  const citedForms = (pickLists?.checklist_ref?.templates ?? []).flatMap((id) => formList.data?.find((c) => c.template_id === id) ?? []);
  // "Not in the plan": the cargo form offers the planned value first; this widens it to every port and direction.
  const [widen, setWiden] = useState(false);
  // A submit that got no answer keeps its request_id, so submitting again cannot open a second draft.
  const unanswered = useRef<string | null>(null);

  const authors = useMemo(() => {
    // A line the machinery side enters (bunkering) names its own roles; otherwise whoever keeps the book.
    const own = code?.author_roles ?? [];
    const roles = new Set(own.length ? own : (policy.data?.book_roles[book] ?? []));
    return (crew.data ?? []).filter((m) => m.active && m.roles.some((r) => roles.has(r)));
  }, [crew.data, policy.data, book, code]);

  // The officer on watch when they may keep this book, else the only one who may.
  useEffect(() => {
    if (authorId && authors.some((a) => a.user_id === authorId)) return;
    const preferred = authors.find((a) => a.user_id === watchOfficer?.officer_id) ?? (authors.length === 1 ? authors[0] : undefined);
    setAuthorId(preferred?.user_id ?? null);
  }, [authors, authorId, watchOfficer]);

  // The plan's suggestion fills the field once, until the officer touches it.
  useEffect(() => {
    if (!pickLists) return;
    setValues((old) => {
      const next = { ...old };
      for (const [name, o] of Object.entries(pickLists)) if (o.default && next[name] === undefined) next[name] = o.default;
      return next;
    });
  }, [pickLists]);

  if (!code) return <p className="text-sm text-muted">No {BOOK_LABEL[book].toLowerCase()} codes on the ship server.</p>;
  const canWiden = Object.values(pickLists ?? {}).some((o) => o.all_options.length > 0);

  const changeCode = (next: string) => {
    setCodeId(next);
    setValues({});
    setWiden(false);
    setNotice(null);
    unanswered.current = null;
  };

  const submit = async () => {
    if (create.isPending) return;
    if (!authorId) {
      setNotice({ tone: "alarm", text: `Choose who enters the line. Only crew who keep the ${BOOK_LABEL[book].toLowerCase()} can.` });
      return;
    }
    if (time !== "" && !(/^\d{4}-\d\d-\d\dT\d\d:\d\d$/.test(time) && !Number.isNaN(Date.parse(`${time}:00Z`)))) {
      setNotice({ tone: "alarm", text: "Date and time (UTC): enter both, the time as HH:MM, for example 2210. Leave both empty for now." });
      return;
    }
    const fields: Record<string, Scalar> = {};
    const errors: string[] = [];
    for (const f of code.fields) {
      const { value, error } = toValue(f, values[f.name] ?? "");
      if (error) errors.push(error);
      else if (value !== undefined) fields[f.name] = value;
    }
    if (errors.length) {
      setNotice({ tone: "alarm", text: errors.join("; ") });
      return;
    }
    setNotice(null);
    const requestId = unanswered.current ?? newRequestId();
    unanswered.current = requestId;
    try {
      const entry = await create.mutateAsync({
        book,
        entry_code: code.entry_code,
        officer_id: authorId,
        request_id: requestId,
        occurred_at: utcIso(time),
        fields,
        remarks: remarks.trim(),
      });
      unanswered.current = null;
      const at = formatClock(new Date(entry.current.occurred_at)).slice(0, 5);
      const found = (entry.validation?.issues ?? []).filter((i) => i.severity === "error").map((i) => i.message);
      const late = (entry.validation?.issues ?? []).filter((i) => i.severity === "warning").map((i) => i.message);
      onOpened(
        found.length
          ? `${entry.current.title} draft saved at ${at} Z, but it cannot be approved yet. Complete it under Pending approvals:`
          : `${entry.current.title} draft opened at ${at} Z. Check and sign it under Pending approvals.`,
        found,
        late,
      );
    } catch (err) {
      if (err instanceof ShipServerUnreachable) {
        setNotice({
          tone: "alarm",
          text: "Ship server unreachable. No draft was saved on this station; submit again when the server answers.",
        });
      } else {
        unanswered.current = null;
        setNotice({ tone: "alarm", text: `No draft opened: ${(err as Error).message}` });
      }
    }
  };

  return (
    <form
      className="flex flex-col gap-4"
      aria-label={`${BOOK_LABEL[book]} manual entry`}
      onSubmit={(ev) => {
        ev.preventDefault();
        void submit();
      }}
    >
      <Row id="log-code" label={code.code ? `Entry · Code ${code.code}${code.item ? `, item ${code.item}` : ""}` : "Entry"}>
        <select id="log-code" value={code.entry_code} onChange={(ev) => changeCode(ev.target.value)} className={INPUT}>
          {codes.map((c) => (
            <option key={c.entry_code} value={c.entry_code}>
              {c.title} ({c.entry_code})
            </option>
          ))}
        </select>
      </Row>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Row id="log-author" label="Entered by">
          <select id="log-author" value={authorId ?? ""} onChange={(ev) => setAuthorId(ev.target.value || null)} className={INPUT}>
            <option value="">Choose…</option>
            {authors.map((m) => (
              <option key={m.user_id} value={m.user_id}>
                {m.name}
              </option>
            ))}
          </select>
        </Row>

        <DateTimeFields id="log-time" label="Date and time (UTC), empty for now" value={time} onChange={setTime} today={utcToday()} />
      </div>

      {optionsQuery.data?.hint && (
        <p role="note" className="rounded border border-info/40 border-l-4 border-l-info bg-info/10 px-3 py-2 text-sm text-ink">
          {optionsQuery.data.hint}
        </p>
      )}
      {citedForms.length > 0 && (
        <div className="flex flex-wrap gap-2" aria-label="Forms this line cites">
          {citedForms.map((f) => (
            <button
              key={f.template_id}
              type="button"
              className={`${buttonSecondary} !min-h-[2.75rem] !px-4 !text-sm`}
              onClick={() => {
                requestForm(f.template_id);
                setView("tasks");
              }}
            >
              Fill in: {f.title}
            </button>
          ))}
        </div>
      )}
      {canWiden && (
        <label className="flex items-center gap-3 text-sm text-ink">
          <input type="checkbox" checked={widen} onChange={(ev) => setWiden(ev.target.checked)} className="h-5 w-5 accent-accent" />
          Not in the voyage plan (offer every port and direction)
        </label>
      )}

      {groupByItem(code.fields).map((g) => (
        // One block per book item, as printed in the record: the item number on the left, its fields beside it.
        <section key={g.item} aria-label={g.item ? `Item ${g.item}` : undefined} className={g.item ? "flex gap-4 border-t border-line pt-3" : ""}>
          {g.item && <span className="num w-12 shrink-0 pt-6 text-sm font-semibold text-accent">{g.item}</span>}
          <div className="grid min-w-0 flex-1 grid-cols-1 gap-3 sm:grid-cols-2">
            {g.fields.map((f) => (
              <FieldInput
                key={f.name}
                field={f}
                value={values[f.name] ?? ""}
                pick={pickLists?.[f.name]}
                widen={widen}
                onChange={(v) => setValues((old) => ({ ...old, [f.name]: v }))}
              />
            ))}
          </div>
        </section>
      ))}

      <Row id="log-remarks" label={code.remarks_required ? "Remarks *" : "Remarks"}>
        <textarea
          id="log-remarks"
          rows={2}
          value={remarks}
          onChange={(ev) => setRemarks(ev.target.value)}
          className={`${fieldSurface} px-3 py-2 text-base`}
        />
      </Row>

      {notice && (
        <p
          role={notice.tone === "alarm" ? "alert" : "status"}
          className={`rounded border border-l-4 px-3 py-2 text-sm ${notice.tone === "alarm" ? "border-alarm/40 border-l-alarm bg-alarm/10 text-alarm" : "border-ok/40 border-l-ok bg-ok/10 text-ok"}`}
        >
          {notice.text}
        </p>
      )}

      <div className="flex justify-end gap-3">
        <button type="button" disabled={create.isPending} onClick={onCancel} className={buttonSecondary}>
          Cancel
        </button>
        <button type="submit" disabled={create.isPending} aria-busy={create.isPending} className={buttonPrimary}>
          {create.isPending ? "Opening draft…" : "Open draft"}
        </button>
      </div>
    </form>
  );
}

function Row({ id, label, children }: { id: string; label: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-label uppercase text-muted">
        {label}
      </label>
      {children}
    </div>
  );
}

/** The values of a pick list a field can take: the planned ones, or every one when "not in the plan" is ticked. */
function listFor(pick: FieldOptions, widen: boolean): string[] {
  return widen && pick.all_options.length > 0 ? pick.all_options : pick.options;
}

/** A field with a pick list: choose from what the ship knows, or type another value. Several picks join with ", ". */
function Picker({ id, pick, widen, value, onChange }: { id: string; pick: FieldOptions; widen: boolean; value: string; onChange: (v: string) => void }) {
  const list = listFor(pick, widen);
  const [other, setOther] = useState(false);
  if (pick.multi) {
    const chosen = value.split(",").map((x) => x.trim()).filter(Boolean);
    const toggle = (o: string) => onChange((chosen.includes(o) ? chosen.filter((c) => c !== o) : [...chosen, o]).join(", "));
    const extra = chosen.filter((c) => !list.includes(c));
    const otherInput = (
      <input
        aria-label="Other"
        placeholder="Other (type, comma between several)"
        value={extra.join(", ")}
        onChange={(ev) => onChange([...chosen.filter((c) => list.includes(c)), ...ev.target.value.split(",").map((x) => x.trim()).filter(Boolean)].join(", "))}
        className={INPUT}
      />
    );
    if (pick.source === "tanks") {
      // Tanks: a menu to add from, the chosen ones listed as small removable tags, or type one by hand.
      return (
        <div id={id} role="group" className="flex flex-col gap-2">
          <select aria-label="Add tank" value="" onChange={(ev) => ev.target.value && toggle(ev.target.value)} className={INPUT}>
            <option value="">Add tank…</option>
            {list.filter((o) => !chosen.includes(o)).map((o) => (
              <option key={o} value={o}>
                {o}
              </option>
            ))}
          </select>
          {chosen.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {chosen.map((o) => (
                <button
                  key={o}
                  type="button"
                  aria-label={`Remove ${o}`}
                  onClick={() => toggle(o)}
                  className="num rounded border border-accent bg-accent/15 px-2 py-1 text-sm text-accent"
                >
                  {o} ×
                </button>
              ))}
            </div>
          )}
          {otherInput}
        </div>
      );
    }
    return (
      <div id={id} role="group" className="flex flex-col gap-2">
        <div className="flex flex-wrap gap-2">
          {list.map((o) => (
            <button
              key={o}
              type="button"
              aria-pressed={chosen.includes(o)}
              onClick={() => toggle(o)}
              className={`min-h-touch rounded border px-3 text-sm ${chosen.includes(o) ? "border-accent bg-accent/15 text-accent" : "border-line-strong bg-raised text-ink"}`}
            >
              {o}
            </button>
          ))}
        </div>
        {otherInput}
      </div>
    );
  }
  const custom = other || (value !== "" && !list.includes(value));
  return (
    <div className="flex flex-col gap-2">
      <select
        id={id}
        value={custom ? "__other" : value}
        onChange={(ev) => {
          const isOther = ev.target.value === "__other";
          setOther(isOther);
          onChange(isOther ? "" : ev.target.value);
        }}
        className={INPUT}
      >
        <option value="">—</option>
        {list.map((o) => (
          <option key={o} value={o}>
            {o}
          </option>
        ))}
        {pick.source !== "choices" && <option value="__other">Other…</option>}
      </select>
      {custom && pick.source !== "choices" && (
        <input aria-label="Other value" autoFocus value={value} onChange={(ev) => onChange(ev.target.value)} className={INPUT} />
      )}
    </div>
  );
}

function FieldInput({ field, value, pick, widen, onChange }: { field: LogField; value: string; pick?: FieldOptions; widen: boolean; onChange: (v: string) => void }) {
  const id = `log-field-${field.name}`;
  const label = `${field.label}${field.unit && !(field.name === "latitude" || field.name === "longitude") ? ` (${field.unit})` : ""}${field.required ? " *" : ""}`;
  const coord = field.name === "latitude" ? "23 12.2 N" : field.name === "longitude" ? "045 30.0 E" : undefined;
  const hint = field.nmea ? "NMEA if empty" : undefined;
  // Sensor-filled fields sit flat with a blue edge; fields only the officer types are recessed.
  const cls = field.nmea ? fieldSensorClass : INPUT;
  let input: ReactNode;
  if (pick && (field.kind === "text" || field.kind === "location" || field.kind === "choice")) {
    input = <Picker id={id} pick={pick} widen={widen} value={value} onChange={onChange} />;
  } else if (field.kind === "choice" || field.kind === "flag") {
    const options = field.kind === "flag" ? ["yes", "no"] : field.choices;
    input = (
      <select id={id} value={value} onChange={(ev) => onChange(ev.target.value)} className={cls}>
        <option value="">—</option>
        {options.map((o) => (
          <option key={o} value={o}>
            {o}
          </option>
        ))}
      </select>
    );
  } else if (field.kind === "quantity" || field.kind === "number") {
    input = (
      <input
        id={id}
        inputMode={coord ? "text" : "decimal"}
        value={value}
        placeholder={coord ? (hint ? `${coord} · ${hint}` : coord) : hint}
        aria-describedby={hint ? `${id}-hint` : undefined}
        onChange={(ev) => onChange(ev.target.value)}
        className={`${cls} num`}
      />
    );
  } else if (field.kind === "time") {
    input = <DateTimeFields id={id} ariaLabel={field.label} value={value} onChange={onChange} today={utcToday()} />;
  } else {
    input = <input id={id} value={value} placeholder={hint} onChange={(ev) => onChange(ev.target.value)} className={cls} />;
  }
  return (
    <div className="flex flex-col gap-1">
      <div className="flex items-center justify-between gap-2">
        <label htmlFor={id} className="text-label uppercase text-muted">
          {label}
        </label>
        {field.nmea ? (
          <span id={`${id}-hint`} title="Filled from the sensor feed when left empty" className="rounded border border-primary/40 bg-primary/10 px-1.5 py-0.5 font-mono text-[0.65rem] font-semibold text-primary">
            NMEA
          </span>
        ) : (
          <span title="Typed by the officer" className="rounded border border-line-strong bg-field px-1.5 py-0.5 font-mono text-[0.65rem] font-semibold text-muted">
            MANUAL
          </span>
        )}
      </div>
      {input}
    </div>
  );
}
