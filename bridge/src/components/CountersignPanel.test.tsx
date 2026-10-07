import { QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { bridgeApi, makeQueryClient } from "../api/queries";
import type { LogbookPage } from "../api/types";
import { CountersignPanel } from "./CountersignPanel";

afterEach(() => vi.restoreAllMocks());

const base: LogbookPage = {
  book_type: "deck",
  date: "2026-10-07",
  utc_offset_min: 180,
  entries: [
    { entry_id: "e1", revision: 1, status: "signed", entry_code: "HOURLY_POSITION", title: "Hourly position", occurred_at: "2026-10-07T08:00:00Z", sign_hash: "a".repeat(64) },
    { entry_id: "e2", revision: 1, status: "approved", entry_code: "POB", title: "Pilot on board", occurred_at: "2026-10-07T09:00:00Z", sign_hash: null },
  ],
  unsigned: ["e2"],
  countersignatures: [],
  countersigned: false,
  stale: false,
  can_countersign: false,
};

const cs = {
  book_type: "deck" as const,
  date: "2026-10-07",
  utc_offset_min: 180,
  master_id: "demo-master",
  master_name: "Master (demo)",
  master_rank: "master" as const,
  signer_role: "master" as const,
  signed_at: "2026-10-07T20:00:00Z",
  entries: [{ entry_id: "e1", revision: 1, sign_hash: "a".repeat(64) }],
  prev_sign_hash: null,
  sign_hash: "b".repeat(64),
  method: "pin+sha256-chain" as const,
};

const show = (page: LogbookPage) => {
  vi.spyOn(bridgeApi, "getLogbookPage").mockResolvedValue(page);
  render(
    <QueryClientProvider client={makeQueryClient()}>
      <CountersignPanel />
    </QueryClientProvider>,
  );
};

describe("CountersignPanel", () => {
  it("keeps the button off while entries are unsigned", async () => {
    show(base);
    expect(await screen.findByText("1 of 2 entries signed.")).toBeTruthy();
    expect(screen.getByText(/1 entry is not signed yet/)).toBeTruthy();
    expect((screen.getByRole("button", { name: "Countersign day" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("opens the PIN dialog in countersign mode when the page is ready", async () => {
    show({ ...base, entries: [base.entries[0]!], unsigned: [], can_countersign: true });
    fireEvent.click(await screen.findByRole("button", { name: "Countersign day" }));
    expect(await screen.findByRole("heading", { name: "Countersign page" })).toBeTruthy();
  });

  it("shows a countersignature that no longer matches the page", async () => {
    show({ ...base, entries: [base.entries[0]!], unsigned: [], countersignatures: [cs], stale: true, can_countersign: true });
    expect(await screen.findByText("Out of date")).toBeTruthy();
    expect(screen.getByText(/Master \(demo\), 07-OCT-2026 20:00Z/)).toBeTruthy();
    expect(screen.getByText(/Countersign it again/)).toBeTruthy();
  });

  it("steps back a day and asks for that page", async () => {
    show({ ...base, countersignatures: [cs], countersigned: true, unsigned: [], entries: [base.entries[0]!] });
    expect(await screen.findByText("Countersigned")).toBeTruthy();
    const first = vi.mocked(bridgeApi.getLogbookPage).mock.calls[0]!;
    fireEvent.click(screen.getByRole("button", { name: "Previous day" }));
    await waitFor(() => expect(vi.mocked(bridgeApi.getLogbookPage).mock.calls.length).toBeGreaterThan(1));
    const last = vi.mocked(bridgeApi.getLogbookPage).mock.calls.at(-1)!;
    expect(last[0]).toBe("deck");
    expect(Date.parse(first[1]) - Date.parse(last[1])).toBe(86_400_000);
  });
});
