/** The eleven acceptance criteria PRD-AC-001..011 as browser tests against
 * the seeded database, with bridges approved in a test fixture (PRD-AC gate).
 * Serial: the fixture state builds forward — proposed-state criteria first,
 * then approval, then the synchronisation criterion last (it applies v7.2). */
import fs from "fs";
import path from "path";
import { execFileSync } from "child_process";
import { APIRequestContext, Page, expect, test } from "@playwright/test";

const ADMIN = { "X-Dev-User": "e2e-admin@zennify.com" };
const ESTIMATOR = { "X-Dev-User": "e2e-estimator@zennify.com" };

test.describe.configure({ mode: "serial" });
test.use({ extraHTTPHeaders: ADMIN });

function psql(sql: string): string {
  return execFileSync(
    "psql",
    ["-t", "-A", "-v", "ON_ERROR_STOP=1", "-h", process.env.PGHOST ?? "localhost", "-U", process.env.PGUSER ?? "postgres", "-d", process.env.PGDATABASE ?? "estimator", "-c", sql],
    { env: { ...process.env, PGPASSWORD: process.env.PGPASSWORD ?? "pg" } },
  ).toString().trim();
}

/** The application opens through its own front door: the proxy has already
 * authenticated, and the landing names the account before the workspace. */
/** There is no door any more: being signed in is being in. This waits for the
 * application shell rather than clicking through a "continue" step, and fails
 * loudly if the sign-in page is showing when it should not be. */
async function enter(page: Page) {
  await expect(page.getByTestId("sign-in")).toHaveCount(0, { timeout: 15_000 });
}

/** The full-estimate step since PLAN.md §52.5: the four adjusting factors are chosen there, nothing is
 * pre-selected, and Calculate is available only when all four are chosen. A test that is not about
 * the factors chooses Medium complexity, not a new logo, Onshore and Medium risk (what the schema's
 * defaults used to supply silently); a factor the test has already chosen is left as chosen. */
const FACTOR_DEFAULTS: Array<[string, string]> = [["overall_complexity", "Medium"], ["new_logo", "No"], ["delivery_location", "Onshore"], ["risk_level", "Medium"]];
async function calculateWithFactors(page: Page) {
  const step = page.getByTestId("settings-drawer");
  await expect(step).toBeVisible();
  for (const [key, value] of FACTOR_DEFAULTS) {
    if ((await step.locator(`[data-testid^="set-${key}-"][aria-pressed="true"]`).count()) === 0) await page.getByTestId(`set-${key}-${value}`).click();
  }
  await page.getByTestId("settings-proceed").click();
}

async function openTrace(page: Page, siId: string) {
  // the catalogue shows fifty at a time with Back and Next, so an item far down
  // a long rail is reached by paging forward rather than by assuming a page size
  const card = page.getByTestId(`open-${siId}`);
  // The list has to have loaded before "is the item here?" means anything: while
  // it is still loading there are no cards AND no pager, which reads exactly
  // like a short list on its only page.
  await expect(page.getByTestId("distinct-count")).not.toHaveText("…", { timeout: 20_000 });
  for (let i = 0; i < 12; i++) {
    if (await card.count()) break;
    const next = page.getByTestId("catalogue-pager-next");
    if ((await next.count()) === 0 || (await next.isDisabled())) break;
    const before = await page.getByTestId("catalogue-pager-position").innerText();
    await next.click();
    // wait for the page to actually move before deciding to move again
    await expect(page.getByTestId("catalogue-pager-position")).not.toHaveText(before, { timeout: 15_000 });
  }
  await card.click();
  await expect(page.getByTestId("trace-panel")).toBeVisible();
}

test("AC-001: the loaded master shows 387 items with fields verbatim and blanks blank", async ({ page }) => {
  await page.goto("catalogue");
  await expect(page.getByTestId("release-badge")).toHaveText(/v7\.1/);
  await expect(page.getByTestId("distinct-count")).toHaveText("387");
  await page.getByTestId("catalogue-search").fill("Identity Resolution Ruleset - Accounts");
  await expect(page.getByTestId("distinct-count")).toHaveText("1");
  await openTrace(page, "SI-DC-037");
  await expect(page.getByTestId("trace-panel")).toContainText("Identity Resolution Ruleset - Accounts & Households");
  await expect(page.getByTestId("trace-panel")).toContainText("blank in the source"); // Assumptions stays blank
});

test("AC-004: a Group row cannot be approved before its Platform bridge, and the rule is named", async ({ page }) => {
  await page.goto("admin/capability");

  // provenance is shown in the words a reviewer needs. PROTOTYPE is what the
  // database recorded and what it keeps — it means "seeded from the evidence
  // gathered during discovery", which is exactly why the row is PROPOSED — but
  // printing the enum raw made the application read as still wired to a prototype
  await page.getByTestId("tab-platform").click();
  await page.getByTestId("platform-filter").fill("Data Cloud");
  const bridge = page.locator('[data-testid^="plink-"]').first();
  await expect(bridge).toContainText("Seeded from discovery evidence");
  await expect(bridge).not.toContainText("PROTOTYPE");
  await expect(bridge.locator(".origin")).toHaveAttribute("data-origin", "PROTOTYPE");
  // where a row came from and whether anyone has checked it are two different
  // questions, and the screen answers both: nothing is approved at this point
  await expect(bridge).toContainText("not yet reviewed");
  await expect(page.getByTestId("platform-review-progress")).toContainText("0 of ");

  await page.getByTestId("tab-group").click();
  await page.getByTestId("group-group-filter").fill("Identity Resolution");
  const lock = page.locator('[data-testid^="locked-"]').first();
  await expect(lock).toContainText("PROPOSED"); // shown locked with the reason
  const approve = page.locator('[data-testid^="approve-group-"]').first();
  await approve.click();
  await expect(page.getByTestId("error-notice")).toContainText(/platform bridge is PROPOSED/i);
});

test("AC-005: an item cannot be linked to a feature row outside its Group's bridge", async ({ request }) => {
  const outsideKey = psql(
    `SELECT f.l4_key FROM capref.l4_feature f
      WHERE f.release_id = 1 AND f.l3_id = 'L3-SF-DC-CORE'
        AND NOT EXISTS (SELECT 1 FROM mapping.group_l4_link g WHERE g.l4_key = f.l4_key) LIMIT 1`,
  );
  const res = await request.post("/api/mapping/item-links", {
    data: { si_id: "SI-DC-037", l4_key: outsideKey },
  });
  expect(res.status()).toBe(409);
  const body = await res.json();
  expect(body.detail.code).toBe("ITEM_LINK_WIDENS_GROUP");
  expect(body.detail.rule).toContain("cannot be linked wider than its Group");
});

test("fixture: approve every seeded bridge and classification through the review API", async ({ request }) => {
  test.setTimeout(600_000);
  const decide = async (path: string) => {
    const res = await request.post(path, { data: { decision: "APPROVE" } });
    expect(res.ok(), `${path}: ${res.status()}`).toBeTruthy();
  };
  const platforms = (await (await request.get("/api/mapping/platform-links?status=PROPOSED&limit=1000")).json()).links;
  for (const link of platforms) {
    await decide(`/api/mapping/platform-links/${encodeURIComponent(link.platform_name)}/${encodeURIComponent(link.l3_id)}/decision`);
  }
  const groups = (await (await request.get("/api/mapping/group-links?status=PROPOSED&limit=1000")).json()).links;
  for (const link of groups) {
    await decide(`/api/mapping/group-links/${encodeURIComponent(link.platform_name)}/${encodeURIComponent(link.group_name)}/${encodeURIComponent(link.l4_key)}/decision`);
  }
  // the per-item narrowing rows: each binds one item to one L4 feature inside
  // its Group's approved bridge, which is what makes the item's sub-capability
  // its own rather than its whole Group's. Reviewed before approval: the API
  // reports each row's Group bridge status, and a row whose bridge is not
  // APPROVED is not approvable and must not be waved through.
  const items = (await (await request.get("/api/mapping/item-links?status=PROPOSED&limit=1000")).json()).links;
  const unreviewable = items.filter((l: any) => !l.approvable);
  // A bare count is not a diagnosis. When this fails it has to say WHICH bridge
  // is unapproved and whether the Platform bridge beneath it was approved
  // either, because the two loops above are the only things that could have
  // left it: the count alone sent an investigation down three blind alleys.
  if (unreviewable.length > 0) {
    const stuckGroups = psql(
      `SELECT coalesce(string_agg(platform_name || ' / ' || group_name || ' / ' || l4_key || ' = ' || mapping_status::text, ' | '), 'none')
         FROM (SELECT * FROM mapping.group_l4_link WHERE mapping_status <> 'APPROVED' ORDER BY 1,2,3 LIMIT 8) x`);
    const stuckPlatforms = psql(
      `SELECT coalesce(string_agg(platform_name || ' / ' || l3_id || ' = ' || mapping_status::text, ' | '), 'none')
         FROM (SELECT * FROM mapping.platform_l3_link WHERE mapping_status <> 'APPROVED' ORDER BY 1,2 LIMIT 8) x`);
    const named = unreviewable.slice(0, 5)
      .map((l: any) => `${l.si_id}/${l.l4_key} (group bridge ${l.group_bridge_status})`).join(", ");
    expect(unreviewable, [
      `narrowing rows outside an approved Group bridge: ${unreviewable.length}`,
      `rows: ${named}`,
      `group bridges still not APPROVED: ${stuckGroups}`,
      `platform bridges still not APPROVED: ${stuckPlatforms}`,
    ].join("\n")).toEqual([]);
  }
  for (const link of items) {
    await decide(`/api/mapping/item-links/${encodeURIComponent(link.si_id)}/${encodeURIComponent(link.l4_key)}/decision`);
  }

  // The ordinary end of a bulk write: analyse what was just written, exactly as
  // infra/scripts/approve_seeded_bridges.sh does. Without it the planner chooses
  // plans for tables it believes are empty and the catalogue takes seconds.
  psql("ANALYZE mapping.platform_l3_link, mapping.group_l4_link, " +
       "mapping.scope_item_feature_link, mapping.scope_item_classification");

  const pending = (await (await request.get("/api/mapping/pending")).json()).pending;
  for (const row of pending.filter((r: any) => r.kind === "CLASSIFICATION" && r.subject.endsWith("CAPABILITY"))) {
    await decide(`/api/mapping/capability-classifications/${encodeURIComponent(row.subject.split(" / ")[0])}/decision`);
  }
  // The offering decisions (migration 0016) arrive PROPOSED like the bridges
  // and are taken on the way the owner takes them (PLAN.md §31.2.6): the High
  // and Medium bands in bulk, each row audited, then the ten Low rows — here
  // in one more band, since this fixture stands in for the owner.
  for (const band of ["H", "M", "L"]) {
    const res = await request.post("/api/offering-review/bulk-approve", { data: { confidence: [band] } });
    expect(res.ok(), `bulk-approve ${band}: ${res.status()}`).toBeTruthy();
  }
  expect(psql("SELECT count(*)::text FROM offering.scope_item_mapping WHERE mapping_status = 'APPROVED'")).toBe("387");
  // schema offering (v5.5, migrations 0015 + 0016): 257 productised items on the rail; 35 delivery services, 70 enabling and 25 gaps carry no offering;
  // the two relationship views stay empty after the approval
  expect(psql("SELECT count(DISTINCT si_id)::text FROM offering.v_rail")).toBe("257");
  expect(psql("SELECT count(*)::text FROM offering.scope_item_mapping WHERE status = 'DELIVERY_SERVICE'")).toBe("35");
  expect(psql("SELECT count(*)::text FROM offering.v_relationship_violations")).toBe("0");
  expect(psql("SELECT count(*)::text FROM offering.v_mapping_link_mismatch")).toBe("0");
  expect(platforms.length).toBe(61);
  expect(groups.length).toBe(191);
  expect(items.length).toBe(637);
  // QA after approval: the narrowing holds the item to one sub-capability on
  // average under two, and no item is narrowed outside its Group's bridge.
  // 1.60 rather than the 1.75 it was: the mean is no longer inflated by the 15
  // delivery activities that used to inherit their Group's whole bridge.
  expect(psql(`SELECT round(avg(n), 2)::text FROM (
      SELECT count(DISTINCT sub_cap_id) AS n FROM mapping.v_scope_item_capability
       WHERE release_id = 1 GROUP BY si_id) c`)).toBe("1.60");
  // and every published item is now either mapped or named: 360 + 27 = 387
  expect(psql(`SELECT (SELECT count(DISTINCT si_id) FROM mapping.v_scope_item_capability)
                    + (SELECT count(*) FROM mapping.filter_delivery_service())`)).toBe("387");
  // a classification of either kind governs (migration 0009): no classified
  // item reaches the capability rail, whatever its Group's bridge says
  expect(psql(`SELECT count(*)::text FROM mapping.v_scope_item_capability c
      JOIN mapping.scope_item_classification k ON k.si_id = c.si_id AND k.domain = 'CAPABILITY'`)).toBe("0");
  expect(psql(`SELECT count(*)::text FROM mapping.v_scope_item_feature f
      JOIN gsim.scope_item s ON s.si_id = f.si_id
      WHERE f.release_id = 1 AND NOT EXISTS (
        SELECT 1 FROM mapping.group_l4_link g
         WHERE g.release_id = f.release_id AND g.l4_key = f.l4_key
           AND g.platform_name = s.platform_name AND g.group_name = s.group_name
           AND g.mapping_status = 'APPROVED')`)).toBe("0");
});

test("AC-002: filtering by an L2 returns every item of the bridged Group once, with justification and evidence", async ({ page }) => {
  await page.goto("catalogue");
  await page.getByTestId("rail-capability").click();
  await page.getByTestId("l1-P4C1.4").click();
  await page.getByTestId("l2-P4C1.4.2").click();
  // 8 distinct items are narrowed onto this L2; every item of the Identity
  // Resolution group appears among them, once each. Before the per-item
  // narrowing rows were approved this read 13, because five further items
  // inherited the L2 from their Group rather than carrying it themselves.
  await expect(page.getByTestId("distinct-count")).toHaveText("8");
  for (const si of ["SI-DC-037", "SI-DC-038", "SI-DC-039", "SI-DC-040"]) {
    await expect(page.getByTestId(`card-${si}`)).toHaveCount(1);
  }
  await openTrace(page, "SI-DC-037");
  await expect(page.getByTestId("l3-justification")).toContainText("L3-SF-DATA-CLOUD");
  await expect(page.getByTestId("l4-evidence")).toContainText("Calculated Insight for Identity Resolution");
});

test("AC-022: delivery and service activities are named in the capability rail, not dropped from it", async ({ page }) => {
  await page.goto("catalogue");
  await page.getByTestId("rail-capability").click();

  // beside the capabilities, not inside them: it is scope with hours that
  // delivers no capability, and an item that quietly vanished would read as a
  // mapping gap rather than as what it is
  const rail = page.getByTestId("rail-delivery-service");
  await expect(rail).toContainText("Delivery & Service Activities");
  await expect(rail).toContainText("27");

  await rail.click();
  await expect(page.getByTestId("distinct-count")).toHaveText("27");
  await page.getByTestId("catalogue-search").fill("Executive Readout");
  await expect(page.getByTestId("distinct-count")).toHaveText("1");
  // the card says what the item is rather than what it lacks — and never calls a productised item a delivery
  // service: on the seed Executive Readout is SERVICE_ACTIVITY on the capability side while the reference keeps it
  // productised under Agentic Workforce (ruling R3 KEEP), so the card names the disagreement (PLAN.md §36)
  await expect(page.locator('[data-testid^="card-"]').first()).toContainText("SERVICE ACTIVITY · OFFERING RAIL DISAGREES");
  await page.getByTestId("catalogue-search").fill("Deployment");
  await expect(page.getByTestId("card-SI-AGF-009")).toContainText("DELIVERY / SERVICE");
  await page.getByTestId("catalogue-search").fill("Executive Readout");

  // it reaches no CAPABILITY, however its Group is bridged. Its OFFERING is a
  // reviewed decision of its own since migration 0016, and the workbook makes
  // the Executive Readout a capability Agentic Workforce sells (C01) — the two
  // rails answer different questions.
  await openTrace(page, "SI-AGF-011");
  await expect(page.locator('[data-testid="capability-row"]')).toHaveCount(0);
  await expect(page.getByTestId("offering-decision")).toContainText("Productised · Agentic Workforce");
});

test("AC-027: switching rails filters by the rail you are on, not by the one you left", async ({ page }) => {
  // The reported defect, walked exactly as it happened: Platform is the rail the
  // catalogue opens on, so a Platform gets picked first; switching to Capability
  // then sent platform= AND l1=, which the API refuses with ONE_RAIL_AT_A_TIME,
  // and the swallowed 422 left the Platform cards on screen. From the outside
  // that is "the capability filter does nothing" — the request never changed.
  await page.goto("catalogue");
  await expect(page.getByTestId("distinct-count")).toHaveText("387");

  // 1. pick a Platform, and hold on to what that rail answers
  await page.getByTestId("rail-platform").click();
  await page.getByTestId("platform-Data Cloud").click();
  await expect(page.getByTestId("distinct-count")).not.toHaveText("387");
  const platformCount = await page.getByTestId("distinct-count").textContent();

  // 2. switch to Capability with that Platform still picked, and filter
  await page.getByTestId("rail-capability").click();
  const l1 = page.locator('[data-testid^="l1-"]').first();
  await expect(l1).toBeVisible();
  const l1Count = (await l1.locator(".count").textContent())?.trim();
  await l1.click();

  // the count is the capability's own, not the platform's and not a stale number
  await expect(page.getByTestId("catalogue-error")).toHaveCount(0);
  await expect(page.getByTestId("distinct-count")).toHaveText(l1Count!);
  expect(l1Count).not.toBe(platformCount);

  // 3. and going back to Platform does not carry the capability with it
  await page.getByTestId("rail-platform").click();
  await expect(page.getByTestId("catalogue-error")).toHaveCount(0);
  await expect(page.getByTestId("distinct-count")).toHaveText("387");   // selection put down on the way out

  // 4. the Offering rail answers on its own terms too
  await page.getByTestId("rail-offering").click();
  const off = page.locator('[data-testid^="offering-"]').first();
  await expect(off).toBeVisible();
  const offCount = (await off.locator(".count").textContent())?.trim();
  await off.click();
  await expect(page.getByTestId("catalogue-error")).toHaveCount(0);
  await expect(page.getByTestId("distinct-count")).toHaveText(offCount!);
});

test("AC-003: the trace reached through the Offering rail equals the Capability rail's", async ({ page }) => {
  const read = async () => {
    // the panel loads its three sections progressively; wait for both. Two
    // offering rows since migration 0016: the reviewed decision (Data
    // Modernization) and the one offering the item also delivers (FSCP) —
    // where the catalogue's derivation gave seven.
    await expect(page.locator('[data-testid="offering-row"]')).toHaveCount(2);
    await expect(page.locator('[data-testid="capability-row"]').first()).toBeVisible();
    return {
      caps: await page.locator('[data-testid="capability-row"]').allInnerTexts(),
      offs: await page.locator('[data-testid="offering-row"]').allInnerTexts(),
    };
  };
  await page.goto("catalogue");
  await page.getByTestId("rail-offering").click();
  await page.getByTestId("offering-OFF-DMOD").click();
  await openTrace(page, "SI-DC-037");
  const viaOffering = await read();

  await page.goto("catalogue");
  await page.getByTestId("rail-capability").click();
  await page.getByTestId("l1-P4C1.4").click();
  await openTrace(page, "SI-DC-037");
  const viaCapability = await read();
  expect(viaOffering).toEqual(viaCapability);
});

let estimateUrl = "";

test("AC-006 setup: an estimate calculates 48 hours from the snapshot", async ({ browser }) => {
  const context = await browser.newContext({ extraHTTPHeaders: ESTIMATOR });
  const page = await context.newPage();
  await page.goto("");
  await enter(page);
  await page.getByTestId("new-estimate-name").fill("AC estimate");
  await page.getByTestId("new-estimate-client").fill("Acceptance client");
  await page.getByTestId("new-estimate").click();
  await expect(page.getByTestId("estimate-name")).toBeVisible();   // v2: the build screen carries the name, not a revision label (doc 13 §11)
  // the workspace opens with nothing behind it: no estimate, no revision, no
  // address to come back to — that arrives with the first Save
  await expect(page).toHaveURL(/\/estimates\/new/);

  await page.getByTestId("catalogue-search").fill("Identity Resolution Ruleset - Accounts");
  await page.getByLabel("Quantity for SI-DC-037").fill("3");
  await page.getByTestId("add-SI-DC-037").click();
  // nothing reaches the database until Save: the line is in the draft, and the
  // panel says so before it says anything else
  await expect(page.getByTestId("saved-hint")).toContainText("1 unsaved change");
  await page.getByTestId("save-estimate").click();
  await expect(page.getByTestId("saved-hint")).not.toContainText("unsaved");
  // and now it has one, which is the address every later test reopens
  await expect(page).not.toHaveURL(/\/estimates\/new/);
  estimateUrl = page.url();
  await expect(page.getByTestId("line-1")).toContainText("SI-DC-037");
  await page.getByTestId("calculate").click();
  await calculateWithFactors(page); // the five deal settings, then the estimate
  await expect(page.getByTestId("scope-hours")).toHaveText("48"); // Level 2 Hours 16 x 3
  // version 2 (handoff_v2/docs/13 §11): the run cites the active rule set and the full estimate's phases carry weeks
  await expect(page.getByTestId("run-provenance")).toContainText(/rule v2\.\d+\.0/);
  await expect(page.getByTestId("phase-strip")).toBeVisible();
  await expect(page.getByTestId("phase-weeks-build")).toContainText(/\d+ wks?/);
  await expect(page.getByTestId("fe-stat-total_weeks")).toHaveText(/^\d+$/);
  await context.close();
});

test("AC-006: the saved revision reopens identically after the master changes underneath", async ({ browser }) => {
  psql("UPDATE gsim.scope_item SET description = 'MOVED UNDERNEATH', level_2_hours = 20 WHERE si_id = 'SI-DC-037'");
  const context = await browser.newContext({ extraHTTPHeaders: ESTIMATOR });
  const page = await context.newPage();
  await page.goto(estimateUrl);
  await expect(page.getByTestId("resolved-1")).toHaveText("48 h"); // snapshot, not 20 x 3
  await page.getByTestId("calculate").click();
  await calculateWithFactors(page);
  await expect(page.getByTestId("scope-hours")).toHaveText("48");
  psql("UPDATE gsim.scope_item SET description = 'restored for later tests', level_2_hours = 16 WHERE si_id = 'SI-DC-037'");
  await context.close();
});

test("AC-007: adjusting the hours offers a reason, does not require one, and never refuses the edit", async ({ browser }) => {
  const context = await browser.newContext({ extraHTTPHeaders: ESTIMATOR });
  const page = await context.newPage();
  await page.goto(estimateUrl);
  await page.getByTestId("adjust-1").click(); // Adjust opens the deal adjustments (PLAN.md §48)

  await page.getByTestId("override-1").fill("99");
  // CHANGED 2026-11-18 (PLAN.md §52.5, decision D30): a reason for adjusted hours is optional. The
  // button used to be disabled, with a hint, until a reason was typed; now the adjustment can be
  // applied at once and the reason field says it is optional.
  await expect(page.getByTestId("apply-override-1")).toBeEnabled();
  await expect(page.getByTestId("override-hint-1")).toHaveCount(0);
  await expect(page.getByTestId("override-reason-1")).toHaveAttribute("placeholder", "Reason (optional)");

  await page.getByTestId("override-reason-1").fill("client capped the effort");
  await expect(page.getByTestId("apply-override-1")).toBeEnabled();
  await page.getByTestId("apply-override-1").click();
  await expect(page.getByTestId("error-notice")).toHaveCount(0);
  await expect(page.getByTestId("saved-hint")).toContainText("unsaved");

  await page.getByTestId("save-estimate").click();
  await expect(page.getByTestId("saved-hint")).not.toContainText("unsaved");
  await page.getByTestId("calculate").click();
  await calculateWithFactors(page);
  await expect(page.getByTestId("scope-hours")).toHaveText("99"); // the adjustment wins over tier x quantity
  await context.close();
});

/** An Administrator's own estimate. An estimate is its owner's (PLAN.md §19.7):
 * the Administrator role reads everyone's for the console and changes none of
 * them, so proposing a library item from a custom line happens in an estimate
 * the Administrator built — never in the estimator's. */
async function ownEstimate(page: Page, name: string) {
  await page.goto("");
  await enter(page);
  await page.getByTestId("new-estimate-name").fill(name);
  await page.getByTestId("new-estimate").click();
  await expect(page.getByTestId("estimate-name")).toBeVisible();   // v2: the build screen carries the name, not a revision label (doc 13 §11)
}

test("AC-008: an approved candidate under a bridged Group publishes as the next identifier with full linkage", async ({ page }) => {
  await ownEstimate(page, "Admin library proposals");
  await page.getByTestId("open-custom").click();
  await page.getByTestId("cf-name").fill("Identity Resolution Ruleset - Acceptance");
  await page.getByTestId("cf-platform").selectOption("Data Cloud");
  await page.getByTestId("cf-group").fill("Identity Resolution");
  await page.getByTestId("cf-description").fill("Acceptance candidate under a bridged Group");
  await page.getByTestId("cf-role").selectOption("Consultant");   // no role is pre-chosen any more (PLAN.md §52.5): the test picks the one the default used to supply
  await page.getByTestId("cf-hours").fill("4");
  await expect(page.getByTestId("cf-total")).toHaveText("= 4 h");
  await page.getByTestId("cf-add").click();
  // a custom line is a draft like any other addition; promoting it to the
  // shared library needs a line that exists, so it is saved first
  await expect(page.getByTestId("saved-hint")).toContainText("unsaved");
  await page.getByTestId("save-estimate").click();
  await expect(page.getByTestId("saved-hint")).not.toContainText("unsaved");
  const acceptanceLine = page.locator(".cart-line", { hasText: "Identity Resolution Ruleset - Acceptance" });
  await acceptanceLine.locator(".line-head").click();
  await acceptanceLine.locator('[data-testid^="promote-"]').click();
  await expect(page.getByTestId("notice")).toContainText("Candidate created");

  await page.goto("admin/gsim");
  await page.getByTestId("approve-Identity Resolution Ruleset - Acceptance").click();
  await page.locator(".segmented button", { hasText: "APPROVED" }).click();
  await page.getByTestId("publish-Identity Resolution Ruleset - Acceptance").click();
  await expect(page.getByTestId("notice")).toContainText("Published as SI-DC-058");
  await expect(page.getByTestId("notice")).toContainText("no mapping step");

  await page.goto("catalogue");
  await page.getByTestId("catalogue-search").fill("Identity Resolution Ruleset - Acceptance");
  await openTrace(page, "SI-DC-058");
  await expect(page.getByTestId("trace-panel")).toContainText("P4C1.4.2");
  await expect(page.getByTestId("trace-panel")).toContainText("Master & Reference Data Management");
  await expect(page.getByTestId("l3-justification")).toContainText("L3-SF-DATA-CLOUD");
  // the panel fills its three sections progressively, so this waits rather
  // than counting once. The offering is decided at publication (migration
  // 0016): the rule routes Data Cloud to Data Modernization and the linker
  // places the item from its approved precedent, automatically, for a person
  // to confirm — one offering, not the Group's seven.
  await expect(page.locator('[data-testid="offering-row"]')).toHaveCount(1);
  await expect(page.getByTestId("offering-decision")).toContainText("Data Modernization");
});

test("AC-009: publication under an unbridged Group proposes NO_CAPABILITY_LINK, visible on Data Quality", async ({ page, request }) => {
  await ownEstimate(page, "Admin territory proposal");
  await page.getByTestId("open-custom").click();
  await page.getByTestId("cf-name").fill("Brand New Territory Item");
  await page.getByTestId("cf-platform").selectOption("Data Cloud");
  await page.getByTestId("cf-group").fill("Brand New Territory");
  await page.getByTestId("cf-description").fill("Acceptance candidate under an unbridged Group");
  await page.getByTestId("cf-role").selectOption("Consultant");   // no role is pre-chosen any more (PLAN.md §52.5): the test picks the one the default used to supply
  await page.getByTestId("cf-hours").fill("2");
  await page.getByTestId("cf-add").click();
  // a custom line is a draft like any other addition; promoting it to the
  // shared library needs a line that exists, so it is saved first
  await expect(page.getByTestId("saved-hint")).toContainText("unsaved");
  await page.getByTestId("save-estimate").click();
  await expect(page.getByTestId("saved-hint")).not.toContainText("unsaved");
  const territoryLine = page.locator(".cart-line", { hasText: "Brand New Territory Item" });
  await territoryLine.locator(".line-head").click();
  await territoryLine.locator('[data-testid^="promote-"]').click();
  await expect(page.getByTestId("notice")).toContainText("Candidate created");

  await page.goto("admin/gsim");
  await page.getByTestId("approve-Brand New Territory Item").click();
  await page.locator(".segmented button", { hasText: "APPROVED" }).click();
  await page.getByTestId("publish-Brand New Territory Item").click();
  await expect(page.getByTestId("notice")).toContainText("NO_CAPABILITY_LINK");
  await expect(page.getByTestId("notice")).toContainText("SI-DC-059");

  const pending = (await (await request.get("/api/mapping/pending")).json()).pending;
  expect(pending.some((r: any) => r.subject === "SI-DC-059 / CAPABILITY" && r.mapping_status === "PROPOSED")).toBe(true);
  await page.goto("data-quality");
  // the gap is visible: the item sits in "items without capability" until the
  // classification (queued for review above) is approved
  await page.getByTestId("dq-v_items_without_capability").click();
  await expect(page.getByTestId("dq-rows-v_items_without_capability")).toContainText("SI-DC-059");
});

test("AC-011: identities outside the workspace are denied before the application loads", async ({ browser }) => {
  const denied = await browser.newContext({ extraHTTPHeaders: { "X-Dev-User": "intruder@gmail.com" } });
  const page = await denied.newPage();
  await page.goto("");
  await expect(page.getByTestId("access-denied")).toContainText(/restricted to Zennify accounts/i);
  await denied.close();

  // No identity at all, at both addresses, because they answer differently now
  // and both answers have to be the right one.
  // (extraHTTPHeaders is cleared explicitly — newContext inherits test.use options)
  const anonymous = await browser.newContext({ extraHTTPHeaders: {} });
  const anonPage = await anonymous.newPage();
  // the root is the front door: it renders for anybody, and it is not the
  // application — no navigation bar, nothing of the catalogue, nothing of anyone
  await anonPage.goto("/");
  await expect(anonPage.getByRole("link", { name: "Sign in with Google" })).toBeVisible();
  await expect(anonPage.locator(".topbar")).toHaveCount(0);
  // and /app, which in the deployment the proxy would never let them reach at
  // all, still refuses on its own: the shell loads, /api/me answers 401, and the
  // sign-in panel is what they get — never the workspace
  await anonPage.goto("");
  await expect(anonPage.getByTestId("signin-error")).toBeVisible();
  await expect(anonPage.locator(".topbar")).toHaveCount(0);
  await anonymous.close();
  // membership of the Estimator Workspace group itself is enforced by the
  // Identity-Aware Proxy in front of the service (Phase 5), before any request
  // reaches the application
});

test("AC-012: the admin layer is the Administrator's, and closed to everyone else", async ({ browser }) => {
  const context = await browser.newContext({ extraHTTPHeaders: ESTIMATOR });
  const page = await context.newPage();
  await page.goto("");
  await enter(page);
  // the bar offers no way in, because there is nothing this account may administer
  await expect(page.getByTestId("nav-admin")).toHaveCount(0);
  await page.getByTestId("account-menu").click();
  await expect(page.getByTestId("sign-out")).toBeVisible();          // the way out is always reachable
  await expect(page.getByRole("menuitem", { name: "Admin Console" })).toHaveCount(0);
  await page.keyboard.press("Escape");
  await page.mouse.click(5, 300);

  // and typing the address does not get them there either
  for (const route of ["admin/gsim", "admin/scope-items", "admin/capability", "admin/offering", "admin/patterns",
                       "data-quality", "sync", "audit", "admin/access"]) {
    await page.goto(route);
    await expect(page.getByTestId("admin-denied"), `${route} must be refused`).toBeVisible();
  }
  // /admin itself is honest rather than blank: it names what they would need
  await page.goto("admin");
  await expect(page.getByTestId("admin-nothing")).toBeVisible();

  // adding to the shared library is not offered on their own estimate...
  await page.goto("");
  await page.getByTestId("new-estimate-name").fill("Estimator's own estimate");
  await page.getByTestId("new-estimate").click();
  await expect(page.getByTestId("open-custom")).toBeVisible();      // a custom line is theirs to make
  await expect(page.getByTestId("open-library")).toHaveCount(0);    // the library is not

  // ...and the interface hiding it is not the only thing stopping them
  const refused = await page.request.post("/api/candidates", {
    headers: ESTIMATOR,
    data: {
      platform_name: "Data Cloud", group_name: "Identity Resolution", template_name: "Straight at the API",
      description: "bypassing the interface", role_name: "Consultant",
      level_1_hours: 1, level_2_hours: 2, level_3_hours: 3,
    },
  });
  expect(refused.status()).toBe(403);
  // a specialist role is not an Administrator: granting one opens nothing
  psql("INSERT INTO auth.user_role (user_id, role_code, granted_by) VALUES " +
       "('e2e-estimator@zennify.com','GSIM_STEWARD','ac-012'), " +
       "('e2e-estimator@zennify.com','CAPABILITY_MAPPING_REVIEWER','ac-012') ON CONFLICT DO NOTHING");
  await page.goto("admin");
  await expect(page.getByTestId("admin-nothing")).toBeVisible();
  await page.goto("admin/gsim");
  await expect(page.getByTestId("admin-denied")).toBeVisible();
  expect((await page.request.get("/api/mapping/pending", { headers: ESTIMATOR })).status()).toBe(403);
  psql("DELETE FROM auth.user_role WHERE user_id='e2e-estimator@zennify.com' AND granted_by='ac-012'");
  await context.close();
});

test("AC-015: the navigation bar reaches every destination the account holds", async ({ page }) => {
  await page.goto("");
  await enter(page);
  // the bar names where you can go, and says where you are
  await expect(page.getByTestId("nav-estimates")).toHaveAttribute("aria-current", "page");
  await page.getByTestId("nav-catalogue").click();
  await expect(page).toHaveURL(/\/catalogue$/);
  await expect(page.getByTestId("nav-catalogue")).toHaveAttribute("aria-current", "page");
  // breadcrumbs get you back without the browser button
  await expect(page.getByTestId("breadcrumbs")).toContainText("Scope catalogue");
  await page.getByTestId("breadcrumbs").getByRole("link", { name: "My estimates" }).click();
  await expect(page).toHaveURL(/\/app\/?$/);
  // the account menu holds who you are and the way out
  await page.getByTestId("account-menu").click();
  await expect(page.getByTestId("sign-out")).toBeVisible();
  await page.getByRole("menuitem", { name: "Admin Console" }).click();
  await expect(page).toHaveURL(/\/admin$/);
  await expect(page.getByTestId("nav-admin")).toHaveAttribute("aria-current", "page");

  // and every screen undoes the last move, which is what people mean by "back":
  // two steps in, two steps out, without reaching for the browser
  await page.getByTestId("admin-card-/admin/capability").click();
  await expect(page).toHaveURL(/\/admin\/capability$/);
  await page.getByTestId("back").click();
  await expect(page).toHaveURL(/\/admin$/);
  await page.getByTestId("back").click();
  await expect(page).toHaveURL(/\/app\/?$/);
});

test("AC-016: an estimate can be saved and exported from the scope it is built on", async ({ browser }) => {
  const context = await browser.newContext({ extraHTTPHeaders: ESTIMATOR });
  const page = await context.newPage();
  await page.goto("");
  await enter(page);
  await page.getByTestId("new-estimate-name").fill("Save and export");
  await page.getByTestId("new-estimate").click();

  // Import SDW is offered on the estimate itself, not only on the way in
  await expect(page.getByTestId("import")).toBeVisible();

  // export needs a line to export
  await expect(page.getByTestId("export-lines")).toBeDisabled();
  await page.getByTestId("catalogue-search").fill("Identity Resolution Ruleset - Accounts");
  await page.getByTestId("add-SI-DC-037").click();
  // a staged addition is numbered as a draft until Save gives it a line number
  await expect(page.getByTestId("line-d1")).toContainText("SI-DC-037");

  // the line is a draft: it is in front of you, and it is not in the database.
  // The export reads what is saved, so it stays shut until the draft is committed
  await expect(page.getByTestId("saved-hint")).toContainText("1 unsaved change");
  await expect(page.getByTestId("export-lines")).toBeDisabled();

  // Discard puts the panel back, and writes nothing either way
  await page.getByTestId("discard-changes").click();
  await expect(page.getByTestId("saved-hint")).not.toContainText("unsaved");
  await expect(page.getByTestId("line-d1")).toHaveCount(0);

  await page.getByTestId("add-SI-DC-037").click();

  // a draft is a whole line, not a placeholder: an adjustment made on it before
  // it is ever saved is part of what Save commits, not something to retype after
  await page.getByTestId("adjust-d1").click();
  await page.getByTestId("override-d1").fill("7");
  await page.getByTestId("override-reason-d1").fill("one integration only, agreed on the call");
  await page.getByTestId("apply-override-d1").click();

  // the name and the client are in the same working set as the lines: typing
  // here counts as a change and writes nothing until Save
  await page.getByTestId("estimate-client").fill("A client typed but not tabbed away from");
  await expect(page.getByTestId("saved-hint")).toContainText("2 unsaved changes");
  await page.getByTestId("save-estimate").click();
  await expect(page.getByTestId("notice")).toContainText("Saved");
  await expect(page.getByTestId("saved-hint")).not.toContainText("unsaved");
  await expect(page.getByTestId("export-lines")).toBeEnabled();

  // and it survives the round trip through the database
  await page.reload();

  // the x removes a line where it sits. The row is closed — that is the point:
  // removing something should not cost an expand, a scroll and a second click
  await expect(page.getByTestId("line-1")).toBeVisible();
  await page.getByTestId("remove-1").click();
  await expect(page.getByTestId("line-1")).toHaveCount(0);
  await expect(page.getByTestId("saved-hint")).toContainText("1 unsaved change");
  await page.getByTestId("discard-changes").click();        // and nothing was written
  await expect(page.getByTestId("line-1")).toBeVisible();

  await page.getByTestId("adjust-1").click();
  await expect(page.getByTestId("override-1")).toHaveValue("7");
  await expect(page.getByTestId("override-reason-1")).toHaveValue("one integration only, agreed on the call");
  await page.goto("");
  await expect(page.getByTestId("estimate-Save and export")).toContainText("A client typed but not tabbed away from");
  await context.close();
});

test("AC-025: New estimate opens a workspace and writes nothing until Save", async ({ browser }) => {
  // The rule in the product owner's words: users should be able to click create
  // estimates, build them, and save — that is when they get stored. Two earlier
  // versions got this wrong in opposite directions: the first wrote the row on
  // the click, and the second stopped that by disabling the button until a name
  // was typed, which fixed the symptom by removing the feature.
  const context = await browser.newContext({ extraHTTPHeaders: ESTIMATOR });
  const page = await context.newPage();
  await page.goto("");
  await enter(page);

  // 1. both buttons are live with nothing typed. This is the regression that
  //    made the application unusable, so it is asserted first.
  await expect(page.getByTestId("new-estimate")).toBeEnabled();
  await expect(page.getByTestId("import-sdw")).toBeEnabled();

  // 2. clicking opens a workspace that has nothing behind it
  await page.getByTestId("new-estimate-name").fill("Built before saved");
  await page.getByTestId("new-estimate").click();
  await expect(page).toHaveURL(/\/estimates\/new/);
  await expect(page.getByTestId("estimate-name")).toHaveValue("Built before saved");
  await expect(page.getByTestId("estimate-name")).toBeVisible();   // v2: the build screen carries the name, not a revision label (doc 13 §11)

  // 3. build in it, and it is still nowhere but on this screen
  await page.getByTestId("catalogue-search").fill("Identity Resolution Ruleset - Accounts");
  await page.getByTestId("add-SI-DC-037").click();
  await expect(page.getByTestId("saved-hint")).toContainText("unsaved");
  await expect(page).toHaveURL(/\/estimates\/new/);

  // 4. Save is the moment it is stored, and the address stops saying "new"
  await page.getByTestId("save-estimate").click();
  await expect(page.getByTestId("saved-hint")).not.toContainText("unsaved");
  await expect(page).not.toHaveURL(/\/estimates\/new/);
  await page.goto("");
  await expect(page.getByTestId("estimate-Built before saved").first()).toBeVisible();
  await context.close();
});

test("AC-025b: walking out of an unsaved workspace leaves nothing behind", async ({ browser }) => {
  const context = await browser.newContext({ extraHTTPHeaders: ESTIMATOR });
  const page = await context.newPage();
  await page.goto("");
  await enter(page);
  await page.getByTestId("new-estimate-name").fill("Opened then abandoned");
  await page.getByTestId("new-estimate").click();
  await expect(page).toHaveURL(/\/estimates\/new/);
  await page.getByTestId("back").click();
  await expect(page).toHaveURL(/\/app\/?$/);
  await page.reload();
  await expect(page.getByTestId("estimate-Opened then abandoned")).toHaveCount(0);
  await context.close();
});

test("AC-028: a per-unit custom scope item — the estimating factor is a mode, not a label", async ({ browser }) => {
  // The reported defect: the custom form had no way to say "these hours are per
  // unit of a thing". Now it is the prototype's own shape — a Fixed / Per-unit
  // toggle, a unit name, a quantity and ONE hours figure — and the line that
  // results says what its quantity counts.
  const context = await browser.newContext({ extraHTTPHeaders: ESTIMATOR });
  const page = await context.newPage();
  await page.goto("");
  await enter(page);
  await page.getByTestId("new-estimate-name").fill("Per-unit acceptance");
  await page.getByTestId("new-estimate").click();

  await page.getByTestId("open-custom").click();
  await page.getByTestId("cf-name").fill("Custom record type build");
  await page.getByTestId("cf-platform").selectOption("Data Cloud");
  await page.getByTestId("cf-description").fill("eight hours for each record type");

  // the mode, the unit, and the arithmetic shown before anything is added
  await page.getByTestId("cf-per-unit").click();
  await page.getByTestId("cf-unit").fill("Record Types");
  await page.getByTestId("cf-qty").fill("3");
  await page.getByTestId("cf-role").selectOption("Consultant");   // no role is pre-chosen any more (PLAN.md §52.5): the test picks the one the default used to supply
  await page.getByTestId("cf-hours").fill("8");
  await expect(page.getByTestId("cf-total")).toHaveText("= 24 h");

  // the role list is the database's, not a hardcoded one: the role the old
  // list invented is absent, the one it omitted is present
  const roles = page.getByTestId("cf-role").locator("option");
  await expect(roles.filter({ hasText: "Architect" }).first()).toBeAttached();
  await expect(roles.filter({ hasText: "Data Migration Consultant" })).toHaveCount(0);

  await page.getByTestId("cf-add").click();
  await page.getByTestId("save-estimate").click();
  await expect(page.getByTestId("saved-hint")).not.toContainText("unsaved");

  // before any calculation the line shows its hours as they stand — base ×
  // units, by the rule the calculation will apply — and the quantity says what
  // it counts (the arithmetic itself is written out in the editor)
  await expect(page.getByTestId("resolved-1")).toHaveText("24 h");
  await page.getByTestId("adjust-1").click();
  // the factor is binary: a per-unit line names its unit after "Per unit"
  await expect(page.getByTestId("qty-label-1")).toContainText("QUANTITY · PER UNIT — RECORD TYPES");
  await expect(page.getByTestId("line-1").locator(".arith")).toContainText("8 × 3");

  // and the calculation resolves it: 8 hours per record type × 3 record types
  await page.getByTestId("calculate").click();
  await calculateWithFactors(page);
  await expect(page.getByTestId("scope-hours")).toHaveText("24");
  await context.close();
});

test("AC-026: My estimates holds estimates that have lines and were saved, and nothing else", async ({ browser }) => {
  // The rule the product owner set, in their words: that list should only
  // consist of estimates that have estimate lines and were saved. The workspace
  // row has to exist before anything can be built in it — the catalogue, the
  // import and the line endpoints all write against a revision — so this is
  // about what the list shows and what becomes of the rest. Both halves, in one
  // walk, because separately either one is a half-truth.
  const context = await browser.newContext({ extraHTTPHeaders: ESTIMATOR });
  const page = await context.newPage();

  // 1. an estimate the API created directly, with no lines on it, is not listed.
  //    The interface no longer makes these — a new workspace writes nothing
  //    until Save (AC-025) — but the rule is the list's, not the interface's,
  //    and it has to hold for a row that arrives any other way.
  const orphan = await (await context.request.post("/api/estimates", {
    data: { estimate_name: "Row with no lines" },
  })).json();
  await page.goto("");
  await enter(page);
  await expect(page.getByTestId("estimate-Row with no lines")).toHaveCount(0);
  // hidden, not destroyed: whoever holds its id can still reach it
  expect((await context.request.get(`/api/estimates/${orphan.estimate_id}`)).status()).toBe(200);

  // 2. an estimate with scope on it, saved, is on the list
  await page.getByTestId("new-estimate-name").fill("Has real scope");
  await page.getByTestId("new-estimate").click();
  await expect(page).toHaveURL(/\/estimates\//);
  await page.getByTestId("catalogue-search").fill("Identity Resolution Ruleset - Accounts");
  await page.getByTestId("add-SI-DC-037").click();
  await page.getByTestId("save-estimate").click();
  await expect(page.getByTestId("saved-hint")).not.toContainText("unsaved");
  await page.getByTestId("back").click();               // it has a line now, so leaving keeps it
  await expect(page.getByTestId("estimate-Has real scope")).toBeVisible();

  // 3. and reopening it and leaving again does not take it back: the rule is
  //    about what is saved, not about how you happened to leave
  await page.getByTestId("open-Has real scope").click();
  await expect(page).toHaveURL(/\/estimates\//);
  await page.getByTestId("back").click();
  await expect(page.getByTestId("estimate-Has real scope")).toBeVisible();
  await context.close();
});

test("AC-021: the home list shows five and offers the rest, an accident is deleted, and signing out clears the proxy session", async ({ browser }) => {
  const context = await browser.newContext({ extraHTTPHeaders: ESTIMATOR });
  const page = await context.newPage();
  // Seven more under this account, so the cap is a real cap and not an artefact
  // of how many happen to exist by this point in the run — and each with a line
  // on it, because My estimates lists estimates that have lines and were saved
  // (AC-026). Seven empty ones would be seven estimates the list is right to
  // hide, and this test would be measuring the wrong thing.
  for (let i = 1; i <= 7; i++) {
    const est = await (await context.request.post("/api/estimates", {
      data: { estimate_name: `Bulk ${i}` },
    })).json();
    await context.request.post(`/api/revisions/${est.revisions[0].revision_id}/lines`, {
      data: { si_id: "SI-DC-037", selected_complexity: 2, quantity: 1 },
    });
  }
  await page.goto("");
  await enter(page);

  await expect(page.getByTestId("estimate-count")).toContainText("5 most recent of");
  await expect(page.locator(".est-row")).toHaveCount(5);
  await page.getByTestId("show-more-estimates").click();
  await expect(page.getByTestId("estimate-count")).toContainText("all ");
  await expect(page.getByTestId("est-list")).toHaveClass(/scrolling/);   // the rest scroll in place
  const total = await page.locator(".est-row").count();
  expect(total).toBeGreaterThan(5);

  // an estimate saved by accident is deleted — asked once, in place
  await page.getByTestId("delete-Bulk 7").click();
  await page.getByTestId("confirm-delete-Bulk 7").click();
  await expect(page.getByTestId("notice")).toContainText("deleted");
  await expect(page.getByTestId("estimate-Bulk 7")).toHaveCount(0);
  await expect(page.locator(".est-row")).toHaveCount(total - 1);

  await page.getByTestId("account-menu").click();
  // Signing out is this application's own endpoint now, not a proxy mechanism
  // it has to hope lands well: /auth/logout deletes the session cookie this
  // deployment signed and returns to the welcome page. It asks Google nothing,
  // because the person's Google account is not ours to end. AC-024 walks the
  // sequence; this asserts the control names our endpoint.
  await expect(page.getByTestId("sign-out")).toHaveAttribute("href", "/auth/logout");
  await context.close();
});

test("AC-013: every governed screen sits behind the one Admin Console entry point", async ({ page }) => {
  await page.goto("");
  await enter(page);
  await page.getByTestId("nav-admin").click();
  await expect(page).toHaveURL(/\/admin$/);
  // every governed screen, in the console's six sections, each reachable and reversible
  const areas = ["/admin/candidates", "/admin/scope-items", "/admin/scope-items/import", "/admin/capability",
                 "/admin/offering", "/admin/data-quality", "/admin/patterns", "/admin/sync",
                 "/admin/access", "/admin/database/access", "/admin/audit", "/admin/jobs",
                 "/admin/health", "/admin/database/console", "/admin/connector"];
  for (const to of areas) {
    await expect(page.getByTestId(`admin-card-${to}`)).toBeVisible();
  }
  // except everyone's estimates and their files: those are the workspace
  // owner's, and this Administrator is not the owner (PLAN.md §28, AC-040)
  for (const to of ["/admin/estimates", "/admin/files"]) {
    await expect(page.getByTestId(`admin-card-${to}`)).toHaveCount(0);
  }
  await page.getByTestId("admin-card-/admin/capability").click();
  await expect(page.getByRole("heading", { name: "Capability Mapping Review" })).toBeVisible();
  // the console's own navigation: the sidebar names the section and the screen
  await expect(page.getByTestId("side-/admin/capability")).toHaveClass(/active/);
  await expect(page.getByTestId("status-strip")).toContainText("catalogue");
  // the navigation complaint: every screen says where it is and every step back is a link
  await page.getByTestId("breadcrumbs").getByRole("link", { name: "Admin Console" }).click();
  await expect(page).toHaveURL(/\/admin$/);
  await page.getByTestId("breadcrumbs").getByRole("link", { name: "My estimates" }).click();
  await expect(page).toHaveURL(/\/app\/?$/);
  // the addresses the screens had before they moved into the console still arrive
  await page.goto("data-quality");
  await expect(page).toHaveURL(/\/admin\/data-quality$/);
  await page.goto("admin/gsim");
  await expect(page).toHaveURL(/\/admin\/candidates$/);
});

test("AC-023: an Administrator makes someone else an Administrator, before they have ever signed in", async ({ page }) => {
  await page.goto("admin/access");

  // an account is registered before it has ever signed in, so its roles are
  // ready the moment it arrives
  // WAIT FOR THE WRITE, THEN FOR THE RE-READ. Every control on this screen
  // fires a write and then refetches the list, and the screen shows the result
  // only once the SECOND round trip lands. Asserting straight on the rendered
  // row gave CI a five-second budget for two network calls and no way to tell a
  // refused write from a slow one: it timed out twice, at two different steps,
  // saying only "element(s) not found". Waiting on the responses removes the
  // race rather than lengthening the guess, and a rejected write now fails here
  // with its status instead of somewhere later with a missing element.
  const settled = async (method: string, match: string, act: () => Promise<void>) => {
    const write = page.waitForResponse((r) => r.request().method() === method && r.url().includes(match));
    const reread = page.waitForResponse((r) => r.request().method() === "GET" && r.url().includes("/api/admin/users"));
    await act();
    const w = await write;
    expect(w.ok(), `${method} ${match} was refused with ${w.status()}`).toBeTruthy();
    await reread;
  };

  await page.getByTestId("admin-new-user").fill("second.admin@zennify.com");
  await settled("POST", "/api/admin/users", () => page.getByTestId("admin-add-user").click());
  await expect(page.getByTestId("error-notice")).toHaveCount(0);

  const row = page.getByTestId("user-second.admin@zennify.com");
  await expect(row).toBeVisible();
  await expect(row).toContainText("builds estimates, no Admin Console");   // no role yet

  // ADMIN comes from the database's own role vocabulary, not a list in the interface
  await settled("POST", "/roles", () => page.getByTestId("grant-second.admin@zennify.com").selectOption("ADMIN").then(() => {}));
  await expect(page.getByTestId("error-notice")).toHaveCount(0);
  await expect(page.getByTestId("revoke-second.admin@zennify.com-ADMIN")).toBeVisible();

  // and it can be taken back. Two Administrators exist at this point, so this
  // revoke is allowed; the guard that refuses to remove the *last* active
  // Administrator is a database-level rule, covered by the contract test
  // test_the_last_administrator_cannot_be_removed rather than from here.
  await settled("DELETE", "/roles/ADMIN", () => page.getByTestId("revoke-second.admin@zennify.com-ADMIN").click());
  await expect(page.getByTestId("error-notice")).toHaveCount(0);
  await expect(page.getByTestId("revoke-second.admin@zennify.com-ADMIN")).toHaveCount(0);
  await expect(page.getByTestId("user-second.admin@zennify.com"))
    .toContainText("builds estimates, no Admin Console");
});

test("AC-014: a Scope Item added to the library carries its designation and its own binding", async ({ page }) => {
  await page.goto("");
  await enter(page);
  await page.getByTestId("new-estimate-name").fill("Library addition");
  await page.getByTestId("new-estimate").click();
  // Proposing to the library is not an act upon this estimate — the candidate
  // records no line — so an Administrator reaches it from an unsaved workspace,
  // without an estimate ever being written.
  await expect(page.getByTestId("open-library")).toBeEnabled();
  await page.getByTestId("open-library").click();

  await page.getByTestId("gf-name").fill("Household Reconciliation Ruleset");
  await page.getByTestId("gf-platform").selectOption("Data Cloud");
  await page.getByTestId("gf-group").fill("Identity Resolution");
  await page.getByTestId("gf-description").fill("Reconcile household membership across sources.");
  await page.getByTestId("gf-h1").fill("8");
  await page.getByTestId("gf-h2").fill("16");
  await page.getByTestId("gf-h3").fill("24");

  // the legal set is the Group's own bridge, not everything the platform can reach
  await expect(page.getByTestId("gf-bind-label")).toContainText("IDENTITY RESOLUTION GROUP BRIDGE");
  await page.getByTestId("gf-defaults").click();                  // "Use group defaults"
  await expect(page.getByTestId("gf-chosen-P4C1.4.2")).toBeVisible();
  // the offering is previewed from the routing rule, never tagged (0016)
  await expect(page.getByTestId("gf-derived")).toContainText("Data Modernization");
  await expect(page.getByTestId("gf-derived")).toContainText("R06");
  await page.getByTestId("gf-submit").click();
  await expect(page.getByTestId("notice")).toContainText("Proposed for the library");

  await page.goto("admin/gsim");
  await page.getByTestId("approve-Household Reconciliation Ruleset").click();
  await page.locator(".segmented button", { hasText: "APPROVED" }).click();
  await page.getByTestId("publish-Household Reconciliation Ruleset").click();
  await expect(page.getByTestId("notice")).toContainText("Published as SI-DC-060");

  // the published item carries the binding that was chosen for it — as a
  // PROPOSED narrowing row, so it shows the Group's linkage until a reviewer
  // approves its own
  await page.goto("admin/capability");
  await page.getByTestId("tab-item").click();
  await page.getByTestId("item-filter").fill("SI-DC-060");
  await expect(page.locator('[data-testid^="approve-item-"]').first()).toBeVisible();
});

test("AC-017: the linkage is reviewed a Group at a time, and approving is not reviewing", async ({ page }) => {
  await page.goto("admin/capability");
  // The screen opens on the Group worklist: every Group, none of them looked at,
  // in spite of the fixture having approved every seeded row. The denominator is
  // whatever the Groups number by now — earlier criteria publish new ones.
  await expect(page.getByTestId("group-review-progress")).toContainText(/\b0 of \d+ Groups.* confirmed by a person/);

  await page.getByTestId("gr-platform-filter").fill("Data Cloud");
  await page.getByTestId("gr-open-Identity Resolution").click();
  const detail = page.getByTestId("gr-detail");
  await expect(detail).toBeVisible();
  // the justification, the evidence and what each item ends up carrying, together
  await expect(detail).toContainText("L3-SF-DATA-CLOUD");
  await expect(detail).toContainText("P4C1.4.2");
  await expect(detail).toContainText("Master & Reference Data Management");
  await expect(page.getByTestId("gr-item-SI-DC-037")).toContainText("P4C1.4.2");

  // a correction has to say what was corrected
  await page.getByTestId("gr-corrected").click();
  await expect(page.getByTestId("error-notice")).toContainText(/what you corrected/i);

  await page.getByTestId("gr-confirm").click();
  await expect(page.getByTestId("group-review-progress")).toContainText(/\b1 of \d+ Groups under Data Cloud confirmed by a person/);
  await page.getByTestId("gr-filter-reviewed").click();
  await expect(page.getByTestId("gr-row-Identity Resolution")).toContainText("e2e-admin@zennify.com");
});

test("AC-018: what the collective store notices reaches a person who can decide", async ({ page }) => {
  // the nightly job's own finding, as it writes it
  psql(`INSERT INTO insight.pattern_change (si_id, change_type, evidence)
        VALUES ('SI-DC-037', 'OVERRIDE_TREND', '{"override_rate":"0.71","median_ratio":"1.4"}'::jsonb)`);

  await page.goto("admin");
  await expect(page.getByTestId("admin-card-/admin/patterns")).toBeVisible();
  await page.getByTestId("admin-card-/admin/patterns").click();
  await expect(page).toHaveURL(/\/admin\/patterns$/);

  const row = page.locator('[data-testid^="pattern-change-"]').first();
  await expect(row).toContainText("Override trend");
  await expect(row).toContainText("Identity Resolution Ruleset");     // which item
  await expect(row).toContainText("adjusting this item");             // what it means
  await expect(row).toContainText("0.71");                            // the job's own evidence

  // deciding takes it out of the queue and keeps the record
  await page.locator('[data-testid^="pattern-review-"]').first().click();
  await expect(page.getByTestId("notice")).toContainText(/reviewed/i);
  await expect(page.getByTestId("pattern-empty")).toBeVisible();
  await page.getByTestId("pc-filter-REVIEWED").click();
  await expect(page.locator('[data-testid^="pattern-change-"]').first()).toContainText("e2e-admin@zennify.com");
});

test("AC-019: an item is mapped by hand onto part of its Group, and the offerings follow", async ({ page }) => {
  // an item whose Group bridges onto more than one sub-capability — the only
  // kind narrowing can say anything about
  const [siId, subCap] = psql(
    `SELECT s.si_id || '|' || min(l4.sub_cap_id)
       FROM gsim.scope_item s
       JOIN mapping.group_l4_link g
         ON g.platform_name = s.platform_name AND g.group_name = s.group_name AND g.mapping_status = 'APPROVED'
       JOIN capref.l4_feature l4 ON l4.release_id = g.release_id AND l4.l4_key = g.l4_key
      WHERE s.lifecycle_status = 'PUBLISHED' AND s.group_name <> 'Identity Resolution'
      GROUP BY s.si_id
     HAVING count(DISTINCT l4.sub_cap_id) >= 3
      ORDER BY s.si_id LIMIT 1`,
  ).split("|");
  expect(siId).toMatch(/^SI-/);

  await page.goto("admin");
  await page.getByTestId("admin-card-/admin/scope-items").click();
  await expect(page).toHaveURL(/\/admin\/scope-items$/);

  await page.getByTestId("si-search").fill(siId);
  await page.getByTestId(`si-open-${siId}`).click();
  await expect(page.getByTestId("si-detail")).toBeVisible();

  // the seeded narrowing is this item's own; clearing it hands the item back to
  // its Group, which is a different statement from "no capability"
  if (await page.getByTestId("map-clear").count()) {
    await page.getByTestId("map-clear").click();
    await page.getByTestId("map-reason").fill("checking what the Group alone gives it");
    await page.getByTestId("map-save").click();
    await expect(page.getByTestId("notice")).toContainText(/returns to its Group's defaults/);
  }
  await expect(page.getByTestId("map-basis")).toContainText("INHERITING ITS GROUP");
  const offeringsBefore = await page.getByTestId("map-offerings").locator(".off").count();

  // narrowing to one starts from none rather than unticking the rest
  await page.getByTestId("map-clear").click();
  await expect(page.getByTestId("map-basis")).toContainText("0 OF ");

  // a mapping without a reason cannot be saved — the same rule as an hours override
  await page.getByTestId(`map-sub-${subCap}`).click();
  await expect(page.getByTestId("map-save")).toBeDisabled();
  await page.getByTestId("map-reason").fill("reviewed with the practice lead: this item only delivers this one");
  await page.getByTestId("map-save").click();

  // A BINDING IS PROPOSED, NOT DECLARED (product owner, 2026-09-22, PLAN.md
  // §22.1). The rows land PROPOSED and Capability Mapping Review confirms
  // them; until then the item goes on resolving to its Group's approved
  // bridge, so nothing typed here reaches the capability or offering filters.
  await expect(page.getByTestId("notice")).toContainText(/proposed for 1 sub-capability/);
  await expect(page.getByTestId("notice")).toContainText(/waits for Capability Mapping Review/);
  await expect(page.getByTestId("mapping-pending")).toContainText(subCap);
  await expect(page.getByTestId("map-basis")).toContainText("INHERITING ITS GROUP");

  // now confirm it, the way a reviewer does, and the narrowing takes effect
  const keys = psql(
    `SELECT string_agg(l4_key, ',' ORDER BY l4_key) FROM mapping.scope_item_feature_link
      WHERE si_id = '${siId}' AND mapping_status = 'PROPOSED'`,
  ).split(",");
  for (const key of keys) {
    const decided = await page.request.post(
      `/api/mapping/item-links/${siId}/${encodeURIComponent(key)}/decision`,
      { data: { decision: "APPROVE" } },
    );
    expect(decided.status()).toBe(200);
  }
  // the item is opened from the list again rather than reloaded: which item is
  // open is the screen's own state, and a reload returns to the list
  await page.goto("admin/scope-items");
  await page.getByTestId("si-search").fill(siId);
  await page.getByTestId(`si-open-${siId}`).click();
  await expect(page.getByTestId("si-detail")).toBeVisible();

  // the panel and the row both say what changed
  await expect(page.getByTestId(`si-row-${siId}`)).toContainText("mapped by hand");
  await expect(page.getByTestId("map-basis")).toContainText("MAPPED BY HAND");
  // the offerings followed the mapping down; nothing was tagged
  expect(await page.getByTestId("map-offerings").locator(".off").count()).toBeLessThanOrEqual(offeringsBefore);

  // and the rule that stops it being mapped wider than its Group is the database's
  const outside = psql(
    `SELECT l2.sub_cap_id FROM capref.l2_subcapability l2
      WHERE l2.release_id = 1 AND l2.sub_cap_id NOT IN (
              SELECT l4.sub_cap_id FROM mapping.group_l4_link g
                JOIN capref.l4_feature l4 ON l4.release_id = g.release_id AND l4.l4_key = g.l4_key
                JOIN gsim.scope_item s ON s.platform_name = g.platform_name AND s.group_name = g.group_name
               WHERE s.si_id = '${siId}')
      ORDER BY l2.sub_cap_id LIMIT 1`,
  );
  const refused = await page.request.put(`/api/admin/scope-items/${siId}/mapping`, {
    data: { sub_cap_ids: [outside], reason: "straight at the API" },
  });
  expect(refused.status()).toBe(422);
  expect((await refused.json()).detail.code).toBe("BINDING_OUTSIDE_LEGAL_SET");
});

test("AC-020: an item that has been used is retired, not deleted; one that has not is deleted with its reason", async ({ page }) => {
  await page.goto("admin/scope-items");

  // SI-DC-037 carries an estimate behind it, so the delete is refused by name
  await page.getByTestId("si-search").fill("SI-DC-037");
  await page.getByTestId("si-open-SI-DC-037").click();
  await expect(page.getByTestId("delete-blocked")).toContainText("estimate lines");
  await expect(page.getByTestId("delete-blocked")).toContainText("Retire it instead");
  const refused = await page.request.delete("/api/admin/scope-items/SI-DC-037", {
    data: { reason: "straight at the API", confirm_si_id: "SI-DC-037" },
  });
  expect(refused.status()).toBe(409);
  expect((await refused.json()).detail.code).toBe("SCOPE_ITEM_IN_USE");

  // retiring is the removal it does have: reversible, and the row stays
  await page.getByTestId("removal-reason").fill("superseded, pending the Data Cloud rework");
  await page.getByTestId("retire-btn").click();
  await expect(page.getByTestId("notice")).toContainText(/left the catalogue/);
  await expect(page.getByTestId("si-row-SI-DC-037")).toContainText("RETIRED");
  await page.getByTestId("removal-reason").fill("the rework was cancelled");
  await page.getByTestId("restore-btn").click();
  await expect(page.getByTestId("notice")).toContainText(/published again/);

  // an item nothing points at can go, and typing its identifier is what confirms it
  const doomed = psql(
    `SELECT s.si_id FROM gsim.scope_item s
      WHERE s.lifecycle_status = 'PUBLISHED'
        AND NOT EXISTS (SELECT 1 FROM estimate.estimate_line l WHERE l.si_id = s.si_id)
        AND NOT EXISTS (SELECT 1 FROM insight.estimate_event e WHERE e.si_id = s.si_id)
        AND NOT EXISTS (SELECT 1 FROM estimate.import_row i WHERE i.matched_si_id = s.si_id)
        AND NOT EXISTS (SELECT 1 FROM govern.publication_event p WHERE p.si_id = s.si_id)
        AND NOT EXISTS (SELECT 1 FROM insight.pattern_change c WHERE c.si_id = s.si_id)
      ORDER BY s.si_id DESC LIMIT 1`,
  );
  expect(doomed).toMatch(/^SI-/);

  await page.goto("catalogue");
  await expect(page.getByTestId("distinct-count")).not.toHaveText("…", { timeout: 20_000 });
  const before = Number(await page.getByTestId("distinct-count").innerText());

  await page.goto("admin/scope-items");
  await page.getByTestId("si-search").fill(doomed);
  await page.getByTestId(`si-open-${doomed}`).click();
  await expect(page.getByTestId("delete-blocked")).toHaveCount(0);
  await page.getByTestId("removal-reason").fill("duplicated by another Platform's item; never belonged in the master");
  await page.getByTestId("delete-open").click();
  await page.getByTestId("delete-confirm-input").fill("SI-XX-000");
  await expect(page.getByTestId("delete-confirm")).toBeDisabled();   // the wrong identifier confirms nothing
  await page.getByTestId("delete-confirm-input").fill(doomed);
  await page.getByTestId("delete-confirm").click();
  await expect(page.getByTestId("notice")).toContainText(/deleted permanently/);

  // it is out of the catalogue, and what it was and why it went is on the record
  await page.goto("catalogue");
  await expect(page.getByTestId("distinct-count")).toHaveText(String(before - 1), { timeout: 20_000 });
  await page.goto("admin/scope-items");
  await page.getByTestId("tab-deleted").click();
  await expect(page.getByTestId(`deletion-${doomed}`)).toContainText("never belonged in the master");
  await expect(page.getByTestId(`deletion-${doomed}`)).toContainText("e2e-admin@zennify.com");
});

test("AC-024: the front door — the root is a signed-out page, the workspace is not, and the shell is never cached", async ({ browser }) => {
  // WHAT A LOCAL BUILD CAN AND CANNOT PROVE.
  //
  // There is no Identity-Aware Proxy in front of a local build, so nothing here
  // observes the round trip through Google. What it does observe is the shape
  // that makes the round trip land where it should, and that shape is entirely
  // ours: which address serves the signed-out page, which address serves the
  // application, where the sign-out control points, and whether the shell may
  // sit in the back/forward cache. Every one of those was wrong before, and
  // every one of them is checkable without a proxy. The deployed halves — the
  // proxy intercepting /app, and where it returns the browser after clearing
  // its cookie — are named in BUILD_LOG as verified on deployment, not here.

  // 1. The root is the welcome page, and it is served to a request carrying no
  //    identity at all. This is the whole point: before this change there was
  //    no address that answered without one.
  // extraHTTPHeaders must be cleared explicitly: newContext inherits the file's
  // test.use options, so a bare newContext() is still the administrator — which
  // is exactly how the first draft of this test passed step 1 for the wrong
  // reason (the front door renders for anyone, so it could not tell)
  const anon = await browser.newContext({ extraHTTPHeaders: {} });
  const anonPage = await anon.newPage();
  const front = await anonPage.goto("/");
  expect(front!.status()).toBe(200);
  await expect(anonPage.getByTestId("sign-in")).toBeVisible();
  await expect(anonPage.locator(".topbar")).toHaveCount(0);   // no application shell on the front door

  // 2. ...and being open is not being unguarded. The same anonymous caller gets
  //    nothing from the API, which is where the catalogue and the estimates
  //    actually live (identity.current_user).
  const denied = await anon.request.get("/api/me");
  expect(denied.status()).toBe(401);
  await anon.close();

  // 3. Sign in is a link to this application's own endpoint, which builds the
  //    Google URL server-side with prompt=select_account. No endpoint of
  //    Google's is named in the page — naming one is what answered 400 in
  //    v1.5.0 — and the client id stays on the server where it belongs.
  const ctx = await browser.newContext({ extraHTTPHeaders: ESTIMATOR });
  const page = await ctx.newPage();
  await page.goto("/");
  await expect(page.getByTestId("sign-in")).toHaveAttribute("href", "/auth/login");
  // a local build runs in stub mode, where there is no Google to send anyone to,
  // so the workspace is reached directly; the round trip itself is covered by
  // the contract tests in backend/tests/test_auth_oauth.py
  await page.goto("");
  await enter(page);                                     // the workspace, under /app

  // 4. The shell is served no-store, which is what keeps it out of the
  //    back/forward cache. That is the half of "the Back arrow must not get you
  //    in" that does not need a proxy: with no cached copy the browser has to
  //    ask again, and in the deployment asking again means meeting the proxy
  //    with its cookie cleared.
  const shell = await ctx.request.get("/app");
  expect(shell.headers()["cache-control"]).toContain("no-store");

  // 5. Sign out names the proxy's own path, and locally that path lands back on
  //    the same front door — the same page, by the same address, as step 1.
  await page.getByTestId("account-menu").click();
  const out = page.getByTestId("sign-out");
  await expect(out).toHaveAttribute("href", "/auth/logout");
  await out.click();
  // and it lands on the welcome page, by our own redirect, every time — the
  // thing four releases against the proxy could not promise
  await expect(page).toHaveURL(/\/welcome$/);
  await expect(page.getByTestId("sign-in")).toBeVisible();
  await expect(page.getByTestId("signed-out-notice")).toBeVisible();  // and it says why you are here
  await expect(page.locator(".topbar")).toHaveCount(0);
  await ctx.close();
});

test("AC-010: a new release reports the rename, stales affected bridges, and moves no estimate", async ({ page }) => {
  test.setTimeout(600_000);
  await page.goto("sync");
  page.on("dialog", (d) => d.accept());
  await page.getByTestId("run-capability-sync").click();
  await expect(page.getByTestId("release-badge")).toHaveText(/v7\.1/); // header still shows the release the shell loaded with
  await expect(page.getByTestId(`release-v7.2`)).toContainText("current", { timeout: 300_000 });

  await page.locator("table.grid button", { hasText: "Impact" }).first().click();
  await expect(page.getByTestId("impact-report")).toContainText("renamed");
  await expect(page.getByTestId("impact-report")).toContainText("P4C1.4.2");

  // the orphaned witness rows are back in the reviewer's queue as STALE
  await page.goto("admin/capability");

  // provenance follows the release: a row the synchronisation carried forward
  // says exactly that, in the same plain words the seeded rows use
  await page.getByTestId("tab-platform").click();
  await page.getByTestId("platform-filter").fill("Data Cloud");
  // the list opens on the rows awaiting a decision; a carried-forward bridge is
  // approved, so it is read under that status
  await page.getByTestId("status-APPROVED").click();
  const carried = page.getByTestId("plink-Data Cloud-L3-SF-DATA-CLOUD");
  await expect(carried).toContainText("Carried forward by a catalogue release");
  await expect(carried).not.toContainText("SYNC");
  await expect(carried.locator(".origin")).toHaveAttribute("data-origin", "SYNC");

  await page.getByTestId("tab-group").click();
  await page.getByTestId("group-group-filter").fill("Identity Resolution");
  await expect(page.locator(".badge.stale").first()).toBeVisible();

  // and the saved estimate did not move
  const context = await page.context().browser()!.newContext({ extraHTTPHeaders: ESTIMATOR });
  const estPage = await context.newPage();
  await estPage.goto(estimateUrl);
  await expect(estPage.getByTestId("resolved-1")).toHaveText("99 h"); // the overridden snapshot line, untouched
  await context.close();
});

test("AC-029: an Administrator proposes from an unsaved workspace, and asking for the line is what creates the estimate", async ({ page }) => {
  // The reported defect: "+ Add to library" sat disabled on a new workspace, so
  // the control read as broken for the people it exists for. The proposal was
  // never an act upon an estimate — govern.scope_item_candidate takes
  // origin_line_id NULL on this route — and AC-014 proves that half. This is the
  // other half: the one thing that does need an estimate, "also add it to this
  // estimate", brings it into existence and carries the staged lines with it.
  await page.goto("");
  await enter(page);
  await page.getByTestId("new-estimate-name").fill("Proposed and used");
  await page.getByTestId("new-estimate").click();

  // something already staged in the workspace, so the save that follows has to
  // carry it rather than strand it
  await page.getByTestId("open-custom").click();
  await page.getByTestId("cf-name").fill("Draft line kept through the proposal");
  await page.getByTestId("cf-platform").selectOption("Data Cloud");
  await page.getByTestId("cf-description").fill("staged before the library proposal");
  await page.getByTestId("cf-role").selectOption("Consultant");   // no role is pre-chosen any more (PLAN.md §52.5): the test picks the one the default used to supply
  await page.getByTestId("cf-hours").fill("5");
  await page.getByTestId("cf-add").click();

  await page.getByTestId("open-library").click();
  await page.getByTestId("gf-name").fill("Consent Preference Sync");
  await page.getByTestId("gf-platform").selectOption("Data Cloud");
  await page.getByTestId("gf-group").fill("Identity Resolution");
  await page.getByTestId("gf-description").fill("Synchronise consent preferences across sources.");
  await page.getByTestId("gf-h1").fill("4");
  await page.getByTestId("gf-h2").fill("8");
  await page.getByTestId("gf-h3").fill("12");
  // delivery work, so no capability binding is in question here — this test is
  // about what creates the estimate, and AC-014 already covers the bindings
  await page.getByTestId("gf-service").click();
  // opt in to the one thing that needs an estimate
  await page.getByRole("checkbox").check();
  await page.getByTestId("gf-submit").click();
  await expect(page.getByTestId("notice")).toContainText("Proposed for the library");

  // the estimate now exists — the address says so — and holds both lines: the
  // one staged before, and the one the proposal asked for
  await expect(page).not.toHaveURL(/\/estimates\/new/);
  await expect(page.getByTestId("line-1")).toContainText("Draft line kept through the proposal");
  await expect(page.getByTestId("line-2")).toContainText("Consent Preference Sync");
});

test("AC-030: the workspace owner outranks every Administrator, and removes an address registered by mistake", async ({ browser }) => {
  // The owner is named in the deployment (ESTIMATOR_OWNER_EMAIL), not in a row
  // an Administrator can reach: an owner flag in auth.* would be exactly as
  // removable as the powers it is meant to protect.
  const OWNER = { "X-Dev-User": "e2e-owner@zennify.com" };
  const context = await browser.newContext({ extraHTTPHeaders: OWNER });
  const page = await context.newPage();
  await page.goto("admin/access");
  await enter(page);

  // the owner arrives an Administrator without anyone granting it
  await expect(page.getByTestId("owner-e2e-owner@zennify.com")).toBeVisible();
  const ownerRow = page.getByTestId("user-e2e-owner@zennify.com");
  await expect(ownerRow.getByTestId("revoke-e2e-owner@zennify.com-ADMIN")).toBeDisabled();
  await expect(ownerRow.getByTestId("active-e2e-owner@zennify.com")).toBeDisabled();

  // an address registered by mistake goes, roles and all
  await page.getByTestId("admin-new-user").fill("typo.address@zennify.com");
  await page.getByTestId("admin-add-user").click();
  await expect(page.getByTestId("user-typo.address@zennify.com")).toBeVisible();
  page.once("dialog", (d) => d.accept());
  await page.getByTestId("delete-typo.address@zennify.com").click();
  await expect(page.getByTestId("user-typo.address@zennify.com")).toHaveCount(0);

  // but an account with work behind it is deactivated, never deleted — the
  // estimates it owns would otherwise name an address the workspace has lost
  page.once("dialog", (d) => d.accept());
  await page.getByTestId("delete-e2e-estimator@zennify.com").click();
  await expect(page.getByTestId("error-notice")).toContainText("deactivate the account instead");
  await expect(page.getByTestId("user-e2e-estimator@zennify.com")).toBeVisible();

  // and an ordinary Administrator is offered none of it
  const adminContext = await browser.newContext({ extraHTTPHeaders: ADMIN });
  const adminPage = await adminContext.newPage();
  await adminPage.goto("admin/access");
  await enter(adminPage);
  await expect(adminPage.getByTestId("owner-e2e-owner@zennify.com")).toBeVisible();
  await expect(adminPage.getByTestId("delete-typo.address@zennify.com")).toHaveCount(0);
  await adminContext.close();
  await context.close();
});

test("AC-031: Proceed to full estimate works from a never-saved draft", async ({ browser }) => {
  // The defect the QA of 2026-09-15 reproduced (PLAN.md §19.1, D1): from
  // /estimates/new the Project settings modal posted nothing for the five
  // settings, the endpoint refused, and the results page was never reached.
  const context = await browser.newContext({ extraHTTPHeaders: ESTIMATOR });
  const page = await context.newPage();
  await page.goto("");
  await enter(page);
  await page.getByTestId("new-estimate-name").fill("Proceed from a draft");
  await page.getByTestId("new-estimate").click();
  await expect(page).toHaveURL(/\/estimates\/new/);
  await page.getByTestId("catalogue-search").fill("Identity Resolution Ruleset - Accounts");
  await page.getByLabel("Quantity for SI-DC-037").fill("2");
  await page.getByTestId("add-SI-DC-037").click();
  await expect(page.getByTestId("line-d1")).toContainText("SI-DC-037");
  // the bar already carries the working figure of the draft line
  await expect(page.getByTestId("working-total")).toContainText("32");

  // CHANGED 2026-11-19 (release 2.1.2, PLAN.md §53.9 answer 19): release 2.0.0's wording is back
  await expect(page.getByTestId("calculate")).toHaveText("Save & proceed →");
  await page.getByTestId("calculate").click();                 // "Save & proceed": the pop-up opens
  // version 2 (doc 13 §11): the size is set by the rules and cannot be chosen; the risk level is
  // CHANGED 2026-11-18 (document 12 §9.2): the approved wording of the size row
  await expect(page.getByTestId("settings-size-readonly")).toContainText("It is never chosen.");
  await expect(page.getByTestId("set-overall_size-Large")).toHaveCount(0);
  await page.getByTestId("set-risk_level-High").click();        // one factor chosen here; the helper chooses the other three (nothing is pre-selected any more)
  await calculateWithFactors(page);
  await expect(page).toHaveURL(/\/results\//);
  await expect(page.getByTestId("scope-hours")).toHaveText("32");
  await expect(page.getByTestId("error-notice")).toHaveCount(0);

  // and the way back lands on the saved estimate with its settings kept
  await page.getByTestId("back").click();
  await expect(page.getByTestId("line-1")).toContainText("SI-DC-037");
  await expect(page.getByTestId("scope-total")).toContainText("32");
  await page.getByTestId("proceed-top").click();    // CHANGED back 2026-11-19 (2.1.2, PLAN.md §53.9 answer 19): release 2.0.0's "Proceed to full estimate" opens the factors
  await expect(page.getByTestId("set-risk_level-High")).toHaveClass(/active/);
  await expect(page.getByTestId("settings-size-readonly")).toContainText("Small");   // 32 build hours, derived by the calculation
  await context.close();
});

test("AC-032: an adjustment shows on the line and the bar before Calculate, and a line saves on its own", async ({ browser }) => {
  // The defect (PLAN.md §19.1, D2): the adjusted figure reached the database
  // and not the screen until a calculation had run.
  const context = await browser.newContext({ extraHTTPHeaders: ESTIMATOR });
  const page = await context.newPage();
  await page.goto("");
  await enter(page);
  await page.getByTestId("new-estimate-name").fill("Adjust and see it");
  await page.getByTestId("new-estimate").click();
  await page.getByTestId("catalogue-search").fill("Identity Resolution Ruleset - Accounts");
  await page.getByTestId("add-SI-DC-037").click();
  await page.getByTestId("save-estimate").click();
  await expect(page.getByTestId("saved-hint")).not.toContainText("unsaved");
  await expect(page.getByTestId("line-1")).toBeVisible();
  await expect(page.getByTestId("resolved-1")).toHaveText("16 h");

  await page.getByTestId("adjust-1").click();
  // there is no "use library hours" control: the empty box is the library
  await expect(page.getByTestId("apply-override-1")).toHaveText("Apply");
  await expect(page.getByTestId("apply-override-1")).toBeDisabled();   // nothing changed yet
  await page.getByTestId("override-1").fill("99");
  await page.getByTestId("override-reason-1").fill("client capped the effort");
  await page.getByTestId("assumptions-1").fill("two regions, one org");
  await page.getByTestId("apply-override-1").click();
  // staged: the row, the arithmetic and the bar all say 99 before anything is saved
  await expect(page.getByTestId("resolved-1")).toHaveText("99 h");
  await expect(page.getByTestId("line-1").locator(".arith")).toContainText("adjusted 99 h");
  await expect(page.getByTestId("working-total")).toContainText("99");
  await expect(page.getByTestId("saved-hint")).toContainText("1 unsaved change");

  // the line saves on its own, without saving the estimate
  await page.getByTestId("save-line-1").click();
  await expect(page.getByTestId("notice")).toContainText("Line saved");
  await expect(page.getByTestId("saved-hint")).not.toContainText("unsaved");
  await page.reload();
  await expect(page.getByTestId("resolved-1")).toHaveText("99 h");
  await page.getByTestId("adjust-1").click();
  await expect(page.getByTestId("override-1")).toHaveValue("99");
  await expect(page.getByTestId("assumptions-1")).toHaveValue("two regions, one org");

  // an empty box applied on an adjusted line returns it to the library figure
  await page.getByTestId("override-1").fill("");
  await page.getByTestId("apply-override-1").click();
  await expect(page.getByTestId("resolved-1")).toHaveText("16 h");
  await page.getByTestId("discard-changes").click();
  await expect(page.getByTestId("resolved-1")).toHaveText("99 h");

  // and the calculation agrees with what the screen said
  await page.getByTestId("calculate").click();
  await calculateWithFactors(page);
  await expect(page.getByTestId("scope-hours")).toHaveText("99");
  await context.close();
});

test("AC-033: Scope Items imported from a spreadsheet wait for review, and one publishes with its inheritance", async ({ page }) => {
  // The product owner's rule (PLAN.md §19.7): a spreadsheet autopopulates the
  // same way a custom Scope Item is added, then waits for a person.
  const xlsx = path.resolve(__dirname, "../../build/e2e-import.xlsx");
  execFileSync(path.resolve(__dirname, "../../.venv/bin/python"), ["-c", `
import openpyxl
wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Scope Items"
ws.append(["Zennify scope items"]); ws.append([])
ws.append(["Cloud", "Group", "Scope Item", "What", "Assumption", "Unit", "Resource", "Low Hours", "Medium Hours", "High Hours", "Guidance", "Questions", "Type", "Sub-caps"])
ws.append(["Data Cloud", "Identity Resolution", "Imported Ruleset - Acceptance", "Imported through the console", "", "Fixed Estimate", "Consultant", 4, 8, 16, "", "", "Platform build", ""])
ws.append(["Data Cloud", "Identity Resolution", "Imported Ruleset - Broken", "hours out of order", "", "", "Consultant", 8, 4, 16, "", "", "", ""])
wb.save(${JSON.stringify(xlsx)})
`]);
  await page.goto("admin/scope-items/import");
  await page.getByTestId("imp-upload").setInputFiles(xlsx);
  await expect(page.getByTestId("imp-mapping")).toContainText("2 read · 1 valid · 1 invalid");
  // the automapper matched the messy headers; the mapping table shows how
  await expect(page.getByTestId("imp-map-template_name")).toHaveValue("Scope Item");
  await expect(page.getByTestId("imp-issues")).toContainText("hours not monotonic");
  await page.getByTestId("imp-commit").click();
  await expect(page.getByTestId("notice")).toContainText("1 candidate(s) created and waiting for review");
  // nothing is in the master yet
  await page.goto("catalogue");
  await page.getByTestId("catalogue-search").fill("Imported Ruleset - Acceptance");
  await expect(page.getByTestId("distinct-count")).toHaveText("0");
  // a person reviews and publishes it, and it inherits its Group's linkage
  await page.goto("admin/candidates");
  await page.getByTestId("approve-Imported Ruleset - Acceptance").click();
  await page.locator(".segmented button", { hasText: "APPROVED" }).click();
  await page.getByTestId("publish-Imported Ruleset - Acceptance").click();
  await expect(page.getByTestId("notice")).toContainText("Published as SI-DC-");
  await page.goto("catalogue");
  await page.getByTestId("catalogue-search").fill("Imported Ruleset - Acceptance");
  await expect(page.getByTestId("distinct-count")).toHaveText("1");
});

test("AC-034: the console's overview and health say what state the system is in", async ({ page }) => {
  await page.goto("admin");
  await expect(page.getByTestId("admin-shell")).toBeVisible();
  await expect(page.getByTestId("ov-tile-items")).toContainText(/38[0-9]|39[0-9]/);
  // "confirmed / total": by now the suite has published an imported item in a
  // new Group (73) and applied v7.2 (AC-030), after which every Group awaits
  // re-confirmation for the new release — so the tile reads 0 / 73 here.
  await expect(page.getByTestId("ov-tile-groups")).toContainText(/\d+ \/ 7[2-9]/);
  await expect(page.getByTestId("ov-job-insight-nightly")).toBeVisible();

  // A tile is a way IN, not just a number. It used to push the bare path while
  // the router runs under a basename, so every tile click landed outside the
  // router and bounced to the front page. Clicking one must actually arrive.
  await page.getByTestId("ov-tile-candidates").click();
  await expect(page).toHaveURL(/\/app\/admin\/candidates$/);
  await expect(page.getByTestId("open-add-scope-item")).toBeVisible();
  await page.goBack();
  await expect(page.getByTestId("ov-tile-items")).toBeVisible();
  // A tile that names a Data Quality view opens THAT view. The address carried
  // ?view= and the screen never read it, so every such link — the Overview's
  // tiles and attention rows, Offering Mapping Review's worklist links — landed
  // on the closed cards (v1.36.1).
  await page.getByTestId("ov-tile-blank").click();
  await expect(page).toHaveURL(/\/app\/admin\/data-quality\?view=v_blank_estimating_factor$/);
  await expect(page.getByTestId("dq-rows-v_blank_estimating_factor")).toBeVisible();
  await page.goBack();
  await expect(page.getByTestId("ov-tile-items")).toBeVisible();
  // the breakdown under "Linkage rows awaiting a decision" names every part of its figure
  // (the tile reads "…" until the counts land, so wait for the breakdown before reading it)
  await expect(page.getByTestId("ov-tile-pending")).toContainText("classification");
  const pendingTile = await page.getByTestId("ov-tile-pending").innerText();
  const parts = [...pendingTile.matchAll(/(\d+) (platform|group|item|classification|offering exception)/g)].map((m) => Number(m[1]));
  expect(parts.length).toBeGreaterThanOrEqual(4);
  expect(parts.reduce((a, b) => a + b, 0)).toBe(Number(pendingTile.match(/^(\d+)/)![1]));

  await page.getByTestId("side-/admin/health").click();
  await expect(page.getByTestId("health-checks")).toBeVisible();
  for (const check of ["database", "migrations", "storage", "sources", "release", "version"]) {
    await expect(page.getByTestId(`health-${check}`)).toContainText("ok");
  }
  // the connector is listed with its tools, read and write apart
  await page.getByTestId("side-/admin/connector").click();
  await expect(page.getByTestId("connector-tools")).toContainText("propose_scope_item");

  // THE THEME. Dark is the console's default and the choice is remembered, so
  // the switch has to survive a reload — a toggle that forgets is worse than
  // no toggle. The estimator workspace is deliberately untouched by it.
  const shell = page.getByTestId("admin-shell");
  await expect(shell).toHaveAttribute("data-theme", "dark");
  await page.getByTestId("theme-toggle").click();
  await expect(shell).toHaveAttribute("data-theme", "light");
  await page.reload();
  await expect(page.getByTestId("admin-shell")).toHaveAttribute("data-theme", "light");
  await page.getByTestId("theme-toggle").click();
  await expect(page.getByTestId("admin-shell")).toHaveAttribute("data-theme", "dark");
});

test("AC-035: a database access request is recorded, shown with its steps, and cannot be marked applied until the database agrees", async ({ page }) => {
  await page.goto("admin/database/access");
  await page.getByTestId("dba-email").fill("Analyst@zennify.com");
  await page.getByTestId("dba-level").selectOption("READ_WRITE");
  await page.getByTestId("dba-reason").fill("quarterly reconciliation of the master");
  await page.getByTestId("dba-submit").click();
  await expect(page.getByTestId("notice")).toContainText("Request recorded");
  const row = page.getByTestId("dba-req-analyst@zennify.com");
  await expect(row).toBeVisible();
  await row.click();
  await expect(page.getByTestId("dba-fulfilment")).toContainText("GRANT estimator_superuser");
  // applied is a fact the database confirms, not a box a person ticks
  const id = await page.locator('[data-testid^="dba-applied-"]').first().getAttribute("data-testid");
  await page.getByTestId(id!).click();
  await expect(page.getByTestId("error-notice")).toContainText("does not show analyst@zennify.com as a member");
  // the database console is the query box and nothing to read around it: no
  // connection commands for a path that does not reach the instance, no grants
  // table (product owner, 2026-10-05, PLAN.md §29)
  await page.goto("admin/database/console");
  await expect(page.getByTestId("dbq-statement")).toBeVisible();
  await expect(page.getByTestId("dbc-connection-0")).toHaveCount(0);
  await expect(page.getByTestId("dbc-grants")).toHaveCount(0);
});

test("AC-036: the query console answers a question, refuses a write, and reads a literal as text", async ({ page }) => {
  // every Administrator's again (PLAN.md §29); AC-040 has what it withholds
  await page.goto("admin/database/console");
  const statement = page.getByTestId("dbq-statement");
  await expect(statement).toBeVisible();

  // the default statement is a question anyone can check against the database
  // itself — not against 387, which earlier tests have already moved past
  const items = psql("SELECT count(*) FROM gsim.scope_item");
  await page.getByTestId("dbq-run").click();
  await expect(page.getByTestId("dbq-result")).toContainText("1 row");
  await expect(page.getByTestId("dbq-result")).toContainText(items);

  // a write never reaches the database, and says why in the rule's own words
  await statement.fill("DELETE FROM gsim.scope_item");
  await page.getByTestId("dbq-run").click();
  await expect(page.getByTestId("error-notice")).toContainText("Only SELECT and WITH");
  await expect(page.getByTestId("dbq-result")).toHaveCount(0);

  // a semicolon inside a literal is part of the text, not a second statement
  await statement.fill("SELECT 'one;two' AS t");
  await page.getByTestId("dbq-run").click();
  await expect(page.getByTestId("dbq-result")).toContainText("one;two");

  // and a comment marker inside a literal cannot hide one either
  await statement.fill("SELECT '-- ' AS a FROM gsim.scope_item LIMIT 1; DELETE FROM auth.app_user");
  await page.getByTestId("dbq-run").click();
  await expect(page.getByTestId("error-notice")).toContainText("One statement at a time");

  // the row limit is honoured and the screen says the answer was cut short
  await page.getByTestId("dbq-limit").fill("3");
  await statement.fill("SELECT si_id FROM gsim.scope_item ORDER BY si_id");
  await page.getByTestId("dbq-run").click();
  await expect(page.getByTestId("dbq-result")).toContainText("3 rows");
  await expect(page.getByTestId("dbq-result")).toContainText("Cut short");

  // every one of those runs — the refusals included — is in the ledger
  await page.goto("admin/audit");
  await page.getByTestId("audit-action-filter").fill("DATABASE_QUERY");
  await expect(page.getByTestId("audit-rows")).toContainText("DATABASE_QUERY");
  await expect(page.getByTestId("audit-rows")).toContainText("DELETE FROM gsim.scope_item");
});

/** The console's two themes have to be readable, not merely different. This
 * measures what the browser actually paints — every element that carries its
 * own text, against the first opaque background behind it, with the element's
 * own opacity folded in — and holds it to WCAG AA (4.5:1, or 3:1 for large
 * text). A disabled control is exempt under 1.4.3 and is checked against a
 * 3:1 floor instead, because "inactive" still has to be legible: the dark
 * theme once stacked opacity 0.5 on an already-muted ink and produced 1.8:1.
 *
 * The audit is the test. A screenshot cannot fail a build, and the defects
 * this caught (white-on-bright-teal badges, a --faint used as text, a bare
 * button rule that outranked every classed button it had not heard of) were
 * all invisible to type checking and to the eye at a glance. */
const AUDIT_CONTRAST = () => {
  const parse = (c: string) => {
    const m = c.match(/rgba?\(([^)]+)\)/);
    if (!m) return null;
    const p = m[1].split(/[,\s/]+/).filter(Boolean).map(Number);
    return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 };
  };
  type C = { r: number; g: number; b: number; a: number };
  const over = (fg: C, bg: C): C => ({
    r: fg.r * fg.a + bg.r * (1 - fg.a),
    g: fg.g * fg.a + bg.g * (1 - fg.a),
    b: fg.b * fg.a + bg.b * (1 - fg.a),
    a: 1,
  });
  const lum = (c: C) => {
    const f = (v: number) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b);
  };
  const ratio = (a: C, b: C) => {
    const hi = Math.max(lum(a), lum(b)), lo = Math.min(lum(a), lum(b));
    return (hi + 0.05) / (lo + 0.05);
  };
  // the painted background is the stack of translucent layers above the first
  // opaque one, composited in the order the browser composites them
  const effBg = (el: Element): C => {
    const stack: C[] = [];
    let node: Element | null = el;
    while (node) {
      const bg = parse(getComputedStyle(node).backgroundColor);
      if (bg && bg.a > 0) stack.push(bg);
      if (bg && bg.a >= 1) break;
      node = node.parentElement;
    }
    let base: C = { r: 255, g: 255, b: 255, a: 1 };
    for (let i = stack.length - 1; i >= 0; i--) base = over(stack[i], base);
    return base;
  };

  const bad: string[] = [];
  for (const el of Array.from(document.querySelectorAll("*"))) {
    let text = "";
    for (const n of Array.from(el.childNodes)) if (n.nodeType === 3) text += n.nodeValue ?? "";
    if (!text.trim()) continue;
    const s = getComputedStyle(el);
    if (s.visibility === "hidden" || s.display === "none" || parseFloat(s.opacity) === 0) continue;
    const rect = el.getBoundingClientRect();
    if (rect.width < 2 || rect.height < 2) continue;
    const raw = parse(s.color);
    if (!raw) continue;
    const bg = effBg(el);
    const fg = { ...raw, a: raw.a * parseFloat(s.opacity) };
    const size = parseFloat(s.fontSize);
    const weight = parseInt(s.fontWeight, 10) || 400;
    const large = size >= 24 || (size >= 18.66 && weight >= 700);
    const off = el.closest("button:disabled, [aria-disabled='true']") !== null;
    const need = off ? 3.0 : large ? 3.0 : 4.5;
    const r = ratio(over(fg, bg), bg);
    if (r >= need) continue;
    const cls = typeof el.className === "string" && el.className ? "." + el.className.trim().split(/\s+/).join(".") : "";
    bad.push(`${r.toFixed(2)}:1 (needs ${need}) ${el.tagName.toLowerCase()}${cls} — ${s.color} on rgb(${Math.round(bg.r)}, ${Math.round(bg.g)}, ${Math.round(bg.b)}) — "${text.trim().slice(0, 40)}"`);
  }
  return Array.from(new Set(bad));
};

test("AC-037: every word the console paints is readable, in both themes", async ({ page }) => {
  const screens = [
    "admin", "admin/scope-items", "admin/capability", "admin/offering",
    "admin/data-quality", "admin/patterns", "admin/candidates",
    "admin/access", "admin/database/access", "admin/audit", "admin/jobs",
    "admin/database/console",
  ];

  await page.goto("admin");
  const shell = page.getByTestId("admin-shell");
  await expect(shell).toBeVisible();

  for (const want of ["dark", "light"] as const) {
    if ((await shell.getAttribute("data-theme")) !== want) {
      await page.getByTestId("theme-toggle").click();
    }
    await expect(shell).toHaveAttribute("data-theme", want);

    const failures: string[] = [];
    for (const screen of screens) {
      await page.goto(screen);
      await expect(page.getByTestId("admin-shell")).toHaveAttribute("data-theme", want);
      // the tables arrive after the first paint; measure the loaded screen
      await page.waitForLoadState("networkidle");
      for (const line of await page.evaluate(AUDIT_CONTRAST)) {
        failures.push(`${screen}: ${line}`);
      }
    }
    expect(Array.from(new Set(failures)), `unreadable text in the ${want} theme`).toEqual([]);
  }
});

/** PLAN.md §23. The Overview flagged a job while its latest run failed, and for
 * a job with no schedule nothing could ever supersede that run — so one failed
 * import asked for attention for good. A person answers it instead: it leaves
 * the Overview, keeps its status and its error in the register, and the act is
 * in the audit ledger. Ageing it out on a timer would have been cheaper and
 * would have made the register useless. */
test("AC-038: an Administrator answers a failed run, and it leaves the Overview without leaving the record", async ({ page }) => {
  // A scope-item-import that failed. It has no schedule, so nothing will ever
  // run it again to supersede this row — which is the whole defect.
  //
  // started_at is now(), not an hour ago: _job_health reads DISTINCT ON
  // (job_name) the LATEST run, and by this point in the suite AC-033 has
  // committed an import and left a newer, successful scope-item-import run
  // behind. An older row would simply not be the one the Overview reports.
  const runId = psql(`INSERT INTO govern.job_run (job_name, started_at, finished_at, status, actor, channel, error)
       VALUES ('scope-item-import', now(), now(), 'FAILED',
               'e2e-admin@zennify.com', 'browser', 'the workbook could not be read')
       RETURNING run_id`).trim().split("\n")[0].trim();   // psql prints the row, then "INSERT 0 1"

  await page.goto("admin");
  const jobAttention = page.locator('[data-testid="ov-attention"] li', { hasText: "scope-item-import" });
  await expect(jobAttention).toHaveCount(1);
  await expect(page.getByTestId("side-attention")).toBeVisible();

  await page.goto("admin/jobs");
  // the nightly statistics run from here; the dataset snapshot never does
  // (PLAN.md §29) — this environment schedules it, so its card stays, read-only
  await expect(page.getByTestId("job-run-insight-nightly")).toBeVisible();
  await expect(page.getByTestId("job-run-dataset-snapshot")).toHaveCount(0);
  await expect(page.getByTestId(`job-answer-${runId}`)).toBeVisible();
  await page.getByTestId(`job-answer-${runId}`).click();

  // a silenced failure with no reason is the silence the register exists to
  // prevent, so the blank is refused and nothing is written
  await page.getByTestId("job-answer-yes").click();
  await expect(page.getByTestId("error-notice")).toContainText("Say why this failure is answered");
  expect(psql(`SELECT acknowledged_at IS NULL FROM govern.job_run WHERE run_id = ${runId}`).trim()).toBe("t");

  await page.getByTestId("job-answer-note").fill("the instance stopped mid-import; re-run and published");
  await page.getByTestId("job-answer-yes").click();
  await expect(page.getByTestId("notice")).toContainText("no longer asks for attention");

  // it has left the Overview and the rail's badge
  // the block itself disappears when nothing needs attention, so count the
  // entry rather than asserting on text inside an element that may not exist
  await page.goto("admin");
  await expect(page.locator('[data-testid="ov-attention"] li', { hasText: "scope-item-import" })).toHaveCount(0);

  // and it has NOT left the record: same status, same error, now with a name
  await page.goto("admin/jobs");
  await expect(page.getByTestId("jobs-table")).toContainText("the workbook could not be read");
  await expect(page.getByTestId("job-answered-scope-item-import")).toContainText("e2e-admin@zennify.com");
  await expect(page.getByTestId("job-answered-scope-item-import")).toContainText("re-run and published");
  expect(psql(`SELECT status FROM govern.job_run WHERE run_id = ${runId}`).trim()).toBe("FAILED");

  // the ledger carries who answered it and why
  await page.goto("admin/audit");
  await page.getByTestId("audit-action-filter").fill("ACKNOWLEDGE_JOB_FAILURE");
  await expect(page.getByTestId("audit-rows")).toContainText("ACKNOWLEDGE_JOB_FAILURE");

  // answering one run does not mute the job: the next failure asks again
  psql(`INSERT INTO govern.job_run (job_name, started_at, finished_at, status, actor, channel, error)
        VALUES ('scope-item-import', now() + interval '1 second', now() + interval '1 second', 'FAILED',
                'e2e-admin@zennify.com', 'browser', 'a different failure')`);
  await page.goto("admin");
  await expect(page.locator('[data-testid="ov-attention"] li', { hasText: "scope-item-import failed" })).toHaveCount(1);
});

test("AC-039: a fixed estimate counted more than once resolves as quantity × hours and is flagged for review", async ({ browser }) => {
  // product owner, 2026-09-30: a fixed row defaults to 1; a quantity above 1 is
  // multiplied like any row — never held flat — and flagged so a reviewer sees it
  const context = await browser.newContext({ extraHTTPHeaders: ESTIMATOR });
  const page = await context.newPage();
  await page.goto("");
  await enter(page);
  await page.getByTestId("new-estimate-name").fill("AC fixed with quantity");
  await page.getByTestId("new-estimate-client").fill("Acceptance client");
  await page.getByTestId("new-estimate").click();

  await page.getByTestId("catalogue-search").fill("Identity Resolution Ruleset - Accounts");
  // the catalogue says what the factor is before anything is added
  await expect(page.locator('[data-factor-mode="FIXED"]').first()).toHaveText("Fixed estimate");
  await page.getByLabel("Quantity for SI-DC-037").fill("2");
  await page.getByTestId("add-SI-DC-037").click();

  // visible on the row without opening it, and the hours are 2 × 16, not 16.
  // An unsaved line is numbered d1 until Save gives it its line number.
  await expect(page.getByTestId("fixed-qty-flag-d1")).toContainText("fixed × 2 — review");
  await expect(page.getByTestId("resolved-d1")).toHaveText("32 h");
  await page.getByTestId("adjust-d1").click();
  await expect(page.getByTestId("qty-label-d1")).toContainText("QUANTITY · FIXED ESTIMATE");
  await expect(page.getByTestId("fixed-qty-note-d1")).toContainText("Flagged for review");

  // back to one: the flag goes, because it is about the quantity
  await page.getByTestId("line-d1").locator(".qtystep button").first().click();
  await expect(page.getByTestId("fixed-qty-flag-d1")).toHaveCount(0);
  await expect(page.getByTestId("resolved-d1")).toHaveText("16 h");
  // and up again
  await page.getByTestId("line-d1").locator(".qtystep button").last().click();
  await expect(page.getByTestId("fixed-qty-flag-d1")).toBeVisible();

  await page.getByTestId("save-estimate").click();
  await expect(page.getByTestId("saved-hint")).not.toContainText("unsaved");
  // saved, it is line 1, and the flag came with it
  await expect(page.getByTestId("fixed-qty-flag-1")).toBeVisible();
  await page.getByTestId("calculate").click();
  await calculateWithFactors(page);
  await expect(page.getByTestId("scope-hours")).toHaveText("32");
  // CHANGED 2026-11-18 (PLAN.md §52.8): the flag sat on the lines-traced table, which left Results; it is now one of
  // the checks, always listed
  await expect(page.getByTestId("fe-check-FIXED_WITH_QUANTITY")).toHaveAttribute("data-ok", "no");
  await expect(page.getByTestId("fe-check-FIXED_WITH_QUANTITY")).toContainText("1 fixed-estimate line has a quantity above 1.");
  // the flag reads in words on the line itself; Results no longer has a Validate button (PLAN.md §51)
  await expect(page.getByTestId("validate")).toHaveCount(0);
  await context.close();
});

test("AC-040: an estimate is its builder's; everyone's are the workspace owner's, and only in the Admin Console", async ({ browser, page }) => {
  // product owner, 2026-09-30 (PLAN.md §28): My estimates is always your own —
  // an Administrator's and the owner's too — and the one account that reads
  // everyone's is the owner, in the console. Until v1.23.0 every Administrator
  // had an "All estimates" switch on My estimates and the console's list.
  const estimator = await browser.newContext({ extraHTTPHeaders: ESTIMATOR });
  const made = await (await estimator.request.post("/api/estimates", {
    data: { estimate_name: "AC-040 private deal", client_name: "Their client" },
  })).json();
  const revisionId = made.revisions[0].revision_id;
  expect((await estimator.request.post(`/api/revisions/${revisionId}/lines`, {
    data: { si_id: "SI-DC-037" },
  })).ok()).toBe(true);
  await estimator.close();

  // an Administrator who is not the owner: their own list, no switch, no door
  await page.goto("");
  await enter(page);
  await expect(page.getByTestId("scope-all")).toHaveCount(0);
  await expect(page.getByTestId("estimate-AC-040 private deal")).toHaveCount(0);
  expect((await page.request.get(`/api/estimates/${made.estimate_id}`)).status()).toBe(403);
  await page.goto("admin");
  await expect(page.getByTestId("admin-shell")).toBeVisible();
  await expect(page.getByTestId("ov-tile-estimates")).toHaveCount(0);
  await expect(page.getByTestId("side-/admin/estimates")).toHaveCount(0);
  // by its address, the screen says whose it is rather than failing mid-load
  await page.goto("admin/estimates");
  await expect(page.getByTestId("admin-owner-only")).toContainText("All estimates is the workspace owner's");
  await page.goto("admin/files");
  await expect(page.getByTestId("admin-owner-only")).toContainText("Files is the workspace owner's");
  // they may query the database (PLAN.md §29) — and a statement that reads
  // estimate data is not answered, whoever built the estimates in it
  await page.goto("admin/database/console");
  await page.getByTestId("dbq-statement").fill("SELECT estimate_name, client_name FROM estimate.estimate");
  await page.getByTestId("dbq-run").click();
  await expect(page.getByTestId("error-notice")).toContainText("read estimate data (estimate.estimate)");
  await expect(page.getByTestId("dbq-result")).toHaveCount(0);
  await page.getByTestId("dbq-statement").fill("SELECT count(*) AS items FROM gsim.scope_item");
  await page.getByTestId("dbq-run").click();
  await expect(page.getByTestId("dbq-result")).toContainText("1 row");

  // the workspace owner: My estimates is still their own ...
  const owner = await browser.newContext({ extraHTTPHeaders: { "X-Dev-User": "e2e-owner@zennify.com" } });
  const ownerPage = await owner.newPage();
  await ownerPage.goto("");
  await enter(ownerPage);
  await expect(ownerPage.getByTestId("scope-all")).toHaveCount(0);
  await expect(ownerPage.getByTestId("estimate-AC-040 private deal")).toHaveCount(0);
  // ... and the workspace does not open someone else's estimate for them either
  expect((await ownerPage.request.get(`/api/estimates/${made.estimate_id}`)).status()).toBe(403);

  // everyone's are read in the console, read-only
  await ownerPage.goto("admin");
  await expect(ownerPage.getByTestId("ov-tile-estimates")).toBeVisible();
  await ownerPage.getByTestId("side-/admin/estimates").click();
  await ownerPage.getByTestId("est-search").fill("AC-040 private");
  await ownerPage.getByTestId(`est-table-row-${made.estimate_id}`).click();
  const drawer = ownerPage.getByTestId("est-drawer");
  await expect(drawer).toContainText("e2e-estimator@zennify.com");
  await expect(drawer).toContainText("SI-DC-037");
  await expect(drawer).toContainText("Fixed estimate");
  await expect(drawer).toContainText("Read-only");
  await expect(drawer.getByRole("link", { name: /open in the workspace/i })).toHaveCount(0);
  // and the query console answers the owner with it
  await ownerPage.goto("admin/database/console");
  await ownerPage.getByTestId("dbq-statement").fill("SELECT estimate_name FROM estimate.estimate WHERE estimate_name = 'AC-040 private deal'");
  await ownerPage.getByTestId("dbq-run").click();
  await expect(ownerPage.getByTestId("dbq-result")).toContainText("AC-040 private deal");
  await owner.close();
});

test("AC-041: the same custom scope in five estimates by two accounts is scouted, proposed with its evidence, published, and the five lines carry the identifier", async ({ browser, page }) => {
  // PLAN.md §31.3 (AC-A11). Five engagements each type the same custom line by
  // hand — three by the Administrator, two by an Estimator. Nothing reads across
  // estimates until the scout runs; then one candidate waits for a person.
  const NAME = "Household Balance Roll-up — Acceptance";
  const DESC = "Roll up every household member's balances and holdings into one view on the person account, with household hierarchy rules.";
  const urls: string[] = [];
  async function build(p: Page, estimateName: string) {
    await ownEstimate(p, estimateName);
    await p.getByTestId("open-custom").click();
    await p.getByTestId("cf-name").fill(NAME);
    await p.getByTestId("cf-group").fill("Member Services");
    await p.getByTestId("cf-platform").selectOption("Financial Services Cloud");
    await p.getByTestId("cf-description").fill(DESC);
    await p.getByTestId("cf-role").selectOption("Consultant");   // no role is pre-chosen any more (PLAN.md §52.5): the test picks the one the default used to supply
    await p.getByTestId("cf-hours").fill("8");
    await p.getByTestId("cf-add").click();
    await p.getByTestId("save-estimate").click();
    await expect(p.getByTestId("saved-hint")).not.toContainText("unsaved");
    await expect(p).not.toHaveURL(/\/estimates\/new/);
    urls.push(p.url());
  }
  for (let i = 1; i <= 3; i++) await build(page, `AC-041 admin deal ${i}`);
  const estimator = await browser.newContext({ extraHTTPHeaders: ESTIMATOR });
  const ePage = await estimator.newPage();
  for (let i = 1; i <= 2; i++) await build(ePage, `AC-041 estimator deal ${i}`);

  // before the run: the line knows nothing; the queue holds nothing scouted
  await page.goto(urls[0]);
  await enter(page);
  await expect(page.getByTestId("line-1")).toContainText(NAME);
  await page.getByTestId("line-1").locator(".line-head").click();
  await expect(page.getByTestId("scout-note-1")).toHaveCount(0);

  // the job, run from the Jobs screen
  await page.goto("admin/jobs");
  await page.getByTestId("job-run-custom-scope-scout").click();
  await page.getByTestId("job-confirm-yes").click();
  await expect(page.getByTestId("notice")).toContainText("custom-scope-scout ran now");

  // the candidate, under Candidates → Scouted, with its evidence
  await page.goto("admin/gsim?scouted=true");
  await expect(page.getByTestId(`scouted-${NAME}`)).toContainText("scouted · 5 estimates · 2 builders");
  await page.getByTestId(`candidate-${NAME}`).click();
  await expect(page.getByTestId("scout-evidence")).toContainText("SCOUTED FROM 5 ESTIMATES");
  await expect(page.getByTestId("scout-evidence")).toContainText("5 / 2 / 5");
  await expect(page.getByTestId("scout-members").locator("tbody tr")).toHaveCount(5);
  // no estimate name, client or address in the evidence — pseudonyms only
  await expect(page.getByTestId("scout-evidence")).not.toContainText("AC-041");
  await expect(page.getByTestId("scout-evidence")).not.toContainText("@zennify.com");
  await page.keyboard.press("Escape");

  // the workspace now says so, quietly, on the line
  await page.goto(urls[0]);
  await enter(page);
  await page.getByTestId("line-1").locator(".line-head").click();
  await expect(page.getByTestId("scout-note-1")).toContainText("Estimated in 4 other engagements; proposed for the library");

  // approved and published by a person, like any candidate
  await page.goto("admin/gsim?scouted=true");
  await page.getByTestId(`approve-${NAME}`).click();
  await page.locator(".segmented button", { hasText: "APPROVED" }).click();
  await page.getByTestId(`publish-${NAME}`).click();
  await expect(page.getByTestId("notice")).toContainText("Published as SI-FSC-");
  const siId = psql(`SELECT published_si_id FROM govern.scope_item_candidate WHERE template_name = '${NAME.replace("'", "''")}'`);
  expect(siId).toMatch(/^SI-FSC-\d+$/);

  // the five lines — the Administrator's and the Estimator's — carry the identifier
  for (const url of urls.slice(0, 3)) {
    await page.goto(url);
    await enter(page);
    await expect(page.getByTestId("line-1").locator(".siid")).toHaveText(siId);
  }
  for (const url of urls.slice(3)) {
    await ePage.goto(url);
    await enter(ePage);
    await expect(ePage.getByTestId("line-1").locator(".siid")).toHaveText(siId);
  }
  expect(psql(`SELECT count(*) FROM estimate.estimate_line WHERE si_id = '${siId}' AND line_kind = 'CUSTOM'`)).toBe("5");
  // and the item names its provenance in Scope Item Maintenance
  await page.goto("admin/scope-items");
  await page.getByTestId("si-search").fill(siId);
  await page.getByTestId(`si-open-${siId}`).click();
  await expect(page.getByTestId("si-provenance")).toContainText("the custom-scope scout — the same custom scope in 5 estimates by 2 builder(s)");
  await estimator.close();
});

test("AC-042: the thirteen fields read as one record in the trace panel, Maintenance, the Candidate drawer and the Workspace line — from the snapshot", async ({ page }) => {
  // PLAN.md §31.4.1 / AC-C01. One component, four places, by its test ids.
  await page.goto("catalogue");
  await openTrace(page, "SI-DC-037");
  const trace = page.getByTestId("trace-panel");
  // the thirteen fields sit behind the pane's third drop-down (PLAN.md §47: the
  // mapping opens with the pane, the source fields open when asked)
  await trace.locator("details.dm-acc").last().locator("summary").click();
  await expect(trace.getByTestId("scope-item-record")).toBeVisible();
  await expect(trace.getByTestId("record-identity")).toContainText("SI-DC-037");
  await expect(trace.getByTestId("record-content").getByTestId("field-scoping-questions")).toBeVisible();
  await expect(trace.getByTestId("record-estimating").getByTestId("field-hours")).toContainText("Low");

  await page.goto("admin/scope-items");
  await page.getByTestId("si-search").fill("SI-DC-037");
  await page.getByTestId("si-open-SI-DC-037").click();
  const detail = page.getByTestId("si-detail");
  await expect(detail.getByTestId("scope-item-record")).toBeVisible();
  // Scoping questions, which the old layout left out, are on the record
  await expect(detail.getByTestId("field-scoping-questions")).toBeVisible();
  await expect(detail.getByTestId("si-edit-open")).toBeVisible();

  // the Workspace line shows its SNAPSHOT: the master's description changed by
  // SQL around the application does not reach a saved line (AC-006's rule)
  await ownEstimate(page, "AC-042 record on the line");
  await page.getByTestId("catalogue-search").fill("Identity Resolution Ruleset - Accounts");
  await page.getByTestId("add-SI-DC-037").click();
  await page.getByTestId("save-estimate").click();
  await expect(page.getByTestId("saved-hint")).not.toContainText("unsaved");
  const original = psql("SELECT description FROM gsim.scope_item WHERE si_id = 'SI-DC-037'");
  psql("UPDATE gsim.scope_item SET description = 'CHANGED AROUND THE APPLICATION' WHERE si_id = 'SI-DC-037'");
  await page.reload();
  await enter(page);
  await page.getByTestId("line-1").locator(".line-head").click();   // the name opens the Scope Item's details
  const record = page.getByTestId("scope-item-record-1");
  await expect(record).toBeVisible();
  await expect(record.getByTestId("field-description")).toContainText(original.slice(0, 40));
  await expect(record.getByTestId("field-description")).not.toContainText("CHANGED AROUND THE APPLICATION");
  await expect(page.getByTestId("library-updated-1")).toHaveCount(0);
  psql(`UPDATE gsim.scope_item SET description = '${original.replace(/'/g, "''")}' WHERE si_id = 'SI-DC-037'`);
});

test("AC-043: an Administrator edits a published item with a reason; the line still being built is refreshed and says so, the blank shows as blank", async ({ page, browser }) => {
  // PLAN.md §31.4.2 / AC-C07. The Estimator's draft estimate holds the item; a
  // second, frozen revision would not be touched (the API test proves that half).
  const estimator = await browser.newContext({ extraHTTPHeaders: ESTIMATOR });
  const ePage = await estimator.newPage();
  await ownEstimate(ePage, "AC-043 refreshed deal");
  await ePage.getByTestId("catalogue-search").fill("Identity Resolution Ruleset - Individuals");
  await ePage.getByTestId("add-SI-DC-038").click();
  await ePage.getByTestId("save-estimate").click();
  await expect(ePage.getByTestId("saved-hint")).not.toContainText("unsaved");
  const url = ePage.url();

  await page.goto("admin/scope-items");
  await page.getByTestId("si-search").fill("SI-DC-038");
  await page.getByTestId("si-open-SI-DC-038").click();
  await page.getByTestId("si-edit-open").click();
  // a blank reason is refused by the form (the button stays disabled) and by the server
  await page.getByTestId("ef-description").fill("Re-based description for the acceptance edit.");
  await page.getByTestId("ef-assumptions").fill("");
  await expect(page.getByTestId("ef-save")).toBeDisabled();
  await page.getByTestId("ef-reason").fill("acceptance: wording re-based, assumption withdrawn");
  await page.getByTestId("ef-save").click();
  await expect(page.getByTestId("notice")).toContainText("SI-DC-038 edited (description");
  await expect(page.getByTestId("notice")).toContainText("editable revision");
  await expect(page.getByTestId("si-edit-history")).toContainText("acceptance: wording re-based");
  // the record shows the blank as blank, everywhere it is read
  await expect(page.getByTestId("si-detail").getByTestId("field-assumptions")).toContainText("blank in the source");
  expect(psql("SELECT assumptions IS NULL FROM gsim.scope_item WHERE si_id = 'SI-DC-038'")).toBe("t");
  expect(psql("SELECT count(*) FROM govern.scope_item_edit WHERE si_id = 'SI-DC-038'")).toBe("1");

  // the builder's draft line was refreshed and says so, on the line and in the record
  await ePage.goto(url);
  await enter(ePage);
  await expect(ePage.getByTestId("refreshmark-1")).toContainText("library updated");
  await expect(ePage.getByTestId("library-updated-count")).toContainText("1 line updated from the library");
  await ePage.getByTestId("line-1").locator(".line-head").click();   // the name opens the Scope Item's details
  await expect(ePage.getByTestId("library-updated-1")).toContainText("acceptance: wording re-based, assumption withdrawn");
  await expect(ePage.getByTestId("scope-item-record-1").getByTestId("field-description")).toContainText("Re-based description for the acceptance edit.");
  await expect(ePage.getByTestId("scope-item-record-1").getByTestId("field-assumptions")).toContainText("blank in the source");
  await estimator.close();
});

test("AC-044: the fourth decision status and the rulings card — a delivery service carries its type and no offering; a ruling changes only its own rows", async ({ page }) => {
  // PLAN.md §32.6 AC-M14. The fixture approved every reference row, so the 35
  // delivery services are on the review screen with their types, on no rail.
  await page.goto("admin/offering?state=APPROVED&link_status=DELIVERY_SERVICE");
  await enter(page);
  await expect(page.getByTestId("or-row-SI-CHM-001")).toBeVisible();
  await expect(page.getByTestId("or-service-SI-CHM-001")).toContainText("Change management");
  await page.getByTestId("or-row-SI-CHM-001").click();
  await expect(page.getByTestId("or-detail-label")).toHaveText("Delivery service · Change management");
  await expect(page.getByTestId("or-detail-builds")).toContainText("not productised");
  await page.keyboard.press("Escape");
  // a Data Modernization decision prints offering, data product and capability apart (v5.5), and its trace ends at the catalogue offering
  await page.goto("admin/offering?state=APPROVED&si_id=SI-DC-027");
  await enter(page);
  await expect(page.getByTestId("or-dp-SI-DC-027")).toContainText("Data Platform Foundation and Setup");
  await page.getByTestId("or-row-SI-DC-027").click();
  await expect(page.getByTestId("or-detail-offering")).toContainText("OFF-DMOD");
  await expect(page.getByTestId("or-detail-data-product")).toContainText("OFF-DMOD-D20");
  await expect(page.getByTestId("or-detail-capability")).toContainText("OFF-DMOD.C01");
  await expect(page.getByTestId("or-trace")).toContainText("OFF-DATA-MOD");
  await page.keyboard.press("Escape");
  // the two delivery-service lists are reported, never aligned by code (Decision 1 reversed): 12 + 4 on a fresh
  // seed; an earlier test in this serial run may have deleted an unused delivery service (AC-020), so the panel is
  // pinned to the view it reads rather than to the fresh-seed figure
  await page.getByTestId("or-panel-disagreement").click();
  const offeringOnly = Number(psql("SELECT count(*)::text FROM offering.v_delivery_service_disagreement WHERE offering_side_delivery_service AND NOT capability_side_service_activity"));
  expect(offeringOnly).toBeGreaterThanOrEqual(11);
  await expect(page.getByTestId("or-disagreement-offering-only").locator("li")).toHaveCount(offeringOnly);
  await expect(page.getByTestId("or-disagreement-capability-only").locator("li")).toHaveCount(4);
  expect(psql("SELECT count(*)::text FROM mapping.scope_item_classification WHERE classification = 'SERVICE_ACTIVITY'")).toBe("27");
  // the gap register and the mapping of record beside the catalogue (PLAN.md §35, §37): six clusters,
  // GC-INT named like a catalogue offering the contract does not carry, thirteen catalogue offerings of
  // which five are uncontracted, and a verdict per published item — the catalogue already aligns with
  // some decisions and is the steward's worklist for the rest; the decision is the link
  await page.getByTestId("or-panel-gaps").click();
  // the catalogue aligned to the offerings (PLAN.md §38): the per-offering accuracy, then the button writes
  // an approved inclusion for every offering of record the matrix does not reach; the accuracy does not move
  await expect(page.getByTestId("or-alignment-summary").locator("tbody tr").first()).toBeVisible();
  const supportedBefore = psql("SELECT count(*)::text FROM offering.v_scope_item_alignment WHERE accuracy = 'SUPPORTED'");
  expect(Number(psql("SELECT count(*)::text FROM offering.v_scope_item_alignment WHERE offering_reach = 'NONE'"))).toBeGreaterThan(0);
  await page.getByTestId("or-align-button").click();
  await expect(page.getByTestId("or-align-button")).toContainText("nothing to write", { timeout: 60_000 });   // the write, then the reload of the derivation-backed view
  expect(psql("SELECT count(*)::text FROM offering.v_scope_item_alignment WHERE offering_reach = 'NONE'")).toBe("0");
  expect(psql("SELECT count(*)::text FROM offering.v_scope_item_alignment WHERE accuracy = 'SUPPORTED'")).toBe(supportedBefore);
  expect(psql("SELECT count(*)::text FROM offering.v_dq_catalogue_to_align")).toBe("0");
  await expect(page.getByTestId("or-gap-register").locator("tbody tr")).toHaveCount(6);
  await expect(page.getByTestId("or-gap-GC-INT")).toContainText("OFF-API-INTEG");
  await expect(page.getByTestId("or-coverage").locator("tbody tr")).toHaveCount(13);
  await expect(page.getByTestId("or-coverage").locator("tbody tr.warn")).toHaveCount(5);
  await expect(page.getByTestId("or-verdict-ALIGNED")).toBeVisible();
  await expect(page.getByTestId("or-verdict-GAP")).toBeVisible();
  await expect(page.getByTestId("or-verdicts")).not.toContainText("DIFFERS");
  expect(Number(psql("SELECT count(*)::text FROM offering.v_rail_agreement"))).toBe(Number(psql("SELECT count(*)::text FROM gsim.scope_item WHERE lifecycle_status = 'PUBLISHED'")));
  await page.goto("admin/offering?state=APPROVED&link_status=DELIVERY_SERVICE");
  await enter(page);

  // the rulings card: four questions as the workbook words them, 35 rows
  await page.getByTestId("or-panel-rulings").click();
  await expect(page.getByTestId("or-rulings")).toContainText("35 rows under four business rulings");
  await expect(page.getByTestId("or-ruling-R4-GTM-OVERLAP-PRIMARY")).toContainText("Which is PRIMARY");
  // R1 is kept: nothing moves, its eight rows become FINAL, the other 27 still wait
  await page.getByTestId("or-ruling-R1-INTEGRATION-KEEP").click();
  await page.getByTestId("or-ruling-R1-INTEGRATION-note").fill("GTM wording stands — acceptance");
  await page.getByTestId("or-ruling-R1-INTEGRATION-apply").click();
  await expect(page.getByTestId("notice")).toContainText("R1-INTEGRATION decided KEEP: 0 row(s) changed, 8 kept");
  await expect(page.getByTestId("or-ruling-R1-INTEGRATION")).toContainText("DECIDED · KEEP");
  expect(psql("SELECT count(*)::text FROM offering.scope_item_mapping WHERE decision_status = 'PENDING_RULING'")).toBe("27");
  expect(psql("SELECT offering_id FROM offering.scope_item_mapping WHERE si_id = 'SI-MS-010'")).toBe("OFF-FSCP");
  expect(psql("SELECT count(*)::text FROM audit.audit_event WHERE action = 'OFFERING_LINK_RULED'")).toBe("8");
});

test("AC-045: an item is listed under every offering it builds for, and a line carries its item's answer with no deal header to set", async ({ browser, page }) => {
  // PLAN.md §32.6 AC-M06 / AC-M07: SI-DC-050 (Segment Design & Build) builds
  // for Data Modernization (primary) and Personalized Customer Engagement.
  await page.goto("catalogue");
  await enter(page);
  await page.getByTestId("rail-offering").click();
  await page.getByTestId("offering-OFF-PCE").click();
  await page.getByTestId("catalogue-search").fill("Segment Design");
  await expect(page.getByTestId("open-SI-DC-050")).toBeVisible();
  await page.getByTestId("offering-OFF-PCE").click();   // put it down
  await page.getByTestId("offering-OFF-DMOD").click();
  await expect(page.getByTestId("open-SI-DC-050")).toBeVisible();
  await openTrace(page, "SI-DC-050");
  await expect(page.locator('[data-testid="offering-row"]')).toHaveCount(2);
  await expect(page.locator('[data-testid="offering-row"]').first()).toContainText("primary");
  // three fields apart (v5.5): the Data Modernization row names its data product beside the one capability
  await expect(page.locator('[data-testid="offering-data-product"]').first()).toContainText("Audience Intelligence & Segmentation");
  await page.keyboard.press("Escape");
  // the drill: Data Modernization opens into its data products; picking one narrows the rail to the items that build it
  await expect(page.getByTestId("offering-data-products")).toBeVisible();
  await page.getByTestId("offering-OFF-DMOD-D06").click();
  await expect(page.getByTestId("open-SI-DC-050")).toBeVisible();
  await page.getByTestId("catalogue-search").fill("Identity Resolution Ruleset");
  await expect(page.getByTestId("distinct-count")).toHaveText("0");   // D01 items are not under D06
  await page.getByTestId("offering-OFF-DMOD-D06").click();   // back to the whole of Data Modernization
  await page.getByTestId("catalogue-search").fill("Segment Design");
  // an enabling item: set-up for the offerings it serves, under none of them
  await page.getByTestId("catalogue-search").fill("User Profiles and Permissions");
  await expect(page.getByTestId("distinct-count")).toHaveText("0");   // not on the DMOD rail: it builds nothing

  const estimator = await browser.newContext({ extraHTTPHeaders: ESTIMATOR });
  const ePage = await estimator.newPage();
  await ownEstimate(ePage, "AC-045 stable link");
  await ePage.getByTestId("catalogue-search").fill("Change Readiness Assessment");
  await ePage.getByTestId("add-SI-CHM-001").click();
  await ePage.getByTestId("save-estimate").click();
  await expect(ePage.getByTestId("saved-hint")).not.toContainText("unsaved");
  // the stable link (PLAN.md §43): the line carries its item's answer from the mapping of record,
  // with no deal header to set and nothing to prompt for; Proceed is enabled
  await expect(ePage.getByTestId("offering-1")).toContainText("Delivery service · Change management");
  await expect(ePage.getByTestId("lead-prompt")).toHaveCount(0);
  await expect(ePage.getByTestId("deal-offerings")).toHaveCount(0);
  await expect(ePage.getByTestId("proceed-top")).toBeEnabled();    // CHANGED back 2026-11-19 (2.1.2, PLAN.md §53.9 answer 19): release 2.0.0's "Proceed to full estimate" opens the factors
  await estimator.close();
});

test("AC-046: the Results table carries an Enabling row and a Delivery services row from the mapping of record alone; the column sums to the total", async ({ browser }) => {
  // PLAN.md §43 (was §32.6 AC-M07 / D-M6 with a lead offering; there is no deal header now)
  const estimator = await browser.newContext({ extraHTTPHeaders: ESTIMATOR });
  const page = await estimator.newPage();
  await ownEstimate(page, "AC-046 three rows");
  await page.getByTestId("catalogue-search").fill("Identity Resolution Ruleset - Accounts");
  await page.getByTestId("add-SI-DC-037").click();                       // DMOD · 16 h
  await page.getByTestId("catalogue-search").fill("Change Readiness Assessment");
  await page.getByTestId("add-SI-CHM-001").click();                      // delivery service · 20 h
  await page.getByTestId("catalogue-search").fill("User Profiles and Permissions");
  await page.getByTestId("add-SI-FSC-130").click();                      // enabling · 2 h
  await page.getByTestId("save-estimate").click();
  await expect(page.getByTestId("saved-hint")).not.toContainText("unsaved");
  await page.getByTestId("calculate").click();
  await calculateWithFactors(page);
  await expect(page.getByTestId("scope-hours")).toHaveText("38");
  await expect(page.getByTestId("offering-hours-OFF-DMOD")).toHaveText("16");
  await expect(page.getByTestId("offering-hours-DELIVERY_SERVICES")).toHaveText("20");
  await expect(page.getByTestId("offering-hours-ENABLING")).toHaveText("2");
  await expect(page.getByTestId("offering-row-DELIVERY_SERVICES")).toContainText("Delivery services");
  await expect(page.getByTestId("offering-row-ENABLING")).toContainText("Enabling (platform set-up)");
  await expect(page.getByTestId("offering-row-UNALLOCATED")).toHaveCount(0);
  await estimator.close();
});

test("AC-047: an estimate line opens the Scope Item's details or the deal adjustments, and an unsaved line wears no badge", async ({ browser }) => {
  // product owner, 2026-10-13 (PLAN.md §48): the draft tag read as a warning and
  // the name opened the deal editor; the line now has two labelled controls
  const context = await browser.newContext({ extraHTTPHeaders: ESTIMATOR });
  const page = await context.newPage();
  await page.goto("");
  await enter(page);
  await page.getByTestId("new-estimate-name").fill("AC line details");
  await page.getByTestId("new-estimate").click();
  await page.getByTestId("catalogue-search").fill("Identity Resolution Ruleset - Accounts");
  await page.getByTestId("add-SI-DC-037").click();

  const line = page.getByTestId("line-d1");
  await expect(line).toBeVisible();
  // no badge, and its number is its position rather than "d1"
  await expect(line).not.toContainText(/draft/i);
  await expect(line.locator(".ln-no")).toHaveText("1");
  await expect(line.locator(".ln-no")).toHaveAttribute("title", /Not saved yet/);

  // Details: the Scope Item's record, titled, with no nested drop-down to open
  await page.getByTestId("details-d1").click();
  const details = page.getByTestId("record-d1");
  await expect(details).toContainText("Scope item details");
  await expect(page.getByTestId("scope-item-record-d1").getByTestId("field-description")).toContainText("Description");
  await expect(page.getByTestId("scope-item-record-d1").getByTestId("record-identity")).toContainText("SI-DC-037");
  await expect(page.getByTestId("override-d1")).toHaveCount(0);

  // Adjust: the deal's hours and assumptions — and only one panel at a time
  await page.getByTestId("adjust-d1").click();
  await expect(page.getByTestId("override-d1")).toBeVisible();
  await expect(page.getByTestId("assumptions-d1")).toBeVisible();
  await expect(details).toHaveCount(0);

  // the name opens the details too
  await line.locator(".line-head").click();
  await expect(page.getByTestId("record-d1")).toBeVisible();
  await context.close();
});

// ---------------------------------------------------------------------------------
// Version 2 — Admin Console › Estimating (handoff_v2/docs/13 §10: AC-063..067)
// ---------------------------------------------------------------------------------

const API = "http://localhost:8123";
// the values the two publications move, read from the screen so the tests hold on a database that
// already carries earlier publications (a publish is permanent; db-gate rebuilds the database)
const published = { pmBefore: "", pmAfter: "", devBefore: 0, devAfter: 0 };

/** An estimate with one calculated revision, built through the API as the e2e estimator: the
 * build screen's settings modal is amended in Phase 6, so the console tests do not depend on it. */
async function calculatedEstimate(request: APIRequestContext, name: string, items: string[] = ["SI-DC-037"]) {
  const headers = { ...ESTIMATOR, "Content-Type": "application/json" };
  const est = await (await request.post(`${API}/api/estimates`, { headers, data: { estimate_name: name, client_name: "e2e" } })).json();
  const rev = est.revisions[0].revision_id;
  for (const si of items) expect((await request.post(`${API}/api/revisions/${rev}/lines`, { headers, data: { si_id: si, quantity: 3 } })).status()).toBe(201);
  expect((await request.put(`${API}/api/revisions/${rev}/settings`, { headers, data: { overall_complexity: "Medium", risk_level: "Medium", new_logo: false, delivery_location: "Onshore" } })).status()).toBe(200);
  // the four deal settings are chosen at Calculate (PLAN.md §52.5): the first calculation carries them
  const calc = await request.post(`${API}/api/revisions/${rev}/calculate`, { headers, data: { complexity: "Medium", risk: "Medium", new_logo: false, location: "Onshore" } });
  expect(calc.status()).toBe(200);
  return { estimate_id: est.estimate_id, revision_id: rev, rule_version: (await calc.json()).rule_version as string,
           rate_card_version: (await calc.json()).rate_card_version as string };
}

/** A draft left by an earlier run on this database is discarded first: the screens show the
 * active rule set read-only only when no draft is open. */
async function noDrafts(request: APIRequestContext) {
  for (const path of ["rules", "rate-cards"]) {
    const r = await request.delete(`${API}/api/admin/estimating/${path}/draft`, { headers: ADMIN });
    expect([200, 404]).toContain(r.status());
  }
}

test("AC-063: Rules shows every parameter with its workbook id and the placeholder badges; a non-Administrator cannot open it", async ({ page, browser, request }) => {
  await noDrafts(request);
  await page.goto("admin/estimating/rules");
  await enter(page);
  await expect(page.getByTestId("est-rules")).toBeVisible();
  await expect(page.getByTestId("est-active-version")).toContainText(/v2\.\d+\.0/);
  // the workbook's cells, grouped as the workbook groups them, with the seeded values
  await expect(page.getByTestId("est-group-ratio-roles")).toContainText("P8");
  await expect(page.getByTestId("est-group-ratio-roles")).toContainText("Calc E87");
  await expect(page.getByTestId("est-group-fixed-roles")).toContainText("Calc I90");
  await expect(page.getByTestId("est-param-time.hoursPerFteWeek")).toHaveText("40");
  await expect(page.getByTestId("est-param-scopeRoleLabels.developer")).toHaveText("Developer");
  await expect(page.locator("[data-testid^='est-param-']")).toHaveCount(42);
  // the seven placeholders the rule owner has still to confirm (document 08 OI-1)
  for (const id of ["P6", "P10", "P17", "P18", "P19", "P20", "P21"]) await expect(page.getByTestId(`est-placeholder-${id}`)).toHaveText("placeholder");
  await expect(page.locator("[data-testid^='est-placeholder-']")).toHaveCount(7);
  await expect(page.getByTestId("est-block-builderLadder")).toContainText("builders");
  await expect(page.getByTestId("est-block-platforms")).toContainText("MuleSoft");
  await expect(page.getByTestId("side-/admin/estimating/rules")).toBeVisible();

  // an estimator holds no governed role: the console has nothing for them, and the API refuses
  const estimator = await browser.newContext({ extraHTTPHeaders: ESTIMATOR });
  const ePage = await estimator.newPage();
  await ePage.goto("admin/estimating/rules");
  await enter(ePage);
  await expect(ePage.getByTestId("admin-denied")).toContainText("Rules is not open to your account");
  await expect(ePage.getByTestId("est-rules")).toHaveCount(0);
  expect((await request.get(`${API}/api/admin/estimating/rules`, { headers: ESTIMATOR })).status()).toBe(403);
  expect((await request.post(`${API}/api/admin/estimating/rules/draft`, { headers: ESTIMATOR })).status()).toBe(403);
  await estimator.close();
});

test("AC-064: edit as draft, change P8, preview the impact, publish with a note: Results shows the new figures and the new version", async ({ page, request, browser }) => {
  await noDrafts(request);
  const name = `AC-064 affected ${Date.now()}`;                 // unique on a database that carries earlier runs
  const mine = await calculatedEstimate(request, name);
  const before = await (await request.get(`${API}/api/revisions/${mine.revision_id}`, { headers: ESTIMATOR })).json();
  const activeBefore = (await (await request.get(`${API}/api/admin/estimating/rules`, { headers: ADMIN })).json()).active.rule_version;
  expect(mine.rule_version).toBe(activeBefore);

  await page.goto("admin/estimating/rules");
  await enter(page);
  await page.getByTestId("est-rules-edit").click();
  await expect(page.getByTestId("notice")).toContainText("Draft created");
  await expect(page.getByTestId("est-draft-bar")).toBeVisible();
  const pm = page.getByTestId("est-param-ratioRoles.projectManagerPct");
  await expect(pm).toHaveValue(/^0\.\d+$/);
  published.pmBefore = await pm.inputValue();
  published.pmAfter = (Math.round((Number(published.pmBefore) + 0.05) * 100) / 100).toString();
  await pm.fill(published.pmAfter);
  await page.getByTestId("est-rules-save").click();
  await expect(page.getByTestId("notice")).toContainText("Draft saved");
  await expect(page.getByTestId("est-draft-state")).toContainText("1 value(s) changed");
  await expect(page.getByTestId("est-failures")).toHaveCount(0);

  // the impact: the affected estimate, before → after, with its owner shown to the Administrator
  await page.getByTestId("est-impact").click();
  const impact = page.getByTestId("est-impact-table");
  await expect(impact).toContainText(name);
  await expect(impact).toContainText(ESTIMATOR["X-Dev-User"]);
  await expect(impact).toContainText("→");
  await expect(page.getByTestId("est-impact-totals")).toBeVisible();
  const row = impact.locator("tr", { hasText: name });
  await expect(row).toContainText(String(Number(before.full_estimate.totals.staffed_hours).toLocaleString("en-US", { maximumFractionDigits: 2 })));

  await page.getByTestId("est-change-note").fill(`P8 project manager share ${published.pmBefore} → ${published.pmAfter} (acceptance)`);
  await page.getByTestId("est-publish").click();
  await expect(page.getByTestId("est-publish-confirm")).toContainText(/This recalculates \d+ open estimate/);
  await page.getByTestId("est-publish-confirm-yes").click();
  await expect(page.getByTestId("notice")).toContainText(/v2\.\d+\.0 published/);
  await expect(page.getByTestId("est-draft-state")).toContainText("none");
  await expect(page.getByTestId("est-older").locator(".v")).toHaveText("0");
  const activeAfter = (await (await request.get(`${API}/api/admin/estimating/rules`, { headers: ADMIN })).json()).active.rule_version;
  expect(activeAfter).not.toBe(activeBefore);
  await expect(page.getByTestId("est-active-version")).toContainText(activeAfter);

  // the estimator's revision was recalculated on the new rules, by the publication, with the previewed figures
  const after = await (await request.get(`${API}/api/revisions/${mine.revision_id}`, { headers: ESTIMATOR })).json();
  expect(after.rule_version).toBe(activeAfter);
  expect(after.full_estimate.rule_version).toBe(activeAfter);
  expect(after.full_estimate.triggered_by).toBe("RULE_PUBLISH");
  expect(after.rules_outdated).toBe(false);
  expect(Number(after.full_estimate.totals.revenue_with_contingency)).toBeGreaterThanOrEqual(Number(before.full_estimate.totals.revenue_with_contingency));
  expect(psql(`SELECT triggered_by FROM estimate.calculation_run WHERE revision_id = '${mine.revision_id}' ORDER BY run_at DESC LIMIT 1`)).toBe("RULE_PUBLISH");
  expect(psql(`SELECT count(*) FROM audit.audit_event WHERE action = 'PUBLISH_RULES' AND entity_id = '${activeAfter}'`)).toBe("1");

  // and Results, opened by its owner, cites the new version
  const estimator = await browser.newContext({ extraHTTPHeaders: ESTIMATOR });
  const ePage = await estimator.newPage();
  await ePage.goto(`estimates/${mine.estimate_id}/results/${mine.revision_id}`);
  await enter(ePage);
  await expect(ePage.getByTestId("run-provenance")).toContainText(`rule ${activeAfter}`);
  await estimator.close();

  // and the rules are put back the same way — a further publication, never an edit of a published
  // version — so the estimates the later tests calculate meet the seeded parameters
  await page.getByTestId("est-rules-edit").click();
  await expect(page.getByTestId("est-draft-bar")).toBeVisible();
  await page.getByTestId("est-param-ratioRoles.projectManagerPct").fill(published.pmBefore);
  await page.getByTestId("est-rules-save").click();
  await expect(page.getByTestId("notice")).toContainText("Draft saved");
  await page.getByTestId("est-change-note").fill(`P8 project manager share back to ${published.pmBefore} (acceptance restore)`);
  await page.getByTestId("est-publish").click();
  await page.getByTestId("est-publish-confirm-yes").click();
  await expect(page.getByTestId("notice")).toContainText(/v2\.\d+\.0 published/);
});

test("AC-065: publishing without a change note is refused, with the rule named", async ({ page }) => {
  await page.goto("admin/estimating/rules");
  await enter(page);
  await page.getByTestId("est-rules-edit").click();
  await expect(page.getByTestId("est-draft-bar")).toBeVisible();
  await expect(page.getByTestId("est-note-hint")).toContainText("required");
  await page.getByTestId("est-publish").click();
  await expect(page.getByTestId("est-publish-confirm")).toContainText("No change note yet");
  await page.getByTestId("est-publish-confirm-yes").click();
  await expect(page.getByTestId("error-notice")).toContainText("change note");
  await expect(page.getByTestId("error-notice")).toContainText("CHANGE_NOTE_REQUIRED");
  // the draft is still a draft and the active version did not move
  await expect(page.getByTestId("est-draft-bar")).toBeVisible();
  expect(psql("SELECT count(*) FROM estimate.calculation_rule_version WHERE state = 'DRAFT'")).toBe("1");
  await page.getByTestId("est-rules-discard").click();
  await expect(page.getByTestId("notice")).toContainText("discarded");
  expect(psql("SELECT count(*) FROM estimate.calculation_rule_version WHERE state = 'DRAFT'")).toBe("0");
});

test("AC-066: the rate card shows 34 roles; the same export with one changed rate shows the one-line diff; publishing recalculates", async ({ page, request }) => {
  await noDrafts(request);
  const name = `AC-066 priced ${Date.now()}`;
  // a Developer line beside the Consultant one, so the card's one changed rate reaches a staffed row
  const developerItem = psql("SELECT si_id FROM gsim.scope_item WHERE role_name = 'Developer' ORDER BY si_id LIMIT 1");
  const mine = await calculatedEstimate(request, name, ["SI-DC-037", developerItem]);
  await page.goto("admin/estimating/rate-card");
  await enter(page);
  await expect(page.getByTestId("est-ratecard")).toBeVisible();
  await expect(page.locator("[data-testid^='est-rate-']")).toHaveCount(34);
  await expect(page.getByTestId("est-rate-Developer")).toContainText("★");            // a role the rules use
  await expect(page.getByTestId("est-bill-developer")).toHaveText(/^\$\d+$/);
  published.devBefore = Number((await page.getByTestId("est-bill-developer").innerText()).replace(/[^0-9]/g, ""));
  published.devAfter = published.devBefore + 10;
  await expect(page.getByTestId("est-rate-UX Strategist")).not.toContainText("★");

  // the source export with Developer's bill rate moved by 10, written by the real workbook library
  const changed = path.resolve(__dirname, "../../build/e2e-rate-card-developer-changed.xlsx");
  execFileSync(path.resolve(__dirname, "../../.venv/bin/python"), ["-c", `
import openpyxl, sys
wb = openpyxl.load_workbook(sys.argv[1])
ws = wb.worksheets[0]
for row in ws.iter_rows(min_row=2):
    if row[1].value == "Developer":
        row[3].value = int(sys.argv[3])
wb.save(sys.argv[2])
`, path.resolve(__dirname, "../../handoff/sources/estimating/Rate_Card-2026-10-16.xlsx"), changed, String(published.devAfter)]);
  await page.getByTestId("est-ratecard-upload").setInputFiles(changed);
  await expect(page.getByTestId("notice")).toContainText("34 roles");
  await expect(page.getByTestId("est-card-draft-state")).toContainText("1 difference(s)");
  await expect(page.getByTestId("est-diff-developer")).toContainText(`$${published.devBefore} → $${published.devAfter}`);
  await expect(page.locator("[data-testid^='est-diff-']")).toHaveCount(1);

  await page.getByTestId("est-impact").click();
  await expect(page.getByTestId("est-impact-table")).toContainText(name);
  await page.getByTestId("est-change-note").fill(`Developer bill rate ${published.devBefore} → ${published.devAfter} (acceptance)`);
  await page.getByTestId("est-publish").click();
  await page.getByTestId("est-publish-confirm-yes").click();
  await expect(page.getByTestId("notice")).toContainText(/PSA-\d{4}-\d{2}-\d{2}(-\d+)? published/);
  await expect(page.getByTestId("est-older").locator(".v")).toHaveText("0");
  const after = await (await request.get(`${API}/api/revisions/${mine.revision_id}`, { headers: ESTIMATOR })).json();
  expect(after.rate_card_version).not.toBe(mine.rate_card_version);
  expect(after.full_estimate.triggered_by).toBe("RATE_CARD_PUBLISH");
  expect(after.rate_card_outdated).toBe(false);
  const dev = after.full_estimate.rows.find((r: any) => r.staffing_role === "Developer");
  expect(dev, "a Developer staffing row").toBeTruthy();
  expect(Number(dev.bill_rate)).toBe(published.devAfter);
  const consultant = after.full_estimate.rows.find((r: any) => r.staffing_role === "Consultant");
  expect(Number(consultant.bill_rate)).toBe(230);                 // the other rates are the export's, unchanged
  expect(psql(`SELECT is_active FROM estimate.rate_card_version WHERE rate_card_version = '${mine.rate_card_version}'`)).toBe("f");

  // the untouched export, published again: the later tests price on the seeded rates
  await page.getByTestId("est-ratecard-upload").setInputFiles(path.resolve(__dirname, "../../handoff/sources/estimating/Rate_Card-2026-10-16.xlsx"));
  await expect(page.getByTestId("notice")).toContainText("34 roles");
  await expect(page.getByTestId("est-diff-developer")).toContainText(`$${published.devAfter} → $${published.devBefore}`);
  await page.getByTestId("est-change-note").fill("the export's rates restored (acceptance restore)");
  await page.getByTestId("est-publish").click();
  await page.getByTestId("est-publish-confirm-yes").click();
  await expect(page.getByTestId("notice")).toContainText(/PSA-\d{4}-\d{2}-\d{2}(-\d+)? published/);
});

test("AC-067: History shows both publications with their notes, and no estimate is on older rules", async ({ page }) => {
  await page.goto("admin/estimating/history");
  await enter(page);
  await expect(page.getByTestId("est-history")).toBeVisible();
  await expect(page.getByTestId("est-history-rules")).toContainText(`P8 project manager share ${published.pmBefore} → ${published.pmAfter} (acceptance)`);
  await expect(page.getByTestId("est-history-rules")).toContainText(ADMIN["X-Dev-User"]);
  await expect(page.getByTestId("est-history-rules")).toContainText("P8 · ratioRoles.projectManagerPct");
  await expect(page.getByTestId("est-history-rules")).toContainText(`${published.pmBefore} → ${published.pmAfter}`);
  await expect(page.getByTestId("est-history-cards")).toContainText(`Developer bill rate ${published.devBefore} → ${published.devAfter} (acceptance)`);
  await expect(page.getByTestId("est-history-cards")).toContainText(`$${published.devBefore} → $${published.devAfter}`);
  await expect(page.getByTestId("est-history-cards")).toContainText("recalculated");
  await expect(page.getByTestId("est-older").locator(".v")).toHaveText("0");
  await expect(page.getByTestId("est-older-list")).toHaveCount(0);
  await expect(page.getByTestId("est-runs")).toContainText("RULE_PUBLISH");
  await expect(page.getByTestId("est-runs")).toContainText("RATE_CARD_PUBLISH");
});


// ---------------------------------------------------------------------------------
// Version 2 — Results, Workspace, settings, My estimates (handoff_v2/docs/13 §10: AC-048..055, 068, 069)
// ---------------------------------------------------------------------------------

const LT01_LINES = [
  ["Financial Services Cloud", "Consultant", 24], ["Financial Services Cloud", "Consultant", 32], ["Financial Services Cloud", "Consultant", 16],
  ["Financial Services Cloud", "Developer", 48], ["Financial Services Cloud", "Developer", 90],
  ["MuleSoft", "Developer", 16], ["MuleSoft", "Developer", 40],
  ["Change Management", "Change Management Consultant", 28], ["Data Migration", "Data Architect", 80], ["Marketing Cloud", "Solution Architect", 16],
] as const;

/** The workbook test deal LT-01 (G-LT01) as custom lines, saved through the API as the e2e
 * estimator — the hours are the deal's, not the library's — with the deal's four settings. */
/** The LT-01 figures, read from the file of record (handoff_v2/tests/v2_golden_expected.json, case G-LT01), never
 * from the screen. They changed on 2026-11-17 with the refined model (PLAN.md §52.3: the shared roles follow the
 * weekly build load): 1,190 staffed hours and $288,050 became 1,880 and $435,650; and again on 2026-11-18 (PLAN.md §53.9
 * answer 6: a scoped Solution Architect is on the same weekly values, so Marketing Cloud's is 10 hours a week, not 5):
 * 1,950 and $454,900; and the same day decision D12 was removed (PLAN.md §53.9 answer 9: a Solution Architect scope line is in no
 * calculation, as in the files), so Marketing Cloud has no Solution Architect row: 1,810 and $416,400. */
const GOLDEN: Record<string, any> = JSON.parse(fs.readFileSync(path.resolve(__dirname, "../../handoff_v2/tests/v2_golden_expected.json"), "utf8"));
const LT01 = GOLDEN["G-LT01"].totals;
// and stated here once, so a wrong regeneration of that file cannot carry this suite with it (QA review of P9):
// G-LT01 is 1,810 staffed hours and $416,400 of revenue
if (LT01.staffedHours !== 1810 || LT01.revenue !== 416400) throw new Error(`the golden file's G-LT01 is not 1,810 hours and $416,400: ${JSON.stringify(LT01)}`);
const usd = (v: number) => v.toLocaleString("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 2 });
const share = (v: number) => `${(v * 100).toLocaleString("en-US", { maximumFractionDigits: 2 })} %`;
const LT01_HOURS = LT01.staffedHours.toLocaleString("en-US");
// High risk is 10 % of the same revenue (the rule set's contingency for High)
const LT01_HIGH_PRICE = Math.round(LT01.revenue * 1.1 * 100) / 100;

async function lt01Estimate(request: APIRequestContext, name: string, headers: Record<string, string> = ESTIMATOR) {
  const h = { ...headers, "Content-Type": "application/json" };
  const est = await (await request.post(`${API}/api/estimates`, { headers: h, data: { estimate_name: name, client_name: "LT-01" } })).json();
  const rev = est.revisions[0].revision_id;
  for (const [i, [platform, role, hours]] of LT01_LINES.entries()) {
    const r = await request.post(`${API}/api/revisions/${rev}/lines/custom`, { headers: h, data: {
      template_name: `LT-01 line ${i + 1}`, platform, role, level_1_hours: hours, level_2_hours: hours, level_3_hours: hours,
      selected_complexity: 2, quantity: 1, estimating_factor: "Fixed Estimate" } });
    expect(r.status(), await r.text()).toBe(201);
  }
  expect((await request.put(`${API}/api/revisions/${rev}/settings`, { headers: h, data: { overall_complexity: "Medium", risk_level: "Medium", new_logo: false, delivery_location: "Onshore" } })).status()).toBe(200);
  return { estimate_id: est.estimate_id as string, revision_id: rev as string };
}

/** The Summary sheet of an export, read by the real workbook library. */
function exportSummary(file: string): Record<string, string> {
  const out = execFileSync(path.resolve(__dirname, "../../.venv/bin/python"), ["-c", `
import openpyxl, sys, json
wb = openpyxl.load_workbook(sys.argv[1], data_only=True)   # the values the application wrote beside each formula
ws = wb["Summary"]
rows = {str(r[0].value): str(r[1].value) for r in ws.iter_rows(min_row=3) if r[0].value is not None}
rows["__sheets__"] = "|".join(wb.sheetnames)
rows["__phases__"] = str(sum(wb["Phases"].cell(row=r, column=2).value or 0 for r in range(4, 12)))
staffing = list(wb["Staffing"].iter_rows(min_row=5))   # CHANGED 2026-11-19 (release 2.1.2): release 2.0.0's Staffing, rows from row 5
end = [r[0].value for r in staffing].index("Total hours")
rows["__staffing_rows__"] = str(sum(1 for r in staffing[:end] if r[2].value))   # the rows the rules staffed (people above zero)
print(json.dumps(rows))
`, file]).toString();
  return JSON.parse(out);
}

/** A worksheet (SDW) as the import reads it: the header row names Platform, Scope Item, Role,
 * Level, Estimating Factor, Quantity and Total Hours; an item the library does not have becomes
 * a custom line that keeps the worksheet's own platform and role spellings. */
function worksheet(file: string, rows: Array<[string, string, string, number]>) {
  execFileSync(path.resolve(__dirname, "../../.venv/bin/python"), ["-c", `
import openpyxl, sys, json
rows = json.loads(sys.argv[2])
wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Scope"
ws.append(["Platform", "Scope Item", "Role", "Level", "Estimating Factor", "Quantity", "Total Hours"])
for platform, item, role, hours in rows:
    ws.append([platform, item, role, "Medium", "Fixed Estimate", 1, hours])
wb.save(sys.argv[1])
`, file, JSON.stringify(rows)]);
}

async function proceedToResults(page: Page) {
  await page.getByTestId("calculate").click();
  await calculateWithFactors(page);
  await expect(page).toHaveURL(/\/results\//);
}

test("AC-048: LT-01 proceeds to the 14-week full estimate of the golden file, with its phases, roles, grid, description and checks", async ({ browser, request }) => {
  const mine = await lt01Estimate(request, `AC-048 LT-01 ${Date.now()}`);
  const context = await browser.newContext({ extraHTTPHeaders: ESTIMATOR });
  const page = await context.newPage();
  await page.goto(`estimates/${mine.estimate_id}`);
  await enter(page);
  await expect(page.getByTestId("line-10")).toBeVisible();
  await proceedToResults(page);

  // the headline is one short line that leads with the figures: the price, the weeks, the platform carrying most of the scope
  // CHANGED 2026-11-18 (PLAN.md §52.7): the headline is without contingency until the box is ticked
  await expect(page.getByTestId("fe-headline")).toHaveText(`${usd(LT01.revenue)} over 14 weeks, led by Financial Services Cloud`);
  // CHANGED (PLAN.md §52.8): the description takes the place of the lines-traced table; the lanes and checks follow it
  const order = await page.locator("[data-testid^='section-']:not([data-testid='section-nav'])").evaluateAll((els) => els.map((e) => e.getAttribute("data-testid")));
  expect(order).toEqual(["section-overview", "section-timeline", "section-staffing", "section-description", "section-platforms", "section-offerings"]);
  await page.getByTestId("nav-description").click();
  await expect(page).toHaveURL(/#description$/);
  await expect(page.getByTestId("section-overview")).toHaveText("FULL ESTIMATE");
  await expect(page.getByTestId("fe-size")).toContainText("Small");
  await expect(page.getByTestId("fe-size")).toHaveAttribute("title", /Size Small: 266 build hours, below 400 \(P17\)/);
  await expect(page.getByTestId("scope-hours")).toHaveText("390");
  await expect(page.getByTestId("fe-stat-staffed_hours")).toHaveText(LT01_HOURS);
  await expect(page.getByTestId("fe-stat-total_weeks")).toHaveText("14");
  // unticked: no contingency card, the revenue, and the margin without contingency (shown to every estimator)
  await expect(page.getByTestId("fe-stat-revenue_with_contingency")).toHaveCount(0);
  await expect(page.getByTestId("fe-stat-revenue")).toHaveText(usd(LT01.revenue));
  await expect(page.getByTestId("fe-stat-margin")).toHaveText(share(LT01.marginBeforeContingency));
  // the eight phases, with their weeks, to scale; the Build phase named by its sprints
  await expect(page.locator("[data-testid^='phase-weeks-']")).toHaveCount(8);
  await expect(page.getByTestId("phase-weeks-build")).toHaveText("4 wk");
  await expect(page.getByTestId("phase-build")).toContainText("Sprints 1–2");
  await expect(page.getByTestId("phase-weeks-pre")).toHaveText("1 wk");
  await expect(page.getByTestId("phase-weeks-disc")).toHaveText("2 wk");
  const weeks = await page.locator("[data-testid^='phase-weeks-']").allInnerTexts();
  expect(weeks.map((w) => Number(w.match(/^(\d+) wk/)![1])).reduce((a, b) => a + b, 0)).toBe(14);
  // the staffing plan: Role, Platform, HC, the weeks under the phases and the Build sprints (P2 = 2 weeks), Total
  expect(await page.locator("[data-testid^='role-row-']").count()).toBeGreaterThanOrEqual(10);
  await expect(page.getByTestId("role-totals")).toContainText("Total hours");
  await expect(page.getByTestId("role-totals")).toContainText(LT01_HOURS);
  await expect(page.getByTestId("week-grid")).toBeVisible();
  await expect(page.getByTestId("week-grid")).toContainText("Hours per week by role");
  await expect(page.getByTestId("band-sprint-1")).toHaveText("Sprint 1");
  await expect(page.getByTestId("band-sprint-1")).toHaveAttribute("colspan", "2");
  await expect(page.getByTestId("band-sprint-2")).toHaveText("Sprint 2");
  await expect(page.locator("[data-testid^='band-sprint-']")).toHaveCount(2);
  await expect(page.getByTestId("band-build")).toHaveCount(0);
  await expect(page.getByTestId("band-uat")).toHaveText("UAT");
  // REMOVED (PLAN.md §52.16): the "Revenue by week" and "Cost by week" rows
  await expect(page.getByTestId("plan-revenue-by-week")).toHaveCount(0);
  await expect(page.getByTestId("plan-total-revenue")).toHaveText(usd(LT01.revenue));
  await page.getByTestId("plan-money-toggle").uncheck();
  await expect(page.locator("[data-testid^='role-revenue-']")).toHaveCount(0);
  await page.getByTestId("plan-money-toggle").check();
  expect(await page.locator("[data-testid^='week-cell-']").count()).toBeGreaterThan(100);
  // REMOVED (PLAN.md §52.8): the lines-traced table. The trace is still stored and reconciled, and the check
  // "Line totals equal the estimate totals" says so; every check of G-LT01 is OK (the golden case raises none)
  await expect(page.getByTestId("lines-traced")).toHaveCount(0);
  await expect(page.getByTestId("fe-check-TOTALS")).toHaveAttribute("data-ok", "yes");
  // CHANGED 2026-11-18 (PLAN.md §53.9 answer 9): LT-01's Marketing Cloud Solution Architect line is in no calculation, as in the
  // files, and the one check that is not OK says so
  await expect(page.getByTestId("fe-checks").locator('li[data-ok="no"]')).toHaveCount(1);
  await expect(page.getByTestId("fe-check-UNMAPPED_ROLE")).toContainText("16 hours of scope are not in the estimate: line 10 (Solution Architect, 16 hours).");
  await expect(page.getByTestId("description")).toContainText("266 hours");                     // the build hours of G-LT01
  await expect(page.getByTestId("build-lanes").locator("tbody tr")).toHaveCount(3);              // FSC Developer, FSC Consultant, MuleSoft Developer
  await expect(page.getByTestId("run-provenance")).toContainText(/rate card PSA-\d{4}-\d{2}-\d{2}/);
  await context.close();
});

test("AC-049: the Workspace header and the Results workbar show no revision number; New revision still creates revision 2", async ({ browser, request }) => {
  const name = `AC-049 no label ${Date.now()}`;
  const mine = await lt01Estimate(request, name);
  const context = await browser.newContext({ extraHTTPHeaders: ESTIMATOR });
  const page = await context.newPage();
  await page.goto(`estimates/${mine.estimate_id}`);
  await enter(page);
  await expect(page.getByTestId("estimate-name")).toBeVisible();
  await expect(page.getByTestId("revision-heading")).toHaveCount(0);
  await expect(page.locator(".esthead")).not.toContainText(/Revision \d/);
  await proceedToResults(page);
  await expect(page.getByTestId("results-title")).toHaveText("Full estimate");
  await expect(page.locator(".workbar")).not.toContainText(/revision \d/i);
  await page.getByTestId("new-revision").click();
  await expect(page).toHaveURL(new RegExp(`/estimates/${mine.estimate_id}$`));
  expect(psql(`SELECT max(revision_no) FROM estimate.estimate_revision WHERE estimate_id = '${mine.estimate_id}'`)).toBe("2");
  // the revision number is read on My estimates
  await page.goto("");
  await expect(page.getByTestId(`estimate-${name}`)).toContainText("Revision 2");
  await context.close();
});

test("AC-050: Clear all asks first; Keep leaves every line; Remove all empties the list, says so, and Results shows no estimate", async ({ browser, request }) => {
  const mine = await lt01Estimate(request, `AC-050 clear ${Date.now()}`);
  const context = await browser.newContext({ extraHTTPHeaders: ESTIMATOR });
  const page = await context.newPage();
  await page.goto(`estimates/${mine.estimate_id}`);
  await enter(page);
  await proceedToResults(page);
  await page.getByTestId("back").click();
  await expect(page.getByTestId("line-10")).toBeVisible();
  await page.getByTestId("clear-lines").click();
  await expect(page.getByTestId("confirm-clear-lines")).toContainText("Remove all 10 lines from this estimate? This cannot be undone.");
  await page.getByTestId("confirm-clear-keep").click();
  await expect(page.getByTestId("confirm-clear-lines")).toHaveCount(0);
  await expect(page.getByTestId("line-10")).toBeVisible();
  expect(psql(`SELECT count(*) FROM estimate.estimate_line WHERE revision_id = '${mine.revision_id}'`)).toBe("10");
  await page.getByTestId("clear-lines").click();
  await page.getByTestId("confirm-clear-yes").click();
  await expect(page.getByTestId("notice")).toContainText("10 lines removed");
  await expect(page.getByTestId("cart-empty")).toBeVisible();
  await expect(page.locator("[data-testid^='line-']").filter({ hasText: "LT-01" })).toHaveCount(0);
  expect(psql(`SELECT count(*) FROM estimate.estimate_line WHERE revision_id = '${mine.revision_id}'`)).toBe("0");
  expect(psql(`SELECT count(*) FROM insight.estimate_event WHERE revision_id = '${mine.revision_id}' AND event_type = 'LINE_REMOVED'`)).toBe("10");
  expect(psql(`SELECT count(*) FROM audit.audit_event WHERE action = 'CLEAR_LINES' AND entity_id = '${mine.revision_id}'`)).toBe("1");
  await expect(page.getByTestId("clear-lines")).toBeDisabled();
  // CHANGED 2026-11-18 (PLAN.md §52.4, ruling 2 on P5): the stored run is kept in the database, but a scope that fails
  // a gate shows no figure: Results lists what to complete (it used to show the earlier figures, marked stale)
  expect(psql(`SELECT count(*) FROM estimate.calculation_run WHERE revision_id = '${mine.revision_id}'`)).toBe("1");
  await page.getByTestId("view-full-estimate").click();
  await expect(page.getByTestId("fe-headline")).toHaveText("Full estimate: Not produced yet");
  await expect(page.getByTestId("gate-G4").locator(".okbadge")).toHaveText("Fix");
  await expect(page.getByTestId("fe-stat-total_weeks")).toHaveCount(0);
  await context.close();
});

test("AC-051: the adjusting factors show the size as derived, never chosen, and the risk as setting contingency; 'reference only' appears nowhere", async ({ browser, request }) => {
  const mine = await lt01Estimate(request, `AC-051 settings ${Date.now()}`);
  const context = await browser.newContext({ extraHTTPHeaders: ESTIMATOR });
  const page = await context.newPage();
  await page.goto(`estimates/${mine.estimate_id}`);
  await enter(page);
  await page.getByTestId("proceed-top").click();    // CHANGED back 2026-11-19 (2.1.2, PLAN.md §53.9 answer 19): release 2.0.0's "Proceed to full estimate" opens the factors
  const modal = page.getByTestId("settings-drawer");
  await expect(modal).toBeVisible();
  // CHANGED 2026-11-18 (document 12 §9.2): the approved wording of the step and of its size row
  await expect(modal).toContainText("Adjusting factors");
  await expect(modal.getByTestId("settings-size-readonly")).toContainText("Derived from the scoped build hours when the estimate is calculated. It is never chosen.");
  await expect(modal.locator("[data-testid^='set-overall_size-']")).toHaveCount(0);
  await expect(modal).toContainText("RISK LEVEL · SETS CONTINGENCY");
  await expect(modal.getByTestId("set-risk_level-Low")).toContainText("0 %");
  await expect(modal.getByTestId("set-risk_level-Medium")).toContainText("5 %");
  await expect(modal.getByTestId("set-risk_level-High")).toContainText("10 %");
  await expect(modal.getByTestId("settings-rules-in-force")).toContainText(/Rules v2\.\d+\.0 and rate card PSA-\d{4}-\d{2}-\d{2}(-\d+)? are in force\./);
  await expect(page.locator("body")).not.toContainText(/reference only/i);
  await calculateWithFactors(page);
  await expect(page).toHaveURL(/\/results\//);
  // and after the calculation the size shows with its rule
  await page.getByTestId("back").click();
  await page.getByTestId("proceed-top").click();    // CHANGED back 2026-11-19 (2.1.2, PLAN.md §53.9 answer 19): release 2.0.0's "Proceed to full estimate" opens the factors
  await expect(page.getByTestId("settings-size-readonly")).toContainText("Small when last calculated.");
  await context.close();
});

test("AC-052: Try changes shows current → tried, changes nothing until Apply, and Apply recalculates with the new settings", async ({ browser, request }) => {
  const mine = await lt01Estimate(request, `AC-052 try ${Date.now()}`);
  const context = await browser.newContext({ extraHTTPHeaders: ESTIMATOR });
  const page = await context.newPage();
  await page.goto(`estimates/${mine.estimate_id}`);
  await enter(page);
  await proceedToResults(page);
  // CHANGED 2026-11-18 (PLAN.md §52.7): Try changes follows the saved tick, so the box is ticked first; the figures
  // are the golden file's (G-LT01), and High risk is 10 % of the same revenue
  await page.getByTestId("include-contingency").check();
  await expect(page.getByTestId("fe-stat-revenue_with_contingency")).toHaveText(usd(LT01.revenueWithContingency));
  await page.getByTestId("try-open").click();
  const panel = page.getByTestId("try-panel");
  await expect(panel).toBeVisible();
  await expect(panel.getByTestId("try-apply")).toBeDisabled();           // nothing changed yet
  await panel.getByTestId("try-risk-High").click();
  await expect(panel.getByTestId("try-delta-revenue_with_contingency")).toContainText(`▲ +${usd(LT01_HIGH_PRICE - LT01.revenueWithContingency)}`);
  await expect(panel.getByTestId("try-delta-total_weeks")).toContainText("no change");
  await expect(panel.getByTestId("try-deltas")).toContainText(usd(LT01_HIGH_PRICE));
  await expect(panel.getByTestId("try-roles")).toBeVisible();
  // nothing is saved: the revision keeps Medium risk and its one run
  expect(psql(`SELECT risk_level FROM estimate.estimate_revision WHERE revision_id = '${mine.revision_id}'`)).toBe("Medium");
  expect(psql(`SELECT count(*) FROM estimate.calculation_run WHERE revision_id = '${mine.revision_id}'`)).toBe("1");
  await panel.getByTestId("try-discard").click();
  await expect(page.getByTestId("try-panel")).toHaveCount(0);
  await expect(page.getByTestId("fe-stat-revenue_with_contingency")).toHaveText(usd(LT01.revenueWithContingency));
  // Apply saves the settings and recalculates
  await page.getByTestId("try-open").click();
  await page.getByTestId("try-panel").getByTestId("try-risk-High").click();
  await expect(page.getByTestId("try-panel").getByTestId("try-apply")).toBeEnabled();
  await page.getByTestId("try-panel").getByTestId("try-apply").click();
  await expect(page.getByTestId("try-panel")).toHaveCount(0);
  await expect(page.getByTestId("fe-stat-revenue_with_contingency")).toHaveText(usd(LT01_HIGH_PRICE));
  await expect(page.getByTestId("fe-headline")).toContainText(usd(LT01_HIGH_PRICE));
  expect(psql(`SELECT risk_level FROM estimate.estimate_revision WHERE revision_id = '${mine.revision_id}'`)).toBe("High");
  expect(psql(`SELECT count(*) FROM estimate.calculation_run WHERE revision_id = '${mine.revision_id}'`)).toBe("2");
  await context.close();
});

test("AC-053: a worksheet row whose role the library does not have is kept, marked incomplete, and reported until a role is chosen", async ({ browser, request }) => {
  // CHANGED 2026-11-18 (PLAN.md §52.4, §52.5). This used to assert that an unmapped role was a check on Results that
  // never blocked the estimate (D24). The approved model: the import fills no blank and invents no role, so "Tester",
  // which is not a library role, leaves the line without one; gate G1 holds the estimate until a person chooses.
  const mine = await lt01Estimate(request, `AC-053 check ${Date.now()}`);
  const xlsx = path.resolve(__dirname, "../../build/e2e-sdw-tester.xlsx");
  worksheet(xlsx, [["Financial Services Cloud", "Regression pack (acceptance)", "Tester", 40]]);
  const context = await browser.newContext({ extraHTTPHeaders: ESTIMATOR });
  const page = await context.newPage();
  await page.goto(`estimates/${mine.estimate_id}`);
  await enter(page);
  await page.getByTestId("import-file").setInputFiles(xlsx);
  await expect(page.getByTestId("notice")).toContainText("Imported 1 line");
  await expect(page.getByTestId("notice")).toContainText("1 row is incomplete");
  await expect(page.getByTestId("line-11")).toContainText("Regression pack (acceptance)");
  await expect(page.locator(".cart-line").first()).toHaveAttribute("data-testid", "line-11");      // incomplete lines come first
  await expect(page.getByTestId("needs-11")).toHaveText("Needs a role");
  // CHANGED 2026-11-19 (PLAN.md §53.9 answer 16): the line is reported and no longer withholds the estimate (gate G1 informs)
  await expect(page.getByTestId("incomplete-bar")).toHaveText("1 line to complete: line 11 needs a role. The estimate is calculated with the hours it has, 0 where there are none.");
  await expect(page.getByTestId("calculate")).toBeEnabled();
  expect(psql(`SELECT raw_role FROM estimate.import_row r JOIN estimate.import_job j USING (import_id) WHERE j.revision_id = '${mine.revision_id}'`)).toBe("Tester");
  // a role chosen from the library's list lifts it: 390 + 40 scope hours, and the full estimate appears
  await page.getByTestId("complete-role-11").selectOption("Consultant");
  await expect(page.getByTestId("incomplete-bar")).toHaveCount(0);
  await proceedToResults(page);
  await expect(page.getByTestId("fe-stat-total_weeks")).toHaveText("14");
  await expect(page.getByTestId("scope-hours")).toHaveText("430");
  await context.close();
});

test("AC-054: an estimator without MARGIN_VIEWER sees no cost or cost rate on Results or Try changes; a Margin Viewer does", async ({ browser, request }) => {
  const MV = { "X-Dev-User": "e2e-margin@zennify.com" };
  psql("INSERT INTO auth.app_user (user_id, email) VALUES ('e2e-margin@zennify.com', 'e2e-margin@zennify.com') ON CONFLICT (user_id) DO NOTHING");
  psql("INSERT INTO auth.user_role (user_id, role_code, granted_by) VALUES ('e2e-margin@zennify.com', 'MARGIN_VIEWER', 'e2e') ON CONFLICT DO NOTHING");
  const plain = await lt01Estimate(request, `AC-054 plain ${Date.now()}`);
  const viewer = await lt01Estimate(request, `AC-054 viewer ${Date.now()}`, MV);
  for (const [headers, mine, sees] of [[ESTIMATOR, plain, false], [MV, viewer, true]] as const) {
    const context = await browser.newContext({ extraHTTPHeaders: headers });
    const page = await context.newPage();
    await page.goto(`estimates/${mine.estimate_id}`);
    await enter(page);
    await proceedToResults(page);
    // CHANGED 2026-11-18 (PLAN.md §52.7): the margin, without contingency and with it, is every estimator's; only cost
    // and cost rates are the Margin Viewer's. One margin card follows the tick; the separate card is gone.
    await expect(page.getByTestId("fe-stat-revenue")).toHaveText(usd(LT01.revenue));
    await expect(page.getByTestId("fe-stat-margin")).toHaveText(share(LT01.marginBeforeContingency));
    await expect(page.getByTestId("fe-stat-cost")).toHaveCount(sees ? 1 : 0);
    await expect(page.getByTestId("fe-stat-margin_before_contingency")).toHaveCount(0);
    const roleRows = await page.locator("[data-testid^='role-row-']").count();
    await expect(page.locator("[data-testid^='role-cost-']")).toHaveCount(sees ? roleRows : 0);
    if (sees) {
      await expect(page.getByTestId("role-summary")).toContainText("Cost rate");
      await expect(page.getByTestId("fe-stat-cost")).toHaveText(usd(LT01.cost));
    } else {
      await expect(page.getByTestId("role-summary")).not.toContainText(/cost/i);
    }
    await page.getByTestId("try-open").click();
    await expect(page.getByTestId("try-deltas")).toContainText("Margin");
    await expect(page.getByTestId("try-delta-cost")).toHaveCount(sees ? 1 : 0);
    // and the payload itself carries no cost key for the estimator
    const body = await (await request.get(`${API}/api/revisions/${mine.revision_id}`, { headers })).json();
    expect(JSON.stringify(body).includes('"cost_rate"')).toBe(sees);
    await context.close();
  }
});

test("AC-055: a worksheet whose platform is written 'Mulesoft' produces the MuleSoft Data Architect row, the same as the library spelling", async ({ browser, request }) => {
  const h = { ...ESTIMATOR, "Content-Type": "application/json" };
  const est = await (await request.post(`${API}/api/estimates`, { headers: h, data: { estimate_name: `AC-055 Mulesoft ${Date.now()}`, client_name: "MS" } })).json();
  const rev = est.revisions[0].revision_id;
  // G-MS02: the G-MS01 lines with the platform written "Mulesoft", through the worksheet import
  const xlsx = path.resolve(__dirname, "../../build/e2e-sdw-mulesoft.xlsx");
  worksheet(xlsx, [
    ["Mulesoft", "Anypoint flow A (acceptance)", "Developer", 256], ["Mulesoft", "Anypoint flow B (acceptance)", "Developer", 120],
    ["Mulesoft", "Anypoint flow C (acceptance)", "Developer", 40], ["Mulesoft", "Anypoint flow D (acceptance)", "Developer", 162],
    ["Mulesoft", "Anypoint flow E (acceptance)", "Developer", 360], ["Mulesoft", "Anypoint flow F (acceptance)", "Developer", 150],
    ["Mulesoft", "Anypoint flow G (acceptance)", "Developer", 40],
  ]);
  const context = await browser.newContext({ extraHTTPHeaders: ESTIMATOR });
  const page = await context.newPage();
  await page.goto(`estimates/${est.estimate_id}`);
  await enter(page);
  await page.getByTestId("import-file").setInputFiles(xlsx);
  await expect(page.getByTestId("notice")).toContainText("Imported 7 lines");
  // CHANGED 2026-11-19 (release 2.1.2, the worksheet reader, PLAN.md §54.6): an alias or a case variant of a platform is
  // stored as the rule set's platform; the worksheet's spelling stays in the import's rows
  await expect(page.getByTestId("line-1")).toContainText("MuleSoft");
  await proceedToResults(page);
  const da = page.locator("[data-testid^='role-row-']", { hasText: "Data Architect" });
  await expect(da).toHaveCount(1);
  await expect(da).toContainText("MuleSoft");                                                // the rules' spelling, through the alias
  // CHANGED 2026-11-18: the lines-traced table left Results (PLAN.md §52.8); G-MS02's one check is listed as Check
  await expect(page.getByTestId("fe-check-LANE_SHORTFALL")).toHaveAttribute("data-ok", "no");
  await expect(page.getByTestId("fe-check-LANE_SHORTFALL").locator(".okbadge")).toHaveText("Check");
  expect(psql(`SELECT normalized_platform FROM estimate.line_allocation la JOIN estimate.calculation_run cr ON cr.run_id = la.run_id WHERE cr.revision_id = '${rev}' AND la.line_no = 1`)).toBe("MuleSoft");
  await context.close();
});

test("AC-068: the export of a calculated estimate carries Phases, Staffing and Lines traced, and its totals equal Results", async ({ browser, request }) => {
  const mine = await lt01Estimate(request, `AC-068 export ${Date.now()}`);
  const context = await browser.newContext({ extraHTTPHeaders: ESTIMATOR });
  const page = await context.newPage();
  await page.goto(`estimates/${mine.estimate_id}`);
  await enter(page);
  await proceedToResults(page);
  await expect(page.getByTestId("fe-stat-staffed_hours")).toHaveText(LT01_HOURS);
  const job = await (await request.post(`${API}/api/revisions/${mine.revision_id}/export`, { headers: ESTIMATOR })).json();
  expect(job.calculated).toBe(true);
  const file = path.resolve(__dirname, "../../build/e2e-ac068.xlsx");
  fs.writeFileSync(file, await (await request.get(`${API}${job.download_url}`, { headers: ESTIMATOR })).body());
  const summary = exportSummary(file);
  // CHANGED 2026-11-19 (release 2.1.2, PLAN.md §53.9 answer 18): the owner: "the exported excel is not properly formatted and
  // has so many unnecessary worksheets. The previous generated worksheet was okay; the only adjustment was to make it have the
  // formulas". The export is release 2.0.0's five sheets again, with formulas (document 09 TRD-V2-EXP-009)
  expect(summary.__sheets__).toBe("Full Estimate|Summary|Phases|Staffing|Lines traced");
  expect(Number(summary["Staffed hours"])).toBe(LT01.staffedHours);
  // the box is not ticked: the Summary shows the revenue, and its Include contingency cell says No
  expect(Number(summary["Revenue"])).toBe(LT01.revenue);
  expect(summary["Include contingency"]).toBe("No");
  expect(Number(summary["Total weeks"])).toBe(14);
  expect(Number(summary.__phases__)).toBe(14);
  expect(Number(summary.__staffing_rows__)).toBe(await page.locator("[data-testid^='role-row-']").count());
  expect(Number(summary["Price"])).toBe(LT01.revenue);
  expect(Number(summary["Margin without contingency"])).toBeCloseTo(LT01.marginBeforeContingency, 4);
  // CHANGED 2026-11-19: the margin with contingency is shown only when the box is ticked (CLAUDE.md), as on Results
  expect(summary["Margin with contingency"]).toBeUndefined();
  expect(summary["Cost"]).toBeUndefined();                      // an estimator's export carries no cost
  await context.close();
});

test("AC-069: the new screens are readable in both console themes, and the week grid scrolls inside its panel at 1280 and 390 px without page scroll", async ({ page, browser, request }) => {
  // the console's new screens, in both themes (extends AC-037)
  await page.goto("admin/estimating/rules");
  const shell = page.getByTestId("admin-shell");
  await expect(shell).toBeVisible();
  for (const want of ["dark", "light"] as const) {
    if ((await shell.getAttribute("data-theme")) !== want) await page.getByTestId("theme-toggle").click();
    await expect(shell).toHaveAttribute("data-theme", want);
    const failures: string[] = [];
    for (const screen of ["admin/estimating/rules", "admin/estimating/rate-card", "admin/estimating/history"]) {
      await page.goto(screen);
      await expect(page.getByTestId("admin-shell")).toHaveAttribute("data-theme", want);
      await page.waitForLoadState("networkidle");
      for (const line of await page.evaluate(AUDIT_CONTRAST)) failures.push(`${screen}: ${line}`);
    }
    expect(Array.from(new Set(failures)), `unreadable text in the ${want} theme`).toEqual([]);
  }
  // Results at two widths: the grid scrolls, the page does not
  const mine = await lt01Estimate(request, `AC-069 widths ${Date.now()}`);
  expect((await request.post(`${API}/api/revisions/${mine.revision_id}/calculate`, { headers: { ...ESTIMATOR, "Content-Type": "application/json" }, data: { complexity: "Medium", risk: "Medium", new_logo: false, location: "Onshore" } })).status()).toBe(200);
  for (const width of [1280, 390]) {
    const context = await browser.newContext({ extraHTTPHeaders: ESTIMATOR, viewport: { width, height: 900 } });
    const p = await context.newPage();
    await p.goto(`estimates/${mine.estimate_id}/results/${mine.revision_id}`);
    await enter(p);
    await expect(p.getByTestId("week-grid")).toBeVisible();
    const m = await p.evaluate(() => {
      const scroll = document.querySelector(".week-scroll") as HTMLElement;
      return { page: document.documentElement.scrollWidth, viewport: document.documentElement.clientWidth,
               grid: scroll.scrollWidth, panel: scroll.clientWidth };
    });
    expect(m.page, `page scroll at ${width}px`).toBeLessThanOrEqual(m.viewport);
    // at 1280 px a 14-week grid fits its panel; at 390 px it must scroll inside the panel, never the page
    if (width === 390) expect(m.grid, `the grid scrolls inside its panel at ${width}px`).toBeGreaterThan(m.panel);
    else expect(m.grid, `the grid fits or scrolls inside its panel at ${width}px`).toBeGreaterThanOrEqual(m.panel);
    const unreadable = await p.evaluate(AUDIT_CONTRAST);
    expect(unreadable, `unreadable text on Results at ${width}px`).toEqual([]);
    await context.close();
  }
});
