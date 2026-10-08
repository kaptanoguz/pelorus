import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { bridgeApi, makeQueryClient } from "../api/queries";
import { VoyagePlanPanel } from "./VoyagePlanPanel";

afterEach(() => vi.restoreAllMocks());

describe("VoyagePlanPanel", () => {
  it("shows the plan steps and marks the next one", async () => {
    const casa = { port: "Casablanca", purpose: "discharge", direction: "Discharging", status: "pending" } as const;
    vi.spyOn(bridgeApi, "getVoyage").mockResolvedValue({
      plan: {
        voyage_no: "V-12",
        ports: [
          { name: "Aliaga", purposes: ["load"] },
          { name: "Casablanca", purposes: ["discharge"] },
        ],
        planned_by_name: "Capt. Test",
        planned_at: "2026-10-08T00:00:00Z",
      },
      steps: [
        { port: "Aliaga", purpose: "load", direction: "Loading", status: "done" },
        casa,
      ],
      next: casa,
    });
    render(
      <QueryClientProvider client={makeQueryClient()}>
        <VoyagePlanPanel />
      </QueryClientProvider>,
    );
    expect(await screen.findByText("Casablanca")).toBeTruthy();
    expect(screen.getByText("Aliaga")).toBeTruthy();
    expect(screen.getByText("Next")).toBeTruthy();
  });
});
