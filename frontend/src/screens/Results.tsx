import { useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import type { Me } from "../App";
import { ErrorNotice, FactorLabel, Notice, TIER_LABELS, WARNING_LABELS, isFixedWithQuantity, startDownload, useLoad } from "../components/common";

/* the prototype's delivery phases: the shape of the version 2 timeline, shown
 * as the reserved structure it is — no invented weeks, no invented split */
const PHASES = ["Pre-Kickoff", "Discovery", "Sprint 0", "Build", "UAT", "Training", "Go Live", "Post Go-Live"];

/** Results, in the prototype's shape (UI brief §5.5): the bar you came in
 * through, the headline, the figures as cards, then hours by role and by
 * platform. Version 1 resolves hours only — the timeline and financial panel
 * is present, disabled, and says so, with no sample figures. */
export default function Results(_props: { me?: Me }) {
  const { estimateId, revisionId } = useParams();
  const nav = useNavigate();
  const [revision, reloadRevision, loadError] = useLoad<any>(() => api.get(`/api/revisions/${revisionId}`), [revisionId]);
  const [error, setError] = useState<any>(null);
  const [notice, setNotice] = useState<string | null>(null);
  // See Workspace: a failed load left this screen on "Loading…" for ever.
  if (loadError && !revision) {
    return (
      <div className="content">
        <ErrorNotice error={loadError} />
        <button className="secondary" onClick={() => { void reloadRevision(); }}>Try again</button>
      </div>
    );
  }
  if (!revision) return <div className="content">Loading…</div>;
  const run = revision.latest_run;
  const stale = !!revision.calculation_stale;
  const roles = Object.entries(run?.hours_by_role ?? {});
  const platforms = Object.entries(run?.hours_by_platform ?? {});

  return (
    <div>
      <div className="workbar">
        <button className="secondary" data-testid="back" aria-label="Back to the scope"
                onClick={() => nav(`/estimates/${estimateId}`)}>← Edit scope</button>
        <span className="name">Full estimate · revision {revision.revision_no}</span>
        <span className="client">{revision.lines.length} lines</span>
        <span className="spacer" />
        <button
          className="secondary"
          data-testid="export-full"
          onClick={async () => {
            setError(null);
            try {
              const job = await api.post(`/api/revisions/${revisionId}/export`);
              startDownload(job.download_url);
              setNotice(`Export recorded (${job.file_name}); the link expires in ${job.expires_in_seconds}s.`);
            } catch (e) {
              setError(e);
            }
          }}
        >
          Export to Excel
        </button>
        <RevisionActions revisionId={revisionId!} estimateId={estimateId!} revision={revision}
                         onError={setError} onNotice={setNotice} />
        <button className="secondary" data-testid="results-home" onClick={() => nav("/")}>My estimates</button>
      </div>

      <div className="results">
        <ErrorNotice error={error} onDismiss={() => setError(null)} />
        <Notice text={notice} onDismiss={() => setNotice(null)} />
        <div className="headline">
          {run
            ? `${run.scope_hours} hours of scope across ${platforms.length} ${platforms.length === 1 ? "platform" : "platforms"}`
            : "Not calculated yet"}
        </div>
        <p className="recap">
          {run
            ? "Resolved from each line's frozen snapshot — tier hours × quantity, or the adjusted hours where a reason was given."
            : "Run Calculate in the workspace; the result records its rule version and an input hash so the same input always reproduces it."}
        </p>
        {/* the same test the export refuses on: this run's input hash no longer
            matches the lines below it, so the figures are the old lines' */}
        {stale && (
          <div className="error-notice" data-testid="stale-run">
            These figures belong to an earlier calculation — the lines have changed since. Recalculate from the
            workspace before relying on or exporting them.
          </div>
        )}

        {run && (
          <>
            <div className="stat-cards">
              <div className="stat">
                <div className="k">SCOPE HOURS</div>
                <div className="v" data-testid="scope-hours">{run.scope_hours}</div>
              </div>
              {roles.map(([role, hours]) => (
                <div className="stat" key={role}>
                  <div className="k">{role.toUpperCase()}</div>
                  <div className="v">{hours as number}</div>
                </div>
              ))}
            </div>

            <div className="eyebrow quiet section">HOURS BY PLATFORM</div>
            <div className="panel">
              <table className="grid">
                <thead><tr><th>Platform</th><th>Hours</th></tr></thead>
                <tbody>
                  {platforms.map(([platform, hours]) => (
                    <tr key={platform}>
                      <td>{platform}</td>
                      <td data-testid={`platform-hours-${platform}`}>{hours as number}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* hours by resolved Productised Offering (PLAN.md §31.2.5): the
                offerings, then enabling / not productised / not resolved, so the
                column sums to the scope total. Hours only — version 1. */}
            <div className="eyebrow quiet section">HOURS BY PRODUCTISED OFFERING</div>
            <div className="panel">
              {revision.deal_offerings?.length > 0 && (
                <p className="small muted" data-testid="deal-offerings-note">
                  This deal is sold as {revision.deal_offerings.map((d: any) => d.offering_name + (d.is_lead ? " (lead)" : "")).join(", ")}.
                </p>
              )}
              <table className="grid">
                <thead><tr><th>Offering</th><th>Lines</th><th>Hours</th></tr></thead>
                <tbody>
                  {(revision.hours_by_offering ?? []).map((row: any) => (
                    <tr key={row.bucket} className={row.bucket === "NOT_PRODUCTISED" ? "warn" : ["ENABLING", "DELIVERY_SERVICES", "UNALLOCATED", "NOT_RESOLVED"].includes(row.bucket) ? "muted" : ""}
                        data-testid={`offering-row-${row.bucket}`}>
                      <td>
                        {row.label}
                        {row.off_header_lines > 0 && (
                          <div className="small warn">{row.off_header_lines} line{row.off_header_lines === 1 ? "" : "s"} not among this deal's offerings</div>
                        )}
                        {row.header_enabling_lines > 0 && (
                          <div className="small muted">{row.header_enabling_lines} shared-foundation line{row.header_enabling_lines === 1 ? "" : "s"} attributed here as enabling</div>
                        )}
                        {row.bucket === "UNALLOCATED" && (
                          <div className="small warn">set a lead offering on the deal to attribute these hours</div>
                        )}
                      </td>
                      <td>{row.lines}</td>
                      <td data-testid={`offering-hours-${row.bucket}`}>{Number(row.hours)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="eyebrow quiet section">LINES IN THIS REVISION</div>
            <div className="panel">
              <table className="grid">
                <thead>
                  {/* the figures sit together, as in the workbook: what is counted,
                      how many, and the hours it resolves to */}
                  <tr><th>Scope Item</th><th>Platform / Group</th><th>Offering</th><th>Role</th><th>Tier</th>
                      <th>Estimating Factor</th><th>Qty</th><th>Resolved Hours</th></tr>
                </thead>
                <tbody>
                  {revision.lines.map((l: any) => (
                    <tr key={l.line_id}>
                      <td>
                        <b>{l.si_id ?? "custom"}</b> {l.snap_template_name}
                        {l.adjustment_reason && (
                          <div className="small warn">override — {l.adjustment_reason}</div>
                        )}
                      </td>
                      <td>{l.snap_platform} / {l.snap_group}</td>
                      <td className="small">{l.offering_label}</td>
                      <td>{l.snap_role}</td>
                      <td>{TIER_LABELS[l.selected_complexity]}</td>
                      <td><FactorLabel value={l.snap_estimating_factor} /></td>
                      <td>
                        {l.quantity}
                        {isFixedWithQuantity(l.snap_estimating_factor, l.quantity) && (
                          <div className="small warn" data-testid={`results-fixed-qty-${l.line_no}`}>
                            fixed with quantity — review
                          </div>
                        )}
                      </td>
                      <td>{l.current_hours ?? l.resolved_hours ?? "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <p className="small muted" data-testid="run-provenance">
              Run {run.run_id} · rule {run.rule_version} · input hash <code>{run.input_hash}</code> — the same input always
              reproduces this result.
            </p>
          </>
        )}

        <div className="eyebrow quiet section">PHASES · VERSION 2</div>
        <div className="phasestrip" aria-hidden="true">
          {PHASES.map((p) => (
            <div className="phase" key={p}>
              <div className="nm">{p}</div>
              <div className="wk">— wks</div>
            </div>
          ))}
        </div>

        <div className="eyebrow quiet section">ROLE SUMMARY</div>
        <div className="panel">
          <table className="grid">
            <thead>
              <tr>
                <th>Role</th><th>Hours</th><th>Active weeks</th><th>Rate</th><th>Revenue</th>
              </tr>
            </thead>
            <tbody>
              {roles.map(([role, hours]) => (
                <tr key={role}>
                  <td>{role}</td>
                  <td>{hours as number}</td>
                  <td className="reserved">version 2</td>
                  <td className="reserved">version 2</td>
                  <td className="reserved">version 2</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="eyebrow quiet section">WEEK-BY-WEEK ALLOCATION · VERSION 2</div>
        <div className="disabled-panel">
          The allocation grid arrives with the timeline engine. Version 1 resolves hours; it does not spread them
          across weeks.
        </div>

        <div className="eyebrow quiet section">TIMELINE, STAFFING AND FINANCIALS</div>
        <div className="disabled-panel" data-testid="v2-panel">
          Available in version 2. Version 1 resolves hours only — no rates, timeline, revenue, cost or margin.
          The columns exist in the schema and stay empty until the rate card is agreed.
        </div>
      </div>
    </div>
  );
}

/** Validate and start a new revision: the revision's own lifecycle. There is no
 * submit-for-approval step — an estimate belongs to the person who built it, and
 * a sign-off nobody performs is worse than none because the interface implies one
 * happened (product owner, v1.3.2). */
function RevisionActions({ revisionId, estimateId, revision, onError, onNotice }: any) {
  const nav = useNavigate();
  const [warnings, setWarnings] = useState<any[] | null>(null);
  // IN FLIGHT, SO ONE CLICK IS ONE ACTION. "New revision" creates a row and
  // supersedes the one before it, and nothing stopped a second click landing
  // while the first was still out: two clicks made revision 2 AND revision 3,
  // the second immediately superseding the first, so the person arrived at a
  // workspace labelled "Revision 3" with a phantom revision in the history and
  // no explanation (PLAN.md §25).
  const [busy, setBusy] = useState(false);
  const run = async (fn: () => Promise<any>) => {
    if (busy) return null;
    setBusy(true);
    onError(null);
    try {
      return await fn();
    } catch (e) {
      onError(e);
      return null;
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <button className="secondary" data-testid="validate" disabled={busy} onClick={() => run(async () => {
        const v = await api.post(`/api/revisions/${revisionId}/validate`);
        setWarnings(v.warnings);
      })}>
        Validate
      </button>
      <button className="secondary" data-testid="new-revision" disabled={busy} onClick={() => run(async () => {
        await api.post(`/api/estimates/${estimateId}/revisions`);
        nav(`/estimates/${estimateId}`);
      })}>
        New revision
      </button>
      {warnings && (
        <div className="modal-backdrop" onClick={() => setWarnings(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()} data-testid="validation-summary">
            <h2>Validation</h2>
            {warnings.length === 0
              ? <p>Validation passed with no warnings.</p>
              : warnings.map((w: any, i: number) => (
                  <p key={i} className="warn" data-warning={w.warning}>
                    Line {w.line_no} ({w.si_id ?? "custom"}): {WARNING_LABELS[w.warning] ?? w.warning}
                  </p>
                ))}
            <div className="modal-foot">
              <button className="secondary" onClick={() => setWarnings(null)}>Close</button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
