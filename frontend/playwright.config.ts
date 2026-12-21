import { defineConfig } from "@playwright/test";

// Starts the real single-port site (./run.sh) on its own port, with a throw-away store DB and no random payment failures.
const PORT = 8014;
export default defineConfig({
  testDir: "./e2e",
  timeout: 30_000,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["github"], ["html", { open: "never" }]] : "list",
  use: { baseURL: `http://127.0.0.1:${PORT}`, trace: "retain-on-failure", screenshot: "only-on-failure",
         // Locally use the installed Chrome (no download). CI installs Playwright's Chromium and sets PW_CHANNEL=chromium.
         channel: process.env.PW_CHANNEL ?? "chrome" },
  webServer: {
    command: "./run.sh",
    cwd: "..",
    url: `http://127.0.0.1:${PORT}/api/health`,
    reuseExistingServer: !process.env.CI,
    timeout: 120_000,
    env: { SITE_PORT: String(PORT), WEBSHOP_SQLITE: "data_out/e2e.db", WEB_EVENTS_FILE: "data_out/e2e_events.jsonl",
           PAYMENT_FAIL_RATE: "0" },
  },
});
