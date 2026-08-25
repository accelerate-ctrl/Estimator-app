import { defineConfig } from "@playwright/test";
import fs from "fs";

// the preinstalled Chromium (PLAYWRIGHT_BROWSERS_PATH) may not match this
// @playwright/test version; fall back to the pinned binary explicitly
function chromiumPath(): string | undefined {
  const root = process.env.PLAYWRIGHT_BROWSERS_PATH;
  if (!root) return undefined;
  const dirs = fs.readdirSync(root).filter((d) => d.startsWith("chromium-"));
  if (!dirs.length) return undefined;
  const candidate = `${root}/${dirs.sort().at(-1)}/chrome-linux/chrome`;
  return fs.existsSync(candidate) ? candidate : undefined;
}

export default defineConfig({
  testDir: "./tests",
  fullyParallel: false,
  workers: 1,
  timeout: 120_000,
  globalSetup: "./global-setup.ts",
  use: {
    baseURL: "http://localhost:8123",
    launchOptions: { executablePath: chromiumPath() },
  },
  webServer: {
    command: "../.venv/bin/uvicorn app.main:app --app-dir ../backend --port 8123",
    url: "http://localhost:8123/api/openapi.json",
    reuseExistingServer: !process.env.CI,
    timeout: 60_000,
    env: {
      ESTIMATOR_ENV: "local",
      ESTIMATOR_SOURCES_DIR: `${process.cwd()}/../build/e2e-sources-v72`,
      PGHOST: process.env.PGHOST ?? "localhost",
      PGPORT: process.env.PGPORT ?? "5432",
      PGUSER: process.env.PGUSER ?? "postgres",
      PGPASSWORD: process.env.PGPASSWORD ?? "pg",
      PGDATABASE: process.env.PGDATABASE ?? "estimator",
    },
  },
});
