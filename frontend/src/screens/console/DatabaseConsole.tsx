import { useState } from "react";
import { ApiError, api } from "../../api";
import { Breadcrumbs } from "../../App";
import { useLoad } from "../../components/common";
import { Feedback, PageHeader } from "../../console/components";

/** Ask the database a question and read the answer here.
 *
 * The instance has a private address only, and neither Cloud SQL Studio nor
 * the Auth Proxy from Cloud Shell reaches it (BUILD_LOG, v1.18.0), so this box
 * is the way in. Every Administrator may use it; for one who is not the
 * workspace owner the server withholds any answer that read estimate data
 * (PLAN.md §29). The statement runs read-only, on its own connection, under a
 * timeout, and is recorded in the audit ledger (backend/app/modules/console.py).
 *
 * The screen is the box and two links that work — nothing else (product
 * owner, 2026-10-05). The connection commands, the Studio and Cloud Shell links
 * and the grants table it used to carry described ways in that do not work
 * here, and things nobody acts on from this screen. */
function QueryRunner() {
  const [statement, setStatement] = useState("SELECT count(*) AS scope_items FROM gsim.scope_item");
  const [limit, setLimit] = useState(200);
  const [result, setResult] = useState<any>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);

  async function run() {
    setBusy(true); setError(null);
    try {
      setResult(await api.post("/api/admin/database/query", { statement, limit }));
    } catch (e: any) {
      setError(e as ApiError); setResult(null);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <div className="card">
        <textarea className="sql" rows={5} value={statement} spellCheck={false}
                  onChange={(e) => setStatement(e.target.value)}
                  onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) run(); }}
                  data-testid="dbq-statement" aria-label="SQL statement" />
        <div className="actions-bar">
          <button className="primary" disabled={busy || !statement.trim()} onClick={run} data-testid="dbq-run"
                  title="Ctrl + Enter">
            {busy ? "Running…" : "Run"}
          </button>
          <label className="small muted">
            Row limit{" "}
            <input type="number" min={1} max={1000} value={limit} data-testid="dbq-limit"
                   onChange={(e) => setLimit(Math.max(1, Math.min(1000, Number(e.target.value) || 1)))} />
          </label>
        </div>
      </div>

      <Feedback error={error} notice={null} />

      {result && (
        <div className="card" data-testid="dbq-result">
          <p className="small muted">
            {result.row_count} row{result.row_count === 1 ? "" : "s"} · {result.elapsed_ms} ms
            {result.truncated && <strong> · Cut short at the row or size limit</strong>}
          </p>
          {result.columns.length === 0 ? (
            <p className="small muted">No columns.</p>
          ) : (
            <div className="tablewrap">
              <table className="grid console-grid dense">
                <thead><tr>{result.columns.map((c: string, i: number) => <th key={i}>{c}</th>)}</tr></thead>
                <tbody>
                  {result.rows.map((row: any[], i: number) => (
                    <tr key={i}>
                      {row.map((v, j) => (
                        <td key={j} className={typeof v === "number" ? "num" : undefined}>
                          {v === null ? <span className="muted">NULL</span>
                            : typeof v === "object" ? <code className="small">{JSON.stringify(v)}</code>
                            : String(v)}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </>
  );
}

export default function DatabaseConsole() {
  const [c] = useLoad<any>(() => api.get("/api/admin/database/console"), []);
  return (
    <div>
      <Breadcrumbs trail={[{ label: "Admin Console", to: "/admin" }, { label: "Database console" }]} />
      <PageHeader eyebrow="SYSTEM" title="Database console"
                  lede="Read-only. One SELECT or WITH at a time."
                  actions={(c?.links ?? []).map((l: any) => (
                    <a key={l.kind} className="secondary-btn" href={l.url} target="_blank" rel="noreferrer"
                       data-testid={`dbc-link-${l.kind}`}>{l.label} ↗</a>
                  ))} />
      <QueryRunner />
    </div>
  );
}
