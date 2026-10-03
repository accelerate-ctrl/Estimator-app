import { useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, api } from "../../api";
import { Breadcrumbs, Me } from "../../App";
import { useLoad } from "../../components/common";
import { Copyable, Feedback, KeyValue, PageHeader } from "../../console/components";

/** Ask the database a question and read the answer here.
 *
 * The instance has no public address, and neither Cloud Shell nor Cloud SQL
 * Studio sits in its VPC — so before this existed, an Administrator holding
 * every role still had nowhere to run a SELECT. This service is in the VPC.
 * It runs the statement read-only, on its own connection, under a timeout,
 * and records it in the audit ledger (backend/app/modules/console.py). */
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
      <div className="eyebrow quiet section">ASK THE DATABASE</div>
      <div className="card">
        <p className="small muted">
          One <code>SELECT</code> or <code>WITH</code> at a time, run read-only under a 15-second limit and
          rolled back either way. Writing stays where it was: your own database login at READ_WRITE
          (<Link to="/admin/database/access">Database access</Link>). Every statement is audited under your address.
        </p>
        <textarea className="sql" rows={5} value={statement} spellCheck={false}
                  onChange={(e) => setStatement(e.target.value)}
                  onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) run(); }}
                  data-testid="dbq-statement" aria-label="SQL statement" />
        <div className="actions-bar">
          <button className="primary" disabled={busy || !statement.trim()} onClick={run} data-testid="dbq-run">
            {busy ? "Running…" : "Run"}
          </button>
          <label className="small muted">
            Row limit{" "}
            <input type="number" min={1} max={1000} value={limit} data-testid="dbq-limit"
                   onChange={(e) => setLimit(Math.max(1, Math.min(1000, Number(e.target.value) || 1)))} />
          </label>
          <span className="small muted">⌘/Ctrl + Enter runs it.</span>
        </div>
      </div>

      <Feedback error={error} notice={null} />

      {result && (
        <div className="card" data-testid="dbq-result">
          <p className="small muted">
            {result.row_count} row{result.row_count === 1 ? "" : "s"} in {result.elapsed_ms} ms, as{" "}
            <code>{result.ran_as}</code>.
            {result.truncated && <strong> Cut short — the row limit or the size limit was reached, and there is more.</strong>}
          </p>
          {result.columns.length === 0 ? (
            <p className="small muted">The statement returned no columns.</p>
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

/** Where to open the database and how to connect, built from this
 * deployment's facts (PLAN.md §19.5). Private IP only: Cloud SQL Studio in the
 * browser, or the Auth Proxy with IAM authentication. */
export default function DatabaseConsole({ me }: { me: Me }) {
  const [c, , error] = useLoad<any>(() => api.get("/api/admin/database/console"), []);
  return (
    <div>
      <Breadcrumbs trail={[{ label: "Admin Console", to: "/admin" }, { label: "Database console" }]} />
      <PageHeader eyebrow="SYSTEM" title="Database console"
                  lede={<>The Cloud SQL instance behind this environment, and the ways in. Who may log in is managed under <Link to="/admin/database/access">Database access</Link>.</>} />
      <Feedback error={error} notice={null} />
      {c && (
        <>
          <div className="card">
            <KeyValue rows={[
              ["Environment", c.environment],
              ["Project", c.project ?? <span className="muted">not a cloud environment</span>],
              ["Instance", c.instance ? `${c.instance} (${c.region})` : <span className="muted">local PostgreSQL</span>],
              ["Connection name", c.connection_name ?? "—"],
              ["Network", c.private_ip_only ? "private IP only — no public address; the Auth Proxy or Cloud SQL Studio" : "—"],
            ]} />
          </div>

          {/* THE QUERY RUNNER IS THE WORKSPACE OWNER'S. It runs as the
              application's role, which can read the whole estimate schema, and
              everyone's estimates are the owner's to read (PLAN.md §28). The
              rest of this screen — the instance, the links, the grants — is
              every Administrator's. The API refuses anyone else regardless. */}
          {me.is_owner ? <QueryRunner /> : (
            <div className="card muted" data-testid="dbq-owner-only">
              <div className="eyebrow quiet">ASK THE DATABASE</div>
              Running statements here is the workspace owner's: the console can read every schema,
              everyone's estimates included, and those are read by the workspace owner alone.
            </div>
          )}

          {c.links.length > 0 && (
            <>
              <div className="eyebrow quiet section">OPEN IN GOOGLE CLOUD</div>
              <div className="admin-grid">
                {c.links.map((l: any) => (
                  <a key={l.kind} className="admin-card" href={l.url} target="_blank" rel="noreferrer" data-testid={`dbc-link-${l.kind}`}>
                    <div className="t">{l.label} ↗</div>
                    {l.note && <div className="b">{l.note}</div>}
                  </a>
                ))}
              </div>
            </>
          )}

          <div className="eyebrow quiet section">CONNECT</div>
          {c.connections.map((conn: any, i: number) => (
            <div className="card" key={i} data-testid={`dbc-connection-${i}`}>
              <div className="eyebrow quiet">{conn.label}</div>
              {conn.commands.map((cmd: string, j: number) => <Copyable key={j} text={cmd} block />)}
              <p className="small muted">Requires: {conn.requires}.</p>
            </div>
          ))}

          <div className="eyebrow quiet section">THE ROLES, AS GRANTED RIGHT NOW</div>
          <div className="card">
            <ul className="small">
              {Object.entries(c.roles).map(([r, d]: any) => <li key={r}><code>{r}</code> — {d}</li>)}
            </ul>
            <div className="tablewrap">
              <table className="grid console-grid dense" data-testid="dbc-grants">
                <thead><tr><th>Role</th><th>Schema</th><th>Privileges</th><th>Tables</th></tr></thead>
                <tbody>
                  {c.grants.map((g: any) => (
                    <tr key={`${g.grantee}-${g.table_schema}`}>
                      <td><code>{g.grantee}</code></td><td>{g.table_schema}</td><td className="small">{g.privileges}</td><td className="num">{g.tables}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
