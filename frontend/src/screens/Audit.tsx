import { useState } from "react";
import { api } from "../api";
import { Breadcrumbs } from "../App";
import { ErrorNotice, useLoad } from "../components/common";

/** Audit (UI brief §5.12): a filterable log by actor, action, entity, date. */
export default function Audit() {
  const [filters, setFilters] = useState({ actor: "", action: "", entity: "" });
  const params = new URLSearchParams();
  Object.entries(filters).forEach(([k, v]) => v && params.set(k, v));
  const [data, , error] = useLoad<any>(() => api.get(`/api/audit?${params.toString()}`), [JSON.stringify(filters)]);

  return (
    <div>
      <Breadcrumbs trail={[{ label: "Administration", to: "/admin" }, { label: "Audit" }]} />
      <h1>Audit</h1>
      <ErrorNotice error={error} />
      <div className="inline-fields" style={{ marginBottom: "0.6rem" }}>
        <input placeholder="Actor" value={filters.actor} onChange={(e) => setFilters({ ...filters, actor: e.target.value })} />
        <input placeholder="Action" value={filters.action} onChange={(e) => setFilters({ ...filters, action: e.target.value })} data-testid="audit-action-filter" />
        <input placeholder="Entity" value={filters.entity} onChange={(e) => setFilters({ ...filters, entity: e.target.value })} />
        <span className="muted small">{data?.total ?? "…"} events</span>
      </div>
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
    </div>
  );
}
