import { QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { makeQueryClient } from "../api/queries";
import { mockBridgeApi, resetMockQueue, setMockFaults } from "../api/mock";
import { newRequestId } from "../lib/requestId";
import { useWatchStore } from "../state/watchStore";
import { PendingQueuePanel } from "./panels";
import { QuickEventsPanel } from "./QuickEventsPanel";

function renderDashboard() {
  const client = makeQueryClient();
  render(
    <QueryClientProvider client={client}>
      <PendingQueuePanel />
      <QuickEventsPanel />
    </QueryClientProvider>,
  );
  return client;
}

const button = async (label: string) => (await screen.findByText(label)).closest("button")!;
const quickDrafts = async () => (await mockBridgeApi.getPendingEntries()).filter((e) => e.current.origin_ref.kind === "quick_event");

beforeEach(() => useWatchStore.setState({ officerId: null }));
afterEach(() => {
  setMockFaults(null);
  resetMockQueue();
});

describe("quick actions", () => {
  it("open a pending deck draft that shows under Pending approvals", async () => {
    useWatchStore.setState({ officerId: "demo-2o" });
    renderDashboard();
    await screen.findByText("Steering gear tested before arrival");
    await waitFor(async () => expect((await button("Pilot on board")).disabled).toBe(false));

    fireEvent.click(await button("Pilot on board"));
    expect(await screen.findByText("Pilot on board: opening draft…")).toBeTruthy();

    expect((await screen.findByRole("status")).textContent).toMatch(/Pilot on board draft opened at \d\d:\d\d Z/);
    const card = (await screen.findAllByText("Pilot on board")).map((n) => n.closest("li")).find(Boolean)!;
    expect(within(card).getByText("POB")).toBeTruthy();
    expect(within(card).getByText("pending")).toBeTruthy();
    const drafts = await quickDrafts();
    expect(drafts).toHaveLength(1);
    expect(drafts[0]!.current.author_id).toBe("demo-2o");
    expect(drafts[0]!.current.nmea_snapshot.status).toBe("captured");
  });

  it("a double press opens one draft", async () => {
    useWatchStore.setState({ officerId: "demo-2o" });
    renderDashboard();
    await waitFor(async () => expect((await button("Standby engine")).disabled).toBe(false));
    const b = await button("Standby engine");
    fireEvent.click(b);
    fireEvent.click(b);
    await screen.findByText(/Stand by engine draft opened/);
    expect(await quickDrafts()).toHaveLength(1);
  });

  it("ask for the officer on watch first", async () => {
    renderDashboard();
    await waitFor(async () => expect((await button("Pilot on board")).disabled).toBe(false));
    fireEvent.click(await button("Pilot on board"));
    expect((await screen.findByRole("alert")).textContent).toMatch(/Choose the officer on watch/);
    expect(await quickDrafts()).toHaveLength(0);
  });

  it("say so when the ship server does not answer, and queue nothing", async () => {
    useWatchStore.setState({ officerId: "demo-2o" });
    renderDashboard();
    await waitFor(async () => expect((await button("End of sea passage")).disabled).toBe(false));
    setMockFaults(["server-down"]);
    fireEvent.click(await button("End of sea passage"));
    expect((await screen.findByRole("alert")).textContent).toMatch(/Ship server unreachable/);
    setMockFaults(null);
    expect(await quickDrafts()).toHaveLength(0);
  });

  it("record the missing feed on the draft instead of an old position", async () => {
    useWatchStore.setState({ officerId: "demo-2o" });
    setMockFaults(["no-fix"]);
    renderDashboard();
    await waitFor(async () => expect((await button("Pilot on board")).disabled).toBe(false));
    fireEvent.click(await button("Pilot on board"));
    await screen.findByText(/Pilot on board draft opened/);
    const [draft] = await quickDrafts();
    expect(draft!.current.nmea_snapshot.status).toBe("no_fix");
    expect(draft!.current.fields.latitude!.value).toBeNull();
    expect(draft!.current.fields.latitude!.source_ref).toMatch(/^unavailable: /);
  });

  it("leave buttons with no clear log book disabled, with the reason", async () => {
    renderDashboard();
    const b = await button("Safety drill");
    expect(b.disabled).toBe(true);
    expect(b.title).not.toBe("");
  });

  it("opens the bunkering form from the deck log, as the ship server does", async () => {
    renderDashboard();
    expect((await button("Bunker operation")).disabled).toBe(false);
  });
});

describe("newRequestId", () => {
  it("makes a v4 UUID without randomUUID (plain http on the ship LAN)", () => {
    const insecure = { getRandomValues: crypto.getRandomValues.bind(crypto) } as Pick<Crypto, "getRandomValues">;
    const id = newRequestId(insecure);
    expect(id).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
  });
});
