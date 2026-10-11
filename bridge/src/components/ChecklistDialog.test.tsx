import { QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { mockBridgeApi, resetMockQueue } from "../api/mock";
import { makeQueryClient } from "../api/queries";
import type { Officer } from "../api/types";
import { ChecklistDialog } from "./ChecklistDialog";

const OFFICER: Officer = { officer_id: "demo-2o", name: "Second Officer (demo)", rank: "second_officer" };

function renderDialog(templateId: string, runId: string | null, officer: Officer | null = OFFICER) {
  const onClose = vi.fn();
  render(
    <QueryClientProvider client={makeQueryClient()}>
      <ChecklistDialog templateId={templateId} title="Checklist" runId={runId} officer={officer} onClose={onClose} />
    </QueryClientProvider>,
  );
  return onClose;
}

afterEach(() => resetMockQueue());

const row = (text: RegExp) => screen.getByText(text).closest("li") as HTMLElement;

describe("checklist dialog", () => {
  it("starts a form and ticks its items from the server list", async () => {
    renderDialog("safety.lsa_monthly", null);
    fireEvent.click(screen.getByRole("button", { name: "Start form" }));
    await screen.findByText("Lifeboats and davits inspected");
    expect((screen.getByRole("button", { name: /3 required left/ }) as HTMLButtonElement).disabled).toBe(true);

    for (const text of [/Lifeboats and davits/, /Liferafts and hydrostatic/]) {
      fireEvent.click(within(row(text)).getByRole("button", { name: "Yes" }));
      await waitFor(() => expect(within(row(text)).getByText("Yes", { selector: "span" })).toBeTruthy());
    }
    fireEvent.click(within(row(/Lifejackets/)).getByRole("button", { name: "N/A" }));
    const reason = await screen.findByLabelText("Reason it does not apply");
    fireEvent.change(reason, { target: { value: "None carried" } });
    fireEvent.click(screen.getByRole("button", { name: "Mark N/A" }));
    await waitFor(() => expect(within(row(/Lifejackets/)).getByText("N/A", { selector: "span" })).toBeTruthy());
    expect(within(row(/Lifejackets/)).getByText(/None carried/)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Complete form" }));
    expect((await screen.findByRole("status")).textContent).toMatch(/Form completed/);
    expect(screen.getByRole("button", { name: "Close" })).toBeTruthy();
    expect((await mockBridgeApi.getAssignedChecklists()).find((c) => c.template_id === "safety.lsa_monthly")!.run).toBeNull();
  });

  it("ticks every plain check of a section with one tap", async () => {
    renderDialog("safety.lsa_monthly", null);
    fireEvent.click(screen.getByRole("button", { name: "Start form" }));
    await screen.findByText("Lifeboats and davits inspected");
    fireEvent.click(screen.getByRole("button", { name: "All in order (3)" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Complete form" })).toBeTruthy());
    expect(screen.queryByRole("button", { name: /All in order/ })).toBeNull();
  });

  it("asks for the result of a log item and says a draft was opened", async () => {
    const pre = (await mockBridgeApi.getAssignedChecklists()).find((c) => c.template_id === "deck.pre_arrival")!;
    renderDialog(pre.template_id, pre.run!.run_id);
    await screen.findByText("Whistle tested");
    // The passage plan section was finished when the form opened: it is folded, and its items are ticked.
    expect(screen.queryByText(/Passage plan checked/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /Passage plan/ }));
    expect(within(row(/Passage plan checked/)).queryByRole("button", { name: "Yes" })).toBeNull();
    expect(within(row(/Whistle tested/)).queryByRole("button", { name: "N/A" })).toBeNull(); // a log item is never N/A

    fireEvent.click(within(row(/Whistle tested/)).getByRole("button", { name: "Done" }));
    const result = await screen.findByLabelText("Result (goes in the log line)");
    fireEvent.change(result, { target: { value: "Whistle sounded, audible on the bridge wing" } });
    fireEvent.click(within(result.closest("form")!).getByRole("button", { name: "Done" }));
    expect((await screen.findByRole("status")).textContent).toBe("A draft was opened in Pending approvals.");
    expect(within(row(/Whistle tested/)).getByText(/Whistle sounded, audible on the bridge wing/)).toBeTruthy();
  });

  it("takes a choice, a text and a yes or no answer and shows what was recorded", async () => {
    const pre = (await mockBridgeApi.getAssignedChecklists()).find((c) => c.template_id === "deck.pre_arrival")!;
    renderDialog(pre.template_id, pre.run!.run_id);
    await screen.findByText("Which side to the jetty");

    fireEvent.click(within(row(/Which side to the jetty/)).getByRole("button", { name: "Starboard side" }));
    await waitFor(() => expect(within(row(/Which side to the jetty/)).getByText("Starboard side", { selector: "span" })).toBeTruthy());

    const save = within(row(/Size and number of shore connections/)).getByRole("button", { name: "Save" }) as HTMLButtonElement;
    expect(save.disabled).toBe(true); // an empty answer cannot be saved
    fireEvent.change(screen.getByLabelText("Size and number of shore connections"), { target: { value: "2 x 12 inch" } });
    fireEvent.click(save);
    await waitFor(() => expect(within(row(/Size and number of shore connections/)).getByText("2 x 12 inch")).toBeTruthy());

    fireEvent.click(within(row(/Decision to proceed to the berth/)).getByRole("button", { name: "No" }));
    await waitFor(() => expect(within(row(/Decision to proceed to the berth/)).getByText("No", { selector: "span" })).toBeTruthy());
  });

  it("keeps the form note and says it is not an official form", async () => {
    const pre = (await mockBridgeApi.getAssignedChecklists()).find((c) => c.template_id === "deck.pre_arrival")!;
    renderDialog(pre.template_id, pre.run!.run_id);
    await screen.findByText(/Complete this list 2 hours before arrival/);
    expect(screen.getByText(/not an official IMO form/)).toBeTruthy();
    expect(screen.getByText(/Verified by the Master/)).toBeTruthy();
  });

  it("shows the server's refusal and stops a run with a reason", async () => {
    renderDialog("safety.lsa_monthly", null);
    fireEvent.click(screen.getByRole("button", { name: "Start form" }));
    await screen.findByText("Lifeboats and davits inspected");
    fireEvent.click(screen.getByRole("button", { name: "Stop form" }));
    const why = await screen.findByLabelText("Reason for stopping");
    fireEvent.change(why, { target: { value: "Drill postponed" } });
    fireEvent.click(within(why.closest("form")!).getByRole("button", { name: "Stop form" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Close" })).toBeTruthy());
    expect(screen.getByText(/abandoned/)).toBeTruthy();
  });

  it("does not let anyone tick without an officer on watch", async () => {
    renderDialog("safety.lsa_monthly", null, null);
    expect(screen.getByRole("alert").textContent).toMatch(/Choose the officer on watch/);
    expect((screen.getByRole("button", { name: "Start form" }) as HTMLButtonElement).disabled).toBe(true);
  });
});
