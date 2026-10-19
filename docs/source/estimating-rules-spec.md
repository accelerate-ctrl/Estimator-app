# Estimating Rules Model: Build Spec

Config version: `2026-10-16`. Owner: Sam (Zennify pre-sales solution architecture).

This spec defines how the estimating app turns scoped hours into a timeline, a staffing matrix, and a cost. Every number lives in configuration. Every rule is deterministic: the same scope, deal settings, and config always produce the same output.

## 0. What's in this package

| File | Purpose |
|---|---|
| `estimating-rules-spec.md` | This document. The rules, data contracts, validation, and open decisions. |
| `estimating-config.default.json` | Default configuration. Every tunable value in the model. |
| `estimating-engine.reference.js` | Reference implementation as one pure function, `estimate(input, config)`. Port it; don't call it from production. |
| `estimating-golden-tests.json` | 10 test cases with exact expected outputs. Your port is correct when all of them pass. |
| `run-golden-tests.reference.js` | Runs the golden tests against the reference engine (`node run-golden-tests.reference.js`). A template for the app's own test suite. |

The scenario tester artifact uses the same logic. All 10 golden cases match it.

**Instructions for the coding agent:**
1. Implement `estimate(input, config)` in the app's language from §3 to §13, using the reference JS as the source of truth where this document is ambiguous.
2. Store config as versioned data, not code (§16).
3. Make the golden tests pass before building UI.
4. Do not implement anything marked OPEN in §18 beyond the current behaviour without confirming with Sam.

---

## 1. Glossary

| Term | Meaning |
|---|---|
| Scope line | One row of the estimate's scope (one scope item). Has a platform, a role, and hours. |
| Lane | Platform × build role (Developer or Consultant). For example, "FSC Developer". |
| Build hours | Hours on Developer or Consultant scope lines. Only build hours drive the timeline. |
| Largest lane | The lane with the most build hours. It sets the build duration. |
| Builder | A person working a lane. The ladder (§7) decides how many builders the largest lane gets. |
| Band | The rounding function used for every weekly allocation (§3.2). |
| Post-build | All weeks after the last build sprint: UAT, Training & Prep, Go Live, Post Go-Live. |
| Role tier | 1, 2, or 3. The higher of the complexity tier and the size tier. Drives Principal, TD, and QA. |

---

## 2. Inputs

### 2.1 Scope lines

Read from the app's estimate lines. One record per line:

| Field | Source (current export column) | Notes |
|---|---|---|
| `platform` | Platform | Trimmed text. Must match exactly across lines (case-sensitive). |
| `role` | Role | Trimmed text. Classified by §4. |
| `hours` | Resolved Hours | Number ≥ 0. Use Resolved Hours, the post-adjustment value. |

Hours are summed by platform and role before any rule runs. Line-level detail (scope item, estimating factor, offering) does not affect the calculation.

### 2.2 Deal settings

| Field | Values | Current export label | Used by |
|---|---|---|---|
| `complexity` | Low, Medium, High | Overall complexity | Pre-kickoff, UAT, role tier |
| `sizeOverride` | null, Small, Medium, Large | Overall size | Role tier. null means derive from hours (§6). See D5. |
| `risk` | Low, Medium, High | Risk level (reference only) | Contingency %. The export calls this "reference only"; it now drives contingency. See D6. |
| `newLogo` | true / false | New logo client (Yes/No) | Pre-kickoff |
| `location` | Onshore, Nearshore, Offshore | Delivery location | Which resource fills each build lane (§9.1) |

---

## 3. Numeric conventions

### 3.1 Rounding primitives

All hours are positive. Use an epsilon of `1e-9` to absorb floating-point noise.

```
roundHalfUp(x) = floor(x + 0.5 + 1e-9)     // 2.5 -> 3, 2.4999999999 -> 2
ceilSafe(x)    = ceil(x - 1e-9)            // 4.0000000001 -> 4
floorSafe(x)   = floor(x + 1e-9)           // 0.9999999999 -> 1
```

Do not use banker's rounding. Several languages do this by default, including Python's `round()` and C#'s `Math.Round`. Check yours.

### 3.2 Band

Every weekly allocation, except the full-time build rate and the fixed roles, goes through Band:

```
Band(x) = min(rounding.max, max(rounding.min, roundHalfUp(x / rounding.step) * rounding.step))
```

Defaults are step 5, min 5, max 40. Examples: 2 → 5, 7.4 → 5, 7.5 → 10, 12.5 → 15, 44 → 40.

Call Band only when the value is greater than 0. A role whose base is 0 is not staffed at all; it does not get the minimum.

---

## 4. Scope classification

Each scope line's role is matched against `scopeRoleLabels`:

| Label (default) | Category | Effect |
|---|---|---|
| `Developer` | Build | Goes into a Developer lane for its platform |
| `Consultant` | Build | Goes into a Consultant lane for its platform |
| `Change Management Consultant` | Scoped: change management | Total feeds the Change Management role (§10) |
| `Data Architect` | Scoped: data architect | Total feeds the Data Architect assessment role (§11, OPEN D1) |
| anything else | Unrecognised | Excluded from every calculation. Raises `UNMAPPED_ROLE`. |

Build lines with a blank platform are excluded and raise `BLANK_PLATFORM`.

---

## 5. Lanes

- `platforms` = distinct platforms on build lines, in order of first appearance.
- For each platform, create a Developer lane and a Consultant lane. Keep only lanes with hours > 0.
- `totalBuildHours` = sum of all lane hours.
- `largestLaneHours` = the maximum lane hours.
- `changeMgmtHours` and `dataArchitectHours` = sums of the scoped lines (§4).

---

## 6. Size, tier, contingency

```
derivedSize = Small  if totalBuildHours <  size.smallBelowHours   (400)
              Medium if totalBuildHours <= size.mediumUpToHours   (1200)
              Large  otherwise
size        = sizeOverride ?? derivedSize        // warn SIZE_OVERRIDE_MISMATCH if they differ

tier(Low|Small)=1, tier(Medium)=2, tier(High|Large)=3
roleTier    = max(tier(complexity), tier(size))
contingencyPct = contingencyPct[risk]
```

---

## 7. Builder ladder → sprints

The ladder is an ordered list of rungs: `{builders, minSprints, maxSprints}`. Defaults:

| builders | minSprints | maxSprints |
|---|---|---|
| 1 | 0 | 4 |
| 2 | 3 | 6 |
| 3 | 6 | null (no limit) |

Algorithm (only when `largestLaneHours > 0`; otherwise builders = 0 and sprints = 0):

```
hrsPerSprintPerBuilder = time.hoursPerFteWeek * time.sprintLengthWeeks          // 80
rung    = first rung where maxSprints is null
          OR largestLaneHours <= rung.builders * hrsPerSprintPerBuilder * rung.maxSprints
          (if none qualify, use the last rung)
builders = rung.builders
sprints  = max(rung.minSprints, ceilSafe(largestLaneHours / (builders * hrsPerSprintPerBuilder)))
buildWeeks = sprints * time.sprintLengthWeeks
```

Reference points: 320 h gives 1 builder, 4 sprints. 321 h gives 2 builders, 3 sprints. 960 h gives 2 builders, 6 sprints. 961 h gives 3 builders, 6 sprints. 2,000 h gives 3 builders, 9 sprints.

The ladder applies to the largest lane only. Other lanes use the same build weeks and staff themselves by §9.

---

## 8. Phases and weeks

### 8.1 Phase lengths (in this order)

| # | key | Label | Weeks |
|---|---|---|---|
| 1 | preKickoff | Pre-Kick Off | `preKickoffWeeksNewLogoHigh` (2) if newLogo AND complexity = High, else `preKickoffWeeks` (1) |
| 2 | discovery | Discovery & Refinement | `max(discoveryMinWeeks, floorSafe(sprints / 2))` |
| 3 | sprint0 | Sprint 0 | `sprint0Weeks` (1) if sprints ≤ `sprint0Threshold` (6), else `sprint0WeeksLarge` (2) |
| 4 | build | Build | `buildWeeks` (§7) |
| 5 | uat | UAT | discovery weeks + (`uatExtraWeeksHigh` if complexity = High) |
| 6 | training | Training & Prep | `trainingSmallWeeks` (1) if sprints ≤ 3; `trainingLargeWeeks` (3) if sprints > 8; else `trainingMidWeeks` (2) |
| 7 | goLive | Go Live | `goLiveWeeks` (1) |
| 8 | postGoLive | Post Go-Live | `postGoLiveWeeks` (2) |

There is no hardening phase. It was removed deliberately.

### 8.2 Week numbering

Weeks are numbered from 1 and are contiguous. Each phase gets `startWeek` and `endWeek`, both inclusive; a phase with 0 weeks gets `endWeek = startWeek - 1` and is skipped in display. `totalWeeks` is the last week number.

### 8.3 Header groups (for the matrix display)

There is one header group per non-empty phase, except Build, which is split into `Sprint 1 … Sprint n`, each `sprintLengthWeeks` wide. This reproduces the current app's layout: Pre-Kick Off | Discovery & Refinement | Sprint 0 | Sprint 1 | … | UAT | Training & Prep | Go Live | Post Go-Live.

---

## 9. Build lane staffing

### 9.1 Resource for a lane

`locationMap[location].developerLane` or `.consultantLane`:

| Location | Developer lane | Consultant lane |
|---|---|---|
| Onshore | Developer | Consultant |
| Nearshore | Nearshore Developer | Nearshore Config Specialist |
| Offshore | Offshore Developer | Offshore Developer (confirmed intentional) |

### 9.2 Algorithm (per lane, with BW = buildWeeks and H = hoursPerFteWeek)

```
fullTimeCount         = floorSafe(scopedHours / (H * BW))           // people at H every build week
remainder             = scopedHours - fullTimeCount * H * BW
partialHrsPerWeek     = remainder > 0 ? Band(remainder / BW) : 0     // one extra person
partialWeeks          = partialHrsPerWeek > 0 ? min(BW, max(1, roundHalfUp(remainder / partialHrsPerWeek))) : 0
                        // partial person starts at the first build week and runs only the weeks needed

// Post-build ("tail")
fullTimePostBuild     = fullTimeCount > 0 ? Band(H * postBuildPct) : 0                    // per person
partialInFinalSprint  = partialWeeks >= BW - sprintLengthWeeks + 1
partialPostBuild      = partialHrsPerWeek > 0 AND partialInFinalSprint ? Band(partialHrsPerWeek * postBuildPct) : 0
(if postBuildPct = 0, both are 0)

allocatedBuildHours   = fullTimeCount * H * BW + partialHrsPerWeek * partialWeeks
varianceHours         = allocatedBuildHours - scopedHours               // < 0 raises LANE_SHORTFALL
```

### 9.3 Matrix rows produced by a lane

| Row | When | Platform label | Headcount | Build weeks | Post-build weeks |
|---|---|---|---|---|---|
| Full-time | fullTimeCount > 0 | platform | fullTimeCount | fullTimeCount × H | fullTimeCount × fullTimePostBuild |
| Partial | partialHrsPerWeek > 0 | platform, or "platform (additional)" if a full-time row exists | 1 | partialHrsPerWeek for weeks buildStart … buildStart + partialWeeks − 1 | partialPostBuild |

Nearest rounding can leave a few scoped hours unallocated. This is accepted behaviour; it is surfaced as a warning, not corrected.

---

## 10. Ratio roles

Formula: `weekly = Band(pct × baseHours / spanWeeks)`, flat across the span. A role is staffed only if `baseHours > 0`, `pct > 0`, and the span has at least 1 week. If the unrounded value exceeds `rounding.max`, it is capped and raises `RATIO_CAPPED` (OPEN D7).

| Staffed role | Platform label | Condition | Base hours | pct (config) | Span |
|---|---|---|---|---|---|
| Project Manager | All | always | totalBuildHours | projectManagerPct (25%) | week 1 → end |
| Business Analyst Consultant | All | always | totalBuildHours | businessAnalystPct (25%) | week 1 → end |
| Solution Architect (one per platform) | platform | platform ≠ MuleSoft AND platform build hours ≥ solutionArchitectMinPlatformHours (80) | that platform's build hours | solutionArchitectPct (25%) | week 1 → end |
| Offshore QA | All | roleTier ≥ 2 | totalBuildHours | offshoreQaPct (25%) | first build week → end |
| Data Architect | MuleSoft | MuleSoft Developer lane exists | MuleSoft Developer lane hours | dataArchitectMulesoftPct (25%) | first build week → end |
| Change Management Consultant | All | changeMgmtHours > 0 | changeMgmtHours | changeManagementPct (100%) | week 1 → end |

Change Management spreads its scoped hours evenly across the whole project at the nearest band. The total can land slightly above or below scope.

---

## 11. Scoped role: Data Architect assessment (OPEN D1)

Current behaviour, kept until D1 is decided:

```
if dataArchitectHours > 0:
  rate  = scopedRoles.dataArchitectAssessmentHrsPerWeek   (20)
  weeks = ceilSafe(dataArchitectHours / rate)
  span  = discovery.startWeek → min(totalWeeks, discovery.startWeek + weeks - 1)   // truncation raises SCOPED_TRUNCATED
  row   = Data Architect, platform label "Migration Assessment", rate per week across span
```

---

## 12. Fixed roles

Flat weekly hours from week 1 to the end. Not banded.

| Staffed role | Tier 1 (Low/Small) | Tier 2 (Medium) | Tier 3 (High/Large) |
|---|---|---|---|
| Principal Consultant | principalLowHrsPerWeek (5) | mediumHrsPerWeek (5) | highHrsPerWeek (10) |
| Technical Director | technicalDirectorLowHrsPerWeek (0) | mediumHrsPerWeek (5) | highHrsPerWeek (10) |

A role with 0 hours per week is not staffed.

---

## 13. Matrix assembly and cost

1. Each row is defined by segments `[startWeek, endWeek, hrsPerWeek]`. `weeklyHours[w]` = the sum of the segments covering week w, for w = 1 … totalWeeks.
2. Drop rows whose total hours are 0.
3. **Row order:** Principal Consultant, Technical Director, Project Manager, Business Analyst Consultant, Solution Architect(s), build rows (lane order from §5, full-time before partial), Offshore QA, Data Architect (MuleSoft), Data Architect (assessment), Change Management Consultant.
4. **Cost:**
   - `billRate = rateCard[row.role]`. The lookup is by exact staffed role name.
   - A missing rate costs 0 and raises `MISSING_RATE`.
   - `row.cost = totalHours × billRate`.
5. **Totals:**
   - `hoursByWeek` and `costByWeek` (column sums).
   - `totalHours` and `totalCost`.
   - `contingency = totalCost × contingencyPct`, and `totalCostWithContingency`.
   - `staffedToBuildRatio = totalHours / totalBuildHours`.

---

## 14. Output contract

```jsonc
{
  "configVersion": "2026-10-16",
  "derived": { "totalBuildHours", "largestLaneHours", "changeMgmtHours", "dataArchitectHours",
               "derivedSize", "size", "complexityTier", "sizeTier", "roleTier",
               "builders", "sprints", "buildWeeks", "totalWeeks", "contingencyPct" },
  "phases":       [{ "key", "label", "weeks", "startWeek", "endWeek" }],
  "headerGroups": [{ "phaseKey", "label", "startWeek", "endWeek" }],
  "lanes":        [{ "platform", "laneKind", "scopeRole", "resource", "scopedHours", "fullTimeCount", "fullTimeHrsPerWeek",
                     "remainderHours", "partialHrsPerWeek", "partialWeeks", "fullTimePostBuildHrsPerWeek",
                     "partialPostBuildHrsPerWeek", "allocatedBuildHours", "varianceHours" }],
  "rows":         [{ "roleKey", "role", "platformLabel", "headcount", "ruleType", "segments",
                     "weeklyHours": [..], "totalHours", "billRate", "cost" }],
  "totals":       { "hoursByWeek": [..], "costByWeek": [..], "totalHours", "totalCost",
                    "contingency", "totalCostWithContingency", "staffedToBuildRatio" },
  "warnings":     [{ "code", "message", "detail" }]
}
```

`ruleType` is one of `build-fulltime`, `build-partial`, `ratio`, `scoped`, `fixed`. It is useful in the UI to explain where a row's hours came from.

---

## 15. Warnings

Warnings never stop the calculation. Show them next to the estimate.

| Code | Trigger | Suggested UI text |
|---|---|---|
| `UNMAPPED_ROLE` | Scope hours with a role not in §4 | "X hours have a role the estimate rules don't use (role names). Change the role or add it to the rules." |
| `BLANK_PLATFORM` | Build hours with no platform | "X build hours have no platform and were left out." |
| `LANE_SHORTFALL` | Lane variance < 0 | "Rounding leaves X hours of {platform} {role} unallocated." |
| `RATIO_CAPPED` | A ratio role needs more than rounding.max per week | "{role} needs N h/wk; capped at 40." |
| `SCOPED_TRUNCATED` | Data Architect assessment runs past the project end | "Data Architect assessment hours don't fit before the project ends." |
| `SIZE_OVERRIDE_MISMATCH` | sizeOverride ≠ derivedSize | "Size is set to X but the hours say Y." |
| `MISSING_RATE` | A staffed role has no bill rate | "No bill rate for: roles. Cost is understated." |

---

## 16. Configuration

### 16.1 Storage and versioning

- Store config as a versioned record (`configVersion` plus JSON). Admins edit the values; code reads them.
- Each estimate revision stores the `configVersion` it was calculated with. Re-opening an old revision must reproduce its numbers, so never edit a published config in place; publish a new version.
- Store the inputs (scope lines plus deal settings) and the config version on the estimate. Derived output can be cached but must be reproducible from those two.
- Per-estimate overrides (for example, a deal-specific ladder) are optional. If you support them, store them as a config diff on the estimate.

### 16.2 Parameter reference and validation

| Key | Default | Meaning | Validation |
|---|---|---|---|
| time.hoursPerFteWeek | 40 | Full-time weekly hours | > 0 |
| time.sprintLengthWeeks | 2 | Weeks per sprint | integer ≥ 1 |
| rounding.step | 5 | Band step | > 0 |
| rounding.min | 5 | Band floor | > 0, ≤ max |
| rounding.max | 40 | Band ceiling, max per person | ≤ hoursPerFteWeek |
| builderLadder[] | see §7 | Builders vs sprints | builders = 1, 2, 3 … consecutive; minSprints ≥ 0; maxSprints ≥ max(minSprints, 1); only the last rung may be null, and it must be null |
| phases.* | see §8.1 | Phase lengths and thresholds | integers ≥ 0; trainingSmallMaxSprints ≤ trainingLargeMinSprints |
| buildRoles.postBuildPct | 0.5 | Post-build share of build allocation | 0–1 |
| ratioRoles.*Pct | 0.25, CM 1.0 | Ratio role percentages | ≥ 0 |
| ratioRoles.solutionArchitectMinPlatformHours | 80 | Platform hours needed for its own SA | ≥ 0 |
| fixedRoles.* | 5 / 0 / 5 / 10 | Principal and TD hours per week by tier | ≥ 0 |
| scopedRoles.dataArchitectAssessmentHrsPerWeek | 20 | Data Architect assessment rate | > 0 |
| size.smallBelowHours / mediumUpToHours | 400 / 1200 | Size thresholds on total build hours | smallBelowHours ≤ mediumUpToHours |
| contingencyPct.{Low,Medium,High} | 0 / 5% / 10% | Contingency by risk | 0–1 |
| scopeRoleLabels.* | see §4 | Scope role names the rules recognise | non-empty, distinct |
| platformLabels.mulesoft | MuleSoft | Platform excluded from SA, drives the MuleSoft Data Architect | non-empty |
| locationMap | see §9.1 | Lane resource by location | every location has both lanes |
| staffedRoleNames.* | see §17 | Names written on the matrix and used for the rate lookup | must exist in the app's role list and rate card |
| rateCard | {} | Bill rate by staffed role name | ≥ 0 |

Values flagged as placeholders, which Sam has not calibrated: `postBuildPct`, `solutionArchitectMinPlatformHours`, the size thresholds, and `contingencyPct`.

---

## 17. Role catalog

Every role the engine can staff. The names must exist in the app's role picklist and rate card. The current app's picklist shows Principal Consultant, Project Manager, Consultant, Data Architect, Developer, and Offshore Developer. **Business Analyst Consultant, Solution Architect, Offshore QA, Technical Director, Change Management Consultant, Nearshore Developer, and Nearshore Config Specialist must be added**, or `staffedRoleNames` and `locationMap` must be mapped to names that already exist.

| Staffed role | Rule type | Section |
|---|---|---|
| Developer / Nearshore Developer / Offshore Developer | build | §9 |
| Consultant / Nearshore Config Specialist / Offshore Developer | build | §9 |
| Project Manager | ratio | §10 |
| Business Analyst Consultant | ratio | §10 |
| Solution Architect (per platform) | ratio | §10 |
| Offshore QA | ratio | §10 |
| Data Architect (MuleSoft) | ratio | §10 |
| Change Management Consultant | ratio | §10 |
| Data Architect (Migration Assessment) | scoped | §11 |
| Principal Consultant | fixed | §12 |
| Technical Director | fixed | §12 |

---

## 18. Open decisions

Build the current behaviour. Don't extend it until Sam decides.

| # | Decision | Current behaviour | Notes |
|---|---|---|---|
| D1 | How Data Architect scope lines are treated | Every Data Architect line is treated as a migration assessment at 20 h/wk from Discovery week 1 | Options: a distinct role value for assessments; non-assessment Data Architect work as a build lane or spread evenly; whether explicit Data Architect scope replaces the MuleSoft 25%, to avoid double counting. |
| D2 | UAT phase | Included (weeks = discovery weeks, +1 if High) | The current app's matrix has no UAT column. Confirm before building. |
| D3 | 3-sprint minimum across lanes | Applies only to the largest lane's builders | Option: also apply when two or more lanes have builders. |
| D4 | Post-build rounding | Banded, so the share stays above 50% for small allocations (15 h/wk becomes 10, not 7.5) | Option: don't band, or round down. |
| D5 | Size source | Derived from hours unless overridden | The export carries a user-picked "Overall size". Decide whether it's an override or display only. |
| D6 | Risk | Drives contingency % | The export labels risk "reference only". The contingency values are placeholders. |
| D7 | Ratio role over 40 h/wk | Capped, with a warning | Option: add a second person. |
| D8 | Change Management span | Whole project, including Pre-Kick Off | Option: Discovery → Post Go-Live. |
| D9 | Rate card source | Passed in config | Decide where rates come from (the app, the Salesforce rate card, PSQuote). |
| D10 | Unrecognised scope roles | Excluded, with a warning | Option: block saving the estimate. |
| D11 | Build duration at 321 h | Drops from 8 weeks to 6 when the second builder is added | Set rung 2's minSprints to 4 to remove the drop. |

---

## 19. Testing

- `estimating-golden-tests.json` holds 10 cases. Each has `input`, `configOverrides` (merged over the default config per top-level key), and `expected`.
- Compare numbers with a tolerance of 1e-6. Compare `rows` by role, platformLabel, headcount, totalHours, and weeklyHours; the expected rows are already in output order.
- Coverage:
  - T01: the real Data 360 export (540 h, 14 weeks).
  - T02: the workbook example (1,315 h, 19 weeks).
  - T03–T06: ladder edges at 320, 321, 961, and 2,000 h.
  - T07: a small second platform.
  - T08: High complexity, new logo, offshore, MuleSoft, Change Management, Data Architect, and rates with contingency.
  - T09: an unrecognised role and a lane shortfall.
  - T10: nearshore with a size override.
- When config defaults change, regenerate the expected values with the reference engine and review the diff. Don't hand-edit them.

### Quick sanity values (default config)

| Case | Total weeks | Build weeks | Builders | Staffed hours |
|---|---|---|---|---|
| T01 | 14 | 4 | 1 | 540 |
| T02 | 19 | 8 | 1 | 1,315 |
| T03 | 19 | 8 | 1 | 840 |
| T04 | 16 | 6 | 2 | 815 |
| T05 | 25 | 12 | 3 | 2,485 |
| T06 | 35 | 18 | 3 | 5,365 |
| T07 | 19 | 8 | 1 | 850 |
| T08 | 23 | 10 | 2 | 3,175 |
| T09 | 25 | 12 | 3 | 2,770 |
| T10 | 16 | 6 | 1 | 940 |
