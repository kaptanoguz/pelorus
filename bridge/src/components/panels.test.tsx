import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { makeQueryClient } from "../api/queries";
import { PendingQueuePanel, parseSensorInput } from "./panels";

describe("a navigation value typed by hand", () => {
  it("takes positions and bounded numbers", () => {
    expect(parseSensorInput("latitude", "40 30 N")).toEqual({ value: 40.5 });
    expect(parseSensorInput("sog", "11,4")).toEqual({ value: 11.4 });
    expect(parseSensorInput("speed_kn", "12.5")).toEqual({ value: 12.5 });
    expect(parseSensorInput("course_deg", "361")).toHaveProperty("error");
    expect(parseSensorInput("heading", "359.9")).toEqual({ value: 359.9 });
  });
  it("refuses the rest", () => {
    expect("error" in parseSensorInput("sog", "-1")).toBe(true);
    expect("error" in parseSensorInput("cog", "400")).toBe(true);
    expect("error" in parseSensorInput("latitude", "x")).toBe(true);
    expect("error" in parseSensorInput("remarks", "1")).toBe(true);
  });
});

describe("positions on a pending draft", () => {
  it("reads latitude and longitude as degrees and decimal minutes", async () => {
    render(
      <QueryClientProvider client={makeQueryClient()}>
        <PendingQueuePanel />
      </QueryClientProvider>,
    );
    // Demo drafts: 36.49 / 27.18 and 36.505 / 27.196 decimal degrees.
    expect(await screen.findByText("36° 29.4' N")).toBeTruthy();
    expect(screen.getByText("27° 10.8' E")).toBeTruthy();
    expect(screen.getByText("36° 30.3' N")).toBeTruthy();
    expect(screen.queryByText(/36\.49|27\.18/)).toBeNull();
    // Other numbers keep their unit.
    expect(screen.getByText("46.2 deg")).toBeTruthy();
  });
});
