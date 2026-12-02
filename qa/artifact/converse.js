// A real conversation with the artifact's Claude panel, with a real model in the loop.
//
// walk.js plays the model with a script, which proves the plumbing. This runs the same page against the
// same local backend, but hands every turn to whoever is driving, through files in a folder:
//
//   user-1.json     {"text": "...", "files": ["/path/a.pdf"]}   what the person types and attaches
//   request-N.json  written by this script: the turns and tools the page sent to the model
//   reply-N.json    {"tool_calls": [{"name": "...", "input": {...}}]}  or  {"text": "the answer"}
//   results-N.json  written by this script: what each tool returned
//   shot-K.png      the page after the answer to user-K
//
// A person, or a model reading request-N and writing reply-N, takes the model's part. The page's own
// instructions and tools are what is under test, so they are used exactly as published.
//   ESTIMATOR_TOKEN=<token> node qa/artifact/converse.js <artifact.html> <folder>
const { chromium } = require('playwright'); const fs = require('fs'); const path = require('path');
const TOKEN = String(process.env.ESTIMATOR_TOKEN || '').trim(), ARTIFACT = process.argv[2], DIR = process.argv[3];
fs.mkdirSync(DIR, { recursive: true });
const wait = async (file) => { for (;;) { if (fs.existsSync(file)) { await new Promise(r => setTimeout(r, 150)); return JSON.parse(fs.readFileSync(file, 'utf8')); } await new Promise(r => setTimeout(r, 400)); } };
let rpcId = 0;
async function mcp(tool, args) {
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
  const b = await chromium.launch(); const p = await b.newPage({ viewport: { width: 1500, height: 950 } });
  p.on('pageerror', e => fs.appendFileSync(path.join(DIR, 'page-errors.txt'), String(e) + '\n'));
  await p.exposeFunction('__mcp', mcp);
  let n = 0;
  await p.exposeFunction('__model', async (request) => { n += 1; fs.writeFileSync(path.join(DIR, `request-${n}.json`), JSON.stringify(request, null, 1)); return [n, await wait(path.join(DIR, `reply-${n}.json`))]; });
  await p.exposeFunction('__results', (k, results) => fs.writeFileSync(path.join(DIR, `results-${k}.json`), JSON.stringify(results, null, 1)));
  await p.addInitScript(() => {
    const call = async (s, t, a) => { const r = await window.__mcp(t, a); if (r.error) throw r.error; return { payload: r.payload }; };
    const mcp = { callTool: call, invalidate: async () => {}, listTools: async () => ({ servers: [], fileArgs: false }),
      watchTool: (s, t, a, h) => { const once = () => call(s, t, a).then(r => h({ type: 'data', result: r }), e => h({ type: 'error', error: e })); once(); const id = setInterval(once, 5000); return () => clearInterval(id); } };
    // the page's sample(): rounds of tool use, then text, exactly as the Claude app runs them
    const sample = Object.assign(async (input, opts) => {
      const tools = opts.tools || [], rounds = [];
      for (let round = 0; round < 8; round++) {
        const [k, reply] = await window.__model({ modelTier: opts.modelTier, input, tools: tools.map(t => ({ name: t.name, description: t.description, inputSchema: t.inputSchema })), tool_rounds_so_far: rounds });
        if (reply.text != null) { opts.onText && opts.onText({ text: reply.text, delta: reply.text }); return { text: reply.text, truncated: false, modelTierApplied: opts.modelTier === 'inherit' ? 'default' : opts.modelTier }; }
        const results = [];
        for (const c of reply.tool_calls || []) { const t = tools.find(x => x.name === c.name);
          try { results.push({ name: c.name, input: c.input, result: t ? await t.execute(c.input || {}, { signal: new AbortController().signal }) : 'Error: no such tool' }); }
          catch (e) { results.push({ name: c.name, input: c.input, result: 'Error: ' + (e && e.message || e) }); } }
        rounds.push(results); await window.__results(k, results);
      }
      return { text: '(too many tool rounds)', truncated: true, modelTierApplied: 'default' };
    }, { limits: async () => ({ tools: { maxCount: 32 }, images: { maxCount: 4, maxInputBytes: 2e7, mediaTypes: ['image/png', 'image/jpeg'] }, modelTiers: ['default', 'complex', 'quick', 'inherit'] }) });
    window.claude = { use: async name => name === 'mcp' ? mcp : name === 'sample' ? sample : name === 'downloads' ? { save: async () => ({ status: 'saved' }) } : null };
  });
  await p.goto('file://' + ARTIFACT); await p.waitForFunction(() => !!window.estimatorGo, null, { timeout: 15000 });
  await p.getByRole('button', { name: 'Ask Claude' }).click();
  for (let k = 1; ; k++) {
    const user = await wait(path.join(DIR, `user-${k}.json`));
    if (user.end) break;
    if (user.files && user.files.length) { await p.locator('#cx-attach').setInputFiles(user.files);
      await p.waitForFunction((count) => document.querySelectorAll('.cx-composer .cx-file').length >= count && !/Reading/.test(document.querySelector('.cx-composer').innerText), user.files.length, { timeout: 30000 }); }
    await p.fill('#cx-box', user.text); await p.keyboard.press('Enter');
    await p.waitForFunction(() => !!document.querySelector('.cx-composer button[type=submit]') && document.querySelectorAll('.cx-msg.assistant').length > 0 && !document.querySelector('.cx-thinking'), null, { timeout: 0 });
    await p.waitForTimeout(1500);
    await p.screenshot({ path: path.join(DIR, `shot-${k}.png`) });
    fs.writeFileSync(path.join(DIR, `done-${k}.json`), JSON.stringify({ path: await p.evaluate(() => window.estimatorPath), chat: await p.locator('.cx-msg').allTextContents() }, null, 1));
  }
  await b.close();
})();
