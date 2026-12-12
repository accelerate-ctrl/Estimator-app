/** The refined estimate screens (PLAN.md §52.5, §52.7, §52.8, §52.16; document 12 §9), in the browser,
 * on a SYNTHETIC estimate: one platform, Developer 320 hours and Consultant 160 hours, Medium
 * complexity and risk, an existing client, Onshore.
 *
 * Every expected figure is worked by hand from the seeded rule set and rate card (the same working
 * as backend/tests/refined_estimates.py), never read from the screen:
 *
 *   timeline   1 builder, 4 sprints; 1 + 2 + 1 + 8 + 2 + 2 + 1 + 2 = 19 weeks; Build is weeks 5 to 12
 *   rows       Principal Consultant 5 h × 19 = 95 at $280; Technical Director 5 × 19 = 95 at $295;
 *              Project Manager, Business Analyst Consultant, Solution Architect 20 × 19 = 380 each at
 *              $255, $230, $275 (25 % of a weekly build load of 60 is 15, the nearest of 10, 20, 40
 *              with a tie going up is 20); Developer 40 × 8 + 20 × 7 = 460 at $230; Consultant
 *              20 × 8 + 10 × 7 = 230 at $230; Offshore QA Engineer 20 × 15 = 300 at $85
 *   totals     staffed 2,320 h; revenue $527,625; Medium risk 5 %: contingency $26,381.25, revenue
 *              with contingency $554,006.25; cost $199,635, so the margin is 62.16 % without
 *              contingency and 63.97 % with it
 *   week 1     5 + 5 + 20 + 20 + 20 = 70 h;  week 5: 70 + 40 + 20 + 20 = 150 h
 *
 * The screenshots of the built screens are saved beside the approved mockups as built-NN-*.png. */
import fs from "fs";
import path from "path";
import { execFileSync } from "child_process";
import { APIRequestContext, Page, expect, test } from "@playwright/test";

const ESTIMATOR = { "X-Dev-User": "e2e-estimator@zennify.com" };
const API = "http://localhost:8123";
const OUT = path.resolve(__dirname, "../../docs/design/2026-11-17_estimate_refinement");
const PLATFORM = "Financial Services Cloud";
const A = "Refinement synthetic A";
const B = "Refinement synthetic B";

test.describe.configure({ mode: "serial" });
test.use({ extraHTTPHeaders: ESTIMATOR, viewport: { width: 1440, height: 1000 }, deviceScaleFactor: 2 });

async function enter(page: Page) {
  await expect(page.getByTestId("sign-in")).toHaveCount(0, { timeout: 15_000 });
}

async function shot(page: Page, name: string, fullPage = true) {
  await page.screenshot({ path: path.join(OUT, `${name}.png`), fullPage, animations: "disabled" });
}

/** One section of a screen, for the owner to compare with its mockup. */
async function shotOf(page: Page, selector: string, name: string) {
  await page.locator(selector).first().screenshot({ path: path.join(OUT, `${name}.png`), animations: "disabled" });
}

const json = { ...ESTIMATOR, "Content-Type": "application/json" };

async function newEstimate(request: APIRequestContext, name: string): Promise<{ estimateId: string; rev: string }> {
  const r = await request.post(`${API}/api/estimates`, { headers: json, data: { estimate_name: name, client_name: "Synthetic client" } });
  expect(r.status(), await r.text()).toBeLessThan(300);
  const body = await r.json();
  return { estimateId: body.estimate_id, rev: body.revisions[0].revision_id };
}

async function customLine(request: APIRequestContext, rev: string, name: string, role: string | null, hours: number) {
  const r = await request.post(`${API}/api/revisions/${rev}/lines/custom`, { headers: json, data: {
    template_name: name, platform: PLATFORM, role, level_1_hours: hours, level_2_hours: hours, level_3_hours: hours,
    selected_complexity: 2, quantity: 1, estimating_factor: "Fixed Estimate" } });
  expect(r.status(), await r.text()).toBe(201);
  return r.json();
}

let a: { estimateId: string; rev: string };

test.beforeAll(async ({ request }) => {
  for (const f of fs.readdirSync(OUT)) if (/^built-\d\d/.test(f)) fs.unlinkSync(path.join(OUT, f));
  // estimate A: one complete line, and one custom line saved incomplete (a placeholder name, no role, no hours)
  a = await newEstimate(request, A);
  await customLine(request, a.rev, "Synthetic development work", "Developer", 320);
  await customLine(request, a.rev, "NEW", null, 0);
});

test("REF-UI-01: an incomplete custom line comes first, says what it needs, does not withhold the estimate, and completing it clears the notice", async ({ page }) => {
  // CHANGED 2026-11-19 (PLAN.md §53.9 answer 16, the owner: "the changes were to impact the estimate only through the numbers
  // not the errors i am seeing"). This used to assert that the incomplete line disabled Calculate (gate G1); G1 now informs.
  await page.goto(`estimates/${a.estimateId}`);
  await enter(page);
  // the incomplete line is listed first, though it is line 2
  await expect(page.locator(".cart-line").first()).toHaveAttribute("data-testid", "line-2");
  // CHANGED 2026-11-19 (release 2.1.2, PLAN.md §53.9 answer 17): 0 hours are a number, so the line does not need hours.
  // CHANGED again 2026-11-19 (answer 19, the owner, 2026-11-19: "adjusting factors used to have its pop up page after proceeding with full estimate before generating the full estimate. That is how it should be."): release 2.0.0's two "Proceed to full estimate" buttons are back
  await expect(page.getByTestId("needs-2")).toHaveText("Needs a role and a name");
  await expect(page.getByTestId("incomplete-bar")).toHaveText("1 line to complete: line 2 needs a role and a name. The estimate is calculated with the hours it has, 0 where there are none.");
  await expect(page.getByTestId("gate-message")).toHaveCount(0);
  await expect(page.getByTestId("calculate")).toBeEnabled();
  await expect(page.getByTestId("calculate")).toHaveText("Proceed to full estimate →");
  await expect(page.getByTestId("proceed-top")).toHaveText("Proceed to full estimate →");
  await expect(page.getByTestId("proceed-top")).toBeEnabled();
  await expect(page.getByTestId("choose-factors")).toHaveCount(0);
  // the role is a list of the library's roles with nothing chosen
  await expect(page.getByTestId("complete-role-2")).toHaveValue("");
  await expect(page.getByTestId("complete-role-2").locator("option").first()).toHaveText("Select a role");
  await shot(page, "built-08-scope-lines-to-complete");

  // complete it field by field: the message follows at once, and no reason is asked for
  await page.getByTestId("complete-name-2").fill("Synthetic configuration work");
  await page.getByTestId("complete-name-2").blur();
  await expect(page.getByTestId("incomplete-bar")).toContainText("line 2 needs a role.");
  await page.getByTestId("complete-role-2").selectOption("Consultant");
  await expect(page.getByTestId("incomplete-bar")).toHaveCount(0);              // complete at 0 hours (answer 17)
  // the hours were never what it lacked (0 is a number): they are set as any line's are, under Adjust
  await page.getByTestId("adjust-2").click();
  await page.getByTestId("own-hours-2").fill("160");
  await page.getByTestId("own-hours-2").blur();
  await expect(page.getByTestId("incomplete-bar")).toHaveCount(0);
  await expect(page.getByTestId("gate-clear")).toContainText("The scope is complete");
  await expect(page.getByTestId("complete-2")).toHaveCount(0);
  await expect(page.locator('[data-testid^="override-reason-"]')).toHaveCount(0);
  await expect(page.getByTestId("calculate")).toBeEnabled();
  await page.getByTestId("save-estimate").click();
  await expect(page.getByTestId("saved-hint")).not.toContainText(/unsaved/i);
  await expect(page.getByTestId("working-total")).toContainText("480");
});

test("REF-UI-02: the adjusting factors are chosen at the full-estimate step, nothing pre-selected, all four before Calculate", async ({ page }) => {
  await page.goto(`estimates/${a.estimateId}`);
  await enter(page);
  await page.getByTestId("calculate").click();         // the bottom bar's "Proceed to full estimate" opens the factors (answer 19)
  const step = page.getByTestId("settings-drawer");
  await expect(step).toContainText("Adjusting factors");
  await expect(step).toContainText("Nothing is pre-selected.");
  await expect(step.locator('button[aria-pressed="true"]')).toHaveCount(0);
  await expect(page.getByTestId("settings-proceed")).toBeDisabled();
  await expect(page.getByTestId("factors-left")).toHaveText("4 still to choose.");
  // the size is derived, never chosen
  await expect(page.getByTestId("settings-size-readonly")).toContainText("It is never chosen.");
  await expect(page.getByTestId("settings-size-readonly").locator("button")).toHaveCount(0);

  await page.getByTestId("set-overall_complexity-Medium").click();
  await expect(page.getByTestId("factor-effects")).toContainText("Medium complexity: role tier is at least Medium");
  await page.getByTestId("set-new_logo-No").click();
  await expect(page.getByTestId("factor-effects")).toContainText("Not a new logo");
  await page.getByTestId("set-delivery_location-Onshore").click();
  await expect(page.getByTestId("factors-left")).toHaveText("1 still to choose.");
  await expect(page.getByTestId("settings-proceed")).toBeDisabled();
  // the risk pills carry the contingency of the rule set: Low 0 %, Medium 5 %, High 10 %
  await expect(page.getByTestId("set-risk_level-Medium")).toContainText("5 %");
  await page.getByTestId("set-risk_level-Medium").click();
  await expect(page.getByTestId("factor-effects")).toContainText("Medium risk: contingency would be 5 %, added only when the box is ticked.");
  await expect(page.getByTestId("factors-left")).toHaveText("All four chosen.");
  await shot(page, "built-07-adjusting-factors", false);
  await page.getByTestId("settings-proceed").click();

  await expect(page).toHaveURL(/\/results\//);
  await expect(page.getByTestId("fe-headline")).toContainText("$527,625.00 over 19 weeks");
  await expect(page.getByTestId("fe-size")).toContainText("Medium");

  // a later calculation shows the saved choices
  await page.getByTestId("back").click();
  await page.getByTestId("calculate").click();
  await expect(page.getByTestId("settings-drawer")).toContainText("The choices saved with this estimate.");
  for (const id of ["set-overall_complexity-Medium", "set-new_logo-No", "set-delivery_location-Onshore", "set-risk_level-Medium"]) {
    await expect(page.getByTestId(id)).toHaveAttribute("aria-pressed", "true");
  }
  await expect(page.getByTestId("settings-proceed")).toBeEnabled();
});

async function results(page: Page) {
  await page.goto(`estimates/${a.estimateId}/results/${a.rev}`);
  await enter(page);
  await expect(page.getByTestId("fe-headline")).toContainText("over 19 weeks");
}

test("REF-UI-03: Results is without contingency until the box is ticked, and the tick survives a reload", async ({ page }) => {
  await results(page);
  await expect(page.getByTestId("include-contingency")).not.toBeChecked();
  await expect(page.getByTestId("fe-headline")).toContainText("$527,625.00 over 19 weeks");
  await expect(page.getByTestId("fe-stat-staffed_hours")).toHaveText("2,320");
  await expect(page.getByTestId("fe-stat-revenue")).toHaveText("$527,625.00");
  await expect(page.getByTestId("fe-stat-revenue-note")).toHaveText("without contingency");
  await expect(page.getByTestId("fe-stat-contingency")).toHaveCount(0);
  await expect(page.getByTestId("fe-stat-revenue_with_contingency")).toHaveCount(0);
  await expect(page.getByTestId("fe-stat-margin")).toHaveText("62.16 %");
  await expect(page.getByTestId("fe-stat-margin-note")).toHaveText("without contingency");
  await expect(page.getByTestId("fe-stat-cost")).toHaveCount(0);                    // an estimator is never sent cost
  await expect(page.getByTestId("cont-note")).toHaveText("Ticking adds $26,381.25.");
  await shot(page, "built-01-results-without-contingency");

  await page.getByTestId("include-contingency").check();
  await expect(page.getByTestId("fe-stat-contingency")).toHaveText("$26,381.25");
  await expect(page.getByTestId("fe-stat-revenue_with_contingency")).toHaveText("$554,006.25");
  await expect(page.getByTestId("fe-stat-margin")).toHaveText("63.97 %");
  await expect(page.getByTestId("fe-stat-margin-note")).toHaveText("with contingency");
  await expect(page.getByTestId("fe-headline")).toContainText("$554,006.25 over 19 weeks");
  await expect(page.getByTestId("fe-stat-revenue")).toHaveText("$527,625.00");
  await page.reload();
  await enter(page);
  await expect(page.getByTestId("include-contingency")).toBeChecked();
  await expect(page.getByTestId("fe-headline")).toContainText("$554,006.25 over 19 weeks");
  await shot(page, "built-02-results-with-contingency");
});

test("REF-UI-04: the description, the checks and the build lanes are there; the by-week rows and the lines-traced table are gone", async ({ page }) => {
  await results(page);
  const description = page.getByTestId("description");
  await expect(description).toContainText("HOW THIS ESTIMATE WAS PRODUCED");
  for (const group of ["scope-and-size", "timeline", "roles", "price"]) await expect(page.getByTestId(`desc-group-${group}`)).toBeVisible();
  await expect(page.getByTestId("desc-build_hours")).toContainText("480 hours");
  await expect(page.getByTestId("desc-size")).toContainText("Medium · Medium");
  await expect(page.getByTestId("desc-total_weeks")).toContainText("19 weeks");
  await expect(page.getByTestId("desc-shared")).toContainText("Project Manager, Business Analyst Consultant, Solution Architect");
  // the working opens under the entry
  const total = page.getByTestId("desc-total_weeks");
  await expect(total.locator("dl")).toBeHidden();
  await total.locator("summary").click();
  await expect(total.locator("dl")).toContainText("1 + 2 + 1 + 8 + 2 + 2 + 1 + 2 = 19 weeks.");
  await page.getByTestId("desc-shared").locator("summary").click();
  await expect(page.getByTestId("desc-shared").locator("dl")).toContainText("25 % of 60 = 15, so 20 hours a week");
  await shotOf(page, "#description", "built-04-how-it-was-produced");

  // every check is listed, OK or Check, with a sentence
  const checks = page.getByTestId("fe-checks");
  await expect(checks.locator("li")).toHaveCount(15);           // 15 since TIMELINE_ADJUSTED (PLAN.md §72); 14 since INCOMPLETE_LINES (§53.9 answer 16)
  for (const code of ["UNMAPPED_ROLE", "LANE_SHORTFALL", "SCOPED_TRUNCATED", "SCOPED_NOT_STAFFED", "RATIO_CAPPED", "NO_REASON", "FIXED_WITH_QUANTITY", "MISSING_RATE", "MULESOFT_CONSULTANT", "SIZE", "TOTALS", "VERSIONS", "TIMELINE_ADJUSTED", "STAFFING_ADJUSTED"]) {
    await expect(page.getByTestId(`fe-check-${code}`)).toHaveAttribute("data-ok", "yes");
    await expect(page.getByTestId(`fe-check-${code}`).locator(".okbadge")).toHaveText("OK");
  }
  await expect(page.getByTestId("fe-check-SIZE")).toContainText("Size is Medium, derived from 480 build hours.");
  // the two lanes: Developer 1 × 40 h for 8 weeks, then 20 h a week; Consultant part time, 20 h for 8 weeks, then 10
  const dev = page.getByTestId(`lane-${PLATFORM}|developer`);
  await expect(dev).toContainText("1 × 40 h, 8 wk");
  await expect(dev).toContainText("20 h/wk");
  const cons = page.getByTestId(`lane-${PLATFORM}|consultant`);
  await expect(cons).toContainText("20 h, 8 wk");
  await expect(cons).toContainText("10 h/wk");
  await shotOf(page, "#checks", "built-05-checks-and-lanes");

  // removed from Results (PLAN.md §52.8, §52.16)
  await expect(page.getByTestId("plan-revenue-by-week")).toHaveCount(0);
  await expect(page.getByTestId("plan-cost-by-week")).toHaveCount(0);
  await expect(page.getByTestId("lines-traced")).toHaveCount(0);
  await expect(page.getByText("Revenue by week")).toHaveCount(0);
  await expect(page.getByText(/TRACED INTO THE FULL ESTIMATE/i)).toHaveCount(0);
  await expect(page.getByTestId("nav-lines")).toHaveCount(0);
});

test("REF-UI-05: a whole row and a single cell are adjusted by hand; row, week and estimate totals follow; Back to the rules returns them", async ({ page }) => {
  await results(page);
  await expect(page.getByTestId("adjust-banner")).toHaveCount(0);
  await expect(page.getByTestId("role-hours-pm")).toHaveText("380");
  await expect(page.getByTestId("week-total-1")).toHaveText("70");
  await expect(page.getByTestId("week-total-5")).toHaveText("150");
  await expect(page.getByTestId("plan-total-hours")).toHaveText("2,320");

  // the whole row of the Project Manager to 30 hours a week: 30 × 19 = 570, 190 more than the rules
  await page.getByTestId("role-edit-pm").click();
  const editor = page.getByTestId("row-editor");
  await expect(editor).toContainText("the rules gave 20 hours a week");
  await page.getByTestId("row-editor-hours").fill("30");
  await expect(page.getByTestId("row-editor-scope")).toHaveValue("row");
  await page.getByTestId("row-editor-apply").click();
  await expect(page.getByTestId("role-hours-pm")).toHaveText("570");
  await expect(page.getByTestId("role-revenue-pm")).toHaveText("$145,350.00");          // 570 × $255
  await expect(page.getByTestId("week-total-1")).toHaveText("80");
  await expect(page.getByTestId("plan-total-hours")).toHaveText("2,510");
  await expect(page.getByTestId("fe-stat-staffed_hours")).toHaveText("2,510");
  await expect(page.getByTestId("fe-stat-staffed_hours-note")).toHaveText("rules: 2,320");
  await expect(page.getByTestId("fe-stat-revenue")).toHaveText("$576,075.00");          // 527,625 + 190 × 255
  await expect(page.getByTestId("fe-stat-revenue-note")).toHaveText("rules: $527,625.00");
  // an adjusted cell is marked and shows what the rules gave
  await expect(page.getByTestId("week-cell-pm-1")).toHaveClass(/adj/);
  await expect(page.getByTestId("rule-figure-pm-1")).toHaveText("20");
  await expect(page.getByTestId("adjust-banner")).toHaveText("1 role adjusted: Project Manager. Against the rules: +190 hours · +$48,450.00 revenue.");
  await expect(page.getByTestId("fe-check-STAFFING_ADJUSTED").locator(".okbadge")).toHaveText("Check");
  await expect(page.getByTestId("desc-shared")).toContainText("Project Manager: adjusted by hand in 19 weeks, 380 → 570 hours.");

  // one cell: QA in week 5 from 20 to 0. The totals move as the figure is typed, before it is saved
  const cell = page.getByTestId("cell-input-qa-5");
  await cell.fill("0");
  await expect(page.getByTestId("role-hours-qa")).toHaveText("280");
  await expect(page.getByTestId("week-total-5")).toHaveText("140");                     // 150 + 10 (PM) − 20 (QA)
  await expect(page.getByTestId("plan-total-hours")).toHaveText("2,490");
  await expect(page.getByTestId("fe-stat-staffed_hours")).toHaveText("2,490");
  await expect(page.getByTestId("fe-stat-revenue")).toHaveText("$574,375.00");          // 576,075 − 20 × 85
  // the margin with contingency comes from the server: (603,093.75 − cost) / 603,093.75 with cost 199,635 + 190 × 90 − 20 × 30 = 216,135
  await expect(page.getByTestId("fe-stat-margin")).toHaveText("64.16 %");
  await cell.press("Tab");                                                              // leaving the cell saves it
  await expect(page.getByTestId("adjust-banner")).toContainText("2 roles adjusted: Project Manager, Offshore QA Engineer.");
  await expect(page.getByTestId("rule-figure-qa-5")).toHaveText("20");
  await page.reload();
  await enter(page);
  await expect(page.getByTestId("role-hours-qa")).toHaveText("280");
  await expect(page.getByTestId("role-hours-pm")).toHaveText("570");
  await expect(page.getByTestId("fe-stat-revenue")).toHaveText("$574,375.00");
  await expect(page.getByTestId("fe-headline")).toContainText("$603,093.75 over 19 weeks");   // 574,375 × 1.05, the box still ticked
  await page.getByTestId("role-edit-pm").click();
  await expect(page.getByTestId("row-editor")).toBeVisible();
  await shotOf(page, "#staffing", "built-03-staffing-adjusted");
});

test("REF-UI-06: My Estimates shows each estimate as it was saved, and follows the tick and the adjustments", async ({ page, request }) => {
  // estimate B: calculated, then its only build line becomes Change Management, so the scope has no build hours (G4) and
  // no price. CHANGED 2026-11-19 (PLAN.md §53.9 answer 16): B used to be held by an incomplete line (G1), which no
  // longer withholds an estimate; G4 still does
  const b = await newEstimate(request, B);
  const dev = await customLine(request, b.rev, "Synthetic development work", "Developer", 320);
  const calc = await request.post(`${API}/api/revisions/${b.rev}/calculate`, { headers: json, data: { complexity: "Medium", risk: "Medium", new_logo: false, location: "Onshore" } });
  expect(calc.status(), await calc.text()).toBe(200);
  const moved = await request.patch(`${API}/api/lines/${dev.line_id}`, { headers: json, data: { role: "Change Management Consultant" } });
  expect(moved.status(), await moved.text()).toBe(200);

  await page.goto("");
  await enter(page);
  // A as saved: ticked, and adjusted (REF-UI-05)
  await expect(page.getByTestId(`list-price-${A}`)).toHaveText("$603,093.75");
  await expect(page.getByTestId(`list-contingency-${A}`)).toHaveText("contingency included · 5 %");
  await expect(page.getByTestId(`list-weeks-${A}`)).toHaveText("19 weeks");
  await expect(page.getByTestId(`list-state-${A}`)).toHaveText("Staffing adjusted");
  // B: scope to complete, so no weeks, no price and no contingency
  await expect(page.getByTestId(`list-state-${B}`)).toHaveText("Scope to complete");
  await expect(page.getByTestId(`list-price-${B}`)).toHaveCount(0);
  await expect(page.getByTestId(`list-weeks-${B}`)).toHaveCount(0);
  await expect(page.getByTestId(`list-contingency-${B}`)).toHaveCount(0);
  await shot(page, "built-09-my-estimates");

  // B's Results: no figure, the list of what to complete
  await page.goto(`estimates/${b.estimateId}/results/${b.rev}`);
  await enter(page);
  await expect(page.getByTestId("fe-headline")).toHaveText("Full estimate: Not produced yet");
  await expect(page.getByTestId("gate-G4").locator(".okbadge")).toHaveText("Fix");
  await expect(page.getByTestId("gate-G4")).toContainText("No Developer or Consultant line has hours.");
  await expect(page.getByTestId("gate-G1").locator(".okbadge")).toHaveText("OK");
  await expect(page.getByTestId("fe-stats")).toHaveCount(0);
  await expect(page.getByTestId("week-grid")).toHaveCount(0);
  await expect(page.getByTestId("description")).toHaveCount(0);
  await expect(page.getByText("$")).toHaveCount(0);
  await shot(page, "built-06-scope-to-complete");
  await page.getByTestId("gate-open-G4").click();
  await expect(page.getByTestId("gate-message")).toContainText("No Developer or Consultant line has hours.");

  // A: one row back to the rules, then every adjustment cleared; the rules' figures return exactly
  await results(page);
  await page.getByTestId("role-edit-pm").click();
  await page.getByTestId("row-editor-reset").click();
  await expect(page.getByTestId("role-hours-pm")).toHaveText("380");
  await expect(page.getByTestId("week-cell-pm-1")).not.toHaveClass(/adj/);
  await expect(page.getByTestId("adjust-banner")).toHaveText("1 role adjusted: Offshore QA Engineer. Against the rules: −20 hours · −$1,700.00 revenue.");
  await page.getByTestId("clear-adjustments").click();
  await expect(page.getByTestId("adjust-banner")).toHaveCount(0);
  await expect(page.getByTestId("role-hours-qa")).toHaveText("300");
  await expect(page.getByTestId("plan-total-hours")).toHaveText("2,320");
  await expect(page.getByTestId("fe-stat-revenue")).toHaveText("$527,625.00");
  await expect(page.getByTestId("fe-check-STAFFING_ADJUSTED").locator(".okbadge")).toHaveText("OK");

  await page.getByTestId("results-home").click();
  await expect(page.getByTestId(`list-price-${A}`)).toHaveText("$554,006.25");
  await expect(page.getByTestId(`list-state-${A}`)).toHaveText("As the rules produced it");

  // unticked, the saved figure is the revenue without contingency
  await results(page);
  await page.getByTestId("include-contingency").uncheck();
  await expect(page.getByTestId("fe-headline")).toContainText("$527,625.00 over 19 weeks");
  await page.getByTestId("results-home").click();
  await expect(page.getByTestId(`list-price-${A}`)).toHaveText("$527,625.00");
  await expect(page.getByTestId(`list-contingency-${A}`)).toHaveText("contingency not included");
});

test("REF-UI-07: a library line's hours are adjusted with or without a reason", async ({ page, request }) => {
  const c = await newEstimate(request, "Refinement synthetic C");
  const added = await request.post(`${API}/api/revisions/${c.rev}/lines`, { headers: json, data: { si_id: "SI-DC-037" } });
  expect(added.status(), await added.text()).toBe(201);
  await page.goto(`estimates/${c.estimateId}`);
  await enter(page);
  await page.getByTestId("adjust-1").click();
  // the library's own figure is shown beside the adjustment: 16 hours at Medium × 1 (the source workbook)
  await expect(page.getByTestId("library-hours-1")).toHaveText("Library: 16 hours (Medium × 1)");
  await expect(page.getByTestId("override-reason-1")).toHaveAttribute("placeholder", "Reason (optional)");
  await page.getByTestId("override-1").fill("24");
  await expect(page.getByTestId("apply-override-1")).toBeEnabled();                     // no reason typed
  await page.getByTestId("apply-override-1").click();
  await expect(page.getByTestId("resolved-1")).toContainText("24");
  await expect(page.getByTestId("adjusted-flag-1")).toHaveText("Adjusted · no reason");
  await page.getByTestId("save-estimate").click();
  await expect(page.getByTestId("saved-hint")).not.toContainText(/unsaved/i);
  await page.reload();
  await enter(page);
  await expect(page.getByTestId("resolved-1")).toContainText("24");
  await shot(page, "built-10-library-line-adjusted", false);
});

test("REF-UI-09: the adjusting factors pop up on Proceed to full estimate and the estimate is generated only by the pop-up's Calculate full estimate, with nothing preselected on a new revision, and nothing is produced until four are chosen", async ({ page, request }) => {
  // CHANGED 2026-11-19 (release 2.1.2, PLAN.md §53.9 answer 17, the owner: "The adjusting factors should happen when
  // proceeding to calculating the full estimate, not when designing the estimate lines"). There used to be three ways in:
  // the button at the top of the Workspace, the bar under the lines and Calculate; only Calculate remained.
  // CHANGED again 2026-11-19 (release 2.1.2, PLAN.md §53.9 answer 19, the owner, 2026-11-19: "adjusting factors used to have its pop up page after proceeding with full estimate before generating the full estimate. That is how it should be."):
  // release 2.0.0's flow: both "Proceed to full estimate" buttons open the pop-up; only its "Calculate full estimate" calculates
  // an estimate calculated once (the factors chosen then), read on Results
  const d = await newEstimate(request, "Refinement synthetic D");
  await customLine(request, d.rev, "Synthetic development work", "Developer", 320);
  const calc = await request.post(`${API}/api/revisions/${d.rev}/calculate`, { headers: json, data: { complexity: "Medium", risk: "Medium", new_logo: false, location: "Onshore" } });
  expect(calc.status(), await calc.text()).toBe(200);
  await page.goto(`estimates/${d.estimateId}/results/${d.rev}`);
  await enter(page);
  await expect(page.getByTestId("fe-headline")).toContainText("over 19 weeks");
  // Results itself has no Calculate: a full estimate is produced from the workspace, through the pop-up
  await expect(page.getByTestId("calculate")).toHaveCount(0);
  await expect(page.getByTestId("settings-proceed")).toHaveCount(0);

  // a new revision: the workspace, and no full estimate of its own yet
  await page.getByTestId("new-revision").click();
  await expect(page).toHaveURL(new RegExp(`/estimates/${d.estimateId}$`));
  await expect(page.getByTestId("line-1")).toBeVisible();
  const est = await (await request.get(`${API}/api/estimates/${d.estimateId}`, { headers: ESTIMATOR })).json();
  const rev2 = est.revisions[est.revisions.length - 1].revision_id;
  expect(rev2).not.toBe(d.rev);
  // both ways in open the pop-up, and for the new revision nothing is preselected; nothing else asks for the factors
  await expect(page.getByTestId("proceed-top")).toHaveText("Proceed to full estimate →");
  await expect(page.getByTestId("calculate")).toHaveText("Proceed to full estimate →");
  await expect(page.getByTestId("choose-factors")).toHaveCount(0);
  await expect(page.getByTestId("settings-drawer")).toHaveCount(0);           // a new revision opening asks nothing
  await expect(page.locator("body")).not.toContainText(/factors to choose|choose the adjusting factors/i);
  for (const way of ["proceed-top", "calculate"]) {
    await page.getByTestId(way).click();
    const step = page.getByTestId("settings-drawer");
    await expect(step).toBeVisible();
    await expect(step).toHaveAttribute("role", "dialog");
    await expect(step).toContainText("Nothing is pre-selected.");
    await expect(step.locator('button[aria-pressed="true"]')).toHaveCount(0);
    await expect(page.getByTestId("settings-proceed")).toBeDisabled();
    await expect(page.getByTestId("settings-proceed")).toHaveText("Calculate full estimate");
    await step.getByRole("button", { name: "Cancel" }).click();
    await expect(page.getByTestId("settings-drawer")).toHaveCount(0);
  }
  // closing it produced nothing
  let runs = await (await request.get(`${API}/api/revisions/${rev2}`, { headers: ESTIMATOR })).json();
  expect(runs.latest_run).toBeNull();
  expect(runs.full_estimate).toBeNull();
  // three chosen: still not available
  await page.getByTestId("calculate").click();
  await page.getByTestId("set-overall_complexity-High").click();
  await page.getByTestId("set-new_logo-Yes").click();
  await page.getByTestId("set-delivery_location-Offshore").click();
  await expect(page.getByTestId("settings-proceed")).toBeDisabled();
  await expect(page.getByTestId("factors-left")).toHaveText("1 still to choose.");
  await page.getByTestId("set-risk_level-High").click();
  await page.getByTestId("settings-proceed").click();
  await expect(page).toHaveURL(new RegExp(`/results/${rev2}`));
  runs = await (await request.get(`${API}/api/revisions/${rev2}`, { headers: ESTIMATOR })).json();
  expect([runs.overall_complexity, runs.new_logo, runs.delivery_location, runs.risk_level]).toEqual(["High", true, "Offshore", "High"]);
  // the application refuses a first calculation that carries no factors, whoever asks (the connector included)
  const e = await newEstimate(request, "Refinement synthetic E");
  await customLine(request, e.rev, "Synthetic development work", "Developer", 320);
  const bare = await request.post(`${API}/api/revisions/${e.rev}/calculate`, { headers: json });
  expect(bare.status()).toBe(409);
  expect((await bare.json()).detail.code).toBe("ESTIMATE_GATES_FAILED");
});

test.describe("the rule set in the console", () => {
  test.use({ extraHTTPHeaders: { "X-Dev-User": "e2e-admin@zennify.com" } });

  test("REF-UI-08: the Admin Console shows the weekly values the shared roles are rounded to", async ({ page }) => {
    await page.goto("admin/estimating/rules");
    await expect(page.getByTestId("est-rules")).toBeVisible();
    const bands = page.getByTestId("est-block-ratioRoles.bands");
    await expect(bands).toBeVisible();
    expect(JSON.parse(await bands.innerText())).toEqual([10, 20, 40]);            // PLAN.md §52.3, the seeded rule set
    await bands.scrollIntoViewIfNeeded();
    await shot(page, "built-11-console-bands", false);
  });
});

test("REF-UI-10: scope hours on a role the rules do not count are said to be left out, with why and what to do, and enter the estimate once the role is changed", async ({ page, request }) => {
  // PLAN.md §53.9 answer 9 (the owner, 2026-11-18): the files are followed, and the person estimating is told.
  // 320 Developer hours; a custom Solution Architect line of 400 hours; the library's SI-MC-003, a Solution Architect item of 8 hours at Medium
  const WHY = "The estimating rules count only Developer, Consultant, Change Management Consultant and Data Architect scope hours. " +
    "A Solution Architect is staffed from the platform's build hours (25 % of the weekly build load), not from scope lines.";
  const f = await newEstimate(request, "Refinement synthetic F");
  await customLine(request, f.rev, "Synthetic development work", "Developer", 320);
  await customLine(request, f.rev, "Synthetic architecture", "Solution Architect", 400);
  const lib = await request.post(`${API}/api/revisions/${f.rev}/lines`, { headers: json, data: { si_id: "SI-MC-003" } });
  expect(lib.status(), await lib.text()).toBeLessThan(300);
  await page.goto(`estimates/${f.estimateId}`);
  await enter(page);
  // on each line, visibly, and in a bar above the lines
  const custom = page.getByTestId("not-counted-2");
  await expect(custom).toBeVisible();
  await expect(custom).toContainText("These 400 hours are not in the estimate.");
  await expect(custom).toContainText(WHY);
  await expect(custom).toContainText("Change the role on this line to Developer, Consultant, Change Management Consultant or Data Architect if the work should be estimated.");
  const library = page.getByTestId("not-counted-3");
  await expect(library).toContainText("These 8 hours are not in the estimate.");
  // CHANGED 2026-11-18 (PLAN.md §53.9 answer 12): a library line's role is chosen on the estimate too (REF-UI-11)
  await expect(library).toContainText("Change the role on this line to Developer, Consultant, Change Management Consultant or Data Architect if the work should be estimated.");
  await expect(page.getByTestId("not-counted-1")).toHaveCount(0);
  const bar = page.getByTestId("not-counted-bar");
  await expect(bar).toContainText("2 lines, 408 hours in all, are not in the estimate: line 2, line 3.");
  await expect(bar).toContainText(WHY);
  // the scope total is every line's hours, and beneath it the part that is not in the estimate (as the Scope sheet does)
  await expect(page.getByTestId("working-total")).toContainText("728");
  await expect(page.getByTestId("total-not-counted")).toHaveText("of which not in the estimate: 408 hours");
  // it does not stop the full estimate
  await expect(page.getByTestId("gate-clear")).toBeVisible();
  await shot(page, "built-11-lines-not-counted");

  // the full estimate: the two lines are in none of it, and Results says so in a check and in the description
  const calc = await request.post(`${API}/api/revisions/${f.rev}/calculate`, { headers: json, data: { complexity: "Medium", risk: "Medium", new_logo: false, location: "Onshore" } });
  expect(calc.status(), await calc.text()).toBe(200);
  const fe = (await calc.json()).full_estimate;
  expect(fe.totals.build_hours).toBe(320);
  expect(fe.lines.map((l: any) => l.route)).toEqual(["lane:Financial Services Cloud|developer", "excluded", "excluded"]);
  await page.goto(`estimates/${f.estimateId}/results/${f.rev}`);
  await enter(page);
  const check = page.getByTestId("fe-check-UNMAPPED_ROLE");
  await expect(check).toContainText("408 hours of scope are not in the estimate: line 2 (Solution Architect, 400 hours) and line 3 (Solution Architect, 8 hours).");
  await expect(check).toContainText(WHY);
  await expect(page.getByTestId("desc-scope_not_counted")).toContainText("Scope hours not in the estimate");
  await shotOf(page, '[data-testid="fe-checks"]', "built-12-check-not-counted");

  // "so that they can change the roles": the custom line's role is changed to Developer, and its hours are build hours
  await page.goto(`estimates/${f.estimateId}`);
  await enter(page);
  await page.getByTestId("adjust-2").click();
  await page.getByTestId("own-role-2").selectOption("Developer");
  await expect(page.getByTestId("not-counted-2")).toHaveCount(0);
  await expect(page.getByTestId("not-counted-bar")).toContainText("1 line, 8 hours in all, is not in the estimate: line 3.");
  await expect(page.getByTestId("total-not-counted")).toHaveText("of which not in the estimate: 8 hours");
  await page.getByTestId("save-estimate").click();
  await expect(page.getByTestId("saved-hint")).not.toHaveClass(/unsaved/);
  const again = await request.post(`${API}/api/revisions/${f.rev}/calculate`, { headers: json, data: { complexity: "Medium", risk: "Medium", new_logo: false, location: "Onshore" } });
  expect(again.status(), await again.text()).toBe(200);
  const after = (await again.json()).full_estimate;
  expect(after.totals.build_hours).toBe(720);
  expect(after.lines[1].route).toBe("lane:Financial Services Cloud|developer");
  expect(after.lines[1].staffed_hours).toBeGreaterThan(0);
  expect(after.totals.staffed_hours).toBeGreaterThan(fe.totals.staffed_hours);
});

test("REF-UI-11: a library line's role is chosen on the estimate, upfront and later, beside the library's own; the library item is never changed", async ({ page, request }) => {
  // PLAN.md §53.9 answer 12 (the owner, 2026-11-18): "The estimator cannot change the role in the library line but during
  // the estimation upfront it can. Do not replace the library items at all cost." SI-MC-003, Automation Studio, is a
  // Solution Architect item of the library (8 hours at Medium); 320 Developer hours on Marketing Cloud beside it.
  const library = await (await request.get(`${API}/api/scope-items/SI-MC-003`, { headers: ESTIMATOR })).json();
  expect(library.role_name).toBe("Solution Architect");
  const g = await newEstimate(request, "Refinement synthetic G");
  const dev = await request.post(`${API}/api/revisions/${g.rev}/lines/custom`, { headers: json, data: {
    template_name: "Synthetic development work", platform: "Marketing Cloud", role: "Developer", level_1_hours: 320, level_2_hours: 320,
    level_3_hours: 320, selected_complexity: 2, quantity: 1, estimating_factor: "Fixed Estimate" } });
  expect(dev.status(), await dev.text()).toBe(201);
  await page.goto(`estimates/${g.estimateId}`);
  await enter(page);
  // upfront: added from the catalogue, its role chosen before the line is ever saved
  await page.getByTestId("catalogue-search").fill("Automation Studio");
  await page.getByTestId("add-SI-MC-003").click();
  const draft = page.locator('[data-testid^="role-d"]').first();
  await expect(draft).toHaveValue("Solution Architect");
  const offered = await draft.locator("option").allInnerTexts();
  expect(offered).toEqual(["Developer", "Consultant", "Change Management Consultant", "Data Architect", "Library role (Solution Architect)"]);
  await expect(page.getByTestId("not-counted-bar")).toContainText("8 hours in all");
  await draft.selectOption("Developer");
  await expect(page.getByTestId("not-counted-bar")).toHaveCount(0);
  await page.getByTestId("save-estimate").click();
  await expect(page.getByTestId("saved-hint")).not.toHaveClass(/unsaved/);
  let saved = await (await request.get(`${API}/api/revisions/${g.rev}`, { headers: ESTIMATOR })).json();
  let line = saved.lines.find((l: any) => l.si_id === "SI-MC-003");
  expect([line.snap_role, line.chosen_role, line.role_used]).toEqual(["Solution Architect", "Developer", "Developer"]);
  // the screen shows the library role beside the role used
  await expect(page.getByTestId(`role-used-${line.line_no}`)).toHaveText("Developer · library role Solution Architect");
  const calc = await request.post(`${API}/api/revisions/${g.rev}/calculate`, { headers: json, data: { complexity: "Medium", risk: "Medium", new_logo: false, location: "Onshore" } });
  expect(calc.status(), await calc.text()).toBe(200);
  const fe = (await calc.json()).full_estimate;
  expect(fe.totals.build_hours).toBe(328);
  expect(fe.lines.find((l: any) => l.line_no === line.line_no).route).toBe("lane:Marketing Cloud|developer");
  await shot(page, "built-13-role-chosen-on-the-line");

  // later: back to the library's role on the saved line; excluded again and said so
  await page.reload();
  await enter(page);
  await page.getByTestId(`role-${line.line_no}`).selectOption("Solution Architect");
  await expect(page.getByTestId(`not-counted-${line.line_no}`)).toContainText("These 8 hours are not in the estimate.");
  await page.getByTestId("save-estimate").click();
  await expect(page.getByTestId("saved-hint")).not.toHaveClass(/unsaved/);
  saved = await (await request.get(`${API}/api/revisions/${g.rev}`, { headers: ESTIMATOR })).json();
  line = saved.lines.find((l: any) => l.si_id === "SI-MC-003");
  expect([line.snap_role, line.chosen_role, line.role_used]).toEqual(["Solution Architect", null, "Solution Architect"]);
  const again = await request.post(`${API}/api/revisions/${g.rev}/calculate`, { headers: json, data: { complexity: "Medium", risk: "Medium", new_logo: false, location: "Onshore" } });
  expect((await again.json()).full_estimate.totals.build_hours).toBe(320);
  // the library item is as it was
  expect((await (await request.get(`${API}/api/scope-items/SI-MC-003`, { headers: ESTIMATOR })).json()).role_name).toBe("Solution Architect");
});

test("REF-UI-12: a worksheet's rows marked NEW are named by their label, a subtotal is not imported, and the lines still to complete are one line of words with the list behind a toggle", async ({ page, request }) => {
  // release 2.1.1 (PLAN.md §53.9 answer 15): Development's worksheet layout, synthetic rows. "NEW" in the Scope Item column
  // marks scope the library does not have; its name is in the Scope Item Label column. CHANGED 2026-11-19 (release 2.1.2,
  // PLAN.md §53.9 answer 17): it sat in a Story Name column, which is no longer read as a name (the owner)
  const g = await newEstimate(request, "Refinement synthetic worksheet names");
  const xlsx = path.resolve(__dirname, "../../build/e2e-sdw-new-rows.xlsx");
  const rows = [
    [PLATFORM, "NEW", "Developer", "Medium", "", 1, 40, "", "Synthetic referral intake flow"],
    [PLATFORM, "NEW", "Consultant", "Medium", "", 1, 16, "", "Synthetic welcome email"],
    [PLATFORM, "Subtotal", "", "", "", "", 56, "", ""],
    [PLATFORM, "NEW", "Developer", "Medium", "", 1, "", "", ""],
    [PLATFORM, "NEW", "Consultant", "Medium", "", 1, 8, "", ""],
    [PLATFORM, "NEW", "Developer", "Medium", "", 1, 8, "", ""],
  ];
  execFileSync(path.resolve(__dirname, "../../.venv/bin/python"), ["-c", `
import openpyxl, sys, json
wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Scope Definition"
ws.append(["Platform", "Scope Item", "Role", "Level", "Estimating Factor", "Quantity", "Total Hours", "Assumptions", "Scope Item Label"])
for row in json.loads(sys.argv[2]):
    ws.append(row)
wb.save(sys.argv[1])
`, xlsx, JSON.stringify(rows)]);
  await page.goto(`estimates/${g.estimateId}`);
  await enter(page);
  await page.getByTestId("import-file").setInputFiles(xlsx);
  await expect(page.getByTestId("notice")).toContainText("Imported 5 lines");
  await expect(page.getByTestId("notice")).toContainText("1 row was not scope and not imported (a total, or no scope item, label or description): sheet row 4.");
  await expect(page.getByTestId("line-1")).toContainText("Synthetic referral intake flow");
  await expect(page.getByTestId("line-2")).toContainText("Synthetic welcome email");
  // the three rows marked NEW and named nowhere else ask for a name: none is made up. They inform and do not block
  // (PLAN.md §53.9 answer 16): the estimate proceeds with the hours they have
  // (2.1.2, answer 17: the row with a blank hours cell holds 0, a number; it needs only its name)
  // (a blank hours cell is not zero: line 3 lists hours as information too; the coordinator for the owner, 2026-11-19)
  await expect(page.getByTestId("incomplete-bar")).toContainText("3 lines to complete: 2 need a name, 1 needs hours and a name. The estimate is calculated with the hours they have, 0 where there are none.");
  await expect(page.getByTestId("gate-message")).toHaveCount(0);
  await expect(page.getByTestId("incomplete-lines")).toHaveCount(0);
  await page.getByTestId("incomplete-toggle").click();
  await expect(page.getByTestId("incomplete-toggle")).toHaveText("Hide the lines");
  await expect(page.getByTestId("incomplete-lines").locator("li")).toHaveText(["line 3: needs hours and a name", "line 4: needs a name", "line 5: needs a name"]);
  await page.getByTestId("incomplete-toggle").click();
  await expect(page.getByTestId("incomplete-lines")).toHaveCount(0);
  await expect(page.getByTestId("calculate")).toBeEnabled();
  await page.getByTestId("calculate").click();
  for (const id of ["set-overall_complexity-Medium", "set-risk_level-Medium", "set-new_logo-No", "set-delivery_location-Onshore"]) {
    await page.getByTestId(id).click();
  }
  await page.getByTestId("settings-proceed").click();
  await expect(page).toHaveURL(/\/results\//);
  await expect(page.getByTestId("fe-check-INCOMPLETE_LINES").locator(".okbadge")).toHaveText("Check");
  await page.getByTestId("fe-check-toggle-INCOMPLETE_LINES").click();
  await expect(page.getByTestId("fe-check-lines-INCOMPLETE_LINES").locator("li")).toHaveCount(3);
});
