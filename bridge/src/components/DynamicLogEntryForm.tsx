// Manual entry for the deck and engine log. "New entry" opens the form; the
// officer picks the book and the event code, and the fields come from the ship
// server's code table for that code (GET /v1/log-codes): one Pelorus code, its fields with kind, unit, choices and which are mandatory. Submitting
// opens a PENDING draft through POST /v1/entries/manual; it joins the log only
// when an officer approves it, and mandatory fields are checked then. A field
// left empty that names an NMEA value is filled by the ship server from the
// sensor snapshot of that moment; a typed value always wins.

import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { ShipServerUnreachable } from "../api/client";
import { useCreateManualEntry, useCrew, useLogCodes, useSigningPolicy } from "../api/queries";
import type { FormBook, LogCode, LogField, Scalar } from "../api/types";
import { formatClock } from "../lib/format";
import { newRequestId } from "../lib/requestId";
import { useWatchOfficer } from "../state/useWatchOfficer";
import { DocIcon } from "./icons";
import { Panel } from "./Panel";
import { BOOK_LABEL } from "./PinSignatureModal";
import { buttonPrimary, buttonSecondary } from "./ui";

type Notice = { tone: "ok" | "alarm"; text: string };

const INPUT = "min-h-touch w-full rounded-xl border border-line bg-canvas px-3 text-base text-ink";

/** Typed text to the value sent, or an error for a number that is not one. Empty means "not entered". */
export function toValue(field: LogField, raw: string): { value?: Scalar; error?: string } {
  const t = raw.trim();
  if (t === "") return {};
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

/** "2026-10-07T04:00" typed as UTC -> ISO 8601 with offset. */
function utcIso(local: string): string | undefined {
  return local ? new Date(`${local}:00Z`).toISOString() : undefined;
}

interface Props {
  /** The books this station offers; the first is selected. */
  books?: FormBook[];
}

export function DynamicLogEntryForm({ books = ["deck", "engine"] }: Props) {
  const [book, setBook] = useState<FormBook>(books[0] ?? "deck");
  const [open, setOpen] = useState(false);
  const [opened, setOpened] = useState<string | null>(null);
  const query = useLogCodes(book);
  return (
    <Panel
      title="Manual entry"
      icon={<DocIcon />}
      query={query}
      footnote="Opens a pending draft. Fields marked NMEA are filled from the sensors when left empty; the officer checks and signs the line. Codes are Pelorus codes, not IMO codes."
    >
      {(codes) =>
        !open ? (
          <div className="flex flex-col gap-3 px-2">
            {opened && (
              <p role="status" className="rounded-lg bg-ok/10 px-3 py-2 text-sm text-ok">
                {opened}
              </p>
            )}
            <button
              type="button"
              onClick={() => {
                setOpened(null);
                setOpen(true);
              }}
              className={`${buttonPrimary} self-start`}
            >
              New entry
            </button>
          </div>
        ) : (
          <div className="flex flex-col gap-4 px-2">
            {books.length > 1 && (
              <div role="group" aria-label="Book" className="grid grid-cols-2 gap-2">
                {books.map((b) => (
                  <button
                    key={b}
                    type="button"
                    aria-pressed={book === b}
                    onClick={() => setBook(b)}
                    className={`min-h-touch rounded-xl border px-3 text-sm font-semibold ${
                      book === b ? "border-accent bg-accent/15 text-accent" : "border-line bg-raised text-ink"
                    }`}
                  >
                    {BOOK_LABEL[b]}
                  </button>
                ))}
              </div>
            )}
            {/* Keyed by book: switching book starts a new form, never carries values across. */}
            <EntryForm
              key={book}
              book={book}
              codes={codes}
              onCancel={() => setOpen(false)}
              onOpened={(text) => {
                setOpened(text);
                setOpen(false);
              }}
            />
          </div>
        )
      }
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
  onOpened: (text: string) => void;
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
  // A submit that got no answer keeps its request_id, so submitting again cannot open a second draft.
  const unanswered = useRef<string | null>(null);

  const authors = useMemo(() => {
    const roles = new Set(policy.data?.book_roles[book] ?? []);
    return (crew.data ?? []).filter((m) => m.active && m.roles.some((r) => roles.has(r)));
  }, [crew.data, policy.data, book]);

  // The officer on watch when they may keep this book, else the only one who may.
  useEffect(() => {
    if (authorId && authors.some((a) => a.user_id === authorId)) return;
    const preferred = authors.find((a) => a.user_id === watchOfficer?.officer_id) ?? (authors.length === 1 ? authors[0] : undefined);
    setAuthorId(preferred?.user_id ?? null);
  }, [authors, authorId, watchOfficer]);

  if (!code) return <p className="text-sm text-muted">No {BOOK_LABEL[book].toLowerCase()} codes on the ship server.</p>;

  const changeCode = (next: string) => {
    setCodeId(next);
    setValues({});
    setNotice(null);
    unanswered.current = null;
  };

  const submit = async () => {
    if (create.isPending) return;
    if (!authorId) {
      setNotice({ tone: "alarm", text: `Choose who enters the line. Only crew who keep the ${BOOK_LABEL[book].toLowerCase()} can.` });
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
      onOpened(`${entry.current.title} draft opened at ${at} Z. Check and sign it under Pending approvals.`);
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
      <Row id="log-code" label="Entry">
        <select id="log-code" value={code.entry_code} onChange={(ev) => changeCode(ev.target.value)} className={INPUT}>
          {codes.map((c) => (
            <option key={c.entry_code} value={c.entry_code}>
              {c.title} ({c.entry_code})
            </option>
          ))}
        </select>
      </Row>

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

      <Row id="log-time" label="Time (UTC), empty for now">
        <input id="log-time" type="datetime-local" value={time} onChange={(ev) => setTime(ev.target.value)} className={INPUT} />
      </Row>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        {code.fields.map((f) => (
          <FieldInput key={f.name} field={f} value={values[f.name] ?? ""} onChange={(v) => setValues((old) => ({ ...old, [f.name]: v }))} />
        ))}
      </div>

      <Row id="log-remarks" label={code.remarks_required ? "Remarks *" : "Remarks"}>
        <textarea
          id="log-remarks"
          rows={2}
          value={remarks}
          onChange={(ev) => setRemarks(ev.target.value)}
          className="rounded-xl border border-line bg-canvas px-3 py-2 text-base text-ink"
        />
      </Row>

      {notice && (
        <p
          role={notice.tone === "alarm" ? "alert" : "status"}
          className={`rounded-lg px-3 py-2 text-sm ${notice.tone === "alarm" ? "bg-alarm/10 text-alarm" : "bg-ok/10 text-ok"}`}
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
      <label htmlFor={id} className="text-xs font-medium uppercase tracking-[0.06em] text-muted">
        {label}
      </label>
      {children}
    </div>
  );
}

function FieldInput({ field, value, onChange }: { field: LogField; value: string; onChange: (v: string) => void }) {
  const id = `log-field-${field.name}`;
  const label = `${field.label}${field.unit ? ` (${field.unit})` : ""}${field.required ? " *" : ""}`;
  const hint = field.nmea ? "NMEA if empty" : undefined;
  let input: ReactNode;
  if (field.kind === "choice" || field.kind === "flag") {
    const options = field.kind === "flag" ? ["yes", "no"] : field.choices;
    input = (
      <select id={id} value={value} onChange={(ev) => onChange(ev.target.value)} className={INPUT}>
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
        inputMode="decimal"
        value={value}
        placeholder={hint}
        aria-describedby={hint ? `${id}-hint` : undefined}
        onChange={(ev) => onChange(ev.target.value)}
        className={`${INPUT} font-mono`}
      />
    );
  } else if (field.kind === "time") {
    input = <input id={id} type="datetime-local" value={value} onChange={(ev) => onChange(ev.target.value)} className={INPUT} />;
  } else {
    input = <input id={id} value={value} placeholder={hint} onChange={(ev) => onChange(ev.target.value)} className={INPUT} />;
  }
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-xs font-medium text-muted">
        {label}
        {field.nmea && (
          <span id={`${id}-hint`} className="ml-2 rounded bg-info/10 px-1.5 py-0.5 font-mono text-[0.65rem] text-info">
            NMEA
          </span>
        )}
      </label>
      {input}
    </div>
  );
}
