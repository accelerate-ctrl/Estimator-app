import { useEffect, useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import type { Me } from "../App";
import { ErrorNotice, FactorLabel, Notice, TIER_LABELS, WARNING_LABELS, isFixedWithQuantity, startDownload, useLoad } from "../components/common";

/** Results: the full estimate (handoff_v2/docs/12 §3). The version 1 order is kept and every
 * reserved place is filled from `full_estimate` — the headline, the stat cards, the phase strip
 * to scale, the role summary, the week-by-week grid, the lines traced into the staffing plan
 * and the provenance. Nothing here computes a figure: every number is the stored run's, and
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
        <RevisionActions revisionId={revisionId!} estimateId={estimateId!} revision={revision} onError={setError} onNotice={setNotice} />
        <button className="secondary" data-testid="results-home" onClick={() => nav("/")}>My estimates</button>
      </div>

      <div className="results">
        <ErrorNotice error={error} onDismiss={() => setError(null)} />
        <Notice text={notice} onDismiss={() => setNotice(null)} />

        {/* 2. the headline: scope → delivery → price, then the derived values with their rules on hover */}
        <div className="headline" data-testid="fe-headline">
          {fe
            ? <>{num(t.scope_hours)} scope hours become a {d.total_weeks}-week, {num(t.staffed_hours)}-hour delivery: {money(t.revenue_with_contingency)} with {pct(t.contingency_pct)} contingency</>
            : run
              ? `${run.scope_hours} hours of scope across ${platforms.length} ${platforms.length === 1 ? "platform" : "platforms"}`
              : "Not calculated yet"}
        </div>
        {fe ? (
          <p className="recap" data-testid="fe-derived">
            <span title={ex.size} data-testid="fe-size">Size <b>{d.size}</b></span> · <span title={ex.role_tier} data-testid="fe-tier">Role tier <b>{TIER_LABELS[d.role_tier] ?? d.role_tier}</b></span> ·{" "}
            <span title={ex.builders} data-testid="fe-builders"><b>{d.builders}</b> {d.builders === 1 ? "builder" : "builders"}, {d.sprints} {d.sprints === 1 ? "sprint" : "sprints"}</span> ·{" "}
            <span title={ex.total_weeks}>Build <b>{d.build_weeks}</b> {d.build_weeks === 1 ? "week" : "weeks"}</span>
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

        {run && (
          <>
            {/* 4. the stat cards */}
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

            {/* 5. the version 1 hours, unchanged, with the staffed and revenue columns on a toggle */}
            <div className="eyebrow quiet section">HOURS BY PLATFORM
              {fe && <button className="linklike toggle" data-testid="fe-money-toggle" onClick={() => setShowMoney(!showMoney)}>{showMoney ? "hide staffed hours and revenue" : "show staffed hours and revenue"}</button>}
            </div>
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

            <div className="eyebrow quiet section">HOURS BY PRODUCTISED OFFERING</div>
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
          </>
        )}

        {/* 6. the phases, to scale across the total weeks */}
        <div className="eyebrow quiet section">PHASES{fe ? ` · ${d.total_weeks} WEEKS` : ""}</div>
        {fe ? (
          <div className="phasestrip scaled" data-testid="phase-strip">
            {fe.phases.map((p: any) => (
              <div className={`phase ${p.key} ${p.weeks === 0 ? "empty" : ""}`} key={p.key} style={{ flexGrow: Math.max(p.weeks, 0.25) }}
                   data-testid={`phase-${p.key}`} title={p.weeks ? `${p.label}: ${p.weeks} ${p.weeks === 1 ? "week" : "weeks"}, week ${p.start_week} to ${p.end_week}` : `${p.label}: no weeks`}>
                <div className="nm">{p.label}</div>
                <div className="wk" data-testid={`phase-weeks-${p.key}`}>{p.weeks} {p.weeks === 1 ? "wk" : "wks"}{p.weeks ? <span className="rng"> · w{p.start_week}{p.end_week !== p.start_week ? `–${p.end_week}` : ""}</span> : null}</div>
              </div>
            ))}
          </div>
        ) : (
          <div className="disabled-panel" data-testid="phase-strip-empty">The phases arrive with the full estimate: calculate from the workspace.</div>
        )}

        {/* 7. the role summary */}
        <div className="eyebrow quiet section">ROLE SUMMARY</div>
        <div className="panel">
          <table className="grid roles" data-testid="role-summary">
            <thead>
              <tr>
                <th>Role</th><th>Platform</th><th>Type</th><th className="r">HC</th><th className="r">Hours</th><th className="r">Active weeks</th>
                <th className="r">Bill rate</th><th className="r">Revenue</th>
                {mv && <><th className="r">Cost rate</th><th className="r">Cost</th><th className="r">Margin</th></>}
              </tr>
            </thead>
            <tbody>
              {fe ? fe.rows.map((r: any) => {
                const active = r.weekly_hours.filter((w: any) => Number(w) > 0).length;
                const margin = mv && Number(r.revenue) > 0 ? (Number(r.revenue) - Number(r.cost)) / Number(r.revenue) : null;
                return (
                  <tr key={r.row_key} data-testid={`role-row-${r.row_key}`}>
                    <td><b>{r.staffing_role}</b>{r.priced_as && r.priced_as !== r.staffing_role && <span className="small muted"> · priced as {r.priced_as}</span>}</td>
                    <td>{r.platform_scope}</td>
                    <td className="small">{r.row_type}</td>
                    <td className="r">{r.headcount}</td>
                    <td className="r" data-testid={`role-hours-${r.row_key}`}>{num(r.hours, 2)}</td>
                    <td className="r">{active}</td>
                    <td className="r">{money0(r.bill_rate)}</td>
                    <td className="r" data-testid={`role-revenue-${r.row_key}`}>{money(r.revenue)}</td>
                    {mv && <>
                      <td className="r">{money0(r.cost_rate)}</td>
                      <td className="r" data-testid={`role-cost-${r.row_key}`}>{money(r.cost)}</td>
                      <td className="r">{margin == null ? "—" : pct(margin)}</td>
                    </>}
                  </tr>
                );
              }) : (
                <tr><td colSpan={mv ? 11 : 8} className="muted">The staffing plan arrives with the full estimate.</td></tr>
              )}
            </tbody>
            {fe && (
              <tfoot>
                <tr data-testid="role-totals">
                  <td colSpan={4}><b>Total</b></td>
                  <td className="r"><b>{num(t.staffed_hours, 2)}</b></td>
                  <td className="r">{d.total_weeks}</td>
                  <td />
                  <td className="r"><b>{money(t.revenue)}</b></td>
                  {mv && <><td /><td className="r"><b>{money(t.cost)}</b></td><td className="r">{pct(t.margin_before_contingency)}</td></>}
                </tr>
              </tfoot>
            )}
          </table>
        </div>

        {/* 8. week by week: phase bands above the columns, the Build columns shaded, the grid scrolls inside its panel */}
        <div className="eyebrow quiet section">WEEK-BY-WEEK ALLOCATION</div>
        {fe ? <WeekGrid fe={fe} /> : (
          <div className="disabled-panel">The allocation grid arrives with the full estimate.</div>
        )}

        {/* 9. the lines, traced into the staffing plan */}
        {run && (
          <>
            <div className="eyebrow quiet section">LINES IN THIS REVISION{fe ? " · TRACED INTO THE FULL ESTIMATE" : ""}</div>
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

            {/* 10. provenance */}
            <p className="small muted" data-testid="run-provenance">
              Run {run.run_id} · rule {run.rule_version}{run.rate_card_version ? ` · rate card ${run.rate_card_version}` : ""} · input hash <code>{run.input_hash}</code> — the same input always
              reproduces this result.{fe?.triggered_by && fe.triggered_by !== "USER" ? ` Recalculated by the publication of ${fe.triggered_by === "RULE_PUBLISH" ? "rules " + fe.rule_version : "rate card " + fe.rate_card_version}.` : ""}
            </p>
          </>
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

function Stat({ k, v, testid, title }: { k: string; v: any; testid?: string; title?: string }) {
  return (
    <div className="stat" title={title}>
      <div className="k">{k}</div>
      <div className="v" data-testid={testid}>{v}</div>
    </div>
  );
}

/** One row per staffing row, one column per week; phase bands above; Build shaded; the panel
 * scrolls, the page does not (document 12 §3 row 8, AC-069). The cell heat is the single
 * sequential hue of the dataviz method, from the styles.css tokens. */
function WeekGrid({ fe }: { fe: any }) {
  const weeks: number[] = Array.from({ length: fe.derived.total_weeks }, (_, i) => i + 1);
  const build = fe.phases.find((p: any) => p.key === "build");
  const max = Math.max(1, ...fe.rows.flatMap((r: any) => r.weekly_hours.map((w: any) => Number(w))));
  const inBuild = (w: number) => !!build && build.weeks > 0 && w >= build.start_week && w <= build.end_week;
  return (
    <div className="panel week-panel" data-testid="week-grid">
      <div className="week-scroll">
        <table className="grid weeks">
          <thead>
            <tr className="bands">
              <th className="sticky" />
              {fe.phases.filter((p: any) => p.weeks > 0).map((p: any) => (
                <th key={p.key} colSpan={p.weeks} className={`band ${p.key}`} data-testid={`band-${p.key}`}>{p.label}</th>
              ))}
              <th className="sticky-r" />
            </tr>
            <tr>
              <th className="sticky">Role · platform</th>
              {weeks.map((w) => <th key={w} className={`r ${inBuild(w) ? "build" : ""}`}>W{w}</th>)}
              <th className="r sticky-r">Hours</th>
            </tr>
          </thead>
          <tbody>
            {fe.rows.map((r: any) => (
              <tr key={r.row_key}>
                <td className="sticky"><b>{r.staffing_role}</b><div className="small muted">{r.platform_scope}</div></td>
                {r.weekly_hours.map((h: any, i: number) => {
                  const v = Number(h);
                  const level = v === 0 ? 0 : Math.min(4, Math.max(1, Math.ceil((v / max) * 4)));
                  return <td key={i} className={`r heat-${level} ${inBuild(i + 1) ? "build" : ""}`} data-testid={`week-cell-${r.row_key}-${i + 1}`}>{v ? num(v, 2) : ""}</td>;
                })}
                <td className="r sticky-r"><b>{num(r.hours, 2)}</b></td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr>
              <td className="sticky"><b>Total</b></td>
              {weeks.map((w) => <td key={w} className={`r ${inBuild(w) ? "build" : ""}`}><b>{num(fe.rows.reduce((s: number, r: any) => s + Number(r.weekly_hours[w - 1] ?? 0), 0), 2)}</b></td>)}
              <td className="r sticky-r"><b>{num(fe.totals.staffed_hours, 2)}</b></td>
            </tr>
          </tfoot>
        </table>
      </div>
    </div>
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

/** Validate and start a new revision: the revision's own lifecycle (version 1, unchanged). */
function RevisionActions({ revisionId, estimateId, revision, onError, onNotice }: any) {
  const nav = useNavigate();
  const [warnings, setWarnings] = useState<any[] | null>(null);
  const [busy, setBusy] = useState(false);
  const run = async (fn: () => Promise<any>) => {
    if (busy) return null;
    setBusy(true);
    onError(null);
    try {
      return await fn();
    } catch (e) {
      onError(e);
      return null;
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <button className="secondary" data-testid="validate" disabled={busy} onClick={() => run(async () => {
        const v = await api.post(`/api/revisions/${revisionId}/validate`);
        setWarnings([...(v.warnings ?? []), ...((v.engine_checks ?? []).map((c: any) => ({ engine: true, ...c })))]);
      })}>
        Validate
      </button>
      <button className="secondary" data-testid="new-revision" disabled={busy} onClick={() => run(async () => {
        await api.post(`/api/estimates/${estimateId}/revisions`);
        nav(`/estimates/${estimateId}`);
      })}>
        New revision
      </button>
      {warnings && (
        <div className="modal-backdrop" onClick={() => setWarnings(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()} data-testid="validation-summary">
            <h2>Validation</h2>
            {warnings.length === 0
              ? <p>Validation passed with no warnings.</p>
              : warnings.map((w: any, i: number) => (
                  w.engine
                    ? <p key={i} className="warn" data-warning={w.code}>{w.code}: {w.text}</p>
                    : <p key={i} className="warn" data-warning={w.warning}>
                        Line {w.line_no} ({w.si_id ?? "custom"}): {WARNING_LABELS[w.warning] ?? w.warning}
                      </p>
                ))}
            <div className="modal-foot">
              <button className="secondary" onClick={() => setWarnings(null)}>Close</button>
            </div>
          </div>
        </div>
      )}
      {revision?.unsaved ? null : null}
    </>
  );
}
