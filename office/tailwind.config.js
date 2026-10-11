/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    // Shore Dashboard: daylight only, no night mode. Semantic names only (no
    // default Tailwind colours); Azure (Maritime Blue) for actions, pastel
    // soft/strong pairs for status.
    colors: {
      transparent: "transparent",
      current: "currentColor",
      canvas: "#f8fafc",
      surface: "#ffffff",
      raised: "#f1f5f9",
      line: "#e6ebf2",
      ink: "#0f172a",
      muted: "#64748b",
      accent: "#1d6fe0",
      "accent-strong": "#1757b4",
      "accent-soft": "#eaf2fe",
      ok: "#166534",
      "ok-soft": "#e3f6ea",
      caution: "#92400e",
      "caution-soft": "#fef0cf",
      alarm: "#b42318",
      "alarm-soft": "#fde8e6",
      info: "#475569",
    },
    extend: {
      boxShadow: {
        card: "0 1px 2px rgb(15 23 42 / 0.04), 0 4px 16px rgb(15 23 42 / 0.05)",
        side: "1px 0 0 rgb(15 23 42 / 0.03), 8px 0 24px rgb(15 23 42 / 0.04)",
      },
    },
    fontFamily: {
      sans: ['"IBM Plex Sans"', "sans-serif"],
      mono: ['"IBM Plex Mono"', "monospace"],
    },
  },
  plugins: [],
};
