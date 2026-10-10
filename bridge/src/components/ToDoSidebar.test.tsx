import { QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { makeQueryClient } from "../api/queries";
import { mockBridgeApi, resetMockQueue } from "../api/mock";
import type { TodoItem, TodoList } from "../api/types";
import { useDraftStore } from "../state/draftStore";
import { useWatchStore } from "../state/watchStore";
import { useViewStore } from "../state/viewStore";
import { ToDoSidebar, whenText } from "./ToDoSidebar";
import { parseRuleText } from "./TodoScheduleDialog";

const NOW = new Date("2026-10-10T09:05:00Z");

function item(over: Partial<TodoItem>): TodoItem {
  return {
    todo_id: "x@1",
    rule_id: "x",
    label: "Thing",
    detail: "",
    state: "upcoming",
    due_at: "2026-10-10T10:00:00Z",
    done_at: null,
    source: "schedule",
    book: "deck",
    action: { kind: "form", quick_event: null, book: "deck", entry_code: "HOURLY_POS", defaults: {}, view: null },
    ...over,
  };
}

function serve(items: TodoItem[]) {
  const list: TodoList = { generated_at: NOW.toISOString(), ship_time_offset_min: 0, items };
  vi.spyOn(mockBridgeApi, "getTodos").mockResolvedValue(list);
}

function renderSidebar() {
  render(
    <QueryClientProvider client={makeQueryClient()}>
      <ToDoSidebar />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  useWatchStore.setState({ officerId: null });
  useDraftStore.setState({ request: null, opened: null });
});
afterEach(() => {
  vi.restoreAllMocks();
  resetMockQueue();
});

describe("smart to-do", () => {
  it("says what is late, due and coming, and what is done", () => {
    expect(whenText(item({ state: "overdue", due_at: "2026-10-10T08:30:00Z" }), NOW, 0)).toBe("35 min late");
    expect(whenText(item({ state: "due", due_at: "2026-10-10T09:15:00Z" }), NOW, 0)).toBe("due in 10 min");
    expect(whenText(item({ state: "upcoming", due_at: "2026-10-10T11:35:00Z" }), NOW, 0)).toBe("in 2 h 30 min");
    expect(whenText(item({ state: "done", done_at: "2026-10-10T08:12:00Z" }), NOW, 0)).toBe("done 08:12");
  });

  it("shows ship's time and marks each state", async () => {
    serve([
      item({ todo_id: "a", label: "Daily GMDSS test", state: "overdue", due_at: "2026-10-10T08:30:00Z" }),
      item({ todo_id: "b", label: "Hourly position", state: "due", due_at: "2026-10-10T09:00:00Z" }),
      item({ todo_id: "c", label: "Watch handover", state: "upcoming", due_at: "2026-10-10T12:00:00Z" }),
      item({ todo_id: "d", label: "Noon", state: "done", done_at: "2026-10-10T08:12:00Z" }),
    ]);
    renderSidebar();
    const row = async (label: string) => (await screen.findByText(label)).closest("button")!;
    expect((await row("Daily GMDSS test")).dataset.state).toBe("overdue");
    expect((await row("Hourly position")).dataset.state).toBe("due");
    expect((await row("Watch handover")).dataset.state).toBe("upcoming");
    expect((await row("Noon")).dataset.state).toBe("done");
    expect(screen.getByText("08:30")).toBeTruthy();
  });

  it("starts the form of the tapped reminder in the live logs, with its defaults", async () => {
    serve([
      item({
        label: "Daily GMDSS test",
        state: "overdue",
        action: { kind: "form", quick_event: null, book: "gmdss", entry_code: "GMDSS_TEST", defaults: { test: "Daily test" }, view: null },
      }),
    ]);
    renderSidebar();
    fireEvent.click((await screen.findByText("Daily GMDSS test")).closest("button")!);
    const req = useDraftStore.getState().request;
    expect(req).toMatchObject({ book: "gmdss", entryCode: "GMDSS_TEST", defaults: { test: "Daily test" }, label: "Daily GMDSS test" });
  });

  it("opens a quick-event draft for End of sea passage, in the officer's name", async () => {
    useWatchStore.setState({ officerId: "demo-2o" });
    serve([
      item({
        label: "End of sea passage",
        state: "due",
        source: "voyage",
        action: { kind: "quick_event", quick_event: "END_OF_SEA_PASSAGE", book: null, entry_code: null, defaults: {}, view: null },
      }),
    ]);
    renderSidebar();
    await waitFor(async () => expect((await mockBridgeApi.getCrew()).length).toBeGreaterThan(0));
    fireEvent.click((await screen.findByText("End of sea passage")).closest("button")!);
    await waitFor(() => expect(useDraftStore.getState().opened).toMatch(/draft opened at \d\d:\d\d Z/));
    const drafts = (await mockBridgeApi.getPendingEntries()).filter((e) => e.current.origin_ref.kind === "quick_event");
    expect(drafts).toHaveLength(1);
    expect(drafts[0]!.current.author_id).toBe("demo-2o");
  });

  it("asks for the officer on watch before a quick event, and opens nothing", async () => {
    serve([
      item({
        label: "End of sea passage",
        state: "due",
        action: { kind: "quick_event", quick_event: "END_OF_SEA_PASSAGE", book: null, entry_code: null, defaults: {}, view: null },
      }),
    ]);
    renderSidebar();
    fireEvent.click((await screen.findByText("End of sea passage")).closest("button")!);
    expect((await screen.findByRole("alert")).textContent).toMatch(/Choose the officer on watch/);
    expect(await mockBridgeApi.getPendingEntries()).not.toContainEqual(expect.objectContaining({ current: expect.objectContaining({ entry_code: "EOSP" }) }));
  });

  it("opens the screen a view reminder belongs to", async () => {
    serve([item({ label: "Tank soundings", state: "overdue", action: { kind: "view", quick_event: null, book: null, entry_code: null, defaults: {}, view: "tanks" } })]);
    renderSidebar();
    fireEvent.click((await screen.findByText("Tank soundings")).closest("button")!);
    expect(useViewStore.getState().view).toBe("tanks");
  });

  it("says so when there is nothing to remind", async () => {
    serve([]);
    renderSidebar();
    expect(await screen.findByText(/No reminders/)).toBeTruthy();
  });
});

describe("reminder times typed by the master", () => {
  it("accepts clock times and 'every n h'", () => {
    expect(parseRuleText("09:00, 21:30")).toEqual({ times: ["09:00", "21:30"], every_hours: null });
    expect(parseRuleText("every 2 h")).toEqual({ times: [], every_hours: 2 });
  });
  it("refuses the rest", () => {
    expect(parseRuleText("9am")).toHaveProperty("error");
    expect(parseRuleText("25:00")).toHaveProperty("error");
    expect(parseRuleText("every 13 h")).toHaveProperty("error");
    expect(parseRuleText("")).toHaveProperty("error");
  });
});
