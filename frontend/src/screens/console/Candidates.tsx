import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../api";
import { Breadcrumbs } from "../../App";
import AddToLibrary from "../../components/AddToLibrary";
import { Badge, FactorLabel, useLoad } from "../../components/common";
import { BulkBar, DataTable, Drawer, Feedback, FilterBar, KeyValue, PAGE, PageHeader, useAction, useUrlFilters, when } from "../../console/components";

const STATUSES = ["SUBMITTED", "APPROVED", "PUBLISHED", "REJECTED", "DRAFT", ""];

/** The library queue (was Scope Item Administration): the Scope Items people
 * proposed — from the form, from a custom line, from a spreadsheet — waiting
 * for a person. Publishing assigns the next identifier for the item's Platform
 * and inherits its Group's approved linkage in one transaction; nothing is in
 * the master until then. One at a time, or a selection at once. */
export default function Candidates() {
  const f = useUrlFilters({ status: "SUBMITTED", q: "", import_id: "" });
  const [data, reload, loadError] = useLoad<any>(
    () => api.get(`/api/candidates?${f.query({ limit: PAGE, offset: f.offset })}`),
    [f.raw.toString()]);
  const { run, error, notice, setError, setNotice } = useAction(reload);
  const [open, setOpen] = useState<any>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [adding, setAdding] = useState(false);

  // what the offering linker did at publication (PLAN.md §31.2.8 d), in one clause
  const linkClause = (l: any) => {
    if (!l || !l.written) return l?.action === "ALREADY_LINKED" ? "" : " Offering: no decision could be made (no linked precedent for its Platform) — see Offering Mapping Review.";
    const where = l.offering_id ? `${l.offering_id}${l.capability_id ? ` · ${l.capability_id}` : ""}` : l.status === "GAP" ? `not productised (${l.gap_cluster_id})` : "enabling";
    if (l.action === "AUTO_LINK") return ` Offering: ${where} (auto, ${l.confidence}) — confirm it on Offering Mapping Review.`;
    if (l.action === "AUTO_OFFERING_CONFIRM_CAPABILITY") return ` Offering: ${where} (auto, ${l.confidence}) — the capability waits for a person.`;
    return ` Offering decision awaiting review (suggested ${where}, ${l.confidence}).`;
  };
  const publishMessage = (r: any) => (r.classified_no_capability
    ? `Published as ${r.si_id}. Its Group has no approved bridge, so a NO_CAPABILITY_LINK classification was proposed — see Data Quality.`
    : `Published as ${r.si_id} with ${r.inherited_l4_rows} inherited bridge rows — capability flows with no mapping step.`) + linkClause(r.offering_link);

  const rows = data?.candidates ?? [];
  const counts = data?.counts ?? {};
  const selectedRows = rows.filter((c: any) => selected.has(c.candidate_id));
  const canBulkReview = selectedRows.length > 0 && selectedRows.every((c: any) => ["SUBMITTED", "IN_REVIEW"].includes(c.status));
  const canBulkPublish = selectedRows.length > 0 && selectedRows.every((c: any) => c.status === "APPROVED");

  return (
    <div>
      <Breadcrumbs trail={[{ label: "Admin Console", to: "/admin" }, { label: "Candidates" }]} />
      <PageHeader eyebrow="SCOPE LIBRARY" title="Candidates"
                  lede="Scope Items proposed for the master, waiting for a person. Blanks stay blank; publication mints the identifier and inherits the Group's approved linkage."
                  actions={<>
                    <Link className="secondary-btn" to="/admin/scope-items/import">Import from spreadsheet</Link>
                    <button className="primary" data-testid="open-add-scope-item" onClick={() => setAdding(true)}>+ Add a Scope Item</button>
                  </>} />
      <p className="small" data-testid="maintenance-pointer">
        <b>Removing an item is not done here.</b> An item already published is mapped, retired or deleted under{" "}
        <Link to="/admin/scope-items">Scope Items</Link>.
      </p>
      <Feedback error={error ?? loadError} notice={notice} onDismissError={() => setError(null)} onDismissNotice={() => setNotice(null)} />

      <FilterBar>
        <div className="segmented">
          {STATUSES.map((s) => (
            <button key={s || "all"} className={f.get("status") === s ? "active" : ""} onClick={() => { f.set("status", s); setSelected(new Set()); }}
                    data-testid={`cand-status-${s || "ALL"}`}>
              {s || "All"}{counts[s] !== undefined && s ? <span className="count">{counts[s]}</span> : null}
            </button>
          ))}
        </div>
        <input placeholder="Search name, platform, group, description" value={f.get("q")} onChange={(e) => f.set("q", e.target.value)} data-testid="cand-search" />
        {f.get("import_id") && (
          <span className="small muted">from one import · <button className="linklike" onClick={() => f.set("import_id", "")}>clear</button></span>
        )}
      </FilterBar>

      <BulkBar count={selected.size} onClear={() => setSelected(new Set())}>
        <button className="primary compact" disabled={!canBulkReview} data-testid="bulk-approve"
                onClick={() => run(() => api.post("/api/candidates/bulk-review", { candidate_ids: [...selected], decision: "APPROVE" }),
                                   (r: any) => `${r.decided} approved. Publish them when you are ready.`).then(() => setSelected(new Set()))}>
          Approve selected
        </button>
        <button className="danger-outline compact" disabled={!canBulkReview}
                onClick={() => run(() => api.post("/api/candidates/bulk-review", { candidate_ids: [...selected], decision: "REJECT" }),
                                   (r: any) => `${r.decided} rejected.`).then(() => setSelected(new Set()))}>
          Reject selected
        </button>
        <button className="primary compact" disabled={!canBulkPublish} data-testid="bulk-publish"
                onClick={() => run(() => api.post("/api/candidates/bulk-publish", { candidate_ids: [...selected] }),
                                   (r: any) => `Published ${r.published}: ${r.results.map((x: any) => x.si_id).join(", ")}.`).then(() => setSelected(new Set()))}>
          Publish selected
        </button>
        {!canBulkReview && !canBulkPublish && <span className="small muted">select rows of one status to act on them together</span>}
      </BulkBar>

      <DataTable
        testid="pager-candidates"
        rows={rows} total={data?.total} offset={f.offset} onOffset={f.setOffset} error={loadError}
        rowKey={(c: any) => c.candidate_id}
        selectable selected={selected} onSelect={setSelected}
        onRowClick={(c: any) => setOpen(c)} activeKey={open?.candidate_id}
        empty="No candidates in this state."
        columns={[
          { key: "template_name", label: "Scope Item", render: (c: any) => (
            <div data-testid={`candidate-${c.template_name}`}>
              <b>{c.template_name}</b>
              <div className="small muted">{c.platform_name} / {c.group_name} {c.is_new_group && <span className="badge proposed">new group</span>}</div>
            </div>) },
          { key: "hours", label: "Hours L / M / H", className: "num", render: (c: any) => `${c.level_1_hours} / ${c.level_2_hours} / ${c.level_3_hours}` },
          { key: "role_name", label: "Role" },
          { key: "designation", label: "Designation", render: (c: any) => <span className="small">{c.designation === "SERVICE_ACTIVITY" ? "service activity" : "platform build"}</span> },
          { key: "origin", label: "From", render: (c: any) => <span className="small muted">{c.import_id ? `import row ${c.import_row_no}` : c.origin_line_id ? "an estimate line" : "the form"}</span> },
          { key: "flags", label: "Checks", render: (c: any) => (
            <span className="small">
              {c.duplicate_natural_key && <span className="warn">duplicate key </span>}
              {c.possible_existing_si_id && <span className="warn">similar to {c.possible_existing_si_id} </span>}
              {c.published_si_id && <b data-testid="published-si">published as {c.published_si_id}</b>}
            </span>) },
          { key: "status", label: "Status", render: (c: any) => <Badge status={c.status} /> },
          { key: "created", label: "Proposed", render: (c: any) => <span className="small muted">{c.created_by}<div>{when(c.created_at)}</div></span> },
          { key: "actions", label: "", render: (c: any) => (
            <span className="rowactions" onClick={(e) => e.stopPropagation()}>
              {["SUBMITTED", "IN_REVIEW"].includes(c.status) && (
                <>
                  <button className="primary compact" data-testid={`approve-${c.template_name}`}
                          onClick={() => run(() => api.post(`/api/candidates/${c.candidate_id}/review`, { decision: "APPROVE" }), `${c.template_name} approved.`)}>Approve</button>
                  <button className="secondary compact"
                          onClick={() => run(() => api.post(`/api/candidates/${c.candidate_id}/review`, { decision: "RETURN", comment: "returned for rework" }), `${c.template_name} returned.`)}>Return</button>
                  <button className="danger-outline compact"
                          onClick={() => run(() => api.post(`/api/candidates/${c.candidate_id}/review`, { decision: "REJECT" }), `${c.template_name} rejected.`)}>Reject</button>
                </>
              )}
              {c.status === "APPROVED" && (
                <button className="primary compact" data-testid={`publish-${c.template_name}`}
                        onClick={() => run(() => api.post(`/api/candidates/${c.candidate_id}/publish`), publishMessage)}>Publish</button>
              )}
            </span>) },
        ]}
      />

      <Drawer open={!!open} onClose={() => setOpen(null)} title={open ? open.template_name : ""} wide testid="candidate-drawer">
        {open && <CandidateDetail id={open.candidate_id} />}
      </Drawer>

      {adding && (
        <AddToLibrary
          onClose={() => setAdding(false)}
          act={async (fn: () => Promise<any>, message: string) => {
            const out = await run(fn, message);
            if (out) { f.set("status", "SUBMITTED"); }
            return out;   // null keeps the form open with what was typed in it
          }}
        />
      )}
    </div>
  );
}

function CandidateDetail({ id }: { id: string }) {
  const [c] = useLoad<any>(() => api.get(`/api/candidates/${id}`), [id]);
  const [suggestions] = useLoad<any>(() => api.get(`/api/candidates/${id}/group-suggestions`), [id]);
  if (!c) return <div className="small muted">Loading…</div>;
  const blank = <span className="blank-marker">blank</span>;
  return (
    <div className="small">
      <KeyValue rows={[
        ["Platform / Group", `${c.platform_name} / ${c.group_name}${c.is_new_group ? " (new group)" : ""}`],
        ["Description", c.description],
        ["Assumptions", c.assumptions ?? blank],
        ["Estimating Factor", <FactorLabel value={c.estimating_factor} />],
        ["Role", c.role_name],
        ["Hours (Low / Medium / High)", `${c.level_1_hours} / ${c.level_2_hours} / ${c.level_3_hours}`],
        ["Scoping guidance", c.scoping_guidance ?? blank],
        ["Scoping questions", c.scoping_questions ?? blank],
        ["Designation", c.designation],
        ["Bindings", c.bound_features?.length ? `${c.bound_features.length} L4 feature(s)` : "none — inherits its Group on publication"],
        ["Provenance", c.import_id ? `import ${c.import_id} row ${c.import_row_no}` : c.origin_line_id ? `estimate line ${c.origin_line_id}` : "the form"],
        ["Proposed by", `${c.created_by} · ${when(c.created_at)}`],
        ["Reviews", c.reviews?.length ? c.reviews.map((r: any) => `${r.reviewer}: ${r.decision}${r.comment ? ` (${r.comment})` : ""}`).join("; ") : "none yet"],
        ["Published as", c.published_si_id ?? "—"],
      ]} />
      {c.is_new_group && suggestions?.suggestions?.length > 0 && (
        <div>
          <div className="eyebrow quiet">BRIDGE SUGGESTIONS FROM SIBLING GROUPS</div>
          {suggestions.suggestions.slice(0, 5).map((s: any) => (
            <div key={s.l4_key}>{s.feature_name} ({s.sub_cap_id} · {s.l3_id}) — carried by {s.sibling_items_carrying} sibling items</div>
          ))}
        </div>
      )}
    </div>
  );
}
