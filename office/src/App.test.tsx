import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";

const LIVE = [{ vessel_id: "9000001", name: "TEST VESSEL", mirror_head: { sequence: 0, hash: "0".repeat(64) }, last_received_at: null }];

describe("App: sample and live data stay apart", () => {
  beforeEach(() => {
    sessionStorage.setItem("pelorus.office.token", "office-token-0123456789");
    sessionStorage.setItem("pelorus.office.sample", "1");
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        const u = String(url);
        const ok = u.endsWith("/v1/fleet/vessels");
        return new Response(JSON.stringify(ok ? LIVE : { message: "not in this test" }), {
          status: ok ? 200 : 404,
          headers: { "content-type": "application/json" },
        });
      }),
    );
  });
  afterEach(() => {
    sessionStorage.clear();
    vi.unstubAllGlobals();
  });

  it("does not keep the sample ships in the list after switching to the office server", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 30_000 } } });
    render(
      <QueryClientProvider client={client}>
        <App />
      </QueryClientProvider>,
    );
    const nav = screen.getByRole("navigation", { name: "Vessels" });
    expect(await within(nav).findByText("Ada")).toBeTruthy();
    fireEvent.click(screen.getByRole("checkbox", { name: /sample data/i }));
    expect(await within(screen.getByRole("navigation", { name: "Vessels" })).findByText("TEST VESSEL")).toBeTruthy();
    expect(screen.queryByText("Ada")).toBeNull();
  });
});
