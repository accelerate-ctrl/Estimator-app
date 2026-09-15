import { Link } from "react-router-dom";
import { api } from "../../api";
import { Breadcrumbs } from "../../App";
import { useLoad } from "../../components/common";
import { Copyable, Feedback, KeyValue, PageHeader, StatusPill, when } from "../../console/components";

/** What the Claude connector exposes and how often it is used. Every tool is
 * an ordinary request through this application as the person who authorised
 * it, and every row it writes says so in the ledger. */
export default function Connector() {
  const [c, , error] = useLoad<any>(() => api.get("/api/admin/connector"), []);
  return (
    <div>
      <Breadcrumbs trail={[{ label: "Admin Console", to: "/admin" }, { label: "Connector" }]} />
      <PageHeader eyebrow="SYSTEM" title="Connector"
                  lede="The Model Context Protocol endpoint that lets Claude use the catalogue, build estimates and propose library rows as the person who authorised it. Nothing it does reaches past the API." />
      <Feedback error={error} notice={null} />
      {c && (
        <>
          <div className="two-col">
            <div className="card">
              <KeyValue rows={[
                ["Endpoint", <Copyable text={c.endpoint} />],
                ["Status", <StatusPill value={c.usable ? "ok" : "unavailable"} />],
                ["Sign-in mode", c.auth_mode],
                ["Resource metadata", <code className="small">{c.metadata.resource}</code>],
                ["Authorisation server", <code className="small">{c.metadata.authorization_server}</code>],
                ["Documentation", c.documentation],
              ]} />
            </div>
            <div className="card">
              <div className="eyebrow quiet">USE · LAST 30 DAYS</div>
              <KeyValue rows={[
                ["Actions through the connector", c.usage.calls_30d],
                ["People", c.usage.people_30d],
                ["Last action", c.usage.last_call ? when(c.usage.last_call) : "none"],
                ["In the ledger", <Link to="/admin/audit?channel=connector">Audit, filtered to the connector</Link>],
              ]} />
              <div className="eyebrow quiet">ADDING IT IN CLAUDE</div>
              <ol className="small">
                <li>Add a custom connector with the endpoint above.</li>
                <li>Claude registers itself and opens the Estimator's authorisation page.</li>
                <li>Sign in with your Zennify account if asked, and choose Allow.</li>
                <li>Claude returns with a token and lists the tools. Access lasts 12 hours and refreshes silently for 30 days.</li>
              </ol>
            </div>
          </div>
          <div className="eyebrow quiet section">TOOLS · {c.counts.read} read · {c.counts.write} write · {c.counts.destructive} destructive</div>
          <div className="tablewrap">
            <table className="grid console-grid dense" data-testid="connector-tools">
              <thead><tr><th>Tool</th><th>Kind</th><th>Route</th><th>What it does</th></tr></thead>
              <tbody>
                {c.tools.map((t: any) => (
                  <tr key={t.name}>
                    <td><code>{t.name}</code></td>
                    <td><StatusPill value={t.destructive ? "destructive" : t.writes ? "write" : "read"} /></td>
                    <td className="small"><code>{t.method} {t.path}</code></td>
                    <td className="small">{t.description}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}
