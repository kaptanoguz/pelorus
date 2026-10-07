/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";
import { VitePWA } from "vite-plugin-pwa";
import { PALETTES } from "./src/theme/tokens.js";

import pkg from "./package.json" with { type: "json" };

export default defineConfig({
  define: { __APP_VERSION__: JSON.stringify(pkg.version) },
  plugins: [
    react(),
    VitePWA({
      registerType: "autoUpdate",
      includeAssets: ["icon.svg"],
      manifest: {
        name: "Pelorus Bridge",
        short_name: "Pelorus",
        description: "Bridge view of the Pelorus deck log: watch checklists, pending entries, quick events.",
        display: "standalone",
        orientation: "any",
        // Black, so a cold start at night never flashes a light splash screen.
        background_color: PALETTES.night.canvas,
        theme_color: PALETTES.night.canvas,
        icons: [{ src: "icon.svg", sizes: "any", type: "image/svg+xml", purpose: "any" }],
      },
      workbox: {
        // App shell and fonts are precached; the UI opens with the ship server down.
        globPatterns: ["**/*.{js,css,html,svg,woff2}"],
        navigateFallback: "index.html",
        // Ship server data is never served from the service worker cache: the
        // last good data lives in the React Query cache with its age shown.
        navigateFallbackDenylist: [/^\/api\//],
      },
    }),
  ],
  server: { port: 5173 },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test-setup.ts"],
  },
});
