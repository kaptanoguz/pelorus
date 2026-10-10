import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { FleetApi, TmsaElementReadiness, TmsaEvidence, TmsaReadiness } from "../api/fleet";
import { TmsaDashboard } from "./TmsaDashboard";

const evidence = (over: Partial<TmsaEvidence> = {}): TmsaEvidence => ({
  kind: "entry",
  ref_id: crypto.randomUUID(),
  title: "Watch Handover",
  occurred_at: "2026-10-07T04:00:00Z",
  book: "deck",
  entry_code: "WATCH_HANDOVER",
  signed_by: "E. Altun",
  via: "mapping",
  rule_id: "deck_handover",
  rule_label: "Deck watch handover",
  tag_id: null,
  tag_note: null,
  tagged_by_name: null,
  ...over,
});

const element = (number: number, over: Partial<TmsaElementReadiness> = {}): TmsaElementReadiness => ({
  number,
  title: `Element ${number} title`,
  summary: "Summary.",
  rules: [],
  coverage_pct: null,
  mapped_count: 0,
  manual_count: 0,
  latest: [],
  ...over,
});

const readiness = (elements: TmsaElementReadiness[], over: Partial<TmsaReadiness> = {}): TmsaReadiness => ({
  vessel_id: "9876543",
  start: "2026-10-07",
  end: "2026-10-07",
  utc_offset_min: 0,
  disclaimer: "Evidence coverage (internal).",
  overall_pct: 50,
  elements,
  last_received_at: null,
  ...over,
});

function setup(data: TmsaReadiness, all: TmsaEvidence[] = []) {
  const api = {
    getTmsaReadiness: vi.fn(async () => data),
    getTmsaEvidence: vi.fn(async () => all),
  } as unknown as FleetApi;
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <TmsaDashboard api={api} vesselId="9876543" from="2026-10-07" to="2026-10-07" utcOffsetMin={0} />
    </QueryClientProvider>,
  );
  return api;
}

describe("TmsaDashboard", () => {
  it("shows every element with a bar, and says it is not a TMSA assessment", async () => {
    setup(
      readiness([
        element(3, {
          coverage_pct: 50,
          rules: [{ rule_id: "deck_handover", label: "Deck watch handover", scored: true, count: 2, met: true }],
          mapped_count: 2,
          latest: [evidence()],
        }),
        element(2),
        element(8, { rules: [{ rule_id: "incident", label: "Incident", scored: false, count: 1, met: true }], mapped_count: 1, latest: [evidence({ title: "Incident", entry_code: "INCIDENT" })] }),
      ]),
    );
    expect(await screen.findByText(/not a TMSA assessment/)).toBeTruthy();
    const e3 = screen.getByLabelText("TMSA element 3");
    expect(within(e3).getByRole("progressbar").getAttribute("aria-valuenow")).toBe("50");
    expect(within(e3).getByText(/E\. Altun/)).toBeTruthy();
    expect(within(screen.getByLabelText("TMSA element 2")).getByText("No shipboard record type mapped")).toBeTruthy();
    const e8 = screen.getByLabelText("TMSA element 8");
    expect(within(e8).queryByRole("progressbar")).toBeNull();
    expect(within(e8).getByText("Event-driven records, no coverage figure")).toBeTruthy();
  });

  it("marks officer tags and loads the full list on request", async () => {
    const tagged = evidence({ via: "manual", rule_id: null, rule_label: null, tag_id: "t1", tag_note: "Chain of events", tagged_by_name: "M. Kaya" });
    const api = setup(
      readiness([element(8, { mapped_count: 6, manual_count: 1, latest: [tagged] })]),
      Array.from({ length: 7 }, (_, i) => evidence({ title: `Record ${i}` })),
    );
    const card = await screen.findByLabelText("TMSA element 8");
    expect(within(card).getByText("Tagged · M. Kaya")).toBeTruthy();
    expect(within(card).getByText("“Chain of events”")).toBeTruthy();
    fireEvent.click(within(card).getByText("Show all 7"));
    expect(await within(card).findByText("Record 6")).toBeTruthy();
    expect(api.getTmsaEvidence).toHaveBeenCalledWith(expect.objectContaining({ element: 8, vesselId: "9876543" }));
  });

  it("shows the server's error", async () => {
    const api = { getTmsaReadiness: vi.fn(async () => { throw new Error("At most 31 days at a time"); }), getTmsaEvidence: vi.fn() } as unknown as FleetApi;
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <TmsaDashboard api={api} vesselId="9876543" from="a" to="b" utcOffsetMin={0} />
      </QueryClientProvider>,
    );
    expect(await screen.findByText("At most 31 days at a time")).toBeTruthy();
  });
});
