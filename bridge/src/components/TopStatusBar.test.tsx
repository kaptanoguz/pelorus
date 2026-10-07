import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { BridgeStatus } from "../api/types";
import { useThemeStore } from "../state/themeStore";
import { TopStatusBar, type TopStatusBarProps } from "./TopStatusBar";

const now = new Date("2026-10-07T08:31:05Z");

const status: BridgeStatus = {
  vessel: { name: "MV DEMO VESSEL", imo: "9000001", ship_time_offset_min: 180 },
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
    render(<TopStatusBar {...props()} />);
    expect(screen.getByText("MV DEMO VESSEL")).toBeTruthy();
    expect(screen.getByText("08:31:05Z")).toBeTruthy();
    expect(screen.getByText("11:31:05")).toBeTruthy();
    expect(screen.getByText("Ship time · ZD −3")).toBeTruthy();
    expect(screen.getByText("36°30.720′N 027°12.240′E")).toBeTruthy();
    expect(screen.getByText("12.4 kn")).toBeTruthy();
    expect(screen.getByText("047.0°")).toBeTruthy();
    expect(screen.getByText("Connected")).toBeTruthy();
    expect(screen.getByText("Online")).toBeTruthy();
  });

  it("says NO FEED with the reason and shows no position", () => {
    const noFeed: BridgeStatus = { ...status, nav: { status: "no_feed", reason: "No sentences for 12 s" } };
    render(<TopStatusBar {...props({ status: noFeed })} />);
    expect(screen.getByText("NO FEED")).toBeTruthy();
    expect(screen.getByText("No sentences for 12 s")).toBeTruthy();
    expect(screen.queryByText(/°.*′N/)).toBeNull();
  });

  it("never shows a cached position as current when the ship server is down", () => {
    render(<TopStatusBar {...props({ serverReachable: false, statusAt: now.getTime() - 120_000 })} />);
    expect(screen.queryByText("36°30.720′N 027°12.240′E")).toBeNull();
    expect(screen.queryByText("12.4 kn")).toBeNull();
    expect(screen.getByText("NO DATA")).toBeTruthy();
    expect(screen.getByRole("status").textContent).toBe("Offline · 2 min");
    // Vessel name and clocks stay.
    expect(screen.getByText("MV DEMO VESSEL")).toBeTruthy();
    expect(screen.getByText("08:31:05Z")).toBeTruthy();
  });

  it("blanks navigation that is older than the stale limit", () => {
    render(<TopStatusBar {...props({ statusAt: now.getTime() - 30_000 })} />);
    expect(screen.queryByText("12.4 kn")).toBeNull();
    expect(screen.getByText("Ship server silent for 30 s")).toBeTruthy();
  });

  it("shows queued events when office sync is offline and an alert when halted", () => {
    const offline = { ...status, sync: { ...status.sync, state: "offline" as const, unsent_events: 12 } };
    const { rerender } = render(<TopStatusBar {...props({ status: offline })} />);
    expect(screen.getByText("Offline · 12 queued")).toBeTruthy();

    const halted = { ...status, sync: { ...status.sync, state: "halted" as const, detail: "Chain diverged" } };
    rerender(<TopStatusBar {...props({ status: halted })} />);
    expect(screen.getByRole("alert").textContent).toContain("Halted");
  });

  it("flags a PC clock that drifts from GNSS", () => {
    const drift = { ...status, nav: { ...status.nav, system_clock_offset_s: 4.2 } };
    render(<TopStatusBar {...props({ status: drift })} />);
    expect(screen.getByText("+4.2 s vs GNSS")).toBeTruthy();
  });

  it("switches theme from the toggle", () => {
    useThemeStore.setState({ theme: "night" });
    render(<TopStatusBar {...props()} />);
    fireEvent.click(screen.getByRole("radio", { name: "Day" }));
    expect(useThemeStore.getState().theme).toBe("day");
    expect(screen.getByRole("radio", { name: "Day" }).getAttribute("aria-checked")).toBe("true");
  });
});
