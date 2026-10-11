import plugin from "tailwindcss/plugin";
import { PALETTES, ROLES, SCALE, hexToChannels } from "./src/theme/tokens.js";

const cssVars = (palette) =>
  Object.fromEntries(ROLES.map((role) => [`--c-${role}`, hexToChannels(palette[role])]));

/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  // The theme is chosen on the bridge, not by the OS: no `dark:` media query.
  darkMode: ["selector", '[data-theme="night"]'],
  theme: {
    // Only the themed roles exist. `text-white` or `bg-blue-500` generate no
    // CSS at all, so nothing can light up the bridge at night by accident.
    colors: {
      transparent: "transparent",
      current: "currentColor",
      ...Object.fromEntries(ROLES.map((role) => [role, `rgb(var(--c-${role}) / <alpha-value>)`])),
    },
    fontFamily: {
      sans: ['"IBM Plex Sans"', "sans-serif"],
      mono: ['"IBM Plex Mono"', "monospace"],
    },
    // Sharp and compact: 4px by default, 6px for cards. No blur anywhere.
    borderRadius: { none: "0", sm: "2px", DEFAULT: "4px", md: "4px", lg: "6px", xl: "0.75rem", "2xl": "1rem", full: "9999px" },
    extend: {
      // Raw scale for reference only; components use the themed roles above.
      colors: { pelorus: SCALE },
      // Touch targets for gloves and a rolling ship. A typical web button is
      // ~40px high; these are 30-60% larger.
      minHeight: { touch: "3.5rem", "touch-lg": "4rem" },
      minWidth: { touch: "3.5rem", "touch-lg": "4rem" },
      fontSize: {
        data: ["1.25rem", { lineHeight: "1.5rem" }],
        // Small uppercase field and card labels.
        label: ["0.75rem", { lineHeight: "1rem", letterSpacing: "0.12em", fontWeight: "600" }],
        // Big numerals (position, speed, tank levels).
        numeral: ["2rem", { lineHeight: "2.25rem", fontWeight: "600" }],
      },
      // Flat, matte shadows; the dark themes separate by border, not shadow.
      boxShadow: {
        card: "0 1px 0 rgb(var(--c-shadow) / 0.06), 0 1px 2px rgb(var(--c-shadow) / 0.1)",
        // Recessed input: tells an entry field from a reading area.
        inset: "inset 0 1px 2px rgb(var(--c-shadow) / 0.18)",
        focus: "0 0 0 2px rgb(var(--c-canvas)), 0 0 0 4px rgb(var(--c-primary))",
        raised: "0 6px 18px -4px rgb(var(--c-accent) / 0.45)",
      },
    },
  },
  plugins: [
    plugin(({ addBase, addComponents, addVariant }) => {
      // Numerals, coordinates and sensor values: monospaced, fixed-width digits.
      addComponents({
        ".num": { fontFamily: '"IBM Plex Mono", monospace', fontVariantNumeric: "tabular-nums", color: "rgb(var(--c-ink-strong))" },
      });
      addBase({
        ':root, [data-theme="day"]': { ...cssVars(PALETTES.day), colorScheme: "light" },
        '[data-theme="twilight"]': { ...cssVars(PALETTES.twilight), colorScheme: "dark" },
        '[data-theme="night"]': { ...cssVars(PALETTES.night), colorScheme: "dark" },
      });
      addVariant("day", '[data-theme="day"] &');
      addVariant("twilight", '[data-theme="twilight"] &');
      addVariant("night", '[data-theme="night"] &');
      // Touch tablets (coarse primary pointer): the on-screen PIN keypad shows only there.
      addVariant("coarse", "@media (pointer: coarse)");
    }),
  ],
};
