import { api } from "../api";
import ScopeItemRecord from "./ScopeItemRecord";
import { Badge, decisionLabel, useLoad } from "./common";

/** Details & mapping, under a catalogue card (PLAN.md §47).
 *
 * Three drop-downs: the offerings the item builds (the primary first) and
 * every sub-capability it traces to grouped under its capability, both open
 * when the pane opens — opening Details & mapping is asking for the mapping —
 * and the thirteen source fields verbatim, closed until asked. The card's face carries
 * the primary offering and the aligned sub-capability; this pane carries the
 * rest. Native <details>, so the whole trace is in the document and one click
 * away, and nothing is computed here: the rows are the database's own.
 *
 * Vocabulary is the catalogue's — L1 capability, L2 sub-capability, L3 platform
 * — and each sub-capability row keeps its trace (the L3 justification and the
 * L4 evidence features) behind its own small drop-down, in words, with the
 * catalogue identifiers beside them for anyone reconciling against the
 * workbook. The catalogue's own alignment verdicts live on the Offering
 * Mapping Review screens, not here. */
export default function TracePanel({ item, onClose }: { item: any; onClose: () => void }) {
  const siId = item.si_id;
  const [caps] = useLoad<any>(() => api.get(`/api/scope-items/${siId}/capabilities`), [siId]);
  const [offs] = useLoad<any>(() => api.get(`/api/scope-items/${siId}/offerings`), [siId]);

  // group the rows under their capability, in the order the database gives them
  const groups: Array<{ l1_key: string; l1_name: string; rows: any[] }> = [];
  for (const c of caps?.capabilities ?? []) {
    let g = groups.find((x) => x.l1_key === c.l1_key);
    if (!g) { g = { l1_key: c.l1_key, l1_name: c.l1_name, rows: [] }; groups.push(g); }
    g.rows.push(c);
  }
  const nCaps = caps?.capabilities?.length ?? 0;
  const nOffs = (offs?.offerings?.length ?? 0) + (offs?.enables?.length ?? 0);
  const alignedId = item.aligned_sub_cap_id;

  return (
    <div className="dm-pane" data-testid="trace-panel">
      <details className="dm-acc" open>
        <summary>
          <span className="t">Offerings</span>
          <span className="n">{offs ? nOffs : "…"}</span>
          <span className="hint">the primary is on the card</span>
        </summary>
        <div className="b">
          {offs?.decision && (
            <div className="dm-decision small" data-testid="offering-decision">{decisionLabel(offs.decision)}</div>
          )}
          {offs && offs.offerings.length === 0 && !offs.decision?.link_status && (
            <div className="muted small">
              {item.offering_classification ? <Badge status={item.offering_classification} /> : "No offering decision yet."}
            </div>
          )}
          {offs?.offerings.map((o: any) => (
            <div className="dm-offrow" key={o.offering_id} data-testid="offering-row">
              <span>
                {o.is_primary ? <b>{o.offering_name}</b> : o.offering_name}
                {o.data_product_offering_name
                  ? <span className="sub" data-testid="offering-data-product"> · {o.data_product_offering_name}</span>
                  : o.capability_name && o.capability_name !== o.offering_name
                    ? <span className="sub"> · {o.capability_name}</span>
                    : null}
              </span>
              <span className="via">{o.is_primary ? "primary" : "also builds"}</span>
            </div>
          ))}
          {offs?.enables?.map((e: any) => (
            <div className="dm-offrow" key={`en-${e.offering_id}`} data-testid="offering-enables">
              <span>{e.offering_name}</span>
              <span className="via">enables</span>
            </div>
          ))}
        </div>
      </details>

      <details className="dm-acc" open>
        <summary>
          <span className="t">All sub-capabilities, by capability</span>
          <span className="n">{caps ? nCaps : "…"}</span>
          <span className="hint">catalogue {item.release_label}</span>
        </summary>
        <div className="b">
          {caps && nCaps === 0 && (
            <div className="muted small" data-testid="no-capability">
              {item.capability_classification
                ? <Badge status={item.capability_classification} />
                : "No approved capability linkage yet."}
            </div>
          )}
          {groups.map((g) => (
            <div className="dm-grp" key={g.l1_key}>
              <div className="l1">{g.l1_name}<small>{g.rows.length}</small></div>
              {g.rows.map((c: any) => (
                <div className={`l2${c.sub_cap_id === alignedId ? " aligned" : ""}`} key={`${c.sub_cap_id}-${c.l3_id}`} data-testid="capability-row">
                  <div className="l2-main">
                    <span className="nm">{c.sub_cap_name}</span>
                    <span className="via">{c.l3_platform_name}{c.sub_cap_id === alignedId && <em> · aligned with the primary offering</em>}</span>
                  </div>
                  <details className="dm-trace">
                    <summary>trace</summary>
                    <span className="code">{c.sub_cap_id}</span>
                    <span className="k"> justification </span>
                    <span data-testid="l3-justification">{c.l3_id} — {c.l3_platform_name}</span>
                    <span className="k"> · evidence </span>
                    <span data-testid="l4-evidence">{c.evidence_features.join("; ")}</span>
                    <span className="k"> · {c.basis === "ITEM_SUBSET" ? "the item's own mapping" : "inherited from the Group"}</span>
                  </details>
                </div>
              ))}
            </div>
          ))}
        </div>
      </details>

      <details className="dm-acc">
        <summary>
          <span className="t">Description, guidance &amp; questions</span>
          <span className="hint">the 13 source fields, verbatim</span>
        </summary>
        <div className="b">
          <ScopeItemRecord item={item} badges={<><Badge status={item.lifecycle_status} /><Badge status={item.linkage_status} /></>} />
        </div>
      </details>

      <div className="dm-close">
        <button className="secondary compact" onClick={onClose}>Close</button>
      </div>
    </div>
  );
}
