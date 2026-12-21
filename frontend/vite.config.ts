import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";

const backend = process.env.VITE_BACKEND_URL ?? "http://127.0.0.1:8013";

export default defineConfig({
  base: "/",
  plugins: [react()],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  server: { port: 5173, proxy: { "/api": backend, "/store": backend, "/docs": backend, "/openapi.json": backend } },
  preview: { port: 5173, proxy: { "/api": backend, "/store": backend, "/docs": backend, "/openapi.json": backend } },
});
