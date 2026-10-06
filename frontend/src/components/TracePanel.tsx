import { api } from "../api";
import ScopeItemRecord from "./ScopeItemRecord";
import { Badge, METHOD_LABELS, VERDICT_LABELS, decisionLabel, useLoad } from "./common";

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

  return (
    <div className="trace-panel" data-testid="trace-panel">
      <div style={{ display: "flex", justifyContent: "space-between" }}>
        <h3>{item.si_id}</h3>
        <button className="secondary" onClick={onClose}>
          Close
        </button>
      </div>

      <h4>From the GSIM (source, verbatim)</h4>
      {/* the thirteen fields as one record (PLAN.md §31.4.1), the same component
          Maintenance, the Candidate drawer and the Workspace line read */}
      <ScopeItemRecord item={item} badges={<><Badge status={item.lifecycle_status} /><Badge status={item.linkage_status} /></>} />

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
          {o.data_product_offering_id && <div className="small" data-testid="offering-data-product"><span className="muted">data product</span> {o.data_product_offering_name} <span className="siid">{o.data_product_offering_id}</span>{o.data_product_offering_ids?.length > 1 && <span className="muted"> (+{o.data_product_offering_ids.length - 1} more)</span>}</div>}
          <div className="small muted">
            {o.is_primary ? "builds" : "also builds"} {o.capability_name}
            {!o.data_product_offering_id && o.capability_ids?.length > 1 && <> (+{o.capability_ids.length - 1} more)</>}
          </div>
        </div>
      ))}
      {offs?.enables?.length > 0 && (
        <div className="field small" data-testid="offering-enables">
          <span className="muted">enables</span> {offs.enables.map((e: any) => e.offering_name).join(", ")}
          <div className="muted">set-up work these offerings need; not a capability built</div>
        </div>
      )}
      {offs?.rail_agreement && offs.rail_agreement.verdict !== "NOT_APPLICABLE" && offs.rail_agreement.verdict !== "NO_DECISION" && (
        <div className="field small" data-testid="rail-agreement" data-verdict={offs.rail_agreement.verdict}>
          <b>{VERDICT_LABELS[offs.rail_agreement.verdict] ?? offs.rail_agreement.verdict}</b>
          <div className="muted">
            {offs.rail_agreement.catalogue_reaches?.length
              ? <>matrix reaches {offs.rail_agreement.catalogue_reaches.join(", ")}{offs.rail_agreement.catalogue_reaches_uncontracted?.length ? <> (not in the contract: {offs.rail_agreement.catalogue_reaches_uncontracted.join(", ")})</> : null}</>
              : "the matrix reaches no catalogue offering for this item"}
            {offs.rail_agreement.catalogue_platform_declared?.length > 0 && <> · Platform declared by {offs.rail_agreement.catalogue_platform_declared.length} offering(s)</>}
            {offs.rail_agreement.catalogue_first_is_tie_break && <> · the catalogue's first pick is a tie-break</>}
          </div>
        </div>
      )}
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
