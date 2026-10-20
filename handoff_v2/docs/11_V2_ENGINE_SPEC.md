# Estimator Version 2: Estimating Engine Specification

Document 11 of the handoff set. It specifies the full-estimate engine step by step, each step traced to the workbook cell it reproduces. The workbook is `sources/Estimating_Rule_Model.xlsx`, sha256 `9f714353…e6587`, and it is the only rule authority (decision D-AUTH). Build the engine from this document. Prove it with `tests/v2_golden_cases.json` and `tests/v2_golden_expected.json` (document 13 §3). No other engine in the repository or the prototype is a source.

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
| lines | `[{id: uuid, line_no, platform: snap_platform, role: snap_role, hours: estimate.line_resolved_hours(line)}]` in line_no order. `hours` is the v1 resolved hours (adjusted hours if set, else tier hours × quantity) |
| deal | `{complexity: Low/Medium/High, risk: Low/Medium/High, newLogo: bool, location: Onshore/Nearshore/Offshore}` from the revision |
| params | `calculation_rule_version.params` of the active rule set (document 10 §4.1) |
| rates | `{staffing_role: {bill, cost}}` from `rate_card_rate` of the active card |

**Output**: `{lines[], lanes[], phases[8], rows[], checks[], totals, derived}`. The fields are listed in §11 and map one-to-one to the tables of document 10.

## 2. Arithmetic rules (workbook equivalence)

| Name | Definition | Workbook |
|---|---|---|
| `roundHalfUp(x)` | Nearest integer, .5 rounds up (all values ≥ 0) | Excel `ROUND(x,0)` |
| `Band(x)` | `min(max_, max(min_, roundHalfUp(x / step) × step))` with `rounding.{step,min,max}` | `MIN(BandMax,MAX(BandMin,ROUND(x/BandStep,0)*BandStep))` |
| `ceil`, `floor` | Mathematical | `ROUNDUP(x,0)`, `ROUNDDOWN(x,0)` / `INT` |
| Money | Revenue and cost per row = hours × rate, exact. Contingency, revenue with contingency, and the totals are quantised to 0.01, half up | Matrix `Grand_Cost`, `Grand_Cost_Cont` |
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
- The role is matched the way Excel's `SUMIFS` matches it (refinement 1): `key(snap_role) = lower(collapse_spaces(trim(snap_role)))` is compared with `key()` of P36–P39 and of `staffing.solutionArchitectScopeLabels`. No aliases; `snap_role` and `gsim.role` are never rewritten (decision MS: library roles are not changed). `" developer "`, `"DEVELOPER"` and `"Developer"` give identical output; `"Dev"` is `UNMAPPED_ROLE` (ENG-008).
- **Check `UNKNOWN_PLATFORM`** is raised when a line with hours > 0 has a normalised platform that is not in `canonical`. It lists the platforms and the line ids, and those lines still form their own lanes. In the workbook such hours would be "unmapped" (Calc B11) because the platform cannot be listed on Inputs B11:B16. That is the one place the engine is more generous than the workbook, and the check makes it visible.

**Why this is the MuleSoft fix.** The workbook special-cases MuleSoft by name (P40 `Lbl_Mule`):
- no Solution Architect (Calc D79:D84);
- a Data Architect at P12 × MuleSoft **Developer** lane hours (Calc D86).

A worksheet import writes the raw platform text onto custom lines, so "Mulesoft" or "MuleSoft Anypoint Platform" failed an exact match and silently lost the Data Architect. LT-01 lost 50 h and $13,750 this way. Normalisation restores what Excel does. Nothing else about MuleSoft changes. The golden cases G-MS01..05 pin it.

## 4. Step B: routing (one rule per line)

| Condition, evaluated in order | route | Workbook |
|---|---|---|
| hours ≤ 0 | `none` | contributes nothing |
| role = `scopeRoleLabels.developer` (P36) | `lane:<platform>|developer` | Calc C37 = Lbl_Dev, E37 SUMIFS |
| role = `scopeRoleLabels.consultant` (P37) | `lane:<platform>|consultant` | Calc C38 = Lbl_Cons |
| role = `scopeRoleLabels.changeManagement` (P38) | `pool:cm` | Calc B9 |
| role = `scopeRoleLabels.dataArchitect` (P39), **any platform** | `pool:da` | Calc B10 (row 88, "rule under review") |
| role ∈ `staffing.solutionArchitectScopeLabels` | `pool:sa|<platform>` | (D12; not in the workbook) |
| otherwise | `excluded` | Calc B11 unmapped |

**Check `UNMAPPED_ROLE`** lists the excluded hours and roles. Those hours appear in scope but drive no staffing (workbook B11 "must be 0").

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

Phases are contiguous from week 1. A phase with 0 weeks starts and ends nowhere and is stored with NULL weeks (document 10 §4.8).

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

### 7.2 Ratio roles (Calc rows 77–87)

A ratio row has weekly hours `Band(pct × base / span)` over its span, provided base > 0, span > 0 and pct > 0. **Check `RATIO_CAPPED`** is raised when `pct × base / span > P5`.

| Row (key) | role (staffing.roleNames) | base | pct | span | Workbook |
|---|---|---|---|---|---|
| Project Manager (`pm`) | projectManager | totalBuild | P8 | weeks 1..totalWeeks | row 78 |
| Business Analyst (`ba`) | businessAnalyst | totalBuild | P7 | 1..totalWeeks | row 77 |
| Solution Architect (`sa|<p>`) | solutionArchitect | §7.3 | P9 | 1..totalWeeks | rows 79–84 |
| Offshore QA (`qa`), **only if roleTier ≥ 2** | offshoreQa | totalBuild | P11 | bS..totalWeeks | row 85 |
| Data Architect, MuleSoft (`damule`) | dataArchitect, platform `MuleSoft` | Σ hours of lanes with platform = P40 **and kind developer** | P12 | bS..totalWeeks | row 86 |
| Change Management (`cm`) | changeManagement | cmHours | `ratioRoles.changeManagementPct` (Calc E87 = 1) | 1..totalWeeks | row 87; row type `Scoped hours, spread evenly` (Calc O87) |

**Check `MULESOFT_CONSULTANT`** is raised when any MuleSoft Consultant lane exists. Those hours are built in their own lane, but they do not drive the MuleSoft Data Architect, which counts Developer hours only (row 86 `Lane_Roles = Lbl_Dev`). This is the workbook's behaviour, and the check makes it visible.

### 7.3 Solution Architect per platform (Calc rows 79–84, plus D12)

The candidate platforms are the lane platforms in order, followed by any platform that has `pool:sa` lines but no lane (D12). For platform p:

```
platHours = Σ lane.hours on p
eligible  = p ≠ P40 and platHours > 0 and platHours ≥ P10               # Calc D79: no SA for MuleSoft; P10 minimum; 0 build hours give no share (I79)
scoped    = Σ hours of pool:sa|p lines                                   # D12
if scoped = 0:
    if eligible: ratio row  Band(P9 × platHours / totalWeeks) for weeks 1..totalWeeks, type 'Share of build hours'
else:                                                                     # D12
    wR = eligible ? Band(P9 × platHours / totalWeeks) : 0
    wS = Band(scoped / totalWeeks)                                        # RATIO_CAPPED when scoped / totalWeeks > P5 (the scoped hours cannot fit the band)
    one row, weekly max(wR, wS), weeks 1..totalWeeks, type 'Scoped hours' if wS ≥ wR else 'Share of build hours'
```

Drivers: the lane lines of p plus the `pool:sa|p` lines. **Workbook parity**: with no scoped Solution Architect lines (every workbook-representable case), D12 changes nothing. G-D12a and G-D12b are checked against the workbook with D12 switched off, and against this rule with it on.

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

Each row covers weeks 1..totalWeeks and is created only when its weekly hours are > 0. Drivers: the first non-empty set of build lines → routed lines (a route other than `excluded` and `none`) → all lines. Every stored row has at least one driver. When no line routes to a lane or a pool (an empty line set included), **check `NO_ROUTED_SCOPE`** is raised (non-blocking) and the fixed rows are still produced (ENG-007). The API never calculates an empty revision (409 `NO_LINES`), so an empty line set reaches the engine only in a test.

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

Checks never block a calculation (D24). They are stored in `calculation_run.warnings` after the v1 line warnings, each as `{"source":"engine","code","text","lines":[uuid…]}`:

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

**Rounding so the sums are exact.** Compute each share in `Decimal`, quantise it to 6 dp half up, and give the residual (row amount − Σ quantised shares) to the driver with the most hours (ties: lowest line_no). The per-line figures of `v2_golden_expected.json` are the exact shares rounded for display, so a line's staffed hours may differ from the engine's by up to 1e-6 and its revenue by less than a cent; document 13 compares lines at 1e-4 and 0.01 (ENG-001). The sums are compared exactly. Then for every run:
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

## 12. What is deliberately not in the engine

- **Size override.** Size is derived (B3), so reference test T10 "Medium size by override" produces the workbook value: 800 staffed hours.
- **Rule exceptions per estimate.** The parameters change only in the Admin Console (ADM).
- **Rate edits per estimate.**
- **Calendar dates.** The timeline is in weeks.
- **Role relabelling of library items.** Decision MS: no relabelling.
