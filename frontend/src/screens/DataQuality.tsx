import { useState } from "react";
import { api } from "../api";
import { Breadcrumbs } from "../App";
import { ErrorNotice, useLoad } from "../components/common";

/** Data Quality (UI brief §5.10): cards per view with counts, expanding to
 * tables; blanks are reported, never filled; each issue names its owner. */
const OWNERS: Record<string, string> = {
  v_blank_estimating_factor: "GSIM Steward — populate when the business knows the quantity driver",
  v_si_prefix_platform_mismatch: "Informational — a corrected Platform keeps its identifier",
  v_platforms_without_l3: "Capability Mapping Reviewer — propose and approve the Platform bridge",
  v_groups_without_l4: "Capability Mapping Reviewer — bridge the Group's L4 rows",
  v_items_without_capability: "Capability Mapping Reviewer — bridge or classify NO_CAPABILITY_LINK",
  v_items_without_offering: "Productised Offering Owner — classify or record an exception",
  v_pending_review: "The corresponding review queue",
  v_l4_duplicate_triples: "Capability Catalogue Owner — duplicate feature rows in the source",
  v_failed_sync_runs: "Administrator — investigate and re-run the synchronisation",
};

export default function DataQuality() {
  const [data, , error] = useLoad<any>(() => api.get("/api/data-quality"), []);
  const [open, setOpen] = useState<string | null>(null);
  if (error) return <ErrorNotice error={error} />;
  if (!data) return <div>Loading…</div>;
  return (
    <div>
      <Breadcrumbs trail={[{ label: "Administration", to: "/admin" }, { label: "Data Quality" }]} />
      <h1>Data Quality</h1>
      <p className="muted small">Blanks are reported, never filled; absence becomes a reviewed state, not a gap.</p>
      <div className="stat-cards">
        {Object.entries(data).map(([view, v]: [string, any]) => (
          <div className="stat" key={view} style={{ cursor: "pointer" }} onClick={() => setOpen(open === view ? null : view)}
               data-testid={`dq-${view}`}>
            <div className="v">{v.count}</div>
            <div className="k">{view.replace("v_", "").replaceAll("_", " ")}</div>
          </div>
        ))}
      </div>
      {open && (
        <div>
          <h2>{open.replace("v_", "").replaceAll("_", " ")}</h2>
          <p className="small warn">Owner: {OWNERS[open]}</p>
          <table className="grid">
            <thead>
              <tr>{Object.keys(data[open].rows[0] ?? { empty: "" }).map((k) => <th key={k}>{k}</th>)}</tr>
            </thead>
            <tbody data-testid={`dq-rows-${open}`}>
              {data[open].rows.slice(0, 200).map((r: any, i: number) => (
                <tr key={i}>{Object.values(r).map((v: any, j) => <td key={j} className="small">{String(v ?? "—")}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
