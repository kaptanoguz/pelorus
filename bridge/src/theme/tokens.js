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
  // Daylight (approved design, 2026-10-07): light grey canvas, white cards,
  // navy ink, one orange accent, soft shadows.
  day: {
    canvas: "#f3f5f8",
    surface: "#ffffff",
    raised: "#f6f8fa",
    line: "#e2e7ee",
    ink: "#0f1b2d",
    muted: "#5b6676",
    accent: "#f07a1a",
    ok: "#16a34a",
    caution: "#d97706",
    alarm: "#dc2626",
    info: "#47607a",
    "on-accent": "#0f1b2d",
    shadow: "#0f1b2d",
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
    info: "#a87a40",
    "on-accent": "#0a0603",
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
