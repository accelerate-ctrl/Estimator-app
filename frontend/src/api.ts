/** API client. Identity is the session cookie this application signed at
 * sign-in; on localhost a development identity stub header can be set (the
 * same header contract, no mock sign-in). Database rule violations arrive as
 * {detail: {code, rule}} and are surfaced as ApiError with the rule's words. */

/** FastAPI's own validation error is a list of {loc, msg}; the API translates
 * it to {code: "VALIDATION", rule} (backend/app/main.py) but an older server,
 * or a proxy, may still hand the list back. Either way the person reads the
 * fields, never "Request failed (422)". */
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

export function devUser(): string | null {
  try {
    return window.localStorage.getItem("estimator-dev-user");
  } catch {
    return null;
  }
}

export function setDevUser(email: string | null) {
  if (email) window.localStorage.setItem("estimator-dev-user", email);
  else window.localStorage.removeItem("estimator-dev-user");
}

async function request(method: string, path: string, body?: any, form?: FormData) {
  const headers: Record<string, string> = {};
  const stub = devUser();
  if (stub) headers["X-Dev-User"] = stub;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const res = await fetch(path, {
    method,
    headers,
    body: form ?? (body !== undefined ? JSON.stringify(body) : undefined),
  });
  if (!res.ok) {
    let detail: any = null;
    try {
      detail = (await res.json()).detail;
    } catch {
      /* non-JSON error */
    }
    throw new ApiError(res.status, detail);
  }
  const type = res.headers.get("content-type") || "";
  return type.includes("json") ? res.json() : res;
}

export const api = {
  get: (path: string) => request("GET", path),
  post: (path: string, body?: any) => request("POST", path, body),
  postForm: (path: string, form: FormData) => request("POST", path, undefined, form),
  put: (path: string, body: any) => request("PUT", path, body),
  patch: (path: string, body: any) => request("PATCH", path, body),
  del: (path: string, body?: any) => request("DELETE", path, body),
};

/** The web build has no connector: no connector tool is listed, and none is called. (The artifact build's
 * api module answers these from the connector's own list.) */
export const connectorHas = (_name: string): boolean => false;
export async function connectorCall(name: string, _args: Record<string, any>): Promise<any> {
  throw new ApiError(503, { code: "TOOL_NOT_LISTED", rule: `${name} is not available here.` });
}
