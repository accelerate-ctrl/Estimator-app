import { defineConfig } from "@playwright/test";
import fs from "fs";

// the preinstalled Chromium (PLAYWRIGHT_BROWSERS_PATH) may not match this
// @playwright/test version; fall back to the pinned binary explicitly
function chromiumPath(): string | undefined {
  const root = process.env.PLAYWRIGHT_BROWSERS_PATH;
  if (!root) return undefined;
  const dirs = fs.readdirSync(root).filter((d) => d.startsWith("chromium-"));
  if (!dirs.length) return undefined;
  // the directory inside a build is chrome-linux or, in newer builds, chrome-linux64
  const build = `${root}/${dirs.sort().at(-1)}`;
  return [`${build}/chrome-linux/chrome`, `${build}/chrome-linux64/chrome`].find((candidate) => fs.existsSync(candidate));
}

export default defineConfig({
  testDir: "./tests",
  fullyParallel: false,
  workers: 1,
  timeout: 120_000,
  // EVERY ASSERTION HERE WAITS ON A SERVER, NOT ON A RENDER. This suite drives
  // a real API over HTTP against a real PostgreSQL, so the usual expectation —
  // that a locator settles in a frame or two — does not hold: a click writes,
  // the screen refetches, and only then does it show the result. Playwright's
  // 5 s default is sized for client-side work and was the only thing wrong in
  // three consecutive CI runs, each failing at a DIFFERENT assertion (the
  // access screen twice, then Proceed's redirect), on a runner whose suite time
  // swung from 40 s to 1.8 min for the same commits. One of those assertions
  // had already been hand-raised to 15 s and timed out anyway.
  //
  // This raises the floor once, in the one place that governs all of them,
  // rather than chasing each timeout as it surfaces. It hides nothing: the
  // per-test budget above still fails a genuine hang, and an assertion that is
  // actually wrong fails just as certainly, only later.
  expect: { timeout: process.env.CI ? 30_000 : 10_000 },
  globalSetup: "./global-setup.ts",
  use: {
    // The workspace lives under /app and the root is the signed-out welcome
    // page (frontend/src/main.tsx). The trailing slash matters: page.goto("x")
    // then resolves under /app, while an absolute page.goto("/") still reaches
    // the front door — which is exactly the pair the sign-out tests need.
    baseURL: "http://localhost:8123/app/",
    // The acceptance criteria written for the classic screens are run in the classic screens: the choice a person
    // makes with "Use the classic screens" is made here for every test. The redesigned screens, which are what a
    // person sees after signing in, have their own file (z_redesign.spec.ts), which starts with no choice made.
    storageState: { cookies: [], origins: [{ origin: "http://localhost:8123", localStorage: [{ name: "estimator.screens", value: "classic" }] }] },
    launchOptions: { executablePath: chromiumPath() },
  },
  webServer: {
    command: "../.venv/bin/uvicorn app.main:app --app-dir ../backend --port 8123",
    url: "http://localhost:8123/api/openapi.json",
    reuseExistingServer: !process.env.CI,
    timeout: 60_000,
    env: {
      ESTIMATOR_ENV: "local",
      // the workspace owner is configuration in every environment, this one
      // included: AC-030 exercises what that protects
      ESTIMATOR_OWNER_EMAIL: "e2e-owner@zennify.com",
      ESTIMATOR_SOURCES_DIR: `${process.cwd()}/../build/e2e-sources-v72`,
      PGHOST: process.env.PGHOST ?? "localhost",
      PGPORT: process.env.PGPORT ?? "5432",
      PGUSER: process.env.PGUSER ?? "postgres",
      PGPASSWORD: process.env.PGPASSWORD ?? "pg",
      PGDATABASE: process.env.PGDATABASE ?? "estimator",
    },
  },
});
