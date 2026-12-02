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

export const SERVER = "Estimator app";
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
export function setMcp(m: any) { mcp = m; }

/* ---------------------------------------------------------------- matching */

const COMPILED = TOOLS.map((t) => ({ tool: t, segs: t.path.split("/") }));

function match(method: string, pathname: string, keys: string[]): { tool: ConnectorTool; params: Record<string, string> } | null {
  const segs = pathname.split("/");
  let best: { tool: ConnectorTool; params: Record<string, string>; score: number } | null = null;
  for (const { tool, segs: want } of COMPILED) {
    if (tool.method !== method || want.length !== segs.length) continue;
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
  server_not_connected: [401, "Add the Estimator app connector in claude.ai Settings → Connectors, then reload this page."],
  selection_required: [401, "Choose which Estimator app connector this page uses when Claude asks, then try again."],
  not_in_manifest: [403, "This page is not allowed to use the Estimator app connector for you. Allow it when Claude asks, then try again."],
  consent_required: [403, "This page is not allowed to use the Estimator app connector for you. Allow it when Claude asks, then try again."],
  approval_required: [403, "This action needs your approval in Claude. Try it again and choose Allow."],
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
  return new ApiError(502, { code: "CONNECTOR", rule: `The request did not reach the Estimator${e?.message ? `: ${String(e.message).slice(0, 200)}` : "."}` });
}

function unavailable(what: string): ApiError {
  return new ApiError(501, {
    code: "NOT_IN_CONNECTOR",
    rule: `${what} is not available in the Claude app yet: the Estimator connector has no tool for it. Use the web application for this step.`,
  });
}

/* -------------------------------------------------------------------- sync */

/** Kept in step with the database: the estimate list, an estimate and a
 * revision. Each one a screen reads is also watched through the connector,
 * re-read every POLL_MS while the page is visible and after every write. When a
 * watched answer differs from what the screens last saw, every loader re-reads
 * (components/common.tsx, useLoad listens for "estimator:refresh"). */
const LIVE = new Set(["list_estimates", "get_estimate", "get_revision"]);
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

function track(tool: ConnectorTool, args: Record<string, any>, payload: any) {
  if (!LIVE.has(tool.name) || !mcp?.watchTool) return;
  const key = tool.name + stable(args);
  const json = JSON.stringify(payload);
  const seen = watches.get(key);
  if (seen) { seen.last = json; return; }
  if (watches.size >= 8) { const first = watches.keys().next().value as string; watches.get(first)?.off(); watches.delete(first); }
  const entry = { last: json, off: () => {} };
  watches.set(key, entry);
  entry.off = mcp.watchTool(SERVER, tool.name, args, (ev: any) => {
    if (ev.type === "error") { setSync({ at: sync.at, error: toApiError(ev.error).message }); return; }
    setSync({ at: ev.result?.cache?.storedAt ?? Date.now(), error: null });
    const now = JSON.stringify(ev.result?.payload);
    if (now !== entry.last) { entry.last = now; refreshScreens(); }
  }, { cache: READ_CACHE, refetchInterval: POLL_MS });
}

/** Re-read everything now (the "Refresh" control). */
export async function refreshNow() {
  try { await mcp?.invalidate?.(SERVER); } catch { /* nothing cached */ }
  refreshScreens();
}

/* ----------------------------------------------------------------- request */

async function request(method: string, path: string, body?: any, form?: FormData) {
  if (!mcp) throw new ApiError(503, { code: "NO_CONNECTOR", rule: "The Estimator app connector is not available in this view." });
  if (form) throw unavailable("Uploading a file");
  const url = new URL(path, "http://estimator.invalid");
  const query: Record<string, string> = {};
  url.searchParams.forEach((v, k) => { query[k] = v; });
  const fields = body && typeof body === "object" && !Array.isArray(body) ? body : {};
  const hit = match(method, url.pathname, [...Object.keys(query), ...Object.keys(fields)]);
  if (!hit) {
    // The plan as typed is previewed by a route the connector does not offer.
    // Without it the cards keep the figures the screen works out for itself.
    if (method === "POST" && /\/staffing-adjustments\/preview$/.test(url.pathname)) return null;
    throw unavailable("This step");
  }
  const { tool, params } = hit;
  const args: Record<string, any> = { ...coerce(tool, query), ...fields, ...params };
  for (const k of Object.keys(args)) if (args[k] === undefined) delete args[k];
  try {
    if (!tool.writes) {
      const res = await mcp.callTool(SERVER, tool.name, args, { cache: READ_CACHE });
      setSync({ at: res?.cache?.storedAt ?? Date.now(), error: null });
      track(tool, args, res.payload);
      return res.payload;
    }
    quietUntil = Date.now() + 60000;
    try {
      const res = await mcp.callTool(SERVER, tool.name, args, { cache: false });
      try { await mcp.invalidate(SERVER); } catch { /* nothing cached */ }
      return res.payload;
    } finally {
      quietUntil = Date.now() + 1500;
    }
  } catch (e) {
    throw toApiError(e);
  }
}

export const api = {
  get: (path: string) => request("GET", path),
  post: (path: string, body?: any) => request("POST", path, body),
  postForm: (path: string, form: FormData) => request("POST", path, undefined, form),
  put: (path: string, body: any) => request("PUT", path, body),
  patch: (path: string, body: any) => request("PATCH", path, body),
  del: (path: string, body?: any) => request("DELETE", path, body),
};
