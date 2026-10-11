import { QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { mockBridgeApi } from "../api/mock";
import { makeQueryClient } from "../api/queries";
import type { CarbonWallet, HubView } from "../api/types";
import { useDraftStore } from "../state/draftStore";
import { LiveCarbonWallet } from "./LiveCarbonWallet";
import { SmartHub } from "./SmartHub";

afterEach(() => vi.restoreAllMocks());

const wrap = (ui: React.ReactNode) => render(<QueryClientProvider client={makeQueryClient()}>{ui}</QueryClientProvider>);

describe("smart hub", () => {
  it("shows the suggestions the ship server chose and opens a draft, never signs", async () => {
    const hub: HubView = {
      status: "At sea",
      status_at: "2026-10-10T08:00:00Z",
      place: null,
      bunkering_open: false,
      suggestions: [
        { suggestion_id: "a", title: "Hourly position", reason: "At sea", emphasis: "primary", action: { kind: "form", book: "deck", entry_code: "HOURLY_POS", defaults: {} } as never },
        { suggestion_id: "b", title: "Watch handover", reason: "Watch", emphasis: "normal", action: { kind: "form", book: "deck", entry_code: "WATCH_HANDOVER", defaults: {} } as never },
      ],
    };
    vi.spyOn(mockBridgeApi, "getHub").mockResolvedValue(hub);
    wrap(<SmartHub />);
    fireEvent.click(await screen.findByText("Hourly position"));
    expect(useDraftStore.getState().request?.entryCode).toBe("HOURLY_POS");
    expect(screen.getAllByText(/At sea/).length).toBeGreaterThan(0);
  });
});

describe("live carbon wallet", () => {
  const BASE: CarbonWallet = {
    label: "Internal estimate",
    basis: "Fuel burned × IMO default factor.",
    generated_at: "2026-10-10T12:00:00Z",
    quota_t_co2_per_day: null,
    used_t_co2_24h: null,
    percent: null,
    remaining_t_co2: null,
    level: "no_data",
    products: [],
    notes: [],
    quota_set_by: null,
    quota_set_at: null,
  };

  it("says No data and makes no compliance claim", async () => {
    vi.spyOn(mockBridgeApi, "getCarbonWallet").mockResolvedValue(BASE);
    wrap(<LiveCarbonWallet />);
    expect((await screen.findAllByText("No data")).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/Internal estimate/).length).toBeGreaterThan(0);
    expect(document.body.textContent).not.toMatch(/CII|ETS|compliant/i);
  });

  it("shows the share of the budget used", async () => {
    vi.spyOn(mockBridgeApi, "getCarbonWallet").mockResolvedValue({
      ...BASE,
      quota_t_co2_per_day: 10,
      used_t_co2_24h: 8.5,
      percent: 85,
      remaining_t_co2: 1.5,
      level: "warn",
    });
    wrap(<LiveCarbonWallet />);
    const bar = await screen.findByRole("progressbar", { name: /CO2 budget/ });
    expect(bar.getAttribute("aria-valuenow")).toBe("85");
  });
});
