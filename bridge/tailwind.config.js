import plugin from "tailwindcss/plugin";
import { PALETTES, ROLES, hexToChannels } from "./src/theme/tokens.js";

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
    extend: {
      // Touch targets for gloves and a rolling ship. A typical web button is
      // ~40px high; these are 30-60% larger.
      minHeight: { touch: "3.5rem", "touch-lg": "4rem" },
      minWidth: { touch: "3.5rem", "touch-lg": "4rem" },
      fontSize: { data: ["1.25rem", { lineHeight: "1.5rem" }] },
      // Soft card shadow from the day design; invisible on the dark themes.
      boxShadow: {
        card: "0 1px 2px rgb(var(--c-shadow) / 0.05), 0 6px 20px -6px rgb(var(--c-shadow) / 0.08)",
        raised: "0 6px 18px -4px rgb(var(--c-accent) / 0.45)",
      },
    },
  },
  plugins: [
    plugin(({ addBase, addVariant }) => {
      addBase({
        ':root, [data-theme="day"]': { ...cssVars(PALETTES.day), colorScheme: "light" },
        '[data-theme="twilight"]': { ...cssVars(PALETTES.twilight), colorScheme: "dark" },
        '[data-theme="night"]': { ...cssVars(PALETTES.night), colorScheme: "dark" },
      });
      addVariant("day", '[data-theme="day"] &');
      addVariant("twilight", '[data-theme="twilight"] &');
      addVariant("night", '[data-theme="night"] &');
    }),
  ],
};
