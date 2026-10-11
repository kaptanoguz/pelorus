import { QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AccountLocked, PinRejected, ShipServerUnreachable, StaleRevision } from "../api/client";
import { DEMO_COUNTERSIGN_REFUSED, DEMO_CREW, DEMO_OFFICER, DEMO_SIGN_REFUSED, resetMockQueue, setMockFaults } from "../api/mock";
import { bridgeApi, makeQueryClient } from "../api/queries";
import type { LogEntry, LogbookPage, QueuedEntry } from "../api/types";
import { useWatchStore } from "../state/watchStore";
import { EntryActionModal, PendingQueuePanel } from "./panels";
import { PinSignatureModal } from "./PinSignatureModal";

afterEach(() => {
  resetMockQueue();
  setMockFaults(null);
  useWatchStore.setState({ officerId: null });
  vi.restoreAllMocks();
});

const entry: LogEntry = {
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
};

const signed: QueuedEntry = { status: "signed", revision: 1, current: entry };

const withClient = (ui: ReactNode) => render(<QueryClientProvider client={makeQueryClient()}>{ui}</QueryClientProvider>);

const typePin = (pin: string) => {
  for (const d of pin) fireEvent.click(screen.getByRole("button", { name: d }));
};

function renderModal(props: Partial<Parameters<typeof PinSignatureModal>[0]> = {}) {
  const onClose = vi.fn();
  withClient(
    <PinSignatureModal
      entryId="e1"
      currentRevision={1}
      entry={entry}
      defaultSignerId={DEMO_OFFICER.officer_id}
      onClose={onClose}
      {...props}
    />,
  );
  return { onClose };
}

async function signWith(pin: string) {
  await screen.findByRole("option", { name: /Second Officer \(demo\)/ });
  typePin(pin);
  fireEvent.click(screen.getByRole("button", { name: "Sign" }));
}

describe("PinSignatureModal", () => {
  it("needs a signer and 4 to 6 digits", async () => {
    renderModal({ defaultSignerId: null });
    const sign = screen.getByRole("button", { name: "Sign" }) as HTMLButtonElement;
    typePin("1357");
    expect(sign.disabled).toBe(true);
    fireEvent.change(await screen.findByRole("combobox"), { target: { value: "demo-master" } });
    expect(document.activeElement).toBe(screen.getByLabelText(/PIN/));
    expect(sign.disabled).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Clear" }));
    typePin("123");
    expect(sign.disabled).toBe(true);
    typePin("45678");
    expect((screen.getByLabelText(/PIN/) as HTMLInputElement).value).toBe("123456");
    fireEvent.change(screen.getByLabelText(/PIN/), { target: { value: "12ab" } });
    expect((screen.getByLabelText(/PIN/) as HTMLInputElement).value).toBe("12");
  });

  it("Enter in the PIN field signs", async () => {
    const spy = vi.spyOn(bridgeApi, "signEntry").mockResolvedValue(signed);
    const { onClose } = renderModal();
    await screen.findByRole("option", { name: /Second Officer \(demo\)/ });
    typePin("258014");
    fireEvent.keyDown(screen.getByLabelText(/PIN/), { key: "Enter" });
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(spy).toHaveBeenCalledWith({ entry_id: "e1", revision: 1, signer_id: "demo-2o", pin: "258014" });
  });

  it("offers only crew whose role may sign the book", async () => {
    renderModal();
    const select = (await screen.findByRole("combobox")) as HTMLSelectElement;
    const values = Array.from(select.options).map((o) => o.value).filter(Boolean);
    expect(values).toEqual(["demo-master", "demo-2o"]);
    expect(select.value).toBe("demo-2o");
    expect(DEMO_CREW.some((m) => m.user_id === "demo-ce")).toBe(true);
  });

  it("sends entry id, the revision read, the signer and the PIN to the ship server", async () => {
    const spy = vi.spyOn(bridgeApi, "signEntry").mockResolvedValue(signed);
    const onSigned = vi.fn();
    const { onClose } = renderModal({ currentRevision: 3, onSigned });
    await signWith("258014");
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(spy).toHaveBeenCalledWith({ entry_id: "e1", revision: 3, signer_id: "demo-2o", pin: "258014" });
    expect(onSigned).toHaveBeenCalledWith(signed);
  });

  it("401: shows the attempts left and clears the PIN", async () => {
    vi.spyOn(bridgeApi, "signEntry").mockRejectedValue(new PinRejected("PIN not accepted", 3));
    const { onClose } = renderModal();
    await signWith("9999");
    expect((await screen.findByRole("alert")).textContent).toBe("PIN not accepted. 3 attempts left before signing is locked.");
    expect((screen.getByLabelText(/PIN/) as HTMLInputElement).value).toBe("");
    expect(onClose).not.toHaveBeenCalled();
  });

  it("401 with one attempt left says so in the singular", async () => {
    vi.spyOn(bridgeApi, "signEntry").mockRejectedValue(new PinRejected("PIN not accepted", 1));
    renderModal();
    await signWith("9999");
    expect((await screen.findByRole("alert")).textContent).toContain("1 attempt left");
  });

  it("423: says signing is locked, until when and for how long", async () => {
    const until = new Date(Date.now() + 5 * 60_000);
    vi.spyOn(bridgeApi, "signEntry").mockRejectedValue(new AccountLocked(until));
    renderModal();
    await signWith("9999");
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("Too many wrong PINs. Signing for Second Officer (demo) is locked until");
    expect(alert.textContent).toContain("(5 min)");
  });

  it("409: says the entry changed and offers a reload", async () => {
    vi.spyOn(bridgeApi, "signEntry").mockRejectedValue(new StaleRevision());
    const { onClose } = renderModal();
    await signWith("258014");
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("This entry changed after you opened it. Nothing was signed.");
    fireEvent.click(within(alert).getByRole("button", { name: "Reload entry" }));
    expect(onClose).toHaveBeenCalled();
  });

  it("never queues a signature: offline, the request is tried once and fails", async () => {
    vi.spyOn(navigator, "onLine", "get").mockReturnValue(false);
    const spy = vi.spyOn(bridgeApi, "signEntry").mockRejectedValue(new ShipServerUnreachable());
    renderModal();
    await signWith("258014");
    expect((await screen.findByRole("alert")).textContent).toContain("Ship server unreachable. The entry is not signed");
    expect(spy).toHaveBeenCalledTimes(1);
  });

  it("on demo data there is no demo PIN: signing is refused", async () => {
    renderModal();
    expect(screen.getByRole("dialog").textContent).toContain("nothing can be signed");
    await signWith("1234");
    expect((await screen.findByRole("alert")).textContent).toBe(DEMO_SIGN_REFUSED);
  });

  it("closes on Escape", () => {
    const { onClose } = renderModal();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(onClose).toHaveBeenCalled();
  });
});

const renderQueue = () => withClient(<PendingQueuePanel />);

async function rowFor(title: string) {
  const row = (await screen.findByText(title)).closest("li")!;
  await waitFor(() => expect(within(row).getByRole("button", { name: "Approve" })).toHaveProperty("disabled", false));
  return row;
}

describe("approve, sign and reject in the pending queue", () => {
  it("needs the officer on watch before approving", async () => {
    renderQueue();
    const row = (await screen.findByText("Hourly position")).closest("li")!;
    expect(within(row).getByRole("button", { name: "Approve" })).toHaveProperty("disabled", true);
    const picker = await screen.findByLabelText("Officer on watch");
    await waitFor(() => expect(within(picker).getAllByRole("option")).toHaveLength(4));
    fireEvent.change(picker, { target: { value: "demo-2o" } });
    // The queue is asked again for that officer, so the row is a new element.
    await waitFor(() => {
      const again = screen.getByText("Hourly position").closest("li")!;
      expect(within(again).getByRole("button", { name: "Approve" })).toHaveProperty("disabled", false);
    });
  });

  it("approves with one tap and no PIN", async () => {
    useWatchStore.setState({ officerId: "demo-2o" });
    renderQueue();
    const row = await rowFor("Hourly position");
    fireEvent.click(within(row).getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(row.textContent).toContain("Approved by demo-2o"));
    expect(screen.queryByRole("dialog")).toBeNull();
    fireEvent.click(within(row).getByRole("button", { name: "Sign" }));
    await screen.findByRole("dialog", { name: "Sign entry" });
  });

  it("Approve & Sign approves, then signs through the PIN dialog with the officer on watch preselected", async () => {
    useWatchStore.setState({ officerId: "demo-2o" });
    const spy = vi.spyOn(bridgeApi, "signEntry").mockResolvedValue(signed);
    renderQueue();
    const row = await rowFor("Hourly position");
    fireEvent.click(within(row).getByRole("button", { name: "Approve & Sign" }));
    const dialog = await screen.findByRole("dialog", { name: "Sign entry" });
    expect(await within(dialog).findByRole("combobox")).toHaveProperty("value", "demo-2o");
    typePin("258014");
    fireEvent.click(within(dialog).getByRole("button", { name: "Sign" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(spy).toHaveBeenCalledWith(expect.objectContaining({ revision: 1, signer_id: "demo-2o", pin: "258014" }));
  });

  it("cancelling the PIN leaves the entry approved, not signed", async () => {
    useWatchStore.setState({ officerId: "demo-2o" });
    renderQueue();
    const row = await rowFor("Hourly position");
    fireEvent.click(within(row).getByRole("button", { name: "Approve & Sign" }));
    const dialog = await screen.findByRole("dialog", { name: "Sign entry" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(row.textContent).toContain("Not locked until signed"));
  });

  it("Reject > Terminate needs a reason and keeps nothing in the queue afterwards", async () => {
    useWatchStore.setState({ officerId: "demo-2o" });
    renderQueue();
    const row = await rowFor("Hourly position");
    fireEvent.click(within(row).getByRole("button", { name: "Reject" }));
    const dialog = screen.getByRole("dialog", { name: "Reject entry" });
    const submit = within(dialog).getByRole("button", { name: "Terminate" }) as HTMLButtonElement;
    expect(submit.disabled).toBe(true);
    expect((within(dialog).getByRole("button", { name: "Send back" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(within(dialog).getByLabelText("Reason"), { target: { value: "Duplicate of 08:00 position" } });
    fireEvent.click(submit);
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await waitFor(() => expect(screen.queryByText("Hourly position")).toBeNull());
  });

  it("Reject > Send back returns an approved line to pending with the reason shown", async () => {
    useWatchStore.setState({ officerId: "demo-2o" });
    renderQueue();
    const row = await rowFor("Hourly position");
    fireEvent.click(within(row).getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(row.textContent).toContain("Approved by demo-2o"));
    fireEvent.click(within(row).getByRole("button", { name: "Reject" }));
    const dialog = screen.getByRole("dialog", { name: "Reject entry" });
    fireEvent.change(within(dialog).getByLabelText("Reason"), { target: { value: "Course does not match" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Send back" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await waitFor(() => expect(screen.getByText("Hourly position").closest("li")!.textContent).toContain("Sent back by demo-2o: Course does not match"));
    expect(within(screen.getByText("Hourly position").closest("li")!).getByRole("button", { name: "Approve" })).toBeTruthy();
  });
});

describe("PinSignatureModal in countersign mode", () => {
  const page: LogbookPage = {
    book_type: "deck",
    date: "2026-10-07",
    utc_offset_min: 180,
    entries: [
      { entry_id: "e1", revision: 2, status: "signed", entry_code: "HOURLY_POSITION", title: "Hourly position", occurred_at: "2026-10-07T08:00:00Z", sign_hash: "a".repeat(64) },
    ],
    unsigned: [],
    countersignatures: [],
    countersigned: false,
    stale: false,
    can_countersign: true,
  };

  function renderPage(onCountersigned = vi.fn()) {
    const onClose = vi.fn();
    withClient(<PinSignatureModal page={page} onClose={onClose} onCountersigned={onCountersigned} />);
    return { onClose, onCountersigned };
  }

  it("offers only the master, preselected, and shows the page date as DD-MMM-YYYY", async () => {
    renderPage();
    const select = (await screen.findByRole("combobox")) as HTMLSelectElement;
    expect(Array.from(select.options).map((o) => o.value).filter(Boolean)).toEqual(["demo-master"]);
    await waitFor(() => expect(select.value).toBe("demo-master"));
    expect(screen.getByText(/07-OCT-2026 · ZD −3 · 1 signed entry/)).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Countersign page" })).toBeTruthy();
  });

  it("sends the page scope, the entries read, the master and the PIN", async () => {
    const after = { ...page, countersigned: true, can_countersign: false };
    const spy = vi.spyOn(bridgeApi, "countersignPage").mockResolvedValue(after);
    const { onClose, onCountersigned } = renderPage();
    await waitFor(() => expect(screen.getByRole("combobox")).toHaveProperty("value", "demo-master"));
    typePin("4071");
    fireEvent.click(screen.getByRole("button", { name: "Countersign" }));
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(spy).toHaveBeenCalledWith({
      book_type: "deck",
      date: "2026-10-07",
      utc_offset_min: 180,
      master_id: "demo-master",
      pin: "4071",
      entries: [{ entry_id: "e1", revision: 2 }],
    });
    expect(onCountersigned).toHaveBeenCalledWith(after);
  });

  it("409: says the page changed and nothing was countersigned", async () => {
    vi.spyOn(bridgeApi, "countersignPage").mockRejectedValue(new StaleRevision());
    renderPage();
    await waitFor(() => expect(screen.getByRole("combobox")).toHaveProperty("value", "demo-master"));
    typePin("4071");
    fireEvent.click(screen.getByRole("button", { name: "Countersign" }));
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("This page changed after you opened it. Nothing was countersigned.");
    expect(within(alert).getByRole("button", { name: "Reload page" })).toBeTruthy();
  });

  it("is refused on demo data", async () => {
    renderPage();
    await waitFor(() => expect(screen.getByRole("combobox")).toHaveProperty("value", "demo-master"));
    typePin("4071");
    fireEvent.click(screen.getByRole("button", { name: "Countersign" }));
    expect((await screen.findByRole("alert")).textContent).toBe(DEMO_COUNTERSIGN_REFUSED);
  });
});


describe("a waiting line opened from the logbook page", () => {
  it("shows the card in a dialog, with Approve and Sign, and says so when the line is not waiting", async () => {
    useWatchStore.setState({ officerId: "demo-2o" });
    const first = (await bridgeApi.getPendingEntries())[0]!;
    const onClose = vi.fn();
    const { unmount } = withClient(<EntryActionModal entryId={first.current.entry_id} onClose={onClose} />);
    const dialog = await screen.findByRole("dialog", { name: /waiting for approval or signature/i });
    expect(await within(dialog).findByText(first.current.title)).toBeTruthy();
    expect(within(dialog).getByRole("button", { name: "Approve" })).toBeTruthy();
    unmount();
    withClient(<EntryActionModal entryId="no-such-entry" onClose={onClose} />);
    expect(await screen.findByText(/not waiting here/i)).toBeTruthy();
  });
});
