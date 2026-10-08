// Quick actions: each enabled button opens a PENDING deck log draft through
// POST /v1/entries, with the navigation snapshot of the moment it was
// pressed. The draft appears in Pending approvals; nothing is in the log
// until an officer approves it and nothing is locked until signed.

import { useRef, useState, type ReactNode } from "react";
import { ShipServerUnreachable } from "../api/client";
import { useCreateQuickEntry, useLogCodes, useSuggestedEvents } from "../api/queries";
import type { SuggestedEvent } from "../api/types";
import { formatClock } from "../lib/format";
import { newRequestId } from "../lib/requestId";
import { useWatchOfficer } from "../state/useWatchOfficer";
import { EntryForm } from "./DynamicLogEntryForm";
import { ModalFrame } from "./ui";
import { BoltIcon, ChevronIcon, DrillIcon, EngineIcon, FlagIcon, FuelIcon, PilotIcon } from "./icons";
import { Panel } from "./Panel";

const QUICK_ICON: Record<string, ReactNode> = {
  STANDBY_ENGINE: <EngineIcon size={28} />,
  PILOT_ON_BOARD: <PilotIcon size={28} />,
  END_OF_SEA_PASSAGE: <FlagIcon size={28} />,
  BUNKER_OPERATION: <FuelIcon size={28} />,
  SAFETY_DRILL: <DrillIcon size={28} />,
};

/** What a button with `opens_form` fills in before the form is shown. */
const FORM_DEFAULTS: Record<string, Record<string, string>> = {
  BUNKER_OPS: { operation: "Bunkering commenced" },
};

function QuickFormModal({ ev, onClose, onOpened }: { ev: SuggestedEvent; onClose: () => void; onOpened: (text: string) => void }) {
  const codes = useLogCodes("deck");
  return (
    <ModalFrame labelledBy="quick-form-title" wide>
      <h2 id="quick-form-title" className="text-sm font-semibold uppercase tracking-[0.06em] text-accent">
        {ev.label}
      </h2>
      {codes.isPending && <p className="text-sm text-muted">Loading…</p>}
      {codes.isError && (
        <p role="alert" className="text-sm font-medium text-alarm">
          Ship server unreachable. The form cannot be opened now.
        </p>
      )}
      {codes.data && (
        <EntryForm
          book="deck"
          codes={codes.data.filter((c) => c.entry_code === ev.opens_form)}
          initialCode={ev.opens_form ?? undefined}
          initialValues={FORM_DEFAULTS[ev.opens_form ?? ""]}
          onCancel={onClose}
          onOpened={onOpened}
        />
      )}
    </ModalFrame>
  );
}

type Notice = { tone: "ok" | "alarm"; text: string };

export function QuickEventsPanel() {
  const query = useSuggestedEvents();
  const officer = useWatchOfficer();
  const create = useCreateQuickEntry();
  // A ref, not state: it blocks a second tap before React has re-rendered.
  const busy = useRef(false);
  // A press that got no answer keeps its request_id, so pressing again
  // cannot open a second draft if the first one did reach the server.
  const unanswered = useRef(new Map<string, string>());
  const [running, setRunning] = useState<string | null>(null);
  const [form, setForm] = useState<SuggestedEvent | null>(null);
  const [notice, setNotice] = useState<Notice | null>(null);

  async function press(ev: SuggestedEvent) {
    if (busy.current || !ev.enabled) return;
    if (ev.opens_form) {
      setNotice(null);
      setForm(ev);
      return;
    }
    if (!officer) {
      setNotice({ tone: "alarm", text: "Choose the officer on watch under Pending approvals first. The draft is opened in their name." });
      return;
    }
    busy.current = true;
    setRunning(ev.event_code);
    setNotice(null);
    const requestId = unanswered.current.get(ev.event_code) ?? newRequestId();
    unanswered.current.set(ev.event_code, requestId);
    try {
      const entry = await create.mutateAsync({ quick_event: ev.event_code, officer_id: officer.officer_id, request_id: requestId });
      unanswered.current.delete(ev.event_code);
      const at = formatClock(new Date(entry.current.occurred_at)).slice(0, 5);
      setNotice({ tone: "ok", text: `${entry.current.title} draft opened at ${at} Z. Check and sign it under Pending approvals.` });
    } catch (err) {
      if (err instanceof ShipServerUnreachable) {
        setNotice({ tone: "alarm", text: "Ship server unreachable. No draft was saved on this station; press again when the server answers." });
      } else {
        unanswered.current.delete(ev.event_code);
        setNotice({ tone: "alarm", text: `No draft opened: ${(err as Error).message}` });
      }
    } finally {
      busy.current = false;
      setRunning(null);
    }
  }

  return (
    <Panel
      title="Quick actions"
      icon={<BoltIcon />}
      query={query}
      footnote="A quick action opens a pending draft with the time, position and speed of the moment it is pressed. The officer checks and signs it; sensor values are never the official record."
    >
      {(events) => (
        <div className="flex flex-col gap-3">
          {notice && (
            <p
              role={notice.tone === "alarm" ? "alert" : "status"}
              className={`rounded-lg px-3 py-2 text-sm ${notice.tone === "alarm" ? "bg-alarm/10 text-alarm" : "bg-ok/10 text-ok"}`}
            >
              {notice.text}
            </p>
          )}
          {form && (
            <QuickFormModal
              ev={form}
              onClose={() => setForm(null)}
              onOpened={(text) => {
                setForm(null);
                setNotice({ tone: "ok", text });
              }}
            />
          )}
          {events.map((ev) => {
            const isRunning = running === ev.event_code;
            return (
              <button
                key={ev.event_code}
                type="button"
                disabled={!ev.enabled || running !== null}
                aria-busy={isRunning}
                title={ev.disabled_reason ?? undefined}
                onClick={() => void press(ev)}
                className="flex min-h-touch-lg items-center gap-4 rounded-xl border border-line px-4 py-3 text-left disabled:cursor-not-allowed disabled:opacity-60"
              >
                <span className="text-accent">{QUICK_ICON[ev.event_code] ?? <BoltIcon size={28} />}</span>
                <span className="flex min-w-0 flex-1 flex-col">
                  <span className="font-semibold text-ink">{isRunning ? `${ev.label}: opening draft…` : ev.label}</span>
                  <span className="text-sm text-muted">{ev.enabled ? ev.reason : ev.disabled_reason}</span>
                </span>
                {ev.entry_code && <span className="font-mono text-xs text-muted">{ev.entry_code}</span>}
                <ChevronIcon className="text-muted" />
              </button>
            );
          })}
        </div>
      )}
    </Panel>
  );
}
