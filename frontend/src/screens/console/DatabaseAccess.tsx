import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../api";
import { Breadcrumbs } from "../../App";
import { useLoad } from "../../components/common";
import { Copyable, DataTable, Feedback, PageHeader, StatusPill, useAction, when } from "../../console/components";

/** Who can log in to the database directly, and the requests to add or remove
 * someone (PLAN.md §19.5). The console records and tracks; the login and the
 * grant are applied through Terraform and the gate job, and "applied" is
 * accepted only once the database agrees. */
export default function DatabaseAccess() {
  const [users, reloadUsers, usersError] = useLoad<any>(() => api.get("/api/admin/database/users"), []);
  const [status, setStatus] = useState("OPEN");
  const [reqs, reloadReqs] = useLoad<any>(() => api.get(`/api/admin/database/access-requests${status ? `?status=${status}` : ""}`), [status]);
  const reload = async () => { await reloadUsers(); await reloadReqs(); };
  const { run, error, notice, setError, setNotice } = useAction(reload);
  const [form, setForm] = useState({ email: "", access_level: "READ", action: "GRANT", reason: "" });
  const [open, setOpen] = useState<number | null>(null);
  const ready = form.email.trim().toLowerCase().endsWith("@zennify.com") && form.reason.trim();

  return (
    <div>
      <Breadcrumbs trail={[{ label: "Admin Console", to: "/admin" }, { label: "Database access" }]} />
      <PageHeader eyebrow="ACCESS" title="Database access"
                  lede={<>A person with database access logs in to Cloud SQL as their own Google account — READ as a member of <code>estimator_readonly</code>, READ_WRITE as a member of <code>estimator_superuser</code>. The instance is private-IP only; see the <Link to="/admin/database/console">Database console</Link> for how to connect.</>} />
      <Feedback error={error ?? usersError} notice={notice} onDismissError={() => setError(null)} onDismissNotice={() => setNotice(null)} />

      <div className="two-col">
        <div className="card">
          <div className="eyebrow quiet">WHO HAS A LOGIN · AS THE DATABASE SEES IT</div>
          <DataTable testid="db-people" dense rows={users?.people} rowKey={(p: any) => p.role_name} empty="No person has a database login on this instance."
                     columns={[
                       { key: "role_name", label: "Account" },
                       { key: "access_level", label: "Level", render: (p: any) => p.access_level ? <StatusPill value={p.access_level} /> : <span className="warn small">login without an estimator role</span> },
                       { key: "member_of", label: "Member of", render: (p: any) => <span className="small">{p.member_of.join(", ") || "—"}</span> },
                     ]} />
          <div className="eyebrow quiet" style={{ marginTop: 12 }}>SERVICE LOGINS</div>
          <ul className="small">
            {(users?.service_logins ?? []).map((s: any) => <li key={s.role_name}>{s.role_name} → {s.member_of.join(", ") || "no estimator role"}</li>)}
          </ul>
        </div>

        <div className="card">
          <div className="eyebrow quiet">REQUEST ACCESS · RECORDED, THEN APPLIED BY INFRASTRUCTURE</div>
          <div className="stack">
            <input placeholder="name@zennify.com" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} data-testid="dba-email" />
            <div className="inline-fields">
              <select value={form.action} onChange={(e) => setForm({ ...form, action: e.target.value })} data-testid="dba-action">
                <option value="GRANT">Grant</option><option value="REVOKE">Revoke</option>
              </select>
              <select value={form.access_level} onChange={(e) => setForm({ ...form, access_level: e.target.value })} data-testid="dba-level">
                <option value="READ">READ — query every table</option>
                <option value="READ_WRITE">READ_WRITE — query and update the operational tables</option>
              </select>
            </div>
            <textarea rows={2} placeholder="Why (recorded)" value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} data-testid="dba-reason" />
            <button className="primary" disabled={!ready} data-testid="dba-submit"
                    onClick={() => run(() => api.post("/api/admin/database/access-requests", form), "Request recorded. Apply the steps beside it, then mark it applied.")
                      .then((r) => r && setForm({ ...form, email: "", reason: "" }))}>
              Record the request
            </button>
            <p className="small muted">READ_WRITE can correct the master, the bridges, estimates and roles from the database; it can never rewrite the audit ledger, the insight events, a deletion record or the catalogue projections. pgaudit logs every write under the person's own identity.</p>
          </div>
        </div>
      </div>

      <div className="eyebrow quiet section">REQUESTS</div>
      <div className="segmented">
        {["OPEN", "APPLIED", "DECLINED", ""].map((s) => (
          <button key={s || "all"} className={status === s ? "active" : ""} onClick={() => setStatus(s)}>{s || "All"}</button>
        ))}
      </div>
      <DataTable testid="dba-requests" rows={reqs?.requests} total={reqs?.total} rowKey={(r: any) => String(r.request_id)}
                 onRowClick={(r: any) => setOpen(open === r.request_id ? null : r.request_id)} activeKey={open ? String(open) : null}
                 empty="No requests in this state."
                 columns={[
                   { key: "requested_at", label: "When", render: (r: any) => <span className="small">{when(r.requested_at)}</span> },
                   { key: "email", label: "Account", render: (r: any) => <b data-testid={`dba-req-${r.email}`}>{r.email}</b> },
                   { key: "what", label: "Request", render: (r: any) => `${r.action.toLowerCase()} ${r.access_level}` },
                   { key: "reason", label: "Reason", render: (r: any) => <span className="small">{r.reason}</span> },
                   { key: "requested_by", label: "By", render: (r: any) => <span className="small">{r.requested_by}</span> },
                   { key: "status", label: "Status", render: (r: any) => <><StatusPill value={r.status} />{r.applied_by && <div className="small muted">{r.applied_by} · {when(r.applied_at)}{r.note ? ` · ${r.note}` : ""}</div>}</> },
                   { key: "act", label: "", render: (r: any) => r.status === "OPEN" && (
                     <span className="rowactions" onClick={(e) => e.stopPropagation()}>
                       <button className="primary compact" data-testid={`dba-applied-${r.request_id}`}
                               onClick={() => run(() => api.post(`/api/admin/database/access-requests/${r.request_id}/status`, { status: "APPLIED" }), "Marked applied — the database confirms the membership.")}>Mark applied</button>
                       <button className="secondary compact"
                               onClick={() => { const note = window.prompt("Why decline? (recorded)") ?? ""; run(() => api.post(`/api/admin/database/access-requests/${r.request_id}/status`, { status: "DECLINED", note }), "Declined."); }}>Decline</button>
                     </span>) },
                 ]} />
      {open && (() => {
        const r = (reqs?.requests ?? []).find((x: any) => x.request_id === open);
        if (!r) return null;
        const ful = r.fulfilment;
        return (
          <div className="card" data-testid="dba-fulfilment">
            <div className="eyebrow quiet">HOW TO APPLY · {r.email} · {r.action} {r.access_level} · database role {ful.database_role}</div>
            <p className="small"><b>Terraform (the reproducible way):</b> add to <code>{ful.terraform.file}</code>, variable <code>{ful.terraform.variable}</code>, then apply. The gate job grants the role on its next run.</p>
            <Copyable label="entry" text={ful.terraform.entry} block />
            <Copyable label="apply" text={ful.terraform.apply} block />
            <p className="small"><b>Or by hand, in the same order:</b></p>
            {ful.gcloud.map((c: string, i: number) => <Copyable key={i} text={c} block />)}
            <p className="small muted">Locally: <code>{ful.local[0]}</code></p>
          </div>
        );
      })()}
    </div>
  );
}
