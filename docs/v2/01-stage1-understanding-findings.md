---
title: "Zennify Estimator v2 — Stage 1 Understanding & Findings Report"
date: "19 October 2026"
status: "DRAFT FOR REVIEW"
repository_commit: "f6511bc6e2ba0460a23c23dd3a4495fde039d36c (branch claude/vibrant-knuth-oenoqi, v1.37.0)"
source_files:
  - "S1 docs/source/estimating-rules-spec.md — sha256 70f2e9fb121f414eda2fa285046cb917a64cd701e03d1c01d52cef5e0f7cd19a"
  - "S2 docs/source/estimating-engine.reference.js — sha256 667b01205aa237ecc0189047afc72399c80d653d91bb57ef28911cfc2b3893df"
  - "S3 docs/source/estimating-config.default.json — sha256 56e09eeb55bab5ad12e719f087dc1cc81d84b10b863bbd92a72a2eacfd8c8516"
  - "S4 docs/source/estimating-golden-tests.json — sha256 61bc83b761bba349bfc798045ea07182bcf08743118e410595684d40bf70ddfb"
  - "S5 docs/source/run-golden-tests.reference.js — sha256 a5fc60ff2a4952fc150499077796643f8590cf5188bb6bc2c7f8f0e91a64552a"
  - "S6 docs/source/Estimating_Rule_Model.xlsx — sha256 9f714353d92a2b0ae723567c114963c06d5cf9252bdae4d4bcb4bb82c19424e5"
  - "S7 docs/source/Estimate_Scenario_Tester.html — sha256 0a84a50f923ee312de8a1c0695b37883658ab03fc01e598ee7f8a98223c1d0a7"
  - "S8 docs/source/attachment.txt (shared Sam chat) — sha256 402c710f84dae4b3817e6957fa1b6e2436befb43bca655333f33c1b0e4bef266"
  - "S9 Roles.docx, Timeline.docx — NOT PROVIDED (see §13)"
  - "S10 Sam/Richard 16 October 2026 meeting notes — NOT PROVIDED (see §13)"
  - "S0 this repository at the commit above"
---

# Stage 1 Understanding & Findings Report

Labels used throughout: **FACT** (cited to code, a file, or a command output reproduced in §7 or Appendix A), **INFERENCE** (reasoned from facts, reasoning shown), **UNKNOWN** (could not be established, with what was tried). Line references are `path Lstart–Lend` at the commit in the front matter. Dates are DMY.

## 1. Executive summary

**What v1 is (FACT).** A FastAPI (Python 3.12, psycopg 3) service and a React 18/Vite interface over one PostgreSQL 16 database, deployed on Google Cloud Run with Cloud SQL (`backend/pyproject.toml`, `frontend/package.json`, `Dockerfile`, `infra/modules/estimator/main.tf`). The database holds the 387-item Global Scope Item Master, the v7.1 capability catalogue projection, the eight productised offerings and their reviewed linkage, and every estimate with full line snapshots. Version 1.37.0 resolves hours only: `estimate.line_resolved_hours` is `adjusted_hours`, else the selected tier's library hours × quantity (`handoff/database/schema.sql L715–718`), aggregated by GSIM role and by platform in `backend/app/modules/calculation.py L59–108` under rule `v1-hours-only`. The v2 seam already exists in the schema as empty tables and columns: `rate_card_version`, `rate_card_rate`, the timeline and financial columns of `calculation_result`, `role_allocation` and `phase_allocation` (`schema.sql L582–594, L669–686`).

**What v2 must do (from S1–S4, FACT).** Take a revision's lines, classify them by role, aggregate to platform × role lanes, derive size, tier and contingency, run the builder ladder, lay out eight phases, staff build lanes, ratio roles, the Data Architect assessment and the fixed roles, expand rows to weekly hours, cost them from a rate card, and return warnings (`docs/source/estimating-rules-spec.md §4–§15`). The reference engine (S2) is a 220-line pure function; the ten golden tests (S4) are the acceptance bar.

**The five most important findings.**

1. **All four verifications reproduce the prior analysis exactly (FACT, §7).** Golden tests 10/10; the tester's `compute()` gives identical weeks, hours, cost and row sets on all ten cases, with only T08's row order differing; the LibreOffice-recalculated workbook matches T01–T09 to the weekly cell (T08 cost with contingency 471,185) and differs on T10 only because it has no size override (800 h vs 940 h); "test 3" recomputes to 14 weeks and 610 h, unchanged under a Medium size override.
2. **v1 holds no staffing, timeline, role picklist or rate logic (FACT, §4).** The Results screen renders a reserved phase strip and a disabled role table labelled "version 2" (`frontend/src/screens/Results.tsx L7–9, L183–225`); the export's Phases sheet is a titled empty sheet (`backend/app/modules/exports.py L345–351`); the rate-card tables hold zero rows. The only staffing engine in the repository is the archived prototype (`handoff/reference/prototype_engine_v0_verbatim.js L22–151`), recorded as the inactive rule `v0-prototype`. Run on the Data 360 lines it gives 860 h with a UAT phase, not the 510 h without UAT the chat describes, so the source of that claim is **UNKNOWN** and is not in this repository.
3. **The engine's inputs fit v1's line columns with one transformation and two gaps (FACT, §8).** `snap_platform`, `snap_role` and the line's hours map directly; the four engine role labels and the `MuleSoft` platform label match the GSIM vocabulary exactly (`gsim.role`, `gsim.platform`, §9). The gaps: (a) `resolved_hours` is persisted only by a calculation run and is `NULL` before one, while the figure the screens and export print is `current_hours`, computed on read (`estimates.py L244–250`, `exports.py L378–380`); (b) `overall_size` is `NOT NULL DEFAULT 'Medium'` (`schema.sql L610`), so it cannot express "derive from hours" without a decision (D5).
4. **v1 staleness is derived, not stored, and the deal settings are inside the input hash (FACT, §3.11).** `calculation_stale` is recomputed on every read by comparing the latest run's `input_hash` with a hash over rule version, release, the five settings and 14 line fields (`backend/app/snapshot.py L17–52`, `estimates.py L339–353`). A settings change therefore stales the v1 run even though settings never change hours (`backend/tests/test_calculation.py L113–119`). There is no stored flag, event or trigger a v2 run could subscribe to; the write paths are enumerated in §12.
5. **Two catalogue facts and one source claim need correcting (FACT, §9).** The catalogue has three fractional hour cells on two items (1.5, 0.5, 1.5 h), not "563.5"; the workbook defines 79 names, not 64; and the spec's "current app picklist" of staffing roles (§17) does not exist in v1, whose only role vocabulary is the six GSIM roles served by `/api/reference/vocabulary` (`backend/app/modules/reference.py L30–44`). The names the spec lists are the prototype's rate keys (`prototype_engine_v0_verbatim.js L2–8`).

**Decisions that block Stage 2.** D1 (Data Architect recognition), D5 (size source, forced by the `NOT NULL` column), D12 (the 23 Solution Architect and Architect items, 456 h at level 2, that the engine excludes), D15 (attribution of staffed hours back to lines and offerings, which v1 cannot report without a rule), D19 (the legacy 510 h staffing source) and D9 (rate card source, where the schema already provides a versioned table keyed by staffing role). D2 (UAT) is weakened by the code: nothing in the repository shows a matrix without UAT. The full register is §11.

## 2. v1 Architecture Brief

### 2.1 Directory map (FACT)

| Path | What it is |
|---|---|
| `CLAUDE.md`, `PLAN.md`, `BUILD_LOG.md`, `RUNBOOK.md`, `REVIEW_FINDINGS.md`, `VERSION` (1.37.0) | Rules, approved plan with gates, per-phase build log, operations, review findings |
| `Makefile` | The pipeline: verify-sources → extract-proto → migrate → bootstrap → seed → validate → verify-grants (`make db-gate`), plus `openapi`, `openapi-check`, `offering-gates`, `perf` |
| `Dockerfile`, `docker/entrypoint.sh`, `docker-compose.yml`, `cloudbuild.yaml` | One image for API, interface and jobs; Cloud SQL Auth Proxy started by the entrypoint; Cloud Build runs the db-gate job before deploying |
| `.github/workflows/ci.yml` | CI: byte-identity of migration 0001 with the schema of record, `make db-gate`, backend contract tests, openapi check, offering gates, budgets, frontend build, Playwright acceptance suite |
| `db/migrate.py`, `db/migrations/0001..0024_*.sql` (4,830 lines) | Ledger-driven migrations (`public.schema_migrations`), 0001 byte-identical to `handoff/database/schema.sql` |
| `db/bootstrap/roles.sql`, `verify_grants.sql`, `apply_db_users.sh` | Database roles `estimator_app`, `estimator_sync`, `estimator_readonly`, `estimator_superuser` |
| `db/check_validation.py`, `db/measure_budgets.py` | Validation-output checker; per-interaction performance budgets (TRD-PRF-001) |
| `seed/load_backend.py` (adapted from `handoff/discovery/load_backend.py`), `load_offering_map.py`, `load_matrix_amendments.py`, `extract_prototype_data.py`, `verify_sources.py` | Checksum-gated seeds from the real source files |
| `backend/app/main.py` | FastAPI app factory: routers under `/api`, MCP at `/mcp`, OAuth discovery, SPA serving |
| `backend/app/config.py`, `db.py`, `identity.py`, `session.py`, `channel.py`, `events.py`, `errors.py`, `storage.py`, `snapshot.py`, `complexity.py`, `factor.py`, `importing.py`, `brand.py` | Configuration (`ESTIMATOR_*`), pool and per-request transaction, identity and roles, signed session cookie, request channel (browser/connector/job), event and audit writers, database-error translation, file storage seam, the validated input snapshot and hash, tier and factor vocabularies, worksheet parsing |
| `backend/app/modules/estimates.py` (997 lines), `calculation.py` (108), `exports.py` (480), `imports.py` (360) | Estimates, revisions, lines, settings; the v1 calculation; the Excel export; the Scope Definition Worksheet import |
| `backend/app/modules/scope_items.py`, `capabilities.py`, `offerings.py`, `platforms.py`, `reference.py`, `data_quality.py` | Catalogue reads: the three rails, the vocabulary, data-quality views |
| `backend/app/modules/candidates.py`, `scope_item_admin.py`, `scope_item_import.py`, `mapping_review.py`, `offering_review.py`, `offering_governance.py`, `pattern_changes.py`, `scout.py`, `sync.py`, `admin.py`, `audit_log.py`, `console.py`, `me.py`, `auth.py` | Governance: library candidates and publication, item edits, bulk import, capability and offering review, pattern changes, the custom-scope scout, synchronisation, access administration, the audit ledger, the Admin Console, sign-in |
| `backend/app/offering_link/` (resolver, autolink, routing, labels, alignment, integrity, services) | The offering mapping of record and the per-line offering resolution |
| `backend/app/jobs/` (`_register.py`, `_signals.py`, `sync_catalogue.py`, `catalogue_staging.py`, `insight_stats.py`, `dataset_snapshot.py`, `custom_scope_scout.py`, `repair_line_resolutions.py`) | The job register and the five jobs |
| `backend/app/mcp/` (`server.py`, `tools.py`, `oauth.py`, `tokens.py`) | The MCP connector: JSON-RPC endpoint, 69 tools dispatched in-process as HTTP requests, OAuth 2.1 server |
| `backend/tests/` (61 test files; 998 tests collected) | Contract tests on the seeded database, each inside a rolled-back transaction (`conftest.py`) |
| `frontend/src/App.tsx`, `api.ts`, `main.tsx`, `styles.css` | Shell, routes, API client |
| `frontend/src/screens/Workspace.tsx` (1,579 lines), `Results.tsx` (291), `MyEstimates.tsx`, `ScopeCatalogue.tsx`, `CapabilityReview.tsx`, `OfferingReview.tsx`, `ScopeItemMaintenance.tsx`, `Sync.tsx`, `DataQuality.tsx`, `PatternChanges.tsx`, `Audit.tsx`, `Admin.tsx`, `screens/console/*` | The estimate workspace, results, catalogue, and the Admin Console screens |
| `frontend/src/components/` (`CatalogueBrowser`, `TracePanel`, `ScopeItemRecord`, `AddToLibrary`, `common`, `Pager`) | Shared components |
| `e2e/tests/acceptance.spec.ts` (2,275 lines), `playwright.config.ts`, `global-setup.ts` | Playwright acceptance suite PRD-AC-001..011 and later ACs |
| `infra/modules/estimator/`, `infra/{development,staging,production}/`, `infra/scripts/` | Terraform: Cloud SQL, Cloud Run service and jobs, Cloud Scheduler, buckets, IAP/OAuth, alerts |
| `handoff/database/schema.sql`, `validation.sql`, `ERD.mmd` | Schema of record (authority #1), acceptance validation, the delivered ERD |
| `handoff/docs/01..07_*.md`, `handoff/flows/*.png`, `handoff/discovery/FACTS_REGISTER.json` | Design documents, flow diagrams, verified numbers |
| `handoff/reference/prototype_engine_v0_verbatim.js`, `prototype_ui_source.js`, `prototype_estimator_standalone.html` | The prototype, behavioural reference only (CLAUDE.md authority #6) |
| `handoff/sources/` | The GSIM workbook, four Pillar workbooks, offerings document, offering-map packages, checksums |
| `qa/` (`offering_map/*`, `mcp/*`, `concurrency/*`, `infra/*`, `links/*`) | Gate and audit scripts |
| `docs/openapi.json` (134 paths), `docs/ADMIN_CONSOLE.md`, `docs/MCP_CONNECTOR.md`, `docs/qa/*`, `docs/design/*` | Generated API spec, console and connector documentation, QA records, the UI redesign |
| `docs/source/` (added by this stage), `docs/v2/` (this report) | The v2 source files with checksums; Stage 1 output |

### 2.2 Tech stack, environment and deployment (FACT)

- **Backend:** Python ≥3.12, FastAPI ≥0.115, uvicorn, psycopg 3 with pool, google-auth, openpyxl, pandas, scikit-learn (offering autolink), httpx (MCP in-process dispatch); tests with pytest and the `mcp` SDK (`backend/pyproject.toml L1–35`). Seeds and migrations use psycopg2 (`db/migrate.py L13`, `seed/load_backend.py L15`).
- **Frontend:** React 18.3, react-router 6, TypeScript 5.5, Vite 5; no charting or spreadsheet library (`frontend/package.json`). Served as a static bundle by the same service (`backend/app/main.py L268–322`).
- **Database:** PostgreSQL 16; schemas `gsim`, `capref`, `offref`, `mapping`, `estimate`, `govern`, `auth`, `audit`, `dq`, `insight` from the schema of record (`schema.sql L17–25, L846`), plus `offering` from migrations 0015–0016 and 0019–0024.
- **Configuration:** environment variables `ESTIMATOR_ENV`, `ESTIMATOR_AUTH_MODE` (oauth | iap | stub-local-only), `ESTIMATOR_DB_ROLE`, `ESTIMATOR_OWNER_EMAIL`, `ESTIMATOR_PUBLIC_URL`, `ESTIMATOR_OAUTH_CLIENT_ID/SECRET`, `ESTIMATOR_SESSION_SECRET`, `ESTIMATOR_IAP_AUDIENCE`, `ESTIMATOR_DATASET_PEPPER`, `ESTIMATOR_GCP_PROJECT`, `ESTIMATOR_SOURCES_BUCKET`, `ESTIMATOR_JOB_SCHEDULES`, `ESTIMATOR_SYNC_JOB`, `ESTIMATOR_INSIGHT_JOB`, `ESTIMATOR_SNAPSHOT_JOB`, `ESTIMATOR_SCOUT_JOB`, `ESTIMATOR_MIGRATIONS_DIR`, `ESTIMATOR_STORAGE_DIR` (`backend/app/config.py`, `storage.py L18`).
- **Deployment target:** Google Cloud. One container image built by Cloud Build from a tag, pushed to Artifact Registry, applied to the `estimator-db-gate` job (migrate → roles → seed → validation.sql inside the VPC), then to the four other jobs, then deployed as Cloud Run service `estimator` (`cloudbuild.yaml` steps `build`, `push`, `update-db-gate`, `migrate-seed-validate`, `update-jobs`, `deploy`). Cloud SQL is a private-IP instance reached through the Cloud SQL Auth Proxy (`Dockerfile L15–21`, `infra/modules/estimator/main.tf L530–534`). The Development environment is `db-g1-small`, zonal, scale-to-zero, with schedules `catalogue-sync 0 16 * * 1`, `insight-nightly 0 16 * * 1-5`, `dataset-snapshot` unscheduled (`infra/development/main.tf L63–112`). The Cloud SQL instance is named `estimator-${environment}` by Terraform (`infra/modules/estimator/main.tf L56–58`), so the Development instance is `estimator-development`; the project id is a Terraform input, and the connection name `drive-indexer-493611:us-central1:estimator-development` appears in the build record of the first cloud run of the pipeline (`BUILD_LOG.md L170–171`) and in `RUNBOOK.md L81`. CONFIRMED by naming rule plus build record; the live instance itself was not reached from this session.
- **CI:** `.github/workflows/ci.yml` runs the whole chain on a fresh PostgreSQL 16 service container, including the Playwright suite.

### 2.3 Architecture diagram (FACT)

```mermaid
flowchart LR
  subgraph Browser
    UI[React SPA<br/>Workspace · Results · My estimates · Admin Console]
  end
  subgraph Claude
    MCP[Claude connector<br/>OAuth 2.1 + JSON-RPC at /mcp]
  end
  subgraph CloudRun["Cloud Run service estimator (one image)"]
    API[FastAPI /api/*<br/>estimates · calculation · exports · imports · catalogue · governance · console]
    MCPS[app/mcp: tools dispatched in-process<br/>as HTTP requests, channel=connector]
    AUTH[identity.py: session cookie (oauth) or IAP JWT;<br/>roles from auth.user_role; GOVERNED=ADMIN]
    AUD[events.py: audit.audit_event + insight.estimate_event<br/>in the request transaction]
  end
  subgraph Jobs["Cloud Run jobs (same image, govern.job_run register)"]
    J1[catalogue-sync weekly]
    J2[insight-nightly nightly<br/>→ custom-scope-scout last step]
    J3[dataset-snapshot monthly, production only]
    J4[scope-item-import on demand<br/>(runs on the request connection)]
    J5[estimator-db-gate<br/>migrate · roles · seed · validation.sql]
  end
  DB[(Cloud SQL PostgreSQL 16<br/>gsim · capref · offref · mapping · offering<br/>estimate · govern · auth · audit · insight · dq)]
  GCS[(Buckets: sources, uploads, exports, datasets)]
  UI -->|cookie| API
  MCP -->|bearer token| MCPS --> API
  API --> AUTH --> DB
  API --> AUD --> DB
  API -->|openpyxl workbook| GCS
  J1 & J2 & J3 & J5 --> DB
  J1 -->|/gcs/sources| GCS
  J3 --> GCS
```

Routers mounted under `/api`: `me, reference, scope_items, capabilities, offerings, data_quality, estimates, calculation, imports, exports, candidates, mapping_review, offering_review, offering_governance, platforms, scout, sync, audit_log, admin, pattern_changes, scope_item_import, scope_item_admin, console` (`backend/app/main.py L183–188`); MCP OAuth and server routers outside `/api` (`L196–197`). Front-end routes: `/`, `/catalogue`, `/estimates/:estimateId`, `/estimates/:estimateId/results/:revisionId`, and `/admin/*` with 20 console screens (`frontend/src/App.tsx L209–242`).

### 2.4 Jobs (FACT)

- The register: `govern.job_run` (migration 0011); every job opens a row at start and closes it SUCCEEDED or FAILED on the same connection (`backend/app/jobs/_register.py L20–114`). The job names are a fixed tuple: `("catalogue-sync", "insight-nightly", "dataset-snapshot", "scope-item-import", "custom-scope-scout")` (`L20`); `start()` refuses any other name (`L23–25`).
- Cloud Run jobs and their commands: `catalogue-sync → app.jobs.sync_catalogue /gcs/sources`, `insight-nightly → app.jobs.insight_stats`, `dataset-snapshot → app.jobs.dataset_snapshot`, `custom-scope-scout → app.jobs.custom_scope_scout` (`infra/modules/estimator/main.tf L920–935`); task timeout 1800 s, no retries (`L962–963`). Default schedules `0 6 * * 1`, `0 3 * * *`, `0 4 1 * *` UTC (`infra/modules/estimator/variables.tf L163–175`). The scout has no schedule: the nightly runs it as its last step and the console can run it on demand (`main.tf L927–933`).
- `scope-item-import` runs on a request connection and records itself through `recorded_alongside` on a connection of its own (`_register.py L117–162`).
- `repair_line_resolutions` is a deploy-time step of `make seed`, not a registered job (`Makefile` seed target; `backend/app/jobs/repair_line_resolutions.py`).
- Jobs answer SIGTERM so a dying Cloud SQL proxy closes the register row FAILED (`backend/app/jobs/_signals.py`).

### 2.5 Auth and roles (FACT)

- Identity is the lowercased e-mail; `@zennify.com` is enforced in code and by the `auth.app_user` CHECK (`backend/app/identity.py L147–153`, `schema.sql L802`). Modes: `oauth` (this application's Google sign-in and signed cookie, `backend/app/modules/auth.py`), `iap` (verified IAP JWT), `stub` (local only, `identity.py L129–143`).
- Roles seeded in `auth.app_role`: ADMIN, AUDITOR, CAPABILITY_MAPPING_REVIEWER, ESTIMATE_APPROVER, ESTIMATOR, GSIM_STEWARD, MARGIN_VIEWER ("Views cost/margin (v2)"), OFFERING_MAPPING_REVIEWER (seeded database query, Appendix A.2; `handoff/docs/01 §12.1`). Only ADMIN opens anything: `GOVERNED = ("ADMIN",)` and `require_roles` (`identity.py L220–240`); the other seven codes are recorded and open nothing (`PLAN.md L497`). Building, calculating and exporting an estimate needs no role at all (`backend/tests/conftest.py L67–76`, `test_estimates.py L17–22`).
- The workspace owner (`ESTIMATOR_OWNER_EMAIL`) is configuration, always ADMIN, and the only reader of everyone's estimates, through the Admin Console (`identity.py L54–63, L169–203`; `estimates.py L29–35, L136–146`).
- TRD-SEC-006 reserves cost and margin visibility to Margin Viewer and Administrator (`handoff/docs/04_ESTIMATOR_TRD.md L113`).

### 2.6 Audit and the insight journal (FACT)

- Every mutation writes `audit.audit_event(actor, action, entity, entity_id, detail)` with `detail.channel` ∈ {browser, connector, job} in the same transaction (`backend/app/events.py L26–34`; `schema.sql L804–808`). The ledger is append-only for the application role (`db/bootstrap/roles.sql L42–43`). `/api/audit` is ADMIN-gated and hides other people's estimate rows from non-owners (`backend/app/modules/audit_log.py L12–41`).
- Every estimate change also appends `insight.estimate_event` with a CHECK-constrained `event_type` vocabulary: ESTIMATE_CREATED, REVISION_CREATED, LINE_ADDED, LINE_TIER_CHANGED, LINE_QTY_CHANGED, LINE_OVERRIDDEN, LINE_REMOVED, SETTINGS_CHANGED, CALCULATED, SUBMITTED, APPROVED, ARCHIVED, OUTCOME_RECORDED, plus LINE_REFRESHED_FROM_LIBRARY added by migration 0018 (`schema.sql L849–862`; `db/migrations/0018_scope_item_edit.sql L54–70`). Adding an event type means a migration that rewrites the CHECK, as 0018 did.

### 2.7 The MCP server code and its "hours only" contract (FACT)

- Transport: JSON-RPC 2.0 over HTTP at `/mcp`, bearer tokens minted by the application's own OAuth server; every `tools/call` becomes an in-process HTTP request to the same app carrying a session for the token's owner and the `connector` channel header (`backend/app/mcp/server.py L81–106, L113–146`).
- The server instructions state: "Version 1 resolves HOURS ONLY. There is no rate card, no timeline and no revenue, cost or margin in this system. Do not infer money from it." (`server.py L55–56`); `serverInfo.description` ends "Hours only." (`L177–178`).
- Estimate tools: `list_estimates`, `get_estimate`, `create_estimate`, `get_revision` ("the resolved hours from the last calculation run"), `create_revision`, `set_revision_settings` ("the five deal settings that drive the complexity factors. All five are required together"), `add_line`, `update_line`, `remove_line`, `validate_revision`, `calculate_revision` ("Version 1 resolves HOURS ONLY — there is no rate card, no timeline, and no revenue, cost or margin anywhere in this system") (`backend/app/mcp/tools.py L235–304`). Exports and imports are deliberately not exposed (`L23–28`).
- Two contradictions inside v1 (FACT): the tool text says the settings "drive the complexity factors", but no code reads them for hours (§3.6); the tool requires all five settings while the API accepts any subset (`tools.py L267` vs `estimates.py L54–63`). The catalogue has 69 tools (`tools.py`, counted), while `docs/MCP_CONNECTOR.md L16` says 51.

### 2.8 ERD of the estimating tables (FACT, from `schema.sql` and migrations 0016, 0018, 0023)

```mermaid
erDiagram
  GSIM_SCOPE_ITEM ||--o{ ESTIMATE_LINE : "si_id (NULL for CUSTOM)"
  GSIM_PLATFORM ||--o{ GSIM_SCOPE_ITEM : platform_name
  GSIM_ROLE ||--o{ GSIM_SCOPE_ITEM : role_name
  AUTH_APP_USER ||--o{ ESTIMATE : owner_user_id
  AUTH_APP_USER ||--o{ AUTH_USER_ROLE : ""
  AUTH_APP_ROLE ||--o{ AUTH_USER_ROLE : "8 roles"
  CAPREF_CAPABILITY_RELEASE ||--o{ ESTIMATE_REVISION : capability_release_id
  CALCULATION_RULE_VERSION ||--o{ ESTIMATE_REVISION : rule_version
  CALCULATION_RULE_VERSION ||--o{ CALCULATION_RUN : rule_version
  RATE_CARD_VERSION ||--o{ RATE_CARD_RATE : "v2 (0 rows)"
  RATE_CARD_VERSION o|--o{ ESTIMATE_REVISION : "rate_card_version (NULL)"
  RATE_CARD_VERSION o|--o{ CALCULATION_RUN : "rate_card_version (NULL)"
  ESTIMATE ||--o{ ESTIMATE_REVISION : "revision_no unique per estimate"
  ESTIMATE_REVISION ||--o{ ESTIMATE_LINE : "line_no unique per revision"
  ESTIMATE_LINE ||--o{ ESTIMATE_LINE_CAPABILITY_ATTRIBUTION : frozen
  ESTIMATE_LINE ||--o{ ESTIMATE_LINE_OFFERING_ATTRIBUTION : frozen
  ESTIMATE_LINE ||--o| OFFERING_ESTIMATE_LINE_RESOLUTION : "one decision per line (0016, 0023)"
  ESTIMATE_REVISION ||--o{ CALCULATION_RUN : ""
  CALCULATION_RUN ||--|| CALCULATION_RESULT : ""
  CALCULATION_RUN ||--o{ ROLE_ALLOCATION : "v2 seam (0 rows)"
  CALCULATION_RUN ||--o{ PHASE_ALLOCATION : "v2 seam (0 rows)"
  ESTIMATE_REVISION ||--o{ EXPORT_JOB : ""
  CALCULATION_RUN o|--o{ EXPORT_JOB : run_id
  ESTIMATE_REVISION ||--o{ IMPORT_JOB : ""
  IMPORT_JOB ||--o{ IMPORT_ROW : ""
  ESTIMATE ||--o{ INSIGHT_ESTIMATE_EVENT : "no FK, append-only"
  ESTIMATE ||--o| INSIGHT_ESTIMATE_OUTCOME : reserved
  GSIM_SCOPE_ITEM ||--o{ GOVERN_SCOPE_ITEM_EDIT : "library edit, refresh counts"
  ESTIMATE {
    uuid estimate_id PK
    text estimate_name
    text client_name
    text owner_user_id
    text status "DRAFT|SUBMITTED|APPROVED|ARCHIVED"
    timestamptz created_at
    timestamptz updated_at
  }
  ESTIMATE_REVISION {
    uuid revision_id PK
    uuid estimate_id FK
    integer revision_no ">=1"
    text status "DRAFT|CALCULATED|SUBMITTED|APPROVED|SUPERSEDED|REJECTED"
    text overall_complexity "NOT NULL DEFAULT Medium; Low|Medium|High"
    text overall_size "NOT NULL DEFAULT Medium; Small|Medium|Large"
    text risk_level "NOT NULL DEFAULT Medium; reference only"
    boolean new_logo "NOT NULL DEFAULT false"
    text delivery_location "NOT NULL DEFAULT Onshore; Onshore|Nearshore|Offshore"
    integer capability_release_id FK
    text rule_version FK
    text rate_card_version FK "NULL in v1"
    text created_by
    timestamptz created_at
    timestamptz submitted_at "never written in v1"
    text approved_by "never written in v1"
    timestamptz approved_at "never written in v1"
  }
  ESTIMATE_LINE {
    uuid line_id PK
    uuid revision_id FK
    integer line_no
    text line_kind "GSIM|CUSTOM"
    text si_id FK "NULL for CUSTOM until published"
    text snap_platform "NOT NULL"
    text snap_group "NOT NULL"
    text snap_template_name "NOT NULL"
    text snap_description
    text snap_assumptions
    text snap_estimating_factor "NULL allowed (13 blanks)"
    text snap_role "NOT NULL"
    numeric_8_2 snap_level_1_hours
    numeric_8_2 snap_level_2_hours
    numeric_8_2 snap_level_3_hours
    text snap_scoping_guidance
    text snap_scoping_questions
    text snap_source_row_hash
    smallint selected_complexity "1..3 DEFAULT 2"
    numeric_10_2 quantity ">0 DEFAULT 1"
    text deal_assumptions
    numeric_10_2 adjusted_hours ">=0; needs adjustment_reason (CHECK)"
    text adjustment_reason
    numeric_10_2 resolved_hours "DERIVED by calculate(); NULL before a run"
    text story_name
  }
  CALCULATION_RUN {
    uuid run_id PK
    uuid revision_id FK
    text rule_version FK "v1-hours-only"
    text rate_card_version FK "NULL"
    text input_hash "sha256 of the validated input snapshot"
    text status "SUCCEEDED|FAILED|BLOCKED (v1 writes SUCCEEDED only)"
    jsonb warnings
    jsonb errors
    text run_by
    timestamptz run_at
  }
  CALCULATION_RESULT {
    uuid run_id PK_FK
    numeric_12_2 scope_hours
    jsonb hours_by_role "{gsim role: hours}"
    jsonb hours_by_platform
    integer total_weeks "v2, NULL"
    integer sprints "v2, NULL"
    jsonb phases "v2, NULL"
    numeric_12_2 allocated_hours "v2, NULL"
    numeric_14_2 revenue "v2, NULL"
    numeric_14_2 cost "v2, NULL"
    numeric_6_4 margin "v2, NULL"
  }
  ROLE_ALLOCATION {
    uuid run_id PK_FK
    text staffing_role PK
    text platform_scope PK
    integer week_no PK ">=1"
    numeric_8_2 hours
  }
  PHASE_ALLOCATION {
    uuid run_id PK_FK
    text phase_name PK
    smallint seq
    integer weeks
  }
  RATE_CARD_VERSION {
    text rate_card_version PK
    text description
    date effective_from
    date effective_to
    boolean is_active
  }
  RATE_CARD_RATE {
    text rate_card_version PK_FK
    text staffing_role PK "engine staffing vocabulary, distinct from gsim.role"
    numeric_10_2 bill_rate
    numeric_10_2 cost_rate
  }
  CALCULATION_RULE_VERSION {
    text rule_version PK "v0-prototype (inactive), v1-hours-only (active)"
    text description
    boolean is_active
  }
  OFFERING_ESTIMATE_LINE_RESOLUTION {
    uuid line_id PK_FK
    text method "OVERRIDE|OF_RECORD|DELIVERY_SERVICE|NOT_PRODUCTISED|ENABLING|NEW_ROW (+3 history values)"
    text offering_id
    text offering_name
    text sub_offering_id
    text capability_id
    text gap_cluster_id
    text service_type
    text_array also_serves
    text bucket "OFFERING|UNALLOCATED|NOT_PRODUCTISED|NONE"
    text override_reason
  }
  ESTIMATE_LINE_OFFERING_ATTRIBUTION {
    uuid line_id PK_FK
    integer release_id
    text offering_id PK
    text offering_name
    boolean is_primary
    text mapping_basis
  }
  ESTIMATE_LINE_CAPABILITY_ATTRIBUTION {
    uuid line_id PK_FK
    integer release_id
    text l1_key
    text sub_cap_id PK
    text l3_id PK
  }
```

Column sources: `estimate.estimate` `schema.sql L596–603`; `estimate_revision` `L604–621`; `estimate_line` `L623–646`; attribution `L648–657`; `calculation_run` `L659–668`; `calculation_result` `L669–676`; `role_allocation` `L677–681`; `phase_allocation` `L682–686`; `rate_card_*` `L582–594`; `calculation_rule_version` `L576–581`; `offering.estimate_line_resolution` `db/migrations/0016_offering_governance.sql L534–556` with the method list extended by `0023_the_stable_link.sql L17–22`. Integrity guards: lines, both attribution tables and the resolution row are writable only while the revision is DRAFT or CALCULATED; a SUPERSEDED revision row cannot change at all (`0022_integrity_guards.sql L21–90`). The override-without-reason rule is a CHECK (`line_override_needs_reason`, `schema.sql L642`) translated to `OVERRIDE_NEEDS_REASON` 422 (`backend/app/errors.py L22–23`).

## 3. Estimate line lifecycle trace (FACT unless marked)

Every step below is the code path at the commit in the front matter. The acceptance suite exercises it end to end: `e2e/tests/acceptance.spec.ts L323–354` creates an estimate, adds SI-DC-037 × 3, saves, calculates and asserts 48 scope hours under `v1-hours-only`.

### 3.1 Creating an estimate and revision 1

`POST /api/estimates` (`backend/app/modules/estimates.py L406–437`) inserts `estimate.estimate` with the signed-in user as owner (`L417–423`) and, in the same transaction, `estimate.estimate_revision` revision 1 with `capability_release_id = current_release_id(db)` and `rule_version = _active_rule(db)` (`L424–430`; `_active_rule` reads the one `is_active` row of `calculation_rule_version`, `L171–174`). The five settings take the schema defaults (Medium, Medium, Medium, false, Onshore; `schema.sql L609–613`). Events ESTIMATE_CREATED and REVISION_CREATED and audit CREATE_ESTIMATE are written (`L431–436`). The interface does not call this until the first Save: an estimate with no saved lines is not listed (`estimates.py L469–484`; `Workspace.tsx L750–760`).

### 3.2 Adding a line: the frozen snapshot, attribution and `line_kind`

- **GSIM line.** `POST /api/revisions/{id}/lines` (`estimates.py L787–829`) requires an editable revision (DRAFT or CALCULATED, `L36`, `_revision_for L149–168`, row-locked `FOR UPDATE`). The line is inserted by `INSERT … SELECT` from `gsim.scope_item` where `si_id` matches and `lifecycle_status = 'PUBLISHED'` (`L800–820`): the 13 source fields are copied into `snap_platform, snap_group, snap_template_name, snap_description, snap_assumptions, snap_estimating_factor, snap_role, snap_level_1/2/3_hours, snap_scoping_guidance, snap_scoping_questions`, and the row's `source_row_hash` into `snap_source_row_hash`; `line_kind = 'GSIM'`; `selected_complexity` defaults 2 and `quantity` 1 from the request model (`L66–72`). A retired item is refused SCOPE_ITEM_NOT_FOUND (`L821–822`). `_freeze_attribution` then copies the capability attribution from `mapping.v_scope_item_capability` for the current release and the offering attribution from `offering.v_rail` (`L201–225`), and `_resolve` writes the line's one offering decision (`L228–235`, §3.12). Events LINE_ADDED and audit ADD_LINE follow (`L825–828`).
- **Custom line.** `POST /api/revisions/{id}/lines/custom` (`L832–888`): hours must be monotonic L1 ≤ L2 ≤ L3 (`L836–839`), the role must be one of the six `gsim.role` names (`L843–845`, UNKNOWN_ROLE) and the platform one of the ten `gsim.platform` names (`L849–851`, UNKNOWN_PLATFORM). `line_kind = 'CUSTOM'`, `si_id NULL`, no `snap_source_row_hash`; the resolution is NEW_ROW (`L883`).
- **`line_kind` meaning.** `GSIM` = a library item with `si_id` (CHECK `line_gsim_needs_si`, `schema.sql L643`); `CUSTOM` = typed by the builder; a published candidate later links `si_id` onto its originating custom line without touching the snapshot (`db/migrations/0004 L157`, `0013 L102–104`).
- **Import path.** A Scope Definition Worksheet row that matches a published item inserts a GSIM line the same way, with `adjusted_hours` set to the worksheet's Total Hours and a provenance reason only when the parser detected an override (`backend/app/modules/imports.py L293–316`); an unmatched row becomes a custom line whose per-unit base is total ÷ quantity (`L320–335`).

### 3.3 Updating a line

`PATCH /api/lines/{line_id}` (`estimates.py L891–972`): `selected_complexity` (1–3) and `quantity` (> 0) record LINE_TIER_CHANGED and LINE_QTY_CHANGED events (`L910–916`); `deal_assumptions` and `story_name` are plain updates (`L917–920`); `clear_override` nulls both override columns (`L921–926`); a new `adjusted_hours` needs a non-blank `adjustment_reason` in the same request (`L927–937`, OVERRIDE_NEEDS_REASON 422, also enforced by the database CHECK); sending `clear_override` together with `adjusted_hours` is refused OVERRIDE_AMBIGUOUS (`L904–907`). The offering decision can be overridden per line with a reason or cleared (`L945–957`). The snapshot columns are never written here.

### 3.4 How `resolved_hours` is computed

The rule is one SQL function, `estimate.line_resolved_hours(line)`: `adjusted_hours` if not null, else `CASE selected_complexity WHEN 1 THEN snap_level_1_hours WHEN 2 THEN snap_level_2_hours ELSE snap_level_3_hours END * quantity` (`schema.sql L715–718`). There is no rounding in the rule. The estimating factor is not consulted: a `Fixed Estimate` row resolves as quantity × hours like any other, and quantity > 1 on such a row raises the warning FIXED_WITH_QUANTITY (`backend/app/factor.py L45–55`, `calculation.py L37–45`); a blank factor raises BLANK_ESTIMATING_FACTOR (`calculation.py L30–31`). The interface previews the same rule client-side in `hoursNow` (`frontend/src/screens/Workspace.tsx L878–885`).

**Persistence and precision (FACT, with one INFERENCE).** `resolved_hours` is a `numeric(10,2)` column marked "[DERIVED] by calculate()" (`schema.sql L639`); it is written only by `calculate_revision` (`UPDATE estimate.estimate_line l SET resolved_hours = estimate.line_resolved_hours(l)`, `calculation.py L66–69`) and is NULL before the first run and after a new revision is created (`test_calculation.py L151–156` shows `current_hours` carried but no run). Since tier hours are `numeric(8,2)` and quantity `numeric(10,2)`, the product can carry four decimals and the stored column keeps two: `1.5 × 0.25 = 0.3750` stores as `0.38` (Appendix A.2). INFERENCE: the stored `scope_hours` can differ from the sum of `current_hours` by rounding on such lines; staleness is by hash, not by value, so this is not flagged.

### 3.5 `current_hours` versus `resolved_hours`, and the library refresh

- `current_hours` is computed on every read as `estimate.line_resolved_hours(l)` and placed beside the stored `resolved_hours` ("what the last run wrote") (`estimates.py L238–250`). The export prints `current_hours` (`exports.py L137–139, L378–380`); the Results screen prints `current_hours ?? resolved_hours` (`Results.tsx L169`). `test_calculation.py L87–96` shows them diverging after a tier change (120 vs 48).
- **Library refresh.** An Administrator's edit of a published item (`PUT /api/admin/scope-items/{si_id}`, `backend/app/modules/scope_item_admin.py L512–660`) rewrites, for every GSIM line of that item in a DRAFT or CALCULATED revision, the thirteen `snap_*` fields and `snap_source_row_hash`, leaving tier, quantity, override, reason, deal assumptions and story name as the builder set them (`L594–623`), and records one LINE_REFRESHED_FROM_LIBRARY event per line plus a `govern.scope_item_edit` row with before/after and counts (`L625–651`; `db/migrations/0018 L36–49`). Frozen revisions are counted, not touched. `lines_refreshed_from_library` on the revision payload is the number of lines with such an event (`estimates.py L283–298, L364`); the screen shows "N lines updated from the library" (`Workspace.tsx L525–528`). Because `snap_level_*_hours` are in the input hash, a refresh that changes hours stales the run (§3.11).

### 3.6 Revision settings

Stored on `estimate_revision` as `overall_complexity`, `overall_size`, `risk_level`, `new_logo`, `delivery_location`, all `NOT NULL` with defaults and CHECK lists (`schema.sql L609–613`). Updated by `PUT /api/revisions/{id}/settings` with any subset (`estimates.py L54–63, L764–782`), recording SETTINGS_CHANGED and UPDATE_SETTINGS. The interface collects them in the "Project settings" modal on the way to Calculate, with the risk row labelled "RISK LEVEL (REFERENCE ONLY)" and the text "Risk is captured for reference and does not affect the calculation" (`Workspace.tsx L1285–1291, L1329–1331`), then calls PUT settings followed by POST calculate (`L765–768`). **No v1 code reads any of the five settings to compute hours**: `line_resolved_hours` takes only line columns, `calculate_revision` aggregates `resolved_hours` (`calculation.py L79–96`), and a repository-wide search for the settings columns finds them only in the snapshot hash (`snapshot.py L23, L42`), the export's Summary rows (`exports.py L307–312`), the training view (`0014 L53`) and the list/payload reads. The MCP text "drive the complexity factors" (`tools.py L259`) is therefore not implemented; it describes the prototype's engine, which did read complexity, size, newLogo and location (`prototype_engine_v0_verbatim.js L23, L41–43, L95–99, L132`).

### 3.7 Removing a line

`DELETE /api/lines/{line_id}` deletes the row; the attribution and resolution rows cascade (`estimates.py L975–988`; `schema.sql L649, L654`; `0016 L535`). LINE_REMOVED and REMOVE_LINE are recorded.

### 3.8 Creating a new revision (copy and supersede)

`POST /api/estimates/{id}/revisions` (`estimates.py L655–755`) locks the estimate and the latest revision (`L667–671`), inserts revision N+1 copying the five settings and taking the current release and active rule (`L672–682`), copies every line **from its snapshot columns, never from gsim** with the same tier, quantity, override, reason and story (`L684–705`), copies both attribution tables and the offering resolution (`L706–738`), re-resolves the new revision against the mapping of record keeping overrides and refreshes both attributions (`L742–744`), marks the previous revision SUPERSEDED (`L745–749`) and returns the payload with `latest_run = None` (`test_calculation.py L151–156`). A superseded revision is refused REVISION_IMMUTABLE by the API (`L162–167`) and `revision_is_frozen` by the database (`0022 L21–90`).

### 3.9 Submission and approval

The columns `submitted_at`, `approved_by`, `approved_at` and the statuses SUBMITTED, APPROVED, REJECTED exist (`schema.sql L607, L617`) and v1 never writes them: there are no submit, approve or reject endpoints and the test asserts their absence (`estimates.py L991–997`; `backend/tests/test_estimates.py L101–108`; `Results.tsx L231–234`). `estimate.status` moves DRAFT → ARCHIVED only (`estimates.py L550–564`); `estimate_revision.status` moves DRAFT → CALCULATED → SUPERSEDED.

### 3.10 The calculation run

`POST /api/revisions/{id}/calculate` (`calculation.py L59–108`), editable revisions only:

1. `lines = line_rows(db, revision_id)` reads the 14 hash fields per line in `line_no` order (`snapshot.py L26–35`).
2. `warnings = _warnings_for(lines)`: BLANK_ESTIMATING_FACTOR, CUSTOM_LINE, OVERRIDE_PRESENT (with `has_reason`), FIXED_WITH_QUANTITY (`calculation.py L26–46`).
3. `snapshot_hash = input_hash(input_snapshot(rev, lines))`: SHA-256 of the canonical JSON of `{rule_version, capability_release_id, settings{5}, lines[{line_no, line_kind, si_id, snap_platform, snap_group, snap_template_name, snap_role, snap_estimating_factor, snap_level_1/2/3_hours, selected_complexity, quantity, adjusted_hours}]}` with sorted keys and `default=str` (`snapshot.py L17–52`). `line_id`, `adjustment_reason`, `deal_assumptions`, `story_name`, the attribution and the offering resolution are **not** in the hash.
4. `UPDATE estimate_line SET resolved_hours = line_resolved_hours(l)` for the revision (`L66–69`).
5. Insert `calculation_run(rule_version = rev.rule_version, rate_card_version = NULL, input_hash, status 'SUCCEEDED', warnings jsonb, run_by)` (`L70–76`). v1 never writes FAILED or BLOCKED.
6. Insert `calculation_result(scope_hours = Σ resolved_hours, hours_by_role = jsonb by snap_role, hours_by_platform = jsonb by snap_platform)`; the v2 columns stay NULL (`L79–96`).
7. Revision status DRAFT → CALCULATED (`L97–98`); CALCULATED stays CALCULATED on later runs. Event CALCULATED and audit CALCULATE carry run id and hash (`L99–102`).

`POST /validate` returns the same warnings and an always-empty `blocking` list: "v1 has no confirmed calculation rule that requires a missing value, so nothing blocks" (`L49–56`, TRD-CAL-004). `hours_by_offering` is not stored in `calculation_result`; it is computed on read (§3.12).

### 3.11 `describes_current_lines` and `calculation_stale`

On every revision read, `_revision_payload` recomputes the hash over the lines as they stand and selects the run whose `input_hash` equals it, else the latest by `run_at` (`estimates.py L331–352`); `describes_current_lines = (run.input_hash = current_hash)` and `calculation_stale = run exists AND NOT describes_current_lines` (`L344, L353`). `list_estimates` asks the same question per row (`L489–500`). The export cites a run only when a SUCCEEDED run's hash matches, otherwise prints working figures from the saved lines and says so (`exports.py L361–377, L413–414`). Consequences shown by tests: a settings change stales the run (`test_calculation.py L113–119`); undoing a change un-stales it without recalculating (`L122–132`); two runs in one transaction are disambiguated by hash, not time (`L135–148`). There is no stored staleness flag and no database trigger; staleness is a pure function of the stored lines, settings and runs.

### 3.12 Offering resolution on lines

One decision per line in `offering.estimate_line_resolution`, precedence `OVERRIDE > OF_RECORD > DELIVERY_SERVICE > NOT_PRODUCTISED > ENABLING > NEW_ROW` (`backend/app/offering_link/resolver.py L1–28, L105–125`): OF_RECORD takes the item's APPROVED `offering.scope_item_mapping` row with status PRODUCTISED (offering, capability, data product); DELIVERY_SERVICE carries a service type and no offering; NOT_PRODUCTISED carries the gap cluster; ENABLING no offering; NEW_ROW for custom lines or items without an approved decision. `bucket` is OFFERING when an offering id is present, NOT_PRODUCTISED for gaps, else NONE (`L86–92`). `also_serves` lists the item's other DELIVERS offerings and never adds hours (`L70–79`). An editable revision follows the record: approvals, replacements and the deploy-time repair re-resolve its lines (`L168–186, L248–281, L349–372`); a superseded revision's rows never move, and where it stores no answer the current one is printed marked `from_current_record` (`L302–319`). `hours_by_offering` groups `current_hours` by offering id for OF_RECORD/OVERRIDE (and the three history methods), then ENABLING, DELIVERY_SERVICES, NOT_PRODUCTISED, NOT_RESOLVED buckets so the table sums to the scope total (`estimates.py L367–401`; `resolver.py L322–346`). The invariant that editable lines equal the rails is the view `offering.v_line_sync_violations` (`0023 L27–72`).

## 4. Legacy staffing check (D19, M-31)

**Question.** Does v1 code or its export already contain staffing, timeline, role picklist or rate logic, in particular a Data 360 deal staffed at 510 h with Principal, PM, Data Architect and Offshore Developer rows and no UAT phase?

**Answer: no in v1; a different staffing engine exists only in the archived prototype (FACT).**

- **Search performed.** Case-insensitive search for `staff`, `timeline`, `sprint`, `rate card`, `rate_card`, `Principal`, `Project Manager`, `Offshore`, `phase`, `weeks`, `UAT`, `hypercare`, `go live` over `backend/app` and `frontend/src`; search for the same words and the prototype phase names in `handoff/reference/*`; the seeded database queried for rate-card rows and the rule-version table (Appendix A.2, A.6).
- **What exists in v1.** (a) The Results screen renders a reserved strip of eight phase names, `["Pre-Kickoff","Discovery","Sprint 0","Build","UAT","Training","Go Live","Post Go-Live"]`, each showing "— wks" (`Results.tsx L7–9, L183–191`); a "Role summary" table whose Active weeks, Rate and Revenue cells read "version 2" (`L193–213`); and two disabled panels ("The allocation grid arrives with the timeline engine", "Available in version 2 … no rates, timeline, revenue, cost or margin") (`L215–225`). (b) The export has a Phases sheet containing only the title (`exports.py L345–351`) and a Summary with Total hours, Lines, Revision, Exported, the five settings with "Risk level (reference only)", hours by role, by platform and by productised offering (`L292–328`). (c) The schema's `rate_card_version` and `rate_card_rate` tables and the `role_allocation` and `phase_allocation` tables exist with zero rows (Appendix A.2). (d) The only role picklist is `gsim.role`'s six names, served by `/api/reference/vocabulary` and enforced on custom lines (`reference.py L30–44`; `estimates.py L843–845`). (e) `calculation_rule_version` holds `v0-prototype` ("Prototype runEngine/lineHours documented verbatim; reference only", inactive) beside `v1-hours-only` (`seed/load_backend.py L181`).
- **What exists in the prototype.** `handoff/reference/prototype_engine_v0_verbatim.js L22–151` is a full staffing engine: lane = platform × normalised role; sprints = `maxHours ≤ 320 ? ceil(fte/2) : round(fte/4)`, +1 sprint and 2 build weeks when sprints > 6 (hardening) (`L33–38`); phases Pre-Kickoff, Discovery, Sprint 0, Build, UAT, Training, Go Live, Post Go-Live (`L39–44`); developers and consultants snapped to 10/20/40 with overflow records (`L55–72`), tails continuing at the final build rate to the end (`L86`); BA at 25% of the peak weekly build (`L93`); Principal 10 h/wk if High or Large, 5 if Medium (`L95–96`); TD 5 Medium / 10 High (`L98–99`); PM 40 h in week 1 then 20 h/wk (`L101`); Data Architect assessment 10 h in the pre-kickoff week then 20 h/wk from build start (`L103–111`); SA per platform except MuleSoft, Change Management and Data Migration-with-DA (`L113–120`); MuleSoft DA at 25% of peak MuleSoft weekly (`L122–127`); Change Management 20 h/wk from build start (`L130`); Offshore QA when complexity Medium/High or size Medium/Large (`L132–135`); every active record drops to 5 h/wk after Go Live (`L137`); sample rates and margin (`L2–8, L139–150`). Its rates are labelled "SAMPLE" and were deliberately not seeded (`handoff/docs/01 §10.3`; `FACTS_REGISTER.json decisions_applied.engine_rates_financials`). Its two recorded defects, DEF-01 (Architect and Solution Architect priced as Consultant by `normRole`) and DEF-02 (lineHours ignores the Estimating Factor), are not reproduced in v1 (TRD-CAL-006).
- **Numeric check.** The prototype engine run on the Data 360 lines (Data Cloud, Consultant, 140 h; Low; new logo; Onshore) gives 860 h over 14 weeks with size Small and 1,020 h with size Medium, and both include a 2-week UAT phase (Appendix A.5). Neither matches 510 h, and neither omits UAT.
- **Conclusion.** The "current app" that staffed Data 360 at 510 h without UAT is **UNKNOWN** and is not this repository's code, its export, or the archived prototype as checked in. The names in spec §17 ("Principal Consultant, Project Manager, Consultant, Data Architect, Developer, Offshore Developer") are the prototype's rate keys (`prototype_engine_v0_verbatim.js L2–8`), which suggests (INFERENCE) the claim refers to the prototype HTML as Sam ran it, perhaps with different inputs, or to a tool outside this repository. The export Sam attached to the chat is a v1 export: the tester's importer looks for the v1 column headers `Platform`, `Role`, `Resolved Hours`, `Adjusted Hours`, `Library Hours`, `Quantity` and the v1 Summary labels (`Estimate_Scenario_Tester.html L655–680`; `exports.py L63–86, L307–312`), and its EXAMPLE is "Revision 1 export, 17 scope lines" (`L244–246`).

## 5. The v2 sources: contents, relationships and rule lineage

### 5.1 What each source contains (FACT)

| Id | File | Contents | Relationship |
|---|---|---|---|
| S1 | `estimating-rules-spec.md` (441 lines) | §0 package; §1 glossary; §2 inputs (scope lines from Platform, Role, Resolved Hours; five deal settings with the v1 export labels); §3 rounding primitives and Band; §4 scope classification; §5 lanes; §6 size, tier, contingency; §7 builder ladder; §8 phases, week numbering, header groups; §9 build lane staffing; §10 ratio roles; §11 Data Architect assessment; §12 fixed roles; §13 matrix assembly and cost; §14 output contract; §15 warnings; §16 configuration storage, versioning and validation; §17 role catalogue; §18 open decisions D1–D11; §19 testing and sanity values | Primary; S2 is the tie-breaker where ambiguous (§0 instruction 1) |
| S2 | `estimating-engine.reference.js` (220 lines) | `estimate(input, config)`: EPS 1e-9, `roundHalfUp`, `ceilSafe`, `floorSafe`, `band`, `tierOf`; blocks mapped to §4–§13 in §5.2 below | Produces S4; mirrored by S7's `compute()` |
| S3 | `estimating-config.default.json` (90 lines) | `configVersion 2026-10-16`; `time`, `rounding`, `builderLadder[3]`, `phases` (15 keys), `buildRoles.postBuildPct`, `ratioRoles` (7), `fixedRoles` (4), `scopedRoles` (1), `size` (2), `contingencyPct` (3), `scopeRoleLabels` (4), `platformLabels.mulesoft`, `locationMap` (3 × 2), `staffedRoleNames` (8), `rateCard {}` | Every tunable; §6 maps it to the workbook and the engine |
| S4 | `estimating-golden-tests.json` | `generatedWith: estimating-engine.reference.js`, `configVersion`, a note on the shallow merge, 10 cases each with `input {deal, scopeLines}`, `configOverrides`, `expected {derived, phases, lanes, rows, totals, warningCodes}` | Acceptance bar; tabulated in §7.1 |
| S5 | `run-golden-tests.reference.js` (25 lines) | Merges overrides per top-level key with `Object.assign`, compares six derived keys, row count, per-row role/platformLabel/headcount/totalHours/weeklyHours, totalHours, totalCostWithContingency, and the ordered warning-code list | Template; its limits are M-09, M-10 |
| S6 | `Estimating_Rule_Model.xlsx` | Sheets README, Summary, Parameters, Inputs, Scope, Calc, Matrix; **79 defined names** (Appendix A.7, not 64); Parameters P1–P40 at `D5:D44`, builder ladder `A48:C50`, location map `A55:C57`; Inputs validations `B4:B7` and platform list `B11:B16`, rate card `A21:B33`; Scope `A5:A504` list = `In_Platforms`, `E5:E504` list = the four role labels, hours in `F`; Calc block 1 `A6:C17`, block 2 `A21:E28` with `B30` total weeks and `B31` sprints, block 3 lanes `A37:P48` (12 lanes = 6 platforms × 2 roles), block 4 role drivers `A53:O90` (38 rows, two segments each); Matrix headers `D3:BC5` (phase, sprint, week 1–52), rows 6–43, totals 44–45, contingency `BD47:BF49`, `BD` total hours, `BE` rate lookup, `BF` cost; conditional formats Summary `C27:C30`, Calc `B11`, Calc `N37:N49`, Matrix phase colours `D3:BC5`, greying `D3:BC45` where `D$5>Total_Weeks`, cell highlight `D6:BC43`, row greying `A6:C43` where `$BD6=0` | Cross-check only; stale relative to S1/S2 (M-01…M-08) |
| S7 | `Estimate_Scenario_Tester.html` (692 lines) | `PARAM_DEFS` (`L184–234`), `DEFAULT_PARAMS/LADDER/LABELS/LOCMAP` (`L235–240`), `RATE_ROLES` (13) and `ROLE_ORDER` (5) (`L241–242`), `compute()` (`L264–379`), sidebar (`L396–503`), main renderer with KPIs, timeline bar, matrix, lanes, checks, scenarios (`L506–623`), baseline and scenario store in `localStorage` (`L249–252, L625–633`), copy-as-TSV (`L636–643`), xlsx import (`L647–686`) | UX reference; `compute()` parity in §7.2 |
| S8 | `attachment.txt` (584 lines) | The Sam chat: initial read, P1-capped model, workbook builds, BandMin 5, top-10 inflation parameters, thirteen bugs, Sam's change list, the ladder, the tester, the handoff pack | Rationale; lineage in §5.4 |
| S9 | Roles.docx, Timeline.docx | **Not provided.** The chat shows them as attachments of 54 and 29 lines (`attachment.txt L3–10`) without content | History; reconstructed only through S8's quotations and the prototype engine (§4) |
| S10 | Meeting notes 16 October 2026 | **Not provided.** The scope decisions are taken from the task brief §0 | Scope |

### 5.2 Rule list extracted from S1, with the engine line for each (FACT)

| Rule | Statement | Spec | Engine (S2) |
|---|---|---|---|
| R-001 | Inputs: one scope line per estimate line with platform (trimmed, case-sensitive), role (trimmed), hours ≥ 0 from Resolved Hours; hours summed by platform and role before any rule; line detail never affects the calculation | §2.1 | L35 |
| R-002 | Deal settings: complexity, sizeOverride (null = derive), risk, newLogo, location | §2.2 | L34, L64–69, L120 |
| R-003 | `roundHalfUp(x) = floor(x + 0.5 + 1e-9)`; `ceilSafe(x) = ceil(x − 1e-9)`; `floorSafe(x) = floor(x + 1e-9)`; never banker's rounding | §3.1 | L12–19 (engine uses `Math.round(x + EPS)`, equal to the spec for positive x) |
| R-004 | `Band(x) = min(max, max(min, roundHalfUp(x/step) × step))`; call only for x > 0 | §3.2 | L22–24 |
| R-005 | Classification by exact role label: Developer, Consultant → build; Change Management Consultant → CM pool; Data Architect → DA pool; anything else → excluded with UNMAPPED_ROLE | §4 | L39–41 |
| R-006 | Build lines with a blank platform excluded with BLANK_PLATFORM | §4 | L42–43 |
| R-007 | Platforms = distinct build-line platforms in order of first appearance; one Developer and one Consultant lane per platform, kept only if hours > 0 | §5 | L48–56 |
| R-008 | `totalBuildHours`, `largestLaneHours`, `changeMgmtHours`, `dataArchitectHours` | §5 | L57–60 |
| R-009 | derivedSize: Small if build < 400, Medium if ≤ 1200, else Large; size = override ?? derived; SIZE_OVERRIDE_MISMATCH if they differ | §6 | L63–65 |
| R-010 | tier: Low/Small 1, Medium 2, High/Large 3; roleTier = max(complexity tier, size tier) | §6 | L26, L66–68 |
| R-011 | contingencyPct = contingencyPct[risk] | §6 | L69 (`?? 0` for an unknown risk, not in the spec) |
| R-012 | Ladder: rung = first with maxSprints null or largest ≤ builders × 80 × maxSprints, else the last; builders = rung.builders; sprints = max(rung.minSprints, ceilSafe(largest ÷ (builders × 80))); buildWeeks = sprints × 2; builders = sprints = 0 when largest = 0 | §7 | L72–83 |
| R-013 | Pre-Kick Off = 2 if newLogo and High, else 1 | §8.1 | L89 |
| R-014 | Discovery = max(2, floorSafe(sprints ÷ 2)) | §8.1 | L87 |
| R-015 | Sprint 0 = 1 if sprints ≤ 6 else 2 | §8.1 | L91 |
| R-016 | UAT = discovery + 1 if High | §8.1 | L93 |
| R-017 | Training & Prep = 1 if sprints ≤ 3; 3 if sprints > 8; else 2 | §8.1 | L94 |
| R-018 | Go Live = 1; Post Go-Live = 2; no hardening phase | §8.1 | L95–96 |
| R-019 | Weeks numbered from 1, contiguous; a 0-week phase has endWeek = startWeek − 1 | §8.2 | L98–103 |
| R-020 | Header groups: one per non-empty phase; Build split into Sprint 1…n of sprintLengthWeeks each | §8.3 | L108–117 |
| R-021 | Lane resource from locationMap[location].developerLane / consultantLane; unknown location is an error | §9.1 | L120–125 (throws, M-12) |
| R-022 | fullTimeCount = floorSafe(scoped ÷ (40 × BW)); remainder; partialHrsPerWeek = Band(remainder ÷ BW) if remainder > 0; partialWeeks = min(BW, max(1, roundHalfUp(remainder ÷ partial))) | §9.2 | L126–130 |
| R-023 | Post-build: full-time persons Band(40 × postBuildPct); partial Band(partial × postBuildPct) only if partialWeeks ≥ BW − 2 + 1; both 0 if postBuildPct = 0 | §9.2 | L131–134 |
| R-024 | allocated = fullTime × 40 × BW + partial × partialWeeks; variance = allocated − scoped; LANE_SHORTFALL if < 0 | §9.2 | L135–137 |
| R-025 | Rows: full-time row (headcount n, build 40n, post-build n × tail) and partial row (label "platform (additional)" if a full-time row exists; segment buildStart…buildStart + partialWeeks − 1; post-build tail from buildEnd + 1) | §9.3 | L139–142 |
| R-026 | Ratio role: weekly = Band(pct × base ÷ span), only if base > 0, pct > 0, span ≥ 1; RATIO_CAPPED if raw > max | §10 | L147–154 |
| R-027 | PM and BA: base totalBuildHours, span week 1 → end | §10 | L155–156 |
| R-028 | SA per platform ≠ MuleSoft with platform build hours ≥ 80, base = platform hours, span 1 → end | §10 | L157–160 |
| R-029 | Offshore QA if roleTier ≥ 2, base totalBuildHours, span first build week → end | §10 | L161 |
| R-030 | Data Architect (MuleSoft) if a MuleSoft Developer lane exists, base = that lane's hours, span first build week → end | §10 | L162–163 |
| R-031 | Change Management: base changeMgmtHours, pct changeManagementPct (1.0), span 1 → end | §10 | L164 |
| R-032 | DA assessment: weeks = ceilSafe(hours ÷ 20) from discovery start, truncated at totalWeeks with SCOPED_TRUNCATED; label "Migration Assessment"; rate 20 | §11 | L167–173 |
| R-033 | Fixed roles: Principal 5 / 5 / 10 and TD 0 / 5 / 10 by tier, weeks 1 → end, not banded; a 0 rate is not staffed | §12 | L176–180 |
| R-034 | weeklyHours[w] = sum of covering segments; totalHours; rows with 0 total dropped | §13.1–2 | L185–191, L199 |
| R-035 | Row order: Principal, TD, PM, BA, SA(s), build rows (lane order, full-time before partial), QA, DA MuleSoft, DA assessment, CM; ties by insertion index | §13.3 | L198–201 |
| R-036 | billRate = rateCard[role] by exact staffed role name; missing → 0 and MISSING_RATE; row.cost = total × rate | §13.4 | L183–196 |
| R-037 | Totals: hoursByWeek, costByWeek, totalHours, totalCost, contingency = totalCost × pct, totalCostWithContingency, staffedToBuildRatio = totalHours ÷ totalBuildHours (0 if no build) | §13.5 | L203–214 |
| R-038 | Output contract: configVersion, derived (14 keys), phases, headerGroups, lanes, rows (with ruleType), totals, warnings | §14 | L208–216 |
| R-039 | Warnings never stop the calculation; seven codes | §15 | throughout |
| R-040 | Config stored as a versioned record; each revision stores the configVersion it was calculated with; never edit a published config in place; inputs stored with the config version; optional per-estimate config diff | §16.1 | not in the engine (storage concern) |
| R-041 | Validation rules per key (§16.2 table): hoursPerFteWeek > 0; sprintLengthWeeks integer ≥ 1; step > 0; min > 0 and ≤ max; max ≤ hoursPerFteWeek; ladder builders consecutive 1,2,3…, minSprints ≥ 0, maxSprints ≥ max(minSprints, 1), only and exactly the last rung null; phases integers ≥ 0 with trainingSmallMaxSprints ≤ trainingLargeMinSprints; postBuildPct 0–1; ratio pcts ≥ 0; SA min hours ≥ 0; fixed ≥ 0; DA rate > 0; smallBelow ≤ mediumUpTo; contingency 0–1; role labels non-empty and distinct; mulesoft label non-empty; every location has both lanes; staffed names exist in the role list and rate card; rates ≥ 0 | §16.2 | not in the engine |
| R-042 | Staffed role catalogue: 11 rule-type assignments (§17 table) | §17 | config `staffedRoleNames`, `locationMap` |
| R-043 | Open decisions D1–D11: build the current behaviour, do not extend | §18 | — |
| R-044 | Golden tests compared with tolerance 1e-6; rows by role, platformLabel, headcount, totalHours, weeklyHours in output order; regenerate expected values with the engine, never hand-edit | §19 | S5 |

**Engine behaviour the spec does not state (FACT, from S2).** Warning emission order is fixed by code position: UNMAPPED_ROLE, BLANK_PLATFORM (L41–43), SIZE_OVERRIDE_MISMATCH (L65), LANE_SHORTFALL per lane in lane order (L137), RATIO_CAPPED per ratio role in call order PM, BA, SA(s), QA, DA MuleSoft, CM (L152), SCOPED_TRUNCATED (L171), MISSING_RATE last (L196); S5 compares this order exactly. The remainder test is `> EPS` (L129), the partial-row tail test `partialWeeks >= buildWeeks − sprintLengthWeeks + 1` (L133). Rows are sorted by `ORDER.indexOf(roleKey)` then insertion index (L199–201), so two rows of one role key keep creation order. `contingencyPct[risk] ?? 0` silently treats an unknown risk as 0 (L69). `Number(l.hours) || 0` turns a non-numeric hours value into 0 without a warning (L35). The ratio helper returns nothing for base 0 but still emits RATIO_CAPPED before pushing the row (L151–153). A lane whose platform equals the MuleSoft label still gets an SA row of 0 only when excluded by the `p !== mulesoft` test (L159); it never gets one.

### 5.3 S3 config: every key, default and validation (FACT)

See §6 for the full key list with values; the validation column is R-041. Keys with no workbook parameter: `ratioRoles.changeManagementPct` (1.0), `fixedRoles.technicalDirectorLowHrsPerWeek` (0), `staffedRoleNames.*` (8 names), `rateCard` (empty object), `configVersion`. Keys flagged as placeholders by S1 §16.2: `postBuildPct`, `solutionArchitectMinPlatformHours`, `size.*`, `contingencyPct.*`; the workbook additionally marks them "Placeholder" in `Parameters!E10, E14, E21–E25`.

### 5.4 Rule lineage (§5 of the brief), confirmed or corrected from S8 and the prototype engine (FACT where cited)

The archived documents themselves (S9) were not provided, so "archived" below is what S8 quotes and what the prototype engine implements. Where the two disagree with the brief's table, the correction is stated.

| Area | Archived | Current | Why it changed (S8 citation) | Verdict |
|---|---|---|---|---|
| Sprints | Largest lane ÷ 40 = FTE weeks; ≤ 320 h: ÷2 round up; > 320 h: ÷4 round nearest (`attachment.txt L22–30`; prototype L34–36) | Ladder {1,0,4}, {2,3,6}, {3,6,null} | The 320-hour cliff (L16–30); a 12-week cap P1 tried (L108, L123–125) and removed at Sam's request (L384–386, L400); "4 sprints max for one builder, minimum 3 with more than one" (L430) → ladder with MaxBuilders (L432–467) → Sam: 2 builders max before a 6-sprint third (L469); rungs fixed (L474–480) | Confirmed |
| Hardening | +1 sprint and +2 weeks when sprints > 6 (prototype L38); "+2 if sprints ≥ 6" in the P1 model (L134) | Removed (`spec §8.1`) | Jump at the cap boundary, bug 3 (L326–331); removed at Sam's request (L384, L398) | Confirmed |
| Discovery, Sprint 0, UAT, Training, Go Live, Post Go-Live | As in prototype L39–44 | Unchanged; "complex" = High | Ambiguity removal (L52–56, L199) | Confirmed |
| Build staffing | Snap to 10/20/40 nearest, overflow records (prototype L9, L55–72) → even split, each person rounded up (L146–148) | Full-time first, one partial at Band(rem ÷ BW) for round(rem ÷ rate) weeks | Even split over-staffed 492 h to 720 h, bug 1 (L314–319); Sam wanted "closer to 492 not 600" (L384); result 490 (L396) | Confirmed |
| Post-build | Active records continue at the final build rate to the end (prototype L86), then 5 h/wk after Go Live (L137) | Band(allocation × 50%), partial only if staffed in the final sprint | 280 h per developer (L39–46); TailPct introduced (L80, L148); the final-sprint condition added to fix a rounding artefact (L401–404) | Confirmed, with the prototype's post-Go-Live 5 h rule as an additional archived element not in the brief's table |
| BA / PM / SA | BA and SA = Band(25% × peak weekly build) over all weeks (prototype L90–93, L120); **PM = 40 h in week 1 then 20 h/wk** (prototype L101) | 25% of total build hours ÷ span, Band step 5 | 4.7× judged too high (L43–47, L85, L89); "25% now means something different" (L196) | **Corrected:** the prototype's PM is not a 25% rule; the brief's "BA/PM/SA 25% of weekly build capacity" matches BA and SA only |
| SA | Per platform except MuleSoft, Change Management, Data Migration-with-DA (prototype L113–120) | Only platforms ≥ 80 build hours, not MuleSoft | Tiny platform got a 95 h SA, bug 2 (L320–325, L397) | Confirmed; the CM and Data-Migration exclusions disappear naturally because those roles never form lanes |
| Principal / TD | Principal 10 if High or Large, 5 if Medium or Medium; TD 5 Medium, 10 High (prototype L95–99) | Tier = max(complexity, size); Principal 5 at tier 1; TD 0 at tier 1 | Overlap resolved "take the higher" (L65); Sam asked for a small-project Principal (L384, L395) | Confirmed |
| Offshore QA | complexity Medium/High or size Medium/Large (prototype L132) | Tier ≥ 2 | Mixed scales (L66) | Confirmed |
| DA assessment | Rows with role Data Architect or Data Migration Consultant or a name matching "data migration assessment": 10 h in the pre-kickoff week, then 20 h/wk **from build start** until covered (prototype L26, L103–111) | Any Data Architect line: 20 h/wk from Discovery week 1 | Simplified (L67, L198); D1 open (L416–425, L503, L540) | Confirmed, with the correction that the prototype started the 20 h/wk at Build, not week 0 |
| DA MuleSoft | 25% of peak MuleSoft developer weekly hours, build start to end (prototype L122–127) | 25% of MuleSoft developer hours ÷ span, banded | — | Confirmed |
| Change Management | 20 h/wk from build start until covered (prototype L130) | All CM hours spread evenly over the whole project, banded | Truncation at project end, bug 5 (L338–342); Sam: even distribution (L384, L399) | Confirmed |
| Size | Input (prototype L23) | Derived from build hours (400 / 1,200 placeholders) | Remove judgement (L73, L98) | Confirmed |
| Risk | Input, unused (L69) | Contingency 0 / 5 / 10% placeholders | Give it a purpose (L82, L118) | Confirmed |
| Rounding | Nearest with ties to the lower band in the prototype's `snap` (L9) | Band step 5, half up, min 5, max 40 | Sam's 14 → 10, 15 → 20 rule (L204), then BandMin 5 (L255), then BandStep 5 at Sam's request (L384, L394) | Confirmed; the chat notes the step change moved Sam's own example from 10 to 15 (L394) |

## 6. Parameter map: workbook ↔ config ↔ spec ↔ engine (FACT)

Workbook cells are on `Parameters` unless stated; values are the shipped defaults, identical in S3, S6 and S7 for every parameter the three share.

| Workbook | Cell | Value | Config key (S3) | Spec | Engine line | Tester key (S7) |
|---|---|---|---|---|---|---|
| P1 HrsPerFTE | D5 | 40 | time.hoursPerFteWeek | §7, §9.2 | L72, L126–127 | HrsPerFTE |
| P2 SprintLen | D6 | 2 | time.sprintLengthWeeks | §7, §8.3 | L72, L83, L113, L133 | SprintLen |
| P3 BandStep | D7 | 5 | rounding.step | §3.2 | L23 | BandStep |
| P4 BandMin | D8 | 5 | rounding.min | §3.2 | L23 | BandMin |
| P5 BandMax | D9 | 40 | rounding.max | §3.2, §10 | L23, L152 | BandMax |
| P6 TailPct | D10 | 0.5 (placeholder) | buildRoles.postBuildPct | §9.2 | L131–134 | TailPct |
| P7 BA_Pct | D11 | 0.25 | ratioRoles.businessAnalystPct | §10 | L156 | BA_Pct |
| P8 PM_Pct | D12 | 0.25 | ratioRoles.projectManagerPct | §10 | L155 | PM_Pct |
| P9 SA_Pct | D13 | 0.25 | ratioRoles.solutionArchitectPct | §10 | L159 | SA_Pct |
| P10 SA_MinHours | D14 | 80 (placeholder) | ratioRoles.solutionArchitectMinPlatformHours | §10 | L159 | SA_MinHours |
| P11 QA_Pct | D15 | 0.25 | ratioRoles.offshoreQaPct | §10 | L161 | QA_Pct |
| P12 DA_Mule_Pct | D16 | 0.25 | ratioRoles.dataArchitectMulesoftPct | §10 | L163 | DA_Mule_Pct |
| P13 Principal_Small | D17 | 5 | fixedRoles.principalLowHrsPerWeek | §12 | L178 | Principal_Small |
| P14 Fixed_Med | D18 | 5 | fixedRoles.mediumHrsPerWeek | §12 | L177 | Fixed_Med |
| P15 Fixed_High | D19 | 10 | fixedRoles.highHrsPerWeek | §12 | L177 | Fixed_High |
| P16 ScopeRate | D20 | 20 | scopedRoles.dataArchitectAssessmentHrsPerWeek | §11 | L168 | ScopeRate |
| P17 Size_SmallMax | D21 | 400 (placeholder) | size.smallBelowHours | §6 | L63 | Size_SmallMax |
| P18 Size_MedMax | D22 | 1200 (placeholder) | size.mediumUpToHours | §6 | L63 | Size_MedMax |
| P19 Cont_Low | D23 | 0 (placeholder) | contingencyPct.Low | §6 | L69 | Cont_Low |
| P20 Cont_Med | D24 | 0.05 (placeholder) | contingencyPct.Medium | §6 | L69 | Cont_Med |
| P21 Cont_High | D25 | 0.10 (placeholder) | contingencyPct.High | §6 | L69 | Cont_High |
| P22 PreKick_Base | D26 | 1 | phases.preKickoffWeeks | §8.1 | L89 | PreKick_Base |
| P23 PreKick_NewLogoHigh | D27 | 2 | phases.preKickoffWeeksNewLogoHigh | §8.1 | L89 | PreKick_NewLogoHigh |
| P24 Disc_Min | D28 | 2 | phases.discoveryMinWeeks | §8.1 | L87 | Disc_Min |
| P25 Sprint0_Threshold | D29 | 6 | phases.sprint0Threshold | §8.1 | L91 | Sprint0_Threshold |
| P26 Sprint0_Base | D30 | 1 | phases.sprint0Weeks | §8.1 | L91 | Sprint0_Base |
| P27 Sprint0_Large | D31 | 2 | phases.sprint0WeeksLarge | §8.1 | L91 | Sprint0_Large |
| P28 UAT_HighAdd | D32 | 1 | phases.uatExtraWeeksHigh | §8.1 | L93 | UAT_HighAdd |
| P29 Train_SmallMax | D33 | 3 | phases.trainingSmallMaxSprints | §8.1 | L94 | Train_SmallMax |
| P30 Train_Small | D34 | 1 | phases.trainingSmallWeeks | §8.1 | L94 | Train_Small |
| P31 Train_LargeMin | D35 | 8 | phases.trainingLargeMinSprints | §8.1 | L94 | Train_LargeMin |
| P32 Train_Large | D36 | 3 | phases.trainingLargeWeeks | §8.1 | L94 | Train_Large |
| P33 Train_Mid | D37 | 2 | phases.trainingMidWeeks | §8.1 | L94 | Train_Mid |
| P34 GoLive_Weeks | D38 | 1 | phases.goLiveWeeks | §8.1 | L95 | GoLive_Weeks |
| P35 Hypercare_Weeks | D39 | 2 | phases.postGoLiveWeeks | §8.1 | L96 | Hypercare_Weeks |
| P36 Lbl_Dev | D40 | Developer | scopeRoleLabels.developer | §4 | L39, L42, L49, L52 | labels.Dev |
| P37 Lbl_Cons | D41 | Consultant | scopeRoleLabels.consultant | §4 | same | labels.Cons |
| P38 Lbl_CM | D42 | Change Management Consultant | scopeRoleLabels.changeManagement | §4 | L39, L59 | labels.CM |
| P39 Lbl_DA | D43 | Data Architect | scopeRoleLabels.dataArchitect | §4 | L39, L60 | labels.DA |
| P40 Lbl_Mule | D44 | MuleSoft | platformLabels.mulesoft | §10 | L159, L162 | labels.Mule |
| Builder ladder | A48:C50 | 1/0/4, 2/3/6, 3/6/blank | builderLadder[] | §7 | L75–82 | ladder[] (unlimited rungs) |
| Location map | A55:C57 | Onshore Developer/Consultant; Nearshore Nearshore Developer/Nearshore Config Specialist; Offshore Offshore Developer/Offshore Developer | locationMap | §9.1 | L120–125 | locMap |
| Rate card | Inputs A21:B33 (13 roles, blank) | — | rateCard {} | §13.4 | L183–194 | store.rates (localStorage) |
| **not a parameter** | Calc E87 literal `1` | 1 | ratioRoles.changeManagementPct 1.0 | §10 | L164 | hard-coded `1` at L346 |
| **not a parameter** | Calc I90 formula `…,0)` | 0 | fixedRoles.technicalDirectorLowHrsPerWeek 0 | §12 | L178 | hard-coded `0` at L353 |
| **not a parameter** | Calc A77–A90 literals | names | staffedRoleNames.{businessAnalyst, projectManager, solutionArchitect, offshoreQa, dataArchitect, changeManagement, principal, technicalDirector} | §17 | L33, L155–180 | string literals L337–355 |
| — | — | — | configVersion 2026-10-16 | §16 | L209 | — |

## 7. Verification results (commands and outputs; full transcripts in Appendix A)

Environment: Node v22.22.0, Python 3.13.16 with openpyxl 3.1.5 and pandas 3.0.5, LibreOffice 24.2.7.2, PostgreSQL 16.15 local cluster. All source files were worked on as copies under the session scratch directory; nothing in `docs/source/` or the uploads was modified.

### 7.1 Golden tests: 10/10 pass (FACT)

`node run-golden-tests.reference.js` → `pass T01 … pass T10`, exit 0 (Appendix A.1). Every case's derived values, rows and warning codes:

| Case | Deal | Scope lines | build h | largest | size (derived/used) | tier | builders | sprints | build wk | total wk | staffed h | rows | warning codes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| T01 Data 360 export | Low, derived, Low, new logo, Onshore | Data Cloud Consultant 140 | 140 | 140 | Small/Small | 1 | 1 | 2 | 4 | 14 | 540 | 5: Principal 70, PM 70, BA 70, SA(Data Cloud) 70, Consultant 260 (35 × 4 then 20 × 6) | MISSING_RATE |
| T02 workbook example | Medium, derived, Low, no, Onshore | FSC Dev 320, FSC Cons 160 | 480 | 320 | Medium/Medium | 2 | 1 | 4 | 8 | 19 | 1,315 | 8: Principal 95, TD 95, PM 95, BA 95, SA 95, Developer 460, Consultant 230, QA 150 | MISSING_RATE |
| T03 320 h edge | Low, derived, Low, no, Onshore | FSC Dev 320 | 320 | 320 | Small/Small | 1 | 1 | 4 | 8 | 19 | 840 | 5 | MISSING_RATE |
| T04 321 h edge | Low, derived, Low, no, Onshore | FSC Dev 321 | 321 | 321 | Small/Small | 1 | 2 | 3 | 6 | 16 | 815 | 6: … Developer 360 (40 × 6, 20 × 6), Developer (additional) 135 (15 × 5, 10 × 6) | LANE_SHORTFALL (−6), MISSING_RATE |
| T05 961 h edge | Low, derived, Low, no, Onshore | FSC Dev 961 | 961 | 961 | Medium/Medium | 2 | 3 | 6 | 12 | 25 | 2,485 | 8: … Developer hc 2 1,280, Developer (additional) 5 (5 h × 1 wk), QA 200 | MISSING_RATE |
| T06 2,000 h | Low, derived, Low, no, Onshore | FSC Dev 2000 | 2000 | 2000 | Large/Large | 3 | 3 | 9 | 18 | 35 | 5,365 | 8: Principal 350, TD 350, PM 525, BA 525, SA 525, Developer hc 2 1,840, (additional) 690, QA 560 | LANE_SHORTFALL (−20), MISSING_RATE |
| T07 small second platform | Low, derived, Low, no, Onshore | FSC Dev 320, Data Cloud Dev 10 | 330 | 320 | Small/Small | 1 | 1 | 4 | 8 | 19 | 850 | 6: … Developer (Data Cloud) 10 (5 × 2 wk), no Data Cloud SA | MISSING_RATE |
| T08 offshore, MuleSoft, CM, DA, rates | High, derived, High, new logo, Offshore | FSC Dev 720, FSC Cons 150, MuleSoft Dev 200, FSC CM 60, FSC DA 50 | 1,070 | 720 | Medium/Medium | 3 | 2 | 5 | 10 | 23 | 3,175; cost 428,350; with 10% 471,185.00000000006 | 13: Principal 230, TD 230, PM 230, BA 230, SA(FSC) 230, Offshore Developer FSC 560, FSC (additional) 420, Offshore Developer FSC (consultant lane) 230, Offshore Developer MuleSoft 280, QA 270, DA MuleSoft 90, DA Migration Assessment 60 (20 × 3, weeks 3–5), CM 115 (5 × 23) | LANE_SHORTFALL (−20) |
| T09 unrecognised role | Low, derived, Low, no, Onshore | FSC Dev 1000, FSC Cons 150, FSC "QA Engineer" 40 | 1,150 | 1000 | Medium/Medium | 2 | 3 | 6 | 12 | 25 | 2,770 | 9 | UNMAPPED_ROLE (40 h), MISSING_RATE |
| T10 nearshore, size override | Low, override Medium, Low, no, Nearshore | FSC Dev 200, FSC Cons 100 | 300 | 200 | Small/Medium | 2 | 1 | 3 | 6 | 16 | 940 | 8: … TD 80, Nearshore Developer 330, Nearshore Config Specialist 150, QA 60 | SIZE_OVERRIDE_MISMATCH, LANE_SHORTFALL (−10), MISSING_RATE |

Sanity values match spec §19 for all ten.

### 7.2 Tester `compute()` parity: identical on all 10, row order differs on T08 (FACT)

`compute()` and its constants (`Estimate_Scenario_Tester.html L235–242, L264–379`) were extracted verbatim, given a `store.rates` from each case's rate card, and run on the S4 inputs with `sizeMode = sizeOverride || "Derived"` and `newLogo "Y"/"N"`. Result: `same` for T01–T10 on total weeks, build weeks, builders, staffed hours, cost with contingency and the multiset of rows (role, platform, total, weekly vector); row order identical on nine cases and different on T08, where the tester places Change Management Consultant before Data Architect (Migration Assessment) because `ROLE_ORDER` lists only the five lead roles and sorts build rows at 10 and everything else at 20 in insertion order (`L242, L366–367`), while the engine's `ORDER` puts `dataArchitectAssessment` before `changeManagement` (S2 L198). Appendix A.3.

### 7.3 Workbook recalculation: T01–T09 match exactly, T10 differs (FACT)

For each case a copy of S6 was written with openpyxl (Inputs B4:B7 settings, B11:B16 the build platforms, B21:B33 the case's rates, Scope rows 5+ with platform, role and hours), recalculated by `soffice --headless --calc --convert-to xlsx`, and read back with cached values. Comparison on Summary B13 (weeks), B20 (staffed hours), B24 (cost with contingency), B19 (size), and every Matrix row 6–43 with a positive BD total against the engine's rows by role, platform label, total and weekly cells 1…totalWeeks:

| Case | Workbook weeks / hours / cost / size | Engine | Result |
|---|---|---|---|
| T01 | 14 / 540 / 0 / Small | 14 / 540 | MATCH (5 rows, every week) |
| T02 | 19 / 1315 / 0 / Medium | 19 / 1315 | MATCH (8 rows) |
| T03 | 19 / 840 / 0 / Small | 19 / 840 | MATCH |
| T04 | 16 / 815 / 0 / Small, shortfall −6 | 16 / 815 | MATCH |
| T05 | 25 / 2485 / 0 / Medium | 25 / 2485 | MATCH |
| T06 | 35 / 5365 / 0 / Large, shortfall −20 | 35 / 5365 | MATCH |
| T07 | 19 / 850 / 0 / Small | 19 / 850 | MATCH |
| T08 | 23 / 3175 / **471185** / Medium, shortfall −20 | 23 / 3175 / 471185.00000000006 | MATCH (13 rows incl. cost) |
| T09 | 25 / 2770 / 0 / Medium, unmapped 40 | 25 / 2770 | MATCH |
| T10 | 16 / **800** / 0 / **Small** | 16 / 940 / Medium | DIFF: no size override in the workbook, so tier 1, no TD (80 h) and no QA (60 h) |

Appendix A.4. Four extra cases confirm the workbook limits: a 4,000 h lane runs 59 weeks and the workbook sums 8,480 h against the engine's 9,355 h with the check "Exceeds 52 weeks: extend Matrix" (M-02); seven platforms of 100 h each give workbook build 600 h, 2,130 h staffed and 100 h unmapped against the engine's 700 h and 2,580 h (M-01); a CM-only deal gives 10 weeks and 150 h in both (M-24); a 50 h build line with a blank platform is "unmapped 50" in the workbook and BLANK_PLATFORM in the engine, both staffing 650 h (Appendix A.8).

### 7.4 "test 3" recomputation: 14 weeks, 610 h, unchanged by a Medium size override (FACT)

Input: one lane Agentforce Developer 116 h (the six lines 6+30+10+30+20+20 summed), Medium complexity, Medium risk, Onshore, new logo false. Output: builders 1, sprints 2, build weeks 4, total 14 weeks; derived size Small, tier 2 from complexity; lane partial 30 h/wk × 4 weeks = 120 h (variance +4), tail 15 h/wk weeks 9–14 = 90 h; Principal, TD, PM, BA and SA (Agentforce) 70 h each; Offshore QA 50 h; total 610 h, ratio 5.26×. With `sizeOverride: "Medium"` every row is identical and SIZE_OVERRIDE_MISMATCH is added (Appendix A.5). The revision "test 3" itself is not in this repository (§9), so the line hours are taken from the brief.

### 7.5 Reference engine over the seeded catalogue by primary offering (FACT)

All 387 published items at level 2, grouped by the primary PRODUCTISED decision in `offering.scope_item_mapping` (seeded PROPOSED locally; the same rows the live database holds as APPROVED), Medium complexity, Medium risk, Onshore, derived size:

| Group | Items | Scope h | Build h | Unmapped h | Weeks | Sprints | Builders | Size | Staffed h | Staffed ÷ scope | Staffed ÷ build | Warnings (besides MISSING_RATE) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| OFF-AGW Agentic Workforce | 20 | 303 | 273 | 30 (Architect) | 14 | 2 | 1 | Small | 965 | 3.18 | 3.53 | UNMAPPED_ROLE, LANE_SHORTFALL |
| OFF-CCM Contact Center Modernization | 26 | 372.5 | 372.5 | 0 | 16 | 3 | 2 | Small | 1,060 | 2.85 | 2.85 | LANE_SHORTFALL |
| OFF-DAO Digital Account Opening & Onboarding | 21 | 304 | 304 | 0 | 14 | 2 | 1 | Small | 1,080 | 3.55 | 3.55 | LANE_SHORTFALL |
| OFF-DLP Digital Lending Platform | 3 | 56 | 56 | 0 | 12 | 1 | 1 | Small | 460 | 8.21 | 8.21 | — |
| OFF-DMOD Data Modernization | 45 | 560 | 560 | 0 | 19 | 4 | 2 | Medium | 1,430 | 2.55 | 2.55 | — |
| OFF-FSCP Financial Services Customer Platform | 53 | 846 | 846 | 0 | 16 | 3 | 2 | Medium | 2,415 | 2.85 | 2.85 | LANE_SHORTFALL |
| OFF-PCE Personalized Customer Engagement | 85 | 1,548 | 1,260 | 288 (Solution Architect) | 16 | 3 | 2 | Large | 3,420 | 2.21 | 2.71 | UNMAPPED_ROLE, LANE_SHORTFALL |
| OFF-SPOG Platform Optimization & Governance | 4 | 88 | 72 | 0 (16 h CM) | 12 | 1 | 1 | Small | 570 | 6.48 | 7.92 | LANE_SHORTFALL |
| (ENABLING) | 70 | 826.5 | 754.5 | 72 | 19 | 4 | 1 | Medium | 2,185 | 2.64 | 2.90 | UNMAPPED_ROLE, LANE_SHORTFALL |
| (DELIVERY_SERVICE) | 35 | 674 | 362 | 66 (166 h CM, 80 h DA) | 14 | 2 | 1 | Small | 1,420 | 2.11 | 3.92 | UNMAPPED_ROLE, LANE_SHORTFALL |
| (GAP) | 25 | 365 | 365 | 0 | 16 | 3 | 2 | Small | 1,060 | 2.90 | 2.90 | LANE_SHORTFALL |
| All 387 as one deal | 387 | 5,943 | 5,225 | 456 | 28 | 7 | 3 | Large | 12,060 | 2.03 | 2.31 | UNMAPPED_ROLE, LANE_SHORTFALL, **RATIO_CAPPED** |

This reproduces the brief's 2.2× (PCE) to 8.2× (DLP) range and LANE_SHORTFALL in six of eight offerings. The whole-catalogue deal is the first input found that fires RATIO_CAPPED (D7). Appendix A.6.

### 7.6 Repository gates on this machine (FACT)

`make db-gate` on a fresh local database: migrations applied, seeds loaded, `validation.sql` "validation gate passed: all checks true, 4 rejections fired, metrics match the facts register", grants verified, "PHASE 0 GATE: PASSED". `pytest tests/test_calculation.py tests/test_estimates.py tests/test_import_export.py tests/test_mcp_contract.py`: 332 passed in 9.91 s. Appendix A.2, A.9.

## 8. v1 ↔ v2 data fit: field by field (FACT unless marked)

| Engine input (S1 §2) | v1 source | Where | Fit |
|---|---|---|---|
| scopeLine.platform | `estimate_line.snap_platform` (NOT NULL; one of the ten GSIM platform names for GSIM lines and, by the UNKNOWN_PLATFORM check, for custom lines too) | `schema.sql L630`; `estimates.py L808–811, L849–851` | As is. `MuleSoft` matches `platformLabels.mulesoft` exactly (Appendix A.2). Blank platforms cannot occur, so BLANK_PLATFORM is unreachable from v1 lines |
| scopeLine.role | `estimate_line.snap_role` (NOT NULL; one of the six `gsim.role` names on every line) | `schema.sql L632`; `estimates.py L843–845` | As is for Developer, Consultant, Change Management Consultant, Data Architect (exact matches to `scopeRoleLabels`). **Architect** and **Solution Architect** are legitimate v1 values with no engine class (D10, D12) |
| scopeLine.hours | `resolved_hours` (stored by the last run, NULL before one) or `current_hours` = `line_resolved_hours(l)` computed on read | `schema.sql L639, L715–718`; `calculation.py L66–69`; `estimates.py L244–250` | Needs a choice: the stored column lags edits and may be NULL; the function is the figure every screen and export prints. INFERENCE: a v2 run that reads the stored column must run after a v1 run on the same hash, which the gate in brief §8 already requires |
| scopeLine identity (not in S1) | `estimate_line.line_id` uuid, `line_no`, `si_id`, `line_kind` | `schema.sql L624–628` | Available; the engine discards it (M-29) |
| deal.complexity | `estimate_revision.overall_complexity` Low/Medium/High NOT NULL | `schema.sql L609` | As is |
| deal.sizeOverride | `estimate_revision.overall_size` Small/Medium/Large **NOT NULL DEFAULT 'Medium'** | `schema.sql L610`; `Workspace.tsx L1287, L1297` | Needs transformation: v1 cannot store null and the modal offers no "derived" option (D5, M-27) |
| deal.risk | `estimate_revision.risk_level` Low/Medium/High NOT NULL, labelled "reference only" in UI, export and PRD | `schema.sql L611`; `Workspace.tsx L1288`; `exports.py L310`; `handoff/docs/03 PRD-FR-022` | As is for the value; the label contradicts its use (D6) |
| deal.newLogo | `estimate_revision.new_logo` boolean NOT NULL | `schema.sql L612` | As is |
| deal.location | `estimate_revision.delivery_location` Onshore/Nearshore/Offshore NOT NULL | `schema.sql L613` | As is; matches `locationMap` keys exactly, so the engine's throw on an unknown location (M-12) cannot fire from v1 data |
| config / configVersion | none | `calculation_rule_version` holds rule ids only (`schema.sql L576–581`); no config table | Missing |
| rateCard | `estimate.rate_card_version`, `rate_card_rate(rate_card_version, staffing_role, bill_rate, cost_rate)`, FKs on revision and run | `schema.sql L582–594, L616, L662` | Present, empty; keyed by staffing role name as S1 §13.4 requires (D9) |
| run linkage | `calculation_run.run_id`, `input_hash`, `rule_version`, `status`, `warnings`; `calculation_result` v2 columns `total_weeks, sprints, phases, allocated_hours, revenue, cost, margin`; `role_allocation(run_id, staffing_role, platform_scope, week_no, hours)`; `phase_allocation(run_id, phase_name, seq, weeks)` | `schema.sql L659–686` | Present for weeks, sprints, phases, per-role-per-week hours and totals. Missing: lanes, lane-to-line links, segments, headcount, ruleType, per-row cost, line attribution, warnings per v2 run (the `warnings jsonb` on `calculation_run` is per run), config version, own fingerprint, scenarios |
| offering per line (for attribution) | `offering.estimate_line_resolution.offering_id / method / bucket` and `estimate_line_offering_attribution` | `0016 L534–556`; `schema.sql L653–657` | Present, one decision per line, not in the v1 input hash |
| output rows | `role_allocation.staffing_role` text, `platform_scope` text | `schema.sql L677–681` | Fits `row.role` and `row.platformLabel`; two rows with the same role and platform label (T08's two "Offshore Developer | FSC") collide on the primary key `(run_id, staffing_role, platform_scope, week_no)` — INFERENCE from the key definition, consequence recorded in §12 |

## 9. Facts re-verification (§4 of the brief)

| # | Fact | Verdict | Evidence |
|---|---|---|---|
| F1 | Adding a scope item creates a line with the frozen 13-field snapshot, frozen attribution, `selected_complexity` 1–3 default 2, `quantity` > 0 default 1, optional `adjusted_hours` with mandatory reason, `story_name`, `deal_assumptions`, `line_kind` GSIM | CONFIRMED | §3.2; `schema.sql L623–646`; `estimates.py L66–72, L800–824` |
| F2 | `resolved_hours = adjusted_hours ?? snap_level_{tier}_hours × quantity`; `current_hours` can differ after a library refresh; the engine uses resolved hours | CONFIRMED with a precision: `current_hours` differs after **any** tier, quantity or override edit, not only a refresh (`test_calculation.py L87–96`), and `resolved_hours` is NULL until a run (`calculation.py L66–69`) | §3.4, §3.5 |
| F3 | Revision "test 3" lines 6+30+10+30+20+20 = 116 h; "test2" 6+30+10 = 46 h | UNVERIFIABLE FROM CODE | The repository holds no estimates; the local seeded database has 0 estimates, 0 revisions, 0 lines (Appendix A.2). The arithmetic is reproduced in §7.4 from the stated hours |
| F4 | Five settings, all required in v1, with the stated value lists; they do not change line hours | CONFIRMED for values and non-use (§3.6); CORRECTED for "required": the API accepts any subset (`estimates.py L54–63`) and the columns are NOT NULL with defaults, so a value always exists; "all five required together" is only the MCP tool's declaration (`tools.py L267`) | |
| F5 | The run stores `rule_version = v1-hours-only`, `input_hash`, `scope_hours`, `hours_by_role`, `hours_by_platform`, `hours_by_offering`, `describes_current_lines`; revisions expose `calculation_stale`, `rate_card_version` null, status DRAFT → CALCULATED, submitted/approved fields, superseding on create_revision | CONFIRMED with two precisions: `hours_by_offering` and `describes_current_lines` are computed on read, not stored (`estimates.py L344, L359–360`); submitted/approved fields exist and are never written (§3.9) | §3.10, §3.11 |
| F6 | v1 does not store platform × role cross-tabs | CONFIRMED | `calculation_result` holds `hours_by_role` and `hours_by_platform` only (`calculation.py L81–96`) |
| F7 | Role mix: Consultant 270 / 3,469 h; Developer 82 / 1,756; Solution Architect 21 (all Marketing Cloud) / 396; Change Management Consultant 11 (5 Assessment, 6 Delivery) / 182; Architect 2 (Agentforce) / 60; Data Architect 1 (SI-DMG-001, Data Migration) / 80 | CONFIRMED | Source workbook via pandas and the seeded database (Appendix A.2); level-2 sums identical |
| F8 | Ten platforms as listed; `MuleSoft` matches the config | CONFIRMED | `gsim.platform` (Appendix A.2); S3 `platformLabels.mulesoft` |
| F9 | The catalogue contains fractional hours, for example 563.5 | PARTLY CONTRADICTED: fractional hours exist on exactly two items, SI-FSC-110 (1, 1.5, 2) and SI-FSC-129 (0.5, 1.5, 2); no catalogue cell or platform × role level-2 sum equals 563.5 (`FACTS_REGISTER.json gsim.non_integer_hour_values = 3`; Appendix A.2) | |
| F10 | Golden tests 10/10; tester identical with T08 order differing; workbook T01–T09 exact incl. T08 471,185, T10 800 vs 940; sanity values | CONFIRMED | §7.1–7.3 |
| F11 | "test 3": 1 builder, 2 sprints, 4 build weeks, 14 weeks; Developer 30 h/wk weeks 5–8 then 15 h/wk weeks 9–14; PM, BA, SA, Principal, TD 70 h each; QA 50 h; 610 h; same with size Medium | CONFIRMED | §7.4 |
| F12 | Catalogue by offering: 2.2× (PCE, 288 h SA unmapped) to 8.2× (DLP, 56 h, 1 sprint, 12 weeks); LANE_SHORTFALL in 6 of 8 | CONFIRMED | §7.5 |
| F13 | The v1 instance runs on Cloud SQL `drive-indexer-493611:us-central1:estimator-development` | CONFIRMED by naming rule and build record, not by reaching the instance | §2.2 |
| F14 | Jobs: catalogue-sync weekly, insight-nightly, custom-scope-scout, scope-item-import on demand | CONFIRMED, plus `dataset-snapshot` monthly (production only) and the `estimator-db-gate` job | §2.4 |
| F15 | Roles: ADMIN and others | CONFIRMED: eight codes seeded, ADMIN the only gate | §2.5 |

## 10. Misalignment Log (§6 of the brief, each entry verified; new entries M-34 onward)

Status: **confirmed** (reproduced from the sources), **corrected** (true with a change), **closed** (not a misalignment). Owner is who decides, not who fixes.

| ID | Description | Sources | Status and evidence | Impact | Proposed resolution (from the brief, unchanged unless the evidence moves it) | Owner |
|---|---|---|---|---|---|---|
| M-01 | Workbook staffs only the platforms typed into Inputs B11:B16 (max 6); others count as unmapped | S6 `Calc!B37:B48` index `In_Platforms` 1–6; `Calc!B11 = B6−B7−B9−B10` | **confirmed**: 7 platforms × 100 h → workbook build 600 h, unmapped 100 h, 2,130 h staffed vs engine 2,580 h (§7.3) | Workbook under-staffs any deal with more than 6 build platforms; the catalogue has 10 | Engine wins; workbook is stale | Sam |
| M-02 | Matrix limited to 52 weeks | S6 `Matrix!D5:BC5`, `Summary!C29` | **confirmed**: 4,000 h lane → 59 weeks, workbook 8,480 h vs engine 9,355 h, check text "Exceeds 52 weeks: extend Matrix" (§7.3) | Long projects lose hours in the workbook | Engine wins | Sam |
| M-03 | `Calc!B17` hard-codes 1/2/3 builders and reads only `Ladder_Max1`, `Ladder_Max2`; max 3 rungs | S6 `Calc!B17`, `Parameters!A51` | **confirmed** by the formula text | A fourth rung or a changed Builders column has no effect in the workbook | Engine/tester support N rungs | Sam |
| M-04 | No size override in the workbook | S6 Inputs B4:B7 | **confirmed**: T10 800 h vs 940 h (§7.3) | T10 cannot be reproduced in the workbook | Engine wins | — |
| M-05 | Unmapped hours lump unknown roles, unlisted platforms and blank platforms | S6 `Calc!B11` | **confirmed**: E3 blank platform shows "unmapped 50" where the engine says BLANK_PLATFORM (§7.3) | Less diagnostic | Engine wins | — |
| M-06 | Phase labels and Matrix row order differ | S6 `Calc!A21:A28` ("Pre-Kickoff", "Go-Live", "Hypercare"); S1 §8.1 ("Pre-Kick Off", "Go Live", "Post Go-Live"); S6 row order Matrix 6–43 = build lanes, BA, PM, SA×6, QA, DA Mule, CM, DA assessment, Principal, TD vs S1 §13.3 | **confirmed**; v1's own strip uses a third variant, "Pre-Kickoff … Go Live, Post Go-Live" (`Results.tsx L9`) | Three label sets in circulation | Spec labels are the reference; decide the display set | Sam |
| M-07 | "Change Management Consultant" and "Data Architect" hard-coded on Calc rows 87–88, not from P38/P39 | S6 `Calc!A87, A88` literals; `D87 = CM_Hours` does use `Lbl_CM` | **confirmed** (the staffed names are literal; the scope labels are parameters) | Renaming a label leaves the matrix name unchanged | Config `staffedRoleNames` already separates the two | — |
| M-08 | Scope tab Story ID, Story Name, Scope Item never used | S6: only `Scope_Platform`, `Scope_Role`, `Scope_Hours` are named and referenced | **confirmed** | No line traceability in the workbook | v2 keeps line ids (D15) | — |
| M-09 | Runner shallow-merges per top-level key; an array override would be corrupted | S5 L10 `cfg[k] = Object.assign({}, cfg[k], overrides[k])` | **confirmed**: `Object.assign({}, array)` yields an indexed object, not an array; no golden case overrides `builderLadder` so it never shows | A port that copies the runner inherits the defect | Array-safe merge in the app's suite | Richard |
| M-10 | Runner does not compare per-row cost, contingency, lanes, phases, headerGroups; warning comparison order-sensitive with duplicates; BLANK_PLATFORM, RATIO_CAPPED, SCOPED_TRUNCATED never exercised | S5 L12–21; S4 warningCodes | **confirmed** (§5.1 row S5; §7.1 codes). Note: S4 stores `lanes` and `phases` that the runner ignores | Coverage gap | Added tests E1–E4 and the whole-catalogue case (§7.3, §7.5) exercise the three codes | Richard |
| M-11 | Floating cost: T08 `471185.00000000006` | S4 T08 totals | **confirmed** | Money must be rounded at output | Define money rounding (half up, 2 dp) at the output boundary | Richard |
| M-12 | Engine throws on an unknown location (case-sensitive) | S2 L121 | **confirmed**; unreachable from v1 data because `delivery_location` is CHECK-constrained to the three keys (`schema.sql L613`) | Input validation still needed for the admin config editor | Validate at the boundary | Richard |
| M-13 | Tester import inherits the previous deal's settings when Summary fields are missing | S7 L670–682 (`settings = clone(state.settings)`, each key overwritten only if found) | **confirmed** | Tester only | Do not port | — |
| M-14 | Blank-platform build hours dropped silently; "all hours mapped" still passes | S7 L270 (platform filter), L272 (unmapped by role only), L589 | **confirmed** | Tester only | Do not port | — |
| M-15 | CM pct hard-coded 1 | S7 L346 | **confirmed** | Tester only | Config key exists in S3 | — |
| M-16 | Rates global in `store.rates`, not per scenario | S7 L250, L488, L629 | **confirmed** | Tester only | Scenario must carry its rate-card version (D9) | — |
| M-17 | Row key `role|platform` collides for Offshore (two "Offshore Developer | FSC" rows) | S7 L364; T08 rows (§7.1) | **confirmed**; the same collision would hit `estimate.role_allocation`'s primary key (§8) | Baseline diff wrong in the tester; a persistence model keyed on role and platform cannot hold T08 | Row identity needs lane and rule type | Richard |
| M-18 | Multiplier denominator is build hours only | S7 L378; S2 L214 `staffedToBuildRatio`; v1 `scope_hours` includes every line (`calculation.py L83`) | **confirmed**: SPOG 6.48× vs scope, 7.92× vs build (§7.5) | Two ratios with one name | Report both, named | Sam |
| M-19 | Ladder "builders" ≠ staffed headcount | T04 (2 builders = 1 full-time + 15 h/wk partial), T05 (3 = 2 full-time + 5 h for 1 week) | **confirmed** (§7.1) | Display | D17 | Sam |
| M-20 | Duration drops at 321 h (19 → 16 weeks) | T03 vs T04 | **confirmed** | D11 | Rung 2 minSprints 3 vs 4 | Sam |
| M-21 | DA assessment over-allocates whole weeks (50 → 60 h); workbook truncates silently past project end, engine warns | T08 row "Data Architect | Migration Assessment | 60"; S6 `Calc!H88 = MIN(Total_Weeks, …)` with no check; S2 L171 | **confirmed** | D1 | — | Sam |
| M-22 | BandMin 5 inflates small roles: CM 60 → 115 (T08); T01 140 → 540; "test 3" 116 → 610; partial 1 h → 5 h (T05) | §7.1, §7.4 | **confirmed** | Small deals carry 4–5× overhead | D16 | Sam |
| M-23 | Post-build rounding keeps small allocations above 50% | T04 partial 15 → 10 (67%); T02 consultant 20 → 10 (50%) | **confirmed** | D4 | — | Sam |
| M-24 | Zero-build deals still produce a 10-week timeline with Principal and TD | E0: CM-only 60 h → 10 weeks, Principal 50, TD 50, CM 50 (§7.3) | **confirmed** in engine and workbook | D14 | — | Sam |
| M-25 | Nearest rounding leaves accepted shortfalls | T06 −20 h, T04 −6 h, T08 −20 h, T10 −10 h | **confirmed** | Scoped hours silently unstaffed | Warning only today | Sam |
| M-26 | Solution Architect (21) and Architect (2) lines excluded while a ratio SA is added | Appendix A.2; §7.5 PCE 288 h unmapped; S2 L39–41 | **confirmed**; all 21 SA items are Marketing Cloud, whose build lanes (208 + 384 h) also earn a ratio SA | 456 h at level 2 dropped and double-counted conceptually | D12 | Sam |
| M-27 | v1 always stores `overall_size`; a direct mapping would never pass null | `schema.sql L610`; `Workspace.tsx L1287, L1297` | **confirmed** | D5 | — | Sam |
| M-28 | Line `selected_complexity` and deal `overall_complexity` are independent | `schema.sql L635, L609`; no code joins them | **confirmed** | A Low deal with High lines, or the reverse, is legal | Warn (brief §8) | Sam |
| M-29 | Engine drops line identity and offering; v1 reports `hours_by_offering` | S1 §2.1 "Line-level detail … does not affect the calculation"; `estimates.py L359–401` | **confirmed** | v2 cannot report staffed hours or cost by offering without an attribution rule | D15 | Sam |
| M-30 | Seven staffed roles absent from v1's vocabulary | `gsim.role` six names (Appendix A.2); S3 `staffedRoleNames`, `locationMap`; `schema.sql L590` comment "engine staffing vocabulary (distinct from gsim.role)" | **confirmed**, and the schema already anticipates a separate staffing vocabulary in `rate_card_rate.staffing_role` | Rate card must key on staffed names | D9 | — |
| M-31 | Spec §17 "current app picklist" and the 510 h Data 360 staffing | §4 | **corrected**: v1 has no staffing or picklist; the prototype has a staffing engine with those role names but gives 860 h with UAT; the 510 h source is UNKNOWN | D2 and D19 rest on an unverified premise | D19 | Richard |
| M-32 | CM scope: archived rule counted CM assessment items; current counts Assessment + Delivery | prototype L27 (`isCM` by role only, same as current); S8 L130; catalogue 5 + 6 items | **corrected**: the prototype engine also counted by role, so both groups were in scope there too; the "assessment only" wording would be in Roles.docx (S9, not provided) | D13 | — | Sam |
| M-33 | The connector's instructions say "no money in this system" | `server.py L46–60`; `tools.py L302–303`; `docs/MCP_CONNECTOR.md` | **confirmed** | Adding cost changes a published contract | Update instructions, descriptions and the document together | Richard |
| **M-34** | The MCP tool `set_revision_settings` says the settings "drive the complexity factors" and requires all five; the API reads none of them for hours and accepts any subset | `tools.py L258–268`; `estimates.py L54–63`; §3.6 | **new** | Tool text misdescribes v1 and will misdescribe v2 differently | Rewrite with the v2 tool changes | Richard |
| **M-35** | The deal settings are in the v1 input hash, so a settings change stales the hours run although hours do not depend on them | `snapshot.py L23, L42`; `test_calculation.py L113–119` | **new** (FACT) | In v2 the settings genuinely change the result; the v1 behaviour happens to be right for v2 but for a different reason | Record; a v2 fingerprint must include them deliberately | Richard |
| **M-36** | `resolved_hours` is stored at 2 dp while `current_hours` is exact | `schema.sql L639`; Appendix A.2 (0.3750 → 0.38) | **new** (FACT, consequence INFERENCE) | Σ stored ≠ Σ computed by up to 0.005 per line | Decide which figure the engine reads | Richard |
| **M-37** | Three different phase label sets: spec, workbook, v1 Results strip | M-06; `Results.tsx L9` | **new** | Display and export consistency | — | Sam |
| **M-38** | `docs/MCP_CONNECTOR.md` says 51 tools; the catalogue has 69 | `tools.py`; `docs/MCP_CONNECTOR.md L16` | **new** (documentation drift in v1) | Connector document stale | Regenerate with the v2 tool changes | Richard |
| **M-39** | The prototype's post-Go-Live rule (every active record drops to 5 h/wk) and its PM 40/20 rule are not in the brief's lineage table | prototype L101, L137 | **new** | Lineage completeness | Record in the BRD's history | — |
| **M-40** | Workbook defined names: 79, not 64 | Appendix A.7 | **new** (count correction) | None | — | — |
| **M-41** | `estimate.role_allocation`'s primary key `(run_id, staffing_role, platform_scope, week_no)` cannot hold two rows of the same role and platform label | `schema.sql L677–681`; T08 | **new** (FACT on the key; INFERENCE on the consequence) | The existing seam table does not fit the engine's row model without a schema change, which CLAUDE.md routes through `PLAN.md` | PLAN.md proposal | Richard |

## 11. Decision Register (§7 of the brief): current behaviour, evidence, and whether the evidence supports the prior recommendation

| ID | Decision | Current behaviour (S1/S2) | Evidence from the code and sources | Does the evidence support the prior recommendation? |
|---|---|---|---|---|
| D1 | Data Architect line recognition | Any Data Architect line = migration assessment, 20 h/wk from Discovery week 1 (S2 L167–173) | The catalogue has exactly one Data Architect item, SI-DMG-001 "Data Migration Assessment", platform Data Migration, group Data Migration, 80 h at level 2 (Appendix A.2). A custom line may carry role Data Architect with any name (`estimates.py L843–845`). The prototype matched role or a name containing "data migration assessment" (prototype L26). The chat left D1 open three times (S8 L416–425, L503, L540) | Supports: today role match and id match coincide for library lines; the recommendation adds a rule for custom Data Architect lines, which role matching alone treats as assessments |
| D2 | UAT phase | Included (= discovery, +1 if High) | v1's Results strip includes UAT (`Results.tsx L9`); the prototype includes UAT (L41, L44); nothing in the repository shows a matrix without UAT (§4) | Weakens the premise: "the current app's matrix has no UAT column" (S1 §18) is not reproducible from the repository; confirm with Sam what was being looked at |
| D3 | 3-sprint minimum across lanes | Largest lane only (S2 L81) | T07: two lanes, one builder, 4 sprints; S8 L461–467 and L502 state the per-lane reading and offer the per-project one | Neutral; a per-project rule needs a definition of "builders across lanes" |
| D4 | Post-build rounding | Banded (S2 L132, L134) | T04 15 → 10 (67%); T02 20 → 10 (50%); S8 bug 8 (L352–357) | Supports deciding; the three options are all one-line changes at L132–134 |
| D5 | Size source | Derived unless overridden; SIZE_OVERRIDE_MISMATCH | `overall_size NOT NULL DEFAULT 'Medium'` (`schema.sql L610`); the modal always posts a value (`Workspace.tsx L1287, L1297`); the tester's import ignores the export's size and derives (S7 L682); S8 L98 chose derivation "so nobody has to judge it" | Supports: a direct mapping makes every v1 revision an override and fires the mismatch warning on most; the schema's NOT NULL means "derived" needs either a new column, a sentinel, or a PLAN.md change |
| D6 | Risk → contingency | 0 / 5 / 10% placeholders (S3) | Risk is "reference only" in the UI (`Workspace.tsx L1288, L1330`), the export (`exports.py L310`) and PRD-FR-022; `Parameters!E23:E25` "Placeholder" | Supports confirming values; the label must change wherever it appears |
| D7 | Ratio role > 40 h/wk | Capped with RATIO_CAPPED (S2 L152) | No golden case fires it; the whole catalogue as one deal does (§7.5) | Supports: the case is reachable with real data at 5,225 build hours over 28 weeks (PM raw 46.7 h/wk) |
| D8 | CM span | Whole project, week 1 → end (S2 L164) | Prototype: 20 h/wk from build start until covered (L130); S8 bug 6 (L343–346) | Neutral |
| D9 | Rate card source | In config `rateCard` (S3) | `estimate.rate_card_version` and `rate_card_rate(staffing_role, bill_rate, cost_rate)` exist, empty, with FKs from revision and run (`schema.sql L582–594, L616, L662`); the prototype's rates are sample and unseeded; TRD-SEC-006 restricts cost and margin to Margin Viewer and Administrator | Supports strongly: the versioned rate card keyed by staffing role already exists in the schema of record |
| D10 | Unrecognised roles | Excluded with UNMAPPED_ROLE (S2 L40–41) | Only six roles can reach a line; two of them (Architect, Solution Architect) are unrecognised, so "unrecognised" means 23 real library items, 456 h at level 2 (Appendix A.2); PCE loses 288 h (§7.5) | Supports deciding; blocking would stop every Marketing Cloud and two Agentforce items from calculating |
| D11 | 321 h duration drop | Allowed | T03 19 weeks vs T04 16 weeks; S8 L500 names the fix (rung 2 minSprints 4) | Supports deciding; one number in `builderLadder[1].minSprints` |
| D12 | Solution Architect / Architect scope lines | Excluded | 21 SA items all on Marketing Cloud (396 h); 2 Architect items on Agentforce (60 h); Marketing Cloud's Developer and Consultant lanes (592 h at level 2) also earn a ratio SA (S2 L157–160) | Supports: today scope-role SA hours vanish while a ratio SA is added for the same platform |
| D13 | CM items in scope | Assessment + Delivery (by role) | 5 Assessment and 6 Delivery items, all role Change Management Consultant, platform Change Management (Appendix A.2); the prototype also matched by role (L27) | Supports confirming; the "assessment only" origin is in S9, not provided |
| D14 | Zero-build deals | 10-week shell with Principal and TD | E0 (§7.3): 10 weeks, 150 h for 60 h of CM scope; v1 lets a revision hold only CM, DA, SA or Architect lines, and `validate_revision` blocks nothing (`calculation.py L49–56`) | Supports deciding; v1 has no gate that would stop such a revision |
| D15 | Line and offering attribution | None in the engine | v1 keeps `line_id`, one offering decision per line and `hours_by_offering` on read (§3.12); the engine aggregates lines before any rule (S1 §2.1) | Supports: proportional attribution is the only way to keep v1's by-offering reporting; the rounding rule is open |
| D16 | Small-deal minimums (BandMin) | Applies | M-22 figures | Supports deciding |
| D17 | "Builders" display | Ladder count | M-19; the tester shows "Sprints, N builders on the largest lane" (S7 L520) | Supports showing headcount separately |
| D18 | Placeholder calibration | Placeholders in config and workbook | S1 §16.2 last paragraph; `Parameters!E10, E14, E21–E25`; `insight.estimate_outcome.delivered_hours` exists for actuals and is never written in v1 (`schema.sql L865–873`; `estimates.py L579–581`) | Supports; v1 has a place to record actuals but no data yet |
| D19 | Legacy staffing in v1 export/UI | Unknown | §4: none in v1; prototype staffing engine present, 860 h not 510 h, UAT included | Resolved as far as the repository can: no legacy staffing in v1 to replace; the 510 h artefact is outside the repository |

## 12. Implications for Stage 2 (observations only: fact plus consequence)

1. **Hours are not a stored input.** `resolved_hours` is written only by a v1 run and is NULL otherwise; the printed figure is `current_hours`, computed on read (§3.4). Consequence: a v2 run must either read the function or depend on a v1 run whose hash matches the lines, and must record which it did.
2. **Staleness is a derived property with no hook.** v1 recomputes `calculation_stale` from stored rows on every read; nothing marks anything (§3.11). The write paths that change the v1 hash are `add_gsim_line`, `add_custom_line`, `update_line` (tier, quantity, override), `remove_line`, `update_settings`, the worksheet import commit, the library refresh in `scope_item_admin`, and `create_revision` (new revision, no run) (`estimates.py L787–988, L764–782, L655–755`; `imports.py L285–335`; `scope_item_admin.py L594–623`). Consequence: a v2 run's own fingerprint can be defined over the same stored rows and recomputed the same way; a stored flag would need triggers or code in each path.
3. **The offering decision is outside the v1 hash and moves on its own.** `resolve_editable_revisions_for_item`, `resolve_revision` and the deploy-time repair rewrite `offering.estimate_line_resolution` without touching any hashed field (`resolver.py L168–186, L248–281, L349–372`). Consequence: any v2 output by offering (D15) can change while the v1 run stays current.
4. **Deal settings already stale the v1 run** (M-35). Consequence: the v2 fingerprint must include them for a reason of its own, and a settings-only edit will keep staling v1 hours too.
5. **The seam tables exist and partly fit.** `calculation_result` v2 columns, `role_allocation`, `phase_allocation`, `rate_card_version`, `rate_card_rate.staffing_role`, and FKs on revision and run exist with no rows (§8). Consequence: weeks, sprints, phases, per-role-per-week hours and cost have a home; lanes, lane-to-line links, segments, headcount, ruleType, line attribution, config version, scenarios and a second row for one role and platform (M-41) do not, and CLAUDE.md requires a `PLAN.md` proposal before any DDL change.
6. **Versioning patterns in v1.** Rule versions in `calculation_rule_version` with one `is_active` row (`schema.sql L576–581`); catalogue releases with a unique `is_current` (`L156`); migrations ledgered by sha256 (`db/migrate.py`); edits recorded before/after in `govern.scope_item_edit` (`0018`); the dataset snapshot with checksum (`insight.dataset_snapshot`). Consequence: there are three precedents for "publish a new version, never edit in place" (S1 §16.1) to follow.
7. **The job runner is closed by name.** `_register.JOBS` is a fixed tuple and Terraform defines the Cloud Run jobs (§2.4). Consequence: a v2 job needs edits in both; a request-time calculation needs neither, as v1's calculate shows.
8. **Audit and events are per request and CHECK-constrained.** `record_audit` is free-form; `insight.estimate_event.event_type` is a CHECK list extended only by migration (§2.6). Consequence: a v2 calculation event is an audit row at no cost and an insight event at the cost of a migration.
9. **The MCP surface is a catalogue of existing routes.** A tool is a method and a path that must already exist (`tools.py L1–28`); the "hours only" statements are in three places plus a document (M-33, M-38). Consequence: read-only v2 tools are declarations over new routes; the instructions must change in lockstep.
10. **Export is a single openpyxl builder with a reserved sheet.** `_build_workbook` writes Full Estimate, Summary and an empty Phases sheet; the export record cites the run id (`exports.py L204–355, L419–425`). Consequence: a staffing sheet has a reserved place and an existing storage and signed-download path.
11. **Role vocabulary is split by design.** `gsim.role` (six) for scope lines; `rate_card_rate.staffing_role` for the engine's names, with the schema comment "distinct from gsim.role" (`schema.sql L590`). Consequence: S1 §17's "add to the app's picklist" has no target in v1; the staffing names belong with the rate card.
12. **Two catalogue roles are real scope the engine drops** (D10, D12). Consequence: with the default config, 23 published items calculate to zero staffed hours while still counting in v1 `scope_hours`; the reconciliation invariant "lanes + CM + DA + excluded = scope hours" (brief §8) must carry an "excluded" term of up to 456 h at level 2 on real deals.
13. **No v1 revision fixtures exist.** The seeded database holds no estimates; tests create theirs inside rolled-back transactions (`conftest.py`). Consequence: v2 fixture revisions must be built from the catalogue, as §7.5 did, or exported from the live instance.
14. **Performance budgets are measured in CI.** `db/measure_budgets.py` runs under TRD-PRF-001. Consequence: a v2 calculation has an existing place to be budgeted.
15. **Permissions are one gate.** Everything an estimator does needs no role; everything governed needs ADMIN; Margin Viewer exists and is dormant with TRD-SEC-006 reserving cost and margin to it and ADMIN (§2.5). Consequence: a cost display has a documented role rule and a seeded code with no holder.
16. **Precision.** Stored `resolved_hours` is 2 dp, the function exact (M-36); the engine uses floating point with EPS and S1 forbids banker's rounding, which Python's `round()` uses (S1 §3.1). Consequence: the port's rounding primitives and the money boundary need explicit tests.

## 13. Gaps and unknowns

| Gap | What was tried | What would close it |
|---|---|---|
| S9 (Roles.docx, Timeline.docx) not provided | The chat shows them as attachments without content; the prototype engine was used as the executable record of the archived rules | The two documents, to confirm M-32 and the PM 40/20 rule |
| S10 (16 October 2026 meeting notes) not provided | Scope taken from the brief §0 | The notes, to confirm the out-of-scope list and "export to sheets" |
| Live revisions "test 3" and "test2" | Not in the repository; local database empty; the connector was not used by instruction and its server timed out on connect in this session anyway | An export or a read of the two revisions from the live instance |
| The 510 h Data 360 staffing and the no-UAT matrix (D19) | Searched v1, the export builder, the prototype engine and UI; ran the prototype engine | The screenshot and the tool that produced it |
| Live Cloud SQL instance | Naming rule and build record only; the instance was not reached | Not needed for Stage 2 |
| Live catalogue counts | Reproduced from the source workbook and a fresh seed; the live database should be identical by the gate's checksum rule | A `make validate` run against the live instance confirms |
| Offering decisions are PROPOSED in the local seed and APPROVED live | §7.5 grouped by the decision regardless of status | None; the grouping is the same |
| `docs/MCP_CONNECTOR.md` tool count | Counted 69 in code | A regenerated document |

## Appendix A. Commands and outputs

### A.1 Golden tests
```
$ node run-golden-tests.reference.js
pass T01 Data 360 for Marketing - Basic export (all Consultant, Data Cloud)
pass T02 FSC 320 Developer + 160 Consultant, Medium complexity (workbook example)
pass T03 Ladder edge: 320 h, one builder at max 4 sprints
pass T04 Ladder edge: 321 h, second builder, 3-sprint minimum
pass T05 Ladder edge: 961 h, third builder, 6-sprint minimum
pass T06 Large lane 2,000 h, three builders, duration grows
pass T07 Small second platform under SA minimum, tiny lane staffed only for weeks needed
pass T08 High complexity, new logo, offshore, MuleSoft, Change Mgmt, Data Architect, High risk, rates
pass T09 Unrecognised role and shortfall warning (nearest rounding)
pass T10 Nearshore, Medium size by override
(exit 0)
```

### A.2 Database gate and catalogue queries (local PostgreSQL 16.15, fresh database)
```
$ make db-gate
... validation gate passed: all checks true, 4 rejections fired, metrics match the facts register
PHASE 0 GATE: PASSED on a fresh database

$ psql -d estimator
 items | platforms | roles | published
   387 |        10 |     6 |       387
 role_name                    | items |   l1    |   l2    |   l3
 Architect                    |     2 |   40.00 |   60.00 |   80.00
 Change Management Consultant |    11 |   94.00 |  182.00 |  292.00
 Consultant                   |   270 | 1962.50 | 3469.00 | 5767.00
 Data Architect               |     1 |   40.00 |   80.00 |  120.00
 Developer                    |    82 |  971.00 | 1756.00 | 2998.00
 Solution Architect           |    21 |  222.00 |  396.00 |  595.00
 platform_name × role_name (items, level-2 hours):
 Agentforce Architect 2 60 · Agentforce Consultant 2 60 · Agentforce Developer 14 169 · Change Management CM Consultant 11 182 ·
 Data Cloud Consultant 57 686 · Data Migration Data Architect 1 80 · Experience Cloud Consultant 12 119 · Experience Cloud Developer 3 96 ·
 FSC Consultant 121 1464 · FSC Developer 17 291 · Marketing Cloud Consultant 21 208 · Marketing Cloud Developer 14 384 ·
 Marketing Cloud Solution Architect 21 396 · Marketing Cloud Next Consultant 29 464 · MuleSoft Developer 34 816 · Salesforce Personalization Consultant 28 468
 fractional hours: SI-FSC-110 (1.00, 1.50, 2.00), SI-FSC-129 (0.50, 1.50, 2.00)
 calculation_rule_version: v0-prototype (inactive) · v1-hours-only (active)
 rate_card_version rows 0 · rate_card_rate rows 0
 auth.app_role: ADMIN, AUDITOR, CAPABILITY_MAPPING_REVIEWER, ESTIMATE_APPROVER, ESTIMATOR, GSIM_STEWARD, MARGIN_VIEWER, OFFERING_MAPPING_REVIEWER
 estimates 0 · revisions 0 · lines 0 · runs 0
 offering.scope_item_mapping: DELIVERY_SERVICE 35, ENABLING 70, GAP 25, PRODUCTISED 257 (all PROPOSED locally)
 numeric: (1.5::numeric(8,2) * 0.25::numeric(10,2)) = 0.3750 ; ::numeric(10,2) = 0.38
```

### A.3 Tester parity
```
$ node tester_parity.js
same T01 weeks=14 hours=540 cost=0.00 rowOrder=same
same T02 weeks=19 hours=1315 cost=0.00 rowOrder=same
same T03 weeks=19 hours=840 cost=0.00 rowOrder=same
same T04 weeks=16 hours=815 cost=0.00 rowOrder=same
same T05 weeks=25 hours=2485 cost=0.00 rowOrder=same
same T06 weeks=35 hours=5365 cost=0.00 rowOrder=same
same T07 weeks=19 hours=850 cost=0.00 rowOrder=same
same T08 weeks=23 hours=3175 cost=471185.00 rowOrder=DIFFERS
   tester order: … Data Architect|MuleSoft ; Change Management Consultant|All ; Data Architect|Migration Assessment
   engine order: … Data Architect|MuleSoft ; Data Architect|Migration Assessment ; Change Management Consultant|All
same T09 weeks=25 hours=2770 cost=0.00 rowOrder=same
same T10 weeks=16 hours=940 cost=0.00 rowOrder=same
ALL 10 CASES: identical weeks, hours, cost and row sets
```

### A.4 Workbook recalculation (LibreOffice 24.2.7.2)
```
$ soffice --headless --calc --convert-to xlsx --outdir wb_recalc wb_cases/T*.xlsx
$ python3 -I wb_compare.py estimating-golden-tests.json wb_recalc
MATCH T01: workbook weeks=14 hours=540 cost_cont=0 size=Small unmapped=0 shortfall=0 rows=5 | engine weeks=14 hours=540 rows=5
MATCH T02: workbook weeks=19 hours=1315 cost_cont=0 size=Medium unmapped=0 shortfall=0 rows=8 | engine weeks=19 hours=1315 rows=8
MATCH T03: workbook weeks=19 hours=840 cost_cont=0 size=Small unmapped=0 shortfall=0 rows=5 | engine weeks=19 hours=840 rows=5
MATCH T04: workbook weeks=16 hours=815 cost_cont=0 size=Small unmapped=0 shortfall=-6 rows=6 | engine weeks=16 hours=815 rows=6
MATCH T05: workbook weeks=25 hours=2485 cost_cont=0 size=Medium unmapped=0 shortfall=0 rows=8 | engine weeks=25 hours=2485 rows=8
MATCH T06: workbook weeks=35 hours=5365 cost_cont=0 size=Large unmapped=0 shortfall=-20 rows=8 | engine weeks=35 hours=5365 rows=8
MATCH T07: workbook weeks=19 hours=850 cost_cont=0 size=Small unmapped=0 shortfall=0 rows=6 | engine weeks=19 hours=850 rows=6
MATCH T08: workbook weeks=23 hours=3175 cost_cont=471185 size=Medium unmapped=0 shortfall=-20 rows=13 | engine weeks=23 hours=3175 rows=13
MATCH T09: workbook weeks=25 hours=2770 cost_cont=0 size=Medium unmapped=40 shortfall=0 rows=9 | engine weeks=25 hours=2770 rows=9
DIFF  T10: workbook weeks=16 hours=800 cost_cont=0 size=Small unmapped=0 shortfall=-10 rows=6 | engine weeks=16 hours=940 rows=8
    hours 800 vs 940 · size Small vs Medium · rows differ: workbook lacks Offshore QA|All|60 and Technical Director|All|80
```

### A.5 Prototype engine on Data 360, and "test 3" on the reference engine
```
v0 engine, Data 360 (140 h Consultant), Low/Small/newLogo/Onshore: totalWeeks=14 sprints=2 scope=140 alloc=860
  phases: Pre-Kickoff:1 Discovery:2 Sprint 0:1 Build:4 UAT:2 Training:1 Go Live:1 Post Go-Live:2
  Consultant | Data Cloud | 330 h · Business Analyst Consultant | All | 130 h · Project Manager | All | 270 h · Solution Architect | Data Cloud | 130 h
v0 engine, same with size Medium: alloc=1020 (adds Principal Consultant 70 h, Offshore QA 90 h)

reference engine, "test 3" (116 h Agentforce Developer, Medium, size derived): weeks=14 builders=1 sprints=2 buildWeeks=4 size=Small tier=2 totalHours=610 ratio=5.26
  lane Agentforce Developer: scoped=116 ft=0 partial=30x4 tail=15 alloc=120 var=4
  Principal 70 · Technical Director 70 · Project Manager 70 · Business Analyst 70 · Solution Architect (Agentforce) 70 · Developer 210 (30,30,30,30,15,15,15,15,15,15) · Offshore QA 50
  warnings: MISSING_RATE
reference engine, "test 3" with size Medium: identical rows, totalHours=610, warnings: SIZE_OVERRIDE_MISMATCH, MISSING_RATE
```

### A.6 Catalogue by offering
See §7.5; produced by `offering_run.js` over `catalogue_items.json` exported from the seeded database (387 items, 257 PRODUCTISED).

### A.7 Workbook structure
Sheets: README, Summary, Parameters, Inputs, Scope, Calc, Matrix. Defined names (79): BA_Pct, BandMax, BandMin, BandStep, Build_End, Build_Start, Build_Weeks, CM_Hours, Cont_High, Cont_Low, Cont_Med, Cont_Pct, DAA_Hours, DA_Mule_Pct, Disc_Min, Disc_Start, Fixed_High, Fixed_Med, GoLive_Weeks, Grand_Cost, Grand_Cost_Cont, Grand_Hours, H_Max, HrsPerFTE, Hypercare_Weeks, In_Complexity, In_Location, In_NewLogo, In_Platforms, In_Risk, Ladder_Max1, Ladder_Max2, Ladder_Min, Lane_Hours, Lane_Platforms, Lane_Roles, Lbl_CM, Lbl_Cons, Lbl_DA, Lbl_Dev, Lbl_Mule, Lead_Builders, LocMap_Cfg, LocMap_Dev, LocMap_Loc, PM_Pct, Phase_Ends, Phase_Names, PreKick_Base, PreKick_NewLogoHigh, Principal_Small, QA_Pct, Rate_Roles, Rate_Values, SA_MinHours, SA_Pct, ScopeRate, Scope_Hours, Scope_Platform, Scope_Role, Size, Size_MedMax, Size_SmallMax, Sprint0_Base, Sprint0_Large, Sprint0_Threshold, SprintLen, Sprints, TailPct, Tier, Total_Build, Total_Weeks, Train_Large, Train_LargeMin, Train_Mid, Train_Small, Train_SmallMax, UAT_HighAdd, Unmapped. Data validations: Inputs B4 (Low,Medium,High), B5 (Low,Medium,High), B6 (Y,N), B7 (Onshore,Nearshore,Offshore); Scope A5:A504 list = In_Platforms; Scope E5:E504 list = Developer,Consultant,Change Management Consultant,Data Architect. Conditional formats: Summary C27:C30 (`C27<>"OK"` / `C27="OK"`); Calc B11 (`$B$11<>0`); Calc N37:N49 (`N37<0`); Matrix D3:BC5 one rule per phase name; Matrix D3:BC45 (`D$5>Total_Weeks`); Matrix D6:BC43 (`D6>0`); Matrix A6:C43 (`$BD6=0`). Key formulas: `Calc!B17 = IF(H_Max=0,0,IF(H_Max<=HrsPerFTE*SprintLen*Ladder_Max1,1,IF(H_Max<=2*HrsPerFTE*SprintLen*Ladder_Max2,2,3)))`; `Calc!B24 = IF(H_Max=0,0,SprintLen*MAX(INDEX(Ladder_Min,Lead_Builders),ROUNDUP(H_Max/(Lead_Builders*HrsPerFTE*SprintLen),0)))`; lane `I37 = IF(OR(H37<=0,Build_Weeks=0),0,MIN(BandMax,MAX(BandMin,ROUND((H37/Build_Weeks)/BandStep,0)*BandStep)))`; `J37 = IF(I37=0,0,MIN(Build_Weeks,MAX(1,ROUND(H37/I37,0))))`; `L37` tail only if `J37>=Build_Weeks-SprintLen+1`; ratio `I77 = IF(OR(D77=0,F77<=0),0,MIN(BandMax,MAX(BandMin,ROUND((E77*D77/F77)/BandStep,0)*BandStep)))`; `Matrix!D6 = IF(AND(D$5>=Calc!$G53,D$5<=Calc!$H53),Calc!$I53,0)+IF(AND(D$5>=Calc!$J53,D$5<=Calc!$K53),Calc!$L53,0)`; `BE6 = IFERROR(INDEX(Rate_Values,MATCH(A6,Rate_Roles,0)),0)`; `BF49 = BF45+BF48`.

### A.8 Edge cases
```
E1 4000 h lane: engine weeks=59 buildWeeks=34 builders=3 sprints=17 staffed=9355 · workbook weeks=59 staffed=8480 'Exceeds 52 weeks: extend Matrix'
E4 7 platforms x 100 h: engine build=700 staffed=2580 (7 SAs, 7 Developer rows) · workbook build=600 staffed=2130 unmapped=100
E0 CM-only 60 h: engine weeks=10 build=0 staffed=150 (Principal 50, TD 50, CM 50) · workbook weeks=10 staffed=150
E3 blank platform: engine warnings=BLANK_PLATFORM,MISSING_RATE staffed=650 · workbook unmapped=50 staffed=650
```

### A.9 Backend tests
```
$ cd backend && ../.venv/bin/python -m pytest tests/test_calculation.py tests/test_estimates.py tests/test_import_export.py tests/test_mcp_contract.py -q
332 passed in 9.91s
```
