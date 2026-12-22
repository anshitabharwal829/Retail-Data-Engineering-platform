import { fileURLToPath } from "node:url";

import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// Set by docker-compose; the default is for running Vite directly on your machine
const apiTarget = process.env.API_PROXY_TARGET ?? "http://localhost:8000";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  server: {
    host: true,
    port: 5173,
    // xfwd: pass the browser's address on in X-Forwarded-For (rate limits are per IP)
    proxy: { "/api": { target: apiTarget, xfwd: true } },
  },
  build: {
    rollupOptions: {
      output: {
        // Libraries change less often than the app: separate files stay cached between deploys
        manualChunks: {
          react: ["react", "react-dom", "react-router"],
          data: ["@tanstack/react-query", "axios", "zod", "zustand"],
        },
      },
    },
  },
  // e2e/ holds Playwright tests, run with npm run e2e
  test: { environment: "jsdom", setupFiles: ["src/test/setup.ts"], include: ["src/**/*.test.{ts,tsx}"] },
});
