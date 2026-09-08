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
      if (result.mode === "job") {
        // In the cloud the synchronisation is a Cloud Run job reading the
        // sources bucket; it records its run when it finishes, so the list
        // below is re-read a few times rather than once.
        setNotice(`Synchronisation started as ${result.execution}. It reads the sources bucket and records ` +
                  "its run below when it finishes — this list refreshes for the next two minutes.");
        [15, 45, 90, 120].forEach((secs) => setTimeout(reload, secs * 1000));
      } else {
        setNotice(result.unchanged
          ? "The source files are identical to the current release: run recorded, zero changes."
          : `Run ${result.sync_run_id}: ${result.status}.`);
      }
      reload();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <Breadcrumbs trail={[{ label: "Admin Console", to: "/admin" }, { label: "Reference Synchronisation" }]} />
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
          <ImpactReport report={runDetail.impact_report} />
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


/** The impact report, read as what it says rather than as JSON: one section
 * per catalogue level with its added, removed and renamed counts, the bridge
 * carry-forward, and the release it moved between. Anything unrecognised is
 * still shown, as text, so nothing the job recorded is hidden. */
function ImpactReport({ report }: { report: any }) {
  if (!report) return <p className="small muted">No impact recorded for this run.</p>;
  if (report.unchanged) {
    return <p className="small" data-testid="impact-unchanged">The source files were identical to release {report.release_label}: nothing changed.</p>;
  }
  const levels = ["l2", "l3", "l4", "offerings", "l2_aliases", "offering_l2_links"];
  const label: Record<string, string> = {
    l2: "Sub-capabilities (L2)", l3: "Platforms (L3)", l4: "Features (L4)", offerings: "Offerings",
    l2_aliases: "L2 aliases", offering_l2_links: "Offering-to-L2 links",
  };
  const count = (v: any) => (v == null ? 0 : typeof v === "number" ? v : Array.isArray(v) ? v.length : v.count ?? 0);
  const rest = Object.keys(report).filter((k) => !levels.includes(k) && !["bridges", "from_release", "to_release"].includes(k));
  return (
    <div data-testid="impact-report-sections">
      {(report.from_release || report.to_release) && (
        <p className="small">Release <b>{report.from_release ?? "?"}</b> → <b>{report.to_release ?? "?"}</b></p>
      )}
      <div className="impact-sections">
        {levels.filter((k) => report[k]).map((k) => (
          <div className="sec" key={k}>
            <div className="t">{label[k] ?? k}</div>
            <div className="row"><span>added</span><b>{count(report[k].added)}</b></div>
            <div className="row"><span>removed</span><b>{count(report[k].removed)}</b></div>
            {report[k].renamed && <div className="row"><span>renamed</span><b>{count(report[k].renamed)}</b></div>}
            {/* what moved, by name: a rename is the change a reviewer has to read */}
            {Array.isArray(report[k].renamed) && report[k].renamed.slice(0, 20).map((r: any, i: number) => (
              <div className="small muted" key={i} data-testid="impact-renamed">
                {r.sub_cap_id ?? r.l3_id}: {r.from} → {r.to}
              </div>
            ))}
            {Array.isArray(report[k].added?.sample) && report[k].added.sample.slice(0, 10).map((id: string) => (
              <div className="small muted" key={`a-${id}`}>+ {id}</div>
            ))}
            {Array.isArray(report[k].removed?.sample) && report[k].removed.sample.slice(0, 10).map((id: string) => (
              <div className="small muted" key={`r-${id}`}>− {id}</div>
            ))}
          </div>
        ))}
        {report.bridges && (
          <div className="sec">
            <div className="t">Reviewed bridges carried forward</div>
            {["platform", "group", "item"].map((k) => report.bridges[k] && (
              <div className="row" key={k}><span>{k}</span><b>{report.bridges[k].carried} carried · {report.bridges[k].stale} stale</b></div>
            ))}
            {report.bridges.retired_old_release_rows != null && (
              <div className="row"><span>old-release rows retired</span><b>{report.bridges.retired_old_release_rows}</b></div>
            )}
          </div>
        )}
      </div>
      {rest.length > 0 && (
        <details className="small muted" style={{ marginTop: "8px" }}>
          <summary>Everything else the job recorded</summary>
          <pre style={{ whiteSpace: "pre-wrap" }}>{JSON.stringify(Object.fromEntries(rest.map((k) => [k, report[k]])), null, 1)}</pre>
        </details>
      )}
    </div>
  );
}
