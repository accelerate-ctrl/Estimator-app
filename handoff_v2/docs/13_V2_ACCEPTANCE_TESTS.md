# Estimator Version 2: Acceptance Tests

Document 13 of the handoff set. Version 2 is **complete** only when every test in this document passes on a fresh database built by `make db-gate`, and every version 1 test passes either unchanged or as replaced in §11. Each test has an ID and an exact expected outcome. "Approximately" appears nowhere: money is compared to the cent, hours to 0.01, and margins to 1e-6 unless a column's stored precision says otherwise.

**Amended 2026-11-17 (PLAN §52/§53).** The refined estimating model adds the tests of §14 and supersedes parts of earlier tests. A superseded test or figure is marked where it stands with "Superseded 2026-11-17" and the test of §14 that replaces it. The tests of §14 are written before the code of their package and seen to fail first (PLAN §53.3); none of them exists yet.

## 1. How the suite is run

| Layer | Command | Location |
|---|---|---|
| Database gate | `make db-gate` (with the repository's v2 migration, amended roles.sql, seed, validation) | CI Phase 0 |
| Schema proofs | `make v2-schema-tests`: `psql -f db/tests/v2_schema_tests.sql` (written in the repository against its own v2 migration), asserted by `db/check_validation.py --v2` (0 `f` rows, 13 `V2PASS` notices) | CI Phase 0 |
| Engine vectors | `pytest backend/tests/test_engine_golden.py` | backend |
| Seed | `pytest backend/tests/test_seed_estimating.py` | backend |
| API, publish, analytics, visibility | `pytest backend/tests/test_v2_*.py` | backend |
| v1 suite | `pytest backend/tests` (all files) | backend |
| Browser | `npx playwright test` (AC-001…AC-047 as amended, AC-048…AC-069 new) | e2e |
| Budgets | `make perf` (`db/measure_budgets.py` with the v2 cases) | CI |
| Refinement (added 2026-11-17, PLAN §52/§53) | the files of §14.2, by package; `make db-gate` with migration 0026; `make openapi-check`; `handoff_v2/qa/export/recalc.py` | backend, e2e, QA |

## 2. Definition of complete

1. Every ID in §3–§10 passes.
2. The v1 suite passes with exactly the replacements in §11, and no other v1 test is edited or skipped.
3. `validation.sql` (with amendments V-A1 and V-D1 once approved), `verify_grants.sql` (with G-V1 and G-V2) and `make openapi-check` pass.
4. The traceability matrix in §13 has no business requirement without a passing test.
5. (added 2026-11-17, PLAN §52/§53) Every ID in §14 passes, and for each package of PLAN §53.4: `database/validation.sql` passes on a fresh database, the touched module's suite, the full backend suite and the e2e suite pass, and the change is in BUILD_LOG with the commands run and their results (PLAN §53.6). For the whole: the product owner has confirmed an export in Excel and walked the screens in Development.

## 3. Engine golden vectors (`tests/v2_golden_cases.json` → `tests/v2_golden_expected.json`)

**Test ENG-001** (one parametrised test per case). Run the engine with `v2_seed_expected.json` (params and rates as the seed must produce them) on each case's lines and deal. For every case, assert all of the following:
- `derived` (size, roleTier, builders, sprints, buildWeeks, totalWeeks) equals the expected values;
- the 8 phases, with weeks, start and end, are equal;
- the rows are equal **in order**: role, platform, type, headcount, the weekly hours vector, hours, bill rate, revenue, cost rate, cost;
- the totals (staffed hours, revenue, contingency, revenue with contingency, cost, gross margin, margin before contingency) are equal;
- the set of check codes is equal;
- for each line: the route, staffed hours, revenue and cost, exactly at 6 decimals (tightened 2026-11-17: the expected files now hold each line's figures by document 11 §10; the earlier tolerances were 1e-4 and 0.01);
- the exact D15 sums of document 11 §10 hold.

**Restated 2026-11-17 (PLAN §52/§53, package P3).** The shared roles follow the weekly build load and the 10 / 20 / 40 rounding (document 11 §7.2, §7.3), so every shared-role row and every total that contains one changed. The columns Staffed h, Revenue with contingency, Cost and Checks below are those of the regenerated `v2_golden_expected.json`; the Weeks and Scope h columns did not change, because the timeline is still the workbook's. The one change of checks is G-7P, which gains `RATIO_CAPPED` (25 % of a weekly build load of 175 is 43.75, above the highest band). G-T02 is the worked example of PLAN §52.3: from 1,315 to 2,320 staffed hours and from 298,275 to 527,625 revenue (PLAN §53.2). "Workbook parity: MATCH" now means that every figure the workbook still governs (the timeline, the build lanes, Change Management, the Data Architect assessment, the fixed roles) equals the recalculated workbook; the shared-role rows equal REF-001's independent calculation instead. G-MS04's label "5 h/wk Data Architect minimum" is superseded: its Data Architect is now 10 hours a week, the lowest band.

| Case | What it pins | Workbook parity | Weeks | Scope h | Staffed h | Revenue with contingency | Cost | Checks |
|---|---|---|---|---|---|---|---|---|
| G-T01 | Single Consultant lane | MATCH | 14 | 140 | 750 | 185,800.00 | 67,910.00 | — |
| G-T02 | FSC Dev 320 + Cons 160, Medium | MATCH | 19 | 480 | 2,320 | 527,625.00 | 199,635.00 | — |
| G-T03 | Ladder edge 320 h (1 builder, 4 sprints) | MATCH | 19 | 320 | 1,125 | 276,800.00 | 107,635.00 | — |
| G-T04 | Ladder edge 321 h (2 builders, 3-sprint minimum) | MATCH | 16 | 321 | 1,055 | 257,850.00 | 100,865.00 | LANE_SHORTFALL |
| G-T05 | Ladder edge 961 h (3 builders, 6-sprint minimum) | MATCH | 25 | 961 | 3,435 | 781,425.00 | 303,200.00 | — |
| G-T06 | 2,000 h lane, duration grows | MATCH | 35 | 2,000 | 5,890 | 1,362,750.00 | 538,200.00 | LANE_SHORTFALL |
| G-T07 | Second platform under the SA minimum | MATCH | 19 | 330 | 1,135 | 279,100.00 | 108,585.00 | — |
| G-T08 | High, new logo, offshore, MuleSoft, CM, DA (two Offshore Developer rows on one platform) | MATCH | 23 | 1,180 | 4,045 | 812,267.50 | 284,940.00 | LANE_SHORTFALL |
| G-T09 | Unrecognised role | MATCH | 25 | 1,190 | 3,620 | 823,975.00 | 318,525.00 | UNMAPPED_ROLE |
| G-T10 | Nearshore; size derived (no override, B3) | MATCH | 16 | 300 | 1,040 | 213,600.00 | 76,340.00 | LANE_SHORTFALL |
| G-LT01 | Workbook test deal LT-01 | MATCH | 14 | 390 | 1,810 | 437,220.00 | 164,110.00 | UNMAPPED_ROLE |
| G-LT01-OFF | LT-01 offshore | MATCH | 14 | 390 | 1,810 | 360,780.00 | 132,410.00 | UNMAPPED_ROLE |
| G-LT01-NEAR | LT-01 nearshore, low risk | MATCH | 14 | 390 | 1,810 | 372,200.00 | 141,410.00 | UNMAPPED_ROLE |
| G-LT01-HIGH | LT-01 high, new logo, high risk | MATCH | 16 | 390 | 2,170 | 559,845.00 | 202,780.00 | UNMAPPED_ROLE |
| G-MS01 | MuleSoft deal, library items only | MATCH | 25 | 1,216 | 3,900 | 943,162.50 | 354,250.00 | LANE_SHORTFALL |
| G-MS02 | G-MS01 written "Mulesoft" (import) | MATCH | 25 | 1,216 | 3,900 | 943,162.50 | 354,250.00 | LANE_SHORTFALL |
| G-MS03 | LT-01 written "MuleSoft Anypoint Platform" | equals G-LT01 | 14 | 390 | 1,810 | 437,220.00 | 164,110.00 | UNMAPPED_ROLE |
| G-MS04 | Small MuleSoft add-on: 5 h/wk Data Architect minimum | MATCH | 12 | 72 | 580 | 143,000.00 | 54,430.00 | — |
| G-MS05 | MuleSoft Consultant hours | MATCH | 14 | 188 | 950 | 231,052.50 | 84,560.00 | LANE_SHORTFALL, MULESOFT_CONSULTANT |
| G-D12a | Solution Architect scope hours beside a build lane: excluded, the row is the share (D12 removed 2026-11-18) | MATCH | 16 | 988 | 2,290 | 549,675.00 | 198,840.00 | UNMAPPED_ROLE |
| G-D12b | Architect scope hours on a platform with no lane: excluded, no row (D12 removed 2026-11-18) | MATCH | 16 | 229 | 1,030 | 251,895.00 | 93,490.00 | UNMAPPED_ROLE |
| G-UNK | Unknown platform and unmapped role | beyond the workbook | 16 | 270 | 950 | 233,700.00 | 90,890.00 | UNKNOWN_PLATFORM, UNMAPPED_ROLE, LANE_SHORTFALL |
| G-7P | Seven build platforms (workbook stops at six) | beyond the workbook | 14 | 700 | 3,970 | 921,250.00 | 334,210.00 | RATIO_CAPPED |

**Brought in line with the file of record on 2026-11-18** (`handoff_v2/tests/v2_golden_expected.json` at `e9a5ed7`, decision D12 removed, PLAN §53.9 answer 9): the rows of G-LT01, its three variants, G-MS03, G-D12a and G-D12b. The file is the authority; this table restates it.

**Refinement 1 (2026-10-20):** the six Change Management rows of `v2_golden_expected.json` carry `"type": "Scoped hours, spread evenly"`; no number changed.

**How the regenerated file was established (2026-11-17, package P3).** It is `handoff_v2/qa/refined/v2_golden_expected.refined.json`, copied unchanged. No engine code produced it: `handoff_v2/qa/refined/independent_shared_roles.py` (decimal, fractions and re only) computes it from the wording of PLAN §52.3, and `make_expected.py` checks that the same calculation on the earlier rule reproduces the earlier file in every field. Every non-shared row was compared with the workbook recalculated in LibreOffice (`WORKBOOK_PROOF.md`: 22 cases equal, G-7P not representable, 0 differences). Nine hand-worked cases (`hand_worked.md`, H1–H9) pin the bands' ties and D12. The 47 edge cases of `handoff_v2/qa/edge_cases/expected.json` were regenerated the same way (`edge_expected.refined.json`). `backend/tests/test_refined_engine.py` asserts that the file of record is still the independent file.

**How the earlier file was established** (superseded for the shared-role rows and the totals that contain them):
- The 21 workbook-representable cases were written into the real workbook, recalculated (LibreOffice) and compared row by row: **21 of 21 match**. G-D12a and G-D12b match with D12 off; their expected file holds the D12-on result.
- An independent Decimal implementation written from document 11 alone, fed with parameters built from the workbook by the seed rule in document 10 §9, reproduces **all 23** expected files exactly, including the D15 sums.

| ID | Test |
|---|---|
| ENG-002 | Determinism: run each case twice and get identical output, including row and line order. |
| ENG-003 | Normalisation: for each of `"mulesoft"`, `" MuleSoft "`, `"Mule Soft"`, `"ANYPOINT"`, `"MuleSoft Anypoint Platform"`, `"PLT-MS"` and `"MS"`, `canon()` gives `MuleSoft`. `"Financial services cloud"` gives `Financial Services Cloud`. `"Salesforce Service Cloud"` stays as written and raises UNKNOWN_PLATFORM. |
| ENG-004 | **Restated 2026-11-17 (PLAN §52/§53, package P3) in its first clause**: on G-T02 the weekly build load is 60; P8 0.25 gives 15, which rounds up to 20, and 0.30 gives 18, still 20, so 0.25 → 0.30 moves nothing. The clause is now **P8 PM 0.25 → 0.50 changes only the PM row** (30, a tie, rounds up to 40). Likewise P3 and P4 no longer reach the shared roles; `test_engine_params.py` shows each on a case where Band still decides a figure, and adds two rows for `ratioRoles.bands`. The rest stands. Parameters drive the engine. Taking G-T02 and changing exactly one value at a time gives the following: ~~P8 PM 0.25 → 0.30 changes only the PM row (Band);~~ P19–P21 change only contingency and the totals; `locationMap.Offshore.consultantLane` changes only the resource of Consultant lanes; P40 renamed to "Mule" removes MuleSoft special treatment for lines labelled MuleSoft. No hard-coded constant remains (a code search for 0.25, 40, 80, 400 and 1200 in `backend/app/engine` finds none). |
| ENG-005 | Empty roles: a line with hours 0 has route `none` and appears in line_allocation with zeros. |
| ENG-006 | Margin edge: with all rates 0, revenue with contingency is 0, margin and margin before contingency are NULL, and MISSING_RATE is not raised (the rates exist, at 0). |
| ENG-007 | **Superseded 2026-11-17 (PLAN §52/§53)** **at application level**: this stays an engine test and the engine's result is unchanged, but the application never asks for it, because such a scope fails gates G2 and G4 (REF-004). No routed scope: FSC lines Tester 40 h + QA 20 h, deal Low/Low/Onshore → 10 weeks, Principal Consultant 50 h as the only row, the lines receive 33.333333 and 16.666667 staffed hours, checks NO_ROUTED_SCOPE + UNMAPPED_ROLE, the D15 sums exact. |
| ENG-008 | Role matching: `" developer "`, `"DEVELOPER"` and `"Developer"` give identical output; `"Dev"` is UNMAPPED_ROLE; `snap_role` is stored as written. |
| ENG-009 | The Change Management row's type is `Scoped hours, spread evenly` (Calc O87) in every golden case that has one (6 rows). |

## 4. Seed (`seed/load_estimating_rules.py`)

| ID | Test |
|---|---|
| SEED-001 | On a fresh gate database, `v2.0.0.params` equals `tests/v2_seed_expected.json → params` (JSON equality). The rates of `PSA-2026-10-16` equal `→ rates`: 34 roles, bill and cost. |
| SEED-002 | `v2.0.0` is the only active rule set and `PSA-2026-10-16` the only active card; `v1-hours-only` is inactive and still PUBLISHED; `v0-prototype` is unchanged. |
| SEED-003 | Running the seed a second time changes nothing. With a tampered source file (checksum mismatch), `verify_sources.py` aborts before loading. |
| SEED-004 | Every `params.staffing.roleNames` value (through `pricedAs`) and every `locationMap` value has a rate on the card. |
| SEED-005 (added 2026-11-17, PLAN §52/§53) | `ratioRoles.bands` of the seeded rule set equals `handoff/sources/estimating/shared_role_bands.json`, whose checksum is listed in `SHA256SUMS.txt` and recorded in the seeded row's change note; `source_file` and `source_sha256` stay the workbook's. |

## 5. Schema proofs (`db/tests/v2_schema_tests.sql`, authored in the repository)

**SCH-001**: 8 checks are true. **SCH-002**: 13 rejections are raised (`V2PASS(1..13)`). The list is in document 10 §10. **SCH-003**: the v2 migration applied twice raises no error. **SCH-004**: `make db-gate` passes with the v2 migration. The reference design passed this: `PHASE 0 GATE: PASSED`. The repository migration must pass it too, and must meet SCH-001/002 at least, with the same 8 checks and 13 rejections or a documented superset.

## 6. API (`backend/tests/test_v2_api.py`)

| ID | Given / When / Then |
|---|---|
| API-001 | (Figures follow the regenerated G-LT01 vector, §3 note of 2026-11-17.) Given a revision with the G-LT01 lines (built as custom lines with those platforms, roles and hours), when calculated, then `full_estimate` equals the G-LT01 vector, `rule_version='v2.0.0'`, `rate_card_version='PSA-2026-10-16'`, the revision's `overall_size='Small'` and status CALCULATED. |
| API-002 | After calculate: `calculation_result` has every v2 column filled; `phase_allocation` has 8 rows; `staffing_row` rows = `full_estimate.rows`; Σ `role_allocation.hours` = `allocated_hours`; `line_allocation` has one row per line with the exact sums. |
| API-003 | Calculating twice gives the same input hash and identical outputs, and two runs are stored. |
| API-004 | `PUT settings {"overall_size":"Large"}` → 422 `SIZE_IS_DERIVED`, and nothing changes; by another user → 403; on a SUPERSEDED revision → 409 (the refusal order 403 → 409 → 422). The other 4 settings save as in v1. |
| API-005 | A settings change after calculate → `calculation_stale` true. Recalculating → false. The new run's `calc_*` columns equal the new settings. |
| API-006 | A revision with no lines → calculate 409 `NO_LINES`. With no active rule set (test transaction) → 409 `NO_ACTIVE_RULES`; with no active card → 409 `NO_ACTIVE_RATE_CARD`; nothing is written. |
| API-007 | **Superseded 2026-11-17 (PLAN §52/§53)** by REF-004: the G-UNK lines carry an unknown platform and an unmapped role, so they fail gates G3 and G2 and return no full estimate. G-UNK stays an engine golden case (ENG-001). Checks other than the gates still never block (REF-004, REF-013). Earlier text: Checks never block: G-UNK lines calculate SUCCEEDED, and `warnings` holds the v1 line warnings followed by 3 engine checks with `source:"engine"`. |
| API-008 | **Superseded 2026-11-17 (PLAN §52/§53)** in its last clause by REF-004: validate returns the gate results, and when a gate fails it returns no timeline, staffing plan or price. When every gate passes, `POST /validate` returns `engine_checks` equal to the checks the calculation would store. |
| API-009 | Try changes: on a calculated G-T02 revision, try `{complexity:"High", risk:"High", new_logo:true, location:"Offshore"}`. The response `tried` equals a calculation with those settings; no row is written to any table (counts before = after); no event and no audit. |
| API-010 | Clear all: 14 lines, then `POST /lines/clear {confirm:true}` gives `{removed:14}`, 14 `LINE_REMOVED` events, 1 `CLEAR_LINES` audit row, and a stored run still reconciling (SCH check 7). Without `confirm` → 422 `CONFIRM_REQUIRED`. With no lines → 409 `NOTHING_TO_CLEAR`. On a SUPERSEDED revision → 409 `REVISION_IMMUTABLE`. Another owner → 403. |
| API-011 | Remove one line after calculating: the stored run's `line_allocation` is unchanged, and the revision reads as stale. |
| API-012 | `delete_estimate` on a calculated estimate removes the staffing rows, grid, phases and line allocations (cascade), and the audit counts are as in v1. |
| API-013 | Error mapping: an attempt to update a published rule set through any route → 409 `RULES_PUBLISHED`, never 500. Writing to a frozen revision through the database guard → 409 `REVISION_IMMUTABLE` (closes the v1 gap). |
| API-014 | Hash continuity: a v1 run created before the upgrade keeps its `input_hash` (the pinned value of `test_same_input_same_hash_and_result` on a v1 snapshot), and its revision reads as not stale until calculated. |
| API-015 | **Restored 2026-11-19 (release 2.1.2, PLAN §53.9 answer 18; the owner, 2026-11-19: "the exported excel is not properly formatted and has so many unnecessary worksheets. The previous generated worksheet was okay; the only adjustment was to make it have the formulas such that if any adjustment is made, for example hours changed, the totals also get adjusted automatically.")**: the workbook has Full Estimate, Summary, Phases, Staffing and Lines traced, with no by-week money rows; the totals are formulas carrying their values (Full Estimate's resolved hours and total; Staffing's row totals, revenue, cost, week totals and grand totals; Phases' start, end and total; Summary's hours, revenue, contingency, price and, for MV, cost and margins; Lines traced's totals). For a non-MV user, no cell contains a cost rate, a cost or a cost formula. For an MV user, they are present and equal the run. Tests: `test_v2_api_try_clear.py` API-015 (two) and EXP-003; `handoff_v2/qa/export/recalc.py`. Earlier: **Superseded 2026-11-17 (PLAN §52/§53)** by REF-014: the value-only assertions are replaced by the formula workbook of document 09 §9 (sheets Scope, Parameters, Rates, Calc, Phases, Staffing, Summary, Description, Lines traced; formulas present with values in every export state). The visibility clause on cost and cost rates stands; its clause on margin before contingency follows REF-009. Earlier text: Export: the workbook has Full Estimate, Summary, Phases (8 rows), Staffing (rows × weeks, `=SUM` totals) and Lines traced. For a non-MV user, no cell contains a cost rate, a cost or a margin before contingency. For an MV user, they are present and equal the run. |
| API-016 | Connector: the `instructions` no longer contain "HOURS ONLY" and mention the full estimate; `set_revision_settings` has no `overall_size`; `try_revision_settings` and `clear_revision_lines` exist and map to existing paths (`test_mcp_catalogue_walk.py`). |

## 7. Governance: rules and rate cards (`test_v2_publish.py`)

| ID | Given / When / Then |
|---|---|
| GOV-001 | A non-ADMIN user gets 403 on every `/admin/estimating/*` route. |
| GOV-002 | Draft P8 = 0.30 with 3 open calculated revisions by 2 owners and 1 SUPERSEDED. Impact preview lists exactly the 3 open revisions with before → after equal to an engine run with the draft, and writes nothing. |
| GOV-003 | Publish without a change note → 422 `CHANGE_NOTE_REQUIRED`. Publish with a note: `v2.1.0` is PUBLISHED and active; `v2.0.0` is inactive; the 3 open revisions have a new run with `triggered_by='RULE_PUBLISH'`, `run_by` = the Administrator, rule `v2.1.0`, and equal the preview; the SUPERSEDED revision is untouched; there is 1 `PUBLISH_RULES` audit row and 3 `RECALCULATE_ON_PUBLISH` rows; "estimates on older rules" = 0. |
| GOV-004 | Invalid drafts are refused with `RULES_INVALID` and the failure list: P3 = 0; min > max; ladder not ascending; a location missing; a staffed role without a rate; a missing canonical platform; an alias to an unknown platform. |
| GOV-005 | A second draft → 409 `DRAFT_EXISTS`. Discarding a draft leaves no row. |
| GOV-006 | A rate card uploaded from the source export gives a draft whose 34 rates equal the seed's. With one currency changed to EUR → 422 `RATE_CARD_CURRENCY`. Removing "Consultant" (the priced-as target for Business Analyst Consultant) → publish refused with `RATE_CARD_INVALID` naming it. |
| GOV-007 | Publish a card with Developer 230 → 240: the open revisions are recalculated with `triggered_by='RATE_CARD_PUBLISH'`, only Developer rows' revenue moves, the previous card gets `effective_to` and becomes inactive, and the history shows the diff. |
| GOV-008 | History shows every version with publisher, time, note, diff and recalculated count. |

## 8. Analytics exactness (`test_v2_analytics.py`)

Fixture: 12 estimates by 3 owners, built from golden-case lines and library items, with varied settings, one archived, one with 2 revisions, and custom lines repeated across 3 estimates. The v1 nightly job and the scout are run in the test.

| ID | Test |
|---|---|
| ANA-001 | The basis counts 11 estimates (the archived one excluded) and uses the highest revision with a full run. |
| ANA-002 | For each view and each measure, every number equals an independent SQL query over `estimate.*` for the same filters (all filter combinations of period × location × complexity, 2 values each). |
| ANA-003 | The category buckets equal the Results screen buckets (`_hours_by_offering`) for each basis revision. |
| ANA-004 | Drift and scoped together equal `insight.scope_item_usage_stats`, `pattern_change` and `scope_item_cooccurrence` as written by the v1 job (no second rule). The recurring custom items equal `govern.scout_cluster`. |
| ANA-005 | No response contains an estimate name, a client name, a user id or an email. A recursive key and value scan of every response checks this. |
| ANA-006 | `measure=cost` for a non-MV user → 403 `MEASURE_NOT_PERMITTED`. For an MV user it equals Σ cost. |
| ANA-007 | Live: recalculating one estimate with a different location changes the delivery-by-location figures on the next request. |
| ANA-008 | Each insight appears only when its rule (document 12 §5.7) holds, and its numbers equal the view's numbers. |
| ANA-009 | The CSV of each table equals the response's rows. |

## 9. Visibility (`test_v2_visibility.py`)

| ID | Test |
|---|---|
| VIS-001 | **Superseded 2026-11-17 (PLAN §52/§53)** in its margin clauses by REF-009: the margin follows the "Include contingency" tick for every estimator. What stands: an ESTIMATOR without MARGIN_VIEWER gets no `cost` and no `cost_rate` key anywhere in `GET /revisions/{id}`. Earlier text: ESTIMATOR without MARGIN_VIEWER: `GET /revisions/{id}` has no `cost`, `cost_rate`, or `margin_before_contingency` key anywhere; gross `margin` is present. |
| VIS-002 | MARGIN_VIEWER (and ADMIN): every cost field is present and equals the stored run. |
| VIS-003 | The same holds for the calculate response, Try changes, the export, the connector and analytics. |
| VIS-004 | An estimate remains visible only to its owner. Try, Clear all and export by another user → 403 (v1 rule). |

## 10. Browser acceptance criteria (new, continuing AC-047)

| ID | Given / When / Then |
|---|---|
| AC-048 | **Superseded 2026-11-17 (PLAN §52/§53)** in its figures and its last clause: the staffed hours and the price follow the regenerated G-LT01 vector (§3: 1,810 staffed hours and $416,400 without contingency at release 2.1.0, stated in the spec as literals), the estimator first chooses the four adjusting factors (AC-071), the price is shown without contingency until the box is ticked (AC-072), and the lines-traced table is no longer on Results (AC-074). Earlier text: Given a saved estimate with LT-01 scope, when the estimator proceeds to the full estimate, then Results shows 14 weeks, 1,190 staffed hours and $302,452.50, the 8 phases with their weeks, the role summary and the week grid, and the line totals equal the stat cards. |
| AC-049 | The Workspace header and the Results workbar show no revision number; "New revision" still creates revision 2. |
| AC-050 | Clear all asks first; Keep leaves every line; Remove all empties the list, shows "N lines removed", and the estimate reads as stale on Results. |
| AC-051 | **Superseded 2026-11-17 (PLAN §52/§53)** by AC-071 for where the settings are chosen: at the adjusting-factors step, nothing pre-selected. What stands: size is never selectable, risk sets contingency with its percentages, and "reference only" appears nowhere. |
| AC-052 | Try changes shows current → tried deltas, changes nothing until Apply, and Apply recalculates with the new settings. |
| AC-053 | **Superseded 2026-11-17 (PLAN §52/§53)** in its example by AC-070: an unmapped role is now a gate result (G2) and no full estimate appears. The criterion stands for a check that is not a gate: a lane shortfall is shown on Results as a Check, and the full estimate still appears. |
| AC-054 | An estimator without MARGIN_VIEWER sees no cost or cost rate on Results, Try changes or Analytics; a Margin Viewer does. |
| AC-055 | A worksheet import whose platform is "Mulesoft" produces the MuleSoft Data Architect row, the same as the library spelling (G-MS02). |
| AC-056 | The Analytics area opens with the basis line, filters in one row, and a measure switch defaulting to scope hours. |
| AC-057 | Which offerings are delivered most: switching the measure reorders by that measure; Copy and Download CSV give the shown rows. |
| AC-058 | Outside the offerings shows enabling, delivery services, gaps by cluster and custom scope, each adding up to the overview's outside share. |
| AC-059 | Custom scope delivered repeatedly lists the scouted cluster; an Administrator's Propose to library opens the candidate with its evidence. |
| AC-060 | Hours drift lists the item the nightly job flagged and links to Pattern changes. |
| AC-061 | Delivery shows duration distribution and staffed hours by role; margin by role only for MV. |
| AC-062 | No analytics screen shows another estimator's estimate name or client. |
| AC-063 | Admin › Estimating › Rules shows every parameter with its workbook ID and placeholder badges; a non-Administrator cannot open it. |
| AC-064 | Edit as draft, change P8, Preview impact lists the open estimates with before → after, Publish with a note: Results of an affected estimate shows the new figures and the new rules version. |
| AC-065 | Publishing without a change note is refused, with the rule named. |
| AC-066 | Admin › Estimating › Rate card shows 34 roles; uploading the same export with one changed rate shows the one-line diff; publish recalculates. |
| AC-067 | History shows both publications with their notes; "Estimates on older rules" is 0. |
| AC-068 | **Restored 2026-11-19 (release 2.1.2, PLAN §53.9 answer 18; see API-015 for the owner's words)**: the export is release 2.0.0's five sheets with formulas (document 09 TRD-V2-EXP-009); its totals equal Results; the margin with contingency appears only when the box is ticked. Test: `acceptance.spec.ts` AC-068 (amended). Earlier: **Superseded 2026-11-17 (PLAN §52/§53)** by REF-014 and AC-075: the export is the formula workbook of document 09 §9. What stands: its totals equal Results. |
| AC-069 | Every new screen is readable in both console themes (extends AC-037), and the week grid scrolls inside its panel at 1280 px and 390 px widths without page scroll. |

## 11. Version 1 tests that change (and only these)

| Test | Why | Replacement |
|---|---|---|
| `test_calculation.py::test_hours_by_role_and_platform` | Asserts `rule_version == "v1-hours-only"` | Asserts `"v2.0.0"`; every other v1 assertion stays |
| `test_calculation.py::test_a_deal_setting_change_makes_the_total_stale`, `::test_the_shown_run_is_the_one_that_describes_the_lines` | Send `overall_size` (B3) | Send the 4 settings without size |
| `test_console_release.py` (settings test, lines 14–28) | Writes `overall_size` | Writes `delivery_location`; adds an assertion that `overall_size` → 422 `SIZE_IS_DERIVED`. Lines 41–46 (`"Enormous"` → `VALIDATION`) and line 102 (a non-owner's `overall_size` → 403) are **unchanged** |
| `test_estimate_visibility.py:300` | Uses `{"overall_size":"Large"}` as the example write by a non-owner | **Unchanged**: the owner check refuses it 403 before the size refusal |
| `test_vertical_slice.py:36`, `test_estimates.py:13` | Assert `rule_version == "v1-hours-only"` | Assert `"v2.0.0"` |
| `test_import_export.py:172`, `:231–232` | Asserts the three v1 sheets and an empty reserved Phases sheet | Asserts the five sheets of TRD-V2-EXP-002 and the eight phases on Phases summing to the run's total weeks. Owner's instruction 2026-10-20: "All old tests must be updated". Restored 2026-11-19 (release 2.1.2): the five sheets again, the sheet named Full Estimate, with formulas. **Superseded 2026-11-17 (PLAN §52/§53)**: replaced again in package P10 by the nine sheets and the formula assertions of REF-014 |
| `test_import_export.py:225` | Asserts the export Summary's "Overall size" is the default `Medium` | Asserts `Small`: the size is derived by the calculation (B3; 48 build hours). Confirmed by the product owner 2026-10-20 |
| `test_mcp_catalogue_walk.py:145` | `set_revision_settings` with size | Without size |
| `test_mcp.py:214` | Asserts "HOURS ONLY" in the instructions | Asserts the v2 instruction text (TRD-V2-MCP-001) |
| `test_pipeline_qa.py:43` | Raw SQL sets `overall_size` to make a run stale | Unchanged: raw SQL is allowed, and the size is still in the hash |
| `e2e AC-006 setup` (line 352) | Expects the disabled `v2-panel` | Expects the full estimate (phases with weeks) |
| `e2e AC-006, AC-007, AC-025` (`revision-heading` "Revision 1") | Revision label removed from the build screen | Assert the estimate name heading; the revision number is asserted on My estimates |
| `e2e AC-031` (line 1399) | Clicks `set-overall_size-Large` | Clicks `set-risk_level-High`; asserts size is read-only |
| `test_import_export.py:177–179` | "hours only" must not appear: still true. `Revision 1 · exported` in the export: unchanged | No change. Listed so that it is not changed by mistake |

**Further changes of 2026-11-17 (PLAN §52/§53).** These existing tests change with the refined estimating model, each in the package named, and only as stated:

| Test | Why | Replacement |
|---|---|---|
| The engine tests that assert a shared role's weekly hours from its base hours over its span (`test_engine_golden.py`, `test_engine_properties.py`, `test_engine_edge_cases.py`) | The hours-over-the-span base is removed from the engine and from the tests (PLAN §52.3, §52.11) | The regenerated golden file and REF-001, in P3 |
| `test_estimates.py::test_override_without_reason_is_refused_naming_the_rule` | A reason for adjusted library hours is optional (D30); migration 0026 drops `line_override_needs_reason` | Asserts that the adjustment is accepted with and without a reason and that the check counts those without (REF-010), in P6 |
| `test_v2_visibility.py` (VIS-001..003, the margin assertions) | The margin follows the saved tick for every estimator (D29) | REF-009, in P5 |
| `test_v2_api.py` (API-007, API-008) and any test that calculates a scope failing a gate and expects a full estimate | The gates (D25) | REF-004, in P5 |
| Tests that calculate without choosing the four settings, relying on the column defaults | The settings are chosen at Calculate; a revision never calculated with them fails G5 (D28) | Send the four settings with the first Calculate, in P5 and P7 |
| `test_import_export.py` (the import's filled blanks; the export's value-only assertions, API-015) | The import fills no blank (D28); every export is the formula workbook (D32); since 2026-11-19 release 2.0.0's five sheets with formulas (TRD-V2-EXP-009) | REF-010 in P6; REF-014 in P10 |
| `test_mcp.py` (the instruction text on margin before contingency) | TRD-V2-MCP-004 | The amended text, in P7 |
| `e2e/tests/qa_lt01.spec.ts` (screenshots) | PLAN §53.4 P11 | The e2e walk on a synthetic estimate (`refinement.spec.ts`), in P11 |

Fixtures are audited for data taken from a real deal or export, and any found is replaced by a synthetic equivalent (PLAN §52.12 principle 6). `G-LT01*` and G-MS03 are built on the QA's own made-up deal, are synthetic, and stay; they are regenerated with the rest (PLAN §52.14).

## 12. Non-functional

| ID | Test |
|---|---|
| NFR-001 | Calculate p95 ≤ 1.5 s for 300 lines over 60 weeks (`make perf`). |
| NFR-002 | Publish recalculating 500 open revisions ≤ 60 s. |
| NFR-003 | Each analytics view p95 ≤ 800 ms with 2,000 estimates and 100,000 line facts. |
| NFR-004 | Try changes p95 ≤ 700 ms. |
| NFR-005 | The rollback drill: deploy v1.37.0 code on a v2 database; v1 screens work and no error is logged (document 09 TRD-V2-OPS-004). |

## 13. Traceability: business requirement → tests

| BR | Tests |
|---|---|
| BR-V2-01 timeline | ENG-001, API-001, AC-048 |
| BR-V2-02 staffing plan | ENG-001, API-002, AC-048 |
| BR-V2-03 workbook reproduction | ENG-001 (21 parity cases), SEED-001 |
| BR-V2-04 size derived, settings | API-004, API-005, AC-051 |
| BR-V2-05 totals | ENG-001, API-001, ENG-006 |
| BR-V2-06 line trace | ENG-001 (D15), API-002, API-011, AC-048 |
| BR-V2-07 visibility (amended 2026-11-17) | VIS-001..004 as amended, REF-009, AC-054, AC-072 |
| BR-V2-08 checks (amended 2026-11-17) | ENG-001, REF-004, REF-013, AC-053 as amended, AC-074 |
| BR-V2-09 versions recorded, reproducible | API-001, API-003, ENG-002 |
| BR-V2-10 Try changes | API-009, AC-052 |
| BR-V2-11 export (amended 2026-11-17) | REF-014, AC-075 |
| BR-V2-12 gates | REF-004, REF-012, AC-070 |
| BR-V2-13 staffing adjustments | REF-002, AC-073 |
| BR-V2-14 description and checks | REF-011, REF-013, AC-074 |
| BR-V2-15 contingency tick | REF-009, AC-072, AC-076 |
| D26, D27 shared roles | REF-001, REF-003 |
| D28 factors chosen, nothing pre-filled | REF-008, REF-010, AC-071 |
| D30 optional reason | REF-010 |
| BR-V2-20 parameters in the console only | ENG-004, GOV-001, AC-063 |
| BR-V2-21 draft, impact, publish, recalculate | GOV-002, GOV-003, AC-064 |
| BR-V2-22 open vs frozen | GOV-003 |
| BR-V2-23 rate card | SEED-001, GOV-006, GOV-007, AC-066 |
| BR-V2-24 audit and history | GOV-003, GOV-008, AC-067 |
| BR-V2-30..37 analytics | ANA-001..009, AC-056..062 |
| BR-V2-40 v1 kept | §11, the full v1 suite |
| BR-V2-41 settings dialog | AC-051 |
| BR-V2-42 revision label, Clear all | API-010, AC-049, AC-050 |
| BR-V2-43 backfill | OPS check: after `recalculate_open --reason BACKFILL`, every non-archived estimate whose latest revision had a run has a full run (`analytics.v_estimate_basis` count = that count) |
| MuleSoft decision | ENG-003, G-MS01..05, AC-055 |

## 14. The refined estimating model (added 2026-11-17, PLAN §52/§53)

Source: PLAN §52.12 (acceptance) and §53.5 (tests written before the code). Nothing in this section is built yet.

**Principles** (PLAN §52.12):
1. Synthetic inputs only: no client name, estimate name or data taken from a real or sample estimate.
2. An expected value never comes from the code under test: it comes from the recalculated workbook where the workbook can express the case, otherwise it is worked by hand from the rule's wording and written before the code.
3. Each boundary is tested just below, at and just above.
4. Every gate, validation rule and refusal is tested for refusing and for letting the nearest valid input through.
5. Properties are tested on seeded random scopes where a rule holds for all inputs.
6. The existing fixtures are audited; any taken from a real deal or export is replaced by a synthetic equivalent.

### 14.1 Acceptance tests

| ID | Area | Accepted when |
|---|---|---|
| REF-001 | Shared roles | For random scopes each shared role's weekly hours = the nearest band of pct × its base, flat across its span (base: the weekly build load of all lanes; of the platform's lanes for its Solution Architect; of the MuleSoft Developer lane for its Data Architect). In the golden file every figure the workbook governs equals the recalculated workbook, and the shared-role rows equal a calculation written from PLAN §52.3 that shares no code with the engine (`handoff_v2/qa/review/independent_engine.py`, extended first; `handoff_v2/qa/parity/parity.py` keeps checking every other figure against the workbook). The engine reproduces the regenerated `v2_golden_expected.json` exactly. Worked example: Developer 320 h and Consultant 160 h on one platform, Medium, Low risk, Onshore gives a weekly build load of 60, 25 % of it 15, and each shared role 20 h a week. |
| REF-002 | Staffing adjustments | An adjusted cell changes exactly its row's hours, revenue and cost, its week's total, and the estimate's hours, revenue, cost, contingency and both margins, each equal to the sum worked by hand. The rule's figure stays readable. Clearing the adjustment restores the rule's figures to the cent. Line totals still equal the estimate totals. A frozen revision refuses an adjustment. Cost and cost rates keep their visibility. An adjustment is kept across a recalculation where its row and week still exist, and dropped and listed where they do not. Only rows the rules produced can be adjusted. |
| REF-003 | Boundaries | Each just below, at and just above: size at P17 and P18; the ladder at 320/321 and 960/961 h; the Solution Architect at P10; Band at a .5 tie; the shared-role rounding at its two ties: just below 15 gives 10 and 15 gives 20; just below 30 gives 20 and 30 gives 40. |
| REF-004 | Gates | Each gate G1–G5 alone: a minimal failing scope returns no timeline, staffing or price from Calculate, Try changes and validate, and names its lines; the one correction lets it through. A blank platform is reported as `BLANK_PLATFORM`. The 21 Marketing Cloud Solution Architect items and the 2 Agentforce Architect items pass G2. A scope of Change Management or Data Architect hours only stops at G4. With every gate passed, every other check reports and does not block. |
| REF-005 | One hours figure | For random fractional quantities Calculate, Try changes, validate and the publish preview return identical totals. The case of PLAN §52.10 row 1 (97.56 h × 4.10) gives the same size in all four. |
| REF-006 | Validation | Every rule of PLAN §52.10 row 2 refuses its invalid value and accepts the nearest valid one: P1 > 0; P2 a whole number ≥ 1; P4 > 0; P5 ≤ P1; P16 > 0; phase weeks and thresholds whole numbers; P29 ≤ P31; ladder builders consecutive, a rung's maximum ≥ 1, the last rung open; labels distinct and non-empty; `ratioRoles.bands` one or more numbers, strictly ascending, each greater than 0, the highest not above P5. No rule set that passes can raise in the engine on any random scope, a rule set whose phases are all 0 weeks included. |
| REF-007 | Matching | Case and spacing variants of every role and platform, and of the MuleSoft label (`platformLabels.mulesoft` saved as "Mulesoft" or with a trailing space), give identical output. Validation refuses a MuleSoft label that is not itself a canonical platform on the key (an alias included), two scope role labels or two canonical platforms that differ only in case, and an alias that collides with another platform's key. |
| REF-008 | Factors | Location never changes hours or weeks; risk changes only contingency; size cannot be set; no factor has a value before it is chosen. |
| REF-009 | Contingency | Unticked: the figures and the margin shown are the stored ones without contingency. Ticked: the stored ones with it. The same for every role. The tick survives a reload and does not change the input hash. My Estimates, the export and the connector show the estimate as saved. Cost and cost rates still reach only ADMIN and MARGIN_VIEWER. |
| REF-010 | Custom lines, import, reasons | A custom line is incomplete without a chosen role and hours above zero, and asks for no reason. An import row with a blank role, Level, quantity or hours is marked incomplete and nothing is filled. The import resolves a role on the key to the library's spelling ("developer" is stored as "Developer"); a role with no match leaves the row incomplete. A library line's hours are adjusted with and without a reason, both accepted, and the check counts those without. |
| REF-011 | Description | Every number, role, platform and phase in the text is in the run's fact record. Every derived value and every staffing row has an entry. No entry names a rule or a branch that did not apply. One run always gives the same text. The application makes no call to any model or outside service to produce it. |
| REF-012 | Existing estimates | After the publish, every open revision that passes the gates has a run on the new rule set; one that fails shows no price anywhere and lists what to complete; a frozen revision is unchanged. |
| REF-013 | Reconciliation | Row total = Σ weeks; estimate = Σ rows; line trace = estimate, as today, with and without adjustments. |
| REF-014 | Export | Amended 2026-11-19 (release 2.1.2, TRD-V2-EXP-009): the five sheets with no Parameters, Rates or Calc sheet, so the clauses on an edited rate and parameter and on cost by week no longer apply; a typed-over week moves its row total, revenue and cost (MV only), its week total and the Summary; a typed-over line's hours move the total hours and the Summary's hours by role and platform; every formula carries its value; cost only for ADMIN and MARGIN_VIEWER. Earlier: Each golden case recalculated in a spreadsheet engine equals the engine on Staffing, Phases and Summary. A week cell typed over moves its row total, revenue and cost, its week total and Summary. An edited quantity, rate and parameter match the engine on the edited inputs. An estimate with adjustments exports the adjusted figures and the same totals as the screen. Formulas are present with their values in every export state (calculated, adjusted, not yet calculated); no total, revenue, cost or margin cell holds a typed number. Cost rates and cost formulas are written only for ADMIN and MARGIN_VIEWER. |

### 14.2 Tests by package (written before the code)

| ID | Package | Test file | What it proves |
|---|---|---|---|
| REF-P2 | P2 rule set and validation | `backend/tests/test_v2_publish.py`, `test_rule_params_refined.py`, `test_refined_validation.py` (adopted from the QA draft), `test_seed_estimating.py` (SEED-005) | each validation refuses its invalid value; no accepted rule set can raise in the engine on a random scope; bands ascending and positive (REF-006, REF-007) |
| REF-P3 | P3 engine | `test_refined_engine.py` (adopted from the QA draft), `test_engine_golden.py`, `test_engine_properties.py`, `test_engine_edge_cases.py`, `test_engine_params.py`, `test_engine_no_constants.py` | the regenerated golden file exactly; shared role = nearest band of pct × its base, flat; ties up at 15 and 30; case and spacing variants identical; no rule number in the package (REF-001, REF-003, REF-007) |
| REF-P4 | P4 migration 0026 | `test_migration_0026.py` (new), `make db-gate` | columns, keys, the trigger on a frozen revision, the dropped check |
| REF-P5 | P5 calculation | `test_gates.py` (new), `test_staffing_adjustments.py` (new; expected money worked by hand in `refined_estimates.py`), `test_calculation.py`, `test_v2_api.py`, `test_v2_api_try_clear.py`, `test_v2_visibility.py`, `test_rules_need_publishing.py` | each gate alone; one hours figure on fractional quantities; adjustments carried to hours, revenue, cost, contingency and margins to the cent; cleared adjustments restore the rule's figures; reconciliation; who sees what (REF-002, REF-004, REF-005, REF-009, REF-013) |
| REF-P6 | P6 lines and import | `test_incomplete_lines.py` (new), `test_import_export.py`, `test_estimates.py` | no blank filled; role resolved on the key; a reason optional (REF-010) |
| REF-P7 | P7 API and connector | `test_staffing_adjustment_routes.py` (new: set, clear, list, preview, the tick, My Estimates as saved), `test_mcp.py`, `test_mcp_catalogue_walk.py`, `test_mcp_contract.py`, `make openapi-check` | the contract as documented (document 09 §5, §10) |
| REF-P8 | P8 description | `test_description.py` (new): all 23 golden and 47 edge cases through a checker written from the contract; every branch of the branch table of document 11 §11 reached, with its sentence; an injected number, role, platform or phase refused; the served description equal in Calculate and in the revision, and equal for a Margin Viewer | every number, role, platform and phase in the text is in the fact record or the run; every value and row has an entry; one run, one text (REF-011) |
| REF-P10 | P10 export | `test_export_workbook.py` (removed 2026-11-19 with the nine-sheet workbook; its place is taken by `test_v2_api_try_clear.py` API-015 and EXP-003 and `recalc.py`) (was new: the nine sheets; formulas with their values in every state; no typed total; the plan equal to the screen's; adjusted cells; the tick on Parameters; cost only for a Margin Viewer; LibreOffice recalculation of an API export, of the script's synthetic set and of six golden cases), `test_import_export.py`, `test_v2_api_try_clear.py` (API-015 rewritten), `test_gates.py`, `handoff_v2/qa/export/recalc.py` | formulas present with values in every export state; no total, revenue, cost or margin cell holds a typed number; a recalculated export equals the engine; a typed-over week moves its row, its column and the Summary; an edited scope hour and parameter match the engine (REF-014) |
| REF-P9 | P9 screens | `e2e/tests/acceptance.spec.ts` (amended: the factors step, the optional reason, no pre-chosen role, the LT-01 figures read from the golden file, the removed table and rows, AC-053 rewritten for gate G1), `refinement.spec.ts` (new: REF-UI-01 to REF-UI-08), `analytics.spec.ts` (Calculate carries the settings) | the approved screens' behaviour, on a synthetic estimate (AC-070..076) |
| REF-P10 | P10 export | `test_import_export.py`, `handoff_v2/qa/export/recalc.py` | formulas present with values in every export state (calculated, adjusted, not yet calculated); no total, revenue, cost or margin cell holds a typed number; recalculated export equals the engine; a typed-over week moves its row, column and Summary (REF-014) |
| REF-P10b | Owner decisions of 2026-11-18 and the QA review of P10 | `test_migration_0027.py` (new), `test_incomplete_lines.py` (the column written by the import, G1 failing with the LINE_ADDED events deleted, a member cleared with no event, a copy carrying it), `db/tests/v2_schema_tests.sql` (14th rejection), `test_refined_engine.py` (H7, H8 and the D12 tests reversed: an Architect scope line is excluded and staffs nothing), `test_gates.py` (G2 passes a library role the rules do not count, fails any other), `test_rule_params_refined.py` and `test_refined_validation.py` (no list of Solution Architect scope labels), `test_engine_params.py`, `test_description.py` (the entry `scope_not_counted`), `test_staffing_adjustment_routes.py` (thirteen checks; UNMAPPED_ROLE names the lines; a custom line's role changed to Developer enters the build hours; SCOPED_NOT_STAFFED), `test_export_workbook.py`, `recalc.py` (ninth check: capacity warnings, a platform added through a spare lane, excluded lines named and counted once their role counts), e2e REF-UI-09 and REF-UI-10 | Level and quantity nobody chose are held on the line; a Solution Architect comes only from the share and every such week is 10, 20 or 40; a scope line the rules do not count is left out and the estimator is told what, why and what to do; scoped hours not staffed are counted; the workbook warns past its capacity; the factors are a pop-up on every way in |
| REF-P13 | P13, the description's paragraphs | `test_description.py` (`test_each_paragraph_is_true_and_its_figures_are_the_files_of_record` over every golden and edge case and H1 to H13; `test_a_paragraph_says_what_it_starts_from_and_what_it_means`; the shape test now two to five sentences) | each entry two to five sentences; every number a fact of the run; every row, phase, total and derived figure an entry reads equal to QA's files of record; the Rule and Arithmetic rows not repeated; no cost text |
| REF-P12 | P12, the role of a library line on the estimate | `test_line_chosen_role.py` (new), `db/tests/v2_schema_tests.sql` (15th and 16th rejections), `test_incomplete_lines.py`, `test_staffing_adjustment_routes.py`, `test_description.py`, `recalc.py`, `qa/release/verify_2_1_0.py`, e2e REF-UI-10 and REF-UI-11; QA's hand-worked H11 to H13 | chosen upfront or later; a library Solution Architect item chosen as Developer enters that platform's build lane and the estimate equals the independent calculation; back to the library's role it is excluded again; a frozen revision refuses it; a copy carries it; `gsim.scope_item` unchanged; cost rules unchanged |
| REF-P11 | P11 release | `test_v2_backfill.py`, `test_v2_publish.py` | every open revision recalculated or listed; frozen revisions untouched (REF-012) |

### 14.3 Browser acceptance criteria (continuing AC-069)

On a synthetic estimate, against the approved screens of document 12 §9.

| ID | Given / When / Then |
|---|---|
| AC-070 | Given a scope with a custom line that has no role, no hours or a placeholder name, then no full estimate is shown: the page says it is not produced yet and lists each gate as OK or Fix with its lines; incomplete lines come first in the Workspace with the missing fields marked; completing the line lifts the gate. |
| AC-071 | At the full-estimate step the four adjusting factors show nothing selected; Calculate is not available until all four are chosen; size is never a choice and is shown only once a calculation has derived it. |
| AC-072 | Results opens without contingency. Ticking "Include contingency" shows the contingency amount at the risk level's percentage, the revenue with contingency and the margin with it; the tick survives a reload; the margin follows the tick for an estimator without MARGIN_VIEWER, who still sees no cost or cost rate. |
| AC-073 | A staffing row is set to N hours a week for the whole row, a phase, a run of weeks and one week, and a single cell is typed into: the row total and its revenue, each week's total, staffed hours, revenue and margin recalculate as the figure changes; the adjusted cell shows what the rules gave; "Back to the rules" and "Clear all adjustments" restore the rules' figures. |
| AC-074 | Results shows "How this estimate was produced" with an entry for each derived value and each staffing row, the build-lane table and the checks as OK or Check; it shows no "Revenue by week" or "Cost by week" row and no lines-traced table. |
| AC-075 | Amended 2026-11-19 (release 2.1.2): the five sheets of TRD-V2-EXP-009, a Staffing total a formula with its value. Earlier: The export of a calculated estimate opens with the nine sheets of document 09 §9, and a total on Staffing is a formula with its value. |
| AC-076 | My Estimates shows each estimate as saved: with contingency when saved ticked, without when not; "Staffing adjusted" for an adjusted plan; "Scope to complete" and no price for an estimate that fails a gate. |

