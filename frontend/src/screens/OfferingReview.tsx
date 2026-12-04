import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { Breadcrumbs } from "../App";
import { ACCURACY_LABELS, LINK_STATUS_LABELS, METHOD_LABELS, VERDICT_LABELS, decisionLabel, serviceWords, targetWords, useLoad, dialogs } from "../components/common";
import { BulkBar, DataTable, Drawer, Feedback, FilterBar, KeyValue, PAGE, PageHeader, StatusPill, useAction, useUrlFilters, when } from "../console/components";

/** Productised Offering Mapping Review — the decision row in schema offering
 * (migrations 0015 + 0016, MAP-2026-10-06-v5.5; PLAN.md §31.2.5, §32.5, §33.4).
 *
 * One decision per Scope Item: productised (which offering, which data-product
 * offering for Data Modernization, which capability — three fields, printed
 * apart), enabling, a named gap, or a delivery service with its type —
 * with the routing rule, confidence and reason behind it. The reference
 * workbook's 387 rows arrive PROPOSED and reach nothing until a person
 * approves them — in bulk by confidence band (High, then Medium), then the Low
 * rows singly. The reference left four business rulings open (R1–R4): they are
 * decided here, each changing only its own rows. An automatic decision made at
 * publication sits in the "Auto-approved — confirm" queue until a person
 * confirms or reverts it; a later reference's proposal against a reviewed
 * decision waits in the ledger; a companion rule's proposal waits for a
 * person; a reviewer's own decision replaces whatever stood, with a reason,
 * and the database refuses what the contract forbids. Membership is every
 * DELIVERS link — "builds" and "enables" are shown apart. */
const STATES: Array<[string, string]> = [
  ["PROPOSED", "Awaiting approval"], ["PENDING_RULING", "Pending a ruling"], ["UNCONFIRMED", "Auto-approved — confirm"],
  ["CAPABILITY_TO_CONFIRM", "Capability to confirm"], ["APPROVED", "Approved"], ["REJECTED", "Rejected"], ["", "All"]];
const PANELS: Array<[string, string]> = [
  ["", "Decisions"], ["rulings", "Pending rulings"], ["reference-changes", "Reference changes"],
  ["companions", "Companion proposals"], ["not-estimable", "Not estimable"], ["disagreement", "Delivery services: two lists"],
  ["gaps", "Gaps and traceability"]];

export default function OfferingReview() {
  const f = useUrlFilters({ state: "PROPOSED", link_status: "", confidence: "", platform: "", offering: "", data_product: "", q: "", si_id: "", panel: "" });
  const [data, reload, loadError] = useLoad<any>(
    () => api.get(`/api/offering-review/items?${f.query({ limit: PAGE, offset: f.offset })}`), [f.raw.toString()]);
  const [reference] = useLoad<any>(() => api.get("/api/offering-review/offerings"), []);
  const [rulings, reloadRulings] = useLoad<any>(() => api.get("/api/offering-review/rulings"), []);
  const { run, error, notice, busy, setError, setNotice } = useAction(async () => { await reload(); await reloadRulings(); });
  const [open, setOpen] = useState<string | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());

  const rows: any[] = data?.items ?? [];
  const counts = data?.counts ?? {};
  const countFor: Record<string, number | undefined> = {
    PROPOSED: counts.proposed, PENDING_RULING: counts.pending_ruling, UNCONFIRMED: counts.unconfirmed, CAPABILITY_TO_CONFIRM: counts.capability_to_confirm,
    APPROVED: counts.approved, REJECTED: counts.rejected };
  const selectedRows = rows.filter((r) => selected.has(r.si_id));
  const canApprove = selectedRows.length > 0 && selectedRows.every((r) => ["PROPOSED", "IN_REVIEW"].includes(r.mapping_status));
  const canConfirm = selectedRows.length > 0 && selectedRows.every((r) => r.mapping_status === "APPROVED" && (r.auto_unconfirmed || r.capability_confirmed === false));
  const platforms: string[] = reference?.platform_guard?.map((g: any) => g.platform_name) ?? [];
  const panel = f.get("panel");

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
  const revertOne = async (r: any) => {
    const note = await dialogs.prompt(`Why does ${r.si_id}'s automatic decision not stand? The note is recorded on the row.`);
    if (!note || !note.trim()) return;
    void run(() => api.post(`/api/offering-review/items/${encodeURIComponent(r.si_id)}/revert`, { note: note.trim() }), `${r.si_id} reverted — it is off every rail until a person decides it.`);
  };

  return (
    <div>
      <Breadcrumbs trail={[{ label: "Admin Console", to: "/admin" }, { label: "Offering Mapping Review" }]} />
      <PageHeader eyebrow="LINKAGE" title="Productised Offering Mapping Review"
                  lede="One decision per Scope Item: productised — which of the eight offerings, which data-product offering for Data Modernization, and which capability, three fields printed apart — enabling, a named gap, or a delivery service with its type. The offering comes from a routing rule, never from a model; a delivery service is named by a service rule and never gets an offering; the reference workbook's rows arrive proposed and reach nothing until you approve them; a reviewer's decision replaces any other, with a reason. An item belongs to every offering it builds a capability of — 'builds' and 'enables' are shown apart."
                  actions={<Link className="secondary-btn" to="/admin/offering/rules">Routing and service rules</Link>} />
      <Feedback error={error ?? loadError} notice={notice} onDismissError={() => setError(null)} onDismissNotice={() => setNotice(null)} />

      <div className="segmented" data-testid="or-panels">
        {PANELS.map(([p, label]) => (
          <button key={p || "decisions"} className={panel === p ? "active" : ""} data-testid={`or-panel-${p || "decisions"}`} onClick={() => f.set("panel", p)}>
            {label}
            {p === "rulings" && rulings?.pending_rulings > 0 && <span className="count">{rulings.pending_rulings}</span>}
          </button>
        ))}
      </div>

      {panel === "rulings" && <RulingsCard rulings={rulings} reference={reference} run={run} busy={busy} />}
      {panel === "reference-changes" && <ReferenceChanges run={run} busy={busy} />}
      {panel === "companions" && <Companions run={run} busy={busy} />}
      {panel === "not-estimable" && <NotEstimable />}
      {panel === "disagreement" && <Disagreement />}
      {panel === "gaps" && <Gaps />}

      {panel === "" && (
        <>
          {counts.proposed > 0 && (
            <div className="card" data-testid="or-bulk">
              <div className="eyebrow quiet">TAKE THE REFERENCE ON · {counts.proposed} AWAITING APPROVAL</div>
              <p className="small muted">High then Medium in bulk, each row audited under your name; the {counts.proposed_l ?? 0} Low-confidence rows are decided one at a time with the workbook's reason beside each. The {counts.pending_ruling ?? 0} rows pending a ruling are approved like any other; the ruling decides their content, under <b>Pending rulings</b>.</p>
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
                        onClick={() => f.setMany({ state: "PROPOSED", confidence: "L" })}>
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
              {Object.entries(LINK_STATUS_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
            <select value={f.get("confidence")} onChange={(e) => f.set("confidence", e.target.value)} data-testid="or-confidence">
              <option value="">Any confidence</option><option value="H">High</option><option value="M">Medium</option><option value="L">Low</option>
            </select>
            <select value={f.get("platform")} onChange={(e) => f.set("platform", e.target.value)} data-testid="or-platform">
              <option value="">Any platform</option>
              {platforms.map((p) => <option key={p}>{p}</option>)}
            </select>
            <select value={f.get("offering")} onChange={(e) => { f.set("offering", e.target.value); f.set("data_product", ""); }} data-testid="or-offering">
              <option value="">Any offering</option>
              {(reference?.offerings ?? []).map((o: any) => <option key={o.offering_id} value={o.offering_id}>{o.offering_name}</option>)}
            </select>
            {f.get("offering") === "OFF-DMOD" && (
              <select value={f.get("data_product")} onChange={(e) => f.set("data_product", e.target.value)} data-testid="or-data-product">
                <option value="">Any data product</option>
                {(reference?.offerings?.find((o: any) => o.offering_id === "OFF-DMOD")?.data_products ?? []).map((d: any) => <option key={d.offering_id} value={d.offering_id}>{d.offering_name}</option>)}
              </select>
            )}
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
              { key: "decision", label: "Decision", render: (r: any) => <DecisionCell r={r} /> },
              { key: "why", label: "Why", render: (r: any) => (
                <span className="small muted">
                  {r.confidence && <>conf. {r.confidence} · </>}{r.rule_id ? `rule ${r.rule_id}` : r.link_status === "PRODUCTISED" ? "overridden" : r.link_status === "DELIVERY_SERVICE" ? `service rule ${r.detected_service_rule_id ?? ""}` : "no rule needed"}
                  {r.override_reason && <> · override: {r.override_reason}</>}
                  {r.routed_offering_id && r.link_status === "PRODUCTISED" && r.routed_offering_id !== r.gtm_offering_id && <span className="warn"> · rule says {r.routed_offering_id}</span>}
                  {r.decision_status === "PENDING_RULING" && <span className="warn"> · pending {r.ruling_id}</span>}
                </span>) },
              { key: "method", label: "Decided by", render: (r: any) => <span className="small muted">{METHOD_LABELS[r.method] ?? r.method}{r.reviewed_by && r.reviewed_by !== "autolink" ? ` · ${r.reviewed_by}` : ""}</span> },
              { key: "state", label: "State", render: (r: any) => (
                <span>
                  <StatusPill value={r.mapping_status} />
                  {r.auto_unconfirmed && <span className="pill pending small">auto</span>}
                  {r.capability_confirmed === false && <span className="pill pending small">capability?</span>}
                  {r.decision_status === "PENDING_RULING" && <span className="pill stale small" data-testid={`or-ruling-pill-${r.si_id}`}>ruling</span>}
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
                  {r.mapping_status === "APPROVED" && r.auto_unconfirmed && (
                    <button className="danger-outline compact" data-testid={`or-revert-${r.si_id}`} onClick={() => revertOne(r)}>Revert</button>
                  )}
                  <button className="secondary compact" onClick={() => setOpen(r.si_id)}>Open</button>
                </span>) },
            ]}
          />
        </>
      )}

      <Drawer open={!!open} onClose={() => setOpen(null)} title={open ?? ""} wide testid="or-drawer">
        {open && <Decision siId={open} reference={reference} run={run} onChanged={() => { void reload(); }} />}
      </Drawer>
    </div>
  );
}

function DecisionCell({ r }: { r: any }) {
  const tone = r.link_status === "PRODUCTISED" ? "quiet" : r.link_status === "GAP" ? "stale" : r.link_status === "DELIVERY_SERVICE" ? "role" : "pending";
  return (
    <div className="small">
      <span className={`pill ${tone}`}>{LINK_STATUS_LABELS[r.link_status] ?? "—"}</span>{" "}
      {r.link_status === "PRODUCTISED" && <>{r.offering_name}{r.data_product_offering_name && <span data-testid={`or-dp-${r.si_id}`}> <span className="pill quiet small">{r.data_product_offering_name}</span></span>} <span className="muted">· {r.capability_name}</span>
        {(r.also_delivers?.length ?? 0) > 0 && <span className="muted"> · also builds for {r.also_delivers.join(", ")}</span>}</>}
      {r.link_status === "ENABLING" && <span className="muted">set-up for {(r.enables_offering_ids ?? []).join(", ") || "its offerings"}</span>}
      {r.link_status === "GAP" && <span className="muted">gap: {r.gap_candidate_offering}{r.gap_cluster_active === false ? " (retired cluster)" : ""}</span>}
      {r.link_status === "DELIVERY_SERVICE" && <span className="muted" data-testid={`or-service-${r.si_id}`}>{serviceWords(r.service_type)} · no offering</span>}
    </div>
  );
}

/** The four rulings the reference left to the business (D-M1): the question
 * as the workbook words it, the rows waiting, and the options — one decision
 * changes only the rows carrying that ruling. */
function RulingsCard({ rulings, reference, run, busy }: { rulings: any; reference: any; run: any; busy: boolean }) {
  const [form, setForm] = useState<Record<string, { decision: string; note: string; gap_cluster_id: string; service_type: string }>>({});
  if (!rulings) return <div className="small muted">Loading…</div>;
  const gaps: any[] = (reference?.gap_clusters ?? []).filter((g: any) => g.is_active);
  const types: any[] = reference?.service_types ?? [];
  return (
    <div data-testid="or-rulings">
      <p className="small muted">The reference mapping (MAP-2026-10-06-v5.5, data v5.4) left {rulings.pending_rows} rows under four business rulings. Each ruling is decided once, for every row still carrying it; a decision that changes a row becomes yours (method SME) and is audited row by row. Nothing else moves.</p>
      {rulings.rulings.map((r: any) => {
        const st = form[r.ruling_id] ?? { decision: "", note: "", gap_cluster_id: "", service_type: "" };
        const set = (patch: any) => setForm({ ...form, [r.ruling_id]: { ...st, ...patch } });
        const needsGap = st.decision === "GAP" && r.ruling_id !== "R1-INTEGRATION";
        const ready = st.decision && st.note.trim() && (!needsGap || st.gap_cluster_id);
        return (
          <div className="card" key={r.ruling_id} data-testid={`or-ruling-${r.ruling_id}`}>
            <div className="eyebrow quiet">{r.ruling_id} · {r.pending ? `${r.pending} ROWS WAITING` : r.decided ? `DECIDED · ${r.decision} · ${r.decided_by} · ${when(r.decided_at)}` : "NO ROWS"}</div>
            <p><b>{r.question}</b></p>
            {r.pending > 0 && (
              <>
                <details className="small">
                  <summary className="muted">The {r.pending} rows</summary>
                  <ul className="small">
                    {r.rows.map((x: any) => (
                      <li key={x.si_id}><span className="siid">{x.si_id}</span> {x.template_name} <span className="muted">· {x.platform_name} · {decisionLabel(x)}{x.delivers_offering_ids?.length > 1 ? ` · builds for ${x.delivers_offering_ids.join(", ")}` : ""}{x.capability_classification ? ` · classified ${x.capability_classification}` : ""}</span></li>
                    ))}
                  </ul>
                </details>
                <div className="ruling-options">
                  {Object.entries(r.options).map(([k, text]: [string, any]) => (
                    <label key={k} className="check small" data-testid={`or-ruling-${r.ruling_id}-${k}`}>
                      <input type="radio" name={`ruling-${r.ruling_id}`} checked={st.decision === k} onChange={() => set({ decision: k })} /> <b>{k}</b> — {text}
                    </label>
                  ))}
                </div>
                <div className="inline-fields">
                  {needsGap && (
                    <select value={st.gap_cluster_id} onChange={(e) => set({ gap_cluster_id: e.target.value })} data-testid={`or-ruling-${r.ruling_id}-gap`}>
                      <option value="">Active gap cluster…</option>
                      {gaps.map((g) => <option key={g.gap_cluster_id} value={g.gap_cluster_id}>{g.gap_cluster_id} {g.candidate_offering}</option>)}
                    </select>
                  )}
                  {st.decision === "RECLASSIFY" && (
                    <select value={st.service_type} onChange={(e) => set({ service_type: e.target.value })} data-testid={`or-ruling-${r.ruling_id}-type`}>
                      <option value="">Fallback service type…</option>
                      {types.map((t) => <option key={t.service_type} value={t.service_type}>{serviceWords(t.service_type)}</option>)}
                    </select>
                  )}
                  <input className="grow" placeholder="Your note — recorded on every row and in the audit ledger" value={st.note} onChange={(e) => set({ note: e.target.value })} data-testid={`or-ruling-${r.ruling_id}-note`} />
                  <button className="primary compact" disabled={!ready || busy} data-testid={`or-ruling-${r.ruling_id}-apply`}
                          onClick={() => run(() => api.post(`/api/offering-review/rulings/${r.ruling_id}`, {
                            decision: st.decision, note: st.note.trim(), gap_cluster_id: st.gap_cluster_id || null, service_type: st.service_type || null }),
                            (out: any) => `${r.ruling_id} decided ${out.decision}: ${out.changed.length} row(s) changed, ${out.kept.length} kept${out.kept_by_guard?.length ? `, ${out.kept_by_guard.length} kept by the platform guard` : ""}${out.classification_changes?.length ? `; ${out.classification_changes.length} capability classification(s) follow` : ""}.`)}>
                    Decide {r.ruling_id}
                  </button>
                </div>
              </>
            )}
          </div>
        );
      })}
    </div>
  );
}

/** The sync ledger (D-M4): a later reference disagreed with a decision a person
 * approved or touched; the proposal waits, the decision stands. */
function ReferenceChanges({ run, busy }: { run: any; busy: boolean }) {
  const [status, setStatus] = useState("PENDING");
  const [data, reload] = useLoad<any>(() => api.get(`/api/offering-review/reference-changes?status=${status}`), [status]);
  const act = (fn: () => Promise<any>, msg: string) => run(fn, msg).then(() => reload());
  return (
    <div data-testid="or-reference-changes">
      <p className="small muted">A later version of the reference mapping never overwrites a decision a person approved or touched: it proposes, here. Applying writes the reference's row as your decision and re-resolves lines in editable revisions only; declining records who and why. Nothing here is deleted.</p>
      <div className="segmented">
        {["PENDING", "APPLIED", "DECLINED", "SUPERSEDED", "ALL"].map((s) => <button key={s} className={status === s ? "active" : ""} onClick={() => setStatus(s)}>{s.toLowerCase()}</button>)}
      </div>
      <DataTable testid="or-ledger" dense rows={data?.changes ?? []} rowKey={(r: any) => r.change_id} empty="No reference changes in this state."
                 columns={[
                   { key: "item", label: "Scope Item", render: (r: any) => <div><span className="siid">{r.si_id}</span> <b>{r.template_name}</b><div className="small muted">{r.platform_name} / {r.group_name} · {r.source_version} · {when(r.created_at)}</div></div> },
                   { key: "fields", label: "What differs", render: (r: any) => <span className="small">{(r.field_changes ?? []).join(", ")}</span> },
                   { key: "previous", label: "Standing decision", render: (r: any) => <span className="small muted">{decisionLabel({ ...r.previous, mapping_status: "APPROVED" })}</span> },
                   { key: "proposed", label: "Reference proposes", render: (r: any) => <span className="small">{decisionLabel({ ...r.proposed, mapping_status: "APPROVED" })}<div className="muted">{r.proposed?.rationale}</div></span> },
                   { key: "status", label: "State", render: (r: any) => <span><StatusPill value={r.status} />{r.decided_by ? <span className="small muted"> {r.decided_by} · {when(r.decided_at)}{r.note ? ` · ${r.note}` : ""}</span> : null}</span> },
                   { key: "actions", label: "", render: (r: any) => r.status === "PENDING" ? (
                     <span className="rowactions">
                       <button className="primary compact" disabled={busy} data-testid={`or-ledger-apply-${r.change_id}`}
                               onClick={() => act(() => api.post(`/api/offering-review/reference-changes/${r.change_id}/apply`, {}), `${r.si_id}: the reference's row stands now; editable lines re-resolved.`)}>Apply</button>
                       <button className="danger-outline compact" disabled={busy} data-testid={`or-ledger-decline-${r.change_id}`}
                               onClick={async () => { const note = await dialogs.prompt("Why does the standing decision stay?"); if (note?.trim()) void act(() => api.post(`/api/offering-review/reference-changes/${r.change_id}/decline`, { note: note.trim() }), `${r.si_id}: declined; the decision stands.`); }}>Decline</button>
                     </span>) : null },
                 ]} />
    </div>
  );
}

/** Companion proposals (AC-M11): secondary links the companion rules proposed
 * for a new item. Never approved by code — a person decides each. */
function Companions({ run, busy }: { run: any; busy: boolean }) {
  const [data, reload] = useLoad<any>(() => api.get("/api/offering-review/companions"), []);
  const act = (fn: () => Promise<any>, msg: string) => run(fn, msg).then(() => reload());
  return (
    <div data-testid="or-companions">
      <p className="small muted">When a new item is linked, the companion rules propose the capabilities of OTHER offerings it is likely to build as well (an onboarding triage agent also serves Digital Account Opening). A proposal is a secondary link, PROPOSED, and reaches no rail until you approve it; the database checks the offering's tech stack when you do.</p>
      <DataTable testid="or-companions-table" dense rows={data?.proposals ?? []} rowKey={(r: any) => r.secondary_id} empty="No companion proposals waiting."
                 columns={[
                   { key: "item", label: "Scope Item", render: (r: any) => <div><span className="siid">{r.si_id}</span> <b>{r.template_name}</b><div className="small muted">{r.platform_name} / {r.group_name} · primary {r.primary_offering_id} · {r.primary_capability_id}</div></div> },
                   { key: "proposal", label: "Proposed link", render: (r: any) => <span className="small">also builds <b>{r.offering_name}</b> · {r.capability_name} <span className="muted">({r.capability_id}) · {r.rationale}</span></span> },
                   { key: "actions", label: "", render: (r: any) => (
                     <span className="rowactions">
                       <button className="primary compact" disabled={busy} data-testid={`or-companion-approve-${r.secondary_id}`}
                               onClick={() => act(() => api.post(`/api/offering-review/secondary/${r.secondary_id}/decision`, { decision: "APPROVE" }), `${r.si_id} now also builds ${r.offering_name}.`)}>Approve</button>
                       <button className="danger-outline compact" disabled={busy}
                               onClick={() => act(() => api.post(`/api/offering-review/secondary/${r.secondary_id}/decision`, { decision: "REJECT" }), `${r.si_id}: companion link rejected.`)}>Reject</button>
                     </span>) },
                 ]} />
    </div>
  );
}

/** Not estimable: derived from the links, never stored. */
function NotEstimable() {
  const [data] = useLoad<any>(() => api.get("/api/offering-review/not-estimable"), []);
  if (!data) return <div className="small muted">Loading…</div>;
  return (
    <div data-testid="or-not-estimable">
      <p className="small muted" data-testid="or-not-estimable-summary">{data.count} of {data.targets} targets are reached by no Scope Item — {data.capabilities_not_estimable} capabilities of the seven offerings and {data.data_products_not_estimable} data-product offerings of Data Modernization: the Estimator cannot price them from the library yet. Derived from the links every time — a target leaves this list the moment one DELIVERS link to it exists, and is listed as newly estimable for thirty days after its first approved link.</p>
      {data.newly_estimable.length > 0 && (
        <div className="card">
          <div className="eyebrow quiet">NEWLY ESTIMABLE</div>
          <ul className="small">{data.newly_estimable.map((c: any) => <li key={c.target_id}><b>{c.target_id}</b> {c.target_name} <span className="muted">· {c.target_type === "DATA_PRODUCT_OFFERING" ? "data product" : "capability"} · first approved link {when(c.first_approved_at)}</span></li>)}</ul>
        </div>
      )}
      <DataTable testid="or-not-estimable-table" dense rows={data.not_estimable} rowKey={(r: any) => r.target_id} empty="Every capability and data product is reached by at least one Scope Item."
                 columns={[
                   { key: "offering", label: "Offering", render: (r: any) => r.offering_name },
                   { key: "kind", label: "Kind", render: (r: any) => <span className="small muted">{r.target_type === "DATA_PRODUCT_OFFERING" ? "data-product offering" : "capability"}</span> },
                   { key: "target", label: "Target", render: (r: any) => <><b>{r.target_id}</b> {r.target_name}</> },
                 ]} />
    </div>
  );
}

/** Two lists for delivery services (v5.5, Decision 1 reversed): the offering
 * layer keeps its own (status DELIVERY_SERVICE); the capability side keeps its
 * SERVICE_ACTIVITY classification. Neither is written from the other — this
 * panel only reports where they differ. */
function Disagreement() {
  const [data] = useLoad<any>(() => api.get("/api/offering-review/disagreement"), []);
  if (!data) return <div className="small muted">Loading…</div>;
  const row = (r: any) => (
    <li key={r.si_id}><span className="siid">{r.si_id}</span> {r.template_name} <span className="muted">· {r.platform_name}{r.service_type ? ` · ${serviceWords(r.service_type)}` : ""}{r.link_status && r.link_status !== "DELIVERY_SERVICE" ? ` · offering side: ${LINK_STATUS_LABELS[r.link_status] ?? r.link_status}${r.gtm_offering_id ? ` (${r.gtm_offering_id})` : ""}` : ""}{r.capability_side_status ? ` · capability side: SERVICE_ACTIVITY ${r.capability_side_status.toLowerCase()}` : ""}{r.ruling_id ? ` · pending ${r.ruling_id}` : ""}</span>
      {" · "}<Link to={`/admin/offering?si_id=${encodeURIComponent(r.si_id)}&state=`}>decision</Link>{" · "}<Link to={`/admin/scope-items/${encodeURIComponent(r.si_id)}`}>classification</Link></li>);
  return (
    <div data-testid="or-disagreement">
      <p className="small muted">{data.note} Each row below is decided on its own screen: the offering decision here, the capability classification on Scope Item Maintenance. Nothing on this panel writes either list.</p>
      <div className="card">
        <div className="eyebrow quiet">DELIVERY SERVICE HERE, NOT CLASSIFIED SERVICE_ACTIVITY ON THE CAPABILITY SIDE · {data.offering_only.length}</div>
        {data.offering_only.length ? <ul className="small" data-testid="or-disagreement-offering-only">{data.offering_only.map(row)}</ul> : <p className="small muted">None.</p>}
      </div>
      <div className="card">
        <div className="eyebrow quiet">CLASSIFIED SERVICE_ACTIVITY ON THE CAPABILITY SIDE, NOT A DELIVERY SERVICE HERE · {data.capability_only.length}</div>
        {data.capability_only.length ? <ul className="small" data-testid="or-disagreement-capability-only">{data.capability_only.map(row)}</ul> : <p className="small muted">None.</p>}
      </div>
    </div>
  );
}

/** The gap register and the two rails side by side (offering.v_gap_register,
 * offering.v_catalogue_offering_coverage, offering.v_rail_agreement; PLAN.md §35).
 * Read only: what the team builds that no productised offering covers, how
 * gap as an IP signal, and where the Capability Catalogue's own derivation
 * has yet to align with the mapping of record (PLAN.md §37). */
function Gaps() {
  const [data] = useLoad<any>(() => api.get("/api/offering-review/gaps"), []);
  const [trace, reloadTrace] = useLoad<any>(() => api.get("/api/offering-review/traceability"), []);
  const [alignment, reloadAlignment] = useLoad<any>(() => api.get("/api/offering-review/alignment?limit=1"), []);
  const { run, error, notice, busy } = useAction(async () => { await reloadTrace(); await reloadAlignment(); });
  if (!data || !trace || !alignment) return <div className="small muted">Loading…</div>;
  const n = (v: any) => (typeof v === "number" ? v : Number(v ?? 0));
  const toAlign = alignment.to_align.write + alignment.to_align.re_approve + alignment.to_align.retire;
  const t = alignment.totals;
  return (
    <div data-testid="or-gaps">
      <Feedback error={error} notice={notice} />
      <div className="card" data-testid="or-alignment">
        <div className="eyebrow quiet">THE CATALOGUE ALIGNED TO THE OFFERINGS · {t.items} productised items · accuracy {t.accuracy_pct ?? "—"}% supported · {t.reached_by_matrix} reached by the matrix · {t.reached_by_exception} by inclusion · {t.unreached} not yet</div>
        <p className="small muted">{alignment.note}</p>
        <table className="console-grid dense" data-testid="or-alignment-summary">
          <thead><tr><th>Offering of record</th><th>Catalogue twin</th><th>Items</th><th>Supported</th><th>Partial</th><th>Unsupported</th><th>No sub-capability</th><th>Accuracy</th><th>Matrix</th><th>Inclusion</th><th>Not reached</th><th>Sub-capabilities the matrix does not list</th></tr></thead>
          <tbody>
            {alignment.per_offering.filter((o: any) => o.items > 0).map((o: any) => (
              <tr key={o.offering_id} data-testid={`or-alignment-${o.offering_id}`} className={o.unreached ? "warn" : ""}>
                <td><b>{o.offering_id}</b> {o.offering_name}</td><td><span className="siid">{o.catalogue_offering_id ?? "—"}</span></td>
                <td>{o.items}</td><td>{o.supported}</td><td>{o.partial}</td><td>{o.unsupported}</td><td>{o.no_sub_capability}</td>
                <td>{o.accuracy_pct ?? "—"}%</td><td>{o.reached_by_matrix}</td><td>{o.reached_by_exception}</td><td>{o.unreached}</td>
                <td className="small muted">{(o.sub_caps_outside_matrix ?? []).join(", ") || "—"}</td>
              </tr>))}
          </tbody>
        </table>
        <div className="row small" style={{ gap: 8, alignItems: "center", marginTop: 8 }}>
          <button className="primary" disabled={busy || toAlign === 0} data-testid="or-align-button"
                  onClick={() => run(() => api.post("/api/offering-review/alignment", {}), (r: any) => `${r.written.length} inclusion(s) written, ${r.re_approved.length} re-approved, ${r.retired.length} retired — the catalogue reaches every offering of record.`)}>
            Align the catalogue to the offerings{toAlign ? ` (${toAlign} to write)` : " — nothing to write"}
          </button>
          <span className="muted">Writes an approved commercial inclusion under your name for every offering of record the matrix does not reach. The accuracy column is the catalogue steward's worklist (<Link to="/admin/data-quality?view=v_dq_alignment_unsupported">v_dq_alignment_unsupported</Link>); it is measured, never changed here. Meanings: {Object.entries(ACCURACY_LABELS).filter(([k]) => k !== "NOT_APPLICABLE").map(([k, v]) => `${k}: ${v}`).join(" · ")}</span>
        </div>
      </div>
      <p className="small muted">{data.note} The decision on each Scope Item is the mapping of record; where the catalogue's own derivation reads differently, the catalogue bridges are aligned to it later, never the other way round.</p>
      <div className="card">
        <div className="eyebrow quiet">GAP REGISTER · {data.totals.gap_items} items in active clusters · {data.totals.gap_estimate_lines} estimate line(s) · {n(data.totals.gap_estimate_hours).toLocaleString()} h</div>
        <table className="console-grid dense" data-testid="or-gap-register">
          <thead><tr><th>Cluster</th><th>Candidate offering</th><th>Items</th><th>Catalogue reaches (steward's note)</th><th>Estimates</th><th>Lines</th><th>Hours</th></tr></thead>
          <tbody>
            {data.gaps.map((g: any) => (
              <tr key={g.gap_cluster_id} data-testid={`or-gap-${g.gap_cluster_id}`} className={g.is_active ? "" : "muted"}>
                <td><span className="siid">{g.gap_cluster_id}</span>{!g.is_active && <span className="muted"> retired</span>}</td>
                <td>{g.candidate_offering}{g.catalogue_offering_named_alike && <div className="small muted">named like catalogue offering {g.catalogue_offering_named_alike}; still a gap until an offering is contracted for it</div>}</td>
                <td>{g.item_count}</td>
                <td className="small muted">{(g.catalogue_reaches ?? []).join(", ") || "—"}</td>
                <td>{g.estimates}</td><td>{g.estimate_lines}</td><td>{n(g.estimate_hours).toLocaleString()}</td>
              </tr>))}
          </tbody>
        </table>
      </div>
      <div className="card">
        <div className="eyebrow quiet">MAPPING OF RECORD BESIDE THE CATALOGUE · {trace.published} published items · the catalogue's first pick is a tie-break for {trace.tie_break_first_picks}</div>
        <table className="console-grid dense" data-testid="or-verdicts">
          <thead><tr><th>Verdict</th><th>Items</th><th>Approved</th><th>Reach a capability</th><th>Meaning</th></tr></thead>
          <tbody>
            {trace.verdicts.filter((v: any) => v.items > 0).map((v: any) => (
              <tr key={v.verdict} data-testid={`or-verdict-${v.verdict}`}>
                <td><b>{v.verdict}</b></td><td>{v.items}</td><td>{v.approved_items}</td><td>{v.capability_reached}</td>
                <td className="small muted">{VERDICT_LABELS[v.verdict] ?? v.meaning}</td>
              </tr>))}
          </tbody>
        </table>
        <p className="small muted">The catalogue steward's worklist (items to align or to bridge) is on Data Quality under <Link to="/admin/data-quality?view=v_dq_catalogue_to_align">v_dq_catalogue_to_align</Link>; each item's trace prints its own verdict.</p>
      </div>
      <div className="card">
        <div className="eyebrow quiet">CATALOGUE OFFERING COVERAGE · {data.totals.catalogue_offerings} catalogue offerings · {data.totals.catalogue_offerings_uncontracted} not in the contract</div>
        <table className="console-grid dense" data-testid="or-coverage">
          <thead><tr><th>Catalogue offering</th><th>Contract offering</th><th>Items the matrix reaches</th><th>First pick</th><th>Items decided</th><th>First-pick items decided elsewhere</th></tr></thead>
          <tbody>
            {data.catalogue_coverage.map((c: any) => (
              <tr key={c.catalogue_offering_id} data-testid={`or-coverage-${c.catalogue_offering_id}`} className={c.is_contracted ? "" : "warn"}>
                <td><span className="siid">{c.catalogue_offering_id}</span> {c.offering_name}</td>
                <td>{c.contract_offering_id ?? <span className="warn">not in the contract</span>}</td>
                <td>{c.items_reached}</td><td>{c.items_first_pick}</td><td>{c.items_decided}</td>
                <td className="small muted">{c.is_contracted ? `${c.first_pick_productised_elsewhere} productised elsewhere` : `${c.first_pick_productised_elsewhere} productised elsewhere · ${c.first_pick_enabling} enabling · ${c.first_pick_delivery_service} delivery service · ${c.first_pick_gap} gap`}</td>
              </tr>))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

/** One item: the decision as it stands, what the rule says, the secondary
 * links (builds / enables), the catalogue's evidence — and the form to replace it. */
function Decision({ siId, reference, run, onChanged }: { siId: string; reference: any; run: any; onChanged: () => void }) {
  const [d, reload] = useLoad<any>(() => api.get(`/api/offering-review/items/${encodeURIComponent(siId)}`), [siId]);
  const [trace] = useLoad<any>(() => api.get(`/api/offering-review/items/${encodeURIComponent(siId)}/trace`), [siId, d?.reviewed_at, d?.mapping_status]);
  const [form, setForm] = useState<any>(null);
  if (!d) return <div className="small muted">Loading…</div>;
  const offerings: any[] = reference?.offerings ?? [];
  const gaps: any[] = (reference?.gap_clusters ?? []).filter((g: any) => g.is_active);
  const types: any[] = reference?.service_types ?? [];
  const allowed: string[] = reference?.platform_guard?.find((g: any) => g.platform_name === d.platform_name)?.offering_ids ?? [];
  const start = () => setForm({
    link_status: d.link_status ?? "PRODUCTISED", gtm_offering_id: d.gtm_offering_id ?? d.routed_offering_id ?? "",
    data_product_offering_id: d.data_product_offering_id ?? "",
    capability_id: d.capability_id ?? "", gap_cluster_id: d.gap_cluster_id ?? "", service_type: d.service_type ?? d.detected_service_type ?? "",
    enables_offering_ids: d.enables_offering_ids ?? [],
    confidence: "H", reason: "", override_reason: "" });
  const picked = form && offerings.find((o) => o.offering_id === form.gtm_offering_id);
  const isDmod = form?.gtm_offering_id === "OFF-DMOD";
  const caps = picked?.capabilities ?? [];
  const dataProducts: any[] = picked?.data_products ?? [];
  const disagrees = form && form.link_status === "PRODUCTISED" && d.routed_offering_id && form.gtm_offering_id !== d.routed_offering_id;
  const ready = form && form.reason.trim() && (
    (form.link_status === "PRODUCTISED" && form.gtm_offering_id && (isDmod ? form.data_product_offering_id : form.capability_id) && (!disagrees || form.override_reason.trim()))
    || (form.link_status === "GAP" && form.gap_cluster_id)
    || (form.link_status === "DELIVERY_SERVICE" && form.service_type)
    || (form.link_status === "ENABLING" && form.enables_offering_ids.length > 0));
  const save = () => run(() => api.put(`/api/offering-review/items/${encodeURIComponent(siId)}`, {
    link_status: form.link_status,
    gtm_offering_id: form.link_status === "PRODUCTISED" ? form.gtm_offering_id : null,
    data_product_offering_id: form.link_status === "PRODUCTISED" && isDmod ? form.data_product_offering_id : null,
    capability_id: form.link_status === "PRODUCTISED" ? (isDmod ? "OFF-DMOD.C01" : form.capability_id) : null,
    enables_offering_ids: form.link_status === "ENABLING" ? form.enables_offering_ids : null,
    gap_cluster_id: form.link_status === "GAP" ? form.gap_cluster_id : null,
    service_type: form.link_status === "DELIVERY_SERVICE" ? form.service_type : null,
    confidence: form.confidence, reason: form.reason.trim(), override_reason: form.override_reason.trim() || null,
  }), `${siId}: your decision stands.`).then((out: any) => { if (out) { setForm(null); void reload(); onChanged(); } });
  const builds = (d.secondary ?? []).filter((x: any) => x.link_type === "DELIVERS" && x.mapping_status !== "REJECTED");
  const enables = (d.secondary ?? []).filter((x: any) => x.link_type === "ENABLES" && x.mapping_status !== "REJECTED");

  return (
    <div className="small" data-testid="or-detail">
      <KeyValue rows={[
        ["Scope Item", <><b>{d.template_name}</b><div className="muted">{d.platform_name} / {d.group_name}</div></>],
        ["Decision", <b data-testid="or-detail-label">{decisionLabel(d)}</b>],
        ["State", <><StatusPill value={d.mapping_status} />{d.auto_unconfirmed ? " automatic, not yet confirmed by a person" : ""}{d.decision_status === "PENDING_RULING" ? ` · pending ruling ${d.ruling_id}` : ""}</>],
        ["Decided by", d.method ? `${METHOD_LABELS[d.method] ?? d.method}${d.reviewed_by ? ` · ${d.reviewed_by} · ${when(d.reviewed_at)}` : ""}` : "—"],
        ["Confidence", d.confidence ?? "—"],
        ["Routing rule", d.routed_rule_id === "NO_RULE" ? "no rule matches this item" : <>{d.routed_rule_id} → {d.routed_offering_id}{d.gtm_offering_id && d.routed_offering_id !== d.gtm_offering_id && d.link_status === "PRODUCTISED" ? <span className="warn"> — overridden: {d.override_reason}</span> : null}</>],
        ["Service rule", d.detected_service_type ? `${d.detected_service_rule_id} → ${d.detected_service_type === "PRODUCTISED_SERVICE" ? "GTM-sold service: productised" : serviceWords(d.detected_service_type)}` : "no service rule matches"],
        ["Reason", d.rationale ?? "—"],
        ["Ruling", d.sme_check ?? "—"],
        ["Offering", <span data-testid="or-detail-offering">{d.offering_name ? <>{d.offering_name} <span className="muted">{d.gtm_offering_id}</span></> : "—"}</span>],
        ["Data-product offering", <span data-testid="or-detail-data-product">{d.data_product_offering_id ? <>{d.data_product_offering_name} <span className="muted">{d.data_product_offering_id}{d.data_product_category ? ` · ${d.data_product_category}` : ""}</span></> : (d.gtm_offering_id === "OFF-DMOD" ? "—" : "— (only Data Modernization has data products)")}</span>],
        ["Capability", <span data-testid="or-detail-capability">{d.capability_id ? <>{d.capability_name} <span className="muted">{d.capability_id}</span></> : "—"}</span>],
        ["Builds", <span data-testid="or-detail-builds">{d.link_status === "PRODUCTISED" ? [`${targetWords(d)} (primary)`, ...builds.map((x: any) => `${targetWords(x)} (${x.confidence}${x.mapping_status !== "APPROVED" ? `, ${x.mapping_status.toLowerCase()}` : ""})`)].join("; ") : "— (not productised)"}</span>],
        ["Enables", <span data-testid="or-detail-enables">{enables.length ? enables.map((x: any) => `${x.offering_name} (${x.confidence}${x.mapping_status !== "APPROVED" ? `, ${x.mapping_status.toLowerCase()}` : ""})`).join("; ") : "—"}</span>],
        ["Mapping version", d.mapping_version ?? "—"],
      ]} />

      <div className="eyebrow quiet">TRACE · SCOPE ITEM → OFFERING (→ DATA PRODUCT) + CAPABILITY → CATALOGUE OFFERING</div>
      {trace?.trace?.length ? (
        <table className="dense small" data-testid="or-trace">
          <thead><tr><th>Link</th><th>Offering</th><th>Data-product offering</th><th>Capability</th><th>Catalogue offering</th><th>State</th></tr></thead>
          <tbody>
            {trace.trace.map((t: any) => (
              <tr key={t.link_id} data-testid={`or-trace-row-${t.link_id}`}>
                <td>{t.is_primary ? "primary · " : ""}{t.link_type}</td>
                <td>{t.offering_name} <span className="muted">{t.offering_id}</span></td>
                <td>{t.data_product_offering_id ? <>{t.data_product_offering_name} <span className="muted">{t.data_product_offering_id}</span></> : "—"}</td>
                <td>{t.capability_id ? <>{t.capability_name} <span className="muted">{t.capability_id}</span></> : "—"}</td>
                <td>{t.catalogue_offering_id ?? "—"}</td>
                <td><StatusPill value={t.mapping_status} />{t.reaches_rail ? "" : <span className="muted"> not on a rail</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : <p className="small muted">No link rows: the item is not productised and enables nothing yet, or has no decision.</p>}

      <div className="eyebrow quiet">CATALOGUE DERIVATION · WHAT ITS SUB-CAPABILITY MATRIX REACHES (ALIGNS TO THE DECISION LATER)</div>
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
            {Object.entries(LINK_STATUS_LABELS).map(([k, v]) => (
              <button key={k} className={form.link_status === k ? "active" : ""} onClick={() => setForm({ ...form, link_status: k })} data-testid={`or-sme-${k}`}>{v}</button>
            ))}
          </div>
          {form.link_status === "PRODUCTISED" && (
            <div className="inline-fields">
              <select value={form.gtm_offering_id} onChange={(e) => setForm({ ...form, gtm_offering_id: e.target.value, capability_id: "", data_product_offering_id: "" })} data-testid="or-sme-offering">
                <option value="">Offering…</option>
                {offerings.map((o) => <option key={o.offering_id} value={o.offering_id} disabled={allowed.length > 0 && !allowed.includes(o.offering_id)}>{o.offering_name}{allowed.length > 0 && !allowed.includes(o.offering_id) ? " — not allowed for this platform" : ""}</option>)}
              </select>
              {isDmod ? (
                <select value={form.data_product_offering_id} onChange={(e) => setForm({ ...form, data_product_offering_id: e.target.value })} data-testid="or-sme-data-product">
                  <option value="">Data-product offering…</option>
                  {dataProducts.map((x: any) => <option key={x.offering_id} value={x.offering_id}>{x.offering_id} {x.offering_name}</option>)}
                </select>
              ) : (
                <select value={form.capability_id} onChange={(e) => setForm({ ...form, capability_id: e.target.value })} data-testid="or-sme-capability" disabled={!form.gtm_offering_id}>
                  <option value="">Capability…</option>
                  {caps.map((c: any) => <option key={c.capability_id} value={c.capability_id}>{c.capability_id} {c.capability_name}</option>)}
                </select>
              )}
              {isDmod && <span className="small muted">capability: Data Modernization (OFF-DMOD.C01) — the one capability every data product sits under</span>}
            </div>
          )}
          {form.link_status === "ENABLING" && (
            <div className="inline-fields" data-testid="or-sme-enables">
              <span className="small muted">set-up work for:</span>
              {offerings.map((o) => (
                <label key={o.offering_id} className="check small">
                  <input type="checkbox" checked={form.enables_offering_ids.includes(o.offering_id)}
                         onChange={() => setForm({ ...form, enables_offering_ids: form.enables_offering_ids.includes(o.offering_id) ? form.enables_offering_ids.filter((x: string) => x !== o.offering_id) : [...form.enables_offering_ids, o.offering_id] })}
                         data-testid={`or-sme-enables-${o.offering_id}`} /> {o.offering_name}
                </label>
              ))}
            </div>
          )}
          {form.link_status === "GAP" && (
            <select value={form.gap_cluster_id} onChange={(e) => setForm({ ...form, gap_cluster_id: e.target.value })} data-testid="or-sme-gap">
              <option value="">Active gap cluster…</option>
              {gaps.map((g) => <option key={g.gap_cluster_id} value={g.gap_cluster_id}>{g.gap_cluster_id} {g.candidate_offering}</option>)}
            </select>
          )}
          {form.link_status === "DELIVERY_SERVICE" && (
            <select value={form.service_type} onChange={(e) => setForm({ ...form, service_type: e.target.value })} data-testid="or-sme-service-type">
              <option value="">Service type…</option>
              {types.map((t) => <option key={t.service_type} value={t.service_type}>{serviceWords(t.service_type)} — {t.definition}</option>)}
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
