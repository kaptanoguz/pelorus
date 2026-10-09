import { QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { bridgeApi, makeQueryClient } from "../api/queries";
import type { NmeaView } from "../api/types";
import { NmeaCard } from "./NmeaCard";

afterEach(() => vi.restoreAllMocks());

const off: NmeaView = {
  config: { enabled: false, kind: "udp", host: "", port: 10110, device: "", baud: 4800 },
  override: { active: false },
  from_environment: false,
  status: { state: "off", nav_status: "unavailable", reason: "the NMEA feed is switched off in Settings", lines: 0, used: 0, rejected: 0 },
  recent: [],
};

const show = (view: NmeaView) => {
  vi.spyOn(bridgeApi, "getNmea").mockResolvedValue(view);
  vi.spyOn(bridgeApi, "getCrew").mockResolvedValue([{ user_id: "m", name: "Capt. M", rank: "master", roles: ["master"], active: true }]);
  render(
    <QueryClientProvider client={makeQueryClient()}>
      <NmeaCard />
    </QueryClientProvider>,
  );
};

describe("NmeaCard", () => {
  it("shows when the feed is off and why drafts have no position", async () => {
    show(off);
    expect(await screen.findByText("Disconnected")).toBeTruthy();
    expect(screen.getByText(/switched off in Settings/)).toBeTruthy();
  });

  it("shows live state and the latest raw sentences", async () => {
    show({
      ...off,
      config: { ...off.config, enabled: true },
      status: { state: "receiving", nav_status: "captured", feed: "nmea0183://udp:10110", last_line_at: new Date().toISOString(), lines: 40, used: 38, rejected: 2 },
      recent: [{ at: "2026-10-09T08:00:00Z", text: "$GPRMC,123519,A,4807.038,N,01131.000,E,022.4,084.4,230394,003.1,W*6A" }],
    });
    expect(await screen.findByText("Connected")).toBeTruthy();
    expect(screen.getByText(/Last data received/)).toBeTruthy();
    expect(screen.getByText(/40 received, 38 used, 2 rejected/)).toBeTruthy();
    expect(screen.getByLabelText("Latest sentences").textContent).toContain("$GPRMC");
  });

  it("saves only with the master's PIN and a valid address", async () => {
    show(off);
    const save = vi.spyOn(bridgeApi, "saveNmea").mockResolvedValue({ ...off, config: { ...off.config, enabled: true, kind: "serial", device: "/dev/ttyUSB0", baud: 38400 } });
    await screen.findByText("Disconnected");
    fireEvent.click(screen.getByRole("button", { name: "Edit NMEA feed" }));
    fireEvent.click(screen.getByLabelText(/Read navigation data/));
    fireEvent.change(screen.getByLabelText("Source"), { target: { value: "serial" } });
    const go = screen.getByRole("button", { name: "Save and restart feed" }) as HTMLButtonElement;
    fireEvent.change(screen.getByLabelText(/PIN/), { target: { value: "4071" } });
    expect(go.disabled).toBe(true); // no device yet
    fireEvent.change(screen.getByLabelText("Device", { exact: false }), { target: { value: "/dev/ttyUSB0" } });
    fireEvent.change(screen.getByLabelText("Baud rate", { exact: false }), { target: { value: "38400" } });
    expect(go.disabled).toBe(false);
    fireEvent.click(go);
    await waitFor(() =>
      expect(save).toHaveBeenCalledWith({ enabled: true, kind: "serial", host: "", port: 10110, device: "/dev/ttyUSB0", baud: 38400, officer_id: "m", pin: "4071" }),
    );
    expect(await screen.findByText("NMEA feed saved and restarted.")).toBeTruthy();
  });

  it("tests the connection before saving and shows what arrived", async () => {
    show(off);
    const test = vi.spyOn(bridgeApi, "testNmea").mockResolvedValue({ ok: true, lines: 3, used: 3, rejected: 0, nav_status: "captured", sample: ["$GPRMC,1"], seconds: 1 });
    const save = vi.spyOn(bridgeApi, "saveNmea");
    await screen.findByText("Disconnected");
    fireEvent.click(screen.getByRole("button", { name: "Edit NMEA feed" }));
    fireEvent.click(screen.getByLabelText(/Read navigation data/));
    fireEvent.change(screen.getByLabelText(/PIN/), { target: { value: "4071" } });
    fireEvent.click(screen.getByRole("button", { name: "Test Connection" }));
    expect(await screen.findByText(/Data is arriving: 3 sentences/)).toBeTruthy();
    expect(test).toHaveBeenCalledWith(expect.objectContaining({ enabled: true, kind: "udp", officer_id: "m", pin: "4071" }));
    expect(save).not.toHaveBeenCalled();
  });

  it("cuts the sensor off with one tap, no PIN", async () => {
    show(off);
    const set = vi.spyOn(bridgeApi, "setNmeaOverride").mockResolvedValue({ ...off, override: { active: true, by: "Capt. M", at: "2026-10-09T08:00:00Z" } });
    await screen.findByText("Disconnected");
    fireEvent.click(screen.getByRole("switch", { name: "Disable Sensor Data / Force Manual Entry" }));
    await waitFor(() => expect(set).toHaveBeenCalledWith("m", true));
    expect(await screen.findByText("Manual entry only")).toBeTruthy();
  });
});
