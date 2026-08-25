import { useParams } from "react-router-dom";
import { api } from "../api";
import { useLoad } from "../components/common";

/** Results (UI brief §5.5): scope hours, hours by role and platform, run id,
 * rule version and input hash for reproducibility. The financial panel is
 * present, disabled, and says version 2 — no sample figures. */
export default function Results() {
  const { revisionId } = useParams();
  const [revision] = useLoad<any>(() => api.get(`/api/revisions/${revisionId}`), [revisionId]);
  if (!revision) return <div>Loading…</div>;
  const run = revision.latest_run;

  return (
    <div>
      <h1>Results — revision {revision.revision_no}</h1>
      {!run && <div className="notice">No calculation run yet. Run Calculate in the workspace.</div>}
      {run && (
        <>
          <div className="stat-cards">
            <div className="stat">
              <div className="v" data-testid="scope-hours">{run.scope_hours}</div>
              <div className="k">Scope hours</div>
            </div>
            {Object.entries(run.hours_by_role ?? {}).map(([role, hours]) => (
              <div className="stat" key={role}>
                <div className="v">{hours as number}</div>
                <div className="k">{role}</div>
              </div>
            ))}
          </div>
          <h2>Hours by platform</h2>
          <table className="grid" style={{ maxWidth: 500 }}>
            <thead><tr><th>Platform</th><th>Hours</th></tr></thead>
            <tbody>
              {Object.entries(run.hours_by_platform ?? {}).map(([platform, hours]) => (
                <tr key={platform}><td>{platform}</td><td data-testid={`platform-hours-${platform}`}>{hours as number}</td></tr>
              ))}
            </tbody>
          </table>
          <p className="small muted" data-testid="run-provenance">
            Run {run.run_id} · rule {run.rule_version} · input hash <code>{run.input_hash}</code> — the same input always
            reproduces this result.
          </p>
        </>
      )}
      <h2>Timeline, staffing and financials</h2>
      <div className="disabled-panel" data-testid="v2-panel">
        Available in version 2. Version 1 resolves hours only — no rates, timeline, revenue, cost or margin.
      </div>
    </div>
  );
}
