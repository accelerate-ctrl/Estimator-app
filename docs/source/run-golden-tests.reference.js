// Runs the golden tests against the reference engine: node run-golden-tests.reference.js
// Use it as the template for the app's own test suite.
const { estimate } = require('./estimating-engine.reference.js');
const base = require('./estimating-config.default.json');
const golden = require('./estimating-golden-tests.json');
const close = (a, b) => Math.abs(a - b) < 1e-6;
let failed = 0;
for (const c of golden.cases) {
  const cfg = JSON.parse(JSON.stringify(base));
  for (const k in c.configOverrides) cfg[k] = Object.assign({}, cfg[k], c.configOverrides[k]);
  const r = estimate(c.input, cfg), e = c.expected, errs = [];
  for (const k of ['totalWeeks', 'buildWeeks', 'builders', 'sprints', 'totalBuildHours', 'roleTier']) if (r.derived[k] !== e.derived[k]) errs.push(`${k}: ${r.derived[k]} != ${e.derived[k]}`);
  if (r.rows.length !== e.rows.length) errs.push(`row count ${r.rows.length} != ${e.rows.length}`);
  e.rows.forEach((x, i) => {
    const y = r.rows[i] || {};
    if (y.role !== x.role || y.platformLabel !== x.platformLabel || y.headcount !== x.headcount || !close(y.totalHours, x.totalHours)
        || (y.weeklyHours || []).some((v, j) => !close(v, x.weeklyHours[j]))) errs.push(`row ${i} ${x.role} ${x.platformLabel} differs`);
  });
  if (!close(r.totals.totalHours, e.totals.totalHours)) errs.push('totalHours');
  if (!close(r.totals.totalCostWithContingency, e.totals.totalCostWithContingency)) errs.push('totalCostWithContingency');
  if (JSON.stringify(r.warnings.map(w => w.code)) !== JSON.stringify(e.warningCodes)) errs.push('warning codes');
  console.log(`${errs.length ? 'FAIL' : 'pass'} ${c.id} ${c.name}${errs.length ? '\n   ' + errs.join('\n   ') : ''}`);
  failed += errs.length ? 1 : 0;
}
process.exit(failed ? 1 : 0);
