import { useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import { useLoad } from "../components/common";

/** Results, in the prototype's shape (UI brief §5.5): the bar you came in
 * through, the headline, the figures as cards, then hours by role and by
 * platform. Version 1 resolves hours only — the timeline and financial panel
 * is present, disabled, and says so, with no sample figures. */
export default function Results() {
  const { estimateId, revisionId } = useParams();
  const nav = useNavigate();
  const [revision] = useLoad<any>(() => api.get(`/api/revisions/${revisionId}`), [revisionId]);
  if (!revision) return <div className="content">Loading…</div>;
  const run = revision.latest_run;
  const roles = Object.entries(run?.hours_by_role ?? {});
  const platforms = Object.entries(run?.hours_by_platform ?? {});

  return (
    <div>
      <div className="workbar">
        <button className="secondary" onClick={() => nav(`/estimates/${estimateId}`)}>← Edit scope</button>
        <span className="name">Full estimate · revision {revision.revision_no}</span>
        <span className="client">{revision.lines.length} lines</span>
        <span className="spacer" />
        <button className="secondary" onClick={() => nav("/")}>My estimates</button>
      </div>

      <div className="results">
        <div className="headline">
          {run ? `${run.scope_hours} hours of scope across ${platforms.length} platforms` : "Not calculated yet"}
        </div>
        <p className="recap">
          {run
            ? "Resolved from each line's frozen snapshot — tier hours × quantity, or the adjusted hours where a reason was given."
            : "Run Calculate in the workspace; the result records its rule version and an input hash so the same input always reproduces it."}
        </p>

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

            <div className="eyebrow quiet section">LINES IN THIS REVISION</div>
            <div className="panel">
              <table className="grid">
                <thead>
                  <tr><th>Scope Item</th><th>Platform / Group</th><th>Role</th><th>Tier</th><th>Qty</th><th>Hours</th></tr>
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
                      <td>{l.snap_role}</td>
                      <td>{["", "Low", "Moderate", "High"][l.selected_complexity]}</td>
                      <td>{l.quantity}</td>
                      <td>{l.resolved_hours ?? "—"}</td>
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

        <div className="eyebrow quiet section">TIMELINE, STAFFING AND FINANCIALS</div>
        <div className="disabled-panel" data-testid="v2-panel">
          Available in version 2. Version 1 resolves hours only — no rates, timeline, revenue, cost or margin.
          The columns exist in the schema and stay empty until the rate card is agreed.
        </div>
      </div>
    </div>
  );
}
