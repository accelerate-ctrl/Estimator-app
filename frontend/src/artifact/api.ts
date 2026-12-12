/** The API client of the artifact build: the same `api` the screens already
 * call, answered through the connector instead of over HTTP.
 *
 * A page published as a Claude artifact cannot fetch this application: its
 * network is closed. What it can do is call the viewer's "Estimator app"
 * connector, and every tool of that connector is one API route
 * (backend/app/mcp/tools.py). So a request is matched back to its tool by method
 * and path, its path parameters, query and body become the tool's arguments, and
 * the tool's payload is the route's own JSON. Roles, audit and every database
 * rule apply unchanged, because the connector dispatches the same route.
 *
 * A route the connector does not offer is refused here with the reason, in the
 * shape the screens already show ({code, rule}). Nothing is imitated.
 */
import { TOOLS, type ConnectorTool } from "./tools";

/** The connector's display name differs between Claude accounts (whoever added it named it). The page is
 * declared for each name in NAMES and uses the first one that answers; SERVER is that name from then on. */
export const NAMES: string[] = String((import.meta as any).env?.VITE_ESTIMATOR_CONNECTORS ?? "Estimator app,Estimator MCP")
  .split(",").map((x) => x.trim()).filter(Boolean);
export let SERVER = NAMES[0];

/** Find the Estimator among the names this page is declared for. The ones Claude lists for this viewer are
 * tried first; the first that answers whoami is used. When none answers, the most telling refusal is thrown
 * (a connector that is there but needs attention, before one that is simply not in this account). */
export async function findServer(): Promise<string> {
  let order = NAMES.slice();
  try {
    const listed = await mcp.listTools();
    const here = new Set((listed?.servers ?? []).map((x: any) => String(x.server)));
    order = [...NAMES.filter((n) => here.has(n)), ...NAMES.filter((n) => !here.has(n))];
  } catch { /* no list: try each name */ }
  const absent = new Set(["server_not_connected", "not_in_manifest"]);
  let telling: any = null, last: any = null;
  for (const name of order) {
    try { await call(name, "whoami", {}); SERVER = name; PAGE.__estimatorServer = name; return name; }
    catch (e: any) { last = e; if (!telling && !absent.has(e?.code)) { telling = e; SERVER = name; } }
  }
  throw telling ?? last ?? new Error("No Estimator connector answered.");
}
const READ_CACHE = { staleTime: 4000, gcTime: 300000 };
const POLL_MS = 30000;

function describe(status: number, detail: any): string {
  if (detail?.rule) return detail.rule;
  if (Array.isArray(detail)) {
    const parts = detail.map((e: any) => {
      const loc = (e?.loc ?? []).filter((x: any) => !["body", "query", "path"].includes(x)).join(".");
      return `${loc || "request"}: ${e?.msg ?? "invalid"}`;
    });
    if (parts.length) return parts.join("; ");
  }
  if (typeof detail === "string" && detail.trim()) return detail;
  return detail?.code || `Request failed (${status})`;
}

export class ApiError extends Error {
  code: string;
  status: number;
  detail: any;
  constructor(status: number, detail: any) {
    super(describe(status, detail));
    this.status = status;
    this.code = detail?.code || (Array.isArray(detail) ? "VALIDATION" : "ERROR");
    this.detail = detail;
  }
}

// the development identity stub belongs to the HTTP client; here identity is the connector's
export function devUser(): string | null { return null; }
export function setDevUser(_email: string | null) { /* no stub in the artifact */ }

let mcp: any = null;
// The handle and the name are also kept on the page itself, so that code which reaches this module by
// another route still finds the connector the gate connected.
const PAGE: any = globalThis as any;
export function setMcp(m: any) { mcp = m; PAGE.__estimatorMcp = m; }
function held(): boolean {
  if (!mcp && PAGE.__estimatorMcp) { mcp = PAGE.__estimatorMcp; if (PAGE.__estimatorServer) SERVER = PAGE.__estimatorServer; }
  return !!mcp;
}
/** The connector bridge itself, for the Claude panel's use of the person's other connectors. */
export function getMcp(): any { return mcp; }

/** What a tool answered, as data. The platform gives it as `payload`; where a view gives only the tool's
 * raw result, the same data is read from its structured content or its JSON text. */
export function payloadOf(res: any): any {
  if (res == null) return res;
  if (res.payload !== undefined) return res.payload;
  const raw = res.result ?? res;
  if (raw?.structuredContent !== undefined) return raw.structuredContent;
  const text = raw?.content?.find?.((c: any) => c?.type === "text")?.text;
  if (typeof text === "string") { try { return JSON.parse(text); } catch { return text; } }
  return undefined;
}
async function call(server: string, name: string, args: any, opts?: any): Promise<any> {
  const res = await mcp.callTool(server, name, args, opts);
  if (res && typeof res === "object" && res.payload === undefined) { try { res.payload = payloadOf(res); } catch { return { ...res, payload: payloadOf(res) }; } }
  return res;
}
/** When this page last wrote to the Estimator: follow mode tells its own changes from someone else's by it. */
let lastWrite = 0;
export function lastLocalWrite(): number { return lastWrite; }

/* ---------------------------------------------------------------- matching */

const COMPILED = TOOLS.map((t) => ({ tool: t, segs: t.path.split("/") }));

/** The named tools the connector lists for this person, once known. The connector lists a short set (what
 * building an estimate takes) and answers everything else through its pass-through; which names it lists is
 * the connector's to say and changes without this page being rebuilt. A request whose named tool is not
 * listed is sent by the pass-through, which serves every route. null: not known, every name is tried. */
let available: Set<string> | null = null;

/** Ask the connector which tools it lists for this person. Called once the person has allowed the connector
 * (before that the app lists the page's own declaration, which says nothing about the connector). */
export async function learnTools(): Promise<void> {
  try {
    const listed = await mcp.listTools();
    const mine = (listed?.servers ?? []).find((x: any) => String(x.server) === SERVER);
    const names: string[] = (mine?.tools ?? []).map((t: any) => String(t?.name ?? "")).filter(Boolean);
    // a list that names the pass-through is the connector's real one; anything less is not relied on
    available = names.includes("api_read") && names.includes("api_request") ? new Set(names) : null;
  } catch { available = null; }
}
const usable = (name: string) => available === null || available.has(name);
/** Whether the connector lists this tool for the person. False while the list is not known: a tool is offered
 * on the page only once the connector has said it has it. */
export const connectorHas = (name: string): boolean => available !== null && available.has(name);
/** One named tool of the connector, called as a write: for a tool with no route of the application's behind it
 * on this page. Never called for a tool the connector does not list. */
export async function connectorCall(name: string, args: Record<string, any>): Promise<any> {
  if (!connectorHas(name)) throw new ApiError(503, { code: "TOOL_NOT_LISTED", rule: `The Estimator connector does not offer ${name} yet.` });
  quietUntil = Date.now() + 60000; lastWrite = Date.now();
  try {
    const res = await call(SERVER, name, args, { cache: false });
    try { await mcp.invalidate(SERVER); } catch { /* nothing cached */ }
    return res.payload;
  } catch (e) { throw toApiError(e); } finally { quietUntil = Date.now() + 1500; }
}
/** Refusals that mean the app would not call the tool at all: it is not one the connector lists. */
const NOT_LISTED = new Set(["not_in_manifest", "blocked_by_policy", "server_not_found"]);

function match(method: string, pathname: string, keys: string[]): { tool: ConnectorTool; params: Record<string, string> } | null {
  const segs = pathname.split("/");
  let best: { tool: ConnectorTool; params: Record<string, string>; score: number } | null = null;
  for (const { tool, segs: want } of COMPILED) {
    if (tool.method !== method || want.length !== segs.length || !usable(tool.name)) continue;
    const params: Record<string, string> = {};
    let literal = 0, ok = true;
    for (let i = 0; i < want.length; i++) {
      const w = want[i];
      if (w.startsWith("{")) params[w.slice(1, -1)] = decodeURIComponent(segs[i]);
      else if (w === segs[i]) literal++;
      else { ok = false; break; }
    }
    if (!ok) continue;
    const fits = keys.every((k) => k in tool.props);
    const complete = tool.required.every((k) => k in params || keys.includes(k));
    const score = literal * 4 + (fits ? 2 : 0) + (complete ? 1 : 0);
    if (!best || score > best.score) best = { tool, params, score };
  }
  return best;
}

function coerce(tool: ConnectorTool, query: Record<string, string>): Record<string, any> {
  const out: Record<string, any> = {};
  for (const [k, v] of Object.entries(query)) {
    const kind = tool.props[k];
    if (kind === "integer" || kind === "number") out[k] = Number(v);
    else if (kind === "boolean") out[k] = v === "true" || v === "1";
    else out[k] = v;
  }
  return out;
}

/* ------------------------------------------------------------------ errors */

const COPY: Record<string, [number, string]> = {
  needs_reauth: [401, "Reconnect the Estimator app connector in claude.ai Settings → Connectors, then reload this page."],
  server_not_connected: [401, `Add the Estimator connector in claude.ai Settings → Connectors (this page looks for one named ${NAMES.join(" or ")}), then reload this page.`],
  selection_required: [401, "Choose which Estimator app connector this page uses when Claude asks, then try again."],
  not_in_manifest: [403, "This page is not allowed to use the Estimator app connector for you. Allow it when Claude asks, then try again."],
  consent_required: [403, "This page is not allowed to use the Estimator app connector for you. Allow it when Claude asks, then try again."],
  approval_required: [403, "Claude asked for your approval of this change and did not get it. Do it again and choose Allow; \"Always allow\" for the Estimator connector stops it asking each time."],
  blocked_by_policy: [403, "Your organisation's policy blocks this action."],
  server_unavailable: [503, "The Estimator service did not answer. It may be starting up; try again in a moment."],
  rate_limited: [429, "Too many requests. Wait a few seconds and try again."],
};

export function toApiError(e: any): ApiError {
  if (e instanceof ApiError) return e;
  if (e?.code === "tool_error") {
    const text = e?.result?.content?.[0]?.text ?? e?.message ?? "";
    try {
      const j = JSON.parse(text);
      if (j && j.refused !== undefined) return new ApiError(Number(j.status) || 400, j.refused);
      if (j && j.error) return new ApiError(422, { code: "VALIDATION", rule: `${j.error}${j.missing ? `: ${j.missing.join(", ")}` : ""}` });
    } catch { /* not JSON: the text is the message */ }
    return new ApiError(400, { code: "REFUSED", rule: String(text).slice(0, 400) || "The Estimator refused this request." });
  }
  const known = COPY[e?.code];
  if (known) return new ApiError(known[0], { code: String(e.code).toUpperCase(), rule: known[1] });
  return new ApiError(502, { code: "CONNECTOR", rule: `The request did not reach the Estimator${e?.message ? `: ${String(e.message).slice(0, 200)}` : "."} This page looks for a connector named ${NAMES.join(" or ")}.` });
}

function unavailable(what: string): ApiError {
  return new ApiError(501, {
    code: "NOT_IN_CONNECTOR",
    rule: `${what} is not available here yet. It needs the Estimator's connector to offer its api_read and api_request tools, which this environment's backend does not do yet (PLAN.md §57), or which Claude has not picked up: after a deployment, disconnect and reconnect the Estimator app connector in Claude. It is not a problem with your account or your roles.`,
  });
}

/* -------------------------------------------------------------------- sync */

/** Kept in step with the database: everything the screen in front of the person
 * has read. Each read is also watched through the connector, re-read every
 * POLL_MS while the page is visible and after every write. When a watched answer
 * differs from what the screens last saw, every loader re-reads
 * (components/common.tsx, useLoad listens for "estimator:refresh").
 *
 * This is reading again, not being told: the database cannot push to a page in
 * the Claude app. A change made elsewhere shows within POLL_MS, sooner on
 * "Refresh", at once after the page's own writes. */
const MAX_WATCHES = 16;
const watches = new Map<string, { off: () => void; last: string }>();
let refreshTimer: number | undefined;

export type SyncState = { at: number | null; error: string | null };
let sync: SyncState = { at: null, error: null };
const listeners = new Set<(s: SyncState) => void>();
export function onSync(fn: (s: SyncState) => void): () => void { listeners.add(fn); fn(sync); return () => { listeners.delete(fn); }; }
function setSync(next: SyncState) { sync = next; listeners.forEach((f) => f(sync)); }

/** A screen that is in the middle of saving re-reads for itself when it is
 * done; a re-read from here in between would show half of its work. So the
 * signal waits until the writes have been quiet for a moment. */
let quietUntil = 0;
export function refreshScreens() {
  window.clearTimeout(refreshTimer);
  refreshTimer = window.setTimeout(() => window.dispatchEvent(new Event("estimator:refresh")),
    Math.max(150, quietUntil - Date.now()));
}

/** Forget what the previous screen was watching. Called on every route change. */
export function resetWatches() {
  watches.forEach((w) => w.off());
  watches.clear();
}

function stable(v: any): string {
  return JSON.stringify(v, (_k, x) => (x && typeof x === "object" && !Array.isArray(x)
    ? Object.fromEntries(Object.keys(x).sort().map((k) => [k, x[k]])) : x));
}

function track(name: string, args: Record<string, any>, payload: any) {
  if (!mcp?.watchTool || payload?.file) return;          // a file is fetched once, never watched
  const key = name + stable(args);
  const json = JSON.stringify(payload);
  const seen = watches.get(key);
  if (seen) { seen.last = json; return; }
  if (watches.size >= MAX_WATCHES) { const first = watches.keys().next().value as string; watches.get(first)?.off(); watches.delete(first); }
  const entry = { last: json, off: () => {} };
  watches.set(key, entry);
  entry.off = mcp.watchTool(SERVER, name, args, (ev: any) => {
    if (ev.type === "error") { setSync({ at: sync.at, error: toApiError(ev.error).message }); return; }
    setSync({ at: ev.result?.cache?.storedAt ?? Date.now(), error: null });
    const now = JSON.stringify(payloadOf(ev.result));
    if (now !== entry.last) { entry.last = now; refreshScreens(); }
  }, { cache: READ_CACHE, refetchInterval: POLL_MS });
}

/** Re-read everything now (the "Refresh" control). */
export async function refreshNow() {
  try { await mcp?.invalidate?.(SERVER); } catch { /* nothing cached */ }
  refreshScreens();
}

/** A read, tried again once when the platform says a retry may succeed (the service waking from
 * idle, a brief network fault). Only reads: a write that failed this way may still have happened. */
async function readOnce(name: string, args: Record<string, any>): Promise<any> {
  try { return await call(SERVER, name, args, { cache: READ_CACHE }); }
  catch (e: any) {
    if (!e?.retryable) throw e;
    await new Promise((r) => window.setTimeout(r, Math.min(e.retryAfterMs ?? 0, 8000) + 600 + Math.random() * 600));
    return call(SERVER, name, args, { cache: READ_CACHE });
  }
}

/** What the connected Estimator can serve. The artifact shows only what works: where the backend
 * does not offer the pass-through or the refinement store yet, the controls that need them are
 * not drawn (main.tsx). A fault that may pass is not taken for absence. */
export type Reach = { passthrough: boolean; store: boolean };
export async function probe(): Promise<Reach> {
  const reach: Reach = { passthrough: true, store: true };
  try { await call(SERVER, "api_read", { path: "/api/me" }, { cache: false }); passthroughWorked = true; }
  catch (e: any) { if (!e?.retryable) { reach.passthrough = false; passthroughMissing = true; } }
  // the refinement store, asked for the way a screen asks: by its route, through whichever tool serves it
  try { await request("GET", "/api/prototype/estimates"); }
  catch (e: any) { if (!(e instanceof ApiError) || (e.status < 500 && e.status !== 429)) reach.store = false; }
  return reach;
}

/* ----------------------------------------------------------------- request */

/** Who the person is, as the connector first said. It does not change while the page is open, so a later
 * failure to read it again is answered with it: the screens then report their own failures, and the
 * application does not take a passing fault for a person who is not signed in. */
let knownMe: any = null;

/** Every change this page makes says it came from the page (`client: "artifact"`), so the audit log can tell a
 * save here from a change made in a Claude chat; both arrive through the connector (PLAN.md §63, D5). It is a label
 * and nothing else. Set once a backend has refused the argument: an older one, which is then not sent it again. */
let clientUnknown = false;

/** Set once a backend has refused `detail`: it is an older one, whose answer is the full record anyway. */
let detailUnknown = false;

async function request(method: string, path: string, body?: any, form?: FormData) {
  if (!held()) throw new ApiError(503, { code: "NO_CONNECTOR", rule: `The Estimator connector (${NAMES.join(" or ")}) is not available in this view.` });
  const url = new URL(path, "http://estimator.invalid");
  if (form) return passthrough(method, url, undefined, form);
  const query: Record<string, string> = {};
  url.searchParams.forEach((v, k) => { query[k] = v; });
  const fields = body && typeof body === "object" && !Array.isArray(body) ? body : {};
  const hit = match(method, url.pathname, [...Object.keys(query), ...Object.keys(fields)]);
  // A route with no named tool goes through the connector's pass-through, which serves any route.
  if (!hit) return passthrough(method, url, body);
  const { tool, params } = hit;
  const args: Record<string, any> = { ...coerce(tool, query), ...fields, ...params };
  for (const k of Object.keys(args)) if (args[k] === undefined) delete args[k];
  // the screens are drawn from the whole record; a tool that can answer in summary is asked for it in full
  const asked = !!tool.full && !detailUnknown;
  if (asked) args.detail = "full";
  try {
    if (!tool.writes) {
      const res = await readOnce(tool.name, args);
      setSync({ at: res?.cache?.storedAt ?? Date.now(), error: null });
      if (tool.method === "GET") track(tool.name, args, res.payload);
      if (url.pathname === "/api/me" && res.payload && typeof res.payload === "object") knownMe = res.payload;
      return res.payload;
    }
    quietUntil = Date.now() + 60000; lastWrite = Date.now();
    if (!clientUnknown) args.client = "artifact";
    try {
      const res = await call(SERVER, tool.name, args, { cache: false });
      try { await mcp.invalidate(SERVER); } catch { /* nothing cached */ }
      return res.payload;
    } finally {
      quietUntil = Date.now() + 1500;
    }
  } catch (e: any) {
    // The app refused to call this tool at all: the connector does not list it (its list is short, and may have
    // changed since this page learnt it). Nothing reached the Estimator, so the same request is sent once more,
    // now without that name, which routes it to another tool or to the pass-through.
    if (NOT_LISTED.has(e?.code) && !passthroughMissing && usable(tool.name) && (available === null || available.has("api_request"))) {
      available = new Set(available ?? TOOLS.map((t) => t.name).concat(["api_read", "api_request"]));
      available.delete(tool.name);
      return request(method, path, body, form);
    }
    const err = toApiError(e);
    // a backend from before `detail` refuses the argument as one it does not know, and has done nothing:
    // the request is sent as it always was, and `detail` is not sent again
    if (method === "GET" && url.pathname === "/api/me" && knownMe) return knownMe;
    if (asked && err.status === 422 && /detail/i.test(JSON.stringify(err.detail ?? err.message))) { detailUnknown = true; return request(method, path, body, form); }
    // the same for `client` on a write: refused as an unknown argument, nothing was changed, and it is sent again without it
    if (tool.writes && !clientUnknown && err.status === 422 && /\bclient\b/i.test(JSON.stringify(err.detail ?? err.message))) { clientUnknown = true; return request(method, path, body, form); }
    throw err;
  }
}

/* ------------------------------------------------------------- pass-through */

/** Any route of the application, through the connector's `api_request` tool
 * (backend/app/mcp/passthrough.py). The named tools cover part of the API; this
 * covers the rest, so every screen works here as it does in the web build. */
let passthroughMissing = false;
let passthroughWorked = false;

async function toBase64(blob: Blob): Promise<string> {
  const bytes = new Uint8Array(await blob.arrayBuffer());
  let text = "";
  for (let i = 0; i < bytes.length; i += 0x8000) text += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(text);
}

/** Refusals that can be about the staged file's route, not about the request itself. */
const STAGE_REFUSED = new Set(["blocked_by_policy", "capability_disabled", "bad_request", "transform_error"]);
/** base64 characters that fit a call's arguments with room for the rest of the request. */
const INLINE_LIMIT = 960 * 1024;

/** Whether a file may travel beside the call instead of inside it (the Claude app stages it, so the
 * 1 MiB limit on a call's arguments does not count it). Asked once. */
let fileArgs: Promise<boolean> | null = null;
const canSendFiles = () => (fileArgs ??= Promise.resolve(mcp.listTools?.()).then((r: any) => r?.fileArgs === true, () => false));

async function passthrough(method: string, url: URL, body?: any, form?: FormData): Promise<any> {
  if (passthroughMissing) throw unavailable("This step");
  let staged = false; let inline: null | (() => Promise<any[]>) = null;
  const read = method === "GET" && !form;
  const args: Record<string, any> = read ? { path: url.pathname } : { method, path: url.pathname };
  const query: Record<string, string> = {};
  url.searchParams.forEach((v, k) => { query[k] = v; });
  if (Object.keys(query).length) args.query = query;
  if (form) {
    const fields: Record<string, string> = {}; const uploads: [string, File][] = [];
    for (const [field, value] of Array.from(form.entries())) {
      if (typeof value === "string") fields[field] = value; else uploads.push([field, value]);
    }
    // one file can be staged by the Claude app; more than one, or an app that cannot stage, sends them inline
    staged = uploads.length === 1 && await canSendFiles();
    const pack = async (stage: boolean) => Promise.all(uploads.map(async ([field, file]) => ({
      field, filename: file.name || "upload", content_type: file.type || "application/octet-stream",
      content_base64: stage ? { $file: { data: file, name: file.name || "upload", type: file.type || "application/octet-stream" } } : await toBase64(file),
    })));
    inline = () => pack(false);
    args.files = await pack(staged);
    if (Object.keys(fields).length) args.form = fields;
  } else if (!read && body !== undefined) args.body = body;
  // a write says it came from this page, so the audit log can tell it from a chat (a label only, never a permission)
  if (!read) { quietUntil = Date.now() + 60000; lastWrite = Date.now(); if (!clientUnknown) args.client = "artifact"; }
  try {
    let res: any;
    if (read) res = await readOnce("api_read", args);
    else {
      try { res = await call(SERVER, "api_request", args, { cache: false }); }
      catch (e: any) {
        // A file staged by the Claude app travels by a separate route, which a view or an organisation may not
        // allow. The refusal comes before the connector is reached, so the same request is sent once more with
        // the file inside the call, where it fits (the platform's limit on a call's arguments is 1 MiB).
        if (!(staged && inline && STAGE_REFUSED.has(e?.code))) throw e;
        const files = await inline();
        const size = files.reduce((n, f) => n + String(f.content_base64).length, 0);
        if (size > INLINE_LIMIT) throw new ApiError(413, { code: "FILE_TOO_LARGE_HERE", rule: `Claude did not accept this file by its upload route here (${e.code}), and at ${(size * 0.75 / 1024).toFixed(0)} KB it is too large to send inside the request (about ${(INLINE_LIMIT * 0.75 / 1024).toFixed(0)} KB). Remove unused sheets or images from the workbook, or upload it in the web application.` });
        staged = false;
        res = await call(SERVER, "api_request", { ...args, files }, { cache: false });
      }
    }
    passthroughWorked = true;
    if (read) { setSync({ at: res?.cache?.storedAt ?? Date.now(), error: null }); track("api_read", args, res.payload); }
    else { try { await mcp.invalidate(SERVER); } catch { /* nothing cached */ } }
    return res.payload;
  } catch (e: any) {
    const text = String(e?.message ?? "") + String(e?.result?.content?.[0]?.text ?? "");
    // Until the pass-through has answered once, a refusal of the TOOL ITSELF means this environment does not
    // offer it yet. The Claude app reports a tool the connector does not list in more than one way, and one of
    // them reads as an organisation policy block, which sent people looking for a policy that does not exist.
    const toolRefused = /no such tool|unknown tool/i.test(text) || ["not_in_manifest", "blocked_by_policy", "server_not_found", "bad_request"].includes(e?.code);
    if (!passthroughWorked && toolRefused) { passthroughMissing = true; throw unavailable("This step"); }
    if (e?.code === "blocked_by_policy" && !(e instanceof ApiError)) throw new ApiError(403, { code: "BLOCKED_BY_POLICY", rule: `Claude refused the connector tool ${read ? "api_read" : "api_request"} for you (${SERVER}${form ? `, file ${staged ? "staged" : "sent inside the request"}` : ""}): your organisation's settings for this connector do not allow it. Reads and the estimate's own tools are not affected. An organisation owner can allow the tool under the connector's settings in Claude.` });
    throw toApiError(e);
  } finally {
    if (!read) quietUntil = Date.now() + 1500;
  }
}

/** A file the application serves at `path` (an export, a CSV), as bytes with its name. */
export async function fetchFile(path: string): Promise<{ filename: string; type: string; data: Uint8Array }> {
  const got = await passthrough("GET", new URL(path, "http://estimator.invalid"));
  const file = got?.file;
  if (!file?.content_base64) throw new ApiError(502, { code: "NO_FILE", rule: "The Estimator did not return a file." });
  const raw = atob(file.content_base64); const data = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i++) data[i] = raw.charCodeAt(i);
  return { filename: file.filename || "download", type: file.content_type || "application/octet-stream", data };
}

export const api = {
  get: (path: string) => request("GET", path),
  post: (path: string, body?: any) => request("POST", path, body),
  postForm: (path: string, form: FormData) => request("POST", path, undefined, form),
  put: (path: string, body: any) => request("PUT", path, body),
  patch: (path: string, body: any) => request("PATCH", path, body),
  del: (path: string, body?: any) => request("DELETE", path, body),
};
