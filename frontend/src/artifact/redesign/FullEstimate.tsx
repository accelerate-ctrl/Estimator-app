import { useMemo, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api } from "../../api";
import type { Me } from "../../App";
import { TIER_LABELS, startDownload, useLoad } from "../../components/common";
import { GateList, LanesAndChecks, RevisionActions, StaffingPlan, TryChanges, money, num, pct, type Live } from "../../screens/Results";
import { canPassFiles, usd0 } from "./shared";
import TimelineBar, { timelineOf } from "./TimelineAdjust";
import PSQuote, { PS_QUOTE_LABEL, psQuoteState } from "./PSQuote";

/** The full estimate, step 3. The figures are the stored run's (GET /api/revisions/{id}); the timeline bar and the
 * staffing plan are the application's own components, unchanged (adjustable by hand, as before). Around them: the
 * headline figures with the contingency tick, how the estimate was produced as a five-step walk through the engine's
 * own entries, and the lanes, checks and hours tables on demand. */
const TABS: Array<[string, string]> = [["estimate", "Estimate and staffing plan"], ["how", "How it was produced"], ["checks", "Lanes and checks"], ["hours", "Hours by platform and offering"]];

export default function FullEstimate({ me }: { me: Me }) {
  const { estimateId, revisionId } = useParams();
  const nav = useNavigate();
  const [sp, setSp] = useSearchParams();
  const [revision, reloadRevision, loadError] = useLoad<any>(() => api.get(`/api/revisions/${revisionId}`), [revisionId]);
  const [estimate] = useLoad<any>(() => api.get(`/api/estimates/${estimateId}`), [estimateId]);
  const [error, setError] = useState<any>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [tryOpen, setTryOpen] = useState(false);
  const [live, setLive] = useState<Live | null>(null);
  const [ticking, setTicking] = useState<boolean | null>(null);
  const [tab, setTab] = useState<string>("estimate");
  const [showMoney, setShowMoney] = useState(false);

  if (loadError && !revision) {
    return <div className="zr"><div className="zr-fe-body"><div className="zr-note err" role="alert">{loadError.message}<button className="b sm" onClick={() => void reloadRevision()}>Try again</button></div></div></div>;
  }
  if (!revision) return <div className="zr"><div className="zr-fe-body"><div className="zr-empty">Opening the full estimate…</div></div></div>;

  const run = revision.latest_run;
  const stale = !!revision.calculation_stale;
  const fe = revision.full_estimate;
  const mv = !!fe?.totals && "cost" in fe.totals;
  const editable = ["DRAFT", "CALCULATED"].includes(revision.status);
  const withdrawn = !fe ? revision.full_estimate_withdrawn : null;
  const failing = (revision.gates ?? []).filter((g: any) => !g.ok && g.blocks !== false && g.id !== "G5");
  const toComplete = !fe && (withdrawn?.code === "GATES_FAILED" || failing.length > 0);
  const hideFigures = !fe && (toComplete || !!withdrawn);
  const platforms = hideFigures ? [] : Object.entries(run?.hours_by_platform ?? {});
  const t = fe?.totals;
  const d = fe?.derived;
  const ticked = !!revision.include_contingency;
  const ruleTotals = fe?.adjustments?.rule_totals;
  const staffed = live ? live.staffed_hours : t?.staffed_hours;
  const revenue = live ? live.revenue : t?.revenue;
  const contingency = live ? live.revenue * Number(t.contingency_pct) : t?.contingency;
  const price = live ? live.revenue * (1 + Number(t.contingency_pct)) : t?.revenue_with_contingency;
  const marginOf = (x: any) => (ticked ? x?.margin : x?.margin_before_contingency);
  const margin = live ? (live.totals ? marginOf(live.totals) : undefined) : marginOf(t);
  const cost = live ? live.totals?.cost : t?.cost;
  const toStudio = () => nav(`/estimates/${estimateId}`);
  // every week count on this screen is read from the timeline the revision returned
  const tl = timelineOf(fe);
  const quote = psQuoteState(revision, estimate);
  const quoteOpen = sp.get("view") === "psquote" && quote.ok && !!fe;
  const setQuoteOpen = (on: boolean) => { const n = new URLSearchParams(sp); if (on) n.set("view", "psquote"); else n.delete("view"); setSp(n); window.scrollTo(0, 0); };

  const setTick = async (on: boolean) => {
    setError(null); setTicking(on);
    try { await api.put(`/api/revisions/${revisionId}/settings`, { include_contingency: on }); await reloadRevision(); }
    catch (e) { setError(e); } finally { setTicking(null); }
  };
  const exportXlsx = async () => {
    setError(null);
    try { const job = await api.post(`/api/revisions/${revisionId}/export`); startDownload(job.download_url); setNotice(`Export recorded (${job.file_name}).`); }
    catch (e) { setError(e); }
  };

  return (
    <div className="zr" data-testid="zr-fe">
      <section className="zr-dark zw-bar">
        <div className="zw-bar-in">
          <button type="button" className="zw-back" onClick={() => toStudio()} data-testid="back">‹ Edit scope</button>
          <div className="zw-name">
            <span className="nm" data-testid="results-title">{estimate?.estimate_name ?? "Full estimate"}</span>
            <span className="zw-saved"><i />{estimate?.client_name || "No client"} · Revision {revision.revision_no} · {fe ? (stale ? "lines changed since it was calculated" : "calculated and saved") : "not produced yet"}</span>
          </div>
          <div className="zw-acts">
            <span className="zq-btnwrap" title={quote.ok ? "Open the PS Quote submission preview" : quote.reason ?? undefined}>
              <button className="b pri" disabled={!quote.ok} aria-disabled={!quote.ok} aria-describedby={quote.ok ? undefined : "ps-quote-why"} onClick={() => setQuoteOpen(true)} data-testid="ps-quote-open">{PS_QUOTE_LABEL}</button>
              {!quote.ok && <span id="ps-quote-why" className="sr-only" data-testid="ps-quote-why">{quote.reason}</span>}
            </span>
            {fe && editable && <button className="b ghost-d" onClick={() => setTryOpen(true)} data-testid="try-open">Try changes</button>}
            {canPassFiles() && <button className="b ghost-d" onClick={() => void exportXlsx()} data-testid="export-full">Export to Excel</button>}
            <span className="zr-revwrap"><RevisionActions revisionId={revisionId!} estimateId={estimateId!} onError={setError} /></span>
            <button className="b ghost-d" onClick={() => nav("/")} data-testid="results-home">My estimates</button>
          </div>
        </div>
        {fe && !quoteOpen && (
          <nav className="zw-tabs" role="tablist" aria-label="Full estimate">
            {TABS.filter(([k]) => k !== "hours" || (run && !hideFigures)).map(([k, label]) => (
              <button key={k} type="button" role="tab" aria-selected={tab === k} className={tab === k ? "on" : ""} onClick={() => setTab(k)} data-testid={`zr-tab-${k}`}>{label}</button>
            ))}
          </nav>
        )}
      </section>

      {quoteOpen && <div className="zr-fe-body"><PSQuote revision={revision} estimate={estimate} mv={mv} onBack={() => setQuoteOpen(false)} /></div>}

      {!quoteOpen && (tab === "estimate" || !fe) && <section className="zr-fe-hero">
        <div className="wrap">
          {error && <div className="zr-note err" role="alert">{error.message}<button className="b sm" onClick={() => setError(null)}>Dismiss</button></div>}
          {notice && <div className="zr-note" role="status">{notice}<button className="b sm" onClick={() => setNotice(null)}>OK</button></div>}
          {fe ? (<>
            <div className="figs" aria-live="polite">
              <div className="f main in"><span>{ticked ? "Price with contingency" : "Price"}</span><b data-testid="fe-price">{money(ticked ? price : revenue)}</b>
                <small>{ruleTotals && Number(ruleTotals.revenue) !== Number(revenue) ? `The rules gave ${money(ruleTotals.revenue)}; the staffing plan was adjusted` : `over ${tl.totalWeeks} weeks`}</small></div>
              <div className="f in" style={{ animationDelay: "60ms" }}><span>Weeks</span><b data-testid="fe-stat-total_weeks">{tl.totalWeeks}</b></div>
              <div className="f in" style={{ animationDelay: "90ms" }}><span>Staffed hours</span><b data-testid="fe-stat-staffed_hours">{num(staffed, 2)}</b></div>
              <div className="f in" style={{ animationDelay: "120ms" }}><span>Margin {ticked ? "with contingency" : "without contingency"}</span><b data-testid="fe-stat-margin">{margin === undefined ? "…" : pct(margin)}</b></div>
              {mv && <div className="f in" style={{ animationDelay: "150ms" }}><span>Cost · margin viewers only</span><b data-testid="fe-stat-cost">{cost === undefined ? "…" : money(cost)}</b></div>}
              {ticked && <div className="f in" style={{ animationDelay: "180ms" }}><span>Contingency · {pct(t.contingency_pct)}</span><b>{money(contingency)}</b></div>}
            </div>
            <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
              <label className="cont" htmlFor="zr-cont">
                <input id="zr-cont" type="checkbox" checked={ticking ?? ticked} disabled={!editable || ticking !== null} onChange={(e) => void setTick(e.target.checked)} data-testid="include-contingency" />
                Include contingency <span style={{ color: "#b0eed3" }}>{fe.settings.risk} risk · {pct(t.contingency_pct)} · {ticked ? `adds ${money(contingency)}` : `would add ${money(contingency)}`}</span>
              </label>
            </div>
            <div className="chips" data-testid="fe-derived">
              <span className="chip" title={fe.explanations?.size}>Size <b>{d.size}</b></span>
              <span className="chip" title={fe.explanations?.role_tier}>Role tier <b>{TIER_LABELS[d.role_tier] ?? d.role_tier}</b></span>
              <span className="chip" title={fe.explanations?.builders}><b>{d.builders}</b> {d.builders === 1 ? "builder" : "builders"} · <b data-testid="fe-sprints">{tl.sprintCount}</b> {tl.sprintCount === 1 ? "sprint" : "sprints"}</span>
              <span className="chip">Build <b data-testid="fe-build-weeks">{tl.buildWeeks}</b> {tl.buildWeeks === 1 ? "week" : "weeks"}</span>
              <span className="chip">Build hours <b>{num(t.build_hours, 2)}</b></span>
              <span className="chip">Complexity <b>{fe.settings.complexity}</b> · New logo <b>{fe.settings.new_logo ? "Yes" : "No"}</b> · <b>{fe.settings.location}</b></span>
            </div>
            {stale && <div className="warn" data-testid="stale-run">These figures belong to an earlier calculation: the lines have changed since. <button className="lk" style={{ color: "#fff" }} onClick={() => toStudio()}>Edit scope and recalculate</button></div>}
            {(revision.rules_outdated || revision.rate_card_outdated) && <div className="warn" data-testid="rules-outdated">Calculated on rules {fe.rule_version}{fe.rate_card_version ? ` and rate card ${fe.rate_card_version}` : ""}; newer ones are now in force. Calculate again to update.</div>}
          </>) : (
            <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              <h2 style={{ margin: 0, color: "#fff", fontWeight: 500, fontSize: 28 }}>{toComplete ? "Not produced yet: the scope needs completing" : "Not calculated yet"}</h2>
              {!toComplete && <p style={{ margin: 0, color: "#b0eed3" }}>{withdrawn ? withdrawn.text : "Open the scope and press Proceed to full estimate to produce the timeline, staffing plan and price."}</p>}
              <span><button className="b pri" onClick={() => toStudio()}>Edit scope</button></span>
            </div>
          )}
        </div>
      </section>}

      {!quoteOpen && <div className="zr-fe-body">
        {toComplete && <GateList gates={(withdrawn?.gates ?? revision.gates ?? []).filter((g: any) => g.id !== "G5")} text={withdrawn?.text} onOpen={() => toStudio()} />}

        {fe && tab === "estimate" && (
          <section>
            <TimelineBar revision={revision} editable={editable} onChanged={reloadRevision} onError={setError} />
          </section>
        )}
        {fe && tab === "estimate" && (
          <section id="staffing" className="fe-section">
            <StaffingPlan fe={fe} mv={mv} revisionId={revisionId!} canAdjust={editable} cells={revision.staffing_adjustments ?? []}
                          onLive={setLive} onSaved={reloadRevision} onError={setError} />
          </section>
        )}
        {fe && tab === "estimate" && (
          <div className="zw-nextup">
            <span>Want to know how these figures were reached?</span>
            <button type="button" className="b dark" onClick={() => setTab("how")}>See how it was produced →</button>
          </div>
        )}
        {fe && tab === "how" && <Explain fe={fe} />}

        {tab === "hours" && run && !hideFigures && fe && <p style={{ margin: 0 }}><button className="lk" onClick={() => setShowMoney(!showMoney)}>{showMoney ? "Hide staffed hours and revenue" : "Show staffed hours and revenue"}</button></p>}
        {fe && tab === "checks" && <div className="in"><LanesAndChecks fe={fe} revision={revision} /></div>}
        {run && !hideFigures && tab === "hours" && (
          <div className="panel in"><table className="grid">
            <thead><tr><th>Platform</th><th>Hours</th>{fe && showMoney && <><th>Staffed hours</th><th>Revenue</th></>}</tr></thead>
            <tbody>{platforms.map(([p, h]) => {
              const traced = (fe?.lines ?? []).filter((l: any) => revision.lines.find((x: any) => x.line_id === l.line_id)?.snap_platform === p);
              return <tr key={p}><td>{p}</td><td data-testid={`platform-hours-${p}`}>{h as number}</td>
                {fe && showMoney && <><td>{num(traced.reduce((s: number, l: any) => s + Number(l.staffed_hours), 0), 2)}</td><td>{money(traced.reduce((s: number, l: any) => s + Number(l.revenue), 0))}</td></>}</tr>;
            })}</tbody>
          </table></div>
        )}
        {run && !hideFigures && tab === "hours" && (
          <div className="panel in"><table className="grid">
            <thead><tr><th>Offering</th><th>Lines</th><th>Hours</th>{fe && showMoney && <><th>Staffed hours</th><th>Revenue</th></>}</tr></thead>
            <tbody>{(revision.hours_by_offering ?? []).map((row: any) => {
              const traced = (fe?.lines ?? []).filter((l: any) => revision.lines.find((x: any) => x.line_id === l.line_id)?.offering_resolution?.bucket === row.bucket || (row.line_ids ?? []).includes(l.line_id));
              return <tr key={row.bucket} className={row.bucket === "NOT_PRODUCTISED" ? "warn" : ["ENABLING", "DELIVERY_SERVICES", "NOT_RESOLVED"].includes(row.bucket) ? "muted" : ""}>
                <td>{row.label}</td><td>{row.lines}</td><td>{Number(row.hours)}</td>
                {fe && showMoney && <><td>{traced.length ? num(traced.reduce((s: number, l: any) => s + Number(l.staffed_hours), 0), 2) : "—"}</td><td>{traced.length ? money(traced.reduce((s: number, l: any) => s + Number(l.revenue), 0)) : "—"}</td></>}</tr>;
            })}</tbody>
          </table></div>
        )}
        {run && !hideFigures && (tab === "checks" || tab === "hours") && (
          <p style={{ fontSize: 13, color: "#4b6f71", margin: 0 }} data-testid="run-provenance">
            Run {run.run_id} · rules {run.rule_version}{run.rate_card_version ? ` · rate card ${run.rate_card_version}` : ""} · input hash <code>{run.input_hash}</code>: the same input always reproduces this result.
          </p>
        )}
      </div>}

      {tryOpen && fe && (
        <TryChanges revision={revision} me={me} mv={mv} onClose={() => setTryOpen(false)}
                    onApplied={async () => { setTryOpen(false); await reloadRevision(); setNotice("Settings applied and the estimate recalculated."); }}
                    onError={setError} />
      )}
    </div>
  );
}

/** How it was produced: the engine's own entries (full_estimate.description), walked in five steps (Scope, Size,
 * Timeline, Team, Price). Each step shows one key figure, the engine's sentences, and the working on request.
 * Nothing here is computed: every word and number is the server's. */
const STEP_DEFS: Array<{ key: string; label: string; pick: (e: any) => boolean }> = [
  { key: "scope", label: "Scope", pick: (e) => e.group === "Scope and size" && e.key !== "size" },
  { key: "size", label: "Size", pick: (e) => e.group === "Scope and size" && e.key === "size" },
  { key: "timeline", label: "Timeline", pick: (e) => e.group === "Timeline" },
  { key: "team", label: "Team", pick: (e) => e.group === "Roles" },
  { key: "price", label: "Price", pick: (e) => e.group === "Price" },
];

function Explain({ fe }: { fe: any }) {
  const entries: any[] = fe.description ?? [];
  const steps = useMemo(() => {
    const used = new Set<any>();
    const out = STEP_DEFS.map((s) => { const es = entries.filter((e) => !used.has(e) && s.pick(e)); es.forEach((e) => used.add(e)); return { ...s, entries: es }; });
    const rest = entries.filter((e) => !used.has(e));
    if (rest.length) out.push({ key: "more", label: "More", pick: () => false, entries: rest });
    return out.filter((s) => s.entries.length);
  }, [entries]);
  const [at, setAt] = useState(0);
  const [seen, setSeen] = useState<Record<number, true>>({ 0: true });
  const [flip, setFlip] = useState(false);
  const [working, setWorking] = useState<Record<string, boolean>>({});
  if (!steps.length) return null;
  const go = (i: number) => { setAt(i); setSeen((s) => ({ ...s, [i]: true })); setFlip((f) => !f); };
  const s = steps[Math.min(at, steps.length - 1)];
  const key = keyFigure(s.key, fe, s.entries);
  return (
    <section className="zr-explain" id="description" data-testid="description">
      <div style={{ padding: "18px 24px 0" }}><div className="zr-sec-title"><h3>How it was produced</h3><span>The Estimator's own reasoning, one step at a time</span></div></div>
      <div className="tabs" role="tablist">
        {steps.map((st, i) => (
          <button key={st.key} role="tab" aria-selected={i === at} className={`tab${i === at ? " on" : ""}${seen[i] ? " seen" : ""}`} onClick={() => go(i)} data-testid={`explain-${st.key}`}>
            <span className="n">{seen[i] && i !== at ? "✓" : i + 1}</span><b>{st.label}</b>
          </button>
        ))}
      </div>
      <div className="bar"><i style={{ width: `${((at + 1) / steps.length) * 100}%` }} /></div>
      <div className={`pane ${flip ? "chA" : "chB"}`} key={`${s.key}-${flip}`}>
        <div className="key"><span>{key.label}</span><b>{key.value}</b>{key.note && <small>{key.note}</small>}</div>
        <div className="entries">
          {s.entries.map((e: any) => (
            <div className="entry" key={e.key} data-testid={`desc-${e.key}`}>
              <h5>{e.title}{e.value && <span>{e.value}</span>}</h5>
              <p>{e.text}{(e.notes ?? []).map((n: string) => <span key={n} className="adj">{n}</span>)}</p>
              {(e.working ?? []).length > 0 && <button className="lk" style={{ fontSize: 13.5, marginTop: 6 }} onClick={() => setWorking({ ...working, [e.key]: !working[e.key] })} aria-expanded={!!working[e.key]}>{working[e.key] ? "Hide the working" : "Show the working"}</button>}
              {working[e.key] && <dl className="work in">{e.working.map(([label, text]: [string, string]) => <FragmentPair key={label} label={label} text={text} />)}</dl>}
            </div>
          ))}
        </div>
      </div>
      <div className="nav">
        <button className="b" disabled={at === 0} onClick={() => go(at - 1)}>← Previous</button>
        <span className="sp" />
        <small>Step {at + 1} of {steps.length}</small>
        <button className="b dark" disabled={at === steps.length - 1} onClick={() => go(at + 1)} data-testid="explain-next">Next: {steps[at + 1]?.label ?? "done"} →</button>
      </div>
    </section>
  );
}

function FragmentPair({ label, text }: { label: string; text: string }) {
  return <><dt>{label}</dt><dd>{text}</dd></>;
}

/** The one figure a step leads with, read from the stored run. */
function keyFigure(step: string, fe: any, entries: any[]): { label: string; value: string; note?: string } {
  const t = fe.totals, d = fe.derived;
  switch (step) {
    case "scope": return { label: "Build hours", value: num(t.build_hours, 2), note: `of ${num(t.scope_hours, 2)} scope hours` };
    case "size": return { label: "Size", value: String(d.size), note: `Role tier ${TIER_LABELS[d.role_tier] ?? d.role_tier}` };
    case "timeline": { const tl = timelineOf(fe); return { label: "Total length", value: `${tl.totalWeeks} weeks`, note: `${d.builders} ${d.builders === 1 ? "builder" : "builders"} · ${tl.sprintCount} ${tl.sprintCount === 1 ? "sprint" : "sprints"}` }; }
    case "team": return { label: "Staffed hours", value: num(t.staffed_hours, 2), note: `${(fe.rows ?? []).length} rows in the staffing plan` };
    case "price": return { label: "Revenue", value: usd0(t.revenue), note: `Contingency ${pct(t.contingency_pct)} · ${usd0(t.contingency)}` };
    default: return { label: entries[0]?.title ?? "", value: entries[0]?.value ?? "" };
  }
}
