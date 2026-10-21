# Estimator Version 2 — QA report (Gate 5, 2026-10-20)

**Gate 5 approved** by the product owner, 2026-10-21.

Branch `claude/hopeful-lamport-xnjasd`, `VERSION` 2.0.0. The report cites the test IDs of
`handoff_v2/docs/13_V2_ACCEPTANCE_TESTS.md` (doc 13) and the gates of `handoff_v2/BUILD_PLAN.md`.
Everything below was run on this branch; the suite counts are from one fresh database built by
`make db-gate` at the close of Phase 8 (§2), the budgets from the scratch database `make perf`
builds (§5), the rollback drill from a second checkout of v1.37.0 run against a version 2 database
(§6). Detail that does not fit here is in `BUILD_LOG.md` (one entry per phase, with the gate
tables) and in the files named in each section.

## 1. Definition of complete (doc 13 §2)

| # | Condition | Result |
|---|---|---|
| 1 | Every ID in doc 13 §3–§10 passes | **yes** — §2 and §3 below |
| 2 | The v1 suite passes with exactly the replacements of doc 13 §11, no other v1 test edited or skipped | **yes** — §2; the §11 list as amended in PLAN.md §49.4 (`test_import_export.py:172`, `:231–232` added on the owner's instruction, 2026-10-20) |
| 3 | `validation.sql` (V-A1, V-D1), `verify_grants.sql` (G-V1, G-V2), `make openapi-check` pass | **yes** — `make db-gate` green (§2); `make openapi-check` passes on the regenerated `docs/openapi.json` (147 paths, version 2.0.0) |
| 4 | Traceability (doc 13 §13): no business requirement without a passing test | **yes** — §4 |

## 2. The suites on one fresh database

`make db-gate` (db-fresh → migrations 0001–0025 → roles → seed, including
`seed/load_estimating_rules.py` → `validation.sql` → `verify_grants.sql` → `v2-schema-tests`):
**PASSED** — `rule set v2.0.0: loaded`, `rate card PSA-2026-10-16: loaded (34 roles, USD)`,
validation line 20 and the eight D2 rows true, G-V1 and G-V2 PASS, the 13 v2 rejections fired.

| Layer (doc 13 §1) | Command | Result |
|---|---|---|
| Engine vectors, catalogue, invariants, sensitivity, constants | `pytest tests/test_engine_*.py` | **144 passed** (ENG-001 23 of 23; the 47 edge cases; ENG-002..009; 42 parameter cases; no literal rule constant in `backend/app/engine/`) |
| Seed | `pytest tests/test_seed_estimating.py` | **4 passed** (SEED-001..004; the loader's output equals `v2_seed_expected.json`) |
| API, Try, Clear, export | `test_v2_api.py`, `test_v2_api_try_clear.py` | **22 passed** (API-001..016, EXP-003) |
| Governance | `test_v2_publish.py` | **11 passed** (GOV-001..008, the mid-publish rollback, the index pin, the cleared revision) |
| Analytics | `test_v2_analytics.py` | **15 passed** (ANA-001..009, the Gate 4 statistics) |
| Visibility | `test_v2_visibility.py` | **4 passed** (VIS-001..004) |
| Backfill | `test_v2_backfill.py` | **2 passed** (the OPS check of doc 13 §13, BR-V2-43) |
| The whole backend suite (v1 and v2) | `pytest tests` | **1218 passed, 0 failed** (9 m 58 s; the v1 suite with exactly the §11 replacements, plus the version 2 files above) |
| Browser acceptance AC-001..069 | `npx playwright test tests/acceptance.spec.ts` | **65 passed** |
| Browser analytics AC-056..062 | `npx playwright test tests/analytics.spec.ts` | **7 passed** |
| Browser QA walk of LT-01 (§7) | `npx playwright test tests/qa_lt01.spec.ts` | **1 passed** (the 18 screenshots, the export and the payload of §7) |
| Offering-map gates (BUILD_PLAN §1) | `make offering-gates` on the fresh database, before the browser suite | **pass**: contract gate, relationship gate (`all_pass: true`, 0 line-sync violations), isolation gate (`ISOLATION CONFIRMED`: schema `offering` 0 changed, 0 added, 0 removed; migration 0025's objects outside it named in the allow-list as 0022–0024's are), traceability audit, alignment report, the stable link, line sync (`SYNC CONFIRMED`) |
| OpenAPI | `make openapi-check` | pass |

The backend suite is run from `backend/` with the repository's virtual environment; the browser
suites from `e2e/` against the same database, after the backend suite (the acceptance suite is
not repeatable on one database: AC-010 syncs the catalogue to v7.2 and AC-033 publishes an item,
so a full run follows `make db-gate`, as doc 13 §1 says).

## 3. The gates

### Gate 3 — the engine (Phase 2; `BUILD_LOG.md`, `handoff_v2/qa/parity/PARITY.md`, `qa/review/REVIEW_ENGINE.md`)

| Proof | Result |
|---|---|
| ENG-001 golden vectors (`tests/v2_golden_expected.json`) | 23 of 23: every row in order, every weekly vector, every total to the cent, every check code, every line trace |
| Edge-case catalogue (`qa/edge_cases/cases.json`, an independent cell-by-cell transcription of the workbook) | 47 of 47; `compare_golden.py` 23 of 23 re-run at Gate 5 |
| Workbook parity (LibreOffice, headless, on a copy of the real workbook) | 70 cases: **63 match, 0 unexplained**; 3 explained (G-MS03 alias; EC-12c/EC-14/EC-23 whitespace or alias normalisation); 4 engine-only (G-7P, EC-05b, EC-21 beyond 6 platforms or 52 weeks; G-UNK beyond the workbook) — re-run at Gate 5 after the C-1 fix with the same result (`PARITY.md` regenerated) |
| Invariants (Hypothesis, ≥ 500 examples each) | 10 of 10 |
| Parameter sensitivity (P1–P40, Calc E87, Calc I90, the location map, the labels) | 42 of 42 |
| Independent engine (`qa/review/independent_engine.py`, written from doc 11 and the workbook alone) | 0 disagreements on the 23 golden and 1,000 random cases after its two check-code findings were adopted (RATIO_CAPPED for a scoped Solution Architect; NO_ROUTED_SCOPE on an empty line set) |

The engine was re-proven at Gate 5 after the code review's C-1 fix (row revenue and cost
quantised to the cent in `engine/staffing.py` before the totals and the trace): the golden
vectors, the catalogue, the sensitivity cases and the parity cases are unchanged, because every
golden hour is whole and every rate has two decimals; the fix changes only what a non-integer
weekly parameter would have produced.

### Gate 4 — analytics (Phase 7; `BUILD_LOG.md`)

ANA-002 holds for every figure of every view against independent SQL over `estimate.*` for
4 measures × 8 filter combinations; ANA-005 finds no estimate name, client name, owner, email or
user id in any response for either viewer; `measure=cost` is 403 `MEASURE_NOT_PERMITTED` for an
estimator; the version 1 job outputs (drift, lift, clusters) are read as written; the statistical
rules of the brief (Σ/Σ with n, median with IQR, suppression below 3, trend halves of ≥ 3 in
points, outliers beyond 1.5 × IQR counted and never named) are enforced in `analytics.py` and
recorded as D-2.0.1.

### Gate 5 — this report

Everything in §2, the code review (§8), the browser walk (§7), the budgets (§5), the rollback
drill (§6) and the deviations register (§9).

## 4. Traceability (doc 13 §13)

| BR | Tests | Where |
|---|---|---|
| BR-V2-01 timeline · 02 staffing · 05 totals · 06 line trace · 08 checks | ENG-001, ENG-006, API-001, API-002, API-007, API-011, AC-048, AC-053 | `test_engine_golden.py`, `test_v2_api.py`, `acceptance.spec.ts` |
| BR-V2-03 workbook reproduction | ENG-001 (the parity cases), SEED-001 | `test_engine_golden.py`, `test_seed_estimating.py`, `PARITY.md` |
| BR-V2-04 size derived, settings | API-004, API-005, AC-051 | `test_v2_api.py`, `acceptance.spec.ts` |
| BR-V2-07 visibility | VIS-001..004, AC-054 | `test_v2_visibility.py` |
| BR-V2-09 versions recorded, reproducible | API-001, API-003, ENG-002 | `test_v2_api.py`, `test_engine_params.py` |
| BR-V2-10 Try changes · 11 export | API-009, API-015, AC-052, AC-068 | `test_v2_api_try_clear.py` |
| BR-V2-20 parameters in the console only · 21 draft, impact, publish · 22 open vs frozen · 23 rate card · 24 audit and history | ENG-004, GOV-001..008, AC-063..067 | `test_engine_no_constants.py`, `test_v2_publish.py` |
| BR-V2-30..37 analytics | ANA-001..009, AC-056..062 | `test_v2_analytics.py`, `analytics.spec.ts` |
| BR-V2-40 v1 kept | doc 13 §11, the full v1 suite (§2), the rollback drill (§6) | `backend/tests` |
| BR-V2-41 settings dialog · 42 revision label, Clear all | AC-051, API-010, AC-049, AC-050 | `test_v2_api_try_clear.py`, `acceptance.spec.ts` |
| BR-V2-43 backfill | the OPS check: after `recalculate_open --reason BACKFILL` every non-archived estimate whose latest revision had a run has a full run | `test_v2_backfill.py` |
| MuleSoft decision | ENG-003, G-MS01..05, AC-055 | `test_engine_golden.py` |

## 5. Non-functional budgets (doc 13 §12; `make perf`, `db/measure_budgets.py`)

Measured the way production runs: through the API on a committed scratch database, one
connection per request, after `ANALYZE`. The version 1 budgets (TRD-PRF-001) are measured by the
same run and are unchanged.

Two runs of `make perf` on one scratch database. Run 1 built the fixtures (the 300-line revision,
500 open revisions, 2,000 estimates × 50 lines) and found NFR-003 over budget (below). Run 2, after
the fix, on the same database, now holding 2,501 open revisions and 87,550 line facts.

| ID | Case | Budget | Run 1 (p95) | Run 2 (p95) | Verdict |
|---|---|---|---|---|---|
| NFR-001 | calculate, 300 lines over 60+ weeks (65 weeks, 25 staffing rows) | 1.5 s | 0.185 s | 0.151 s | ok |
| NFR-004 | Try changes on that revision | 0.7 s | 0.191 s | 0.160 s | ok |
| NFR-002 | publish recalculating the open revisions | 60 s for 500 | 7.97 s (501 recalculated) | 52.5 s (2,501 recalculated: 10.5 s per 500) | ok |
| NFR-003 | analytics overview | 0.8 s | 4.08 s | 0.356 s | ok after the fix |
| NFR-003 | analytics offerings | 0.8 s | 37.1 s | 0.435 s | ok after the fix |
| NFR-003 | analytics outside-offerings | 0.8 s | 40.0 s | 0.517 s | ok after the fix |
| NFR-003 | analytics custom-scope | 0.8 s | 39.0 s | 0.125 s | ok after the fix |
| NFR-003 | analytics estimating-behaviour | 0.8 s | 38.8 s | 0.393 s | ok after the fix |
| NFR-003 | analytics delivery | 0.8 s | 38.1 s | 0.254 s | ok after the fix |
| NFR-003 | analytics insights | 0.8 s | 39.8 s | 0.415 s | ok after the fix |
| TRD-PRF-001 | the 30 version 1 interactions | 1–3 s each | 30 of 30 | 29 of 30 | see the observation below |

Run 2's `v2_over_budget` is `[]`. Its one version 1 interaction over budget is **Data Quality**
(9.8 s against 3 s), which was 0.53 s in run 1 because the harness measures the version 1
budgets before it builds the version 2 fixture, as designed. On a database holding 2,500
estimates and 125,000 lines the screen's `offering.v_line_sync_violations` view alone takes
5.7 s (the other 24 views together under 0.2 s): it compares every estimate line with the master
without an index that bounds it. The view is version 1's, in schema `offering`, which the
mapping-contract isolation gate keeps byte-identical, so nothing was changed; it is an
observation for the package owner (an index on `estimate_line(si_id)` or a bounded view), with the
numbers here, and it does not affect a version 2 screen.

**Gate 5 finding (fixed): the analytics views were over budget at scale.** The first run of the
harness on the 2,000-estimate fixture measured overview at 4.1 s and every later view at 37–40 s
against the 0.8 s budget. Two causes, both in `analytics.py` as Phase 7 left it: the basis query
tested "has a line the filters keep" with an EXISTS over `v_line_fact`, which re-derived the basis
(a window over every run) for each of the 2,000 estimates (a 6.6 s nested-loop semi-join in
`EXPLAIN ANALYZE`), and every view read the 81,250 line facts into the process to sum them in
Python. The jump from 4 s to 37 s between the first view and the rest is PostgreSQL's plan cache:
psycopg prepares a statement after five executions and the server switches to a generic plan
after five more, and a generic plan for the `%(x)s IS NULL OR column = %(x)s` filters cannot use
the parameters, so a production connection pool would have met the slow plan too. The fix keeps
every figure and every response shape and moves the arithmetic into the database: the basis
EXISTS probes `line_allocation(run_id)` with only the category and platform filters (the month,
location and complexity of a line are its estimate's, already filtered), and every figure over
lines is a `GROUP BY GROUPING SETS` in one scan of the filtered facts (exact `numeric` sums, exact
`count(DISTINCT estimate_id)`), the cluster members, the tier mix, the adjustment reasons, the
library coverage and the staffing by role each one aggregate query. After the fix, 12 requests
per view on the same fixture (past the generic-plan switch):

| View | max of 12 (s) | Budget (s) |
|---|---|---|
| overview | 0.485 | 0.8 |
| offerings | 0.429 | 0.8 |
| outside-offerings | 0.455 | 0.8 |
| custom-scope | 0.118 | 0.8 |
| estimating-behaviour | 0.347 | 0.8 |
| delivery | 0.211 | 0.8 |
| insights | 0.441 | 0.8 |

`test_v2_analytics.py` (ANA-001..009, the Gate 4 statistics) passes unchanged against the
rewritten module: the exactness oracle is independent SQL over `estimate.*`, so the move from
Python sums to SQL sums changes no figure.

## 6. NFR-005 — the rollback drill (TRD-V2-OPS-004)

A second checkout of v1.37.0 (`f6511bc`, the last version 1 release) was run against the version
2 database (migration 0025 applied, `v2.0.0` and `PSA-2026-10-16` seeded, version 2 runs stored).
Its own backend suite, unchanged: **995 passed, 3 failed** in 9 m 38 s
(`test_calculation.py::test_hours_by_role_and_platform`, `test_vertical_slice.py:36`,
`test_estimates.py:13`). The three are the first three rows of doc 13 §11: they assert
`rule_version == "v1-hours-only"`, and version 1 code stamps a run with the name of the active rule
set, which on a version 2 database is `v2.0.0`. Every version 1 screen, route, job and rule works
on the version 2 database; nothing errors; the version 2 columns stay NULL on a version 1 run and
the version 2 tables are untouched. Redeploying version 2 shows the stored full estimates again
and gives a version 1 run its full estimate on the next calculation or through the backfill
(RUNBOOK §2a).

## 7. Browser QA of LT-01 (`e2e/tests/qa_lt01.spec.ts` → `handoff_v2/qa/run/`)

The LT-01 deal of the workbook (10 items, 390 hours, Financial Services Cloud, MuleSoft, Change
Management, Data Migration, Marketing Cloud) built as custom lines by an estimator, then the
settings modal, the Results screen with its full estimate (headline $302,452.50, the golden
G-LT01 price), the week grid, Try changes (risk High), the Clear all confirmation (kept), My
estimates, the export, the Admin Console's three Estimating screens, Analytics as an Administrator
and as the estimator (no cost column), and the estimator's revision payload with no cost key.

| File (`handoff_v2/qa/run/`) | What it shows |
|---|---|
| `01_workspace_new_estimate.png` | the new estimate, named, before any line |
| `02_workspace_lt01_lines.png` | the ten LT-01 lines in the workspace, no revision label in the header |
| `03_settings_modal.png` | the project settings modal: complexity, risk (with its contingency), new logo, location; size read-only with its rule |
| `04_results_full_estimate.png` | Results: headline, stat cards, hours by platform and offering, the phase strip, role summary, week grid, lines traced, provenance |
| `05_results_week_grid.png` | the week-by-week allocation scrolled into view |
| `06_results_try_changes.png` | Try changes with risk High: the deltas beside the calculated figures, nothing saved |
| `07_workspace_clear_all_confirmation.png` | Clear all's inline confirmation |
| `08_my_estimates.png` | My estimates: hours · price per row |
| `09_admin_rules.png` | Admin Console › Estimating › Rules: the active rule set by block, placeholders marked |
| `10_admin_rate_card.png` | Rate card: the active card's 34 rates, the roles the rules use starred |
| `11_admin_history.png` | History: every rule set and card with its note, diff and recalculation count; runs by version |
| `12_analytics_overview_admin.png` | Analytics overview as an Administrator (cost tile present) |
| `13_analytics_offerings.png` | Offerings: ranked, trend, by platform, not estimated |
| `14_analytics_gaps_custom_scope.png` | Gaps & custom scope: inside/outside split, enabling, services, gap clusters, the scout's clusters |
| `15_analytics_behaviour.png` | Estimating behaviour: tier mix, reasons, drift, scoped together, coverage, never scoped |
| `16_analytics_delivery.png` | Delivery & staffing: duration, scope against weeks, by role with margin, by size and location |
| `17_analytics_insights.png` | Insights, each with its rule and threshold |
| `18_analytics_delivery_estimator_no_cost.png` | the same Delivery tab as the estimator: no cost column |
| `LT-01 export.xlsx` | the five-sheet export of the LT-01 revision |
| `LT-01 revision payload (estimator).json` | the estimator's revision payload: no `cost_rate`, `cost` or `margin_before_contingency` key |

Reviewing the screenshots found three defects, all fixed before the final run and visible in the
files above: the Build phase of the phase strip carried the class `build`, which the workspace's
`.build { min-height: 100vh }` rule also matched, so the strip stood a viewport tall (now scoped
to `min-height: 0`); the stacked-bar chart cut every x label's first two characters (a month
shortening applied to platform names: "nancial Services Clou") and stretched its drawing
non-uniformly, and a sparse series (one month) scaled its text up with the panel — the charts now
keep their aspect, are capped in height, take a label formatter for months and shorten long
labels with the full name in the readout; and the modal and Try changes screenshots were
full-page captures of a viewport overlay (now viewport captures).

## 8. Code review (`handoff_v2/qa/review/REVIEW_CODE.md`)

An independent, read-only review of the whole upgrade against docs 09–12 and migration 0025:
**BLOCKING 0 · MAJOR 4 · MINOR 14.** Dispositions:

| Finding | Disposition |
|---|---|
| C-1 MAJOR — exact row money against 2-dp storage would fail reconciliation after a non-integer weekly parameter | **fixed**: `engine/staffing.py` quantises each row's revenue and cost to the cent before the totals and the trace; `rule_params.validate` refuses the 12 weekly-hour parameters with more than 2 decimals (`HOUR_PATHS`); golden, catalogue, parity and sensitivity unchanged |
| A-1 MAJOR — publish read the versions before taking its locks | **fixed**: `_lock_active_versions` locks the active rule row then the active card row `FOR UPDATE`, in that order, before `open_revisions`; the versions are read after the locks |
| A-2 MAJOR — rule validation accepted roles priced only by an unpublished card draft | **fixed**: `_validate_rules` validates against the active card only |
| A-3 MAJOR — departures not in `DEVIATIONS.md` | **fixed**: D-2.0.2..5 recorded (§9) |
| C-2 — `validate` silent when no versions are active | **fixed**: `engine_checks` carries `NO_ACTIVE_RULES` / `NO_ACTIVE_RATE_CARD` |
| S-1 — `rules_outdated` on a never-calculated DRAFT | **fixed**: both flags require a run, as the list does |
| S-2 — Lines traced rounded per line before `=SUM()` | **fixed**: the exact values are written with the `0.00` format |
| J-1 — the backfill's audit channel; the private `_skipped` | **fixed**: `channel.set_channel("job")` in `main()`; `skipped_counts` public |
| F-2 — "Hours only" in the connector's server info | **fixed** |
| F-3 — dead expression in `Results.tsx` | **fixed** |
| A-5 — `as_decimal_free` dead code | **fixed** (removed) |
| A-4 — the card draft's version is the drafting date | **accepted**, recorded as D-2.0.4 (the export date is in the description) |
| E-1 — one `LANE_SHORTFALL` per run, not per lane | **accepted**, recorded as D-2.0.5 (the golden file carries one check per code) |
| E-2 — `checks=None` branch in `ratio_row` | **accepted**: no caller passes it; left as the engine was reviewed at Gate 3 |
| N-1 — KPI tiles sum whole estimates while the breakdowns sum filtered lines | **accepted**: the basis rule of doc 12 §5.1 ("every estimate with at least one line the filters keep") is stated on the screen's basis line |
| N-2 — `_has_column` queried per request | **fixed** with the NFR-003 work (§5): cached per process, the catalogue not changing while the service runs |
| R-1 — the remaining 0025 constraint names fall to 500 `DATABASE_ERROR` | **accepted**: the six names doc 10 §11 lists are mapped; the rest are invariants the application maintains and no user input reaches |
| F-1 — per-platform and per-bucket sums computed on the Results screen | **deferred** to a version 2.1 payload change (`totals_by_platform`, `totals_by_bucket`), the screen's sums being of the API's own line figures |

After the fixes the affected suites (engine, v2 API, try/clear, visibility, publish, backfill,
MCP, import/export, calculation) ran **243 passed**, and the whole suite as in §2.

## 9. Deviations (`docs/qa/DEVIATIONS.md`)

| ID | What | Enforced by |
|---|---|---|
| D-2.0.1 | The Gate 4 statistical rules win over doc 12 §5.7's looser thresholds | `analytics.py` constants; `test_v2_analytics.py::test_gate4_*` |
| D-2.0.2 | A cleared revision (a run, no lines) is skipped by a publication and the backfill (`skipped_empty`) and not counted among "estimates on older rules" | `estimating_admin.open_revisions`, `_older_versions`; `test_v2_publish.py` |
| D-2.0.3 | The previous card's `effective_to = greatest(effective_from, current_date − 1)` | `_publish_card`; GOV-007 |
| D-2.0.4 | A card draft is `PSA-<drafting date>`; its publication record is the `PUBLISH_RATE_CARD` audit row | `_new_card_version`; GOV-007, AC-066/067 |
| D-2.0.5 | `LANE_SHORTFALL` names every short lane in one check, as the golden file records it | `engine/core.py` `Checks`; ENG-001 |

## 10. What was not done, and why

- `make perf` builds its fixtures through the API, so NFR-003's 2,000 estimates take the
  harness most of an hour; it is a CI job on the gate's scratch database, not a developer check.
- The budgets were measured in this container (one CPU share of a cloud sandbox, PostgreSQL on the
  same machine); production numbers on Cloud Run with Cloud SQL will differ in both directions
  (no in-process TestClient, a network hop to the database). The margins in §5 are the ones to
  read.
- No infrastructure change for NFR-002 (PLAN §49.4 item 7): the publication stayed inside the
  budget, so no batch design was proposed.
