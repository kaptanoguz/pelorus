import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { FleetApi, FleetEntry, FleetLogbook, FleetMissingWatches, FleetVessel } from "../api/fleet";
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

function setup(api: Partial<FleetApi> = {}) {
  const full: FleetApi = {
    getVessels: vi.fn(async () => vessels),
    getLogbook: vi.fn(async () => log()),
    getMissingWatches: vi.fn(async () => watchAlerts()),
    ...api,
  };
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <FleetDashboard api={full} now={NOW} />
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
    expect(within(nav).getByText("never")).toBeTruthy();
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
    const api = setup();
    await screen.findByText("06-OCT-2026");
    fireEvent.click(screen.getByRole("tab", { name: "Missing watch alerts" }));
    expect(await screen.findByText("20:00–24:00")).toBeTruthy();
    expect(api.getMissingWatches).toHaveBeenCalledWith({ vesselId: "9876543", from: "2026-10-01", to: "2026-10-07", utcOffsetMin: 0 });
    expect(screen.getAllByText("No entry")).toHaveLength(2);
    expect(screen.getAllByText("Not synced yet")).toHaveLength(2); // stat label + the one row
    expect(screen.getByText("Engine Log", { selector: "td" })).toBeTruthy();
  });

  it("says so when every finished watch has an entry", async () => {
    setup({ getMissingWatches: vi.fn(async () => watchAlerts({ alerts: [] })) });
    await screen.findByText("06-OCT-2026");
    fireEvent.click(screen.getByRole("tab", { name: "Missing watch alerts" }));
    expect(await screen.findByText(/has an entry/)).toBeTruthy();
  });

  it("asks again in the ship's new time zone", async () => {
    const api = setup();
    await screen.findByText("06-OCT-2026");
    fireEvent.click(screen.getByRole("tab", { name: "Missing watch alerts" }));
    await screen.findByText("20:00–24:00");
    fireEvent.change(screen.getByLabelText("Ship's time"), { target: { value: "180" } });
    await vi.waitFor(() => expect(api.getMissingWatches).toHaveBeenLastCalledWith(expect.objectContaining({ utcOffsetMin: 180 })));
  });
});
