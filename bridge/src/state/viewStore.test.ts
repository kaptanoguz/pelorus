import { describe, expect, it } from "vitest";
import { viewFromHash } from "./viewStore";

describe("view from the address", () => {
  it("reads the screen name after #/", () => {
    expect(viewFromHash("#/logbook")).toBe("logbook");
    expect(viewFromHash("#settings")).toBe("settings");
  });
  it("opens Home for anything else", () => {
    expect(viewFromHash("")).toBe("home");
    expect(viewFromHash("#/nope")).toBe("home");
  });
});
