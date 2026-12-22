import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Set by docker-compose; the default is for running Vite directly on your machine
const apiTarget = process.env.API_PROXY_TARGET ?? "http://localhost:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    port: 5173,
    proxy: { "/api": apiTarget },
  },
});
