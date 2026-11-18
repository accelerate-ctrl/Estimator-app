# Estimator Version 2: Estimating Engine Specification

Document 11 of the handoff set. It specifies the full-estimate engine step by step, each step traced to the workbook cell it reproduces. The workbook is `sources/Estimating_Rule_Model.xlsx`, sha256 `9f714353…e6587`, and it is the only rule authority (decision D-AUTH). Build the engine from this document. Prove it with `tests/v2_golden_cases.json` and `tests/v2_golden_expected.json` (document 13 §3). No other engine in the repository or the prototype is a source.

**Departures from the workbook (amended 2026-11-17, PLAN §52/§53).** The workbook file is not changed and stays the rule authority. The application departs from it in two places only, both approved by the product owner (PLAN §52.2):
1. **The shared roles** (§7.2, §7.3), in two points recorded together: their base is the weekly build load, where Calc rows 77–86 use the base hours over the span; and their rounding is the nearest of `ratioRoles.bands`, where Calc rows 77–86 use Band (PLAN §52.3).
2. **The gates** G1–G5, which decide whether an estimate is produced at all (PLAN §52.4). They live in the calculation module, before the engine is called, and are specified in document 09 §4.1. The engine's contract is unchanged by them.

A hand adjustment of the staffing plan (PLAN §52.16) is the estimator's own change on top of what the rules produced. It is applied after the engine, in the calculation module (document 09 §4.2), and it is not a rule: the engine is never changed by an adjustment.

## 1. Contract

The engine is a pure function:

```
run(lines, deal, params, rates) -> result
```

- **Pure** means no database, clock or randomness. The same input gives the same output, so the test "same input twice gives identical output" holds by construction.
- **Implementation**: `backend/app/engine/` (Python, `decimal.Decimal` throughout, quantised only where this document says).
- **Exposure**: the API calls it in `calculate`, in the publish preview and in Try changes (document 09 §5). The frontend never calculates; Try changes calls the API.

| Input | Shape |
|---|---|
| lines | `[{id: uuid, line_no, platform: snap_platform, role: coalesce(chosen_role, snap_role) (the role in effect; migration 0028), hours: estimate.line_resolved_hours(line)}]` in line_no order. `hours` is the v1 resolved hours (adjusted hours if set, else tier hours × quantity) |
| deal | `{complexity: Low/Medium/High, risk: Low/Medium/High, newLogo: bool, location: Onshore/Nearshore/Offshore}` from the revision |
| params | `calculation_rule_version.params` of the active rule set (document 10 §4.1) |
| rates | `{staffing_role: {bill, cost}}` from `rate_card_rate` of the active card |

**Output** (amended 2026-11-17, PLAN §52/§53): `{lines[], lanes[], phases[8], rows[], checks[], totals, derived, fact_record}`. The fields are listed in §11 and map one-to-one to the tables of document 10.

## 2. Arithmetic rules (workbook equivalence)

| Name | Definition | Workbook |
|---|---|---|
| `roundHalfUp(x)` | Nearest integer, .5 rounds up (all values ≥ 0) | Excel `ROUND(x,0)` |
| `Band(x)` | `min(max_, max(min_, roundHalfUp(x / step) × step))` with `rounding.{step,min,max}` | `MIN(BandMax,MAX(BandMin,ROUND(x/BandStep,0)*BandStep))` |
| `nearestBand(x)` (amended 2026-11-17, PLAN §52/§53) | The value of `ratioRoles.bands` nearest to x, a tie going up. With the published bands (10, 20, 40): x < 15 gives 10; 15 ≤ x < 30 gives 20; x ≥ 30 gives 40. Used by the shared roles only (§7.2, §7.3) | None: a named departure from Calc rows 77–86, which use Band (PLAN §52.3) |
| `ceil`, `floor` | Mathematical | `ROUNDUP(x,0)`, `ROUNDDOWN(x,0)` / `INT` |
| Money | Revenue and cost per row = hours × rate, quantised to 0.01, half up, the way the result stores them (`numeric(14,2)`); the totals and the line trace are built from those stored figures, so Σ rows = total exactly. Contingency, revenue with contingency and the cost total are quantised to 0.01, half up (corrected 2026-11-17: this row said "exact"; the engine has kept cents per row since code review C-1) | Matrix `Grand_Cost`, `Grand_Cost_Cont` |
| Tier | Low or Small = 1, Medium = 2, High or Large = 3 | Calc B13, B14 |

Use `Decimal`. The JavaScript reference used an epsilon of 1e-9 on binary floats; `Decimal` needs none.

## 3. Step A: platform normalisation (decision MS)

Excel's `SUMIFS` matches text case-insensitively, so in the workbook "Mulesoft" is MuleSoft. The engine does the same, explicitly:

```
key(p)   = lower(collapse_spaces(trim(p)))
canon(p) = params.platforms.aliases[key(p)]
           else the c in params.platforms.canonical with lower(c) == key(p)
           else trim(p)                                   # unknown platform: kept as written
```

- Every line gets `normalized_platform = canon(snap_platform)`, and **every later step uses only the normalised platform**.
- The role is matched the way Excel's `SUMIFS` matches it (refinement 1): `key(snap_role) = lower(collapse_spaces(trim(snap_role)))` is compared with `key()` of P36–P39. No aliases; `snap_role` and `gsim.role` are never rewritten (decision MS: library roles are not changed). `" developer "`, `"DEVELOPER"` and `"Developer"` give identical output; `"Dev"` is `UNMAPPED_ROLE` (ENG-008).
- **The MuleSoft label is compared through the same key** (amended 2026-11-17, PLAN §52/§53; PLAN §52.6 row 1). A platform is MuleSoft when `key(normalized_platform) == key(params.platformLabels.mulesoft)`. The label is never compared exactly: saved as "Mulesoft" or with a trailing space it gives the same output as "MuleSoft". The label is not resolved through the aliases: publish validation requires it to be itself a canonical platform on the key and refuses an alias (document 10 §4.1), so a label validation accepts is always MuleSoft to the engine. Every use of P40 in §7.2 and §7.3 is this comparison. The MuleSoft Data Architect row carries the canonical platform name, whatever the spelling of the label.
- **Check `UNKNOWN_PLATFORM`** is raised when a line with hours > 0 has a normalised platform that is not in `canonical`. It lists the platforms and the line ids, and those lines still form their own lanes. In the workbook such hours would be "unmapped" (Calc B11) because the platform cannot be listed on Inputs B11:B16. That is the one place the engine is more generous than the workbook, and the check makes it visible.

**Why this is the MuleSoft fix.** The workbook special-cases MuleSoft by name (P40 `Lbl_Mule`):
- no Solution Architect (Calc D79:D84);
- a Data Architect at P12 × MuleSoft **Developer** lane hours (Calc D86). The application keeps the special case and the Developer-lane rule, on the lane's weekly build load (§7.2; amended 2026-11-17, PLAN §52/§53).

A worksheet import writes the raw platform text onto custom lines, so "Mulesoft" or "MuleSoft Anypoint Platform" failed an exact match and silently lost the Data Architect. LT-01 lost 50 h and $13,750 this way. Normalisation restores what Excel does. Nothing else about MuleSoft changes. The golden cases G-MS01..05 pin it.

## 4. Step B: routing (one rule per line)

| Condition, evaluated in order | route | Workbook |
|---|---|---|
| hours ≤ 0 | `none` | contributes nothing |
| role = `scopeRoleLabels.developer` (P36) | `lane:<platform>|developer` | Calc C37 = Lbl_Dev, E37 SUMIFS |
| role = `scopeRoleLabels.consultant` (P37) | `lane:<platform>|consultant` | Calc C38 = Lbl_Cons |
| role = `scopeRoleLabels.changeManagement` (P38) | `pool:cm` | Calc B9 |
| role = `scopeRoleLabels.dataArchitect` (P39), **any platform** | `pool:da` | Calc B10 (row 88, "rule under review") |
| otherwise | `excluded` | Calc B11 unmapped |

**Check `UNMAPPED_ROLE`** lists the excluded hours and roles. Those hours appear in scope but drive no staffing (workbook B11 "must be 0"). A scope line with the role Solution Architect or Architect is such a line: decision D12 and its route `pool:sa` were removed on 2026-11-18 (PLAN §52.4, §53.9 answer 9; the owner: "Follow the files but ensure to inform the person estimating of this decision and why and the outcome so that they can change the roles"). When any line is excluded the fact record carries one derived entry, `scope_not_counted` (branch `role_not_counted`; inputs `hours`, `lines`; params the four `scopeRoleLabels`, `staffing.roleNames.solutionArchitect`, `ratioRoles.solutionArchitectPct`; lines the excluded lines), from which the application tells the estimator what was left out and why.

## 5. Step C: lanes, pools, size, tier, contingency

1. Platforms are taken in first-appearance order over the lines with a `lane:` route; lane order follows from this. For each platform, the Developer lane comes before the Consultant lane, and a lane exists only if its hours > 0. In the workbook the order is `In_Platforms` order × (Dev, Cons), Calc rows 37–48. **Workbook limit**: 6 platforms. The engine has none (G-7P).
2. `lane.hours` = Σ hours of its lines (Calc E37). `totalBuild` = Σ lanes (B7). `largest` = max lane (B8, `H_Max`).
3. `cmHours` = Σ `pool:cm` (B9). `daHours` = Σ `pool:da` (B10).
4. `size` = Small if totalBuild < P17; Medium if ≤ P18; else Large (B12).
5. `roleTier` = max(tier(complexity), tier(size)) (B15).
6. `contingencyPct` = `params.contingencyPct[risk]` (B16).

## 6. Step D: builders, sprints, timeline

```
cap = P1 × P2                                         # hours one builder delivers per sprint
if largest = 0:  builders = 0, sprints = 0
else:
  rung = first ladder rung r (in order) with r.maxSprints = null or largest ≤ r.builders × cap × r.maxSprints
         (if none qualifies, the last rung)                                         # Calc B17
  builders = rung.builders
  sprints  = max(rung.minSprints, ceil(largest / (builders × cap)))                 # Calc B24 / P2
buildWeeks = sprints × P2                                                           # Calc B24
```

Phases are contiguous from week 1. A phase with 0 weeks starts and ends nowhere and is stored with NULL weeks (document 10 §4.8). Every week and sprint setting is a whole number; publish validation refuses a fractional one and the engine never truncates one (amended 2026-11-17, PLAN §52/§53; PLAN §52.10 rows 2 and 3). A rule set whose phases are all 0 weeks is valid: the project then has 0 weeks and no row is staffed.

| seq | key | label | weeks | Workbook |
|---|---|---|---|---|
| 1 | pre | Pre-Kick Off | P23 if newLogo and complexity = High, else P22 | Calc B21 ("Pre-Kickoff") |
| 2 | disc | Discovery & Refinement | `disc` = max(P24, floor(sprints / 2)) | B22 |
| 3 | s0 | Sprint 0 | P26 if sprints ≤ P25, else P27 | B23 |
| 4 | build | Build | buildWeeks | B24 |
| 5 | uat | UAT | disc + (P28 if complexity = High else 0) | B25 |
| 6 | train | Training & Prep | P30 if sprints ≤ P29; P32 if sprints > P31; else P33 | B26 |
| 7 | golive | Go Live | P34 | B27 |
| 8 | post | Post Go-Live | P35 | B28 ("Hypercare") |

The labels in this table are the scenario tester's and appear on screen. The workbook's labels "Pre-Kickoff" and "Hypercare" refer to the same phases. `totalWeeks` = end of phase 8 (Calc B30). `bS`, `bE` = Build start and end; `dS` = Discovery start.

## 7. Step E: staffing rows

Every row is a list of segments `(fromWeek, toWeek, hoursPerWeek)`. A week's hours are the sum of the segments covering it.

### 7.1 Build lanes (Calc rows 37–48 and 53–76, rule S1)

For each lane, using `loc = locationMap[deal.location]`:

```
resource = loc.developerLane or loc.consultantLane                                  # Calc D37/D38
ft       = buildWeeks > 0 ? floor(lane.hours / (P1 × buildWeeks)) : 0               # F37
ftRate   = ft > 0 ? P1 : 0                                                          # G37
rem      = lane.hours − ft × ftRate × buildWeeks                                    # H37
pRate    = rem > 0 and buildWeeks > 0 ? Band(rem / buildWeeks) : 0                  # I37
pWeeks   = pRate > 0 ? min(buildWeeks, max(1, roundHalfUp(rem / pRate))) : 0        # J37
ftTail   = ft > 0 and P6 > 0 ? Band(ftRate × P6) : 0                                # K37 (per person)
pTail    = pRate > 0 and P6 > 0 and pWeeks ≥ buildWeeks − P2 + 1 ? Band(pRate × P6) : 0   # L37
allocated = ft × ftRate × buildWeeks + pRate × pWeeks                               # M37
variance  = allocated − lane.hours                                                  # N37
```

- **Full-time row**, present when ft > 0:
  - key `lane:<p>|<kind>|ft`, role `resource`, platform `<p>`, headcount `ft`, type `Build, full-time`;
  - segments `(bS, bE, ft × ftRate)` and `(bE+1, totalWeeks, ft × ftTail)` (Calc row 53).
- **Part-time row**, present when pRate > 0:
  - key `…|pt`, headcount 1, type `Build, part-time`;
  - platform `<p> (additional)` if ft > 0, else `<p>`;
  - segments `(bS, bS+pWeeks−1, pRate)` and `(bE+1, totalWeeks, pTail)` (row 54).
- **Check `LANE_SHORTFALL`** when variance < 0 (D24: the workbook's rounding stays, and the check reports it).

### 7.2 Shared roles and Change Management (Calc rows 77–87) (amended 2026-11-17, PLAN §52/§53)

**The shared roles** are the five kinds of row of Calc rows 77–86: Project Manager, Business Analyst Consultant, Solution Architect (per platform, §7.3), Offshore QA and the MuleSoft Data Architect.

**Named departure from the workbook, 1 of 2: the base** (PLAN §52.3). Calc rows 77–86 compute a shared role's weekly hours from its base hours spread over its span. The application computes them from the **weekly build load**, flat across the same span.

**Named departure from the workbook, 2 of 2: the rounding** (PLAN §52.3). For these five rows only, Band is replaced by `nearestBand` (§2): the nearest of `ratioRoles.bands`, a tie going up. Every other row keeps the workbook's Band (P3–P5). One consequence: a shared role is never below the smallest band (10 hours a week as published), where the workbook's minimum is P4.

```
laneLoad(lane)   = lane.ft × lane.ftRate + lane.pRate            # Calc F37 × G37 + I37, rows 37–48 (§7.1)
weeklyBuildLoad  = Σ laneLoad over the lanes of the row's base     # the hours staffed on build rows in the first Build week, when every builder is on
weekly           = nearestBand(pct × weeklyBuildLoad)             # the same hours in every week of the span
```

A shared row exists only when its condition holds and its base > 0, its span > 0 and pct > 0: a role whose percentage or whose weekly build load is 0 is not staffed, and `nearestBand` is applied only to a value above 0. **Check `RATIO_CAPPED`** is raised when `pct × weeklyBuildLoad` is above the **highest band**: the share asks for more than the one person the rule staffs, and the role is held at that band. The threshold is the highest band, not P5 (publish validation keeps the highest band at or below P5, document 10 §4.1).

| Row (key) | role (staffing.roleNames) | base (lanes of the weekly build load) | pct | span (unchanged) | condition (unchanged) | Workbook row departed from |
|---|---|---|---|---|---|---|
| Project Manager (`pm`) | projectManager | all lanes | P8 | weeks 1..totalWeeks | totalBuild > 0 | row 78 |
| Business Analyst (`ba`) | businessAnalyst | all lanes | P7 | 1..totalWeeks | totalBuild > 0 | row 77 |
| Solution Architect (`sa|<p>`) | solutionArchitect | the lanes of platform p (§7.3) | P9 | 1..totalWeeks | p is not MuleSoft (P40, §3) and the platform's build hours ≥ P10 (§7.3) | rows 79–84 |
| Offshore QA (`qa`) | offshoreQa | all lanes | P11 | bS..totalWeeks | roleTier ≥ 2 | row 85 |
| Data Architect, MuleSoft (`damule`) | dataArchitect, platform `MuleSoft` | the MuleSoft **Developer** lane only (platform = P40 through the key of §3, kind developer) | P12 | bS..totalWeeks | that lane exists | row 86 |

P7–P9, P11 and P12 keep their values and their meaning as percentages. P10 stays the platform minimum, in build hours.

Worked example, the workbook's own pre-loaded one (one platform, Developer 320 h, Consultant 160 h, Medium, Low risk, Onshore): the Developer lane is one full-time builder at 40 h, the Consultant lane a part-timer at 20 h, so the weekly build load is 40 + 20 = 60; 25 % of it is 15, which is a tie and rounds up to 20. Each shared role is 20 h a week, where Calc rows 77–86 give 5.

**Change Management** (Calc row 87) is not a shared role and does not change. It keeps the workbook's formula and the workbook's Band:

| Row (key) | role | weekly hours | span | Workbook |
|---|---|---|---|---|
| Change Management (`cm`) | changeManagement | `Band(ratioRoles.changeManagementPct × cmHours / totalWeeks)` (Calc E87 = 1), provided cmHours > 0 | 1..totalWeeks | row 87; row type `Scoped hours, spread evenly` (Calc O87) |

`RATIO_CAPPED` is also raised for this row when `changeManagementPct × cmHours / totalWeeks > P5`.

**Check `MULESOFT_CONSULTANT`** is raised when any MuleSoft Consultant lane exists. Those hours are built in their own lane, but they do not drive the MuleSoft Data Architect, which follows the Developer lane only (row 86 `Lane_Roles = Lbl_Dev`). This is the workbook's behaviour, and the check makes it visible.

### 7.3 Solution Architect per platform (Calc rows 79–84) (amended 2026-11-17, PLAN §52/§53; decision D12 removed 2026-11-18, PLAN §53.9 answer 9)

The candidate platforms are the lane platforms in order. The row is a shared role (§7.2) and carries both named departures from Calc rows 79–84: its base is the platform's own weekly build load, and it is rounded by `nearestBand`. For platform p:

```
platHours = Σ lane.hours on p
platLoad  = Σ laneLoad over the lanes of p                                # §7.2: that platform's weekly build load
eligible  = p is not MuleSoft (P40, §3) and platHours > 0 and platHours ≥ P10   # Calc D79: no SA for MuleSoft; P10 minimum; 0 build hours give no share
if totalWeeks = 0: no row                                                 # a span of no weeks staffs no one, as in §7.2
if eligible: shared row  nearestBand(P9 × platLoad) for weeks 1..totalWeeks, type 'Share of build hours'
```

There is no scoped term. Until 2026-11-18 decision D12 made the row the larger of the share and the platform's scoped Solution Architect hours spread over the project; the owner removed it ("Follow the files…", §4). A scope line with the role Solution Architect or Architect is excluded (§4) and staffs nothing, on a platform with a lane or without one. Every Solution Architect week the rules produce is one of `ratioRoles.bands`.

Drivers: the lane lines of p. **Workbook parity**: the share departs from Calc rows 79–84 by the two points of §7.2, so the Solution Architect rows are no longer compared with the workbook. Their expected values in `v2_golden_expected.json` are worked from PLAN §52.3 by a calculation that shares no code with the engine (document 13 §14).

### 7.4 Scoped Data Architect, Migration Assessment (Calc row 88, rule S4)

This step applies only when daHours > 0:

```
rate  = P16;  weeks = ceil(daHours / rate);  end = min(totalWeeks, dS + weeks − 1)
row 'daa': role dataArchitect, platform 'Migration Assessment', type 'Scoped hours from Discovery week 1 (<distinct source platforms>)',
           segment (dS, end, rate)
```

**Check `SCOPED_TRUNCATED`** when `dS + weeks − 1 > totalWeeks`. The workbook marks this rule "under review" (open item OI-3), and it is applied as written.

### 7.5 Fixed roles (Calc rows 89–90, rule S3)

| Row (key) | roleTier 3 | roleTier 2 | roleTier 1 |
|---|---|---|---|
| Principal Consultant (`pc`) | P15 | P14 | P13 |
| Technical Director (`td`) | P15 | P14 | `fixedRoles.technicalDirectorLowHrsPerWeek` (Calc I90 = 0) |

Each row covers weeks 1..totalWeeks and is created only when its weekly hours are > 0. Drivers: the first non-empty set of build lines → routed lines (a route other than `excluded` and `none`) → all lines. Every stored row has at least one driver. When no line routes to a lane or a pool (an empty line set included), **check `NO_ROUTED_SCOPE`** is raised (non-blocking) and the fixed rows are still produced (ENG-007). The API never calculates an empty revision (409 `NO_LINES`), so an empty line set reaches the engine only in a test. From the gates (amended 2026-11-17, PLAN §52/§53; document 09 §4.1) the application also never asks the engine to price a scope with no build hours (gate G4) or with an unrecognised role (gate G2), so the ENG-007 result reaches the engine only in a test. The engine's behaviour here is unchanged.

## 8. Step F: weeks, ordering, rates

1. For each row, `weeks[w]` = Σ of its segments covering w, for w = 1..totalWeeks. `hours` = Σ weeks. **Rows with 0 hours are dropped.**
2. Order by role_key: principal, technicalDirector, projectManager, businessAnalyst, solutionArchitect, build, offshoreQa, dataArchitectMulesoft, dataArchitectAssessment, changeManagement. Within a role_key keep creation order. `seq` = 1..n.
3. Pricing:
   - `priced_as = staffing.pricedAs[role] or role`;
   - `bill_rate = rates[priced_as].bill` and `cost_rate = rates[priced_as].cost`;
   - a missing rate is 0, and the check `MISSING_RATE` or `MISSING_COST_RATE` is raised and lists the roles.
   - `revenue = hours × bill_rate`, `cost = hours × cost_rate`.

| row_key | Meaning |
|---|---|
| `pc`, `td` | Principal, Technical Director |
| `pm`, `ba` | Project Manager, Business Analyst |
| `sa|<platform>` | Solution Architect for a platform |
| `lane:<platform>|developer|ft` / `…|pt`, `lane:<platform>|consultant|ft` / `…|pt` | Build rows |
| `qa` | Offshore QA |
| `damule` | Data Architect for MuleSoft |
| `daa` | Data Architect, Migration Assessment |
| `cm` | Change Management |

## 9. Step G: totals and checks

```
staffedHours = Σ row.hours
revenue      = Σ row.revenue                      (before contingency; workbook Matrix Grand_Cost)
contingency  = q2(revenue × contingencyPct)
revenueWithContingency = q2(revenue × (1 + contingencyPct))     (workbook Grand_Cost_Cont)
cost         = q2(Σ row.cost)
margin       = revenueWithContingency > 0 ? (revenueWithContingency − cost) / revenueWithContingency : NULL
marginBeforeContingency = revenue > 0 ? (revenue − cost) / revenue : NULL
```

**Terminology warning.** The workbook calls bill-rate × hours "Cost" (Matrix `Grand_Cost`). Version 2 calls it **revenue**, and **cost** means hours × cost rate from the rate card (decision D22 as amended).

The engine's checks never block a calculation (D24). From 2026-11-17 the application applies five gates before the engine is called (D24 as amended, PLAN §52.4; document 09 §4.1); they are not engine checks, and the engine still names `UNKNOWN_PLATFORM`, `UNMAPPED_ROLE` and `NO_ROUTED_SCOPE` whenever it is run on such a scope (amended 2026-11-17, PLAN §52/§53). Behind the gates `UNMAPPED_ROLE` and `NO_ROUTED_SCOPE` cannot arise; `UNKNOWN_PLATFORM` can, for a line that is not a build line (gate G3 covers build lines), and is then an ordinary check. The checks are stored in `calculation_run.warnings` after the v1 line warnings, each as `{"source":"engine","code","text","lines":[uuid…]}`:

| Code | When |
|---|---|
| UNKNOWN_PLATFORM | §3 |
| UNMAPPED_ROLE | §4 |
| LANE_SHORTFALL | §7.1, one per lane |
| RATIO_CAPPED | §7.2 |
| MULESOFT_CONSULTANT | §7.2 |
| SCOPED_TRUNCATED | §7.4 |
| MISSING_RATE, MISSING_COST_RATE | §8 |
| NO_ROUTED_SCOPE | §7.5 |

## 10. Step H: traceability (decision D15)

For each row, take its driver lines with hours > 0 and set `base = Σ driver hours`. Each driver line receives `row.hours × line.hours / base` staffed hours, and the same share of the row's revenue and cost. If the drivers have 0 hours in total (every line 0 h), each of the n drivers receives `1/n` of the row (refinement 1). Each line sums what it receives from all rows.

**Rounding so the sums are exact.** Compute each share in `Decimal`, quantise it to 6 dp half up, and give the residual (row amount − Σ quantised shares) to the driver with the most hours (ties: lowest line_no). The per-line figures of `v2_golden_expected.json` and of the edge-case file follow this rule since 2026-11-17 (they were regenerated by an independent calculation of this section), so document 13 compares each line's staffed hours, revenue and cost exactly, at 6 decimals (ENG-001). The sums are compared exactly. Then for every run:
- Σ `line_allocation.staffed_hours` = staffedHours
- Σ revenue = revenue
- Σ cost = Σ row.cost
- Σ resolved_hours = scope hours

These equalities are exact, and §5 step 10 of document 10 asserts them.

## 11. Output to storage

| Engine output | Stored in |
|---|---|
| derived.size, roleTier, builders, sprints, buildWeeks, totalWeeks; totals; deal | `calculation_result` |
| phases | `calculation_result.phases`, `phase_allocation` |
| rows | `staffing_row`; each week with hours > 0 → `role_allocation` |
| lines (normalised platform, route, staffed hours, revenue, cost) + the line's snapshot and resolution | `line_allocation` |
| checks | `calculation_run.warnings` |
| lanes (amended 2026-11-17, PLAN §52/§53) | `calculation_result.lanes` (migration 0026, document 10 §4.10) |
| fact_record (amended 2026-11-17, PLAN §52/§53) | `calculation_result.fact_record` (migration 0026, document 10 §4.10) |

**Lanes** (amended 2026-11-17, PLAN §52/§53). The build lanes of §7.1 were computed and discarded; they are now part of the output, in lane order. Each lane is `{platform, kind, hours, resource, full_time, full_time_rate, part_time_rate, part_time_weeks, ft_tail, pt_tail, allocated, variance, weekly_load, lines}`: its scoped hours, the §7.1 values (ft, ftRate, pRate, pWeeks, ftTail, pTail, allocated, variance), its weekly build load (§7.2) and the ids of its lines. They feed the build-lane table on Results (scoped, full-time, additional, post-build, allocated, variance; document 12 §9.3).

**Fact record** (amended 2026-11-17, PLAN §52/§53; PLAN §52.8). The engine writes a fact record with the run (`backend/app/engine/facts.py`):

```
fact_record = {"derived": [entry, …], "rows": [entry, …], "absent": [entry, …]}
entry       = {"key", "rule", "branch", "params", "inputs", "lines"}
```

| Field | Content |
|---|---|
| key | For a derived value its name: `build_hours`, `size`, `role_tier`, `builders`, `sprints`, `phase:<key>` for each of the eight phases (`phase:pre` … `phase:post`), `total_weeks`, `contingency`. For a row, its `row_key` (§8) |
| rule | The rule that applied, by the section of this document that states it (for example `document 11 §7.2: shared role on the weekly build load`) |
| branch | Which branch of that rule applied, as a fixed word (table below) |
| params | `{dotted parameter path: the value read from the rule set}`: every parameter the rule read, with the value exactly as `params` holds it (for example `"ratioRoles.bands": [10, 20, 40]`) |
| inputs | `{name: number}`: the figures the rule worked from and what it gave (for a shared row `weekly_build_load`, `pct`, `share`, `weekly_hours`, `from_week`, `to_week`; every row also `hours` and `headcount`) |
| lines | The ids of the lines involved: the lines summed into a derived value, or the row's drivers (§7.3, §7.5, §10), in the row's own order: a lane's lines in line order, lanes in lane order, then the pool lines. Nothing depends on that order (§10 breaks ties on hours and `line_no`) |

"derived" holds one entry for each derived value, in the order build_hours, size, role_tier, builders, sprints, the eight phases, total_weeks, contingency. "rows" holds one entry for each row of the result, in the result's order, and none for a row that was not staffed. The record is plain JSON (numbers are int or float), so it is stored as `jsonb` without conversion. It is produced by the same pure function, so one input always gives the same record.

| Entry | Branches |
|---|---|
| build_hours | `lanes`, `none` |
| size | `small`, `medium`, `large` |
| role_tier | `complexity`, `size`, `equal` (which of the two tiers decided) |
| builders | `rung:<n>` (the ladder rung chosen, counted from 1), `none` |
| sprints | `hours` (the largest lane decides), `rung_minimum` (the rung's minimum decides), `none` |
| phase:pre | `standard`, `new_logo_high` |
| phase:disc | `minimum`, `half_the_sprints` |
| phase:s0 | `standard`, `large` |
| phase:build | `sprints`, `none` |
| phase:uat | `discovery`, `discovery_plus_high` |
| phase:train | `small`, `mid`, `large` |
| phase:golive, phase:post | `fixed` |
| total_weeks | `sum_of_the_phases` |
| contingency | `risk:<Low, Medium or High>` |
| build rows (§7.1) | `full_time`, `part_time_additional`, `part_time_only`, each with `+post_build` when the row has post-build hours |
| shared rows (§7.2) | `share`, `share_held_at_the_highest_band` |
| Solution Architect (§7.3) | `share`, `share_held_at_the_highest_band` |

A Solution Architect entry carries `platform_build_hours`, `weekly_build_load`, `pct`, `share` and `share_weekly`, and reads `ratioRoles.solutionArchitectPct` and `ratioRoles.bands`. For the description only (P13, QA review of P13; no result depends on them): the `builders` fact carries `smaller_team_builders`, `smaller_team_reach_hours` and `smaller_team_max_sprints` when a smaller team exists (what it finishes, so the description can say why it is not enough), and a lane row carries `part_time_gap_from_week` and `part_time_gap_to_week` when its part-time person stops before the last sprint and comes back after it; the application adds `chosen_roles` (the library lines that count as another role) to the stored record. The row staffed from scoped hours (Change Management) also carries `scoped_hours_not_staffed`: the scoped hours less the hours staffed, never below 0. No entry names a figure of a rule that did not apply.
| Change Management | `spread`, `capped` |
| Data Architect assessment (§7.4) | `fits`, `truncated` |
| fixed roles (§7.5) | `low`, `medium`, `high` |

**Absent roles** (added 2026-11-18, QA review of P8, D5). "absent" holds one entry, of the same six fields, for each role the rules could have staffed on this scope and did not, keyed as its row would have been:

| Key | Branch | When |
|---|---|---|
| `qa` | `role_tier_low` | there is a build and the role tier is below Medium |
| `pc`, `td` | `no_hours_at_this_tier` | the rule set gives the fixed role 0 hours a week at this role tier |
| `sa|<platform>` | `below_minimum`, `mulesoft` | the platform has a build lane, no scoped Architect hours, and is under P10 or is the MuleSoft platform |
| `damule` | `consultant_only` | MuleSoft has a Consultant lane and no Developer lane |

**Figures added for the description** (same date). So that no sentence states a figure the application had to compute: `builders` carries `team_reach_hours` (the most hours the chosen team finishes within its sprints; null for the largest team) and `hours_per_builder_sprint`; `phase:disc` carries `half_the_sprints`; `phase:uat` carries `discovery_weeks`, the length Discovery has in this run, and no longer lists `phases.discoveryMinWeeks` (UAT follows Discovery's length, not its minimum; Calc B25); a build row carries `full_time_hours`, `part_time_hours`, `unstaffed_hours`, `overstaffed_hours`, `post_build_from_week`, `post_build_to_week`, `post_build_weeks` and `builders`.

The description on Results is built from the fact record only, by fixed templates in the application; no language model is used (document 09 §4.3). The engine writes no sentences.

**What the application adds to the stored record.** The engine's record has the two lists above and nothing else. When the estimator's staffing adjustments were applied after the engine, the calculation module stores the record with a third key, `adjustments` (document 09 TRD-V2-ADJ-011): the rules' own figures for the adjusted rows and the totals the rules gave. The engine never sees an adjustment. When a library line's hours were set by hand, the calculation module adds a fourth key, `line_adjustments` (document 09 TRD-V2-DSC-008): `lines` (each such line's id, number, name, the library's hours for its tier and quantity, its hours now and the reason as entered), and, when every such line has library hours, `without` and `with`: scope hours, staffed hours, revenue and total weeks of the engine run on the same lines at the library's hours, and of the run as calculated. The second run is the same pure function on other hours; nothing of it is stored but these four figures.

## 12. What is deliberately not in the engine

- **Size override.** Size is derived (B3), so reference test T10 "Medium size by override" produces the workbook value: 800 staffed hours.
- **Rule exceptions per estimate.** The parameters change only in the Admin Console (ADM).
- **Rate edits per estimate.**
- **Calendar dates.** The timeline is in weeks.
- **Role relabelling of library items.** Decision MS: no relabelling.
- **The gates, the staffing adjustments and the "Include contingency" tick** (amended 2026-11-17, PLAN §52/§53). The gates run before the engine, the adjustments are applied after it, and the tick changes what is shown and not what is calculated. All three live in the calculation module (document 09 §4.1, §4.2, §7). The engine stays a pure function of `(lines, deal, params, rates)`.
