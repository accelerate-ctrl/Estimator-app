import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, api } from "../api";
import { Breadcrumbs, canUseLibrary, type Me } from "../App";
import { ErrorNotice, Notice } from "../components/common";
import { BarList, Columns, Figure, Lines, Scatter, StackedBars, Tile, fmtMoney, fmtNum, fmtPct, type Row } from "../components/viz";

/** Analytics — the collective store, live (handoff_v2/docs/12 §5). One filter row above six
 * tabs; every tab reads its route with the same filters (document 09 §8); every chart has its
 * table twin, Copy and Download CSV; no estimate or estimator is ever named (BR-V2-37). The
 * figures are the API's: this screen formats, it never computes. */

const TABS = [
  ["overview", "Overview"], ["offerings", "Offerings"], ["gaps", "Gaps & custom scope"],
  ["behaviour", "Estimating behaviour"], ["delivery", "Delivery & staffing"], ["insights", "Insights"],
] as const;
type Tab = (typeof TABS)[number][0];
const MEASURES: Array<[string, string]> = [["scope_hours", "Scope hours"], ["staffed_hours", "Staffed hours"], ["revenue", "Revenue"], ["cost", "Cost"]];
const PERIODS: Array<[string, string]> = [["all", "All time"], ["90d", "Last 90 days"], ["12m", "Last 12 months"], ["custom", "Custom months"]];

const ym = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
function periodMonths(period: string, from: string, to: string): { from?: string; to?: string } {
  const now = new Date();
  if (period === "90d") { const d = new Date(now); d.setDate(d.getDate() - 90); return { from: ym(d) }; }
  if (period === "12m") { const d = new Date(now); d.setMonth(d.getMonth() - 11); return { from: ym(d) }; }
  if (period === "custom") return { from: from || undefined, to: to || undefined };
  return {};
}

export default function Analytics({ me }: { me: Me }) {
  const mv = me.roles.includes("ADMIN") || me.roles.includes("MARGIN_VIEWER");
  const [tab, setTab] = useState<Tab>("overview");
  const [period, setPeriod] = useState("all");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [category, setCategory] = useState("");
  const [platform, setPlatform] = useState("");
  const [location, setLocation] = useState("");
  const [complexity, setComplexity] = useState("");
  const [measure, setMeasure] = useState("scope_hours");
  const [options, setOptions] = useState<{ categories: Array<[string, string]>; platforms: string[] }>({ categories: [], platforms: [] });
  const [data, setData] = useState<Record<string, any>>({});
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const query = useMemo(() => {
    const p = new URLSearchParams();
    const m = periodMonths(period, from, to);
    if (m.from) p.set("from", m.from);
    if (m.to) p.set("to", m.to);
    if (category) p.set("category", category);
    if (platform) p.set("platform", platform);
    if (location) p.set("location", location);
    if (complexity) p.set("complexity", complexity);
    p.set("measure", measure);
    return p.toString();
  }, [period, from, to, category, platform, location, complexity, measure]);

  const routes: Record<Tab, string[]> = {
    overview: ["overview"], offerings: ["offerings"], gaps: ["outside-offerings", "custom-scope"],
    behaviour: ["estimating-behaviour"], delivery: ["delivery"], insights: ["insights"],
  };
  const csvUrl = (view: string, table: string) => `/api/analytics/${view}?${query}&format=csv&table=${table}`;

  // the filter options come from the unfiltered store, once: a category keeps its place (and its
  // colour) whatever the filters, and an option never disappears because it is filtered out
  useEffect(() => {
    Promise.all([api.get("/api/analytics/overview?measure=scope_hours"), api.get("/api/analytics/estimating-behaviour?measure=scope_hours")])
      .then(([ov, be]) => setOptions({
        categories: (ov.by_category ?? []).map((c: any) => [c.category, c.label] as [string, string]),
        platforms: Array.from(new Set<string>([...(be.tier_mix ?? []).map((t: any) => t.platform), ...(be.library_coverage ?? []).map((c: any) => c.platform)])).sort(),
      }))
      .catch(() => { /* the filters still work typed; the options are a convenience */ });
  }, []);

  useEffect(() => {
    let live = true;
    setLoading(true);
    setError(null);
    Promise.all(routes[tab].map((r) => api.get(`/api/analytics/${r}?${query}`)))
      .then((out) => { if (live) setData((prev) => ({ ...prev, ...Object.fromEntries(routes[tab].map((r, i) => [r, out[i]])) })); })
      .catch((e) => { if (live) setError(e as ApiError); })
      .finally(() => { if (live) setLoading(false); });
    return () => { live = false; };
  }, [tab, query]);

  const basis = data[routes[tab][0]]?.basis;
  const unit = measure === "revenue" ? "revenue" : measure === "cost" ? "cost" : measure === "staffed_hours" ? "staffed hours" : "scope hours";
  const fmt = measure === "revenue" || measure === "cost" ? fmtMoney : (v: any) => fmtNum(v, 0);
  const pick = (c: string) => { setCategory(category === c ? "" : c); };

  return (
    <div className="analytics" data-testid="analytics">
      <Breadcrumbs trail={[{ label: "Analytics" }]} />
      <div className="eyebrow">COLLECTIVE STORE · LIVE</div>
      <h1 className="page-title">Analytics</h1>
      <p className="small muted basis" data-testid="analytics-basis">
        {basis
          ? <>{basis.estimates} {basis.estimates === 1 ? "estimate" : "estimates"} · {basis.runs} full {basis.runs === 1 ? "estimate" : "estimates"} · rules {basis.rule_versions.join(", ") || "—"} · rate card {basis.rate_cards.join(", ") || "—"} · as of {new Date(basis.as_of).toLocaleString("en-GB", { day: "numeric", month: "long", year: "numeric", hour: "2-digit", minute: "2-digit" })}{basis.owners != null ? ` · ${basis.owners} ${basis.owners === 1 ? "estimator" : "estimators"}` : ""}</>
          : "Measuring the collective store…"}
      </p>

      <div className="filter-row" data-testid="analytics-filters">
        <select value={period} onChange={(e) => setPeriod(e.target.value)} data-testid="analytics-filter-period" aria-label="Period">
          {PERIODS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </select>
        {period === "custom" && <>
          <input type="month" value={from} onChange={(e) => setFrom(e.target.value)} data-testid="analytics-filter-from" aria-label="From month" />
          <input type="month" value={to} onChange={(e) => setTo(e.target.value)} data-testid="analytics-filter-to" aria-label="To month" />
        </>}
        <select value={category} onChange={(e) => setCategory(e.target.value)} data-testid="analytics-filter-category" aria-label="Offering or category">
          <option value="">Every offering and category</option>
          {options.categories.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </select>
        <select value={platform} onChange={(e) => setPlatform(e.target.value)} data-testid="analytics-filter-platform" aria-label="Platform">
          <option value="">Every platform</option>
          {options.platforms.map((p) => <option key={p} value={p}>{p}</option>)}
        </select>
        <select value={location} onChange={(e) => setLocation(e.target.value)} data-testid="analytics-filter-location" aria-label="Delivery location">
          <option value="">Every location</option>{["Onshore", "Nearshore", "Offshore"].map((l) => <option key={l}>{l}</option>)}
        </select>
        <select value={complexity} onChange={(e) => setComplexity(e.target.value)} data-testid="analytics-filter-complexity" aria-label="Complexity">
          <option value="">Every complexity</option>{["Low", "Medium", "High"].map((l) => <option key={l}>{l}</option>)}
        </select>
        <div className="measure-switch" role="radiogroup" aria-label="Measure" data-testid="analytics-measure">
          {MEASURES.filter(([k]) => k !== "cost" || mv).map(([k, l]) => (
            <button key={k} role="radio" aria-checked={measure === k} className={measure === k ? "active" : ""} onClick={() => setMeasure(k)} data-testid={`analytics-measure-${k}`}>{l}</button>
          ))}
        </div>
      </div>

      <nav className="tabs" role="tablist" data-testid="analytics-tabs">
        {TABS.map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? "active" : ""} onClick={() => setTab(k)} data-testid={`analytics-tab-${k}`}>{l}</button>)}
      </nav>
      <ErrorNotice error={error} onDismiss={() => setError(null)} />
      <Notice text={notice} onDismiss={() => setNotice(null)} />

      <div className={`tab-body ${loading ? "refetching" : ""}`} data-testid={`analytics-${tab}`} aria-busy={loading}>
        {tab === "overview" && data.overview && <Overview d={data.overview} unit={unit} fmt={fmt} mv={mv} csvUrl={csvUrl} pick={pick} picked={category} />}
        {tab === "offerings" && data.offerings && <Offerings d={data.offerings} unit={unit} fmt={fmt} csvUrl={csvUrl} pick={pick} picked={category} />}
        {tab === "gaps" && data["outside-offerings"] && data["custom-scope"] && (
          <Gaps outside={data["outside-offerings"]} custom={data["custom-scope"]} unit={unit} fmt={fmt} csvUrl={csvUrl} me={me} onNotice={setNotice} onError={setError} />
        )}
        {tab === "behaviour" && data["estimating-behaviour"] && <Behaviour d={data["estimating-behaviour"]} csvUrl={csvUrl} me={me} />}
        {tab === "delivery" && data.delivery && <Delivery d={data.delivery} mv={mv} csvUrl={csvUrl} />}
        {tab === "insights" && data.insights && <Insights d={data.insights} />}
      </div>
    </div>
  );
}

// ---- 5.1 Overview --------------------------------------------------------------------------

function Overview({ d, unit, fmt, mv, csvUrl, pick, picked }: any) {
  const k = d.kpis;
  const mix = d.mix_by_month;
  return (
    <>
      <div className="stat-cards" data-testid="analytics-kpis">
        <Tile label="Estimates" value={fmtNum(k.estimates)} sub={`${k.owners} ${k.owners === 1 ? "estimator" : "estimators"}`} testid="kpi-estimates" />
        <Tile label="Scope hours" value={fmtNum(k.scope_hours)} testid="kpi-scope_hours" />
        <Tile label="Staffed hours" value={fmtNum(k.staffed_hours)} testid="kpi-staffed_hours" />
        <Tile label="Revenue with contingency" value={fmtMoney(k.revenue_with_contingency)} testid="kpi-revenue_with_contingency" />
        {mv && k.cost != null && <Tile label="Cost" value={fmtMoney(k.cost)} testid="kpi-cost" />}
        <Tile label="Median weeks" value={k.weeks_suppressed ? "n < 3" : fmtNum(k.median_weeks)} sub={k.weeks_suppressed ? `${k.weeks_n} estimate(s): suppressed` : `IQR ${fmtNum(k.weeks_q1)}–${fmtNum(k.weeks_q3)} · n ${k.weeks_n}`} testid="kpi-median_weeks" />
        <Tile label="Share inside offerings" value={fmtPct(k.inside_share)} sub={`${fmtPct(k.outside_share)} outside`} testid="kpi-inside_share" />
      </div>
      <Figure title="Where the hours go" sub={`${unit} by offering and category · click a bar to filter the other tabs`} rows={d.by_category} columns={["label", "kind", "value", "lines", "estimates", "share"]}
              csvUrl={csvUrl("overview", "by_category")} testid="viz-where">
        <BarList rows={d.by_category} label="label" value="value" fmt={fmt} onPick={(r: Row) => pick(r.category)} picked={d.by_category.find((r: any) => r.category === picked)?.label} testid="viz-where-bars" />
      </Figure>
      <Figure title="Offering mix over time" sub={`${unit} by month, the four largest categories and Other`} rows={mix.rows} csvUrl={csvUrl("overview", "mix_by_month.rows")} testid="viz-mix"
              labels={Object.fromEntries(mix.series.map((s: any) => [s.key, s.label]))}>
        <StackedBars rows={mix.rows} x="month" series={mix.series} fmt={fmt} xFmt={(m) => m.slice(2)} testid="viz-mix-bars" />
      </Figure>
    </>
  );
}

// ---- 5.2 Offerings -------------------------------------------------------------------------

function Offerings({ d, unit, fmt, csvUrl, pick, picked }: any) {
  const g = d.growth;
  return (
    <>
      <Figure title="Which offerings are delivered most" sub={`${unit} and estimates, ranked by the measure`} rows={d.ranked} columns={["label", "value", "estimates", "lines", "share"]}
              csvUrl={csvUrl("offerings", "ranked")} testid="viz-ranked">
        <BarList rows={d.ranked} label="label" value="value" fmt={fmt} onPick={(r: Row) => pick(r.offering_id)} picked={d.ranked.find((r: any) => r.offering_id === picked)?.label} testid="viz-ranked-bars" />
      </Figure>
      {g && (
        <div className="card small" data-testid="viz-growth">
          {g.suppressed
            ? <>Trend: the two halves of the period hold {g.estimates_first} and {g.estimates_second} estimates; a share change is stated only with at least {g.threshold} in each half.</>
            : <><b>{g.label}</b>: {fmtPct(g.first_share)} → {fmtPct(g.second_share)} of {unit}, <b>{Number(g.change_points) > 0 ? "+" : ""}{g.change_points} points</b> between the first half ({g.months_first[0]}–{g.months_first.at(-1)}, {g.estimates_first} estimates) and the second ({g.months_second[0]}–{g.months_second.at(-1)}, {g.estimates_second}).</>}
        </div>
      )}
      <Figure title="Trend by month" sub={`${unit} per offering`} rows={d.trend.rows} csvUrl={csvUrl("offerings", "trend.rows")} testid="viz-trend"
              labels={Object.fromEntries(d.trend.series.map((s: any) => [s.key, s.label]))}>
        <Lines rows={d.trend.rows} x="month" series={d.trend.series} fmt={fmt} testid="viz-trend-lines" />
      </Figure>
      <Figure title="Offering by platform" rows={d.by_platform} columns={["label", "platform", "value", "estimates"]} csvUrl={csvUrl("offerings", "by_platform")} testid="viz-by-platform">
        <BarList rows={d.by_platform.map((r: any) => ({ ...r, key: `${r.label} · ${r.platform}` }))} label="key" value="value" fmt={fmt} testid="viz-by-platform-bars" />
      </Figure>
      <Figure title="Offerings not estimated in the period" rows={d.not_estimated} columns={["offering_id", "label"]} csvUrl={csvUrl("offerings", "not_estimated")} testid="viz-not-estimated"
              empty="Every productised offering was estimated in the period.">
        <ul className="small plain" data-testid="viz-not-estimated-list">{d.not_estimated.map((o: any) => <li key={o.offering_id}><b>{o.label}</b> <span className="muted">{o.offering_id}</span></li>)}</ul>
      </Figure>
    </>
  );
}

// ---- 5.3 Gaps & custom scope ---------------------------------------------------------------

function Gaps({ outside, custom, unit, fmt, csvUrl, me, onNotice, onError }: any) {
  const s = outside.summary;
  const split = [
    { label: "Inside the offerings", value: s.inside }, { label: "Enabling (platform set-up)", value: s.enabling },
    { label: "Delivery services", value: s.delivery_services }, { label: "Offering gaps", value: s.not_productised },
    { label: "Custom scope, not resolved", value: s.not_resolved_custom }, { label: "Library lines, not resolved", value: s.not_resolved_library },
  ];
  const [proposing, setProposing] = useState<string | null>(null);
  const propose = async (c: any) => {
    setProposing(c.cluster_id);
    try {
      const out = await api.post("/api/candidates", {
        platform_name: c.platform_name, group_name: c.group_name ?? "Custom", template_name: c.template_name, description: c.description || `Custom scope delivered ${c.lines_count} times in ${c.estimates_count} estimates (scout cluster ${c.cluster_id}).`,
        role_name: c.role_name, level_1_hours: c.level_1_hours, level_2_hours: c.level_2_hours, level_3_hours: c.level_3_hours,
        estimating_factor: c.estimating_factor || null });
      onNotice(`Proposed to the library as candidate ${out.candidate_id ?? ""}: it waits for review under Candidates, with the cluster's evidence beside it.`);
    } catch (e) {
      onError(e as ApiError);
    } finally {
      setProposing(null);
    }
  };
  return (
    <>
      <Figure title="Inside and outside the offerings" sub={`${unit}: ${fmtPct(s.inside_share)} inside, ${fmtPct(s.outside_share)} outside`} rows={split} csvUrl={undefined} csvName="inside-outside" testid="viz-split">
        <BarList rows={split} label="label" value="value" fmt={fmt} testid="viz-split-bars" />
      </Figure>
      <div className="two-up">
        <Figure title="Enabling work by platform" rows={outside.enabling_by_platform} columns={["platform", "value", "lines", "estimates"]} csvUrl={csvUrl("outside-offerings", "enabling_by_platform")} testid="viz-enabling">
          <BarList rows={outside.enabling_by_platform} label="platform" value="value" fmt={fmt} testid="viz-enabling-bars" />
        </Figure>
        <Figure title="Delivery services by type" rows={outside.delivery_by_type} columns={["service_type", "value", "lines", "estimates"]} csvUrl={csvUrl("outside-offerings", "delivery_by_type")} testid="viz-services">
          <BarList rows={outside.delivery_by_type} label="service_type" value="value" fmt={fmt} testid="viz-services-bars" />
        </Figure>
      </div>
      <Figure title="Offering gaps: work no productised offering covers" sub="by gap cluster" rows={outside.gaps_by_cluster} columns={["label", "gap_cluster_id", "value", "lines", "estimates"]}
              csvUrl={csvUrl("outside-offerings", "gaps_by_cluster")} testid="viz-gaps" empty="No line in the period falls in an offering gap.">
        <BarList rows={outside.gaps_by_cluster} label="label" value="value" fmt={fmt} testid="viz-gaps-bars" />
      </Figure>
      <Figure title="Custom scope delivered repeatedly, not in the library" sub={`scout clusters with at least ${custom.thresholds.occurrences} occurrences in ${custom.thresholds.estimates} estimates`}
              rows={custom.clusters} columns={["template_name", "platform_name", "status", "occurrences", "estimates_count", "owners_count", "matched_template_name", "candidate_status"]}
              csvUrl={csvUrl("custom-scope", "clusters")} testid="viz-custom" empty="The scout has clustered no custom scope yet.">
        <table className="grid" data-testid="viz-custom-table">
          <thead><tr><th>Custom item</th><th>Platform</th><th className="r">Occurrences</th><th className="r">Estimates</th><th className="r">{unit} in period</th><th>Closest library item</th><th>State</th><th /></tr></thead>
          <tbody>
            {custom.clusters.map((c: any) => (
              <tr key={c.cluster_id} className={c.recurring ? "" : "muted"} data-testid={`cluster-${c.cluster_id}`}>
                <td><b>{c.template_name ?? c.template_name_norm}</b>{c.recurring && <span className="badge proposed"> recurring</span>}</td>
                <td>{c.platform_name}</td>
                <td className="r">{c.occurrences}</td>
                <td className="r">{c.estimates_count} <span className="small muted">· {c.owners_count} {c.owners_count === 1 ? "estimator" : "estimators"}</span></td>
                <td className="r">{fmt(c.in_basis.value)}</td>
                <td className="small">{c.matched_template_name ? <>{c.matched_template_name} <span className="muted">{c.matched_si_id}</span></> : <span className="muted">none</span>}</td>
                <td className="small">{c.candidate_status ? `candidate ${c.candidate_status.toLowerCase()}` : c.status.toLowerCase()}{c.published_si_id ? ` · ${c.published_si_id}` : ""}</td>
                <td>{canUseLibrary(me) && !c.candidate_id && c.status === "WATCHING" && (
                  <button className="secondary compact" disabled={proposing === c.cluster_id} onClick={() => propose(c)} data-testid={`propose-${c.cluster_id}`}>Propose to library</button>
                )}{c.candidate_id && canUseLibrary(me) && <Link className="small" to="/admin/candidates">open the candidate</Link>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Figure>
    </>
  );
}

// ---- 5.4 Estimating behaviour --------------------------------------------------------------

function Behaviour({ d, csvUrl, me }: any) {
  const tiers = d.tier_mix.map((t: any) => ({ platform: t.platform, Low: t.tier_1, Medium: t.tier_2, High: t.tier_3, adjusted: t.adjusted, lines: t.lines, estimates: t.estimates, suppressed: t.suppressed }));
  return (
    <>
      <Figure title="Tier mix and overrides by platform" sub="lines by selected tier; the adjusted share where at least 3 estimates" rows={d.tier_mix}
              columns={["platform", "lines", "estimates", "tier_1", "tier_2", "tier_3", "adjusted", "adjusted_share"]} csvUrl={csvUrl("estimating-behaviour", "tier_mix")} testid="viz-tiers">
        <StackedBars rows={tiers} x="platform" series={[{ key: "Low", label: "Low" }, { key: "Medium", label: "Medium" }, { key: "High", label: "High" }]} testid="viz-tiers-bars" />
        <table className="grid small" data-testid="viz-tiers-shares">
          <thead><tr><th>Platform</th><th className="r">Lines</th><th className="r">Adjusted</th><th className="r">Adjusted share</th></tr></thead>
          <tbody>{d.tier_mix.map((t: any) => <tr key={t.platform}><td>{t.platform}</td><td className="r">{t.lines}</td><td className="r">{t.adjusted}</td><td className="r">{t.suppressed ? `n < 3 (${t.estimates})` : fmtPct(t.adjusted_share)}</td></tr>)}</tbody>
        </table>
      </Figure>
      <Figure title="Why hours were adjusted" sub="the reasons, verbatim, with counts" rows={d.adjustment_reasons} columns={["reason", "n"]} csvUrl={csvUrl("estimating-behaviour", "adjustment_reasons")} testid="viz-reasons"
              empty="No line in the period carries an adjustment.">
        <BarList rows={d.adjustment_reasons} label="reason" value="n" testid="viz-reasons-bars" />
      </Figure>
      <Figure title="Hours drift: items overridden the same way" sub={d.drift_rule} rows={d.drift} columns={["si_id", "template_name", "platform_name", "window_days", "estimates_using", "override_rate", "override_ratio_p50", "change_status"]}
              csvUrl={csvUrl("estimating-behaviour", "drift")} testid="viz-drift" empty="The nightly job has flagged no item.">
        <table className="grid" data-testid="viz-drift-table">
          <thead><tr><th>Item</th><th>Window</th><th className="r">Estimates</th><th className="r">Override rate</th><th className="r">Median ratio</th><th>Pattern change</th></tr></thead>
          <tbody>{d.drift.map((r: any) => (
            <tr key={`${r.si_id}-${r.window_days}`} data-testid={`drift-${r.si_id}`}>
              <td><b>{r.si_id}</b> {r.template_name} <span className="small muted">{r.platform_name}</span></td>
              <td>{r.window_days === 0 ? "all time" : `${r.window_days} days`}</td>
              <td className="r">{r.estimates_using}</td><td className="r">{fmtPct(r.override_rate)}</td><td className="r">{r.override_ratio_p50 ?? "—"}</td>
              <td className="small">{r.change_id ? (canUseLibrary(me) ? <Link to={`/admin/patterns?si_id=${r.si_id}`} data-testid={`drift-queue-${r.si_id}`}>Queue to Pattern changes ({r.change_status.toLowerCase()})</Link> : `pattern change ${r.change_status.toLowerCase()}`) : <span className="muted">not yet queued</span>}</td>
            </tr>))}</tbody>
        </table>
      </Figure>
      <Figure title="Scoped together" sub="pairs in the same revision, lift = together × estimates ÷ (a × b), at least 3 estimates (v1)" rows={d.scoped_together}
              columns={["si_id_a", "template_a", "si_id_b", "template_b", "revisions_together", "lift"]} csvUrl={csvUrl("estimating-behaviour", "scoped_together")} testid="viz-together"
              empty="No pair has been scoped together 3 times yet.">
        <table className="grid small"><thead><tr><th>Pair</th><th className="r">Together</th><th className="r">Lift</th></tr></thead>
          <tbody>{d.scoped_together.map((p: any) => <tr key={`${p.si_id_a}${p.si_id_b}`}><td><b>{p.si_id_a}</b> {p.template_a} + <b>{p.si_id_b}</b> {p.template_b}</td><td className="r">{p.revisions_together}</td><td className="r">{p.lift}</td></tr>)}</tbody></table>
      </Figure>
      <div className="two-up">
        <Figure title="Library coverage by platform" sub="items used in the period ÷ published" rows={d.library_coverage} columns={["platform", "published", "used", "coverage"]} csvUrl={csvUrl("estimating-behaviour", "library_coverage")} testid="viz-coverage">
          <BarList rows={d.library_coverage.map((c: any) => ({ ...c, pct: Number(c.coverage) * 100 }))} label="platform" value="pct" fmt={(v) => `${fmtNum(v, 1)} %`} max={100} testid="viz-coverage-bars" />
        </Figure>
        <Figure title={`Never scoped in the period · ${d.never_scoped_count}`} rows={d.never_scoped} columns={["si_id", "template_name", "platform_name"]} csvUrl={csvUrl("estimating-behaviour", "never_scoped")} testid="viz-never"
                empty="Every published item was scoped in the period.">
          <ul className="small plain scroll" data-testid="viz-never-list">{d.never_scoped.slice(0, 60).map((i: any) => <li key={i.si_id}><b>{i.si_id}</b> {i.template_name} <span className="muted">{i.platform_name}</span></li>)}{d.never_scoped.length > 60 && <li className="muted">… {d.never_scoped.length - 60} more in the table</li>}</ul>
        </Figure>
      </div>
    </>
  );
}

// ---- 5.5 Delivery & staffing ---------------------------------------------------------------

function Delivery({ d, mv, csvUrl }: any) {
  const dur = d.duration;
  const rps = d.revenue_per_scope_hour;
  return (
    <>
      <div className="stat-cards">
        <Tile label="Median weeks" value={dur.suppressed ? "n < 3" : fmtNum(dur.median)} sub={dur.suppressed ? `${dur.n} estimate(s): suppressed` : `IQR ${fmtNum(dur.q1)}–${fmtNum(dur.q3)} · min ${fmtNum(dur.min)} · max ${fmtNum(dur.max)} · n ${dur.n}`} testid="kpi-weeks" />
        <Tile label="Revenue per scope hour" value={rps.ratio == null ? "—" : fmtMoney(rps.ratio)} sub={`Σ revenue ÷ Σ scope hours over ${rps.n} estimates${rps.suppressed ? "" : ` · median ${fmtMoney(rps.median)}, IQR ${fmtMoney(rps.q1)}–${fmtMoney(rps.q3)} · ${rps.outliers.count} beyond 1.5 × IQR`}`} testid="kpi-rps" />
      </div>
      <div className="two-up">
        <Figure title="Duration distribution" sub="estimates by total weeks" rows={dur.histogram} columns={["weeks", "estimates"]} csvUrl={csvUrl("delivery", "duration.histogram")} testid="viz-duration">
          <Columns rows={dur.histogram} x="weeks" value="estimates" xLabel="weeks" testid="viz-duration-cols" />
        </Figure>
        <Figure title="Scope against duration" sub="one point per estimate, unnamed" rows={d.scope_vs_weeks} columns={["scope_hours", "staffed_hours", "total_weeks", "size", "location", "complexity"]} csvUrl={csvUrl("delivery", "scope_vs_weeks")} testid="viz-scatter">
          <Scatter rows={d.scope_vs_weeks} x="scope_hours" y="total_weeks" xLabel="scope hours" yLabel="weeks" testid="viz-scatter-dots" />
        </Figure>
      </div>
      <Figure title="Staffed hours, revenue and cost by role" rows={d.by_role} columns={["staffing_role", "estimates", "staffed_hours", "revenue", ...(mv ? ["cost", "margin"] : [])]} csvUrl={csvUrl("delivery", "by_role")} testid="viz-roles">
        <table className="grid" data-testid="viz-roles-table">
          <thead><tr><th>Role</th><th className="r">Estimates</th><th className="r">Staffed hours</th><th className="r">Revenue</th>{mv && <><th className="r">Cost</th><th className="r">Margin</th></>}</tr></thead>
          <tbody>{d.by_role.map((r: any) => (
            <tr key={r.staffing_role} data-testid={`role-${r.staffing_role}`}><td><b>{r.staffing_role}</b></td><td className="r">{r.estimates}</td><td className="r">{fmtNum(r.staffed_hours, 2)}</td><td className="r">{fmtMoney(r.revenue)}</td>
              {mv && <><td className="r">{fmtMoney(r.cost)}</td><td className="r">{r.margin == null ? `n < 3 (${r.estimates})` : fmtPct(r.margin)}</td></>}</tr>))}</tbody>
        </table>
      </Figure>
      <div className="two-up">
        {[["by_size", "derived_size", "By size"], ["by_location", "delivery_location", "By location"]].map(([key, col, title]) => (
          <Figure key={key} title={title} rows={d[key]} columns={[col, "estimates", "scope_hours", "staffed_hours", "revenue_with_contingency", "median_weeks", "revenue_per_scope_hour", ...(mv ? ["cost", "margin"] : [])]}
                  csvUrl={csvUrl("delivery", key)} testid={`viz-${key}`}>
            <table className="grid small"><thead><tr><th>{title.replace("By ", "")}</th><th className="r">Estimates</th><th className="r">Staffed hours</th><th className="r">Revenue w/ contingency</th><th className="r">Median weeks</th><th className="r">Revenue / scope h</th>{mv && <th className="r">Margin</th>}</tr></thead>
              <tbody>{d[key].map((r: any) => (
                <tr key={r[col]}><td><b>{r[col]}</b></td><td className="r">{r.estimates}</td><td className="r">{fmtNum(r.staffed_hours)}</td><td className="r">{fmtMoney(r.revenue_with_contingency)}</td>
                  <td className="r">{r.suppressed ? "n < 3" : fmtNum(r.median_weeks)}</td><td className="r">{r.revenue_per_scope_hour == null ? "n < 3" : fmtMoney(r.revenue_per_scope_hour)}</td>
                  {mv && <td className="r">{r.margin == null ? "n < 3" : fmtPct(r.margin)}</td>}</tr>))}</tbody></table>
          </Figure>
        ))}
      </div>
    </>
  );
}

// ---- 5.6 Insights --------------------------------------------------------------------------

function Insights({ d }: any) {
  return (
    <div data-testid="analytics-insights-list">
      {d.insights.length === 0 && <div className="card small muted" data-testid="insights-none">No insight holds for these filters: every rule's threshold is unmet. The thresholds: at least {d.thresholds.min_estimates} estimates for a share, {d.thresholds.min_per_half} per half for a trend, a change of {d.thresholds.trend_points} points, {Math.round(d.thresholds.outside_share * 100)} % outside the offerings, {d.thresholds.recurring_occurrences} occurrences in {d.thresholds.recurring_estimates} estimates for a recurring item.</div>}
      {d.insights.map((i: any) => (
        <div className="card insight" key={i.id} data-testid={`insight-${i.id}`}>
          <div className="eyebrow quiet">{i.tab.toUpperCase()}</div>
          <h3>{i.title}</h3>
          <p>{i.text}</p>
          <p className="small muted">Rule: {i.rule}. Threshold: {i.threshold}.</p>
        </div>
      ))}
    </div>
  );
}
