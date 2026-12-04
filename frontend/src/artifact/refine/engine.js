/* The estimating engine, in the page.
 *
 * A port of backend/app/engine/ (the governed engine) to JavaScript: the same steps, the same
 * arithmetic, the same order. run(lines, deal, params, rates) is a pure function. Every number
 * it uses comes from `params` (the rule set) and `rates` (the rate card); change those and the
 * estimate changes. prototype/tests/engine_golden.mjs proves it reproduces the 23 golden
 * vectors of handoff_v2/tests exactly.
 *
 *   lines   [{id, line_no, platform, role, hours}]
 *   deal    {complexity, risk, newLogo, location}
 *   params  the rule set (rules.json: params)
 *   rates   {role: {bill, cost}} (rules.json: rates)
 *
 * Decimal arithmetic throughout (decimal.js, 28 significant digits, as Python's Decimal).
 * applyAdjustments() lays hand adjustments of the staffing plan over a result.
 */
(function (root) {
  "use strict";
  const Base = root.Decimal || (typeof require === "function" ? require("decimal.js") : null);
  if (!Base) throw new Error("engine.js needs decimal.js loaded first");
  const Dec = Base.clone({ precision: 28, rounding: Base.ROUND_HALF_EVEN });
  const d = (x) => new Dec(String(x));
  const ZERO = d(0), ONE = d(1);
  const sum = (xs) => xs.reduce((a, b) => a.plus(b), ZERO);
  const roundHalfUp = (x) => x.toDecimalPlaces(0, Base.ROUND_HALF_UP);
  const q2 = (x) => x.toDecimalPlaces(2, Base.ROUND_HALF_UP);
  const q6 = (x) => x.toDecimalPlaces(6, Base.ROUND_HALF_UP);
  const trunc = (x) => x.trunc().toNumber();
  const ceil = (x) => { const i = x.trunc(); return (x.eq(i) ? i : i.plus(1)).toNumber(); };
  const whole = (x) => {
    const v = d(x);
    if (!v.eq(v.trunc())) throw new Error(x + " is not a whole number of weeks or sprints");
    return v.toNumber();
  };

  const COMPLEXITIES = ["Low", "Medium", "High"];
  const SIZES = ["Small", "Medium", "Large"];
  const PHASE_KEYS = ["pre", "disc", "s0", "build", "uat", "train", "golive", "post"];
  const PHASE_LABELS = { pre: "Pre-Kick Off", disc: "Discovery & Refinement", s0: "Sprint 0", build: "Build", uat: "UAT", train: "Training & Prep", golive: "Go Live", post: "Post Go-Live" };
  const ROLE_ORDER = ["principal", "technicalDirector", "projectManager", "businessAnalyst", "solutionArchitect", "build", "offshoreQa", "dataArchitectMulesoft", "dataArchitectAssessment", "changeManagement"];
  const TYPE_FT = "Build, full-time", TYPE_PT = "Build, part-time", TYPE_SHARE = "Share of build hours";
  const TYPE_SCOPED_EVEN = "Scoped hours, spread evenly", TYPE_FIXED = "Fixed weekly";
  const PLATFORM_ALL = "All", PLATFORM_ASSESSMENT = "Migration Assessment";

  /* ---- step A: platform normalisation and role keys ---- */
  const key = (text) => String(text == null ? "" : text).trim().replace(/\s+/g, " ").toLowerCase();
  const sameText = (a, b) => key(a) === key(b);
  function canon(platform, params) {
    const k = key(platform), aliases = params.platforms.aliases;
    if (Object.prototype.hasOwnProperty.call(aliases, k)) return aliases[k];
    for (const name of params.platforms.canonical) if (key(name) === k) return name;
    return String(platform == null ? "" : platform).trim();
  }

  /* ---- step B: one route per line ---- */
  function routeLines(lines, params) {
    const L = params.scopeRoleLabels;
    const labels = { developer: key(L.developer), consultant: key(L.consultant), changeManagement: key(L.changeManagement), dataArchitect: key(L.dataArchitect) };
    return lines.map((ln) => {
      const hours = d(ln.hours), platform = canon(ln.platform, params), rk = key(ln.role);
      let route;
      if (hours.lte(0)) route = "none";
      else if (rk === labels.developer) route = "lane:" + platform + "|developer";
      else if (rk === labels.consultant) route = "lane:" + platform + "|consultant";
      else if (rk === labels.changeManagement) route = "pool:cm";
      else if (rk === labels.dataArchitect) route = "pool:da";
      else route = "excluded";
      return { id: ln.id, line_no: Number(ln.line_no), platform: ln.platform, role: ln.role, hours, normalized_platform: platform, route,
               isLane: route.startsWith("lane:"), isRouted: route !== "none" && route !== "excluded" };
    });
  }

  /* ---- steps C and D: lanes, size, tier, builders, sprints, phases ---- */
  function band(x, params) {
    const step = d(params.rounding.step), lo = d(params.rounding.min), hi = d(params.rounding.max);
    return Dec.min(hi, Dec.max(lo, roundHalfUp(x.div(step)).times(step)));
  }
  const tier = (level) => (COMPLEXITIES.includes(level) ? COMPLEXITIES : SIZES).indexOf(level) + 1;
  function lanesOf(routed) {
    const platforms = [];
    for (const ln of routed) if (ln.isLane && !platforms.includes(ln.normalized_platform)) platforms.push(ln.normalized_platform);
    const lanes = [];
    for (const platform of platforms) for (const kind of ["developer", "consultant"]) {
      const members = routed.filter((ln) => ln.route === "lane:" + platform + "|" + kind);
      const hours = sum(members.map((ln) => ln.hours));
      if (hours.gt(0)) lanes.push({ platform, kind, hours, lines: members });
    }
    return lanes;
  }
  function deriveSize(totalBuild, params) {
    if (totalBuild.lt(d(params.size.smallBelowHours))) return SIZES[0];
    if (totalBuild.lte(d(params.size.mediumUpToHours))) return SIZES[1];
    return SIZES[2];
  }
  function buildersAndSprints(largest, params) {
    if (largest.eq(0)) return [0, 0];
    const cap = d(params.time.hoursPerFteWeek).times(d(params.time.sprintLengthWeeks));
    const rungs = params.builderLadder;
    let rung = rungs[rungs.length - 1];
    for (const r of rungs) if (r.maxSprints == null || largest.lte(d(r.builders).times(cap).times(d(r.maxSprints)))) { rung = r; break; }
    const builders = whole(rung.builders);
    const sprints = Math.max(whole(rung.minSprints), ceil(largest.div(d(builders).times(cap))));
    return [builders, sprints];
  }
  function phasesOf(sprints, deal, params) {
    const ph = params.phases, high = deal.complexity === COMPLEXITIES[2];
    const buildWeeks = sprints * whole(params.time.sprintLengthWeeks);
    const pre = deal.newLogo && high ? whole(ph.preKickoffWeeksNewLogoHigh) : whole(ph.preKickoffWeeks);
    const disc = Math.max(whole(ph.discoveryMinWeeks), sprints >> 1);
    const s0 = sprints <= whole(ph.sprint0Threshold) ? whole(ph.sprint0Weeks) : whole(ph.sprint0WeeksLarge);
    const uat = disc + (high ? whole(ph.uatExtraWeeksHigh) : 0);
    let train;
    if (sprints <= whole(ph.trainingSmallMaxSprints)) train = whole(ph.trainingSmallWeeks);
    else if (sprints > whole(ph.trainingLargeMinSprints)) train = whole(ph.trainingLargeWeeks);
    else train = whole(ph.trainingMidWeeks);
    const weeks = { pre, disc, s0, build: buildWeeks, uat, train, golive: whole(ph.goLiveWeeks), post: whole(ph.postGoLiveWeeks) };
    const phases = []; let start = 1;
    PHASE_KEYS.forEach((k, i) => {
      const w = weeks[k], end = start + w - 1;
      phases.push({ key: k, label: PHASE_LABELS[k], seq: i + 1, weeks: w, start: w ? start : null, end: w ? end : null, posStart: start, posEnd: end });
      start = end + 1;
    });
    return phases;
  }

  /* ---- steps E, F and G: rows, weeks, rates, totals ---- */
  function laneStaffing(lane, buildWeeks, deal, params) {
    const loc = params.locationMap[deal.location];
    const resource = lane.kind === "developer" ? loc.developerLane : loc.consultantLane;
    const hrsPerFte = d(params.time.hoursPerFteWeek), sprintLen = whole(params.time.sprintLengthWeeks);
    const tailPct = d(params.buildRoles.postBuildPct), bw = d(buildWeeks);
    const ft = buildWeeks > 0 ? trunc(lane.hours.div(hrsPerFte.times(bw))) : 0;
    const ftRate = ft > 0 ? hrsPerFte : ZERO;
    const rem = lane.hours.minus(d(ft).times(ftRate).times(bw));
    const pRate = rem.gt(0) && buildWeeks > 0 ? band(rem.div(bw), params) : ZERO;
    const pWeeks = pRate.gt(0) ? Math.min(buildWeeks, Math.max(1, roundHalfUp(rem.div(pRate)).toNumber())) : 0;
    const ftTail = ft > 0 && tailPct.gt(0) ? band(ftRate.times(tailPct), params) : ZERO;
    const inFinalSprint = pWeeks >= buildWeeks - sprintLen + 1;
    const pTail = pRate.gt(0) && tailPct.gt(0) && inFinalSprint ? band(pRate.times(tailPct), params) : ZERO;
    const allocated = d(ft).times(ftRate).times(bw).plus(pRate.times(d(pWeeks)));
    return { lane, resource, ft, ftRate, remainder: rem, pRate, pWeeks, ftTail, pTail, allocated, variance: allocated.minus(lane.hours),
             weeklyLoad: d(ft).times(ftRate).plus(pRate) };
  }
  const mkRow = (row_key, role_key, staffing_role, platform_scope, row_type, headcount, segments, drivers) =>
    ({ row_key, role_key, staffing_role, platform_scope, row_type, headcount, segments, drivers, seq: 0, weekly: [], hours: ZERO,
       priced_as: "", bill_rate: ZERO, revenue: ZERO, cost_rate: ZERO, cost: ZERO });
  function buildRows(st, buildStart, buildEnd, totalWeeks) {
    const lane = st.lane, rows = [];
    if (st.ft > 0) {
      const hc = d(st.ft);
      rows.push(mkRow("lane:" + lane.platform + "|" + lane.kind + "|ft", "build", st.resource, lane.platform, TYPE_FT, st.ft,
        [[buildStart, buildEnd, hc.times(st.ftRate)], [buildEnd + 1, totalWeeks, hc.times(st.ftTail)]], lane.lines.slice()));
    }
    if (st.pRate.gt(0)) {
      const scope = st.ft > 0 ? lane.platform + " (additional)" : lane.platform;
      rows.push(mkRow("lane:" + lane.platform + "|" + lane.kind + "|pt", "build", st.resource, scope, TYPE_PT, 1,
        [[buildStart, buildStart + st.pWeeks - 1, st.pRate], [buildEnd + 1, totalWeeks, st.pTail]], lane.lines.slice()));
    }
    return rows;
  }
  function nearestBand(x, bands) {
    let best = bands[0];
    for (const b of bands) if (x.minus(b).abs().lte(x.minus(best).abs())) best = b;
    return best;
  }
  function sharedWeekly(role, platform, load, pct, from, to, drivers, bands, checks) {
    if (load.lte(0) || pct.lte(0) || to - from + 1 <= 0) return ZERO;
    const raw = pct.times(load), top = bands[bands.length - 1];
    if (raw.gt(top)) checks.add("RATIO_CAPPED", role + " (" + platform + "): " + raw + " h/wk is above the highest weekly value " + top + " and is held there", drivers.map((l) => l.id));
    return nearestBand(raw, bands);
  }
  const weeklyOf = (row, totalWeeks) => Array.from({ length: totalWeeks }, (_, i) =>
    sum(row.segments.filter(([a, b]) => a <= i + 1 && i + 1 <= b).map((s) => s[2])));
  function priceRow(row) {
    row.hours = sum(row.weekly);
    row.revenue = q2(row.hours.times(row.bill_rate));
    row.cost = q2(row.hours.times(row.cost_rate));
  }
  function priceRows(rows, totalWeeks, params, rates, checks) {
    const kept = [];
    for (const row of rows) { row.weekly = weeklyOf(row, totalWeeks); row.hours = sum(row.weekly); if (row.hours.gt(0)) kept.push(row); }
    kept.sort((a, b) => ROLE_ORDER.indexOf(a.role_key) - ROLE_ORDER.indexOf(b.role_key));
    const missing = [];
    kept.forEach((row, i) => {
      row.seq = i + 1;
      const as = params.staffing.pricedAs;
      row.priced_as = Object.prototype.hasOwnProperty.call(as, row.staffing_role) ? as[row.staffing_role] : row.staffing_role;
      const rate = rates[row.priced_as];
      if (rate == null) { missing.push(row.priced_as); row.bill_rate = ZERO; row.cost_rate = ZERO; }
      else { row.bill_rate = d(rate.bill); row.cost_rate = d(rate.cost); }
      priceRow(row);
    });
    if (missing.length) {
      const roles = Array.from(new Set(missing)).sort().join(", ");
      checks.add("MISSING_RATE", "no bill rate on the rate card for: " + roles, []);
      checks.add("MISSING_COST_RATE", "no cost rate on the rate card for: " + roles, []);
    }
    return kept;
  }
  function totalsOf(rows, contingencyPct) {
    const staffed = sum(rows.map((r) => r.hours)), revenue = sum(rows.map((r) => r.revenue));
    const contingency = q2(revenue.times(contingencyPct)), price = q2(revenue.times(ONE.plus(contingencyPct)));
    const cost = q2(sum(rows.map((r) => r.cost)));
    return { staffed_hours: staffed, revenue, contingency_pct: contingencyPct, contingency, revenue_with_contingency: price, cost,
             margin: price.gt(0) ? price.minus(cost).div(price) : null,
             margin_before_contingency: revenue.gt(0) ? revenue.minus(cost).div(revenue) : null };
  }

  /* ---- step H: every row's hours, revenue and cost shared among the lines that drive it ---- */
  function trace(rows, lines) {
    const alloc = new Map(lines.map((ln) => [ln.id, { staffed_hours: ZERO, revenue: ZERO, cost: ZERO }]));
    for (const row of rows) {
      let drivers = row.drivers.filter((ln) => ln.hours.gt(0));
      if (!drivers.length) drivers = row.drivers.slice();
      if (!drivers.length) continue;
      const base = sum(drivers.map((ln) => ln.hours)), n = d(drivers.length);
      const weights = new Map(drivers.map((ln) => [ln.id, base.gt(0) ? ln.hours.div(base) : ONE.div(n)]));
      let top = drivers[0];
      for (const ln of drivers) if (ln.hours.gt(top.hours) || (ln.hours.eq(top.hours) && ln.line_no < top.line_no)) top = ln;
      for (const field of ["hours", "revenue", "cost"]) {
        const amount = row[field], out = field === "hours" ? "staffed_hours" : field;
        const shares = drivers.map((ln) => [ln, q6(amount.times(weights.get(ln.id)))]);
        const residual = amount.minus(sum(shares.map((s) => s[1])));
        for (const [ln, share] of shares) { const a = alloc.get(ln.id); a[out] = a[out].plus(share).plus(ln === top ? residual : ZERO); }
      }
    }
    return alloc;
  }

  class Checks {
    constructor() { this.byCode = new Map(); }
    add(code, text, lineIds) {
      let c = this.byCode.get(code);
      if (!c) { c = { code, text, lines: [] }; this.byCode.set(code, c); }
      else if (!c.text.includes(text)) c.text = c.text + "; " + text;
      for (const i of lineIds) if (!c.lines.includes(i)) c.lines.push(i);
    }
    list() { return Array.from(this.byCode.values()).sort((a, b) => (a.code < b.code ? -1 : a.code > b.code ? 1 : 0)); }
  }

  function run(lines, deal, params, rates) {
    const checks = new Checks();
    const mule = params.platformLabels.mulesoft, names = params.staffing.roleNames, rr = params.ratioRoles;
    const bands = rr.bands.map(d), topBand = bands[bands.length - 1];
    const isMule = (platform) => sameText(platform, mule);

    const routed = routeLines(lines, params);
    const canonical = new Set(params.platforms.canonical);
    const unknown = routed.filter((ln) => ln.hours.gt(0) && !canonical.has(ln.normalized_platform));
    if (unknown.length) checks.add("UNKNOWN_PLATFORM", "platform not in the rule set: " + Array.from(new Set(unknown.map((l) => l.normalized_platform))).sort().join(", "), unknown.map((l) => l.id));
    const excluded = routed.filter((ln) => ln.route === "excluded");
    if (excluded.length) checks.add("UNMAPPED_ROLE", "hours in scope that drive no staffing, role: " + Array.from(new Set(excluded.map((l) => String(l.role).trim()))).sort().join(", "), excluded.map((l) => l.id));

    const lanes = lanesOf(routed);
    const buildLines = lanes.flatMap((lane) => lane.lines);
    const totalBuild = sum(lanes.map((l) => l.hours));
    const largest = lanes.reduce((m, l) => (l.hours.gt(m) ? l.hours : m), ZERO);
    const cmLines = routed.filter((ln) => ln.route === "pool:cm"), daLines = routed.filter((ln) => ln.route === "pool:da");
    const cmHours = sum(cmLines.map((l) => l.hours)), daHours = sum(daLines.map((l) => l.hours));
    const size = deriveSize(totalBuild, params);
    const roleTier = Math.max(tier(deal.complexity), tier(size));
    const contingencyPct = d(params.contingencyPct[deal.risk]);

    const [builders, sprints] = buildersAndSprints(largest, params);
    const phases = phasesOf(sprints, deal, params);
    const totalWeeks = phases[phases.length - 1].posEnd;
    const byKey = Object.fromEntries(phases.map((p) => [p.key, p]));
    const buildWeeks = byKey.build.weeks, bStart = byKey.build.posStart, bEnd = byKey.build.posEnd, dStart = byKey.disc.posStart;

    let rows = [];
    const laneResults = [];
    for (const lane of lanes) {
      const st = laneStaffing(lane, buildWeeks, deal, params);
      laneResults.push(st);
      if (st.variance.lt(0)) checks.add("LANE_SHORTFALL", lane.platform + " " + lane.kind + " lane: " + st.allocated + " of " + lane.hours + " h staffed (nearest-" + params.rounding.step + " rounding, workbook behaviour)", lane.lines.map((l) => l.id));
      if (isMule(lane.platform) && lane.kind === "consultant") checks.add("MULESOFT_CONSULTANT", lane.hours + " h of MuleSoft Consultant scope are built in their own lane but do not drive the MuleSoft Data Architect (Developer hours only)", lane.lines.map((l) => l.id));
      rows.push(...buildRows(st, bStart, bEnd, totalWeeks));
    }
    const weeklyBuildLoad = sum(laneResults.map((st) => st.weeklyLoad));
    const shared = (rowKey, roleKey, nameKey, platform, load, pctKey, from, to, drivers) => {
      const weekly = sharedWeekly(names[nameKey], platform, load, d(rr[pctKey]), from, to, drivers, bands, checks);
      if (weekly.gt(0)) rows.push(mkRow(rowKey, roleKey, names[nameKey], platform, TYPE_SHARE, 1, [[from, to, weekly]], drivers.slice()));
    };
    shared("pm", "projectManager", "projectManager", PLATFORM_ALL, weeklyBuildLoad, "projectManagerPct", 1, totalWeeks, buildLines);
    shared("ba", "businessAnalyst", "businessAnalyst", PLATFORM_ALL, weeklyBuildLoad, "businessAnalystPct", 1, totalWeeks, buildLines);
    const saPct = d(rr.solutionArchitectPct), saMin = d(rr.solutionArchitectMinPlatformHours), saName = names.solutionArchitect;
    const seen = new Set();
    for (const platform of lanes.map((l) => l.platform)) {
      if (seen.has(platform)) continue;
      seen.add(platform);
      if (totalWeeks <= 0) continue;
      const platLanes = laneResults.filter((st) => st.lane.platform === platform);
      const platHours = sum(platLanes.map((st) => st.lane.hours)), platLoad = sum(platLanes.map((st) => st.weeklyLoad));
      if (isMule(platform) || !platHours.gt(0) || platHours.lt(saMin)) continue;
      const drivers = platLanes.flatMap((st) => st.lane.lines);
      const w = sharedWeekly(saName, platform, platLoad, saPct, 1, totalWeeks, drivers, bands, checks);
      if (w.gt(0)) rows.push(mkRow("sa|" + platform, "solutionArchitect", saName, platform, TYPE_SHARE, 1, [[1, totalWeeks, w]], drivers));
    }
    if (roleTier >= tier(COMPLEXITIES[1])) shared("qa", "offshoreQa", "offshoreQa", PLATFORM_ALL, weeklyBuildLoad, "offshoreQaPct", bStart, totalWeeks, buildLines);
    const muleDev = laneResults.filter((st) => isMule(st.lane.platform) && st.lane.kind === "developer");
    if (muleDev.length) shared("damule", "dataArchitectMulesoft", "dataArchitect", muleDev[0].lane.platform, sum(muleDev.map((st) => st.weeklyLoad)), "dataArchitectMulesoftPct", bStart, totalWeeks, muleDev.flatMap((st) => st.lane.lines));
    const cmPct = d(rr.changeManagementPct), cmSpan = d(totalWeeks);
    if (cmHours.gt(0) && cmSpan.gt(0) && cmPct.gt(0)) {
      const raw = cmPct.times(cmHours).div(cmSpan);
      if (raw.gt(d(params.rounding.max))) checks.add("RATIO_CAPPED", names.changeManagement + " (" + PLATFORM_ALL + "): " + raw + " h/wk exceeds the " + params.rounding.max + " h/wk maximum and is capped", cmLines.map((l) => l.id));
      rows.push(mkRow("cm", "changeManagement", names.changeManagement, PLATFORM_ALL, TYPE_SCOPED_EVEN, 1, [[1, totalWeeks, band(raw, params)]], cmLines.slice()));
    }
    if (daHours.gt(0)) {
      const rate = d(params.scopedRoles.dataArchitectAssessmentHrsPerWeek), weeks = ceil(daHours.div(rate));
      const end = Math.min(totalWeeks, dStart + weeks - 1);
      if (dStart + weeks - 1 > totalWeeks) checks.add("SCOPED_TRUNCATED", "the Data Architect assessment needs " + weeks + " weeks from week " + dStart + " and the project ends at week " + totalWeeks, daLines.map((l) => l.id));
      const sources = Array.from(new Set(daLines.map((l) => l.normalized_platform))).join(", ");
      rows.push(mkRow("daa", "dataArchitectAssessment", names.dataArchitect, PLATFORM_ASSESSMENT, "Scoped hours from Discovery week 1 (" + sources + ")", 1, [[dStart, end, rate]], daLines));
    }
    const fr = params.fixedRoles, routedLines = routed.filter((ln) => ln.isRouted);
    const fixedDrivers = buildLines.length ? buildLines : routedLines.length ? routedLines : routed.slice();
    if (!routedLines.length) checks.add("NO_ROUTED_SCOPE", "no line routes to a build lane or a pool; the fixed roles are traced to every line", routed.map((l) => l.id));
    let pc, td;
    if (roleTier === tier(COMPLEXITIES[2])) pc = td = d(fr.highHrsPerWeek);
    else if (roleTier === tier(COMPLEXITIES[1])) pc = td = d(fr.mediumHrsPerWeek);
    else { pc = d(fr.principalLowHrsPerWeek); td = d(fr.technicalDirectorLowHrsPerWeek); }
    if (pc.gt(0)) rows.push(mkRow("pc", "principal", names.principal, PLATFORM_ALL, TYPE_FIXED, 1, [[1, totalWeeks, pc]], fixedDrivers));
    if (td.gt(0)) rows.push(mkRow("td", "technicalDirector", names.technicalDirector, PLATFORM_ALL, TYPE_FIXED, 1, [[1, totalWeeks, td]], fixedDrivers));

    rows = priceRows(rows, totalWeeks, params, rates, checks);
    const totals = totalsOf(rows, contingencyPct);
    totals.scope_hours = sum(routed.map((l) => l.hours));
    totals.build_hours = totalBuild;
    const alloc = trace(rows, routed);
    return {
      derived: { size, role_tier: roleTier, builders, sprints, build_weeks: buildWeeks, total_weeks: totalWeeks, largest_lane_hours: largest },
      phases, rows, checks: checks.list(), totals,
      lines: routed.map((ln) => Object.assign({ id: ln.id, line_no: ln.line_no, platform: ln.platform, role: ln.role, hours: ln.hours, normalized_platform: ln.normalized_platform, route: ln.route }, alloc.get(ln.id))),
      lanes: laneResults.map((st) => ({ platform: st.lane.platform, kind: st.lane.kind, hours: st.lane.hours, resource: st.resource, full_time: st.ft, full_time_rate: st.ftRate,
        part_time_rate: st.pRate, part_time_weeks: st.pWeeks, ft_tail: st.ftTail, pt_tail: st.pTail, allocated: st.allocated, variance: st.variance, weekly_load: st.weeklyLoad, lines: st.lane.lines.map((l) => l.id) })),
    };
  }

  /* Hand adjustments of the staffing plan, laid over a result (backend/app/modules/adjustments.py).
   * adjustments: [{row_key, week_no, hours}]. The rules' own weekly figures are kept on each
   * adjusted row as rule_weekly, and the rules' totals as result.rule_totals. */
  function applyAdjustments(result, adjustments, params) {
    const totalWeeks = result.derived.total_weeks, byKey = new Map(result.rows.map((r) => [r.row_key, r]));
    const applied = [], dropped = [];
    for (const a of adjustments || []) {
      if (!byKey.has(a.row_key)) dropped.push(Object.assign({ reason: "ROW_NOT_IN_PLAN" }, a));
      else if (!(a.week_no >= 1 && a.week_no <= totalWeeks)) dropped.push(Object.assign({ reason: "WEEK_NOT_IN_PLAN" }, a));
      else applied.push(a);
    }
    if (!applied.length) return { applied, dropped };
    result.rule_totals = Object.assign({}, result.totals);
    const touched = new Set(), weeklyMax = d(params.rounding.max), above = [];
    for (const a of applied) {
      const row = byKey.get(a.row_key);
      if (!row.rule_weekly) { row.rule_weekly = row.weekly.slice(); row.rule_hours = row.hours; row.adjusted_weeks = []; }
      row.weekly[a.week_no - 1] = d(a.hours);
      row.adjusted_weeks.push(a.week_no);
      touched.add(row);
      if (d(a.hours).gt(weeklyMax.times(d(row.headcount)))) above.push(row.staffing_role + " week " + a.week_no);
    }
    touched.forEach(priceRow);
    result.rows = result.rows.filter((r) => r.hours.gt(0));
    Object.assign(result.totals, totalsOf(result.rows, result.totals.contingency_pct));
    const alloc = trace(result.rows, result.lines.map((l) => ({ id: l.id, line_no: l.line_no, hours: l.hours })));
    for (const l of result.lines) Object.assign(l, alloc.get(l.id));
    result.checks.push({ code: "STAFFING_ADJUSTED", text: "The staffing plan has hand adjustments: " + applied.length + " week(s) on " + touched.size + " row(s).", lines: [] });
    if (above.length) result.checks.push({ code: "ADJUSTED_ABOVE_WEEKLY_MAXIMUM", text: "A hand adjustment takes a role above the weekly maximum of " + params.rounding.max + " hours a person: " + above.join("; ") + ".", lines: [] });
    return { applied, dropped };
  }

  /* A result as plain numbers, for display and for saving. */
  function plain(node) {
    if (node == null) return node;
    if (node instanceof Base || (node && typeof node.toDecimalPlaces === "function")) return node.toNumber();
    if (Array.isArray(node)) return node.map(plain);
    if (typeof node === "object") {
      const out = {};
      for (const [k, v] of Object.entries(node)) {
        if (k === "drivers") out.driver_line_ids = v.map((l) => l.id);
        else if (k === "segments") continue;
        else out[k] = plain(v);
      }
      return out;
    }
    return node;
  }

  const api = { run, applyAdjustments, plain, canon, key, Decimal: Dec, COMPLEXITIES, SIZES, PHASE_KEYS };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  root.EstimatorEngine = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
