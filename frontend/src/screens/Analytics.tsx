import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, api } from "../api";
import { Breadcrumbs, canUseLibrary, type Me } from "../App";
import { ErrorNotice, Notice } from "../components/common";
import { BarList, Columns, Donut, Figure, Lines, RangeBars, Reading, Scatter, StackedBars, Tile, fmtMoney, fmtNum, fmtPct, type Row } from "../components/viz";

/** Analytics — the collective store read as a statistical report (handoff_v2/docs/12 §5 as
 * amended by PLAN.md §51). One filter row above six tabs; every tab opens with what its figures
 * say (the API's readings, composed from the figures on this request), then the figures, each
 * with its own reading, a table twin, Copy and Download CSV; the Insights tab is the full
 * report: every rule's statement, its evidence and the rules that stayed silent, with why. No
 * estimate or estimator is ever named (BR-V2-37). The figures and the sentences are the API's:
 * this screen formats, it never computes. */

const TABS = [
  ["overview", "Overview"], ["offerings", "Offerings"], ["gaps", "Gaps & custom scope"],
  ["behaviour", "Estimating behaviour"], ["delivery", "Delivery & staffing"], ["insights", "Insights report"],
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
      <div className="eyebrow">COLLECTIVE STORE · LIVE · RECOMPUTED FROM EVERY ESTIMATE ON EACH LOAD</div>
      <h1 className="page-title">Estimates analysis</h1>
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
        {tab === "insights" && data.insights && <Insights d={data.insights} unit={unit} fmt={fmt} />}
      </div>
    </div>
  );
}

/** What the figures say: the API's readings for the tab, before the figures themselves. */
function Findings({ readings, testid }: { readings?: Array<{ key: string; text: string }>; testid?: string }) {
  if (!readings?.length) return null;
  return (
    <section className="findings" data-testid={testid ?? "analytics-readings"}>
      <div className="eyebrow quiet">WHAT THE FIGURES SAY</div>
      {readings.map((r) => <p key={r.key} data-testid={`reading-${r.key}`}>{r.text}</p>)}
    </section>
  );
}

const readingOf = (d: any, key: string): string | undefined => (d?.readings ?? []).find((r: any) => r.key === key)?.text;

/** The rows of a part-to-whole, the fifth and later folded into Other (the palette's four slots). */
function foldOther(rows: Row[], label: string, value: string, keep = 4): Row[] {
  const nonZero = rows.filter((r) => Number(r[value]) > 0);
  const sorted = [...(nonZero.length ? nonZero : rows)].sort((a, b) => Number(b[value]) - Number(a[value]));
  if (sorted.length <= keep) return sorted;
  const rest = sorted.slice(keep);
  return [...sorted.slice(0, keep), { [label]: "Other", [value]: rest.reduce((s, r) => s + Number(r[value]), 0), estimates: rest.reduce((s, r) => s + (Number(r.estimates) || 0), 0), key: "OTHER" }];
}

// ---- 5.1 Overview --------------------------------------------------------------------------

function Overview({ d, unit, fmt, mv, csvUrl, pick, picked }: any) {
  const k = d.kpis;
  const mix = d.mix_by_month;
  const sq = d.scope_per_estimate, pq = d.price_per_estimate;
  const dims: Array<[string, string, string, string]> = [
    ["by_size", "derived_size", "Estimates by size", "dim-size"], ["by_complexity", "complexity", "Estimates by complexity", "dim-complexity"],
    ["by_location", "delivery_location", "Estimates by delivery location", "dim-location"], ["by_risk", "risk_level", "Estimates by risk", "dim-risk"],
  ];
  return (
    <>
      <Findings readings={d.readings} />
      <div className="stat-cards tiles" data-testid="analytics-kpis">
        <Tile label="Estimates" value={fmtNum(k.estimates)} sub={`${k.owners} ${k.owners === 1 ? "estimator" : "estimators"}`} testid="kpi-estimates" />
        <Tile label="Scope hours" value={fmtNum(k.scope_hours)} sub={sq?.suppressed ? `a typical estimate needs 3 or more` : `typical estimate ${fmtNum(sq?.median)} · most between ${fmtNum(sq?.q1)} and ${fmtNum(sq?.q3)}`} testid="kpi-scope_hours" />
        <Tile label="Staffed hours" value={fmtNum(k.staffed_hours)} sub={Number(k.scope_hours) > 0 ? `${(Number(k.staffed_hours) / Number(k.scope_hours)).toFixed(2)} staffed hours per scoped hour` : undefined} testid="kpi-staffed_hours" />
        <Tile label="Revenue with contingency" value={fmtMoney(k.revenue_with_contingency)} sub={pq?.suppressed ? `a typical price needs 3 or more` : `typical estimate ${fmtMoney(pq?.median)}`} testid="kpi-revenue_with_contingency" />
        {mv && k.cost != null && <Tile label="Cost" value={fmtMoney(k.cost)} sub={Number(k.revenue_with_contingency) > 0 ? `${fmtPct((Number(k.revenue_with_contingency) - Number(k.cost)) / Number(k.revenue_with_contingency))} margin overall` : undefined} testid="kpi-cost" />}
        <Tile label="Typical weeks" value={k.weeks_suppressed ? "under 3" : fmtNum(k.median_weeks)} sub={k.weeks_suppressed ? `${k.weeks_n} estimate(s): too few to say` : `${span(k.weeks_q1, k.weeks_q3, fmtNum)} · ${k.weeks_n} estimates`} testid="kpi-median_weeks" />
        <Tile label="Share inside offerings" value={fmtPct(k.inside_share)} sub={`${fmtPct(k.outside_share)} outside`} testid="kpi-inside_share" />
      </div>

      <div className="four-up">
        {dims.map(([key, col, title, testid]) => (
          <Figure key={key} title={title} rows={d[key]} columns={[col, "estimates", "estimate_share", "value", "share", "median_weeks"]} csvUrl={csvUrl("overview", key)} testid={`viz-${testid}`}
                  labels={{ [col]: title.replace("Estimates by ", ""), estimate_share: "share of estimates", value: unit, share: `share of ${unit}` }}>
            <Donut rows={d[key]} label={col} value="estimates" testid={`viz-${testid}-donut`} />
          </Figure>
        ))}
      </div>
      <Reading text={readingOf(d, "mix")} testid="reading-mix-figure" />

      <Figure title="Where the hours go" sub={`${unit} by offering and category · click a bar to filter the other tabs`} rows={d.by_category} columns={["label", "kind", "value", "lines", "estimates", "share"]}
              csvUrl={csvUrl("overview", "by_category")} testid="viz-where">
        <BarList rows={d.by_category} label="label" value="value" fmt={fmt} onPick={(r: Row) => pick(r.category)} picked={d.by_category.find((r: any) => r.category === picked)?.label} testid="viz-where-bars" />
        <Reading text={readingOf(d, "concentration") ?? readingOf(d, "inside")} />
      </Figure>

      <div className="two-up">
        <Figure title="Estimates by month" sub="how many full estimates were made each month" rows={d.by_month} columns={["month", "estimates", "value", "scope_hours", "revenue_with_contingency"]}
                labels={{ value: unit }} csvUrl={csvUrl("overview", "by_month")} testid="viz-months">
          <Columns rows={d.by_month} x="month" value="estimates" xLabel="month" testid="viz-months-cols" />
          <Reading text={readingOf(d, "latest")} />
        </Figure>
        <Figure title="Offering mix over time" sub={`${unit} by month, the four largest categories and Other`} rows={mix.rows} csvUrl={csvUrl("overview", "mix_by_month.rows")} testid="viz-mix"
                labels={Object.fromEntries(mix.series.map((s: any) => [s.key, s.label]))}>
          <StackedBars rows={mix.rows} x="month" series={mix.series} fmt={fmt} xFmt={(m) => m.slice(2)} testid="viz-mix-bars" />
        </Figure>
      </div>
    </>
  );
}

// ---- 5.2 Offerings -------------------------------------------------------------------------

function Offerings({ d, unit, fmt, csvUrl, pick, picked }: any) {
  const g = d.growth;
  // offering by platform as one stacked bar per offering, the platforms in fixed slots (the top four by measure, the rest Other)
  const platformTotals: Record<string, number> = {};
  for (const r of d.by_platform) platformTotals[r.platform] = (platformTotals[r.platform] ?? 0) + Number(r.value);
  const keep = Object.entries(platformTotals).sort((a, b) => b[1] - a[1]).slice(0, 4).map(([p]) => p);
  const series = [...keep.map((p) => ({ key: p, label: p })), ...(Object.keys(platformTotals).length > 4 ? [{ key: "OTHER", label: "Other" }] : [])];
  const stacked: Row[] = [];
  for (const r of d.by_platform) {
    let row = stacked.find((x) => x.offering === r.label);
    if (!row) { row = { offering: r.label }; stacked.push(row); }
    const key = keep.includes(r.platform) ? r.platform : "OTHER";
    row[key] = (Number(row[key]) || 0) + Number(r.value);
  }
  return (
    <>
      <Findings readings={d.readings} />
      <Figure title="Which offerings are delivered most" sub={`${unit} and estimates, ranked by the measure`} rows={d.ranked} columns={["label", "value", "estimates", "lines", "share"]}
              csvUrl={csvUrl("offerings", "ranked")} testid="viz-ranked">
        <BarList rows={d.ranked} label="label" value="value" fmt={fmt} onPick={(r: Row) => pick(r.offering_id)} picked={d.ranked.find((r: any) => r.offering_id === picked)?.label} testid="viz-ranked-bars" />
        <Reading text={readingOf(d, "ranked")} />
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
        <Reading text={readingOf(d, "growth")} />
      </Figure>
      <div className="two-up">
        <Figure title="Offering by platform" sub={`${unit}, one bar per offering, split by the platform it is delivered on`} rows={d.by_platform} columns={["label", "platform", "value", "estimates"]} csvUrl={csvUrl("offerings", "by_platform")} testid="viz-by-platform">
          <StackedBars rows={stacked} x="offering" series={series} fmt={fmt} testid="viz-by-platform-bars" />
          <Reading text={readingOf(d, "platform")} />
        </Figure>
        <Figure title="Offerings not estimated in the period" rows={d.not_estimated} columns={["offering_id", "label"]} csvUrl={csvUrl("offerings", "not_estimated")} testid="viz-not-estimated"
                empty="Every productised offering was estimated in the period.">
          <ul className="small plain" data-testid="viz-not-estimated-list">{d.not_estimated.map((o: any) => <li key={o.offering_id}><b>{o.label}</b> <span className="muted">{o.offering_id}</span></li>)}</ul>
          <Reading text={readingOf(d, "not_estimated")} />
        </Figure>
      </div>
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
      <Findings readings={outside.readings} />
      <div className="two-up">
        <Figure title="Inside and outside the offerings" sub={`${unit}: ${fmtPct(s.inside_share)} inside, ${fmtPct(s.outside_share)} outside`} rows={split} csvUrl={undefined} csvName="inside-outside" testid="viz-split">
          <Donut rows={foldOther(split, "label", "value")} label="label" value="value" fmt={fmt} testid="viz-split-donut" />
          <Reading text={readingOf(outside, "split")} />
        </Figure>
        <Figure title="The outside, part by part" sub={`${unit}, largest first`} rows={split.slice(1)} csvUrl={undefined} csvName="outside-parts" testid="viz-outside-parts">
          <BarList rows={[...split.slice(1)].sort((a, b) => Number(b.value) - Number(a.value))} label="label" value="value" fmt={fmt} testid="viz-split-bars" />
        </Figure>
      </div>
      <div className="two-up">
        <Figure title="Enabling work by platform" rows={outside.enabling_by_platform} columns={["platform", "value", "lines", "estimates"]} csvUrl={csvUrl("outside-offerings", "enabling_by_platform")} testid="viz-enabling">
          <BarList rows={outside.enabling_by_platform} label="platform" value="value" fmt={fmt} testid="viz-enabling-bars" />
          <Reading text={readingOf(outside, "enabling")} />
        </Figure>
        <Figure title="Delivery services by type" rows={outside.delivery_by_type} columns={["service_type", "value", "lines", "estimates"]} csvUrl={csvUrl("outside-offerings", "delivery_by_type")} testid="viz-services">
          <BarList rows={outside.delivery_by_type} label="service_type" value="value" fmt={fmt} testid="viz-services-bars" />
        </Figure>
      </div>
      <Figure title="Offering gaps: work no productised offering covers" sub="by gap cluster" rows={outside.gaps_by_cluster} columns={["label", "gap_cluster_id", "value", "lines", "estimates"]}
              csvUrl={csvUrl("outside-offerings", "gaps_by_cluster")} testid="viz-gaps" empty="No line in the period falls in an offering gap.">
        <BarList rows={outside.gaps_by_cluster} label="label" value="value" fmt={fmt} testid="viz-gaps-bars" />
        <Reading text={readingOf(outside, "gaps")} />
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
  const o = d.override_summary;
  const tiers = d.tier_mix.map((t: any) => ({ platform: t.platform, Low: t.tier_1, Medium: t.tier_2, High: t.tier_3, adjusted: t.adjusted, lines: t.lines, estimates: t.estimates, suppressed: t.suppressed }));
  const tierSplit = [{ label: "Low", value: o?.tier_1 ?? 0 }, { label: "Medium", value: o?.tier_2 ?? 0 }, { label: "High", value: o?.tier_3 ?? 0 }];
  return (
    <>
      <Findings readings={d.readings} />
      {o && (
        <div className="stat-cards tiles">
          <Tile label="Lines scoped" value={fmtNum(o.lines)} sub={`${d.tier_mix.length} ${d.tier_mix.length === 1 ? "platform" : "platforms"}`} testid="kpi-lines" />
          <Tile label="Hours overridden" value={fmtPct(o.adjusted_share)} sub={`${fmtNum(o.adjusted)} of ${fmtNum(o.lines)} lines · ${o.reasons} distinct ${o.reasons === 1 ? "reason" : "reasons"}`} testid="kpi-overridden" />
          <Tile label="Scoped at Medium" value={fmtPct(o.tier_2_share)} sub={`Low ${fmtPct(o.tier_1_share)} · High ${fmtPct(o.tier_3_share)}`} testid="kpi-tiers" />
          <Tile label="Library items off the mark" value={fmtNum(d.drift.length)} sub="hours changed the same way in most uses" testid="kpi-drift" />
        </div>
      )}
      <div className="two-up">
        <Figure title="Tier mix, all platforms" sub="lines by the tier the estimator selected" rows={tierSplit} csvUrl={undefined} csvName="tier-split" testid="viz-tier-split">
          <Donut rows={tierSplit} label="label" value="value" testid="viz-tier-split-donut" />
        </Figure>
        <Figure title="Tier mix and overrides by platform" sub="lines by selected tier; the adjusted share where at least 3 estimates" rows={d.tier_mix}
                columns={["platform", "lines", "estimates", "tier_1", "tier_2", "tier_3", "adjusted", "adjusted_share"]} csvUrl={csvUrl("estimating-behaviour", "tier_mix")} testid="viz-tiers">
          <StackedBars rows={tiers} x="platform" series={[{ key: "Low", label: "Low" }, { key: "Medium", label: "Medium" }, { key: "High", label: "High" }]} testid="viz-tiers-bars" />
          <table className="grid small" data-testid="viz-tiers-shares">
            <thead><tr><th>Platform</th><th className="r">Lines</th><th className="r">Hours changed</th><th className="r">Share changed</th></tr></thead>
            <tbody>{d.tier_mix.map((t: any) => <tr key={t.platform}><td>{t.platform}</td><td className="r">{t.lines}</td><td className="r">{t.adjusted}</td><td className="r">{t.suppressed ? `under 3 estimates (${t.estimates})` : fmtPct(t.adjusted_share)}</td></tr>)}</tbody>
          </table>
          <Reading text={readingOf(d, "tiers")} />
        </Figure>
      </div>
      <Figure title="Why hours were adjusted" sub="the reasons, verbatim, with counts" rows={d.adjustment_reasons} columns={["reason", "n"]} csvUrl={csvUrl("estimating-behaviour", "adjustment_reasons")} testid="viz-reasons"
              empty="No line in the period carries an adjustment.">
        <BarList rows={d.adjustment_reasons} label="reason" value="n" testid="viz-reasons-bars" />
        <Reading text={readingOf(d, "reasons")} />
      </Figure>
      <Figure title="Library items whose hours keep being changed the same way" sub={d.drift_rule} rows={d.drift} columns={["si_id", "template_name", "platform_name", "window_days", "estimates_using", "override_rate", "override_ratio_p50", "change_status"]}
              csvUrl={csvUrl("estimating-behaviour", "drift")} testid="viz-drift" empty="The nightly job has flagged no item.">
        <table className="grid" data-testid="viz-drift-table">
          <thead><tr><th>Item</th><th>Window</th><th className="r">Estimates</th><th className="r">Changed in</th><th className="r">Typically to (× library)</th><th>Pattern change</th></tr></thead>
          <tbody>{d.drift.map((r: any) => (
            <tr key={`${r.si_id}-${r.window_days}`} data-testid={`drift-${r.si_id}`}>
              <td><b>{r.si_id}</b> {r.template_name} <span className="small muted">{r.platform_name}</span></td>
              <td>{r.window_days === 0 ? "all time" : `${r.window_days} days`}</td>
              <td className="r">{r.estimates_using}</td><td className="r">{fmtPct(r.override_rate)}</td><td className="r">{r.override_ratio_p50 ?? "—"}</td>
              <td className="small">{r.change_id ? (canUseLibrary(me) ? <Link to={`/admin/patterns?si_id=${r.si_id}`} data-testid={`drift-queue-${r.si_id}`}>Queue to Pattern changes ({r.change_status.toLowerCase()})</Link> : `pattern change ${r.change_status.toLowerCase()}`) : <span className="muted">not yet queued</span>}</td>
            </tr>))}</tbody>
        </table>
        <Reading text={readingOf(d, "drift")} />
      </Figure>
      <Figure title="Scoped together" sub="pairs of items that turn up in the same estimate more often than chance would give; at least 3 estimates" rows={d.scoped_together}
              columns={["si_id_a", "template_a", "si_id_b", "template_b", "revisions_together", "lift"]} csvUrl={csvUrl("estimating-behaviour", "scoped_together")} testid="viz-together"
              empty="No pair has been scoped together 3 times yet.">
        <table className="grid small"><thead><tr><th>Pair</th><th className="r">Together</th><th className="r">Times more than chance</th></tr></thead>
          <tbody>{d.scoped_together.map((p: any) => <tr key={`${p.si_id_a}${p.si_id_b}`}><td><b>{p.si_id_a}</b> {p.template_a} + <b>{p.si_id_b}</b> {p.template_b}</td><td className="r">{p.revisions_together}</td><td className="r">{p.lift}</td></tr>)}</tbody></table>
      </Figure>
      <div className="two-up">
        <Figure title="Library coverage by platform" sub="items used in the period ÷ published" rows={d.library_coverage} columns={["platform", "published", "used", "coverage"]} csvUrl={csvUrl("estimating-behaviour", "library_coverage")} testid="viz-coverage">
          <BarList rows={d.library_coverage.map((c: any) => ({ ...c, pct: Number(c.coverage) * 100 }))} label="platform" value="pct" fmt={(v) => `${fmtNum(v, 1)} %`} max={100} testid="viz-coverage-bars" />
          <Reading text={readingOf(d, "coverage")} />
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

/** Where most estimates fall, as a tile reads it: one figure when the middle half is a single value. */
const span = (q1: any, q3: any, f: (v: any) => string) => f(q1) === f(q3) ? `most at ${f(q1)}` : `most ${f(q1)}–${f(q3)}`;

/** The breakdowns of the delivery view, in the order the tab reads them. */
const DELIVERY_GROUPS: Array<[string, string, string]> = [["by_size", "derived_size", "Size"], ["by_complexity", "complexity", "Complexity"], ["by_location", "delivery_location", "Location"]];

/** A histogram of whole weeks with the empty weeks between drawn as gaps, so an estimate that
 * stands apart reads as standing apart (display only: the API's counts are unchanged). */
function weekRun(hist: any[]): any[] {
  if (hist.length < 2) return hist;
  const ws = hist.map((h) => Number(h.weeks));
  const lo = Math.min(...ws), hi = Math.max(...ws);
  if (!ws.every(Number.isInteger) || hi - lo > 60) return hist;
  const by = new Map(hist.map((h) => [Number(h.weeks), h]));
  return Array.from({ length: hi - lo + 1 }, (_, i) => by.get(lo + i) ?? { weeks: lo + i, estimates: 0 });
}

function Delivery({ d, mv, csvUrl }: any) {
  const dur = d.duration;
  const rps = d.revenue_per_scope_hour;
  const mult = d.staffed_per_scope;
  const corr = d.correlation;
  const md = d.margin_distribution;
  const roleShare = d.by_role.slice(0, 10);
  const weeksBy = DELIVERY_GROUPS.flatMap(([key, col, title]) => d[key].map((r: any) => ({ section: title, group: r[col], ...r })));
  const typical = (q: any, f: (v: any) => string) => `typical estimate ${f(q.median)} · ${span(q.q1, q.q3, f)}`;
  const times = (v: any) => `${fmtNum(v, 2)}×`;
  const together: Record<string, string> = { strong: "Yes, closely", moderate: "Yes, fairly", weak: "Only loosely" };
  return (
    <>
      <Findings readings={d.readings} />
      <div className="stat-cards tiles">
        <Tile label="Typical weeks" value={dur.suppressed ? "under 3" : fmtNum(dur.median)}
              sub={dur.suppressed ? `${dur.n} estimate(s): too few to say` : `${span(dur.q1, dur.q3, fmtNum)} · shortest ${fmtNum(dur.min)}, longest ${fmtNum(dur.max)}`} testid="kpi-weeks" />
        <Tile label="Revenue per scope hour" value={rps.ratio == null ? "—" : fmtMoney(rps.ratio)}
              sub={rps.suppressed ? `over all ${rps.n} estimates` : typical(rps, fmtMoney)} testid="kpi-rps" />
        <Tile label="Staffed per scoped hour" value={mult.pooled == null ? "—" : times(mult.pooled)}
              sub={mult.suppressed ? "over all estimates" : typical(mult, times)} testid="kpi-multiplier" />
        <Tile label="Bigger scope, longer delivery?" value={corr.suppressed || corr.r == null ? "Too few" : Number(corr.r) > 0 ? together[corr.strength.split(" ")[0]] : "No"}
              sub={corr.strength ? `scope against weeks · ${corr.n} estimates` : "needs 3 or more estimates that differ"} testid="kpi-correlation" />
        {mv && md && <Tile label="Gross margin" value={md.pooled == null ? "—" : fmtPct(md.pooled)}
              sub={md.suppressed ? "over all estimates" : typical(md, fmtPct)} testid="kpi-margin" />}
      </div>
      <div className="two-up">
        <Figure title="How long deliveries take" sub="estimates by total weeks" rows={dur.histogram} columns={["weeks", "estimates"]} csvUrl={csvUrl("delivery", "duration.histogram")} testid="viz-duration">
          <Columns rows={weekRun(dur.histogram)} x="weeks" value="estimates" xLabel="weeks" testid="viz-duration-cols" />
          <Reading text={readingOf(d, "duration")} />
        </Figure>
        <Figure title="Scope against weeks" sub="one point per estimate" rows={d.scope_vs_weeks} columns={["scope_hours", "staffed_hours", "total_weeks", "size", "location", "complexity"]} csvUrl={csvUrl("delivery", "scope_vs_weeks")} testid="viz-scatter">
          <Scatter rows={d.scope_vs_weeks} x="scope_hours" y="total_weeks" xLabel="scope hours" yLabel="weeks" testid="viz-scatter-dots" />
          <Reading text={readingOf(d, "correlation")} />
        </Figure>
      </div>
      <Figure title="Weeks by size, complexity and location" sub="the mark is the typical delivery, the band the range most fall in" rows={weeksBy}
              columns={["section", "group", "estimates", "median_weeks", "weeks_q1", "weeks_q3", "revenue_per_scope_hour"]} csvUrl={undefined} csvName="weeks-by-group" testid="viz-weeks-by">
        <RangeBars rows={weeksBy} label="group" section="section" median="median_weeks" q1="weeks_q1" q3="weeks_q3" n="estimates" unit="wk" testid="viz-weeks-by-ranges" />
        <Reading text={readingOf(d, "by_size")} />
      </Figure>
      <div className="two-up">
        <Figure title="Where the staffed hours go" sub="the ten largest roles" rows={roleShare} columns={["staffing_role", "estimates", "staffed_hours", "revenue"]} csvUrl={csvUrl("delivery", "by_role")} testid="viz-role-share">
          <BarList rows={roleShare} label="staffing_role" value="staffed_hours" fmt={(v) => fmtNum(v, 0)} testid="viz-role-share-bars" />
          <Reading text={readingOf(d, "roles")} />
        </Figure>
        <Figure title="Revenue per scope hour by location" sub="with contingency" rows={d.by_location} columns={["delivery_location", "estimates", "revenue_per_scope_hour", ...(mv ? ["margin"] : [])]}
                csvUrl={csvUrl("delivery", "by_location")} testid="viz-rps-location">
          <BarList rows={d.by_location.map((r: any) => ({ ...r, rps: r.revenue_per_scope_hour == null ? 0 : Number(r.revenue_per_scope_hour), suppressed: r.revenue_per_scope_hour == null }))} label="delivery_location" value="rps" fmt={fmtMoney} testid="viz-rps-location-bars" />
          <Reading text={readingOf(d, "by_location")} />
        </Figure>
      </div>
      <Figure title="Staffed hours, revenue and cost by role" rows={d.by_role} columns={["staffing_role", "estimates", "staffed_hours", "revenue", ...(mv ? ["cost", "margin"] : [])]} csvUrl={csvUrl("delivery", "by_role")} testid="viz-roles">
        <div className="viz-table">
          <table className="grid" data-testid="viz-roles-table">
            <thead><tr><th>Role</th><th className="r">Estimates</th><th className="r">Staffed hours</th><th className="r">Revenue</th>{mv && <><th className="r">Cost</th><th className="r">Margin</th></>}</tr></thead>
            <tbody>{d.by_role.map((r: any) => (
              <tr key={r.staffing_role} data-testid={`role-${r.staffing_role}`}><td><b>{r.staffing_role}</b></td><td className="r">{r.estimates}</td><td className="r">{fmtNum(r.staffed_hours, 2)}</td><td className="r">{fmtMoney(r.revenue)}</td>
                {mv && <><td className="r">{fmtMoney(r.cost)}</td><td className="r">{r.margin == null ? <span className="muted">under 3</span> : fmtPct(r.margin)}</td></>}</tr>))}</tbody>
          </table>
        </div>
        {mv && <Reading text={readingOf(d, "margin")} />}
      </Figure>
      <Figure title="Delivery by size, complexity and location" sub="each breakdown covers every estimate"
              rows={weeksBy} columns={["section", "group", "estimates", "scope_hours", "staffed_hours", "revenue_with_contingency", "median_weeks", "revenue_per_scope_hour", ...(mv ? ["cost", "margin"] : [])]}
              csvName="delivery-by-group" testid="viz-by-group">
        <div className="viz-table">
          <table className="grid" data-testid="viz-by-group-table">
            <thead><tr><th></th><th className="r">Estimates</th><th className="r">Scope hours</th><th className="r">Staffed hours</th><th className="r">Revenue with contingency</th><th className="r">Typical weeks</th><th className="r">Revenue per scope hour</th>{mv && <th className="r">Margin</th>}</tr></thead>
            <tbody>{DELIVERY_GROUPS.map(([key, col, title]) => [
              <tr key={key} className="group-row"><td colSpan={mv ? 8 : 7}>{title}</td></tr>,
              ...d[key].map((r: any) => (
                <tr key={`${key}-${r[col]}`} data-testid={`viz-${key}-${r[col]}`}><td><b>{r[col]}</b></td><td className="r">{r.estimates}</td><td className="r">{fmtNum(r.scope_hours)}</td><td className="r">{fmtNum(r.staffed_hours)}</td><td className="r">{fmtMoney(r.revenue_with_contingency)}</td>
                  <td className="r">{r.suppressed ? <span className="muted">under 3</span> : fmtNum(r.median_weeks)}</td><td className="r">{r.revenue_per_scope_hour == null ? <span className="muted">under 3</span> : fmtMoney(r.revenue_per_scope_hour)}</td>
                  {mv && <td className="r">{r.margin == null ? <span className="muted">under 3</span> : fmtPct(r.margin)}</td>}</tr>)),
            ])}</tbody>
          </table>
        </div>
      </Figure>
    </>
  );
}

// ---- 5.6 Insights report -------------------------------------------------------------------

const PCT_COLUMNS = new Set(["share", "first_share", "second_share", "estimate_share", "override_rate", "coverage", "margin", "adjusted_share"]);
const EVIDENCE_LABELS: Record<string, string> = {
  label: "offering", median_weeks: "typical weeks", override_rate: "changed in", override_ratio_p50: "typically × library", estimates_using: "estimates using it",
  template_name_norm: "custom item", platform_name: "platform", owners_count: "estimators", estimates_count: "estimates", occurrences: "times seen", status: "state",
  window_days: "window (days)", open_revisions: "open estimates", gap_cluster_id: "gap", first_share: "first half", second_share: "second half", change_points: "change (points)",
  derived_size: "size", revenue_per_scope_hour: "revenue per scoped hour", rule_version: "rule set", rate_card_version: "rate card", si_id: "item", template_name: "name",
};
const MONEY_COLUMNS = new Set(["revenue", "cost", "revenue_with_contingency", "revenue_per_scope_hour"]);

function evidenceCell(col: string, v: any, fmt: (v: any) => string): string {
  if (v == null) return "—";
  if (PCT_COLUMNS.has(col)) return fmtPct(v);
  if (col === "value") return fmt(v);
  if (MONEY_COLUMNS.has(col)) return fmtMoney(v);
  if (col === "change_points") return `${Number(v) > 0 ? "+" : ""}${v}`;
  if (typeof v === "number" || /^-?\d+(\.\d+)?$/.test(String(v))) return fmtNum(v, 2);
  return String(v);
}

function Insights({ d, unit, fmt }: any) {
  const th = d.thresholds;
  return (
    <div className="insight-report" data-testid="analytics-insights-list">
      <section className="findings" data-testid="insights-summary">
        <div className="eyebrow quiet">IN ONE LINE</div>
        <p>{d.summary?.text}</p>
        <p className="small muted">Everything here is worked out afresh from the estimates each time the page opens, measured in {unit}, so it changes as estimates are added or recalculated.
          A finding is reported only when there is enough behind it: at least {th.min_estimates} estimates for a share, {th.min_per_half} in each half of the period for a rise or fall (and a move of at least {th.trend_points} percentage points),
          at least {Math.round(th.outside_share * 100)} % of the work outside the offerings, a custom item seen {th.recurring_occurrences} times across {th.recurring_estimates} estimates. An estimate "stands apart" when it is well outside the range most fall in.</p>
      </section>
      {d.insights.length === 0 && <div className="card small muted" data-testid="insights-none">Nothing to report for these filters yet: there is too little behind each check. It takes at least {th.min_estimates} estimates for a share, {th.min_per_half} in each half of the period for a rise or fall (a move of at least {th.trend_points} percentage points), {Math.round(th.outside_share * 100)} % of the work outside the offerings, or a custom item seen {th.recurring_occurrences} times across {th.recurring_estimates} estimates.</div>}
      {d.insights.map((i: any, n: number) => (
        <article className="card insight" key={i.id} data-testid={`insight-${i.id}`}>
          <div className="insight-head">
            <span className="insight-no">{n + 1}</span>
            <div>
              <div className="eyebrow quiet">{i.tab.toUpperCase()}</div>
              <h3>{i.title}</h3>
            </div>
          </div>
          <p className="insight-text">{i.text}</p>
          {i.detail && <p className="insight-detail" data-testid={`insight-${i.id}-detail`}>{i.detail}</p>}
          {i.evidence?.rows?.length > 0 && (
            <div className="evidence">
              <div className="eyebrow quiet">EVIDENCE</div>
              <table className="grid small" data-testid={`insight-${i.id}-evidence`}>
                <thead><tr>{i.evidence.columns.map((c: string) => <th key={c} className={PCT_COLUMNS.has(c) || MONEY_COLUMNS.has(c) || ["value", "estimates", "lines", "change_points", "occurrences", "estimates_count", "owners_count", "window_days", "estimates_using", "override_ratio_p50", "open_revisions", "median_weeks"].includes(c) ? "r" : ""}>{c === "value" ? unit : EVIDENCE_LABELS[c] ?? c.replace(/_/g, " ")}</th>)}</tr></thead>
                <tbody>{i.evidence.rows.map((r: any, k: number) => (
                  <tr key={k}>{i.evidence.columns.map((c: string) => <td key={c} className={/^-?\d/.test(evidenceCell(c, r[c], fmt)) || evidenceCell(c, r[c], fmt).startsWith("$") ? "r" : ""}>{evidenceCell(c, r[c], fmt)}</td>)}</tr>
                ))}</tbody>
              </table>
            </div>
          )}
          <p className="small muted">How it is judged: {i.rule}. It needs: {i.threshold}.</p>
        </article>
      ))}
      {d.silent?.length > 0 && (
        <section className="card silent" data-testid="insights-silent">
          <div className="eyebrow quiet">NOT REPORTED YET, AND WHY</div>
          <ul className="plain">
            {d.silent.map((s: any) => <li key={s.id} data-testid={`silent-${s.id}`}><b>{s.title}</b> <span className="muted">— {s.why}.</span></li>)}
          </ul>
        </section>
      )}
    </div>
  );
}
