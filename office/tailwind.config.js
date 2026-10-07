/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    // Office desk screens, daylight only: one light palette, semantic names
    // only (no default Tailwind colours), the same navy ink and amber accent
    // as the bridge day mode.
    colors: {
      transparent: "transparent",
      current: "currentColor",
      canvas: "#f3f5f8",
      surface: "#ffffff",
      raised: "#f6f8fa",
      line: "#e2e7ee",
      ink: "#0f1b2d",
      muted: "#5b6676",
      accent: "#c2620f",
      "accent-soft": "#fdf1e6",
      ok: "#15803d",
      "ok-soft": "#e9f7ee",
      caution: "#b45309",
      "caution-soft": "#fdf4e3",
      alarm: "#b91c1c",
      "alarm-soft": "#fdecec",
      info: "#47607a",
      sidebar: "#0f1b2d",
      "sidebar-raised": "#1a2a40",
      "sidebar-ink": "#dbe3ee",
      "sidebar-muted": "#8796aa",
    },
    fontFamily: {
      sans: ['"IBM Plex Sans"', "sans-serif"],
      mono: ['"IBM Plex Mono"', "monospace"],
    },
  },
  plugins: [],
};
