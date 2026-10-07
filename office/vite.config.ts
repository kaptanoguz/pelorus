/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  // 5173 is the bridge app; the office server lists 5174 in its dev CORS origins.
  server: { port: 5174 },
  preview: { port: 4174 },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test-setup.ts"],
  },
});
