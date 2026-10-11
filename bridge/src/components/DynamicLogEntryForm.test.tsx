import { QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { mockBridgeApi, resetMockQueue } from "../api/mock";
import { makeQueryClient } from "../api/queries";
import type { LogField } from "../api/types";
import { useViewStore } from "../state/viewStore";
import { useWatchStore } from "../state/watchStore";
import { DynamicLogEntryForm, toValue } from "./DynamicLogEntryForm";

async function renderForm() {
  render(
    <QueryClientProvider client={makeQueryClient()}>
      <DynamicLogEntryForm />
    </QueryClientProvider>,
  );
  fireEvent.click(await screen.findByRole("button", { name: "New entry" }));
}

const DEMO_MANUAL = "0f9a7c11-3b2d-4c8e-9e61-2a7c5d4b9f22"; // in the demo queue from the start
const manualDrafts = async () =>
  (await mockBridgeApi.getPendingEntries()).filter((e) => e.current.origin_ref.kind === "manual" && e.current.entry_id !== DEMO_MANUAL);
const authorReady = () => waitFor(() => expect((field(/Entered by/) as HTMLSelectElement).value).toBe("demo-2o"));
const field = (label: RegExp) => screen.getByLabelText(label) as HTMLInputElement | HTMLSelectElement;

beforeEach(() => {
  useWatchStore.setState({ officerId: "demo-2o" });
  useViewStore.setState({ book: "deck" });
});
afterEach(() => resetMockQueue());

describe("manual entry form", () => {
  it("builds the deck form from the code table and opens a pending draft with NMEA for empty fields", async () => {
    await renderForm();
    const entry = (await screen.findByLabelText("Entry")) as HTMLSelectElement;
    expect(entry.value).toBe("HOURLY_POS");
    expect(field(/^Course \(COG\) \(deg\) \*/)).toBeTruthy();
    await authorReady();

    fireEvent.change(field(/^Sea$/), { target: { value: "Slight" } });
    fireEvent.change(field(/^Air temperature/), { target: { value: "-2,5" } });
    fireEvent.click(screen.getByText("Open draft"));
    expect((await screen.findByRole("status")).textContent).toMatch(/Hourly position and weather draft opened at \d\d:\d\d Z/);
    expect(screen.queryByLabelText("Entry")).toBeNull(); // the form closes; "New entry" opens the next one
    expect(screen.getByRole("button", { name: "New entry" })).toBeTruthy();

    const [draft] = await manualDrafts();
    expect(draft!.current.book).toBe("deck");
    expect(draft!.current.author_id).toBe("demo-2o");
    expect(draft!.current.fields.sea).toMatchObject({ value: "Slight", source: "officer" });
    expect(draft!.current.fields.air_temp_c).toMatchObject({ value: -2.5, unit: "°C" });
    expect(draft!.current.fields.latitude!.source).toBe("nmea0183");
  });

  it("switches to the engine log codes and offers only crew who keep that book", async () => {
    await renderForm();
    await screen.findByLabelText("Entry");
    fireEvent.change(screen.getByLabelText("Book"), { target: { value: "engine" } });
    fireEvent.click(await screen.findByRole("button", { name: "New entry" }));
    await waitFor(() => expect((field(/^Entry$/) as HTMLSelectElement).value).toBe("ER_WATCH_HANDOVER"));
    fireEvent.change(field(/^Entry$/), { target: { value: "FO_CHANGEOVER" } });
    expect(field(/^Sulphur content of the new fuel \(% m\/m\) \*/)).toBeTruthy();
    const authors = Array.from((field(/Entered by/) as HTMLSelectElement).options).map((o) => o.value);
    expect(authors).toEqual(["", "demo-master", "demo-ce"]);

    fireEvent.change(field(/Entered by/), { target: { value: "demo-ce" } });
    fireEvent.change(field(/^To fuel/), { target: { value: "MGO" } });
    fireEvent.change(field(/^Sulphur content/), { target: { value: "0.08" } });
    fireEvent.click(screen.getByText("Open draft"));
    await screen.findByText(/Fuel oil changeover draft opened/);
    const [draft] = await manualDrafts();
    expect(draft!.current.entry_code).toBe("FO_CHANGEOVER");
    expect(draft!.current.fields.to_fuel!.value).toBe("MGO");
    expect(draft!.current.fields.sulphur_pct).toMatchObject({ value: 0.08, unit: "% m/m" });
  });

  it("follows the chosen book: the Oil Record Book form does not keep the deck and engine log under it", async () => {
    await renderForm();
    await screen.findByLabelText("Entry");
    fireEvent.change(screen.getByLabelText("Book"), { target: { value: "orb_part_i" } });
    expect(await screen.findByText(/Manual entry: Oil Record Book Part I/)).toBeTruthy();
    expect(screen.queryByLabelText("Entry")).toBeNull();
    expect(screen.queryByRole("button", { name: "Deck log" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Engine log" })).toBeNull();
    expect(useViewStore.getState().book).toBe("orb_part_i");
  });

  it("refuses a number field that is not a number before sending", async () => {
    await renderForm();
    await screen.findByLabelText("Entry");
    await authorReady();
    fireEvent.change(field(/^Course \(COG\)/), { target: { value: "west" } });
    fireEvent.click(screen.getByText("Open draft"));
    expect((await screen.findByRole("alert")).textContent).toBe("Course (COG): enter a number");
    expect(await manualDrafts()).toHaveLength(0);
  });

  it("takes a position typed as degrees and minutes and sends decimal degrees", async () => {
    await renderForm();
    await screen.findByLabelText("Entry");
    await authorReady();
    fireEvent.change(field(/^Latitude/), { target: { value: "23° 12.2' S" } });
    fireEvent.change(field(/^Longitude/), { target: { value: "045 30.0 W" } });
    fireEvent.click(screen.getByText("Open draft"));
    await waitFor(async () => expect(await manualDrafts()).toHaveLength(1));
    const [draft] = await manualDrafts();
    expect(draft!.current.fields.latitude!.value).toBeCloseTo(-23.203333, 5);
    expect(draft!.current.fields.longitude!.value).toBe(-45.5);
  });

  it("refuses a position with minutes of 60 or more or the wrong hemisphere", async () => {
    await renderForm();
    await screen.findByLabelText("Entry");
    await authorReady();
    fireEvent.change(field(/^Latitude/), { target: { value: "23 75 N" } });
    fireEvent.click(screen.getByText("Open draft"));
    expect((await screen.findByRole("alert")).textContent).toMatch(/^Latitude: enter degrees and minutes/);
    fireEvent.change(field(/^Latitude/), { target: { value: "23 12 E" } });
    fireEvent.click(screen.getByText("Open draft"));
    expect((await screen.findByRole("alert")).textContent).toMatch(/^Latitude/);
    expect(await manualDrafts()).toHaveLength(0);
  });
});

describe("date and time of the line", () => {
  it("takes a time typed as 2210 and opens the draft at that time today (UTC)", async () => {
    await renderForm();
    await screen.findByLabelText("Entry");
    await authorReady();
    fireEvent.change(screen.getByLabelText("Date and time (UTC), empty for now: time"), { target: { value: "2210" } });
    fireEvent.blur(screen.getByLabelText("Date and time (UTC), empty for now: time"));
    fireEvent.click(screen.getByText("Open draft"));
    expect((await screen.findByRole("status")).textContent).toMatch(/draft opened at 22:10 Z/);
    const [draft] = await manualDrafts();
    expect(draft!.current.occurred_at.slice(0, 10)).toBe(new Date().toISOString().slice(0, 10));
    expect(draft!.current.occurred_at.slice(11, 16)).toBe("22:10");
  });

  it("refuses a time that is not one instead of opening the draft at the present time", async () => {
    await renderForm();
    await screen.findByLabelText("Entry");
    await authorReady();
    fireEvent.change(screen.getByLabelText("Date and time (UTC), empty for now: time"), { target: { value: "2575" } });
    fireEvent.click(screen.getByText("Open draft"));
    const alert = await screen.findAllByRole("alert");
    expect(alert.map((a) => a.textContent).join(" ")).toMatch(/enter both, the time as HH:MM/);
    expect(await manualDrafts()).toHaveLength(0);
  });
});

describe("toValue", () => {
  const f = (kind: LogField["kind"]): LogField => ({
    name: "x",
    label: "X",
    kind,
    unit: kind === "number" ? "°C" : null,
    choices: [],
    required: false,
    minimum: null,
    maximum: null,
    nmea: null,
  });
  it("leaves empty fields out and converts by kind", () => {
    expect(toValue(f("number"), "  ")).toEqual({});
    expect(toValue(f("number"), "-3,5")).toEqual({ value: -3.5 });
    expect(toValue(f("flag"), "no")).toEqual({ value: false });
    expect(toValue(f("time"), "2026-10-07T04:00")).toEqual({ value: "2026-10-07T04:00:00.000Z" });
    expect(toValue(f("time"), "yesterday")).toEqual({ error: "X: enter a date and time" });
    expect(toValue(f("text"), " A/E No.2 ")).toEqual({ value: "A/E No.2" });
  });
});
