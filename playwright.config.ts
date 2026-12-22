import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { defineConfig } from "@playwright/test";

// The real UI against the real backend, with the fake language model and a new,
// empty data folder. Ports differ from the development ones, so both can run.
const API_PORT = 8124;
const UI_PORT = 1430;
// Worker processes load this file too; they inherit the variable and share the folder.
process.env.E2E_DATA_DIR ??= mkdtempSync(join(tmpdir(), "stem-tutor-e2e-"));

export default defineConfig({
  testDir: "e2e",
  timeout: 30_000,
  workers: 2,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["github"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: `http://localhost:${UI_PORT}`,
    trace: "retain-on-failure",
    // Use the installed Chrome locally, so nothing extra is downloaded.
    channel: process.env.CI ? undefined : "chrome",
  },
  webServer: [
    {
      command: `${process.env.E2E_PYTHON ?? "python3"} -m stem_tutor.cli serve --port ${API_PORT}`,
      url: `http://127.0.0.1:${API_PORT}/v1/health`,
      env: {
        STEM_TUTOR_LLM_PROVIDER: "fake",
        STEM_TUTOR_FAKE_TOKEN_DELAY: "0",
        STEM_TUTOR_ENABLE_VECTOR_SEARCH: "false",
        STEM_TUTOR_DATA_DIR: process.env.E2E_DATA_DIR,
        STEM_TUTOR_CORS_ORIGINS: `["http://localhost:${UI_PORT}"]`,
      },
    },
    {
      command: `npx vite --port ${UI_PORT} --strictPort`,
      url: `http://localhost:${UI_PORT}`,
      env: { VITE_API_BASE_URL: `http://127.0.0.1:${API_PORT}` },
    },
  ],
});
