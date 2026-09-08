// The browser half of the round trip, in a real browser: register a client the
// way Claude does, open /oauth/authorize as a signed-in person, screenshot the
// consent page, press Allow, and report where the browser was sent.
import { chromium } from '../../e2e/node_modules/playwright/index.mjs';
import { createHmac } from 'node:crypto';

const BASE = process.env.ESTIMATOR_QA_BASE ?? 'http://127.0.0.1:8765';
const SECRET = process.env.ESTIMATOR_SESSION_SECRET ?? 'qa-live-secret-0908';
const OUT = process.argv[2];

// mint a session exactly as app/session.py does (payload.signature, HMAC-SHA256)
const b64 = (b) => Buffer.from(b).toString('base64url');
const payload = b64(JSON.stringify({ email: 'qa@zennify.com', exp: Math.floor(Date.now()/1000) + 3600 }));
const cookie = `${payload}.${b64(createHmac('sha256', SECRET).update(payload).digest())}`;

const reg = await (await fetch(`${BASE}/oauth/register`, { method: 'POST', headers: { 'content-type': 'application/json' },
  body: JSON.stringify({ client_name: 'Claude', redirect_uris: ['https://claude.ai/api/mcp/auth_callback'] }) })).json();

const params = new URLSearchParams({ response_type: 'code', client_id: reg.client_id,
  redirect_uri: 'https://claude.ai/api/mcp/auth_callback', code_challenge: 'E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM',
  code_challenge_method: 'S256', state: 'qa-state-1', resource: `${BASE}/mcp` });

const browser = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
const ctx = await browser.newContext({ viewport: { width: 900, height: 640 } });
await ctx.addCookies([{ name: 'estimator_session', value: cookie, url: BASE }]);
const page = await ctx.newPage();
// claude.ai never resolves here; capture the redirect instead of following it
await page.route('https://claude.ai/**', (route) => route.fulfill({ status: 200, body: 'captured' }));
let landed = null;
page.on('request', (r) => { if (r.url().startsWith('https://claude.ai/')) landed = r.url(); });

await page.goto(`${BASE}/oauth/authorize?${params}`);
const heading = await page.locator('h1').textContent();
const body = await page.locator('main').innerText();
await page.screenshot({ path: `${OUT}/consent.png` });
await page.getByRole('button', { name: 'Allow' }).click();
await page.waitForURL('https://claude.ai/**');
await browser.close();

const u = new URL(landed);
console.log(JSON.stringify({ heading, names_client: body.includes('Claude'), names_person: body.includes('qa@zennify.com'),
  redirected_to: `${u.origin}${u.pathname}`, state_round_tripped: u.searchParams.get('state') === 'qa-state-1',
  code_present: !!u.searchParams.get('code') }, null, 1));
