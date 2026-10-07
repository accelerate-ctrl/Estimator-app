import { useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, api } from "../../api";
import { Breadcrumbs } from "../../App";
import { useLoad } from "../../components/common";
import { ConfirmDialog, DataTable, Drawer, Feedback, JsonBlock, PAGE, PageHeader, StatusPill, ago, useAction, useUrlFilters, when } from "../../console/components";

/** The job register (govern.job_run): every scheduled and triggered run, its
 * outcome and its summary; the nightly statistics can be run now. The
 * catalogue synchronisation keeps its own screen. The dataset snapshot is not
 * run from the app (product owner, 2026-10-05, PLAN.md §29): its card appears
 * only where it is scheduled, which is Production. */
export default function Jobs() {
  const f = useUrlFilters({ job_name: "", status: "" });
  const [data, reload, loadError] = useLoad<any>(() => api.get(`/api/admin/jobs?${f.query({ limit: PAGE, offset: f.offset })}`), [f.raw.toString()]);
  const { run, error, notice, busy, setError, setNotice } = useAction(reload);
  const [open, setOpen] = useState<any>(null);
  const [confirm, setConfirm] = useState<string | null>(null);
  const [answering, setAnswering] = useState<any>(null);
  const [note, setNote] = useState("");
  const [detail] = useLoad<any>(() => (open ? api.get(`/api/admin/jobs/${open.run_id}`) : Promise.resolve(null)), [open?.run_id]);

  /** Answer a failure: it leaves the Overview and stays here, on the record.
   * A blank reason is refused here and again by the server — a silenced
   * failure with no reason is the silence the register exists to prevent. */
  const answer = (runId: number, why: string) => run(
    () => api.post(`/api/admin/jobs/runs/${runId}/acknowledge`, { note: why }),
    () => `Run ${runId} answered. It stays in this register; it no longer asks for attention.`);

  const runNow = (name: string) => run(
    () => api.post(`/api/admin/jobs/${name}/run`, {}),
    (r: any) => r.mode === "job" ? `${name} started as ${r.execution}; its run appears here when it finishes.` : `${name} ran now (run ${r.run_id}).`);

  return (
    <div>
      <Breadcrumbs trail={[{ label: "Admin Console", to: "/admin" }, { label: "Jobs" }]} />
      <PageHeader eyebrow="SYSTEM" title="Jobs"
                  lede="Every job run and what it did." />
      <Feedback error={error ?? loadError} notice={notice} onDismissError={() => setError(null)} onDismissNotice={() => setNotice(null)} />

      <div className="jobcards">
        {(data?.health ?? []).map((j: any) => (
          <div className={`jobcard ${(j.status === "FAILED" || j.status === "STALE_RUNNING") && !j.acknowledged ? "bad" : ""}`} key={j.job_name} data-testid={`job-${j.job_name}`}>
            <div className="t">{j.job_name} <StatusPill value={j.status} /></div>
            <div className="s">{j.schedule}</div>
            <div className="s" data-testid={`job-last-${j.job_name}`}>{j.last_run ? `last ${ago(j.last_run.started_at)} by ${j.last_run.actor}${j.last_run.as_step_of ? ` (as the last step of ${j.last_run.as_step_of}, run ${j.last_run.run_id})` : ""}` : "never run here"}</div>
            {j.acknowledged && (
              <div className="s" data-testid={`job-answered-${j.job_name}`}>
                answered by {j.acknowledged.by} {ago(j.acknowledged.at)} — “{j.acknowledged.note}”
              </div>
            )}
            {(j.job_name === "insight-nightly" || j.job_name === "custom-scope-scout") && (
              <button className="secondary compact" disabled={busy} onClick={() => setConfirm(j.job_name)} data-testid={`job-run-${j.job_name}`}>Run now</button>
            )}
            {j.job_name === "custom-scope-scout" && <Link className="small" to="/admin/candidates?scouted=true">what it proposed</Link>}
            {j.job_name === "catalogue-sync" && <Link className="small" to="/admin/sync">run from Reference Synchronisation</Link>}
            {j.job_name === "scope-item-import" && <Link className="small" to="/admin/scope-items/import">runs when an import is committed</Link>}
          </div>
        ))}
      </div>

      <div className="filterbar">
        <select value={f.get("job_name")} onChange={(e) => f.set("job_name", e.target.value)}>
          <option value="">Every job</option>
          {/* the jobs this environment has, as the cards above list them */}
          {(data?.health ?? []).map((j: any) => <option key={j.job_name}>{j.job_name}</option>)}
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
                   { key: "acknowledged_at", label: "Answered", render: (r: any) => (
                       r.acknowledged_at
                         ? <span className="small" title={r.acknowledged_note}>{r.acknowledged_by} · {ago(r.acknowledged_at)}</span>
                         : r.status === "SUCCEEDED"
                           ? <span className="small muted">—</span>
                           : <button className="secondary compact" disabled={busy}
                                     onClick={(e) => { e.stopPropagation(); setNote(""); setAnswering(r); }}
                                     data-testid={`job-answer-${r.run_id}`}>Answer…</button>
                     ) },
                 ]} />
      <Drawer open={!!open} onClose={() => setOpen(null)} title={open ? `Run ${open.run_id} · ${open.job_name}` : ""} wide>
        {detail ? <JsonBlock value={detail} /> : <div className="small muted">Loading…</div>}
      </Drawer>
      <ConfirmDialog open={!!answering} title={answering ? `Answer run ${answering.run_id} · ${answering.job_name}?` : ""}
                     confirmLabel="Answer it" testid="job-answer"
                     body={<>
                       <p>
                         This failure stops asking for attention on the Overview. It is not deleted and not hidden:
                         it stays in this register with your name on it, and the audit ledger records that you
                         answered it. {answering?.status === "RUNNING" && <>This run never finished, so answering it is what closes it.</>}
                       </p>
                       <label className="small" htmlFor="job-answer-note">Why is this failure answered?</label>
                       <textarea id="job-answer-note" rows={3} value={note} onChange={(e) => setNote(e.target.value)}
                                 placeholder="e.g. the instance stopped mid-run overnight; the import was re-run and published"
                                 data-testid="job-answer-note" />
                     </>}
                     onConfirm={() => {
                       if (!note.trim()) { setError(new ApiError(422, { code: "REASON_REQUIRED", rule: "Say why this failure is answered." })); return; }
                       const r = answering; setAnswering(null); answer(r.run_id, note.trim());
                     }}
                     onCancel={() => setAnswering(null)} />
      <ConfirmDialog open={!!confirm} title={`Run ${confirm} now?`} confirmLabel="Run it"
                     body={confirm === "custom-scope-scout"
                       ? "The scout reads every custom line across everyone's estimates, clusters the ones that share a Platform, Group and name, and proposes a library candidate where five or more estimates agree. It changes no estimate and no master row; a person decides every candidate."
                       : "The nightly statistics recompute per-item usage, co-occurrence and the pattern-change queue from the saved estimates, then run the custom-scope scout. It changes no estimate and no master row."}
                     onConfirm={() => { const n = confirm!; setConfirm(null); runNow(n); }} onCancel={() => setConfirm(null)} testid="job-confirm" />
    </div>
  );
}
