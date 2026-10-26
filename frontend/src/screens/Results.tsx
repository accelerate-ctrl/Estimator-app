import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import type { Me } from "../App";
import { ErrorNotice, FactorLabel, Notice, TIER_LABELS, isFixedWithQuantity, startDownload, useLoad } from "../components/common";

/** Results: the full estimate (handoff_v2/docs/12 §3 as amended by PLAN.md §51). Overview (the
 * headline led by the figures, the derived values with their rules on hover, the notices, the
 * stat cards), then the timeline, the staffing plan (hours per week by role under the phases and
 * the Build sprints), the hours by platform and by offering, the lines traced into the plan and
 * the provenance; every section reachable from the row under the workbar and from its own heading. Nothing here computes a figure: every number is the stored run's, and
 * what an estimator may not see (cost, cost rates, the margin before contingency) never arrives
 * (TRD-V2-SEC-002). Try changes is a side panel that calls POST /try and saves nothing until
 * Apply. */

const money = (v: any) => (v == null ? "—" : Number(v).toLocaleString("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 2, maximumFractionDigits: 2 }));
const money0 = (v: any) => (v == null ? "—" : Number(v).toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 }));
const num = (v: any, dp = 0) => (v == null ? "—" : Number(v).toLocaleString("en-US", { minimumFractionDigits: 0, maximumFractionDigits: dp }));
const pct = (v: any) => (v == null ? "—" : `${(Number(v) * 100).toLocaleString("en-US", { maximumFractionDigits: 2 })} %`);
const hours = (v: any) => (v == null ? "—" : `${num(v, 2)} h`);
const signed = (v: any, fmt: (x: any) => string) => {
  if (v == null) return "—";
  const n = Number(v);
  if (n === 0) return "no change";
  return `${n > 0 ? "▲ +" : "▼ −"}${fmt(Math.abs(n))}`;
};

export default function Results({ me }: { me?: Me }) {
  const { estimateId, revisionId } = useParams();
  const nav = useNavigate();
  const [revision, reloadRevision, loadError] = useLoad<any>(() => api.get(`/api/revisions/${revisionId}`), [revisionId]);
  const [error, setError] = useState<any>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [tryOpen, setTryOpen] = useState(false);
  const [showMoney, setShowMoney] = useState(false);
  if (loadError && !revision) {
    return (
      <div className="content">
        <ErrorNotice error={loadError} />
        <button className="secondary" onClick={() => { void reloadRevision(); }}>Try again</button>
      </div>
    );
  }
  if (!revision) return <div className="content">Loading…</div>;
  const run = revision.latest_run;
  const stale = !!revision.calculation_stale;
  const fe = revision.full_estimate;
  const mv = !!fe?.totals && "cost" in fe.totals;          // the server omits cost for everyone but ADMIN and MARGIN_VIEWER
  const platforms = Object.entries(run?.hours_by_platform ?? {});
  const editable = ["DRAFT", "CALCULATED"].includes(revision.status);
  const byLine: Record<string, any> = Object.fromEntries((fe?.lines ?? []).map((l: any) => [l.line_id, l]));
  const t = fe?.totals;
  const d = fe?.derived;
  const ex = fe?.explanations ?? {};

  return (
    <div>
      <div className="workbar">
        <button className="secondary" data-testid="back" aria-label="Back to the scope" onClick={() => nav(`/estimates/${estimateId}`)}>← Edit scope</button>
        <span className="name" data-testid="results-title">Full estimate</span>
        <span className="client">{revision.lines.length} {revision.lines.length === 1 ? "line" : "lines"}</span>
        <span className="spacer" />
        {fe && editable && (
          <button className="secondary" data-testid="try-open" onClick={() => setTryOpen(true)}>Try changes</button>
        )}
        <button className="secondary" data-testid="export-full"
                onClick={async () => {
                  setError(null);
                  try {
                    const job = await api.post(`/api/revisions/${revisionId}/export`);
                    startDownload(job.download_url);
                    setNotice(`Export recorded (${job.file_name}); the link expires in ${job.expires_in_seconds}s.`);
                  } catch (e) {
                    setError(e);
                  }
                }}>
          Export to Excel
        </button>
        <RevisionActions revisionId={revisionId!} estimateId={estimateId!} onError={setError} />
        <button className="secondary" data-testid="results-home" onClick={() => nav("/")}>My estimates</button>
      </div>

      <div className="results">
        <ErrorNotice error={error} onDismiss={() => setError(null)} />
        <Notice text={notice} onDismiss={() => setNotice(null)} />

        {/* the sections of the page, each reachable from this row and from its own heading */}
        <nav className="section-nav" aria-label="Sections of the full estimate" data-testid="section-nav">
          {SECTIONS.filter(([id]) => run || !["platforms", "offerings", "lines"].includes(id)).map(([id, label]) => (
            <a key={id} href={`#${id}`} onClick={(e) => { e.preventDefault(); jumpTo(id); }} data-testid={`nav-${id}`}>{label}</a>
          ))}
        </nav>

        {/* 2. overview: the headline led by the figures, the derived values with their rules on hover, the notices, the stat cards */}
        <section id="overview" className="fe-section">
          <SectionTitle id="overview" label="OVERVIEW" />
          <div className="headline" data-testid="fe-headline">{headlineFor(fe, run, platforms, revision.lines.length)}</div>
          {fe ? (
            <p className="recap" data-testid="fe-derived">
              <span title={ex.size} data-testid="fe-size">Size <b>{d.size}</b></span> · <span title={ex.role_tier} data-testid="fe-tier">Role tier <b>{TIER_LABELS[d.role_tier] ?? d.role_tier}</b></span> ·{" "}
              <span title={ex.builders} data-testid="fe-builders"><b>{d.builders}</b> {d.builders === 1 ? "builder" : "builders"}, {d.sprints} {d.sprints === 1 ? "sprint" : "sprints"}</span> ·{" "}
              <span title={ex.total_weeks}>Build <b>{d.build_weeks}</b> {d.build_weeks === 1 ? "week" : "weeks"}</span>
              {" · "}staffed at <b>{num(Number(t.staffed_hours) / Math.max(1, Number(t.scope_hours)), 2)}×</b> the scope
              <span className="muted"> · hover a value for its rule</span>
            </p>
          ) : (
            <p className="recap">
              {run
                ? "This run resolved hours only (version 1). Calculate again from the workspace for the full estimate."
                : "Run Calculate in the workspace; the result records its rule set, its rate card and an input hash so the same input always reproduces it."}
            </p>
          )}

          {/* 3. notices: stale, newer rules, the checks */}
          {stale && (
            <div className="error-notice" data-testid="stale-run">
              These figures belong to an earlier calculation — the lines have changed since. Recalculate from the
              workspace before relying on them; an export made now carries the saved lines' working figures, marked as such.
            </div>
          )}
          {fe && (revision.rules_outdated || revision.rate_card_outdated) && (
            <div className="notice" data-testid="rules-outdated">
              Calculated on rules {fe.rule_version}{fe.rate_card_version ? ` and rate card ${fe.rate_card_version}` : ""};{" "}
              {revision.active_rule_version}{revision.active_rate_card_version ? ` and ${revision.active_rate_card_version}` : ""} {revision.rules_outdated && revision.rate_card_outdated ? "are" : "is"} now in force. Calculate again to update.
            </div>
          )}
          {fe && fe.checks?.length > 0 && (
            <div className="checks" data-testid="fe-checks">
              <div className="eyebrow quiet">CHECKS · WHAT THE RULES NOTICED · NONE OF THESE BLOCKS THE ESTIMATE</div>
              {fe.checks.map((c: any) => (
                <div className="check" key={c.code + c.text} data-testid={`fe-check-${c.code}`}>
                  <b>{c.code}</b> {c.text}
                  {c.lines?.length > 0 && (
                    <span className="small muted"> · {c.lines.map((id: string) => byLine[id] ? <a key={id} href={`#line-${byLine[id].line_no}`} className="check-line">line {byLine[id].line_no}</a> : null)}</span>
                  )}
                </div>
              ))}
            </div>
          )}

          {/* 4. the stat cards */}
          {run && (
            <div className="stat-cards" data-testid="fe-stats">
              <Stat k="SCOPE HOURS" v={run.scope_hours} testid="scope-hours" />
              {fe && <>
                <Stat k="BUILD HOURS" v={num(t.build_hours, 2)} testid="fe-stat-build_hours" title={ex.size} />
                <Stat k="STAFFED HOURS" v={num(t.staffed_hours, 2)} testid="fe-stat-staffed_hours" />
                <Stat k="WEEKS" v={d.total_weeks} testid="fe-stat-total_weeks" title={ex.total_weeks} />
                <Stat k="REVENUE" v={money(t.revenue)} testid="fe-stat-revenue" />
                <Stat k={`CONTINGENCY · ${pct(t.contingency_pct)}`} v={money(t.contingency)} testid="fe-stat-contingency" title={ex.contingency} />
                <Stat k="REVENUE WITH CONTINGENCY" v={money(t.revenue_with_contingency)} testid="fe-stat-revenue_with_contingency" />
                <Stat k="GROSS MARGIN" v={pct(t.margin)} testid="fe-stat-margin" />
                {mv && <Stat k="COST" v={money(t.cost)} testid="fe-stat-cost" />}
                {mv && <Stat k="MARGIN BEFORE CONTINGENCY" v={pct(t.margin_before_contingency)} testid="fe-stat-margin_before_contingency" />}
              </>}
            </div>
          )}
        </section>

        {/* 5. the timeline: the phases to scale across the total weeks, the Build phase named by its sprints */}
        <section id="timeline" className="fe-section">
          <SectionTitle id="timeline" label={`TIMELINE${fe ? ` · ${d.total_weeks} WEEKS` : ""}`} />
          {fe ? <Timeline fe={fe} /> : (
            <div className="disabled-panel" data-testid="phase-strip-empty">The phases arrive with the full estimate: calculate from the workspace.</div>
          )}
        </section>

        {/* 6. the staffing plan: hours per week by role, under the phases and the Build sprints */}
        <section id="staffing" className="fe-section">
          {fe ? <StaffingPlan fe={fe} mv={mv} /> : (
            <>
              <SectionTitle id="staffing" label="STAFFING PLAN" />
              <div className="disabled-panel" data-testid="role-summary">The staffing plan arrives with the full estimate.</div>
            </>
          )}
        </section>

        {/* 7. the version 1 hours, unchanged, with the staffed and revenue columns on a toggle */}
        {run && (
          <>
            <section id="platforms" className="fe-section">
              <SectionTitle id="platforms" label="HOURS BY PLATFORM">
                {fe && <button className="linklike toggle" data-testid="fe-money-toggle" onClick={() => setShowMoney(!showMoney)}>{showMoney ? "hide staffed hours and revenue" : "show staffed hours and revenue"}</button>}
              </SectionTitle>
              <div className="panel">
                <table className="grid">
                  <thead><tr><th>Platform</th><th>Hours</th>{fe && showMoney && <><th>Staffed hours</th><th>Revenue</th></>}</tr></thead>
                  <tbody>
                    {platforms.map(([platform, hrs]) => {
                      const traced = (fe?.lines ?? []).filter((l: any) => revision.lines.find((x: any) => x.line_id === l.line_id)?.snap_platform === platform);
                      return (
                        <tr key={platform}>
                          <td>{platform}</td>
                          <td data-testid={`platform-hours-${platform}`}>{hrs as number}</td>
                          {fe && showMoney && <>
                            <td>{num(traced.reduce((s: number, l: any) => s + Number(l.staffed_hours), 0), 2)}</td>
                            <td>{money(traced.reduce((s: number, l: any) => s + Number(l.revenue), 0))}</td>
                          </>}
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </section>

            <section id="offerings" className="fe-section">
              <SectionTitle id="offerings" label="HOURS BY PRODUCTISED OFFERING" />
              <div className="panel">
                <table className="grid">
                  <thead><tr><th>Offering</th><th>Lines</th><th>Hours</th>{fe && showMoney && <><th>Staffed hours</th><th>Revenue</th></>}</tr></thead>
                  <tbody>
                    {(revision.hours_by_offering ?? []).map((row: any) => {
                      const traced = (fe?.lines ?? []).filter((l: any) => revision.lines.find((x: any) => x.line_id === l.line_id)?.offering_resolution?.bucket === row.bucket
                        || (row.line_ids ?? []).includes(l.line_id));
                      return (
                        <tr key={row.bucket} className={row.bucket === "NOT_PRODUCTISED" ? "warn" : ["ENABLING", "DELIVERY_SERVICES", "NOT_RESOLVED"].includes(row.bucket) ? "muted" : ""}
                            data-testid={`offering-row-${row.bucket}`}>
                          <td>{row.label}</td>
                          <td>{row.lines}</td>
                          <td data-testid={`offering-hours-${row.bucket}`}>{Number(row.hours)}</td>
                          {fe && showMoney && <>
                            <td>{traced.length ? num(traced.reduce((s: number, l: any) => s + Number(l.staffed_hours), 0), 2) : "—"}</td>
                            <td>{traced.length ? money(traced.reduce((s: number, l: any) => s + Number(l.revenue), 0)) : "—"}</td>
                          </>}
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </section>
          </>
        )}

        {/* 8. the lines, traced into the staffing plan */}
        {run && (
          <section id="lines" className="fe-section">
            <SectionTitle id="lines" label={`LINES IN THIS REVISION${fe ? " · TRACED INTO THE FULL ESTIMATE" : ""}`} />
            <div className="panel">
              <table className="grid lines" data-testid="lines-traced">
                <thead>
                  <tr><th>Scope Item</th><th>Platform / Group</th><th>Offering</th><th>Role</th><th>Tier</th>
                      <th>Estimating Factor</th><th className="r">Qty</th><th className="r">Resolved Hours</th>
                      {fe && <><th>Route</th><th className="r">Staffed hours</th><th className="r">Revenue</th>{mv && <th className="r">Cost</th>}</>}</tr>
                </thead>
                <tbody>
                  {revision.lines.map((l: any) => {
                    const tl = byLine[l.line_id];
                    return (
                      <tr key={l.line_id} id={`line-${l.line_no}`}>
                        <td>
                          <b>{l.si_id ?? "custom"}</b> {l.snap_template_name}
                          {l.adjustment_reason && <div className="small warn">override — {l.adjustment_reason}</div>}
                        </td>
                        <td>{l.snap_platform} / {l.snap_group}</td>
                        <td className="small">{l.offering_label}</td>
                        <td>{l.snap_role}</td>
                        <td>{TIER_LABELS[l.selected_complexity]}</td>
                        <td><FactorLabel value={l.snap_estimating_factor} /></td>
                        <td className="r">
                          {l.quantity}
                          {isFixedWithQuantity(l.snap_estimating_factor, l.quantity) && (
                            <div className="small warn" data-testid={`results-fixed-qty-${l.line_no}`}>fixed with quantity — review</div>
                          )}
                        </td>
                        <td className="r">{l.current_hours ?? l.resolved_hours ?? "—"}</td>
                        {fe && <>
                          <td className={`small ${tl?.route === "excluded" ? "warn" : ""}`} data-testid={`line-route-${l.line_no}`}>{tl ? (tl.route === "excluded" ? `${tl.route_label}: role ${l.snap_role}` : tl.route_label) : "not in this run"}</td>
                          <td className="r" data-testid={`line-staffed-${l.line_no}`}>{tl ? num(tl.staffed_hours, 2) : "—"}</td>
                          <td className="r" data-testid={`line-revenue-${l.line_no}`}>{tl ? money(tl.revenue) : "—"}</td>
                          {mv && <td className="r" data-testid={`line-cost-${l.line_no}`}>{tl ? money(tl.cost) : "—"}</td>}
                        </>}
                      </tr>
                    );
                  })}
                </tbody>
                {fe && (
                  <tfoot>
                    <tr data-testid="line-totals">
                      <td colSpan={7}><b>Total</b></td>
                      <td className="r"><b>{num(t.scope_hours)}</b></td>
                      <td />
                      <td className="r"><b data-testid="line-totals-staffed">{num(fe.lines.reduce((s: number, l: any) => s + Number(l.staffed_hours), 0), 2)}</b></td>
                      <td className="r"><b data-testid="line-totals-revenue">{money(fe.lines.reduce((s: number, l: any) => s + Number(l.revenue), 0))}</b></td>
                      {mv && <td className="r"><b>{money(fe.lines.reduce((s: number, l: any) => s + Number(l.cost), 0))}</b></td>}
                    </tr>
                  </tfoot>
                )}
              </table>
            </div>

            {/* 9. provenance */}
            <p className="small muted" data-testid="run-provenance">
              Run {run.run_id} · rule {run.rule_version}{run.rate_card_version ? ` · rate card ${run.rate_card_version}` : ""} · input hash <code>{run.input_hash}</code> — the same input always
              reproduces this result.{fe?.triggered_by && fe.triggered_by !== "USER" ? ` Recalculated by the publication of ${fe.triggered_by === "RULE_PUBLISH" ? "rules " + fe.rule_version : "rate card " + fe.rate_card_version}.` : ""}
            </p>
          </section>
        )}
      </div>

      {tryOpen && fe && (
        <TryChanges revision={revision} me={me} mv={mv} onClose={() => setTryOpen(false)}
                    onApplied={async () => { setTryOpen(false); await reloadRevision(); setNotice("Settings applied and the estimate recalculated."); }}
                    onError={setError} />
      )}
    </div>
  );
}

const SECTIONS: Array<[string, string]> = [
  ["overview", "Overview"], ["timeline", "Timeline"], ["staffing", "Staffing plan"],
  ["platforms", "Hours by platform"], ["offerings", "Hours by offering"], ["lines", "Lines"],
];

function jumpTo(id: string) {
  document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" });
  window.history.replaceState(null, "", `#${id}`);
}

/** A section's label, clickable: it scrolls its section into view and puts it in the address. */
function SectionTitle({ id, label, children }: { id: string; label: string; children?: React.ReactNode }) {
  return (
    <div className="eyebrow quiet section">
      <a href={`#${id}`} className="section-link" onClick={(e) => { e.preventDefault(); jumpTo(id); }} data-testid={`section-${id}`}>{label}</a>
      {children}
    </div>
  );
}

/** The headline leads with the figures the reader came for and changes with them: the price,
 * the scope, the platform carrying most of it, the weeks and the contingency. Before a
 * calculation it says what is waiting. Every number is the stored run's. */
function headlineFor(fe: any, run: any, platforms: Array<[string, any]>, lineCount: number): string {
  const ranked = [...platforms].map(([p, h]) => [p, Number(h)] as [string, number]).sort((a, b) => b[1] - a[1]);
  const n = ranked.length;
  const lead = ranked[0];
  if (!run) return lineCount ? `${lineCount} ${lineCount === 1 ? "line" : "lines"} scoped and waiting for Calculate.` : "Nothing scoped yet: add lines in the workspace, then Calculate.";
  const scopeHours = Number(run.scope_hours);
  const scope = `${num(scopeHours)} scope hours`;
  if (!fe) {
    return n > 1
      ? `${scope} across ${n} platforms, ${lead[0]} leading with ${num(lead[1])} — hours only so far; calculate again from the workspace for the full estimate.`
      : `${scope}${n === 1 ? ` on ${lead[0]}` : ""} — hours only so far; calculate again from the workspace for the full estimate.`;
  }
  const t = fe.totals, d = fe.derived;
  const price = money(t.revenue_with_contingency);
  const weeks = `${d.total_weeks} ${d.total_weeks === 1 ? "week" : "weeks"}`;
  const staffed = `${num(t.staffed_hours)} staffed hours`;
  const cont = `${pct(t.contingency_pct)} contingency`;
  if (n <= 1) {
    return `Your full estimate comes to ${price}: ${scope}${n === 1 ? ` on ${lead[0]}` : ""}, staffed as ${num(t.staffed_hours)} hours over ${weeks}, with ${cont} built in.`;
  }
  const leadShare = scopeHours > 0 ? lead[1] / scopeHours : 0;
  if (leadShare >= 0.6) {
    return `Here is your full estimate, with ${lead[0]} carrying ${Math.round(leadShare * 100)} % of the scope: ${price} for ${scope} across ${n} platforms — ${staffed} over ${weeks}, with ${cont} built in.`;
  }
  return `Here is your full estimate: ${price} from ${scope} across ${n} platforms, ${lead[0]} leading with ${num(lead[1])} — ${staffed} over ${weeks}, with ${cont} built in.`;
}

function Stat({ k, v, testid, title }: { k: string; v: any; testid?: string; title?: string }) {
  return (
    <div className="stat" title={title}>
      <div className="k">{k}</div>
      <div className="v" data-testid={testid}>{v}</div>
    </div>
  );
}

/** The week columns' groups, left to right: every phase with weeks, the Build phase as one group a
 * sprint (the payload's `sprints`, cut by the rule set's sprint length), so the header, the colours
 * and the separators follow the rules and never the screen's own arithmetic. */
type WeekGroup = { key: string; label: string; start: number; end: number };
function weekGroups(fe: any): WeekGroup[] {
  const out: WeekGroup[] = [];
  for (const p of fe.phases) {
    if (!p.weeks) continue;
    if (p.key === "build" && fe.sprints?.length) {
      for (const sp of fe.sprints) out.push({ key: "build", label: sp.label, start: sp.start_week, end: sp.end_week });
    } else {
      out.push({ key: p.key, label: p.label, start: p.start_week, end: p.end_week });
    }
  }
  return out;
}

const buildLabel = (fe: any) => {
  const n = fe.sprints?.length ?? fe.derived.sprints;
  return n === 1 ? "Sprint 1" : `Sprints 1–${n}`;
};

/** The timeline bar (the Estimate Scenario Tester): one segment a phase, sized by its weeks and
 * coloured by phase, the Build segment named by its sprints; Week 1 to Week N below. */
function Timeline({ fe }: { fe: any }) {
  const segs = fe.phases.filter((p: any) => p.weeks > 0);
  return (
    <div className="timeline" data-testid="phase-strip">
      <div className="tl-bar" role="img" aria-label={`Timeline: ${segs.map((p: any) => `${p.label} ${p.weeks} ${p.weeks === 1 ? "week" : "weeks"}`).join(", ")}`}>
        {segs.map((p: any) => (
          <div key={p.key} className={`tl-seg ph-${p.key}`} style={{ flex: `${p.weeks} 1 0` }} data-testid={`phase-${p.key}`}
               title={`${p.label}: week ${p.start_week}${p.end_week !== p.start_week ? ` to ${p.end_week}` : ""}`}>
            <b>{p.key === "build" ? buildLabel(fe) : p.label}</b>
            <span data-testid={`phase-weeks-${p.key}`}>{p.weeks} wk</span>
          </div>
        ))}
      </div>
      <div className="tl-axis"><span>Week 1</span><span>Week {fe.derived.total_weeks}</span></div>
    </div>
  );
}

/** The staffing plan (the Estimate Scenario Tester, product owner 2026-10-21): Role, Platform, HC,
 * one column a week under its phase or sprint, Total; the rates, revenue and — for ADMIN and
 * MARGIN_VIEWER, whose payload alone carries it — cost on a toggle; a Total hours footer in italics
 * and the revenue (and cost) by week in thousands. Every figure is the stored run's; the by-week
 * money is each week's hours times the row's own rate, which sums to the row's revenue. The table
 * scrolls inside its panel, never the page (AC-069). */
function StaffingPlan({ fe, mv }: { fe: any; mv: boolean }) {
  const [showMoney, setShowMoney] = useState(true);
  const [copied, setCopied] = useState<string | null>(null);
  const table = useRef<HTMLTableElement>(null);
  const t = fe.totals;
  const weeks: number[] = Array.from({ length: fe.derived.total_weeks }, (_, i) => i + 1);
  const groups = weekGroups(fe);
  const groupOf: Record<number, WeekGroup> = {};
  const starts = new Set<number>();
  for (const g of groups) {
    starts.add(g.start);
    for (let w = g.start; w <= g.end; w++) groupOf[w] = g;
  }
  const wk = (w: number) => `w${starts.has(w) ? " sep" : ""}`;
  const perWeek = (rate?: string) => weeks.map((w) => fe.rows.reduce((s: number, r: any) => s + Number(r.weekly_hours[w - 1] ?? 0) * (rate ? Number(r[rate] ?? 0) : 1), 0));
  const hoursByWeek = perWeek();
  const thousands = (v: number) => (v ? `${num(v / 1000, 1)}k` : "");
  const moneyCols = showMoney ? (mv ? 4 : 2) : 0;

  // the role column's width places the sticky Platform column; the trailing figures stick to the right
  useLayoutEffect(() => {
    const el = table.current;
    if (!el) return;
    const role = el.querySelector("td.role") as HTMLElement | null;
    if (role) el.style.setProperty("--c1w", `${role.getBoundingClientRect().width}px`);
    const n = 1 + moneyCols;
    el.querySelectorAll("tr:not(.wk)").forEach((tr) => {
      const cells = Array.from(tr.children).slice(-n) as HTMLElement[];
      let right = 0;
      for (let i = cells.length - 1; i >= 0; i--) {
        cells[i].classList.add("sr");
        cells[i].style.right = `${right}px`;
        right += cells[i].getBoundingClientRect().width;
      }
    });
  });

  const copy = async () => {
    const head = ["Role", "Platform", "HC", ...weeks.map((w) => `${groupOf[w]?.label ?? ""} wk${w}`), "Total",
                  ...(showMoney ? ["Bill rate", "Revenue", ...(mv ? ["Cost rate", "Cost"] : [])] : [])];
    const lines = [head.join("\t")];
    for (const r of fe.rows) {
      lines.push([r.staffing_role, r.platform_scope, r.headcount || "", ...r.weekly_hours.map((h: any) => Number(h) || ""), Number(r.hours),
                  ...(showMoney ? [Number(r.bill_rate), Number(r.revenue), ...(mv ? [Number(r.cost_rate), Number(r.cost)] : [])] : [])].join("\t"));
    }
    lines.push(["Total hours", "", "", ...hoursByWeek, Number(t.staffed_hours), ...(showMoney ? ["", Number(t.revenue), ...(mv ? ["", Number(t.cost)] : [])] : [])].join("\t"));
    const text = lines.join("\n");
    try {
      await navigator.clipboard.writeText(text);
      setCopied("Copied. Paste into a spreadsheet.");
    } catch {
      const ta = document.createElement("textarea");
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      let ok = false;
      try { ok = document.execCommand("copy"); } catch { ok = false; }
      ta.remove();
      setCopied(ok ? "Copied. Paste into a spreadsheet." : "Copy is blocked here. Select the table and copy it instead.");
    }
  };

  return (
    <section className="staffing-plan" data-testid="week-grid">
      <h3><a href="#staffing" className="section-link" onClick={(e) => { e.preventDefault(); jumpTo("staffing"); }} data-testid="section-staffing">Staffing plan</a> <span className="sub">Hours per week by role</span>
        <label className="toggle"><input type="checkbox" checked={showMoney} onChange={(e) => setShowMoney(e.target.checked)} data-testid="plan-money-toggle" />
          {mv ? " Show rates, revenue and cost" : " Show rates and revenue"}</label>
        <button className="secondary compact" onClick={copy} data-testid="plan-copy">Copy as table</button>
        {copied && <span className="small muted" role="status">{copied}</span>}
      </h3>
      <div className="week-scroll matrix-wrap">
        <table className="mx" ref={table} data-testid="role-summary">
          <thead>
            <tr>
              <th className="sticky" rowSpan={2} style={{ textAlign: "left" }}>Role</th>
              <th className="sticky2" rowSpan={2} style={{ textAlign: "left" }}>Platform</th>
              <th rowSpan={2}>HC</th>
              {groups.map((g) => (
                <th key={`${g.label}-${g.start}`} className={`grp ph-${g.key} sep`} colSpan={g.end - g.start + 1}
                    data-testid={g.key === "build" ? `band-${g.label.toLowerCase().replace(" ", "-")}` : `band-${g.key}`}
                    title={`${g.label}: week ${g.start}${g.end !== g.start ? ` to ${g.end}` : ""}`}>{g.label}</th>
              ))}
              <th className="tot" rowSpan={2}>Total</th>
              {showMoney && <><th className="num" rowSpan={2}>Bill rate</th><th className="num" rowSpan={2}>Revenue</th></>}
              {showMoney && mv && <><th className="num" rowSpan={2}>Cost rate</th><th className="num" rowSpan={2}>Cost</th></>}
            </tr>
            <tr className="wk">
              {weeks.map((w) => <th key={w} className={`w ph-${groupOf[w]?.key ?? "pre"}${starts.has(w) ? " sep" : ""}`}>{w}</th>)}
            </tr>
          </thead>
          <tbody>
            {fe.rows.map((r: any) => (
              <tr key={r.row_key} data-testid={`role-row-${r.row_key}`}>
                <td className="role sticky" title={`${r.row_type}${r.priced_as && r.priced_as !== r.staffing_role ? ` · priced as ${r.priced_as}` : ""}`}>{r.staffing_role}</td>
                <td className="plat sticky2">{r.platform_scope}</td>
                <td className="hc">{r.headcount || ""}</td>
                {r.weekly_hours.map((h: any, i: number) => {
                  const v = Number(h);
                  return <td key={i} className={`${wk(i + 1)}${v ? " on" : ""}`} data-testid={`week-cell-${r.row_key}-${i + 1}`}>{v ? num(v, 2) : ""}</td>;
                })}
                <td className="tot" data-testid={`role-hours-${r.row_key}`}>{num(r.hours, 2)}</td>
                {showMoney && <>
                  <td className="num" title={r.priced_as && r.priced_as !== r.staffing_role ? `priced as ${r.priced_as}` : undefined}>{money0(r.bill_rate)}</td>
                  <td className="num" data-testid={`role-revenue-${r.row_key}`}>{money(r.revenue)}</td>
                </>}
                {showMoney && mv && <>
                  <td className="num">{money0(r.cost_rate)}</td>
                  <td className="num" data-testid={`role-cost-${r.row_key}`}>{money(r.cost)}</td>
                </>}
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr data-testid="role-totals">
              <td className="lbl sticky">Total hours</td><td className="sticky2" /><td />
              {hoursByWeek.map((v, i) => <td key={i} className={wk(i + 1)}>{num(v, 2)}</td>)}
              <td className="tot">{num(t.staffed_hours, 2)}</td>
              {showMoney && <><td /><td className="num">{money(t.revenue)}</td></>}
              {showMoney && mv && <><td /><td className="num">{money(t.cost)}</td></>}
            </tr>
            {showMoney && (
              <tr data-testid="plan-revenue-by-week">
                <td className="lbl sticky">Revenue by week</td><td className="sticky2" /><td />
                {perWeek("bill_rate").map((v, i) => <td key={i} className={`${wk(i + 1)} k`}>{thousands(v)}</td>)}
                <td className="tot" />
                <td className="num small">+ {pct(t.contingency_pct)}</td><td className="num" data-testid="plan-revenue-with-contingency">{money(t.revenue_with_contingency)}</td>
                {mv && <><td /><td /></>}
              </tr>
            )}
            {showMoney && mv && (
              <tr data-testid="plan-cost-by-week">
                <td className="lbl sticky">Cost by week</td><td className="sticky2" /><td />
                {perWeek("cost_rate").map((v, i) => <td key={i} className={`${wk(i + 1)} k`}>{thousands(v)}</td>)}
                <td className="tot" /><td /><td /><td /><td />
              </tr>
            )}
          </tfoot>
        </table>
      </div>
      {showMoney && (
        <p className="note">{mv ? "Revenue and cost by week are" : "Revenue by week is"} in thousands. The last cell of the revenue row is the price including {pct(t.contingency_pct)} contingency for {fe.settings.risk} risk.</p>
      )}
    </section>
  );
}

const TRY_ROWS: Array<[string, string, string[]]> = [
  ["complexity", "OVERALL COMPLEXITY", ["Low", "Medium", "High"]],
  ["risk", "RISK LEVEL · SETS CONTINGENCY", ["Low", "Medium", "High"]],
  ["new_logo", "NEW LOGO CLIENT?", ["Yes", "No"]],
  ["location", "DEVELOPMENT TEAM LOCATION", ["Onshore", "Nearshore", "Offshore"]],
];

/** Try changes (document 12 §3): the four deal settings as pills, every change a POST /try,
 * current → tried on the totals and per role; Apply saves the settings and recalculates,
 * Discard closes. Nothing is saved until Apply. */
function TryChanges({ revision, mv, onClose, onApplied, onError }: any) {
  const fe = revision.full_estimate;
  const [form, setForm] = useState<any>({ ...fe.settings });
  const [out, setOut] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const changed = useMemo(() => TRY_ROWS.some(([k]) => form[k] !== fe.settings[k]), [form, fe.settings]);
  const valueOf = (k: string) => (k === "new_logo" ? (form.new_logo ? "Yes" : "No") : form[k]);
  useEffect(() => {
    let live = true;
    setBusy(true);
    api.post(`/api/revisions/${revision.revision_id}/try`, form)
      .then((r) => { if (live) setOut(r); })
      .catch((e) => { if (live) onError(e); })
      .finally(() => { if (live) setBusy(false); });
    return () => { live = false; };
  }, [form.complexity, form.risk, form.new_logo, form.location]);
  const cur = out?.current?.totals, tried = out?.tried?.totals, delta = out?.delta;
  const rows: Array<[string, string, (x: any) => string]> = [
    ["total_weeks", "Total weeks", (x) => String(x)],
    ["staffed_hours", "Staffed hours", (x) => num(x, 2)],
    ["revenue_with_contingency", "Revenue with contingency", money],
    ["margin", "Gross margin", pct],
    ...(mv ? [["cost", "Cost", money] as [string, string, (x: any) => string]] : []),
  ];
  const valueAt = (side: any, key: string) => key === "total_weeks" ? side?.derived?.total_weeks : side?.totals?.[key];
  const deltaAt = (key: string) => key === "total_weeks" ? delta?.derived?.total_weeks : delta?.totals?.[key];
  return (
    <div className="drawer-backdrop" onClick={onClose}>
      <div className="drawer try" role="dialog" aria-modal="true" aria-label="Try changes" onClick={(e) => e.stopPropagation()} data-testid="try-panel">
        <div className="drawer-head">
          <div className="t">Try changes</div>
          <button className="linklike" onClick={onClose} aria-label="Close" data-testid="try-close">✕</button>
        </div>
        <div className="drawer-body">
          <p className="small muted">The estimate's lines under other deal settings, beside the calculated one. Nothing is saved until Apply.</p>
          {TRY_ROWS.map(([key, label, options]) => (
            <div className="setting-row" key={key}>
              <div className="eyebrow quiet">{label}{key === "risk" && revision.rules_in_force?.contingency_pct ? <span className="muted"> · {options.map((o) => `${o} ${pct(revision.rules_in_force.contingency_pct[o])}`).join(" · ")}</span> : null}</div>
              <div className="optionpills">
                {options.map((o) => (
                  <button key={o} className={valueOf(key) === o ? "active" : ""} data-testid={`try-${key}-${o}`}
                          onClick={() => setForm({ ...form, [key]: key === "new_logo" ? o === "Yes" : o })}>{o}</button>
                ))}
              </div>
            </div>
          ))}
          <table className="grid try-table" data-testid="try-deltas">
            <thead><tr><th /><th className="r">Current</th><th className="r">Tried</th><th className="r">Change</th></tr></thead>
            <tbody>
              {rows.map(([key, label, fmt]) => (
                <tr key={key}>
                  <td>{label}</td>
                  <td className="r">{out ? fmt(valueAt(out.current, key)) : "…"}</td>
                  <td className="r"><b>{out ? fmt(valueAt(out.tried, key)) : "…"}</b></td>
                  <td className={`r ${Number(deltaAt(key)) > 0 ? "up" : Number(deltaAt(key)) < 0 ? "down" : ""}`} data-testid={`try-delta-${key}`}>{out ? signed(deltaAt(key), key === "margin" ? pct : fmt) : "…"}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {out && (
            <>
              <div className="eyebrow quiet section">PER ROLE · HOURS</div>
              <table className="grid try-table" data-testid="try-roles">
                <tbody>
                  {Object.entries(out.delta.rows).map(([key, r]: [string, any]) => (
                    <tr key={key} className={!r.in_tried ? "muted" : ""}>
                      <td>{r.staffing_role}<div className="small muted">{r.platform_scope}{!r.in_current ? " · new" : !r.in_tried ? " · dropped" : ""}</div></td>
                      <td className={`r ${Number(r.hours) > 0 ? "up" : Number(r.hours) < 0 ? "down" : ""}`}>{signed(r.hours, (x) => `${num(x, 2)} h`)}</td>
                      <td className={`r ${Number(r.revenue) > 0 ? "up" : Number(r.revenue) < 0 ? "down" : ""}`}>{signed(r.revenue, money)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          )}
          <div className="modal-foot">
            <button className="primary" disabled={busy || !changed} data-testid="try-apply"
                    onClick={async () => {
                      setBusy(true);
                      try {
                        await api.put(`/api/revisions/${revision.revision_id}/settings`, {
                          overall_complexity: form.complexity, risk_level: form.risk, new_logo: form.new_logo, delivery_location: form.location });
                        await api.post(`/api/revisions/${revision.revision_id}/calculate`);
                        await onApplied();
                      } catch (e) {
                        onError(e);
                      } finally {
                        setBusy(false);
                      }
                    }}>
              {busy ? "Working…" : "Apply and recalculate"}
            </button>
            <button className="secondary" data-testid="try-discard" onClick={onClose}>Discard</button>
          </div>
        </div>
      </div>
    </div>
  );
}

/** Start a new revision: the revision's own lifecycle (version 1, unchanged). The Validate
 * button that once sat here is gone (product owner, 2026-10-26): the review flags it reported
 * are already on the lines, and the rules' checks are in the Overview. The endpoint stays for
 * the connector. */
function RevisionActions({ revisionId, estimateId, onError }: any) {
  const nav = useNavigate();
  const [busy, setBusy] = useState(false);
  return (
    <button className="secondary" data-testid="new-revision" disabled={busy} onClick={async () => {
      if (busy) return;
      setBusy(true);
      onError(null);
      try {
        await api.post(`/api/estimates/${estimateId}/revisions`);
        nav(`/estimates/${estimateId}`);
      } catch (e) {
        onError(e);
      } finally {
        setBusy(false);
      }
    }}>
      New revision
    </button>
  );
}
