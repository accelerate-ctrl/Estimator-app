/**
 * Zennify estimating engine: reference implementation.
 *
 * Pure function: estimate(input, config) -> result. No I/O, no globals.
 * This is the behaviour the scenario tester and the golden tests were produced with.
 * Port it to the app's language; the golden tests define "correct".
 *
 * Spec: estimating-rules-spec.md (section numbers are referenced as §n).
 */
'use strict';

const EPS = 1e-9;

/** §3.1 Round half up (positive numbers only). */
function roundHalfUp(x) { return Math.round(x + EPS); }
/** §3.1 Ceiling that ignores float noise (4.0000000001 -> 4). */
function ceilSafe(x) { return Math.ceil(x - EPS); }
/** §3.1 Floor that ignores float noise (0.9999999999 -> 1). */
function floorSafe(x) { return Math.floor(x + EPS); }

/** §3.2 Band: nearest step, .5 up, clamped to [min, max]. Only call for values > 0. */
function band(x, r) {
  return Math.min(r.max, Math.max(r.min, roundHalfUp(x / r.step) * r.step));
}

function tierOf(level) { return level === 'High' || level === 'Large' ? 3 : (level === 'Medium' ? 2 : 1); }

function estimate(input, config) {
  const C = config;
  const R = C.rounding;
  const T = C.time;
  const L = C.scopeRoleLabels;
  const N = C.staffedRoleNames;
  const deal = input.deal;
  const lines = (input.scopeLines || []).map(l => ({ platform: String(l.platform || '').trim(), role: String(l.role || '').trim(), hours: Number(l.hours) || 0 }));
  const warnings = [];

  // ---------------------------------------------------------------- §4 classify scope lines
  const recognised = new Set([L.developer, L.consultant, L.changeManagement, L.dataArchitect]);
  const unmapped = lines.filter(l => l.hours > 0 && !recognised.has(l.role));
  if (unmapped.length) warnings.push({ code: 'UNMAPPED_ROLE', message: 'Scope hours with a role the rules do not recognise are excluded.', detail: unmapped });
  const blankPlatform = lines.filter(l => l.hours > 0 && !l.platform && (l.role === L.developer || l.role === L.consultant));
  if (blankPlatform.length) warnings.push({ code: 'BLANK_PLATFORM', message: 'Build hours with no platform are excluded.', detail: blankPlatform });

  const sum = (pred) => lines.filter(pred).reduce((a, l) => a + l.hours, 0);

  // ---------------------------------------------------------------- §5 lanes
  const platforms = [];
  lines.forEach(l => { if (l.platform && (l.role === L.developer || l.role === L.consultant) && !platforms.includes(l.platform)) platforms.push(l.platform); });
  const lanes = [];
  platforms.forEach(p => {
    [['developer', L.developer], ['consultant', L.consultant]].forEach(([kind, role]) => {
      const h = sum(l => l.platform === p && l.role === role);
      if (h > 0) lanes.push({ platform: p, laneKind: kind, scopeRole: role, scopedHours: h });
    });
  });
  const totalBuildHours = lanes.reduce((a, l) => a + l.scopedHours, 0);
  const largestLaneHours = lanes.reduce((a, l) => Math.max(a, l.scopedHours), 0);
  const changeMgmtHours = sum(l => l.role === L.changeManagement);
  const dataArchitectHours = sum(l => l.role === L.dataArchitect);

  // ---------------------------------------------------------------- §6 size, tiers, contingency
  const derivedSize = totalBuildHours < C.size.smallBelowHours ? 'Small' : (totalBuildHours <= C.size.mediumUpToHours ? 'Medium' : 'Large');
  const size = deal.sizeOverride || derivedSize;
  if (deal.sizeOverride && deal.sizeOverride !== derivedSize) warnings.push({ code: 'SIZE_OVERRIDE_MISMATCH', message: `Size set to ${deal.sizeOverride} but hours derive ${derivedSize}.` });
  const complexityTier = tierOf(deal.complexity);
  const sizeTier = tierOf(size);
  const roleTier = Math.max(complexityTier, sizeTier);
  const contingencyPct = C.contingencyPct[deal.risk] ?? 0;

  // ---------------------------------------------------------------- §7 builder ladder -> sprints
  const hrsPerSprintPerBuilder = T.hoursPerFteWeek * T.sprintLengthWeeks;
  let builders = 0, sprints = 0;
  if (largestLaneHours > 0) {
    const ladder = C.builderLadder;
    let rung = ladder[ladder.length - 1];
    for (const r of ladder) {
      if (r.maxSprints == null || largestLaneHours <= r.builders * hrsPerSprintPerBuilder * r.maxSprints) { rung = r; break; }
    }
    builders = rung.builders;
    sprints = Math.max(rung.minSprints || 0, ceilSafe(largestLaneHours / (builders * hrsPerSprintPerBuilder)));
  }
  const buildWeeks = sprints * T.sprintLengthWeeks;

  // ---------------------------------------------------------------- §8 phases
  const P = C.phases;
  const discovery = Math.max(P.discoveryMinWeeks, floorSafe(sprints / 2));
  const phaseWeeks = [
    ['preKickoff', 'Pre-Kick Off', (deal.newLogo && deal.complexity === 'High') ? P.preKickoffWeeksNewLogoHigh : P.preKickoffWeeks],
    ['discovery', 'Discovery & Refinement', discovery],
    ['sprint0', 'Sprint 0', sprints <= P.sprint0Threshold ? P.sprint0Weeks : P.sprint0WeeksLarge],
    ['build', 'Build', buildWeeks],
    ['uat', 'UAT', discovery + (deal.complexity === 'High' ? P.uatExtraWeeksHigh : 0)],
    ['training', 'Training & Prep', sprints <= P.trainingSmallMaxSprints ? P.trainingSmallWeeks : (sprints > P.trainingLargeMinSprints ? P.trainingLargeWeeks : P.trainingMidWeeks)],
    ['goLive', 'Go Live', P.goLiveWeeks],
    ['postGoLive', 'Post Go-Live', P.postGoLiveWeeks],
  ];
  let cursor = 1;
  const phases = phaseWeeks.map(([key, label, weeks]) => {
    const p = { key, label, weeks, startWeek: cursor, endWeek: cursor + weeks - 1 };
    cursor += weeks; return p;
  });
  const totalWeeks = cursor - 1;
  const ph = k => phases.find(p => p.key === k);
  const buildStart = ph('build').startWeek, buildEnd = ph('build').endWeek, discoveryStart = ph('discovery').startWeek;

  // §8.3 header groups: one per phase, build split into Sprint 1..n
  const headerGroups = [];
  phases.forEach(p => {
    if (!p.weeks) return;
    if (p.key === 'build') {
      for (let s = 1; s <= sprints; s++) {
        const a = p.startWeek + (s - 1) * T.sprintLengthWeeks;
        headerGroups.push({ phaseKey: 'build', label: `Sprint ${s}`, startWeek: a, endWeek: a + T.sprintLengthWeeks - 1 });
      }
    } else headerGroups.push({ phaseKey: p.key, label: p.label, startWeek: p.startWeek, endWeek: p.endWeek });
  });

  // ---------------------------------------------------------------- §9 build lane staffing
  const loc = C.locationMap[deal.location];
  if (!loc) throw new Error(`Unknown location ${deal.location}`);
  const rows = [];
  const pushRow = (row) => rows.push(row);
  lanes.forEach(l => {
    l.resource = l.laneKind === 'developer' ? loc.developerLane : loc.consultantLane;
    l.fullTimeCount = buildWeeks > 0 ? floorSafe(l.scopedHours / (T.hoursPerFteWeek * buildWeeks)) : 0;
    l.fullTimeHrsPerWeek = l.fullTimeCount > 0 ? T.hoursPerFteWeek : 0;
    l.remainderHours = l.scopedHours - l.fullTimeCount * l.fullTimeHrsPerWeek * buildWeeks;
    l.partialHrsPerWeek = (l.remainderHours > EPS && buildWeeks > 0) ? band(l.remainderHours / buildWeeks, R) : 0;
    l.partialWeeks = l.partialHrsPerWeek ? Math.min(buildWeeks, Math.max(1, roundHalfUp(l.remainderHours / l.partialHrsPerWeek))) : 0;
    const tailPct = C.buildRoles.postBuildPct;
    l.fullTimePostBuildHrsPerWeek = (l.fullTimeCount > 0 && tailPct > 0) ? band(l.fullTimeHrsPerWeek * tailPct, R) : 0;
    const partialInFinalSprint = l.partialWeeks >= buildWeeks - T.sprintLengthWeeks + 1;
    l.partialPostBuildHrsPerWeek = (l.partialHrsPerWeek && tailPct > 0 && partialInFinalSprint) ? band(l.partialHrsPerWeek * tailPct, R) : 0;
    l.allocatedBuildHours = l.fullTimeCount * l.fullTimeHrsPerWeek * buildWeeks + l.partialHrsPerWeek * l.partialWeeks;
    l.varianceHours = l.allocatedBuildHours - l.scopedHours;
    if (l.varianceHours < -EPS) warnings.push({ code: 'LANE_SHORTFALL', message: `${l.platform} ${l.scopeRole}: ${-l.varianceHours} scoped hours not allocated (nearest rounding).`, detail: { platform: l.platform, role: l.scopeRole, hours: -l.varianceHours } });

    if (l.fullTimeCount > 0) pushRow({ roleKey: 'build', role: l.resource, platformLabel: l.platform, headcount: l.fullTimeCount, ruleType: 'build-fulltime',
      segments: [[buildStart, buildEnd, l.fullTimeCount * l.fullTimeHrsPerWeek], [buildEnd + 1, totalWeeks, l.fullTimeCount * l.fullTimePostBuildHrsPerWeek]] });
    if (l.partialHrsPerWeek > 0) pushRow({ roleKey: 'build', role: l.resource, platformLabel: l.fullTimeCount > 0 ? `${l.platform} (additional)` : l.platform, headcount: 1, ruleType: 'build-partial',
      segments: [[buildStart, buildStart + l.partialWeeks - 1, l.partialHrsPerWeek], [buildEnd + 1, totalWeeks, l.partialPostBuildHrsPerWeek]] });
  });

  // ---------------------------------------------------------------- §10 ratio roles
  const RR = C.ratioRoles;
  const ratio = (roleKey, role, platformLabel, baseHours, pct, startWeek, endWeek) => {
    const span = endWeek - startWeek + 1;
    if (!(baseHours > 0) || !(span > 0) || !(pct > 0)) return;
    const raw = pct * baseHours / span;
    const w = band(raw, R);
    if (raw > R.max + EPS) warnings.push({ code: 'RATIO_CAPPED', message: `${role} needs ${raw.toFixed(1)} h/wk; capped at ${R.max}.` });
    pushRow({ roleKey, role, platformLabel, headcount: 1, ruleType: 'ratio', segments: [[startWeek, endWeek, w]] });
  };
  ratio('projectManager', N.projectManager, 'All', totalBuildHours, RR.projectManagerPct, 1, totalWeeks);
  ratio('businessAnalyst', N.businessAnalyst, 'All', totalBuildHours, RR.businessAnalystPct, 1, totalWeeks);
  platforms.forEach(p => {
    const ph_ = lanes.filter(l => l.platform === p).reduce((a, l) => a + l.scopedHours, 0);
    if (p !== C.platformLabels.mulesoft && ph_ >= RR.solutionArchitectMinPlatformHours) ratio('solutionArchitect', N.solutionArchitect, p, ph_, RR.solutionArchitectPct, 1, totalWeeks);
  });
  if (roleTier >= 2) ratio('offshoreQa', N.offshoreQa, 'All', totalBuildHours, RR.offshoreQaPct, buildStart, totalWeeks);
  const muleDev = lanes.filter(l => l.platform === C.platformLabels.mulesoft && l.laneKind === 'developer').reduce((a, l) => a + l.scopedHours, 0);
  ratio('dataArchitectMulesoft', N.dataArchitect, C.platformLabels.mulesoft, muleDev, RR.dataArchitectMulesoftPct, buildStart, totalWeeks);
  ratio('changeManagement', N.changeManagement, 'All', changeMgmtHours, RR.changeManagementPct, 1, totalWeeks);

  // ---------------------------------------------------------------- §11 scoped role (Data Architect assessment) [OPEN DECISION D1]
  if (dataArchitectHours > 0) {
    const rate = C.scopedRoles.dataArchitectAssessmentHrsPerWeek;
    const weeks = ceilSafe(dataArchitectHours / rate);
    const end = Math.min(totalWeeks, discoveryStart + weeks - 1);
    if (discoveryStart + weeks - 1 > totalWeeks) warnings.push({ code: 'SCOPED_TRUNCATED', message: 'Data Architect assessment runs past project end; hours truncated.' });
    pushRow({ roleKey: 'dataArchitectAssessment', role: N.dataArchitect, platformLabel: 'Migration Assessment', headcount: 1, ruleType: 'scoped', segments: [[discoveryStart, end, rate]] });
  }

  // ---------------------------------------------------------------- §12 fixed roles
  const F = C.fixedRoles;
  const fixedRate = (low) => roleTier === 3 ? F.highHrsPerWeek : (roleTier === 2 ? F.mediumHrsPerWeek : low);
  const pRate = fixedRate(F.principalLowHrsPerWeek), tRate = fixedRate(F.technicalDirectorLowHrsPerWeek);
  if (pRate > 0) pushRow({ roleKey: 'principal', role: N.principal, platformLabel: 'All', headcount: 1, ruleType: 'fixed', segments: [[1, totalWeeks, pRate]] });
  if (tRate > 0) pushRow({ roleKey: 'technicalDirector', role: N.technicalDirector, platformLabel: 'All', headcount: 1, ruleType: 'fixed', segments: [[1, totalWeeks, tRate]] });

  // ---------------------------------------------------------------- §13 expand to weeks, cost, order
  const rates = C.rateCard || {};
  const missingRates = new Set();
  rows.forEach(r => {
    r.weeklyHours = [];
    for (let w = 1; w <= totalWeeks; w++) {
      let v = 0; r.segments.forEach(([a, b, h]) => { if (w >= a && w <= b) v += h; });
      r.weeklyHours.push(v);
    }
    r.totalHours = r.weeklyHours.reduce((a, b) => a + b, 0);
    r.billRate = rates[r.role] ?? null;
    if (r.billRate == null && r.totalHours > 0) missingRates.add(r.role);
    r.cost = r.totalHours * (r.billRate || 0);
  });
  if (missingRates.size) warnings.push({ code: 'MISSING_RATE', message: 'Staffed roles with no bill rate are costed at 0.', detail: [...missingRates] });

  const ORDER = ['principal', 'technicalDirector', 'projectManager', 'businessAnalyst', 'solutionArchitect', 'build', 'offshoreQa', 'dataArchitectMulesoft', 'dataArchitectAssessment', 'changeManagement'];
  const finalRows = rows.filter(r => r.totalHours > 0).map((r, i) => ({ ...r, _i: i }))
    .sort((a, b) => ORDER.indexOf(a.roleKey) - ORDER.indexOf(b.roleKey) || a._i - b._i)
    .map(({ _i, ...r }) => r);

  const hoursByWeek = Array.from({ length: totalWeeks }, (_, i) => finalRows.reduce((a, r) => a + r.weeklyHours[i], 0));
  const costByWeek = Array.from({ length: totalWeeks }, (_, i) => finalRows.reduce((a, r) => a + r.weeklyHours[i] * (r.billRate || 0), 0));
  const totalHours = finalRows.reduce((a, r) => a + r.totalHours, 0);
  const totalCost = finalRows.reduce((a, r) => a + r.cost, 0);

  return {
    configVersion: C.configVersion,
    derived: { totalBuildHours, largestLaneHours, changeMgmtHours, dataArchitectHours, derivedSize, size, complexityTier, sizeTier, roleTier,
      builders, sprints, buildWeeks, totalWeeks, contingencyPct },
    phases, headerGroups, lanes, rows: finalRows,
    totals: { hoursByWeek, costByWeek, totalHours, totalCost, contingency: totalCost * contingencyPct, totalCostWithContingency: totalCost * (1 + contingencyPct),
      staffedToBuildRatio: totalBuildHours > 0 ? totalHours / totalBuildHours : 0 },
    warnings,
  };
}

module.exports = { estimate, band, roundHalfUp };
