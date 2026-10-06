import { useState } from "react";
import { api } from "../api";
import { Breadcrumbs } from "../App";
import { ErrorNotice, useLoad } from "../components/common";
import { Pager, paged } from "../components/Pager";

/** Data Quality (UI brief §5.10): cards per view with counts, expanding to
 * tables; blanks are reported, never filled; each issue names its owner. */
const OWNERS: Record<string, string> = {
  v_blank_estimating_factor: "Administrator — populate when the business knows the quantity driver; blanks are never filled by the application",
  v_si_prefix_platform_mismatch: "Informational — a corrected Platform keeps its identifier",
  v_platforms_without_l3: "Administrator, on Capability Mapping Review — propose and approve the Platform bridge",
  v_groups_without_l4: "Administrator, on Capability Mapping Review — bridge the Group's L4 rows",
  v_items_without_capability: "Administrator, on Capability Mapping Review — bridge or classify NO_CAPABILITY_LINK",
  v_items_without_offering_link: "Administrator, on Offering Mapping Review — the item has no offering decision in any state; decide it",
  v_offering_link_contradicts_catalogue: "Informational — an approved decision the catalogue's own derivation does not reach; the decision stands, the evidence is there for an SME",
  v_offering_link_on_inactive_gap: "Administrator, on Offering Mapping Review — a live gap decision names a cluster a later contract retired; replace it with a decision on an active cluster",
  v_offering_link_off_stack: "Administrator, on Platforms — a live link sits outside the offering's GTM tech stack; register the Platform or replace the decision",
  v_classification_overrides_bridge: "Administrator — the classification wins over the Group's bridge; on Scope Item Maintenance either clear the classification or leave it and say why",
  v_pending_review: "The corresponding review queue",
  v_l4_duplicate_triples: "Catalogue owner — duplicate feature rows in the source; corrected through the next release",
  v_failed_sync_runs: "Administrator — investigate and re-run the synchronisation",
};

export default function DataQuality() {
  const [data, , error] = useLoad<any>(() => api.get("/api/data-quality"), []);
  const [open, setOpen] = useState<string | null>(null);
  const [offset, setOffset] = useState(0);
  if (error) return <ErrorNotice error={error} />;
  if (!data) return <div>Loading…</div>;
  return (
    <div>
      <Breadcrumbs trail={[{ label: "Admin Console", to: "/admin" }, { label: "Data Quality" }]} />
      <h1>Data Quality</h1>
      <p className="muted small">Blanks are reported, never filled; absence becomes a reviewed state, not a gap.</p>
      <div className="stat-cards">
        {Object.entries(data).map(([view, v]: [string, any]) => (
          <div className="stat" key={view} style={{ cursor: "pointer" }} onClick={() => { setOpen(open === view ? null : view); setOffset(0); }}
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
          {data[open].count > data[open].rows.length && (
            <p className="small muted">{data[open].count} in all; the first {data[open].rows.length} are listed here.</p>
          )}
          <Pager total={data[open].rows.length} offset={offset} onOffset={setOffset} noun="rows" testid="pager-dq" />
          <table className="grid">
            <thead>
              <tr>{Object.keys(data[open].rows[0] ?? { empty: "" }).map((k) => <th key={k}>{k}</th>)}</tr>
            </thead>
            <tbody data-testid={`dq-rows-${open}`}>
              {paged(data[open].rows as any[], offset).map((r: any, i: number) => (
                <tr key={i}>{Object.values(r).map((v: any, j) => <td key={j} className="small">{String(v ?? "—")}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
