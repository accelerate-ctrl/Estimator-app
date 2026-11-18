# QA review of the P6–P8 review fixes and the P9 screens

Commits `24d6617`, `f4a930a`, `953b36c`, `166cca3`. Reviewer: QA, 2026-11-18. Reviewed in a detached
copy of `166cca3`, on `estimator_qa` only (rebuilt with `make db-gate` at that commit). The
builder's source was not edited. Probe scripts are in `handoff_v2/qa/refined/probes/`.

## Summary

| # | Severity | Finding |
|---|---|---|
| P1 | **defect** (decide before release) | I1's marker lives in the event log: gate G1 passes silently if the event is absent, and the lookup scans the whole log for every line. Recommendation: a column, migration 0027 (§2) |
| P2 | defect (visual) | My Estimates: the name and client column is squeezed to a few characters a line once a row carries the new figures and badge (`built-09`) |
| P3 | observation | The eleven checks are composed in the browser; the API, the connector and the export do not carry them |
| P4 | observation | Every saved cell is a new stored run |
| P5 | observation | The acceptance suite now reads the LT-01 figures from the golden file at run time instead of stating them |
| P6 | observation | A scoped Solution Architect on a platform under the 80-hour minimum reads "has no share of the build" without the reason |

No blocker. D1–D5, I2, I3, A1 and A3 are closed. I1 is closed in behaviour and open in design.

## 1. D1–D5: the description (`f4a930a`, `24d6617`)

Probed with ten synthetic scopes of my own; every sentence below was recomputed from the run.

| Finding | Now |
|---|---|
| D1 UAT | 4 sprints Medium: "UAT matches Discovery & Refinement: 2 weeks." 4 sprints High: "UAT is 3 weeks: the 2 of Discovery & Refinement plus 1 for High complexity." 6 sprints: "…3 weeks." / "…the 3 of Discovery & Refinement plus 1…" (UAT 4). 9 sprints: "…4 weeks." / "…the 4 … plus 1…" (UAT 5). All six true. **Closed** |
| D2 scoped roles at the floor and the cap | "That is less than the least a person is staffed for, so the role is raised to 5 hours a week: 80 hours are staffed against the 28 scoped."; "100 hours ÷ 16 weeks, rounded to the nearest 5 hours, is 5 hours a week. 5 × 16 = 80 hours staffed against 100 scoped."; "capped at the maximum of 40 hours a week … 480 hours are staffed against the 900 scoped." True. **Closed** |
| D3 build lanes | "35 hours a week for 6 weeks = 210 hours. Staffed in Build: 210 hours against 200 scoped. The part-time figure moves in steps of 5 hours a week and in whole weeks, which staffs 10 hours more than scoped."; "…which leaves 10 hours unstaffed."; "After the last sprint that person stays on at 20 hours a week, from week 11 to week 16."; "The timeline's 1 builder set how long Build is; the people on this lane are what its own hours need in that time." **Closed** |
| D4 internal values | "Medium · Medium"; "the role tier is Medium"; "2 builders can finish up to 960 hours within 6 sprints, so no further builder is added." No tier number, no "rung". **Closed** |
| D5 absent roles | "There is no Offshore QA Engineer because the role tier is Low, the lowest."; "There is no Technical Director at the Low role tier…"; "Experience Cloud has fewer than 80 build hours, so no Solution Architect is staffed for it. MuleSoft has no Solution Architect by rule."; "MuleSoft has Consultant hours only, 50, and its Data Architect follows Developer hours, so none is staffed." **Closed** |

Also true in the runs read: the truncated assessment ("300 of the 400 hours are staffed"), the
shared-role arithmetic with the hours of each row, "What it drives" on the size entry, and a
"What would change it" that names the threshold ("More than 960 hours in the largest lane brings in
3 builders"). My number check finds every figure of every text in the run.

**P6.** Data Cloud with 40 build hours and a 900-hour scoped Solution Architect line: "This platform
has no share of the build for a Solution Architect, so the role is staffed only from its scoped
hours." with "Inputs: 900 scoped hours; 40 build hours on the platform". It has build hours; it has
no share because 40 is under the 80-hour minimum. The sentence is not false, the reason is missing.

## 2. I1–I3, A1, A3 (`953b36c`)

| Finding | Now |
|---|---|
| I1 blank Level / quantity | The line reads `missing: ["hours", "level"]` (or `quantity`); G1 raises `NO_LEVEL` / `NO_QUANTITY`. After `clear_override` the hours return and the line is **still** incomplete (`missing: ["level"]`). Naming the field in a PATCH, even at the value it holds, completes it. **Closed in behaviour** |
| I2 stated hours on an unmatched row | Unmatched, Level blank, quantity 2, 20 h: 20 hours kept, line complete. **Closed** |
| I3 role contradiction | The import answers `role_differences: [{row_no: 2, worksheet: "developer", library: "Consultant"}]`, and the screen names it. **Closed** |
| A1 revision copy | The new revision has the tick, the 20 adjustments (applied at its first Calculate, zeroed row included) and the pending Level/quantity markers. It fails G5 until its factors are chosen, as any revision that was never calculated. **Closed** |
| A3 | 5.005 is 5.01 in the route and in the table. **Closed** |

### P1. The event-log marker for I1: assessment and recommendation

How it works: the import writes `to_confirm: ["level"]` into the line's `LINE_ADDED` row of
`insight.estimate_event`; `gates.to_confirm` treats the field as chosen once a later
`LINE_TIER_CHANGED` / `LINE_QTY_CHANGED` row exists for the line.

| Question | Result (reproduction: `probes/qa_probe_p6.py::test_i1_event_marker`) |
|---|---|
| `clear_override` | does not complete the line. Correct |
| Confirming at the same value | works; it writes `LINE_TIER_CHANGED {selected_complexity: 2} → {selected_complexity: 2}` |
| Field by field | setting the quantity on a line that lacks both leaves `level` pending. Correct |
| Revision copy, and a copy of the copy | the pending fields are carried by a new `LINE_ADDED` (source `REVISION_COPY`); confirmed fields are not re-asked. Correct |
| Event order | by `event_id` (bigserial); edits of one revision are serialised by its lock. No wrong order found |
| A Level changed outside the route (SQL) | stays pending. Fails safe |
| **The event is absent** | with the `LINE_ADDED` rows of a revision removed, G1 answers **no problem at all** and every line reads complete. Fails open |
| Who can remove it | `estimator_app` holds INSERT only on the table (no UPDATE, no DELETE), so the application cannot. A retention job, an anonymisation, or a database copied without schema `insight` can; the table has no foreign key and is described in the code as the estimation function's log, kept apart from the estimate |
| Lines imported before `953b36c` | have no marker: they pass on the schema defaults. Only development databases hold such lines; nothing was released |
| Analytics | nothing reads `LINE_TIER_CHANGED` / `LINE_QTY_CHANGED` today, so the no-op event miscounts nothing yet. It is in the log the estimation function is meant to learn from, as a change that changed nothing |
| **Cost of the lookup** | `insight.estimate_event` has no index on `line_id` (indexes: `event_id`; `si_id, occurred_at`; `estimate_id, occurred_at`). With 300,000 events in the log, the gate's query for a 2-line revision: `Seq Scan on estimate_event … Rows Removed by Filter: 300064`, twice, **73 ms**: about 36 ms a line. It runs for every revision payload, for every row of My Estimates and for every open revision of a publish. A 100-line estimate would wait seconds, and every line ever added to any estimate makes it slower |

**Recommendation: a column, in a migration 0027.** `estimate.estimate_line.to_confirm text[]`
(NULL or empty when nothing is pending; a CHECK limiting it to `level`, `quantity`), set by the
import, cleared field by field by the line update, copied with the line by the revision copy.

- It is state of the line, read with the line: G1 needs no second table and cannot be wrong
  because a log was trimmed or not restored.
- It removes the per-line scan of an append-only table that only grows.
- It removes the no-op events from the estimation log.
- The log keeps doing what it is for: the `LINE_ADDED` row can still record what the worksheet
  left blank.
- Cost: one additive nullable column (the pattern of 0026), the owner's word since it is DDL, and
  a rewrite of `gates.to_confirm` and its three callers. The behaviour and its tests stay.

If the event log is kept instead, two things are still needed, and one of them is a migration
anyway: an index on `insight.estimate_event (line_id)`, and a decision that the gate fails
**closed** when an imported line has no `LINE_ADDED` row.

## 3. P9: the screens

Checked on the built application in a browser (Playwright, `estimator_qa`), against
`mockups/prototype.html`, the approved PNGs and `built-01` to `built-11`.

| Item | Result |
|---|---|
| Contingency checkbox; margin with and without, for every estimator | plain estimator: headline "$527,625.00 over 19 weeks", margin 62.16 % "without contingency"; ticked: $554,006.25, margin 63.97 %; the tick survives a reload (REF-UI-03). Hand figures: 199,635 cost gives 62.16 % and 63.97 %. **As approved** |
| Cost never reaches a plain estimator | my own spec (`probes/qa_network.spec.ts`) recorded every `/api/` response on Results, My Estimates and Workspace, with the tick changed: **no response body contains "cost"**, and the word is on none of the three screens. A Margin Viewer gets the Cost card and columns (AC-054) |
| Editable staffing plan | row editor (whole row, each phase, each sprint, build, after build, a run of weeks) and single cells; totals follow; adjusted cells show the rules' figure struck through; "Back to the rules", "Clear all adjustments". `built-03`: "+170 hours · +$46,750.00" is +190 Project Manager hours and −20 QA, 190 × 255 − 20 × 85. No cell or input shows a formula (0 found) |
| Description, then lanes and checks, in place of lines traced | section order overview, timeline, staffing, description, lanes and checks, platforms, offerings; "Lines traced" absent |
| Revenue by week / Cost by week | absent from the screen and from the copied table |
| Custom-line role | "Select a role" first, nothing chosen (REF-UI-01, and the add form) |
| Reason optional | placeholder "Reason (optional)"; Apply enabled without one (AC-007, REF-UI-07) |
| Adjusting factors | nothing pre-selected; Calculate available only with all four; a refusal keeps the choices (REF-UI-02) |
| My Estimates as saved | "$603,093.75 · contingency included · 5 % · Staffing adjusted" is 574,375 × 1.05; unticked rows say "contingency not included"; a scope that fails a gate shows "Scope to complete" and no figure |
| Analytics unchanged | no Analytics source file is in the commit; its spec changed in one call (the four factors sent with Calculate) and passes |

### The places the build differs from the prototype

The builder's list is document 12 §9.6. My judgement of each:

| # | Difference | Judgement |
|---|---|---|
| 1 | The complete-scope bar does not state the build hours | acceptable |
| 2 | A custom line may be added with a name and platform only, and is listed as incomplete | acceptable; it is §52.5's own model |
| 3 | The adjusting factors are a dialog opened from "Proceed", not a page | acceptable; the behaviour is the approved one |
| 4 | "Whole row" is the weeks the rules staff | acceptable; ruled on P7, and the editor says so in a sentence |
| 5 | A cell is saved on leaving it or Enter; Apply saves at once | acceptable; see P4 |
| 6 | A row adjusted to nothing stays in the grid at zero | acceptable; better than the prototype, the row can be brought back |
| 7 | Stat cards keep Scope hours, Build hours and Weeks; one Margin card follows the tick | acceptable. The prototype's risk and location chips on Results are static text here ("Medium · 5 %", "Onshore") with Try changes beside them, which is §52.7's "the risk control stays as it is today" |
| 8 | The checks are composed in the browser | acceptable on screen; **P3** |
| 9 | My Estimates keeps its row layout instead of the prototype's table | **defect P2** |

**P2.** `built-09-my-estimates.png`: "Refinement / synthetic / A" over three lines, "ANA / beta /
1795000873619 / Private / client / B / …" over nine, beside a wide empty area. The row gained the
weeks, the figure, the contingency state and the badge, and the name column gave way. The
prototype's table has a column for each. Reproduce: any estimate with a two-word name and a
calculated figure, at 1440 px.

**P3.** "Line totals equal the estimate totals", "Calculated on the active rule set and rate
card" and the other nine are worked in `Results.tsx` (line 808 on) from the payload. The server
does reconcile every run before storing it, so the screen is not wrong. But the list §52.8 defines
exists only in the browser: `validate`, the revision payload, the connector and the export carry
the raised checks, not the eleven. P10's Description sheet and the connector will need the same
list from one place.

**P4.** Each cell left after a change stores a run (six tables, immutable). Ten cells typed one
after another are ten runs. It is what §52.16 says ("stored as a new run"); the growth is worth
knowing before the first long editing session, and the row editor is the cheaper path.

Also seen: at 1440 px the grid shows weeks 1–12 and scrolls sideways under the fixed Total columns
(`built-01`); the prototype shows 19 weeks at once. The row editor opens with the rules' figure in
"Set to" while the row is at an adjusted one (`built-03`: 20 in the box, 30 in the row).

## 4. The acceptance assertions that changed

`git diff 09cdf19 166cca3 -- e2e/tests/acceptance.spec.ts`, every hunk read.

| Test | Change | Owner decision | Verdict |
|---|---|---|---|
| many | `settings-proceed` click → `calculateWithFactors` (chooses the four factors when none is chosen) | §52.5 | justified |
| AC-007 | Apply was disabled with a hint until a reason was typed; now enabled, placeholder "Reason (optional)" | §52.5, optional reason | justified |
| AC-031, AC-039 and others | the custom form's role is selected explicitly | §52.5, no role pre-chosen | justified |
| AC-039 | the fixed-with-quantity flag is read from the checks, not from the lines-traced table | §52.8 | justified; the same fact, asserted with its text |
| AC-048 | headline, cards and plan total without contingency; section order; lines-traced assertions removed; description, lanes, checks asserted | §52.3, §52.7, §52.8 | justified. Two per-line route assertions ("Developer lane, MuleSoft", "Change management pool") went with the table and have no successor on screen; the routes are still asserted in the backend golden tests |
| AC-050 | after Clear all, Results shows "Not produced yet" and gate G4, not the stale figures; the run is still counted in the database | ruling 2 on P5 | justified |
| AC-051 | the wording of the size row | document 12 §9.2 | justified |
| AC-052 | the box is ticked first; figures from the golden file | §52.7 | justified |
| AC-053 | was "an unmapped role is a check that never blocks"; now the row is kept without a role and G1 holds the estimate until one is chosen | §52.4 (D24 amended), §52.5 | justified; the old assertion is the behaviour the owner withdrew |
| AC-054 | both margins for everyone; the per-line cost cells went with the lines table | §52.7 | justified; cost card, cost columns, Try's cost delta and the payload's `cost_rate` are still asserted for both viewers |
| AC-055 | the MuleSoft Data Architect is asserted from the rows; the shortfall from the checks | §52.8 | justified |
| AC-068 | export figures from the golden file | §52.3 | justified |

No test was weakened beyond the removal of a surface the owner removed. No test uses client data:
the names are "LT-01" (QA's own made-up deal, §52.14), "Synthetic client", "Private client A/B",
"Their client", "MS", "e2e".

**P5.** The LT-01 figures are now read from `v2_golden_expected.json` at run time. They are the
file of record's, never the screen's, which is right; but a wrong regeneration of that file would
move the engine test and the browser test together. One stated figure (1,880 hours, $435,650)
beside the read ones would keep them independent.

## 5. What was run

| Command | Result |
|---|---|
| `make db-gate PGDATABASE=estimator_qa` | PHASE 0 GATE: PASSED (26 migrations, 3 rejections, 1 acceptance) |
| `make openapi-check` | docs/openapi.json matches the application |
| backend suite on `estimator_qa` | **2354 passed, 1 skipped** |
| `npx tsc --noEmit`; `npx vite build` | no error; built |
| e2e on `estimator_qa`: acceptance, analytics, refinement | **80 passed** |
| `probes/qa_network.spec.ts` | 1 passed |

`qa_lt01.spec.ts` was not run (the builder did not run it either; P11 replaces it).

## 6. Not checked

- The screens in a real browser by eye beyond the built PNGs and the two prototype PNGs compared;
  no screen was walked by hand.
- Widths other than 1440 px; keyboard use; screen readers.
- The Admin Console's bands block beyond its test (REF-UI-08).
- Excel; the export (P10); the release steps (P11).
