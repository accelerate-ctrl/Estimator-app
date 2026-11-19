# Estimator Version 2: UI/UX Brief

Document 12 of the handoff set. It covers the screens version 2 adds or changes. The behavioural reference is the version 2 prototype (`reference/estimator-v2-prototype.html`), which was rebuilt on the version 1 interface. **The prototype is a reference for layout and behaviour only.** Its numbers, engine and sample estimates are not sources: the engine is document 11 and the data is the database. Everything not named here stays exactly as in version 1, including the light workspace, the dark-by-default console, DM Sans, and the `styles.css` tokens.

**The approved screens of the refined estimating model** (added 2026-11-17, PLAN §52/§53) are in `docs/design/2026-11-17_estimate_refinement/`: ten mockups (`01-` to `10-*.png`, rendered from `mockups/refinement.html`) and an interactive prototype (`mockups/prototype.html`, captures `11-` to `18-prototype-*.png`). The product owner approved them on 2026-11-17. The prototype is the reference for behaviour on Results, Scope lines, Adjusting factors, My Estimates and the export. As with the earlier prototype, its figures are synthetic and it contains no engine: it is never a source of numbers. §9 states these screens; where §2–§4 are marked amended, §9 governs.

## 1. Principles

1. **Hours and money in balance.** Every money figure on a screen sits next to the hours it comes from. Analytics default to scope hours, and the measure switch (Scope hours · Staffed hours · Revenue · Cost) is always visible.
2. **Show the rule.** Every derived value can be explained in one line that names its parameter, for example "Size Medium: 480 build hours, between 400 (P17) and 1,200 (P18)". Checks state what happened and its effect, in plain words, and never block; only the five gates stand between a scope and its full estimate, and they name the lines to fix (§9.1) (amended 2026-11-17, PLAN §52/§53).
3. **Nothing appears that the user cannot see the source of.** Every figure traces to lines (D15) or to stored runs.
4. **Version 1 layout first.** v2 fills the reserved places on Results rather than inventing a new page.
5. **British English, DMY dates**, no abbreviations in labels except h (hours) and wk (week), and no em-dash clutter.

## 2. Workspace (build screen)

- **Remove the revision label** from the estimate header. Revisions still exist: the "New revision" action and the history stay where version 1 has them.
- **Clear all.** A secondary, destructive-styled button (`clear-lines`) sits at the top of the line list, enabled when there is at least one line and the revision is editable.
  - Clicking it opens an inline confirmation in place (`confirm-clear-lines`): "Remove all 14 lines from this estimate? This cannot be undone." with **Remove all** (danger) and **Keep**.
  - After removing, the empty-state message shows, and a toast reads "14 lines removed".
- **Project settings** modal (`settings-drawer`) (amended 2026-11-17, PLAN §52/§53). The four deal settings are no longer pre-set here: they are chosen at the adjusting-factors step with nothing pre-selected (§9.2). What follows describes the controls and their labels, which that step keeps:
  - OVERALL COMPLEXITY: unchanged.
  - **OVERALL SIZE · SET BY THE RULES**: read-only. It shows the last derived size with its rule line, or "Set when you calculate".
  - **RISK LEVEL · SETS CONTINGENCY**: pills Low 0 %, Medium 5 %, High 10 %, with the percentages read from the active rule set.
  - NEW LOGO CLIENT? and DEVELOPMENT TEAM LOCATION: unchanged.
  - The read-only footer reads "Rules v2.0.0 and rate card PSA-2026-10-16 are in force."
  - The sentence "Risk is captured for reference…" is removed.

## 3. Results (full estimate)

The v1 order is kept and the reserved places are filled. **Amended 2026-11-17 (PLAN §52/§53):** rows 2, 3, 4, 8 and 9 of this table are changed by §9.3. In short: the headline and the stat cards show the estimate without contingency until "Include contingency" is ticked; the week-by-week grid becomes the adjustable staffing plan and loses its "Revenue by week" and "Cost by week" rows; row 9, the lines-traced table, is **removed** from Results and replaced by the description, the build-lane table and the checks.

| # | Section | Content |
|---|---|---|
| 1 | Workbar | "← Edit scope", "Full estimate" (no revision number), line count, Try changes, Export to Excel, New revision, My estimates |
| 2 | Headline | "390 scope hours become a 14-week, 1,190-hour delivery: $302,452.50 with 5 % contingency". (The wording is the point; the figures are those of release 2.0.0. At release 2.1.0 LT-01 is 1,810 hours and $416,400 without contingency, $437,220 with it.) A second line gives size, role tier and builders, each with its rule on hover |
| 3 | Notices | The stale-run notice (v1). **Newer rules published**: "Calculated on rules v2.0.0; v2.1.0 is now in force. Calculate again to update." Checks panel: one line per check, with the lines it concerns linked |
| 4 | Stat cards (amended 2026-11-17, PLAN §52/§53) | Unticked: Staffed hours · Timeline · Revenue (without contingency) · Margin (without contingency). Ticked: Staffed hours · Timeline · Revenue · Contingency · Revenue with contingency · Margin (with contingency). The margin is shown to every estimator and follows the tick. Cost for MV only |
| 5 | v1 hours | HOURS BY PLATFORM and HOURS BY PRODUCTISED OFFERING (v1, unchanged); a toggle adds staffed hours and revenue columns |
| 6 | **PHASES** | The phase strip (v1 placeholder) filled with weeks and week ranges, drawn to scale across total weeks |
| 7 | **ROLE SUMMARY** | Role · Platform · Type · HC · Hours · Active weeks · Bill rate · Revenue (· Cost rate · Cost · Margin for MV), with totals |
| 8 | **WEEK-BY-WEEK ALLOCATION** | One row per staffing row, one column per week, cells in hours. Phase bands sit above the columns and the Build columns are shaded. Each row's hours appear at the end. The grid scrolls horizontally inside its panel (sticky first column) and never scrolls the page |
| 9 | ~~LINES IN THIS REVISION · TRACED INTO THE FULL ESTIMATE~~ **Removed from Results** (amended 2026-11-17, PLAN §52/§53). The trace is still computed, stored and reconciled, and the export keeps its "Lines traced" sheet. Replaced by §9.3 points 4–6. Earlier content: | The v1 columns plus Staffed hours · Revenue (· Cost for MV) and the route ("Developer lane, MuleSoft", "Change management pool", "Not used by the rules: role Tester"). Totals equal section 4 |
| 10 | Provenance | "Run … · rules v2.0.0 · rate card PSA-2026-10-16 · input hash … — the same input always reproduces this result." |

**Try changes** is a side panel opened from the workbar.
- It has the 4 deal settings as pills. Every change calls `POST /revisions/{id}/try`.
- It shows current → tried for total weeks, staffed hours, revenue with contingency and gross margin (and cost for MV), plus per-role deltas with up and down markers.
- **Apply** saves the settings and recalculates. **Discard** closes the panel. Nothing is saved until Apply.

## 4. My estimates

**Amended 2026-11-17 (PLAN §52/§53): see §9.4.** Each estimate is shown as it was saved. Earlier text: this screen is unchanged, except that the row's figure becomes "390 h · $302,452.50" (hours first). There is a "rules updated" marker when the latest revision is on older rules than the active ones; after a publish this is only possible for frozen revisions.

## 5. Analytics (new top-level area, `/analytics`)

**Header.** COLLECTIVE STORE · LIVE, with a basis line: "42 estimates · 42 full estimates · rules v2.0.0 · rate card PSA-2026-10-16 · as of 21 October 2026 09:14".

**Filter row**, in one line above the content: Period (All time, last 90 days, last 12 months, custom months) · Offering or category · Platform · Delivery location · Complexity · **Measure** (Scope hours, Staffed hours, Revenue, Cost for MV only). Filters apply to every tab.

**Tabs**:

| Tab | Content |
|---|---|
| 5.1 Overview | KPI tiles (estimates, scope hours, staffed hours, revenue with contingency, median weeks, share inside offerings); "Where the hours go" (measure by category); offering mix over time |
| 5.2 Offerings | "Which offerings are delivered most" (ranked bars, measure and estimates count); trend by month; offering by platform; "Offerings not estimated" in the period |
| 5.3 Gaps & custom scope | "Inside and outside the offerings"; enabling work by platform; delivery services by type; "Offering gaps: work no productised offering covers" by gap cluster; **"Custom scope delivered repeatedly, not in the library"** (scout clusters with occurrences, estimates, measure, closest library item, and a **Propose to library** action for ADMIN) |
| 5.4 Estimating behaviour | Tier mix and overrides by platform; "Why hours were adjusted" (reasons, verbatim, with counts); **Hours drift**: items overridden the same way (v1 rule, document 09 TRD-V2-INT-005) linking to Pattern changes; Scoped together (v1 lift); Library coverage by platform; Never scoped in the period |
| 5.5 Delivery & staffing | Duration distribution; scope against duration (scatter: scope hours × weeks); staffed hours and revenue by role; by size; by location; margin by role (MV) |
| 5.6 Insights | Generated statements, each with its numbers and the rule that produced it (§5.7) |

**5.7 Insight rules.** These are the thresholds, the constants in `analytics.py`. An insight shows only when its rule holds.

| Insight | Rule |
|---|---|
| Most delivered offering | Largest share of the measure among offerings, ≥ 3 estimates |
| Fastest-growing / declining offering | Change in share between the first and second half of the period, ≥ 3 estimates in each half, change ≥ 5 points |
| Largest offering gap | NOT_PRODUCTISED gap cluster with the largest measure, ≥ 2 estimates |
| Scope outside the offerings | Share of the measure outside offerings ≥ 25 % |
| Recurring custom items | Scout clusters with ≥ 3 occurrences in ≥ 2 estimates |
| Library hours under pressure | Items in `pattern_change` OVERRIDE_TREND open (v1 drift rule) |
| Estimates on older rules | Open revisions whose versions are not the active ones (> 0) |
| Revenue per scope hour | Median and interquartile range across estimates; flags estimates beyond 1.5 × IQR, counted, never named |

Every chart and table has **Copy** and **Download CSV**. Clicking a bar filters the other tabs. No chart lists an estimate or an estimator by name (BR-V2-37).

## 6. Admin Console: Estimating (new section)

The section uses the console's components and theme. It has three areas, all ADMIN.

- **Rules** (`/admin/estimating/rules`):
  - The active rule set, read-only, grouped as the workbook groups it: Timeline, Rounding, Build roles, Ratio roles, Fixed roles, Scope roles, Size, Contingency, Phases, Labels, Builder ladder, Location staffing, Staffed role names and priced-as, Platforms and aliases. Each value shows its workbook ID (P1–P40, Calc E87 and I90) and a "placeholder" badge for P6, P10 and P17–P21.
  - **Edit as draft** creates the draft. Changed values are highlighted and validated inline.
  - **Preview impact** shows the table of open estimates (owner, estimate, hours, weeks, revenue with contingency, cost for MV, margin; before → after) with totals.
  - **Publish** requires a change note and confirms "This recalculates N open estimates now."
- **Rate card** (`/admin/estimating/rate-card`):
  - The active card's 34 roles with bill and cost rates, and a marker on the roles the rules use (staffed and lane roles).
  - **Upload new export** (.xlsx) or **Edit as draft**. The draft shows a diff (added, removed and changed rates), then impact, then publish, as for Rules.
- **History** (`/admin/estimating/history`): every rule set and rate card with who published it, when, the note, the diff, the number recalculated, and "Estimates on older rules" (expected 0).

## 7. Charts

The `dataviz` method applies:
- one axis per chart;
- categorical colours in fixed order by entity (an offering keeps its colour when filtered);
- the sequential single hue for magnitude (the week grid heat);
- status colours only for checks;
- a legend for ≥ 2 series and direct labels for ≤ 4;
- hover tooltips;
- a table view for every chart (the CSV/Copy table);
- validated in the light theme and in the console's dark theme.

The colours come from the `styles.css` tokens only: teal family for the categories, gold for attention, danger for checks.

## 8. Test IDs (new)

| testid | Element |
|---|---|
| `clear-lines`, `confirm-clear-lines`, `confirm-clear-yes`, `confirm-clear-keep` | Workspace Clear all |
| `fe-headline`, `fe-stat-{key}`, `fe-checks`, `fe-check-{code}`, `rules-outdated` | Results |
| `phase-{key}`, `phase-weeks-{key}` | Phase strip |
| `role-row-{row_key}`, `role-hours-{row_key}`, `role-revenue-{row_key}`, `role-cost-{row_key}` | Role summary |
| `week-grid`, `week-cell-{row_key}-{week}` | Week-by-week |
| `line-staffed-{line_no}`, `line-revenue-{line_no}`, `line-cost-{line_no}` | Traced lines (removed from Results 2026-11-17, §9.3) |
| `try-open`, `try-{setting}-{option}`, `try-delta-{key}`, `try-apply`, `try-discard` | Try changes |
| `analytics-tab-{tab}`, `analytics-measure-{measure}`, `analytics-filter-{filter}`, `analytics-basis`, `insight-{id}` | Analytics |
| `est-rules`, `est-rules-edit`, `est-param-{path}`, `est-impact`, `est-publish`, `est-change-note`, `est-ratecard`, `est-rate-{role}`, `est-history` | Admin Estimating |

Test ids for the screens of §9 are named with the screens in package P9 (`e2e/tests/refinement.spec.ts`).

## 9. The refined estimate screens (added 2026-11-17, PLAN §52/§53)

Source: PLAN §52.4, §52.5, §52.7, §52.8, §52.16 and §53.4 P9; the approved mockups and prototype in `docs/design/2026-11-17_estimate_refinement/`. The mockup named beside each screen shows its layout. Every figure in the mockups is synthetic.

### 9.1 Scope lines (Workspace): mockups `06`, `08`, prototype capture `14`

- **Incomplete lines come first**, with the missing fields marked on each.
- **A custom line** has a name, a platform, a role and hours. The role is a dropdown of the library roles with **nothing pre-selected** ("Select a role"). Its hours are its own and no reason is asked. Until it has a chosen role and hours above zero, a platform and a name that is not a placeholder ("NEW", "Unnamed item"), it is marked **Incomplete**.
- **A library line's hours** can be adjusted. The line shows its library hours (for example "8 hours (Medium × 1)"), the adjusted hours and a field **"Reason (optional)"**. The adjustment is accepted with or without a reason.
- **A library line added from the catalogue** keeps Medium and quantity 1 and is adjusted when selected.
- **A worksheet import** fills no blank role, Level, quantity or hours. Such a row is kept and marked incomplete. The role text is resolved to the library role and stored in the library's spelling; a role with no match leaves the row incomplete.
- **The gate message.** While a gate fails, the screen says that the estimate has no timeline, staffing plan or price until the listed points are completed, and lists each gate as **OK** or **Fix** with one sentence and its lines, each with "Open in workspace" (mockup `06`): lines with no hours, no role or no name (G1); a role the rules do not recognise (G2); a platform not in the rule set (G3); no build hours, Developer or Consultant (G4); complexity, risk, new logo and location not yet chosen (G5). Completing the lines lifts the gate.

### 9.2 Adjusting factors (the full-estimate step): mockup `07`, prototype capture `15`

- Shown when the estimator proceeds to the full estimate, under "Before the full estimate". **Release 2.1.2 (PLAN §53.9 answer 19, the owner, 2026-11-19: "adjusting factors used to have its pop up page after proceeding with full estimate before generating the full estimate. That is how it should be.")**: release 2.0.0's two "Proceed to full estimate →" buttons (the top of the workspace and the bottom bar, "Save & proceed →" with unsaved edits) each open this pop-up; only its "Calculate full estimate" generates the estimate; nothing else asks for the factors while lines are edited. **It is a pop-up on every way in** (owner, 2026-11-18, PLAN §53.9 answer 8): "Proceed to full estimate" at the top of the workspace, the bar of a complete scope, and a new revision. No full estimate is produced until the four are chosen and Calculate is pressed; Cancel produces nothing; the server refuses a calculation without them (gate G5).
- Four choices, **nothing pre-selected**: Overall complexity (Low, Medium, High); New logo client (Yes, No); Development team location (Onshore, Nearshore, Offshore); Risk level · sets contingency (Low, Medium, High, each with its percentage read from the active rule set).
- **Size** is not a choice: "Derived from the scoped build hours when the estimate is calculated. It is never chosen." It is shown only once a calculation has derived it.
- **Calculate full estimate** is available only when all four are chosen ("Choose all four to continue."). The first Calculate of a revision carries all four.
- "Development team location" is the one name for the location, on the screen, in the export and in the connector.
- **Try changes** is offered once the revision has a run.

### 9.3 Results: mockups `01` to `06`, prototype captures `11` to `13`

In this order:

1. **Headline and "Include contingency".** A checkbox, the same for every estimator, unticked until the estimator ticks it. **Unticked** (mockup `01`): the headline, the stat cards, the staffing plan's footer and the margin are without contingency; beside the box the page says what the risk level's percentage would add. **Ticked** (mockup `02`): the page shows the contingency amount at the risk level's percentage, the revenue with contingency and the margin with it. The tick is saved with the estimate and survives a reload. Try changes follows it. Cost and cost rates are shown to ADMIN and MARGIN_VIEWER only, ticked or not.
2. **When a gate fails** (mockup `06`): "Full estimate: Not produced yet", with the gate list of §9.1 in place of everything below.
3. **The staffing plan, adjustable** (mockups `01`, `03`; prototype capture `12`). Hours per week by role, with a total across each row and down each week.
   - **By row, phase, run of weeks or cell.** Choosing a role offers "Set to N hours a week for": the whole row, a phase, a run of weeks ("Weeks … to …") or one week, with **Apply** and **Back to the rules**. A single cell can also be typed into directly. No reason is asked.
   - **Live totals.** The page recalculates as the figure changes: the row total and its revenue, each week's total, staffed hours, revenue, cost and margins. The screen shows figures only, never a formula. The adjustment is saved on confirmation.
   - **The rules' figures stay visible.** An adjusted cell is marked and shows, struck through, what the rules gave; the row and the estimate show the difference against the rules (for example "rules: 2,550" under the adjusted staffed hours). One action clears a cell, a row ("Back to the rules") or all adjustments ("Clear all adjustments") and returns the rule's figures exactly.
   - **Limits.** Only rows the rules produced can be adjusted: a role cannot be added and a row cannot be removed. Hours are zero or more with no upper limit; a value above the weekly maximum is reported by a check. Only the owner of an editable revision can adjust.
   - The **"Revenue by week" and "Cost by week" rows are removed**, on Results and in the copy to the clipboard.
   - Where two build rows carry one role label (the Offshore map sends both lanes to "Offshore Developer"), the row label gains the lane kind.
4. **How this estimate was produced** (mockup `04`; prototype capture `13`), in place of the lines-traced table. One entry for each derived value (build hours, size, role tier, builders, sprints, each phase, total weeks, contingency) and one for each staffing row, in sentences that say what was produced and why, each with the working behind it and a link to the rows or lines it describes. The staffing plan carries the numbers; the entries carry the reasons. Adjusted library lines and adjusted staffing rows are described: what was changed, in which direction, the reason as entered, and what the adjustments did to the estimate as a whole. The text is written by the application from the run's fact record; one run always reads the same. Since P13 (PLAN §53.9 answer 13) each entry's explanation is a short paragraph of two to five sentences, not a line; nothing else of the section changes.
5. **The build-lane table** (mockup `05`): Platform · Role · Scoped · Full-time · Additional · Post-build · Allocated · Variance, one row per lane.
6. **Checks** (mockup `05`), beside the lane table. Each is always listed as **OK** or **Check** with one sentence: the hours of every scope line are in the estimate, or each line left out with its role and hours, the total, why and what to do (`UNMAPPED_ROLE`, first in the list; added 2026-11-18, PLAN §53.9 answer 9); every lane's scoped hours are covered (`LANE_SHORTFALL`); the Data Architect assessment fits (`SCOPED_TRUNCATED`); every role staffed from scoped hours is staffed for all of them, or "N scoped hours not staffed" with the role (`SCOPED_NOT_STAFFED`, added 2026-11-18); no role exceeds the weekly maximum (`RATIO_CAPPED`), a role taken above it by hand included; adjusted library lines with no reason given, as a count; no fixed-estimate line has a quantity above 1; every staffed role has a bill rate; MuleSoft Consultant hours drive no Data Architect (`MULESOFT_CONSULTANT`); the derived size; line totals equal the estimate totals; calculated on the active rule set and rate card; the staffing plan has hand adjustments.

The v1 hours sections, the phase strip, the role summary, the notices and the provenance line of §3 stay. The Analytics area (§5) is unchanged.

### 9.4 My Estimates: mockup `09`, prototype capture `16`

- Columns: Estimate · Status · Scope hours · Weeks · Full estimate · Contingency · State.
- **Each estimate is shown as it was saved**: the full estimate with contingency when it was saved ticked ("included · 5 %"), without when it was not ("not included").
- **State**: Current; **Staffing adjusted** when the plan carries hand adjustments; **Scope to complete** when a gate fails, in which case no weeks, no price and no contingency are shown.

### 9.6 As built (P9, 2026-11-18)

The screens are built in the application's own components and `styles.css`; `e2e/tests/refinement.spec.ts` proves them on a synthetic estimate and saves `built-01` to `built-11` beside the mockups.

- **Scope lines.** What a line lacks is worked in the browser by the rule of gate G1, so completing a field lifts the message before anything is saved; the Level or quantity nobody chose on an imported library line comes from the server and is chosen on the line ("Select a level", a quantity). The message names each line and what it needs. "Proceed to full estimate" is unavailable while a line is incomplete. The complete-scope bar does not state the build hours (the browser does not hold the rule set's role labels).
- **A custom line** is added with a name and a platform; a role and hours may be left for later, and the form says the line will be added as incomplete. Its role and hours are changed under Adjust with no reason field.
- **The role of a library line on the estimate** (the owner, 2026-11-18, PLAN §53.9 answer 12). Every library line has a role choice beside its Level: the rule set's four scope roles and "Library role (<name>)", the library's own, preselected. It can be set on a line not yet saved (sent with the create) and changed later while the revision is open; no reason is asked. When another role is chosen the line shows "<role used> · library role <name>". The library item is never changed. Screenshot `built-13-role-chosen-on-the-line.png`.
- **Scope lines the rules do not count** (the owner, 2026-11-18, PLAN §53.9 answer 9). A line whose role is chosen and is not one of the rule set's four scope roles carries a visible notice under its marks, as soon as it is added or its role is staged: "These N hours are not in the estimate.", the reason in the rule set's own names and percentage, and what to do (change the role on this line to one of the four, a library line included since answer 12). A bar above the lines gives the count, the total hours and the line numbers, with the same reason. Neither stops the full estimate. The words come from the server (`scope_rules`); the screen adds only the line's hours. Where the role left out is the Solution Architect's own name the notice adds where that role does come from; for any other role it gives the general reason only. Beneath the scope total in the bar at the foot: "of which not in the estimate: N hours".
- **Adjusting factors.** The step is the dialog reached from "Proceed to full estimate" and from the complete-scope bar. Whether the choices were made before is read from gate G5. The four choices travel with Calculate; a refusal is shown in the step with its gates and the choices are kept.
- **Results.** The row editor's "whole row" is every week the rules staff the role (ruling on P7). Its list offers each phase and each sprint, every build week, every week after build, and a run of weeks. A cell is saved when it is left or Enter is pressed; Apply saves a row entry at once. While a cell is being typed the hours and revenue are worked in the browser from the rows' bill rates and the margin (and, for a Margin Viewer, the cost) come from the preview route 350 ms after the last keystroke. A row adjusted to nothing in every week stays in the grid at zero so it can be brought back. The stat cards keep Scope hours, Build hours and Weeks from the earlier screen; one Margin card follows the tick. The checks are composed in the browser from the run's raised checks, the revision's counts and its versions; a raised check outside the eleven listed is added as a Check.
- **My Estimates** keeps its row layout: scope hours, weeks, the saved figure, "contingency included · N %" or "not included", and the state. A draft whose scope is complete and whose factors are not yet chosen reads "Factors to choose".

### 9.5 The export, as the reader sees it: mockup `10`, prototype captures `17`, `18`

Not a screen of the application. Since release 2.1.2 (the owner, 2026-11-19: "the exported excel is not properly formatted and has so many unnecessary worksheets. The previous generated worksheet was okay; the only adjustment was to make it have the formulas such that if any adjustment is made, for example hours changed, the totals also get adjusted automatically.") the exported workbook is release 2.0.0's again: Full Estimate, Summary, Phases, Staffing and Lines traced, formatted as they were (title block, teal header row, zebra rows, amber flags), with no by-week money rows. Behind every total is an Excel formula: changing a line's hours moves the total hours and the Summary; changing a week moves the row total, its revenue, the week's total and the Summary. The requirements are document 09 §9, TRD-V2-EXP-009.

