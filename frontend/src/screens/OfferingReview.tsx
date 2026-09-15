import { useState } from "react";
import { api } from "../api";
import { Breadcrumbs } from "../App";
import { Badge, useLoad } from "../components/common";
import { DataTable, Feedback, PAGE, PageHeader, useAction, useUrlFilters } from "../console/components";

const CLASSIFICATIONS = ["NO_CURRENT_OFFERING", "NOT_COMMERCIALLY_PACKAGED", "COMMERCIAL_EXCEPTION", "NO_MATCH"];

/** Productised Offering Mapping Review (UI brief §5.9): the offerings the
 * catalogue derives for an item, include/exclude exceptions with a rationale,
 * and classifications for items that reach no offering. Offerings are never
 * typed by hand: the picker is the current release's list. */
export default function OfferingReview() {
  const f = useUrlFilters({ si_id: "" });
  const siId = f.get("si_id").trim();
  const [offerings] = useLoad<any>(() => api.get("/api/offering-review/offerings"), []);
  const [derived, reloadDerived] = useLoad<any>(
    () => (siId ? api.get(`/api/offering-review/items?si_id=${encodeURIComponent(siId)}`) : Promise.resolve(null)), [siId]);
  const [unlinked, reloadUnlinked] = useLoad<any>(() => api.get("/api/offering-review/items?unlinked_only=true"), []);
  const [offset, setOffset] = useState(0);
  const reload = async () => { await reloadDerived(); await reloadUnlinked(); };
  const { run, error, notice, setError, setNotice } = useAction(reload);
  const [exc, setExc] = useState({ offering_id: "", exception_type: "EXCLUDE", rationale: "" });
  const [cls, setCls] = useState({ classification: "NO_CURRENT_OFFERING", rationale: "" });
  const [clsItem, setClsItem] = useState("");

  const list = offerings?.offerings ?? [];
  const unlinkedRows: any[] = unlinked?.items_without_offering ?? [];
  const page = unlinkedRows.slice(offset, offset + PAGE);

  return (
    <div>
      <Breadcrumbs trail={[{ label: "Admin Console", to: "/admin" }, { label: "Offering Mapping Review" }]} />
      <PageHeader eyebrow="LINKAGE" title="Productised Offering Mapping Review"
                  lede="Offerings derive from an item's sub-capabilities through the catalogue's matrix. A commercial deviation is an include or exclude exception with a rationale; an item that genuinely reaches no offering carries a classification. Both are reviewed here." />
      <Feedback error={error} notice={notice} onDismissError={() => setError(null)} onDismissNotice={() => setNotice(null)} />

      <div className="card">
        <div className="eyebrow quiet">DERIVED OFFERINGS FOR ONE ITEM</div>
        <div className="inline-fields">
          <input placeholder="Scope Item identifier, e.g. SI-DC-037" value={f.get("si_id")} onChange={(e) => f.set("si_id", e.target.value.toUpperCase())} data-testid="or-item-filter" />
          {!siId && <span className="small muted">Enter an identifier to see the offerings the catalogue derives for it, with their exception state.</span>}
        </div>
        {siId && (
          <DataTable testid="or-derived" dense rows={derived?.derived} rowKey={(d: any) => d.offering_id} empty={`${siId} reaches no offering; classify it below.`}
                     columns={[
                       { key: "offering", label: "Offering", render: (d: any) => <>{d.offering_name} <span className="small muted">{d.offering_id}</span> {d.is_primary && <span className="badge approved">primary</span>}</> },
                       { key: "overlap", label: "Overlap", render: (d: any) => <span className="small">{d.overlap_sub_cap_ids.join(", ")} ({d.overlap_count}/{d.item_l2_count})</span> },
                       { key: "alignment", label: "Alignment", render: (d: any) => <Badge status={d.alignment_status} /> },
                       { key: "exception", label: "Exception", render: (d: any) => d.exception_type
                         ? <span className="small">{d.exception_type} <Badge status={d.exception_status} /> {d.exception_rationale}</span> : <span className="muted">—</span> },
                       { key: "act", label: "", render: (d: any) => d.exception_type && ["PROPOSED", "IN_REVIEW", "STALE"].includes(d.exception_status) && (
                         <span className="rowactions">
                           <button className="primary compact" onClick={() => run(() => api.post(`/api/mapping/offering-exceptions/${encodeURIComponent(siId)}/${encodeURIComponent(d.offering_id)}/decision`, { decision: "APPROVE" }), "Exception approved — the Offering rail reflects it immediately.")}>Approve</button>
                           <button className="danger-outline compact" onClick={() => run(() => api.post(`/api/mapping/offering-exceptions/${encodeURIComponent(siId)}/${encodeURIComponent(d.offering_id)}/decision`, { decision: "REJECT" }), "Exception rejected.")}>Reject</button>
                         </span>) },
                     ]} />
        )}
      </div>

      <div className="card">
        <div className="eyebrow quiet">RECORD AN EXCEPTION FOR {siId || "AN ITEM"}</div>
        <div className="inline-fields">
          <select value={exc.offering_id} onChange={(e) => setExc({ ...exc, offering_id: e.target.value })} data-testid="exc-offering" disabled={!siId}>
            <option value="">Choose an offering…</option>
            {list.map((o: any) => <option key={o.offering_id} value={o.offering_id}>{o.offering_name} ({o.offering_id})</option>)}
          </select>
          <select value={exc.exception_type} onChange={(e) => setExc({ ...exc, exception_type: e.target.value })} data-testid="exc-type" disabled={!siId}>
            <option value="EXCLUDE">Exclude — the catalogue derives it, this item should not carry it</option>
            <option value="INCLUDE">Include — the catalogue does not derive it, this item should carry it</option>
          </select>
          <input placeholder="Rationale (required)" className="grow" value={exc.rationale} onChange={(e) => setExc({ ...exc, rationale: e.target.value })} data-testid="exc-rationale" disabled={!siId} />
          <button className="secondary compact" data-testid="exc-propose" disabled={!siId || !exc.offering_id || !exc.rationale.trim()}
                  onClick={() => run(() => api.post("/api/mapping/offering-exceptions", { si_id: siId, ...exc }), "Exception proposed; approve it in the table above.")}>Propose</button>
          <button className="primary compact" data-testid="exc-approve" disabled={!siId || !exc.offering_id}
                  onClick={() => run(() => api.post(`/api/mapping/offering-exceptions/${encodeURIComponent(siId)}/${encodeURIComponent(exc.offering_id)}/decision`, { decision: "APPROVE" }),
                                     "Exception approved — the Offering rail reflects it immediately.")}>Approve</button>
        </div>
        <p className="small muted">An exception always carries its rationale (PRD-BR-006); the picker offers only the current release's offerings.</p>
      </div>

      <div className="eyebrow quiet section">ITEMS THAT REACH NO OFFERING · {unlinkedRows.length}</div>
      <div className="card">
        <div className="inline-fields">
          <input placeholder="SI_ID" value={clsItem} onChange={(e) => setClsItem(e.target.value.toUpperCase())} data-testid="cls-si" />
          <select value={cls.classification} onChange={(e) => setCls({ ...cls, classification: e.target.value })} data-testid="cls-classification">
            {CLASSIFICATIONS.map((c) => <option key={c}>{c}</option>)}
          </select>
          <input placeholder="Rationale" className="grow" value={cls.rationale} onChange={(e) => setCls({ ...cls, rationale: e.target.value })} data-testid="cls-rationale" />
          <button className="secondary compact" disabled={!clsItem.trim()} data-testid="cls-propose"
                  onClick={() => run(() => api.post("/api/mapping/offering-classifications", { si_id: clsItem.trim(), ...cls }), "Classification proposed.")}>Propose</button>
          <button className="primary compact" disabled={!clsItem.trim()} data-testid="cls-approve"
                  onClick={() => run(() => api.post(`/api/mapping/offering-classifications/${encodeURIComponent(clsItem.trim())}/decision`, { decision: "APPROVE" }),
                                     "Classification approved — absence is now a reviewed state.")}>Approve</button>
        </div>
        <DataTable testid="pager-unlinked" dense rows={unlinked ? page : undefined} total={unlinkedRows.length} offset={offset} onOffset={setOffset}
                   rowKey={(i: any) => i.si_id} onRowClick={(i: any) => setClsItem(i.si_id)} activeKey={clsItem}
                   empty="Every published item reaches an offering or carries a classification."
                   columns={[
                     { key: "si_id", label: "Item", render: (i: any) => <><b>{i.si_id}</b> {i.template_name}</> },
                     { key: "pg", label: "Platform / Group", render: (i: any) => <span className="small">{i.platform_name} / {i.group_name}</span> },
                   ]} />
      </div>
    </div>
  );
}
