import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { createSampleFleetApi } from "../api/sample";
import { FleetDashboard } from "./FleetDashboard";

const NOW = new Date("2026-10-11T12:00:00Z");

function show(sample = true) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <FleetDashboard api={createSampleFleetApi(NOW)} now={NOW} sample={sample} onSample={() => {}} />
    </QueryClientProvider>,
  );
}

describe("Shore dashboard on sample data", () => {
  it("labels the data as sample and lists the three sample ships", async () => {
    show();
    expect(screen.getByRole("status").textContent).toContain("Sample data");
    const nav = screen.getByRole("navigation", { name: "Vessels" });
    expect(await within(nav).findByText("Ada")).toBeTruthy();
    expect(within(nav).getByText("Efe")).toBeTruthy();
    expect(within(nav).getByText("Lady Ela")).toBeTruthy();
    expect(await screen.findByText("Latest deck log entries")).toBeTruthy();
    expect((await screen.findAllByText("Sample data")).length).toBeGreaterThan(1);
  });

  it("shows the urgent alerts of the sample fleet in the overview table", async () => {
    show();
    const row = (await screen.findByText("Efe", { selector: "button" })).closest("tr")!;
    expect(within(row).getByText("Sync stale")).toBeTruthy();
    expect(within(row).getByText("4")).toBeTruthy(); // 2 missing watches + 1 overdue + 1 unread order
  });

  it("opens the fleet log with sample entries", async () => {
    show();
    fireEvent.click(screen.getByRole("tab", { name: "Fleet log" }));
    expect((await screen.findAllByText("Noon position", { selector: "p" })).length).toBeGreaterThan(0);
  });

  it("has no sample banner on live data", () => {
    show(false);
    expect(screen.queryByRole("status")).toBeNull();
  });
});
