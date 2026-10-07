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
      // Raw night-vision palette, for the rare place that must be red in
      // every theme (e.g. a red-light preview). Prefer the roles above.
      night: {
        black: "#000000",
        red: {
          100: "#330000",
          300: "#6e0000",
          500: "#b30000",
          700: "#ff0000",
        },
        green: {
          500: "#006b00",
        },
      },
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
