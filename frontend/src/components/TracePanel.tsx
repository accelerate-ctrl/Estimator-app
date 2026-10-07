import { api } from "../api";
import ScopeItemRecord from "./ScopeItemRecord";
import { ACCURACY_LABELS, Badge, METHOD_LABELS, VERDICT_LABELS, decisionLabel, useLoad } from "./common";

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
      {offs?.catalogue_alignment && offs.catalogue_alignment.verdict !== "NOT_APPLICABLE" && offs.catalogue_alignment.verdict !== "NO_DECISION" && (
        <div className="field small" data-testid="catalogue-alignment" data-verdict={offs.catalogue_alignment.verdict}>
          <b>{VERDICT_LABELS[offs.catalogue_alignment.verdict] ?? offs.catalogue_alignment.verdict}</b>
          <div className="muted">
            {offs.catalogue_alignment.catalogue_reaches?.length
              ? <>the catalogue's own derivation reaches {offs.catalogue_alignment.catalogue_reaches.join(", ")}{offs.catalogue_alignment.catalogue_reaches_uncontracted?.length ? <> (not in the contract: {offs.catalogue_alignment.catalogue_reaches_uncontracted.join(", ")})</> : null}</>
              : "the catalogue's own derivation reaches no offering for this item"}
            {(offs.catalogue_alignment.catalogue_tied?.length ?? 0) > 1 && <span data-testid="catalogue-tied"> · tied at the top: {offs.catalogue_alignment.catalogue_tied.join(", ")} — the catalogue cannot separate them; the decision above is the link</span>}
            {offs.catalogue_alignment.catalogue_platform_declared?.length > 0 && <> · Platform declared by {offs.catalogue_alignment.catalogue_platform_declared.length} offering(s)</>}
            {offs.catalogue_alignment.verdict !== "ALIGNED" && offs.catalogue_alignment.verdict !== "GAP" && <> · the catalogue bridges align to the decision later; the decision is the link</>}
            {offs.catalogue_alignment.offering_reach === "EXCEPTION" && <> · aligned to the offering of record by an approved commercial inclusion</>}
          </div>
          {offs.catalogue_alignment.accuracy && offs.catalogue_alignment.accuracy !== "NOT_APPLICABLE" && (
            <div className="muted" data-testid="alignment-accuracy" data-accuracy={offs.catalogue_alignment.accuracy}>
              <b>{ACCURACY_LABELS[offs.catalogue_alignment.accuracy] ?? offs.catalogue_alignment.accuracy}</b>
              {offs.catalogue_alignment.sub_cap_names?.length > 0
                ? <> · addresses {offs.catalogue_alignment.sub_cap_names.join("; ")}</>
                : <> · addresses no sub-capability on the capability rail</>}
              {offs.catalogue_alignment.sub_caps_outside_matrix?.length > 0 && <> · not in the offering's catalogue matrix: {offs.catalogue_alignment.sub_caps_outside_matrix.join(", ")}</>}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
