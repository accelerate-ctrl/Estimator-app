import { api } from "../../api";
import { Breadcrumbs } from "../../App";
import { useLoad } from "../../components/common";
import { DataTable, Feedback, PageHeader, when } from "../../console/components";
import { HistoryList } from "./estimating";

/** Admin › Estimating › History (TRD-V2-ADM-006): every rule set and rate card with who
 * published it, when, the note, the diff from the previous version and the number recalculated;
 * the runs by version; and "Estimates on older rules", which is 0 after every publication. */
export default function EstimatingHistory() {
  const [rules, , e1] = useLoad<any>(() => api.get("/api/admin/estimating/rules"), []);
  const [cards, , e2] = useLoad<any>(() => api.get("/api/admin/estimating/rate-cards"), []);
  const [runs, , e3] = useLoad<any>(() => api.get("/api/admin/estimating/runs"), []);
  const older: any[] = runs?.open_on_older_versions ?? [];
  return (
    <div data-testid="est-history">
      <Breadcrumbs trail={[{ label: "Admin Console", to: "/admin" }, { label: "Estimating · History" }]} />
      <PageHeader eyebrow="ESTIMATING" title="History"
                  lede="Every published rule set and rate card, the note it was published with, what changed from the version before, and how many open estimates it recalculated. Nothing here is edited: a published version is history." />
      <Feedback error={e1 ?? e2 ?? e3} notice={null} />
      <div className="tiles">
        <div className="stat" data-testid="est-history-rules-count"><div className="v">{rules?.history?.length ?? "…"}</div><div className="k">rule sets · active {runs?.active_rule_version ?? "…"}</div></div>
        <div className="stat" data-testid="est-history-cards-count"><div className="v">{cards?.history?.length ?? "…"}</div><div className="k">rate cards · active {runs?.active_rate_card_version ?? "…"}</div></div>
        <div className="stat" data-testid="est-older"><div className="v">{runs?.estimates_on_older_rules ?? "…"}</div><div className="k">estimates on older rules</div></div>
      </div>
      {older.length > 0 && (
        <div className="card" data-testid="est-older-list">
          <div className="eyebrow quiet">OPEN ESTIMATES CALCULATED ON OLDER VERSIONS · RECALCULATED AT THE NEXT PUBLICATION OR BY THEIR OWNER</div>
          <ul className="small">{older.map((o: any) => <li key={o.revision_id}><b>{o.estimate_name}</b> revision {o.revision_no} · {o.owner} · {o.rule_version} / {o.rate_card_version ?? "no rate card"}</li>)}</ul>
        </div>
      )}
      <div className="eyebrow quiet section">RULE SETS</div>
      <HistoryList rows={rules?.history ?? []} kind="rules" />
      <div className="eyebrow quiet section">RATE CARDS</div>
      <HistoryList rows={cards?.history ?? []} kind="card" />
      <div className="eyebrow quiet section">CALCULATION RUNS BY VERSION</div>
      <DataTable testid="est-runs" dense rows={runs?.by_version ?? []} rowKey={(r: any) => `${r.rule_version}|${r.rate_card_version}|${r.triggered_by}`} empty="No run yet."
                 columns={[
                   { key: "rule", label: "Rule set", render: (r: any) => <b>{r.rule_version}</b> },
                   { key: "card", label: "Rate card", render: (r: any) => r.rate_card_version ?? <span className="muted">none (version 1)</span> },
                   { key: "trigger", label: "Triggered by", render: (r: any) => <span className="small">{r.triggered_by}</span> },
                   { key: "runs", label: "Runs", render: (r: any) => <>{r.runs} <span className="small muted">on {r.revisions} revision(s)</span></> },
                   { key: "when", label: "First → last", render: (r: any) => <span className="small muted">{when(r.first_run_at)} → {when(r.last_run_at)}</span> },
                 ]} />
    </div>
  );
}
