import { useState } from "react";
import { api } from "../../api";
import { Breadcrumbs } from "../../App";
import { Badge, FactorLabel, TIER_LABELS, useLoad } from "../../components/common";
import { DataTable, Drawer, Feedback, FilterBar, KeyValue, PAGE, PageHeader, useUrlFilters, when } from "../../console/components";
import { hoursNow } from "../Workspace";

/** Everyone's estimates, to read — the workspace owner's screen, and the only
 * place anyone reads another person's estimate (PLAN.md §28). An estimate is
 * its builder's to change (§19.7): this screen changes nothing. */
export default function Estimates() {
  const f = useUrlFilters({ q: "", owner: "", status: "" });
  const [data, , error] = useLoad<any>(
    () => api.get(`/api/admin/estimates?${f.query({ limit: PAGE, offset: f.offset })}`), [f.raw.toString()]);
  const [open, setOpen] = useState<any>(null);
  return (
    <div>
      <Breadcrumbs trail={[{ label: "Admin Console", to: "/admin" }, { label: "All estimates" }]} />
      <PageHeader eyebrow="ESTIMATES" title="All estimates"
                  lede="Every estimate in the workspace, read-only. The person who built an estimate is the only one who changes, archives or deletes it." />
      <Feedback error={error} notice={null} />
      <FilterBar>
        <input placeholder="Search name, client, owner" value={f.get("q")} onChange={(e) => f.set("q", e.target.value)} data-testid="est-search" />
        <select value={f.get("owner")} onChange={(e) => f.set("owner", e.target.value)} data-testid="est-owner">
          <option value="">Every owner</option>
          {(data?.owners ?? []).map((o: any) => <option key={o.owner} value={o.owner}>{o.owner} ({o.n})</option>)}
        </select>
        <select value={f.get("status")} onChange={(e) => f.set("status", e.target.value)}>
          <option value="">Any status</option><option>DRAFT</option><option>ARCHIVED</option>
        </select>
      </FilterBar>
      <DataTable
        testid="est-table"
        rows={data?.estimates} total={data?.total} offset={f.offset} onOffset={f.setOffset} error={error}
        rowKey={(e: any) => e.estimate_id}
        onRowClick={(e: any) => setOpen(e)} activeKey={open?.estimate_id}
        empty="No estimates match."
        columns={[
          { key: "estimate_name", label: "Estimate", render: (e: any) => <><b>{e.estimate_name}</b><div className="small muted">{e.client_name || "no client"}</div></> },
          { key: "owner_user_id", label: "Owner" },
          { key: "status", label: "Status", render: (e: any) => <><Badge status={e.status} /> <span className="small muted">rev {e.latest_revision_no} {e.latest_revision_status.toLowerCase()}</span></> },
          { key: "line_count", label: "Lines", className: "num" },
          { key: "scope_hours", label: "Scope hours", className: "num", render: (e: any) => e.scope_hours ?? "—" },
          { key: "last_calculated_at", label: "Calculated", render: (e: any) => <span className="small">{e.last_calculated_at ? when(e.last_calculated_at) : "not yet"}</span> },
          { key: "exports", label: "Exports", className: "num" },
          { key: "updated_at", label: "Updated", render: (e: any) => <span className="small">{when(e.updated_at)}</span> },
        ]}
      />
      <Drawer open={!!open} onClose={() => setOpen(null)} title={open ? `${open.estimate_name} · read-only` : ""} wide testid="est-drawer">
        {open && <EstimateDetail id={open.estimate_id} />}
      </Drawer>
    </div>
  );
}

function EstimateDetail({ id }: { id: string }) {
  // THE CONSOLE READS AN ESTIMATE THROUGH ITS OWN ENDPOINT. The workspace's
  // endpoints serve an estimate to the person who built it and nobody else, so
  // the workspace owner reads everyone's here, and only here (PLAN.md §28). There
  // is deliberately no "open in the workspace" link: it would lead to a refusal.
  const [est, , error] = useLoad<any>(() => api.get(`/api/admin/estimates/${id}`), [id]);
  if (error) return <Feedback error={error} notice={null} />;
  if (!est) return <div className="small muted">Loading…</div>;
  const rev = est.revisions[0];
  return (
    <div className="small">
      <KeyValue rows={[
        ["Owner", est.owner_user_id],
        ["Client", est.client_name ?? "—"],
        ["Revision", rev ? `${rev.revision_no} · ${rev.status}` : "—"],
        ["Settings", rev ? `${rev.overall_complexity} complexity · ${rev.overall_size} size · risk ${rev.risk_level} · ${rev.new_logo ? "new logo" : "existing client"} · ${rev.delivery_location}` : "—"],
        ["Calculated", rev?.scope_hours != null ? `${rev.scope_hours} h` : "not yet"],
        ["Revisions", String(est.revisions.length)],
      ]} />
      <div className="eyebrow quiet">LINES · LATEST REVISION</div>
      <div className="tablewrap">
        <table className="grid console-grid dense">
          <thead><tr><th>#</th><th>Scope Item</th><th>Estimating Factor</th><th>Tier × qty</th><th>Hours</th></tr></thead>
          <tbody>
            {est.latest_lines.map((l: any) => (
              <tr key={l.line_id}>
                <td>{l.line_no}</td>
                <td><b>{l.si_id ?? "custom"}</b> {l.snap_template_name}<div className="muted">{l.snap_platform} / {l.snap_group} · {l.snap_role}</div></td>
                <td><FactorLabel value={l.snap_estimating_factor} /></td>
                <td>{TIER_LABELS[l.selected_complexity]} × {l.quantity}</td>
                <td className="num">{hoursNow(l)}{l.adjusted_hours != null && <span className="warn"> adjusted</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted">Read-only. Only the person who built an estimate can open, change, archive or delete it.</p>
    </div>
  );
}
