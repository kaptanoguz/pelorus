import { QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { makeQueryClient } from "../api/queries";
import { mockBridgeApi, resetMockQueue } from "../api/mock";
import type { ValidationIssue } from "../api/types";
import { useWatchStore } from "../state/watchStore";
import { PendingQueuePanel } from "./panels";

const MISSING: ValidationIssue = {
  severity: "error",
  code: "missing_item",
  message: "Missing mandatory item C 12.3 (Total time of incinerator operation)",
  field: "operation_h",
  item: "12.3",
};
const LATE: ValidationIssue = {
  severity: "warning",
  code: "chronology",
  message: "Chronological error: 03:00 is before the last approved deck entry",
  field: "occurred_at",
};

afterEach(() => {
  vi.restoreAllMocks();
  resetMockQueue();
  useWatchStore.getState().setOfficerId(null);
});

function renderWith(issues: (entryId: string) => ValidationIssue[]) {
  vi.spyOn(mockBridgeApi, "validateEntry").mockImplementation(async (entryId) => ({
    entry_id: entryId,
    revision: 1,
    book: "deck",
    entry_code: "X",
    issues: issues(entryId),
  }));
  useWatchStore.getState().setOfficerId("demo-master");
  render(
    <QueryClientProvider client={makeQueryClient()}>
      <PendingQueuePanel />
    </QueryClientProvider>,
  );
}

const card = async (title: string) => (await screen.findByText(title)).closest("li")!;

describe("validation alert on a pending line", () => {
  it("shows the rule violation and blocks Approve and Sign", async () => {
    renderWith(() => [MISSING]);
    const li = await card("Hourly position");
    const alert = await within(li).findByRole("alert", { name: "Rule violation" });
    expect(alert.textContent).toContain("Missing mandatory item C 12.3");
    expect(alert.textContent).toContain("signing blocked");
    await waitFor(() => expect((within(li).getByRole("button", { name: /Sign/ }) as HTMLButtonElement).disabled).toBe(true));
    expect((within(li).getByRole("button", { name: "Approve" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("a late entry needs a written reason before it can be approved", async () => {
    const approve = vi.spyOn(mockBridgeApi, "approveEntry");
    renderWith(() => [LATE]);
    const li = await card("Hourly position");
    await within(li).findByRole("status", { name: "Late entry" });
    const approveBtn = within(li).getByRole("button", { name: "Approve" }) as HTMLButtonElement;
    await waitFor(() => expect(approveBtn.disabled).toBe(true));

    fireEvent.change(within(li).getByRole("textbox"), { target: { value: "Written after the pilot left" } });
    await waitFor(() => expect(approveBtn.disabled).toBe(false));
    fireEvent.click(approveBtn);
    await waitFor(() => expect(approve).toHaveBeenCalled());
    expect(approve.mock.calls[0]![3]).toBe("Written after the pilot left");
    await waitFor(() => expect(li.textContent).toContain("Approved by demo-master"));
  });

  it("a clean line shows no alert", async () => {
    renderWith(() => []);
    const li = await card("Hourly position");
    await waitFor(() => expect((within(li).getByRole("button", { name: "Approve" }) as HTMLButtonElement).disabled).toBe(false));
    expect(within(li).queryByRole("alert")).toBeNull();
  });
});
