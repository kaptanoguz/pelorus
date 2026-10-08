import { QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { bridgeApi, makeQueryClient } from "../api/queries";
import type { UpdateStatus } from "../api/types";
import { UpdateCard } from "./UpdateCard";

afterEach(() => vi.restoreAllMocks());

const base: UpdateStatus = { version: "1.0.0", state: "available", available: { version: "1.1.0", released_at: "2026-10-08T00:00:00Z", notes: "Per-port ETA", blocked: null }, phase: null, target: null, error: null, message: null, checked_at: "2026-10-08T10:00:00Z", configured: true };

const show = (status: UpdateStatus) => {
  vi.spyOn(bridgeApi, "getUpdateStatus").mockResolvedValue(status);
  vi.spyOn(bridgeApi, "getCrew").mockResolvedValue([{ user_id: "m", name: "Capt. M", rank: "master", roles: ["master"], active: true }]);
  render(
    <QueryClientProvider client={makeQueryClient()}>
      <UpdateCard />
    </QueryClientProvider>,
  );
};

describe("UpdateCard", () => {
  it("shows the release and installs it only with the master's PIN", async () => {
    show(base);
    const install = vi.spyOn(bridgeApi, "installUpdate").mockResolvedValue({ ...base, state: "applying", phase: "Downloading", target: "1.1.0" });
    expect(await screen.findByText("Per-port ETA")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Install 1.1.0" }));
    const go = screen.getByRole("button", { name: "Install now" }) as HTMLButtonElement;
    expect(go.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText(/PIN/), { target: { value: "4071" } });
    fireEvent.click(go);
    await waitFor(() => expect(install).toHaveBeenCalledWith({ officer_id: "m", pin: "4071" }));
    expect(await screen.findByText(/Installing 1\.1\.0: downloading/)).toBeTruthy();
  });

  it("explains an updater that is not running, and a release that needs a step first", async () => {
    show({ ...base, state: "unavailable", available: null, message: "The updater service is not running." });
    expect(await screen.findByText("The updater service is not running.")).toBeTruthy();
  });

  it("does not offer a release that must be preceded by another", async () => {
    show({ ...base, available: { ...base.available!, blocked: "update to 1.2.0 first" } });
    expect(await screen.findByText(/update to 1\.2\.0 first/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Install 1\.1\.0/ })).toBeNull();
  });
});
