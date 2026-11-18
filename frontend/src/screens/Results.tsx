import { Fragment, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import type { Me } from "../App";
import { ErrorNotice, FactorLabel, Notice, TIER_LABELS, isFixedWithQuantity, startDownload, useLoad } from "../components/common";

/** Results: the full estimate (handoff_v2/docs/12 §3 and §9.3; PLAN.md §52.7, §52.8, §52.16). The
 * headline and the stat cards without contingency until "Include contingency" is ticked (the tick is
 * saved with the estimate); the timeline; the staffing plan, adjustable by hand; how the estimate
 * was produced; the build lanes beside the checks; the hours by platform and by offering; the
 * provenance. A scope that cannot be priced shows no figure, only what must be completed. Every
 * stored figure is the run's; while a cell of the plan is being changed the hours and the revenue
 * are worked here from the rows' own bill rates and the margins and cost come from the server.
 * What an estimator may not see (cost, cost rates) never arrives (TRD-V2-SEC-002). */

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
  // the figures of the staffing plan while a cell is being changed and is not yet saved
  const [live, setLive] = useState<Live | null>(null);
  const [ticking, setTicking] = useState<boolean | null>(null);       // the tick as just pressed, until the save answers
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
  const editable = ["DRAFT", "CALCULATED"].includes(revision.status);
  const withdrawn = !fe ? revision.full_estimate_withdrawn : null;
  const failing = (revision.gates ?? []).filter((g: any) => !g.ok);
  // an estimate that cannot be priced shows no figure at all: only what must be completed (document 12 §9.3)
  const toComplete = !fe && (withdrawn?.code === "GATES_FAILED" || failing.length > 0);
  const hideFigures = !fe && (toComplete || !!withdrawn);
  const platforms = hideFigures ? [] : Object.entries(run?.hours_by_platform ?? {});
  const t = fe?.totals;
  const d = fe?.derived;
  const ex = fe?.explanations ?? {};
  const ticked = !!revision.include_contingency;
  const adjusted = fe?.adjustments ?? null;
  const ruleTotals = adjusted?.rule_totals;
  // what the cards show: the stored run's figures, or the plan as it is being changed
  const staffed = live ? live.staffed_hours : t?.staffed_hours;
  const revenue = live ? live.revenue : t?.revenue;
  const contingency = live ? live.revenue * Number(t.contingency_pct) : t?.contingency;
  const price = live ? live.revenue * (1 + Number(t.contingency_pct)) : t?.revenue_with_contingency;
  const marginOf = (totals: any) => (ticked ? totals?.margin : totals?.margin_before_contingency);
  const margin = live ? (live.totals ? marginOf(live.totals) : undefined) : marginOf(t);
  const cost = live ? live.totals?.cost : t?.cost;
  const pending = (v: any, fmt: (x: any) => string) => (v === undefined ? "…" : fmt(v));

  const setTick = async (on: boolean) => {
    setError(null);
    setTicking(on);
    try {
      await api.put(`/api/revisions/${revisionId}/settings`, { include_contingency: on });
      await reloadRevision();
    } catch (e) {
      setError(e);
    } finally {
      setTicking(null);
    }
  };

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
          {SECTIONS.filter(([id]) => (fe || ["overview"].includes(id) || (run && !hideFigures && ["platforms", "offerings"].includes(id)))).map(([id, label]) => (
            <a key={id} href={`#${id}`} onClick={(e) => { e.preventDefault(); jumpTo(id); }} data-testid={`nav-${id}`}>{label}</a>
          ))}
        </nav>

        {/* overview: the headline led by the figures, the contingency tick, the derived values, the notices, the stat cards */}
        <section id="overview" className="fe-section">
          <SectionTitle id="overview" label={fe && ticked ? "FULL ESTIMATE WITH CONTINGENCY" : "FULL ESTIMATE"} />
          <div className="headline" data-testid="fe-headline" aria-live="polite">
            {toComplete ? "Full estimate: Not produced yet"
              : headlineFor(fe, hideFigures ? null : run, platforms, revision.lines.length, fe ? (ticked ? price : revenue) : null)}
          </div>
          {fe ? (
            <p className="recap" data-testid="fe-derived">
              <span title={ex.size} data-testid="fe-size">Size <b>{d.size}</b></span> · <span title={ex.role_tier} data-testid="fe-tier">Role tier <b>{TIER_LABELS[d.role_tier] ?? d.role_tier}</b></span> ·{" "}
              <span title={ex.builders} data-testid="fe-builders"><b>{d.builders}</b> {d.builders === 1 ? "builder" : "builders"}, {d.sprints} {d.sprints === 1 ? "sprint" : "sprints"}</span> ·{" "}
              <span title={ex.total_weeks}>Build <b>{d.build_weeks}</b> {d.build_weeks === 1 ? "week" : "weeks"}</span>
              {" · "}staffed at <b>{num(Number(staffed) / Math.max(1, Number(t.scope_hours)), 2)}×</b> the scope
            </p>
          ) : toComplete ? (
            <GateList gates={withdrawn?.gates ?? revision.gates ?? []} text={withdrawn?.text}
                      onOpen={() => nav(`/estimates/${estimateId}`)} />
          ) : withdrawn ? (
            <div className="notice" data-testid="fe-withdrawn">{withdrawn.text}</div>
          ) : (
            <p className="recap">
              {run
                ? "This run resolved hours only (version 1). Calculate again from the workspace for the full estimate."
                : "Run Calculate in the workspace; the result records its rule set, its rate card and an input hash so the same input always reproduces it."}
            </p>
          )}

          {fe && (
            <div className="panel cont-panel" data-testid="contingency-panel">
              <label className="check" htmlFor="include-contingency">
                <input type="checkbox" id="include-contingency" data-testid="include-contingency" checked={ticking ?? ticked}
                       disabled={!editable} onChange={(e) => { void setTick(e.target.checked); }} />
                Include contingency
              </label>
              <span className="eyebrow quiet">RISK LEVEL · SETS CONTINGENCY</span>
              <span data-testid="fe-risk"><b>{fe.settings.risk}</b> · {pct(t.contingency_pct)}</span>
              <span className="small muted" data-testid="cont-note" aria-live="polite">
                {ticked ? `Adds ${money(contingency)} to the revenue.` : `Ticking adds ${money(contingency)}.`}
              </span>
              <span className="eyebrow quiet">DEVELOPMENT TEAM LOCATION</span>
              <span data-testid="fe-location"><b>{fe.settings.location}</b></span>
            </div>
          )}

          {stale && fe && (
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

          {/* the stat cards: without contingency until the box is ticked */}
          {run && !hideFigures && (
            <div className="stat-cards" data-testid="fe-stats" aria-live="polite">
              <Stat k="SCOPE HOURS" v={run.scope_hours} testid="scope-hours" />
              {fe && <>
                <Stat k="BUILD HOURS" v={num(t.build_hours, 2)} testid="fe-stat-build_hours" title={ex.size} />
                <Stat k="WEEKS" v={d.total_weeks} testid="fe-stat-total_weeks" title={ex.total_weeks} />
                <Stat k="STAFFED HOURS" v={num(staffed, 2)} testid="fe-stat-staffed_hours"
                      n={ruleTotals && Number(ruleTotals.staffed_hours) !== Number(staffed) ? `rules: ${num(ruleTotals.staffed_hours, 2)}` : undefined} noteClass="delta" />
                <Stat k="REVENUE" v={money(revenue)} testid="fe-stat-revenue"
                      n={ruleTotals && Number(ruleTotals.revenue) !== Number(revenue) ? `rules: ${money(ruleTotals.revenue)}` : "without contingency"}
                      noteClass={ruleTotals && Number(ruleTotals.revenue) !== Number(revenue) ? "delta" : undefined} />
                {ticked && <>
                  <Stat k={`CONTINGENCY · ${pct(t.contingency_pct)}`} v={money(contingency)} testid="fe-stat-contingency" title={ex.contingency} n={`${fe.settings.risk} risk`} cont />
                  <Stat k="REVENUE WITH CONTINGENCY" v={money(price)} testid="fe-stat-revenue_with_contingency" cont />
                </>}
                {mv && <Stat k="COST" v={pending(cost, money)} testid="fe-stat-cost" n="margin viewers only" />}
                <Stat k="MARGIN" v={pending(margin, pct)} testid="fe-stat-margin" n={ticked ? "with contingency" : "without contingency"} cont={ticked} />
              </>}
            </div>
          )}
        </section>

        {/* the timeline: the phases to scale across the total weeks, the Build phase named by its sprints */}
        {fe && (
          <section id="timeline" className="fe-section">
            <SectionTitle id="timeline" label={`TIMELINE · ${d.total_weeks} WEEKS`} />
            <Timeline fe={fe} />
          </section>
        )}

        {/* the staffing plan: hours per week by role, adjustable by hand */}
        {fe && (
          <section id="staffing" className="fe-section">
            <StaffingPlan fe={fe} mv={mv} revisionId={revisionId!} canAdjust={editable} cells={revision.staffing_adjustments ?? []}
                          onLive={setLive} onSaved={reloadRevision} onError={setError} />
          </section>
        )}

        {/* how the estimate was produced, then the build lanes beside the checks */}
        {fe && <Description fe={fe} />}
        {fe && <LanesAndChecks fe={fe} revision={revision} />}

        {/* the version 1 hours, unchanged, with the staffed and revenue columns on a toggle */}
        {run && !hideFigures && (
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

            {/* provenance */}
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

const SECTIONS: Array<[string, string]> = [
  ["overview", "Overview"], ["timeline", "Timeline"], ["staffing", "Staffing plan"], ["description", "How it was produced"],
  ["checks", "Lanes and checks"], ["platforms", "Hours by platform"], ["offerings", "Hours by offering"],
];

/** The plan's figures while a cell is being changed: hours and revenue worked in the browser from the
 * rows' own bill rates; the margins and the cost from the preview route once it answers. */
type Live = { staffed_hours: number; revenue: number; totals: any | null };

/** The gates of a scope that cannot be priced yet: each OK or Fix, with what to complete. */
function GateList({ gates, text, onOpen }: { gates: any[]; text?: string; onOpen: () => void }) {
  return (
    <div className="panel" data-testid="gate-list">
      <p className="stopbar">{text ?? "This estimate has no timeline, staffing plan or price until the points listed are completed."}</p>
      <ul className="checks">
        {gates.map((g: any) => (
          <li key={g.id} data-testid={`gate-${g.id}`}>
            <span className={`okbadge ${g.ok ? "ok" : "fix"}`}>{g.ok ? "OK" : "Fix"}</span>
            <span>
              {g.text}
              {!g.ok && g.problems.map((p: any) => <span key={p.code} className="small"> {p.text}</span>)}
              {!g.ok && <> <button className="linklike" onClick={onOpen} data-testid={`gate-open-${g.id}`}>Open in workspace</button></>}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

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
/** The headline: one short line that leads with the figures (PLAN.md §51) — the price and the
 * weeks, then the platform carrying the scope; the stat cards and the recap carry the rest. */
function headlineFor(fe: any, run: any, platforms: Array<[string, any]>, lineCount: number, price: any): string {
  const ranked = [...platforms].map(([p, h]) => [p, Number(h)] as [string, number]).sort((a, b) => b[1] - a[1]);
  const n = ranked.length;
  const lead = ranked[0];
  if (!run) return lineCount ? `${lineCount} ${lineCount === 1 ? "line" : "lines"} scoped, ready to calculate` : "Nothing scoped yet";
  const scopeHours = Number(run.scope_hours);
  if (!fe) return `${num(scopeHours)} scope hours${n > 1 ? ` across ${n} platforms` : n === 1 ? ` on ${lead[0]}` : ""}, not yet priced`;
  const d = fe.derived;
  const head = `${money(price)} over ${d.total_weeks} ${d.total_weeks === 1 ? "week" : "weeks"}`;
  if (n === 0) return head;
  if (n === 1) return `${head} on ${lead[0]}`;
  return `${head}, ${scopeHours > 0 && lead[1] / scopeHours >= 0.6 ? "mostly" : "led by"} ${lead[0]}`;
}

function Stat({ k, v, testid, title, n, noteClass, cont }: { k: string; v: any; testid?: string; title?: string; n?: string; noteClass?: string; cont?: boolean }) {
  return (
    <div className={`stat${cont ? " cont" : ""}`} title={title}>
      <div className="k">{k}</div>
      <div className="v" data-testid={testid}>{v}</div>
      <div className={`n ${noteClass ?? ""}`} data-testid={testid ? `${testid}-note` : undefined}>{n ?? ""}</div>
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

/** A row's label: where two build rows carry one role and platform (the Offshore map sends both
 * lanes to one role), the label gains the lane kind. */
function rowLabels(rows: any[]): Record<string, string> {
  const laneOf = (r: any) => (r.row_key.startsWith("lane:") ? r.row_key.split("|").slice(0, 2).join("|") : null);
  const place = (r: any) => `${r.staffing_role}|${String(r.platform_scope).replace(" (additional)", "")}`;
  const lanes: Record<string, Set<string>> = {};
  for (const r of rows) {
    const lane = laneOf(r);
    if (lane) (lanes[place(r)] ??= new Set()).add(lane);
  }
  const out: Record<string, string> = {};
  for (const r of rows) {
    const kind = laneOf(r) ? r.row_key.split("|")[1] : null;
    const twice = (lanes[place(r)]?.size ?? 0) > 1;
    out[r.row_key] = twice && kind ? `${r.staffing_role}, ${kind === "developer" ? "development" : "configuration"}` : r.staffing_role;
  }
  return out;
}

/** The staffing plan (PLAN.md §52.16; document 12 §9.3): Role, Platform, HC, one column a week under
 * its phase or sprint, Total, the rates and revenue (and, for ADMIN and MARGIN_VIEWER, cost). The
 * owner of an editable revision can adjust it by hand: a role opens the row editor (N hours a week
 * for the whole row, a phase, a sprint, every build week, every week after build or a run of weeks;
 * Back to the rules), and a cell takes one week. As a figure changes the row total, its revenue, the
 * week's total and the estimate's hours and revenue are worked here from the rows' own bill rates;
 * the margins and the cost come from the preview route. A change is saved when the cell is left or
 * Apply is pressed. An adjusted cell is marked and shows what the rules gave. The table scrolls
 * inside its panel, never the page (AC-069). */
function StaffingPlan({ fe, mv, revisionId, canAdjust, cells, onLive, onSaved, onError }:
                      { fe: any; mv: boolean; revisionId: string; canAdjust: boolean; cells: any[];
                        onLive: (live: Live | null) => void; onSaved: () => Promise<void>; onError: (e: any) => void }) {
  const [showMoney, setShowMoney] = useState(true);
  const [copied, setCopied] = useState<string | null>(null);
  const [typed, setTyped] = useState<Record<string, string>>({});
  const [preview, setPreview] = useState<any>(null);
  const [sel, setSel] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const table = useRef<HTMLTableElement>(null);
  const t = fe.totals;
  const total = fe.derived.total_weeks;
  const weeks: number[] = Array.from({ length: total }, (_, i) => i + 1);
  const groups = weekGroups(fe);
  const groupOf: Record<number, WeekGroup> = {};
  const starts = new Set<number>();
  for (const g of groups) {
    starts.add(g.start);
    for (let w = g.start; w <= g.end; w++) groupOf[w] = g;
  }
  const wk = (w: number) => `w${starts.has(w) ? " sep" : ""}`;
  const moneyCols = showMoney ? (mv ? 4 : 2) : 0;

  // the rows: those of the plan, then any row adjusted to nothing in every week (it has left the plan
  // and stays here, at zero, so it can be brought back)
  const ruleRows = fe.adjustments?.rows ?? {};
  const rows: any[] = [
    ...fe.rows.map((r: any) => ({ ...r, rule: ruleRows[r.row_key]?.rule?.weekly_hours ?? r.weekly_hours })),
    ...Object.entries(ruleRows).filter(([key]) => !fe.rows.some((r: any) => r.row_key === key)).map(([key, a]: [string, any]) => ({
      row_key: key, staffing_role: a.staffing_role, platform_scope: a.platform_scope, headcount: 1, row_type: "Adjusted to nothing",
      weekly_hours: weeks.map(() => 0), rule: a.rule.weekly_hours,
      bill_rate: Number(a.rule.hours) ? Number(a.rule.revenue) / Number(a.rule.hours) : 0,
      cost_rate: a.rule.cost != null && Number(a.rule.hours) ? Number(a.rule.cost) / Number(a.rule.hours) : undefined,
    })),
  ];
  const labels = rowLabels(rows);
  const valueOf = (r: any, w: number) => {
    const text = typed[`${r.row_key}:${w}`];
    return text === undefined ? Number(r.weekly_hours[w - 1] ?? 0) : Math.max(0, Number(text) || 0);
  };
  const rowHours = (r: any) => weeks.reduce((s, w) => s + valueOf(r, w), 0);
  const hoursByWeek = weeks.map((w) => rows.reduce((s, r) => s + valueOf(r, w), 0));
  const dirty = Object.keys(typed).length > 0;
  const staffedNow = rows.reduce((s, r) => s + rowHours(r), 0);
  const revenueNow = rows.reduce((s, r) => s + rowHours(r) * Number(r.bill_rate ?? 0), 0);
  const costNow = dirty ? preview?.totals?.cost : t.cost;
  const adjustedKeys = Object.keys(ruleRows);

  // the cards follow the plan as it is being changed
  useEffect(() => {
    onLive(dirty ? { staffed_hours: staffedNow, revenue: revenueNow, totals: preview?.totals ?? null } : null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dirty, staffedNow, revenueNow, preview]);

  // the margins and the cost of the plan as typed: from the server, a moment after the last keystroke
  useEffect(() => {
    if (!dirty) { setPreview(null); return; }
    let live = true;
    const timer = window.setTimeout(() => {
      const adjustments = Object.entries(typed).map(([key, text]) => {
        const at = key.lastIndexOf(":");
        return { row_key: key.slice(0, at), week_no: Number(key.slice(at + 1)), hours: Math.max(0, Number(text) || 0) };
      });
      api.post(`/api/revisions/${revisionId}/staffing-adjustments/preview`, { adjustments })
        .then((r) => { if (live) setPreview(r); })
        .catch((e) => { if (live) onError(e); });
    }, 350);
    return () => { live = false; window.clearTimeout(timer); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [JSON.stringify(typed)]);

  // the role column's width places the sticky Platform column; the trailing figures stick to the right
  useLayoutEffect(() => {
    const el = table.current;
    if (!el) return;
    const role = el.querySelector("td.role") as HTMLElement | null;
    if (role) el.style.setProperty("--c1w", `${role.getBoundingClientRect().width}px`);
    const n = 1 + moneyCols;
    el.querySelectorAll("tr:not(.wk)").forEach((tr) => {
      const tds = Array.from(tr.children).slice(-n) as HTMLElement[];
      let right = 0;
      for (let i = tds.length - 1; i >= 0; i--) {
        tds[i].classList.add("sr");
        tds[i].style.right = `${right}px`;
        right += tds[i].getBoundingClientRect().width;
      }
    });
  });

  const write = async (call: () => Promise<any>, clear?: string[]) => {
    onError(null);
    setBusy(true);
    try {
      await call();
      await onSaved();
      setTyped((prev) => {
        if (!clear) return {};
        const next = { ...prev };
        for (const key of clear) delete next[key];
        return next;
      });
    } catch (e) {
      onError(e);
      if (clear) setTyped((prev) => { const next = { ...prev }; for (const key of clear) delete next[key]; return next; });
    } finally {
      setBusy(false);
    }
  };
  const base = `/api/revisions/${revisionId}/staffing-adjustments`;
  const saveCell = (r: any, w: number) => {
    const key = `${r.row_key}:${w}`;
    if (typed[key] === undefined) return;
    const hours = Math.max(0, Number(typed[key]) || 0);
    if (hours === Number(r.weekly_hours[w - 1] ?? 0)) {
      setTyped((prev) => { const next = { ...prev }; delete next[key]; return next; });
      return;
    }
    void write(() => api.put(base, { row_key: r.row_key, hours, scope: "week", week_no: w }), [key]);
  };

  const copy = async () => {
    const head = ["Role", "Platform", "HC", ...weeks.map((w) => `${groupOf[w]?.label ?? ""} wk${w}`), "Total",
                  ...(showMoney ? ["Bill rate", "Revenue", ...(mv ? ["Cost rate", "Cost"] : [])] : [])];
    const lines = [head.join("\t")];
    for (const r of rows) {
      const h = rowHours(r);
      lines.push([labels[r.row_key], r.platform_scope, r.headcount || "", ...weeks.map((w) => valueOf(r, w) || ""), h,
                  ...(showMoney ? [Number(r.bill_rate), h * Number(r.bill_rate), ...(mv ? [Number(r.cost_rate), h * Number(r.cost_rate)] : [])] : [])].join("\t"));
    }
    lines.push(["Total hours", "", "", ...hoursByWeek, staffedNow, ...(showMoney ? ["", revenueNow, ...(mv ? ["", Number(t.cost)] : [])] : [])].join("\t"));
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

  const selected = rows.find((r) => r.row_key === sel) ?? null;
  const difference = fe.adjustments?.difference;
  const plus = (v: number, fmt: (x: any) => string) => `${v >= 0 ? "+" : "−"}${fmt(Math.abs(v))}`;

  return (
    <section className="staffing-plan" data-testid="week-grid">
      <h3><a href="#staffing" className="section-link" onClick={(e) => { e.preventDefault(); jumpTo("staffing"); }} data-testid="section-staffing">Staffing plan</a> <span className="sub">Hours per week by role</span>
        <label className="toggle"><input type="checkbox" checked={showMoney} onChange={(e) => setShowMoney(e.target.checked)} data-testid="plan-money-toggle" />
          {mv ? " Show rates, revenue and cost" : " Show rates and revenue"}</label>
        <button className="secondary compact" onClick={copy} data-testid="plan-copy">Copy as table</button>
        {adjustedKeys.length > 0 && canAdjust && (
          <button className="secondary compact" data-testid="clear-adjustments" disabled={busy} onClick={() => { void write(() => api.del(base)); }}>Clear all adjustments</button>
        )}
        {copied && <span className="small muted" role="status">{copied}</span>}
      </h3>
      {canAdjust && (
        <p className="note">Click a role to set its whole row, a phase or a run of weeks. Type in any cell to change one week. No reason is asked for.</p>
      )}
      {adjustedKeys.length > 0 && (
        <div className="adj-banner" data-testid="adjust-banner" role="status">
          <b>{adjustedKeys.length} {adjustedKeys.length === 1 ? "role" : "roles"} adjusted:</b>{" "}
          {adjustedKeys.map((key) => labels[key] ?? ruleRows[key].staffing_role).join(", ")}.
          {difference && <> Against the rules: {plus(Number(difference.staffed_hours), (x) => num(x, 2))} hours · {plus(Number(difference.revenue), money)} revenue.</>}
        </div>
      )}
      {selected && canAdjust && (
        <RowEditor key={selected.row_key} row={selected} label={labels[selected.row_key]} groups={groups} phases={fe.phases} total={total} busy={busy}
                   onClose={() => setSel(null)}
                   onApply={(body: any) => { void write(() => api.put(base, { row_key: selected.row_key, ...body })); }}
                   onReset={() => { void write(() => api.del(`${base}?row_key=${encodeURIComponent(selected.row_key)}`)); }} />
      )}
      <div className="week-scroll matrix-wrap">
        <table className={`mx${canAdjust ? " adjustable" : ""}`} ref={table} data-testid="role-summary">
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
            {rows.map((r: any) => {
              const h = rowHours(r);
              return (
                <tr key={r.row_key} data-testid={`role-row-${r.row_key}`} className={sel === r.row_key ? "sel" : ""}>
                  <td className="role sticky" title={`${r.row_type}${r.priced_as && r.priced_as !== r.staffing_role ? ` · priced as ${r.priced_as}` : ""}`}>
                    {canAdjust
                      ? <button className="rolebtn" type="button" data-testid={`role-edit-${r.row_key}`} aria-expanded={sel === r.row_key}
                                title="Set this role's hours" onClick={() => setSel(sel === r.row_key ? null : r.row_key)}>{labels[r.row_key]}</button>
                      : labels[r.row_key]}
                  </td>
                  <td className="plat sticky2">{r.platform_scope}</td>
                  <td className="hc">{r.headcount || ""}</td>
                  {weeks.map((w) => {
                    const v = valueOf(r, w);
                    const rule = Number(r.rule[w - 1] ?? 0);
                    const adj = v !== rule;
                    return (
                      <td key={w} className={`${wk(w)}${adj ? " adj" : v ? " on" : ""}`} data-testid={`week-cell-${r.row_key}-${w}`}>
                        {canAdjust ? (
                          <input type="number" min={0} step={5} inputMode="decimal" aria-label={`${labels[r.row_key]}, week ${w}`}
                                 data-testid={`cell-input-${r.row_key}-${w}`}
                                 value={typed[`${r.row_key}:${w}`] ?? (v || adj ? String(v) : "")}
                                 onChange={(e) => setTyped({ ...typed, [`${r.row_key}:${w}`]: e.target.value })}
                                 onBlur={() => saveCell(r, w)}
                                 onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }} />
                        ) : (v ? num(v, 2) : "")}
                        {adj && <small data-testid={`rule-figure-${r.row_key}-${w}`} title="What the rules gave">{num(rule, 2)}</small>}
                      </td>
                    );
                  })}
                  <td className="tot" data-testid={`role-hours-${r.row_key}`}>{num(h, 2)}</td>
                  {showMoney && <>
                    <td className="num" title={r.priced_as && r.priced_as !== r.staffing_role ? `priced as ${r.priced_as}` : undefined}>{money0(r.bill_rate)}</td>
                    <td className="num" data-testid={`role-revenue-${r.row_key}`}>{money(h * Number(r.bill_rate ?? 0))}</td>
                  </>}
                  {showMoney && mv && <>
                    <td className="num">{r.cost_rate == null ? "—" : money0(r.cost_rate)}</td>
                    <td className="num" data-testid={`role-cost-${r.row_key}`}>{r.cost_rate == null ? "—" : money(h * Number(r.cost_rate))}</td>
                  </>}
                </tr>
              );
            })}
          </tbody>
          <tfoot aria-live="polite">
            <tr data-testid="role-totals">
              <td className="lbl sticky">Total hours</td><td className="sticky2" /><td />
              {hoursByWeek.map((v, i) => <td key={i} className={wk(i + 1)} data-testid={`week-total-${i + 1}`}>{num(v, 2)}</td>)}
              <td className="tot" data-testid="plan-total-hours">{num(staffedNow, 2)}</td>
              {showMoney && <><td /><td className="num" data-testid="plan-total-revenue">{money(revenueNow)}</td></>}
              {showMoney && mv && <><td /><td className="num" data-testid="plan-total-cost">{costNow === undefined ? "…" : money(costNow)}</td></>}
            </tr>
          </tfoot>
        </table>
      </div>
    </section>
  );
}

/** The row editor: one entry sets every chosen week. Apply saves it; Back to the rules clears the row. */
function RowEditor({ row, label, groups, phases, total, busy, onClose, onApply, onReset }: any) {
  const levels: number[] = Array.from(new Set<number>((row.rule as any[]).map(Number).filter((v) => v > 0)));
  const [hours, setHours] = useState<string>(String(levels[0] ?? 0));
  const [scope, setScope] = useState<string>("row");
  const [from, setFrom] = useState<string>("1");
  const [to, setTo] = useState<string>(String(total));
  const hasBuild = phases.some((p: any) => p.key === "build" && p.weeks > 0);
  const apply = () => {
    const h = Math.max(0, Number(hours) || 0);
    if (scope === "row") return onApply({ hours: h, scope: "row" });
    if (scope === "build") return onApply({ hours: h, scope: "phase", phase: "build" });
    if (scope === "after") return onApply({ hours: h, scope: "phase", phase: "after_build" });
    if (scope === "range") {
      const a = Math.min(total, Math.max(1, Number(from) || 1));
      const b = Math.min(total, Math.max(a, Number(to) || a));
      return onApply({ hours: h, scope: "weeks", from_week: a, to_week: b });
    }
    const g = groups[Number(scope.slice(1))];
    return onApply({ hours: h, scope: "weeks", from_week: g.start, to_week: g.end });
  };
  return (
    <div className="row-editor" data-testid="row-editor" role="group" aria-label={`Set the hours of ${label}`}>
      <div className="re-head">
        <div><b>{label}</b> <span className="small muted">· the rules gave {levels.length ? levels.map((v) => num(v, 2)).join(" then ") : "0"} hours a week</span></div>
        <button className="secondary compact" type="button" onClick={onClose} data-testid="row-editor-close">Close</button>
      </div>
      <div className="re-row">
        <label className="eyebrow quiet" htmlFor="re-hours">SET TO</label>
        <input id="re-hours" type="number" min={0} step={5} value={hours} onChange={(e) => setHours(e.target.value)} data-testid="row-editor-hours" />
        <span className="small muted">hours a week for</span>
        <select aria-label="Which weeks" value={scope} onChange={(e) => setScope(e.target.value)} data-testid="row-editor-scope">
          <option value="row">the whole row</option>
          {groups.map((g: any, i: number) => <option key={i} value={`g${i}`}>{g.label}</option>)}
          {hasBuild && <option value="build">every build week</option>}
          {hasBuild && <option value="after">every week after build</option>}
          <option value="range">weeks … to …</option>
        </select>
        {scope === "range" && (
          <span className="re-range">
            <input type="number" min={1} max={total} value={from} onChange={(e) => setFrom(e.target.value)} aria-label="From week" data-testid="row-editor-from" />
            <span className="small muted">to</span>
            <input type="number" min={1} max={total} value={to} onChange={(e) => setTo(e.target.value)} aria-label="To week" data-testid="row-editor-to" />
          </span>
        )}
        <button className="primary compact" type="button" disabled={busy} onClick={apply} data-testid="row-editor-apply">Apply</button>
        <button className="secondary compact" type="button" disabled={busy} onClick={onReset} data-testid="row-editor-reset">Back to the rules</button>
      </div>
      <div className="small muted">One entry changes every chosen week. The whole row is every week the rules staff this role. No reason is asked for.</div>
    </div>
  );
}

const DESCRIPTION_GROUPS = ["Scope and size", "Timeline", "Roles", "Price"];

/** How this estimate was produced (PLAN.md §52.8): the entries the application wrote from the run's
 * fact record, grouped, each with its sentences, what was adjusted by hand, and the working behind it. */
function Description({ fe }: { fe: any }) {
  const entries: any[] = fe.description ?? [];
  if (!entries.length) return null;
  return (
    <section id="description" className="fe-section" data-testid="description">
      <SectionTitle id="description" label="HOW THIS ESTIMATE WAS PRODUCED" />
      <div className="panel">
        <p className="small muted">What the rules produced and why. Open an entry for the inputs, the rule and what would change the result.</p>
        {DESCRIPTION_GROUPS.filter((g) => entries.some((e) => e.group === g)).map((g) => (
          <div key={g} className="desc-group" data-testid={`desc-group-${g.toLowerCase().replace(/ /g, "-")}`}>
            <h4 className="eyebrow quiet">{g.toUpperCase()}</h4>
            {entries.filter((e) => e.group === g).map((e) => (
              <details className="entry" key={e.key} data-testid={`desc-${e.key}`}>
                <summary>
                  <div className="k">{e.title}<span>{e.value}</span></div>
                  <div>{e.text}{(e.notes ?? []).map((n: string) => <span key={n}> <span className="adjnote">{n}</span></span>)}</div>
                  <div className="more">The working</div>
                </summary>
                <dl className="work">
                  {e.working.map(([label, text]: [string, string]) => <Fragment key={label}><dt>{label}</dt><dd>{text}</dd></Fragment>)}
                </dl>
              </details>
            ))}
          </div>
        ))}
      </div>
    </section>
  );
}

/** The build lanes beside the checks (PLAN.md §52.8.2): every check is always listed, OK or Check,
 * with one sentence. What the rules or an adjustment reported arrives in the payload's `checks`. */
function LanesAndChecks({ fe, revision }: { fe: any; revision: any }) {
  const raised: Record<string, any> = Object.fromEntries((fe.checks ?? []).map((c: any) => [c.code, c]));
  const t = fe.totals;
  const sum = (key: string) => (fe.lines ?? []).reduce((s: number, l: any) => s + Number(l[key] ?? 0), 0);
  const near = (a: number, b: number) => Math.abs(a - b) < 0.005;
  const noReason = Number(revision.adjusted_without_reason ?? 0);
  const fixedQty = (revision.lines ?? []).filter((l: any) => isFixedWithQuantity(l.snap_estimating_factor, l.quantity)).length;
  const above = raised.RATIO_CAPPED ?? raised.ADJUSTED_ABOVE_WEEKLY_MAXIMUM;
  const hasAssessment = fe.rows.some((r: any) => r.row_key === "daa");
  const current = !revision.rules_outdated && !revision.rate_card_outdated;
  const list: Array<[string, boolean, string]> = [
    ["LANE_SHORTFALL", !raised.LANE_SHORTFALL, raised.LANE_SHORTFALL?.text ?? "Every lane's scoped hours are covered."],
    ["SCOPED_TRUNCATED", !raised.SCOPED_TRUNCATED, raised.SCOPED_TRUNCATED?.text ?? (hasAssessment ? "The Data Architect assessment fits inside the project." : "No Data Architect assessment hours in scope.")],
    ["RATIO_CAPPED", !above, [raised.RATIO_CAPPED?.text, raised.ADJUSTED_ABOVE_WEEKLY_MAXIMUM?.text].filter(Boolean).join(" ") || "No role exceeds the weekly maximum."],
    ["NO_REASON", noReason === 0, noReason ? `${noReason} adjusted library ${noReason === 1 ? "line has" : "lines have"} no reason given.` : "Every adjusted library line has a reason, or none is adjusted."],
    ["FIXED_WITH_QUANTITY", fixedQty === 0, fixedQty ? `${fixedQty} fixed-estimate ${fixedQty === 1 ? "line has" : "lines have"} a quantity above 1.` : "No fixed-estimate line has a quantity above 1."],
    ["MISSING_RATE", !raised.MISSING_RATE, raised.MISSING_RATE?.text ?? "Every staffed role has a bill rate."],
    ["MULESOFT_CONSULTANT", !raised.MULESOFT_CONSULTANT, raised.MULESOFT_CONSULTANT?.text ?? "No MuleSoft Consultant hours left without a Data Architect."],
    ["SIZE", true, `Size is ${fe.derived.size}, derived from ${num(t.build_hours, 2)} build hours.`],
    ["TOTALS", near(sum("staffed_hours"), Number(t.staffed_hours)) && near(sum("revenue"), Number(t.revenue)), "Line totals equal the estimate totals."],
    ["VERSIONS", current, current ? "Calculated on the active rule set and rate card." : "Calculated on a rule set or rate card that is no longer in force."],
    ["STAFFING_ADJUSTED", !raised.STAFFING_ADJUSTED, raised.STAFFING_ADJUSTED?.text ?? "The staffing plan is as the rules produced it."],
  ];
  const listed = new Set(["LANE_SHORTFALL", "SCOPED_TRUNCATED", "RATIO_CAPPED", "ADJUSTED_ABOVE_WEEKLY_MAXIMUM", "MISSING_RATE", "MULESOFT_CONSULTANT", "STAFFING_ADJUSTED"]);
  for (const c of fe.checks ?? []) if (!listed.has(c.code)) list.push([c.code, false, c.text]);
  const rate = (people: any, hours: any, weeksOf: any) => (Number(people) && Number(hours) ? `${num(people)} × ${num(hours, 2)} h${weeksOf ? `, ${num(weeksOf)} wk` : ""}` : "–");
  return (
    <section id="checks" className="fe-section two-panels">
      <div className="panel" data-testid="build-lanes">
        <h3>Build lanes</h3>
        <p className="small muted">How each platform and role was staffed during the build.</p>
        <div className="week-scroll">
          <table className="grid">
            <thead><tr><th>Platform</th><th>Role</th><th className="r">Scoped</th><th className="r">Full-time</th><th className="r">Additional</th><th className="r">After build</th><th className="r">Staffed</th><th className="r">Variance</th></tr></thead>
            <tbody>
              {(fe.lanes ?? []).map((l: any) => {
                const tail = Number(l.full_time) * Number(l.ft_tail) + Number(l.pt_tail);
                return (
                  <tr key={`${l.platform}|${l.kind}`} data-testid={`lane-${l.platform}|${l.kind}`}>
                    <td>{l.platform}</td><td>{l.resource}</td>
                    <td className="r">{num(l.hours, 2)}</td>
                    <td className="r">{rate(l.full_time, l.full_time_rate, fe.derived.build_weeks)}</td>
                    <td className="r">{Number(l.part_time_rate) ? `${num(l.part_time_rate, 2)} h, ${num(l.part_time_weeks)} wk` : "–"}</td>
                    <td className="r">{tail ? `${num(tail, 2)} h/wk` : "–"}</td>
                    <td className="r">{num(l.allocated, 2)}</td>
                    <td className="r">{num(l.variance, 2)}</td>
                  </tr>
                );
              })}
              {!(fe.lanes ?? []).length && <tr><td colSpan={8} className="muted">No build lane: the scope has no Developer or Consultant hours.</td></tr>}
            </tbody>
          </table>
        </div>
      </div>
      <div className="panel" data-testid="fe-checks">
        <h3>Checks</h3>
        <ul className="checks">
          {list.map(([code, ok, text]) => (
            <li key={code} data-testid={`fe-check-${code}`} data-ok={ok ? "yes" : "no"}>
              <span className={`okbadge ${ok ? "ok" : "chk"}`}>{ok ? "OK" : "Check"}</span><span>{text}</span>
            </li>
          ))}
        </ul>
      </div>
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
    ...(revision.include_contingency
      ? [["revenue_with_contingency", "Revenue with contingency", money], ["margin", "Margin with contingency", pct]]
      : [["revenue", "Revenue", money], ["margin_before_contingency", "Margin", pct]]) as Array<[string, string, (x: any) => string]>,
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
                  <td className={`r ${Number(deltaAt(key)) > 0 ? "up" : Number(deltaAt(key)) < 0 ? "down" : ""}`} data-testid={`try-delta-${key}`}>{out ? signed(deltaAt(key), key.startsWith("margin") ? pct : fmt) : "…"}</td>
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
