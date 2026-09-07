import { useState } from "react";
import { api } from "../api";
import { Breadcrumbs } from "../App";
import { ErrorNotice, useLoad } from "../components/common";
import { PAGE_SIZE, Pager } from "../components/Pager";

/** Audit (UI brief §5.12): a filterable log by actor, action, entity and date,
 * a page at a time. The API always paged and filtered by date; the screen
 * showed the first hundred and stopped. */
export default function Audit() {
  const [filters, setFilters] = useState({ actor: "", action: "", entity: "", date_from: "", date_to: "" });
  const [offset, setOffset] = useState(0);
  const params = new URLSearchParams();
  Object.entries(filters).forEach(([k, v]) => v && params.set(k, k.startsWith("date") ? new Date(v).toISOString() : v));
  params.set("limit", String(PAGE_SIZE));
  params.set("offset", String(offset));
  const [data, , error] = useLoad<any>(() => api.get(`/api/audit?${params.toString()}`), [JSON.stringify(filters), offset]);
  const set = (k: string, v: string) => { setFilters({ ...filters, [k]: v }); setOffset(0); };

  return (
    <div>
      <Breadcrumbs trail={[{ label: "Administration", to: "/admin" }, { label: "Audit" }]} />
      <h1>Audit</h1>
      <ErrorNotice error={error} />
      <div className="inline-fields" style={{ marginBottom: "0.6rem" }}>
        <input placeholder="Actor" value={filters.actor} onChange={(e) => set("actor", e.target.value)} />
        <input placeholder="Action" value={filters.action} onChange={(e) => set("action", e.target.value)} data-testid="audit-action-filter" />
        <input placeholder="Entity" value={filters.entity} onChange={(e) => set("entity", e.target.value)} />
        <input type="date" aria-label="From" value={filters.date_from} onChange={(e) => set("date_from", e.target.value)} data-testid="audit-from" />
        <input type="date" aria-label="To" value={filters.date_to} onChange={(e) => set("date_to", e.target.value)} data-testid="audit-to" />
        <span className="muted small" data-testid="audit-total">{data?.total ?? "…"} events</span>
      </div>
      <Pager total={data?.total ?? 0} offset={offset} onOffset={setOffset} noun="events" testid="pager-audit" />
      <table className="grid">
        <thead><tr><th>When</th><th>Actor</th><th>Action</th><th>Entity</th><th>Id</th><th>Detail</th></tr></thead>
        <tbody data-testid="audit-rows">
          {data?.events.map((e: any) => (
            <tr key={e.event_id}>
              <td className="small">{new Date(e.occurred_at).toLocaleString()}</td>
              <td className="small">{e.actor}</td>
              <td>{e.action}</td>
              <td className="small">{e.entity}</td>
              <td className="small">{e.entity_id}</td>
              <td className="small muted">{e.detail ? JSON.stringify(e.detail) : ""}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <Pager total={data?.total ?? 0} offset={offset} onOffset={setOffset} noun="events" testid="pager-audit-foot" />
    </div>
  );
}
