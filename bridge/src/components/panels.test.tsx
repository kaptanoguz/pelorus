import { describe, expect, it } from "vitest";
import { parseSensorInput } from "./panels";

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
