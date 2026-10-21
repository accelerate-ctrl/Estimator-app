/** Gate 5 browser QA: LT-01 end to end, with screenshots (handoff_v2/qa/run/).
 *
 * Not an acceptance test: a recorded walk through version 2 as an estimator and as an
 * Administrator, each step saved as a PNG the QA report cites. Runs after the acceptance suites
 * on the same database. Run with: npx playwright test tests/qa_lt01.spec.ts */
import fs from "fs";
import path from "path";
import { APIRequestContext, Page, expect, test } from "@playwright/test";

const ADMIN = { "X-Dev-User": "e2e-admin@zennify.com" };
const ESTIMATOR = { "X-Dev-User": "e2e-estimator@zennify.com" };
const API = "http://localhost:8123";
const OUT = path.resolve(__dirname, "../../handoff_v2/qa/run");

test.use({ extraHTTPHeaders: ESTIMATOR, viewport: { width: 1440, height: 1000 } });

async function enter(page: Page) {
  await expect(page.getByTestId("sign-in")).toHaveCount(0, { timeout: 15_000 });
}

let n = 0;
async function shot(page: Page, name: string, fullPage = true) {
  n += 1;
  await page.screenshot({ path: path.join(OUT, `${String(n).padStart(2, "0")}_${name}.png`), fullPage, animations: "disabled" });
}

const LT01 = [
  ["SI-FSC-053", "Financial Services Cloud", "Consultant", 24], ["SI-FSC-054", "Financial Services Cloud", "Consultant", 32], ["SI-FSC-001", "Financial Services Cloud", "Consultant", 16],
  ["SI-FSC-128", "Financial Services Cloud", "Developer", 48], ["SI-FSC-032", "Financial Services Cloud", "Developer", 90],
  ["SI-MS-027", "MuleSoft", "Developer", 16], ["SI-MS-019", "MuleSoft", "Developer", 40],
  ["SI-CHM-006", "Change Management", "Change Management Consultant", 28], ["SI-DMG-001", "Data Migration", "Data Architect", 80], ["SI-MC-042", "Marketing Cloud", "Solution Architect", 16],
] as const;

test.beforeAll(() => { fs.mkdirSync(OUT, { recursive: true }); for (const f of fs.readdirSync(OUT)) if (f.endsWith(".png")) fs.unlinkSync(path.join(OUT, f)); });

test("LT-01 end to end: build, settings, results, try changes, export, the console, analytics", async ({ page, browser, request }) => {
  // 1. the workspace: a new estimate, the LT-01 scope as custom lines named after the workbook's items
  await page.goto("");
  await enter(page);
  await page.getByTestId("new-estimate-name").fill("QA LT-01 full estimate");
  await page.getByTestId("new-estimate").click();
  await expect(page.getByTestId("estimate-name")).toHaveValue("QA LT-01 full estimate");
  await shot(page, "workspace_new_estimate");
  await page.getByTestId("save-estimate").click();
  await expect(page).not.toHaveURL(/\/estimates\/new/);
  const estimateId = page.url().split("/estimates/")[1].split(/[/?#]/)[0];
  const h = { ...ESTIMATOR, "Content-Type": "application/json" };
  const est = await (await request.get(`${API}/api/estimates/${estimateId}`, { headers: ESTIMATOR })).json();
  const rev = est.revisions[0].revision_id;
  for (const [si, platform, role, hours] of LT01) {
    const r = await request.post(`${API}/api/revisions/${rev}/lines/custom`, { headers: h, data: {
      template_name: `${si} (LT-01 hours)`, platform, role, level_1_hours: hours, level_2_hours: hours, level_3_hours: hours,
      selected_complexity: 2, quantity: 1, estimating_factor: "Fixed Estimate", description: "LT-01 workbook test deal" } });
    expect(r.status(), await r.text()).toBe(201);
  }
  await page.reload();
  await enter(page);
  await expect(page.getByTestId("line-10")).toBeVisible();
  await shot(page, "workspace_lt01_lines");

  // 2. project settings: size set by the rules, risk sets contingency
  await page.getByTestId("proceed-top").click();
  await expect(page.getByTestId("settings-drawer")).toBeVisible();
  await shot(page, "settings_modal", false);   // the modal overlays the viewport, not the page
  await page.getByTestId("settings-proceed").click();
  await expect(page).toHaveURL(/\/results\//);

  // 3. results: the full estimate
  await expect(page.getByTestId("fe-headline")).toContainText("$302,452.50");
  await shot(page, "results_full_estimate");
  await page.getByTestId("week-grid").scrollIntoViewIfNeeded();
  await shot(page, "results_week_grid");

  // 4. try changes
  await page.getByTestId("try-open").click();
  await page.getByTestId("try-panel").getByTestId("try-risk-High").click();
  await expect(page.getByTestId("try-panel").getByTestId("try-delta-revenue_with_contingency")).toContainText("+");
  await shot(page, "results_try_changes", false);   // the panel overlays the viewport
  await page.getByTestId("try-discard").click();

  // 5. clear all, kept
  await page.getByTestId("back").click();
  await page.getByTestId("clear-lines").click();
  await expect(page.getByTestId("confirm-clear-lines")).toBeVisible();
  await shot(page, "workspace_clear_all_confirmation");
  await page.getByTestId("confirm-clear-keep").click();

  // 6. my estimates: hours and price
  await page.goto("");
  await enter(page);
  await expect(page.getByTestId("estimate-QA LT-01 full estimate")).toContainText("$302,452.50");
  await shot(page, "my_estimates");

  // 7. the export (the file is read by the acceptance test; here only recorded)
  const job = await (await request.post(`${API}/api/revisions/${rev}/export`, { headers: ESTIMATOR })).json();
  expect(job.calculated).toBe(true);
  fs.writeFileSync(path.join(OUT, "LT-01 export.xlsx"), await (await request.get(`${API}${job.download_url}`, { headers: ESTIMATOR })).body());

  // 8. the console: rules, rate card, history (an Administrator)
  const admin = await browser.newContext({ extraHTTPHeaders: ADMIN, viewport: { width: 1440, height: 1000 } });
  const a = await admin.newPage();
  await a.goto("admin/estimating/rules");
  await enter(a);
  await expect(a.getByTestId("est-rules")).toBeVisible();
  await shot(a, "admin_rules");
  await a.goto("admin/estimating/rate-card");
  await expect(a.getByTestId("est-ratecard")).toBeVisible();
  await shot(a, "admin_rate_card");
  await a.goto("admin/estimating/history");
  await expect(a.getByTestId("est-history")).toBeVisible();
  await shot(a, "admin_history");

  // 9. analytics (an Administrator sees cost; the estimator does not)
  await a.goto("analytics");
  await expect(a.getByTestId("kpi-estimates")).toContainText(/\d+/);
  await shot(a, "analytics_overview_admin");
  await a.getByTestId("analytics-tab-offerings").click();
  await expect(a.getByTestId("viz-ranked")).toBeVisible();
  await shot(a, "analytics_offerings");
  await a.getByTestId("analytics-tab-gaps").click();
  await expect(a.getByTestId("viz-split")).toBeVisible();
  await shot(a, "analytics_gaps_custom_scope");
  await a.getByTestId("analytics-tab-behaviour").click();
  await expect(a.getByTestId("viz-tiers")).toBeVisible();
  await shot(a, "analytics_behaviour");
  await a.getByTestId("analytics-tab-delivery").click();
  await expect(a.getByTestId("viz-duration")).toBeVisible();
  await shot(a, "analytics_delivery");
  await a.getByTestId("analytics-tab-insights").click();
  await expect(a.getByTestId("analytics-insights-list")).toBeVisible();
  await shot(a, "analytics_insights");
  await admin.close();
  await page.goto("analytics");
  await enter(page);
  await page.getByTestId("analytics-tab-delivery").click();
  await expect(page.getByTestId("viz-roles-table")).not.toContainText(/cost/i);
  await shot(page, "analytics_delivery_estimator_no_cost");

  // 10. the results page for the margin viewer's view is the Administrator's own estimate — recorded through the API
  const mv = await (await request.get(`${API}/api/revisions/${rev}`, { headers: ESTIMATOR })).json();
  expect(JSON.stringify(mv).includes("cost_rate")).toBe(false);
  fs.writeFileSync(path.join(OUT, "LT-01 revision payload (estimator).json"), JSON.stringify(mv, null, 1));
});
