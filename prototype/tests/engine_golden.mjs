// The page's engine against the governed engine's golden vectors: the 23 cases of
// handoff_v2/tests/v2_golden_cases.json must give v2_golden_expected.json exactly.
//   cd prototype && npm install --no-save decimal.js && node tests/engine_golden.mjs
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const here = path.dirname(fileURLToPath(import.meta.url));
const engine = require("../estimator/engine.js");
const D = engine.Decimal;
const d = (x) => new D(String(x));
const v2 = path.resolve(here, "..", "..", "handoff_v2", "tests");
const read = (f) => JSON.parse(fs.readFileSync(path.join(v2, f), "utf8"));
const { params, rates } = read("v2_seed_expected.json");
const cases = read("v2_golden_cases.json");
const expected = read("v2_golden_expected.json");

function diffs(r, e) {
  const out = [];
  const der = { size: r.derived.size, roleTier: r.derived.role_tier, builders: r.derived.builders, sprints: r.derived.sprints, buildWeeks: r.derived.build_weeks, totalWeeks: r.derived.total_weeks, largestLaneHours: r.derived.largest_lane_hours };
  for (const [k, v] of Object.entries(e.derived)) if (typeof v === "string" ? der[k] !== v : !d(der[k]).eq(d(v))) out.push(`derived.${k}: ${der[k]} != ${v}`);
  if (r.phases.length !== 8) out.push("phases: not 8");
  r.phases.forEach((p, i) => { const x = e.phases[i]; if (p.key !== x.key || p.weeks !== x.weeks || p.start !== x.start || p.end !== x.end) out.push(`phase ${x.key}: ${JSON.stringify([p.key, p.weeks, p.start, p.end])} != ${JSON.stringify(x)}`); });
  if (r.rows.length !== e.rows.length) out.push(`rows: ${r.rows.length} != ${e.rows.length}: ${r.rows.map((x) => x.row_key)}`);
  r.rows.forEach((row, i) => {
    const x = e.rows[i]; if (!x) return;
    const got = { role: row.staffing_role, platform: row.platform_scope, type: row.row_type, hc: row.headcount };
    for (const [k, v] of Object.entries(got)) if (v !== x[k]) out.push(`row ${i} ${k}: ${v} != ${x[k]}`);
    if (row.weekly.length !== x.weeklyHours.length || row.weekly.some((w, j) => !w.eq(d(x.weeklyHours[j])))) out.push(`row ${i} weekly: ${row.weekly} != ${x.weeklyHours}`);
    for (const [k, v] of [["hours", row.hours], ["billRate", row.bill_rate], ["revenue", row.revenue], ["costRate", row.cost_rate], ["cost", row.cost]]) if (!v.eq(d(x[k]))) out.push(`row ${i} ${k}: ${v} != ${x[k]}`);
    if ("row_key" in x && row.row_key !== x.row_key) out.push(`row ${i} row_key: ${row.row_key} != ${x.row_key}`);
  });
  const t = r.totals;
  const got = { scopeHours: t.scope_hours, buildHours: t.build_hours, staffedHours: t.staffed_hours, revenue: t.revenue, contingencyPct: t.contingency_pct, contingency: t.contingency, revenueWithContingency: t.revenue_with_contingency, cost: t.cost, grossMargin: t.margin, marginBeforeContingency: t.margin_before_contingency };
  for (const [k, v] of Object.entries(e.totals)) {
    if (!(k in got)) continue;
    const g = got[k];
    if (v == null || g == null) { if ((v == null) !== (g == null)) out.push(`totals.${k}: ${g} != ${v}`); }
    else if (k === "grossMargin" || k === "marginBeforeContingency") { if (g.minus(d(v)).abs().gt(d("0.000001"))) out.push(`totals.${k}: ${g} != ${v}`); }
    else if (!g.eq(d(v))) out.push(`totals.${k}: ${g} != ${v}`);
  }
  const codes = r.checks.map((c) => c.code).sort(), want = e.checks.map((c) => (typeof c === "string" ? c : c.code)).sort();
  if (codes.join() !== want.join()) out.push(`checks: ${codes} != ${want}`);
  r.lines.forEach((g, i) => {
    const x = e.lines[i]; if (!x) return;
    if (g.route !== x.route) out.push(`line ${x.id} route: ${g.route} != ${x.route}`);
    if (!g.staffed_hours.eq(d(x.staffedHours))) out.push(`line ${x.id} staffed: ${g.staffed_hours} != ${x.staffedHours}`);
    if (!g.revenue.eq(d(x.revenue))) out.push(`line ${x.id} revenue: ${g.revenue} != ${x.revenue}`);
    if ("cost" in x && !g.cost.eq(d(x.cost))) out.push(`line ${x.id} cost: ${g.cost} != ${x.cost}`);
  });
  // every row's figures are shared out to the lines with nothing lost
  const s = (f) => r.lines.reduce((a, l) => a.plus(l[f]), d(0));
  if (!s("staffed_hours").eq(t.staffed_hours) || !s("revenue").eq(t.revenue)) out.push("line totals do not equal the estimate totals");
  return out;
}

let failed = 0;
for (const c of cases) {
  const lines = c.lines.map((l, i) => ({ id: l.id ?? `L${i + 1}`, line_no: i + 1, platform: l.platform, role: l.chosenRole || l.role, hours: l.hours }));
  const problems = diffs(engine.run(lines, c.deal, params, rates), expected[c.id]);
  if (problems.length) { failed++; console.log(`FAIL ${c.id} ${c.name}\n  ` + problems.slice(0, 8).join("\n  ")); }
}
console.log(`${cases.length - failed} of ${cases.length} golden cases reproduced exactly`);
process.exit(failed ? 1 : 0);
