/**
 * Settle the addresses HTTP cannot answer, by rendering them.
 *
 * check_reference_links.py can only ask a server, and a JavaScript-rendered
 * site answers the same for a live page and a dead one: help.salesforce.com
 * returned 200 for all 100 catalogue addresses while the product owner, in a
 * browser, was reading "not found". That is why those 100 are UNVERIFIED and
 * not DEAD — the server told us nothing, which is not the same as telling us
 * the page is gone.
 *
 * This loads each address in Chromium, lets the page resolve, and compares the
 * RENDERED TEXT against the rendered text of a deliberately nonsensical address
 * on the same host. Two pages that read the same after rendering, when one of
 * them cannot exist, are the same page: a not-found notice. No guessing about
 * which words a given vendor uses.
 *
 *   cd e2e            # so node resolves playwright from its node_modules
 *   node ../qa/links/render_check.mjs --from-csv ../build/reference_links.csv
 *   node ../qa/links/render_check.mjs --host help.salesforce.com --from-csv ../build/reference_links.csv
 *
 * Reads the UNVERIFIED rows of the report (the ones worth rendering) and writes
 * <report>_rendered.csv beside it. Writes nothing back to any source.
 */
import { readFileSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';

// Playwright lives in e2e/node_modules, and an ES module resolves imports from
// its OWN directory rather than the working one — so a bare import fails however
// you cd. Resolve it from where the command was run instead, which is what
// "run this from e2e/" then actually means.
let chromium;
try {
  chromium = createRequire(process.cwd() + '/x.js')('@playwright/test').chromium;
} catch {
  console.error('Could not load @playwright/test.\n' +
    'Run this from a directory that has it installed:\n' +
    '  cd e2e && npm ci && npx playwright install chromium\n' +
    '  node ../qa/links/render_check.mjs --from-csv ../build/reference_links.csv');
  process.exit(2);
}

const argv = process.argv.slice(2);
const arg = (name, dflt) => {
  const i = argv.indexOf(`--${name}`);
  return i >= 0 && argv[i + 1] ? argv[i + 1] : dflt;
};
const fromCsv = arg('from-csv', '../build/reference_links.csv');
const onlyHost = arg('host', null);
const timeout = Number(arg('timeout', 30000));
const limit = Number(arg('limit', 0));
const out = arg('out', fromCsv.replace(/\.csv$/, '_rendered.csv'));

/** Minimal CSV reader — our own report, whose fields may contain commas in quotes. */
function readCsv(path) {
  const text = readFileSync(path, 'utf8');
  const rows = [];
  let field = '', row = [], inQuotes = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (inQuotes) {
      if (c === '"' && text[i + 1] === '"') { field += '"'; i++; }
      else if (c === '"') inQuotes = false;
      else field += c;
    } else if (c === '"') inQuotes = true;
    else if (c === ',') { row.push(field); field = ''; }
    else if (c === '\n') { row.push(field); rows.push(row); row = []; field = ''; }
    else if (c !== '\r') field += c;
  }
  if (field || row.length) { row.push(field); rows.push(row); }
  const head = rows.shift();
  return rows.filter(r => r.length === head.length)
             .map(r => Object.fromEntries(head.map((h, i) => [h, r[i]])));
}

/** The same address with a target that cannot exist. Mirrors control_url() in the Python. */
function controlUrl(raw) {
  const u = new URL(raw);
  const keys = [...u.searchParams.keys()];
  if (keys.length) {
    u.searchParams.set(keys[0], 'zz.claude_control_not_a_real_target.htm');
    return u.toString();
  }
  u.pathname = u.pathname.replace(/\/$/, '') + '/zz-claude-control-not-a-real-page';
  return u.toString();
}

const norm = (s) => (s || '').replace(/\s+/g, ' ').trim().toLowerCase();

/** How much of the shorter text appears in the longer, by 8-word shingles. */
function similarity(a, b) {
  if (!a || !b) return 0;
  const shingle = (t) => {
    const w = t.split(' ');
    const out = new Set();
    for (let i = 0; i + 8 <= w.length; i++) out.add(w.slice(i, i + 8).join(' '));
    return out;
  };
  const A = shingle(a), B = shingle(b);
  if (!A.size || !B.size) return a === b ? 1 : 0;
  let shared = 0;
  for (const s of A) if (B.has(s)) shared++;
  return shared / Math.min(A.size, B.size);
}

async function render(page, url) {
  try {
    await page.goto(url, { waitUntil: 'networkidle', timeout });
  } catch {
    try { await page.goto(url, { waitUntil: 'domcontentloaded', timeout }); }
    catch (e) { return { error: String(e).split('\n')[0].slice(0, 90) }; }
  }
  await page.waitForTimeout(1500);          // let a late client-side render land
  const title = await page.title().catch(() => '');
  const text = await page.evaluate(() => document.body ? document.body.innerText : '').catch(() => '');
  return { title, text: norm(text) };
}

const rows = readCsv(fromCsv);
let targets = rows.filter(r => r.verdict === 'UNVERIFIED' && /^https?:\/\//.test(r.url));
if (onlyHost) targets = targets.filter(r => new URL(r.url).hostname === onlyHost);
if (limit) targets = targets.slice(0, limit);
if (!targets.length) { console.error('nothing to render — no UNVERIFIED rows matched'); process.exit(2); }

const byHost = new Map();
for (const r of targets) {
  const h = new URL(r.url).hostname;
  if (!byHost.has(h)) byHost.set(h, []);
  byHost.get(h).push(r);
}

console.log(`${targets.length} addresses across ${byHost.size} hosts, rendered in a real browser`);
console.log('comparing each against a nonsense address on the same host\n');

// PLAYWRIGHT_BROWSERS_PATH may hold a Chromium this Playwright build does not
// recognise by revision (a preinstalled image, a pinned version). Falling back
// to the binary that is plainly there beats telling someone to reinstall one.
const browserPath = arg('browser', process.env.PLAYWRIGHT_CHROMIUM ||
  (process.env.PLAYWRIGHT_BROWSERS_PATH ? `${process.env.PLAYWRIGHT_BROWSERS_PATH}/chromium` : ''));
let browser;
try {
  browser = await chromium.launch();
} catch (e) {
  if (!browserPath) throw e;
  console.log(`launching the browser at ${browserPath}\n`);
  browser = await chromium.launch({ executablePath: browserPath });
}
const results = [];
for (const [host, list] of byHost) {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  const page = await ctx.newPage();

  // TWO controls, because one is not enough to know whether the instrument
  // works. The NEGATIVE control is an address that cannot exist: what this
  // host's not-found page reads like. The POSITIVE control is the host's own
  // front page: something that certainly does exist.
  //
  // If those two read the SAME, the browser is not seeing content at all — a
  // cookie wall, a region chooser, a bot challenge, a login page — and every
  // verdict on this host would be "identical to not-found" regardless of truth.
  // A run that returns 100 dead and 0 live is exactly that shape, and saying so
  // is worth more than a confident list of addresses to rewrite.
  const control = await render(page, controlUrl(list[0].url));
  const positive = await render(page, new URL(list[0].url).origin);
  let blind = false;
  if (control.error) {
    console.log(`  ${host}: the not-found control could not be rendered (${control.error}) — UNVERIFIED`);
  } else if (positive.error || !positive.text) {
    blind = true;
    console.log(`  ${host}: the host's own front page could not be rendered — cannot tell a dead page from a wall`);
  } else {
    const calib = similarity(positive.text, control.text);
    console.log(`  ${host}: not-found control "${(control.title || '').slice(0, 60)}"`);
    console.log(`  ${host}: front page      "${(positive.title || '').slice(0, 60)}"`);
    console.log(`  ${host}: they differ by  ${(1 - calib).toFixed(2)}  (1.00 = completely different, 0.00 = same page)`);
    if (calib >= 0.9) {
      blind = true;
      console.log(`  ${host}: THE INSTRUMENT IS BLIND HERE — a page that certainly exists reads the same`);
      console.log(`  ${host}: as one that cannot. Every address on this host is UNVERIFIED, not dead.`);
    }
    console.log('');
  }

  for (const r of list) {
    const got = await render(page, r.url);
    let verdict, note = '';
    if (got.error) { verdict = 'UNVERIFIED'; note = got.error; }
    else if (blind) {
      verdict = 'UNVERIFIED';
      note = 'the host renders the same for a page that exists and one that cannot';
    }
    else if (control.error || !control.text) { verdict = 'UNVERIFIED'; note = 'no control to compare against'; }
    else {
      const sim = similarity(got.text, control.text);
      verdict = sim >= 0.9 ? 'DEAD' : 'LIVE';
      note = `similarity to a page that cannot exist: ${sim.toFixed(2)}`;
    }
    results.push({ url: r.url, verdict, title: got.title || '', note, rows: r.catalogue_rows,
                   snippet: (got.text || '').slice(0, 160) });
    console.log(`  ${verdict.padEnd(10)} ${String(r.catalogue_rows).padStart(5)} rows  ${r.url}`);
  }
  await ctx.close();
}
await browser.close();

const esc = (v) => `"${String(v).replace(/"/g, '""')}"`;
writeFileSync(out, ['url,verdict,page_title,catalogue_rows,note,rendered_text_start',
  ...results.map(r => [r.url, r.verdict, r.title, r.rows, r.note, r.snippet].map(esc).join(','))].join('\n') + '\n');

const dead = results.filter(r => r.verdict === 'DEAD');
const live = results.filter(r => r.verdict === 'LIVE');
const unk = results.filter(r => r.verdict === 'UNVERIFIED');
const sum = (a) => a.reduce((n, r) => n + Number(r.rows || 0), 0);
console.log(`\nLIVE       : ${String(live.length).padStart(4)} addresses  ${String(sum(live)).padStart(6)} catalogue rows`);
console.log(`DEAD       : ${String(dead.length).padStart(4)} addresses  ${String(sum(dead)).padStart(6)} catalogue rows`);
console.log(`unverified : ${String(unk.length).padStart(4)} addresses  ${String(sum(unk)).padStart(6)} catalogue rows`);
console.log(`\nreport: ${out}`);
