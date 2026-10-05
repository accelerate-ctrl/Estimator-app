import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../api";
import { Breadcrumbs } from "../../App";
import { useLoad } from "../../components/common";
import { DataTable, Feedback, KeyValue, PageHeader } from "../../console/components";

/** The offering routing rules, as data (migration 0016, PLAN.md §31.2.8 c):
 * first active rule by priority whose patterns match a Scope Item's Platform,
 * Group and Template decides its offering. Read-only here — a rule change is
 * a source-set change with its own acceptance test — with a probe that shows
 * what the database answers for any Platform / Group / Template. */
export default function OfferingRules() {
  const [data, , error] = useLoad<any>(() => api.get("/api/offering-review/rules"), []);
  const [probe, setProbe] = useState({ platform: "Financial Services Cloud", group: "FSC", template: "Mortgage Application Document Checklist" });
  const [answer, setAnswer] = useState<any>(null);
  const ask = async () => {
    const q = new URLSearchParams(probe as any).toString();
    setAnswer(await api.get(`/api/offering-review/route?${q}`));
  };
  return (
    <div>
      <Breadcrumbs trail={[{ label: "Admin Console", to: "/admin" }, { label: "Offering Mapping Review", to: "/admin/offering" }, { label: "Routing rules" }]} />
      <PageHeader eyebrow="LINKAGE" title="Offering routing rules"
                  lede="The offering a Scope Item routes to is decided by the first active rule, by priority, whose patterns match its Platform, Group and Template — in the database, the same implementation the validator runs. Nineteen rules from the mapping contract; a change is a source-set change with its own acceptance test (261 of 261 reference items must still route right)."
                  actions={<Link className="secondary-btn" to="/admin/offering">Back to decisions</Link>} />
      <Feedback error={error} notice={null} />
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
      <DataTable testid="rules-table" dense rows={data?.rules} rowKey={(r: any) => r.rule_id} empty="No rules loaded."
                 columns={[
                   { key: "rule_id", label: "Rule", render: (r: any) => <b>{r.rule_id}</b> },
                   { key: "priority", label: "Priority", className: "num" },
                   { key: "platform_regex", label: "Platform", render: (r: any) => <code className="small">{r.platform_regex}</code> },
                   { key: "group_regex", label: "Group", render: (r: any) => r.group_regex ? <code className="small">{r.group_regex}</code> : <span className="muted">any</span> },
                   { key: "template_regex", label: "Template", render: (r: any) => r.template_regex ? <code className="small">{r.template_regex}</code> : <span className="muted">any</span> },
                   { key: "offering", label: "→ Offering", render: (r: any) => <>{r.offering_name} <span className="small muted">{r.gtm_offering_id}</span></> },
                   { key: "rationale", label: "Why", render: (r: any) => <span className="small muted">{r.rationale}</span> },
                   { key: "decisions_citing", label: "Decisions citing", className: "num" },
                 ]} />
    </div>
  );
}
