import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type {
  FleetApi,
  FleetCountersignOverdue,
  FleetEntry,
  FleetLogbook,
  FleetMissingWatches,
  FleetOverview,
  FleetUnreadOrders,
  FleetVessel,
} from "../api/fleet";
import { FleetDashboard } from "./FleetDashboard";

const NOW = new Date("2026-10-07T12:00:00Z");
const HASH = "a".repeat(64);

const vessels: FleetVessel[] = [
  { vessel_id: "9876543", name: "MV Pelorus Trader", mirror_head: { sequence: 12, hash: HASH }, last_received_at: "2026-10-07T11:50:00Z" },
  { vessel_id: "9000001", name: "MV Aegean Star", mirror_head: { sequence: 0, hash: "0".repeat(64) }, last_received_at: null },
];

const entry = (over: Partial<FleetEntry> = {}): FleetEntry => ({
  entry_id: crypto.randomUUID(),
  revision: 1,
  status: "signed",
  entry_code: "HOURLY_POSITION",
  title: "Hourly position",
  occurred_at: "2026-10-07T04:00:00Z",
  fields: { course: { value: 270, unit: "deg", source: "officer", source_ref: null } },
  remarks: "",
  latitude: 40.9712,
  longitude: 28.7891,
  nmea_status: "captured",
  signature: { signer_name: "E. Altun", signer_rank: "second_officer", signed_at: "2026-10-07T04:05:00Z", sign_hash: HASH },
  office_revisions: 0,
  ...over,
});

const log = (over: Partial<FleetLogbook> = {}): FleetLogbook => ({
  vessel_id: "9876543",
  book_type: "deck",
  start: "2026-10-01",
  end: "2026-10-07",
  utc_offset_min: 0,
  signed_only: true,
  mirror_head: { sequence: 12, hash: HASH },
  last_received_at: "2026-10-07T11:50:00Z",
  pages: [
    {
      date: "2026-10-06",
      entries: [entry({ occurred_at: "2026-10-06T08:00:00Z" })],
      unsigned_count: 0,
      countersign_state: "stale",
      countersignature: { master_name: "K. Demir", master_rank: "master", signed_at: "2026-10-06T23:00:00Z", sign_hash: HASH },
    },
    {
      date: "2026-10-07",
      entries: [entry()],
      unsigned_count: 2,
      countersign_state: "valid",
      countersignature: { master_name: "K. Demir", master_rank: "master", signed_at: "2026-10-07T10:00:00Z", sign_hash: HASH },
    },
  ],
  ...over,
});

const overviewData = (): FleetOverview => ({
  generated_at: "2026-10-07T12:00:00Z",
  days: 7,
  grace_hours: 24,
  unread_after_min: 120,
  sync_stale_hours: 24,
  vessels: [
    { ...(vessels[0] as FleetVessel), utc_offset_min: 0, sync_stale: false, missing_watches: 2, countersign_overdue: 1, unread_orders: 1, not_synced_yet: 1, urgent: 4 },
    { ...(vessels[1] as FleetVessel), utc_offset_min: 0, sync_stale: true, missing_watches: 0, countersign_overdue: 0, unread_orders: 0, not_synced_yet: 6, urgent: 0 },
  ],
});

const overdueData = (over: Partial<FleetCountersignOverdue> = {}): FleetCountersignOverdue => ({
  vessel_id: "9876543",
  start: "2026-10-01",
  end: "2026-10-07",
  utc_offset_min: 0,
  grace_hours: 24,
  last_received_at: "2026-10-07T11:50:00Z",
  alerts: [
    { book: "engine", ship_date: "2026-10-04", deadline: "2026-10-06T00:00:00Z", reason: "not_countersigned", unsigned_count: 0, entry_count: 5, after_last_sync: false },
    { book: "engine", ship_date: "2026-10-05", deadline: "2026-10-07T00:00:00Z", reason: "stale", unsigned_count: 0, entry_count: 4, after_last_sync: true },
  ],
  ...over,
});

const unreadData = (over: Partial<FleetUnreadOrders> = {}): FleetUnreadOrders => ({
  vessel_id: "9876543",
  utc_offset_min: 0,
  unread_after_min: 120,
  last_received_at: "2026-10-07T11:50:00Z",
  alerts: [
    { order_id: "o1", kind: "night", title: "Night orders", valid_on: "2026-10-06", issued_by_name: "K. Demir", issued_at: "2026-10-06T20:00:00Z", due_at: "2026-10-06T22:00:00Z", after_last_sync: false },
  ],
  ...over,
});

const watchAlerts = (over: Partial<FleetMissingWatches> = {}): FleetMissingWatches => ({
  vessel_id: "9876543",
  start: "2026-10-01",
  end: "2026-10-07",
  utc_offset_min: 0,
  mirror_head: { sequence: 12, hash: HASH },
  last_received_at: "2026-10-07T11:50:00Z",
  alerts: [
    { book: "deck", watch: "08-12", starts_at: "2026-10-06T08:00:00Z", ends_at: "2026-10-06T12:00:00Z", ship_date: "2026-10-06", after_last_sync: false },
    { book: "engine", watch: "20-24", starts_at: "2026-10-06T20:00:00Z", ends_at: "2026-10-07T00:00:00Z", ship_date: "2026-10-06", after_last_sync: false },
    { book: "deck", watch: "08-12", starts_at: "2026-10-07T08:00:00Z", ends_at: "2026-10-07T12:00:00Z", ship_date: "2026-10-07", after_last_sync: true },
  ],
  ...over,
});

function setup(api: Partial<FleetApi> = {}, view: "overview" | "logbook" | "alerts" = "logbook") {
  const full: FleetApi = {
    getVessels: vi.fn(async () => vessels),
    getLogbook: vi.fn(async () => log()),
    getMissingWatches: vi.fn(async () => watchAlerts()),
    getOverview: vi.fn(async () => overviewData()),
    getCountersignOverdue: vi.fn(async () => overdueData()),
    getUnreadOrders: vi.fn(async () => unreadData()),
    ...api,
  };
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <FleetDashboard api={full} now={NOW} initialView={view} />
    </QueryClientProvider>,
  );
  return full;
}

describe("FleetDashboard", () => {
  it("lists the fleet and opens the first vessel's deck log for the last seven days", async () => {
    const api = setup();
    expect(await screen.findByText("06-OCT-2026")).toBeTruthy();
    expect(api.getLogbook).toHaveBeenCalledWith({
      vesselId: "9876543",
      book: "deck",
      from: "2026-10-01",
      to: "2026-10-07",
      utcOffsetMin: 0,
      signedOnly: true,
    });
    const nav = screen.getByRole("navigation", { name: "Vessels" });
    expect(within(nav).getByText("MV Aegean Star")).toBeTruthy();
    expect(within(nav).getByText(/never/)).toBeTruthy();
  });

  it("never shows a stale countersignature as valid", async () => {
    setup();
    expect(await screen.findByText(/NOT VALID: page changed/)).toBeTruthy();
    expect(screen.getAllByText("Countersigned")).toHaveLength(2); // stat label + the one valid page
    expect(screen.getByText(/2 entries awaiting signature \(not shown\)/)).toBeTruthy();
  });

  it("switches vessel and book", async () => {
    const api = setup();
    await screen.findByText("06-OCT-2026");
    fireEvent.click(screen.getByText("MV Aegean Star"));
    fireEvent.change(screen.getByLabelText("Book"), { target: { value: "orb_part_i" } });
    await vi.waitFor(() =>
      expect(api.getLogbook).toHaveBeenLastCalledWith(expect.objectContaining({ vesselId: "9000001", book: "orb_part_i" })),
    );
  });

  it("refuses a period over 31 days without asking the server", async () => {
    const api = setup();
    await screen.findByText("06-OCT-2026");
    const calls = vi.mocked(api.getLogbook).mock.calls.length;
    fireEvent.change(screen.getByLabelText("From (ship's date)"), { target: { value: "2026-08-01" } });
    expect(screen.getByText("At most 31 days at a time")).toBeTruthy();
    expect(vi.mocked(api.getLogbook).mock.calls.length).toBe(calls);
  });

  it("shows the server's error", async () => {
    setup({ getLogbook: vi.fn(async () => Promise.reject(new Error("office token missing or wrong"))) });
    expect(await screen.findByText("office token missing or wrong")).toBeTruthy();
  });

  it("lists missing watches, keeping the ones the ship may not have synced apart", async () => {
    const api = setup({ getCountersignOverdue: vi.fn(async () => overdueData({ alerts: [] })) }, "logbook");
    await screen.findByText("06-OCT-2026");
    fireEvent.click(screen.getByRole("tab", { name: "Alerts" }));
    expect(await screen.findByText("20:00–24:00")).toBeTruthy();
    expect(api.getMissingWatches).toHaveBeenCalledWith({ vesselId: "9876543", from: "2026-10-01", to: "2026-10-07", utcOffsetMin: 0 });
    expect(screen.getAllByText("No entry")).toHaveLength(2);
    expect(screen.getAllByText("Not synced yet")).toHaveLength(2); // stat label + the one row
    expect(screen.getByText("Engine Log", { selector: "td" })).toBeTruthy();
  });

  it("says so when every finished watch has an entry", async () => {
    setup({ getMissingWatches: vi.fn(async () => watchAlerts({ alerts: [] })) });
    await screen.findByText("06-OCT-2026");
    fireEvent.click(screen.getByRole("tab", { name: "Alerts" }));
    expect(await screen.findByText(/has an entry/)).toBeTruthy();
  });

  it("asks again in the ship's new time zone", async () => {
    const api = setup();
    await screen.findByText("06-OCT-2026");
    fireEvent.click(screen.getByRole("tab", { name: "Alerts" }));
    await screen.findByText("20:00–24:00");
    fireEvent.change(screen.getByLabelText("Ship's time"), { target: { value: "180" } });
    await vi.waitFor(() => expect(api.getMissingWatches).toHaveBeenLastCalledWith(expect.objectContaining({ utcOffsetMin: 180 })));
  });

  it("opens on the fleet overview: last sync, urgent alerts and stale sync per ship", async () => {
    setup({}, "overview");
    const row = (await screen.findByText("MV Pelorus Trader", { selector: "button" })).closest("tr")!;
    expect(within(row).getByText("10 min ago")).toBeTruthy();
    expect(within(row).getByText("4")).toBeTruthy(); // urgent
    const other = screen.getByText("MV Aegean Star", { selector: "button" }).closest("tr")!;
    expect(within(other).getByText("Sync stale")).toBeTruthy();
    expect(within(other).getByText("never")).toBeTruthy();
    const nav = screen.getByRole("navigation", { name: "Vessels" });
    expect(within(nav).getByTitle("Urgent alerts").textContent).toBe("4");
    expect(within(nav).getByText(/stale/)).toBeTruthy();
  });

  it("passes the ship's own clock to the overview", async () => {
    const api = setup({}, "alerts");
    await screen.findByText("20:00–24:00");
    fireEvent.change(screen.getByLabelText("Ship's time"), { target: { value: "180" } });
    await vi.waitFor(() => expect(api.getOverview).toHaveBeenLastCalledWith({ "9876543": 180 }));
  });

  it("opens a ship's alerts from the overview", async () => {
    const api = setup({}, "overview");
    fireEvent.click(await screen.findByText("MV Aegean Star", { selector: "button" }));
    await vi.waitFor(() => expect(api.getMissingWatches).toHaveBeenCalledWith(expect.objectContaining({ vesselId: "9000001" })));
  });

  it("lists overdue countersignatures and unread orders, keeping unsynced ones apart", async () => {
    const api = setup({}, "alerts");
    expect(await screen.findByText("Not countersigned")).toBeTruthy();
    expect(api.getCountersignOverdue).toHaveBeenCalledWith({ vesselId: "9876543", from: "2026-10-01", to: "2026-10-07", utcOffsetMin: 0 });
    expect(screen.getByText(/Page changed after countersignature: NOT VALID/)).toBeTruthy();
    expect(screen.getByText("Overdue")).toBeTruthy();
    expect(await screen.findByText("Night orders")).toBeTruthy();
    expect(screen.getByText("Not read")).toBeTruthy();
    expect(api.getUnreadOrders).toHaveBeenCalledWith({ vesselId: "9876543", utcOffsetMin: 0 });
  });

  it("says so when nothing is overdue or unread", async () => {
    setup({ getCountersignOverdue: vi.fn(async () => overdueData({ alerts: [] })), getUnreadOrders: vi.fn(async () => unreadData({ alerts: [] })) }, "alerts");
    expect(await screen.findByText(/waiting for a countersignature past 24 h/)).toBeTruthy();
    expect(await screen.findByText(/Every order in force has been read/)).toBeTruthy();
  });
});
