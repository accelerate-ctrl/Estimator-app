import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../api";
import { Breadcrumbs } from "../../App";
import { Badge, TIER_LABELS, useLoad } from "../../components/common";
import { DataTable, Drawer, Feedback, FilterBar, KeyValue, PAGE, PageHeader, useUrlFilters, when } from "../../console/components";
import { hoursNow } from "../Workspace";

/** Everyone's estimates, to read. An estimate is its owner's (PLAN.md §19.7):
 * this screen changes nothing, and the API refuses an Administrator's write. */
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
        {open && <EstimateDetail id={open.estimate_id} revisionId={open.latest_revision_id} />}
      </Drawer>
    </div>
  );
}

function EstimateDetail({ id, revisionId }: { id: string; revisionId: string }) {
  const [rev] = useLoad<any>(() => api.get(`/api/revisions/${revisionId}`), [revisionId]);
  if (!rev) return <div className="small muted">Loading…</div>;
  return (
    <div className="small">
      <KeyValue rows={[
        ["Revision", `${rev.revision_no} · ${rev.status}`],
        ["Settings", `${rev.overall_complexity} complexity · ${rev.overall_size} size · risk ${rev.risk_level} · ${rev.new_logo ? "new logo" : "existing client"} · ${rev.delivery_location}`],
        ["Calculated", rev.latest_run ? `${rev.latest_run.scope_hours} h · ${when(rev.latest_run.run_at)}${rev.calculation_stale ? " · lines changed since" : ""}` : "not yet"],
        ["Open in the workspace", <Link to={`/estimates/${id}`}>read the estimate as its owner sees it</Link>],
      ]} />
      <div className="eyebrow quiet">LINES</div>
      <div className="tablewrap">
        <table className="grid console-grid dense">
          <thead><tr><th>#</th><th>Scope Item</th><th>Tier × qty</th><th>Hours</th></tr></thead>
          <tbody>
            {rev.lines.map((l: any) => (
              <tr key={l.line_id}>
                <td>{l.line_no}</td>
                <td><b>{l.si_id ?? "custom"}</b> {l.snap_template_name}<div className="muted">{l.snap_platform} / {l.snap_group} · {l.snap_role}</div></td>
                <td>{TIER_LABELS[l.selected_complexity]} × {l.quantity}</td>
                <td className="num">{hoursNow(l)}{l.adjusted_hours != null && <span className="warn"> adjusted</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted">Nothing on this screen changes an estimate. Reassignment, archiving and deletion belong to the owner.</p>
    </div>
  );
}
