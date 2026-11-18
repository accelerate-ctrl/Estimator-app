import { expect, test } from "@playwright/test";
const ESTIMATOR = { "X-Dev-User": "e2e-estimator@zennify.com" };
const API = "http://localhost:8123";
const json = { ...ESTIMATOR, "Content-Type": "application/json" };
test.use({ extraHTTPHeaders: ESTIMATOR, viewport: { width: 1440, height: 1000 } });
test("QA: no cost reaches a plain estimator's browser on Workspace, Results or My Estimates", async ({ page, request }) => {
  const e = await (await request.post(`${API}/api/estimates`, { headers: json, data: { estimate_name: `QA network ${Date.now()}`, client_name: "Synthetic client" } })).json();
  const rev = e.revisions[0].revision_id;
  for (const [name, role, hours] of [["Synthetic development work", "Developer", 320], ["Synthetic configuration work", "Consultant", 160]] as const)
    expect((await request.post(`${API}/api/revisions/${rev}/lines/custom`, { headers: json, data: { template_name: name, platform: "Financial Services Cloud", role, level_1_hours: hours, level_2_hours: hours, level_3_hours: hours, selected_complexity: 2, quantity: 1, estimating_factor: "Fixed Estimate" } })).status()).toBe(201);
  expect((await request.post(`${API}/api/revisions/${rev}/calculate`, { headers: json, data: { complexity: "Medium", risk: "Medium", new_logo: false, location: "Onshore" } })).status()).toBe(200);
  const seen: string[] = []; const hits: string[] = [];
  page.on("response", async (r) => {
    if (!r.url().includes("/api/")) return;
    let body = ""; try { body = await r.text(); } catch { return; }
    seen.push(`${r.request().method()} ${new URL(r.url()).pathname} ${r.status()}`);
    const m = body.match(/.{0,40}cost.{0,40}/gi); if (m) hits.push(`${new URL(r.url()).pathname}: ${m.slice(0, 3).join(" … ")}`);
  });
  await page.goto(`estimates/${e.estimate_id}/results/${rev}`);
  await expect(page.getByTestId("fe-headline")).toContainText("$527,625.00 over 19 weeks");
  await expect(page.getByTestId("fe-stat-margin")).toHaveText("62.16 %");
  await page.getByTestId("include-contingency").check();
  await expect(page.getByTestId("fe-stat-margin")).toHaveText("63.97 %");
  await expect(page.getByTestId("fe-headline")).toContainText("$554,006.25");
  const dom1 = await page.locator("body").innerText();
  // a cell
  const cell = page.locator('[data-testid="cell-pm-1"], [data-testid="plan-cell-pm-1"]').first();
  console.log("QA> cell testids sample:", await page.locator('[data-testid*="cell"]').evaluateAll((els) => els.slice(0, 4).map((x) => x.getAttribute("data-testid"))));
  console.log("QA> formulas shown in any input/cell (text starting with '='):", await page.locator("input, td").evaluateAll((els) => els.filter((x: any) => ((x.value ?? x.textContent) || "").trim().startsWith("=")).length));
  await page.goto("");
  await page.waitForTimeout(1500);
  const dom2 = await page.locator("body").innerText();
  await page.goto(`estimates/${e.estimate_id}`);
  await page.waitForTimeout(1500);
  const dom3 = await page.locator("body").innerText();
  console.log("QA> api calls seen:", [...new Set(seen)].join(" | "));
  console.log("QA> responses containing 'cost':", JSON.stringify(hits));
  console.log("QA> 'cost' on screen: results", /cost/i.test(dom1), "my estimates", /cost/i.test(dom2), "workspace", /cost/i.test(dom3));
  console.log("QA> results text has Revenue by week / Cost by week / Lines traced:", /revenue by week/i.test(dom1), /cost by week/i.test(dom1), /lines traced/i.test(dom1));
  console.log("QA> my estimates row:", (dom2.split("\n").filter((l) => /QA network|contingency|\$5/.test(l)).slice(0, 6)).join(" / "));
  expect(hits).toEqual([]);
});
