import { api } from "../../api";
import { Breadcrumbs } from "../../App";
import { useLoad } from "../../components/common";
import { Feedback, JsonBlock, KeyValue, PageHeader, StatusPill, useAction, when } from "../../console/components";

/** The checks a person runs when something looks wrong, and the non-secret
 * facts of this deployment. No secret value is ever shown — only whether it
 * is set. */
export default function Health() {
  const [h, reload, error] = useLoad<any>(() => api.get("/api/admin/health"), []);
  const [env] = useLoad<any>(() => api.get("/api/admin/environment"), []);
  const { run, busy } = useAction(reload);
  return (
    <div>
      <Breadcrumbs trail={[{ label: "Admin Console", to: "/admin" }, { label: "Health" }]} />
      <PageHeader eyebrow="SYSTEM" title="Health"
                  lede="The database, the migrations against the image, the storage, the catalogue sources, the release, the version and the connector — each checked now."
                  actions={<button className="secondary" disabled={busy} onClick={() => run(async () => reload())} data-testid="health-rerun">Re-run the checks</button>} />
      <Feedback error={error} notice={null} />
      {h && (
        <div className="card" data-testid="health-checks">
          <div className="eyebrow quiet">CHECKS · {when(h.checked_at)} · <StatusPill value={h.ok ? "ok" : "unavailable"} /></div>
          <div className="tablewrap">
            <table className="grid console-grid">
              <thead><tr><th>Check</th><th>Result</th><th>Detail</th></tr></thead>
              <tbody>
                {h.checks.map((c: any) => (
                  <tr key={c.check} data-testid={`health-${c.check}`}>
                    <td><b>{c.check}</b></td>
                    <td><StatusPill value={c.ok ? "ok" : "unavailable"} /></td>
                    <td className="small">{typeof c.detail === "string" ? c.detail : <JsonBlock value={c.detail} />}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
      {env && (
        <div className="card">
          <div className="eyebrow quiet">THIS DEPLOYMENT</div>
          <KeyValue rows={[
            ["Environment", env.environment], ["Version", env.version], ["Sign-in", env.auth_mode],
            ["Public URL", env.public_url ?? "—"], ["Project", env.gcp_project ?? "—"],
            ["Cloud SQL", env.cloudsql_connection_name ?? "local"], ["Database role", env.db_role],
            ["Storage", env.storage_dir ?? "build/storage"], ["Sources", env.sources_bucket ? `bucket ${env.sources_bucket}` : env.sources_dir],
            ["Jobs", Object.entries(env.jobs).map(([k, v]: any) => `${k}: ${v ?? "in process"}`).join(" · ")],
            ["Secrets set", Object.entries(env.secrets_set).map(([k, v]: any) => `${k} ${v ? "✓" : "✗"}`).join(" · ")],
            ["Workspace owners", env.owner_emails?.length ? env.owner_emails.join(", ") : "not set"],
          ]} />
        </div>
      )}
    </div>
  );
}
