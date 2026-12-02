// The artifact build against the real backend: every screen, then the estimating flow.
const { chromium } = require('playwright'); const fs = require('fs');
const TOKEN = fs.readFileSync(__dirname + '/token.txt', 'utf8').trim();
const ARTIFACT = process.argv[2];
const ROUTES = ['/', '/catalogue', '/analytics', '/admin', ...fs.readFileSync(__dirname + '/routes.txt', 'utf8').trim().split(/\s+/)];
let rpcId = 0; const calls = {};
async function mcp(tool, args) {
  calls[tool] = (calls[tool] || 0) + 1;
  const r = await fetch('http://127.0.0.1:8000/mcp', { method: 'POST', headers: { 'content-type': 'application/json', authorization: 'Bearer ' + TOKEN },
    body: JSON.stringify({ jsonrpc: '2.0', id: ++rpcId, method: 'tools/call', params: { name: tool, arguments: args || {} } }) });
  const j = await r.json();
  if (j.error) return { error: { code: 'tool_error', message: j.error.message } };
  const res = j.result, text = res.content && res.content[0] && res.content[0].text;
  if (res.isError) return { error: { code: 'tool_error', message: text, result: res } };
  let payload = res.structuredContent; if (payload === undefined) { try { payload = JSON.parse(text); } catch { payload = text; } }
  return { payload };
}
(async () => {
  const b = await chromium.launch(); const p = await b.newPage({ viewport: { width: 1440, height: 900 } });
  const errs = []; p.on('pageerror', e => errs.push('PAGEERR ' + String(e).slice(0, 200))); p.on('console', m => m.type() === 'error' && errs.push(m.text().slice(0, 200)));
  await p.exposeFunction('__mcp', mcp);
  await p.addInitScript(() => {
    window.__saved = [];
    const call = async (s, t, a) => { const r = await window.__mcp(t, a); if (r.error) throw r.error; return { payload: r.payload }; };
    const mcp = { callTool: call, invalidate: async () => {}, listTools: async () => ({ servers: [] }),
      watchTool: (s, t, a, h) => { call(s, t, a).then(r => h({ type: 'data', result: r }), e => h({ type: 'error', error: e })); return () => {}; } };
    const downloads = { save: async (x) => { window.__saved.push(x.filename + ':' + (x.data.byteLength ?? x.data.length)); return { status: 'saved' }; } };
    const sample = Object.assign(async (i, o) => window.__sampleImpl(i, o), { limits: async () => ({ tools: { maxCount: 32 } }) });
    window.claude = { use: async n => n === 'mcp' ? mcp : n === 'downloads' ? downloads : n === 'sample' ? sample : null };
  });
  await p.goto('file://' + ARTIFACT); await p.waitForFunction(() => !!window.estimatorGo, null, { timeout: 15000 });
  const report = [];
  for (const route of ROUTES) {
    await p.evaluate(r => window.estimatorGo(r), route); await p.waitForTimeout(1600);
    const notices = await p.locator('.error-notice').allTextContents();
    const text = (await p.locator('#root').innerText()).replace(/\s+/g, ' ');
    report.push({ route, ok: notices.length === 0, notices: notices.map(n => n.slice(0, 160)), chars: text.length, loading: /Loading…\s*$/.test(text.slice(-40)) });
  }
  const bad = report.filter(r => !r.ok);
  console.log('SCREENS', report.length, 'with an error notice:', bad.length);
  for (const r of bad) console.log('  ', r.route, '→', r.notices.join(' | '));
  console.log('thin screens:', report.filter(r => r.chars < 250).map(r => r.route + ':' + r.chars).join(' ') || 'none');
  if (process.argv[3] !== 'walk') {
    // the estimating flow
    await p.evaluate(() => window.estimatorGo('/')); await p.waitForTimeout(800);
    const name = 'Artifact e2e ' + Date.now();
    await p.locator('.home .actions input').first().fill(name);
    await p.getByRole('button', { name: 'New estimate' }).click(); await p.waitForTimeout(1500);
    const add = p.locator('article.sc-card button', { hasText: /Add/ });
    for (let i = 0; i < 4; i++) { await add.nth(i).click(); await p.waitForTimeout(150); }
    await p.screenshot({ path: 'e-work.png' });
    await p.getByRole('button', { name: 'Save', exact: true }).click(); await p.waitForTimeout(2500);
    await p.locator('button.proceed').first().click(); await p.waitForTimeout(600);
    for (const [row, t] of [[0, 'Medium'], [1, 'No'], [2, 'Onshore'], [3, 'Medium']]) await p.locator('.modal.factors .setting-row').nth(row).locator('button', { hasText: t }).first().click();
    await p.getByRole('button', { name: 'Calculate full estimate' }).click(); await p.waitForTimeout(4000);
    await p.screenshot({ path: 'e-results.png' });
    const headline = await p.locator('.headline').first().textContent().catch(() => null);
    await p.getByRole('button', { name: 'Export to Excel' }).first().click(); await p.waitForTimeout(4000);
    console.log('FLOW', JSON.stringify({ path: await p.evaluate(() => window.estimatorPath), headline, saved: await p.evaluate(() => window.__saved), notices: await p.locator('.error-notice').allTextContents() }));
    // refine freely: the page's own engine must start from the governed figures, then diverge and be saved to the database
    const governed = await mcp('get_revision', { revision_id: (await p.evaluate(() => window.estimatorPath)).split('/').pop() });
    const gov = governed.payload.full_estimate.totals;
    await p.getByRole('button', { name: 'Refine freely' }).click(); await p.waitForSelector('.rf-layer .headline', { timeout: 15000 });
    const startHeadline = await p.locator('.rf-layer .headline').textContent();
    await p.screenshot({ path: 'e-refine.png' });
    const pc = p.getByLabel('Principal Consultant bill rate'); await pc.fill('300'); await pc.blur(); await p.waitForTimeout(600);
    const cell = p.locator('.rf-layer').getByLabel('Project Manager, week 1', { exact: true }); await cell.fill('30'); await cell.blur(); await p.waitForTimeout(2200);
    const afterHeadline = await p.locator('.rf-layer .headline').textContent();
    const saveChip = await p.locator('.rf-layer .workbar .client').textContent();
    // Claude, with its tools: the stub plays a model that reads, acts on the app and bends a rule
    await p.evaluate(() => { window.__toolLog = {}; window.__sampleImpl = async (input, opts) => { const t = Object.fromEntries(opts.tools.map(x => [x.name, x])); const log = window.__toolLog;
      log.names = opts.tools.map(x => x.name).join(','); log.frame = input[0].content.slice(0, 60);
      const seen = await t.look.execute({}); log.look = seen.path + ' refine=' + seen.refinement.open;
      log.me = (await t.estimator_api.execute({ method: 'GET', path: '/api/me' })).email;
      log.analytics = Object.keys(await t.estimator_api.execute({ method: 'GET', path: '/api/analytics/overview' })).slice(0, 4).join(',');
      log.rename = (await t.estimator_api.execute({ method: 'PATCH', path: '/api/estimates/' + seen.estimate_id, body: { client_name: 'Set by Claude' } }).then(() => 'ok', e => 'ERR ' + e.message));
      log.rule = JSON.stringify(await t.refine_change.execute({ ops: [{ op: 'set_rule', path: 'contingencyPct.Medium', value: 0.15 }, { op: 'set_deal', include_contingency: true }, { op: 'note', text: 'Contingency raised by Claude' }] }));
      log.bad = await t.refine_change.execute({ ops: [{ op: 'set_rule', path: 'builderLadder', value: 'nonsense' }] }).then(() => 'accepted', e => 'refused: ' + e.message.slice(0, 60));
      opts.onText({ text: '**Done.** Contingency is now 15%.', delta: '' }); return { text: '**Done.** Contingency is now 15%.' }; }; });
    await p.getByRole('button', { name: 'Ask Claude' }).click(); await p.fill('#cx-box', 'raise contingency'); await p.keyboard.press('Enter'); await p.waitForTimeout(5000);
    await p.screenshot({ path: 'e-claude.png' });
    const finalHeadline = await p.locator('.rf-layer .headline').textContent();
    const after = await mcp('get_revision', { revision_id: governed.payload.revision_id });
    const store = await mcp('list_prototype_estimates', {});
    const doc = store.payload.estimates.find(d => d.doc_id === 'refine-' + governed.payload.revision_id);
    console.log('REFINE', JSON.stringify({ governedRevenue: gov.revenue, startHeadline, afterHeadline, finalHeadline, saveChip,
      governedUnchanged: JSON.stringify(after.payload.full_estimate.totals) === JSON.stringify(gov), governedAdjustments: after.payload.staffing_adjustments.length,
      storedInDatabase: !!doc, storedRates: doc && doc.body.overrides.rates, storedRule: doc && doc.body.overrides.params && doc.body.overrides.params.contingencyPct.Medium, storedNote: doc && doc.body.notes, storedSummary: doc && doc.body.summary }));
    console.log('CLAUDE', JSON.stringify(await p.evaluate(() => window.__toolLog)));
  }
  console.log('tools used:', Object.entries(calls).sort((a, b) => b[1] - a[1]).map(([k, v]) => k + '×' + v).join(' '));
  console.log('page errors:', errs.slice(0, 8));
  fs.writeFileSync('e2e-report.json', JSON.stringify(report, null, 1));
  await b.close();
})();
