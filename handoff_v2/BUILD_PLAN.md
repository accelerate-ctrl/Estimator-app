# Estimator Version 2 — build plan (Gate 1, 2026-10-20)

Status: **proposed, waiting for approval; refinement 1 (2026-10-20) applied**. No repository code, DDL, grant, seed or test has been
changed. Everything here was written after reading CLAUDE.md, documents 00, 10, 11, 09, 13, 08, 12,
PLAN.md §47–48 and the S42–S58 register, `docs/qa/DEVIATIONS.md`, the v1 documents where v2 is
silent (01 §10, 04 TRD-CAL/EXP/SEC, 06 F09, 07 TRD-INT-041), and the live repository at v1.37.0:
`schema.sql`, `validation.sql`, migrations 0001–0024, `roles.sql`, `verify_grants.sql`,
`check_validation.py`, `migrate.py`, `calculation.py`, `estimates.py`, `snapshot.py`, `exports.py`,
`errors.py`, `events.py`, `identity.py`, the MCP server, `Results.tsx`, `Workspace.tsx`, `App.tsx`,
`MyEstimates.tsx`, the acceptance suite and every v1 test that calculates.

Companion files (all under `handoff_v2/`):

| File | What |
|---|---|
| `ANALYSIS.md` | the workbook and rate card read with openpyxl; every doc 11 step against its cell (51 agree, 1 documented order difference, 6 documented divergences) |
| `qa/prototype/*.png`, `qa/prototype/NOTES.md` | 17 screenshots of the prototype and the behaviours taken from them |
| `qa/edge_cases/README.md`, `cases.json`, `expected.json`, `expected_d12_off.json`, `workbook_rules.py`, `compare_golden.py` | the edge-case catalogue (47 cases) with expectations computed by an independent cell-by-cell transcription of the workbook, which reproduces all 23 golden vectors |
| `approvals/*.diff`, `approvals/M-1_0025_full_estimate.sql`, `approvals/v2_schema_tests.draft.sql`, `approvals/M-1_vs_reference.md` | the exact changes to files of record that need sign-off, dry-run on a scratch copy |

## 0. Baseline on the untouched repository (this session)

| Check | Result |
|---|---|
| `sha256sum -c handoff_v2/sources/SHA256SUMS.txt` | both OK |
| `make db-gate` (fresh `estimator` database, migrations 0001–0024, roles, seed, validation, grants) | `PHASE 0 GATE: PASSED` |
| `backend/tests` on that database | **998 passed, 0 failed** (9 m 37 s) |
| Workbook layout | `Parameters!A5:D44` = P1–P40; Calc rows 6–31 and 37–90 as doc 11 cites |
| Rate card | 34 rows, 34 distinct roles, every currency USD; equal to `v2_seed_expected.json → rates` |
| `v2_seed_expected.json → params` vs the workbook | equal on every value |
| Environment | PostgreSQL 16.15, Python 3.13, psycopg 3.3.6, Hypothesis 6.170, Node 22, Playwright 1.49 on the pinned Chromium, LibreOffice 24 (headless recalculation for Gate 3) |

## 1. Upgrade map

Every v1 file v2 touches, what changes, and the TRD-V2 ID that asks for it. Then the files that
depend on a changed one and are not touched, with why that is safe.

### 1.1 Files touched

| File | Change | IDs |
|---|---|---|
| `db/migrations/0025_full_estimate.sql` (new) | S59–S67 as in `approvals/M-1_0025_full_estimate.sql` | ARC-008, doc 10 §3 |
| `db/tests/v2_schema_tests.sql` (new), `Makefile` (`v2-schema-tests`, `perf` v2 case, `seed` step) | the schema proofs and their gate; the seed step | SCH-001..004, OPS-001 |
| `db/check_validation.py` | `--v2` mode, `EXPECTED_V2_REJECTIONS = 13`; v1 constants unchanged | V-C1 |
| `handoff/database/validation.sql` | line 20 (V-A1) and section D2 appended (V-D1) | doc 10 §12 |
| `db/bootstrap/roles.sql`, `db/bootstrap/verify_grants.sql` | the guarded `analytics` grant block (R-1); probes G-V1, G-V2 (R-2) | doc 10 §8 |
| `handoff/sources/estimating/*.xlsx`, `handoff/sources/SHA256SUMS.txt` | the two sources copied, two checksum lines appended; `seed/verify_sources.py` then checks them unchanged | doc 10 §9 |
| `seed/load_estimating_rules.py` (new) | the rule set and the rate card from the checksummed sources, idempotent | SEED-001..004 |
| `infra/modules/estimator/main.tf` (db_gate job), `cloudbuild.yaml` | the seed step and `v2-schema-tests` in the cloud gate | OPS-002 |
| `backend/app/engine/` (new: `__init__.py`, `normalise.py`, `route.py`, `timeline.py`, `staffing.py`, `trace.py`, `params.py` (Pydantic `RuleParams`)) | the pure Decimal engine of doc 11, one workbook cell per step in a comment | ARC-001, ARC-002, ENG-001..006 |
| `backend/app/modules/calculation.py` | `calculate` becomes the full estimate with the doc 10 §5 write order and the reconciliation assert; `validate` adds `engine_checks`; new `_run_engine_for(rev, lines, params, rates)` shared by calculate, try, preview and publish | CAL-001..008 |
| `backend/app/snapshot.py` | `input_snapshot` adds `rate_card_version` only when not NULL | CAL-006 |
| `backend/app/modules/estimates.py` | `SettingsUpdate` keeps its 5 fields; `update_settings` raises 422 `SIZE_IS_DERIVED` after `_revision_for(write=True)` (403 → 409 → 422); `_revision_payload` adds `full_estimate`, `rules_outdated`, `rate_card_outdated`; `POST /revisions/{id}/try`; `POST /revisions/{id}/lines/clear`; `_hours_by_offering`'s bucket CASE is lifted into one shared SQL fragment the engine's line categories reuse (so the Results bucket and `line_allocation.category` cannot drift) | API-001..004, UI-002 |
| `backend/app/modules/exports.py` | Summary totals, the Phases sheet filled, new Staffing and Lines traced sheets, MV-gated columns | EXP-001..003 |
| `backend/app/errors.py` | the six constraint mappings of doc 10 §11 | API-005 |
| `backend/app/identity.py` | `MARGIN_VIEW = ("ADMIN", "MARGIN_VIEWER")` and `can_view_margin(user)`, used by every MV gate | SEC-002 |
| `backend/app/modules/estimating_admin.py` (new) | rules and rate-card drafts, validation, impact preview, publish-and-recalculate, history, runs | ADM-001..006 |
| `backend/app/modules/analytics.py` (new) | the seven views over `analytics.*` + v1 insight tables; insight rules; CSV | INT-001..011 |
| `backend/app/jobs/recalculate_open.py` (new) | the one-off backfill (`--reason BACKFILL`), not registered in `_register.JOBS` | BR-V2-43 |
| `backend/app/main.py` | registers the two new routers | — |
| `backend/app/mcp/server.py`, `mcp/tools.py` | INSTRUCTIONS item 3; `set_revision_settings` without size; `try_revision_settings`, `clear_revision_lines`; descriptions | MCP-001..003 |
| `backend/app/modules/console.py` (`admin_estimate` read path only) | reads `full_estimate` through the same builder so the owner's console view and the owner's own screen agree | SEC-001 |
| `db/measure_budgets.py` | v2 cases: calculate 300 lines/60 weeks, try, each analytics view, publish 500 | NFR-001..004 |
| `frontend/src/screens/Results.tsx` | placeholders replaced by the full estimate; Try changes panel; revision label removed from the workbar | UI-001, UI-003 |
| `frontend/src/screens/Workspace.tsx` | revision label removed from the header; Clear all with inline confirmation; `SETTING_ROWS` size read-only, risk "sets contingency"; the "reference only" sentence removed | UI-002..004 |
| `frontend/src/screens/MyEstimates.tsx` | "390 h · $302,452.50" and the "rules updated" marker | doc 12 §4 |
| `frontend/src/screens/Analytics.tsx` (new), `frontend/src/console/Estimating*.tsx` (new: Rules, RateCard, History), `frontend/src/App.tsx` (routes, nav "Analytics", landing text), `console/AdminShell.tsx` (sidebar section), `styles.css` (new classes from existing tokens only) | UI-005, UI-006, doc 12 §5–6 |
| `frontend/src/api.ts` | nothing new needed (generic get/post); verified | — |
| `e2e/tests/acceptance.spec.ts` | the §11 replacements (AC-006 setup, AC-006/007/025 heading, AC-031) and AC-048..069 | doc 13 §10–11 |
| `backend/tests/` | the §11 replacements and the new files of §4 below | doc 13 §11 |
| `docs/openapi.json` | regenerated | API-006 |
| `VERSION`, `BUILD_LOG.md`, `PLAN.md` (§49), `docs/qa/DEVIATIONS.md` (D-2.0.n), `RUNBOOK.md`, `CLAUDE.md` (doc 00 §4), `docs/MCP_CONNECTOR.md`, `docs/ADMIN_CONSOLE.md` | 2.0.0, the log, the deviations, the backfill runbook, the amendment, the connector and console docs | OPS-003 |

### 1.2 Files that depend on a changed one and are not touched

| File | Depends on | Why it is safe |
|---|---|---|
| `handoff/database/schema.sql`, `db/migrations/0001_schema.sql` | — | never edited (ARC-008); `migrate.py` keeps asserting they are byte-identical |
| `db/migrations/0022_integrity_guards.sql` | called by the new guard trigger | `assert_revision_editable(line_id, what)` is reused as is; it raises `revision_is_frozen`, which gains its API mapping |
| `backend/app/modules/console.py` (everything but `admin_estimate`), `jobs/insight_stats.py`, `jobs/custom_scope_scout.py`, `jobs/dataset_snapshot.py`, `jobs/repair_line_resolutions.py` | `estimate.*` v1 columns | they read `calculation_result.scope_hours`, `hours_by_*`, the lines and the events only; v2 adds columns and tables and changes no v1 column, event type or row shape. Analytics reads the jobs' outputs; the jobs do not read analytics |
| `backend/app/offering_link/resolver.py`, `labels.py` | `offering.estimate_line_resolution` | read-only use at calculation time to fill `line_allocation.category`; the resolver is not changed (the category CASE is lifted out of `_hours_by_offering`, which keeps its behaviour) |
| `backend/app/modules/imports.py` (worksheet import) | writes `snap_platform` raw | unchanged on purpose: the raw text is kept on the line (MS), normalisation happens in the engine and is stored in `line_allocation.normalized_platform` |
| `backend/app/importing.py`, `scope_item_import.py`, `candidates.py`, `scope_item_admin.py`, `mapping_review.py`, `offering_review.py`, `offering_governance.py`, `sync.py`, `platforms.py`, `reference.py`, `scout.py`, `pattern_changes.py`, `data_quality.py`, `admin.py`, `auth.py`, `me.py`, `audit_log.py`, `capabilities.py`, `offerings.py`, `scope_items.py` | none of the changed objects | no shared code path with calculate, settings, export, the MCP tools or the admin routes that change |
| `backend/app/events.py`, `channel.py` | — | reused unchanged: v2 writes the existing event types `CALCULATED`, `LINE_REMOVED`, `SETTINGS_CHANGED` and new audit action literals (no CHECK on `audit_event.action`) |
| `backend/app/factor.py`, `complexity.py` | — | the v1 warnings and labels stay; the engine checks are appended after them |
| `frontend/src/components/*`, `screens/ScopeCatalogue.tsx`, `CapabilityReview.tsx`, `OfferingReview.tsx`, `ScopeItemMaintenance.tsx`, `Sync.tsx`, `PatternChanges.tsx`, `DataQuality.tsx`, `Admin.tsx`, `Audit.tsx` | — | not on the build or results path; the console shell gains a sidebar section only |
| `seed/load_backend.py`, `load_offering_map.py`, `load_matrix_amendments.py`, `extract_prototype_data.py` | `handoff/sources/SHA256SUMS.txt` | `verify_sources.py` checks every line of the file; two appended lines do not change what the v1 loaders read |
| `qa/offering_map/*` gates | the estimate tables | `isolation_gate.py` compares schema `offering` only; `line_sync_audit.py` reads lines and resolutions; both unaffected (re-run in Gate 5 to prove it) |
| `handoff/docs/01–07` | — | the v1 documents stay as the record of v1; where v2 replaces a sentence ("hours only", "risk is reference only") the v2 documents govern (doc 08 §1) and the code comments cite PLAN §49 |

## 2. Phases (doc 00 §6), each ending green

Every phase ends with: the tests named green, `make db-gate` green on a fresh database, a
`BUILD_LOG.md` entry, and any deviation in `docs/qa/DEVIATIONS.md` as `D-2.0.n` with the object or
test that enforces it. Rollback for every phase up to 7 is "revert the commit": the migration is
additive and is only applied once (Phase 0), so later phases carry no data change to undo.

| Phase | Tasks | Files | Tests green | Rollback |
|---|---|---|---|---|
| **0** Schema | Approval of PLAN §49 and the CLAUDE.md amendment. Author `0025_full_estimate.sql` (M-1), `db/tests/v2_schema_tests.sql`, the `v2-schema-tests` target; amend roles.sql and verify_grants.sql (R-1, R-2, the approved diffs byte for byte). `validation.sql` is **not** changed. Error mappings in `errors.py` for the six constraints | `db/migrations/0025_full_estimate.sql`, `db/tests/`, `Makefile`, `roles.sql`, `verify_grants.sql`, `errors.py`, `CLAUDE.md` | `make db-gate` unchanged and green, `make v2-schema-tests` 8/8 and 13/13 (the proofs publish their own test versions beside the still-active v1 rows), `verify_grants` with G-V1/G-V2, the full v1 suite | `git revert`; a database that applied 0025 keeps the additive objects, which v1 code ignores (OPS-004); `role_allocation`'s key change is on an empty table |
| **1** Seed | Copy the sources to `handoff/sources/estimating/`, extend SHA256SUMS. `seed/load_estimating_rules.py` (reads `Parameters!A5:D44`, `A48:C50`, `A55:C57`, `Calc!E87`, `Calc!I90`; the staffing block per RC/MS; platforms from `gsim.platform` + the MuleSoft spellings; the 34 rates; idempotent on `source_sha256`); wired into `make seed`, the Terraform gate and cloudbuild; **V-A1, V-D1 and V-C1 land in this phase, with the seed, as one change** | `seed/load_estimating_rules.py`, `handoff/sources/`, `Makefile`, `infra/…/main.tf`, `cloudbuild.yaml`, `validation.sql`, `db/check_validation.py`, `backend/tests/test_seed_estimating.py` | SEED-001..004; `validation.sql` with V-A1/V-D1 true; `make db-gate`; `make v2-schema-tests` | revert; the seed is idempotent and aborts rather than overwriting a different `v2.0.0` |
| **2** Engine | `backend/app/engine/` from doc 11, step by step, cell references in comments; `RuleParams` Pydantic model (doc 10 §4.1 validation rules); the constant-search test | `backend/app/engine/*`, `backend/tests/test_engine_golden.py`, `test_engine_properties.py` (Hypothesis), `test_engine_no_constants.py` | ENG-001 (23/23), ENG-002..006, the edge-case catalogue (44), property tests ≥ 500 examples each | revert; nothing calls the engine yet |
| **3** Calculate | `calculation.py` rewritten to doc 10 §5 (lock, resolved hours, active versions or 409, engine, stamp versions + size, hash, run, result, 8 phases, staffing rows, grid, line allocations, status, event, audit, reconciliation assert); `snapshot.py`; `SettingsUpdate` refusal; `full_estimate` payload with MV omission; `validate` → `engine_checks`; the §11 v1 test replacements; `test_v2_api.py` | `calculation.py`, `snapshot.py`, `estimates.py`, `identity.py`, `backend/tests/test_v2_api.py`, the §11 files | API-001..008, 011..014, the full v1 suite with exactly the §11 replacements | revert; stored v2 runs stay valid rows that v1 ignores |
| **4** Try, Clear, export, connector | `POST /try` (engine on the revision's lines with alternative deal settings, writes nothing); `POST /lines/clear`; export sheets; MCP instructions and tools; `test_v2_visibility.py` | `estimates.py`, `exports.py`, `mcp/*`, `test_v2_api.py`, `test_v2_visibility.py`, `test_mcp*.py` | API-009, 010, 015, 016; VIS-001..004; `test_mcp_catalogue_walk.py` | revert |
| **5** Admin Estimating | `estimating_admin.py` (drafts, `RULES_INVALID` list, impact preview rolled back, publish in one transaction with `FOR UPDATE` in `revision_id` order, recalculation through the Phase 3 code path with `triggered_by`, history, runs); console screens Rules / Rate card / History; `test_v2_publish.py`; AC-063..067 | `estimating_admin.py`, `main.py`, `frontend/src/console/Estimating*.tsx`, `AdminShell.tsx`, `App.tsx`, e2e | GOV-001..008, AC-063..067 | revert; a published version is a row the triggers protect, so a rollback never edits one |
| **6** Results, Workspace, settings, My estimates | the v1 placeholders filled (phase strip, role summary, week grid, lines traced, stat cards, checks panel, provenance, "Newer rules published"); Try changes panel; revision label removed from the two build-screen places; Clear all; settings modal; My estimates row; AC-048..055, 068, 069 | `Results.tsx`, `Workspace.tsx`, `MyEstimates.tsx`, `styles.css`, e2e | AC-048..055, AC-068, AC-069, the amended AC-006/007/025/031, the whole suite AC-001..069 | revert |
| **7** Analytics | `analytics.py` (filters, basis, the seven views, exactness, the insight rules of doc 12 §5.7 with the statistical rules of Gate 4, privacy scan, CSV); `Analytics.tsx` with the `dataviz` method; `test_v2_analytics.py` with the 12-estimate fixture; AC-056..062 | `analytics.py`, `main.py`, `Analytics.tsx`, `App.tsx`, e2e | ANA-001..009, AC-056..062 | revert; views only, no stored state |
| **8** Budgets, runbook, backfill, release | `measure_budgets.py` v2 cases; `recalculate_open.py --reason BACKFILL` and its RUNBOOK section; the rollback drill (v1.37.0 code on a v2 database); `VERSION 2.0.0`; `make openapi`; BUILD_LOG; PLAN §49 marked built; QA_REPORT | `db/measure_budgets.py`, `backend/app/jobs/recalculate_open.py`, `RUNBOOK.md`, `VERSION`, `docs/openapi.json`, `BUILD_LOG.md`, `PLAN.md`, `handoff_v2/QA_REPORT.md` | NFR-001..005, the backfill check (doc 13 §13), `make openapi-check`, `make offering-gates` | revert the version bump; the backfill writes ordinary runs |

Build order within Gate 2 follows the table; Gate 3 (engine proof) sits between Phase 2 and 3,
Gate 4 (analytics proof) inside Phase 7, Gate 5 after Phase 8.

## 3. Approval list (changes to files of record)

Each item is a file in `handoff_v2/approvals/`. Nothing is applied until this list is approved.

| ID | File of record | Diff / draft | Dry run |
|---|---|---|---|
| V-A1 (Phase 1) | `handoff/database/validation.sql` line 20 | `V-A1_V-D1.diff` (first hunk): `rate card PSA-2026-10-16 (34 rates, active); rule versions v0+v1+v2.0.0, only v2.0.0 active`, asserting `count(rate_card_rate)=34`, one active card named `PSA-2026-10-16`, `count(calculation_rule_version)=3`, one active rule set named `v2.0.0` | parses; true once Phase 1 seeds |
| V-D1 (Phase 1) | `validation.sql` section D (append D2) | `V-A1_V-D1.diff` (second hunk): analytics holds views only; `role_allocation` PK = `(run_id,row_key,week_no)`; the four v2 output tables empty at seed; `v2.0.0.params` has every top-level key of doc 10 §4.1; v2.0.0 PUBLISHED, stamped and sourced from the checksummed file; every staffed role (via `pricedAs`) and lane role has a rate on `PSA-2026-10-16`; `platforms.canonical` covers `gsim.platform`; the two v1 rule rows untouched | parses; 3 of 8 true before the seed (as expected), all 8 after |
| V-C1 (Phase 1) | `db/check_validation.py` | `V-C1.diff`: `EXPECTED_V2_REJECTIONS = 13`, `check_v2()`, the `--v2` switch; `EXPECTED_REJECTIONS` (4) and `EXPECTED_METRICS` unchanged | `--v2` on the draft proofs: pass |
| R-1 (Phase 0) | `db/bootstrap/roles.sql` | `R-1.diff`: the guarded `analytics` block of doc 10 §8, placed before the migration-ledger block | applied on the scratch copy |
| R-2 (Phase 0) | `db/bootstrap/verify_grants.sql` | `R-2.diff`: G-V1 (app role cannot INSERT into `analytics.v_estimate_basis`), G-V2 (sync role cannot INSERT into `estimate.staffing_row`) | 28 probes PASS on the scratch copy |
| M-1 (Phase 0) | `db/migrations/0025_full_estimate.sql` (new) | `M-1_0025_full_estimate.sql`, differences from the reference in `M-1_vs_reference.md` (10 listed, each with its reason) | applied twice without error; proofs 8/8 and 13/13 |
| CLAUDE.md | the amendment of doc 00 §4 | `CLAUDE_md.diff`: the "Version 1 resolves hours only" rule replaced by the five v2 rules; title and first line point at `handoff_v2/docs/` | — |

Also listed for the record, not files of record: `db/tests/v2_schema_tests.sql` (draft attached),
the Makefile targets, and the two new event-free audit literals sets (`PUBLISH_RULES`,
`SAVE_RULES_DRAFT`, `DISCARD_RULES_DRAFT`, `PUBLISH_RATE_CARD`, `SAVE_RATE_CARD_DRAFT`,
`DISCARD_RATE_CARD_DRAFT`, `RECALCULATE_ON_PUBLISH`, `CLEAR_LINES`): `audit.audit_event.action` has
no CHECK, so no DDL; the event vocabulary of `insight.estimate_event` is **not** changed.

## 4. Test plan

### 4.1 New test files and the IDs each covers

| File | IDs |
|---|---|
| `db/tests/v2_schema_tests.sql` + `make v2-schema-tests` | SCH-001, SCH-002, SCH-003 (applied twice in the gate), SCH-004 (`make db-gate`) |
| `backend/tests/test_seed_estimating.py` | SEED-001..004 |
| `backend/tests/test_engine_golden.py` | ENG-001 (23 parametrised cases: derived, phases, rows in order with weekly vectors, totals to the cent, check codes, line routes/staffed/revenue, D15 sums), ENG-002, ENG-003, ENG-005, ENG-006, ENG-007 (no routed scope), ENG-008 (role matching by key), ENG-009 (the CM row type `Scoped hours, spread evenly`) |
| `backend/tests/test_engine_params.py` | ENG-004 generalised: for each of P1–P40, E87, I90, the ladder, the location map, a label: change it on G-T02 (and G-T08 for the MuleSoft, CM, DA and location ones) and assert exactly the outputs that depend on it move; `locationMap` and P40 cases from doc 13 |
| `backend/tests/test_engine_no_constants.py` | ENG-004's code search: no literal `0.25`, `40`, `80`, `400`, `1200`, `5`, `20`, `2` as a rule number in `backend/app/engine/` (AST walk over numeric literals, allowing indexes 0/1/-1 and the Decimal quantums "0.01"/"0.000001") |
| `backend/tests/test_engine_edge_cases.py` | the 47 catalogue cases against `qa/edge_cases/expected.json` |
| `backend/tests/test_engine_properties.py` (Hypothesis, ≥ 500 examples per property) | Gate 3 §3: D15 exact sums; Σ resolved = scope; routed + excluded = scope; weeks contiguous with Build between Sprint 0 and UAT; weekly values multiples of the step within min–max except 40 × headcount; full-time capacity + partial ≥ lane hours or LANE_SHORTFALL; price = q2(revenue × (1 + pct)); margin ≤ 1 or NULL only when price 0; determinism and line-order permutation; monotonicity (lane hours → weeks; risk → price) |
| `backend/tests/test_engine_workbook_parity.py` (needs LibreOffice; skipped with a printed reason where absent, run in Gate 3) | the 21 representable golden cases, G-D12a/b with D12 off, and every catalogue case with `workbook_parity = yes` or `D12 off`, written into a copy of the workbook, recalculated headlessly, rows compared by (role, platform, type) |
| `backend/tests/test_v2_api.py` | API-001..016 (API-015 export, API-016 connector) |
| `backend/tests/test_v2_publish.py` | GOV-001..008 |
| `backend/tests/test_v2_analytics.py` | ANA-001..009 and Gate 4: exactness per view × measure × filter, basis integrity, Σ/Σ rates with n, median/IQR, suppression labels and thresholds (never below n = 3), trend halves ≥ 3 each, share change in points, 1.5 × IQR outliers counted not named, drift/lift/recurring equal to the v1 job outputs, insight fixtures that fire and must not, privacy recursive scan, live recalculation |
| `backend/tests/test_v2_visibility.py` | VIS-001..004 |
| `backend/tests/test_v2_backfill.py` | the doc 13 §13 backfill check |
| `e2e/tests/acceptance.spec.ts` | AC-048..069 added |
| `db/measure_budgets.py` | NFR-001..004; NFR-005 is a recorded drill in RUNBOOK and QA_REPORT |

### 4.2 v1 tests that change — exactly doc 13 §11

| Test | Change |
|---|---|
| `test_calculation.py::test_hours_by_role_and_platform` | asserts `rule_version == "v2.0.0"` |
| `test_calculation.py::test_a_deal_setting_change_makes_the_total_stale`, `::test_the_shown_run_is_the_one_that_describes_the_lines` | send the 4 settings without `overall_size` |
| `test_console_release.py::test_settings_accept_a_partial_body_and_write_only_what_was_sent` (lines 14–28) | writes `delivery_location`; adds the `overall_size` → 422 `SIZE_IS_DERIVED` assertion. Lines 41–46 and 102 unchanged |
| `test_vertical_slice.py:36`, `test_estimates.py:13` | assert `"v2.0.0"` (refinement 1) |
| `test_estimate_visibility.py:300` | **unchanged** (403 arrives before the size refusal) |
| `test_mcp_catalogue_walk.py:145` | `set_revision_settings` without size |
| `test_mcp.py:214` | asserts the v2 instruction text |
| `test_pipeline_qa.py:43` | unchanged (raw SQL) |
| e2e AC-006 setup (line 352), AC-006/007/025 `revision-heading`, AC-031 (line 1399) | as doc 13 §11 |
| `test_import_export.py:177–179` | unchanged, listed so it is not changed by mistake |

### 4.3 v1 tests that were at risk — resolved by refinement 1

| Test | Line | Why it will fail under v2 as written |
|---|---|---|
| `backend/tests/test_vertical_slice.py` | 36: `assert run1["rule_version"] == "v1-hours-only"` | added to the change list: expects `"v2.0.0"` |
| `backend/tests/test_estimates.py` | 13: `assert rev["rule_version"] == "v1-hours-only"` | added to the change list: expects `"v2.0.0"` |
| `backend/tests/test_console_release.py` | 102: a non-owner sends `{"overall_size": "Large"}` and expects 403 | unchanged: `overall_size` stays a valid field of `SettingsUpdate`, and the size refusal is raised after `_revision_for(write=True)`, so 403 comes first |

Every other v1 test that calculates adds at least one line first (checked: 55 calculate calls across 21 files), so none meets the new 409 `NO_LINES`.

## 5. Edge-case catalogue

47 cases in `qa/edge_cases/cases.json`, expected results in `expected.json`, computed by
`workbook_rules.py` (a cell-by-cell transcription of the workbook, not the engine) that reproduces
all 23 golden vectors (`compare_golden.py`: 23/23). The summary table and the hand checks are in
`qa/edge_cases/README.md`. Coverage of the required list:

| Required | Cases |
|---|---|
| lane hours at 320/321, 480/481, 960/961 | EC-01-320 … EC-01-961 |
| lane total under 5 h | EC-02 (3 h: Band floor 5, 1 week, tail from week 7, 35 h staffed) |
| 0 lanes: CM-only, DA-only, SA-only | EC-03a, EC-03b, EC-03c (10 weeks; Build 0 weeks with NULL range; Build_Start still week 5 for the spans, as Calc C24 does) |
| Band at 7.5 → 10, 12.5 → 15 | EC-04a, EC-04b |
| ratio above 40 h/wk | EC-05a (CM 50 → 40), EC-05b (PM/BA 42.1 → 40, QA 53.3 → 40, 10 platforms) |
| partial tail when the partial ends before the final sprint | EC-06a (no tail, LANE_SHORTFALL −1), EC-06b (ends in the final sprint, tail) |
| size at 400 and 1,200 | EC-07-399/400/1200/1201 |
| High + Small | EC-08 (tier 3, QA present, UAT 3) |
| new logo without High | EC-09a/b/c |
| Sprint 0 at 6 and 7 sprints | EC-10-6, EC-10-7 |
| training at 3/4 and 8/9 sprints | EC-10-t3/t4/t8/t9 |
| DA assessment longer than the project | EC-11 (SCOPED_TRUNCATED, 180 of 300 h) |
| MuleSoft mixes, below 80 h, every alias | EC-12a/b/c (and G-MS01..05) |
| unknown platform | EC-13 |
| duplicate-looking platform | EC-14 |
| quantity > 1 with adjusted hours | EC-15 (API-level: resolved = adjusted) |
| 0-hour lines | EC-16 |
| rate 0 vs missing rate | EC-17a/b (rate overrides in the test) |
| risk Low | EC-18 (and G-T01, G-LT01-NEAR) |
| all lines excluded | EC-19 (drivers = all lines, NO_ROUTED_SCOPE), EC-24 (ENG-007) |
| all lines 0 h | EC-22 (1/n split, NO_ROUTED_SCOPE) |
| a mixed-case imported role | EC-23 |
| CM only | EC-03a |
| 7+ platforms | EC-05b (10), G-7P |
| 300 lines over 60 weeks | EC-21 (65 weeks, engine-only; also the NFR-001 case) |

## 6. Risks and open questions

Each quotes the file and line. OQ-1 to OQ-7 were answered by refinement 1 (2026-10-20); the
answers are recorded in PLAN.md §49.4 and the items below are kept as the record of what was asked.
R items are risks I will manage as stated.

**OQ-1 (resolved: the two tests join the change list; the two non-owner probes stay unchanged) —** `backend/tests/test_vertical_slice.py:36`
`assert run1["rule_version"] == "v1-hours-only"` and `backend/tests/test_estimates.py:13`
`assert rev["rule_version"] == "v1-hours-only"`. Doc 13 §2.2 says "no other v1 test is edited", and
doc 00 §7 says to stop and ask. Proposed resolution: add both to the §11 list with the replacement
`== "v2.0.0"` (same change as `test_hours_by_role_and_platform`). Also
`backend/tests/test_console_release.py:102` sends `{"overall_size": "Large"}` as a non-owner and
expects 403; under v2 the body is refused 422 first. Proposed: the refusal list sends
`{"risk_level": "High"}` there too (the test's point, ownership, is kept).

**OQ-2 (resolved: validation.sql is untouched in Phase 0; V-A1/V-D1/V-C1 land with the seed in Phase 1) —** V-A1 asserts the seeded
`v2.0.0` and the 34 rates; `make db-gate` runs validation after the seed, so with V-A1 applied and
no seed the gate is red. Proposed: Phase 0 and Phase 1 are one commit and one gate run (the
migration, proofs, grants, validation amendments and the seed), with the BUILD_LOG entry naming
both. The alternative (land V-A1 in Phase 1) changes nothing in substance.

**OQ-3 (resolved: build → routed → all lines, 1/n at 0 h, check NO_ROUTED_SCOPE, ENG-007) —** Doc 11 §7.5: "Drivers: all
build lines; if there are none, every routed line." Doc 11 §4's route vocabulary includes
`excluded`, so I read "every routed line" as every line whose route is not `none`, the excluded
lines included. Under the narrower reading (routed = not excluded), an estimate whose lines are all
unrecognised roles (EC-19) staffs Principal and TD but can trace them to nothing, so the D15 sums
fail and the calculate transaction aborts with 500 `CALCULATION_UNRECONCILED` (doc 10 §5 step 10).
`qa/edge_cases/expected.json` holds the wider reading. Confirm, or choose the narrower reading plus
a 409 refusal for an estimate with no routable line.

**OQ-4 (resolved: `Scoped hours, spread evenly`, Calc O87; the golden file relabelled, ENG-009) —** `tests/v2_golden_expected.json` gives
the CM row `"type": "Share of build hours"` (every golden case with CM, e.g. G-T08 row 12). Doc 10
§4.5 lists `Scoped hours` as a row type and doc 11 §7.2 calls CM a ratio row of its scoped hours.
The golden file is higher in the order of authority (doc 00 §3), so the engine prints "Share of
build hours" and the plan records that the label is the golden file's. No action needed unless the
label should read differently on screen.

**OQ-5 (resolved: roles matched by key, no aliases, never rewritten, ENG-008) —**
`ANALYSIS.md` §3 row "§3 normalisation": `Calc!E37 =SUMIFS(…,Scope_Role,C37)` is case-insensitive,
so a custom line with role `developer` is a lane in the workbook and `excluded` (UNMAPPED_ROLE) in
the engine (doc 11 §3: "the engine does not normalise roles"). Library roles are exact, so only a
hand-typed custom role differs. I follow doc 11 and the check makes it visible; parity cases use
exact roles. Say if roles should be normalised like platforms instead.

**OQ-6 (resolved: seven routes behind six tabs) —** Doc 12 §5 lists six tabs (Overview, Offerings, Gaps &
custom scope, Estimating behaviour, Delivery & staffing, Insights); the prototype has Overview,
Offerings, Gaps & custom scope, Scope items, Delivery & staffing, Estimating behaviour, with the
insights on the Overview. Doc 12 governs: six tabs as listed, the "Scope items" content inside
Estimating behaviour, Insights as its own tab and the top insights also on the Overview.

**OQ-7 (resolved: no infrastructure change; the Cloud Run default of 300 s applies; NFR-002 kept) —** TRD-V2-ADM-003: "the request timeout of the
publish route is raised to 300 s". FastAPI has no per-route timeout; the limit is the Cloud Run
service timeout (`infra/modules/estimator/main.tf`, `timeout_seconds`) and the browser. Proposed:
the publish endpoint runs synchronously inside the request (one transaction, as doc 10 §6
requires); the Cloud Run request timeout for the service is set to 300 s in Terraform (a
`var`-level change in `infra/`, listed in the Phase 5 BUILD_LOG entry), and the console shows a
progress state. No queue, no job (ARC: no new service).

**R-1 — the 52-week Matrix.** `README!A32`: the workbook stops at 52 weeks and 6 platforms, so
EC-21 (65 weeks), EC-05b (10 platforms), G-7P and G-UNK are engine-only; the parity table marks
them. The workbook's own limits are not a rule and are not reproduced (G-7P pins that).

**R-2 — contingency rounding.** `Matrix!BF48 =BF45*BF47` is unrounded; doc 11 §9 quantises to 0.01.
With the seeded card (whole-dollar rates) and banded hours (multiples of 5) the two agree exactly
on every case (proven by the 23/23 and the catalogue). A future card with cents could differ by a
half-cent; the quantised rule is the documented one and the parity harness reports any such
difference as "explained: q2".

**R-3 — row order.** Doc 11 §8 orders rows by role key (Principal first); the Matrix orders lanes
first. The golden file follows doc 11, so the engine does; the parity harness compares rows by
(role, platform, type), never by position (`ANALYSIS.md` §3).

**R-4 — `remove_line` and `line_allocation`.** `estimates.py:975` deletes the line; `line_allocation`
has no FK, so the stored run keeps its row (API-011, SCH check 7). `delete_estimate`
(`estimates.py:589`) deletes `calculation_result` then `calculation_run`; the four v2 tables cascade
from the run (SCH check 8). `trg_run_output_immutable` is BEFORE UPDATE only, so those DELETEs are
unaffected (dry-run proven).

**R-5 — the hash on upgrade.** `snapshot.py:34` keeps `rule_version` in the snapshot. A v1 revision
keeps `rule_version = 'v1-hours-only'` and `rate_card_version = NULL` until its first v2 calculation,
so its v1 hash still matches (API-014) and `rules_outdated` is true, which is what "Newer rules
published" is for. A test pins a v1 hash computed on the v1.37.0 code.

**R-6 — `_hours_by_offering` and `line_allocation.category` must not drift.** Both implement the
same bucket CASE (`estimates.py:367–404`, doc 10 §4.7). The CASE is lifted into one SQL fragment
constant used by both, and ANA-003 compares them per basis revision.

**R-7 — the v1 `calculation.py` aggregates stay in SQL.** `calculation.py:70` computes scope hours
and the two JSON aggregates in the database; v2 keeps that statement verbatim (ARC-007) and adds the
engine's columns to the same INSERT, so `hours_by_role` and `hours_by_platform` keep their v1
meaning (by `snap_role` and by `snap_platform` as written, not normalised).

**R-8 — `validate` still returns `blocking: []`.** `calculation.py:51`; the engine checks never
block (D24), and the only refusals are structural (NO_LINES, NO_ACTIVE_RULES, NO_ACTIVE_RATE_CARD,
REVISION_IMMUTABLE), raised before anything is written.

**R-9 — statistics rules beyond doc 12.** The prompt's Gate 4 rules (Σ/Σ never averaged ratios,
median + IQR, n ≥ 3 suppression, trend halves, share change in points, 1.5 × IQR outliers counted
not named) are stricter than doc 12 §5.7 in places (e.g. "Largest offering gap ≥ 2 estimates").
The stricter rule wins everywhere (suppression never below n = 3), and each insight states the
threshold it applied, so the screen is honest about it. Recorded as D-2.0.1 (category D,
presentation) when built, with `test_v2_analytics.py` enforcing it.

**R-10 — LibreOffice parity harness.** LibreOffice 24 is installed here; `SUMIFS`, `INDEX/MATCH`,
`ROUND` and the defined names all recalculate in it. The harness writes Inputs!B4:B7, B11:B16,
B21:B33 and Scope!A5:F504, converts with `soffice --headless --convert-to xlsx`, and reads the
Matrix with `data_only=True`. Cases that need more than 6 platforms or 52 weeks are marked
engine-only.

**R-11 — the `MARGIN_VIEWER` role is granted by an Administrator** through the existing Users &
roles screen; no new grant path. ADMIN is MV by definition (TRD-SEC-006).
