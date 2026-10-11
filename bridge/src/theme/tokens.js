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
  "surface", // cards and panels (reading areas)
  "raised", // card header strips, inset rows, chips, secondary buttons
  "field", // input and select background: recessed one step below surface
  "line", // hairlines and card borders
  "line-strong", // input borders, hover borders: the crisp edge
  "ink", // primary text
  "ink-strong", // numerals, coordinates, sensor values
  "muted", // secondary text, labels
  "primary", // Maritime Blue: normal interaction, links, focus ring, secondary buttons
  "accent", // Safety Orange / Amber: the main action and warnings
  "ok", // link up, captured data
  "caution", // pending, stale, degraded
  "alarm", // no feed, sync halted
  "info", // neutral tags (book, category)
  "on-accent", // text on an accent fill
  "shadow", // card shadow colour (used at low alpha)
];

/**
 * Raw Pelorus colour scale (Oğuz, 2026-10-11). Reference for the palettes
 * below and exposed as `pelorus-*` in tailwind.config.js. Components must
 * colour themselves with the roles, not with this scale: a raw scale colour
 * does not follow the theme switch.
 */
export const SCALE = {
  navy: { 950: "#050b16", 900: "#0a1424", 800: "#101d33", 700: "#1a2a45" },
  slate: { 50: "#edf0f4", 100: "#e3e8ee", 200: "#cbd3dd", 600: "#4a5668", 900: "#131c2b" },
  surface: "#f8f9fb",
  orange: { 500: "#f26a1b" },
  amber: { 400: "#e8a33d" },
  azure: { 400: "#5b8fd8", 600: "#1f63c6" },
};

/** @type {Record<ThemeName, Record<string, string>>} */
export const PALETTES = {
  // Daylight (2026-10-11): cool grey canvas and anthracite ink instead of
  // pure white, Safety Orange for the main action, Maritime Blue for the rest.
  day: {
    canvas: "#edf0f4",
    surface: "#f8f9fb",
    raised: "#e3e8ee",
    field: "#e8ecf1",
    line: "#cbd3dd",
    "line-strong": "#a9b4c2",
    ink: "#131c2b",
    "ink-strong": "#0b1220",
    muted: "#4a5668",
    primary: "#1f63c6",
    accent: "#f26a1b",
    ok: "#1e8f5a",
    caution: "#c26a00",
    alarm: "#d7352b",
    info: "#2b6cd9",
    "on-accent": "#131c2b",
    shadow: "#0f1b2d",
  },
  // Dusk and dawn: deep navy-grey, muted text, one controlled orange. Dimmer
  // than day, no white and no black.
  twilight: {
    canvas: "#0e1626",
    surface: "#142034",
    raised: "#1b2a42",
    field: "#0b1322",
    line: "#27395a",
    "line-strong": "#3a507a",
    ink: "#c2cbd9",
    "ink-strong": "#d2dae6",
    muted: "#8191a8",
    primary: "#6f95d1",
    accent: "#e0842f",
    ok: "#4aa578",
    caution: "#d9962b",
    alarm: "#e0503f",
    info: "#7f9cc9",
    "on-accent": "#0f1b2d",
    shadow: "#000000",
  },
  // Night (Oğuz, 2026-10-11, option B): Midnight/Deep Navy surfaces with the
  // amber text kept as is, so dark adaptation is not disturbed. Blue lives
  // only in the dark surfaces and in the dim `primary`; every text colour is
  // warm and nothing is brighter than the text colour.
  night: {
    canvas: "#050b16",
    surface: "#0a1424",
    raised: "#101d33",
    field: "#070f1d",
    line: "#1a2a45",
    "line-strong": "#2a3f63",
    ink: "#e58b44",
    "ink-strong": "#e58b44",
    muted: "#9c5f2f",
    primary: "#4a78b8",
    accent: "#e58b44",
    ok: "#5f8a3a",
    caution: "#c9772f",
    alarm: "#d9472b",
    info: "#a8754a",
    "on-accent": "#050b16",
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
