import { QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PinRejected } from "../api/client";
import { DEMO_OFFICER, DEMO_PIN, resetMockQueue, setMockFaults } from "../api/mock";
import { makeQueryClient } from "../api/queries";
import type { QueuedEntry } from "../api/types";
import { PendingQueuePanel } from "./panels";
import { PinSignatureModal } from "./PinSignatureModal";

afterEach(() => {
  resetMockQueue();
  setMockFaults(null);
});

const entry: QueuedEntry = {
  status: "approved",
  revision: 1,
  current: {
    entry_id: "e1",
    vessel_imo: "9000001",
    book: "deck",
    entry_code: "HOURLY_POSITION",
    title: "Hourly position",
    occurred_at: "2026-10-07T08:00:00Z",
    fields: {},
    remarks: "",
    author_id: "system",
    nmea_snapshot: { status: "unavailable", reason: "test" },
    origin_ref: { kind: "manual" },
  },
};

const typePin = (pin: string) => {
  for (const d of pin) fireEvent.click(screen.getByRole("button", { name: d }));
};

describe("PinSignatureModal", () => {
  it("only accepts 4 to 6 digits", () => {
    render(<PinSignatureModal entry={entry} signer={DEMO_OFFICER} demo={false} onSign={vi.fn()} onClose={vi.fn()} />);
    const sign = screen.getByRole("button", { name: "Sign" }) as HTMLButtonElement;
    typePin("123");
    expect(sign.disabled).toBe(true);
    typePin("4");
    expect(sign.disabled).toBe(false);
    typePin("5678");
    expect((screen.getByLabelText(/PIN/) as HTMLInputElement).value).toBe("123456");
    fireEvent.change(screen.getByLabelText(/PIN/), { target: { value: "12ab" } });
    expect((screen.getByLabelText(/PIN/) as HTMLInputElement).value).toBe("12");
  });

  it("names the signer and what signing does", () => {
    render(<PinSignatureModal entry={entry} signer={DEMO_OFFICER} demo={false} onSign={vi.fn()} onClose={vi.fn()} />);
    const dialog = screen.getByRole("dialog", { name: "Sign entry" });
    expect(dialog.textContent).toContain("Second Officer (demo)");
    expect(dialog.textContent).toContain("Signing locks revision 1");
    expect(dialog.textContent).not.toContain("Demo:");
  });

  it("says when the PIN is only checked by the demo layer", () => {
    render(<PinSignatureModal entry={entry} signer={DEMO_OFFICER} demo onSign={vi.fn()} onClose={vi.fn()} />);
    expect(screen.getByRole("dialog").textContent).toContain("not by the ship server");
  });

  it("clears the PIN and stays open when it is rejected", async () => {
    const onClose = vi.fn();
    const onSign = vi.fn().mockRejectedValue(new PinRejected("PIN not accepted", 2));
    render(<PinSignatureModal entry={entry} signer={DEMO_OFFICER} demo={false} onSign={onSign} onClose={onClose} />);
    typePin("9999");
    fireEvent.click(screen.getByRole("button", { name: "Sign" }));
    expect(await screen.findByRole("alert")).toHaveProperty("textContent", "PIN not accepted. 2 attempts left.");
    expect(onSign).toHaveBeenCalledWith("9999");
    expect((screen.getByLabelText(/PIN/) as HTMLInputElement).value).toBe("");
    expect(onClose).not.toHaveBeenCalled();
  });

  it("closes on Escape", () => {
    const onClose = vi.fn();
    render(<PinSignatureModal entry={entry} signer={DEMO_OFFICER} demo={false} onSign={vi.fn()} onClose={onClose} />);
    fireEvent.keyDown(window, { key: "Escape" });
    expect(onClose).toHaveBeenCalled();
  });
});

const renderQueue = () =>
  render(
    <QueryClientProvider client={makeQueryClient()}>
      <PendingQueuePanel />
    </QueryClientProvider>,
  );

async function rowFor(title: string) {
  const row = (await screen.findByText(title)).closest("li")!;
  // Officer on watch comes from the status query.
  await waitFor(() => expect(within(row).getByRole("button", { name: "Approve" })).toHaveProperty("disabled", false));
  return row;
}

describe("approve, sign and dismiss in the pending queue", () => {
  it("approves with one tap and no PIN", async () => {
    renderQueue();
    const row = await rowFor("Hourly position");
    fireEvent.click(within(row).getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(row.textContent).toContain("Approved by demo-2o"));
    expect(screen.queryByRole("dialog")).toBeNull();
    // Once approved, the primary action is Sign, which opens the PIN dialog.
    fireEvent.click(within(row).getByRole("button", { name: "Sign" }));
    screen.getByRole("dialog", { name: "Sign entry" });
  });

  it("Approve & Sign approves, then signs only through the PIN dialog", async () => {
    renderQueue();
    const row = await rowFor("Hourly position");
    fireEvent.click(within(row).getByRole("button", { name: "Approve & Sign" }));
    const dialog = await screen.findByRole("dialog", { name: "Sign entry" });

    typePin("0000");
    fireEvent.click(within(dialog).getByRole("button", { name: "Sign" }));
    expect((await screen.findByRole("alert")).textContent).toContain("PIN not accepted");

    typePin(DEMO_PIN);
    fireEvent.click(within(dialog).getByRole("button", { name: "Sign" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    // Signed entries leave the pending queue.
    await waitFor(() => expect(screen.queryByText("Hourly position")).toBeNull());
  });

  it("cancelling the PIN leaves the entry approved, not signed", async () => {
    renderQueue();
    const row = await rowFor("Hourly position");
    fireEvent.click(within(row).getByRole("button", { name: "Approve & Sign" }));
    const dialog = await screen.findByRole("dialog", { name: "Sign entry" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(row.textContent).toContain("Not locked until signed"));
  });

  it("dismiss needs a reason and keeps nothing in the queue afterwards", async () => {
    renderQueue();
    const row = await rowFor("Hourly position");
    fireEvent.click(within(row).getByRole("button", { name: "Dismiss" }));
    const dialog = screen.getByRole("dialog", { name: "Dismiss draft" });
    const submit = within(dialog).getByRole("button", { name: "Dismiss" }) as HTMLButtonElement;
    expect(submit.disabled).toBe(true);
    fireEvent.change(within(dialog).getByLabelText("Reason"), { target: { value: "Duplicate of 08:00 position" } });
    fireEvent.click(submit);
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await waitFor(() => expect(screen.queryByText("Hourly position")).toBeNull());
  });
});
