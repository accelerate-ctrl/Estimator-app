import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../api";
import { Breadcrumbs } from "../../App";
import { useLoad, dialogs } from "../../components/common";
import { DataTable, Feedback, KeyValue, PageHeader, useAction } from "../../console/components";
import { serviceWords } from "../../components/common";

/** The offering routing rules and the delivery-service rules, as data
 * (migrations 0016 and 0019, PLAN.md §31.2.8 c, §32.4). The first active
 * service rule by priority whose patterns match names a delivery service (and
 * it never gets an offering); otherwise the first active routing rule decides
 * the offering. A rule is added only with the source set; one may be retired
 * or restored here, and the database refuses the change when the active rules
 * would no longer reproduce the reference (257 of 257 productised, 35 of 35
 * delivery services, 0 false positives) — in those words. A probe shows what
 * the database answers for any Platform / Group / Template. */
export default function OfferingRules() {
  const [data, reload, error] = useLoad<any>(() => api.get("/api/offering-review/rules"), []);
  const [services, reloadServices] = useLoad<any>(() => api.get("/api/offering-review/service-rules"), []);
  const { run, error: actError, notice, busy, setError, setNotice } = useAction(async () => { await reload(); await reloadServices(); });
  const toggle = async (r: any) => {
    const reason = await dialogs.prompt(`${r.is_active ? "Retire" : "Restore"} ${r.rule_id} — why? Recorded in the audit ledger.`);
    if (!reason || !reason.trim()) return;
    void run(() => api.post(`/api/offering-review/rules/${encodeURIComponent(r.rule_id)}/active`, { is_active: !r.is_active, reason: reason.trim() }),
             (out: any) => `${out.rule_id} ${out.is_active ? "restored" : "retired"}; the active rules still reproduce the reference (${out.reference_gate.routing_ok}/${out.reference_gate.routing_total} productised, ${out.reference_gate.service_ok}/${out.reference_gate.service_total} delivery services).`);
  };
  const gate = services?.reference_gate;
  const [probe, setProbe] = useState({ platform: "Financial Services Cloud", group: "FSC", template: "Mortgage Application Document Checklist" });
  const [answer, setAnswer] = useState<any>(null);
  const ask = async () => {
    const q = new URLSearchParams(probe as any).toString();
    setAnswer(await api.get(`/api/offering-review/route?${q}`));
  };
  return (
    <div>
      <Breadcrumbs trail={[{ label: "Admin Console", to: "/admin" }, { label: "Offering Mapping Review", to: "/admin/offering" }, { label: "Routing rules" }]} />
      <PageHeader eyebrow="LINKAGE" title="Offering routing and service rules"
                  lede="A delivery service is named by the first active service rule whose patterns match a Scope Item's Platform, Group and Template, and never gets an offering; otherwise the first active routing rule, by priority, decides the offering — in the database, the same implementation the validator runs. Twenty routing rules and eleven service rules from the mapping contract (MAP-2026-10-06-v5.2); a new rule is a source-set change with its own acceptance test, and retiring one is refused unless the active rules still reproduce the reference."
                  actions={<Link className="secondary-btn" to="/admin/offering">Back to decisions</Link>} />
      <Feedback error={actError ?? error} notice={notice} onDismissError={() => setError(null)} onDismissNotice={() => setNotice(null)} />
      {gate && (
        <p className="small muted" data-testid="rules-gate">The active rules reproduce the reference: {gate.routing_ok} of {gate.routing_total} productised offerings, {gate.service_ok} of {gate.service_total} delivery services, {gate.service_false_positives} false positive(s).</p>
      )}
      <div className="card">
        <div className="eyebrow quiet">ASK THE RULES</div>
        <div className="inline-fields">
          <input value={probe.platform} onChange={(e) => setProbe({ ...probe, platform: e.target.value })} placeholder="Platform" data-testid="rule-probe-platform" />
          <input value={probe.group} onChange={(e) => setProbe({ ...probe, group: e.target.value })} placeholder="Group" />
          <input className="grow" value={probe.template} onChange={(e) => setProbe({ ...probe, template: e.target.value })} placeholder="Scope Item template name" />
          <button className="primary compact" onClick={ask} data-testid="rule-probe-ask">Route</button>
        </div>
        {answer && (
          <KeyValue rows={[["Offering", answer.gtm_offering_id ?? "none — no rule matches"], ["Rule", answer.rule_id]]} />
        )}
      </div>

      <div className="eyebrow quiet section">SERVICE RULES · RUN FIRST</div>
      <DataTable testid="service-rules-table" dense rows={services?.rules} rowKey={(r: any) => r.rule_id} empty="No service rules loaded."
                 columns={[
                   { key: "rule_id", label: "Rule", render: (r: any) => <b className={r.is_active ? "" : "muted"}>{r.rule_id}{r.is_active ? "" : " (retired)"}</b> },
                   { key: "priority", label: "Priority", className: "num" },
                   { key: "platform_regex", label: "Platform", render: (r: any) => r.platform_regex ? <code className="small">{r.platform_regex}</code> : <span className="muted">any</span> },
                   { key: "group_regex", label: "Group", render: (r: any) => r.group_regex ? <code className="small">{r.group_regex}</code> : <span className="muted">any</span> },
                   { key: "template_regex", label: "Template", render: (r: any) => r.template_regex ? <code className="small">{r.template_regex}</code> : <span className="muted">any</span> },
                   { key: "exclude_regex", label: "Unless", render: (r: any) => r.exclude_regex ? <code className="small">{r.exclude_regex}</code> : <span className="muted">—</span> },
                   { key: "service_type", label: "→ Service", render: (r: any) => r.service_type === "PRODUCTISED_SERVICE" ? <span className="warn">GTM-sold: productised</span> : <>{serviceWords(r.service_type)} <span className="small muted">{r.service_type}</span></> },
                   { key: "rationale", label: "Why", render: (r: any) => <span className="small muted">{r.rationale}</span> },
                   { key: "actions", label: "", render: (r: any) => <button className="secondary compact" disabled={busy} data-testid={`rule-toggle-${r.rule_id}`} onClick={() => toggle(r)}>{r.is_active ? "Retire" : "Restore"}</button> },
                 ]} />

      <div className="eyebrow quiet section">ROUTING RULES</div>
      <DataTable testid="rules-table" dense rows={data?.rules} rowKey={(r: any) => r.rule_id} empty="No rules loaded."
                 columns={[
                   { key: "rule_id", label: "Rule", render: (r: any) => <b className={r.is_active ? "" : "muted"}>{r.rule_id}{r.is_active ? "" : " (retired)"}</b> },
                   { key: "priority", label: "Priority", className: "num" },
                   { key: "platform_regex", label: "Platform", render: (r: any) => <code className="small">{r.platform_regex}</code> },
                   { key: "group_regex", label: "Group", render: (r: any) => r.group_regex ? <code className="small">{r.group_regex}</code> : <span className="muted">any</span> },
                   { key: "template_regex", label: "Template", render: (r: any) => r.template_regex ? <code className="small">{r.template_regex}</code> : <span className="muted">any</span> },
                   { key: "offering", label: "→ Offering", render: (r: any) => <>{r.offering_name} <span className="small muted">{r.gtm_offering_id}</span></> },
                   { key: "rationale", label: "Why", render: (r: any) => <span className="small muted">{r.rationale}</span> },
                   { key: "decisions_citing", label: "Decisions citing", className: "num" },
                   { key: "actions", label: "", render: (r: any) => <button className="secondary compact" disabled={busy} data-testid={`rule-toggle-${r.rule_id}`} onClick={() => toggle(r)}>{r.is_active ? "Retire" : "Restore"}</button> },
                 ]} />
    </div>
  );
}
