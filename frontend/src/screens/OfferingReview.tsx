import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { Breadcrumbs } from "../App";
import { METHOD_LABELS, decisionLabel, useLoad } from "../components/common";
import { BulkBar, DataTable, Drawer, Feedback, FilterBar, KeyValue, PAGE, PageHeader, StatusPill, useAction, useUrlFilters, when } from "../console/components";

/** Productised Offering Mapping Review — the direct link (migration 0016,
 * PLAN.md §31.2.5, §31.2.8).
 *
 * One decision per Scope Item: productised (which offering, which
 * capability), enabling, or a named gap, with the routing rule, confidence
 * and reason behind it. The reference workbook's 387 rows arrive PROPOSED and
 * reach nothing until a person approves them — in bulk by confidence band
 * (High, then Medium), then the Low rows singly. An automatic decision made at
 * publication is confirmed here; a reviewer's own decision replaces whatever
 * stood, with a reason, and the database refuses what the contract forbids.
 * The catalogue's own derivation is read beside the decision, as evidence. */
const STATES: Array<[string, string]> = [
  ["PROPOSED", "Awaiting approval"], ["UNCONFIRMED", "Automatic, unconfirmed"], ["CAPABILITY_TO_CONFIRM", "Capability to confirm"],
  ["APPROVED", "Approved"], ["REJECTED", "Rejected"], ["", "All"]];
const LINK_STATUS_LABEL: Record<string, string> = { PRODUCTISED: "Productised", ENABLING: "Enabling", GAP: "Not productised" };

export default function OfferingReview() {
  const f = useUrlFilters({ state: "PROPOSED", link_status: "", confidence: "", platform: "", offering: "", q: "", si_id: "" });
  const [data, reload, loadError] = useLoad<any>(
    () => api.get(`/api/offering-review/items?${f.query({ limit: PAGE, offset: f.offset })}`), [f.raw.toString()]);
  const [reference] = useLoad<any>(() => api.get("/api/offering-review/offerings"), []);
  const { run, error, notice, busy, setError, setNotice } = useAction(reload);
  const [open, setOpen] = useState<string | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());

  const rows: any[] = data?.items ?? [];
  const counts = data?.counts ?? {};
  const countFor: Record<string, number | undefined> = {
    PROPOSED: counts.proposed, UNCONFIRMED: counts.unconfirmed, CAPABILITY_TO_CONFIRM: counts.capability_to_confirm,
    APPROVED: counts.approved, REJECTED: counts.rejected };
  const selectedRows = rows.filter((r) => selected.has(r.si_id));
  const canApprove = selectedRows.length > 0 && selectedRows.every((r) => ["PROPOSED", "IN_REVIEW"].includes(r.mapping_status));
  const canConfirm = selectedRows.length > 0 && selectedRows.every((r) => r.mapping_status === "APPROVED" && (r.auto_unconfirmed || r.capability_confirmed === false));
  const platforms: string[] = reference?.platform_guard?.map((g: any) => g.platform_name) ?? [];

  const decideMany = (decision: "APPROVE" | "REJECT") => run(async () => {
    let n = 0;
    for (const r of selectedRows) { await api.post(`/api/offering-review/items/${encodeURIComponent(r.si_id)}/decision`, { decision }); n += 1; }
    return n;
  }, (n: number) => `${n} decision${n === 1 ? "" : "s"} ${decision === "APPROVE" ? "approved" : "rejected"}.`).then(() => setSelected(new Set()));
  const confirmMany = () => run(async () => {
    let n = 0;
    for (const r of selectedRows) { await api.post(`/api/offering-review/items/${encodeURIComponent(r.si_id)}/confirm`); n += 1; }
    return n;
  }, (n: number) => `${n} automatic decision${n === 1 ? "" : "s"} confirmed under your name.`).then(() => setSelected(new Set()));

  return (
    <div>
      <Breadcrumbs trail={[{ label: "Admin Console", to: "/admin" }, { label: "Offering Mapping Review" }]} />
      <PageHeader eyebrow="LINKAGE" title="Productised Offering Mapping Review"
                  lede="One decision per Scope Item: productised — which of the eight offerings and which of its capabilities — enabling, or a named gap. The offering comes from a routing rule, never from a model; the reference workbook's rows arrive proposed and reach nothing until you approve them; a reviewer's decision replaces any other, with a reason."
                  actions={<Link className="secondary-btn" to="/admin/offering/rules">Routing rules</Link>} />
      <Feedback error={error ?? loadError} notice={notice} onDismissError={() => setError(null)} onDismissNotice={() => setNotice(null)} />

      {counts.proposed > 0 && (
        <div className="card" data-testid="or-bulk">
          <div className="eyebrow quiet">TAKE THE REFERENCE ON · {counts.proposed} AWAITING APPROVAL</div>
          <p className="small muted">High then Medium in bulk, each row audited under your name; the {counts.proposed_l ?? 0} Low-confidence rows are decided one at a time with the workbook's reason beside each.</p>
          <div className="inline-fields">
            <button className="primary compact" disabled={busy || !counts.proposed_h} data-testid="or-approve-h"
                    onClick={() => run(() => api.post("/api/offering-review/bulk-approve", { confidence: ["H"] }), (r: any) => `${r.approved} High-confidence decisions approved.`)}>
              Approve all High ({counts.proposed_h ?? 0})
            </button>
            <button className="primary compact" disabled={busy || !counts.proposed_m} data-testid="or-approve-m"
                    onClick={() => run(() => api.post("/api/offering-review/bulk-approve", { confidence: ["M"] }), (r: any) => `${r.approved} Medium-confidence decisions approved.`)}>
              Approve all Medium ({counts.proposed_m ?? 0})
            </button>
            <button className="secondary compact" disabled={busy || !counts.proposed_l} data-testid="or-show-l"
                    onClick={() => { f.set("state", "PROPOSED"); f.set("confidence", "L"); }}>
              Show the {counts.proposed_l ?? 0} Low rows
            </button>
          </div>
        </div>
      )}

      <FilterBar>
        <div className="segmented">
          {STATES.map(([s, label]) => (
            <button key={s || "all"} className={f.get("state") === s ? "active" : ""} data-testid={`or-state-${s || "ALL"}`}
                    onClick={() => { f.set("state", s); setSelected(new Set()); }}>
              {label}{s && countFor[s] !== undefined ? <span className="count">{countFor[s]}</span> : null}
            </button>
          ))}
        </div>
        <select value={f.get("link_status")} onChange={(e) => f.set("link_status", e.target.value)} data-testid="or-link-status">
          <option value="">Any status</option>
          {Object.entries(LINK_STATUS_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        <select value={f.get("confidence")} onChange={(e) => f.set("confidence", e.target.value)} data-testid="or-confidence">
          <option value="">Any confidence</option><option value="H">High</option><option value="M">Medium</option><option value="L">Low</option>
        </select>
        <select value={f.get("platform")} onChange={(e) => f.set("platform", e.target.value)} data-testid="or-platform">
          <option value="">Any platform</option>
          {platforms.map((p) => <option key={p}>{p}</option>)}
        </select>
        <select value={f.get("offering")} onChange={(e) => f.set("offering", e.target.value)} data-testid="or-offering">
          <option value="">Any offering</option>
          {(reference?.offerings ?? []).map((o: any) => <option key={o.offering_id} value={o.offering_id}>{o.offering_name}</option>)}
        </select>
        <input placeholder="Search identifier, name, offering, capability" value={f.get("q")} onChange={(e) => f.set("q", e.target.value)} data-testid="or-search" />
        <input placeholder="SI_ID" value={f.get("si_id")} onChange={(e) => f.set("si_id", e.target.value.toUpperCase())} data-testid="or-item-filter" style={{ maxWidth: "9rem" }} />
      </FilterBar>

      <BulkBar count={selected.size} onClear={() => setSelected(new Set())}>
        <button className="primary compact" disabled={!canApprove || busy} data-testid="or-bulk-approve" onClick={() => decideMany("APPROVE")}>Approve selected</button>
        <button className="danger-outline compact" disabled={!canApprove || busy} onClick={() => decideMany("REJECT")}>Reject selected</button>
        <button className="primary compact" disabled={!canConfirm || busy} data-testid="or-bulk-confirm" onClick={confirmMany}>Confirm selected</button>
        {!canApprove && !canConfirm && <span className="small muted">select rows of one state to act on them together</span>}
      </BulkBar>

      <DataTable
        testid="or-table" dense
        rows={rows} total={data?.total} offset={f.offset} onOffset={f.setOffset} error={loadError}
        rowKey={(r: any) => r.si_id}
        selectable selected={selected} onSelect={setSelected}
        onRowClick={(r: any) => setOpen(r.si_id)} activeKey={open}
        empty="No decisions in this state."
        columns={[
          { key: "item", label: "Scope Item", render: (r: any) => (
            <div data-testid={`or-row-${r.si_id}`}>
              <span className="siid">{r.si_id}</span> <b>{r.template_name}</b>
              <div className="small muted">{r.platform_name} / {r.group_name}</div>
            </div>) },
          { key: "decision", label: "Decision", render: (r: any) => (
            <div className="small">
              <span className={`pill ${r.link_status === "PRODUCTISED" ? "quiet" : r.link_status === "GAP" ? "stale" : "pending"}`}>{LINK_STATUS_LABEL[r.link_status] ?? "—"}</span>{" "}
              {r.link_status === "PRODUCTISED" && <>{r.offering_name} <span className="muted">· {r.capability_name}</span></>}
              {r.link_status === "ENABLING" && <span className="muted">set-up for {(r.enables_offering_ids ?? []).join(", ") || "its offerings"}</span>}
              {r.link_status === "GAP" && <span className="muted">gap: {r.gap_candidate_offering}</span>}
            </div>) },
          { key: "why", label: "Why", render: (r: any) => (
            <span className="small muted">
              {r.confidence && <>conf. {r.confidence} · </>}{r.rule_id ? `rule ${r.rule_id}` : r.link_status === "PRODUCTISED" ? "overridden" : "no rule needed"}
              {r.override_reason && <> · override: {r.override_reason}</>}
              {r.routed_offering_id && r.link_status === "PRODUCTISED" && r.routed_offering_id !== r.gtm_offering_id && <span className="warn"> · rule says {r.routed_offering_id}</span>}
            </span>) },
          { key: "method", label: "Decided by", render: (r: any) => <span className="small muted">{METHOD_LABELS[r.method] ?? r.method}{r.reviewed_by && r.reviewed_by !== "autolink" ? ` · ${r.reviewed_by}` : ""}</span> },
          { key: "state", label: "State", render: (r: any) => (
            <span>
              <StatusPill value={r.mapping_status} />
              {r.auto_unconfirmed && <span className="pill pending small">auto</span>}
              {r.capability_confirmed === false && <span className="pill pending small">capability?</span>}
            </span>) },
          { key: "actions", label: "", render: (r: any) => (
            <span className="rowactions" onClick={(e) => e.stopPropagation()}>
              {["PROPOSED", "IN_REVIEW"].includes(r.mapping_status) && (
                <>
                  <button className="primary compact" data-testid={`or-approve-${r.si_id}`}
                          onClick={() => run(() => api.post(`/api/offering-review/items/${encodeURIComponent(r.si_id)}/decision`, { decision: "APPROVE" }), `${r.si_id} approved — it is on the Offering rail now.`)}>Approve</button>
                  <button className="danger-outline compact"
                          onClick={() => run(() => api.post(`/api/offering-review/items/${encodeURIComponent(r.si_id)}/decision`, { decision: "REJECT" }), `${r.si_id} rejected — replace it with your own decision.`)}>Reject</button>
                </>
              )}
              {r.mapping_status === "APPROVED" && (r.auto_unconfirmed || r.capability_confirmed === false) && (
                <button className="primary compact" data-testid={`or-confirm-${r.si_id}`}
                        onClick={() => run(() => api.post(`/api/offering-review/items/${encodeURIComponent(r.si_id)}/confirm`), `${r.si_id} confirmed under your name.`)}>Confirm</button>
              )}
              <button className="secondary compact" onClick={() => setOpen(r.si_id)}>Open</button>
            </span>) },
        ]}
      />

      <Drawer open={!!open} onClose={() => setOpen(null)} title={open ?? ""} wide testid="or-drawer">
        {open && <Decision siId={open} reference={reference} run={run} onChanged={() => { void reload(); }} />}
      </Drawer>
    </div>
  );
}

/** One item: the decision as it stands, what the rule says, the secondary
 * links, the catalogue's evidence — and the form to replace it. */
function Decision({ siId, reference, run, onChanged }: { siId: string; reference: any; run: any; onChanged: () => void }) {
  const [d, reload] = useLoad<any>(() => api.get(`/api/offering-review/items/${encodeURIComponent(siId)}`), [siId]);
  const [form, setForm] = useState<any>(null);
  if (!d) return <div className="small muted">Loading…</div>;
  const offerings: any[] = reference?.offerings ?? [];
  const gaps: any[] = reference?.gap_clusters ?? [];
  const allowed: string[] = reference?.platform_guard?.find((g: any) => g.platform_name === d.platform_name)?.offering_ids ?? [];
  const start = () => setForm({
    link_status: d.link_status ?? "PRODUCTISED", gtm_offering_id: d.gtm_offering_id ?? d.routed_offering_id ?? "",
    capability_id: d.capability_id ?? "", gap_cluster_id: d.gap_cluster_id ?? "", confidence: "H", reason: "", override_reason: "" });
  const caps = (form && offerings.find((o) => o.offering_id === form.gtm_offering_id)?.capabilities) ?? [];
  const disagrees = form && form.link_status === "PRODUCTISED" && d.routed_offering_id && form.gtm_offering_id !== d.routed_offering_id;
  const ready = form && form.reason.trim() && (
    (form.link_status === "PRODUCTISED" && form.gtm_offering_id && form.capability_id && (!disagrees || form.override_reason.trim()))
    || (form.link_status === "GAP" && form.gap_cluster_id)
    || form.link_status === "ENABLING");
  const save = () => run(() => api.put(`/api/offering-review/items/${encodeURIComponent(siId)}`, {
    link_status: form.link_status,
    gtm_offering_id: form.link_status === "PRODUCTISED" ? form.gtm_offering_id : null,
    capability_id: form.link_status === "PRODUCTISED" ? form.capability_id : null,
    gap_cluster_id: form.link_status === "GAP" ? form.gap_cluster_id : null,
    confidence: form.confidence, reason: form.reason.trim(), override_reason: form.override_reason.trim() || null,
  }), `${siId}: your decision stands.`).then((out: any) => { if (out) { setForm(null); void reload(); onChanged(); } });

  return (
    <div className="small" data-testid="or-detail">
      <KeyValue rows={[
        ["Scope Item", <><b>{d.template_name}</b><div className="muted">{d.platform_name} / {d.group_name}</div></>],
        ["Decision", <b data-testid="or-detail-label">{decisionLabel(d)}</b>],
        ["State", <><StatusPill value={d.mapping_status} />{d.auto_unconfirmed ? " automatic, not yet confirmed by a person" : ""}</>],
        ["Decided by", d.method ? `${METHOD_LABELS[d.method] ?? d.method}${d.reviewed_by ? ` · ${d.reviewed_by} · ${when(d.reviewed_at)}` : ""}` : "—"],
        ["Confidence", d.confidence ?? "—"],
        ["Routing rule", d.routed_rule_id === "NO_RULE" ? "no rule matches this item" : <>{d.routed_rule_id} → {d.routed_offering_id}{d.gtm_offering_id && d.routed_offering_id !== d.gtm_offering_id && d.link_status === "PRODUCTISED" ? <span className="warn"> — overridden: {d.override_reason}</span> : null}</>],
        ["Reason", d.rationale ?? "—"],
        ["Also delivers / enables", d.secondary?.length ? d.secondary.map((x: any) => `${x.link_type === "ENABLES" ? "enables" : "also delivers"} ${x.offering_name}${x.capability_name ? ` · ${x.capability_name}` : ""} (${x.confidence})`).join("; ") : "—"],
        ["Mapping version", d.mapping_version ?? "—"],
      ]} />

      <div className="eyebrow quiet">CATALOGUE EVIDENCE · WHAT THE SUB-CAPABILITY MATRIX REACHES</div>
      {d.catalogue_evidence?.length ? (
        <ul className="small muted">
          {d.catalogue_evidence.map((e: any) => (
            <li key={e.catalogue_offering_id}>{e.offering_name} <span className="siid">{e.catalogue_offering_id}</span> · overlap {e.overlap_count}/{e.item_l2_count} · {e.alignment_status}{e.gtm_offering_id ? ` → ${e.gtm_offering_id}` : " (not a GTM offering)"}</li>
          ))}
        </ul>
      ) : <p className="small muted">The catalogue's derivation reaches no offering for this item.</p>}

      {!form && (
        <button className="secondary compact" data-testid="or-replace" onClick={start}>Replace with my decision</button>
      )}
      {form && (
        <div className="card" data-testid="or-sme-form">
          <div className="eyebrow quiet">YOUR DECISION · REPLACES WHAT STANDS, WITH A REASON</div>
          <div className="segmented">
            {Object.entries(LINK_STATUS_LABEL).map(([k, v]) => (
              <button key={k} className={form.link_status === k ? "active" : ""} onClick={() => setForm({ ...form, link_status: k })} data-testid={`or-sme-${k}`}>{v}</button>
            ))}
          </div>
          {form.link_status === "PRODUCTISED" && (
            <div className="inline-fields">
              <select value={form.gtm_offering_id} onChange={(e) => setForm({ ...form, gtm_offering_id: e.target.value, capability_id: "" })} data-testid="or-sme-offering">
                <option value="">Offering…</option>
                {offerings.map((o) => <option key={o.offering_id} value={o.offering_id} disabled={allowed.length > 0 && !allowed.includes(o.offering_id)}>{o.offering_name}{allowed.length > 0 && !allowed.includes(o.offering_id) ? " — not allowed for this platform" : ""}</option>)}
              </select>
              <select value={form.capability_id} onChange={(e) => setForm({ ...form, capability_id: e.target.value })} data-testid="or-sme-capability" disabled={!form.gtm_offering_id}>
                <option value="">Capability…</option>
                {caps.map((c: any) => <option key={c.capability_id} value={c.capability_id}>{c.capability_id} {c.capability_name}</option>)}
              </select>
            </div>
          )}
          {form.link_status === "GAP" && (
            <select value={form.gap_cluster_id} onChange={(e) => setForm({ ...form, gap_cluster_id: e.target.value })} data-testid="or-sme-gap">
              <option value="">Gap cluster…</option>
              {gaps.map((g) => <option key={g.gap_cluster_id} value={g.gap_cluster_id}>{g.gap_cluster_id} {g.candidate_offering}</option>)}
            </select>
          )}
          <div className="inline-fields">
            <select value={form.confidence} onChange={(e) => setForm({ ...form, confidence: e.target.value })}>
              <option value="H">High confidence</option><option value="M">Medium</option><option value="L">Low</option>
            </select>
            <input className="grow" placeholder="Why? Recorded on the row and in the audit ledger." value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} data-testid="or-sme-reason" />
          </div>
          {disagrees && (
            <div>
              <p className="small warn">Rule {d.routed_rule_id} routes this item to {d.routed_offering_id}. Choosing {form.gtm_offering_id} needs an override reason — the database refuses it otherwise.</p>
              <input className="grow" placeholder="Override reason" value={form.override_reason} onChange={(e) => setForm({ ...form, override_reason: e.target.value })} data-testid="or-sme-override" />
            </div>
          )}
          <div className="inline-fields">
            <button className="primary compact" disabled={!ready} onClick={save} data-testid="or-sme-save">Save my decision</button>
            <button className="linklike" onClick={() => setForm(null)}>Cancel</button>
          </div>
        </div>
      )}
    </div>
  );
}
