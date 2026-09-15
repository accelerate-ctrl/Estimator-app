import { useState } from "react";
import { api } from "../api";
import { Breadcrumbs } from "../App";
import { ErrorNotice, useLoad } from "../components/common";
import { PAGE_SIZE, Pager } from "../components/Pager";

/** Audit (UI brief §5.12): a filterable log by actor, action, entity and date,
 * a page at a time. The API always paged and filtered by date; the screen
 * showed the first hundred and stopped. */
export default function Audit() {
  const initial = new URLSearchParams(window.location.search).get("channel") ?? "";
  const [filters, setFilters] = useState({ actor: "", action: "", entity: "", date_from: "", date_to: "", channel: initial });
  const [offset, setOffset] = useState(0);
  const params = new URLSearchParams();
  Object.entries(filters).forEach(([k, v]) => v && k !== "channel" && params.set(k, k.startsWith("date") ? new Date(v).toISOString() : v));
  if (filters.channel) params.set("channel", filters.channel);
  params.set("limit", String(PAGE_SIZE));
  params.set("offset", String(offset));
  const [data, , error] = useLoad<any>(() => api.get(`/api/audit?${params.toString()}`), [JSON.stringify(filters), offset]);
  const set = (k: string, v: string) => { setFilters({ ...filters, [k]: v }); setOffset(0); };

  return (
    <div>
      <Breadcrumbs trail={[{ label: "Admin Console", to: "/admin" }, { label: "Audit" }]} />
      <h1>Audit</h1>
      <p className="lede">Every governed action: who took it, when, and through which channel — a screen, the Claude connector, or a job.</p>
      <ErrorNotice error={error} />
      <div className="inline-fields" style={{ marginBottom: "0.6rem" }}>
        <input placeholder="Actor" value={filters.actor} onChange={(e) => set("actor", e.target.value)} />
        <input placeholder="Action" value={filters.action} onChange={(e) => set("action", e.target.value)} data-testid="audit-action-filter" />
        <input placeholder="Entity" value={filters.entity} onChange={(e) => set("entity", e.target.value)} />
        <input type="date" aria-label="From" value={filters.date_from} onChange={(e) => set("date_from", e.target.value)} data-testid="audit-from" />
        <input type="date" aria-label="To" value={filters.date_to} onChange={(e) => set("date_to", e.target.value)} data-testid="audit-to" />
        {/* which way did it come in: a screen, the connector, or a job (PLAN.md §19.3) */}
        <select aria-label="Channel" value={filters.channel} onChange={(e) => set("channel", e.target.value)} data-testid="audit-channel">
          <option value="">Any channel</option><option value="browser">Browser</option><option value="connector">Connector (Claude)</option><option value="job">Job</option>
        </select>
        <span className="muted small" data-testid="audit-total">{data?.total ?? "…"} events</span>
      </div>
      <Pager total={data?.total ?? 0} offset={offset} onOffset={setOffset} noun="events" testid="pager-audit" />
      <table className="grid">
        <thead><tr><th>When</th><th>Actor</th><th>Channel</th><th>Action</th><th>Entity</th><th>Id</th><th>Detail</th></tr></thead>
        <tbody data-testid="audit-rows">
          {data?.events.map((e: any) => (
            <tr key={e.event_id}>
              <td className="small">{new Date(e.occurred_at).toLocaleString()}</td>
              <td className="small">{e.actor}</td>
              <td className="small">{e.detail?.channel ?? <span className="muted">—</span>}</td>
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
