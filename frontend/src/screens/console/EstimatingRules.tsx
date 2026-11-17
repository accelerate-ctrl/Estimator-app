import { useEffect, useMemo, useState } from "react";
import { api } from "../../api";
import { Breadcrumbs } from "../../App";
import { useLoad } from "../../components/common";
import { Feedback, PageHeader, when, useAction } from "../../console/components";
import { PublishBox } from "./estimating";

/** Admin › Estimating › Rules (handoff_v2/docs/12 §6, TRD-V2-ADM-001..004). The active rule set,
 * read-only, grouped as the workbook groups it, every value with its workbook id and the seven
 * placeholders badged; Edit as draft copies it, the draft is validated on every save, Preview
 * impact shows the open estimates before → after, Publish needs a change note and recalculates
 * them in one transaction. A published version is never edited (BR-V2-20, 21).
 * A block's path may be dotted: `ratioRoles.bands`, the weekly hours the shared roles are rounded to
 * (PLAN.md §52.3), is edited as a JSON list beside the ratio percentages it belongs with. */

const get = (obj: any, path: string) => path.split(".").reduce((o, k) => (o == null ? undefined : o[k]), obj);
const setAt = (obj: any, path: string, value: any) => {
  const out = structuredClone(obj);
  const keys = path.split(".");
  let node = out;
  for (const k of keys.slice(0, -1)) node = node[k];
  node[keys[keys.length - 1]] = value;
  return out;
};

export default function EstimatingRules() {
  const [data, reload, loadError] = useLoad<any>(() => api.get("/api/admin/estimating/rules"), []);
  const { run, error, notice, busy, setError, setNotice } = useAction(reload);
  const [edits, setEdits] = useState<any>(null);          // the draft's params as typed, null when not editing
  const [blocks, setBlocks] = useState<Record<string, string>>({});
  const [blockErrors, setBlockErrors] = useState<Record<string, string>>({});
  const active = data?.active;
  const draft = data?.draft;
  const index: any[] = data?.index ?? [];
  const groups = useMemo(() => {
    const out: Record<string, any[]> = {};
    for (const i of index) (out[i.group] ??= []).push(i);
    return out;
  }, [index]);

  useEffect(() => {
    // a draft from the server is the editing surface; nothing is edited in place
    if (draft) {
      setEdits((prev: any) => prev ?? structuredClone(draft.params));
      setBlocks((prev) => Object.keys(prev).length ? prev : Object.fromEntries((data?.blocks ?? []).map((b: any) => [b.path, JSON.stringify(get(draft.params, b.path) ?? null, null, 2)])));
    } else {
      setEdits(null); setBlocks({}); setBlockErrors({});
    }
  }, [draft?.rule_version, draft?.created_at]);

  const shown = edits ?? draft?.params ?? active?.params;
  const changed = new Set<string>((draft?.diff ?? []).map((c: any) => c.path));
  const failures: any[] = draft?.failures ?? [];
  const failureByPath = new Map<string, string>(failures.map((f: any) => [f.path, f.text]));

  const startDraft = () => run(() => api.post("/api/admin/estimating/rules/draft"), "Draft created from the active rule set. Nothing changes until it is published.");
  const save = () => {
    let params = edits;
    const errs: Record<string, string> = {};
    for (const b of data?.blocks ?? []) {
      try { params = setAt(params, b.path, JSON.parse(blocks[b.path] ?? "null")); } catch (e) { errs[b.path] = `${b.label}: not valid JSON (${(e as Error).message})`; }
    }
    setBlockErrors(errs);
    if (Object.keys(errs).length) return;
    run(() => api.put("/api/admin/estimating/rules/draft", { params }), "Draft saved and validated.").then((out: any) => { if (out) setEdits(structuredClone(out.draft.params)); });
  };
  const discard = () => run(() => api.del("/api/admin/estimating/rules/draft"), "Draft discarded; the active rule set stands.").then(() => { setEdits(null); setBlocks({}); });

  const valueCell = (i: any) => {
    const v = get(shown, i.path);
    const isText = typeof v === "string";
    if (edits) {
      return (
        <input className={`param ${changed.has(i.path) ? "changed" : ""} ${failureByPath.has(i.path) ? "invalid" : ""}`}
               value={get(edits, i.path) ?? ""} data-testid={`est-param-${i.path}`}
               onChange={(e) => setEdits(setAt(edits, i.path, isText ? e.target.value : (e.target.value === "" ? "" : Number(e.target.value))))}
               type={isText ? "text" : "number"} step="any" aria-label={`${i.id} ${i.label}`} />
      );
    }
    return <span className={`param-value ${changed.has(i.path) ? "changed" : ""}`} data-testid={`est-param-${i.path}`}>{typeof v === "number" ? v.toLocaleString("en-US", { maximumFractionDigits: 6 }) : String(v)}</span>;
  };

  return (
    <div data-testid="est-rules">
      <Breadcrumbs trail={[{ label: "Admin Console", to: "/admin" }, { label: "Estimating · Rules" }]} />
      <PageHeader eyebrow="ESTIMATING" title="Rules"
                  lede="The rule set every calculation runs on: the workbook's parameters, versioned and immutable once published. Edit a copy as a draft, preview what publishing would do to every open estimate, then publish with a change note."
                  actions={!draft && active ? <button className="primary compact" disabled={busy} onClick={startDraft} data-testid="est-rules-edit">Edit as draft</button> : null} />
      <Feedback error={error ?? loadError} notice={notice} onDismissError={() => setError(null)} onDismissNotice={() => setNotice(null)} />

      {active && (
        <div className="tiles">
          <div className="stat" data-testid="est-active-version"><div className="v">{active.rule_version}</div><div className="k">active rule set · {active.published_by ?? "seed"} · {when(active.published_at)}</div></div>
          <div className="stat" data-testid="est-draft-state"><div className="v">{draft ? draft.rule_version : "none"}</div><div className="k">{draft ? `draft from ${draft.based_on} · ${draft.diff.length} value(s) changed` : "no draft open"}</div></div>
          <div className="stat" data-testid="est-older"><div className="v">{data.estimates_on_older_rules}</div><div className="k">estimates on older rules</div></div>
        </div>
      )}
      {active?.change_note && <p className="small muted">Published with the note: “{active.change_note}”{active.source_file ? ` · seeded from ${active.source_file}` : ""}</p>}
      {active?.source_file && !active?.change_note && <p className="small muted">Seeded from {active.source_file} (sha256 {String(active.source_sha256).slice(0, 12)}…); the placeholders P6, P10 and P17–P21 ship as the workbook's values until the rule owner confirms them.</p>}

      {draft && (
        <div className="card" data-testid="est-draft-bar">
          <div className="row">
            <div><b>Draft {draft.rule_version}</b> <span className="small muted">from {draft.based_on} · {draft.created_by} · {when(draft.created_at)}</span></div>
            <div className="inline-fields">
              <button className="primary compact" disabled={busy} onClick={save} data-testid="est-rules-save">Save draft</button>
              <button className="secondary compact" disabled={busy} onClick={discard} data-testid="est-rules-discard">Discard draft</button>
            </div>
          </div>
          {failures.length > 0 && (
            <ul className="small error-list" data-testid="est-failures">{failures.map((f: any, n: number) => <li key={n}>{f.text}</li>)}</ul>
          )}
          {draft.warnings?.length > 0 && (
            <ul className="small notice" data-testid="est-draft-warnings">{draft.warnings.map((w: any) => <li key={w.path}>{w.text}</li>)}</ul>
          )}
          {Object.values(blockErrors).map((t) => <div className="error-notice small" key={t}>{t}</div>)}
        </div>
      )}

      {Object.entries(groups).map(([group, items]) => (
        <div key={group}>
          <div className="eyebrow quiet section">{group.toUpperCase()}</div>
          <table className="grid params" data-testid={`est-group-${group.toLowerCase().replace(/\s+/g, "-")}`}>
            <thead><tr><th style={{ width: 90 }}>Cell</th><th>Parameter</th><th style={{ width: 220 }}>Value</th><th style={{ width: 160 }}>{draft ? "Active" : ""}</th></tr></thead>
            <tbody>
              {items.map((i: any) => (
                <tr key={i.path} className={changed.has(i.path) ? "changed" : ""}>
                  <td><code>{i.id}</code></td>
                  <td>{i.label} {i.placeholder && <span className="badge proposed" title="A placeholder value the rule owner has still to confirm (document 08 OI-1)" data-testid={`est-placeholder-${i.id}`}>placeholder</span>}
                    <div className="small muted"><code>{i.path}</code></div></td>
                  <td>{valueCell(i)}</td>
                  <td className="small muted">{draft ? String(get(active?.params, i.path)) : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}

      {(data?.blocks ?? []).map((b: any) => (
        <div key={b.path}>
          <div className="eyebrow quiet section">{b.label.toUpperCase()} · <span className="muted">{b.source}</span></div>
          {edits ? (
            <textarea className={`sql block ${blockErrors[b.path] ? "invalid" : ""}`} rows={Math.min(24, (blocks[b.path] ?? "").split("\n").length + 1)}
                      value={blocks[b.path] ?? ""} onChange={(e) => setBlocks({ ...blocks, [b.path]: e.target.value })} data-testid={`est-block-${b.path}`} />
          ) : (
            <pre className="block small" data-testid={`est-block-${b.path}`}>{JSON.stringify(get(shown, b.path) ?? null, null, 2)}</pre>
          )}
        </div>
      ))}

      {draft && <PublishBox kind="rule set" base="/api/admin/estimating/rules/draft" busy={busy} run={run} disabled={failures.length > 0}
                            onPublished={() => { setEdits(null); setBlocks({}); }} />}
    </div>
  );
}
