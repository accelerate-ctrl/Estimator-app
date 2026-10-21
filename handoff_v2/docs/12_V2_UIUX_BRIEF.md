# Estimator Version 2: UI/UX Brief

Document 12 of the handoff set. It covers the screens version 2 adds or changes. The behavioural reference is the version 2 prototype (`reference/estimator-v2-prototype.html`), which was rebuilt on the version 1 interface. **The prototype is a reference for layout and behaviour only.** Its numbers, engine and sample estimates are not sources: the engine is document 11 and the data is the database. Everything not named here stays exactly as in version 1, including the light workspace, the dark-by-default console, DM Sans, and the `styles.css` tokens.

## 1. Principles

1. **Hours and money in balance.** Every money figure on a screen sits next to the hours it comes from. Analytics default to scope hours, and the measure switch (Scope hours · Staffed hours · Revenue · Cost) is always visible.
2. **Show the rule.** Every derived value can be explained in one line that names its parameter, for example "Size Medium: 480 build hours, between 400 (P17) and 1,200 (P18)". Checks state what happened and its effect, in plain words, and never block.
3. **Nothing appears that the user cannot see the source of.** Every figure traces to lines (D15) or to stored runs.
4. **Version 1 layout first.** v2 fills the reserved places on Results rather than inventing a new page.
5. **British English, DMY dates**, no abbreviations in labels except h (hours) and wk (week), and no em-dash clutter.

## 2. Workspace (build screen)

- **Remove the revision label** from the estimate header. Revisions still exist: the "New revision" action and the history stay where version 1 has them.
- **Clear all.** A secondary, destructive-styled button (`clear-lines`) sits at the top of the line list, enabled when there is at least one line and the revision is editable.
  - Clicking it opens an inline confirmation in place (`confirm-clear-lines`): "Remove all 14 lines from this estimate? This cannot be undone." with **Remove all** (danger) and **Keep**.
  - After removing, the empty-state message shows, and a toast reads "14 lines removed".
- **Project settings** modal (`settings-drawer`):
  - OVERALL COMPLEXITY: unchanged.
  - **OVERALL SIZE · SET BY THE RULES**: read-only. It shows the last derived size with its rule line, or "Set when you calculate".
  - **RISK LEVEL · SETS CONTINGENCY**: pills Low 0 %, Medium 5 %, High 10 %, with the percentages read from the active rule set.
  - NEW LOGO CLIENT? and DEVELOPMENT TEAM LOCATION: unchanged.
  - The read-only footer reads "Rules v2.0.0 and rate card PSA-2026-10-16 are in force."
  - The sentence "Risk is captured for reference…" is removed.

## 3. Results (full estimate)

The v1 order is kept and the reserved places are filled.

| # | Section | Content |
|---|---|---|
| 1 | Workbar | "← Edit scope", "Full estimate" (no revision number), line count, Try changes, Export to Excel, New revision, My estimates |
| 2 | Headline | "390 scope hours become a 14-week, 1,190-hour delivery: $302,452.50 with 5 % contingency". A second line gives size, role tier and builders, each with its rule on hover |
| 3 | Notices | The stale-run notice (v1). **Newer rules published**: "Calculated on rules v2.0.0; v2.1.0 is now in force. Calculate again to update." Checks panel: one line per check, with the lines it concerns linked |
| 4 | Stat cards | Scope hours · Build hours · Staffed hours · Weeks · Revenue · Contingency · Revenue with contingency · Gross margin. Cost and Margin before contingency for MV only |
| 5 | v1 hours | HOURS BY PLATFORM and HOURS BY PRODUCTISED OFFERING (v1, unchanged); a toggle adds staffed hours and revenue columns |
| 6 | **PHASES** | The phase strip (v1 placeholder) filled with weeks and week ranges, drawn to scale across total weeks |
| 7 | **ROLE SUMMARY** | Role · Platform · Type · HC · Hours · Active weeks · Bill rate · Revenue (· Cost rate · Cost · Margin for MV), with totals |
| 8 | **WEEK-BY-WEEK ALLOCATION** | One row per staffing row, one column per week, cells in hours. Phase bands sit above the columns and the Build columns are shaded. Each row's hours appear at the end. The grid scrolls horizontally inside its panel (sticky first column) and never scrolls the page |
| 9 | **LINES IN THIS REVISION · TRACED INTO THE FULL ESTIMATE** | The v1 columns plus Staffed hours · Revenue (· Cost for MV) and the route ("Developer lane, MuleSoft", "Change management pool", "Not used by the rules: role Tester"). Totals equal section 4 |
| 10 | Provenance | "Run … · rules v2.0.0 · rate card PSA-2026-10-16 · input hash … — the same input always reproduces this result." |

**Try changes** is a side panel opened from the workbar.
- It has the 4 deal settings as pills. Every change calls `POST /revisions/{id}/try`.
- It shows current → tried for total weeks, staffed hours, revenue with contingency and gross margin (and cost for MV), plus per-role deltas with up and down markers.
- **Apply** saves the settings and recalculates. **Discard** closes the panel. Nothing is saved until Apply.

## 4. My estimates

This screen is unchanged, except that the row's figure becomes "390 h · $302,452.50" (hours first). There is a "rules updated" marker when the latest revision is on older rules than the active ones; after a publish this is only possible for frozen revisions.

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
| `line-staffed-{line_no}`, `line-revenue-{line_no}`, `line-cost-{line_no}` | Traced lines |
| `try-open`, `try-{setting}-{option}`, `try-delta-{key}`, `try-apply`, `try-discard` | Try changes |
| `analytics-tab-{tab}`, `analytics-measure-{measure}`, `analytics-filter-{filter}`, `analytics-basis`, `insight-{id}` | Analytics |
| `est-rules`, `est-rules-edit`, `est-param-{path}`, `est-impact`, `est-publish`, `est-change-note`, `est-ratecard`, `est-rate-{role}`, `est-history` | Admin Estimating |
