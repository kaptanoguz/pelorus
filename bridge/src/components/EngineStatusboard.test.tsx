import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { makeQueryClient } from "../api/queries";
import { mockBridgeApi } from "../api/mock";
import type { Statusboard } from "../api/types";
import { EngineStatusboard } from "./EngineStatusboard";

const BASE: Statusboard = {
  generated_at: "2026-10-10T12:00:00Z",
  running_hours: [],
  fuel: [],
  fuel_note: null,
  tanks: [],
  alerts: [],
};

function renderBoard(board: Statusboard) {
  vi.spyOn(mockBridgeApi, "getStatusboard").mockResolvedValue(board);
  render(
    <QueryClientProvider client={makeQueryClient()}>
      <EngineStatusboard />
    </QueryClientProvider>,
  );
}

afterEach(() => vi.restoreAllMocks());

describe("engine statusboard", () => {
  it("shows No data, not a guess, where nothing was entered", async () => {
    renderBoard(BASE);
    expect(await screen.findByText("No running hours in the engine log yet.")).toBeTruthy();
    expect(screen.getByText("No consumption figure yet.")).toBeTruthy();
    expect(screen.getByText("No tanks are set up on this ship server.")).toBeTruthy();
  });

  it("shows hours with their log state, fuel per 24 h and tank levels", async () => {
    renderBoard({
      ...BASE,
      running_hours: [
        { unit: "Main engine", hours: 41012, recorded_at: "2026-10-10T11:00:00Z", entry_id: "e1", entry_state: "signed", delta_h: 12, over_h: 12, per_24h: 24 },
        { unit: "A/E No.2", hours: 900.5, recorded_at: "2026-10-10T11:00:00Z", entry_id: "e2", entry_state: "pending", delta_h: null, over_h: null, per_24h: null },
      ],
      fuel: [
        {
          product: "mdo",
          per_24h_m3: 3,
          per_24h_t: 2.6,
          tanks: [{ tank_id: "MDO1", name: "MDO tank", consumed_m3: 3, consumed_t: 2.6, since_hours: 24 }],
        },
      ],
      tanks: [
        { tank_id: "MDO1", name: "MDO tank", product: "mdo", fill_percent: 67.5, rob_m3: 27, capacity_m3: 40, level: "ok", age_hours: 2 },
        { tank_id: "FW1", name: "Fresh water", product: "fresh_water", fill_percent: null, rob_m3: null, capacity_m3: 100, level: "unknown", age_hours: null },
      ],
      alerts: ["Fresh water: never sounded"],
    });
    const me = (await screen.findByText("Main engine")).closest("li")!;
    expect(within(me).getByText("41,012.0")).toBeTruthy();
    expect(within(me).getByText("Signed")).toBeTruthy();
    expect(within(me).getByText(/\+24\.0 h per 24 h/)).toBeTruthy();
    const ae = screen.getByText("A/E No.2").closest("li")!;
    expect(within(ae).getByText("Draft")).toBeTruthy();
    expect(within(ae).getByText("No earlier reading to compare")).toBeTruthy();
    const fuel = screen.getByText("MDO", { selector: "span" }).closest("li")!;
    expect(within(fuel).getByText("3.0")).toBeTruthy();
    expect(within(fuel).getByText("2.6 t per 24 h")).toBeTruthy();
    const tank = document.querySelector('[data-tank="MDO1"]') as HTMLElement;
    expect(within(tank).getByRole("progressbar").getAttribute("aria-valuenow")).toBe("68");
    expect(within(document.querySelector('[data-tank="FW1"]') as HTMLElement).getByText("No data: not sounded yet")).toBeTruthy();
    expect(screen.getByRole("list", { name: "Tank alerts" }).textContent).toContain("Fresh water: never sounded");
  });
});
