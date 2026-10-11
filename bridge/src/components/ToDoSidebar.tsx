// Smart to-do: the reminders the ship server derives from its schedule and the log (GET /v1/todos).
// A reminder turns amber when it is due and red when it is late. Tapping one starts the matching PENDING
// draft in the Live logs column (or opens the screen it belongs to); nothing is signed or approved by a tap.

import { useRef, useState } from "react";
import { ShipServerUnreachable } from "../api/client";
import { useCreateQuickEntry, useTodos } from "../api/queries";
import type { TodoItem, TodoState } from "../api/types";
import { formatClock } from "../lib/format";
import { newRequestId } from "../lib/requestId";
import { useNow } from "../lib/useNow";
import { useWatchOfficer } from "../state/useWatchOfficer";
import { useDraftStore } from "../state/draftStore";
import { useViewStore, VIEWS, type View } from "../state/viewStore";
import { CheckIcon, ChevronIcon, ClockIcon, GearIcon } from "./icons";
import { Panel } from "./Panel";
import { StatusDot } from "./ui";
import { TodoScheduleDialog } from "./TodoScheduleDialog";

const STATE_STYLE: Record<TodoState, { box: string; time: string; word: string }> = {
  overdue: { box: "border-alarm/50 border-l-alarm bg-alarm/10", time: "text-alarm", word: "text-alarm" },
  due: { box: "border-caution/50 border-l-caution bg-caution/10", time: "text-caution", word: "text-caution" },
  upcoming: { box: "border-line border-l-line-strong bg-surface", time: "text-ink", word: "text-muted" },
  done: { box: "border-line border-l-ok bg-transparent opacity-70", time: "text-muted", word: "text-ok" },
};

/** "in 12 min", "due now", "35 min late", "done 08:12". */
export function whenText(item: TodoItem, now: Date, offsetMin: number): string {
  if (item.state === "done") return item.done_at ? `done ${formatClock(new Date(item.done_at), offsetMin).slice(0, 5)}` : "done";
  const min = Math.round((Date.parse(item.due_at) - now.getTime()) / 60_000);
  const span = (m: number) => (m >= 120 ? `${Math.floor(m / 60)} h ${m % 60 ? `${m % 60} min` : ""}`.trim() : `${m} min`);
  if (item.state === "overdue") return min < 0 ? `${span(-min)} late` : "overdue";
  if (item.state === "due") return min > 0 ? `due in ${span(min)}` : min === 0 ? "due now" : `${span(-min)} past`;
  return min >= 1 ? `in ${span(min)}` : "soon";
}

export function ToDoSidebar() {
  const query = useTodos();
  const now = useNow();
  const officer = useWatchOfficer();
  const openDraft = useDraftStore((s) => s.open);
  const setView = useViewStore((s) => s.setView);
  const create = useCreateQuickEntry();
  const busy = useRef(false);
  // A press that got no answer keeps its request_id, so pressing again cannot open a second draft.
  const unanswered = useRef(new Map<string, string>());
  const [notice, setNotice] = useState<{ tone: "ok" | "alarm"; text: string } | null>(null);
  const [schedule, setSchedule] = useState(false);

  async function press(item: TodoItem) {
    const a = item.action;
    setNotice(null);
    if (a.kind === "view") {
      if ((VIEWS as readonly string[]).includes(a.view ?? "")) setView(a.view as View);
      return;
    }
    if (a.kind === "form" && a.book && a.entry_code) {
      openDraft({ book: a.book, entryCode: a.entry_code, defaults: a.defaults, label: item.label });
      return;
    }
    if (a.kind === "quick_event" && a.quick_event) {
      if (busy.current) return;
      if (!officer) {
        setNotice({ tone: "alarm", text: "Choose the officer on watch under Pending approvals first. The draft is opened in their name." });
        return;
      }
      busy.current = true;
      const requestId = unanswered.current.get(item.todo_id) ?? newRequestId();
      unanswered.current.set(item.todo_id, requestId);
      try {
        const entry = await create.mutateAsync({ quick_event: a.quick_event, officer_id: officer.officer_id, request_id: requestId });
        unanswered.current.delete(item.todo_id);
        const at = formatClock(new Date(entry.current.occurred_at)).slice(0, 5);
        useDraftStore.getState().setOpened(`${entry.current.title} draft opened at ${at} Z. Check and sign it under Pending approvals.`);
      } catch (err) {
        if (err instanceof ShipServerUnreachable) {
          setNotice({ tone: "alarm", text: "Ship server unreachable. No draft was saved on this station; press again when the server answers." });
        } else {
          unanswered.current.delete(item.todo_id);
          setNotice({ tone: "alarm", text: `No draft opened: ${(err as Error).message}` });
        }
      } finally {
        busy.current = false;
      }
    }
  }

  return (
    <>
      {schedule && <TodoScheduleDialog onClose={() => setSchedule(false)} />}
      <Panel
        title="Smart to-do"
        icon={<ClockIcon />}
        query={query}
        count={(d) => d.items.filter((i) => i.state === "due" || i.state === "overdue").length}
        footnote="Reminders come from the ship's schedule and the log; a tap opens a pending draft for the officer to check and sign. The master sets the times."
      >
        {(data) => {
          const open = data.items.filter((i) => i.state !== "done");
          const done = data.items.filter((i) => i.state === "done");
          return (
            <div className="flex flex-col gap-2 px-4 pb-4">
              <div className="flex items-center justify-between text-xs text-muted">
                <span className="font-mono">Ship's time {formatClock(now, data.ship_time_offset_min).slice(0, 5)} LT</span>
                <button
                  type="button"
                  onClick={() => setSchedule(true)}
                  aria-label="Reminder times"
                  className="flex min-h-[2.75rem] items-center gap-1.5 rounded px-2 text-muted hover:bg-raised hover:text-ink focus-visible:shadow-focus focus-visible:outline-none"
                >
                  <GearIcon size={16} />
                  Times
                </button>
              </div>
              {notice && (
                <p role={notice.tone === "alarm" ? "alert" : "status"} className={`rounded border px-3 py-2 text-sm ${notice.tone === "alarm" ? "border-alarm/50 bg-alarm/10 text-alarm" : "border-ok/50 bg-ok/10 text-ok"}`}>
                  {notice.text}
                </p>
              )}
              {open.length === 0 && done.length === 0 && (
                <p className="rounded-lg border border-dashed border-line-strong px-4 py-4 text-sm text-muted">
                  No reminders. Every rule is switched off, or the master has not set a schedule yet.
                </p>
              )}
              <ul className="flex flex-col gap-2">
                {open.map((item) => (
                  <TodoRow key={item.todo_id} item={item} now={now} offset={data.ship_time_offset_min} onPress={press} />
                ))}
              </ul>
              {done.length > 0 && (
                <>
                  <p className="mt-1 text-label uppercase text-muted">Done</p>
                  <ul className="flex flex-col gap-2">
                    {done.map((item) => (
                      <TodoRow key={item.todo_id} item={item} now={now} offset={data.ship_time_offset_min} onPress={press} />
                    ))}
                  </ul>
                </>
              )}
            </div>
          );
        }}
      </Panel>
    </>
  );
}

function TodoRow({ item, now, offset, onPress }: { item: TodoItem; now: Date; offset: number; onPress: (i: TodoItem) => void }) {
  const st = STATE_STYLE[item.state];
  const hint = item.action.kind === "view" ? "Opens the screen" : item.action.kind === "quick_event" ? "Opens a draft now" : "Starts a draft";
  return (
    <li>
      <button
        type="button"
        data-state={item.state}
        onClick={() => onPress(item)}
        title={`${hint}. ${item.detail}`}
        className={`flex min-h-touch w-full items-center gap-3 rounded border border-l-4 px-3 py-2.5 text-left transition-colors duration-100 hover:bg-raised focus-visible:shadow-focus focus-visible:outline-none ${st.box}`}
      >
        <span className={`num w-12 shrink-0 text-base font-semibold ${st.time}`}>
          {item.state === "done" ? <CheckIcon size={20} className="text-ok" /> : formatClock(new Date(item.due_at), offset).slice(0, 5)}
        </span>
        <span className="flex min-w-0 flex-1 flex-col">
          <span className={`font-semibold leading-tight ${item.state === "done" ? "text-muted line-through" : "text-ink"}`}>{item.label}</span>
          <span className={`truncate text-xs ${st.word}`}>
            {(item.state === "overdue" || item.state === "due") && (
              <StatusDot health={item.state === "overdue" ? "alarm" : "caution"} className="mr-1.5 align-middle" />
            )}
            {whenText(item, now, offset)}
            {item.detail ? <span className="text-muted"> · {item.detail}</span> : null}
          </span>
        </span>
        {item.state !== "done" && <ChevronIcon className="shrink-0 text-muted" />}
      </button>
    </li>
  );
}
