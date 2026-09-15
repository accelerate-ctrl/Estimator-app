import { Link } from "react-router-dom";
import { api } from "../../api";
import { Breadcrumbs } from "../../App";
import { useLoad } from "../../components/common";
import { Copyable, Feedback, KeyValue, PageHeader } from "../../console/components";

/** Where to open the database and how to connect, built from this
 * deployment's facts (PLAN.md §19.5). Private IP only: Cloud SQL Studio in the
 * browser, or the Auth Proxy with IAM authentication. */
export default function DatabaseConsole() {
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
