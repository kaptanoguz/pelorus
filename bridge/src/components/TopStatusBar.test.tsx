import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { BridgeStatus } from "../api/types";
import { TopStatusBar, nextEta, type TopStatusBarProps } from "./TopStatusBar";

const now = new Date("2026-10-07T08:31:05Z");

const status: BridgeStatus = {
  vessel: { name: "MV DEMO VESSEL", imo: "9000001", flag: "TUR", vessel_type: "Cargo vessel", ship_time_offset_min: 180 },
  officer_on_watch: null,
  nav: {
    status: "captured",
    captured_at: now.toISOString(),
    feed: "nmea0183://bridge-gps-1",
    latitude: 36.512,
    longitude: 27.204,
    sog_kn: 12.4,
    heading_deg: 47,
  },
  sync: { state: "online", last_success_at: now.toISOString(), unsent_events: 0, detail: null },
};

const props = (over: Partial<TopStatusBarProps> = {}): TopStatusBarProps => ({
  now,
  status,
  statusAt: now.getTime() - 1000,
  serverReachable: true,
  navStaleMs: 10_000,
  ...over,
});

describe("TopStatusBar", () => {
  it("shows vessel, UTC, ship's time, position, SOG and HDG", () => {
    const { container } = render(<TopStatusBar {...props()} />);
    const text = container.textContent ?? "";
    expect(screen.getByText("MV DEMO VESSEL")).toBeTruthy();
    expect(text).toContain("08:31:05Z");
    expect(text).toContain("Ship time 11:31 · ZD −3");
    expect(screen.getByText("36°30.720′N")).toBeTruthy();
    expect(screen.getByText("027°12.240′E")).toBeTruthy();
    expect(text).toContain("12.4kn");
    expect(screen.getByText("047.0°")).toBeTruthy();
    expect(screen.getByText("All feeds OK")).toBeTruthy();
  });

  it("says NO FEED with the reason and shows no position", () => {
    const noFeed: BridgeStatus = { ...status, nav: { status: "no_feed", reason: "No sentences for 12 s" } };
    render(<TopStatusBar {...props({ status: noFeed })} />);
    expect(screen.getByText("NO FEED")).toBeTruthy();
    expect(screen.getByText("No sentences for 12 s")).toBeTruthy();
    expect(screen.queryByText(/′N/)).toBeNull();
  });

  it("never shows a cached position as current when the ship server is down", () => {
    render(<TopStatusBar {...props({ serverReachable: false, statusAt: now.getTime() - 120_000 })} />);
    expect(screen.queryByText("36°30.720′N")).toBeNull();
    expect(screen.queryByText("12.4")).toBeNull();
    expect(screen.getByText("NO DATA")).toBeTruthy();
    expect(screen.getByRole("status").textContent).toBe("Ship server offline · last data 2 min ago");
    // Vessel name and clocks stay.
    expect(screen.getByText("MV DEMO VESSEL")).toBeTruthy();
    expect(screen.getByText(/08:31:05/)).toBeTruthy();
  });

  it("blanks navigation that is older than the stale limit", () => {
    render(<TopStatusBar {...props({ statusAt: now.getTime() - 30_000 })} />);
    expect(screen.queryByText("12.4")).toBeNull();
    expect(screen.getByText("Ship server silent for 30 s")).toBeTruthy();
  });

  it("shows queued events when office sync is offline and an alert when halted", () => {
    const offline = { ...status, sync: { ...status.sync, state: "offline" as const, unsent_events: 12 } };
    const { rerender } = render(<TopStatusBar {...props({ status: offline })} />);
    expect(screen.getByText("Office sync offline · 12 queued")).toBeTruthy();

    const halted = { ...status, sync: { ...status.sync, state: "halted" as const, detail: "Chain diverged" } };
    rerender(<TopStatusBar {...props({ status: halted })} />);
    expect(screen.getByRole("alert").textContent).toContain("halted");
  });

  it("flags a PC clock that drifts from GNSS", () => {
    const drift = { ...status, nav: { ...status.nav, system_clock_offset_s: 4.2 } };
    render(<TopStatusBar {...props({ status: drift })} />);
    expect(screen.getByText(/PC clock \+4\.2 s vs GNSS/)).toBeTruthy();
  });

  it("shows no health percentage, only the feeds it can see", () => {
    const { container } = render(<TopStatusBar {...props()} />);
    expect(container.textContent).not.toMatch(/\d%/);
    for (const feed of ["Server", "NMEA", "GPS", "Sync"]) expect(screen.getByText(feed)).toBeTruthy();
  });

  it("ETA comes from the voyage plan, as typed, in ship's time", () => {
    const plan = { voyage_no: "18/26", ports: [], planned_by_name: "X", planned_at: now.toISOString(), eta_at: "2026-10-14T17:30:00Z" };
    const { container } = render(<TopStatusBar {...props({ voyage: { plan, steps: [], next: null } })} />);
    expect(container.textContent).toContain("14-Oct-2026 20:30 LT");
  });

  it("says plainly when there is no plan or no ETA in it", () => {
    const a = render(<TopStatusBar {...props({ voyage: { plan: null, steps: [], next: null } })} />);
    expect(a.container.textContent).toContain("No voyage plan entered");
    a.unmount();
    const plan = { voyage_no: null, ports: [], planned_by_name: "X", planned_at: now.toISOString() };
    const b = render(<TopStatusBar {...props({ voyage: { plan, steps: [], next: null } })} />);
    expect(b.container.textContent).toContain("ETA not entered in the plan");
  });
});

describe("nextEta", () => {
  const plan = (ports: { name: string; eta_at?: string }[], eta_at?: string) => ({
    plan: { voyage_no: null, ports: ports.map((p) => ({ ...p, purposes: ["load" as const] })), planned_by_name: "X", planned_at: "2026-10-01T00:00:00Z", eta_at },
    steps: [],
    next: null,
  });
  const now = new Date("2026-10-12T00:00:00Z");

  it("is the next port whose ETA is still ahead", () => {
    const v = plan([{ name: "A", eta_at: "2026-10-10T00:00:00Z" }, { name: "B", eta_at: "2026-10-13T00:00:00Z" }, { name: "C", eta_at: "2026-10-15T00:00:00Z" }], "2026-10-16T00:00:00Z");
    expect(nextEta(v, now)).toEqual({ at: "2026-10-13T00:00:00Z", port: "B" });
  });

  it("falls back to the voyage ETA, and to nothing", () => {
    expect(nextEta(plan([{ name: "A" }], "2026-10-16T00:00:00Z"), now)).toEqual({ at: "2026-10-16T00:00:00Z", port: null });
    expect(nextEta(plan([{ name: "A" }]), now)).toBeNull();
    expect(nextEta(null, now)).toBeNull();
  });
});
