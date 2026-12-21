import { defineConfig } from "@playwright/test";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
const docker = process.env.BENCH_DOCKER === "1";
const baseURL = docker ? "http://127.0.0.1:8000" : "http://127.0.0.1:8219";
export default defineConfig({
  testDir: "e2e",
  use: {
    baseURL,
    launchOptions: {
      executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH,
    },
  },
  webServer: docker
    ? undefined
    : {
        command: "python -m uvicorn app.main:app --no-access-log --port 8219",
        cwd: "..",
        env: {
          BENCH_DB: join(mkdtempSync(join(tmpdir(), "bench-")), "e2e.db"),
        },
        url: baseURL,
      },
});
