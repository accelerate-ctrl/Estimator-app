import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../api";
import { Breadcrumbs } from "../../App";
import { useLoad } from "../../components/common";
import { ConfirmDialog, DataTable, Drawer, Feedback, JsonBlock, PAGE, PageHeader, StatusPill, ago, useAction, useUrlFilters, when } from "../../console/components";

/** The job register (govern.job_run): every scheduled and triggered run, its
 * outcome and its summary; the nightly statistics and the dataset snapshot can
 * be run now. The catalogue synchronisation keeps its own screen. */
export default function Jobs() {
  const f = useUrlFilters({ job_name: "", status: "" });
  const [data, reload, loadError] = useLoad<any>(() => api.get(`/api/admin/jobs?${f.query({ limit: PAGE, offset: f.offset })}`), [f.raw.toString()]);
  const { run, error, notice, busy, setError, setNotice } = useAction(reload);
  const [open, setOpen] = useState<any>(null);
  const [confirm, setConfirm] = useState<string | null>(null);
  const [detail] = useLoad<any>(() => (open ? api.get(`/api/admin/jobs/${open.run_id}`) : Promise.resolve(null)), [open?.run_id]);

  const runNow = (name: string) => run(
    () => api.post(`/api/admin/jobs/${name}/run`, { allow_nonprod: true }),
    (r: any) => r.mode === "job" ? `${name} started as ${r.execution}; its run appears here when it finishes.` : `${name} ran now (run ${r.run_id}).`);

  return (
    <div>
      <Breadcrumbs trail={[{ label: "Admin Console", to: "/admin" }, { label: "Jobs" }]} />
      <PageHeader eyebrow="SYSTEM" title="Jobs"
                  lede={<>Every run of the three scheduled jobs and every spreadsheet import, with what it did. A job that dies leaves a run marked running with no finish; the health strip flags it. The catalogue synchronisation is run from <Link to="/admin/sync">Reference Synchronisation</Link>.</>} />
      <Feedback error={error ?? loadError} notice={notice} onDismissError={() => setError(null)} onDismissNotice={() => setNotice(null)} />

      <div className="jobcards">
        {(data?.health ?? []).map((j: any) => (
          <div className={`jobcard ${j.status === "FAILED" || j.status === "STALE_RUNNING" ? "bad" : ""}`} key={j.job_name} data-testid={`job-${j.job_name}`}>
            <div className="t">{j.job_name} <StatusPill value={j.status} /></div>
            <div className="s">{j.schedule}</div>
            <div className="s">{j.last_run ? `last ${ago(j.last_run.started_at)} by ${j.last_run.actor}` : "never run here"}</div>
            {["insight-nightly", "dataset-snapshot"].includes(j.job_name) && (
              <button className="secondary compact" disabled={busy} onClick={() => setConfirm(j.job_name)} data-testid={`job-run-${j.job_name}`}>Run now</button>
            )}
            {j.job_name === "catalogue-sync" && <Link className="small" to="/admin/sync">run from Reference Synchronisation</Link>}
            {j.job_name === "scope-item-import" && <Link className="small" to="/admin/scope-items/import">runs when an import is committed</Link>}
          </div>
        ))}
      </div>

      <div className="filterbar">
        <select value={f.get("job_name")} onChange={(e) => f.set("job_name", e.target.value)}>
          <option value="">Every job</option>
          {["catalogue-sync", "insight-nightly", "dataset-snapshot", "scope-item-import"].map((n) => <option key={n}>{n}</option>)}
        </select>
        <select value={f.get("status")} onChange={(e) => f.set("status", e.target.value)}>
          <option value="">Any status</option><option>RUNNING</option><option>SUCCEEDED</option><option>FAILED</option>
        </select>
      </div>
      <DataTable testid="jobs-table" rows={data?.runs} total={data?.total} offset={f.offset} onOffset={f.setOffset} error={loadError}
                 rowKey={(r: any) => String(r.run_id)} onRowClick={(r: any) => setOpen(r)} activeKey={open ? String(open.run_id) : null}
                 empty="No runs recorded yet — the register starts with this release."
                 columns={[
                   { key: "started_at", label: "Started", render: (r: any) => <span className="small">{when(r.started_at)}</span> },
                   { key: "job_name", label: "Job" },
                   { key: "status", label: "Status", render: (r: any) => <StatusPill value={r.status} /> },
                   { key: "seconds", label: "Duration", className: "num", render: (r: any) => r.seconds != null ? `${Math.round(r.seconds)} s` : "—" },
                   { key: "actor", label: "Actor", render: (r: any) => <span className="small">{r.actor} <span className="muted">· {r.channel}</span></span> },
                   { key: "error", label: "Error", render: (r: any) => <span className="small bad">{r.error ?? ""}</span> },
                 ]} />
      <Drawer open={!!open} onClose={() => setOpen(null)} title={open ? `Run ${open.run_id} · ${open.job_name}` : ""} wide>
        {detail ? <JsonBlock value={detail} /> : <div className="small muted">Loading…</div>}
      </Drawer>
      <ConfirmDialog open={!!confirm} title={`Run ${confirm} now?`} confirmLabel="Run it"
                     body={confirm === "dataset-snapshot"
                       ? "The dataset snapshot writes a pseudonymised extract of every saved line to the datasets store and registers it. Outside Production this is a test extract."
                       : "The nightly statistics recompute per-item usage, co-occurrence and the pattern-change queue from the saved estimates. It changes no estimate and no master row."}
                     onConfirm={() => { const n = confirm!; setConfirm(null); runNow(n); }} onCancel={() => setConfirm(null)} testid="job-confirm" />
    </div>
  );
}
