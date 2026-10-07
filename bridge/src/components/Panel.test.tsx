import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { makeQueryClient } from "../api/queries";
import { resetMockQueue, setMockFaults } from "../api/mock";
import { PendingQueuePanel } from "./panels";

afterEach(() => {
  setMockFaults(null);
  resetMockQueue();
});

describe("panels with the ship server down", () => {
  it("keep the last data on screen and say how old it is", async () => {
    const client = makeQueryClient();
    client.setDefaultOptions({ queries: { ...client.getDefaultOptions().queries, retry: false } });
    render(
      <QueryClientProvider client={client}>
        <PendingQueuePanel />
      </QueryClientProvider>,
    );
    await screen.findByText("Steering gear tested before arrival");

    setMockFaults(["server-down"]);
    await client.refetchQueries();

    await waitFor(() => expect(screen.getByRole("status").textContent).toMatch(/Ship server unreachable\. Showing data from/));
    expect(screen.getByText("Steering gear tested before arrival")).toBeTruthy();
  });

  it("show the source next to every pending value", async () => {
    render(
      <QueryClientProvider client={makeQueryClient()}>
        <PendingQueuePanel />
      </QueryClientProvider>,
    );
    await screen.findByText("Hourly position");
    expect(screen.getAllByText("· NMEA 0183").length).toBeGreaterThan(0);
    expect(screen.getByText("· checklist")).toBeTruthy();
  });
});
