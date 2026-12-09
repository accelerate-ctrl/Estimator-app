/** The refinement space: one estimate, everything in it changeable, drawn over the application.
 * State and rules of the game are in ./store.ts. Nothing here writes to the governed estimate. */
import { useEffect, useState } from "react";
import { change, closeRefine, effective, getRefine, onRefine, type RefState } from "./store";

const LMH = ["Low", "Medium", "High"], LOCATIONS = ["Onshore", "Nearshore", "Offshore"];
const ROLES = ["Developer", "Consultant", "Change Management Consultant", "Data Architect", "Solution Architect", "Architect"];
const money = (n: any) => (n == null ? "–" : "$" + Number(n).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 }));
const num = (n: any) => (n == null ? "–" : Number(n).toLocaleString("en-US", { maximumFractionDigits: 2 }));
const pct = (n: any) => (n == null ? "–" : (Number(n) * 100).toFixed(1) + " %");

export default function RefineLayer() {
  const [s, setS] = useState<RefState>(getRefine());
  const [problem, setProblem] = useState<string | null>(null);
  const [rulesOpen, setRulesOpen] = useState(false);
  const [rulesText, setRulesText] = useState("");
  useEffect(() => onRefine(setS), []);
  if (!s.open) return null;

  const run = async (ops: Parameters<typeof change>[0]) => { const out = await change(ops); setProblem(out.ok ? null : out.error); };
  const head = (
    <div className="workbar">
      <button className="secondary" onClick={closeRefine}>← Back to the estimate</button>
      <span className="name">Refine freely{s.doc ? ` · ${s.doc.name}` : ""}</span>
      <span className="spacer" />
      <span className="client" aria-live="polite">
        {s.save === "saving" ? "Saving to Google Cloud…" : s.save === "saved" ? `Saved to Google Cloud${s.savedAt ? " · " + new Date(s.savedAt).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : ""}`
          : s.save === "failed" ? "Not saved" : "Nothing changed yet"}
      </span>
      {s.doc && <button className="secondary" onClick={() => void run([{ op: "reset" }])}>Reset to the estimate</button>}
    </div>
  );
  if (s.loading || s.error || !s.doc || !s.base) {
    return <div className="rf-layer"><div className="content">{head}<div className="results">{s.error ? <p className="error-notice">{s.error}</p> : <p className="muted">Opening the estimate…</p>}</div></div></div>;
  }
  const doc = s.doc, r = s.result, eff = effective(doc, s.base);
  const ok = r && !r.error, t = ok ? r.totals : null, weeks = ok ? r.derived.total_weeks : 0;
  const g = doc.governed;
  const inc = doc.includeContingency;
  const delta = (now: number, was: number | null | undefined) => (was == null ? "" : `estimate: ${money(was)} (${now - was >= 0 ? "+" : ""}${money(now - was).replace("$-", "-$")})`);
  const phaseOf = (w: number) => (ok ? r.phases.find((p: any) => p.start != null && p.start <= w && w <= p.end) : null) ?? {};
  const adjusted = new Set(doc.adjustments.map((a) => `${a.row_key}|${a.week_no}`));
  const inPlan = new Set<string>(ok ? r.rows.map((x: any) => x.priced_as) : []);
  const rateRoles = Object.keys(eff.rates).sort((a, b) => Number(inPlan.has(b)) - Number(inPlan.has(a)) || a.localeCompare(b));
  const pills = (label: string, value: any, options: [any, string][], pick: (v: any) => void) => (
    <div className="setting-row" role="group" aria-label={label}>
      <div className="eyebrow quiet">{label}</div>
      <div className="optionpills">{options.map(([v, text]) => <button key={String(v)} className={value === v ? "active" : ""} aria-pressed={value === v} onClick={() => pick(v)}>{text}</button>)}</div>
    </div>
  );

  return (
    <div className="rf-layer"><div className="content">{head}
      <div className="results">
        <p className="notice">
          This is your own working copy. Change anything: hours, roles, the deal, the staffing plan, the rates and the rules themselves.
          It starts from {s.base.source} and is saved to Google Cloud under your name. The estimate it came from is not changed.
        </p>
        {problem && <p className="error-notice">{problem}</p>}
        {s.save === "failed" && <p className="error-notice">{s.saveError}</p>}
        {r?.error && <p className="error-notice">The rules as changed cannot be applied: {r.error}</p>}

        {ok && (
          <section className="fe-section">
            <div className="eyebrow quiet section">REFINED ESTIMATE</div>
            <div className="headline">{money(inc ? t.revenue_with_contingency : t.revenue)} over {weeks} weeks</div>
            <p className="recap">Size <b>{r.derived.size}</b> · {r.derived.builders} builder(s), {r.derived.sprints} sprint(s) · Build <b>{r.derived.build_weeks}</b> weeks
              {g ? <> · the estimate as calculated: <b>{money(inc ? g.revenue_with_contingency : g.revenue)}</b> over {g.weeks} weeks</> : null}</p>
            <div className="stat-cards">
              <div className="stat"><div className="k">SCOPE HOURS</div><div className="v">{num(t.scope_hours)}</div><div className="n" /></div>
              <div className="stat"><div className="k">WEEKS</div><div className="v">{weeks}</div><div className="n">{g ? `estimate: ${g.weeks}` : ""}</div></div>
              <div className="stat"><div className="k">STAFFED HOURS</div><div className="v">{num(t.staffed_hours)}</div><div className="n">{g ? `estimate: ${num(g.staffed_hours)}` : ""}</div></div>
              <div className="stat"><div className="k">REVENUE</div><div className="v">{money(inc ? t.revenue_with_contingency : t.revenue)}</div><div className="n">{g ? delta(inc ? t.revenue_with_contingency : t.revenue, inc ? g.revenue_with_contingency : g.revenue) : ""}</div></div>
              <div className="stat"><div className="k">COST</div><div className="v">{money(t.cost)}</div><div className="n" /></div>
              <div className="stat"><div className="k">MARGIN</div><div className="v">{pct(inc ? t.margin : t.margin_before_contingency)}</div><div className="n">{inc ? "with contingency" : "without contingency"}</div></div>
            </div>
          </section>
        )}

        <section className="fe-section rf-stack">
          <div className="panel rf-pad rf-deal">
            <h3>Deal</h3>
            {pills("OVERALL COMPLEXITY", doc.deal.complexity, LMH.map((x) => [x, x]), (v) => void run([{ op: "set_deal", complexity: v }]))}
            {pills("RISK · SETS CONTINGENCY", doc.deal.risk, LMH.map((x) => [x, `${x} ${pct(eff.params.contingencyPct?.[x])}`]), (v) => void run([{ op: "set_deal", risk: v }]))}
            {pills("NEW LOGO CLIENT", doc.deal.newLogo, [[true, "Yes"], [false, "No"]], (v) => void run([{ op: "set_deal", new_logo: v }]))}
            {pills("DEVELOPMENT TEAM LOCATION", doc.deal.location, LOCATIONS.map((x) => [x, x]), (v) => void run([{ op: "set_deal", location: v }]))}
            <label className="check" htmlFor="rf-contingency"><input id="rf-contingency" type="checkbox" checked={inc} onChange={(e) => void run([{ op: "set_deal", include_contingency: e.target.checked }])} />Include contingency</label>
            <h3 style={{ marginTop: 16 }}>Notes</h3>
            <textarea id="rf-notes" aria-label="Notes on this refinement" rows={3} style={{ width: "100%" }} defaultValue={doc.notes} placeholder="Why this version differs" onBlur={(e) => { if (e.target.value !== doc.notes) void run([{ op: "note", text: e.target.value }]); }} />
          </div>
          <div className="panel">
            <h3 className="rf-pad" style={{ paddingBottom: 0 }}>Scope lines <span className="small muted">· {doc.lines.length} {doc.lines.length === 1 ? "line" : "lines"}, {num(doc.lines.reduce((sum, l) => sum + Number(l.hours || 0), 0))} h</span></h3>
            <div className="rf-table-wrap"><table className="grid rf-lines">
              <colgroup><col className="c-line" /><col className="c-plat" /><col className="c-role" /><col className="c-hours" /><col className="c-act" /></colgroup>
              <thead><tr><th>Line</th><th>Platform</th><th>Role</th><th className="r">Hours</th><th /></tr></thead>
              <tbody>
                {doc.lines.map((l) => (
                  <tr key={l.id}>
                    <td>{l.name}{l.added ? <span className="small muted"> · added here</span> : null}</td>
                    <td>{l.platform}</td>
                    <td><select aria-label={`Role of ${l.name}`} value={l.role} onChange={(e) => void run([{ op: "set_line", line_id: l.id, role: e.target.value }])}>
                      {Array.from(new Set([l.role, ...ROLES])).map((x) => <option key={x}>{x}</option>)}</select></td>
                    <td className="r"><input className="rf-num" type="number" min={0} step="any" aria-label={`Hours of ${l.name}`} key={l.hours} defaultValue={l.hours}
                      onBlur={(e) => { const v = Number(e.target.value); if (v !== l.hours) void run([{ op: "set_line", line_id: l.id, hours: v }]); }} />
                      {l.baseHours != null && l.baseHours !== l.hours ? <div className="small muted">was {num(l.baseHours)}</div> : null}</td>
                    <td><button className="linklike danger" aria-label={`Remove ${l.name}`} onClick={() => void run([{ op: "remove_line", line_id: l.id }])}>Remove</button></td>
                  </tr>))}
              </tbody>
            </table></div>
            <form className="rf-add" onSubmit={(e) => { e.preventDefault(); const f = new FormData(e.currentTarget); const name = String(f.get("name") || "").trim(); if (!name) return;
              void run([{ op: "add_line", name, platform: String(f.get("platform") || "").trim() || (doc.lines[0]?.platform ?? "Custom"), role: String(f.get("role")), hours: Number(f.get("hours")) || 0 }]); e.currentTarget.reset(); }}>
              <input name="name" id="rf-new-name" placeholder="Add a line: name" aria-label="New line name" />
              <input name="platform" id="rf-new-platform" placeholder="Platform" aria-label="New line platform" />
              <select name="role" id="rf-new-role" aria-label="New line role" defaultValue="Consultant">{ROLES.map((x) => <option key={x}>{x}</option>)}</select>
              <input name="hours" id="rf-new-hours" className="rf-num" type="number" min={0} step="any" placeholder="Hours" aria-label="New line hours" />
              <button className="secondary compact" type="submit">Add</button>
            </form>
          </div>
        </section>

        {ok && (<>
          <section className="fe-section">
            <div className="eyebrow quiet section">TIMELINE · {weeks} WEEKS</div>
            <div className="timeline"><div className="tl-bar">{r.phases.filter((p: any) => p.weeks).map((p: any) => (
              <div key={p.key} className={`tl-seg ph-${p.key}`} style={{ flex: `${p.weeks} 1 0px` }} title={p.label}><b>{p.label}</b><span>{p.weeks} wk</span></div>))}</div>
              <div className="tl-axis"><span>Week 1</span><span>Week {weeks}</span></div></div>
          </section>
          <section className="fe-section">
            <div className="eyebrow quiet section">STAFFING PLAN · TYPE IN ANY WEEK</div>
            {doc.adjustments.length > 0 && <p className="small muted">{doc.adjustments.length} week(s) set by hand. <button className="linklike" onClick={() => void run([{ op: "clear_staffing" }])}>Return them to the rules</button></p>}
            <div className="week-scroll"><table className="mx adjustable">
              <thead>
                <tr><th style={{ textAlign: "left" }} rowSpan={2}>Role</th><th style={{ textAlign: "left" }} rowSpan={2}>Platform</th>
                  {r.phases.filter((p: any) => p.weeks).map((p: any) => <th key={p.key} className={`grp ph-${p.key} sep`} colSpan={p.weeks}>{p.label}</th>)}
                  <th className="tot" rowSpan={2}>Total</th><th className="num" rowSpan={2}>Bill rate</th><th className="num" rowSpan={2}>Revenue</th><th className="num" rowSpan={2}>Cost</th></tr>
                <tr className="wk">{Array.from({ length: weeks }, (_, i) => <th key={i} className={`w ph-${phaseOf(i + 1).key}${phaseOf(i + 1).start === i + 1 ? " sep" : ""}`}>{i + 1}</th>)}</tr>
              </thead>
              <tbody>
                {r.rows.map((row: any) => (
                  <tr key={row.row_key}><td className="role" title={row.row_type}>{row.staffing_role}</td><td className="plat">{row.platform_scope}</td>
                    {Array.from({ length: weeks }, (_, i) => { const v = row.weekly[i] || 0, isAdj = adjusted.has(`${row.row_key}|${i + 1}`);
                      return <td key={i} className={`w${phaseOf(i + 1).start === i + 1 ? " sep" : ""}${v ? " on" : ""}${isAdj ? " rf-adj" : ""}`}>
                        <input type="number" min={0} step={5} aria-label={`${row.staffing_role}, week ${i + 1}`} key={v} defaultValue={v || ""}
                          onBlur={(e) => { const n = Math.max(0, Number(e.target.value) || 0); if (n !== v) void run([{ op: "set_staffing", row_key: row.row_key, from_week: i + 1, hours: n }]); }} /></td>; })}
                    <td className="tot">{num(row.hours)}</td><td className="num">{money(row.bill_rate)}</td><td className="num">{money(row.revenue)}</td><td className="num">{money(row.cost)}</td></tr>))}
              </tbody>
            </table></div>
          </section>
        </>)}

        <section className="fe-section two-panels">
          <div className="panel">
            <h3 className="rf-pad" style={{ paddingBottom: 0 }}>Rates for this refinement</h3>
            <div className="rf-scroll"><table className="grid">
              <thead><tr><th>Role</th><th className="r">Bill</th><th className="r">Cost</th></tr></thead>
              <tbody>{rateRoles.map((role) => (
                <tr key={role} className={doc.overrides.rates[role] ? "changed" : ""}><td>{role}{inPlan.has(role) ? <span className="small muted"> · in the plan</span> : null}</td>
                  <td className="r"><input className="rf-num" type="number" min={0} step="any" aria-label={`${role} bill rate`} key={`b${eff.rates[role].bill}`} defaultValue={eff.rates[role].bill}
                    onBlur={(e) => { const v = Number(e.target.value); if (v !== eff.rates[role].bill) void run([{ op: "set_rate", role, bill: v }]); }} /></td>
                  <td className="r"><input className="rf-num" type="number" min={0} step="any" aria-label={`${role} cost rate`} key={`c${eff.rates[role].cost}`} defaultValue={eff.rates[role].cost}
                    onBlur={(e) => { const v = Number(e.target.value); if (v !== eff.rates[role].cost) void run([{ op: "set_rate", role, cost: v }]); }} /></td></tr>))}</tbody>
            </table></div>
          </div>
          <div className="panel rf-pad">
            <h3>Rules for this refinement</h3>
            <p className="small muted">The whole rule set: hours a week, sprint length, the builder ladder, each role's share, the phases, contingency, who builds where.
              {doc.overrides.params ? " Changed from the published rules." : " As published."}</p>
            {!rulesOpen ? <button className="secondary" onClick={() => { setRulesText(JSON.stringify(eff.params, null, 2)); setRulesOpen(true); }}>Edit the rules</button> : (<>
              <textarea id="rf-rules" aria-label="Rule set as JSON" className="rf-rules" spellCheck={false} value={rulesText} onChange={(e) => setRulesText(e.target.value)} />
              <div className="cx-row">
                <button className="primary" onClick={async () => { let params: any; try { params = JSON.parse(rulesText); } catch (e: any) { setProblem(`That is not valid JSON: ${e.message}`); return; }
                  const out = await change([{ op: "set_rules", params }]); setProblem(out.ok ? null : out.error); if (out.ok) setRulesOpen(false); }}>Apply</button>
                <button className="secondary" onClick={() => setRulesOpen(false)}>Cancel</button>
              </div></>)}
          </div>
        </section>
        {ok && r.checks.length > 0 && <section className="fe-section"><div className="panel"><h3 className="rf-pad" style={{ paddingBottom: 0 }}>Checks</h3><ul className="checks">{r.checks.map((c: any) => <li key={c.code}><span className="okbadge warn">{c.code.replace(/_/g, " ")}</span><span>{c.text}</span></li>)}</ul></div></section>}
      </div>
    </div></div>
  );
}
