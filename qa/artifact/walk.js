// The artifact build against the real backend, through the real /mcp endpoint: every screen, the
// estimating flow, the Excel export, free refinement, Claude's tools, live sync and a file upload.
//
//   1. a local database through `make db-gate`, and an ADMIN to walk as:
//        INSERT INTO auth.app_user (user_id, email) VALUES ('tester@zennify.com','tester@zennify.com');
//        INSERT INTO auth.user_role (user_id, role_code, granted_by) VALUES ('tester@zennify.com','ADMIN','local-test');
//   2. the backend:  cd backend && ESTIMATOR_ENV=local ESTIMATOR_SESSION_SECRET=s ESTIMATOR_STORAGE_DIR=/tmp/est \
//                      ESTIMATOR_DOWNLOAD_SECRET=d python -m uvicorn app.main:app --port 8000
//   3. a connector token for that person, signed with the same secret:
//        ESTIMATOR_SESSION_SECRET=s python -c "from app.mcp import tokens; print(tokens.mint(tokens.ACCESS, {'email':'tester@zennify.com','cid':'x','res':None}, 36000))"
//   4. cd frontend && npm run build:artifact
//   5. ESTIMATOR_TOKEN=<token> node qa/artifact/walk.js "$PWD/frontend/dist-artifact/index.html"
//      (ESTIMATOR_CONNECTOR="Estimator MCP" walks it as an account where the connector has that name)
//
// It writes to the database it walks (an estimate, a refinement), so use a throwaway one.
const { chromium } = require('playwright'); const fs = require('fs');
const TOKEN = String(process.env.ESTIMATOR_TOKEN || '').trim();
const ARTIFACT = process.argv[2];
const OUT = fs.mkdtempSync(require('path').join(require('os').tmpdir(), 'artifact-walk-'));   // screenshots and the per-screen report
const ROUTES = ['/', '/catalogue', '/admin', ...fs.readFileSync(__dirname + '/routes.txt', 'utf8').trim().split(/\s+/)];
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
  const b = await chromium.launch(); const [VW, VH] = String(process.env.ESTIMATOR_VIEW || '1440x900').split('x').map(Number);   // the width of the Claude panel the page is read in
  // ESTIMATOR_SCHEME=dark walks it as a browser in dark mode does (the page forces a light scheme; this checks that it holds)
  const p = await b.newPage({ viewport: { width: VW, height: VH }, colorScheme: process.env.ESTIMATOR_SCHEME === 'dark' ? 'dark' : 'light' });
  const errs = []; p.on('pageerror', e => errs.push('PAGEERR ' + String(e).slice(0, 200))); p.on('console', m => m.type() === 'error' && errs.push(m.text().slice(0, 200)));
  await p.exposeFunction('__mcp', mcp);
  const INIT = () => {
    window.__saved = [];
    // another connector the person has: a stand-in for Google Drive with one tool, so the page's use of other platforms can be walked
    window.__other = [];
    const call = async (s, t, a) => { if (s !== (window.__NAME || 'Estimator app')) { window.__other.push(s + '.' + t + ' ' + JSON.stringify(a)); if (s !== 'Google Drive') throw { code: 'server_not_connected', server: s }; return { payload: { files: [{ id: 'f1', name: 'Northwind RFP.pdf' }] } }; }
      if (window.__OLD && /^(api_read|api_request|.*_prototype_estimates?)$/.test(t)) throw { code: 'blocked_by_policy', server: s };
      // the app calls only a tool the connector lists (the backend's own tools/list); another name is refused before the backend is asked
      if (window.__LISTED && !window.__LISTED.includes(t)) { window.__notListed = (window.__notListed || 0) + 1; throw { code: 'blocked_by_policy', server: s, message: 'not listed' }; }
      // ESTIMATOR_STAGE=refuse: a view that offers the staged file route and then refuses it, as an organisation's settings can
      // a file staged by the Claude app arrives at the connector as its base64, as the real app delivers it (the default here)
      if (window.__STAGE !== 'refuse' && a && Array.isArray(a.files)) for (const f of a.files) if (f && f.content_base64 && f.content_base64.$file) {
        const bytes = new Uint8Array(await new Blob([f.content_base64.$file.data]).arrayBuffer()); let bin = ''; for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
        f.content_base64 = btoa(bin); window.__staged = (window.__staged || 0) + 1; }
      if (window.__STAGE === 'refuse' && (a?.files || []).some(f => f && typeof f.content_base64 === 'object')) { window.__stageRefused = (window.__stageRefused || 0) + 1; throw { code: 'blocked_by_policy', server: s, message: 'blocked' }; }   // a backend that does not offer the new tools
      const r = await window.__mcp(t, a); if (r.error) throw r.error;
      // the walk can hold a revision in a state the page must answer to (stale, a gate failing) without writing it to the database
      if (window.__REV_STATE && t === 'get_revision' && r.payload && typeof r.payload === 'object') Object.assign(r.payload, window.__REV_STATE);
      return { payload: r.payload }; };
    // a watch re-reads every 2 seconds here (30 in the Claude app), so the walk can see a change made elsewhere arrive
    const mcp = { callTool: call, invalidate: async () => {}, listTools: async () => ({ servers: [{ server: (window.__NAME || 'Estimator app'), authStatus: 'connected', tools: (window.__HIDE_LIST ? [] : (window.__LISTED || [])).map(name => ({ name, description: '' })) }, { server: 'Google Drive', authStatus: 'connected', tools: [{ name: 'search_files', description: 'Search files in Drive', annotations: { readOnlyHint: true } }] }], fileArgs: window.__STAGE !== 'inline' }), describeTool: async () => ({ description: 'Search files', inputSchema: { type: 'object', properties: { query: { type: 'string' } } } }),
      watchTool: (s, t, a, h) => { const once = () => call(s, t, a).then(r => h({ type: 'data', result: r }), e => h({ type: 'error', error: e })); once(); const id = setInterval(once, 2000); return () => clearInterval(id); } };
    const downloads = { save: async (x) => { window.__saved.push(x.filename + ':' + (x.data.byteLength ?? x.data.length)); return { status: 'saved' }; } };
    const sample = Object.assign(async (i, o) => { window.__asked = { modelTier: o.modelTier }; return window.__sampleImpl(i, o); }, { json: async () => [], limits: async () => ({ tools: { maxCount: 32 }, modelTiers: ['default', 'complex', 'quick', 'inherit'] }) });
    // the artifact's own database, private per person: a stand-in kept in this browser so a reload finds it again
    const store = () => JSON.parse(localStorage.getItem('__fakedb') || '{}'), keep = (d) => localStorage.setItem('__fakedb', JSON.stringify(d));
    const db = { collection: (path) => ({ path,
      doc: (id) => ({ set: async (data) => { const d = store(); d[path + '/' + id] = data; keep(d); }, delete: async () => { const d = store(); delete d[path + '/' + id]; keep(d); }, get: async () => ({ exists: !!store()[path + '/' + id], data: () => store()[path + '/' + id] }) }),
      where: () => ({ limit: () => ({ get: async () => ({ docs: Object.entries(store()).filter(([k]) => k.startsWith(path + '/')).map(([k, v]) => ({ id: k, data: () => v })) }) }) }) }) };
    const user = { id: async () => 'u_walk' };
    window.claude = { use: async n => n === 'mcp' ? mcp : n === 'downloads' ? downloads : n === 'sample' ? sample : n === 'db' ? db : n === 'user' ? user : null };
  };
  // the connector's name in the account walked: the page must find it under any name it is declared for
  if (process.env.ESTIMATOR_CONNECTOR) await p.addInitScript((n) => { window.__NAME = n; }, process.env.ESTIMATOR_CONNECTOR);
  // ESTIMATOR_STAGE: how an upload travels. Unset: staged by the app, as in Claude. 'refuse': the staged route is refused. 'inline': the view offers none.
  if (process.env.ESTIMATOR_STAGE) await p.addInitScript((m) => { window.__STAGE = m; }, process.env.ESTIMATOR_STAGE);
  // what the connector lists for this person, read from the backend itself, so the page is walked against the real list
  const listed = await fetch('http://127.0.0.1:8000/mcp', { method: 'POST', headers: { 'content-type': 'application/json', authorization: 'Bearer ' + TOKEN },
    body: JSON.stringify({ jsonrpc: '2.0', id: 0, method: 'tools/list' }) }).then(r => r.json()).then(j => j.result.tools.map(t => t.name));
  console.log('LISTED', listed.length, 'tools:', listed.join(' '));
  await p.addInitScript((names) => { window.__LISTED = names; }, listed);
  // ESTIMATOR_LIST=hidden: the app does not tell the page which tools are listed, and refuses the others when called
  if (process.env.ESTIMATOR_LIST === 'hidden') await p.addInitScript(() => { window.__HIDE_LIST = true; });
  await p.addInitScript(INIT);
  await p.goto('file://' + ARTIFACT); await p.waitForFunction(() => !!window.estimatorGo, null, { timeout: 15000 });
  const report = [];
  for (const route of ROUTES) {
    await p.evaluate(r => window.estimatorGo(r), route); await p.waitForTimeout(1600);
    const notices = await p.locator('.error-notice').allTextContents();
    const text = (await p.locator('#root').innerText()).replace(/\s+/g, ' ');
    if (process.env.ESTIMATOR_SHOTS) await p.screenshot({ path: OUT + '/r' + String(report.length).padStart(2, '0') + route.replace(/[^a-z0-9]+/gi, '_') + '.png' });
    report.push({ route, ok: notices.length === 0, notices: notices.map(n => n.slice(0, 160)), chars: text.length, loading: /Loading…\s*$/.test(text.slice(-40)) });
  }
  // ESTIMATOR_SHOTS=only: pictures of every screen at ESTIMATOR_VIEW, then a worksheet imported through the screen's own control
  if (process.env.ESTIMATOR_SHOTS === 'only') {
    await p.evaluate(() => window.estimatorGo('/')); await p.waitForTimeout(1200);
    const made = (await mcp('create_estimate', { estimate_name: 'Shots ' + Date.now() })).payload;
    await p.evaluate(id => window.estimatorGo('/estimates/' + id), made.estimate_id); await p.waitForTimeout(2500);
    await p.screenshot({ path: OUT + '/s1-workspace-empty.png' });
    await p.locator('[data-testid="import-file"]').setInputFiles(__dirname + '/../../handoff_v2/qa/sdw_corpus/sheets/01_standard.xlsx'); await p.waitForTimeout(5000);
    await p.screenshot({ path: OUT + '/s2-workspace-imported.png' });
    await p.screenshot({ path: OUT + '/s3-workspace-imported-full.png', fullPage: true });
    console.log('shots:', OUT); await b.close(); return;
  }
  const bad = report.filter(r => !r.ok);
  console.log('SCREENS', report.length, 'with an error notice:', bad.length);
  for (const r of bad) console.log('  ', r.route, '→', r.notices.join(' | '));
  console.log('thin screens:', report.filter(r => r.chars < 250).map(r => r.route + ':' + r.chars).join(' ') || 'none');
  if (process.argv[3] !== 'walk') {
    // the estimating flow
    await p.evaluate(() => window.estimatorGo('/')); await p.waitForTimeout(800);
    const name = 'Artifact e2e ' + Date.now();
    // the redesigned screens: the name first, then items from the catalogue, each waiting for its tier, written one by one
    await p.getByTestId('new-estimate').click(); await p.getByTestId('new-estimate-name').fill(name);
    await p.getByTestId('create-estimate').click(); await p.getByTestId('zr-studio').waitFor({ timeout: 15000 });
    await p.getByTestId('zr-search').fill('Identity'); await p.locator('[data-testid^="zr-pick-"]').first().waitFor({ timeout: 15000 });
    for (let i = 0; i < 4; i++) {
      await p.locator('[data-testid^="zr-pick-"]').first().click();
      await p.locator('[data-testid^="zr-pending-tier-"]').first().selectOption('2');
      await p.waitForFunction((n) => document.querySelector('[data-testid="zr-line-count"]')?.textContent === String(n), i + 1, { timeout: 15000 });
    }
    await p.waitForFunction(() => /All changes saved/.test(document.querySelector('[data-testid="zr-saved"]')?.textContent || ''), null, { timeout: 15000 });
    await p.screenshot({ path: OUT + '/e-work.png' });
    await p.getByTestId('zr-calculate').click(); await p.waitForTimeout(600);
    for (const [row, t] of [[0, 'Medium'], [1, 'No'], [2, 'Onshore'], [3, 'Medium']]) await p.locator('.modal.factors .setting-row').nth(row).locator('button', { hasText: t }).first().click();
    await p.getByRole('button', { name: 'Calculate full estimate' }).click(); await p.getByTestId('zr-fe').waitFor({ timeout: 20000 }); await p.waitForTimeout(1500);
    await p.screenshot({ path: OUT + '/e-results.png' });
    const headline = await p.getByTestId('fe-price').first().textContent().catch(() => null);
    await p.getByRole('button', { name: 'Export to Excel' }).first().click(); await p.waitForTimeout(4000);
    console.log('FLOW', JSON.stringify({ path: await p.evaluate(() => window.estimatorPath), headline, saved: await p.evaluate(() => window.__saved), notices: await p.locator('.error-notice').allTextContents() }));
    // the timeline adjusted in its own bar (PLAN.md §72): one more sprint through the page's control, with a reason; the bar, the
    // totals and the PS Quote preview must show what get_revision returns; Reset must return the calculated figures exactly
    {
      const rid = (await p.evaluate(() => window.estimatorPath)).split('/').pop();
      const was = (await mcp('get_revision', { revision_id: rid })).payload;
      const txt = async (id) => (await p.getByTestId(id).first().textContent().catch(() => null) || '').replace(/\s+/g, ' ').trim();
      const how = await txt('timeline-how');
      await p.getByTestId('phase-build').click();
      await p.getByTestId('timeline-reason').fill('Walk: the client asked for a longer build');
      const stepperEnabled = await p.getByTestId('timeline-more-sprints').isEnabled();
      await p.getByTestId('timeline-more-sprints').click();
      await p.getByTestId('timeline-adjusted-badge').waitFor({ timeout: 20000 }); await p.waitForTimeout(800);
      const now = (await mcp('get_revision', { revision_id: rid })).payload, fe = now.full_estimate;
      const shown = { weeks: await txt('timeline-total-weeks'), base: await txt('timeline-base-weeks'), build: await txt('phase-weeks-build'), sprints: await txt('phase-sprints'), price: await txt('fe-price') };
      await p.screenshot({ path: OUT + '/t-adjusted.png', fullPage: true });
      const calls0 = { ...calls };
      const quoteEnabled = await p.getByTestId('ps-quote-open').isEnabled();
      await p.getByTestId('ps-quote-open').click(); await p.getByTestId('ps-quote-view').waitFor({ timeout: 10000 });
      const quote = { timeline: await txt('ps-quote-timeline'), totals: await txt('ps-quote-totals'), banner: await txt('ps-quote-banner'), rows: await p.locator('[data-testid^="ps-quote-row-"]').count() };
      await p.screenshot({ path: OUT + '/t-psquote.png', fullPage: true });
      // what was called while the view was open: only the page's standing re-reads (a watch) may appear, never a write
      const quoteCalls = Object.keys(calls).filter(k => calls[k] !== (calls0[k] || 0));
      await p.getByTestId('ps-quote-back').click(); await p.getByTestId('timeline-adjust').waitFor({ timeout: 10000 });
      await p.getByTestId('timeline-reset').click();
      await p.waitForFunction(() => !document.querySelector('[data-testid="timeline-adjusted-badge"]'), null, { timeout: 20000 }); await p.waitForTimeout(800);
      const back = (await mcp('get_revision', { revision_id: rid })).payload;
      const said = (now.full_estimate.description.find(e => e.key === 'timeline_adjusted') || {});
      console.log('TIMELINE', JSON.stringify({
        howTo: /click a phase in the bar below/.test(how), stepperEnabled,
        weeksWas: was.full_estimate.derived.total_weeks, weeksNow: fe.derived.total_weeks, sprintsNow: fe.derived.sprints,
        barShowsReturnedWeeks: shown.weeks.startsWith(fe.derived.total_weeks + ' weeks') && shown.base.includes(String(was.full_estimate.derived.total_weeks)),
        buildShown: shown.build, sprintsShown: shown.sprints,
        totalsMoved: ['staffed_hours', 'revenue', 'revenue_with_contingency', 'margin'].every(k => fe.totals[k] !== was.full_estimate.totals[k]),
        priceShownIsReturned: shown.price.replace(/[^0-9]/g, '').startsWith(String(Math.round(now.include_contingency ? fe.totals.revenue_with_contingency : fe.totals.revenue))),
        onRecord: now.timeline_adjustments.map(a => a.phase + ' ' + a.delta_weeks + '/' + a.delta_sprints + ' ' + a.reason),
        reasonInHowItWasProduced: JSON.stringify(said.working || []).includes('the client asked for a longer build'),
        psQuote: { enabled: quoteEnabled, banner: /not live yet/.test(quote.banner), showsAdjustedWeeks: quote.timeline.includes(String(fe.derived.total_weeks)), rows: quote.rows === fe.rows.length, callsMadeByTheView: quoteCalls },
        resetReturnsTheCalculatedFigures: JSON.stringify(back.full_estimate.totals) === JSON.stringify(was.full_estimate.totals) && back.timeline_adjustments.length === 0,
        notices: await p.locator('.error-notice').allTextContents() }));
      // the PS Quote button: enabled on a fresh revision; disabled, with the reason said, on a stale one and on one with a gate failing
      const quoteButton = async (state, says) => {
        await p.evaluate((s) => { window.__REV_STATE = s; }, state);
        await p.waitForFunction(([want, says]) => document.querySelector('[data-testid="ps-quote-open"]')?.disabled === want && (!says || (document.querySelector('[data-testid="ps-quote-why"]')?.textContent || '').includes(says)), [!!state, says || ''], { timeout: 15000 }).catch(() => {});
        return { enabled: await p.getByTestId('ps-quote-open').isEnabled(), why: state ? await txt('ps-quote-why') : null, title: await p.locator('.zq-btnwrap').first().getAttribute('title') };
      };
      const stale = await quoteButton({ calculation_stale: true }, 'Recalculate'), gate = await quoteButton({ calculation_stale: false, gates_failing: ['G4'] }, 'G4'), fresh = await quoteButton(null);
      console.log('PS QUOTE BUTTON', JSON.stringify({ stale, gate, fresh,
        ok: !stale.enabled && /Recalculate first/.test(stale.why) && stale.title === stale.why && !gate.enabled && /a check to complete first \(G4\)/.test(gate.why) && fresh.enabled }));
      // a change the rules refuse is said on the page and changes nothing: Build cannot go below one sprint
      await p.getByTestId('phase-build').click();
      const lessEnabled = await p.getByTestId('timeline-less-sprints').isEnabled();
      if (lessEnabled) { await p.getByTestId('timeline-less-sprints').click(); await p.waitForTimeout(2500); }
      const after = (await mcp('get_revision', { revision_id: rid })).payload;
      console.log('TIMELINE LIMIT', JSON.stringify({ lessSprintsEnabled: lessEnabled, status: await txt('timeline-status'), stillCalculated: after.timeline_adjustments.length === 0 && JSON.stringify(after.full_estimate.totals) === JSON.stringify(was.full_estimate.totals) }));
      // no reason is asked for: one more week on UAT with the reason left empty is accepted, then taken back
      await p.getByTestId('phase-uat').click(); await p.getByTestId('timeline-more-uat').click();
      await p.getByTestId('timeline-adjusted-badge').waitFor({ timeout: 20000 }); await p.waitForTimeout(800);
      const noReason = (await mcp('get_revision', { revision_id: rid })).payload;
      await p.getByTestId('timeline-reset').click();
      await p.waitForFunction(() => !document.querySelector('[data-testid="timeline-adjusted-badge"]'), null, { timeout: 20000 }); await p.waitForTimeout(800);
      console.log('TIMELINE NO REASON', JSON.stringify({ onRecord: noReason.timeline_adjustments.map(a => a.phase + ' ' + a.delta_weeks + '/' + a.delta_sprints + ' [' + (a.reason ?? '') + ']'), weeks: noReason.full_estimate.derived.total_weeks }));
    }
    // refine freely: the page's own engine must start from the governed figures, then diverge and be saved to the database
    const governed = await mcp('get_revision', { revision_id: (await p.evaluate(() => window.estimatorPath)).split('/').pop() });
    const gov = governed.payload.full_estimate.totals;
    await p.getByRole('button', { name: 'Refine freely' }).click(); await p.waitForSelector('.rf-layer .headline', { timeout: 15000 });
    const startHeadline = await p.locator('.rf-layer .headline').textContent();
    await p.screenshot({ path: OUT + '/e-refine.png' });
    // the review of 10 December 2026 (A1, A2): scope lines last, and the Rates and Rules sections no longer drawn; a rate is
    // still changed through Claude's refine_change below, and is still stored with the refinement
    const sections = await p.evaluate(() => { const order = ['rf-deal', 'rf-scope-lines'].map(id => document.querySelector('.rf-layer [data-testid="' + id + '"]')); const all = [...document.querySelectorAll('.rf-layer .fe-section')];
      return { dealBeforeScopeLines: !!order[0] && !!order[1] && !!(order[0].compareDocumentPosition(order[1]) & Node.DOCUMENT_POSITION_FOLLOWING), scopeLinesLast: !!order[1] && all[all.length - 1].contains(order[1]),
        ratesDrawn: !!document.querySelector('.rf-layer [aria-label="Principal Consultant bill rate"]') || !!document.querySelector('.rf-layer [data-testid="rf-rates"]'), rulesDrawn: !!document.querySelector('.rf-layer [data-testid="rf-rules"]'), intro: /Change anything: hours, roles, the deal and the staffing plan\./.test(document.querySelector('.rf-layer').innerText) }; });
    console.log('REFINE PAGE', JSON.stringify(sections));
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
      log.rate = JSON.stringify(await t.refine_change.execute({ ops: [{ op: 'set_rate', role: 'Principal Consultant', bill: 300 }] }).then(() => 'ok', e => 'ERR ' + e.message));
      log.rule = JSON.stringify(await t.refine_change.execute({ ops: [{ op: 'set_rule', path: 'contingencyPct.Medium', value: 0.15 }, { op: 'set_deal', include_contingency: true }, { op: 'note', text: 'Contingency raised by Claude' }] }));
      log.bad = await t.refine_change.execute({ ops: [{ op: 'set_rule', path: 'builderLadder', value: 'nonsense' }] }).then(() => 'accepted', e => 'refused: ' + e.message.slice(0, 60));
      opts.onText({ text: '**Done.** Contingency is now 15%.', delta: '' }); return { text: '**Done.** Contingency is now 15%.' }; }; });
    await p.getByRole('button', { name: 'Ask here' }).click(); await p.fill('#cx-box', 'raise contingency'); await p.keyboard.press('Enter'); await p.waitForTimeout(5000);
    await p.screenshot({ path: OUT + '/e-claude.png' });
    const finalHeadline = await p.locator('.rf-layer .headline').textContent();
    const after = await mcp('get_revision', { revision_id: governed.payload.revision_id });
    const store = await mcp('list_prototype_estimates', {});
    const doc = store.payload.estimates.find(d => d.doc_id === 'refine-' + governed.payload.revision_id);
    console.log('REFINE', JSON.stringify({ governedRevenue: gov.revenue, startHeadline, afterHeadline, finalHeadline, saveChip,
      governedUnchanged: JSON.stringify(after.payload.full_estimate.totals) === JSON.stringify(gov), governedAdjustments: after.payload.staffing_adjustments.length,
      storedInDatabase: !!doc, storedRates: doc && doc.body.overrides.rates, storedRule: doc && doc.body.overrides.params && doc.body.overrides.params.contingencyPct.Medium, storedNote: doc && doc.body.notes, storedSummary: doc && doc.body.summary }));
    console.log('CLAUDE', JSON.stringify(await p.evaluate(() => window.__toolLog)));
    // scoping material: four kinds of document are read in the page and reach Claude as text; Claude then
    // builds a whole estimate in one tool call. The stub plays the model: it checks what it was given and acts.
    {
      const os = require('os'), path = require('path');
      const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'scoping-'));
      fs.writeFileSync(path.join(dir, 'notes.txt'), 'Client wants an Agentforce pilot with two knowledge sources. MARKER-TXT');
      const pdfPage = await b.newPage(); await pdfPage.setContent('<h1>Statement of need</h1><p>Agentforce analytics and a data library over external files. MARKER-PDF</p>');
      await pdfPage.pdf({ path: path.join(dir, 'need.pdf') }); await pdfPage.close();
      await p.evaluate(() => { window.__build = {}; window.__sampleImpl = async (input, opts) => {
        const t = Object.fromEntries(opts.tools.map(x => [x.name, x])), log = window.__build, said = input.map(m => m.content).join('\n');
        log.sawTxt = said.includes('MARKER-TXT'); log.sawPdf = said.includes('MARKER-PDF'); log.sawDocx = /<attachment name="Productized[^>]*>\s*\S/.test(said); log.sawXlsx = said.includes('[sheet:');
        log.instructed = input[0].content.includes('HOW TO WORK ON AN ESTIMATE WITH THEM');
        const platforms = await t.library.execute({}); log.platforms = platforms.length;
        const lib = await t.library.execute({ platform: 'Agentforce' }); const ids = lib.items.split('\n').slice(0, 3).map(r => r.split(' | ')[0]); log.libraryRows = lib.items.split('\n').length;
        const built = await t.build_estimate.execute({ name: 'Built from documents ' + Date.now(), client: 'Walk', lines: ids.map((si_id, n) => ({ si_id, level: 2, quantity: 1, assumptions: n === 0 ? 'Assumes two knowledge sources' : undefined })).concat([{ si_id: 'SI-NOT-REAL' }]),
          custom_lines: [{ name: 'Pilot hypercare', platform: 'Agentforce', role: 'Consultant', low: 8, medium: 16, high: 24 }], settings: { complexity: 'Medium', risk: 'Low', new_logo: true, location: 'Onshore' } });
        log.built = { added: built.lines.filter(l => l.added).length, refused: built.lines.filter(l => !l.added).map(l => l.si_id), calculated: built.calculated, revenue: built.result && built.result.revenue, weeks: built.result && built.result.weeks, revision: built.revision_id };
        opts.onText({ text: 'Built.', delta: '' }); return { text: 'Built.' }; }; });
      if (!(await p.locator('.cx-panel').count())) await p.getByRole('button', { name: 'Ask here' }).click();
      await p.locator('#cx-attach').setInputFiles([path.join(dir, 'notes.txt'), path.join(dir, 'need.pdf'), path.resolve(__dirname, '../../handoff/sources/Productized_Offerings_GTM_Positioning.docx'), path.resolve(__dirname, '../../handoff/sources/estimating/Rate_Card-2026-10-16.xlsx')]);
      await p.waitForFunction(() => document.querySelectorAll('.cx-composer .cx-file').length >= 4 && !/Reading/.test(document.querySelector('.cx-composer').innerText), null, { timeout: 30000 });
      const chips = await p.locator('.cx-composer .cx-file').allTextContents();
      await p.screenshot({ path: OUT + '/e-attach.png' });
      await p.fill('#cx-box', 'Build the estimate from these'); await p.keyboard.press('Enter'); await p.waitForTimeout(7000);
      const build = await p.evaluate(() => window.__build);
      const made = build.built && build.built.revision ? await mcp('get_revision', { revision_id: build.built.revision }) : null;
      console.log('BUILD', JSON.stringify({ chips, ...build, onScreen: await p.evaluate(() => window.estimatorPath), linesInDatabase: made && made.payload.lines.length, assumptionStored: made && made.payload.lines.some(l => /two knowledge sources/.test(l.deal_assumptions || '')), headline: await p.getByTestId('fe-price').first().textContent().catch(() => null) }));
      await p.screenshot({ path: OUT + '/e-built.png' });
    }
    // other platforms, the application's own explanation, a kept conversation, and follow mode
    {
      await p.evaluate(() => { window.__more = {}; window.__sampleImpl = async (input, opts) => { const t = Object.fromEntries(opts.tools.map(x => [x.name, x])), log = window.__more;
        const cs = await t.connectors.execute({}); log.connectors = cs.map(c => c.connector + ':' + c.tools.map(x => x.tool).join('+'));
        log.schema = Object.keys((await t.connector_tool_schema.execute({ connector: 'Google Drive', tool: 'search_files' })).inputSchema.properties);
        log.drive = JSON.stringify(await t.connector_call.execute({ connector: 'Google Drive', tool: 'search_files', input: { query: 'Northwind RFP' } }));
        log.absent = await t.connector_call.execute({ connector: 'Gamma', tool: 'generate', input: {} }).then(() => 'called', e => e.message.slice(0, 40));
        const e = await t.estimate.execute({ explain: true }); log.explained = (e.how_it_was_produced || []).length; log.firstExplanation = e.how_it_was_produced && e.how_it_was_produced[0].about;
        opts.onText({ text: 'Looked.', delta: '' }); return { text: 'Looked.' }; }; });
      await p.fill('#cx-box', 'find the RFP in Drive and explain the estimate'); await p.keyboard.press('Enter'); await p.waitForTimeout(3500);
      const more = await p.evaluate(() => ({ ...window.__more, calls: window.__other }));
      const before = await p.locator('.cx-msg').count();
      const trace = await p.locator('.cx-work').last().evaluate(el => ({ summary: el.querySelector('summary').textContent, steps: [...el.querySelectorAll('li')].map(li => li.textContent) }));
      const asked = await p.evaluate(() => window.__asked);
      const controls = (await p.locator('.cx-bar button, .cx-panel header button').allTextContents()).map(x => x.trim());
      const savedTo = await p.evaluate(() => Object.keys(JSON.parse(localStorage.getItem('__fakedb') || '{}')));
      // the conversation is still there after the page is opened again, read back from the database
      await p.reload(); await p.waitForFunction(() => !!window.estimatorGo, null, { timeout: 15000 });
      await p.getByRole('button', { name: 'Ask here' }).click(); await p.waitForTimeout(900);
      const went = null;
      await p.getByRole('button', { name: 'Chats' }).click(); await p.waitForTimeout(300);
      console.log('MORE', JSON.stringify({ ...more, modelAsked: asked, trace, controls, conversationsInDatabase: savedTo.length, keptUnder: savedTo[0] && savedTo[0].split('/').slice(0, 3).join('/'), messagesBeforeReload: before, messagesAfterReload: 'see chats', chatsListed: await p.locator('.cx-chat').count() }));
      await p.getByRole('button', { name: 'Back' }).click();
    }
    // in sync: a change made in the database behind the page shows on the page without anyone navigating
    await p.locator('.rf-layer .workbar button').first().click().catch(() => {});
    await p.evaluate(() => window.estimatorGo('/')); await p.waitForTimeout(2500);
    const renamed = 'Renamed elsewhere ' + Date.now();
    const elsewhere = await fetch('http://127.0.0.1:8000/api/estimates/' + governed.payload.estimate_id, { method: 'PATCH', headers: { 'content-type': 'application/json', 'X-Dev-User': 'tester@zennify.com' }, body: JSON.stringify({ estimate_name: renamed }) });
    const arrived = await p.waitForFunction(n => document.querySelector('#root').innerText.includes(n), renamed, { timeout: 12000 }).then(() => true, () => false);
    console.log('SYNC', JSON.stringify({ changedElsewhere: elsewhere.status, shownWithoutNavigating: arrived }));
    // an upload: the real rate card workbook, through the Admin Console's own file input
    await p.evaluate(() => window.estimatorGo('/admin/estimating/rate-card')); await p.waitForTimeout(1800);
    await p.locator('input[type=file]').first().setInputFiles(require('path').resolve(__dirname, '../../handoff/sources/estimating/Rate_Card-2026-10-16.xlsx')); await p.waitForTimeout(3500);
    const draft = await mcp('api_read', { path: '/api/admin/estimating/rate-cards' });
    // every change the page made says so in the audit log: client 'artifact', beside channel 'connector' (PLAN.md §63, D5)
    const audited = ((await mcp('audit_log', { limit: 200 })).payload.events || (await mcp('audit_log', { limit: 200 })).payload.rows || []).map(e => e.detail || {}).filter(d => d.channel === 'connector');
    console.log('AUDIT', JSON.stringify({ fromTheConnector: audited.length, saidArtifact: audited.filter(d => d.client === 'artifact').length }));
    console.log('UPLOAD', JSON.stringify({ draftCreated: !!(draft.payload && draft.payload.draft), rates: draft.payload && draft.payload.draft && (draft.payload.draft.rates || []).length, staged: await p.evaluate(() => window.__staged || 0), stagedRouteRefused: await p.evaluate(() => window.__stageRefused || 0), refusedAsNotListed: await p.evaluate(() => window.__notListed || 0), notices: await p.locator('.error-notice').allTextContents() }));
    await mcp('api_request', { method: 'DELETE', path: '/api/admin/estimating/rate-cards/draft' });
  }
  console.log('tools used:', Object.entries(calls).sort((a, b) => b[1] - a[1]).map(([k, v]) => k + '×' + v).join(' '));
  console.log('page errors:', errs.slice(0, 8));
  fs.writeFileSync(OUT + '/report.json', JSON.stringify(report, null, 1));
  // the same page against a backend that does not offer the new tools: nothing that cannot work is shown
  {
    const q = await b.newPage({ viewport: { width: 1440, height: 900 } }); await q.exposeFunction('__mcp', mcp);
    await q.addInitScript(() => { window.__OLD = true; });
    if (process.env.ESTIMATOR_CONNECTOR) await q.addInitScript((n) => { window.__NAME = n; }, process.env.ESTIMATOR_CONNECTOR);
    await q.addInitScript(INIT);
    await q.goto('file://' + ARTIFACT); await q.waitForFunction(() => !!window.estimatorGo, null, { timeout: 15000 }); await q.waitForTimeout(1500);
    const home = (await q.locator('#root button:visible, #root a:visible').allTextContents()).map(x => x.trim()).filter(Boolean);
    const est = (await mcp('list_estimates', {})).payload.estimates.find(e => e.latest_revision_status === 'CALCULATED');
    await q.evaluate(pth => window.estimatorGo(pth), '/estimates/' + est.estimate_id + '/results/' + est.latest_revision_id); await q.waitForTimeout(2500);
    const results = (await q.locator('#root button:visible, .cx-bar button:visible').allTextContents()).map(x => x.trim()).filter(Boolean);
    console.log('OLD BACKEND', JSON.stringify({ analyticsShown: home.includes('Analytics'), importShown: home.some(x => /Import SDW/.test(x)), deleteShown: home.includes('Delete'), exportShown: results.includes('Export to Excel'), refineShown: results.includes('Refine freely'), askHereShown: results.includes('Ask here'), askClaudeLink: await q.locator('a[data-testid="ask-claude"]').evaluate(a => a.getAttribute('href') + (a.hasAttribute('target') ? ' target' : '')).catch(() => null), errors: await q.locator('.error-notice').count() }));
    await q.close();
  }
  console.log('screenshots and report:', OUT);
  await b.close();
})();
