import { defineConfig } from "@playwright/test";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
const baseURL = "http://127.0.0.1:8219";
export default defineConfig({
  testDir: "e2e",
  use: {
    baseURL,
    launchOptions: {
      executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH,
    },
  },
  webServer: {
    command: "python -m uvicorn app.main:app --port 8219",
    cwd: "..",
    env: { BENCH_DB: join(mkdtempSync(join(tmpdir(), "bench-")), "e2e.db") },
    url: baseURL,
  },
});
