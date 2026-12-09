/** The redesigned screens (frontend/src/artifact/redesign/) in the web application.
 *
 * The Claude artifact always draws them; the web application draws them for a person who chooses "Try the new
 * screens" in the account menu (frontend/src/main.tsx). These tests walk an estimate end to end through them and
 * hold every figure the screens show to the figure the API returns: the screens present, they never compute. */
import { Page, expect, test } from "@playwright/test";

const ADMIN = { "X-Dev-User": "e2e-admin@zennify.com" };
const ESTIMATOR = { "X-Dev-User": "e2e-estimator@zennify.com" };
const ITEM = "SI-DC-037";

test.describe.configure({ mode: "serial" });
// no choice of screens made: what a person sees after signing in
test.use({ storageState: { cookies: [], origins: [] } });

async function enter(page: Page) {
  await expect(page.getByTestId("sign-in")).toHaveCount(0, { timeout: 15_000 });
}
const usd0 = (v: any) => Number(v).toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });

/** A money figure as the screen shows it, held to the API's number: the screens choose how many decimals, never the amount. */
async function shows(page: Page, testid: string, amount: any) {
  await expect.poll(async () => Number(((await page.getByTestId(testid).first().innerText()).match(/\$[\d,]+(\.\d+)?/) ?? ["NaN"])[0].replace(/[$,]/g, ""))).toBe(Number(amount));
}

async function chooseFactors(page: Page) {
  const step = page.getByTestId("settings-drawer");
  await expect(step).toBeVisible();
  for (const [key, value] of [["overall_complexity", "Medium"], ["new_logo", "No"], ["delivery_location", "Onshore"], ["risk_level", "Medium"]]) {
    if ((await step.locator(`[data-testid^="set-${key}-"][aria-pressed="true"]`).count()) === 0) await page.getByTestId(`set-${key}-${value}`).click();
  }
  await page.getByTestId("settings-proceed").click();
}

test.describe("as an estimator", () => {
  test.use({ extraHTTPHeaders: ESTIMATOR });
  const NAME = `ZR-02 redesigned screens ${Date.now()}`;  // the name is the list's hook, so a rerun on the same database stays its own

  test("ZR-01: the redesigned screens are what a person sees after signing in, with no Analytics tab; the account menu switches to the classic ones and back", async ({ page }) => {
    await page.goto("");
    await enter(page);
    await expect(page.getByTestId("zr-home")).toBeVisible();
    await expect(page.getByTestId("nav-estimates")).toBeVisible();
    await expect(page.getByTestId("nav-catalogue")).toBeVisible();
    await expect(page.getByTestId("nav-analytics")).toHaveCount(0);
    await page.getByTestId("account-menu").click();
    await expect(page.getByRole("menuitem", { name: "Analytics" })).toHaveCount(0);
    await expect(page.getByTestId("screens-switch")).toHaveText("Use the classic screens");
    await page.getByTestId("screens-switch").click();
    await expect(page.getByTestId("new-estimate-name")).toBeVisible();
    await expect(page.getByTestId("zr-home")).toHaveCount(0);
    await expect(page.getByTestId("nav-analytics")).toHaveCount(0);
    await page.reload();
    await expect(page.getByTestId("zr-home")).toHaveCount(0);
    await page.getByTestId("account-menu").click();
    await expect(page.getByTestId("screens-switch")).toHaveText("Use the new screens");
    await page.getByTestId("screens-switch").click();
    await expect(page.getByTestId("zr-home")).toBeVisible();
  });

  test("ZR-02: an estimate is named, scoped, calculated and read back, every figure the API's own", async ({ page, request }) => {
    await page.goto("");
    await enter(page);
    await expect(page.getByTestId("zr-home")).toBeVisible();

    // the name comes first; the estimate exists before any line does
    await page.getByTestId("new-estimate").click();
    await page.getByTestId("new-estimate-name").fill(NAME);
    await page.getByTestId("create-estimate").click();
    await expect(page.getByTestId("zr-studio")).toBeVisible();
    await expect(page.getByTestId("zr-estimate-name")).toContainText(NAME);
    const estimateId = /\/estimates\/([0-9a-f-]{36})/.exec(page.url())![1];
    const revisionId = (await (await request.get(`/api/estimates/${estimateId}`)).json()).revisions.at(-1).revision_id;

    // an item picked from the catalogue waits for its tier: nothing is written until the person chooses one
    // the search reads names and descriptions, as the API's does; an identifier is not a search term
    const item = await (await request.get(`/api/scope-items/${ITEM}`)).json();
    await page.getByTestId("zr-search").fill(item.template_name);
    await page.getByTestId(`zr-pick-${ITEM}`).click();
    await expect(page.getByTestId(`zr-pending-${ITEM}`)).toBeVisible();
    expect((await (await request.get(`/api/revisions/${revisionId}`)).json()).lines).toHaveLength(0);
    await page.getByTestId(`zr-pending-tier-${ITEM}`).selectOption("2");
    await expect(page.getByTestId("zr-line-count")).toHaveText("1");
    await expect(page.getByTestId("zr-saved")).toContainText("All changes saved");

    let revision = await (await request.get(`/api/revisions/${revisionId}`)).json();
    expect(revision.lines).toHaveLength(1);
    expect(revision.lines[0].si_id).toBe(ITEM);
    expect(revision.lines[0].selected_complexity).toBe(2);
    expect(Number(revision.lines[0].current_hours)).toBe(Number(item.level_2_hours));
    await expect(page.getByTestId("zr-scope-hours")).toHaveText(String(Number(item.level_2_hours)));

    // the four factors, then the full estimate
    await page.getByTestId("zr-calculate").click();
    await chooseFactors(page);
    await expect(page.getByTestId("zr-fe")).toBeVisible();
    revision = await (await request.get(`/api/revisions/${revisionId}`)).json();
    const fe = revision.full_estimate;
    expect(revision.calculation_stale).toBe(false);
    await shows(page, "fe-price", fe.totals.revenue);
    await expect(page.getByTestId("fe-stat-total_weeks")).toHaveText(String(fe.derived.total_weeks));
    // an estimator reads the margin and never the cost
    await expect(page.getByTestId("fe-stat-margin")).toBeVisible();
    await expect(page.getByTestId("fe-stat-cost")).toHaveCount(0);
    expect(fe.totals.cost).toBeUndefined();

    // the tick is saved on the revision, and the price shown follows it
    await page.getByTestId("include-contingency").check();
    await shows(page, "fe-price", fe.totals.revenue_with_contingency);
    expect((await (await request.get(`/api/revisions/${revisionId}`)).json()).include_contingency).toBe(true);
    await page.getByTestId("include-contingency").uncheck();
    await shows(page, "fe-price", fe.totals.revenue);

    // every tab draws, with no failed request and no page error
    const problems: string[] = [];
    page.on("pageerror", (e) => problems.push(String(e)));
    page.on("response", (r) => { if (r.url().includes("/api/") && r.status() >= 400) problems.push(`${r.status()} ${r.url()}`); });
    for (const tab of await page.locator('[data-testid^="zr-tab-"]').all()) {
      await tab.click();
      await expect(tab).toHaveAttribute("aria-selected", "true");
    }
    expect(problems).toEqual([]);

    // back in the workspace the price stands, and a changed line says the figures need calculating again
    await page.getByTestId("back").click();
    await expect(page.getByTestId("zr-studio")).toBeVisible();
    await expect(page.getByTestId("zr-price")).toContainText(usd0(fe.totals.revenue));
    await page.getByTestId("results-home").or(page.getByTestId("zr-back-home")).first().click();
    await expect(page.getByTestId(`open-${NAME}`)).toBeVisible();
  });

  test("ZR-03: the Scope catalogue page reads by platform, capability, offering and delivery service, and changes nothing", async ({ page, request }) => {
    const item = await (await request.get(`/api/scope-items/${ITEM}`)).json();
    const writes: string[] = [];
    page.on("request", (r) => { if (r.url().includes("/api/") && r.method() !== "GET") writes.push(`${r.method()} ${r.url()}`); });
    await page.goto("catalogue");
    await enter(page);
    await expect(page.getByTestId("zr-library")).toBeVisible();
    for (const tab of await page.locator('[data-testid^="zc-by-"]').all()) {
      await tab.click();
      await expect(tab).toHaveAttribute("aria-selected", "true");
    }
    // a search reads within the way in that is open (Delivery services lists delivery services only), so the
    // search for an ordinary item is made from Platform, which holds every item
    await page.getByTestId("zc-by-platform").click();
    await expect(page.getByTestId("zc-by-platform")).toHaveAttribute("aria-selected", "true");
    await page.getByTestId("zr-search").fill(item.template_name);
    await expect(page.getByTestId(`zr-item-${ITEM}`)).toBeVisible();
    await page.getByTestId(`zr-details-${ITEM}`).click();
    await expect(page.getByRole("dialog")).toContainText(ITEM);
    expect(writes).toEqual([]);
  });

  test("ZR-04: the estimate made in the new screens opens in the classic ones with the same line and the same price", async ({ page, request }) => {
    await page.addInitScript(() => window.localStorage.setItem("estimator.screens", "classic"));
    await page.goto("");
    await enter(page);
    const mine = (await (await request.get("/api/estimates")).json()).estimates.find((e: any) => e.estimate_name === NAME);
    expect(mine).toBeTruthy();
    const revisionId = (await (await request.get(`/api/estimates/${mine.estimate_id}`)).json()).revisions.at(-1).revision_id;
    const fe = (await (await request.get(`/api/revisions/${revisionId}`)).json()).full_estimate;
    await page.goto(`estimates/${mine.estimate_id}/results/${revisionId}`);
    await expect(page.getByTestId("zr-fe")).toHaveCount(0);
    await shows(page, "fe-stat-revenue", fe.totals.revenue);
  });
});

test.describe("as an administrator", () => {
  test.use({ extraHTTPHeaders: ADMIN });

  test("ZR-05: a margin viewer reads the cost on the new full estimate, the API's own figure", async ({ page, request }) => {
    const est = await (await request.post("/api/estimates", { data: { estimate_name: "ZR-05 cost for a margin viewer" } })).json();
    const revisionId = est.revision_id ?? est.revisions?.at(-1)?.revision_id ?? (await (await request.get(`/api/estimates/${est.estimate_id}`)).json()).revisions.at(-1).revision_id;
    expect((await request.post(`/api/revisions/${revisionId}/lines`, { data: { si_id: ITEM, quantity: 1, selected_complexity: 2, deal_assumptions: null } })).ok()).toBe(true);
    expect((await request.post(`/api/revisions/${revisionId}/calculate`, { data: { complexity: "Medium", risk: "Medium", new_logo: "No", location: "Onshore" } })).ok()).toBe(true);
    const fe = (await (await request.get(`/api/revisions/${revisionId}`)).json()).full_estimate;
    expect(fe.totals.cost).toBeDefined();

    await page.goto(`estimates/${est.estimate_id}/results/${revisionId}`);
    await enter(page);
    await expect(page.getByTestId("zr-fe")).toBeVisible();
    await shows(page, "fe-price", fe.totals.revenue);
    await shows(page, "fe-stat-cost", fe.totals.cost);
  });
});
