/** API client. Identity comes from the Identity-Aware Proxy in production; on
 * localhost a development identity stub header can be set (the contract is
 * identical — there is no mock sign-in). Database rule violations arrive as
 * {detail: {code, rule}} and are surfaced as ApiError with the rule's words. */

export class ApiError extends Error {
  code: string;
  status: number;
  detail: any;
  constructor(status: number, detail: any) {
    super(detail?.rule || detail?.code || `Request failed (${status})`);
    this.status = status;
    this.code = detail?.code || "ERROR";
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
