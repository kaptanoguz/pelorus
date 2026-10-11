import { describe, expect, it } from "vitest";
import { PALETTES, ROLES, SCALE } from "./tokens.js";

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

  it("night uses the agreed midnight navy surfaces and amber text", () => {
    expect(PALETTES.night.canvas).toBe((SCALE.navy as Record<number, string>)[950]);
    expect(PALETTES.night.surface).toBe((SCALE.navy as Record<number, string>)[900]);
    expect(PALETTES.night.ink).toBe("#e58b44");
    expect(PALETTES.night.accent).toBe("#e58b44");
  });

  it("night text is warm: blue lives only in dark surfaces and the dim primary", () => {
    const surfaces = ["canvas", "surface", "raised", "field", "line", "line-strong", "shadow", "on-accent"];
    for (const [role, hex] of Object.entries(PALETTES.night)) {
      const { r, g, b } = rgb(hex);
      if (surfaces.includes(role)) {
        expect(b, `${role} ${hex} is too bright for a surface`).toBeLessThanOrEqual(0x66);
      } else if (role === "primary") {
        expect(b, `${role} ${hex} is too bright`).toBeLessThanOrEqual(0xc0);
      } else {
        expect(b, `${role} ${hex} has blue light`).toBeLessThanOrEqual(Math.max(r, g) + 3);
        expect(b, `${role} ${hex} has blue light`).toBeLessThanOrEqual(0x50);
      }
    }
  });

  it("nothing at night is brighter than the text colour", () => {
    const max = Math.max(...Object.values(rgb(PALETTES.night.ink!)));
    for (const [role, hex] of Object.entries(PALETTES.night)) {
      const { r, g, b } = rgb(hex);
      expect(Math.max(r, g, b), role).toBeLessThanOrEqual(max);
    }
  });

  it("twilight is dimmer than day: no white, no black", () => {
    const { r, g, b } = rgb(PALETTES.twilight.ink!);
    expect(Math.max(r, g, b)).toBeLessThan(0xe0);
    for (const [role, hex] of Object.entries(PALETTES.twilight)) {
      if (role === "shadow") continue;
      expect(Math.max(...Object.values(rgb(hex))), role).toBeGreaterThan(0x0c);
    }
  });
});
