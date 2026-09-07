import { useState } from "react";
import { api } from "../api";
import { Breadcrumbs } from "../App";
import { Badge, ErrorNotice, Notice, useLoad } from "../components/common";
import { Pager, paged } from "../components/Pager";

/** Productised Offering Mapping Review (UI brief §5.9): derived offerings per
 * item with overlapping sub-capabilities, include/exclude exceptions with a
 * rationale, and classifications for items that reach no offering. */
export default function OfferingReview() {
  const [siId, setSiId] = useState("");
  const [offset, setOffset] = useState(0);
  const [error, setError] = useState<any>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [derived] = useLoad<any>(
    () => (siId ? api.get(`/api/offering-review/items?si_id=${encodeURIComponent(siId)}`) : Promise.resolve(null)),
    [siId, reloadKey],
  );
  const [unlinked] = useLoad<any>(() => api.get("/api/offering-review/items?unlinked_only=true"), [reloadKey]);
  const [exc, setExc] = useState({ offering_id: "", exception_type: "EXCLUDE", rationale: "" });
  const [cls, setCls] = useState({ si_id: "", classification: "NO_CURRENT_OFFERING", rationale: "" });

  const act = async (fn: () => Promise<any>, message?: string) => {
    setError(null);
    try {
      await fn();
      if (message) setNotice(message);
      setReloadKey((k) => k + 1);
    } catch (e) {
      setError(e);
    }
  };

  return (
    <div>
      <Breadcrumbs trail={[{ label: "Administration", to: "/admin" }, { label: "Offering Mapping Review" }]} />
      <h1>Productised Offering Mapping Review</h1>
      <ErrorNotice error={error} onDismiss={() => setError(null)} />
      <Notice text={notice} onDismiss={() => setNotice(null)} />

      <h2>Derived offerings for an item</h2>
      <input placeholder="Type an identifier, e.g. SI-DC-037" value={siId} onChange={(e) => setSiId(e.target.value)} data-testid="or-item-filter" />
      {!siId && <p className="small muted">Enter a Scope Item identifier to see the offerings the catalogue derives for it.</p>}
      <table className="grid">
        <thead><tr><th>Offering</th><th>Overlap</th><th>Alignment</th><th>Exception</th></tr></thead>
        <tbody>
          {derived?.derived.map((d: any) => (
            <tr key={d.offering_id}>
              <td>{d.offering_id} — {d.offering_name} {d.is_primary && <span className="badge approved">primary</span>}</td>
              <td className="small">{d.overlap_sub_cap_ids.join(", ")} ({d.overlap_count}/{d.item_l2_count})</td>
              <td><Badge status={d.alignment_status} /></td>
              <td className="small">
                {d.exception_type ? `${d.exception_type} (${d.exception_status}): ${d.exception_rationale}` : "—"}
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      <div className="card" style={{ marginTop: "0.8rem" }}>
        <h3>Record an exception for {siId || "…"}</h3>
        <div className="inline-fields">
          <input placeholder="Offering id (e.g. OFF-DATA-MOD)" value={exc.offering_id}
                 onChange={(e) => setExc({ ...exc, offering_id: e.target.value })} data-testid="exc-offering" />
          <select value={exc.exception_type} onChange={(e) => setExc({ ...exc, exception_type: e.target.value })}>
            <option>EXCLUDE</option><option>INCLUDE</option>
          </select>
          <input placeholder="Rationale (required)" style={{ flex: 1 }} value={exc.rationale}
                 onChange={(e) => setExc({ ...exc, rationale: e.target.value })} data-testid="exc-rationale" />
          <button className="secondary" data-testid="exc-propose" disabled={!siId || !exc.offering_id.trim() || !exc.rationale.trim()} onClick={() =>
            act(() => api.post("/api/mapping/offering-exceptions", { si_id: siId, ...exc }), "Exception proposed.")}>
            Propose
          </button>
          <button className="primary" data-testid="exc-approve" disabled={!siId || !exc.offering_id.trim()} onClick={() =>
            act(() => api.post(`/api/mapping/offering-exceptions/${encodeURIComponent(siId)}/${encodeURIComponent(exc.offering_id)}/decision`, { decision: "APPROVE" }),
              "Exception approved — the Offering rail reflects it immediately.")}>
            Approve
          </button>
        </div>
      </div>

      <h2 style={{ marginTop: "1rem" }}>Items that reach no offering</h2>
      <div className="card">
        <div className="inline-fields">
          <input placeholder="SI_ID" value={cls.si_id} onChange={(e) => setCls({ ...cls, si_id: e.target.value })} data-testid="cls-si" />
          <select value={cls.classification} onChange={(e) => setCls({ ...cls, classification: e.target.value })}>
            <option>NO_CURRENT_OFFERING</option><option>NOT_COMMERCIALLY_PACKAGED</option>
            <option>COMMERCIAL_EXCEPTION</option><option>NO_MATCH</option>
          </select>
          <input placeholder="Rationale" style={{ flex: 1 }} value={cls.rationale}
                 onChange={(e) => setCls({ ...cls, rationale: e.target.value })} />
          <button className="secondary" disabled={!cls.si_id.trim()} onClick={() =>
            act(() => api.post("/api/mapping/offering-classifications", cls), "Classification proposed.")} data-testid="cls-propose">
            Propose
          </button>
          <button className="primary" disabled={!cls.si_id.trim()} onClick={() =>
            act(() => api.post(`/api/mapping/offering-classifications/${encodeURIComponent(cls.si_id)}/decision`, { decision: "APPROVE" }),
              "Classification approved — absence is now a reviewed state.")} data-testid="cls-approve">
            Approve
          </button>
        </div>
        <p className="small muted">{unlinked?.items_without_offering?.length ?? "…"} items reach no offering and carry no classification.</p>
        <Pager total={unlinked?.items_without_offering?.length ?? 0} offset={offset} onOffset={setOffset} noun="items" testid="pager-unlinked" />
        <table className="grid">
          <thead><tr><th>Item</th><th>Platform / Group</th></tr></thead>
          <tbody>
            {paged((unlinked?.items_without_offering ?? []) as any[], offset).map((i: any) => (
              <tr key={i.si_id}>
                <td>{i.si_id} — {i.template_name}</td>
                <td className="small">{i.platform_name} / {i.group_name}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
