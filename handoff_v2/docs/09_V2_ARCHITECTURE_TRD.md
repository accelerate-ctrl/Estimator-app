# Estimator Version 2: Architecture and Technical Requirements

Document 09 of the handoff set. It describes how version 2 is built on the version 1 application, and states each technical requirement with an identifier in the repository's style (`TRD-V2-<AREA>-NNN`). The schema is in document 10, the engine in document 11, the screens in document 12, and the proofs in document 13. Every route, module and name below was checked against the repository at v1.37.0.

## 1. Architecture in one picture

```
 Browser (React/Vite SPA at /app)                     Claude connector (MCP at /mcp)
   Workspace ─ Results ─ Try changes ─ Analytics         calculate_revision, get_revision (+ full estimate)
   Admin Console ─ Estimating: Rules · Rate card · History
          │  JSON over /api (one transaction per request, get_db)          │ in-process /api calls as the user
          ▼                                                                ▼
 FastAPI (backend/app) ── modules/estimates.py   (v1, adjusted: settings, clear-lines, payload)
                       ├─ modules/calculation.py (v1 calculate → full estimate, §4)
                       ├─ engine/                (NEW: pure engine, document 11)
                       ├─ modules/estimating_admin.py (NEW: rule sets, rate cards, publish, impact)
                       ├─ modules/analytics.py   (NEW: read-only aggregates over schema analytics)
                       ├─ modules/exports.py     (v1, extended: Phases, Staffing, Lines traced)
                       └─ errors.py, events.py, identity.py (v1, extended mappings and gates)
          │ psycopg 3, SET ROLE estimator_app
          ▼
 PostgreSQL 16 ── estimate.*  (v1 tables + S59–S66: rule sets, rate card, runs, staffing_row,
                 │             role_allocation, phase_allocation, line_allocation)
                 ├─ analytics.* (NEW views over stored runs)
                 ├─ insight.*   (v1, unchanged: usage stats, co-occurrence, pattern_change)
                 ├─ govern.*    (v1: scout clusters, job_run)
                 └─ gsim, offering, mapping, capref, offref, auth, audit (v1, unchanged)
 Jobs (Cloud Run): v1 jobs unchanged; insight-nightly and custom-scope-scout feed Analytics as they are (TRD-V2-INT-004..006).
 Seed: seed/load_estimating_rules.py (NEW) after load_backend.py; one-off app.jobs.recalculate_open (backfill).
```

There is **no new service, queue, cache or cloud resource**. Everything runs inside the existing Cloud Run service and the existing Cloud SQL database. The engine is a library called inside the request transaction, so a calculation and its stored outputs commit or roll back together.

## 2. Constraints carried from the decisions (document 08 §3)

| ID | Constraint |
|---|---|
| TRD-V2-ARC-001 | The workbook is the only rule authority. The engine is written from document 11 and accepted only if it reproduces all 23 golden vectors (document 13 §3). The prototype and the repository's `handoff/reference/prototype_*` are not sources. |
| TRD-V2-ARC-002 | The engine is a pure function with Decimal arithmetic in `backend/app/engine/`. It does no I/O. The API loads its inputs and stores its outputs. |
| TRD-V2-ARC-003 | Every calculation uses the **active** rule set and the **active** rate card, and stamps both on the revision and the run (BR-V2-09). |
| TRD-V2-ARC-004 | Size is derived (B3). `overall_size` is written by `calculate` and refused as input (`SIZE_IS_DERIVED`). |
| TRD-V2-ARC-005 | Rule parameters, the staffing model and the rate card change only through the Admin Console's publish flow (ADM). Nothing per estimate overrides them. |
| TRD-V2-ARC-006 | Checks never block a calculation (D24). The only refusals are the structural ones: no lines, no active rules, no active rate card, frozen revision. |
| TRD-V2-ARC-007 | Nothing of version 1 is removed. The v1 hours summary (scope hours, hours by role, platform and offering) stays on Results and in the export. |
| TRD-V2-ARC-008 | `schema.sql` is not edited. DDL arrives in a new migration in `db/migrations/` (next free number), written against the repository's schema from document 10 after PLAN.md §49 is approved. The handoff's reference SQL is never applied. |

## 3. Data flow of one calculation

1. **Workspace.** "Proceed to full estimate" saves the lines, writes the 4 deal settings with `PUT /api/revisions/{id}/settings`, then calls `POST /api/revisions/{id}/calculate` (the v1 sequence in `Workspace.onProceed`, unchanged).
2. **calculate.** The backend does the following in one transaction (document 10 §5):
   - lock the revision;
   - set resolved hours;
   - load the active rule set and rate card;
   - run the engine;
   - stamp the versions and the derived size;
   - hash;
   - write the run, result, phases, staffing rows, weekly grid and line allocations;
   - assert the reconciliation;
   - event and audit.
3. **Results** reads `GET /api/revisions/{id}`, which returns the v1 payload plus `full_estimate` (§5.2).
4. **Analytics** read the stored runs through `analytics.*`. Nothing is recomputed there, so an analytics figure is always a figure some estimator saw on Results.

## 4. Calculation (`modules/calculation.py`)

| ID | Requirement |
|---|---|
| TRD-V2-CAL-001 | `POST /api/revisions/{id}/calculate` keeps its path, its owner rule and its v1 response fields (`run_id, run_at, rule_version, input_hash, status, warnings, scope_hours, hours_by_role, hours_by_platform`). It adds `rate_card_version` and `full_estimate` (§5.2). |
| TRD-V2-CAL-002 | It refuses with 409 `NO_LINES` when the revision has no lines. v1 calculated an empty revision to 0 h; v2 cannot build a timeline from nothing. It also refuses 409 `NO_ACTIVE_RULES` and 409 `NO_ACTIVE_RATE_CARD`. |
| TRD-V2-CAL-003 | The engine input is `estimate.line_resolved_hours(l)` per line, in `line_no` order, plus the revision's `overall_complexity, risk_level, new_logo, delivery_location`. |
| TRD-V2-CAL-004 | The write order and the in-transaction reconciliation are those of document 10 §5. On failure, 500 `CALCULATION_UNRECONCILED`; nothing is committed. |
| TRD-V2-CAL-005 | `calculation_run.warnings` = the v1 line warnings (unchanged shapes) followed by the engine checks, each `{"source":"engine","code","text","lines":[…]}`. `POST /validate` also returns the engine checks of a dry run, as `engine_checks`. It still returns `"blocking": []`. |
| TRD-V2-CAL-006 | `snapshot.input_snapshot` adds `rate_card_version` only when not NULL (document 10 §7). v1 hashes are unchanged; a test pins one v1 hash. |
| TRD-V2-CAL-007 | Event `CALCULATED`, with `after_value` = `{run_id, input_hash, scope_hours, staffed_hours, revenue_with_contingency, total_weeks, rule_version, rate_card_version, trigger}`, where trigger is `USER`, `RULE_PUBLISH` or `RATE_CARD_PUBLISH`. Audit `CALCULATE` as in v1. |
| TRD-V2-CAL-008 | Latency budget: calculate completes in ≤ 1.5 s at p95 for 300 lines over 60 weeks, measured by `db/measure_budgets.py`, which gains a v2 case. |

## 5. API

### 5.1 New and changed routes

All routes are under `/api`. **U** means any signed-in user plus the v1 owner rule; **A** means `require_roles(*GOVERNED)`; **MV** means the field is visible only to ADMIN or MARGIN_VIEWER (§7).

| Method and path | Role | Purpose | IDs |
|---|---|---|---|
| POST /revisions/{id}/calculate | U | Full estimate (changed) | CAL-001..008 |
| GET /revisions/{id} | U | Adds `full_estimate`, `rules_outdated` and `rate_card_outdated` (changed) | API-001 |
| PUT /revisions/{id}/settings | U | `overall_size` is refused with 422 `SIZE_IS_DERIVED` (changed) | API-002 |
| POST /revisions/{id}/try | U | Try changes: runs the engine on the revision's lines with alternative deal settings. Nothing is written | API-003 |
| POST /revisions/{id}/lines/clear | U | Clear all: deletes every line of an editable revision | API-004 |
| POST /revisions/{id}/validate | U | Adds `engine_checks` (changed) | CAL-005 |
| POST /revisions/{id}/export | U | Adds the sheets of §9; cost columns follow MV (changed) | EXP-001..003 |
| GET /admin/estimating/rules | A | Active rule set, open draft, history | ADM-001 |
| PUT /admin/estimating/rules/draft | A | Create or replace the single draft (copy of active + edits) | ADM-002 |
| DELETE /admin/estimating/rules/draft | A | Discard the draft | ADM-002 |
| POST /admin/estimating/rules/draft/impact | A | Impact preview (rolled back) | ADM-004 |
| POST /admin/estimating/rules/draft/publish | A | Publish and recalculate the open revisions (`change_note` required) | ADM-003 |
| GET /admin/estimating/rate-cards | A | Active card, draft, history with rates | ADM-005 |
| POST /admin/estimating/rate-cards/draft | A | New draft, from an uploaded export (.xlsx, same columns as the source) or a copy of active + edits | ADM-005 |
| DELETE /admin/estimating/rate-cards/draft · POST …/draft/impact · POST …/draft/publish | A | As for rules | ADM-003, 004 |
| GET /admin/estimating/runs | A | Runs by rule version and rate card, with open revisions on older versions | ADM-006 |
| GET /analytics/{view} | U | One endpoint per analytics view (§8) with common filters; cost measures follow MV | INT-001..010 |

### 5.2 `full_estimate` payload

`GET /revisions/{id}` and calculate return `full_estimate`, built from the latest run (example values: golden case G-LT01, the workbook test deal LT-01) (the v1 rule: the run whose hash matches the current hash first, then the latest).

```json
{ "run_id": "…", "rule_version": "v2.0.0", "rate_card_version": "PSA-2026-10-16", "stale": false,
  "settings": {"complexity":"Medium","risk":"Medium","new_logo":false,"location":"Onshore"},
  "derived": {"size":"Small","role_tier":2,"builders":1,"sprints":2,"build_weeks":4,"total_weeks":14},
  "phases": [{"key":"pre","label":"Pre-Kick Off","weeks":1,"start_week":1,"end_week":1}, "…8"],
  "rows": [{"row_key":"pc","seq":1,"role_key":"principal","staffing_role":"Principal Consultant","priced_as":"Principal Consultant",
            "platform_scope":"All","row_type":"Fixed weekly","headcount":1,"hours":70,"weekly_hours":[5,5,"…"],
            "bill_rate":280,"revenue":19600,"cost_rate":123,"cost":8610}],
  "lines": [{"line_id":"…","normalized_platform":"MuleSoft","route":"lane:MuleSoft|developer","staffed_hours":"…","revenue":"…","cost":"…"}],
  "totals": {"scope_hours":390,"build_hours":266,"staffed_hours":1190,"revenue":288050,"contingency_pct":0.05,"contingency":14402.5,
             "revenue_with_contingency":302452.5,"cost":118660,"margin":0.6077,"margin_before_contingency":0.5881},
  "checks": [{"code":"LANE_SHORTFALL","text":"…","lines":[]}] }
```

- **MV fields.** For a user without ADMIN or MARGIN_VIEWER, the server **omits** these fields entirely: `rows[].cost_rate`, `rows[].cost`, `lines[].cost`, `totals.cost`, `totals.margin_before_contingency` and the per-role margin. Hiding them in the browser is not enough. `totals.margin` (gross margin) stays visible to every estimator (BR-V2-07).
- `rules_outdated` is true when the revision's `rule_version` is not the active rule set, and `rate_card_outdated` is true when its rate card is not the active card. The UI then shows "Newer rules published" (success measure 2).

| ID | Requirement |
|---|---|
| TRD-V2-API-001 | `full_estimate` is null for a revision with no run, and for one whose latest run is a v1 hours-only run. In the second case the UI shows "Calculate to see the full estimate". The v1 fields are unchanged. |
| TRD-V2-API-002 | `SettingsUpdate` keeps all 5 fields (so an invalid value is still refused as `VALIDATION` naming the field). `update_settings` raises 422 `SIZE_IS_DERIVED` when `overall_size` is sent, **after** `_revision_for(write=True)`, so the refusal order is 403 (not the owner) → 409 (frozen revision) → 422. The MCP `set_revision_settings` tool requires the 4 fields and no longer offers size. |
| TRD-V2-API-003 | `POST /revisions/{id}/try` takes `{complexity, risk, new_logo, location}` and returns `{current: full_estimate, tried: full_estimate, delta: {per row_key and totals}}`. It writes nothing and records nothing. Applying it is the ordinary `PUT settings` followed by `calculate`. Owner only; also allowed on frozen revisions, because it is read-only. |
| TRD-V2-API-004 | `POST /revisions/{id}/lines/clear` takes `{confirm: true}` and runs in one transaction: `_revision_for(write=True)`, then delete every line (attribution and resolution cascade as in `remove_line`), then one `LINE_REMOVED` event per line (`before {line_no, template_name}`), then one audit row `CLEAR_LINES {revision_id, lines}`. Returns `{removed: n}`. It refuses with 409 `NOTHING_TO_CLEAR` when there are no lines, 409 `REVISION_IMMUTABLE` when the revision is frozen, and 422 `CONFIRM_REQUIRED` without `confirm`. Stored runs are untouched, so the revision reads as stale. |
| TRD-V2-API-005 | New error codes are mapped in `errors.py` (document 10 §11), including `revision_is_frozen` → 409 `REVISION_IMMUTABLE`. |
| TRD-V2-API-006 | `docs/openapi.json` is regenerated (`make openapi`), and `make openapi-check` passes in CI. |

## 6. Admin Console: Estimating (`modules/estimating_admin.py`)

| ID | Requirement |
|---|---|
| TRD-V2-ADM-001 | A new console section, **Estimating**, has the areas Rules, Rate card and History (document 12 §6), all roles `["ADMIN"]` (GOVERNED). |
| TRD-V2-ADM-002 | A draft is created only from the active rule set (`based_on`); only one may exist at a time (`DRAFT_EXISTS`). The draft is validated by the Pydantic `RuleParams` model on every save, and a save writes audit `SAVE_RULES_DRAFT`. |
| TRD-V2-ADM-003 | Publish follows the sequence in document 10 §6. It requires `change_note`, assigns the next `rule_version` (minor +1), recalculates every open revision of every owner in the same transaction, and writes `publish_summary` and the audit rows. For more than 500 open revisions it still runs in one transaction; the budget is ≤ 60 s for 500 revisions (NFR-002). No infrastructure change: the Cloud Run service timeout is unset, so its default of 300 s applies; if NFR-002 fails, a batch design is proposed before anything else changes. |
| TRD-V2-ADM-004 | Impact preview uses the same code path inside a transaction that is rolled back. It returns, per open revision, the hours, weeks, revenue with contingency, cost (MV) and margin before → after, plus the totals. **Owner names are shown to the Administrator** (this is the console, the v1 owner-and-admin read path), but never in Analytics. |
| TRD-V2-ADM-005 | A rate-card draft is created from an upload of the PSA export (`.xlsx`). It accepts the columns `Resource Role`, `Bill Rate`, `Cost Rate` and the currency columns; any other currency gives 422 `RATE_CARD_CURRENCY`, and duplicate roles give 422 `RATE_CARD_INVALID`. A draft can also be made as a copy of the active card with edits. Publishing validates that every staffed and lane role (through `pricedAs`) has a rate. Missing rates are listed and refused (`RATE_CARD_INVALID`). |
| TRD-V2-ADM-006 | History lists every rule set and rate card with published_by, published_at, change_note and the diff from the previous version, plus "estimates on older rules": open revisions whose versions are not the active ones. That number is 0 after every publish. |

## 7. Security and visibility

| ID | Requirement |
|---|---|
| TRD-V2-SEC-001 | Estimates stay owner-only (v1 `_estimate_for`). Try changes, Clear all and the full estimate payload use the same check. |
| TRD-V2-SEC-002 | Cost, cost rates, margin before contingency and margin by role are returned only to ADMIN or MARGIN_VIEWER, in the API, the export, the connector and analytics (cost as a measure). This applies the existing TRD-SEC-006. Open item OI-2 may widen it. |
| TRD-V2-SEC-003 | Analytics return aggregates only. They never return an estimate name, a client name or an owner identity. Breakdowns by estimator are counts of distinct owners only. The All estimates console screen (owner-only) stays the only list of everyone's estimates (TRD-INT-041). |
| TRD-V2-SEC-004 | Rule sets and rate cards are written only by ADMIN through the routes in §5.1. The database triggers refuse any edit of a published version (document 10 §4.1, §4.2), whatever the caller. |

## 8. Analytics (`modules/analytics.py`)

All figures are computed from the views in schema `analytics` (document 10 §4.9) plus v1's insight tables. They are computed at request time, which makes them "live" (D23): recalculating an estimate changes them on the next load.

| ID | Requirement |
|---|---|
| TRD-V2-INT-001 | **Filters**, common to every endpoint: `from`, `to` (by estimate `created_month`), `category` (offering id or bucket), `platform` (normalised), `location`, `complexity`, and `measure` ∈ `scope_hours, staffed_hours, revenue, cost`. `cost` is MV-only; for anyone else it gives 403 `MEASURE_NOT_PERMITTED`. |
| TRD-V2-INT-002 | **Views** (one route each, `GET /api/analytics/<name>`): `overview`, `offerings`, `outside-offerings`, `custom-scope`, `estimating-behaviour`, `delivery`, `insights` — seven routes behind the six tabs of document 12 §5 (the tab "Gaps & custom scope" reads `outside-offerings` and `custom-scope`). Each response carries `basis: {estimates, runs, rule_versions[], rate_cards[], as_of}` so the screen can say what it measured. |
| TRD-V2-INT-003 | **Offerings**: measure by `category` over `v_line_fact`; trend by month; the offering with the largest growth over the period (first half against second half of the filtered months, at least 3 estimates in each half). Outside the offerings: the ENABLING, DELIVERY_SERVICES (by `service_type`), NOT_PRODUCTISED (by `gap_cluster_id`) and NOT_RESOLVED buckets, the latter split into custom lines and library lines. |
| TRD-V2-INT-004 | **Custom scope that recurs**: the clusters in `govern.scout_cluster`, as written by the v1 custom-scope scout, unchanged. Each cluster shows its members' measure from `v_line_fact` (lines with `line_kind='CUSTOM'`). The action "Propose to the library" opens the v1 candidate flow (`POST /api/candidates`, origin line). v2 does not cluster by itself. |
| TRD-V2-INT-005 | **Hours drift** uses the v1 rule exactly: `insight_stats.DRIFT_MIN_OVERRIDES = 3`; an item drifts when max(up, down) ÷ override_count > 0.5, over the v1 windows (90, 365, all). It reads `insight.scope_item_usage_stats` and `insight.pattern_change` (`OVERRIDE_TREND`), the nightly job's output. The "Queue to Pattern changes" link goes to `/admin/patterns`. v2 does not compute drift itself. |
| TRD-V2-INT-006 | **Scoped together** uses `insight.scope_item_cooccurrence` as computed by v1: at least 3 estimates together, lift = together × estimates ÷ (pa × pb), over the latest revision of each estimate. |
| TRD-V2-INT-007 | **Estimating behaviour**: tier mix (`selected_complexity`) by platform; the adjusted share of lines (`is_adjusted`); the reasons for adjustment, taken from `estimate_line.adjustment_reason` of the basis lines through `line_id` (the reason text is shown verbatim, without estimate or owner); library coverage, meaning library items used / published per platform from `gsim.scope_item`; items never scoped in the period. |
| TRD-V2-INT-008 | **Delivery**: the duration distribution (`total_weeks`); scope hours against weeks; staffed hours, revenue and cost by `staffing_role` (`v_staffing_fact`); and the same by size and by location. Margin by role is MV. Revenue per scope hour = Σ revenue ÷ Σ scope hours. |
| TRD-V2-INT-009 | **Insights**: rule-based statements generated on each load. Each states its numbers and its rule. Example: "OFF-FSCP is the most delivered offering: 1,820 scope hours in 6 estimates (31 % of scope) — rule: largest share of the measure in the period". An insight is emitted only when its threshold holds, and the thresholds are constants in `analytics.py`, listed in document 12 §5.7. |
| TRD-V2-INT-010 | **Exactness**: every figure equals the same figure recomputed by SQL from `estimate.*` for the same filter. `test_analytics_exact.py` proves this for every view. Every table and chart offers "Copy" and "Download CSV" from the same response (BR-V2-36). |
| TRD-V2-INT-011 | Performance: each analytics view answers in ≤ 800 ms at p95 with 2,000 estimates and 100,000 line facts. If the views fail this budget, the plan is a materialised summary refreshed in the calculate transaction. That would be a schema change and needs PLAN approval first. |

## 9. Export (`modules/exports.py`)

| ID | Requirement |
|---|---|
| TRD-V2-EXP-001 | The workbook keeps "Full Estimate" and "Summary" (v1). It adds full-estimate totals to Summary (staffed hours, revenue, contingency, revenue with contingency, gross margin; cost and margin before contingency only for MV), plus the rule set and rate card. |
| TRD-V2-EXP-002 | The reserved "Phases" sheet is filled with one row per phase: label, weeks, start and end week. A new sheet "Staffing" has one row per staffing row (role, platform, type, headcount, hours, bill rate, revenue; cost rate and cost for MV) and one column per week (W1..Wn). A new sheet "Lines traced" lists each line with scope hours, route, staffed hours and revenue (cost for MV). Totals use `=SUM()`, as in v1. |
| TRD-V2-EXP-003 | Export uses the run whose hash matches the current lines, as in v1. Without one, the v1 "working figures" behaviour applies and the v2 sheets show "Calculate to include the full estimate". |

## 10. Connector (MCP)

| ID | Requirement |
|---|---|
| TRD-V2-MCP-001 | Server `INSTRUCTIONS` item 3 is replaced by: "Version 2 calculates the full estimate (timeline, staffing, revenue, contingency, cost and margin) from the published rule set and rate card. Cost and margin before contingency are returned only to Administrators and Margin Viewers. Size is derived; do not set it." The descriptions of `calculate_revision` and `get_revision` are updated to match. |
| TRD-V2-MCP-002 | `set_revision_settings` takes 4 fields (no `overall_size`). |
| TRD-V2-MCP-003 | New tools: `try_revision_settings` (POST /revisions/{id}/try, read-only) and `clear_revision_lines` (POST /revisions/{id}/lines/clear, `writes=True, destructive=True`). Publishing rules and cards is **not** exposed, in line with v1's choice not to expose administration that changes everyone's numbers. `test_mcp_catalogue_walk.py` must pass. |

## 11. Frontend

| ID | Requirement |
|---|---|
| TRD-V2-UI-001 | `Results.tsx` replaces the v2 placeholders (PHASES · VERSION 2, the reserved ROLE SUMMARY cells, the WEEK-BY-WEEK disabled panel, `v2-panel`) with the full estimate (document 12 §3). The v1 sections stay. |
| TRD-V2-UI-002 | `Workspace.tsx` `SETTING_ROWS`: `overall_size` becomes a read-only row ("Overall size · set by the rules", showing the last derived size or "after calculation"); risk becomes "Risk level · sets contingency". The modal text "Risk is captured for reference and does not affect the calculation." is removed. |
| TRD-V2-UI-003 | The revision label is removed from the build screens: the Workspace header and the Results workbar ("Full estimate · revision N" becomes "Full estimate"). It stays in My estimates' row status and in the console, where revisions are managed. |
| TRD-V2-UI-004 | A **Clear all** button sits on the Workspace line list (testid `clear-lines`). It opens an inline confirmation (`confirm-clear-lines`, "Remove all N lines?", buttons Remove all / Keep) and calls TRD-V2-API-004. |
| TRD-V2-UI-005 | New routes: `/analytics` (top-level nav "Analytics"), `/estimates/:estimateId/results/:revisionId/try` (or a Try changes panel on Results), `/admin/estimating/rules`, `/admin/estimating/rate-card`, `/admin/estimating/history`. |
| TRD-V2-UI-006 | The landing text (App.tsx "Version 1 resolves hours only…") is replaced. No new hex values: the tokens of `styles.css` only. Charts follow document 12 §7. |

## 12. Operations and rollout

| ID | Requirement |
|---|---|
| TRD-V2-OPS-001 | **Order**: the v2 migration (migrate) → roles.sql (amended) → seed, including `load_estimating_rules.py` → validation (amended) → grants → `v2-schema-tests` → deploy → `python -m app.jobs.recalculate_open --reason BACKFILL` once per environment, with output in RUNBOOK.md. |
| TRD-V2-OPS-002 | The Terraform `db_gate` and `cloudbuild.yaml` gain the new seed step and the `v2-schema-tests` step. The backfill runs as a one-off `gcloud run jobs execute estimator-db-gate`-style command documented in RUNBOOK. No new scheduled job. |
| TRD-V2-OPS-003 | `VERSION` becomes `2.0.0`. There is a BUILD_LOG entry and a PLAN §49 heading "(date, v2.0.0)". Deviations go in `docs/qa/DEVIATIONS.md` as `D-2.0.n`. |
| TRD-V2-OPS-004 | **Rollback**: the migration is additive. Rolling back the application leaves v2 rows in place and v1 ignores them. Version 1 code reads `calculation_result` columns it knows only. Reactivating `v1-hours-only` is refused by design: an active rule set must have params (`rule_version_params_present`), so a rollback is a code rollback, not a data one. |

## 13. Testing

The tests are listed in document 13. In summary:
- the engine golden vectors (23);
- the schema tests (8 checks, 13 rejections);
- API tests per route;
- the analytics exactness tests;
- publish and impact tests;
- the visibility tests;
- the v1 suite with its documented changes;
- the e2e acceptance criteria AC-048 onwards.
