import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ApiError } from "../api";

/** The console's own components (PLAN.md §19, Part C): a server-paged table
 * with selection and a bulk bar, a filter bar bound to the address, a drawer
 * that traps focus, tiles, pills, a confirm dialog, and the one action helper
 * every console screen uses instead of a hand-rolled copy. The estimator's
 * screens are untouched by any of this. */

// ---- the action helper ----------------------------------------------------------

/** `run(fn, message)` clears the error, awaits fn, sets the notice, reloads
 * what the caller passed, and reports the error in the database's own words.
 * It returns the result, or null on refusal — so a form can stay open with
 * what was typed in it when the rule said no. */
export function useAction(reload?: () => void | Promise<void>) {
  const [error, setError] = useState<ApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const run = async <T,>(fn: () => Promise<T>, message?: string | ((r: T) => string)): Promise<T | null> => {
    setError(null);
    setBusy(true);
    try {
      const out = await fn();
      if (message) setNotice(typeof message === "function" ? message(out) : message);
      await reload?.();
      return out;
    } catch (e) {
      setError(e as ApiError);
      return null;
    } finally {
      setBusy(false);
    }
  };
  return { run, error, notice, busy, setError, setNotice };
}

// ---- feedback -----------------------------------------------------------------------

export function Feedback({ error, notice, onDismissError, onDismissNotice }:
                         { error: ApiError | null; notice: string | null; onDismissError?: () => void; onDismissNotice?: () => void }) {
  return (
    <>
      {error && (
        <div className="error-notice" role="alert" data-testid="error-notice">
          <span>{error.message}{error.code && error.code !== "ERROR" ? <span className="code"> · {error.code}</span> : null}</span>
          {onDismissError && <button className="linklike" onClick={onDismissError}>dismiss</button>}
        </div>
      )}
      {notice && (
        <div className="notice" role="status" data-testid="notice">
          <span>{notice}</span>
          {onDismissNotice && <button className="linklike" onClick={onDismissNotice}>dismiss</button>}
        </div>
      )}
    </>
  );
}

// ---- page header -------------------------------------------------------------------

export function PageHeader({ eyebrow, title, lede, actions }:
                           { eyebrow?: string; title: string; lede?: React.ReactNode; actions?: React.ReactNode }) {
  return (
    <div className="console-page-head">
      <div>
        {eyebrow && <div className="eyebrow">{eyebrow}</div>}
        <h1>{title}</h1>
        {lede && <p className="lede">{lede}</p>}
      </div>
      {actions && <div className="actions">{actions}</div>}
    </div>
  );
}

// ---- tiles and pills ----------------------------------------------------------------

export function StatTile({ label, value, sub, tone, to, testid }:
                         { label: string; value: React.ReactNode; sub?: React.ReactNode; tone?: "gold" | "danger" | "muted"; to?: string; testid?: string }) {
  const body = (
    <>
      <div className="v">{value}</div>
      <div className="k">{label}</div>
      {sub && <div className="s">{sub}</div>}
    </>
  );
  const cls = `tile ${tone ?? ""}`;
  // A Link, not a hand-rolled pushState. The router runs under a basename
  // (main.tsx: APP_BASE), so pushing the bare path wrote an address OUTSIDE it
  // and the catch-all route bounced every tile click straight back to the front
  // page. Link resolves the basename and tells the router itself.
  return to
    ? <Link className={cls} to={to} data-testid={testid}>{body}</Link>
    : <div className={cls} data-testid={testid}>{body}</div>;
}

export function StatusPill({ value }: { value: string | null | undefined }) {
  if (!value) return null;
  const v = String(value);
  const tone = ["SUCCEEDED", "APPROVED", "PUBLISHED", "APPLIED", "COMMITTED", "VALID", "CANDIDATE", "ok", "DONE", "CALCULATED"].includes(v) ? "good"
    : ["FAILED", "STALE_RUNNING", "INVALID", "REJECTED", "DECLINED", "unavailable"].includes(v) ? "bad"
    : ["RUNNING", "OPEN", "SUBMITTED", "IN_REVIEW", "PROPOSED", "STAGED", "MAPPED", "DUPLICATE", "STALE", "NEVER_RUN", "DRAFT"].includes(v) ? "wait"
    : "quiet";
  return <span className={`spill ${tone}`} data-status={v}>{v.replaceAll("_", " ").toLowerCase()}</span>;
}

export function KeyValue({ rows }: { rows: Array<[string, React.ReactNode]> }) {
  return (
    <dl className="kv">
      {rows.map(([k, v]) => (
        <div key={k}><dt>{k}</dt><dd>{v ?? <span className="muted">—</span>}</dd></div>
      ))}
    </dl>
  );
}

export function JsonBlock({ value }: { value: any }) {
  return <pre className="jsonblock">{JSON.stringify(value, null, 1)}</pre>;
}

export const when = (v: any) => (v ? new Date(v).toLocaleString() : "—");
export const ago = (v: any) => {
  if (!v) return "never";
  const s = Math.max(0, (Date.now() - new Date(v).getTime()) / 1000);
  if (s < 90) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return `${Math.round(s / 86400)} d ago`;
};

// ---- filters bound to the address ----------------------------------------------------

/** Filters live in the query string, so a filtered view is a link and Back
 * undoes a filter. `set` resets the page to the first. */
export function useUrlFilters(defaults: Record<string, string>) {
  const [params, setParams] = useSearchParams();
  const get = (k: string) => params.get(k) ?? defaults[k] ?? "";
  const set = (k: string, v: string) => {
    const next = new URLSearchParams(params);
    if (v && v !== defaults[k]) next.set(k, v); else next.delete(k);
    next.delete("offset");
    setParams(next, { replace: true });
  };
  const setMany = (values: Record<string, string>) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(values)) { if (v && v !== defaults[k]) next.set(k, v); else next.delete(k); }
    next.delete("offset");
    setParams(next, { replace: true });
  };
  const offset = Number(params.get("offset") ?? 0) || 0;
  const setOffset = (n: number) => {
    const next = new URLSearchParams(params);
    if (n > 0) next.set("offset", String(n)); else next.delete("offset");
    setParams(next, { replace: true });
  };
  const query = (extra: Record<string, string | number | undefined> = {}) => {
    const q = new URLSearchParams();
    for (const k of Object.keys(defaults)) { const v = get(k); if (v) q.set(k, v); }
    for (const [k, v] of Object.entries(extra)) if (v !== undefined && v !== "") q.set(k, String(v));
    return q.toString();
  };
  return { get, set, setMany, offset, setOffset, query, raw: params };
}

export function FilterBar({ children }: { children: React.ReactNode }) {
  return <div className="filterbar">{children}</div>;
}

// ---- the table -----------------------------------------------------------------------

export type Column<T> = {
  key: string;
  label: string;
  render?: (row: T) => React.ReactNode;
  className?: string;
  width?: string;
};

export const PAGE = 50;

/** Server-paged table. `rows` is the page, `total` the count, `offset` where
 * the page starts. With `selectable`, rows carry a checkbox and the parent
 * gets the selected keys for a bulk bar. Empty and error states name the
 * request rather than showing a blank grid. */
export function DataTable<T>({ columns, rows, rowKey, total, offset, onOffset, loading, error, empty, selectable, selected, onSelect, onRowClick, activeKey, testid, dense }:
  { columns: Column<T>[]; rows: T[] | null | undefined; rowKey: (r: T) => string; total?: number; offset?: number;
    onOffset?: (n: number) => void; loading?: boolean; error?: ApiError | null; empty?: React.ReactNode;
    selectable?: boolean; selected?: Set<string>; onSelect?: (keys: Set<string>) => void;
    onRowClick?: (r: T) => void; activeKey?: string | null; testid?: string; dense?: boolean }) {
  const all = rows ?? [];
  const keys = all.map(rowKey);
  const allChecked = selectable && keys.length > 0 && keys.every((k) => selected?.has(k));
  const toggleAll = () => {
    if (!onSelect) return;
    const next = new Set(selected ?? []);
    if (allChecked) keys.forEach((k) => next.delete(k)); else keys.forEach((k) => next.add(k));
    onSelect(next);
  };
  const toggle = (k: string) => {
    if (!onSelect) return;
    const next = new Set(selected ?? []);
    if (next.has(k)) next.delete(k); else next.add(k);
    onSelect(next);
  };
  const from = (offset ?? 0) + 1;
  const to = (offset ?? 0) + all.length;
  const pages = total !== undefined && total > PAGE;
  return (
    <div className={`dtable ${dense ? "dense" : ""}`} data-testid={testid}>
      <div className="tablewrap">
        <table className="grid console-grid">
          <thead>
            <tr>
              {selectable && <th className="sel"><input type="checkbox" aria-label="Select all on this page" checked={!!allChecked} onChange={toggleAll} /></th>}
              {columns.map((c) => <th key={c.key} className={c.className} style={c.width ? { width: c.width } : undefined}>{c.label}</th>)}
            </tr>
          </thead>
          <tbody>
            {all.map((r) => {
              const k = rowKey(r);
              return (
                <tr key={k} className={`${onRowClick ? "clickable" : ""} ${activeKey === k ? "active" : ""} ${selected?.has(k) ? "selected" : ""}`}
                    onClick={onRowClick ? () => onRowClick(r) : undefined} data-testid={testid ? `${testid}-row-${k}` : undefined}>
                  {selectable && (
                    <td className="sel" onClick={(e) => e.stopPropagation()}>
                      <input type="checkbox" aria-label={`Select ${k}`} checked={!!selected?.has(k)} onChange={() => toggle(k)} />
                    </td>
                  )}
                  {columns.map((c) => <td key={c.key} className={c.className}>{c.render ? c.render(r) : String((r as any)[c.key] ?? "—")}</td>)}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {loading && !rows && <div className="tstate">Loading…</div>}
      {error && <div className="tstate bad">The request failed: {error.message}</div>}
      {rows && all.length === 0 && !error && <div className="tstate empty">{empty ?? "Nothing matches these filters."}</div>}
      {(pages || (total !== undefined && all.length > 0)) && (
        <div className="tfoot">
          <span className="small muted">{total === 0 ? "0 rows" : `${from}–${to} of ${total}`}</span>
          {pages && onOffset && (
            <span className="pager-buttons">
              <button className="secondary compact" disabled={(offset ?? 0) === 0} onClick={() => onOffset(Math.max(0, (offset ?? 0) - PAGE))} data-testid={testid ? `${testid}-back` : undefined}>← Back</button>
              <span className="small muted" data-testid={testid ? `${testid}-position` : undefined}>page {Math.floor((offset ?? 0) / PAGE) + 1} of {Math.max(1, Math.ceil((total ?? 0) / PAGE))}</span>
              <button className="secondary compact" disabled={to >= (total ?? 0)} onClick={() => onOffset((offset ?? 0) + PAGE)} data-testid={testid ? `${testid}-next` : undefined}>Next →</button>
            </span>
          )}
        </div>
      )}
    </div>
  );
}

export function BulkBar({ count, children, onClear }: { count: number; children: React.ReactNode; onClear: () => void }) {
  if (!count) return null;
  return (
    <div className="bulkbar" data-testid="bulk-bar">
      <b>{count} selected</b>
      {children}
      <button className="linklike" onClick={onClear}>clear</button>
    </div>
  );
}

// ---- drawer and confirm ------------------------------------------------------------------

/** A right-hand panel for one row's detail: focus goes in on open and back
 * out on close, Escape closes it, and it is a dialog to assistive tech. */
export function Drawer({ open, title, onClose, children, wide, testid }:
                       { open: boolean; title: React.ReactNode; onClose: () => void; children: React.ReactNode; wide?: boolean; testid?: string }) {
  const ref = useRef<HTMLDivElement>(null);
  const restore = useRef<Element | null>(null);
  useEffect(() => {
    if (!open) return;
    restore.current = document.activeElement;
    ref.current?.focus();
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => { window.removeEventListener("keydown", onKey); (restore.current as HTMLElement | null)?.focus?.(); };
  }, [open]);
  if (!open) return null;
  return (
    <div className="drawer-backdrop" onClick={onClose}>
      <div className={`drawer ${wide ? "wide" : ""}`} role="dialog" aria-modal="true" aria-label={typeof title === "string" ? title : "Detail"}
           tabIndex={-1} ref={ref} onClick={(e) => e.stopPropagation()} data-testid={testid ?? "drawer"}>
        <div className="drawer-head">
          <div className="t">{title}</div>
          <button className="linklike" onClick={onClose} aria-label="Close" data-testid="drawer-close">✕</button>
        </div>
        <div className="drawer-body">{children}</div>
      </div>
    </div>
  );
}

export function ConfirmDialog({ open, title, body, confirmLabel, danger, onConfirm, onCancel, testid }:
                              { open: boolean; title: string; body: React.ReactNode; confirmLabel: string; danger?: boolean;
                                onConfirm: () => void; onCancel: () => void; testid?: string }) {
  if (!open) return null;
  return (
    <div className="modal-backdrop" onClick={onCancel}>
      <div className="modal" role="dialog" aria-modal="true" aria-label={title} onClick={(e) => e.stopPropagation()} data-testid={testid ?? "confirm"}>
        <h2>{title}</h2>
        <div className="small">{body}</div>
        <div className="modal-foot">
          <button className={danger ? "danger-outline" : "primary"} onClick={onConfirm} data-testid={testid ? `${testid}-yes` : "confirm-yes"}>{confirmLabel}</button>
          <button className="secondary" onClick={onCancel}>Cancel</button>
        </div>
      </div>
    </div>
  );
}

/** A value with a copy button, for commands and links. */
export function Copyable({ text, label, block }: { text: string; label?: string; block?: boolean }) {
  const [done, setDone] = useState(false);
  const copy = async () => {
    try { await navigator.clipboard.writeText(text); setDone(true); setTimeout(() => setDone(false), 1500); } catch { /* no clipboard: the text is selectable */ }
  };
  return (
    <div className={`copyable ${block ? "block" : ""}`}>
      {label && <div className="eyebrow quiet">{label}</div>}
      <code>{text}</code>
      <button className="secondary compact" onClick={copy} aria-label={`Copy ${label ?? "value"}`}>{done ? "Copied" : "Copy"}</button>
    </div>
  );
}
