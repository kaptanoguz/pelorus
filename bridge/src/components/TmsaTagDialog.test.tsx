import { QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SignRefused } from "../api/client";
import { bridgeApi, makeQueryClient } from "../api/queries";
import type { ActivityItem } from "../api/types";
import { OperationalNotesPanel, RecentActivityPanel } from "./panels";

afterEach(() => vi.restoreAllMocks());

const ENTRY = "11111111-1111-4111-8111-111111111111";
const ORDER = "22222222-2222-4222-8222-222222222222";

const activity: ActivityItem[] = [
  { id: "e1", at: "2026-10-07T10:00:00Z", text: "Entry signed by E. Altun", tag: "LOG", tone: "ok", target_kind: "entry", target_id: ENTRY },
  { id: "e2", at: "2026-10-07T09:00:00Z", text: "Office sync completed", tag: "SYSTEM", tone: "ok" },
];

function show(ui: React.ReactElement) {
  vi.spyOn(bridgeApi, "getRecentActivity").mockResolvedValue(activity);
  vi.spyOn(bridgeApi, "getOperationalNotes").mockResolvedValue([
    { id: ORDER, title: "Bridge Standing Orders", at: "2026-10-07T08:00:00Z", text: "Call me." },
  ]);
  vi.spyOn(bridgeApi, "getTmsaTags").mockResolvedValue([]);
  vi.spyOn(bridgeApi, "getTmsaElements").mockResolvedValue([
    { number: 5, title: "Navigational Safety", summary: "" },
    { number: 8, title: "Incident Reporting, Investigation and Analysis", summary: "" },
  ]);
  vi.spyOn(bridgeApi, "getCrew").mockResolvedValue([
    { user_id: "o1", name: "E. Altun", rank: "second_officer", roles: ["oow"], active: true },
  ]);
  render(<QueryClientProvider client={makeQueryClient()}>{ui}</QueryClientProvider>);
}

describe("tagging a record as TMSA evidence", () => {
  it("offers the tag only on lines that are about an entry or an order", async () => {
    show(<RecentActivityPanel />);
    expect(await screen.findByText("Office sync completed")).toBeTruthy();
    expect(screen.getAllByRole("button", { name: /Tag as TMSA evidence/ })).toHaveLength(1);
  });

  it("sends the element, note, officer and PIN for the entry", async () => {
    show(<RecentActivityPanel />);
    const tag = vi.spyOn(bridgeApi, "tagTmsa").mockResolvedValue({
      tag_id: "t1", target_kind: "entry", target_id: ENTRY, element: 8, element_title: "x", note: "Near miss",
      tagged_by_name: "E. Altun", tagged_at: "2026-10-07T10:05:00Z",
    });
    fireEvent.click(await screen.findByRole("button", { name: /Tag as TMSA evidence: Entry signed/ }));
    const submit = await screen.findByRole("button", { name: "Tag" });
    expect((submit as HTMLButtonElement).disabled).toBe(true);
    await screen.findByRole("option", { name: /Incident Reporting/ });
    fireEvent.change(screen.getByLabelText("TMSA element"), { target: { value: "8" } });
    fireEvent.change(screen.getByLabelText("Note (optional)"), { target: { value: "Near miss" } });
    await screen.findByRole("option", { name: /E\. Altun/ });
    fireEvent.change(screen.getByLabelText("Officer"), { target: { value: "o1" } });
    fireEvent.change(screen.getByLabelText("PIN"), { target: { value: "1234" } });
    fireEvent.click(submit);
    await waitFor(() =>
      expect(tag).toHaveBeenCalledWith(
        expect.objectContaining({ target_kind: "entry", target_id: ENTRY, element: 8, note: "Near miss", officer_id: "o1", pin: "1234" }),
      ),
    );
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("tags an operational note as an order and shows the ship server's refusal", async () => {
    show(<OperationalNotesPanel />);
    vi.spyOn(bridgeApi, "tagTmsa").mockRejectedValue(new SignRefused("This record is already tagged to element 5"));
    fireEvent.click(await screen.findByRole("button", { name: /Tag as TMSA evidence: Bridge Standing Orders/ }));
    await screen.findByRole("option", { name: /Navigational Safety/ });
    fireEvent.change(screen.getByLabelText("TMSA element"), { target: { value: "5" } });
    await screen.findByRole("option", { name: /E\. Altun/ });
    fireEvent.change(screen.getByLabelText("Officer"), { target: { value: "o1" } });
    fireEvent.change(screen.getByLabelText("PIN"), { target: { value: "1234" } });
    fireEvent.click(screen.getByRole("button", { name: "Tag" }));
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.getByText(/already tagged to element 5/)).toBeTruthy();
    expect(bridgeApi.tagTmsa).toHaveBeenCalledWith(expect.objectContaining({ target_kind: "order", target_id: ORDER }));
  });
});
