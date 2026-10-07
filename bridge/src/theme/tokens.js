// Bridge display palettes. Single source for tailwind.config.js (CSS
// variables per theme) and for the tests that check the night rules.
//
// Every component colours itself with the semantic names below
// (bg-surface, text-ink, border-line ...), never with a raw hex value, so a
// theme switch reaches every pixel and night mode cannot leak white.

/** @typedef {"day" | "twilight" | "night"} ThemeName */

/** Semantic colour roles. */
export const ROLES = [
  "canvas", // page background
  "surface", // panels
  "raised", // buttons, rows
  "line", // hairlines and borders
  "ink", // primary text
  "muted", // secondary text, labels
  "accent", // the one accent: selected state, focus
  "ok", // link up, captured data
  "caution", // pending, stale, degraded
  "alarm", // no feed, sync halted
  "on-accent", // text on an accent fill
];

/** @type {Record<ThemeName, Record<string, string>>} */
export const PALETTES = {
  // Daylight on a bright bridge: dark ink on light grey, high contrast.
  day: {
    canvas: "#e9ecef",
    surface: "#f7f8f9",
    raised: "#ffffff",
    line: "#9aa3ad",
    ink: "#0b0f14",
    muted: "#3d4650",
    accent: "#a65200",
    ok: "#1d6b2f",
    caution: "#8a5a00",
    alarm: "#b3001b",
    "on-accent": "#ffffff",
  },
  // Dusk and dawn: low-level amber and red on near black. No blue light.
  twilight: {
    canvas: "#0a0603",
    surface: "#120b05",
    raised: "#1c1108",
    line: "#3d2610",
    ink: "#d9963f",
    muted: "#9a6526",
    accent: "#e0a030",
    ok: "#8f9a2a",
    caution: "#d07a18",
    alarm: "#d0321e",
    "on-accent": "#0a0603",
  },
  // Night: black screen, dim pure red text, dim green only for "ok".
  // No white, no blue, nothing that closes the officer's pupils.
  night: {
    canvas: "#000000",
    surface: "#000000",
    raised: "#140000",
    line: "#330000",
    ink: "#b30000",
    muted: "#6e0000",
    accent: "#ff0000",
    ok: "#006b00",
    caution: "#992200",
    alarm: "#ff0000",
    "on-accent": "#000000",
  },
};

/** Browser chrome colour (meta theme-color) per theme. */
export const THEME_COLOR = {
  day: PALETTES.day.canvas,
  twilight: PALETTES.twilight.canvas,
  night: PALETTES.night.canvas,
};

/** "#a65200" -> "166 82 0", for rgb(var(--c-x) / <alpha-value>). */
export function hexToChannels(hex) {
  const n = parseInt(hex.slice(1), 16);
  return `${(n >> 16) & 255} ${(n >> 8) & 255} ${n & 255}`;
}
