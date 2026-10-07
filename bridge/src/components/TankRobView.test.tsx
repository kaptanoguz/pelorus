import { QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SignRefused } from "../api/client";
import { bridgeApi, makeQueryClient } from "../api/queries";
import type { RobOverview, TankReading, TankStatus } from "../api/types";
import { TankRobView } from "./TankRobView";

afterEach(() => vi.restoreAllMocks());

const reading = (rob: number): TankReading => ({
  reading_id: "r" + rob, measured_at: new Date(Date.now() - 3_600_000).toISOString(), sounding_cm: null, rob_m3: rob, rob_t: null,
  source: "entered", reason: "daily", note: null, recorded_by_name: "C. Eng", recorded_by_rank: "chief_engineer", supersedes: null, superseded_by: null,
});

const tank = (over: Partial<TankStatus>): TankStatus => ({
  tank_id: "T", name: "Tank", product: "hfo", capacity_m3: 100, has_sounding_table: false, density_t_m3: null, latest: null,
  previous: null, change: null, fill_percent: null, level: "unknown", age_hours: null, ...over,
});

const overview: RobOverview = {
  tanks: [
    tank({
      tank_id: "HFO1", name: "HFO service", latest: reading(18), previous: reading(31.5), fill_percent: 18, level: "critical",
      change: { since_hours: 24, change_m3: -13.5, consumed_m3: 13.5, gained_m3: 0 },
    }),
    tank({ tank_id: "SW", name: "Sounded by table", product: "ballast", has_sounding_table: true }),
  ],
  products: [{ product: "hfo", rob_m3: 18, rob_t: null, capacity_m3: 100, tanks_without_reading: 0, level: "critical" }],
  alerts: [{ code: "critical_low", severity: "critical", tank_id: "HFO1", product: "hfo", message: "HFO service: 18 m3 left" }],
};

const show = () => {
  vi.spyOn(bridgeApi, "getTankRob").mockResolvedValue(overview);
  vi.spyOn(bridgeApi, "getCrew").mockResolvedValue([
    { user_id: "ce", name: "M. Kaya", rank: "chief_engineer", roles: ["chief_engineer"], active: true },
  ]);
  render(
    <QueryClientProvider client={makeQueryClient()}>
      <TankRobView />
    </QueryClientProvider>,
  );
};

describe("TankRobView", () => {
  it("shows the alert, the level and what was used since the previous reading", async () => {
    show();
    expect((await screen.findByRole("alert")).textContent).toContain("HFO service: 18 m3 left");
    expect(screen.getByText(/13\.5 m³ used/)).toBeTruthy();
    expect(screen.getAllByText("Critical").length).toBeGreaterThan(0);
    expect(screen.getByText("Not sounded yet")).toBeTruthy();
  });

  it("records a typed volume for a tank without a table", async () => {
    show();
    const rec = vi.spyOn(bridgeApi, "recordTankSounding").mockResolvedValue(overview.tanks[0]!);
    fireEvent.click((await screen.findAllByText("Sound"))[0]!);
    fireEvent.change(screen.getByLabelText(/Volume/), { target: { value: "17,5" } });
    await screen.findByRole("option", { name: "M. Kaya" });
    fireEvent.change(screen.getByLabelText(/Recorded by/), { target: { value: "ce" } });
    fireEvent.click(screen.getByText("Record"));
    await waitFor(() => expect(rec).toHaveBeenCalledTimes(1));
    expect(rec.mock.calls[0]![0]).toEqual({ officer_id: "ce", tank_id: "HFO1", rob_m3: 17.5, reason: "daily" });
  });

  it("sends the sounding, not a volume, when the tank has a table", async () => {
    show();
    const rec = vi.spyOn(bridgeApi, "recordTankSounding").mockResolvedValue(overview.tanks[1]!);
    fireEvent.click((await screen.findAllByText("Sound"))[1]!);
    fireEvent.change(screen.getByLabelText(/Sounding \(cm\)/), { target: { value: "120" } });
    await screen.findByRole("option", { name: "M. Kaya" });
    fireEvent.change(screen.getByLabelText(/Recorded by/), { target: { value: "ce" } });
    fireEvent.click(screen.getByText("Record"));
    await waitFor(() => expect(rec).toHaveBeenCalledTimes(1));
    expect(rec.mock.calls[0]![0]).toMatchObject({ tank_id: "SW", sounding_cm: 120 });
    expect(rec.mock.calls[0]![0]).not.toHaveProperty("rob_m3");
  });

  it("shows the ship server's refusal and keeps the dialog open", async () => {
    show();
    vi.spyOn(bridgeApi, "recordTankSounding").mockRejectedValue(new SignRefused("45 m3 is more than the 40 m3 capacity of MDO tank"));
    fireEvent.click((await screen.findAllByText("Sound"))[0]!);
    fireEvent.change(screen.getByLabelText(/Volume/), { target: { value: "45" } });
    await screen.findByRole("option", { name: "M. Kaya" });
    fireEvent.change(screen.getByLabelText(/Recorded by/), { target: { value: "ce" } });
    fireEvent.click(screen.getByText("Record"));
    await waitFor(() => expect(screen.getAllByRole("alert").some((a) => a.textContent?.includes("capacity"))).toBe(true));
  });
});
