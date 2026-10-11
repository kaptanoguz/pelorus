import { QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { mockBridgeApi, resetMockQueue } from "../api/mock";
import { makeQueryClient } from "../api/queries";
import type { HubView } from "../api/types";
import { useFormRequest } from "../state/formStore";
import { FormsLibrary, scopeOfStatus } from "./FormsLibrary";

afterEach(() => {
  vi.restoreAllMocks();
  resetMockQueue();
  useFormRequest.getState().clear();
});

const wrap = () =>
  render(
    <QueryClientProvider client={makeQueryClient()}>
      <FormsLibrary />
    </QueryClientProvider>,
  );

const hub = (status: string | null): HubView => ({ status, status_at: null, place: null, bunkering_open: false, suggestions: [] });

describe("bridge forms library", () => {
  it("groups the forms and starts on what the vessel status says the ship is doing", async () => {
    vi.spyOn(mockBridgeApi, "getHub").mockResolvedValue(hub("At sea"));
    wrap();
    await screen.findByText("Change of watch at sea");
    expect(screen.getByRole("region", { name: "Watch" })).toBeTruthy();
    expect(screen.getByRole("radio", { name: "At sea", checked: true })).toBeTruthy();
    // a form for any time stays in every filter
    expect(screen.getByText("Monthly LSA inspection")).toBeTruthy();

    fireEvent.click(screen.getByRole("radio", { name: "At anchor" }));
    expect(screen.queryByText("Change of watch at sea")).toBeNull();
    expect(screen.getByText("Monthly LSA inspection")).toBeTruthy();
    fireEvent.click(screen.getByRole("radio", { name: "All" }));
    expect(screen.getByText("Change of watch at sea")).toBeTruthy();
  });

  it("shows every form while the ship has no status line", async () => {
    vi.spyOn(mockBridgeApi, "getHub").mockResolvedValue(hub(null));
    wrap();
    await screen.findByText("Change of watch at sea");
    expect(screen.getByRole("radio", { name: "All", checked: true })).toBeTruthy();
  });

  it("opens the form another screen asks for, as a big card", async () => {
    vi.spyOn(mockBridgeApi, "getHub").mockResolvedValue(hub(null));
    useFormRequest.getState().request("deck.change_of_watch_sea");
    wrap();
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Bridge form")).toBeTruthy();
    expect(within(dialog).getByRole("button", { name: "Start form" })).toBeTruthy();
    await waitFor(() => expect(useFormRequest.getState().templateId).toBeNull());
  });

  it("opens a form from its card", async () => {
    vi.spyOn(mockBridgeApi, "getHub").mockResolvedValue(hub(null));
    wrap();
    fireEvent.click(await screen.findByRole("button", { name: /Start Change of watch at sea/ }));
    expect(await screen.findByRole("dialog")).toBeTruthy();
  });
});

describe("scopeOfStatus", () => {
  it("maps the vessel status line to a form scope", () => {
    expect(scopeOfStatus("At sea")).toBe("sea");
    expect(scopeOfStatus("At anchor")).toBe("anchor");
    expect(scopeOfStatus("Alongside")).toBe("port");
    expect(scopeOfStatus("Drifting")).toBeNull();
    expect(scopeOfStatus(null)).toBeNull();
  });
});
