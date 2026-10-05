import { api } from "../api";
import { Badge, BlankAware, METHOD_LABELS, TIER_LABELS, decisionLabel, useLoad } from "./common";

/** The trace panel (UI brief §5.3): Source — the 13 fields verbatim under
 * "From the GSIM" with blank markers; Capability — L1→L2 rows with the L3
 * platform as Justification, feature names as Evidence and the basis;
 * Offerings — display order, alignment, classification when absent. */
export default function TracePanel({ siId, onClose }: { siId: string; onClose: () => void }) {
  const [item, , itemError] = useLoad<any>(() => api.get(`/api/scope-items/${siId}`), [siId]);
  const [caps] = useLoad<any>(() => api.get(`/api/scope-items/${siId}/capabilities`), [siId]);
  const [offs] = useLoad<any>(() => api.get(`/api/scope-items/${siId}/offerings`), [siId]);
  if (itemError) return <div className="trace-panel error-notice">{itemError.message}</div>;
  if (!item) return <div className="trace-panel">Loading…</div>;

  const source: Array<[string, string | null]> = [
    ["SI_ID", item.si_id],
    ["Platform", item.platform_name],
    ["Scope Item Group Name", item.group_name],
    ["Scope Item Template Name", item.template_name],
    ["Description", item.description],
    ["Assumptions", item.assumptions],
    ["Estimating Factor", item.estimating_factor],
    ["Role", item.role_name],
    // the source column names, kept verbatim because this block is the source
    // row — with the complexity tier named alongside so that "Level 3" here is
    // never read as the L3 platform two headings below
    [`Level 1 Hours (${TIER_LABELS[1]} complexity)`, String(item.level_1_hours)],
    [`Level 2 Hours (${TIER_LABELS[2]} complexity)`, String(item.level_2_hours)],
    [`Level 3 Hours (${TIER_LABELS[3]} complexity)`, String(item.level_3_hours)],
    ["Scoping Guidance", item.scoping_guidance],
    ["Scoping Questions", item.scoping_questions],
  ];

  return (
    <div className="trace-panel" data-testid="trace-panel">
      <div style={{ display: "flex", justifyContent: "space-between" }}>
        <h3>{item.si_id}</h3>
        <button className="secondary" onClick={onClose}>
          Close
        </button>
      </div>
      <Badge status={item.linkage_status} />

      <h4>From the GSIM (source, verbatim)</h4>
      {source.map(([k, v]) => (
        <div className="field" key={k}>
          <div className="k">{k}</div>
          <div>
            <BlankAware value={v} />
          </div>
        </div>
      ))}

      <h4>Capability (release {item.release_label})</h4>
      {caps && caps.capabilities.length === 0 && (
        <div className="muted" data-testid="no-capability">
          {item.capability_classification ? (
            <Badge status={item.capability_classification} />
          ) : (
            "No approved capability linkage yet."
          )}
        </div>
      )}
      {caps?.capabilities.map((c: any) => (
        <div className="field" key={`${c.sub_cap_id}-${c.l3_id}`} data-testid="capability-row">
          <div>
            <b>{c.l1_key}</b> {c.l1_name}
          </div>
          <div>
            <b>{c.sub_cap_id}</b> {c.sub_cap_name}
          </div>
          <div className="small">
            <span className="k">Justification&nbsp;</span>
            <span data-testid="l3-justification">
              {c.l3_id} — {c.l3_platform_name}
            </span>
          </div>
          <div className="small">
            <span className="k">Evidence&nbsp;</span>
            <span data-testid="l4-evidence">{c.evidence_features.join("; ")}</span>
          </div>
          <div className="small muted">
            Basis: {c.basis === "ITEM_SUBSET" ? "the item's own mapping" : "inherited from the Group"}
          </div>
        </div>
      ))}

      <h4>Offerings</h4>
      {/* The direct, reviewed decision (migration 0016, PLAN.md §31.2.8): the
          label first, then the offering rows it delivers — primary first — and
          the catalogue's own derivation folded underneath as evidence. */}
      {offs?.decision && (
        <div className="offering-decision small" data-testid="offering-decision">
          <b>{decisionLabel(offs.decision)}</b>
          {offs.decision.link_status && (
            <div className="muted">
              {offs.decision.confidence && <>confidence {offs.decision.confidence} · </>}
              {METHOD_LABELS[offs.decision.method] ?? offs.decision.method}
              {offs.decision.rule_id && <> · rule {offs.decision.rule_id}</>}
              {offs.decision.reviewed_by && offs.decision.reviewed_by !== "autolink" && <> · confirmed by {offs.decision.reviewed_by}</>}
            </div>
          )}
        </div>
      )}
      {offs && offs.offerings.length === 0 && !offs.decision?.link_status && (
        <div className="muted">
          {item.offering_classification ? <Badge status={item.offering_classification} /> : "No offering decision yet."}
        </div>
      )}
      {offs?.offerings.map((o: any) => (
        <div className="field" key={o.offering_id} data-testid="offering-row">
          <b>{o.offering_id}</b> {o.offering_name} {o.is_primary && <span className="badge approved">primary</span>}
          <div className="small muted">
            {o.is_primary ? "delivers" : "also delivers"} {o.capability_name}
            {o.capability_ids?.length > 1 && <> (+{o.capability_ids.length - 1} more)</>}
          </div>
        </div>
      ))}
      {offs?.catalogue_evidence?.length > 0 && (
        <details className="small">
          <summary className="muted">Catalogue evidence · {offs.catalogue_evidence.length} offerings the sub-capability matrix reaches</summary>
          {offs.catalogue_evidence.map((e: any) => (
            <div className="small muted" key={e.catalogue_offering_id}>
              {e.offering_name} <span className="siid">{e.catalogue_offering_id}</span> · overlap {e.overlap_count}/{e.item_l2_count} · {e.alignment_status}
            </div>
          ))}
        </details>
      )}
    </div>
  );
}
