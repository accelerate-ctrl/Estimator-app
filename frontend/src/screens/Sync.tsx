import { useState } from "react";
import { api } from "../api";
import { Breadcrumbs } from "../App";
import { Badge, ErrorNotice, Notice, useLoad } from "../components/common";

/** Reference Synchronisation (UI brief §5.11): releases with checksums, runs
 * with status, the latest impact report; running requires confirmation. */
export default function Sync() {
  const [data, reload, loadError] = useLoad<any>(() => api.get("/api/sync/runs"), []);
  const [error, setError] = useState<any>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [openRun, setOpenRun] = useState<number | null>(null);
  const [runDetail] = useLoad<any>(
    () => (openRun ? api.get(`/api/sync/runs/${openRun}`) : Promise.resolve(null)), [openRun]);

  const trigger = async (kind: "capability" | "offering") => {
    if (!window.confirm(`Run the ${kind} synchronisation now? A changed release is applied whole or not at all.`)) return;
    setBusy(true);
    setError(null);
    try {
      const result = await api.post(`/api/sync/${kind}`);
      setNotice(result.unchanged
        ? "The source files are identical to the current release: run recorded, zero changes."
        : `Run ${result.sync_run_id}: ${result.status}.`);
      reload();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <Breadcrumbs trail={[{ label: "Administration", to: "/admin" }, { label: "Reference Synchronisation" }]} />
      <h1>Reference Synchronisation</h1>
      <ErrorNotice error={error ?? loadError} onDismiss={() => setError(null)} />
      <Notice text={notice} onDismiss={() => setNotice(null)} />
      <p>
        <button className="primary" disabled={busy} onClick={() => trigger("capability")} data-testid="run-capability-sync">
          Run capability synchronisation
        </button>{" "}
        <button className="secondary" disabled={busy} onClick={() => trigger("offering")} data-testid="run-offering-sync">
          Run offering synchronisation
        </button>
      </p>

      <h2>Releases</h2>
      <table className="grid">
        <thead><tr><th>Release</th><th>Loaded</th><th>By</th><th>Files</th><th>Current</th></tr></thead>
        <tbody>
          {data?.releases.map((r: any) => (
            <tr key={r.release_id} data-testid={`release-${r.release_label}`}>
              <td>{r.release_label}</td>
              <td className="small">{new Date(r.loaded_at).toLocaleString()}</td>
              <td className="small">{r.loaded_by}</td>
              <td>{r.files}</td>
              <td>{r.is_current && <span className="badge approved">current</span>}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <h2>Capability runs</h2>
      <table className="grid">
        <thead><tr><th>Run</th><th>Started</th><th>By</th><th>Status</th><th></th></tr></thead>
        <tbody>
          {data?.capability_runs.map((r: any) => (
            <tr key={r.sync_run_id}>
              <td>{r.sync_run_id}</td>
              <td className="small">{new Date(r.started_at).toLocaleString()}</td>
              <td className="small">{r.started_by}</td>
              <td><Badge status={r.status} /></td>
              <td><button className="secondary small" onClick={() => setOpenRun(r.sync_run_id)}>Impact</button></td>
            </tr>
          ))}
        </tbody>
      </table>
      {runDetail && (
        <div className="card" data-testid="impact-report">
          <h3>Impact report — run {runDetail.sync_run_id}</h3>
          <pre className="small" style={{ whiteSpace: "pre-wrap" }}>{JSON.stringify(runDetail.impact_report, null, 1)}</pre>
          {runDetail.issues.length > 0 && (
            <>
              <h3>Issues</h3>
              {runDetail.issues.slice(0, 50).map((i: any, n: number) => (
                <div key={n} className="small">
                  <b className={i.severity === "ERROR" ? "warn" : ""}>{i.severity}</b> {i.entity} · {i.reference}: {i.detail}
                </div>
              ))}
            </>
          )}
        </div>
      )}

      <h2>Offering runs</h2>
      <table className="grid">
        <thead><tr><th>Run</th><th>Started</th><th>Status</th></tr></thead>
        <tbody>
          {data?.offering_runs.map((r: any) => (
            <tr key={r.sync_run_id}>
              <td>{r.sync_run_id}</td>
              <td className="small">{new Date(r.started_at).toLocaleString()}</td>
              <td><Badge status={r.status} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
