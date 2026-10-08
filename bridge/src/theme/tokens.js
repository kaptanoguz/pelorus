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
  "surface", // cards and panels
  "raised", // buttons, inset rows, chips
  "line", // hairlines and borders
  "ink", // primary text
  "muted", // secondary text, labels
  "accent", // the one accent: primary action, selected state, focus
  "ok", // link up, captured data
  "caution", // pending, stale, degraded
  "alarm", // no feed, sync halted
  "info", // neutral tags (book, category)
  "on-accent", // text on an accent fill
  "shadow", // card shadow colour (used at low alpha)
];

/** @type {Record<ThemeName, Record<string, string>>} */
export const PALETTES = {
  // Daylight (refined 2026-10-08): light grey canvas, white cards,
  // navy ink, one orange accent, soft shadows.
  day: {
    canvas: "#f3f5f8",
    surface: "#ffffff",
    raised: "#eef1f6",
    line: "#dce2ea",
    ink: "#142238",
    muted: "#5d6a7f",
    accent: "#f47b20",
    ok: "#15965f",
    caution: "#d97706",
    alarm: "#dc2626",
    info: "#2b6cd9",
    "on-accent": "#0f1b2d",
    shadow: "#0f1b2d",
  },
  // Dusk and dawn: dark blue-grey, muted text, one controlled orange. Dimmer
  // than day, no white and no black.
  twilight: {
    canvas: "#111a27",
    surface: "#172438",
    raised: "#1f2f47",
    line: "#2b3d58",
    ink: "#c2cbd9",
    muted: "#8191a8",
    accent: "#e0842f",
    ok: "#4aa578",
    caution: "#d9962b",
    alarm: "#e0503f",
    info: "#7f9cc9",
    "on-accent": "#0f1b2d",
    shadow: "#000000",
  },
  // Night (Oğuz, 2026-10-07): pitch black #09090B canvas, anthracite #18181B
  // cards, amber/salmon #E58B44 text. No white and no blue light; nothing
  // brighter than the text colour.
  night: {
    canvas: "#09090b",
    surface: "#18181b",
    raised: "#202023",
    line: "#2e2a27",
    ink: "#e58b44",
    muted: "#9c5f2f",
    accent: "#e58b44",
    ok: "#5f8a3a",
    caution: "#c9772f",
    alarm: "#d9472b",
    info: "#a8754a",
    "on-accent": "#09090b",
    shadow: "#000000",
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
