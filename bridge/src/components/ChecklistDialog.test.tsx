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
  it("starts a checklist and ticks its items from the server list", async () => {
    renderDialog("safety.lsa_monthly", null);
    fireEvent.click(screen.getByRole("button", { name: "Start checklist" }));
    await screen.findByText("Lifeboats and davits inspected");
    expect((screen.getByRole("button", { name: /3 required left/ }) as HTMLButtonElement).disabled).toBe(true);

    for (const text of [/Lifeboats/, /Liferafts/]) {
      fireEvent.click(within(row(text)).getByRole("button", { name: "Done" }));
      await waitFor(() => expect(within(row(text)).getByText("Done", { selector: "span" })).toBeTruthy());
    }
    fireEvent.click(within(row(/Lifejackets/)).getByRole("button", { name: "N/A" }));
    const reason = await screen.findByLabelText("Reason it does not apply");
    fireEvent.change(reason, { target: { value: "None carried" } });
    fireEvent.click(screen.getByRole("button", { name: "Mark N/A" }));
    await waitFor(() => expect(within(row(/Lifejackets/)).getByText("N/A", { selector: "span" })).toBeTruthy());

    fireEvent.click(screen.getByRole("button", { name: "Complete checklist" }));
    expect((await screen.findByRole("status")).textContent).toBe("Checklist completed.");
    expect(screen.getByRole("button", { name: "Close" })).toBeTruthy();
    expect((await mockBridgeApi.getAssignedChecklists()).find((c) => c.template_id === "safety.lsa_monthly")!.run).toBeNull();
  });

  it("asks for the result of a log item and says a draft was opened", async () => {
    const [pre] = await mockBridgeApi.getAssignedChecklists();
    renderDialog(pre!.template_id, pre!.run!.run_id);
    await screen.findByText("Whistle tested");
    expect(within(row(/Steering gear tested/)).queryByRole("button", { name: "Done" })).toBeNull(); // already done in the demo run
    expect(within(row(/Whistle tested/)).queryByRole("button", { name: "N/A" })).toBeNull(); // a log item is never N/A

    fireEvent.click(within(row(/Whistle tested/)).getByRole("button", { name: "Done" }));
    const result = await screen.findByLabelText("Result (goes in the log line)");
    fireEvent.change(result, { target: { value: "Whistle sounded, audible on the bridge wing" } });
    fireEvent.click(within(result.closest("form")!).getByRole("button", { name: "Done" }));
    expect((await screen.findByRole("status")).textContent).toBe("A draft was opened in Pending approvals.");
    expect(within(row(/Whistle tested/)).getByText("Whistle sounded, audible on the bridge wing")).toBeTruthy();
  });

  it("shows the server's refusal and stops a run with a reason", async () => {
    renderDialog("safety.lsa_monthly", null);
    fireEvent.click(screen.getByRole("button", { name: "Start checklist" }));
    await screen.findByText("Lifeboats and davits inspected");
    fireEvent.click(screen.getByRole("button", { name: "Stop checklist" }));
    const why = await screen.findByLabelText("Reason for stopping");
    fireEvent.change(why, { target: { value: "Drill postponed" } });
    fireEvent.click(within(why.closest("form")!).getByRole("button", { name: "Stop checklist" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Close" })).toBeTruthy());
    expect(screen.getByText(/abandoned/)).toBeTruthy();
  });

  it("does not let anyone tick without an officer on watch", async () => {
    renderDialog("safety.lsa_monthly", null, null);
    expect(screen.getByRole("alert").textContent).toMatch(/Choose the officer on watch/);
    expect((screen.getByRole("button", { name: "Start checklist" }) as HTMLButtonElement).disabled).toBe(true);
  });
});
