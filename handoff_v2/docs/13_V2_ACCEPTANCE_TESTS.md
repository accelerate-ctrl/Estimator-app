# Estimator Version 2: Acceptance Tests

Document 13 of the handoff set. Version 2 is **complete** only when every test in this document passes on a fresh database built by `make db-gate`, and every version 1 test passes either unchanged or as replaced in §11. Each test has an ID and an exact expected outcome. "Approximately" appears nowhere: money is compared to the cent, hours to 0.01, and margins to 1e-6 unless a column's stored precision says otherwise.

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

## 2. Definition of complete

1. Every ID in §3–§10 passes.
2. The v1 suite passes with exactly the replacements in §11, and no other v1 test is edited or skipped.
3. `validation.sql` (with amendments V-A1 and V-D1 once approved), `verify_grants.sql` (with G-V1 and G-V2) and `make openapi-check` pass.
4. The traceability matrix in §13 has no business requirement without a passing test.

## 3. Engine golden vectors (`tests/v2_golden_cases.json` → `tests/v2_golden_expected.json`)

**Test ENG-001** (one parametrised test per case). Run the engine with `v2_seed_expected.json` (params and rates as the seed must produce them) on each case's lines and deal. For every case, assert all of the following:
- `derived` (size, roleTier, builders, sprints, buildWeeks, totalWeeks) equals the expected values;
- the 8 phases, with weeks, start and end, are equal;
- the rows are equal **in order**: role, platform, type, headcount, the weekly hours vector, hours, bill rate, revenue, cost rate, cost;
- the totals (staffed hours, revenue, contingency, revenue with contingency, cost, gross margin, margin before contingency) are equal;
- the set of check codes is equal;
- for each line: the route, staffed hours (to 1e-4) and revenue (to 0.01);
- the exact D15 sums of document 11 §10 hold.

| Case | What it pins | Workbook parity | Weeks | Scope h | Staffed h | Revenue with contingency | Cost | Checks |
|---|---|---|---|---|---|---|---|---|
| G-T01 | Single Consultant lane | MATCH | 14 | 140 | 540 | 132,600.00 | 48,660.00 | — |
| G-T02 | FSC Dev 320 + Cons 160, Medium | MATCH | 19 | 480 | 1,315 | 298,275.00 | 116,760.00 | — |
| G-T03 | Ladder edge 320 h (1 builder, 4 sprints) | MATCH | 19 | 320 | 840 | 204,600.00 | 81,510.00 | — |
| G-T04 | Ladder edge 321 h (2 builders, 3-sprint minimum) | MATCH | 16 | 321 | 815 | 197,050.00 | 78,865.00 | LANE_SHORTFALL |
| G-T05 | Ladder edge 961 h (3 builders, 6-sprint minimum) | MATCH | 25 | 961 | 2,485 | 574,425.00 | 228,450.00 | — |
| G-T06 | 2,000 h lane, duration grows | MATCH | 35 | 2,000 | 5,365 | 1,229,750.00 | 490,075.00 | LANE_SHORTFALL |
| G-T07 | Second platform under the SA minimum | MATCH | 19 | 330 | 850 | 206,900.00 | 82,460.00 | — |
| G-T08 | High, new logo, offshore, MuleSoft, CM, DA (two Offshore Developer rows on one platform) | MATCH | 23 | 1,180 | 3,175 | 584,347.50 | 209,540.00 | LANE_SHORTFALL |
| G-T09 | Unrecognised role | MATCH | 25 | 1,190 | 2,770 | 625,475.00 | 246,775.00 | UNMAPPED_ROLE |
| G-T10 | Nearshore; size derived (no override, B3) | MATCH | 16 | 300 | 800 | 152,800.00 | 54,340.00 | LANE_SHORTFALL |
| G-LT01 | Workbook test deal LT-01 | MATCH | 14 | 390 | 1,190 | 302,452.50 | 118,660.00 | — |
| G-LT01-OFF | LT-01 offshore | MATCH | 14 | 390 | 1,190 | 226,012.50 | 86,960.00 | — |
| G-LT01-NEAR | LT-01 nearshore, low risk | MATCH | 14 | 390 | 1,190 | 243,850.00 | 95,960.00 | — |
| G-LT01-HIGH | LT-01 high, new logo, high risk | MATCH | 16 | 390 | 1,470 | 399,740.00 | 151,255.00 | — |
| G-MS01 | MuleSoft deal, library items only | MATCH | 25 | 1,216 | 3,200 | 778,050.00 | 298,250.00 | LANE_SHORTFALL |
| G-MS02 | G-MS01 written "Mulesoft" (import) | MATCH | 25 | 1,216 | 3,200 | 778,050.00 | 298,250.00 | LANE_SHORTFALL |
| G-MS03 | LT-01 written "MuleSoft Anypoint Platform" | equals G-LT01 | 14 | 390 | 1,190 | 302,452.50 | 118,660.00 | — |
| G-MS04 | Small MuleSoft add-on: 5 h/wk Data Architect minimum | MATCH | 12 | 72 | 420 | 102,900.00 | 40,030.00 | — |
| G-MS05 | MuleSoft Consultant hours | MATCH | 14 | 188 | 710 | 176,505.00 | 65,910.00 | LANE_SHORTFALL, MULESOFT_CONSULTANT |
| G-D12a | Scoped SA above the share of build | MATCH with D12 off | 16 | 988 | 1,930 | 480,585.00 | 176,440.00 | — |
| G-D12b | Architect scoped, no lane on its platform | MATCH with D12 off | 16 | 229 | 810 | 205,800.00 | 78,090.00 | — |
| G-UNK | Unknown platform and unmapped role | beyond the workbook | 16 | 270 | 710 | 172,900.00 | 68,890.00 | UNKNOWN_PLATFORM, UNMAPPED_ROLE, LANE_SHORTFALL |
| G-7P | Seven build platforms (workbook stops at six) | beyond the workbook | 14 | 700 | 2,580 | 599,750.00 | 217,260.00 | — |

**Refinement 1 (2026-10-20):** the six Change Management rows of `v2_golden_expected.json` carry `"type": "Scoped hours, spread evenly"`; no number changed.

**How this was established**:
- The 21 workbook-representable cases were written into the real workbook, recalculated (LibreOffice) and compared row by row: **21 of 21 match**. G-D12a and G-D12b match with D12 off; their expected file holds the D12-on result.
- An independent Decimal implementation written from document 11 alone, fed with parameters built from the workbook by the seed rule in document 10 §9, reproduces **all 23** expected files exactly, including the D15 sums.

| ID | Test |
|---|---|
| ENG-002 | Determinism: run each case twice and get identical output, including row and line order. |
| ENG-003 | Normalisation: for each of `"mulesoft"`, `" MuleSoft "`, `"Mule Soft"`, `"ANYPOINT"`, `"MuleSoft Anypoint Platform"`, `"PLT-MS"` and `"MS"`, `canon()` gives `MuleSoft`. `"Financial services cloud"` gives `Financial Services Cloud`. `"Salesforce Service Cloud"` stays as written and raises UNKNOWN_PLATFORM. |
| ENG-004 | Parameters drive the engine. Taking G-T02 and changing exactly one value at a time gives the following: P8 PM 0.25 → 0.30 changes only the PM row (Band); P19–P21 change only contingency and the totals; `locationMap.Offshore.consultantLane` changes only the resource of Consultant lanes; P40 renamed to "Mule" removes MuleSoft special treatment for lines labelled MuleSoft. No hard-coded constant remains (a code search for 0.25, 40, 80, 400 and 1200 in `backend/app/engine` finds none). |
| ENG-005 | Empty roles: a line with hours 0 has route `none` and appears in line_allocation with zeros. |
| ENG-006 | Margin edge: with all rates 0, revenue with contingency is 0, margin and margin before contingency are NULL, and MISSING_RATE is not raised (the rates exist, at 0). |
| ENG-007 | No routed scope: FSC lines Tester 40 h + QA 20 h, deal Low/Low/Onshore → 10 weeks, Principal Consultant 50 h as the only row, the lines receive 33.333333 and 16.666667 staffed hours, checks NO_ROUTED_SCOPE + UNMAPPED_ROLE, the D15 sums exact. |
| ENG-008 | Role matching: `" developer "`, `"DEVELOPER"` and `"Developer"` give identical output; `"Dev"` is UNMAPPED_ROLE; `snap_role` is stored as written. |
| ENG-009 | The Change Management row's type is `Scoped hours, spread evenly` (Calc O87) in every golden case that has one (6 rows). |

## 4. Seed (`seed/load_estimating_rules.py`)

| ID | Test |
|---|---|
| SEED-001 | On a fresh gate database, `v2.0.0.params` equals `tests/v2_seed_expected.json → params` (JSON equality). The rates of `PSA-2026-10-16` equal `→ rates`: 34 roles, bill and cost. |
| SEED-002 | `v2.0.0` is the only active rule set and `PSA-2026-10-16` the only active card; `v1-hours-only` is inactive and still PUBLISHED; `v0-prototype` is unchanged. |
| SEED-003 | Running the seed a second time changes nothing. With a tampered source file (checksum mismatch), `verify_sources.py` aborts before loading. |
| SEED-004 | Every `params.staffing.roleNames` value (through `pricedAs`) and every `locationMap` value has a rate on the card. |

## 5. Schema proofs (`db/tests/v2_schema_tests.sql`, authored in the repository)

**SCH-001**: 8 checks are true. **SCH-002**: 13 rejections are raised (`V2PASS(1..13)`). The list is in document 10 §10. **SCH-003**: the v2 migration applied twice raises no error. **SCH-004**: `make db-gate` passes with the v2 migration. The reference design passed this: `PHASE 0 GATE: PASSED`. The repository migration must pass it too, and must meet SCH-001/002 at least, with the same 8 checks and 13 rejections or a documented superset.

## 6. API (`backend/tests/test_v2_api.py`)

| ID | Given / When / Then |
|---|---|
| API-001 | Given a revision with the G-LT01 lines (built as custom lines with those platforms, roles and hours), when calculated, then `full_estimate` equals the G-LT01 vector, `rule_version='v2.0.0'`, `rate_card_version='PSA-2026-10-16'`, the revision's `overall_size='Small'` and status CALCULATED. |
| API-002 | After calculate: `calculation_result` has every v2 column filled; `phase_allocation` has 8 rows; `staffing_row` rows = `full_estimate.rows`; Σ `role_allocation.hours` = `allocated_hours`; `line_allocation` has one row per line with the exact sums. |
| API-003 | Calculating twice gives the same input hash and identical outputs, and two runs are stored. |
| API-004 | `PUT settings {"overall_size":"Large"}` → 422 `SIZE_IS_DERIVED`, and nothing changes; by another user → 403; on a SUPERSEDED revision → 409 (the refusal order 403 → 409 → 422). The other 4 settings save as in v1. |
| API-005 | A settings change after calculate → `calculation_stale` true. Recalculating → false. The new run's `calc_*` columns equal the new settings. |
| API-006 | A revision with no lines → calculate 409 `NO_LINES`. With no active rule set (test transaction) → 409 `NO_ACTIVE_RULES`; with no active card → 409 `NO_ACTIVE_RATE_CARD`; nothing is written. |
| API-007 | Checks never block: G-UNK lines calculate SUCCEEDED, and `warnings` holds the v1 line warnings followed by 3 engine checks with `source:"engine"`. |
| API-008 | `POST /validate` returns `engine_checks` equal to the checks the calculation would store, and `blocking: []`. |
| API-009 | Try changes: on a calculated G-T02 revision, try `{complexity:"High", risk:"High", new_logo:true, location:"Offshore"}`. The response `tried` equals a calculation with those settings; no row is written to any table (counts before = after); no event and no audit. |
| API-010 | Clear all: 14 lines, then `POST /lines/clear {confirm:true}` gives `{removed:14}`, 14 `LINE_REMOVED` events, 1 `CLEAR_LINES` audit row, and a stored run still reconciling (SCH check 7). Without `confirm` → 422 `CONFIRM_REQUIRED`. With no lines → 409 `NOTHING_TO_CLEAR`. On a SUPERSEDED revision → 409 `REVISION_IMMUTABLE`. Another owner → 403. |
| API-011 | Remove one line after calculating: the stored run's `line_allocation` is unchanged, and the revision reads as stale. |
| API-012 | `delete_estimate` on a calculated estimate removes the staffing rows, grid, phases and line allocations (cascade), and the audit counts are as in v1. |
| API-013 | Error mapping: an attempt to update a published rule set through any route → 409 `RULES_PUBLISHED`, never 500. Writing to a frozen revision through the database guard → 409 `REVISION_IMMUTABLE` (closes the v1 gap). |
| API-014 | Hash continuity: a v1 run created before the upgrade keeps its `input_hash` (the pinned value of `test_same_input_same_hash_and_result` on a v1 snapshot), and its revision reads as not stale until calculated. |
| API-015 | Export: the workbook has Full Estimate, Summary, Phases (8 rows), Staffing (rows × weeks, `=SUM` totals) and Lines traced. For a non-MV user, no cell contains a cost rate, a cost or a margin before contingency. For an MV user, they are present and equal the run. |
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
| VIS-001 | ESTIMATOR without MARGIN_VIEWER: `GET /revisions/{id}` has no `cost`, `cost_rate`, or `margin_before_contingency` key anywhere; gross `margin` is present. |
| VIS-002 | MARGIN_VIEWER (and ADMIN): every cost field is present and equals the stored run. |
| VIS-003 | The same holds for the calculate response, Try changes, the export, the connector and analytics. |
| VIS-004 | An estimate remains visible only to its owner. Try, Clear all and export by another user → 403 (v1 rule). |

## 10. Browser acceptance criteria (new, continuing AC-047)

| ID | Given / When / Then |
|---|---|
| AC-048 | Given a saved estimate with LT-01 scope, when the estimator proceeds to the full estimate, then Results shows 14 weeks, 1,190 staffed hours and $302,452.50, the 8 phases with their weeks, the role summary and the week grid, and the line totals equal the stat cards. |
| AC-049 | The Workspace header and the Results workbar show no revision number; "New revision" still creates revision 2. |
| AC-050 | Clear all asks first; Keep leaves every line; Remove all empties the list, shows "N lines removed", and the estimate reads as stale on Results. |
| AC-051 | Project settings show size as "Set by the rules" (not selectable) and risk as setting contingency with its percentages; "reference only" appears nowhere. |
| AC-052 | Try changes shows current → tried deltas, changes nothing until Apply, and Apply recalculates with the new settings. |
| AC-053 | A check (an unmapped role) is shown on Results with its lines, and the full estimate still appears. |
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
| AC-068 | The export of a calculated estimate contains Phases, Staffing and Lines traced, and the totals equal Results. |
| AC-069 | Every new screen is readable in both console themes (extends AC-037), and the week grid scrolls inside its panel at 1280 px and 390 px widths without page scroll. |

## 11. Version 1 tests that change (and only these)

| Test | Why | Replacement |
|---|---|---|
| `test_calculation.py::test_hours_by_role_and_platform` | Asserts `rule_version == "v1-hours-only"` | Asserts `"v2.0.0"`; every other v1 assertion stays |
| `test_calculation.py::test_a_deal_setting_change_makes_the_total_stale`, `::test_the_shown_run_is_the_one_that_describes_the_lines` | Send `overall_size` (B3) | Send the 4 settings without size |
| `test_console_release.py` (settings test, lines 14–28) | Writes `overall_size` | Writes `delivery_location`; adds an assertion that `overall_size` → 422 `SIZE_IS_DERIVED`. Lines 41–46 (`"Enormous"` → `VALIDATION`) and line 102 (a non-owner's `overall_size` → 403) are **unchanged** |
| `test_estimate_visibility.py:300` | Uses `{"overall_size":"Large"}` as the example write by a non-owner | **Unchanged**: the owner check refuses it 403 before the size refusal |
| `test_vertical_slice.py:36`, `test_estimates.py:13` | Assert `rule_version == "v1-hours-only"` | Assert `"v2.0.0"` |
| `test_import_export.py:172`, `:231–232` | Asserts the three v1 sheets and an empty reserved Phases sheet | Asserts the five sheets of TRD-V2-EXP-002 and the eight phases on Phases summing to the run's total weeks. Owner's instruction 2026-10-20: "All old tests must be updated" |
| `test_import_export.py:225` | Asserts the export Summary's "Overall size" is the default `Medium` | Asserts `Small`: the size is derived by the calculation (B3; 48 build hours). Confirmed by the product owner 2026-10-20 |
| `test_mcp_catalogue_walk.py:145` | `set_revision_settings` with size | Without size |
| `test_mcp.py:214` | Asserts "HOURS ONLY" in the instructions | Asserts the v2 instruction text (TRD-V2-MCP-001) |
| `test_pipeline_qa.py:43` | Raw SQL sets `overall_size` to make a run stale | Unchanged: raw SQL is allowed, and the size is still in the hash |
| `e2e AC-006 setup` (line 352) | Expects the disabled `v2-panel` | Expects the full estimate (phases with weeks) |
| `e2e AC-006, AC-007, AC-025` (`revision-heading` "Revision 1") | Revision label removed from the build screen | Assert the estimate name heading; the revision number is asserted on My estimates |
| `e2e AC-031` (line 1399) | Clicks `set-overall_size-Large` | Clicks `set-risk_level-High`; asserts size is read-only |
| `test_import_export.py:177–179` | "hours only" must not appear: still true. `Revision 1 · exported` in the export: unchanged | No change. Listed so that it is not changed by mistake |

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
| BR-V2-07 visibility | VIS-001..004, AC-054 |
| BR-V2-08 checks | ENG-001, API-007, AC-053 |
| BR-V2-09 versions recorded, reproducible | API-001, API-003, ENG-002 |
| BR-V2-10 Try changes | API-009, AC-052 |
| BR-V2-11 export | API-015, AC-068 |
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
