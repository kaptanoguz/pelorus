import { describe, expect, it } from "vitest";
import { PALETTES, ROLES } from "./tokens.js";

const rgb = (hex: string) => {
  const n = parseInt(hex.slice(1), 16);
  return { r: (n >> 16) & 255, g: (n >> 8) & 255, b: n & 255 };
};

describe("palettes", () => {
  it("define every role in every theme", () => {
    for (const palette of Object.values(PALETTES)) {
      expect(Object.keys(palette).sort()).toEqual([...ROLES].sort());
    }
  });

  it("night background is pure black", () => {
    expect(PALETTES.night.canvas).toBe("#000000");
    expect(PALETTES.night.surface).toBe("#000000");
  });

  it("night has no white, no blue, and only pure red or dim green", () => {
    for (const [role, hex] of Object.entries(PALETTES.night)) {
      const { r, g, b } = rgb(hex);
      expect(b, `${role} has blue`).toBe(0);
      const pureRed = g <= 0x22 && b === 0;
      const dimGreen = r === 0 && g <= 0x80;
      expect(pureRed || dimGreen, `${role} ${hex} is not red or dim green`).toBe(true);
    }
  });

  it("night text stays dim; only alarm and accent reach full red", () => {
    for (const role of ["ink", "muted", "line", "raised", "ok", "caution"]) {
      const { r, g } = rgb(PALETTES.night[role]!);
      expect(Math.max(r, g), role).toBeLessThanOrEqual(0xb3);
    }
  });

  it("twilight has no blue light", () => {
    for (const [role, hex] of Object.entries(PALETTES.twilight)) {
      const { r, g, b } = rgb(hex);
      expect(b, role).toBeLessThanOrEqual(Math.min(r, g) || 0x10);
      expect(b, role).toBeLessThanOrEqual(0x40);
    }
  });
});
