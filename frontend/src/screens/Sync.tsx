import { useEffect, useState } from "react";
import { api } from "../api";
import { Breadcrumbs } from "../App";
import { Badge, ErrorNotice, Notice, useLoad, dialogs } from "../components/common";

/** Reference Synchronisation (UI brief §5.11): releases with checksums, runs
 * with status, the latest impact report; running requires confirmation. */
/** The newest capability run this screen knows about, or 0. */
const newestRun = (d: any) =>
  (d?.capability_runs ?? []).reduce((n: number, r: any) => Math.max(n, r.sync_run_id), 0);

/** How the run reads once it lands. */
function outcome(run: any): string {
  if (!run) return "";
  if (run.status === "FAILED") return `Run ${run.sync_run_id} FAILED — open its impact report below for the reason.`;
  const unchanged = run.impact_report?.unchanged;
  return `Run ${run.sync_run_id}: ${run.status}.` +
    (unchanged ? " The source files were identical to the current release, so nothing changed." : "");
}

// The job stages four Pillar workbooks from a bucket mount, which takes minutes,
// and its run row is only visible when it commits at the very end — so there is
// nothing to show in between except the fact that it is still going. Watch long
// enough to outlast a slow run rather than giving up while it works.
const WATCH_LIMIT_MS = 15 * 60 * 1000;
const WATCH_EVERY_MS = 10 * 1000;

export default function Sync() {
  const [data, reload, loadError] = useLoad<any>(() => api.get("/api/sync/runs"), []);
  // the Pillar files the job will read, and whether they are the current release's
  const [sources, reloadSources] = useLoad<any>(() => api.get("/api/sync/sources"), []);
  const [error, setError] = useState<any>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [openRun, setOpenRun] = useState<number | null>(null);
  // set while a job we started has not yet recorded its run
  const [watch, setWatch] = useState<{ since: number; baseline: number; execution: string } | null>(null);
  const [now, setNow] = useState(Date.now());
  const [runDetail] = useLoad<any>(
    () => (openRun ? api.get(`/api/sync/runs/${openRun}`) : Promise.resolve(null)), [openRun]);

  // re-read the list while we are waiting, and keep the elapsed time honest
  useEffect(() => {
    if (!watch) return;
    const poll = setInterval(reload, WATCH_EVERY_MS);
    const tick = setInterval(() => setNow(Date.now()), 1000);
    return () => { clearInterval(poll); clearInterval(tick); };
  }, [watch]);

  // the run has landed (or it has taken so long that saying so is the honest thing)
  useEffect(() => {
    if (!watch || !data) return;
    const newest = newestRun(data);
    if (newest > watch.baseline) {
      setWatch(null);
      setNotice(outcome((data.capability_runs ?? []).find((r: any) => r.sync_run_id === newest)));
    } else if (Date.now() - watch.since > WATCH_LIMIT_MS) {
      setWatch(null);
      setNotice(`The synchronisation job ${watch.execution} has not recorded a run after 15 minutes. ` +
                "It may still be going, or it may have failed before it could write anything — " +
                "infra/scripts/admincheck.sh reads its log.");
    }
  }, [data, watch]);

  const trigger = async (kind: "capability" | "offering") => {
    if (!await dialogs.confirm(`Run the ${kind} synchronisation now? A changed release is applied whole or not at all.`)) return;
    setBusy(true);
    setError(null);
    try {
      const baseline = newestRun(data);
      const result = await api.post(`/api/sync/${kind}`);
      if (result.mode === "job") {
        // In the cloud the synchronisation is the catalogue-sync Cloud Run job,
        // reading the sources bucket as the jobs account. It commits — and so
        // becomes visible here — only when it finishes, several minutes later.
        setNotice(null);
        setWatch({ since: Date.now(), baseline, execution: result.execution });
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

  const waited = watch ? Math.floor((now - watch.since) / 1000) : 0;

  return (
    <div>
      <Breadcrumbs trail={[{ label: "Admin Console", to: "/admin" }, { label: "Reference Synchronisation" }]} />
      <h1>Reference Synchronisation</h1>
      <ErrorNotice error={error ?? loadError} onDismiss={() => setError(null)} />
      <Notice text={notice} onDismiss={() => setNotice(null)} />
      <p>
        <button className="primary" disabled={busy || !!watch} onClick={() => trigger("capability")} data-testid="run-capability-sync">
          Run capability synchronisation
        </button>{" "}
        <button className="secondary" disabled={busy || !!watch} onClick={() => trigger("offering")} data-testid="run-offering-sync">
          Run offering synchronisation
        </button>
      </p>
      <div className="card" data-testid="sync-sources">
        <div className="eyebrow quiet">
          THE SOURCE FILES · {sources ? (sources.mode === "bucket" ? `bucket ${sources.bucket}` : sources.dir) : "…"}
          {sources && <> · {sources.complete ? "all four Pillar files present" : <span className="warn">{sources.pillar_files} of 4 Pillar files present</span>}</>}
          <button className="linklike" onClick={() => reloadSources()} style={{ marginLeft: 8 }}>refresh</button>
        </div>
        {sources?.error && <p className="small warn">The bucket could not be read: {sources.error}</p>}
        <table className="grid">
          <thead><tr><th>File</th><th>Size</th><th>In the current release</th><th>Matches it</th></tr></thead>
          <tbody>
            {(sources?.files ?? []).map((f: any) => (
              <tr key={f.name} data-testid={`sync-source-${f.name}`}>
                <td className="small">{f.name}</td>
                <td className="small">{f.size ? `${(f.size / 1024 / 1024).toFixed(1)} MB` : "—"}</td>
                <td className="small">{f.recorded ? "yes" : <span className="warn">no — a new release</span>}</td>
                <td className="small">{f.matches_release === null ? <span className="muted">not checked here</span> : f.matches_release ? "identical" : <span className="warn">changed</span>}</td>
              </tr>
            ))}
            {sources && sources.files.length === 0 && <tr><td colSpan={4} className="small warn">No files. The job records a validation failure naming the missing file until the four Pillar workbooks are copied in.</td></tr>}
          </tbody>
        </table>
      </div>

      {watch && (
        <div className="service-note small" data-testid="sync-running">
          <b>Synchronisation running</b> — {Math.floor(waited / 60)}m {String(waited % 60).padStart(2, "0")}s elapsed.
          <div className="muted">
            The job reads the four Pillar workbooks from the sources bucket and records its run only when it finishes,
            which usually takes three to five minutes. This page is checking every ten seconds and will say what the run
            concluded. Execution <code>{watch.execution.split("/").pop()}</code>.
          </div>
        </div>
      )}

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
