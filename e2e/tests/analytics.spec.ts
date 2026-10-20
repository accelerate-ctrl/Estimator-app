/** Version 2 — Analytics (handoff_v2/docs/13 §10: AC-056..062).
 *
 * Runs after acceptance.spec.ts on the same fresh database. The store it measures is built
 * here through the API (LT-01 estimates by two estimators, custom lines that recur, an item
 * overridden the same way three times), and the version 1 jobs — the nightly statistics and
 * the custom-scope scout — are run as the scheduler runs them, so the drift and the clusters
 * are theirs. The screen never names another estimator's estimate (BR-V2-37). */
import { execFileSync } from "child_process";
import path from "path";
import { APIRequestContext, Page, expect, test } from "@playwright/test";

const ADMIN = { "X-Dev-User": "e2e-admin@zennify.com" };
const ESTIMATOR = { "X-Dev-User": "e2e-estimator@zennify.com" };
const SECOND = { "X-Dev-User": "e2e-second@zennify.com" };
const API = "http://localhost:8123";

test.use({ extraHTTPHeaders: ADMIN });

function psql(sql: string): string {
  return execFileSync("psql", ["-t", "-A", "-v", "ON_ERROR_STOP=1", "-h", process.env.PGHOST ?? "localhost", "-U", process.env.PGUSER ?? "postgres",
                               "-d", process.env.PGDATABASE ?? "estimator", "-c", sql], { env: { ...process.env, PGPASSWORD: process.env.PGPASSWORD ?? "pg" } }).toString().trim();
}

function job(module: string) {
  execFileSync(path.resolve(__dirname, "../../.venv/bin/python"), ["-m", module], {
    cwd: path.resolve(__dirname, "../../backend"),
    env: { ...process.env, ESTIMATOR_ENV: "local", PGHOST: process.env.PGHOST ?? "localhost", PGPORT: process.env.PGPORT ?? "5432",
           PGUSER: process.env.PGUSER ?? "postgres", PGPASSWORD: process.env.PGPASSWORD ?? "pg", PGDATABASE: process.env.PGDATABASE ?? "estimator" },
    stdio: "pipe",
  });
}

async function enter(page: Page) {
  await expect(page.getByTestId("sign-in")).toHaveCount(0, { timeout: 15_000 });
}

const LT01 = [
  ["Financial Services Cloud", "Consultant", 24], ["Financial Services Cloud", "Consultant", 32], ["Financial Services Cloud", "Consultant", 16],
  ["Financial Services Cloud", "Developer", 48], ["Financial Services Cloud", "Developer", 90], ["MuleSoft", "Developer", 16], ["MuleSoft", "Developer", 40],
  ["Change Management", "Change Management Consultant", 28], ["Data Migration", "Data Architect", 80], ["Marketing Cloud", "Solution Architect", 16],
] as const;

/** One calculated estimate: LT-01 custom lines, a library item overridden upward, a recurring custom line. */
async function estimate(request: APIRequestContext, headers: Record<string, string>, name: string, client: string, opts: { location?: string; custom?: string } = {}) {
  const h = { ...headers, "Content-Type": "application/json" };
  const est = await (await request.post(`${API}/api/estimates`, { headers: h, data: { estimate_name: name, client_name: client } })).json();
  const rev = est.revisions[0].revision_id;
  for (const [i, [platform, role, hours]] of LT01.entries()) {
    const r = await request.post(`${API}/api/revisions/${rev}/lines/custom`, { headers: h, data: {
      template_name: `LT-01 line ${i + 1}`, platform, role, level_1_hours: hours, level_2_hours: hours, level_3_hours: hours,
      selected_complexity: 2, quantity: 1, estimating_factor: "Fixed Estimate" } });
    expect(r.status(), await r.text()).toBe(201);
  }
  const line = await (await request.post(`${API}/api/revisions/${rev}/lines`, { headers: h, data: { si_id: "SI-DC-037", quantity: 1 } })).json();
  expect((await request.patch(`${API}/api/lines/${line.line_id}`, { headers: h, data: { adjusted_hours: 60, adjustment_reason: "client capped the effort" } })).status()).toBe(200);
  expect((await request.post(`${API}/api/revisions/${rev}/lines`, { headers: h, data: { si_id: "SI-DC-038", quantity: 1 } })).status()).toBe(201);
  if (opts.custom) {
    const r = await request.post(`${API}/api/revisions/${rev}/lines/custom`, { headers: h, data: {
      template_name: opts.custom, platform: "Data Cloud", group: "Custom", role: "Consultant", description: "recurring custom scope (acceptance)",
      level_1_hours: 12, level_2_hours: 12, level_3_hours: 12, selected_complexity: 2, quantity: 1, estimating_factor: "Fixed Estimate" } });
    expect(r.status(), await r.text()).toBe(201);
  }
  expect((await request.put(`${API}/api/revisions/${rev}/settings`, { headers: h, data: { overall_complexity: "Medium", risk_level: "Medium", new_logo: false, delivery_location: opts.location ?? "Onshore" } })).status()).toBe(200);
  expect((await request.post(`${API}/api/revisions/${rev}/calculate`, { headers: h })).status()).toBe(200);
  return { estimate_id: est.estimate_id as string, revision_id: rev as string };
}

const STAMP = Date.now();
const NAMES = { a1: `ANA alpha ${STAMP}`, a2: `ANA beta ${STAMP}`, s1: `ANA gamma ${STAMP}`, s2: `ANA delta ${STAMP}` };
const CLIENTS = { a1: `Private client A ${STAMP}`, a2: `Private client B ${STAMP}`, s1: `Private client C ${STAMP}`, s2: `Private client D ${STAMP}` };

test.beforeAll(async ({ request }) => {
  psql("INSERT INTO auth.app_user (user_id, email) VALUES ('e2e-second@zennify.com', 'e2e-second@zennify.com') ON CONFLICT (user_id) DO NOTHING");
  await estimate(request, ESTIMATOR, NAMES.a1, CLIENTS.a1, { custom: "Consent banner (acceptance)" });
  await estimate(request, ESTIMATOR, NAMES.a2, CLIENTS.a2, { location: "Offshore", custom: "Consent banner (acceptance)" });
  await estimate(request, SECOND, NAMES.s1, CLIENTS.s1, { location: "Nearshore", custom: "Consent banner (acceptance)" });
  await estimate(request, SECOND, NAMES.s2, CLIENTS.s2);
  // the version 1 jobs, as the scheduler runs them
  job("app.jobs.insight_stats");
  job("app.jobs.custom_scope_scout");
});

test("AC-056: the Analytics area opens with the basis line, the filters in one row, and a measure switch defaulting to scope hours", async ({ page, browser }) => {
  await page.goto("analytics");
  await enter(page);
  await expect(page.getByTestId("analytics")).toBeVisible();
  await expect(page.getByTestId("analytics-basis")).toContainText(/\d+ estimates · \d+ full estimates · rules v2\.\d+\.0 · rate card PSA-/);
  await expect(page.getByTestId("analytics-basis")).toContainText("as of");
  const filters = page.getByTestId("analytics-filters");
  for (const f of ["period", "category", "platform", "location", "complexity"]) await expect(filters.getByTestId(`analytics-filter-${f}`)).toBeVisible();
  const box = await filters.boundingBox();
  const sel = await filters.getByTestId("analytics-filter-complexity").boundingBox();
  expect(Math.abs((sel?.y ?? 0) - (box?.y ?? 0))).toBeLessThan(40);                 // one row
  await expect(page.getByTestId("analytics-measure-scope_hours")).toHaveAttribute("aria-checked", "true");
  await expect(page.getByTestId("analytics-measure-cost")).toBeVisible();          // the Administrator is a Margin Viewer
  await expect(page.getByTestId("analytics-tab-overview")).toHaveAttribute("aria-selected", "true");
  await expect(page.getByTestId("kpi-estimates")).toContainText(/\d+/);
  // an estimator has no cost measure
  const estimator = await browser.newContext({ extraHTTPHeaders: ESTIMATOR });
  const p = await estimator.newPage();
  await p.goto("analytics");
  await enter(p);
  await expect(p.getByTestId("analytics-measure-scope_hours")).toHaveAttribute("aria-checked", "true");
  await expect(p.getByTestId("analytics-measure-cost")).toHaveCount(0);
  await estimator.close();
});

test("AC-057: which offerings are delivered most reorders by the measure; Copy and Download CSV give the shown rows", async ({ page, context, request }) => {
  await page.goto("analytics");
  await enter(page);
  await page.getByTestId("analytics-tab-offerings").click();
  const bars = page.getByTestId("viz-ranked-bars");
  await expect(bars).toBeVisible();
  const hoursOrder = await bars.locator(".bar-label").allInnerTexts();
  expect(hoursOrder.length).toBeGreaterThan(0);
  await page.getByTestId("analytics-measure-revenue").click();
  await expect(page.getByTestId("analytics-measure-revenue")).toHaveAttribute("aria-checked", "true");
  await expect(bars.locator(".bar-value").first()).toContainText("$");
  const revenueOrder = await bars.locator(".bar-label").allInnerTexts();
  expect(new Set(revenueOrder)).toEqual(new Set(hoursOrder));
  // the table twin, Copy and the CSV carry the same rows
  await page.getByTestId("viz-ranked-toggle").click();
  const rows = page.getByTestId("viz-ranked-table").locator("tbody tr");
  await expect(rows).toHaveCount(revenueOrder.length);
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.getByTestId("viz-ranked-copy").click();
  const copied = await page.evaluate(() => navigator.clipboard.readText());
  expect(copied.split("\n").length).toBe(revenueOrder.length + 1);
  expect(copied.split("\n")[0]).toContain("label");
  const csv = await (await request.get(`${API}/api/analytics/offerings?measure=revenue&format=csv&table=ranked`, { headers: ADMIN })).text();
  expect(csv.trim().split("\n").length).toBe(revenueOrder.length + 1);
  for (const label of revenueOrder) expect(csv).toContain(label);
});

test("AC-058: outside the offerings shows enabling, delivery services, gaps and custom scope, adding up to the overview's outside share", async ({ page, request }) => {
  const ov = await (await request.get(`${API}/api/analytics/overview?measure=scope_hours`, { headers: ADMIN })).json();
  const oo = await (await request.get(`${API}/api/analytics/outside-offerings?measure=scope_hours`, { headers: ADMIN })).json();
  const s = oo.summary;
  const parts = Number(s.enabling) + Number(s.delivery_services) + Number(s.not_productised) + Number(s.not_resolved_custom) + Number(s.not_resolved_library);
  expect(parts).toBeCloseTo(Number(s.outside), 2);
  expect(Number(s.outside)).toBeCloseTo(Number(ov.kpis.outside_offerings), 2);
  expect(Number(s.inside) + Number(s.outside)).toBeCloseTo(Number(ov.kpis.measure_total), 2);
  await page.goto("analytics");
  await enter(page);
  await page.getByTestId("analytics-tab-gaps").click();
  await expect(page.getByTestId("viz-split")).toBeVisible();
  await expect(page.getByTestId("viz-split")).toContainText("inside");
  for (const f of ["viz-enabling", "viz-services", "viz-gaps", "viz-custom"]) await expect(page.getByTestId(f)).toBeVisible();
  await expect(page.getByTestId("viz-custom")).toContainText("Consent banner (acceptance)");
});

test("AC-059: custom scope delivered repeatedly lists the scouted cluster; an Administrator's Propose to library opens the candidate with its evidence", async ({ page }) => {
  const clusterId = psql("SELECT cluster_id FROM govern.scout_cluster WHERE template_name_norm = govern.scout_norm('Consent banner (acceptance)') ORDER BY last_seen_at DESC LIMIT 1");
  expect(clusterId).not.toBe("");
  await page.goto("analytics");
  await enter(page);
  await page.getByTestId("analytics-tab-gaps").click();
  const row = page.getByTestId(`cluster-${clusterId}`);
  await expect(row).toContainText("Consent banner (acceptance)");
  await expect(row).toContainText("recurring");
  await expect(row).toContainText("2 estimators");
  await page.getByTestId(`propose-${clusterId}`).click();
  await expect(page.getByTestId("notice")).toContainText("Proposed to the library");
  const candidate = psql("SELECT candidate_id FROM govern.scope_item_candidate WHERE template_name = 'Consent banner (acceptance)' ORDER BY created_at DESC LIMIT 1");
  expect(candidate).not.toBe("");
  await page.goto("admin/candidates");
  await expect(page.getByTestId("admin-shell")).toBeVisible();
  await expect(page.locator("body")).toContainText("Consent banner (acceptance)");
});

test("AC-060: hours drift lists the item the nightly job flagged and links to Pattern changes", async ({ page }) => {
  expect(psql("SELECT count(*) FROM insight.scope_item_usage_stats WHERE si_id = 'SI-DC-037' AND hours_drift_flag")).not.toBe("0");
  await page.goto("analytics");
  await enter(page);
  await page.getByTestId("analytics-tab-behaviour").click();
  await expect(page.getByTestId("viz-drift")).toBeVisible();
  const row = page.getByTestId("drift-SI-DC-037").first();
  await expect(row).toContainText("SI-DC-037");
  await expect(row.getByTestId("drift-queue-SI-DC-037")).toHaveAttribute("href", /\/admin\/patterns\?si_id=SI-DC-037/);
  await row.getByTestId("drift-queue-SI-DC-037").click();
  await expect(page).toHaveURL(/\/admin\/patterns/);
  await expect(page.locator("body")).toContainText("SI-DC-037");
});

test("AC-061: delivery shows the duration distribution and staffed hours by role; margin by role only for a Margin Viewer", async ({ page, browser }) => {
  await page.goto("analytics");
  await enter(page);
  await page.getByTestId("analytics-tab-delivery").click();
  await expect(page.getByTestId("viz-duration")).toBeVisible();
  await expect(page.getByTestId("kpi-weeks")).toContainText(/\d+/);
  await expect(page.getByTestId("viz-roles-table")).toContainText("Developer");
  await expect(page.getByTestId("viz-roles-table")).toContainText("Margin");
  const estimator = await browser.newContext({ extraHTTPHeaders: ESTIMATOR });
  const p = await estimator.newPage();
  await p.goto("analytics");
  await enter(p);
  await p.getByTestId("analytics-tab-delivery").click();
  await expect(p.getByTestId("viz-roles-table")).toContainText("Developer");
  await expect(p.getByTestId("viz-roles-table")).not.toContainText(/margin|cost/i);
  await estimator.close();
});

test("AC-062: no analytics screen shows another estimator's estimate name or client", async ({ browser }) => {
  const estimator = await browser.newContext({ extraHTTPHeaders: ESTIMATOR });
  const p = await estimator.newPage();
  await p.goto("analytics");
  await enter(p);
  for (const tab of ["overview", "offerings", "gaps", "behaviour", "delivery", "insights"]) {
    await p.getByTestId(`analytics-tab-${tab}`).click();
    await expect(p.getByTestId(`analytics-${tab}`)).toBeVisible();
    await p.waitForLoadState("networkidle");
    const text = await p.locator("body").innerText();
    for (const name of Object.values(NAMES)) expect(text, `${tab} names ${name}`).not.toContain(name);
    for (const client of Object.values(CLIENTS)) expect(text, `${tab} names ${client}`).not.toContain(client);
    expect(text, `${tab} names an estimator`).not.toContain("e2e-second@zennify.com");
    expect(text, `${tab} names an estimator`).not.toContain("e2e-admin@zennify.com");
  }
  await estimator.close();
});
