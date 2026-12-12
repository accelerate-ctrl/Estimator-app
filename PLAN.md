# Zennify Estimator — Version 1 Build Plan

Status: **approved by the product owner on 2026-08-25** ("The plan is comprehensive and approved — build it in phases as you QA test the build"). The approval covered the section-9 approaches: the prototype evidence extracted from the asset embedded in the standalone HTML, GitHub Actions as the test CI, Terraform for the environments, and the handoff committed to the repository. Phase gates and outcomes are recorded in `BUILD_LOG.md`.

Sources read in full before writing this plan, in the prescribed order: `CLAUDE.md`, `FACTS_REGISTER.json`, `schema.sql`, `validation.sql`, documents 01, 04, 07, 06, 03, 02, `load_backend.py`, the three prototype reference files, and the source workbooks. All seven SHA-256 checksums in `handoff/sources/SHA256SUMS.txt` verify against the delivered files. Every number quoted below was re-verified directly against the real workbooks, not copied from the documents.

---

## 1. The data model, restated

### 1.1 The GSIM is a tree; the composite key is a catalogue address

Each of the 387 Scope Items carries exactly thirteen source fields. Three of them are not independent attributes — they are a path through the Capability Catalogue's hierarchy:

- **Platform** is the catalogue's **L3** level: a vendor platform such as Data Cloud. There are 10 of them.
- **Scope Item Group Name** is the catalogue's **L4** level: a feature area within that platform. There are 72 distinct (Platform, Group) pairs — the Platform is part of the node's identity, so "Financial Services Specific Configuration" under Marketing Cloud Next and under Salesforce Personalization is two distinct nodes.
- **Scope Item Template Name** is the leaf — the Scope Item itself, a level the catalogue does not have.

The triple (Platform, Group, Template) is unique across all 387 items and is the business identity. `SI_ID` (`SI-{ABBR}-{nnn}`, e.g. `SI-DC-037`) is the immutable surrogate; every other table references it. Both identities are unique constraints on `gsim.scope_item`. The table holds the 13 source fields plus technical metadata and **nothing else** — no capability, level, feature or offering column, and the acceptance tests assert that structurally.

The other ten fields: Description (required), Assumptions (188 legitimately blank), Estimating Factor (149 distinct free-text values, 13 blank, "Fixed Estimate" on 184 items), Role (6 values), Level 1/2/3 Hours (complexity tiers Low/Moderate/High, *not* catalogue levels; monotonic non-negative decimals, three non-integer values preserved), Scoping Guidance (109 blank), Scoping Questions (239 blank). Blanks stay NULL forever; they are reported by `dq` views, never filled.

### 1.2 Two reviewed bridges; everything else derived

People review exactly two things:

1. **`mapping.platform_l3_link`** — which catalogue L3 platforms a GSIM Platform *is*. Seeded with 61 PROPOSED rows covering 8 of the 10 platforms (Change Management and Data Migration have no L3 in v7.1, by decision).
2. **`mapping.group_l4_link`** — which catalogue L4 feature rows a Group covers, many-to-many. Seeded with 191 PROPOSED rows covering 69 of 72 groups, each row recording the items that witnessed it.

Every catalogue L4 row already carries its own L2 (`sub_cap_id`) and its L3 (`l3_id`). So once a Group is bridged, every item under it *inherits*: its L2 sub-capabilities, its L1 roll-up (the L1 key is derived from the L2 code prefix, e.g. `P4C1.4.2` → `P4C1.4`, because the source has no L1 identifier), its L3 justification, and — through `offref.offering_l2_link` (the catalogue's Tab 12, the *only* offering evidence) — its Productised Offerings.

`mapping.scope_item_feature_link` (637 PROPOSED rows for 360 items) is an optional per-item **narrowing**: an item may keep an approved *subset* of its Group's rows, never rows outside them. The effective-feature view resolves this: if an item has any approved own rows for the release, its effective set is the intersection of those with the Group's approved rows (`ITEM_SUBSET`); otherwise it inherits the Group's full approved set (`GROUP_INHERITED`).

None of L1, L2, L3 or offerings is ever stored on the item. They come only from the derived views: `mapping.v_scope_item_feature` → `v_scope_item_capability` → `v_scope_item_offering_derived` / `v_scope_item_offering` (approved EXCLUDE removed, approved INCLUDE added) → `v_scope_item_trace` (one row per published item for the current release — what cards, the trace panel and estimate-line attribution read).

### 1.3 The three filters are database functions

`mapping.filter_by_platform` (GSIM columns directly), `mapping.filter_by_capability` (L1, optionally narrowed to L2; the item's L3 is the justification, its L4 rows the evidence) and `mapping.filter_by_offering` each return **distinct** `si_id` over the same published set. The application calls them and displays what they return; it never re-implements them, which is why the rails always agree and counts never double through the many-to-many fan-out. Only APPROVED rows feed the capability and offering paths. No filter depends on L4 names or on Pillar — asserted by the acceptance tests against `pg_proc`.

### 1.4 Rules the database enforces; the API surfaces them

The database, not application code, enforces: composite-key uniqueness; hour ordering and non-negativity; override-needs-reason (`line_override_needs_reason` check); the group-bridge trigger (an L4 row whose L3 is not bridged to the Group's Platform is rejected; a Group row cannot be APPROVED while its Platform bridge is not APPROVED); the item-feature trigger (a row outside the item's Group bridge is rejected — narrowing never widens — and cannot be APPROVED before the Group row is); exactly one current catalogue release (partial unique index); the per-platform key counter advanced only under row lock by `gsim.next_si_id()`; and `govern.publish_candidate()` performing publication in one transaction. The API's job is to translate these database errors into the rule's own words (section 6.4), never to duplicate the enforcement or to be its only location.

### 1.5 "Seamless" publication

A candidate published under a Group with an approved bridge inherits capability and offerings the instant `publish_candidate()` commits — **zero per-item mapping rows are written**; inheritance is the Group view doing its work on the new row. Under an unbridged Group the function inserts a PROPOSED `NO_CAPABILITY_LINK` classification so the gap is visible on Data Quality. Change Management and Data Migration items (12) are `NO_CAPABILITY_LINK` by standing decision; 15 further delivery activities are seeded PROPOSED the same way (27 total).

### 1.6 Estimates never move

Adding a line copies all 13 source fields into `snap_*` columns and freezes capability and offering attribution into two attribution tables in the same transaction. Lines are read from snapshots, never from `gsim`; a later GSIM or bridge change never reprices or re-attributes a saved estimate. `estimate.line_resolved_hours()` is the whole of the version-1 rule: adjusted hours if present, else tier hours × quantity. Revisions supersede, never mutate; nothing is deleted. The `insight` schema appends an event for every change and exposes `insight.v_training_line` — one self-describing row per saved line with the owner pseudonymised (SHA-256) and no client name — so the collective store is a training dataset from day one.

### 1.7 Worked example, traced through the real data

Verified by reading the delivered workbooks and the prototype evidence directly (not quoted from the documents):

| Step | Real value |
|---|---|
| GSIM row | `SI-DC-037` — Data Cloud / Identity Resolution / "Identity Resolution Ruleset - Accounts & Households"; Role Consultant; hours 8 / 16 / 40; Estimating Factor "Fixed Estimate"; Assumptions blank (stays blank). Siblings in the Group: SI-DC-038, -039, -040 |
| Platform bridge | Data Cloud → 6 L3s in the prototype crosswalk, including **`L3-SF-DATA-CLOUD`** (Tab 4: Salesforce / Salesforce Data Cloud) |
| Group bridge | Identity Resolution → the L4 row "Calculated Insight for Identity Resolution & Unified Customer Profile" on (`P4C1.4.2`, `L3-SF-DATA-CLOUD`) — an exact catalogue feature-name match, witnessed by all four items SI-DC-037..040 |
| Inherited L2 | **`P4C1.4.2`** "Identity Resolution & Unified Customer Profile" (Pillar 4 Tab 2, status Active) |
| Derived L1 | **`P4C1.4`** "Master & Reference Data Management" (prefix of the L2 code; category `P4C1`) |
| L3 justification | **`L3-SF-DATA-CLOUD`** — on the L4 row, and bridged to Data Cloud by construction |
| Offerings | Tab 12 maps 7 offerings to `P4C1.4.2` (canonical P1 codes): OFF-DATA-MOD "Data Modernization & AI Platform", OFF-FSC-PLATFORM, OFF-AGENTIC-WORKFORCE, OFF-PERSONALIZED-ENGAGEMENT, OFF-DAO, OFF-FRAUD-COMP, OFF-PMI — **seven offerings**, exactly what document 01 §11 records for the published test item |
| Publication test | Data Cloud counter max is 57 → the validation candidate publishes as **`SI-DC-058`** and inherits all of the above with no mapping step |

**Differences from `01_ESTIMATOR_BACKEND_SCHEMA.md`: none found.** My restatement matches the document at every point I could verify against the schema and the real data. Two reading confirmations (not differences) I want on the record: (a) validation asserts identifiers match `SI-[A-Z]+-[0-9]{3}$` exactly (three digits) while the schema constraint allows 3+ digits — I read the constraint as deliberately future-proof for a platform passing 999 and will not "fix" either; (b) I read the narrowing view's semantics as intersection-with-Group when any own approved rows exist, as described in 1.2 — this matches the SQL and the validation narrowing test.

### 1.8 A discovery about the prototype evidence input (please confirm, Q1)

`load_backend.py` reads the prototype's `const DATA = {...}` script from a working path that is not part of the handoff (`/home/claude/proto/755636da….txt`). That file **is** in the handoff, but embedded: `reference/prototype_estimator_standalone.html` carries it as a gzip-compressed, base64-encoded asset under the key `755636da-b2d2-4d29-9de9-f9f229811a85`. I decoded it and verified it exactly matches the facts register: 387 items, 8 crosswalk platforms → 61 platform-L3 rows, 575 item links, 27 `svc=1` items. The seed pipeline will extract this script from the standalone HTML with a checksum-pinned extraction step (section 4.2). This is consistent with the rules: the prototype is never a *data* source for GSIM or catalogue content, but its mapping evidence is explicitly designated as the source of the PROPOSED bridge rows (TRD-DAT-012, prompt §3.7).

---

## 2. Technology choices

All constraints are accepted; no deviations from the mandated stack.

| Layer | Choice | Notes |
|---|---|---|
| Database | PostgreSQL 16 (Cloud SQL in cloud, `postgres:16` in Docker Compose locally and in CI) | As mandated |
| Backend | Python 3.12, FastAPI | As mandated |
| SQL access | **psycopg 3** with plain SQL (connection pool via `psycopg_pool`) | Chosen over SQLAlchemy Core: the database already *is* the API (views, functions, triggers); hand-written SQL keeps that visible. No ORM, no ORM-generated DDL anywhere. The seed loader keeps its original psycopg2 usage so its logic is untouched (CLAUDE.md: adapt paths, not logic) |
| Migrations | Plain `.sql` files applied in order by a ~100-line Python runner (`db/migrate.py`): each file in one transaction, recorded in a `public.schema_migrations` table (filename, sha256, applied_at) | Zero extra toolchain in the container; the runner is trivial and tested. If you prefer an off-the-shelf tool (golang-migrate / Flyway) say so — the migration files themselves are identical either way |
| Frontend | React 18 + TypeScript + Vite | As mandated. Built into the same container; FastAPI serves the static bundle and the API under `/api`; no separate front-end deployment (TRD-ARC-005) |
| Excel | `openpyxl` for SDW parsing and XLSX export | Pure-Python, no system deps |
| Container | Single multi-stage Dockerfile (Node build stage → Python 3.12 runtime), built by **Cloud Build**, promoted by tag (TRD-OPS-006) | As mandated |
| Tests | pytest + httpx for API contract tests; Playwright for the PRD-AC browser tests; `validation.sql` run verbatim via psql | |
| CI | **GitHub Actions** for the test pipeline (postgres:16 service container → migrate → seed → `validation.sql` → backend/contract/e2e tests). Cloud Build remains the *image* build/deploy path per the TRD | The TRD names Cloud Build for container builds but does not name a test-CI platform; the repository lives on GitHub, so Actions is the natural place for the merge gate. Deviation flagged as Q2 |
| Infra | Terraform for Development / Staging / Production (Phase 5) | Prompt allows "Terraform or gcloud"; Terraform keeps three near-identical environments honest. Preference check in Q3 |

---

## 3. Repository layout

```
/
├── CLAUDE.md                  # copied verbatim from handoff/CLAUDE.md (per handoff README)
├── PLAN.md                    # this document
├── BUILD_LOG.md               # created at Phase 0; every gate output recorded
├── RUNBOOK.md                 # end of v1: local start, deploy, sync, restore test, monthly snapshot
├── handoff/                   # the delivered package, committed bit-for-bit; read-only reference & source of record
├── db/
│   ├── migrations/            # 0001_schema.sql (byte-identical to handoff/database/schema.sql) + future numbered files
│   ├── migrate.py             # ordered runner with checksum ledger
│   └── bootstrap/             # environment-level SQL not in the schema of record: database roles & grants
├── seed/
│   ├── verify_sources.py      # sha256sum -c against handoff/sources/SHA256SUMS.txt; hard stop on mismatch
│   ├── extract_prototype_data.py  # decodes the embedded 755636da… script from the standalone HTML (checksum-pinned)
│   └── load_backend.py        # the reference loader, paths parameterised; logic unchanged
├── backend/
│   ├── app/
│   │   ├── main.py            # FastAPI app; serves /api + built frontend
│   │   ├── identity.py        # IAP header/JWT handling + local dev stub
│   │   ├── db.py              # psycopg pool, transaction helpers, DB-error → named-rule translation
│   │   ├── modules/           # one package per TRD module (section 5)
│   │   └── jobs/              # sync job, export worker, nightly insight stats — runnable as CLI entrypoints
│   └── tests/                 # unit + contract tests against the seeded database
├── frontend/                  # React + TS + Vite (src/screens per UI brief §5, tokens from §7)
├── e2e/                       # Playwright: PRD-AC-001..011
├── infra/                     # Terraform: dev/, staging/, prod/ (Phase 5)
├── docker-compose.yml         # postgres:16 + app for local development
├── Dockerfile
├── Makefile                   # db-reset = verify-sources → migrate → seed → validate; the daily loop
└── .github/workflows/ci.yml
```

---

## 4. Database build plan (Phase 0)

### 4.1 `schema.sql` → migrations without rewriting DDL

Migration `0001_schema.sql` is **byte-identical** to `handoff/database/schema.sql`. CI asserts `sha256(db/migrations/0001_schema.sql) == sha256(handoff/database/schema.sql)` so no rewrite can slip in. Splitting the file into per-schema migrations was considered and rejected: it adds transcription risk and buys nothing on a greenfield database. Any future DDL change is a new numbered migration file — and per CLAUDE.md is first proposed in this document and approved.

Database roles and grants (application role read-only on `capref`/`offref`, write elsewhere; sync role; read-only role; insight events append-only for the app role) are environment bootstrap (`db/bootstrap/`), not part of the schema of record — `schema.sql` contains no GRANTs and must not be edited to add them. Local compose and CI apply the same bootstrap so the read-only rules are tested from Phase 0, not discovered in the cloud.

### 4.2 Seed step from `load_backend.py`

The loader's logic is kept as delivered; only its wiring is parameterised:

1. `verify_sources.py` — verifies all seven checksums in `SHA256SUMS.txt`. Any mismatch or absent file stops the pipeline with a report (CLAUDE.md hard rule).
2. `extract_prototype_data.py` — locates asset `755636da-b2d2-4d29-9de9-f9f229811a85` inside `handoff/reference/prototype_estimator_standalone.html`, gunzips it to a scratch file, and asserts the extracted `DATA` matches the facts register (387 items, 61 crosswalk rows, 575 links, 27 `svc=1`) before the loader may read it.
3. `seed/load_backend.py` — the delivered loader with: paths pointed at `handoff/sources/` and the extracted prototype script; connection parameters from the environment; and its inline `cur.execute(open('schema.sql').read())` removed because migrations own DDL (a wiring change, not a logic change — every load/derivation statement stays as delivered). Its unresolved-witness output is written to the scratch directory and compared against the delivered `prototype_witness_unresolved.json` as an extra fidelity check.

Seeding writes: 387 GSIM rows (blanks preserved), release v7.1 with the four file checksums (136 L1 keys / 851 L2 / 24 aliases / 143 L3 / 5,358 L2-L3 pairs / 12,201 L4), 13 offerings + 52 aliases + 854 offering-L2 links, the PROPOSED prototype evidence (61 / 191 / 637 / 27), and the two rule versions. Nothing APPROVED; no invented estimate, user or offering.

### 4.3 `validation.sql` in CI

A workflow job on every push: start `postgres:16` → bootstrap roles → `db/migrate.py` → seed pipeline → `psql -v ON_ERROR_STOP=1 -f handoff/database/validation.sql` (the delivered file, unmodified) → a small checker fails the build if any check row reports `f`, any `FAIL:` notice appears, or any expected `PASS(n)` rejection notice is missing. The full psql output of the first green run is recorded in `BUILD_LOG.md` as the Phase 0 gate record; the same suite runs on every subsequent push (TRD-TST-007).

### 4.4 Local development database

`docker-compose.yml`: `postgres:16` with healthcheck + named volume; `make db-reset` runs the identical verify → migrate → seed → validate chain the CI runs. One pipeline, three consumers (local, CI, cloud environments).

---

## 5. Module plan (TRD-ARC-001 → document 01 §15)

One FastAPI package per module; all share the one database; reads are views/functions, writes are tables. "Audit" in the write column means `audit.audit_event`; estimate-changing modules also append `insight.estimate_event`.

| Module | Reads (views / functions) | Writes (tables) |
|---|---|---|
| Authentication & authorisation | IAP-asserted identity; `auth.app_user`, `auth.user_role`, `auth.app_role` | `auth.app_user` (upsert on sign-in), `auth.user_role` (admin), audit |
| GSIM catalogue | `mapping.filter_by_platform/capability/offering` (via the functions), `mapping.v_scope_item_trace`, `v_scope_item_capability`, `v_scope_item_feature`, `gsim.platform/scope_item_group/role/estimating_factor`, counts computed in SQL | none |
| Capability reference synchronisation | staged Pillar files, `capref.*`, current release | `capref.capability_release`, `release_source_file`, `l1_capability`, `l2_subcapability`, `l2_alias`, `l3_platform(+variant)`, `l2_l3_link`, `l4_feature`, `capability_sync_run/issue`; `mapping.*` STALE transitions; audit |
| Capability linkage | `dq.v_pending_review`, `mapping.platform_l3_link`, `group_l4_link`, `scope_item_feature_link`, `capref.l4_feature` | status transitions on those three tables + `mapping.scope_item_classification` (CAPABILITY domain), audit |
| Offering synchronisation | offering tabs of the four files, `offref.*` | `offref.productised_offering`, `offering_alias`, `offering_l2_link`, `offering_sync_run`; audit |
| Offering linkage | `mapping.v_scope_item_offering_derived`, `v_scope_item_offering` | `mapping.scope_item_offering_exception`, `scope_item_classification` (OFFERING domain), audit |
| Estimate management | `estimate.estimate/estimate_revision/estimate_line`, `mapping.v_scope_item_trace` (at add-time only) | `estimate.estimate`, `estimate_revision`, `estimate_line`, `estimate_line_capability_attribution`, `estimate_line_offering_attribution`; `insight.estimate_event`; audit |
| Effort resolution | `estimate.line_resolved_hours()` | `estimate.estimate_line.resolved_hours` (during calculate) |
| Calculation seam | lines of the revision, `estimate.calculation_rule_version` | `estimate.calculation_run`, `calculation_result` (v1 columns only; v2 columns stay NULL); insight event |
| Import | `gsim.scope_item` (matching), `estimate.import_job/import_row` | `estimate.import_job`, `import_row`; on confirm: lines + attribution as Estimate management; audit |
| Export | `estimate.calculation_result`, lines + attribution | `estimate.export_job`, file to storage; audit |
| Custom Scope Item governance | `govern.scope_item_candidate/candidate_review`, group capability profile (Group's approved rows + sibling share), dq checks | `govern.scope_item_candidate`, `candidate_group_l4_proposal`, `candidate_review`, `publication_event` via `govern.publish_candidate()` (which also writes `gsim.scope_item`, counter, classification, line link, audit) |
| Data quality | the nine `dq.*` views | none |
| Audit | `audit.audit_event` | `audit.audit_event` (every mutating module appends) |
| Insight events & statistics | `insight.v_training_line`, `estimate_event` | `insight.estimate_event` (from estimate modules), `scope_item_usage_stats`, `scope_item_cooccurrence`, `pattern_change`, `dataset_snapshot` (jobs); never writes `gsim` |

Storage abstraction: one small interface with a local-filesystem implementation (dev/CI) and a GCS implementation (cloud) for SDW uploads, exports and dataset snapshots — the bucket names and signed-link behaviour of TRD-EXP-001 attach in Phase 5 without changing module code.

---

## 6. API plan (TRD §6)

Internal REST under `/api`, OpenAPI generated by FastAPI and committed as a build artifact. Conventions applied to every endpoint, then the endpoint tables.

**Permissions** — enforced per document 01 §12.1 by a role dependency resolved from `auth.user_role`; a denial returns 403 with a safe message and no data (TRD-API-003). Reads of scope items / capabilities / offerings / trace: all roles. Estimates: owner (plus Estimate Approver and Administrator for visibility and approval). Candidate approve/publish: GSIM Steward, Administrator. Bridge approvals: Capability Mapping Reviewer / Administrator (propose: + GSIM Steward). Offering exceptions/classifications: Offering Mapping Reviewer, Administrator. Sync + role administration: Administrator. Audit: Auditor, Administrator.

**Idempotency (TRD-API-001)** — natural keys or client-supplied UUIDs; no extra tables (which would need a DDL change): create-estimate/revision/line accept a client-generated UUID primary key (retry hits the PK and returns the existing resource); revisions also carry the natural key `(estimate_id, revision_no)`, lines `(revision_id, line_no)`; status transitions (submit, approve, bridge approve/reject) are idempotent state machines — repeating returns the current state; `publish` of an already-PUBLISHED candidate returns its existing `si_id`; import confirm is guarded by `import_job.status`; calculate always records a new run but the input hash proves identical inputs (TRD-CAL-003).

**Audit (TRD-API-002)** — every mutating endpoint appends `audit.audit_event` (actor from IAP, action verb, entity, id, detail) in the same transaction; estimate mutations also append the matching `insight.estimate_event` type.

**Conflicts (TRD-API-004)** — see 6.4: database violations become named errors carrying the rule's own words.

### 6.1 Read endpoints (Phase 1)

| Endpoint | Backing |
|---|---|
| `GET /api/me` | identity + roles |
| `GET /api/reference/release` | current `capref.capability_release` (header badge) |
| `GET /api/scope-items?platform=&group=&l1=&l2=&offering=&q=` | the three filter functions (mutually exclusive rail params) intersected with search over template/description/guidance/questions; returns items from `v_scope_item_trace` + distinct counts computed in SQL (TRD-API-005) |
| `GET /api/scope-items/{si_id}` | `v_scope_item_trace` |
| `GET /api/scope-items/{si_id}/capabilities` | `v_scope_item_capability` (L2 rows with L1, L3 justification, evidence features, basis) |
| `GET /api/scope-items/{si_id}/offerings` | `v_scope_item_offering` (+ alignment, display order) |
| `GET /api/capabilities/l1` / `GET /api/capabilities/l1/{l1_key}/l2` | `capref` reference + distinct item counts via `filter_by_capability` |
| `GET /api/capabilities/l2/{sub_cap_id}/scope-items` | `filter_by_capability(release, l1, l2)` |
| `GET /api/offerings` / `GET /api/offerings/{id}/scope-items` | `offref` + `filter_by_offering` |
| `GET /api/data-quality` | the nine `dq.*` views with counts |

### 6.2 Estimate endpoints (Phase 2)

| Endpoint | Behaviour highlights |
|---|---|
| `POST /api/estimates`, `GET /api/estimates`, `GET /api/estimates/{id}`, `POST /api/estimates/{id}/archive` | owner-scoped; archive hides, never deletes |
| `POST /api/estimates/{id}/revisions` | creates revision N+1, supersedes the previous non-terminal revision in the same transaction; carries release/rule in force |
| `PUT /api/revisions/{id}/settings` | deal settings; SETTINGS_CHANGED event |
| `POST /api/revisions/{id}/lines` | copies the 13 fields into `snap_*` and freezes both attribution tables **in one transaction** from `v_scope_item_trace`; LINE_ADDED event |
| `PATCH /api/lines/{id}` / `DELETE` | tier / quantity / deal assumptions / override(+reason); the override-without-reason check surfaces as `OVERRIDE_NEEDS_REASON`; per-field events |
| `POST /api/revisions/{id}/validate` | warnings: blank Estimating Factor, custom lines, overrides (TRD-CAL-004); blocking only for a missing value a confirmed rule requires |
| `POST /api/revisions/{id}/calculate` | rule `v1-hours-only`: resolve each line via `estimate.line_resolved_hours()`, aggregate by role and platform; run recorded with sha256 of the canonical validated-input snapshot (sorted, whitespace-free JSON of line snapshots, configs and settings + rule version) — same input ⇒ same hash; v2 columns stay NULL |
| `POST /api/revisions/{id}/submit` / `/approve` | status machine; approve restricted to Estimate Approver/Admin; approved ⇒ immutable |
| `POST /api/revisions/{id}/export` | requires a run; writes XLSX (Full Estimate + reserved Phases sheet), records `export_job`, returns signed/expiring link (local: time-limited token route) |
| `POST /api/imports` → `GET /api/imports/{id}` → `POST /api/imports/{id}/confirm\|reject` | prototype parse semantics exactly (sheet containing "scope" else first; "Platform" header in first 20 rows; match Platform+name then name-only; leading "new" stripped; override detected when worksheet hours differ from tier×qty); nothing written to the revision until confirm |

### 6.3 Governance endpoints (Phase 3)

| Endpoint | Behaviour highlights |
|---|---|
| `POST /api/candidates`, `GET`, `PATCH`, `POST /submit` | 13 user-supplied values, blanks stay blank; duplicate-composite-key and possible-existing-id checks recorded on the candidate |
| `POST /api/candidates/{id}/review` (approve / return / reject) | GSIM Steward; `candidate_review` row + audit |
| `POST /api/candidates/{id}/publish` | calls `govern.publish_candidate()`; response carries the new `si_id` and inherited-linkage or NO_CAPABILITY_LINK outcome |
| `GET/POST /api/mapping/platform-links`, `/group-links`, `/item-feature-links` + `POST …/approve\|reject` | propose + review; trigger violations → named errors; every decision audited |
| `GET/POST /api/mapping/classifications`, `/offering-exceptions` + approve/reject | offering review flow F12 |
| `POST /api/sync/capability`, `/api/sync/offering`, `GET /api/sync/runs`, `GET /api/sync/runs/{id}` | Administrator; triggers the Cloud Run job (locally: the same CLI in-process); impact report on the run record |
| `GET /api/audit?actor=&action=&entity=&from=&to=` | Auditor/Admin |
| `GET/PUT /api/admin/users/{id}/roles` | Administrator |

### 6.4 Database rule violations → named errors

A single translation layer around every write maps PostgreSQL errors to stable error codes with the rule spoken in its own words (UI brief §6: "shown as the rule, not as a code"):

| Database signal | API error (HTTP 409 unless noted) |
|---|---|
| unique `scope_item_natural_key` / publish duplicate check | `DUPLICATE_COMPOSITE_KEY` — "A Scope Item with this Platform, Group and Template already exists" |
| check `line_override_needs_reason` | `OVERRIDE_NEEDS_REASON` (422) — "An hours override requires a reason" |
| trigger: L4 not bridged to platform | `L3_NOT_BRIDGED_TO_PLATFORM` — the trigger's message verbatim, e.g. "this L4 feature sits on Salesforce Financial Services Cloud, which is not bridged to Data Cloud" |
| trigger: approve group row before platform bridge | `PLATFORM_BRIDGE_NOT_APPROVED` |
| trigger: item row outside its Group bridge | `ITEM_LINK_WIDENS_GROUP` — "an item cannot be linked wider than its Group" |
| trigger: approve item row before group row | `GROUP_BRIDGE_NOT_APPROVED` |
| check `scope_item_hours_monotonic` (also candidate check) | `HOURS_NOT_MONOTONIC` (422) |
| `publish_candidate`: not APPROVED | `CANDIDATE_NOT_APPROVED` |
| `next_si_id`: unknown platform / no counter | `PLATFORM_KEY_COUNTER_MISSING` (500, alerts — should not occur) |
| one-current-release unique index | `RELEASE_ALREADY_CURRENT` |
| superseded/approved revision write attempt (status guard) | `REVISION_IMMUTABLE` |
| unknown-role/permission failure | 403 `FORBIDDEN` (safe message, no data) |

Translation is by constraint/trigger name where PostgreSQL provides it and by the trigger's `RAISE` text otherwise; contract tests pin each mapping (TRD-TST-004).

---

## 7. UI plan (document 02)

Same shell as the prototype — left navigation with role-based visibility, persistent header with current release and estimate context — with the three-pane catalogue workspace (rail column / results grid / trace panel), four rails, cart, settings drawer and results screen kept, and the prototype's data-source mistakes not repeated: no embedded data copy (everything from the API), no localStorage persistence (the database is the store), no mock sign-in (IAP; local stub only in dev), no random `SIC-` keys (governed candidates), no sample rates or financial figures (panel present, disabled, labelled version 2), no filled blanks or truncated text (verbatim fields with blank markers).

| Screen (brief §5) | Endpoints |
|---|---|
| Sign-in / access denied | IAP; `GET /api/me` |
| My Estimates | `GET /api/estimates` (latest revision, status, scope hours of latest run) |
| Scope Catalogue — Platform / Capability / Offering rails | `GET /api/scope-items?...`, `GET /api/capabilities/l1(...)`, `GET /api/offerings` — counts always the API's distinct counts |
| Sales Play rail | static reserved message (table exists, empty) |
| Scope Item card + trace panel | `GET /api/scope-items/{id}` + `/capabilities` + `/offerings` — Source ("From the GSIM", 13 fields verbatim, blank markers) separated from Capability (L1→L2, Justification = L3, Evidence = features, basis, release) and Offerings (display order, alignment, exceptions, classification) |
| Estimate workspace: cart, line editor, settings drawer | estimates/revisions/lines/settings endpoints; override field reveals mandatory reason; inline validation warnings |
| Custom line + Add to GSIM | `POST /api/candidates` (+ group-bridge proposal picker for new Groups) |
| Results | `POST /calculate`, run id + rule version + input hash displayed; financial panel disabled, "Available in version 2"; Export enabled once a run exists |
| Imports | imports endpoints; preview table with per-row match method; overrides need a reason before confirm |
| GSIM Administration | candidates queue + review + publish |
| Capability Mapping Review | three tabs (Platform / Group / Item links) over `GET /api/mapping/*` + `dq.v_pending_review`; locked rows show the prerequisite rule |
| Offering Mapping Review | derived offerings + exceptions + classifications endpoints |
| Data Quality | `GET /api/data-quality`, each card linking to its resolution screen |
| Reference Synchronisation | sync endpoints: releases, checksums, runs, impact report |
| Audit | `GET /api/audit` with filters |
| Settings | `GET /api/me` (roles read-only) |

Design tokens from brief §7 as CSS custom properties; DM Sans; badges per the brief; WCAG AA contrast; keyboard reachability; desktop-first with the documented narrow-screen degradations.

---

## 8. Vertical slice and phase gates

### 8.1 The vertical slice (proves the foundation before Phase 2 closes)

An automated end-to-end test on the seeded database, with the Data Cloud platform bridge, the Identity Resolution group bridge and the classification set approved inside a test fixture (test transaction — approval in production remains a human act):

1. `SI-DC-037` returned by all three filters — Platform (Data Cloud / Identity Resolution), Capability (L1 `P4C1.4` → L2 `P4C1.4.2`), Offering (e.g. OFF-DATA-MOD) — with the identical trace each way.
2. Added to an estimate: 13 fields snapshotted, attribution frozen (L2 `P4C1.4.2` / L1 `P4C1.4` / L3 `L3-SF-DATA-CLOUD`; the 7 offerings); tier Moderate, quantity 3 ⇒ resolved hours = 16 × 3 = **48**.
3. Calculated with `v1-hours-only`: run recorded with input hash; result carries hours by role (Consultant) and platform (Data Cloud).
4. Saved as revision 1; a GSIM value changed underneath in the test; reopen shows the saved values bit-for-bit.
5. Revision 2 created, revision 1 SUPERSEDED; recalculated; both retained and reproducible.
6. A custom line promoted to a candidate under Data Cloud / Identity Resolution, approved, published: receives **`SI-DC-058`**, inherits L1/L2/L3 and the seven offerings with zero mapping steps.

### 8.2 Phase gates (each recorded in `BUILD_LOG.md` before the next phase starts)

| Phase | Gate |
|---|---|
| **0 — Database** | `validation.sql` passes end-to-end on a fresh database: all section-A fidelity checks true; the four section-B rejections fire; section-C convergence passes in the simulated-approval transaction (69 groups, 375 items with capability, 342 with offerings, 1,188 pairs); publication yields `SI-DC-058` and rolls back; section-D insight checks pass. Full psql output into `BUILD_LOG.md`; suite wired into CI permanently |
| **1 — Backend foundation** | Contract tests green against the seeded database; IAP identity + local stub + `auth.app_user` upsert + role enforcement proven; with all proposed bridges approved in a test transaction, the capability and offering endpoints return exactly the sets `validation.sql` predicts (375 / 342), all counts distinct and database-computed |
| **2 — Estimates** | The vertical slice above, plus: identical reopen after an underlying GSIM change; same input ⇒ same input hash; override without reason refused with `OVERRIDE_NEEDS_REASON` naming the rule; one saved line ⇒ exactly one `insight.v_training_line` row, owner pseudonymised; import preview/confirm semantics and export job recorded |
| **3 — Governance** | Flows F10–F14 covered by end-to-end tests; re-running the sync job on the same four files produces zero changes; a candidate under a bridged Group inherits linkage, under an unbridged Group is classified; every decision audited; stale-marking demonstrated |
| **4 — Interface** | PRD-AC-001 … PRD-AC-011 pass as Playwright tests against the seeded database with fixture-approved bridges |
| **5 — Google Cloud** | The migrate + seed pipeline runs against the Development Cloud SQL instance and `validation.sql` passes there; IAP, jobs, scheduler, buckets, secrets, registry, build and the two alert policies stand as per document 01 §13 |

---

## 9. Version 1 corrective plan (2026-08-26, supersedes the earlier sections 9 to 11)

The build reached its six phase gates and is deployed, but a review with the
product owner found the linkage model, the interface and the plan itself to be
wrong in ways the gates could not catch: the gates tested that the build matched
the schema of record, and the schema of record itself carries the defect. This
section replaces the earlier "open questions" (which stated that no DDL change
was proposed — no longer true), the remaining-work analysis and the first
correction note. It is the plan of record for version 1.

### 9.1 What the QA found

Measured on a pristine seed with every seeded bridge approved, and against the
prototype (`handoff/reference/prototype_estimator_standalone.html`, SHA-256
`25af65ee…`, byte-identical to the file the product owner supplied).

| # | Finding | Evidence | Severity |
|---|---|---|---|
| Q1 | The linkage binds **Group → catalogue L4 feature**, so every item in a Group inherits the Group's union of sub-capabilities | 3.2 sub-capabilities per item, identical within a Group; SI-AGF-001 carries 9 where the source evidence gives 1 | **Blocking** |
| Q2 | The source evidence is per item and finer than the model can express | 575 item→sub-capability rows, 1 to 3 per item (avg 1.49); **35 of 72 Groups** contain items whose sets differ | **Blocking** |
| Q3 | The join runs through the catalogue's *feature* vocabulary, which does not name-join with the GSIM's | schema comment: 5 of 72 Group names match a feature name exactly | **Blocking** |
| Q4 | Service activities cannot be designated when a Scope Item is added; the seed can only infer them | 27 items carry `svc=1` in the source; the interface has no equivalent of the prototype's "Service activity · no binding" | High |
| Q5 | The Group tab of Capability Mapping Review defaulted its filter to "Data Cloud", hiding 191 bridges behind one platform | `useState("Data Cloud")` | High — **fixed** |
| Q6 | The five deal settings were presented as application settings rather than as the step before the full estimate | prototype: Proceed → Project settings → "Calculate full estimate" | High — **fixed** |
| Q7 | The interface added surfaces the prototype does not have (governance rail, extra toolbar actions) and omitted controls it does have | see 9.5 | High |
| Q8 | Navigation is incomplete: no back affordance on several screens | prototype has "← My estimates" on build, "← Edit scope" and "My estimates" on results, "sign out" on home | High |
| Q9 | 12 Scope Items carry no capability | Change Management (11) + Data Migration (1); the catalogue's 143 L3s are technology platforms and contain neither | Accepted exception |
| Q10 | 33 Scope Items carry a capability but no offering — **my finding was wrong** | the catalogue maps offerings **two ways**, and the seed reads only one: Tab 12 maps an offering to sub-capabilities (854 rows, 458 of 851 L2s), and Tab 10 declares each offering's own **`L3_Platforms_Used`** (173 offering-to-L3 pairs over 64 L3s), which the loader names in its column list and then discards. Using both, offering coverage rises from 343 to **377 of 387**, and the only items left are the twelve whose Platform has no L3 at all | **Blocking** — S8 |
| Q11 | Estimates are already private per owner and already accumulate in one store for the intelligence layer | `owner_user_id` filter; `insight.v_training_line` | Correct as built |
| Q12 | Authentication is enforced but was invisible; there was no front door | IAP assertion verified per request | Fixed |

### 9.2 The corrected linkage model

The GSIM's own hierarchy occupies the catalogue's levels: **Platform is the L3
level, Scope Item Group is the L4 level, the Scope Item Template is the leaf.**
The two vocabularies never have to agree, because nothing joins on a name.

| Element | Role | Where it comes from |
|---|---|---|
| Scope Item → **L2 sub-capability** | **the binding**, 1..n per item | reviewed; seeded from the 575 item-level evidence rows |
| **L1 capability** | roll-up of the bound L2 | catalogue, derived |
| **L3** | the **justification** the binding rests on; must be one of the item's Platform's bridged L3s | catalogue + `mapping.platform_l3_link` (unchanged) |
| **L4 features** | the **evidence** displayed for a binding: catalogue features under (L2, L3) | catalogue; never a join key |
| **Offerings** | the item's own L2s through the catalogue's Offering matrix | catalogue, derived |
| **Group default binding** | what a newly published item inherits when it has no binding of its own | reviewed, per Group |
| **Designation** | `PLATFORM_BUILD` binds to capabilities; `SERVICE_ACTIVITY` deliberately binds to none and reaches no offering | set when the item is proposed |

### 9.3 Schema change register

The earlier statement that no DDL change was proposed is withdrawn; so, after
building Stage A, is most of the change list that replaced it. Measuring the
database rather than reasoning about it showed that the binding the plan wanted
to introduce **already exists**: `mapping.scope_item_feature_link` carries 637
rows that narrow an item onto the subset of its Group's L4 features that names
it, and they were left PROPOSED by the seeding script, so every item inherited
its whole Group. Approving them is the fix. The five tables, triggers and view
replacements below are therefore withdrawn — a second binding table would have
duplicated a working one, and duplicating it was the reason the earlier plan
read as a redesign rather than a correction.

What version 1 actually required is **S4** (still open) and **S8** (built,
applied as two migrations because PostgreSQL refuses to use an enum label in
the transaction that adds it).

| # | Change | Status | Reason |
|---|---|---|---|
| S1 | New `mapping.scope_item_l2_link` | **withdrawn** | `scope_item_feature_link` is the binding; each row's L4 resolves to exactly one (L2, L3), so the item's sub-capability is already per-item. Approved, average sub-capabilities per item falls 3.18 → **1.75** and 29 of 69 groups carry differing sets |
| S2 | New `mapping.group_l2_link` | **withdrawn** | `group_l4_link` is already the Group default a published candidate inherits; AC-008 proves a new item is linked the moment it is saved |
| S3 | New trigger `trg_check_l2_binding` | **withdrawn** | `mapping.trg_item_link_within_group` already refuses a row outside the item's Group bridge (AC-005, error `ITEM_LINK_WIDENS_GROUP`) |
| S4 | Admit `SERVICE_ACTIVITY` as a capability classification | **no DDL needed — built** | `mapping.scope_item_classification.classification` is free text with the vocabulary in a comment, not a CHECK. The designation is recorded there, and both derived views honour it (S10). The 12 Change Management / Data Migration items keep the classification they carry today; reclassifying them is a review decision, so it belongs to Stage D |
| S5 | Replace `v_scope_item_capability` / `v_scope_item_feature` | **withdrawn** | both already derive from the narrowing rows and fall back to the Group only where an item has none — the inheritance AC-008 depends on |
| S6 | Retire `group_l4_link` and `scope_item_feature_link` from the rails | **withdrawn** | they are the rails |
| S7 | Unchanged: `platform_l3_link`, the offering exceptions, every `estimate.*`, `govern.*`, `auth.*`, `audit.*`, `dq.*` and `insight.*` object | unchanged | the defect was confined to one edge and one unread source tab |
| S8 | **New** `offref.offering_l3_link (release_id, offering_id, l3_id, source_file)` seeded from Tab 10 `L3_Platforms_Used`, and `mapping.v_scope_item_offering` extended to union the two catalogue paths, each row naming its basis | **built** — `db/migrations/0002_offering_basis_values.sql` (enum labels `CATALOGUE_L3`, `PLATFORM_DECLARED`) and `0003_offering_platform_link.sql` | Q10: an offering states the platforms it is delivered on; the loader read only Tab 12, which is why capabilities appeared to have no offering |

| S9 | **Alter** `govern.scope_item_candidate` — add `designation` (`PLATFORM_BUILD` \| `SERVICE_ACTIVITY`, checked) | **built** — `db/migrations/0004_candidate_designation_and_bindings.sql` | The prototype's form asks for it and §9.2 gives it meaning; the candidate is where it belongs, because the GSIM keeps its 13 supplied fields and nothing else |
| S10 | **New** `govern.candidate_l4_binding`, and `govern.publish_candidate()` replaced to apply it; `mapping.v_scope_item_feature` and `mapping.v_scope_item_offering` exclude an item classified `SERVICE_ACTIVITY` | **built** — same migration | The 1–6 sub-capabilities a proposer picks become the published item's **own** narrowing rows (PROPOSED, for a reviewer), instead of leaving every new item to inherit its whole Group. Without the view change a service activity published into a bridged Group would inherit that Group's capabilities, and — through the platform-declared path added in S8 — collect every offering its Platform is delivered on |

| S11 | **New** `mapping.group_review (platform_name, group_name, release_id, verdict, note, reviewed_by, reviewed_at)` and `dq.v_groups_awaiting_review` | **built** — `db/migrations/0005_group_review.sql` | Stage D is accepted on "every Group has been looked at once", and `reviewed_by` on the linkage rows cannot answer that: the bulk approval stamps all 889 of them without reading one. Only a person opening a Group writes here. Keyed per release, so a Group returns to the worklist when the catalogue moves under it |
| S12 | **New** `govern.scope_item_deletion` — the thirteen source fields of a permanently deleted item, the linkage removed with it, the reason and the account; `roles.sql` revokes `UPDATE`/`DELETE` on it from `estimator_app` | **built** — `db/migrations/0006_scope_item_deletion.sql` | Retiring an item needed no DDL (`lifecycle_status` already carries `RETIRED` and every view reads `PUBLISHED` only). A permanent deletion takes the row, and with it the answer to "what was SI-XXX-000, and who decided it should go?" — which a governed catalogue has to keep. Nothing else changed: mapping an item by hand writes the `mapping.scope_item_feature_link` rows that already existed, and the item is still never linked wider than its Group |

S8's second path is deliberately a **fallback, not a peer**: the sub-capability
matrix is the primary evidence, and an offering's platform declaration speaks
only for an item the matrix does not reach at all. Without that guard the two
paths together produced 3,604 item×offering pairs against the register's 1,188;
with it, section C reports 1,518 pairs over 375 items, and section C2 (per-item
narrowing approved) reports 1,282 pairs over the same 375 items — **329 reached
through the matrix, 46 reached only through the platform declaration, and none
left with a capability but no offering.**

`validation.sql` is amended in the same change. Section C is unchanged and still
proves inheritance; a new **section C2** approves the narrowing rows as well and
asserts the per-item numbers above, that `SI-AGF-001` binds to exactly
`P4C2.7.4` via `L3-SF-AGENTFORCE`, that no narrowed item reaches outside its
Group's approved rows, and that every offering row names the catalogue path it
came from. Both sections roll back.

### 9.4 Estimates, and the intelligence layer they feed

Already correct and unchanged by the above; recorded here because it is a
requirement in its own right. Every estimate lives in the one database, owned by
the person who built it (`estimate.estimate.owner_user_id`), private to them —
listing anyone else's requires the Estimate Approver or Administrator role.
Every saved line keeps its 13-field snapshot and frozen attribution, so a
revision reopens exactly as saved.

`insight.v_training_line` is the estimation-function training set: one row per
saved line carrying the pseudonymised owner, the snapshot, the chosen tier and
quantity, whether the hours were overridden and whether a reason was given, the
resolved hours, the five deal settings, the catalogue release, the rule version,
and the line's sub-capability and offering attribution. `insight.dataset_snapshot`
registers each export with its row count, checksum and source release, so a
model can always name the data it was trained on. Nothing further is needed in
version 1; the models themselves are version 2.

### 9.5 Interface: the prototype, and one admin layer

The prototype is the specification. The only addition is an administrative
layer; everything else matches it screen for screen. Controls verified against
the extracted template.

**Screens and their navigation**

| Screen | Chrome | Navigation out |
|---|---|---|
| Sign in | split panel: pitch left, account gate right | Google sign-in; "Back" from the account chooser |
| Home | 48px bar: wordmark, ESTIMATOR, address, **sign out** | New estimate · Import SDW… · Open an estimate |
| Build | 44px bar: **← My estimates**, wordmark, address; then the estimate bar | ← My estimates · View full estimate (when one exists) · Proceed to full estimate → |
| Project settings | modal over Build, five rows of option pills | **Calculate full estimate** · Cancel |
| Full estimate | 48px bar: **← Edit scope**, title, Export to Excel, Save, **My estimates** | ← Edit scope · My estimates |
| Administration *(added)* | reached from the Home bar, Administrator and Steward only | back to Home from every page |

**Build screen, control by control**: facet pills (Platform · Capability ·
Offering · Sales Play reserved); the rail; search with Clear; item cards with
the L1/L2/L3 hour chips, Add with quantity, and an inline "▸ Traceability"
expander showing the capability address and derived offerings; the Estimate
lines panel with **+ Custom (this estimate)** and **+ Add to library**;
collapsible lines with complexity pills, quantity stepper, deal assumptions,
adjusted hours with its mandatory reason, **↑ Add to shared library** and
Remove; the fixed scope bar with SCOPE TOTAL, hours by role, line count and
Proceed.

**Add to library form**: platform, group, template name, description,
assumptions, estimating factor, unit label, role, the three hour levels, the
**designation** (Platform build · maps to capabilities / Service activity · no
binding), the sub-capability picker restricted to the platform's legal set with
**Use group defaults**, the derived offerings shown as they are computed, and
"Also add it to this estimate".

**The admin layer holds**: add a Scope Item to the library and the candidate
queue; Capability Mapping Review; Offering Mapping Review; Data Quality;
Reference Synchronisation; Audit; Access administration. Nothing governed
appears anywhere else in the application.

**Removed**: the governance menu in the top bar, the Validate / Export / New
revision / Submit toolbar, and the standalone Settings button. Each moves to
where the prototype puts it, or into the admin layer.

### 9.6 Delivery sequence — the bare minimum first

No improvement is started until the phase before it is accepted.

| Stage | Contents | Accepted when |
|---|---|---|
| **A · Linkage** | **done.** S1–S3, S5 and S6 withdrawn (the binding already existed); S8 built as migrations 0002 and 0003; the 135 offering-to-L3 declarations loaded from Tab 10; the 637 item narrowing rows approved through the reviewed bulk approval; `validation.sql` section C2 added | a fresh `make db-gate` passes; per-item bindings average **1.75**, not 3.18; 375 items carry a capability; **every item with a capability carries an offering** (329 via the matrix, 46 via the platform declaration, 0 without); 29 of 69 groups carry differing sets; 91 contract tests and 13 acceptance tests pass |
| **B · Interface parity** | **done.** The build screen in the prototype's two bars, with View full estimate and the estimate's own name and client; Project settings as option pills ending in Calculate full estimate; the Add-to-library form complete with its designation, its legal-set picker, Use group defaults and its computed offerings; Import SDW on Home; Show more on the catalogue; the Validate / Export / New revision / Submit toolbar moved to the full estimate where a revision is finished; a way out of every screen | every control in §9.5 present and reachable; AC-014 exercises the library form end to end; 16 acceptance tests and 106 contract tests pass |
| **C · Admin layer** | **done.** One Administration entry point holding all seven governed screens, role-gated in the bar, on the index and at every route; the governance menu gone; the standalone Settings screen gone (the account and its roles are named on the landing and on the Administration index); adding to the shared library restricted to GSIM Steward and Administrator at the API as well as in the interface | AC-012: an Estimator sees no entry point, is refused at every governed route, is not offered the library, and is refused at the API when they ask for it directly. AC-013: all seven screens reachable from the one entry point, each with a way back |
| **D · Review the seeded bindings** | **done.** The bulk approval stays and is gated — `approve_seeded_bridges.sh` refuses to write unless R1 (no narrowing row outside its Group's approved bridge), R2 (no row off the current release) and R3 (no item narrowed to nothing) all pass, and it now ends its report with the number of Groups nobody has looked at. On top of it, **Capability Mapping Review opens on a By Group worklist**: one Group at a time, its Platform's L3 bridges as the justification, its L4 rows as the evidence with the catalogue's own feature names, customization level and reference URL beside each, and every item with what it actually ends up carrying. A reviewer confirms the Group or records a correction — and a correction without a note is refused. Progress is a number on the screen | 9 contract tests and AC-017. The decisive one: with every seeded row APPROVED, all 72 Groups still read as awaiting review — approving is not looking |
| **E · Improvements** | **done.** The pattern-change queue (the nightly job always detected them; nothing read them, so nobody could act on one); performance budgets measured in CI the way production runs, which found and fixed a 1.67s Offering rail and an 18s catalogue after a bulk approval; Staging and Production promoted by digest rather than rebuilt | 17 of 17 interactions inside their budget on every CI run, printed; 9 contract tests and AC-018 for the queue; `release.sh --promote-from` moves the tested image, pinned to its digest |

**One deliberate departure from §9.5.** The full-estimate bar carries *Export to
Excel*, *← Edit scope* and *My estimates*, but no *Save*. In the prototype the
estimate lives in the browser, so Save is what writes it; here every change is
written when it is made and a saved revision is never edited. A Save button
would either do nothing or imply the rest was unsaved, so the build bar says
"every change is saved as you make it" instead, and the estimate's name and
client are editable in place.

### 9.6b Changes made before Stage D (product owner, 2026-08-27)

| Change | What was done |
|---|---|
| **The admin layer is the Administrator's, not everyone's** | `identity.GOVERNED = ("ADMIN",)` is the one gate. Every governed endpoint reads it, and `ADMIN_AREAS` in the interface is gated the same way. A GSIM Steward, a Capability or Offering Mapping Reviewer, or an Auditor who is not also an Administrator now reaches **nothing** — not the queue, not a decision, not the shared library. The seven other role codes stay in `auth.app_role` and are still recorded on accounts: they are the vocabulary for delegating parts of the layer in version 2, and they open nothing on their own today. The first Administrator is granted at deployment with `infra/scripts/grant_roles.sh <project> <email> ADMIN`. |
| **A real navigation bar** | One bar on every screen: the wordmark goes home, named links for My estimates · Scope catalogue · Administration (the last only for an Administrator) light up where you are, and an account menu holds who you are, what your account may do, and the way out. Breadcrumbs beneath it name the screen and make every step back a link. The bespoke back-links are gone. |
| **Save on the estimate** | Every field was already written on blur; Save now flushes whatever is still in the box, stamps the time in the bar and confirms in a notice — so the promise is visible rather than implied. |
| **Export to Excel from the scope you are building** | Not only from the full estimate: the estimate bar exports the lines as they stand, disabled until there is a line to export, and the export is recorded in Audit like any other. |
| **Import SDW on the estimate** | It was on Home and in the bar; it is now unmistakably one of the four actions on the estimate bar, beside Save and Export. |
| **The image can no longer be stale** | `VERSION` plus `infra/scripts/release.sh <project> [environment]`: it builds the working tree (the Dockerfile compiles `frontend/dist` into the image, landing page included), pushes it as `v<VERSION>-<short commit>`, applies Terraform with **that** reference, and prints the image the service actually ended up running. No tag is typed at deploy time. |

### 9.7 Decisions still needed from the product owner

1. **Approve section 9.3** (the schema change register). Nothing in stage A starts without it.
2. ~~The 33 items with a capability but no offering~~ — **answered by S8**: the catalogue already carries the second mapping; nothing needs extending at source and no exception is needed. Every item that carries a capability will carry an offering.
3. **The bulk-approved bindings**: stage D returns them to proposed for real review — confirm that is wanted, or say to leave them approved.

---

## 10. The GSIM → Capability Catalogue reasoning logic (analysis, 2026-08-27)

**Asked by the product owner:** establish a grounded, persistent reasoning logic
that uses `SI_ID` and its composite key `(Platform, Scope Item Group, Scope Item
Template)` to map the GSIM onto the Capability Catalogue accurately, and that
keeps working for custom Scope Items added later.

### 10.1 The structural model is correct, and the schema already holds it

> Platform is the catalogue L3 level, Scope Item Group is the L4 level, Scope
> Item Template is the leaf. `(Platform, Group, Template)` is unique; `SI_ID` is
> the immutable reference key. — CLAUDE.md

Measured end to end on a seeded database with the bridges approved in a rolled
back transaction, `SI-DC-037` resolves exactly as the model says it should:

| Composite key | Catalogue |
|---|---|
| Platform `Data Cloud` | L3 `L3-SF-DATA-CLOUD` — Salesforce Data Cloud (Data 360) |
| Group `Identity Resolution` | L4 feature rows, which carry the L2 |
| Template `Identity Resolution Ruleset - Accounts & Households` | the leaf, and the evidence |
| **derived** | L2 `P4C1.4.2` Identity Resolution & Unified Profile → L1 `P4C1.4` Master & Reference Data Management, 7 offerings |

The roll-up is not a proposal: `mapping.v_scope_item_capability` computes L2, L1,
the L3 justification and the L4 evidence from the two approved bridges, and
`v_scope_item_offering` computes the offerings from the catalogue's own
Offering-to-L2 mapping. No capability value is stored on the GSIM row.

### 10.2 Persistence for later custom items is already built

`govern.publish_candidate()` inserts the new GSIM row and it **immediately
inherits its Group's approved L4 rows with no per-item mapping step**. Proven
live and asserted by acceptance test AC-008: a candidate under Data Cloud /
Identity Resolution published as `SI-DC-058` and inherited `P4C1.4.2`, `P4C1.4`,
`L3-SF-DATA-CLOUD` and seven offerings with nothing mapped by hand. A later item
under a Group that has never been bridged gets a proposed `NO_CAPABILITY_LINK`
classification, so the gap is visible rather than silent.

So of the chain the product owner describes, four of the five steps are already
derived, deterministic and persistent. Exactly one step is a judgement: **which
catalogue L4 feature rows a Scope Item Group covers.**

### 10.3 Can that one step be derived from the two sheets? Measured, five ways

The GSIM workbook has 13 columns and **none of them carries a capability,
sub-capability, L1, L2, L3 or feature reference** — verified against the file
header, not the loader. The only bridging material is the three names and the
prose. Every rule below was run against the seeded database.

| Rule | Result |
|---|---|
| GSIM Platform name = catalogue L3 platform name, exact | **2 of 10** platforms |
| …including every preserved name variant, vendor prefix normalised | **5 of 10** platforms |
| …best containment rule, scored against the 61 seeded rows | **30 of 61 rows corroborated, 0 contradicted**; the other 31 are judgement |
| Group name = L4 feature name, exact | **5 of 72** groups |
| Template name = L4 feature name, exact | **10 of 385** templates |
| Group ↔ L4 by any shared significant word (most generous possible) | 50 of 72 groups reached, but a **median of 63 candidate L4 rows each** — a search result, not a mapping |

Then a proper information-retrieval attempt. Both sides carry real prose: every
one of the 12,201 L4 rows has a description (241 chars average), a configuration
path (136) and validated customisation patterns (344); every Scope Item has a
description (314). TF-IDF over English lexemes, candidates constrained to the
item's bridged L3s, Template weighted above Group weighted above prose:

| Formulation | Expert answer at rank 1 | at rank 5 | at rank 20 |
|---|---|---|---|
| Item → L4 rows, full L4 text | 5.3% | 14.7% | 28.3% |
| Item → L2 sub-capability, weighted key | **16.4%** | 36.9% | 63.3% |
| Group → L2 sub-capability, pooled over the Group's items | **26.1%** | 50.7% | 76.8% |

For scale: 409 L2 sub-capabilities are reachable from an average item's Platform
bridge and the expert assigns 1.6 of them, so random guessing scores 0.56%. The
best rule is a **29× lift over chance** — real signal, and nowhere near an
oracle. Where the expert's answer actually landed, per item: 59 at rank 1, 74 at
2–5, 95 at 6–20, 104 at 21–100, and 23 beyond rank 100.

### 10.4 Conclusion

**The composite key cannot select the sub-capability by itself, because the two
vocabularies do not share words often enough.** A GSIM Template names a
deliverable ("Identity Resolution Ruleset — Accounts & Households"); a catalogue
L2 names a capability ("Identity Resolution & Unified Profile"). They agree
often enough to rank, never often enough to decide. Any rule that decided
automatically would be inventing linkage, which is the one thing this database
exists to prevent.

The grounded, persistent logic is therefore the chain that already exists, with
its single judgement made **once per Group** and inherited by every Scope Item in
that Group forever after — which is exactly the persistence asked for.

### 10.5 Proposed, and awaiting the product owner's approval

Two additions, neither of which changes `handoff/database/schema.sql`:

1. **A candidate proposer for the one judgement step** — new migration `0007`, a
   view `mapping.v_group_l4_candidate` implementing the Group→L2 formulation
   above, exposed on Capability Mapping Review → By Group as a ranked shortlist
   with its score and the terms that matched. **Evidence for a reviewer, never
   an approval.** It earns its place on the numbers above: a reviewer reading 20
   ranked rows finds the answer in 77% of Groups instead of reading 409. Its
   accuracy would be stated on the screen so nobody mistakes it for a decision.
   This is also what a brand-new Group gets, where today it gets nothing.

2. **Re-state the seeded bridges' provenance.** Where the derived rule
   corroborates a seeded Platform row (30 of 61), record that on the row as
   independent evidence rather than leaving `Prototype DATA.xwalk` alone. The 31
   judgement rows — 17 of them under Financial Services Cloud, reaching Sales
   Cloud, Service Cloud, Flow, OmniStudio, Shield, Identity and CRM Analytics —
   stay, and are flagged as the ones a reviewer must actually read. Deriving the
   bridge from names instead would delete them and thin every FSC item's trace.

Neither is built. CLAUDE.md requires a schema proposal to wait for approval, and
`0007` is a schema change.

### 10.6 Accuracy audit before approving anything (2026-08-27)

**Asked by the product owner:** before approving a schema change, check the
accuracy across all Scope Items and confirm every GSIM entry is tied to a
capability and a sub-capability — because those two are what a person filters on
while building an estimate, and because the reason for tying the GSIM to the
catalogue at all is traceability and a correct mapping to the Productised
Offerings.

Run on a freshly seeded database with the linkage approved inside a rolled-back
transaction, so nothing was written.

#### Coverage — 375 of 387, and the 12 are a decision on the record

| | |
|---|---|
| Published Scope Items | 387 |
| Reaching an L1 **and** an L2 | **375 (96.9%)** |
| Reaching at least one Productised Offering | **375 (96.9%)** |
| Reaching neither | 12 — Change Management (11) and Data Migration (1) |

The 12 are exactly the two GSIM Platforms with no L3 counterpart in catalogue
v7.1, each already carrying a recorded `NO_CAPABILITY_LINK` (document 01 §142,
§8.4). They are not a gap in the mapping; they are the mapping saying so.

#### Precision — the filters are usable

| Measure | Group inherited | Item narrowed |
|---|---|---|
| Sub-capabilities per item — median / mean / p90 | 3 / 3.2 / 9 | **2 / 1.75 / 3** |
| L1 capabilities per item — median / max | 2 / 6 | — |
| Items returned by one sub-capability filter — median / p90 / max | — | **4 / 16 / 41** |
| Items returned by one L1 filter — median / max | — | 9 / 46 |

98 sub-capabilities and 41 L1 capabilities return anything at all; the 387 items
do not cover the whole 851-row catalogue and were never going to. **Approving the
637 item-level narrowing rows matters**: it takes the average item from 3.2
sub-capabilities to 1.75, and 360 of the 375 items are narrowed by it.

#### Structural accuracy — clean

| Check | Defects |
|---|---|
| An item's L3 not bridged to its Platform | **0** |
| A narrowing row outside its own Group's bridge | **0** |
| An item narrowed to nothing | **0** |
| A non-Active sub-capability attributed | **0** |

#### One real defect: 15 service activities are tied to capabilities they do not have

The discovery evidence marked 27 items as delivery or service activities and the
database records `NO_CAPABILITY_LINK` for each. Twelve of them genuinely have
none. **The other fifteen inherit capabilities anyway**, because they sit inside
a Group whose bridge is broad. Seven carry **nine sub-capabilities across five or
six L1 capabilities**:

> Agentforce — Deployment · Discovery & Ideation Workshops · Executive Readout ·
> Readiness & Prerequisites · Solution Design
> Marketing Cloud — API Consulting · Manual Imports – Training

and eight more with one to three each (Initial Discovery & Design, Personalization
Training, Use Case Ideation, Training, MCE Migration Assessment & Transition Plan,
C4E / Reuse Operating Model, License & Edition Assessment, Implementation
Blueprint & Use Case Prioritisation).

Between them they produce **86 Productised Offering rows, 8.2 offerings each** —
pollution in exactly the mapping this exercise exists to get right. Filter the
catalogue by a sub-capability while building an estimate and "Executive Readout"
comes back beside the capabilities it was written to deliver.

The database already knows. `mapping.scope_item_classification` says
`NO_CAPABILITY_LINK` for all fifteen, and `dq.v_items_without_capability`
excludes classified items because they are explained rather than missing. But
`mapping.v_scope_item_capability` never reads the classification: it was authored
as a statement about a gap, not as a rule that suppresses.

**Cost of fixing it:** items carrying a capability 375 → 360, capability rows
667 → 575. Nothing that should be traceable stops being traceable; fifteen
service activities stop claiming capabilities they do not deliver, and 86
spurious offering rows disappear.

### 10.7 Revised proposal — the order has changed

The audit moves the candidate proposer down the list. It is not the accuracy
problem; this is.

**Priority 1 — migration `0007`: the classification suppresses.**
`CREATE OR REPLACE VIEW mapping.v_scope_item_capability` so an item with an
APPROVED `CAPABILITY` classification is excluded from the capability view, and
therefore from `v_scope_item_offering`, `filter_by_capability` and
`filter_by_offering`. `v_scope_item_trace` keeps showing the classification and
its rationale, so the item still explains itself. Deterministic, no ranking, no
judgement — it makes the database honour a decision it already holds. Replacing a
schema.sql view in a migration is the established pattern here: `0003` and `0004`
already do it for `v_scope_item_offering` and `v_scope_item_feature`.

**Priority 2 — approve the 637 item-level narrowing rows.** Not a schema change;
a steward action. It is what takes the average item from 3.2 sub-capabilities to
1.75 and makes the filter sharp.

**Priority 3 — the candidate proposer of §10.5.** Still worth building, still
evidence and never an approval, but it addresses a *new-Group* gap rather than an
accuracy defect in the 387 items that exist.

### 10.8 Approved and built — but the fix was smaller than the proposal (v1.4.0)

**Product owner, 2026-08-27:** *"for every component that has no capability
link, classify it as a Delivery / Service activity because that is what they are
and they are not a must to be mapped to capabilities and offerings. So when
being filtered in the capabilities section it should indicate delivery /
service."*

Approved — and the refinement is better than what was proposed. Suppressing an
item makes it vanish, and a vanished item reads as an unfinished mapping. Naming
it says what it is.

**Priority 1 needed no new view at all.** Migration `0004` had already built
exactly this suppression: `v_scope_item_feature` and `v_scope_item_offering`
both drop an item whose CAPABILITY classification is an APPROVED
`SERVICE_ACTIVITY`. The seed, written before that vocabulary existed, files the
prototype's `svc=1` evidence under `NO_CAPABILITY_LINK` — a code the suppression
does not read. **The defect was one string.** Correcting it moves items with a
capability from 375 to 360 and offering rows from 1,518 to 1,432 — exactly the
86 spurious rows the audit predicted.

What was built:

- `seed/load_backend.py` writes `SERVICE_ACTIVITY`. Same selection (`svc == 1`),
  same rationale text; only the classification code moves to the vocabulary that
  now exists.
- **Migration `0007`** corrects a database that was already seeded (idempotent
  UPDATE matched on the rationale), and adds `mapping.v_delivery_service_item`
  and `mapping.filter_delivery_service()` — the register and the fourth filter.
  No DDL in `handoff/database/schema.sql` changes.
- A fourth rail. `GET /api/scope-items?delivery_service=true`, a
  `delivery_service` block on `GET /api/capabilities/l1`, and a
  `DELIVERY_SERVICE` linkage badge. In the interface the Capability rail carries
  **Delivery & Service Activities** above the L1 capabilities, with its count and
  how many are still awaiting review, and the card reads "DELIVERY / SERVICE".

**360 + 27 = 387.** Every GSIM entry is now either tied to a capability and a
sub-capability, or named as the delivery work it is. Nothing is unexplained,
which is the state the estimation process needs to stand on.

**One thing to know about:** `handoff/database/validation.sql` is order-of-
authority #1 and it asserted `count(classification='NO_CAPABILITY_LINK') = 27`.
That assertion encoded the same defect, so one line of it now reads
`SERVICE_ACTIVITY`. `db/check_validation.py`'s convergence metrics moved with it
(375 → 360, 1518 → 1432, 1.75 → 1.60, 329 → 315, 46 → 45), each documented in
place. Nothing else in either file changed. Say the word if that is not wanted
and it reverts in one commit.

**Priority 2 — approved (product owner, 2026-08-27).** The 637 narrowing rows
are approved through `infra/scripts/approve_seeded_bridges.sh` at deployment;
rehearsed on a fresh v1.4.0 database with the exact payload the script sends
(R1/R2/R3 all zero, 61 + 191 + 637 + 27 rows approved, 360 items with a
capability at 1.60 sub-capabilities each, 360 with an offering, 0 with a
capability but no offering, 27 delivery/service — 387 accounted for, no gaps).
It stamps 916 rows without anyone reading one, and it says so: 72 Groups remain
awaiting a real review on the By Group screen.

**Priority 3** (the candidate proposer for a brand-new Group) still awaits a
decision.

---

## 11. The front door (built, 2026-08-27, supersedes the proposal that stood here)

**Wanted, in the product owner's words:** *"when someone clicks the url, they
land on the welcoming page that I call landing page, then they get to sign in
with Google and only zennify emails are allowed which then authenticates, then
they log in. In case a user signs out, they land on the same welcoming page and
they cannot click back arrow and get into the application."*

### Why two earlier attempts could not have worked

The Identity-Aware Proxy is not a library this application calls. It is a gate
attached to a **backend service**, and the load balancer picks a backend service
**by path**. Until this change one backend service carried every path, so:

- v1.4.1 remembered "signed out" inside the application and rendered a front
  door. Unreachable: with no proxy session the proxy never serves our HTML.
- v1.5.0 pointed the sign-in button at `accounts.google.com/AccountChooser`.
  That endpoint answers **400**, and it broke in front of the product owner.
  It was shipped having been flagged as unverifiable, which was the real fault.

Neither attempt changed the only thing that decides the outcome: which paths the
proxy sits on. This one does.

### The split

| Path | Backend | IAP | Serves |
|---|---|---|---|
| `/`, `/welcome` | `estimator-public` | **off** | the welcome page |
| `/brand/*` | `estimator-public` | **off** | wordmarks, illustrations, DM Sans |
| **everything else** (default) | `estimator-backend` | **on** | `/app`, `/assets`, `/api`, and anything added later |

The URL map's `default_service` is the protected backend, in both the map and
the path matcher. A path is protected unless it is named public, never the other
way round — so forgetting to list something fails closed.

### The four requirements, and what satisfies each

1. **The bare URL lands on the welcome page.** `/` routes to the unprotected
   backend, which serves `frontend/public/welcome.html`. The page carries no
   script bundle and no stylesheet link, because `/assets` stays protected and a
   page served before sign-in cannot fetch from it: its CSS is inline, its
   Google mark is inline SVG, and it reaches only for `/brand/*`.
2. **Sign in with Google, Zennify only.** The button is an `<a href="/app">`.
   `/app` is protected, so following it meets the proxy without a cookie and the
   **proxy** hands the browser to Google. No Google endpoint is named anywhere in
   this repository — that is deliberate, and it is what v1.5.0 got wrong. The
   Zennify restriction is enforced twice and independently: IAP membership at
   the gate, and `identity.current_user` rejecting any address that does not end
   `@zennify.com` (401/403), on a **cryptographically verified** assertion.
3. **Sign-out returns to the same welcome page.** `signOut()` navigates to
   `/_gcp_iap/clear_login_cookie` — Google's documented path for clearing every
   cookie the proxy issued, after which the proxy navigates the browser to the
   application's own URL. That URL is the root, and the root is now a page the
   proxy does not guard. Nothing about the redirect target is invented here: what
   this change controls is that wherever the proxy lands, the root of this origin
   is a signed-out page.
4. **The Back arrow cannot get back in.** Two mechanisms, because one is not
   reliable across browsers: the shell is served
   `Cache-Control: no-store, no-cache, must-revalidate`, which keeps it out of
   the back/forward cache in Chrome and Firefox; and `main.tsx` reloads on
   `pageshow` when `event.persisted`, for anything that restores it anyway. A
   reload is a network request, a network request meets the proxy, and the proxy
   without its cookie goes to Google.

### The cost, stated plainly

A backend service without IAP presents no caller identity to Cloud Run, so the
service must accept an anonymous invocation. `roles/run.invoker` is therefore
granted to `allUsers`. What that does **not** open:

- `ingress` stays `INGRESS_TRAFFIC_INTERNAL_LOAD_BALANCER`, so the `run.app` URL
  and the open internet still cannot reach the service — only a load balancer in
  this project, and there is one.
- That load balancer defaults to the IAP backend, so anonymous traffic reaches
  the named public paths and nothing else.
- **The API does not depend on either of those.** Every `/api` route depends on
  `identity.current_user`, which requires `x-goog-iap-jwt-assertion` verified
  against Google's IAP public keys and this deployment's audience. A request the
  proxy did not sign gets 401 whatever the load balancer did. That, not the URL
  map, is the boundary the catalogue and the estimates sit behind — and AC-024
  asserts it directly.

### What was verified where

Verified locally, by AC-024 and by curl against the built bundle: `/` answers
200 to a request carrying no identity at all and renders the sign-in page;
`/api/me` answers 401 to that same caller; `/app` is the shell and is served
`no-store`; the sign-in control is a link to `/app`; the sign-out control names
`/_gcp_iap/clear_login_cookie`; an unknown path falls back to the front door
rather than to the workspace shell.

**Not verifiable without the deployment**, and to be checked on it: that the
proxy intercepts `/app` and produces the account chooser, and where exactly the
proxy returns the browser after clearing its cookie. The mechanism is Google's
documented one, but the redirect target is theirs to choose, not ours.



## 12. This application signs people in (approved 2026-08-28, supersedes TRD-SEC-001)

**Approved by the product owner**, who named the pattern: Deal Desk
(`deal-desk-…​.run.app`) does Google sign-in inside the application, and asked for
the same. Admission: **any verified `@zennify.com` account**; roles stay an
Administrator's to grant inside the application.

### Why the proxy could not deliver what was asked

Three requirements, and each fails on the same fact — **the Identity-Aware Proxy
owns the session**:

| Asked for | Why IAP cannot |
|---|---|
| Sign-out lands on the welcome page | The proxy decides where the browser goes after it clears its cookie. We can only choose what is at the destination it picks. |
| Sign-in offers the Zennify address to choose | The proxy starts the round trip to Google, so the prompt is its call. With one Google account in the browser, Google signs straight in. |
| Sign-out ends the app session only | The proxy's session *is* the app session; there is no smaller thing to end. |

Four releases were spent working around this — v1.4.1 remembered "signed out"
where the proxy would never serve us; v1.5.0 guessed a Google endpoint and got
400; v1.6.0 moved the front door to a backend the proxy was not on, which fixed
the address but not the session; v1.6.3 removed the two likeliest remaining
causes and still could not promise the outcome. The pattern in that list is not
bad luck. It is a thing the architecture does not permit.

### What replaces it

`backend/app/modules/auth.py` and `backend/app/session.py`.

- **`GET /auth/login`** mints a random `state` and `nonce`, seals them with the
  return path into a signed 10-minute cookie, and sends the browser to Google
  with **`prompt=select_account`** (always ask which address — this is the
  chooser that never appeared) and `hd=zennify.com` (offer Zennify first; a hint,
  not the enforcement).
- **`GET /auth/callback`** requires the returned `state` to equal the sealed one
  (CSRF), exchanges the code over the back channel with the client secret,
  **verifies** the `id_token` against Google's public keys rather than decoding
  it, requires the verified `nonce` to match the sign-in that asked for it
  (replay), and only then requires `email_verified` **and** an `@zennify.com`
  address before issuing a session.
- **`GET /auth/logout`** deletes the session cookie and lands on `/welcome`.
  It asks Google nothing: the person's Google account is theirs, and stays
  signed in elsewhere. That is "end the app session only", exactly.

The session is an HMAC-signed cookie carrying an address and an expiry, nothing
more. No roles in it — roles are read from the database every request, so a role
revoked at 10:00 is gone at 10:00. The honest cost is stated in the module: a
signed cookie cannot be revoked one at a time; rotating `ESTIMATOR_SESSION_SECRET`
ends every session at once.

### What is deliberately not trusted

The `Host` header (the redirect origin is configuration — a header a caller
supplies must not choose where the round trip lands), an `id_token`'s contents
without verification, an unverified email address, a `next` that is not a path on
this site (`//host` is another origin), and the `X-Goog-*` headers the proxy used
to send — nothing strips those now, and `oauth` mode ignores them.

### Infrastructure

IAP comes off the backend service, and with it the v1.6.0 split into a protected
default and an unprotected front door: that existed only to have an address the
proxy was not on, and there is no proxy. `allUsers` keeps `run.invoker`, which in
this design is not a concession — the load balancer is a router and the
application is the gate, with `ingress` still `INTERNAL_LOAD_BALANCER`. Two
Secret Manager entries are added: the OAuth client secret (from the environment's
gitignored tfvars, never a tracked file) and a generated session signing key.

**Rollback is one variable.** `auth_mode = "iap"` puts the proxy back and the
application follows, because it reads the same value.

### The one step Terraform cannot take

The OAuth client's **Authorised redirect URI** must include
`https://<domain>/auth/callback`. It is a property of a manually created client
and has to be set in the Google Cloud console. Without it Google refuses with
`redirect_uri_mismatch` before this application is reached at all.

---

## 13. The prototype is not a data source (directed 2026-08-28)

**Directed by the product owner**, in these words: the prototype "was to help
you with the frontend appearance not to help you think". It is a behavioural
and visual reference. It is never evidence, and never a rationale for a
mapping, a value or a configuration. Anything previously derived from it is
re-verified against the GSIM and the Capability Catalogue, or it is marked
unverified and returned to a person.

Carried out in migration `0008` (v1.9.0):

- **Every Platform → L3 bridge re-verified against the catalogue alone.** 30 of
  61 are grounded by name (the catalogue's own `l3_platform` row names the
  Platform), 17 more by structure (Groups of that Platform link L4 features
  sitting under the L3). The remaining **14 cannot be verified from the data**;
  where such a row had been approved it returns to `IN_REVIEW` so a person
  decides. The reverse direction was checked too: no name-matching L3 is left
  unbridged, so nothing had to be invented.
- **Every seeded rationale rewritten from catalogue facts** — 61 platform
  rationales, 191 Group evidences, 637 item narrowings, 27 service
  classifications. `Prototype DATA.xwalk` and its siblings are gone; a contract
  test asserts zero prototype-citing rows across all four mapping tables. Texts
  a reviewer wrote, and a synchronisation's carry-forward notes, are guarded and
  never overwritten.

### 13.1 The estimating factor is a mode, not a label (decisions 1 and 2)

**Decision 2 — approved.** Every one of the 149 governed factor texts is
classified two ways: `Fixed Estimate` is `FIXED` (1 row); the other 148 are
`PER_UNIT`, each carrying its own text as the unit label.
`gsim.estimating_factor_config` was designed for exactly this and stood empty.

**Decision 1, option A — approved.** Publishing a Scope Item whose estimating
factor is new to the vocabulary seeds it rather than refusing it. The foreign
key on `gsim.scope_item.estimating_factor` had been rejecting every publication
that named a unit outside the 149 source texts; the vocabulary now grows with
publication, classified by the decision-2 rule.

The 13 source blanks stay NULL. The prototype had silently filled them, which is
precisely the kind of help this section forbids.

## 14. The workspace owner (directed 2026-08-28)

**Directed by the product owner**: one account no Administrator can demote, and
a way to remove an address registered by mistake.

**The owner is configuration, not data.** Every Administrator can reach
`auth.app_user` and `auth.user_role` through the access screen — that screen is
those tables — so an `is_owner` column would be exactly as removable as the
powers it protects. The owner is named by `ESTIMATOR_OWNER_EMAIL`, set through
the Terraform variable `owner_email` in the environment's own gitignored
`terraform.tfvars`. Changing it takes an apply, which is a different set of
hands from signing in.

**Restored, not merely defended.** `identity.current_user` re-establishes the
owner's ADMIN grant and active status on every request, auditing each repair, so
the protection does not depend on the endpoint guards having caught every route
— including a change made directly in the database.

**Deletion is the owner's alone**, and only for an account holding no estimates
and no library proposals. Those name their owner in plain text with no foreign
key, so deleting such an account would leave work the workspace cannot explain;
deactivation is what that case is for. The audit ledger keeps the deleted
address either way.

---

## 15. Stage F — QA refinements (2026-09-07)

The QA audit of 2026-09-07 (`docs/QA_REPORT_2026-09-07.md`) is the input; the
product owner's instruction is to fix everything it found while keeping the
database an exact copy of the source. This section is the plan of record for
that work, and §15.2 is the schema change register entry it needs.

*Reconciled 2026-09-07 (BUILD_LOG, v1.11.0):* this stage was planned and built
against `main` before sections 10 to 14 reached it, and landed on the deployed
line afterwards. Where the two answered the same defect, both answers are
kept — 0007 corrects the seeded data, S13 below is **migration 0009** and
governs the views. Where the deployed line's later decision supersedes an item
here (no sign-off step, §12's sign-in, the vocabulary endpoint, import without
a preview, the draft cart), that decision stands and the Stage F change is
withdrawn; the reconciliation entry in BUILD_LOG lists each.

### 15.1 Where the application stands

- The Global Scope Item Master is a faithful copy of the workbook: 387 × 13, no
  mismatches, blanks preserved, keys unique. **Nothing in this stage touches a
  GSIM row, a source file or the seed's reading of them.**
- The bridges are structurally sound (every trigger holds, every structural
  check passes) and the derived views are correct for every item except the
  fifteen classified `NO_CAPABILITY_LINK` inside a bridged Group, which the
  views let inherit that Group after approval because they honour only
  `SERVICE_ACTIVITY` (S10).
- The review screens are behaving as designed and reading as broken: the Item
  feature links tab is a queue emptied by the bulk approval, and By Group keeps
  "approved" and "confirmed by a person" apart without saying so.
- The catalogue reference links are source data in a form Salesforce has
  retired.
- Lists truncate silently in seven places; the catalogue grows to 500 with no
  way back.
- Roles are hard-coded wrong in two forms and unchecked on custom lines; the
  estimate approval endpoints have no screen; the API spec is nineteen paths
  behind.

### 15.2 Schema change register (continues §9.3)

| Ref | Change | Status | Why |
|---|---|---|---|
| S13 | `mapping.v_scope_item_feature` and `mapping.v_scope_item_offering` replaced to exclude an item with an **approved capability classification of either kind** (`NO_CAPABILITY_LINK` as well as `SERVICE_ACTIVITY`) | **built** — `db/migrations/0009_classification_governs_inheritance.sql` | A classification is the reviewed record that an item binds to nothing. S10 taught the views one of the two words; the other let fifteen delivery activities inherit their whole Group and become the widest items in the master. No DDL in `schema.sql` is edited; the seed is unchanged; no data row is rewritten — the deployed database is corrected by the view alone on deploy |
| S14 | **New** `dq.v_classification_overrides_bridge` — items whose approved classification suppresses a live Group bridge, with the sub-capabilities they would otherwise carry | **built** — same migration | The contradiction was visible only by opening one item; Data Quality must count it, and the owner is the reviewer who decides which side is right |

The convergence metrics change as a consequence and are asserted anew: with
the fifteen excluded, section C and C2 report **360** items with a capability
and with an offering. `db/check_validation.py` and
`handoff/discovery/FACTS_REGISTER.json` carry the new figures with this reason.
`validation.sql` itself is not edited.

### 15.3 Work, in order

| # | Change | Findings |
|---|---|---|
| F1 | Migration 0009 (S13, S14); metrics re-asserted; `_effective_mapping.contradiction` reads the new view's rule; catalogue pill for a service activity | F-01, F-17, F-18 |
| F2 | By Group: "Confirmed by a person" beside "Approved in bulk by _name_ on _date_", Confirm as the primary action, keyed rows; the three queue tabs become browsers with a status filter, the counts of every status, and pages; rows resolved by (L2, L3) pair are marked from `prototype_witness_unresolved.json` and listed first; an item narrowed onto its whole Group says so | F-19, F-04, F-02, F-03 |
| F3 | One `Pager` (Back · page N of M · Next), 50 per page: catalogue and Workspace picker, Scope Item Maintenance, Audit (with the date filters the API already takes), Data Quality, Offering review, candidates, pattern changes | F-20, F-21, F-23, F-24, F-29 |
| F4 | Reference links: labelled "source reference (may have moved)", raw URL visible, `&type=5` appended to Salesforce Help article links | §6 |
| F5 | `GET /api/reference/roles`; custom lines validated against `gsim.role`; both forms read the roles | F-05, F-08 |
| F6 | Approvers: "All estimates" on Home for the approver role; Approve and Reject on the full estimate for a submitted revision | F-07, F-31 |
| F7 | Hygiene: staleness marker on the estimate list; sign-in reads before it writes; `docs/openapi.json` regenerated; the budget script's docstring says what it does; `ANALYZE` before `validation.sql`; deal assumptions no longer pre-filled from the source; archive idempotent; Offering review defaults and guards; the catalogue Add button follows the cart; bindings cleared on a Group change; the impact report rendered as sections | F-06, F-09–F-14, F-22, F-25, F-26, F-28 |
| F8 | Contract tests for every backend change; the acceptance helper pages by Next; `make db-gate`, the suite and the build green; BUILD_LOG entry | F-30 (noted, script stays untested here) |

Not changed: the UI brief (F-32, recorded), the bulk-approval script (F-30,
infrastructure), the catalogue source files (§6, a steward's correction
through the next release).

---

## 16. Re-asserting the grounding, without overruling a person (2026-09-07)

Found by running `groundcheck.sh` against Development after the v1.11.0
deploy: row G, "unverifiable bridges still APPROVED (must be 0)", came back
**14**. `bridgecheck.sh` named them and measured the consequence — **40 Scope
Items reach their Productised Offerings only through those fourteen bridges.**

### 16.1 How prototype-only bridges came to be approved

> **Corrected 2026-09-08, from the deployed audit ledger.** The account below
> is the mechanism that *could* have produced this state, and it is a real
> latent defect that has been fixed. It is **not** what produced it on
> Development. `bridgecheck.sh` query 6 reads the ledger: all fourteen bridges
> were approved by `richard.odhiambo@zennify.com` individually through
> Capability Mapping Review between **10:54:16 and 10:55:50 on 2026-09-07**,
> and each bridge's own `reviewed_by`/`reviewed_at` matches its audit row to
> the second. The decision endpoint only writes from `PROPOSED`, `IN_REVIEW` or
> `STALE`, so at that moment the fourteen were sitting in the review queue,
> exactly where 0008's grounding had put them — a steward worked the queue and
> approved them. The script never re-approved them. §16.2 below is therefore
> not a hypothetical: the guard it describes is the only reason migration 0010
> did not overturn fourteen real human decisions on the next deploy.

Not a defect in the grounding, which works. `mapping.ground_provenance()`
demotes an APPROVED Platform bridge the catalogue cannot corroborate, but it
runs only when migration 0008 is applied and in the Makefile's `seed` target.
`infra/scripts/approve_seeded_bridges.sh` approved **every** PROPOSED bridge in
one unconditional statement. So a bulk approval after the migration put the
unverifiable ones back to APPROVED, with nothing left to demote them again.

The rule they violate is §13 and CLAUDE.md together: the prototype is a
front-end reference and never a data source, and everything seeded from it is
PROPOSED until a person decides. A bridge the catalogue cannot corroborate —
no L3 names the Platform, no Group of that Platform uses an L4 under that L3 —
has no evidence but the prototype, and must not be approved by a script.

`origin = 'PROTOTYPE'` on those rows is **not** the violation. That column is
provenance, an honest record of where a row came from, and erasing it would
destroy the audit trail rather than fix anything. Migration 0008 already
rewrote every *rationale* so no row justifies itself by the prototype
(groundcheck row H is 0). What was wrong was the status, not the history.

### 16.2 Why re-running the grounding is not safe as 0008 wrote it

Capability Mapping Review sets `mapping_status` and `reviewed_by`; it does not
write a rationale. So a steward who judges the catalogue's silence acceptable
and approves one of these leaves nothing the function can see — and the next
deploy would quietly demote it again. **A deploy may assert a rule about seeded
data. It may never overrule a person.**

The database already holds the distinction: every decision made through the
application writes `audit.audit_event`; the bulk psql script writes none.

### 16.3 Schema change register

| Ref | Change | Status | Why |
|---|---|---|---|
| S16 | `mapping.ground_provenance()` redefined: the demotion now also requires that no `PLATFORM_LINK_*` event for the bridge exists in `audit.audit_event` | **built** — `db/migrations/0010_grounding_never_overrides_a_person.sql` | Makes the grounding safe to re-assert on every deploy. A bulk seed approval leaves no audit trail and is re-asserted; a steward's decision leaves one and is left alone. The same principle the rationale rewrite already used — a reviewer's own words are never overwritten — extended to the status. No DDL in `schema.sql` is edited |

### 16.4 What was decided, and what was not

- **The bulk approval script** no longer approves a bridge the catalogue
  contradicts, and refuses to run at all where migration 0008 is absent rather
  than falling back to approving what it cannot check.
- **The gate job** calls `ground_provenance()` after its seed branch, so the
  rule is re-asserted on every deploy rather than once per migration.
- **The fourteen rows already approved on Development were left as they are**
  (product owner, 2026-09-07): they carry the "Needs review:" rationale and are
  visible under Capability Mapping Review, Platform bridges, filtered to
  Approved. They are now known to have been decided there already, by name and
  on the record; the deploy of 2026-09-08 correctly left every one of them
  alone. The rule is still re-asserted on every deploy for any bridge nobody
  has decided.

### 16.5 What migration 0010's own comment claims, and why it stands uncorrected

The header of `0010_grounding_never_overrides_a_person.sql` says a database
carrying the fourteen re-approved bridges "is corrected the moment this
migration lands". On Development it corrected nothing, because there was
nothing to correct — the guard found a person's decision on every one. The file
is not edited to say so: `db/migrate.py` holds a byte-identity ledger and 0010
is already applied, so changing one character would ABORT every subsequent
migration run on all three environments. This section is the correction of
record.

---

## 17. The Estimator as a Claude connector (2026-09-08)

Asked for: a way to link this application to Claude. Decided by the product
owner on 2026-09-08: a **remote connector** for claude.ai rather than a local
stdio server, and the full surface — reading, building estimates, **and making
review decisions**.

### 17.1 The one constraint the design is built around

The connector must not be a second way into the application. Every tool call is
therefore dispatched as an ordinary HTTP request through this same ASGI app,
carrying a session for the person who authorised it. `require_roles` runs,
every database trigger runs, and `record_audit` runs — so a tool cannot do what
its owner could not do in the browser, and what it does is recorded under their
address rather than a service account's. A tool is a method, a path and a
schema over a route that already exists; there is no way to add one that
reaches past the API.

### 17.2 Authorisation, and why this application issues the token

A Google token says who someone is; it does not say which roles this workspace
gave them, nor that they consented to a connector acting for them here. So the
application is its own OAuth 2.1 authorisation server (RFC 8414 metadata, RFC
9728 protected-resource metadata, RFC 7591 dynamic registration, PKCE-S256
mandatory, public clients only) and delegates **authentication** to the Google
sign-in it already performs. Authorising a connector is the same sign-in, in
the same browser, with the same `@zennify.com` check, plus a consent page that
names the client and the address it will act as.

Nothing is stored. A client registration, an authorisation code, an access
token and a refresh token are all HMAC-signed blobs under the existing session
secret. The stated cost, in the same terms `app/session.py` already uses for
the browser session: **a single connector cannot be revoked on its own**;
rotating `ESTIMATOR_SESSION_SECRET` ends every authorisation and every session
at once.

The security property that makes reusing that secret safe is `typ`. A signature
proves this application signed a blob, not what it was signed *for* — so
without a purpose claim a connector access token would also be a valid sign-in
cookie. Every blob minted for the connector carries `typ`, it is checked on the
way in, and `session.read` now refuses any blob that carries one at all. Both
directions are asserted by the test suite.

### 17.3 The decision I would have made differently, recorded as the owner's

Exposing `decide_platform_link` and its six siblings gives an agent the power to
approve linkage — the act §16 spent two days establishing belongs to a named
person, and the act the audit ledger exists to attribute. The ledger cannot tell
whether the person weighed the evidence or the model did; it records their
address either way. The tool descriptions instruct the model to put the evidence
in front of the person rather than decide for them, which is guidance and not a
guarantee. The product owner chose this surface knowing that. Withdrawing it
later costs seven deletions from one list in `backend/app/mcp/tools.py` and
nothing else.

### 17.4 Schema and infrastructure change register

| Ref | Change | Status | Why |
|---|---|---|---|
| S17 | **None.** No DDL, no migration, no new table | **built** | Registrations, codes and tokens are signed rather than stored, so the connector adds nothing to the database. `docs/openapi.json` is byte-identical: the connector's routes are `include_in_schema=False` and the API contract is unchanged |
| I17 | **No Terraform change** | **built** | The endpoint is part of the same Cloud Run service and the load balancer has a single default backend, so `/mcp` and the `.well-known` documents are already reachable. `ESTIMATOR_PUBLIC_URL` and `ESTIMATOR_SESSION_SECRET` are already set for signing in |

### 17.5 What is deliberately not exposed

Administration (roles, users, Scope Item deletion), synchronisation runs,
imports and file exports. Not because they are dangerous to describe, but
because they are rare, consequential and better done on a screen where the whole
picture is visible. The catalogue is a curated subset of the API, not a
projection of it.

*Narrowed on 2026-09-15 by §19.4:* the connector now proposes, imports (as
candidates that wait for a person), reviews, publishes, maps, classifies and
retires library rows, and reads the console overview and the data quality
views. Roles, users, permanent deletion, database access, synchronisation runs
and file exports stay unexposed. Every connector write carries
`channel = connector` in the ledger, which closes the gap §17.3 named.

The connector does not work under `iap` auth mode: the proxy would intercept
the round trip before the application saw it, and a machine client has no way
through it. `oauth` (deployed) and `stub` (local) both work.

---

## 18. The admin console audit (2026-09-08)

Asked for: every function of the admin console working before the next deploy;
Reference Synchronisation reported broken; Administrators able to delete Scope
Items; one merge, one build. The audit and its findings are in
`docs/ADMIN_AUDIT_2026-09-08.md`. Three findings, all of one shape — works
locally, fails in the cloud — and all fixed here.

### 18.1 Reference Synchronisation runs the job, not the process

The trigger ran the synchronisation inside the API service. The API's database
user is a member of `estimator_app`, not `estimator_sync` (the gate grants that
to the jobs' user only — deliberately, TRD-SEC-004), so `SET ROLE` was refused;
and the process read the Pillar files baked into the image, so even with the
grant it could only ever say "no change". The trigger now executes the
`estimator-catalogue-sync` job (Cloud Run Admin API, the service's own
identity, `run.invoker` on that one job) when `ESTIMATOR_SYNC_JOB` is set, and
runs in process locally and in CI. The security boundary is unchanged: the
application still cannot write the reference schemas; it can ask the job to.

### 18.2 A job's output is not history

Deletion refused an item once the nightly job had written statistics or a
pattern change about it. Derived rows — usage statistics, co-occurrence, OPEN
pattern changes — now go with the item; a DECIDED pattern change still blocks,
because a person made it. `estimator_app` gains DELETE on those three insight
tables in the bootstrap; `insight.estimate_event` stays append-only.

### 18.3 The service has durable storage

Exports and worksheet uploads were written to the container's own disk. The
service now mounts the `exports` and `sdw-uploads` buckets under
`/gcs/storage` as the jobs already did with theirs. Terraform only.

### 18.4 Change register

| Ref | Change | Status | Why |
|---|---|---|---|
| S18 | **No DDL, no migration.** `db/bootstrap/roles.sql`: `GRANT DELETE ON insight.scope_item_usage_stats, insight.scope_item_cooccurrence, insight.pattern_change TO estimator_app` | **built** | Bootstrap, not the schema of record; re-applied by the gate on every deploy |
| I18 | Terraform: `ESTIMATOR_SYNC_JOB` on the service; `run.invoker` on the catalogue-sync job for the API service account; `ESTIMATOR_STORAGE_DIR` and two bucket mounts on the service | **built** | Findings 1 and 3 |

### 18.5 What the owner still does once

The catalogue-sync job reads the sources bucket, and nothing uploads the Pillar
files there. Until they are copied in (`docs/ADMIN_AUDIT_2026-09-08.md`, last
section) a triggered run records a validation failure naming the missing file.

---

## 19. The console release — QA refinements, the admin console, imports, database access (approved 2026-09-15)

The QA audit of 2026-09-15 is the input: two defects reproduced in a real
browser in the estimate workspace, eighteen findings against the admin layer,
and a billing analysis of the Development project. The product owner approved
the approach on the same day with four decisions, recorded in §19.7. This
section is the plan of record; §19.2 is the schema change register entry it
needs. Version 1 still resolves hours only; nothing here touches the seed, the
GSIM's thirteen fields or `handoff/database/schema.sql`.

### 19.1 What the QA found

**D1 — Proceed dead-ends on a never-saved estimate.** New estimate → add a line
→ Proceed → Calculate full estimate. The estimate is created and the line saved,
then `PUT /api/revisions/{id}/settings` answers 422, the results page is never
reached and the modal stays open reading "Request failed (422)". The unsaved
workspace synthesises a revision with no settings, the endpoint requires all
five, and the interface cannot render FastAPI's list-shaped validation error.
The acceptance suite never saw it because every test saves before proceeding.

**D2 — Adjusted hours reach the database but not the screen.** Type 99, give a
reason, Apply, Save: the row holds 99 and still reads "16 h"; the arithmetic and
the scope bar agree with the row. The row shows the resolved figure only once a
calculation run exists, staged patches never reach the displayed figure, the
Apply button turns into "Use library hours" on a blank box and stages a change
on lines nothing changed on, and the editor's local state is never resynced.

**The admin layer** is a set of estimator-styled pages: no section navigation,
no overview, no health, no job register (two of the three jobs leave no run
record), a hard-coded API version, three governed routes outside `/admin`,
unbounded governed lists paged in the browser, no view of estimates or files,
no bulk actions, no way to add Scope Items except one at a time, no database
access management, an audit ledger that cannot tell a connector decision from
a screen decision, and copy that still names the Identity-Aware Proxy and a
"GSIM Steward" as actors.

**The export** puts its header on row 4 under a plain title, sets no widths,
carries a `Story` column nobody fills, the short name only, and every offering.

### 19.2 Schema change register — migration `0011_console_import_and_operations.sql`

| Ref | Change | Status | Why |
|---|---|---|---|
| S19 | New `govern.scope_item_import` — the file (name, sha256, sheet, header row), the column map and the unmapped columns, counts, status `STAGED\|MAPPED\|COMMITTED\|DISCARDED`, source `SPREADSHEET\|CONNECTOR`, who and when | **built** | the record of which file, which columns meant what, who, and what came of it |
| S20 | New `govern.scope_item_import_row` — per row: raw, mapped, issues, status `VALID\|INVALID\|DUPLICATE\|SKIPPED\|CANDIDATE`, the candidate it became | **built** | "what happened to row 41" |
| S21 | `govern.scope_item_candidate` + `import_id`, `import_row_no` (nullable) | **built** | provenance: where a candidate came from |
| S22 | New `govern.job_run` — job name, started/finished, status, actor, summary, error | **built** | the register the console reads; two jobs leave nothing behind today |
| S23 | New `auth.db_access_request` — email, level `READ\|READ_WRITE`, action `GRANT\|REVOKE`, reason, status `OPEN\|APPLIED\|DECLINED`, who requested and who applied | **built** | the console records and tracks database access; applying it is an infrastructure act |
| S24 | New view `mapping.v_console_overview` — one row of counts for the overview | **built** | counts stay in the database, like every other count |
| S25 | Grants, guarded on role existence as 0004–0009 do: `estimator_app` SELECT/INSERT/UPDATE on S19, S20, S23 (no DELETE), INSERT/UPDATE on S22; `estimator_sync` INSERT/UPDATE on S22; `estimator_readonly` SELECT; plus a new database role **`estimator_superuser`** in `roles.sql` (§19.5) with probes in `verify_grants.sql` | **built** | |

`validation.sql` is unchanged and its metrics do not move: no seed row changes.

### 19.3 The backend as a console-grade service

- `GET /api/startup` (no session): the process answered, nothing else. This is
  what the Cloud Run startup probe calls. It must never open the database —
  a probe that does makes the database a precondition for the service existing,
  and a stopped instance then leaves Cloud Run with no healthy container and a
  bare 503 on every address, the welcome page included (§19.6, v1.17.5).
- `GET /healthz` and `GET /api/healthz` (no session; before the SPA catch-all):
  database round trip, version, environment. Neither is what the startup probe
  calls — that is `/api/startup` above, and the distinction is the whole of
  §19.6a. Anything calling from outside
  must use `/api/healthz`: on a `*.run.app` address Google's frontend reserves
  the `/healthz`, `/statusz`, `/varz` family and answers them with its own 404
  before the request reaches the service. A load balancer hides the difference,
  so this only surfaces under `ingress_mode = "run_url"` (§21).
- `VERSION` copied into the image and read by `config.version()`; the API and
  `GET /api/me` carry it.
- A `RequestValidationError` handler turning FastAPI's list into
  `{code: "VALIDATION", rule: "<field>: <message>; …"}` — the rule the
  interface shows, as `errors.py` does for database rules.
- A request-scoped **channel** (`browser` / `connector` / `job`) recorded in
  every audit row's `detail`, set by the connector's dispatcher and by the job
  register — the gap §17.3 named.
- `jobs/_register.py`: `start` / `finish` around all three jobs; the console
  triggers the nightly and snapshot jobs the way it triggers the sync (Cloud
  Run job in cloud, in process locally).
- One list contract for every governed list: `{total, limit, offset, items}`,
  `limit` 1–500, `sort` from a per-endpoint allow-list. Candidates, the three
  linkage tables, users, sync runs, data quality rows and the audit all page
  server-side.
- `_revision_payload` fetches attribution in two grouped queries rather than
  two per line.
- New endpoints: `/api/admin/overview`, `/health`, `/environment`, `/jobs`,
  `/jobs/{id}`, `/jobs/{name}/run`, `/estimates` (read-only, §19.7),
  `/files/exports`, `/files/exports/{id}/link`, `/files/imports`,
  `/scope-items/imports` (§19.4), `/database/users`, `/database/access-requests`,
  `/database/console`, `/connector`; `/api/candidates/bulk-review` and
  `/bulk-publish`; `/api/mapping/*/bulk-decision`; `/api/offering-review/offerings`;
  `/api/sync/sources`. `docs/openapi.json` is regenerated by `make openapi` and
  CI fails when the committed file differs.
- **Estimates are the owner's** (§19.7): `_estimate_for(write=True)`, archive
  and delete become owner-only; an Administrator keeps read access for the
  console's list and nothing more.

### 19.4 Scope Items from a spreadsheet, and through the connector

The same pipeline as the single-item form, applied to many rows at once:
upload → stage (sheet and header detection) → automap (headers normalised and
matched against the thirteen fields plus Designation and Sub-capabilities
through a synonym table; `SI_ID` recognised and ignored — identifiers are
minted, never imported; an ambiguous column is left unmapped and named, never
guessed) → validate every row the way the form is validated (Platform and Role
against the database, hours numeric and monotonic, natural-key duplicates
against the master and inside the file, sub-capabilities inside the legal set,
blanks kept NULL) → correct the mapping and re-check → **commit as candidates
awaiting human review** (product owner: autopopulate, then wait for a person).
Publication stays a reviewer's act through `govern.publish_candidate()`, one
candidate or many at once. The connector reaches the same pipeline with rows
as JSON (`source = CONNECTOR`), so AI-supplied rows get the same validation
and the same wait. New tools: `propose_scope_item`, `import_scope_items`,
`list_candidates`, `review_candidate`, `publish_candidate`,
`get_scope_item_admin`, `set_scope_item_mapping`,
`set_scope_item_classification`, `set_scope_item_lifecycle`,
`console_overview`, `data_quality_view`. Deletion, users and roles, database
access, synchronisation and file exports stay unexposed (§17.5). §17.3 is
superseded to this extent: the owner has chosen to let the connector propose,
review, publish, map, classify and retire library rows, and every such row in
the ledger now carries `channel = connector`.

### 19.5 Super database users, and the database console

The instance stays **private-IP only** (product owner, 2026-09-15: the Cloud
SQL Auth Proxy, not a public address). A new database role
`estimator_superuser`: SELECT on all ten schemas; INSERT/UPDATE/DELETE on
`gsim`, `mapping`, `estimate`, `govern`, `auth`; INSERT on the two ledgers;
never UPDATE/DELETE on `audit.audit_event`, `insight.estimate_event` or
`govern.scope_item_deletion`, never a write on `capref`/`offref`, never CREATE.
`estimator_readonly` is the READ level. Who holds either is a Terraform
variable `database_users` creating Cloud SQL IAM users (`CLOUD_IAM_USER`) with
`cloudsql.client` and `cloudsql.instanceUser`, and the gate job grants the role
after `roles.sql` — membership is exactly the list. The console records
access requests (S23) and shows the fulfilment steps; it never creates a
Cloud SQL user itself. The Database console screen carries deep links built
from the environment — Cloud SQL Studio (query and edit in the browser), the
instance page, Cloud Shell — and the connection commands: the Auth Proxy with
automatic IAM authentication and `psql`, and, for an Administrator, the
in-VPC `psql` through the gate job that `grant_roles.sh` already uses.

### 19.6 Cost (billing analysis, 15 Aug – 14 Sep 2026, Development: $48.44)

| Driver | Share | What changes |
|---|---|---|
| Cloud SQL `estimator-development`, `db-custom-1-3840`, 12% CPU | 72% | Development moves to a shared-core tier (`db-g1-small`, 1.7 GB; `max_connections` lowered to fit); an **office-hours schedule** stops the instance outside 07:00–20:00 Mon–Fri (Cloud Scheduler → Cloud Run job → `gcloud sql instances patch --activation-policy`), which pauses vCPU and RAM billing; PITR and 14 backups kept. Staging and Production sizing unchanged |
| External HTTPS load balancer | 25% | Kept: it terminates the custom domain and the managed certificate and is the only ingress to the service (`INGRESS_TRAFFIC_INTERNAL_LOAD_BALANCER`). Its base charge is a forwarding rule, already one. The alternative — the `run.app` URL with ingress ALL — gives up the domain and the certificate for a development environment that people share links to; not taken. Re-evaluated if Development is ever idle for a month |
| Secret Manager, Cloud Run, others | 3% | Nothing to do: the service scales to zero and secrets are read at start |

The application itself is already cheap to run: one container, scale to zero,
one pooled connection minimum. The health probe added in §19.3 does not keep
an instance warm (Cloud Run probes only a starting instance).

### 19.7 Decisions applied (product owner, 2026-09-15)

1. **Cloud Shell access** goes through the Cloud SQL Auth Proxy; no public IP.
2. **Spreadsheet imports** autopopulate the same way a custom Scope Item is
   added — then wait for human review. No publish-on-commit.
3. **Estimates belong to their owners.** An Administrator may list and read
   them for the console and may not change, archive, delete or reassign them.
   The existing write path that admitted an Administrator is closed.
4. **The connector may write** to the library through the same routes, gated
   the same way, recorded with its channel.
5. **Cost**: the Development database moves to a shared-core tier with an
   office-hours schedule; the load balancer stays.

### 19.8 Delivery sequence

| Stage | Contents | Accepted when |
|---|---|---|
| A | This section | recorded |
| B | D1 and D2; owner-only estimate writes; validation rendering; stale copy | contract suite; AC-001..030 green plus AC-031 (Proceed from a never-saved draft) and AC-032 (an adjustment shows before Calculate; a line saves on its own) |
| C | The export | export tests; the workbook opened and checked |
| D | Migration 0011, `estimator_superuser`, health, version, channel, job register, list contract, revision payload, OpenAPI check | `make db-gate` on a fresh database; the upgrade path 0001–0010 + roles then 0011 + roles; contract suite |
| E | Import pipeline and screen, console endpoints, bulk actions, connector tools, docs | contract tests; AC-033 (import end to end: upload, correct one mapping, commit, a reviewer publishes one, it appears in the catalogue with its inheritance) |
| F | The console shell and every screen; routes under `/admin` with redirects | acceptance suite green (AC-013 updated, AC-034 overview and health, AC-035 database access request); budgets |
| G | Terraform (probe, env, `database_users`, cost schedule), scripts, RUNBOOK, VERSION 1.17.0, BUILD_LOG | Development gate job green; deployed smoke |

### 19.9 As built (2026-09-15, v1.17.0)

Stages A–G are in the repository and Development runs them: v1.17.5 is
deployed, with the image digest and the live smoke recorded in BUILD_LOG.

**Two rows below were superseded on 2026-09-16.** They are kept as written
because this is a dated register, not a description of today. I19a's startup
probe moved from `GET /healthz` to `GET /api/startup` (§19.3) — a probe that
opens the database makes the database a precondition for the service existing.
I19c's office-hours schedule is withdrawn for Development (§19.6a); Staging
keeps it.

Infrastructure register:

| Ref | Change | Status | Why |
|---|---|---|---|
| I19a | Cloud Run service: startup probe `GET /healthz`; env `ESTIMATOR_GCP_PROJECT`, `ESTIMATOR_SOURCES_BUCKET`, `ESTIMATOR_INSIGHT_JOB`, `ESTIMATOR_SNAPSHOT_JOB`; `run.invoker` on the two console jobs; `storage.objectViewer` on the sources bucket | **built** | §19.3: the console runs jobs, lists sources and builds links from names only |
| I19b | `database_users` (map of address → level): `google_sql_user` CLOUD_IAM_USER, `cloudsql.client` + `cloudsql.instanceUser` per address; the gate job runs `db/bootstrap/apply_db_users.sh` after `roles.sql` from `ESTIMATOR_DB_USERS`, granting the level and revoking every other person's | **built** | §19.5: membership is exactly the map; the console records, infrastructure applies, the database is checked before a request is marked applied |
| I19c | Development: `db-g1-small`, `max_connections` 50, `sql_office_hours` (Cloud Scheduler PATCH of the activation policy, ALWAYS 07:00 / NEVER 20:00 Pacific, weekdays, as `estimator-sql-schedule` with `cloudsql.editor`); `job_schedules` moved to 16:00 UTC; Terraform ignores activation-policy drift | **built** | §19.6: the instance was 72% of the bill at 12% CPU; a stopped instance bills storage only. Done with a scheduler calling the Admin API directly rather than a job, because there is nothing for a container to add |
| I19d | `sql_point_in_time_recovery` knob (default on) | **built** | in case the shared-core tier refuses PITR on apply; Development keeps it on until the apply says otherwise |
| I19e | Scripts `infra/scripts/apply_db_users.sh`, `infra/scripts/db_access_check.sh`; RUNBOOK §2 (office hours), §3c (import), §6a (database access), §7 (cost); `docs/ADMIN_CONSOLE.md` | **built** | |

Not verified here: `terraform validate` against the provider schemas (the
registry is unreachable from the build container; `terraform fmt -check`
passes and the resource shapes follow the provider's documentation), and the
apply itself. Both belong to the Development release.

---

### 19.5a Asking the database a question (2026-09-16, v1.18.0)

§19.5 gave a person a database login: Terraform creates the Cloud SQL IAM user,
the gate job grants the level, the console records the request. What it never
gave them was a way to *reach* the instance. It has no public address
(TRD-SEC-003) and answers only inside its VPC; Cloud Shell is not in that VPC
and neither is Cloud SQL Studio's connect path. So an Administrator holding
every role in this application, with a login granted and verified, still could
not run `SELECT count(*)`. The documented routes assumed a network position
nobody had, and RUNBOOK §6a asserted two things that were simply untrue.

The service is in the VPC, and `db/bootstrap/roles.sql` already gives
`estimator_app` SELECT on every schema. So it can ask on the Administrator's
behalf: `POST /api/admin/database/query`, one statement, rows back.

**It borrows the application's reach, never its write privileges.** Four things
stand between it and a write, because any one alone would be a single point of
failure:

| Guard | Stops |
|---|---|
| Must begin `SELECT` or `WITH`, comments stripped first | `DELETE`, `DROP`, and a write disguised behind `-- comment` |
| No second statement | `SELECT 1; DROP TABLE …` |
| Transaction opened READ ONLY | a data-modifying CTE, `SELECT INTO`, a volatile function that writes |
| Own connection, rolled back either way | anything reaching the request's transaction |

`statement_timeout` at 15 seconds bounds it, because the pool has ten
connections and one careless join would otherwise hold one while everyone
waits. Rows are capped and the answer says when it cut.

Gated on ADMIN alone, deliberately **not** on `database_users` as well. That
map is Terraform's, and requiring an apply before an Administrator may count a
table is precisely the friction this removes. Every statement is audited under
the person's address, which is what makes a shared reach accountable.

Writing stays where §19.5 put it: a person's own IAM login at READ_WRITE. A web
console that can write to a governed database is a different decision from one
that can read it, and this is not that decision.

---

### 19.6a The office-hours stop, withdrawn (2026-09-16, v1.17.5)

The stop window above is the cheapest arrangement and was the wrong one. It was
set to 07:00–20:00 Pacific on weekdays because that is where the project is
registered; the people who use this environment work outside those hours and at
weekends, so it was shut precisely when they arrived, and the first thing they
met was an unstyled 503. `sql_office_hours` is now `enabled = false` for
Development, and the variable keeps its default of `false` for anything new.

Two lessons, both recorded because they are cheap to repeat. A saving measured
only in dollars is not measured: an environment nobody can reach saves nothing
worth having. And a window has to be set from the hours actually worked, not
from the region a project happens to sit in.

The second half of the failure was ours rather than the schedule's: the startup
probe opened the database, so a stopped instance meant the service could not
start at all. That is fixed in §19.3 — the probe now answers for the process,
and the database's state is a separate question with its own address. The
schedule is now safe to reinstate for any environment where a window genuinely
fits, which is what makes withdrawing it here a choice rather than a retreat.

---

## 20. Keeping a small workload small (2026-09-15, v1.17.1)

§19.6 acted on the billing analysis: a shared-core tier and an office-hours
stop for Development. Asked afterwards to look at the whole Google Cloud
component for a small internal workload, I measured the thing first.

| Fact | Value |
|---|---|
| Database size, fully seeded | 32 MB |
| Largest table, `capref.l4_feature` | 15 MB, 12,201 rows |
| Scope Items | 387 |
| Expected concurrent users (TRD-PRF-004) | fewer than 50 |
| Provisioned disk before this change | 20 GB |

The data is about one six-hundredth of the disk under it and fits in the
instance's memory many times over. Almost nothing in the bill is driven by
use; it is fixed overhead per environment. That reframes the problem: tuning
the tier has a low ceiling, and the levers that matter are structural.

### 20.1 What this release changes

| Ref | Change | Status | Why |
|---|---|---|---|
| I20a | Lifecycle rules on all four buckets: superseded versions bounded by count and age; current objects of `exports` and `sdw-uploads` expire | **built** | Versioning was on and nothing ever deleted, so every superseded object was kept forever. This is the only line that grew without bound with use |
| I20b | Artifact Registry cleanup policies: KEEP the most recent releases, DELETE what is older | **built** | Every release pushed an image carrying a Node build, Python, pandas and the Auth Proxy, and none ever expired. KEEP wins over DELETE, so rollback targets survive their age |
| I20c | `disk_autoresize_limit`, and `sql_disk_size` default 10 GB | **built** | A disk that only grows needs a ceiling. 10 GB is three hundred times the working set; Development stays at 20 because Cloud SQL cannot shrink a disk |
| I20d | `cpu_idle = true` with Cloud Run's own default limits stated | **built** | Request-based billing, written down rather than inherited. An instance lingering after a burst costs nothing |
| I20e | Development: point-in-time recovery off, 7 retained backups | **built** | The gate job reseeds this database from the source files, so a point between two daily backups is worth nothing and its transaction log retention is not free |
| I20f | Staging: office hours and the same backup posture, keeping Production's SIZE | **built** | Staging exists to prove a promotion, not to be available. It keeps the shape promotion is tested against and gives up the uptime |
| I20g | An empty `job_schedules` entry leaves a job unscheduled; the dataset snapshot is unscheduled outside Production | **built** | It fired on the 1st whatever the weekday while the instance is up only on weekdays, and the application refuses it outside Production regardless. It stays runnable on demand |
| I20h | `EXPORT_FILE_EXPIRED`: the download says the file is gone and the revision can be exported again | **built** | I20a means an export record now outlives its file. Without this the download failed on a missing file instead of explaining itself |

### 20.2 What was already right, and stays

Direct VPC egress rather than a Serverless VPC Access connector, which would
add billed instances for nothing. Scale to zero outside Production. A startup
probe that keeps no instance warm. A reserved address attached to a forwarding
rule rather than idle. None of these needed changing and all of them are the
reason the application's own compute is effectively free at this size.

### 20.3 The levers deliberately not pulled

- **The load balancer, $12.17 a month per environment.** A Cloud Run domain
  mapping or the bare `run.app` URL would remove it. Both require ingress
  `ALL`, which drops the network boundary and leaves the application's own
  sign-in as the only gate. That is the security posture the product owner
  set, so it is not mine to trade for twelve dollars.
- **Regional high availability on Production.** Roughly halves the database
  line and is the largest remaining lever. It trades away the recovery posture
  of a system of record holding an append-only audit ledger. A business
  decision, recorded here and not taken.
- **Collapsing three environments into two.** The continuous integration gate
  already runs migrate, seed, `validation.sql`, the contract suite and the full
  acceptance suite against a fresh PostgreSQL on every pull request, which is
  most of what Staging would tell anyone. Dropping Staging would save an entire
  environment. It changes the promotion model, so it is a decision rather than
  a tidy-up.
- **Self-managed PostgreSQL on a free-tier instance.** Takes the database bill
  to nearly nothing and takes managed backups, point-in-time recovery,
  patching and identity-based login with it. The wrong economy for a governed
  record.

### 20.4 Estimated effect

| Shape | Estimated monthly |
|---|---|
| Development as billed, 15 Aug to 14 Sep | 48.44 |
| Development after §19.6 | ~28 |
| Development after this release | ~25 |
| Three environments at the original sizing | ~145 |

List-price estimates, to be confirmed against a full billing cycle. The
storage and registry rules are worth little today and are the difference
between a bill that is flat and one that climbs with every release and every
export.

---

## 21. Serving without a load balancer (2026-09-15, v1.17.2)

§20.3 listed the load balancer as a lever it would not pull on its own, because
removing it trades away the network boundary. The product owner then asked for
it directly: *"If there is a way this application can properly function without
a load balancer the better. It skyrockets monthly billings."* That is the
decision, and this section records what it costs as well as what it saves.

### 21.1 Three ways in, chosen per environment

`ingress_mode` selects one:

| Mode | Hostname | Certificate | Monthly | Ingress |
|---|---|---|---|---|
| `load_balancer` | `var.domain` | Google-managed, on the balancer | a forwarding rule, always | balancer only |
| `domain_mapping` | `var.domain`, unchanged | Google-managed, on Cloud Run | nothing | all |
| `run_url` | Cloud Run's own address | Google's, automatic | nothing | all |

Development takes `domain_mapping`: **the address people already use does not
change**, and neither does the OAuth client's authorised redirect URI, which is
the part that silently breaks every sign-in when it is got wrong. Staging takes
`run_url`, because nobody bookmarks Staging. Production keeps the balancer.

### 21.2 What is actually given up

In both cheaper modes the service must answer directly, so ingress opens to
all. The comment beside `public_invoker` in the module used to name three
independent bounds; the first of them is now gone in those modes, and the
comment says so rather than continuing to claim it. What remains is what the
application itself enforces, and it is the same in every mode:

- every route under `/api` requires a session cookie this deployment signed,
- `/auth/callback` issues a session only for a verified `@zennify.com` account
  and only when the state matches the cookie that started the round trip,
- the unauthenticated surface is the welcome page, the bundle and the sign-in
  round trip, never data.

That was already the real gate. §12 made the application own the session, and
the module's own comment has said since then that in oauth mode "the load
balancer is a router, and the application is the gate". Removing the router
does not move the gate. It does remove a layer, and on a bad day that layer is
what would have kept an unauthenticated request from reaching the process at
all. Production keeps it for that reason.

`auth_mode = "iap"` is incompatible with both cheaper modes, because the proxy
attaches to a backend service that no longer exists. A precondition on the
Cloud Run service fails the plan rather than letting a deployed environment
fail every sign-in. The §12 rollback therefore costs a load balancer, which is
worth knowing before it is needed.

### 21.3 The cutover, and its two sharp edges

- **DNS.** `domain_mapping` publishes its own records. The A record pointing at
  the balancer's address must be replaced by them, and the domain must already
  be verified for the project. Until DNS propagates the hostname does not
  resolve to the new target, so this is a cutover with a window, not an
  in-place edit. RUNBOOK §8 has the order.
- **The redirect URI.** `run_url` changes the origin, so
  `<public_url>/auth/callback` must be added to the OAuth client before anyone
  tries to sign in. `domain_mapping` keeps the origin and needs nothing.
  Development is on `domain_mapping` precisely so this edge does not exist
  where people actually work.

`run_url` also cannot know its own address until the service exists, so
`public_url` is supplied on a second apply from `terraform output
run_service_uri` — the pattern `iap_audience` already established.

### 21.4 Estimated effect

| Environment | Mode | Estimated monthly |
|---|---|---|
| Development, as billed 15 Aug to 14 Sep | load_balancer | 48.44 |
| Development, after §19.6 and §20 | load_balancer | ~25 |
| Development, after this release | domain_mapping | ~13 |
| Staging, were it stood up | run_url | ~9 |
| Production, unchanged | load_balancer | ~45 |

List-price estimates, and Development's figure assumed the office-hours stop.
Running around the clock from v1.17.5 (§19.6a) adds roughly $11–13 a month. The
remaining bill is then almost entirely the database, which is the floor for a
managed PostgreSQL that keeps backups.

### 21.5 Not verified here

`terraform validate` against the provider schemas, and the apply itself. The
provider registry is unreachable from the build container, so `terraform fmt`
and the resource shapes are all that could be checked. `google_cloud_run_domain_mapping`
is the one resource in this change with real deployment risk: Google still
labels mappings a preview and not every region offers them. If the apply
refuses it, `ingress_mode = "run_url"` is a one-line fallback that costs
nothing but the address people type, and `load_balancer` restores exactly
what is there today.


---

## 22. The QA and connector audit, answered (2026-09-22, v1.20.0)

Three agents were run over the application as it stood at v1.19.0: a QA audit,
a connector accuracy audit, and market research. The three gates were green
throughout — 345 backend tests, no OpenAPI drift, a clean typecheck and build —
so everything below is a defect the suite did not reach. This section records
what was found, what was decided, and what was done.

Two of the most serious findings were in code written five days earlier, in the
query console of v1.18.0. They are listed first because they are the ones whose
absence from the ledger would have been hardest to notice later.

### 22.1 The product owner's decision

> "Scope item mapping should not be written straight to approved until confirmed."
> — product owner, 2026-09-22

`PUT /admin/scope-items/{si_id}/mapping` and `.../classification` wrote their
rows at `APPROVED`, with `reviewed_by` set to whoever made the request. They
were the only place in the application where linkage was declared rather than
reviewed, and the connector's own server instructions say the opposite:
*"Linkage is reviewed, not computed… anything proposed is a candidate awaiting
a person."*

**What changed.** Both routes now write `PROPOSED` — which is the column's own
default in `schema.sql`, not a new state — and the existing Capability Mapping
Review queue confirms them. `decide_item_link` and
`decide_capability_classification` already existed for exactly these two
tables; nothing new was built, and no DDL was touched.

**What this means in practice.** Until a reviewer confirms it, the item goes on
resolving to its Group's approved bridge. `v_scope_item_feature` counts only
`APPROVED` narrowing rows and the derived views read only `APPROVED`
classifications, so a proposal reaches no capability filter, no offering filter
and no estimate line. The screen says so in a note beside the picker, and the
proposal appears in `v_pending_review` like every other row awaiting a person.

**Clearing still takes effect at once.** An empty `sub_cap_ids`, or a null
classification, deletes the item's own rows and returns it to its Group's
approved bridge — a baseline a reviewer has already seen. That direction
widens nothing and needs no second opinion.

**A re-proposal never inherits a previous approval.** The classification upsert
used to keep `mapping_status = 'APPROVED'` on conflict, so changing a
classification silently kept the approval a reviewer gave the *previous* one.
It now returns the row to the queue and clears `reviewed_by`.

### 22.2 The query console (defects in v1.18.0)

- **The ledger omitted every refusal.** `record_audit` sat after the statement
  check and after the `except psycopg.Error`, and an `HTTPException` rolled the
  request's transaction back with it — so an Administrator probing
  `DELETE FROM gsim.scope_item` fifty times left no trace at all, while the
  endpoint's own docstring promised "every run is audited". Refusals and
  failures are now returned as responses rather than raised, so the audit row
  the same transaction wrote is committed with them. Every row carries an
  `outcome`.
- **The one-statement guard was bypassable.** The comment stripper was not
  literal-aware: a `--` inside a quoted string swallowed the rest of the line,
  taking the real semicolon with it, and psycopg's simple query protocol ran
  both statements. Only the read-only transaction stood between that and a
  write — and the file's own comment says one layer is not enough. It is now a
  proper scanner that understands `'…'`, `E'…'`, `"…"`, `$tag$…$tag$`, `--` and
  nested `/* … */`, and masks them to equal length so offsets still line up.
  The same change fixes the opposite error: `SELECT 'a;b'` was refused for
  containing a semicolon that is part of the text.
- **Results were capped by rows and not by size.** 1000 rows × 20 kB is 20 MB
  in a 512 MiB container, materialised three times on the way out. There is now
  a 4 MB budget alongside the row cap and a 32k limit per cell, and `truncated`
  covers both.
- **It took a second pooled connection while holding the first.** Ten
  concurrent queries waited on an eleventh that could not come, and
  `PoolTimeout` surfaced as a 400. The statement now runs on a connection of
  the console's own, outside the pool, bounded to four at once; a fifth is told
  503 `QUERY_BUSY` rather than starving the application.
- **A zero-column result reported no rows** (`cur.description` is `[]`, which is
  falsy but not `None`), and **the storage health probe leaked a file** on every
  failed check.

### 22.3 The imports

- **Any unreadable upload returned 500.** `_parse_sdw` called
  `openpyxl.load_workbook` with no guard, on flow F08 — a core estimator path —
  while its sibling thirty lines away answered 422 `UNREADABLE_FILE` for the
  same file. A renamed .csv, a PDF or half a download is the person's file, not
  a fault, and is now answered as one. A workbook with no sheets is too.
- **The worksheet upload had no bounds.** The governed importer has enforced
  5 MB and 2000 rows since it was written; the estimator's own path read the
  whole upload into memory and then issued statements per row. It now keeps the
  same two bounds.
- **`only_rows: []` committed every row.** `if body.only_rows` read an explicit
  empty list as "no filter" — the exact opposite of what someone who deselected
  every row asked for. It is `is not None` now.
- **Re-discarding a discarded import silently overwrote the reason** it was
  discarded for. It is a 409, the way `remap_import` already answered.

### 22.4 The connector

- Six `decide_*` tools said **"Needs the Reviewer role"**. The routes are gated
  on `identity.GOVERNED`, which is `("ADMIN",)`. `CAPABILITY_MAPPING_REVIEWER`
  and `OFFERING_MAPPING_REVIEWER` are real seeded roles, so someone holding
  exactly one of them got a blanket 403 that read like a bug in the system.
- `propose_scope_item` pointed the model at a legal-set endpoint and at "one of
  the six roles" — **neither of which the catalogue exposed**. `vocabulary` and
  `legal_binding_set` are now tools; both are `current_user`-only reads.
- `data_quality_view` declared a free string where the route has a closed list
  of ten, so a guessed name 404s with no 422 for the catalogue walk to catch.
  The enum is now generated from `DQ_VIEWS` itself.
- `create_estimate` and `add_line` **hid the idempotency keys** their routes
  were built for, so a dispatcher timeout duplicates an estimate or a line.
- The three mapping-link list tools **hid pagination**, truncating silently at
  500 on exactly the lists a person decides approvals from.
- `create_revision` was annotated `destructiveHint: false` although it
  permanently supersedes the previous revision.
- **`x-estimator-channel` was trusted from any request.** The connector's own
  rows were genuine, but any signed-in caller could stamp `channel = connector`
  on theirs — which is the one claim the field exists to make. The header is
  now believed only with a token minted per process that never leaves it.
- `update_line` silently preferred `clear_override` over `adjusted_hours`. Both
  together is now 422 `OVERRIDE_AMBIGUOUS`: neither reading is safe to guess.
- An explicit `null` never reached the body, because `Tool.split` dropped every
  `None`. The outcome was right by accident (the route's own default). It now
  keeps a `None` whose property schema declares one.

### 22.5 What was added to the tests

Every finding above has an acceptance test that fails on the old code. Beyond
those:

- **`backend/tests/test_mcp_contract.py`** — 208 assertions diffing all 51
  tools against the application's own OpenAPI document, with no database and no
  requests. FastAPI drops an unknown body field or query parameter rather than
  refusing it, so the next bug of the `lifecycle_status` shape would be a silent
  no-op that the catalogue walk — which asserts *reach* — cannot see. This
  would have caught the original bug without a database.
- **The catalogue walk now asserts effect, not just reach.** It reads each write
  back: the five settings, the quantity and tier, the override *with its
  reason*, the cleared override, the retired lifecycle. It sends every
  previously-unsent optional property — thirteen of them — so a rename of any
  one fails CI.
- **AC-036** — the query console had zero end-to-end coverage despite carrying
  test hooks. It now runs a question, a refused write, a literal semicolon, the
  hidden-comment bypass, the row limit, and checks the refusals reached the
  ledger.
- **The export link** — a tampered token, an expired token, a token signed for
  another export, the 410 when the file has expired, and `CALCULATION_STALE`
  against `NO_CALCULATION_RUN`.

### 22.6 Left as follow-ups

- `GET /api/estimates` has no pagination at all, at either the route or the
  tool. It is bounded in practice by how many estimates exist.
- The connector has no client-credentials grant, so no machine-to-machine
  integration is possible without a person's refresh token. Adding one is about
  a day of code and a governance conversation about what "the actor" means for
  an audit row nobody signed.
- There is no external identifier on any entity, so nothing joins an estimate to
  a CRM record. That is DDL, and DDL needs approval here.

## 23. A failure can be answered (APPROVED and BUILT 2026-09-22, v1.21.0)

> "The overview fails in the admin console are persistent and that is a bug.
> In case of a failure it should not stay in the overview for good."
> — product owner, 2026-09-22

**Approved by the product owner on 2026-09-22 and built as v1.21.0.** The DDL
below is `db/migrations/0012_a_failure_can_be_answered.sql`; the endpoint, the
Jobs-screen control, AC-038 and six backend tests are in the same release.

### 23.1 What is actually wrong

`_job_health` (`backend/app/modules/console.py:57`) reads one row per job —
`SELECT DISTINCT ON (job_name) … ORDER BY job_name, started_at DESC` — and the
Overview flags it while its status is `FAILED` or `STALE_RUNNING`. A failure
therefore clears only when a *newer run supersedes it*. Nothing else in the
application can clear it: the only writes to `govern.job_run` anywhere in the
backend are the `INSERT` in `register.start()` and the `UPDATE` in
`register.finish()`. There is no reaper and no acknowledgement.

That gives two defects, of different severity.

**A. `scope-item-import` nags for good.** It is in `register.JOBS` with the
schedule `"on demand"`. No scheduler will ever produce a newer run, so one
failed import pins a row on the Overview and a digit on the rail's badge
permanently — until a person happens to import another spreadsheet and it
succeeds. The author saw this exact problem for *overdue* and wrote
`"overdue": name != "scope-item-import" and …` on line 80; `FAILED` and
`STALE_RUNNING` did not get the same thought. This is the "for good" the
product owner reported.

**B. An abandoned `RUNNING` row can never resolve itself.**
`register.recorded` closes its row only if the process survives to close it.
Kill the container — a deploy, an OOM, or Development stopping its instance
outside office hours (§19.6) — and the row keeps `status='RUNNING'`,
`finished_at` NULL, for ever. After `STALE_AFTER_HOURS/4` (90 minutes for an
import) the console reads it as `STALE_RUNNING`. An in-process import running
at instance-stop time produces one of these *reliably*, not occasionally.

For the three scheduled jobs a later successful run does supersede the bad row,
so those self-clear within a night, a week or a month. Slow, not permanent. The
permanent case is A; B is wrong data in every case.

### 23.2 What is NOT proposed, and why

Ageing a failure out of the list after N days needs no schema change and would
ship today. It is the wrong answer here. `govern.job_run`'s own table comment
says the point of the register is that a dead job is *"flagged rather than a
silence nobody notices"*. A failure that goes quiet because time passed is that
silence, arriving on a timer. Nothing in this application hides a governed fact
to make a screen tidier, and this must not be the first thing that does.

### 23.3 Proposed: a person answers it, and that is recorded

An Administrator acknowledges a specific failed run, with a reason. The run
leaves the Overview and the rail's badge; it stays in the Jobs screen, marked
acknowledged, with who and when and why; and an audit event is written. The
failure is not deleted, not hidden and not forgotten — it is *answered*, by a
named person who is now on the record as having looked at it.

This follows the rule the application already applies to an hours override:
an override without a reason is rejected. A silenced failure without a reason
should be rejected for the same reason.

**A `STALE_RUNNING` row is acknowledged too, and closing it is the acknowledgement.**
No background reaper, no lazy write from a `GET`: the row is closed by the
`POST` that answers it, and until someone answers it the register goes on saying
truthfully that the run never finished. Inventing a `finished_at` the system
never observed would be worse than the stale row.

### 23.4 The DDL (applied as migration 0012)

One new migration, `db/migrations/0012_a_failure_can_be_answered.sql`.
`handoff/database/schema.sql` is not edited. No existing column, constraint or
index is altered or dropped. Every addition is nullable, so existing rows are
valid unchanged and the migration needs no backfill.

```sql
ALTER TABLE govern.job_run
  ADD COLUMN acknowledged_at   timestamptz,
  ADD COLUMN acknowledged_by   text,
  ADD COLUMN acknowledged_note text;

-- all three together or none: an acknowledgement without a person or without
-- a reason is not an acknowledgement
ALTER TABLE govern.job_run ADD CONSTRAINT job_run_acknowledged_together CHECK (
  (acknowledged_at IS NULL AND acknowledged_by IS NULL AND acknowledged_note IS NULL)
  OR (acknowledged_at IS NOT NULL AND acknowledged_by IS NOT NULL
      AND acknowledged_note IS NOT NULL AND length(btrim(acknowledged_note)) > 0));

-- only a failure can be answered: a succeeded run has nothing to answer, and a
-- run still honestly RUNNING is closed by the same statement that answers it
ALTER TABLE govern.job_run ADD CONSTRAINT job_run_acknowledge_only_a_failure CHECK (
  acknowledged_at IS NULL OR status = 'FAILED');
```

No grant changes: migration 0011 already grants `SELECT, INSERT, UPDATE ON
govern.job_run TO estimator_app`, which is table-level and covers new columns.
So **no `apply_grants.sh` run** is needed for this release — the trap recorded
in `release.sh` does not apply.

### 23.5 The code that followed approval

- `POST /admin/jobs/runs/{run_id}/acknowledge`, Administrator only, body
  `{"note": "..."}` with `_stated()` so a blank reason is refused. It sets the
  three columns; if the row is still `RUNNING` the same statement closes it
  `FAILED`, `finished_at = now()`, with the abandonment stated in `error`.
  Refuses a `SUCCEEDED` run and an already-acknowledged one.
- `record_audit(..., "ACKNOWLEDGE_JOB_FAILURE", "govern.job_run", run_id, ...)`.
- `_job_health` selects `acknowledged_at` and returns it; `overview` skips a run
  that carries one when building `attention`. The Jobs screen keeps showing it.
- Jobs screen: an *Acknowledge* control on a failed run, asking for the reason;
  an acknowledged run shows who answered it and when.
- Connector: no new tool. Acknowledging a governance failure is a person's act
  at the console, not something to hand an agent.

### 23.6 Acceptance test

**AC-038**: a job run is recorded FAILED; it appears in the Overview's attention
list and in the rail's badge; acknowledging it without a reason is refused;
acknowledging it with one removes it from both while it stays visible and marked
in the Jobs screen; the audit ledger carries `ACKNOWLEDGE_JOB_FAILURE` with the
actor and the reason; and a *second* failure of the same job appears again —
acknowledgement answers one run, it does not mute the job.

### 23.6a A third defect, found by testing rather than by reading (FIXED, v1.20.2)

The two defects above were read out of the code. Running the console proved
both, and turned up a third that neither reading found, in one click from the
Jobs screen.

`dataset-snapshot` is Production-only. Its guard was raised **inside**
`with register.recorded(...)` (`console.py`, and the same shape in
`dataset_snapshot.main()`), and `recorded` catches every exception —
`HTTPException` and `RuntimeError` alike — closes the run `FAILED` and
re-raises. So an Administrator who clicked *Run* outside Production got the
correct refusal **and** a `dataset-snapshot failed` that could never leave the
Overview, because the job can only succeed in Production and no later run could
supersede it. A guard rail firing was recorded as a job failure.

Measured before the fix:

    POST /admin/jobs/dataset-snapshot/run  ->  409 PRODUCTION_ONLY
    govern.job_run                         ->  1 row, FAILED
    overview.attention                     ->  ['dataset-snapshot failed', ...]   (permanent)

**Fixed without DDL and without approval, because there is no decision in it:**
the guard was hoisted above the run register on both paths, so a refusal is
settled before a run is opened — there is nothing to fail and nothing to clear.
It is hoisted above the Cloud Run dispatch too, which is the path a deployed
environment takes (`ESTIMATOR_SNAPSHOT_JOB` is set by
`infra/modules/estimator/main.tf:520`), so Development is fixed and not just
the local process. Asked explicitly with `allow_nonprod`, the job still runs
and is still recorded.

Covered by `test_a_refused_job_leaves_no_failure_behind`, confirmed to fail on
the unfixed code (`assert 3 == 2` — the refusal added a row).

This reduces what §23.3 has to carry: one of the three ways a permanent
failure could appear was not a real failure at all.

### 23.7 What this does not change

No change to the GSIM, the catalogue, linkage, estimates, roles, the schema of
record, `load_backend.py`, or any source workbook. Version 1 still resolves
hours only.

## 24. A write was answered before it was durable (2026-09-23, v1.21.1)

> "Fix the acceptance criteria that constantly fails. Conduct a root cause
> analysis and identify what makes it fail and why."
> — product owner, 2026-09-23

The acceptance suite failed on CI at four different tests across five runs
(AC-023 twice, AC-031, AC-008) while passing locally every time. It was not four
flaky tests. It was one defect in the application, and the tests were right to
fail.

### 24.1 What the failing page showed

The reproduction kept Playwright's failure artefact, and the captured page ended
the argument:

    status: "second.admin@zennify.com registered."      <- the write succeeded
    table: e2e-admin@zennify.com
           e2e-estimator@zennify.com                    <- and is not in the list

Thirty seconds after a write the interface had been told succeeded, the list it
fetched did not contain it. Not slow — absent, and permanently so: nothing
refetches, so the row stayed missing until the page was reloaded.

### 24.2 The mechanism

`get_db` hands each request a pooled connection through a `yield` dependency:

```python
def get_db(request: Request):
    with request.app.state.pool.connection() as conn:
        yield conn
```

The commit is the pool context manager's, on exit. **FastAPI runs a `yield`
dependency's exit code after the response is sent.** So the order was:

1. the endpoint writes on its pooled connection, uncommitted;
2. the response goes to the client — *the caller is told the write succeeded*;
3. the dependency unwinds and the transaction commits.

Between 2 and 3 the write is invisible to every other connection. A browser's
follow-up read goes out on the same keep-alive socket microseconds later, is
served on a **different** pooled connection, and reads the state from before the
write. The screen then renders a list without the row, and stops.

### 24.3 Measured, not argued

`qa/concurrency/read_after_write.py` measures it directly. Two details decide
whether it reproduces, and getting either wrong hides it completely:

- **Keep-alive.** A first probe used `urllib`, which opens a fresh TCP
  connection per call. The handshake alone is wider than the window: it measured
  **0% across 80 writes** on a machine whose real rate was 15%, and nearly sent
  this investigation down a dead end.
- **Real contended cores.** On an idle machine the commit lands before the next
  request is parsed. The load has to come from separate processes — Python
  threads share the GIL and do not load anything.

With the server, PostgreSQL and six busy processes pinned to two cores, standing
in for a two-vCPU runner:

| | reads that missed their own write |
|---|---|
| before | **9 of 60 (15%)**, the row appearing 5.9–21.2 ms later |
| after | **0 of 60 (0%)** |

And the suite itself, eight runs under the same constraint: **2 failures before,
0 after**.

### 24.4 The fix

`get_db` publishes the connection on `request.state`; the HTTP middleware
commits it through `db.commit_request_connection()` while the response is still
in hand. No caller is told a write succeeded before it is durable.

What deliberately did **not** change: the commit is unconditional, not gated on
status. A refusal still commits what it wrote, which is how the query console's
ledger records an attempted write (`console._answer`), and only a raised
exception rolls back — still through the pool, as before. The contract suite
overrides `get_db` with its own transaction-bound connection and publishes
nothing, so it lands on the None branch and its rollback discipline is untouched.

### 24.5 What this was not

Recorded because each was believed, and disproved by measurement rather than by
argument:

- **Not a slow runner.** The four CI failures were attributed to a runner of
  varying speed and the assertion timeout was raised for it (v1.21.0). The
  captured page later showed the row absent after 30 s, which no amount of
  slowness explains. That change stands on its own merits and fixed nothing here.
- **Not a stale-response race in the client.** `useLoad` already discards
  outdated fetches by sequence number.
- **Not a double-fired handler.** One `selectOption` writes exactly one
  `GRANT_ROLE` to the audit log.
- **Not a leaked read-only transaction.** The query console connects outside the
  pool precisely so its `READ ONLY` can never reach a pooled connection.
- **Not a polluted database.** CI reseeds between the contract tests and the
  acceptance suite.

### 24.6 Scope

This was never only a test problem. Any client that writes and then reads could
see its own write missing — an Administrator registering an account, a person
saving an estimate line. It is more likely the busier the service is, which is
the worst property a defect of this kind can have.

## 25. The seven-way review, answered (2026-09-23, v1.21.2)

Seven agents read the whole tree independently — backend configuration and
runtime, authentication and access control, data integrity and transactions,
the jobs and the register, infrastructure and deployment, the interface, and
the connector with the query console. Each hunted one class: code that reads
correctly, passes its tests, and breaks under concurrency, load or deployment.
Fifty findings came back; `REVIEW_FINDINGS.md` holds the ranked list with the
evidence, and this section records the decisions and the one DDL change.

### 25.1 What the round says about the tests

Three findings were not merely uncaught by the suite — the suite argued for
them.

- `test_both_buttons_run_the_same_job_in_the_cloud` asserted that the offering
  drift report and the catalogue synchronisation dispatch the same Cloud Run
  job. They do, and that was the defect: in the cloud the button documented as
  "a report rather than a change" applied a whole catalogue release. The test
  pinned it in place as though it were the design. It has been replaced.
- The contract suite overrides `get_db` with a savepoint-bound connection of
  its own, so the real dependency never runs in any of 587 tests. That is why
  v1.21.1's middleware commit could go in, and out again, unnoticed.
  `backend/tests/test_request_commit.py` drives the real one against a real
  pool.
- `test_auth_fails_closed_without_explicit_local_env` tested the one case that
  was already safe — the variable unset — and its docstring states the
  invariant the code did not implement.

A test that describes the behaviour rather than the requirement will defend a
defect as loyally as it defends a feature. Where a fix below changes behaviour
a test asserted, the replacement says so in its docstring.

### 25.2 DDL APPROVED: migration 0013, the publication back-link

Status: **approved by the product owner on 2026-09-23** — "If it doesnt change
the schema then it is approved." The condition was tested rather than asserted;
§25.7 records how, for both migrations.

**Rule touched:** "A superseded revision is never edited" (CLAUDE.md), and
`handoff/database/schema.sql` is not edited — this is a new migration that
replaces one function body.

`govern.publish_candidate` ends with

```sql
UPDATE estimate.estimate_line SET si_id = v_si WHERE line_id = c.origin_line_id;
```

with no filter on the revision's status. Two things follow, and the second is
the one that hurts.

1. A SUPERSEDED revision is edited, which the rule forbids outright.
2. `si_id` is in `SNAPSHOT_LINE_FIELDS` (`backend/app/snapshot.py`), so the
   write retroactively changes that revision's calculation input hash. Export
   then refuses `CALCULATION_STALE`; recalculation refuses `REVISION_IMMUTABLE`.
   **The revision can never be exported again.** It is cross-user: a Steward
   publishing a candidate bricks an estimator's saved, already-exported work.

**The fix considered and rejected.** Taking `si_id` out of the input hash is
tempting — the field list's own comment says it holds "everything that decides
the hours", and `si_id` decides none of them; the hours come from
`snap_level_*_hours`, `selected_complexity`, `quantity` and `adjusted_hours`.
But every existing `calculation_run` row holds a hash computed *with* it, so
removing it would make every stored run read as stale at once. DRAFT and
CALCULATED revisions could be recalculated; SUBMITTED, APPROVED and SUPERSEDED
ones could not, and would be bricked — the same damage as the bug, applied to
every revision in the database instead of a few. There is no backfill either:
recomputing a run's hash from today's lines would mark genuinely stale runs
current, which is the one thing the hash exists to prevent. So `si_id` stays in
the hash and the back-link is what changes.

**The change.** The UPDATE gains a revision-status filter, so it links the
originating line only where that line's revision is still editable:

```sql
UPDATE estimate.estimate_line l SET si_id = v_si
 WHERE l.line_id = c.origin_line_id
   AND EXISTS (SELECT 1 FROM estimate.estimate_revision r
                WHERE r.revision_id = l.revision_id
                  AND r.status IN ('DRAFT','CALCULATED'));
```

Nothing is lost by it. The candidate's own `origin_line_id` is the durable
record of where the item came from, and it is untouched; the back-link was
always a convenience on one line. It already did not reach the copies of that
line in later revisions, since it targets one `line_id`.

No column, constraint, index or grant changes. The function is replaced whole
by `CREATE OR REPLACE`, so the migration is re-runnable.

### 25.3 Deleting a Scope Item out of a frozen revision

`scope_item_admin.delete_scope_item` has the same shape — it nulls `si_id` on
custom lines of any revision — but it cannot take the same fix: there is a
foreign key from `estimate_line.si_id` to `gsim.scope_item`, so leaving the
reference in place would make the delete fail. Deletion is already refused when
a *library* line names the item; it is now refused when a custom line in a
revision that is never edited names it. The item can still be retired through
its lifecycle, which is the softer path and does not rewrite anyone's history.

### 25.4 Decisions that are not defects

Recorded so the next reader does not re-open them: an Administrator reading
another user's estimate is deliberate (§19.7); the dataset snapshot refusing
outside Production is intended; request concurrency of 80 against a
ten-connection pool has margin at today's load and is left, with a bounded
queue and a short timeout added so exhaustion answers 503 rather than hanging
for thirty seconds and blaming the database.

### 25.5 The review of the fixes, and what it found in them

Four agents read the v1.21.2 diff adversarially. They found real defects in it,
several of them created BY a fix rather than surviving one, and three that a
green test run would never have shown. Recorded because the pattern matters
more than the individual items.

**A guarantee was withdrawn and the gate said PASSED.** Migration 0014 keys
`insight.v_training_line.owner_hash` with a pepper that `validation.sql`'s
session does not set, so the column read NULL, the check
`length(owner_hash) = 64` answered NULL, psql printed a blank, and
`check_validation.py` — which only ever looked for `| f` — passed it. The
definition of done in CLAUDE.md is "validation.sql passes end to end". It had
stopped passing that row and started declining to answer it, and nothing went
red. Both halves are fixed: the checker treats an unknown answer as a failure,
because a check that cannot be evaluated is not a check; and the key is supplied
through `PGOPTIONS` by the Makefile and the gate job, so the file that is
authority #1 stays exactly as delivered.

**A guard was defeated by the masking it relied on.** `_ROLE_ESCAPES` refused
`set_config` by searching the statement mask — and `_mask` blanks double-quoted
identifiers, while PostgreSQL resolves `"set_config"` to the same function. One
pair of quotes walked straight past it, the role really did change inside the
statement, and the answer's `ran_as` field went on reporting the confinement it
had just left. The guard now reads a mask that keeps identifiers, and `ran_as`
is measured with `SELECT current_role` after the statement rather than copied
from configuration: if this is ever wrong again the operator sees it.

**Failing closed is not the same as failing usefully.** An unrecognised
`ESTIMATOR_AUTH_MODE` raised on every authenticated request and reached the
client as Starlette's plain-text 500 — not the shape any screen parses — while
`/api/startup` went on answering `ok`, so Cloud Run kept the instance in
rotation. It is a 503 with a code and a rule now, and `lifespan` reads the mode
once so a misconfigured container refuses to start at all.

**A fix for one caller broke another.** Honouring `limit` in `/api/data-quality`'s
all-views branch stopped the connector pulling ten thousand rows, and silently
cut the Data Quality screen from 916 rows to 50 while still printing 916 beside
them — because the screen sends no query string and `limit` defaults to 50, so
"not supplied" and "fifty" are the same request. The two shapes have separate
knobs now.

**And a signal nothing could receive.** The entrypoint's proxy watchdog signals
PID 1, which works for the service because uvicorn installs a SIGTERM handler
— and did nothing at all for the jobs, whose PID 1 is `python -m app.jobs.…`
and CPython handles only SIGINT. The kernel discards a signal sent to PID 1 of
a namespace when PID 1 has no handler for it, so a job whose proxy died kept
running with every database call failing until the task timeout, leaving the
orphaned RUNNING row that `max_retries = 0` was set to prevent.
`backend/app/jobs/_signals.py` installs what was missing.

The common thread is not carelessness in any one place. It is that each of
these changes was *verified by the thing it had just altered* — the gate
checked by a checker that could not see the new answer, the guard tested
against the mask it was bypassing, the screen exercised by a test that passed
its own parameter. A fix is not finished when its own test passes; it is
finished when the things it did not intend to touch still behave.

### 25.6 The review of the fixes to the fixes

The fourth agent read the jobs and — more usefully — the tests. Its worst
finding was not a bug in the product.

**Three of the tests written for §25 asserted nothing.**

- The fractional-quantity test computed `total_hours / qty` on local variables
  and asserted the arithmetic. It never called `imports._commit_rows`, so it
  passed with the defect (`hours / qty if qty > 1 else hours`) fully present. A
  test that re-implements the fix cannot fail when the fix is missing.
- `test_concurrent_writes.py` re-implemented the `FOR UPDATE` idioms inline
  rather than calling the endpoints, so deleting the locks from
  `estimates.add_line` or `create_revision` leaves it green.
- The job-schedule tests called `console.scheduled()` and `describe_schedule()`
  directly and never touched the `overdue` field they feed. Unwire either from
  `_job_health` and every one still passed.

That last one is not a hypothetical cost. It is exactly how the `overdue`
defect below shipped **inside the release that was fixing `overdue`**.

**`register.finish` records a late completion with the original `started_at`,
so the duration stays honest — and `overdue` was measured from `started_at`.**
A run that had just succeeded was therefore announced on the Overview as a job
that had not run, and a SUCCEEDED run cannot be acknowledged (migration 0012),
so it was a permanent attention item: the precise defect that release existed
to remove, re-created by the other half of it. Stale and overdue are different
clocks — this run taking too long is measured from the start, the job being
late from the last completion — and the decision is now one function,
`attention_flags`, with a test that proves `_job_health` calls it.

**A refusal became a failure again.** The insight-nightly advisory lock raised a
bare `RuntimeError`, so `register.recorded` closed the run FAILED and the
console answered 500. Worse, the loser always has the later `started_at`, so
that FAILED row won the console's `DISTINCT ON` and the Overview reported the
job as failed while the run that held the lock succeeded. `console.run_job`'s
own docstring draws this distinction for `PRODUCTION_ONLY` — settle the refusal
before a run exists — and it is drawn here now, with a session-scoped lock
rather than a transaction one, because `recorded` commits the RUNNING row
before the body starts and a commit releases a transaction lock.

**Two comments claimed fixes the code did not make**, and both are corrected
rather than left standing: `run_capability_sync`'s reorder is observably a
no-op, because everything runs on one transaction that rolls back either way;
and the dataset snapshot still writes its file before its record — what is new
is that it deletes the file when the transaction fails, which covers a refused
insert and does not cover an OOM, a task timeout or a failure of the commit
itself. Saying so is worth more than the reorder was.

Also fixed: the carried offering exception left an undecidable row pending at
the old release, because the retire sweep did not know about the new table;
`GSIM_ITEM_ADDED`'s watermark could miss an item for ever and its evidence
defeated its own dedupe; the register's own connection had no `connect_timeout`
while `commit_import` holds a row lock; and `recorded_alongside` caught
`Exception` rather than `BaseException`, so a cancellation left the row RUNNING.

The lesson is the same one as §25.5, one level in. A fix is not finished when
its own test passes. It is finished when a test that would fail without it
passes — which is a different claim, and the only one worth making.

### 25.7 DDL APPROVED: migration 0014, the keyed dataset pseudonym

Status: **approved by the product owner on 2026-09-23**, under the same
condition as 0013 and on the same evidence below. This section is written after
the approval because 0014 went in with only a migration header; §25 named it
but never proposed it separately. That was a gap in the paperwork, not in the
change, and it is closed here.

**Rule touched:** none that forbids it. `handoff/database/schema.sql` is not
edited; no column, constraint, index or grant changes; the view's column list
and order are unchanged. What changes is one expression inside one view, plus
the `pgcrypto` extension that expression needs.

**Why.** `insight.v_training_line` published the owner column as an unsalted,
unkeyed `sha256` of a `@zennify.com` address — over a domain that is small,
fixed and fully enumerable, because it is the staff list in `auth.app_user`.
One query reverses the entire table:

```sql
SELECT user_id, encode(sha256(convert_to(user_id,'UTF8')),'hex') FROM auth.app_user
```

The export also carries `estimate_id`, `line_id` and `revision_created_at`, so
individual estimates are re-identifiable once the owner is. Meanwhile
`insight.dataset_snapshot.pseudonymised` was recorded as `true` and TRD-INT-041
was taken to be satisfied. It was not.

**The change.** A keyed hash with a per-deployment pepper held in Secret
Manager and passed into the session by the job that reads the view:

```sql
encode(hmac(e.owner_user_id,
            nullif(current_setting('estimator.dataset_pepper', true), ''),
            'sha256'), 'hex') AS owner_hash
```

`pgcrypto` supplies `hmac()`. It is created `IF NOT EXISTS`, is available on
Cloud SQL for PostgreSQL and in CI, and the gate runs as the database owner,
which may create it. It adds functions in `public` and no table, column or
constraint anywhere.

**Two details that are not decoration.** Without the pepper, `owner_hash` comes
out NULL — an obviously empty column — rather than falling back to the
reversible digest, which nobody would notice; and the job refuses to run at all,
so the NULL is a backstop, not the normal path. The `nullif` is there because an
unset custom GUC reads as NULL but a SET-then-RESET one reads as the **empty
string**, and `hmac(x, '', 'sha256')` is a perfectly good hash with a key
everybody knows — the reversible digest back again under another name.

**Operational consequence, and it is the real cost of this change.** The pepper
must be STABLE for the life of a deployment: change it and snapshots taken
before and after cannot be joined on owner. Terraform creates it once per
environment and keeps it, exactly as it does the download secret. A deployment
without one forms no dataset.

### 25.8 Proving the approval condition

The approval was conditional — "if it doesn't change the schema". That was
tested, not asserted, because the whole of §25.5 is about fixes verified by the
thing they had just altered.

A database was built from migrations 0001 to 0012, `pg_dump -s` taken, 0013 and
0014 applied, and `pg_dump -s` taken again. The structural diff between the two
dumps is **63 lines, and contains exactly four things**:

| In the diff | What it is |
|---|---|
| `\restrict` / `\unrestrict` tokens | pg_dump's own per-run random label — noise |
| `CREATE EXTENSION IF NOT EXISTS pgcrypto` + its comment | the extension `hmac()` lives in |
| The `UPDATE` inside `govern.publish_candidate` | migration 0013's one change |
| The `owner_hash` expression in `insight.v_training_line` | migration 0014's one change |

Filtering that diff for `CREATE TABLE`, `ALTER TABLE`, `ADD COLUMN`,
`DROP COLUMN`, `CREATE INDEX`, `DROP INDEX`, `ADD CONSTRAINT`,
`DROP CONSTRAINT`, `GRANT`, `REVOKE`, `CREATE TYPE`, `DROP TYPE` and
`CREATE SEQUENCE` returns **nothing**. `gsim.scope_item` is byte-identical
across the two dumps, at its 24 columns. `handoff/database/schema.sql` and
`db/migrations/0001_schema.sql` are untouched on this branch, and CI asserts
their SHA-256 equality on every run.

**What this does not cover, stated plainly.** The proof is that the two
migrations change no structure. It is not a proof that they are correct — that
is what `make db-gate` on a fresh database and the 680 backend tests are for,
and both pass.

**One thing the approval conversation surfaced that is worth recording.**
Adding or deleting a Scope Item is *not* a schema change. It is an `INSERT` or
an `UPDATE` on `gsim.scope_item`, performed by `govern.publish_candidate()` or
the importer, and it requires no migration at all: 387 to 388 touches no DDL.
A migration is needed only to change the *shape* of the database — a column, a
table, a constraint, a function body, a view. The two here change the last two
and nothing else.

## 26. WITHDRAWN: a candidate picks its SI-ID when it is created (2026-09-23)

Status: **WITHDRAWN by the product owner on 2026-09-23, the same day it was
proposed. Do not implement any part of it.** "Noo it is not a creation of a new
column... I suggest you drop thid DDL thing because you might ruine already
established schema."

**Why it was wrong, kept as the record rather than deleted.** The requirement
behind it was read as "reserve an SI-ID at candidate creation", which forces a
new column and drags the key counter, `validation.sql` and the review queue
along with it. The actual requirement was simpler and is already built:

- A custom Scope Item **on an estimate** exists for that project only. It needs
  no identifier, and it has none — `line_kind = 'CUSTOM'`, `si_id` NULL.
- A custom Scope Item that **recurs and should persist** is added to the
  database as a real Scope Item. *That* is when it takes an SI-ID, and the
  existing publication path already mints one and writes it across the board.

The identifier is earned by entering the master, not by filling a form. A
reservation would have handed a permanent key to a proposal that a Steward might
reject — which is the opposite of the SI-ID's meaning. §26.1's investigation
stands as correct; the conclusion drawn from it did not.

Nothing below was built. It is retained only so the same proposal is not made
again.

---

*Original proposal follows, superseded.*

**The requirement, in the product owner's words (2026-09-23):** "an unpublished
custom scope item in the estimate line doesnt necesarily nead a scope item
identifier. a custom scope item being added to the library and not yet published
should have picked an identifier immediately the entries are filled."

So the estimate line is left exactly as it is — a CUSTOM line keeps `si_id`
NULL and shows its `CUSTOM` pill — and the change is at the point where a
candidate enters the library queue.

### 26.1 Where "the entries are filled" actually is

Every column of `govern.scope_item_candidate` that carries a GSIM field is
`NOT NULL` — platform, group, template, description, role and the three hour
tiers. A candidate row therefore cannot exist with the entries unfilled, which
makes the trigger point unambiguous: **the INSERT itself**. There are three of
them, and all three would reserve.

| Site | Path |
|---|---|
| `candidates.promote_line` | a custom estimate line is sent to the library |
| `candidates.create_candidate` | a Scope Item is proposed directly |
| `scope_item_import.commit_import` | a staged spreadsheet is committed, in bulk |

Two facts make this safe, and both were checked rather than assumed:

- `platform_name` is a foreign key to `gsim.platform`, so a candidate always
  names a real platform and `gsim.next_si_id()` can always mint for it. There is
  no "new platform has no abbreviation yet" case to handle.
- **A candidate's fields are never updated after creation.** The only UPDATEs
  against the table anywhere in the codebase set `status` and
  `published_si_id`. So a reserved ID can never go stale against a platform that
  changed underneath it.

### 26.2 The change

1. **`govern.scope_item_candidate` gains `reserved_si_id text`**, with a UNIQUE
   index so two candidates cannot hold the same number. It carries **no foreign
   key** to `gsim.scope_item`, because the whole point is that the row does not
   exist yet. This is the part that is real DDL: a new column and a new index.
2. The three creation sites call `gsim.next_si_id(platform_name)` in the same
   statement that inserts the candidate.
3. **`govern.publish_candidate()` uses the reserved ID when the candidate has
   one**, and mints only when it does not. Candidates created before this change
   have no reservation, so they keep today's behaviour. This is a function body
   change, so another migration.
4. The candidate API responses and the Steward's review queue show the reserved
   ID.

`gsim.scope_item` is not touched. The 387 rows are not touched. The SI-ID
format is not touched. Estimate lines are not touched.

**Why `published_si_id` cannot simply be reused:** it is
`REFERENCES gsim.scope_item(si_id)`. A reserved ID by definition has no row in
`gsim.scope_item` yet, so writing it there is refused by the foreign key. There
is no spare column to borrow, which is why this needs a new one.

**The alternative that avoids all DDL, and why it is rejected:** give the item a
row in `gsim.scope_item` at reservation time with a `lifecycle_status` of
RESERVED. It requires no new column on the candidate — but it puts unreviewed
items into the master, breaks the 387 count, changes a CHECK constraint, and
reaches every view that reads the catalogue. It trades a new column on a
governance table for corruption of the table the whole product is built on.

### 26.3 The consequence that needs a decision, not just a note

**The key counter stops equalling the highest published SI-ID.**
`handoff/database/validation.sql` line 11 asserts:

```sql
'key counters = supplied max per platform', bool_and(c.last_seq = m.mx)
```

where `m.mx` is `max(seq)` over `gsim.scope_item` per platform. With a
reservation outstanding, the counter is legitimately **ahead** of the published
maximum, and that equality is false. The check has to become `>=`: the counter
is a high-water mark, not a census.

That edits `handoff/database/validation.sql`, which is **authority 1** in
CLAUDE.md's order and needs approval in its own right.

**And the gate would not have told us.** `make db-gate` runs on a freshly
seeded database, and the seed creates no candidates, so the counter equals the
maximum and the check passes unchanged. The invariant would be false in
production and the gate would never evaluate it. That is the same shape as the
defect in §25.5 — a check that cannot see the case it is about — so changing
the check is part of the work, not an optional tidy-up.

### 26.4 Rejected candidates burn numbers, permanently

Reserve SI-DC-058, reject the candidate, and SI-DC-058 never exists in the
GSIM. The sequence gains a permanent gap. Nothing in the schema forbids this —
the SI-ID pattern constrains the shape, not the contiguity — and no validation
check counts sequentially.

The alternative is to return a rejected number to a free pool and hand it out
again. It is not recommended: it is racy under concurrent publication, it makes
an SI-ID non-monotonic in time, and it means a number can name one proposal
today and a different one next month, which is precisely what an immutable
reference key must never do. **Gaps are the cheaper wrong thing.**

The bulk import path makes this concrete: committing a 200-row spreadsheet
reserves 200 numbers immediately, and every row the Steward later rejects is a
gap. If that is unwanted, the import path can be left minting at publication
while the two single-proposal paths reserve — but then the library queue shows
an identifier for some candidates and not others, which is worse than either
consistent choice.

### 26.5 What needs approving

1. A new column and unique index on `govern.scope_item_candidate` — real DDL on
   a governance table. (`gsim.scope_item` is untouched.)
2. Changing `validation.sql`'s key-counter check from `=` to `>=` — an edit to
   authority 1.
3. Accepting permanent gaps in the SI-ID sequence where a candidate is rejected.
4. Whether the bulk import path reserves too. The recommendation is yes, for
   consistency.

## 27. The workbook is a client document, and the estimating factor is binary (2026-09-30, v1.22.0)

Product owner, 2026-09-30: polish the Excel output and apply the same rules
across the application. No DDL — nothing in this section touches the schema,
a function, a view or a migration.

### 27.1 What was asked, and what was already true

| Asked | State before | Done |
|---|---|---|
| Name the file after the project and client, not "estimate" | The stored file was named properly, but the download header hard-coded `filename="estimate.xlsx"`, so every browser saved it as that | `Content-Disposition` carries `<Project> - <Client>.xlsx` (RFC 6266 `filename*` for accents); the title block leads with the project, then `Client: …` |
| Remove the redundancy in total hours | Two rows: a `SUM` formula, and beneath it "Scope hours (calculated)" — always equal, since export refuses a stale run | One row, **Total hours**, the formula |
| Remove the over-explanation of version and revision | Title line: revision · catalogue release · rule · "hours only (version 1)"; Summary: run id, input hash, rule, release; Phases: a sentence about version 2 | One line: `Revision n · exported <when> by <who>`. Run id, hash, rule and release stay in the database, where `export_job.run_id` already cites the run |
| Resolved hours next to the other hours | Resolved Hours sat after Adjustment Reason and Deal Assumptions | Estimating Factor · Quantity · Library · Adjusted · **Resolved** · Review Flag, contiguous |
| Estimating factor binary | Raw source text | `Fixed estimate` / `Per unit — <unit>` / `Undefined` |
| Fixed rows default to quantity 1 | **Already true** — API default, catalogue box, custom form, column default | Pinned by a test |
| Fixed row with quantity > 1 resolves as quantity × hours | **Already true** — `estimate.line_resolved_hours` has multiplied every row by quantity since 0001, and the workspace preview uses the same rule. Nothing held a fixed row flat | Pinned by a test |
| Flag a fixed row with quantity > 1 | Nothing flagged it | `FIXED_WITH_QUANTITY` calculation warning; amber Review Flag on the workbook row and a count on the Summary; a flag on the workspace row, the results table and the validation summary |

The two "already true" rows are recorded rather than claimed as changes: the
tests added for them pass on the code before this release too, which is what a
regression pin should do.

### 27.2 Decisions made in carrying it out

- **The sheet tab names stay "Full Estimate", "Summary" and "Phases".** TRD-EXP-001
  names the Full Estimate sheet and a reserved Phases sheet. "The name is not
  estimate" is read as the file and the title — which is where the defect was.
  The Phases sheet keeps its place and loses its explanatory sentence.
- **"Undefined" is a label, never a value.** The 13 blank source factors stay
  NULL on `gsim.scope_item` and on every line snapshot (CLAUDE.md). A test
  exports a blank-factor line and then reads both columns back as NULL.
- **The unit is the source text verbatim.** "Per unit — # of actions", not
  "Per unit — actions". Rewording a unit is the application deciding what the
  source meant.
- **The flag is a warning, not a block.** A fixed item done three times is
  legitimate; the point is that a reviewer sees it. It is raised whether or not
  an override is present, because the quantity itself is what is questioned.
- **The single total is the formula, not the run's figure.** The formula stays
  right if a reader filters or edits the sheet. The cost: a viewer that does not
  evaluate formulas (some file previewers) shows it blank; the Summary sheet
  carries the run's static figure for exactly that reader.
- **The trace panel still shows the source row verbatim** — it says so in its
  own code, and it already shows a blank factor as "blank". Every other view of
  a factor (catalogue card, workspace, results, scope-item record, candidate
  review) reads through one helper on each side: `backend/app/factor.py` and
  `factorLabel` in `frontend/src/components/common.tsx`.
- **Warnings read in words.** The validation summary printed the codes
  themselves (`BLANK_ESTIMATING_FACTOR`); it now prints what they mean.

## 28. An estimate is its builder's; everyone's are the workspace owner's, in the console (2026-09-30, v1.23.0)

Product owner, 2026-09-30: *"for admin, the app allows view of all estimates
within the my estimate section and the admin console. The owner is the one who
should be able to see all estimates but only on his admin console."*

This narrows §19.7 decision 3. There, an Administrator could list and read
everyone's estimates and change none. Now an Administrator reads only their
own, like every other account, and the one account that reads everyone's is the
**workspace owner** (`ESTIMATOR_OWNER_EMAIL`, §14), **in the Admin
Console only**. Changing an estimate is still its builder's alone. No DDL.

### 28.1 Every door, and what it does now

The audit went through every route that returns estimate content, not just
the two screens named.

| Where | Before | Now |
|---|---|---|
| My estimates, "All estimates" switch (`GET /api/estimates?scope=all`) | Every Administrator | Removed from the screen; the API answers `scope=all` 403 for everyone, the owner included, and names where everyone's are read |
| Opening an estimate by address (`/api/estimates/{id}`, `/api/revisions/{id}`, validate, export, import reads) | Builder or any Administrator (`_estimate_for`) | Builder only — one check for read and write |
| Admin Console → All estimates (`GET /api/admin/estimates`) | Every Administrator | Workspace owner (`require_owner`) |
| The console's estimate drawer | Read through the workspace's `/api/revisions/{id}` and linked "open in the workspace" | Its own read-only endpoint, `GET /api/admin/estimates/{id}` (owner), audited as `READ_ESTIMATE_AS_OWNER`; the workspace link is gone because it would lead to a refusal |
| Admin Console → Files (exports, imports, reissue a link) | Every Administrator | Workspace owner — every row names an estimate, its client and its builder |
| Downloading an export (`/api/exports/{id}/file`) | Builder or any Administrator | Builder, or the owner (who re-mints links under Files) |
| Query runner (`POST /api/admin/database/query`) | Every Administrator | Workspace owner. It runs as `estimator_app`, which can `SELECT` the whole estimate schema, so leaving it open would have left the rule one statement away |
| Promote a custom line to the library (`POST /api/lines/{id}/promote`) | Any Administrator holding a line id — **no ownership check at all** | The line's builder (who must also hold the library role). Found by this audit; promoting copies the line's name, description and hours into a queue every Administrator reads |
| Claude connector `list_estimates` | Took `scope: mine / all` | No `scope`; the tool lists the caller's estimates only |
| Overview → Estimates tile | Every Administrator | Owner only (a tile to a refused screen would be a dead link, §19 v1.17.3) |

### 28.2 Decisions made in carrying it out

- **The owner does not open other people's estimates in the workspace either.**
  "Only on his admin console" is taken literally: `/api/estimates/{id}` refuses
  the owner for someone else's estimate, and the console reads it through its
  own endpoint. The workspace is a place to build, and its screens offer edits.
- **`scope=all` is refused, not quietly answered with "mine".** A client that
  asks for everything is told where everything is.
- **The Database console screen stays every Administrator's; only the query
  runner moved.** The instance, the Cloud SQL links and the grants are
  administration, and hiding them would have cost more than the rule asks.
- **A deployment with no owner configured has nobody who reads everyone's
  estimates.** It does not fall back to every Administrator. Development sets
  `owner_email`; Production must too before this matters there.
- **The console's owner-only screens say whose they are** when an
  Administrator reaches one by address, rather than meeting a 403 mid-load.

### 28.3 Left as they are, and why

- **The audit log** still shows every Administrator the estimate *names* that
  appear in `CREATE_ESTIMATE` / `RENAME_ESTIMATE` / `DELETE_ESTIMATE` details.
  No lines, hours or clients. Redacting the ledger is a separate decision.
- **Direct database logins** (`database_users`, §19.5): a `READ` login is
  `estimator_readonly`, which can `SELECT` the estimate schema. That access is
  granted by Terraform to named people and is outside this application's
  screens; narrowing it would be a grant change (`roles.sql`) and needs its own
  approval.
- **The Estimate Approver role** was not touched; nothing in version 1 routes an
  estimate to one.

## 29. Administrators query the database, never anyone's estimates; the Database console is cut to what works (2026-10-05, v1.24.0)

Product owner, 2026-10-05: *"I need admins to be able to query the database but
not see other people's estimates, also the database console has so many
wordings in the page that are not clickable and describes unnecessary things
that i want cleaned together with the features that cannot be done through the
app like data snapshot removed."* No DDL, no grant change, no migration.

### 29.1 The query runner is every Administrator's again

§28 made it the owner's alone because it runs as `estimator_app`, which can
`SELECT` the estimate schema. It is every Administrator's again, and for one
who is not the owner the answer is withheld when the statement read estimate
data. The owner's statements are not checked.

**How "read estimate data" is decided.** Not by reading the statement: after it
runs, inside the same transaction, the console asks PostgreSQL's own
per-transaction scan counters (`pg_stat_xact_user_tables`) which tables were
scanned. Verified on PostgreSQL 16 for a plain select, a count, a view
(`insight.v_training_line`), `EXISTS`, a CTE, `table_to_xml`, quoted
identifiers, and a statement that fails after reading. The statement runs
under a savepoint so a failure can still be asked, and a failure that read
estimate data is refused rather than answered with the database's words —
`estimate_name::int` would otherwise answer with the name. Fails closed if the
server is not counting (`track_counts`, which only a superuser can change).

Protected: every table in the `estimate` schema except its three reference
tables (`calculation_rule_version`, `rate_card_version`, `rate_card_rate`),
listed by exclusion so a new table is protected by default; and
`insight.estimate_event`, `estimate_outcome`, `suggestion`,
`suggestion_feedback`, which are per-estimate. Aggregates across owners
(usage statistics, co-occurrence, pattern changes) are not an estimate and
stay readable, as they already are on Pattern changes. A count is refused too:
how many estimates exist is someone's data.

Two text guards close what the counters cannot see:

- **Functions that run a string as SQL** (`query_to_xml` and its kin,
  `cursor_to_xml`, `ts_stat`, `ts_rewrite`) are refused **for everyone**.
  Probing found a live hole: `query_to_xml('select set_con' || 'fig(''role'',…)')`
  changed the role past the existing guard (§25.5), because the guard reads the
  typed text and the evaluated string is built at run time. Nothing in this
  schema runs dynamic SQL, so these are the complete list of ways in.
- **The planner statistics** (`pg_stats`, `pg_stats_ext`, `pg_statistic*`)
  are refused to anyone but the owner: they show a column's most common values
  — estimate and client names — without scanning the table.

And one backstop: if the role after the statement is not the one the console
set, nothing is answered, for anyone.

### 29.2 The Database console is the query box and two links

| Removed | Why |
|---|---|
| The facts card (environment, project, instance, connection name, network) | Words nobody acts on; the instance name is in the link |
| Cloud SQL Studio link | Fails against this private-IP instance (BUILD_LOG, v1.18.0) |
| Cloud Shell link and the three Auth Proxy commands | Cloud Shell is not in the VPC; the proxy cannot reach the instance from it (v1.18.0) |
| The gate-job `psql` commands | A terminal procedure, not something done in the app |
| The roles list and the 35-row grants table | Description, not action |
| The query box's explanatory paragraph, the ⌘/Ctrl+Enter line, "as estimator_app" on results | Wording; the shortcut is now the Run button's tooltip |

Kept: the query box, and two links that open and work — the instance in
Google Cloud, and its logs. `GET /api/admin/database/console` now returns only
`environment`, `instance` and those links. The Database access screen's lede
no longer points here "for how to connect".

### 29.3 The dataset snapshot is not run from the app

Only Production forms the dataset (TRD-INT-014), and Development gives the job
no schedule, so its **Run now** could only ever refuse. `POST
/api/admin/jobs/dataset-snapshot/run` answers `NOT_RUNNABLE_HERE` everywhere,
before any run is opened. Its card, its filter option and its Overview job card
appear only where Terraform schedules it — Production, monthly — so a failed
run there is still seen. The job itself, its schedule and its code are
untouched; it is simply not the console's to start.

### 29.4 Considered and left, for the product owner

- **Database access** (Access → Database access) records requests for a
  person's own database login, which Terraform then creates. v1.18.0 found such
  a login has no route to this private-IP instance from Cloud Shell or Studio.
  It may belong on this list; it is a whole workflow, so it is the product
  owner's call.
- **Raw cron text** on the Jobs cards ("0 6 * * 1") where Terraform sets the
  schedule, rather than words. Not asked for; noted.

## 31. Three refinements: a direct GSIM → Productised Offering link, the custom-scope scout, and the Scope Item as one readable (and editable) record — APPROVED 2026-10-05; B built (v1.25.0), A and C in progress

Product owner, 2026-10-05, three asks in one brief:

1. *"Add a feature that scouts for persistent custom scope items in stored
   estimates … a scope item that has been consistent 5 times across different
   project estimates should be promoted automatically as a candidate … Not 5
   times in the same engagement project but 5 times in different engagement
   projects … The three composite keys … should be consistent … and the
   description and scoping guidance should at least semantically reflect the
   same thing. Make it as intelligent as possible."*
2. *"I need the database schema updated to ensure there is an accurate direct
   link of gsim to productised offerings. The route that used the capability
   catalog produced some inaccurate mapping … The current mapping is listing
   old offerings that are currently not in one."* — with the eight GTM
   offerings named and a mapping contract attached (`Scope_Item_Offering_Map.xlsx`
   + `scope_offering_mapping_contract.zip`). *"Do not rush into building,
   evaluate and test first."*
3. *"The UI display of the scope item is so disorganised … I also noticed that
   the scope items that are already in the estimates cannot be updated which
   should not be the case. the update needs to be possible and cut across the
   estimates they are in and also updates them."*

**Status: proposed, nothing built.** Every piece of DDL below is a proposal;
`db/migrations/` is unchanged, `handoff/database/schema.sql` and
`validation.sql` stay exactly as delivered, and no code has been written. The
evaluation in §31.1 was run on this session's fresh database (`make db-gate`
passed; the backend suite passed 725/725 — the 7 errors in the first run were a
race with the frontend build, re-run clean). The decisions the product owner
has to make are collected in §31.6; the build does not start before they are
answered.

The order of building is **B → A → C** (§31.5): the direct link is the bedrock
the scout publishes into and the trace panel reads from, so it goes first.

### 31.1 What was evaluated before anything was planned

#### 31.1.1 The attachment, reconciled against the schema of record

| Checked | Result |
|---|---|
| `Scope_Item_Offering_Map.xlsx` (sha256 `ad2d3c08…c208e`) and `contract/data/scope_items.csv` against `Global_Scope_Items_Master_Normalised_1.xlsx` | **387 / 387** identifiers match; Platform, Group, Template, Description and all three hour tiers agree on every row. The attachment is built on the GSIM, not on the prototype. |
| The offerings | **8**, named exactly as the GTM Positioning document names them. The owner's list reads seven because the last two were written as one item: *Agentic Workforce* and *Data Modernization* are separate offerings in the document, the workbook and the contract (D-B0, §31.6). |
| Capabilities | 70 — 49 L2 capabilities across seven offerings and 21 Data Products under Data Modernization, ids `OFF-<CODE>.C<nn>` / `.D<nn>`. |
| The mapping | 387 rows: **261 Productised**, **87 Enabling** (platform set-up work), **39 Gap** (estimable, sold as PSQuote SKUs, in no GTM offering) across **9 gap clusters**. Confidence High 173 / Medium 203 / Low 11 (5 of the Low rows are Productised). 87 secondary *also supports* links over 79 items; 151 *enables* links over 87 items. |
| Routing | 19 deterministic rules, first match by priority, platform-anchored (`^Data Cloud$` → Data Modernization unless activation/consent/grounding; `^Financial Services Cloud$` → FSCP unless case/service/document/loan patterns; Agentforce → Agentic Workforce; Experience Cloud → DAO; the three marketing platforms → PCE; Change Management governance → SPOG). |
| The contract's own tests, run here as delivered | `pytest`: **30 passed**. `pytest -m slow` (the blind hold-out, each of the 387 items hidden and re-linked twice): **3 passed** — 0 auto-links to a wrong offering in both runs, auto-saved status+offering precision ≥ 97 % / ≥ 95 %, full auto-link precision ≥ 95 % with ≥ 35 % of items auto-saved. |

The Read_Me is candid: *"The reference for these scores is this Mapping tab,
which an SME has not yet reviewed."* So the 387 rows arrive as **proposals**,
exactly as the prototype's bridges did, and a person approves them (§31.2.6).

#### 31.1.2 Today's derivation, measured against the contract

With every seeded bridge approved in a rolled-back transaction (the same
simulation as `validation.sql` sections C and C2), `mapping.v_scope_item_offering`
was compared row by row with the contract's mapping:

| | Group-inherited (section C) | Items narrowed (section C2) |
|---|---|---|
| Items with ≥ 1 offering · item×offering pairs | 360 · 1,432 | 360 · 1,196 |
| Offerings per item (mean · max · items with > 3) | 3.70 · 10 · 150 | 3.09 · 10 · 80 |
| Pairs landing on the **five catalogue offerings that are not GTM offerings** (Post-Merger Integration 153/129, API & Integration Platform 116/98, Fraud & Compliance 80/73, Customer Loyalty 46/50, Modern Managed Services 45/38) | **440** | **388** |
| Of the 261 Productised items: the view's *primary* equals the contract's offering | **49 (18.8 %)** | **69 (26.4 %)** |
| …the contract's offering is *anywhere* in the item's set | 151 (57.9 %) | 144 (55.2 %) |
| …items with no offering at all | 6 | 6 |
| Of the 126 Enabling/Gap items (which deliver no offering capability): items carrying ≥ 1 offering | **105** | **105** |
| Data Cloud items paired with FSCP / CCM / DAO / DLP (the contract's platform guard forbids every one) | **76** | **72** |

**Why the derivation is wrong, structurally, not by a bug.** Tab 12 of the
catalogue maps one sub-capability to *many* offerings: `P4C1.4.2` Identity
Resolution & Unified Customer Profile belongs to seven. An item bound to that
one sub-capability therefore reaches all seven with `overlap 1/1` each, the
view ranks them `MULTIPLE_CANDIDATES`, and `is_primary` — which the schema's own
comment calls *"a DISPLAY ORDER only … not a business decision"* — falls to
`OFF-AGENTIC-WORKFORCE` by alphabetical tie-break. The interface then prints
**primary** next to Agentic Workforce on an identity-resolution ruleset
(screenshot, catalogue trace for SI-DC-037, this session). The platform
declaration path (S8) widens the same way: the five non-GTM offerings declare
Data Cloud, MuleSoft and Agentforce in their tech stacks and so collect every
item on those platforms. No amount of narrowing fixes this: the matrix is
many-to-many at the level the items bind to, and the offering is a *commercial*
decision the catalogue was never asked to make.

The contract makes that decision directly — one offering, one capability per
item, by deterministic rules plus a reviewed reference — which is what the
owner asked for: *a direct link of gsim to productised offerings*.

#### 31.1.3 What the screens show today (feature C's evidence)

Screenshots taken this session (`SI-DC-037`, approved linkage):

- **Catalogue trace panel** (`TracePanel.tsx`): the thirteen fields as a single
  stacked column, label over value, thirteen times, then capability, then seven
  offerings. Right content, no hierarchy — the UI brief §5.3 asked for three
  sections, which it has, but "Source" is a 26-row ladder.
- **Scope Item Maintenance** (`ScopeItemMaintenance.tsx`, `.si-fields`): an
  auto-fit grid where the long Description sits in a 260 px column beside Role
  and the hours; Scoping Questions are **not shown at all**; the identifier,
  Platform, Group and Template are only in the table row above.
- **Workspace line editor** (`Workspace.tsx`, `CartLine`): the line shows tier,
  quantity, adjusted hours, deal assumptions and the frozen attribution — and
  **none of the Scope Item's content**: no description, no scoping guidance, no
  scoping questions, no source assumptions unless an override is open.
- **Candidate drawer** (`console/Candidates.tsx`): a `KeyValue` list, the fourth
  different layout of the same thirteen fields.

And the second half of the ask is literally true today: **no endpoint edits a
published Scope Item's thirteen fields.** `scope_item_admin.py` offers
lifecycle, mapping, classification and deletion; the import flags an existing
natural key as "already in the master" and the candidate can never publish.
Items "in estimates" are not special — nothing can be edited.

### 31.2 Refinement B — the direct GSIM → Productised Offering link (build first)

#### 31.2.1 The rule this design obeys, and what it therefore cannot do

`handoff/database/validation.sql` asserts `offref.productised_offering` holds
**13** rows (line 14), that `mapping.v_scope_item_offering` is **empty while
nothing is approved** (line 18), and that `filter_by_offering` over those 13
offerings reproduces every item's `offering_ids` (lines 72–76);
`db/check_validation.py` additionally pins section C's *360 items / 1,432
pairs* and C2's figures from the facts register. Those are authorities #1 and
#2 and this plan does not touch them. So:

- The catalogue's offering tables and derivation stay exactly as they are.
  They become **evidence** ("the catalogue's matrix reaches these offerings"),
  shown on the review screen beside the decision.
- The decision lives in a **new, reviewed link table**, read through a **new
  view and filter function**, and the application switches every offering
  read to them. The old view is read by nothing in the application after this
  except the review screen's evidence column and `validation.sql`.

#### 31.2.2 Schema change register — proposed rows (continues §9.3)

| # | Change | Reason |
|---|---|---|
| S26 | **New** `offref.gtm_offering (gtm_offering_id PK CHECK '^OFF-[A-Z]+$', offering_name, short_code UNIQUE, catalogue_offering_id text, tech_stack text, source_doc text, source_version text)` — 8 rows from the GTM Positioning document, `catalogue_offering_id` the Pillar-1 canonical code (D-01) it corresponds to: FSCP→`OFF-FSC-PLATFORM`, PCE→`OFF-PERSONALIZED-ENGAGEMENT`, DAO→`OFF-DAO`, DLP→`OFF-DIGITAL-LENDING`, CCM→`OFF-CONTACT-CENTER`, SPOG→`OFF-SF-OPT`, AGW→`OFF-AGENTIC-WORKFORCE`, DMOD→`OFF-DATA-MOD`. No FK to `productised_offering` (that table is keyed per release; the GTM set is not a catalogue release); a dq view reports a crosswalk code absent from the current release. | The eight offerings Zennify sells, by their GTM names, independent of the catalogue's 13-row Tab 10. `productised_offering` is untouched (validation line 14). |
| S27 | **New** `offref.gtm_offering_capability (capability_id PK CHECK '^OFF-[A-Z]+\.(C\|D)[0-9]{2}$', gtm_offering_id FK, capability_name, capability_type CHECK IN ('L2_CAPABILITY','DATA_PRODUCT'), description, UNIQUE (gtm_offering_id, capability_id))` — 70 rows. | The capability an item *builds*. The UNIQUE pair is what lets S30 enforce "capability belongs to offering" with a composite FK rather than application code (contract AC-05). |
| S28 | **New** `mapping.offering_gap_cluster (gap_cluster_id PK CHECK '^GC-[A-Z]+$', candidate_offering, finding)` — 9 rows. | Where estimable work sits outside every offering: a named gap, not a blank. Feeds a future-offering view for the owner. |
| S29 | **New** `mapping.offering_routing_rule (rule_id PK, priority integer UNIQUE, platform_regex, group_regex, template_regex, gtm_offering_id FK, rationale, is_active boolean DEFAULT true)` — 19 rows, patterns stored in PostgreSQL ARE dialect (the contract's `\b` becomes `\y`); and **new function** `mapping.route_offering(p_platform, p_group, p_template) RETURNS (gtm_offering_id, rule_id)` — first active rule by priority whose platform matches (`~`, case-sensitive) and whose group/template patterns match where present (`~*`), else `(NULL, 'NO_RULE')`. | The offering is decided by **rules in the database**, never by a model and never by the matrix. Living in SQL means the validator trigger (S31) and the application call one implementation; a Python port would be a second engine to keep in step. |
| S30 | **New** `mapping.scope_item_offering_link (si_id PK FK gsim.scope_item, link_status CHECK IN ('PRODUCTISED','ENABLING','GAP'), gtm_offering_id FK, capability_id, gap_cluster_id FK, confidence CHECK IN ('H','M','L'), method CHECK IN ('REFERENCE','AUTO_LINK','AUTO_OFFERING_CONFIRM_CAPABILITY','SME'), rule_id FK NULL, override_reason text, mapping_version text NOT NULL, rationale text, mapping_status mapping.mapping_status DEFAULT 'PROPOSED', origin mapping.mapping_origin, proposed_by, proposed_at, reviewed_by, reviewed_at)` with `FOREIGN KEY (gtm_offering_id, capability_id) REFERENCES gtm_offering_capability (gtm_offering_id, capability_id)` and CHECKs: PRODUCTISED ⇒ offering and capability set, gap NULL; GAP ⇒ gap set, offering and capability NULL; ENABLING ⇒ all three NULL (contract AC-03/04/05). Secondary links in **new** `mapping.scope_item_offering_link_secondary (si_id, gtm_offering_id, capability_id NULL, link_type CHECK IN ('DELIVERS','ENABLES'), confidence, mapping_status, …, PK (si_id, gtm_offering_id, link_type))` — 238 rows. | **The direct link.** One row per item, one decision, every field that explains it (rule, confidence, method, version, override reason). Seeded PROPOSED with `origin = 'REFERENCE'`, `mapping_version = 'MAP-2026-10-05-v2'`, `proposed_by = 'reference workbook'` — nothing in it reaches a rail until a person approves (CLAUDE.md). |
| S31 | **New** `mapping.offering_platform_guard (platform_name FK gsim.platform, gtm_offering_id FK, PK (platform_name, gtm_offering_id))` — the contract's `ALLOWED` map (Agentforce→AGW; Data Cloud→DMOD, PCE, AGW; Experience Cloud→DAO; FSC→FSCP, CCM, DAO, DLP; the three marketing platforms→PCE; MuleSoft→FSCP, DAO, SPOG, AGW; Change Management→SPOG; Data Migration→none). **New trigger** `mapping.trg_check_offering_link()` on S30 (INSERT/UPDATE): a PRODUCTISED row whose offering is not allowed for the item's Platform is refused (`OFFERING_NOT_ALLOWED_FOR_PLATFORM`); one whose offering disagrees with `route_offering()` is refused unless `override_reason` is stated (`OFFERING_DISAGREES_WITH_RULE`). Surfaced through `errors.py` like every other database rule. | The contract's validator (AC-23/24) as a database rule, so the connector, the import and the screens cannot save what the rule forbids — *"No Data Cloud item may route to FSCP, CCM, DAO or DLP."* |
| S32 | **Enum labels** `mapping.mapping_origin` += `'REFERENCE'`, `'AUTOLINK'`, `'SCOUT'` — in a migration of their own, because PostgreSQL will not use a label in the transaction that adds it (the 0002/0003 precedent). | Provenance in the rows' own vocabulary: a reference workbook, an automatic linker and the scout are none of PROTOTYPE/USER/INHERITED/SYNC/PUBLICATION. |
| S33 | **New view** `mapping.v_scope_item_offering_link` — one row per (item, offering) from S30's APPROVED rows (the primary, `is_primary = true`) and S30-secondary's APPROVED DELIVERS rows, with `link_status`, `capability_id`, `capability_name`, `gap_cluster_id`, `confidence`, `method`, `mapping_basis = 'DIRECT_LINK'`; ENABLING and GAP items contribute **no** offering row (they carry their status instead). **New function** `mapping.filter_by_offering_link(p_gtm_offering_id) RETURNS TABLE (si_id)` with the same `DISTINCT si_id` shape as the three existing filters. **New dq views**: `dq.v_items_without_offering_link` (published items with no S30 row — the scout's and the import's new items until autolinked), `dq.v_offering_link_contradicts_catalogue` (APPROVED link whose offering the catalogue derivation does not reach: evidence for the SME, not an error). | What the rail, the cards, the trace, the estimate attribution and the connector read from now on. Published items keep `PUBLISHED`-only semantics exactly as the other views do. |
| S34 | **New** `estimate.estimate_offering (estimate_id FK, gtm_offering_id FK, is_lead boolean, PK (estimate_id, gtm_offering_id))` and **new** `estimate.estimate_line_offering_resolution (line_id PK FK estimate_line ON DELETE CASCADE, method CHECK IN ('OVERRIDE','HEADER_MATCH','OFF_HEADER_CAPABILITY','NOT_PRODUCTISED','ENABLING','NEW_ROW'), gtm_offering_id, capability_id, gap_cluster_id, override_reason, resolved_at)`. **Not** new columns on `estimate.estimate_line`. | The contract's resolver (AC-16..19): exactly one offering decision per line, frozen when the line is added like its attribution, and re-frozen only on an **editable** revision when the header offerings change or the person overrides. `estimate_line` keeps its thirteen snapshot fields and nothing else, as document 01 §10.2 has it. An override requires a reason — the line-override rule, applied to offerings. |

Grants follow the 0004–0011 pattern (conditional on the roles existing):
`estimator_app` reads S26–S29 and S31, writes S30/S30-secondary/S34;
`estimator_sync` reads everything and writes nothing here (the link does not
move with a catalogue release — that is the point of it).

#### 31.2.3 Where the eight offerings and the 387 decisions come from — the seed

The contract's `data/*.csv` and the workbook are committed as a **new source
set** under `handoff/sources/offering_map/MAP-2026-10-05-v2/` with their
checksums appended to `SHA256SUMS.txt`, so `seed/verify_sources.py` guards them
like the GSIM. A new loader `seed/load_offering_map.py` (its own file;
`load_backend.py`'s logic is not changed) reads them and writes S26–S31
with every S30 row **PROPOSED**. `make seed` runs it after `load_backend.py`.
The regex translation `\b` → `\y` happens once, in the loader, and a seed test
asserts the SQL router and Python's `re` agree on all 387 items and the 30
new-item cases (§31.2.7, AC-B04).

#### 31.2.4 Four services, and where each runs

| Service | Port of | Runs when | Writes |
|---|---|---|---|
| `mapping.route_offering()` (SQL) | `router.py` | inside the trigger; from the three services below | nothing |
| `app/offering_link/autolink.py` — TF-IDF over Platform/Group/Template/Description against the APPROVED reference rows (precedent votes, k = 5) and the 70 capability descriptions; status by precedent + definitions; capability only *within the routed offering*; confidence ≥ 0.75 `AUTO_LINK`, 0.60–0.75 `AUTO_OFFERING_CONFIRM_CAPABILITY`, else `REVIEW`; unknown Platform → `REVIEW` with no offering | `autolink.py` | **on publication** of any candidate (form, custom-line promotion, spreadsheet import, scout), after `govern.publish_candidate()` in the same request transaction; and from `POST /api/admin/offering-link/relink/{si_id}` for an Administrator | one S30 row per the write policy in D-B1 — `AUTO_LINK` rows written with `origin = AUTOLINK`, `method`, `rule_id`, `confidence`, `rationale = "rule R06; nearest SI-DC-050 (0.81)"`; `REVIEW` writes a **PROPOSED** row carrying the suggestion, which reaches no rail |
| `mapping.trg_check_offering_link()` (SQL) | `validate.py` | every INSERT/UPDATE of S30 | refuses, in the rule's own words |
| `app/offering_link/resolver.py` | `resolver.py` | every line add; every line update that changes the header offerings or an override; never on a frozen revision | one S34 resolution row per line |

The autolinker depends on **scikit-learn** (TF-IDF with sub-linear tf, English
stop words, 1–2-grams, cosine). D-B4 asks whether to take the dependency or
port the vectoriser to numpy; the recommendation is the dependency, pinned,
because the hold-out gate for full auto-link precision passes at 95.7 % against
a 95 % floor and a re-implementation of the tokeniser is where that margin
would go.

#### 31.2.5 What the application reads afterwards

- **Offering rail and `/api/offerings`**: the 8 rows of S26, with distinct item
  counts from `filter_by_offering_link`. The five non-GTM catalogue offerings
  leave the rail (D-B3). `search_scope_items(offering=…)` takes a GTM code.
- **Cards and trace** (`scope_items._select_items`, `v_scope_item_trace`
  readers): `offering_ids`/`primary_offering_id` from S33; the trace panel's
  Offerings section shows the link (offering · capability · confidence · how it
  was decided · rule), the status for Enabling/Gap items ("Enabling — platform
  set-up for Financial Services Customer Platform", "Not productised — gap:
  Customer Feedback & Voice of Customer"), and, folded under *catalogue
  evidence*, what the matrix would have reached.
- **Estimate attribution** (`_freeze_attribution`): `estimate_line_offering_attribution`
  rows now come from S33 (`mapping_basis = 'DIRECT_LINK'`), and S34 holds the
  resolution. The Results screen gains **Hours by productised offering** (hours
  only, like the role and platform tables — version 1 resolves hours), and the
  workbook export gains the same sheet.
- **Estimate header**: *Offerings on this deal* (multi-select from the 8, one
  marked lead), optional in version 1 (D-B5). Lines resolve `HEADER_MATCH` when
  their item delivers a capability of a header offering, else
  `OFF_HEADER_CAPABILITY` with their primary — the cross-offering signal the
  contract wants surfaced, shown as a quiet marker on the line.
- **Offering Mapping Review** (`OfferingReview.tsx`, `offering_review.py`):
  rebuilt around S30. Columns: item · status · offering · capability ·
  confidence · method/rule · origin · state; filters by status, confidence,
  platform, origin, state; **bulk approve by confidence** (D-B2); per-row
  approve/reject/edit-with-reason (the trigger decides what an edit needs);
  an *auto-linked, unconfirmed* tab (rows with `reviewed_by = 'autolink'`) and
  a *capability to confirm* tab (`AUTO_OFFERING_CONFIRM_CAPABILITY`); the
  catalogue derivation as a read-only evidence column. The INCLUDE/EXCLUDE
  exception and classification forms are retired from this screen (an
  exception is now an edit with a reason on the item's own row); the tables
  stay, read by nothing new.
- **Connector**: `list_offerings`, `scope_items_for_offering`,
  `scope_item_offerings`, `offering_review_items` read S26/S33; new
  `decide_offering_link` (writes, destructive) replaces `decide_offering_exception`.
  `docs/MCP_CONNECTOR.md`'s "13 offerings" becomes eight.
- **Console overview**: `offering_links_pending` joins the pending count;
  `v_console_overview` is replaced to add it (view replacement, like 0011).
- **Data Quality**: the two new dq views as tiles.

#### 31.2.6 Review and approval of the reference rows

The 387 reference rows arrive PROPOSED. Nothing reaches the Offering rail or
any estimate's attribution until approved, so the first act after release is
the owner's: on Offering Mapping Review, **Approve all High-confidence rows**
(173), then Medium (203), then the eleven Low rows one at a time with the
workbook's reason beside each. Approval is bulk-by-filter, audited per row, and
reversible per row. The screen says how many rows of each confidence are
unapproved until none are.

#### 31.2.7 Acceptance criteria and tests — refinement B

The contract's AC-01..24 are kept with their numbers and re-stated against this
schema; the gates are the contract's gates. Tests are the backend's
transaction-rolled-back contract tests unless marked.

| ID | Given / When / Then | Test |
|---|---|---|
| AC-B01 (AC-01/02) | A fresh `make db-gate` → 8 GTM offerings, 70 capabilities, 9 gap clusters, 19 rules, 387 link rows all PROPOSED; ids match their CHECK patterns; `validation.sql` and `check_validation.py` pass **unchanged**. | `test_offering_link_seed.py`; CI gate |
| AC-B02 (AC-03/04/05) | Every published item has exactly one S30 row; the status CHECKs and the composite FK refuse a Productised row without capability, a Gap row with an offering, a capability from another offering. | `test_offering_link_rules.py` (negative inserts, named errors) |
| AC-B03 (AC-06) | The primary DELIVERS link equals the S30 row for every Productised item; no Enabling/Gap item has a DELIVERS row; Productised Low-confidence rows ≤ 5. | seed test |
| AC-B04 (AC-07/08/09/10) | `route_offering()` reproduces the reference offering for **261 of 261** Productised items; never routes a Data Cloud item to FSCP/CCM/DAO/DLP (the seven probe templates × seven groups); is deterministic; an unknown platform returns `NO_RULE`; the SQL router agrees with Python `re` on every reference item and every new-item case. | `test_offering_routing.py` |
| AC-B05 (AC-11..15) | The 30 new-item cases get their expected status and offering; a forbidden offering is never returned; an unknown platform → REVIEW with no offering; same input twice → identical output; the output contract (fields, 0–1 confidence, capability inside offering, Gap has no offering). | `test_offering_autolink.py` (reads the APPROVED reference from the test transaction) |
| AC-B06 (AC-16..19) | HEADER_MATCH / OFF_HEADER_CAPABILITY / NOT_PRODUCTISED / ENABLING / NEW_ROW resolve as the contract specifies on SI-DC-050, SI-FSC-013, SI-CHM-001, SI-FSC-130 and a custom line; an override without a reason is refused (`OVERRIDE_NEEDS_REASON`). | `test_offering_resolver.py` |
| AC-B07 (AC-20..22) | Blind hold-out, each item hidden and re-linked with its group kept and with its group removed: auto-links with the wrong offering = 0 in both; auto-saved status+offering precision ≥ 97 % / ≥ 95 %; full AUTO_LINK precision ≥ 95 % with ≥ 35 % auto-saved. | `qa/offering_map/holdout.py` against the seeded database, `pytest -m slow`; run before each release that touches the rules or the reference and its figures recorded in BUILD_LOG (D-B6) |
| AC-B08 (AC-23/24) | Every reference row passes the trigger; saving a Data Cloud item as FSCP is refused; an offering that disagrees with its rule is refused unless an override reason is recorded; a capability from another offering is refused. | `test_offering_link_rules.py` |
| AC-B09 | Before any approval the Offering rail is empty and no card carries an offering; after approving the High rows, exactly the items of those rows appear under their offering, the trace agrees with the rail for every item (the AC-003 shape), and `offering_ids` on the card equals `filter_by_offering_link` for every item. | `test_offering_rail.py`; e2e AC-003 re-pointed at `OFF-DMOD` |
| AC-B10 | A line added to an estimate freezes its DIRECT_LINK attribution and its resolution; a later change to the link does not move a saved revision (AC-006 shape); Results and the workbook show hours by offering summing to the scope total. | `test_estimates.py` additions; e2e AC-006 unchanged |
| AC-B11 | Publishing a candidate under a known Platform autolinks it: ≥ 0.75 writes an auto-linked row with rule, confidence and nearest precedent in its rationale; 0.60–0.75 writes the offering and queues the capability; < 0.60 queues a PROPOSED suggestion and the rail is unchanged; an unknown Platform is already refused by publication. The audit row names the method. | `test_offering_autolink.py` |
| AC-B12 | The Offering Review screen approves the 387 rows in three filtered actions, one audit row each; a rejected row is replaced by an SME row with a reason; the connector's `decide_offering_link` does the same under the Administrator role and is refused to an Estimator. | `test_offering_review.py` (rewritten), `test_mcp_contract.py` |
| AC-B13 | Every interaction stays inside its TRD-PRF-001 budget with the new view (`measure_budgets.py` gains the Offering rail on `OFF-DMOD`, the review list and the autolink call). | CI |

What this changes in the existing suite, deliberately: `test_estimates.py:41`
(seven offerings led by `OFF-AGENTIC-WORKFORCE` for SI-DC-037) and
`test_filters_converge.py:77` become one offering, `OFF-DMOD`;
`test_offering_review.py` is rewritten around S30; e2e AC-003 clicks
`offering-OFF-DMOD`. The budget script's `OFF-DATA-MOD` becomes `OFF-DMOD`.

#### 31.2.8 The direct link in detail — what a row says, how an existing item got its row, how a new one gets one, and what a custom line is called

This subsection answers three questions the owner asked after reading the
first draft: *how is it mapped, how will a new Scope Item be mapped, and what
is a custom Scope Item called if it can be linked to an offering.* Every
example below is a real row from the contract or a real output of its linker,
run in this session.

##### (a) The shape: one item, one decision, and the things that explain it

```
gsim.scope_item ──1:1──> mapping.scope_item_offering_link        the decision
        │                     │  link_status     PRODUCTISED | ENABLING | GAP
        │                     │  gtm_offering_id ──> offref.gtm_offering (8)
        │                     │  capability_id   ──> offref.gtm_offering_capability (70)
        │                     │  gap_cluster_id  ──> mapping.offering_gap_cluster (9)
        │                     │  rule_id         ──> mapping.offering_routing_rule (19)
        │                     │  confidence H|M|L · method · mapping_version · rationale
        │                     │  mapping_status PROPOSED→APPROVED · origin · proposed_by · reviewed_by
        │
        └──1:N──> mapping.scope_item_offering_link_secondary     the context
                              link_type DELIVERS (also builds a capability of another offering)
                                     or ENABLES  (set-up work the named offerings need)
```

Exactly one row per published item. The row answers, in order: *is this work a
capability we sell* (status); *of which offering* (offering); *which capability
of it* (capability); if not sold, *which gap does it belong to* (gap cluster);
*why* (rule, confidence, method, rationale); and *who stands behind it*
(origin and the review columns). The secondary rows add nuance without
contradicting the decision: an item has one primary offering for the rail and
the attribution, and may *also* deliver a capability elsewhere.

The three statuses, in the Read_Me's own words and with their counts:

| Status | Meaning | Rows | Carries |
|---|---|---|---|
| **PRODUCTISED** | the item builds a named capability of a productised offering | 261 | offering + capability, optional *also delivers* rows |
| **ENABLING** | platform set-up (profiles, SSO, provisioning, environments) the offerings need but not itself a capability | 87 | no offering; *enables* rows naming the offerings it serves |
| **GAP** | Zennify estimates and builds it, but no productised offering includes it | 39 | a gap cluster naming the candidate offering it points to |

##### (b) How each of the 387 existing items got its row — worked examples

The reference workbook decided every row by two instruments: a **rule** for the
offering (platform-anchored, first match by priority) and a **reading of the
description against the GTM capability wording** for the capability and the
status. The `Reason` column is kept as the row's `rationale`.

| Item | Platform / Group / Template | Row | Why (from the workbook) |
|---|---|---|---|
| SI-DC-037 | Data Cloud / Identity Resolution / Identity Resolution Ruleset – Accounts & Households | PRODUCTISED · **OFF-DMOD** · D01 *Customer 360 Golden Record* · H · rule R06 · *also delivers* FSCP.C01 | "Data Cloud rule: primary = Data Modernization unless the item is a marketing/ad activation target (PCE), consent/privacy (PCE-06) or AI grounding (AGW-07)." Today's view gives this item **seven** offerings led by Agentic Workforce. |
| SI-DC-050 | Data Cloud / Segmentation / Segment Design & Build (per segment) | PRODUCTISED · **OFF-DMOD** · D06 *Audience Intelligence & Segmentation* · H · R06 · *also delivers* PCE.C01 | Segmentation is a data product first; the marketing use is the secondary row, which is what lets a PCE-headed estimate claim it (§31.2.8 f). |
| SI-FSC-013 | Financial Services Cloud / Case Management / Case Management | PRODUCTISED · **OFF-CCM** · C02 *Agent Desktop* · H · R07 · *also delivers* DAO.C05, DLP.C04 | "Case management underpins CCM agent desktop, DAO exception queues and DLP workflow." Rule R07 sends the whole Case Management and Omni-Channel groups on FSC to Contact Center. |
| SI-FSC-069 | Financial Services Cloud / FSC / Financial Accounts | PRODUCTISED · **OFF-FSCP** · C01 *Unified Client & Household Management* · H · R12 | FSC's default rule (R12): everything on the platform not caught by the case/service, document, OmniScript or lending patterns is the Customer Platform. |
| SI-FSC-130 | Financial Services Cloud / Salesforce Org Setup / User Profiles and Permissions | **ENABLING** · M · *enables* FSCP, DAO, DLP, CCM | Set-up work. Note the router still answers R12 → FSCP for it; the status says the offering is not *delivered* by it, so the offering is not stored on the primary row, only on the *enables* rows. |
| SI-MS-005 | MuleSoft / API Development / Common Error Handling & Logging Framework | **ENABLING** · M · *enables* FSCP, DAO, DMOD | A framework every integration needs and no offering sells. |
| SI-CHM-001 | Change Management / Change Management Assessment / Change Readiness Assessment | **GAP** · GC-CHG *Change Management & Adoption* · H | "No GTM offering lists change management as a capability; PSQuote sells it as a standalone SKU." The router answers `NO_RULE` for Change Management except governance/CoE work (R01 → SPOG). |

All 387 rows are loaded **PROPOSED** with `origin = REFERENCE`,
`method = REFERENCE`, `mapping_version = 'MAP-2026-10-05-v2'` and
`proposed_by = 'reference workbook MAP-2026-10-05-v2'`. They reach nothing until
approved (§31.2.6). A reviewer who disagrees does not edit the reference row
in place: they **replace** it with an SME row (`method = SME`,
`origin = USER`, their reason as `rationale`, and — if the offering disagrees
with the rule — the mandatory `override_reason`). The reference row is kept in
the edit history (S40's shape applies here too: before/after on the link).

##### (c) Routing, step by step

`mapping.route_offering(platform, group, template)` walks the 19 active rules
in `priority` order and returns the first whose three patterns match; absent
patterns match anything. For **FSC / FSC / Mortgage Application Document
Checklist**:

| priority | rule | platform `~` | group `~*` | template `~*` | result |
|---|---|---|---|---|---|
| 30 | R07 | `^Financial Services Cloud$` ✓ | `^(Case Management\|Omni-Channel)$` ✗ | | skip |
| 31 | R08 | ✓ | | `Service Process\|CTI\|Knowledge\|Macros?\|…` ✗ | skip |
| 32 | R09 | ✓ | `^Document Generation$` ✗ | | skip |
| 33 | R10 | ✓ | | `Identification Document\|Intelligent Form Reader\|OmniScript\|FlexCard\|eSignature` ✗ | skip |
| 34 | **R11** | ✓ | | `\y1003\y\|\yLoan\y\|\yMortgage\y\|\yUnderwriting\y\|…` ✓ | **OFF-DLP, R11** |

The patterns are the contract's, with `\b` written as PostgreSQL's `\y`. The
function is `STABLE`, reads only the rules table, and is the single
implementation the trigger, the autolinker and the review screen's "what would
the rule say?" column all call. A rule change is a data change to
`offering_routing_rule` with its own audit row; AC-B04 (261/261) must still
pass and a new-item case must be added before it ships (the contract's
non-functional rule).

##### (d) How a new Scope Item gets its row

Every path into the library ends in `govern.publish_candidate()` — the single
form, a custom line promoted from an estimate, a spreadsheet import, and the
scout. **Nothing is linked before publication**, because a candidate is not
an item and may be returned or rejected. At publication the application runs
the autolinker on the new row, in the same request transaction, with the
APPROVED link rows as its precedent set. The linker never chooses the
offering: `route_offering()` does. It chooses the **status** (from the five
nearest linked items, weighted by similarity, plus how the description reads
against the capability texts, the gap findings and the enabling definition)
and, for productised work, the **capability inside the routed offering**.

Real outputs of the contract's linker on eight new items, as they would be
written:

| New item | Route | Linker says | Confidence | Action | Row written |
|---|---|---|---|---|---|
| Data Cloud / Identity Resolution / *Member 360 Household Roll-up* | R06 → DMOD | PRODUCTISED · D01 Customer 360 Golden Record (nearest SI-DC-037) | 0.92 | **AUTO_LINK** | APPROVED, `origin = AUTOLINK`, `reviewed_by = 'autolink'`, listed as *auto-linked, unconfirmed* |
| FSC / FSC / *Mortgage Application Document Checklist* | R11 → DLP | PRODUCTISED · C01 Digital Loan Origination (nearest SI-FSC-054) | 0.87 | AUTO_LINK | as above |
| MuleSoft / API Development / *Loan Servicing Process API* | R16 → FSCP | PRODUCTISED · C04 Core System Integration (nearest SI-MS-009) | 0.86 | AUTO_LINK | as above |
| FSC / Salesforce Org Setup / *Permission Set Groups by Persona* | R12 → FSCP | **ENABLING** (nearest SI-FSC-130) | 0.98 | AUTO_LINK | APPROVED ENABLING, *enables* rows copied from the nearest enabling precedent's set |
| FSC / Shield / *Shield Event Monitoring Dashboards* | R12 → FSCP | **GAP** · GC-SEC Platform Security, Privacy & Audit (nearest SI-FSC-132) | 0.92 | AUTO_LINK | APPROVED GAP; no offering |
| Data Cloud / Custom / *Household Dedupe Thing* (one-word description) | R06 → DMOD | PRODUCTISED · D01 | 0.61 | **AUTO_OFFERING_CONFIRM_CAPABILITY** | APPROVED with the offering; `capability_id` filled with the suggestion but the row flagged *capability to confirm* — the rail shows the offering, the capability shows as suggested until a person confirms |
| FSC / Case Management / *Case Auto-Close Rules* | R07 → CCM | PRODUCTISED · C03 Omnichannel Routing (nearest SI-FSC-012) | 0.60 | **REVIEW** | **PROPOSED** row carrying the whole suggestion; reaches no rail; the item appears under *Items awaiting an offering decision* |
| Tableau / Dashboards / *Executive Lending Dashboard* | — | platform not in the library | 0.00 | REVIEW | cannot happen through publication (an unknown Platform is already refused); if a Platform is ever added, its items are PROPOSED with no suggestion until a rule exists |

Two thresholds, both settings with the contract's defaults and both printed in
the row's `rationale`: **0.75** to write everything, **0.60** to write the
offering and ask about the capability. Under 0.60 the application writes a
proposal and asks. Whatever the action, the publication's audit row names it
(`PUBLISH_SCOPE_ITEM` detail gains `offering_link: {action, offering,
capability, rule, confidence, nearest}`), and the Candidates screen's
*Published as SI-…* message says *"linked to Data Modernization · Customer
360 Golden Record (auto, 0.92)"* or *"offering decision awaiting review"*.

**What the reviewer sees** (Offering Mapping Review): three worklists —
*awaiting a decision* (PROPOSED rows: REVIEW outcomes and anything a person
proposed), *auto-linked, unconfirmed* (APPROVED rows with `reviewed_by =
'autolink'`), *capability to confirm*. One click confirms a row (`reviewed_by`
becomes the person, `method` stays as written so the history says it was
automatic); an edit replaces it with an SME row; the trigger refuses a
platform-forbidden offering or a rule disagreement without a reason, in those
words.

**Re-linking.** Rows written by a person (REFERENCE confirmed, or SME) are
never rewritten by the machine. Rows still `reviewed_by = 'autolink'` are
re-evaluated when the rules or the approved precedent set change (an
Administrator's *Re-link unconfirmed* action, audited); a row whose answer
changes is shown with *was X, now Y* until confirmed.

##### (e) What a custom Scope Item is called — the labels, everywhere

A custom line in an estimate is **not in the library**, so it has no link row
and no offering of its own. It is labelled by what it is, and the label
changes only when the library changes:

| Where the line stands | Label on the line, the card and the results | Stored as |
|---|---|---|
| Custom line, not promoted | **Custom · not in the library · no offering** | `line_kind = CUSTOM`, `si_id` NULL; resolution `NEW_ROW` |
| …with a header offering on the deal | **Custom · counted under the lead offering as unresolved** (Results lists it under *Not resolved to an offering*, never under an offering's hours) | `NEW_ROW`, `gtm_offering_id` NULL |
| …and the linker has a preview | the same label plus a quiet, read-only hint: *would route to Data Modernization via R06 (0.61) — not recorded until published* | nothing stored on the line; computed for editable revisions on read |
| Promoted, candidate SUBMITTED | **Custom · proposed for the library** | candidate exists, line unchanged |
| Published and back-linked (editable revision) | **SI-DC-058 · Productised · Data Modernization · Customer 360 Golden Record (auto, unconfirmed)** — the library label, with the link's own state | `si_id` set; attribution and resolution rows written for that line at back-link time |
| Published, line in a frozen revision | **Custom · not in the library** (its snapshot never moves; the item's new identifier appears in the estimate's *since this revision* note) | unchanged |
| Library line whose item is ENABLING | **Enabling · set-up for Financial Services Customer Platform, DAO, DLP, CCM** | resolution `ENABLING` on the lead offering, or *no lead set* |
| Library line whose item is GAP | **Not productised · gap: Change Management & Adoption** | resolution `NOT_PRODUCTISED`, gap cluster |
| Library line, link PROPOSED (awaiting review) | **SI-FSC-140 · offering decision awaiting review (suggested Contact Center, 0.60)** — no offering on the rail or in the hours | attribution empty; resolution `NEW_ROW` until approved; refreshed on approval for editable revisions |

The same vocabulary is used by the catalogue card's linkage strip, the trace
panel's Offerings section, the Scope Item Maintenance detail, the Candidates
drawer and the connector's `scope_item_offerings` answer, through one
`offeringLabel()` in `common.tsx` and one `offering_label()` in the backend,
so a word means one thing on every screen (the TIER_LABELS discipline).

##### (f) Resolving a line to an offering on a deal

Each library line gets one `estimate_line_offering_resolution` row when it is
added, recomputed only while its revision is editable:

| Method | When | Label |
|---|---|---|
| `OVERRIDE` | the builder named a capability for this deal, with a reason | *Overridden to FSCP · Advisor Workflow Automation — "advisor service workflow"* |
| `HEADER_MATCH` | the item delivers a capability of one of the deal's offerings (primary first, then *also delivers*) — SI-DC-050 on a PCE deal resolves to PCE · Customer Segmentation, on a DMOD deal to DMOD · Audience Intelligence | *Data Modernization · Audience Intelligence & Segmentation* |
| `OFF_HEADER_CAPABILITY` | the item's primary offering is not on the deal — the cross-offering signal | *Contact Center Modernization · Agent Desktop — not among this deal's offerings* |
| `NOT_PRODUCTISED` | GAP item | *Not productised · gap: …* |
| `ENABLING` | ENABLING item; the lead offering if one is set | *Enabling · set-up for <lead>* |
| `NEW_ROW` | custom line, or an item whose link is not yet approved | *Custom · not in the library* / *awaiting review* |

Results and the workbook total hours by resolved offering with three further
rows — *Enabling*, *Not productised*, *Not resolved* — so the columns sum to
the scope total and nothing is hidden inside an offering it does not deliver.

##### (g) The life of a link row

```
            seed / publish / propose
PROPOSED ──────────────────────────────┐
   │ approve (person, or AUTO_LINK ≥ 0.60)                 reject → REJECTED (kept; replaced by an SME row)
   ▼
APPROVED ── reviewed_by = 'autolink' ──── confirm ──> APPROVED, reviewed_by = person
   │                                                   │
   │ re-link (rules/precedent changed, unconfirmed only) │ edit with reason → new SME row (old row in history)
   ▼                                                   ▼
APPROVED (was X, now Y) ── confirm ───────────────> APPROVED, reviewed_by = person
```

`STALE` is not used here: the link does not depend on a catalogue release, so
a new release never stales it. `RETIRED` follows the item's lifecycle.

### 31.3 Refinement A — the custom-scope scout

#### 31.3.1 Definitions, stated so the threshold means one thing

- **An engagement is an estimate** (`estimate.estimate`), counted once however
  many revisions it has; a line is read from the estimate's **latest revision**,
  as `insight_stats.compute_usage_stats` already does ("one voice per estimate").
  Archived estimates count; deleted ones are gone.
- **A custom scope item** is a line with `line_kind = 'CUSTOM'` and
  `si_id IS NULL` — not yet published. A custom line that was published and
  back-linked (`si_id` set) is library usage, not custom usage.
- **The three keys are consistent** when, after normalisation (lower-case,
  trimmed, whitespace collapsed, punctuation and accents stripped — `unaccent`),
  Platform is equal (it is a picker, so this is exact), Group is equal, and
  Template is equal **or** a near-duplicate: trigram similarity ≥ 0.92
  (`pg_trgm`) within the same Platform and Group, so "Member 360 Household
  Roll-up" and "Member360 household rollup" are one cluster. The tolerance is a
  setting and every merge is recorded in the cluster's evidence (D-A2).
- **The descriptions and scoping guidance reflect the same thing** when each
  member's text (description ‖ scoping guidance) has cosine similarity ≥ 0.45
  to the cluster's **medoid** (the member whose text is on average closest to
  the others) and the members' mean pairwise similarity is ≥ 0.55, on the same
  TF-IDF model the autolinker uses. A member below the floor is held out of the
  cluster and listed as *diverges*; the cluster still proposes if the rest reach
  the threshold. Thresholds are settings, printed in the evidence (D-A1).
- **The threshold is five distinct estimates** (`ESTIMATOR_SCOUT_MIN_ESTIMATES`,
  default 5). Distinct **owners** are counted and shown but not required: five
  engagements by one consultant is still five engagements.

#### 31.3.2 The algorithm, step by step

1. Candidates: every custom line as defined, with its estimate, owner, latest
   revision status, thirteen snapshot fields, tier, quantity and resolved hours.
2. Cluster by normalised (Platform, Group, Template) with the trigram merge.
3. For each cluster with ≥ *threshold* distinct estimates: compute the medoid,
   the per-member similarity, the mean pairwise similarity, the role agreement
   share, the estimating-factor mode agreement, and the hours spread per tier
   (median and inter-quartile range). Decide: **consistent** if the semantic
   floor holds for ≥ *threshold* members; otherwise **watching** with the
   reason ("5 estimates, descriptions agree at 0.31 — too far apart").
4. Check for an existing home: trigram ≥ 0.85 on Template against published
   items of the same Platform plus description cosine ≥ 0.6 → the cluster is
   **matches existing** and names the `si_id` instead of proposing a new item
   ("five estimates re-typed SI-FSC-069"); an open candidate or a natural key
   already in the queue (`_natural_key_taken`) → **blocked, duplicate**, named.
5. Propose: insert a `govern.scope_item_candidate` with `status = 'SUBMITTED'`,
   `created_by = 'job:custom-scope-scout'`, `scout_cluster_id` set, Platform and
   Group from the cluster, Template = the medoid's, Description, Assumptions,
   Scoping Guidance and Scoping Questions = the medoid's (blanks stay blank —
   nothing is composed), Role = the majority role, Estimating Factor = the
   majority factor, hours = the **median** of the members' three tiers
   (monotonic by construction; rounded to the quarter hour), `designation`
   PLATFORM_BUILD, `duplicate_natural_key` and `possible_existing_si_id` from
   step 4. A pre-computed autolink suggestion (§31.2.4) is stored on the cluster
   so the drawer can say "would route to Data Modernization via R06 at 0.71"
   before anyone approves.
6. Idempotency: a cluster's `fingerprint` is unique; a cluster already
   PROPOSED/PUBLISHED is updated (counts, last seen) and never re-proposed; a
   cluster whose candidate was REJECTED becomes DISMISSED and stays so — the
   nightly run only increments "+N estimates since dismissal" on it, and an
   Administrator re-opens it by hand (D-A3).
7. Publication of a scouted candidate links **every member line in an editable
   revision** to the new `si_id` (the 0013 rule: a SUBMITTED, APPROVED or
   SUPERSEDED revision is not touched), so the five estimates that invented the
   item are the first five that use it. `govern.publish_candidate()` is replaced
   for this (function replacement, the 0013 shape).

#### 31.3.3 Schema change register — proposed rows

| # | Change | Reason |
|---|---|---|
| S35 | **New** `govern.scout_cluster (cluster_id uuid PK, fingerprint text UNIQUE, platform_name FK, group_name_norm, template_name_norm, status CHECK IN ('WATCHING','PROPOSED','PUBLISHED','MATCHES_EXISTING','BLOCKED_DUPLICATE','DISMISSED'), estimates_count, owners_count, lines_count, estimates_since_dismissal integer DEFAULT 0, medoid_line_id uuid, matched_si_id text, candidate_id uuid FK, evidence jsonb NOT NULL, first_seen_at, last_seen_at, decided_by, decided_at, decision_note)`; **new** `govern.scout_cluster_line (cluster_id FK, line_id FK estimate_line, estimate_id, owner_hash text, similarity numeric(5,4), diverges boolean, PK (cluster_id, line_id))`. | The scout's record: what was counted, what it decided and why, reproducible from the rows. `owner_hash` is the training view's pseudonym (`insight.v_training_line`), not the user id — the queue never learns who built which estimate (§31.3.5). |
| S36 | **Alter** `govern.scope_item_candidate` add `scout_cluster_id uuid REFERENCES govern.scout_cluster` (the `import_id` precedent, 0011). | The Candidates screen says "scouted from 5 estimates" and opens the evidence. |
| S37 | **Alter** `govern.job_run` CHECK on `job_name` += `'custom-scope-scout'`. | Every run is registered; a dead run is seen. |
| S38 | **Replace** `govern.publish_candidate()` to back-link the cluster's member lines in editable revisions (0013's filter), and to record the autolink step's outcome in the publication event's audit detail. | Step 7. |
| S39 | **Extensions** `pg_trgm`, `unaccent` (`CREATE EXTENSION IF NOT EXISTS`, the `pgcrypto` precedent in 0014). Both are in PostgreSQL contrib and in Cloud SQL's supported list. | Near-duplicate keys and accent-insensitive normalisation in SQL. |

#### 31.3.4 Where it runs

As a **step of `insight-nightly`** (it is an insight over the collective store,
TRD-INT-020's family) *and* on demand: `POST /api/admin/jobs/custom-scope-scout/run`
registers its own run under the new job name and runs in process under the
same advisory-lock discipline. No new Cloud Run job and no new schedule
(`job_schedules` keeps its three names), so the Development release is still
*0 add / N change / 0 destroy*. The Jobs screen gets a card with **Run now**.

#### 31.3.5 What crosses from someone's estimate into the shared queue

§28 made an estimate its builder's. Promoting a line is still the builder's
act; the scout is the product owner's standing instruction to read across
estimates, and it reads only what a library item is made of: the thirteen
fields of the medoid line. The evidence shows counts, hours spread and
pseudonymised owner hashes — **no estimate name, no client, no account**. The
candidate's `created_by` is the job. This is stated here so it is a decision
and not a side effect (D-A4).

#### 31.3.6 What the screens show

- **Candidates**: a *Scouted* filter and a `scouted · 5 estimates · 4 builders`
  badge in the *From* column; the drawer gains an *Evidence* block (members,
  similarity, hours median and range, role agreement, the suggested offering
  with its rule and confidence, the matched existing item if any); a
  *Watching* list (clusters under threshold or inconsistent, with the reason)
  so the Steward sees what is forming.
- **Overview**: a tile *Scouted candidates awaiting review* and an attention row.
- **Workspace**: on a custom line whose normalised key matches a cluster, a
  quiet note — "estimated in 4 other engagements; proposed for the library" or
  "this looks like SI-FSC-069" with a one-click swap to the library line
  (the swap is the existing add + remove, staged, nothing new in the database).
- **Scope Item Maintenance**: a scouted item's detail names its provenance.

#### 31.3.7 Acceptance criteria and tests — refinement A

| ID | Given / When / Then | Test |
|---|---|---|
| AC-A01 | Five estimates by two owners each carry a custom line with the same normalised key and agreeing descriptions → one SUBMITTED candidate, `scout_cluster_id` set, hours = the medians, Template/Description from the medoid, `created_by = 'job:custom-scope-scout'`, evidence listing five estimates and two owner hashes. | `test_scout.py` |
| AC-A02 | Five lines in **one** estimate (across five revisions, or five lines in one revision) → no candidate; the cluster is WATCHING with `estimates_count = 1`. | `test_scout.py` |
| AC-A03 | Four estimates → WATCHING; the fifth arrives → PROPOSED on the next run; a sixth updates the counts and proposes nothing new. | `test_scout.py` |
| AC-A04 | Same key, descriptions that do not agree (five unrelated texts) → WATCHING with the similarity in the reason; four agreeing + one divergent → PROPOSED with the fifth marked `diverges` only if a sixth agreeing member exists, else WATCHING ("4 of 5 agree"). | `test_scout.py` |
| AC-A05 | "Member 360 Household Roll-up" and "Member360 household rollup" cluster together; "Member 360 Household Roll-up" and "Member 360 Statement Archive" do not. | `test_scout.py` |
| AC-A06 | A cluster whose Template and Description match a published item → MATCHES_EXISTING naming the `si_id`, no candidate; one whose natural key is already in the queue → BLOCKED_DUPLICATE. | `test_scout.py` |
| AC-A07 | Rejecting the scouted candidate dismisses the cluster; the next run proposes nothing and records `estimates_since_dismissal`; re-opening by an Administrator proposes again. | `test_scout.py` |
| AC-A08 | Publishing the scouted candidate mints the next identifier, autolinks it (§31.2), and sets `si_id` on every member line in a DRAFT/CALCULATED revision and on **none** in a SUBMITTED/APPROVED/SUPERSEDED one; those frozen revisions' input hashes are unchanged. | `test_scout.py`, `test_frozen_revision_stays_exportable.py` |
| AC-A09 | Two concurrent runs → the second stands down (`ANOTHER_RUN_IN_PROGRESS`), one register row each with its true outcome; a run that raises leaves a FAILED row with the error. | `test_insight_jobs.py` additions |
| AC-A10 | The evidence carries no estimate name, client or user id; the drawer shows counts and hashes; the Estimator role cannot read clusters or candidates. | `test_scout.py`, `test_estimate_visibility.py` |
| AC-A11 | e2e: five estimates built through the UI by two accounts, the job run from the Jobs screen, the candidate appearing under Candidates → Scouted with its evidence, approved and published, and the five workspaces showing the library identifier on their line. | Playwright AC-041 |

#### 31.3.8 Intelligence beyond the rules, and where it stops in version 1

The scout is deterministic and every decision is reproducible from the rows —
the same stance as the autolinker's "the offering always comes from the rule,
never from the model". Two seams are left for later and named now:

- **A language-model adjudicator** for the semantic check, behind
  `ESTIMATOR_SCOUT_LLM` (unset in version 1): it would read a WATCHING
  cluster's texts and answer *same work / different work / unsure* with a
  reason, recorded in the evidence beside the lexical score, never replacing it.
- **Hours drift**: when a cluster's median hours differ materially from a
  matched existing item's tiers, raise an `OVERRIDE_TREND`-shaped pattern change
  on that item (the insight queue already exists for this).

### 31.4 Refinement C — the Scope Item as one readable record, and editing a published item

#### 31.4.1 One component, four places

A `ScopeItemRecord` component replaces the four layouts in §31.1.3, with the
UI brief's three sections kept and the Source section laid out as a record:

- **Identity row**: identifier · Platform / Group · Template name · lifecycle
  and linkage badges.
- **Content** (full width, long text): Description; Assumptions; Scoping
  Guidance; Scoping Questions — each with its blank marker, questions rendered
  one per line where the source separates them with `?`.
- **Estimating** (a compact grid): Role · Estimating Factor (through
  `FactorLabel`) · a three-cell hours table *Low / Medium / High* with the
  source column names as tooltips (the TIER_LABELS rule).
- **Linkage**: capability rows with Justification/Evidence/Basis as today;
  Offerings from §31.2 — the decision first, the catalogue evidence folded.

Used by the catalogue trace panel (replacing the 26-row ladder), Scope Item
Maintenance (replacing `.si-fields`, adding the missing Scoping Questions and
identity row), the Candidate drawer, and the **Workspace line editor**, which
gains a *The Scope Item* block under the editor: the snapshot's thirteen fields
exactly as the line holds them (a snapshot, so the block says *as added on
<date>*), with *Source assumptions* beside the deal-specific ones. Results and
the workbook are unchanged.

#### 31.4.2 Editing a published item, and how far it reaches

**New** `PUT /api/admin/scope-items/{si_id}/fields` (Administrator), body: the
editable fields and a `reason`, plus `refresh_editable_lines: bool` (default
true, D-C1). Editable: Template name (natural key must stay unique), Description,
Assumptions, Estimating Factor (grows the vocabulary as publication does), Role,
the three hours (monotonic), Scoping Guidance, Scoping Questions. **Not**
editable here: Platform (the identifier's prefix is the Platform's) and Group
(moving an item between Groups moves its linkage; that is a mapping decision,
proposed separately if wanted). Blanks stay blank: an emptied field is stored
NULL and shown with the blank marker.

In one transaction: update `gsim.scope_item` (recomputing `source_row_hash` the
way `publish_candidate` computes it; `updated_at = now()`; `source_snapshot_id`
unchanged — lineage to the load that created the row); insert the before/after
record (S40); then, if asked, **refresh the snapshot of every line pointing at
the item whose revision is DRAFT or CALCULATED** — the thirteen `snap_*`
fields and `snap_source_row_hash`, leaving tier, quantity, adjusted hours,
reason, deal assumptions and story name exactly as the builder set them —
writing an insight event per line (S41) and one audit row naming the counts.
Lines in SUBMITTED, APPROVED, SUPERSEDED or REJECTED revisions are **not
touched**, and the response says so: *"12 lines in 7 editable revisions
refreshed; 9 lines in frozen revisions keep their snapshot."*

**The rule this bends, and why it still holds.** CLAUDE.md: *"Estimate lines
store the 13-field snapshot and frozen attribution; they are never re-read from
the GSIM. A superseded revision is never edited."* Both stay true in the way
that matters: no screen and no calculation ever reads a line from the master —
the refresh is an explicit, audited **write** by an Administrator into
revisions that are still being built, and a frozen revision is never written.
A CALCULATED revision whose lines were refreshed becomes stale in the honest
way the hash already reports (hours in the snapshot are in `SNAPSHOT_LINE_FIELDS`):
the Results screen shows *current hours* against the last run and offers
recalculation, exactly as after any line edit. AC-006 ("the saved revision
reopens identically after the master changes underneath") stays true because
its change goes around the endpoint; a new AC asserts the refresh reaches
editable lines and no others. The builder sees it: a line refreshed after it
was added carries *library updated <date> — <reason>* in the editor, and the
estimate's header lists how many lines moved since they last saved.

#### 31.4.3 Schema change register — proposed rows

| # | Change | Reason |
|---|---|---|
| S40 | **New** `govern.scope_item_edit (edit_id bigserial PK, si_id FK, before jsonb NOT NULL, after jsonb NOT NULL, changed_fields text[] NOT NULL, reason text NOT NULL, lines_refreshed integer NOT NULL, revisions_refreshed integer NOT NULL, lines_frozen_kept integer NOT NULL, edited_by text NOT NULL, edited_at timestamptz DEFAULT now())`; `roles.sql` revokes UPDATE/DELETE on it from `estimator_app` (the `scope_item_deletion` pattern). | The master is governed: who changed what, from what to what, why, and how far it reached, written once. |
| S41 | **Alter** `insight.estimate_event` CHECK on `event_type` += `'LINE_REFRESHED_FROM_LIBRARY'`. | The collective store records that the line's snapshot moved and why (`before_value`/`after_value` carry the changed snapshot fields and the edit id), so `detect_master_changes` can tell a refreshed line from a drifted one. A schema.sql table's CHECK is altered — proposed, not assumed. |

#### 31.4.4 Acceptance criteria and tests — refinement C

| ID | Given / When / Then | Test |
|---|---|---|
| AC-C01 | The trace panel, Scope Item Maintenance, the Candidate drawer and the Workspace line editor render the thirteen fields through one component; Scoping Questions appear in Maintenance; the Workspace line shows description, guidance and questions from its **snapshot** (changed master text does not appear on a frozen line). | Playwright AC-042 (visual structure by test ids), `test_scope_items.py` unchanged |
| AC-C02 | An Administrator edits Description and Level 2 Hours with a reason → the row changes, `source_row_hash` and `updated_at` move, `scope_item_edit` holds before/after and the reason, an audit row names the fields. | `test_scope_item_edit.py` |
| AC-C03 | Without a reason → 422; Platform or Group in the body → 422 naming the rule; hours that break the tier order → 422 (`HOURS_NOT_MONOTONIC`); a Template that collides with another item's natural key → 409 (`NATURAL_KEY_TAKEN`); an Estimator → 403. | `test_scope_item_edit.py` |
| AC-C04 | The item sits in a DRAFT revision, a CALCULATED one, a SUBMITTED one and a SUPERSEDED one → the first two lines carry the new snapshot with their tier/quantity/override/deal assumptions intact and a `LINE_REFRESHED_FROM_LIBRARY` event each; the last two are byte-identical and their calculation input hashes unchanged; the response counts agree. | `test_scope_item_edit.py`, `test_frozen_revision_stays_exportable.py` |
| AC-C05 | `refresh_editable_lines = false` → the master changes and no line does; the nightly `GSIM_HOURS_CHANGED` detection still raises for those lines (the existing path), and does **not** raise for lines that were refreshed. | `test_scope_item_edit.py`, `test_insight_jobs.py` |
| AC-C06 | The CALCULATED revision reports its run as stale after a refresh that changed hours and recalculates to the new figure; one that only changed text does not change hours and its run stays current. | `test_calculation.py` additions |
| AC-C07 | The owner's workspace shows *library updated* on the refreshed line with the reason, and the header count; a blank Assumptions emptied by the edit shows the blank marker everywhere. | Playwright AC-043 |
| AC-C08 | e2e AC-006 unchanged and green: a master changed by SQL around the endpoint moves nothing. | existing |

### 31.5 Build order, releases, and definition of done

| Release | Carries | Migrations (if approved) |
|---|---|---|
| **v1.25.0** — refinement B | S26–S34; the new source set and loader; the four services; rail/cards/trace/attribution/review/connector/Results switched to the direct link; `measure_budgets.py`, `docs/openapi.json`, `MCP_CONNECTOR.md` updated | `0015_offering_link_vocabulary.sql` (S32 labels), `0016_direct_offering_link.sql` (S26–S31, S33, S34, `v_console_overview` replaced) |
| **v1.26.0** — refinement A | S35–S39; the scout; Candidates/Overview/Workspace/Jobs screens | `0017_custom_scope_scout.sql` |
| **v1.27.0** — refinement C | S40–S41; the record component; the edit endpoint and screens | `0018_scope_item_edit.sql` |

**Status (2026-10-05).** Approved by the product owner with the recommendations in §31.6 as written. v1.25.0 (refinement B) is built; the BUILD_LOG entry *The direct GSIM → Productised Offering link* records the gates and the hold-out figures. v1.26.0 (refinement A) is built; its entry *The custom-scope scout* records the gates and one calibration of §31.3.1 (the near-duplicate test runs on the compact key, tolerance 0.85 — see the entry). v1.27.0 (refinement C) is built; its entry *The Scope Item as one record, and editing a published item* records the gates. All three refinements are built.

Each release is done when `make db-gate` passes on a fresh database with
`validation.sql` and `check_validation.py` **unchanged**, the backend suite
passes, the Playwright suite passes with its new ACs, `make openapi-check`
matches, the slow hold-out gate has been run and its figures recorded, and the
BUILD_LOG entry is written. Deploys stay `infra/scripts/release.sh … development`
with *0 add / N change / 0 destroy* — no new Cloud Run job, schedule, secret or
bucket is proposed. The one operational change is the image: scikit-learn adds
roughly 100 MB to it (D-B4).

Not touched by this section, still open from §29: Access → Database access;
job schedules shown in words.

### 31.6 Decisions for the product owner (the build waits on these)

| # | Question | Recommendation |
|---|---|---|
| D-B0 | **Eight offerings, not seven.** The brief's last item reads "Agentic Workforce and Data Modernization"; the document, the workbook and the contract carry them as two offerings with 22 and 45 items respectively. Confirm eight. | Eight. |
| D-B1 | **What an automatic link is allowed to write.** The contract auto-saves at ≥ 0.60 and logs it. (a) Follow the contract: `AUTO_LINK` rows are written APPROVED with `origin = AUTOLINK`, `reviewed_by = 'autolink'`, listed under *auto-linked, unconfirmed* for a person to confirm or overturn; `REVIEW` writes only a PROPOSED suggestion. (b) Everything automatic is PROPOSED and a person approves each. | (a). The hold-out gates (0 wrong-offering auto-links, ≥ 97 % precision) were built to earn this, and (b) turns every published candidate into a review item that today's publication does not create. |
| D-B2 | **Approving the 387 reference rows**: bulk by confidence (High, then Medium, then the 11 Low singly), audited per row — or every row singly. | Bulk by confidence. |
| D-B3 | **The five non-GTM catalogue offerings** (Modern Managed Services, Fraud & Compliance, Customer Loyalty & Retention, Post-Merger Integration, API & Integration Platform) leave the Offering rail and the estimate attribution; they remain in `offref` as catalogue evidence and one of them (Managed Services) is a named gap cluster. Confirm. | Yes — this is the "old offerings" the brief names. |
| D-B4 | **scikit-learn as a backend dependency** (pinned; ~100 MB on the image) versus a numpy port of the TF-IDF vectoriser with the same stop list and tokeniser. | The dependency. The 95.7 % full-precision gate has 0.7 points of margin and a re-implemented tokeniser is where it would be lost. |
| D-B5 | **Offerings on the estimate header**: required (the contract: "Lead offering is a required field on the estimate header") or optional with the resolver's fallbacks (no header → every productised line resolves to its primary as `OFF_HEADER_CAPABILITY`; an enabling line with no lead resolves `ENABLING` with no offering). Required breaks every existing estimate, import and test flow that creates an estimate with a name and a client. | Optional in version 1; the Results screen says "no offerings set on this deal" where it matters. |
| D-B6 | **The hold-out gate** (five to ten minutes) runs before each release that touches the rules or the reference and is recorded in BUILD_LOG, rather than on every CI run. | Yes. |
| D-A1 | **Thresholds**: five estimates; semantic floor 0.45 to the medoid and 0.55 mean pairwise. All three are environment settings with these defaults, printed in every cluster's evidence. | Accept the defaults and tune from the *Watching* list. |
| D-A2 | **Near-duplicate keys**: Template trigram ≥ 0.92 merges within the same Platform and Group — or exact normalised equality only. | Merge; every merge is recorded and visible. |
| D-A3 | **A rejected scouted candidate stays dismissed** until an Administrator re-opens its cluster; the job only counts new evidence against it. Or: re-propose automatically after N more estimates. | Stays dismissed. |
| D-A4 | **What the scout copies into the shared queue**: the medoid line's thirteen fields; counts and pseudonymous owner hashes as evidence; no estimate name, client or account. Confirm this reading of §28. | Confirm. |
| D-A5 | **The scout also gives the custom-line form optional Scoping Guidance and Scoping Questions** (the columns exist on the line; promotion already accepts them), so the semantic check has guidance to read. | Yes. |
| D-C1 | **Refresh editable lines by default** when an item is edited (a checkbox, on), never frozen ones; the builder sees the marker. Or: refresh only on request from the estimate's own workspace ("Update from library"). | Default on, with the checkbox — it is what the brief asks for, and the frozen rule is what makes it safe. |
| D-C2 | **Platform and Group are not editable** through this endpoint; a Group move is a mapping decision and would come as its own proposal if wanted. | Agree. |
| D-C3 | **`LINE_REFRESHED_FROM_LIBRARY`** is added to `insight.estimate_event`'s CHECK — the first alteration of a `schema.sql` CHECK by migration. The alternative is to record the refresh in the audit log only and leave the insight journal silent about it. | Add the event type; the collective store should know a snapshot moved by an edit and not by drift. |
| D-C4 | **Bulk edits through the spreadsheet import** (a row carrying an `SI_ID` updates the item — document 01 §5.3's "refresh … compares by SI_ID") are **not** in this release; the single-item edit is. | Defer; propose separately once the single edit has been used. |

## 32. The offering mapping, re-based on MAP-2026-10-06-v5.2, and a sync for every future Scope Item — REVISED 2026-10-06, approved 2026-10-06, built in v1.28.0 (BUILD_LOG records the gates and the four deviations)

Supersedes the v5 proposal of the same day. The product owner checked that proposal against the
package, confirmed the analysis (the 23 / 12 / 4 delivery-service split, the 40 decision moves, the 3
retired gap clusters, 261 → 257 productised), answered its decisions, corrected it in six places, and
replaced the input: **v5.2 supersedes v5**. This section is the plan as revised. Nothing below is
built or loaded until the product owner approves it.

### 32.1 What v5.2 is, against what the database holds (the v2 set, 0016)

Verified against the files on 2026-10-06 (`scope_offering_mapping_v5.2.zip`; its 50 tests pass here,
fast and slow).

| Dimension | Loaded (v2) | v5.2 | Verified |
|---|---|---|---|
| Scope Items | 387 | 387, byte-identical to v2's and to the GSIM workbook | the GSIM does not change |
| Offerings / capabilities / service types / service rules / gap-cluster text | 8 / 70 / — / — / 9 | 8 / 70 / 8 / 11 / 6 active + 3 retired; identical to v5 | unchanged from v5 |
| Decisions (status, offering, capability, gap, service type, confidence) | 261 PRODUCTISED · 87 ENABLING · 39 GAP | **257 PRODUCTISED · 70 ENABLING · 35 DELIVERY_SERVICE · 25 GAP**; identical to v5 on all 387 rows | 40 rows move from v2 (the table in the v5 analysis stands) |
| Links | 499 (261 primary, 87 DELIVERS, 151 ENABLES) | **483** (257 primary, 70 DELIVERS, 156 ENABLES); v5 + `SI-FSC-112 → OFF-DLP ENABLES` and `SI-MS-025 → OFF-DMOD.D16 DELIVERS`, nothing removed from v5 | 48 items deliver capabilities of 2+ offerings; 86 link to 2+ |
| Pending rulings | — | **35** rows: R1-INTEGRATION 8, R2-EXPERIENCE-CLOUD 11, R3-GTM-SOLD-SERVICE 5 (AGF-010, AGF-011, AGF-014, CHM-003, **MS-018**), **R4-GTM-OVERLAP-PRIMARY 11** (AGF-002, AGF-015, DC-006, DC-008, DC-051, DC-052, DC-053, MS-023, MS-024, MS-025, MS-026 — both offerings stay linked, only the primary is pending); 352 FINAL | counts reproduced |
| Routing rules | 19 | **20**: + R12a (assessing or remediating an existing FSC org → SPOG) | 257/257; R12a fires on no existing item |
| Platform guard for links | 17-pair mapping guard | a **platform registry**: 21 canonical GTM platforms (11 in GSIM, 10 not yet), 51 offering-stack rows, 13 GSIM aliases; the allowed pairs are a **view** (stack ⋈ alias) = `offering_tech_stack.csv` | 31 pairs, equal; every one of the 483 links inside |
| Companion rules | — | 10 (5 derived from co-occurrence, 5 curated for capabilities reachable only as a second offering: DAO.C07, DLP.C07, DMOD.D02/D03/D04) | propose secondary links for new items; never auto-approved |
| Not estimable | — | **derived** from links: 23 capabilities today | equals the package's list |
| `final_mapping.csv` columns | — | `other_links` gone; `delivers_offerings`, `enables_offerings` (`;`-separated) added | both agree with `links.csv` on every row |
| Resolver | 6 methods | + HEADER_ENABLING, DELIVERY_SERVICE; lead **optional**: with none, header matching is skipped, productised lines take their primary, enabling and delivery-service lines go to **UNALLOCATED**; every line records **`also_serves`** | the contract's `resolver.py` |
| Autolinker | guard → rule → precedent | registry check (unregistered platform → REVIEW "not registered"; first item on a registered platform → REVIEW) → **service rules first** → rule → precedent; a topic-specific rule is evidence of a named capability; **cold start**: a capability no item reaches yet → REVIEW "first scope item for …" whatever the confidence; companion proposals attached | the contract's `autolink.py` |

Catalogue crosswalk: the eight GTM offerings join `offref.productised_offering` only through the
explicit table the database already carries (`offref.gtm_offering.catalogue_offering_id`:
FSCP → OFF-FSC-PLATFORM, PCE → OFF-PERSONALIZED-ENGAGEMENT, DAO → OFF-DAO, DLP → OFF-DIGITAL-LENDING,
CCM → OFF-CONTACT-CENTER, SPOG → OFF-SF-OPT, AGW → OFF-AGENTIC-WORKFORCE, DMOD → OFF-DATA-MOD), never by
string; the Pillar 4 alias codes (OFF-OCC, OFF-POG, OFF-DMAI among them) are not used for the join.

### 32.2 One language for delivery services (D-M5, decided)

The offering side's `service_type` is the authority for what a delivery service is, and the
capability side follows it. Today the capability side names 27 `SERVICE_ACTIVITY` items (all
APPROVED, seeded from the prototype's flag); v5.2 names 35 delivery services. The reconciliation
touches **exactly 17 `mapping.scope_item_classification` rows** and nothing else on the capability
side (no bridge, no feature link, no Group confirmation):

| Group | Items | What happens |
|---|---|---|
| Both sides agree (23) | AGF-009, AGF-016, CHM-001, -002, -004, -005, -006, -007, -008, -009, -010, -011, DMG-001, MC-001, MC-017, MC-041, MC-051 (the **three** training items), MC-046, MC-055, MCN-019, MCN-027, MS-003, PERS-025 | nothing |
| v5.2 delivery service, no classification today (12) | FSC-021, MC-014, MC-016, MC-023, MS-022, MS-029, MS-032, MS-033, MS-034, PERS-005, PERS-021, PERS-028 | a **PROPOSED** `SERVICE_ACTIVITY` classification, origin REFERENCE, rationale naming the service rule; a reviewer confirms it under Capability Mapping Review like any classification |
| R3-GTM-SOLD-SERVICE (5) | AGF-010, AGF-011, AGF-014, CHM-003 (APPROVED `SERVICE_ACTIVITY` today), MS-018 (no classification today) | decided **once**, by ruling R3: KEEP productised → the four classifications are cleared (MS-018 unchanged); RECLASSIFY → the four stay and MS-018 gains a PROPOSED one |

The byte-level gate (§32.7) compares every capability-side row before and after the load and
declares these 17 SI_IDs as its only exceptions; it fails on any other difference.

### 32.3 Where it lands on the schema of record

Nothing in `handoff/database/schema.sql` changes; `validation.sql` and `check_validation.py` stay
unchanged. Every object is in the 0016 offering layer or new. Register rows S42–S58.

| # | Change | Reason |
|---|---|---|
| S42 | **Alter** `mapping.scope_item_offering_link`: `link_status` CHECK `+ DELIVERY_SERVICE`; shape CHECK replaced with the four shapes (a delivery service carries `service_type` and no offering, capability or gap; the other three carry no `service_type`); add `service_type text REFERENCES offref.gtm_service_type`, `decision_status text NOT NULL DEFAULT 'FINAL' CHECK IN (FINAL, PENDING_RULING)`, `ruling_id text`, `sme_check text`, `CHECK ((decision_status='PENDING_RULING') = (ruling_id IS NOT NULL))`; origin gains `AUTO_LINK` semantics as today's `AUTOLINK` (no enum change) | AC-03/04/30 |
| S43 | **New** `offref.gtm_service_type (service_type PK, definition NOT NULL, source_version)` — 8 rows | AC-04 |
| S44 | **New** `mapping.offering_service_rule (rule_id PK CHECK ^S[0-9]{2,}$, priority UNIQUE, platform_regex, group_regex, template_regex, exclude_regex, service_type NOT NULL, rationale, is_active, source_version)` — 11 rows; **new function** `mapping.detect_service(platform, group, template) RETURNS (service_type, rule_id)`; app role SELECT + UPDATE (`is_active`) only | AC-25/27 |
| S45 | **Alter** `mapping.offering_gap_cluster` add `is_active boolean NOT NULL DEFAULT true`; GC-CHG, GC-DMIG, GC-MMS set inactive; the decision trigger refuses a **new or changed** GAP decision on an inactive cluster; existing resolutions that name one still read | D-M3 |
| S46 | **New** `offref.gtm_platform (platform_id PK, platform_name UNIQUE, in_gsim boolean)` — 21 rows; **new** `mapping.offering_platform_stack (gtm_offering_id, platform_id) PK` — 51 rows; **new** `mapping.gsim_platform_alias (gsim_platform REFERENCES gsim.platform, platform_id) PK` — 13 rows, app role may INSERT (register a platform: one alias row), never DELETE; **new view** `mapping.v_offering_tech_stack (gtm_offering_id, gsim_platform)` = stack ⋈ alias — 31 rows today | AC-36/42/43 |
| S47 | **New trigger** on `mapping.scope_item_offering_link` (PRODUCTISED rows) **and** on `scope_item_offering_link_secondary`: the item's Platform must be in `v_offering_tech_stack` for the link's offering; Change Management and Data Migration exempt as practice labels. `mapping.offering_platform_guard` (17) stays as the mapping-level guard the routing validator uses; the two agree on every reference row | AC-28/36 |
| S48 | **New** `mapping.offering_companion_rule (rule_id PK, primary_capability, platform_regex, text_regex, companion_capability REFERENCES gtm_offering_capability, origin CHECK IN (DERIVED, CURATED), evidence, is_active, source_version)` — 10 rows; **new function** `mapping.propose_companions()`; proposals land in `scope_item_offering_link_secondary` as **PROPOSED, origin AUTOLINK**, never APPROVED by code | AC-40/41 |
| S49 | **Replace** `mapping.trg_check_offering_link`: DELIVERY_SERVICE passes the shape check only; GAP needs an active cluster; the review-vs-decision rule from v1.25.0 stands | S42/S45 |
| S50 | **New trigger** on `offering_routing_rule` and `offering_service_rule` UPDATE of `is_active`/pattern columns: refused unless the active rules still reproduce 257/257 productised offerings and 35/35 delivery services with 0 false positives, computed in the database over the reference rows (`origin = REFERENCE`) | retiring is guarded like changing |
| S51 | **New view** `mapping.v_capability_not_estimable` (capabilities with no APPROVED DELIVERS link, primary or secondary) — **derived, never stored**; `offref.gtm_offering_capability` gains no column. **New view** `dq.v_capability_newly_estimable` (first APPROVED DELIVERS link within the last 30 days) for the Data Quality signal | AC-37 |
| S52 | **Replace** `mapping.v_scope_item_offering_decision` (append `service_type`, `service_type_definition`, `decision_status`, `ruling_id`, `sme_check`, `gap_cluster_active`, `delivers_offering_ids`, `enables_offering_ids`); **new view** `mapping.v_scope_item_offering_membership (si_id, gtm_offering_id, link_type, capability_id, is_primary)` from every APPROVED link — membership is every link, the primary is attribution default and sort order only; `mapping.filter_by_offering_link` reads DELIVERS membership (as today) and gains `p_include_enabling` | AC-31/33 |
| S53 | **Alter** `estimate.estimate_line_offering_resolution`: `method` CHECK `+ HEADER_ENABLING, DELIVERY_SERVICE`; add `service_type text`, `also_serves text[] NOT NULL DEFAULT '{}'` (every other offering the item builds a capability for, frozen with the line; never adds hours), and allow `gtm_offering_id = 'UNALLOCATED'` as a sentinel value carried in a separate `bucket` column rather than a false FK: add `bucket text NOT NULL DEFAULT 'OFFERING' CHECK IN (OFFERING, UNALLOCATED, NOT_PRODUCTISED, NONE)` | AC-18b/32/34 |
| S54 | **Replace** `mapping.v_console_overview` (append `offering_rulings_pending`, `offering_links_delivery_service`, `offering_links_auto_unconfirmed`, `offering_companion_proposals_pending`, `offering_capabilities_not_estimable`) | the screens |
| S55 | **New** `mapping.offering_link_reference_change` — the sync ledger: `(change_id, si_id, source_version, field_changes jsonb, previous jsonb, proposed jsonb, status CHECK IN (PENDING, APPLIED, DECLINED, SUPERSEDED), decided_by, decided_at, note)`; app role SELECT/INSERT/UPDATE(status), never DELETE | §32.4 |
| S56 | **New** `dq.v_offering_link_on_inactive_gap` (expected empty) and `dq.v_offering_link_off_stack` (expected empty; the trigger makes it so) | evidence |
| S57 | `mapping.scope_item_classification`: **row changes only** on the 17 items of §32.2 (12 PROPOSED inserts; the 5 R3 rows at ruling time). No DDL | D-M5 |
| S58 | `handoff/sources/offering_map/MAP-2026-10-06-v5.2/` committed, checksummed; **v5 is not committed** (superseded before it was loaded); `MAP-2026-10-05-v2` stays as the record of what 0016 loaded | provenance |

### 32.4 The re-base, the sync, and what the code learns

**Loader (`seed/load_offering_map.py`).** Learns the v5.2 files (`platform_registry`, `offering_platform_stack`,
`platform_alias`, `offering_tech_stack` as the expected result, `companion_rules`, `service_rules`,
`service_types`) and columns (`service_type`, `decision_status`, `ruling_id`, `sme_check`,
`delivers_offerings`/`enables_offerings` — verified against `links.csv`, not stored). It refuses to
load when: the registry view does not reproduce the 31 pairs; the service rules do not reproduce
35/35 with 0 false positives; the routing rules do not reproduce 257/257; any link falls outside the
stack; `v_mapping_link_mismatch`'s equivalent (primary link ≠ decision) is non-empty. A later version
of the reference is a **sync, never an overwrite**:

- no decision row → inserted PROPOSED, origin REFERENCE;
- PROPOSED, origin REFERENCE, untouched → **replaced in place**;
- APPROVED, or touched by a person or by `autolink`, and v5.2 differs → **one PENDING ledger row**
  (S55) with before/after; the decision stands until an Administrator applies or declines it.
  Applying = the SME-replace write (trigger-checked, audited `OFFERING_LINK_REFERENCE_APPLIED`) and a
  re-resolution of lines in **editable** revisions only;
- equal → `mapping_version` stamped;
- secondary links: in v5.2 and not in the database → PROPOSED; in the database and not in v5.2 →
  REJECTED with the version in `rationale`, never deleted.

On Development today every reference row is PROPOSED/REFERENCE, so the re-base replaces the 40 rows
in place and writes no ledger row.

**Automatic writes, pinned.** A service-rule match, or an `AUTO_LINK` (confidence ≥ 0.75), writes
`mapping_status = APPROVED`, origin `AUTOLINK`, `reviewed_by = 'autolink'`; it is listed in the review
screen's **Auto-approved — confirm** queue, where a person **confirms** or **reverts** it (revert →
PROPOSED, the person's note recorded); both are audited. `AUTO_OFFERING_CONFIRM_CAPABILITY` (0.60–0.75,
productised) writes status and offering APPROVED and queues the capability. `REVIEW` writes nothing
(a PROPOSED suggestion only). Companion proposals are PROPOSED and never promoted by code.

**Rulings.** `POST /api/offering-review/rulings/{ruling_id}` with the decision changes **only** the
rows carrying that `ruling_id`, sets them FINAL, audits one row per item and one
`OFFERING_RULING_APPLIED`, refuses when the result breaks a trigger, and for R3 applies §32.2's
classification outcome. **R4** is the primary question: both links stay, the chosen one becomes
primary (the `is_primary` flag swaps between the primary row and the secondary DELIVERS row;
membership is unchanged). The card shows R1–R4 with their questions as the workbook words them.

**Resolver.** Precedence OVERRIDE > HEADER_MATCH > HEADER_ENABLING > OFF_HEADER_CAPABILITY >
DELIVERY_SERVICE > NOT_PRODUCTISED > ENABLING > NEW_ROW. With no lead: header matching is skipped,
productised lines take their primary, enabling and delivery-service lines resolve to **UNALLOCATED**.
Every line stores `also_serves`. *Hours by productised offering* gains a *Delivery services* row under
the lead's table and an *Unallocated* row whenever it is non-zero; the column still sums to the scope
total. A **non-blocking prompt** to set the lead appears before *Proceed to full estimate* on an
estimate with none. Frozen revisions keep their resolutions; a new revision copies them.

**Membership everywhere.** The Offering rail, the filter, the cards, the trace, Results breakdowns,
exports and the connector list an item under **every** offering it has a DELIVERS link to, "builds"
and "enables" shown separately; the primary decides sort order and the default attribution only.
Coverage and IP views count an item against every offering it serves; hour totals use the resolved
attribution only.

**Future Scope Items.** At publication and promotion: registry check → service rules → routing →
precedent → capability → cold-start check → companion proposals, as the contract's `autolink.py`
does, mirrored SQL/Python with parity tests over the 387 items, the 35 cases and the 8 companion
probes. A new GSIM platform: an Administrator registers **one alias row** (Access → Platforms, or the
connector), which makes links valid for every offering whose stack has that platform; the first item
on it still goes to REVIEW until a routing rule and a new-item case exist for it.

**Catalogue derivation.** `mapping.v_scope_item_offering` stays as "the catalogue says" evidence on
the review screen plus the Data Quality disagreement view; Tab 12 is not fixed. The build logs for
the catalogue owner in BUILD_LOG: Cross-Channel Orchestration (P2C1.5.6) and Real-Time Decisioning
(P2C4.2.2) link only to Agentic Workforce; Marketing Automation Platform (P2C1.5.1) links to no
offering.

### 32.5 Screens and connector

Offering Mapping Review: the fourth state and service type; the *Pending rulings* card (R1–R4); the
*Auto-approved — confirm* queue with confirm/revert; the *Reference changes* worklist; the
*Companion proposals* worklist; "builds" and "enables" on every item; *Not estimable* (23) and *Newly
estimable*. Access gains *Platforms* (the registry and the alias rows). Workspace: the lead prompt,
UNALLOCATED and delivery-service labels, `also_serves` on the line. Results and the workbook: the
two new rows. Catalogue: the rail counts 257 and lists each item under every offering it builds.
Connector: `list_offering_rulings`, `apply_offering_ruling`, `confirm_auto_link`, `revert_auto_link`,
`register_platform_alias`, `offering_membership`; `scope_items_for_offering` gains `include_enabling`.

### 32.6 Acceptance criteria

| ID | Then | Test |
|---|---|---|
| AC-M01 | Fresh database: 387 decisions (257/70/35/25), 483 links (48 items deliver 2+ offerings, 86 link to 2+), 31 stack pairs, 352 FINAL / 35 PENDING under R1–R4, 23 not estimable, 8 service types, 11 service rules, 20 routing rules, 10 companion rules, 21 registry platforms (10 not in GSIM); the trigger accepts every row; `detect_service` 35/35 with 0 false positives; `route_offering` 257/257; R12a fires on no existing item | seed, routing, service-rule tests |
| AC-M02 | The package's own `pytest` and `pytest -m slow` (50 tests) pass against the committed source set | `qa/offering_map/contract_v52/` |
| AC-M03 | A database holding v2 runs 0019 + the loader → 40 rows replaced in place, 47 secondaries REJECTED, 33+2 added, 0 ledger rows; with one of the 40 APPROVED by a person → 1 PENDING ledger row and the decision stands | sync test |
| AC-M04 | Applying a ledger row writes, audits, re-resolves editable revisions and leaves frozen ones; declining records who and why | sync test |
| AC-M05 | Each ruling changes exactly its rows (R1 8, R2 11, R3 5, R4 11), sets them FINAL; R4 swaps the primary and keeps both links; R3 applies the classification outcome of §32.2; AC-M01 still holds | review tests |
| AC-M06 | Membership: SI-DC-050 under PCE and DMOD on the rail, the filter, the card, the export and the connector; SI-FSC-069 under DAO only with "enables"; never filtered by primary alone | rail, export, connector tests |
| AC-M07 | `also_serves` recorded on every line and the sum of resolved hours equals the total; the Unallocated row appears only without a lead and the Delivery services row sums the service lines; the lead prompt is non-blocking | resolver, calculation, Playwright |
| AC-M08 | Trigger refuses a link off the stack (Data Cloud → CCM), accepts Change Management anywhere; one alias row (Tableau → PLT-TBL) makes DLP/AGW/… links on Tableau valid and leaves PCE on nCino refused; the first Tableau item goes to REVIEW | rules, autolink tests |
| AC-M09 | Retiring routing rule R07 or service rule S03 is refused with the rule; retiring one with no reference item behind it succeeds | rules test |
| AC-M10 | Cold start: "Loan Product Catalog & Pricing Configuration" suggests DLP.C03 and goes to REVIEW "first scope item for …"; approving it removes DLP.C03 from `v_capability_not_estimable` and lists it as newly estimable | autolink, DQ tests |
| AC-M11 | Companion proposals: the onboarding triage agent proposes DAO.C07, the insurance System API proposes DMOD.D03, both inside the stack, both PROPOSED and never APPROVED by any code path; derived rules ≥ 50 % blind precision | autolink test |
| AC-M12 | Auto-approved rows sit in the confirm queue; confirm and revert are audited; REVIEW writes nothing | review tests |
| AC-M13 | Capability side byte-identical before and after the load except the 17 declared SI_IDs; `validation.sql` and `check_validation.py` unchanged and passing | sync test, `make db-gate` |
| AC-M14 | Playwright: the fourth state, the rulings card, membership on the rail, the lead prompt, the two Results rows | AC-044..046 |

### 32.7 Gates before anything loads on Development (reported with numbers; nothing in v5.2 changed by the build)

1. `make db-gate` on a fresh database with `validation.sql` unchanged.
2. The package's 50 tests, fast and slow, against the committed source set.
3. The repository suite, including the new tests above.
4. Service rules 35/35 with 0 false positives; routing 257/257; the registry view 31 pairs; the §32.1 counts reproduced exactly.
5. The byte-level capability gate with only the 17 declared exceptions.
6. The hold-out gates (AC-20..22) on the v5.2 reference.
7. The report lists any v5.2 row the build thinks is wrong, with the reason, and changes none of them.

### 32.8 Decisions (answered 2026-10-06)

| # | Decision |
|---|---|
| D-M1 | Load the 35 PENDING_RULING rows as they are; rule R1–R4 on the review screen |
| D-M2 | Lead offering optional; UNALLOCATED for lead-attributed lines without one; non-blocking prompt before freezing |
| D-M3 | Retired gap clusters kept inactive, never deleted; only active ones selectable for a new GAP decision |
| D-M4 | A later reference never overwrites an approved or person-touched decision; it proposes a ledger row |
| D-M5 | One list for delivery services: `service_type` is the authority; the capability side follows on exactly 17 rows |
| D-M6 | Delivery-service hours as their own row under the lead; an Unallocated row whenever non-zero |

## 33. The offering layer isolated in schema `offering`, and Data Modernization as 21 data-product offerings (MAP-2026-10-06-v5.5) — APPROVED 2026-10-06 ("approved and evaluate data integrity in comparision with the existing schema"), built as v1.29.0

v5.5 supersedes v5.2 (§32). Everything in §32 that v5.5 does not contradict stands; this section
records what changes, what it costs on the branch as built (v1.28.0), and the decisions that are
the product owner's. **Built as v1.29.0 with D-N1–D-N6 as recommended (option A); the gates and
deviations are in BUILD_LOG. Nothing is loaded on Development: the load waits for approval.** The
data-integrity evaluation against the existing schema is `docs/qa/2026-10-06_v55/data_integrity_evaluation.md`.

### 33.1 What v5.5 is, against what v1.28.0 built

The mapping data is the v5.4 data: all 387 decisions, 483 links at offering level, 35 pending
rows under R1–R4, 20 routing rules, 11 service rules, the registry (21/51/13 → 31 pairs) and
the 6 clusters are byte-identical to v5.2's files except where the model below changes a
column. Two things change, and both reach the branch's foundation rather than its surface.

| Topic | v1.28.0 on this branch | v5.5 | Consequence |
|---|---|---|---|
| Where the offering layer lives | `offref.gtm_*` (4 tables), `mapping.*` (10 tables, 6 views, 7 functions, 5 triggers), `estimate.estimate_offering`, `estimate.estimate_line_offering_resolution`, `dq.*` (4 views), `mapping.v_console_overview` recreated twice, enum labels added to `mapping.mapping_origin` (0015) | one schema, **`offering`**; reads `gsim.scope_item` and `gsim.platform` by FK; creates or replaces nothing in `mapping`, `capref`, `offref`, `gsim`, `estimate` | the branch's 0015, 0016 and 0019 are offering work in the wrong schemas; 0017's and 0018's offering touches too (§33.3) |
| The delivery-service list | one list (D-M5): 12 `SERVICE_ACTIVITY` proposals on request, R3 KEEP rejects 4 classification rows | **two lists**; `mapping.scope_item_classification` is never written; `offering.v_delivery_service_disagreement` reports 12 offering-only and 4 capability-only | remove the alignment endpoint, the `--propose-service-classifications` flag, the R3 classification outcome and their tests; add the read-only view and panel |
| Capabilities | 70 rows, 21 of them Data Modernization "data products" (`OFF-DMOD.D01`–`D21`, `capability_type = DATA_PRODUCT`) | **50**: 49 GTM capabilities of the seven offerings + `OFF-DMOD.C01` "Data Modernization"; the 21 data products become **data-product offerings** `OFF-DMOD-D01`–`D21` (`offering_level = DATA_PRODUCT_OFFERING`, `parent_offering_id = OFF-DMOD`, category, description) | every Data Modernization decision and DELIVERS link (45 decisions, 63 links) carries `sub_offering_id = OFF-DMOD-Dnn` and `capability_id = OFF-DMOD.C01`; offering, data product and capability are three fields everywhere |
| Offerings | 8 | **29 rows**: 8 productised + 21 data-product offerings under Data Modernization | the offering filter and Results drill from Data Modernization into its data products; membership of Data Modernization = union of its data products |
| Relationship integrity | composite FK (offering, capability); platform guard and stack triggers; shape CHECKs | **R1–R4 by composite FK** (a level column on every referencing table, generated `sub_offering_level`); ENABLES never primary; COALESCE unique index; **`v_relationship_violations`** must stay empty; `one_dmod_capability` partial unique index | keep as written; the application's writes must leave both integrity views empty, gated after every save |
| Not estimable | `mapping.v_capability_not_estimable` (23 capabilities) | `offering.v_not_estimable`: **10 capabilities + 13 data-product offerings** (the Data Modernization capability excluded, measured by data product) | the panel, the offering counts and the cold-start check follow the target (capability or data product) |
| Traceability | catalogue derivation as evidence | `offering.v_scope_item_offering_trace`: item → productised offering → data-product offering (Data Modernization only) → capability → `offering_catalogue_crosswalk` → catalogue offering | the review screen and exports print the chain; `mapping.v_scope_item_trace` untouched |
| Companion rules | `primary_capability` / `companion_capability` | `primary_target` / `companion_target` (a capability, or a data-product offering) | proposals carry offering, data product and capability |
| Linker | capability within the routed offering | target = capability (seven offerings) or data-product offering (Data Modernization, with `capability_id = OFF-DMOD.C01`); `AUTO_OFFERING_CONFIRM_CAPABILITY` means "confirm the data product" for Data Modernization | `Suggestion` gains `sub_offering_id`; the confirm queue's wording follows |
| Loader | a disagreeing reference row against a person's decision → PENDING ledger row | the 63 Data Modernization targets are a **re-key, not a change**: `OFF-DMOD.Dnn` → `sub_offering_id = OFF-DMOD-Dnn`, `capability_id = OFF-DMOD.C01`, in place, no ledger row | §33.6 |
| Package tests | 50 | 82 by the note (80 collected here: test_13 and test_14 need `pgserver`, `psycopg2` and `ESTIMATOR_REPO`); tools `pg_verify.py`, `relationship_probes.py`, `repo_isolation_check.py` | gate 2 widens; `pgserver` is installable here, so the real-PostgreSQL tests can run in CI too |

Verified on the package before writing this: 79 of 80 collected tests pass locally (test_14 skips
without `ESTIMATOR_REPO`); offerings 8 + 21, capabilities 50, links 483 (327 DELIVERS of which 63
Data Modernization with a data product, 156 ENABLES), 45 Data Modernization decisions each with a
data product, `not_estimable.csv` 10 + 13, the uploaded workbook is byte-identical to the one in the
package, and the ten data files that v5.2 also had (rules, registry, cases, clusters, scope items)
are byte-identical to v5.2's.

### 33.2 The isolation rule, and what it means for this branch

`origin/main` ends at migration 0014 — the product owner's isolation check was built on exactly
those migrations, which is why it saw 202 objects outside `offering` and nothing of 0015–0019.
Migrations 0015–0019 exist **only on this branch** (local and CI databases; never Development).
That is what makes a clean answer possible: the branch's offering migrations can be **replaced**,
not patched around.

**Recommended (A): the offering layer is re-founded in `offering`; the branch's offering migrations are rewritten.**

- `0015_offering_layer.sql` = the package's `schema.sql` **byte for byte** (so `tools/pg_verify.py`'s
  probes, `relationship_probes.py` and the package's `test_12`/`test_13` describe exactly what the
  database enforces), followed by nothing else.
- `0016_offering_governance.sql` = the additive extensions the application needs, **all in `offering`**
  and never relaxing a constraint in 0015: the review columns on `scope_item_mapping` and
  `scope_item_link` (`mapping_status`, `origin`, `proposed_by/at`, `reviewed_by/at`,
  `capability_confirmed`, `rule_id`, `rationale` on links; text + CHECK, **no** `mapping.*` enum),
  `is_active`/`source_version` on the rule tables, `retired_version` on `gap_cluster`,
  `registered_by/at` on `platform_alias`, `reference_change` (the sync ledger),
  `rules_reproduce_reference()` and the rule-change guard, `detect_service()`, `route_offering()`,
  `platform_in_stack()`, `propose_companions()`, the decision validator trigger (four statuses, the
  derived platform guard, routing agreement with override), **`trg_sync_primary_link`** (§33.3),
  `estimate_deal_offering` and `estimate_line_resolution` (§33.3), `v_overview`, `v_dq_*`,
  `v_scope_item_offering_decision`, `v_membership_builds_enables`, `filter_by_offering(text, boolean)`.
- `0017_custom_scope_scout.sql` rewritten to recreate `mapping.v_console_overview` **without** the
  offering columns (the 0011 columns plus the scout counts; the offering counts live in
  `offering.v_overview`), and to carry the `SCOUT` enum label it needs (0015's `REFERENCE` and
  `AUTOLINK` labels are no longer added to `mapping.mapping_origin`).
- `0018_scope_item_edit.sql` rewritten so `dq.v_offering_link_contradicts_catalogue` moves to
  `offering.v_dq_contradicts_catalogue` and the edit record's offering snapshot is read by the API
  from `offering`, not by a `dq`/`govern` object.
- `0019_offering_map_v52.sql` **deleted**.
- `roles.sql` grants on schema `offering` (new statements; ACLs are not objects the gate compares).

Cost: the one-table-for-links shape (§33.3) and the schema move touch about 40 files (every module,
test, budget line and screen that names an offering object). It is a mechanical rename with one
real design change (the primary link row), and the package's own tools then run **unchanged**
against the Estimator database.

**Alternative (B): keep the v1.28.0 tables, add the composite FKs and views, move nothing.** Lower
cost, but it violates the stated rule (objects stay in `mapping`/`offref`/`estimate`), the
product owner's tools cannot run as written, and "keep these constraints as written" is not met.
Not recommended; listed so the choice is visible.

**Assumption to confirm (D-N1):** no environment other than local and CI has applied 0015–0019.
If Development or any other database has, (A) becomes a `0020` that moves and renames instead of a
rewrite, and the ledger history is kept.

### 33.3 Where the application's needs land inside `offering`

- **One link table.** v5.5's `scope_item_link` holds the primary link as a row (`is_primary`,
  `one_primary_per_item`), and `v_relationship_violations` requires that every productised
  decision has exactly one primary DELIVERS row that **matches** it. v1.28.0 kept the primary in
  the decision row and only secondaries in a table. Under (A) the decision row stays the thing a
  person approves (`scope_item_mapping` + governance columns) and **`trg_sync_primary_link`**
  writes the primary row through on every productised insert/update (and retires it, REJECTED,
  when the status leaves PRODUCTISED), so the violations view is empty by construction and the
  API checks both integrity views after every write (`INTEGRITY_VIOLATION` 409 if not).
  Secondary links = `is_primary = false` rows with their own `mapping_status`.
- **Estimates.** `estimate.estimate_offering` → `offering.estimate_deal_offering (estimate_id FK
  estimate.estimate ON DELETE CASCADE, offering_id R1, is_lead)`;
  `estimate.estimate_line_offering_resolution` → `offering.estimate_line_resolution (line_id FK
  estimate.estimate_line ON DELETE CASCADE, method, offering_id, offering_name,
  sub_offering_id, data_product_offering_name, capability_id, capability_name, gap_cluster_id,
  service_type, also_serves, bucket, override_reason, resolved_at)` with the R1/R2/R3 composite
  FKs and the frozen names. `estimate.estimate_line_offering_attribution` (schema of record, the
  catalogue derivation frozen on the line) is untouched.
- **The console and Data Quality.** `offering.v_overview` carries the offering counts; the console
  API returns the two views merged. `offering.v_dq_items_without_decision`,
  `v_dq_contradicts_catalogue`, `v_dq_on_inactive_gap`, `v_dq_off_stack` are listed on the Data
  Quality screen beside the `dq.*` views (the API lists views by schema-qualified name).
- **The platform guard.** No guard table: `offering.platform_allowed(platform, offering)` derives it
  from the active routing rules × GSIM platforms, as the v1.28.0 loader did (18 pairs). The
  package's `validate.py` ALLOWED map is Python only and lacks (Financial Services Cloud, SPOG)
  for R12a — still reported, still not changed (D-N3).
- **Status and origin** are text columns with CHECKs inside `offering` (PROPOSED, IN_REVIEW,
  APPROVED, REJECTED, STALE, RETIRED; REFERENCE, AUTOLINK, USER, SYNC). `mapping.mapping_origin`
  is left as the schema of record has it, plus 0017's `SCOUT`.
- **Audit** stays in `audit.audit_event` (a ledger write at runtime, not a load-time object change).

### 33.4 The model on the screens, the filters, Results, exports and the connector

Three fields, never collapsed: **Productised offering**, **Data-product offering** (Data
Modernization only), **Capability**. Labels: "Productised · Data Modernization › Data Platform
Foundation and Setup · Data Modernization" for a Data Modernization item; "Productised · Financial
Services Customer Platform · Unified Client & Household Management" for the rest. A data product
never appears in a capability field and a capability never in an offering field; nothing joins on
names ("Campaign Performance Analytics" is PCE.C05 and DMOD-D08).

- **Offering rail / filter:** Data Modernization lists its 21 data products beneath it; picking one
  filters to the items whose DELIVERS link names it; the Data Modernization count equals the union.
- **Review screen:** the decision shows the three fields; the detail prints the trace chain
  (`v_scope_item_offering_trace`); the SME form picks the data product for Data Modernization and
  the capability for the others; the confirm queue says "confirm the data product" for Data
  Modernization rows; *Not estimable* lists capabilities and data products with their type; the
  *One list for delivery services* panel is replaced by **Delivery-service disagreement**
  (read-only: 12 offering-only, 4 capability-only).
- **Workspace and Results:** the line label carries the data product; *Hours by productised
  offering* drills the Data Modernization row into its data products (sub-rows that sum to the
  row); the override picker offers data products under Data Modernization (the resolver maps an
  override naming a data product to OFF-DMOD · OFF-DMOD.C01 · that product).
- **Exports:** *Productised offering*, *Data-product offering*, *Capability* and *Catalogue offering*
  columns on the Full Estimate sheet; the Summary's data-product sub-rows.
- **Connector:** `scope_item_offerings`/`offering_membership` carry the three fields and the trace;
  `scope_items_for_offering` accepts a data-product id; new `list_data_product_offerings`,
  `offering_trace`, `delivery_service_disagreement`; `apply_offering_ruling` loses the
  classification outcome; no tool writes `mapping.scope_item_classification`.

### 33.5 Rulings, autolink, resolver, membership

- **R3** changes offering-layer rows only (KEEP → FINAL; RECLASSIFY → DELIVERY_SERVICE with the
  service rules' type). No classification row is written or rejected.
- **R4 SWAP** keeps the platform-guard behaviour of v1.28.0 (the five Data Cloud rows swap, the six
  Agentforce/MuleSoft rows are kept and say so); on swap the data product travels with the Data
  Modernization link (`sub_offering_id` on whichever row is Data Modernization).
- **Autolink:** targets = 49 capabilities + 21 data products (the package's `load_targets()`);
  precedent counts per target; cold start per target ("first scope item for OFF-DMOD-D15"); the
  suggestion carries `sub_offering_id`; companions carry offering, data product and capability.
- **Resolver:** `sub_offering_id` on every PRODUCTISED resolution of a Data Modernization link; the
  bucket and `also_serves` unchanged; the override accepts a capability id or a data-product id.
- **Membership:** `items_for_offering('OFF-DMOD')` = union of `items_for_data_product_offering(D01..D21)`;
  `trace(si_id)` as the package's `membership.trace()`.

### 33.6 The loader and the sync

- Loads 29 offerings (productised first), 50 capabilities, the two crosswalks (the draft one as
  reference, never read by a decision), the registry, the rules, 387 decisions and 483 links into
  `offering`; writes **nothing** outside it (the isolation gate proves it).
- Sync rules of §32.4 stand, with one addition: a person-changed Data Modernization row whose only
  difference from the reference is the target key (`OFF-DMOD.Dnn` → `OFF-DMOD-Dnn` + `C01`) is
  **re-keyed in place**, audited `OFFERING_LINK_REKEYED`, and raises no ledger row. The same
  re-key applies to secondary links and — only if a database ever holds them — to frozen line
  resolutions naming `OFF-DMOD.Dnn`, recorded as a rename of the same meaning, not a change of
  resolution (D-N4). Today no database holds any (Development is at 0014).
- Gates in the loader: both integrity views empty; registry view = 31; rules 257/257 and 35/35
  with 0 false positives; `v_mapping_link_mismatch` empty.

### 33.7 Acceptance criteria (added to §32.6; AC-M13 replaced)

| ID | Then | Test |
|---|---|---|
| AC-N01 | A fresh database: every offering-layer object is in schema `offering`; nothing exists in `mapping`, `offref`, `estimate` or `dq` for the offering layer; 29 offerings (8 + 21), 50 capabilities, 387 decisions, 483 links, 45 Data Modernization decisions with a data product, 63 such links, both integrity views empty, `v_not_estimable` 10 + 13 | seed test |
| AC-N02 | The isolation gate: migrations 0001–0014 + 0017 + 0018 + seed, snapshot outside `offering`; then 0015 + 0016 + loader; snapshot again → **0 changed, 0 added, 0 removed**, no exception list (`qa/offering_map/isolation_gate.py`, the product owner's tool's method against the branch's own migrations) | gate |
| AC-N03 | Every probe in `tools/relationship_probes.py` (19 row-level + 3 cross-table + the trigger probe) is rejected on the built database, and the composite FKs reject the two FK-only probes with the trigger disabled (`qa/offering_map/relationship_gate.py` = `pg_verify.py`'s method on our cluster) | gate |
| AC-N04 | `offering.v_scope_item_offering_trace` returns SI-DC-027 → Data Modernization › Data Platform Foundation and Setup, capability Data Modernization, catalogue OFF-DATA-MOD; SI-DC-050 traces to (DMOD, D06, C01) then (PCE, —, PCE.C01); SI-FSC-069 to (FSCP, —, FSCP.C01) | trace test |
| AC-N05 | Data Modernization's membership equals the union of its 21 data products' memberships (24 items under D20); the rail, the filter and the connector agree | rail, connector tests |
| AC-N06 | The review screen, the trace panel, the Workspace line, Results and the workbook show offering, data product and capability as three fields; no data product in a capability field | API, Playwright |
| AC-N07 | The linker returns (OFF-DMOD, OFF-DMOD-D15, OFF-DMOD.C01) for the credit-risk model item and REVIEW ("first scope item for OFF-DMOD-D15"); `AUTO_OFFERING_CONFIRM_CAPABILITY` on a Data Modernization item queues the data product; companions carry three fields and land PROPOSED | autolink tests |
| AC-N08 | Every API write that touches a decision or link leaves `v_relationship_violations` and `v_mapping_link_mismatch` empty, or is refused with `INTEGRITY_VIOLATION` and nothing written | review tests |
| AC-N09 | `mapping.scope_item_classification` is byte-identical before and after the load, every ruling and every offering-review action; `v_delivery_service_disagreement` reports 12 offering-only and 4 capability-only on the fresh database | governance tests |
| AC-N10 | A person-changed Data Modernization row is re-keyed in place with no ledger row; a genuinely different reference row still raises one | sync test |
| AC-N11 | The package's tests pass against the committed source set, including test_13 (pgserver) and test_14 (`ESTIMATOR_REPO` = this repository) | `qa/offering_map/contract_gate.py` |

### 33.8 Gates before anything loads on Development

§32.7's seven, re-based, plus: the package's tests with `pgserver` installed and `ESTIMATOR_REPO`
set (82 by the note; 80 collected here); `qa/offering_map/relationship_gate.py` rejects every
probe and both integrity views are empty; the trace for SI-DC-027; the isolation gate at
**0 / 0 / 0 with no exception list**; the catalogue side (`validation.sql`, `check_validation.py`,
every `mapping.*` and `capref.*` object) identical; the hold-out gates on the v5.4 data.

### 33.9 Package rows and lines worth a look (reported, none changed)

- `ACCEPTANCE_CRITERIA.md` AC-08 still says routing reproduces **261 of 261**; AC-39 and the data
  say 257/257. AC-50 names `v_scope_item_trace`; the schema's view is
  `v_scope_item_offering_trace` (and `mapping.v_scope_item_trace` is the catalogue's). The
  AC-20–22 "measured" column is dated 2026-10-05. The note says 82 tests; 80 collect here.
- `routing_rule.offering_id REFERENCES offering` is a plain FK: R1 is not enforced on routing rules
  (a data-product id would be accepted). `companion_rule.companion_target` and `primary_target` are
  unchecked text. Both are loaded from the contract, so the loader validates them; the DDL does not.
- R12a vs `validate.py` ALLOWED (§32) is unchanged by v5.5.
- R4 SWAP on Agentforce and MuleSoft rows (§32) is unchanged by v5.5.

### 33.10 Decisions for the product owner

| # | Decision | Recommendation |
|---|---|---|
| D-N1 | Have any environments beyond local and CI applied migrations 0015–0019? | Expected no (Development is at 0014). If no: rewrite 0015–0019 on the branch (option A). If yes: a 0020 that moves and renames. |
| D-N2 | Adopt v5.5's table shapes verbatim as the foundation (one link table with the primary row, kept in step by trigger), with the governance columns added in 0016? | Yes (A). It is the only way the product owner's tools and the "as written" constraints hold against this database. |
| D-N3 | The platform guard: derived from the active routing rules (today, 18 pairs incl. FSC → SPOG), or `validate.py`'s ALLOWED map loaded as a table (no FSC → SPOG; R12a can then never produce a valid row)? | Derived from the rules, as before; ALLOWED stays reported. |
| D-N4 | Frozen line resolutions naming `OFF-DMOD.Dnn`, should any database hold them: re-key in place as a rename of the same meaning (audited), or leave and let the FK block the capability delete? | Re-key in place. None exist today. |
| D-N5 | User-facing names: `data_product_offering_id` / `data_product_offering_name` in API payloads and screens, with `sub_offering_id` the database column (as the package names it)? | Yes. |
| D-N6 | The console overview: two views (`mapping.v_console_overview` without offering counts + `offering.v_overview`) merged by the API? | Yes; it is what isolation requires. |

## 34. Deviations: one register, five categories, one named object each (2026-10-06, v1.29.0)

Every place the repository differs from an approved plan section or from the
mapping-contract package is a row in `docs/qa/DEVIATIONS.md`, under one of five
categories (contract vs governance; package tooling vs this environment;
refusal order and wording; presentation of the model; repository tooling for
a gate). Each category has a standing rule and each row names the one database
object, helper, test or gate that enforces it; the package's own views stay
verbatim and are reported as written, with the repository's reconciling object
beside them (`offering.v_integrity_violations`, `offering.scope_item_link_history`,
`integrity.actor`). Package-caused deviations are also feedback items for the
next package version. BUILD_LOG cites identifiers (`D-29.2`) rather than
restating rules. The rule itself is in `CLAUDE.md`.

## 35. The traceability audit: both rails, every published Scope Item, and the gap register (2026-10-06, before v1.29.0 is released)

Asked for before the pull request ("conduct a full QA audit and review … ensure
that a user can trace what was built to a productised offering as well as the
capability catalog … identify offering gaps … the link is accurate and
defendable"). Read only against the seeded database, as found and with every
seeded bridge and decision approved the way `infra/scripts/approve_seeded_bridges.sh`
approves them (simulated inside a rolled-back transaction, because a fresh seed
has nothing approved and both rails read APPROVED rows only).

### 35.1 What the audit found

- **Both rails are internally sound.** No dangling L1/L2/L3 or Platform-name
  reference; every crosswalk row resolves to a catalogue offering of the
  current release; every Data Modernization decision names a data product;
  no decision or link on an unpublished item and no link without a decision;
  `v_integrity_violations` and `v_mapping_link_mismatch` empty in both states;
  every approved productised decision has a primary trace row carrying the
  offering, the capability and the catalogue twin; in the approved state every
  published item reaches a sub-capability (360) or carries an approved
  classification (27 SERVICE_ACTIVITY), none neither. Estimate lines freeze
  their offering attribution from the contract rail only (`offering.v_rail`),
  so a line never carries two offerings.
- **The two rails disagree, visibly.** The catalogue's own derivation
  (`mapping.v_scope_item_offering`, an L2-overlap view) does not reach the
  decided offering's catalogue twin for about two fifths of the productised
  decisions (110 DIFFERS + 27 CATALOGUE_SILENT of 257 in the approved state;
  110 + 4 when item narrowing stays PROPOSED). Its `is_primary` is an
  alphabetical tie-break among equally overlapping offerings for 152 items, so
  it favours OFF-AGENTIC-WORKFORCE and OFF-API-INTEG by name order and is not
  evidence of anything on its own. The derivation is evidence; the reviewed
  decision is the link. Nothing in the application presented the derivation's
  pick as the offering, but nothing told a person per item whether the catalogue
  agreed either.
- **The catalogue carries thirteen productised offerings; the contract eight.**
  OFF-API-INTEG, OFF-FRAUD-COMP, OFF-LOYALTY, OFF-MMS and OFF-PMI have no
  contract offering, so no item can be decided to them while the matrix reaches
  116 / 80 / 46 / 45 / 153 items for them. Gap cluster GC-INT is, by exact
  name, OFF-API-INTEG: a gap for an offering the catalogue already lists.
- **"Gap" had one meaning where three were needed.** Of the 25 GAP items in
  the approved state, 6 are outside every catalogue offering's matrix (new
  intellectual property, defendable), 8 are inside a catalogue offering the
  contract does not carry (an offering to contract, not new IP), and 11 are
  contested by a contracted offering's matrix (a person should look). A
  Platform-declared reach (the offering merely uses the item's Platform) is not
  a contest and is kept apart.
- **No cross-estimate view of what the team builds that no offering covers.**
  The Results screen gives NOT_PRODUCTISED per revision; nothing aggregated it
  by gap cluster across estimates with hours.

### 35.2 What was refined (additive, schema `offering`, migration 0016 — unreleased)

| Object | What it is |
|---|---|
| `offering.v_rail_agreement` | one row per published item: the decision (offering · data product · capability · gap cluster · service type), its catalogue twin, what the catalogue's sub-capability matrix reaches (contracted / uncontracted apart), the Platform-declared reach apart, the derivation's first pick and whether it is a tie-break, the capability-rail reach (sub-capabilities, L3 platforms, classification), and a **verdict**: AGREES, DIFFERS, CATALOGUE_SILENT; GAP_OUTSIDE_CATALOGUE, GAP_IN_UNCONTRACTED_OFFERING, GAP_CONTESTED; NOT_APPLICABLE (enabling, delivery service); NO_DECISION |
| `offering.v_gap_register` | every gap cluster: items and their verdict split, what the catalogue reaches, estimates / lines / hours resolved NOT_PRODUCTISED to it in revisions not superseded (hours as the revision screen prints them), and a name-equality hint when the candidate offering is a catalogue offering or alias (a hint for a person, never a join the data relies on) |
| `offering.v_catalogue_offering_coverage` | the catalogue's thirteen offerings against the contract: crosswalked or not, items the matrix reaches, the derivation's first pick, items decided, and where an uncontracted offering's first-pick items were decided instead |
| `offering.v_dq_contradicts_catalogue` | re-based: the agreement view's DIFFERS and CATALOGUE_SILENT rows for approved decisions — one rule, one place |
| `offering.v_overview` | `offering_rails_differ` (equals the dq view's count), `offering_gap_items`, `offering_gap_estimate_lines`, `offering_catalogue_offerings_uncontracted` |

API: `GET /offering-review/traceability` (counts by verdict; `?verdict=` lists
items), `GET /offering-review/gaps` (register + coverage + totals),
`rail_agreement` on `GET /scope-items/{si_id}/offerings`; connector tools
`offering_traceability`, `offering_gaps`; console attention when live estimate
lines resolve to a gap; Overview tile. Screens: the trace panel prints the
item's verdict and what the matrix reaches beside the catalogue evidence; the
*Gaps and traceability* panel on Offering Mapping Review carries the register,
the verdict table and the coverage. Gate: `qa/offering_map/traceability_audit.py`
(ten hard gates, both states; report `docs/qa/2026-10-06_v55/traceability_audit.md`),
in `make offering-gates`. Tests: `test_offering_traceability.py`; e2e AC-044.
Register: `docs/qa/DEVIATIONS.md` D-29.9, F-9, F-10.

### 35.3 What was deliberately not done

- The catalogue's derivation is not changed (`mapping.v_scope_item_offering_derived`
  is schema-of-record DDL) and is never written from the offering layer.
- No decision was moved. The 110 DIFFERS and 11 GAP_CONTESTED items are the
  reviewer's to look at, item by item, with the evidence now on the trace; the
  audit does not decide them.
- The five uncontracted catalogue offerings are not added to the contract
  (F-10): that is the package owner's call; the repository reports the coverage.

## 36. One kind across the rails: a delivery service has zero capabilities and zero offerings (2026-10-06, after the v1.29.0 release)

The product owner, on Development: "a scope item with no productised offering
listed under a productised offering"; "delivery services with zero offerings,
the same way the capability side has delivery services with zero
capabilities; they are classified separately on their own"; "all three
schemas in sync; productised offerings not affected by the capability
catalogue mapping and vice versa".

### 36.1 What the connector showed

- Every offering's list is exactly its approved DELIVERS links (primary and
  also-builds): 310 memberships over 257 productised decisions, none for an
  item that is not productised. The filter was right.
- The *card* was not. `linkage_status` printed the capability side's
  SERVICE_ACTIVITY as "DELIVERY / SERVICE" regardless of the offering side, so
  the four items the reference keeps productised by ruling R3-GTM-SOLD-SERVICE
  KEEP (Discovery & Ideation Workshops, Executive Readout, Readiness &
  Prerequisites under Agentic Workforce; Platform Governance / CoE
  Recommendations under Platform Optimization) showed as delivery services
  while listed under an offering. That is the contradiction the owner saw.
- The other way round, 12 items the service rules make delivery services
  (testing, migration, hand-off, advisory, discovery) still carried
  capabilities on the catalogue side. 16 disagreements in all; the console's
  attention list did not name them.

### 36.2 The rule

A delivery service is one kind of Scope Item, not a mapping: it leaves no
built component, so it has **zero capabilities and zero offerings on both
rails**. Each rail records the kind on its own screen (Scope Item Maintenance
→ Capability Mapping Review for `SERVICE_ACTIVITY`; Offering Mapping Review for
`DELIVERY_SERVICE`) and is never written from the other — the rails stay
independent in *what* they map, and consistent in *what kind of item* they
map. A disagreement is a data-quality finding a person resolves on each side's
own screen: `offering.v_delivery_service_disagreement` lists it, the console
names it, and the catalogue card says DELIVERY_SERVICE only when both rails
agree (SERVICE_ACTIVITY with the offering rail disagreeing, or a delivery
service the capability rail still binds, is printed as that disagreement).

### 36.3 What was done

- **Data (Development, through the connector, audited under the owner's
  account):** the 12 offering-side delivery services classified
  SERVICE_ACTIVITY on the capability side and approved — SI-FSC-021,
  SI-MC-014, SI-MC-016, SI-MC-023, SI-MS-022, SI-MS-029, SI-MS-032, SI-MS-033,
  SI-MS-034, SI-PERS-005, SI-PERS-021, SI-PERS-028. Each now has zero
  capabilities and zero offerings. The four R3 KEEP items are the owner's
  call (36.4) and were not changed.
- **Code:** the card's `linkage_status` requires both rails for
  DELIVERY_SERVICE and a new `delivery_service_agreement` (BOTH /
  CAPABILITY_ONLY / OFFERING_ONLY) names the side that disagrees; the console
  attention row for disagreements; connector tool `replace_offering_decision`
  (the reviewer's own decision, `PUT /offering-review/items/{si_id}`) so both
  sides can be decided from the connector; tests
  (`test_delivery_service_kind.py`, the connector walk, the pinned card
  tests, e2e AC on the delivery-service rail). DEVIATIONS D-29.10, F-11.

### 36.4 The owner's decision: the four R3 KEEP items

Ruling R3-GTM-SOLD-SERVICE was decided KEEP on Development, so SI-AGF-010,
SI-AGF-011, SI-AGF-014 and SI-CHM-003 stay productised although the capability
catalogue calls them service activities. Under the rule in 36.2 they must be
one or the other on both rails:

| Option | Offering side | Capability side | Consequence |
|---|---|---|---|
| A — delivery services | replace each decision with DELIVERY_SERVICE (DISCOVERY_DESIGN / ADVISORY / CHANGE_MANAGEMENT) | unchanged (SERVICE_ACTIVITY) | OFF-AGW.C01 "AI Strategy & Use Case Discovery" has no item left and becomes not estimable (joins the 23); OFF-SPOG.C06 and C07 lose an item each |
| B — productised | unchanged | clear SERVICE_ACTIVITY and bind the items' Group to the catalogue (they have no L4 features today) | the GTM doc's "AI Strategy & Use Case Discovery" stays sellable through these items; the capability side needs a bridge the catalogue does not yet give |

The repository implements neither on its own; both are one connector call per
item (`replace_offering_decision` or `set_scope_item_classification`).

## 37. The offering mapping is the mapping of record: Scope Item → offering capability → productised offering (2026-10-07, v1.30.0)

The product owner, 2026-10-07: "Align the capability with the established
offering mapping. They are the most accurate, so the capability mapping was
supposed to be changed to align. Capability catalog used the old naming
convention. What I need you to establish is a clear accurate link that traces
what is being built and the offerings sold. The customer needs in the
capability catalogue will be adjusted later." And before it: consistency
between presale and delivery is a property of correct mappings in the
database, not a check at quote time; what is delivered but not offered is a
gap and an IP signal, never a discrepancy in the quote.

### 37.1 The rule

- **The offering mapping (schema `offering`, reference MAP-2026-10-06-v5.5 as
  reviewed) is the mapping of record for what is being built and under which
  productised offering it is sold.** The traceability the estimator carries is
  Scope Item → offering capability (or data-product offering) → productised
  offering, frozen on every estimate line. Delivery speaks in Scope Items;
  presale speaks in offerings; the link between them is this mapping.
- **The capability catalogue is aligned to it, not the other way round.** Where
  the catalogue's own derivation (`mapping.v_scope_item_offering`) reaches a
  different catalogue offering than the one of record, that is the catalogue's
  bridge to adjust later (`CATALOGUE_TO_ALIGN`); where it reaches none,
  `CATALOGUE_UNMAPPED`. Neither is doubt about the offering decision and neither
  is shown beside it as a competing claim. The catalogue is read, never written.
- **A gap is a gap.** An item no productised offering covers is `GAP`: an IP
  signal in the gap register and an "Offering gap (IP signal)" row on the
  estimate, never "not resolved" and never qualified by what the catalogue
  reaches. The three gap sub-verdicts of §35 are retired.
- **A delivery service is one kind on both rails** (§36) and follows the
  offering mapping: an item the offering mapping keeps productised is not a
  service activity on the capability side.

### 37.2 What was done

- **Data, on Development, through the connector:** the four R3 KEEP items
  (SI-AGF-010, SI-AGF-011, SI-AGF-014, SI-CHM-003) had their SERVICE_ACTIVITY
  classification cleared so the capability side follows the offering mapping
  (three inherit their Group's capabilities again; Platform Governance / CoE
  Recommendations has no catalogue capability until the catalogue is adjusted).
  Delivery-service disagreements on Development: 4 → 0.
- **Migration 0019** (schema `offering`, additive; 0016 is deployed and in the
  ledger so its views are replaced, not edited): `v_rail_agreement` with the
  verdicts ALIGNED / CATALOGUE_TO_ALIGN / CATALOGUE_UNMAPPED / GAP /
  NOT_APPLICABLE / NO_DECISION; `v_dq_catalogue_to_align` (the catalogue
  steward's worklist) replacing `v_dq_contradicts_catalogue`; `v_gap_register`
  without the sub-verdict split; `v_overview` with `offering_catalogue_to_align`
  replacing `offering_rails_differ`.
- **API and screens:** the trace panel and `GET /scope-items/{si_id}/offerings`
  print the offering of record and, under the catalogue side, one line on the
  catalogue's alignment (`catalogue_alignment`); the "catalogue evidence" list
  of competing offerings is gone. `GET /offering-review/traceability` counts
  the new verdicts; `GET /offering-review/gaps` is the IP register. The
  Results table and the export name the gap row "Offering gap (IP signal)".
  The Data Quality screen lists `v_dq_catalogue_to_align` for the catalogue
  steward. The console's tile says "catalogue bridges to align".
- **Gates:** `traceability_audit.py` asserts the new verdict partition and that
  the overview's count equals the worklist; the isolation gate applies 0019 and
  asserts nothing outside schema `offering` changed; tests and e2e pins moved
  to the new vocabulary. DEVIATIONS D-29.11 (D-29.9 superseded).

### 37.3 Not done here, by design

- The catalogue's bridges are not moved. `v_dq_catalogue_to_align` is the
  worklist for that later adjustment of the capability catalogue; a bulk
  re-bridge is a plan of its own.
- `mapping.v_scope_item_offering` and `mapping.v_scope_item_trace` (schema of
  record) are untouched; the application stops presenting their offering
  columns as a claim.

## 38. The catalogue aligned to the productised offerings, evaluated per Scope Item (2026-10-07, v1.31.0)

The product owner, 2026-10-07: "Could you please align the catalog to the
productised offerings and evaluate the accuracy of the alignment. The eval
should be measured based on the defined scope item. With this scope item id,
which offerings does it offer and which subcapabilities does it address."

### 38.1 What "align" can mean in this schema, and what was chosen

The catalogue's own derivation (`mapping.v_scope_item_offering`) reaches an
offering for an item in two ways: through the sub-capabilities the item
addresses (the reviewed Platform and Group bridges → L4 → L2) matched against
the offering's catalogue matrix (`offref.offering_l2_link`, reference data from
the catalogue release), or through an APPROVED commercial exception
(`mapping.scope_item_offering_exception`, INCLUDE / EXCLUDE) — which the backend
schema names as "the only way commercial membership can deviate from the
catalogue derivation: an owner may include or exclude an offering for an item,
always with a rationale".

- **Aligning the offering reach** therefore writes that exception: one APPROVED
  INCLUDE per approved DELIVERS link whose catalogue twin the matrix does not
  reach, under the reviewer's name, with the offering of record as the
  rationale; `set_primary` records whether the link is the item's primary. The
  aligner retires (REJECTED) the inclusions it wrote earlier for links that are
  no longer of record. It is idempotent. After it the catalogue reaches every
  offering of record for every productised item and `v_dq_catalogue_to_align`
  is empty — the §37 rule, made true in the data.
- **The sub-capability accuracy is measured, never changed.** Whether the
  sub-capabilities an item addresses are ones its offering's matrix lists is
  the accuracy of the alignment: SUPPORTED (all), PARTIAL (some), UNSUPPORTED
  (none), NO_SUB_CAPABILITY (the item addresses none). Changing it would mean
  moving bridges (the catalogue's description of client needs, which the owner
  said is adjusted later) or editing the matrix (catalogue release data, never
  edited here). It is the catalogue steward's worklist, by item and by
  sub-capability.

### 38.2 What was done

- **Migration 0020** (schema `offering`, views only; the isolation gate counts
  it): `v_scope_item_alignment` (one row per published item: offerings of
  record primary first, catalogue twins, sub-capabilities addressed with names,
  what the matrix and the exceptions reach, twins reached by matrix / by
  exception / unreached, sub-capabilities in and outside the twins' matrix,
  `offering_reach` MATRIX / EXCEPTION / NONE, `accuracy`), `v_alignment_summary`
  (per productised offering: items, the four accuracy counts, `accuracy_pct`,
  the three reach counts, the sub-capabilities the matrix does not list),
  `v_dq_alignment_unsupported` (the steward's worklist).
- **`backend/app/offering_link/alignment.py`**: `plan` and `align` — the one
  write path, used by the endpoint and by the report script.
- **API**: `GET /offering-review/alignment` (summary, totals, what the
  alignment would write, items paged and filterable by `si_id`, `offering`,
  `accuracy`, `reach`); `POST /offering-review/alignment` (`dry_run`, `note`;
  Administrator; one audit event ALIGN_CATALOGUE_TO_OFFERINGS with the counts
  and the items). `GET /scope-items/{si_id}/offerings` → `catalogue_alignment`
  now carries `offerings_of_record`, `sub_cap_ids` / `sub_cap_names`,
  `sub_caps_outside_matrix`, `offering_reach`, `accuracy`. Connector tools
  `catalogue_alignment` (read) and `align_catalogue_to_offerings` (writes;
  the tool text says to show the dry run first).
- **Screens**: the Offering Mapping Review *Gaps and traceability* panel opens
  with the alignment card (per-offering table, the accuracy %, the button
  "Align the catalogue to the offerings"); the trace panel prints the accuracy
  and the sub-capabilities the item addresses under the offering of record;
  Data Quality lists `v_dq_alignment_unsupported`.
- **Evaluation**: `qa/offering_map/alignment_report.py` (in `make
  offering-gates`) simulates the approved state and the alignment in a
  rolled-back transaction, asserts A1–A4 (every offering of record reached;
  idempotent; accuracy unchanged by the alignment; integrity clean) and writes
  `docs/qa/2026-10-07_alignment/catalogue_alignment.md`: totals, per
  offering, the catalogue adjustment by sub-capability, and every published
  Scope Item with what it offers and what it addresses.

### 38.3 What the evaluation says (fresh database, simulated approved state)

| Figure | Before | After the alignment |
|---|---|---|
| items of record (approved productised decisions) | 257 | 257 |
| reached by the matrix / by inclusion / not reached | 109 / 0 / 148 | 109 / 148 / 0 |
| accuracy SUPPORTED / PARTIAL / UNSUPPORTED / NO_SUB_CAPABILITY | 83 / 47 / 123 / 4 | unchanged |
| accuracy (% of items of record SUPPORTED) | 32.3 | 32.3 |

By offering: Contact Center 92.9 %, Digital Lending 85.7 %, Agentic Workforce
80.0 %, Data Modernization 50.0 %, Digital Account Opening 40.5 %, Personalized
Customer Engagement 19.4 %, FSC Platform 15.8 %, Platform Optimization 0 %. The
largest single adjustment: `P2C3.4.1 Customer Context Visibility (360)`, which
33 items of four offerings address and no twin's matrix lists.

### 38.4 Not done here, by design

- No bridge, no classification and no matrix row is changed. The accuracy
  tables are the catalogue steward's worklist.
- The alignment is written on Development by the owner through the connector
  (`align_catalogue_to_offerings`, dry run first) once v1.31.0 is released;
  the repository never writes reviewed rows to Development by itself.
- EXCLUDE exceptions (removing an offering the matrix reaches but the item is
  not decided to) are not written: the matrix's other reaches are the
  catalogue's own evidence and stay readable.

## 39. The custom-scope scout runs when it is asked to (2026-10-07, v1.31.1)

The product owner, 2026-10-07: the scope scout does not run. If it runs by
itself in the background it should not have a trigger on the console; if it has
to be triggered, the trigger must work and the function must scout through the
estimates.

### 39.1 What was found

- **It is meant to do both.** The scout runs every weeknight as the last step
  of `insight-nightly` (`run_insight_stats`, under the nightly's lock) and on
  demand from the Jobs screen. Both are kept: the schedule is what makes the
  library grow without anyone remembering to press anything; the button is
  what lets an Administrator see the clusters right after estimates were built.
- **The button failed in the cloud.** `_run_scout_now` ran the scout in process
  on `_sync_connection()`, which does `SET ROLE estimator_sync`. The API's
  database user is a member of `estimator_app` only (the gate grants
  `estimator_sync` to the jobs user, TRD-SEC-004), so the console answered 500
  on Development from v1.26.0 on. It is the same defect the catalogue sync had
  and documented (`sync.py` header) when it moved to a Cloud Run job; the scout
  was built later on the in-process path and the tests, which connect as a
  superuser, passed.
- **The card lied by omission.** The nightly's step writes no `job_run` row of
  its own — the scout's result sits in the nightly's `summary` — so the scout's
  card said NEVER_RUN on an environment where it may have run every night.
  (On Development the nightly's last run predates the scout's release, so
  there the card was true; it would have been false the first night after.)

### 39.2 What was done

- **A Cloud Run job of its own**, `estimator-custom-scope-scout`
  (`python -m app.jobs.custom_scope_scout`: takes the nightly's lock, writes
  its own register row, prints its summary), no schedule, invokable by the API
  service account; `ESTIMATOR_SCOUT_JOB` on the service selects it exactly as
  `ESTIMATOR_INSIGHT_JOB` selects the nightly's. The console executes it in the
  cloud and runs the scout in process locally and in CI.
- **A readable refusal** where neither shape can work: `_jobs_connection`
  turns a refused `SET ROLE` into 503 `JOB_NOT_RUNNABLE_IN_PROCESS` naming the
  missing variable, for the scout and the nightly alike.
- **The card reports the step**: the scout's last run is the later of its own
  rows and the latest nightly run whose summary carries `custom_scope_scout`,
  marked `as_step_of: insight-nightly` and printed as such.
- Tests: the cloud shape (the job is executed, audited, nothing runs in
  process), the refusal, the step on the card. Docs, BUILD_LOG, VERSION.

### 39.3 Applied by the next release

`infra/scripts/release.sh` applies the Terraform: the job, the IAM member and
the environment variable. After it, "Run now" on the Jobs screen starts the
job and its run appears on the card when it finishes.

## 40. One offering per estimate line: the mapping of record, nowhere contradicted (2026-10-07, v1.31.1)

The product owner, 2026-10-07: the primary offering should be the alignment of
the new productised offerings mapping; there should not be two differing
offerings such that the exported workbook contradicts itself; the offering
table is updated, the old table should be removed.

### 40.1 What was found

The workbook's Full Estimate sheet carried two offering columns. "Offering on
this deal" is the line's resolution — the offering mapping of record applied
to the deal (§31.2.8 f), frozen on the line. "Primary Offering" was the
primary row of the line's frozen attribution
(`estimate.estimate_line_offering_attribution`, TRD-DAT-010). Until v1.29.0
that attribution was frozen from the capability catalogue's own derivation
(`mapping.v_scope_item_offering`, an alphabetical first pick among ties), and
a new revision copies its lines' attribution forward verbatim — so an estimate
started before v1.29.0 printed, for example, "Agentic Workforce
(OFF-AGENTIC-WORKFORCE)" beside "Productised · FSC Platform" on the same line
in every later revision. The workspace's "Frozen attribution" block printed
the same ids.

### 40.2 The rule

An estimate line has one productised offering: the offering mapping of record
resolved for the deal. Nothing printed beside it may name another. The
attribution table stays — it is the schema of record's, the insight dataset
reads it, and DDL is never changed here — but what it holds is the mapping of
record, and no screen or workbook prints its "primary" as an offering.

### 40.3 What was done

- **The workbook** has one offering column, "Productised Offering": the
  line's resolution, in the words the screens use. "Primary Offering" is gone.
- **The workspace's frozen block** names the productised offering of record
  on this deal (and, where the item also builds for others, says so) instead
  of the attribution's id list.
- **Migration 0021** (data, not DDL): for every library line in a revision
  that is not SUPERSEDED, an attribution frozen from the catalogue's
  derivation (`mapping_basis` other than DIRECT_LINK) or empty is replaced by
  the current approved membership of record (`offering.v_rail`). Superseded
  revisions are never edited and keep their rows as history. Idempotent;
  nothing to do on a fresh database. This departs from "frozen attribution"
  once, on the owner's instruction, because the source it was frozen from has
  been ruled non-authoritative (§37); it is the one-off repair, recorded here
  rather than as a standing rule.
- New lines keep freezing from `offering.v_rail` (since v1.29.0), so the
  attribution and the resolution come from the same mapping.
- Tests: the workbook's single column equals every line's resolution; the
  migration repairs a live revision, fills an empty attribution, and leaves a
  superseded one alone.

## 41. Pipeline QA: the database enforces what the rules say (2026-10-07, v1.32.0)

The product owner, 2026-10-07: conduct a QA and review of the codebase; an
accuracy evaluation of the entire pipeline so the application database is
accurate, consistent, coherent and persistent; evaluate the backend as the
foundation of the persistent, accurate estimation tool; flag inaccuracies and
inconsistencies and refine them; integrity high.

The full register — method, every finding fixed with the object that now
enforces it, every finding flagged with the reason it is left — is
`docs/qa/2026-10-07_pipeline_qa/REPORT.md`. This section records the decisions.

### 41.1 Rules the database now enforces itself (migration 0022)

Five rules were enforced by application code alone. The review found each
could be broken from a second code path or a race, so each is now refused by
the database, additively, with the application's own check still answering
first in words:

- a superseded (or any non-DRAFT / CALCULATED) revision's lines, attribution
  and resolution are never written; a SUPERSEDED revision row never changes
  (`estimate.trg_frozen_revision*`; the whole-estimate delete sets
  `estimate.allow_frozen_write` for its transaction, nothing else does);
- SI_ID and Platform never change on a Scope Item (`gsim.trg_scope_item_immutable`);
- narrowing a catalogue release left behind never silently widens an item
  (`mapping.v_scope_item_feature` replaced: STALE and no approved narrowing at
  the current release means no Group feature until a person decides;
  `dq.v_items_narrowing_pending`);
- a commercial inclusion reaches an offering for a PUBLISHED item only
  (`mapping.v_scope_item_offering` replaced);
- a target is estimable only through an APPROVED link (`offering.v_not_estimable`
  replaced), and decision / primary-link status parity is a row kind of
  `offering.v_integrity_violations`.

These replace schema-of-record views and add triggers to schema-of-record
tables. CLAUDE.md asks that DDL changes be proposed here first; they are
proposed and applied in the same release on the owner's explicit instruction
that integrity be high, and the pull request is the approval point — a veto
there removes 0022 before anything runs on Development. No DDL in
`handoff/database/schema.sql` changes; every replaced view keeps its columns.

### 41.2 The application fixes

Listed in the report: revision locking (E2), one source for the line's hours
(E3), imported lines resolved (E4), review decisions re-resolving editable
lines and their attribution (E5, E7), the audit ledger's estimate rows owner-only
(E6), blanks never reaching the master and Groups snapped to the master's
casing (G1, G3), the edit refresh on library lines only (G2), the catalogue
sync carrying the platform-declared projection (C1), the aligner never touching
a person's exception (C4), the loader never undoing a person's decision on the
next deploy (L1–L5), publication never writing an off-stack row (O7), and the
jobs, console, release and ledger items (J1–J9).

### 41.3 The two tests that would have caught the §39 defect

`test_privileges.py` compares every table the API writes and every function it
calls against the application role's grants on the fresh database, and asserts
the one remaining `SET ROLE estimator_sync` in the API is the guarded one. The
suite was also run with the application connecting as a login member of
`estimator_app`: every denial traced to a test fixture. CI now runs
`make offering-gates` too. The isolation gate (§33.7 gate 4) now applies 0019–0021
as the counted step and 0022 as a last, reported step: 0022 is cross-schema by
design (triggers on `estimate.*` and `gsim.scope_item`, `dq` views, the two
`mapping` views that read the mapping of record), so the gate asserts it changes
or adds exactly the objects it names, removes nothing, and leaves
`offering.v_integrity_violations` empty.

### 41.4 Flagged, for the owner (not changed here)

F1 Development's backups (point-in-time recovery off; a cost decision — the
comment that the gate reseeds the database is wrong). F2 three Administrator
paths that change the rails before approval. F3 `approve_seeded_bridges.sh`
approves more than it says. F4 Group confirmations carried unconditionally.
F5 publishing into a Group with no bridge at the current release fails.
F6 companion proposals approved with the decision. F7 a demoted former primary
keeps the decision's status. F8 retiring a gap cluster with approved decisions
blocks every later load. F9 the loader never updates reference tables and a
renamed catalogue offering id breaks the crosswalk. F10 the scout's composite
candidate and the "Custom" / "Unnamed item" placeholders. F11 two row-hash
algorithms, never verified. F12 SDW import defaults and rounding. F13 CALCULATED
after an edit. F14 storage files left by a deleted estimate. F15 the 0019
verdict counts an approved inclusion as reach (by design, §38). F16 connector
consent not audited. Each has its proposed fix in the report.

## 42. An estimate line's offering follows the mapping of record (2026-10-07, v1.32.1)

The product owner, after the v1.32.0 release reached Development: the workbook
still prints "Not resolved to an offering" for productised Scope Items; find
the root cause; the export should carry the offering and its capability.

### 42.1 Root cause

A line's offering resolution (`offering.estimate_line_resolution`) is computed
once, when the line is added, from the decision as it stands at that moment
(`resolver.resolve_line`), and `create_revision` copied the row verbatim into
every later revision. Nothing re-resolved a line when the decision it depended
on changed behind it: the bulk approval of 2026-10-06 19:21 (`_approve_item`
re-resolved only since v1.32.0), the offering loader (which writes decisions
in SQL on every deploy), or a plain approval that came after the line existed.
On Development every decision arrived PROPOSED at 19:05 and was approved at
19:21; every line added before 19:21 resolved NEW_ROW and has read "Not
resolved to an offering" in every revision since — and v1.32.0's trigger (0022)
now forbids writing a superseded revision's rows, so those could never be
repaired. Migration 0021 repaired the *attribution* and left the *resolution*
alone, which is why the fix of §40 did not reach the workbook. Nothing was
wrong with the decisions: all 387 are APPROVED and the connector's own
estimate, built after the approval, resolves correctly.

### 42.2 The rule

An EDITABLE revision's library lines follow the offering mapping of record;
a SUPERSEDED revision's rows are history and never move. The 13-field snapshot
and the hours are never re-read (CLAUDE.md); the offering a line's hours land
under is a derived attribution, like the capability attribution §41 E7 already
made follow the record.

### 42.3 Changes (no DDL; no migration)

- `resolver.repair_editable_revisions(db)`: every DRAFT / CALCULATED revision
  re-resolved against the record (overrides kept) and its attribution refreshed
  (`resolver.refresh_attribution`, now shared with the per-item path). Run by
  `python -m app.jobs.repair_line_resolutions` as a gate step after the offering
  loader on every deploy (main.tf), and by `make seed` locally. Idempotent.
- `create_revision` copies the resolution rows (an OVERRIDE and its reason
  survive) and then re-resolves the new, editable revision and refreshes its
  attribution.
- `resolver.effective_resolution`: a SUPERSEDED revision whose library line holds
  no answer (no row, or NEW_ROW) while the record now has one prints the current
  answer marked `from_current_record`, with the note "(current mapping of
  record; this revision was frozen before the decision was approved)" on the
  screen label and in the workbook; nothing is written. Its hours-by-offering
  table follows the printed answers (`hours_by_offering_from_lines`).
- The workbook prints two columns: **Productised Offering** (the offering, and
  the data product for Data Modernization, with the deal qualifier) and
  **Offering Capability** (that offering's capability the line delivers, or the
  delivery-service type). Still one offering per line (§40).

### 42.4 Tests

`backend/tests/test_resolution_follows_record.py` (6): the defect as found; bulk
approval re-resolves; the deploy-time repair; a new revision re-resolves and
keeps an override; a superseded revision prints the marked current answer and
stores nothing; the two workbook columns. `test_attribution_of_record.py`
updated to the new revision rule.

## 43. The stable link: a line's offering and capability come from the mapping of record only (2026-10-07, v1.33.0)

The product owner, 2026-10-07, approved: the offering filter exists so a person
can build an estimate from an offering's Scope Items; it was never a declaration
of what the deal is sold as. Whichever rail found a Scope Item — Platform,
Capability or Offering — the line must carry the same offering, the same
offering capability and the same catalogue sub-capabilities, so the three
schemas and the estimate never contradict. The GSIM is the only source of hours.

### 43.1 What was wrong

The estimate header carried "deal offerings" with a lead
(`offering.estimate_deal_offering`); the resolver compared each line's item
with it. A line whose item belonged to an offering the header did not name was
flagged "not among this deal's offerings"; enabling and delivery-service hours
went to the lead, so the same item landed in different rows on different
estimates; an estimate with no header (the common case) flagged every line.

### 43.2 The rule

1. The three rails find Scope Items. The path taken is never recorded on the line.
2. A library line's offering, data product and offering capability come from the
   item's approved offering decision (the primary of record); its sub-capabilities
   from the approved catalogue linkage; its Platform and Group from the GSIM.
3. There is no deal-level declaration. Methods: OVERRIDE (the builder, with a
   reason; explicit, visible on the line and in the workbook) > OF_RECORD >
   DELIVERY_SERVICE (its type, no offering, own row) > NOT_PRODUCTISED (gap, IP
   signal) > ENABLING (set-up, no offering, own row) > NEW_ROW. The header-only
   methods survive as history on superseded revisions.
4. Hours: the GSIM only. The 13-field snapshot and the three level hours are
   frozen from the GSIM; `estimate.line_resolved_hours` is the one function every
   screen and the workbook read; nothing but an adjustment with a reason moves an hour.
5. Sync is an invariant: `offering.v_line_sync_violations` (0023) lists any
   editable library line whose resolution, attribution or sub-capabilities differ
   from the rails; the deploy gate fails if it is not empty after the repair; the
   console counts it. `dq.v_lines_behind_the_master` is the hours worklist (an
   Administrator's un-propagated edit).
6. Editable revisions follow the record (§42); superseded ones keep their history
   and print the marked current answer where they stored none.

### 43.3 Changes

- Migration 0023: OF_RECORD in the method CHECK; `offering.v_line_sync_violations`;
  `dq.v_lines_behind_the_master`; `offering.v_overview` gains `offering_line_sync_violations`.
  The deal-header tables stay unused (dropping them is a later proposal).
- Resolver: no header; `refresh_capability_attribution`, `catalogue_changed` (called
  by the Platform/Group/item bridge and classification decisions and the hand
  mapping), `repair_editable_revisions` refreshes offering and capability attribution.
- API: `GET/PUT /estimates/{id}/offerings` removed; the revision payload loses
  `deal_offerings` and `lead_offering_prompt`; hours by offering rows are
  offerings, Enabling (platform set-up), Delivery services, Offering gap, Not resolved.
- Screens: the deal-offerings picker and the lead prompt go; the Results notes go;
  the line's block reads "PRODUCTISED OFFERING". Workbook: two columns (§42).
- Gates: the relationship gate and the deploy gate assert the sync view empty;
  the isolation gate allow-lists 0023's one object outside `offering`.

### 43.4 Verification over the whole population

`qa/offering_map/line_sync_audit.py` (part of `make offering-gates`): every
published Scope Item found through each rail with the application's own search,
added to three estimates through the application's own add-line endpoint; the
three lines must be identical and equal the mapping of record, the offering
rail, the capability rail and the GSIM (13 fields, three level hours, resolved
hours = level × quantity); the sync view empty; one estimate calculated and
exported with every productised row carrying its offering and capability.
Report: `docs/qa/2026-10-07_sync/line_sync_audit.md`.

### 43.5 Tests

`test_offering_resolver.py` rewritten for the record-only resolver;
`test_resolution_follows_record.py` gains the whichever-rail test, the
catalogue-decision refresh and the sync-view test; e2e AC-045/AC-046 rewritten.

## 44. Alphabetical order on every rail, and the sync score (2026-10-07, v1.33.0)

The product owner, 2026-10-07: evaluate the accuracy of the sync and establish
a score; sort the Scope Items alphabetically across every filter.

### 44.1 Order

`GET /scope-items` orders by Template name (case-insensitive, code-point order,
so the same on every database locale), then SI_ID as the tie-break, on
every rail (Platform, Group, Capability, Offering, Delivery & Service) and in
free-text search; the page is chosen in that order and the connector's
`search_scope_items` inherits it. The filter option lists were already
alphabetical (Platforms, Groups, Offerings by name; the capability tree by its
hierarchical key).

### 44.2 The score

`qa/offering_map/line_sync_audit.py` computes it on every run and writes it to
`docs/qa/2026-10-07_sync/line_sync_audit.md`. **Sync score** = the mean of five
measures over every published item, each the share of items that pass: A the
three rails give one identical line; B the line's offering, data product and
capability are the record's; C its offering attribution equals the offering
rail; D its sub-capabilities equal the capability rail; E its 13 fields and
hours are the GSIM's. F reports rail completeness against what each rail can
list by design. G and H report the evidence rail — how far the capability
catalogue agrees with the offering of record (`v_rail_agreement`) and how far its
sub-capabilities support the offering (`v_scope_item_alignment`) — and are not
part of the sync score: the catalogue is evidence beside the record (§37), and
the alignment tool (§38) is what moves it.

On the seeded reference, approved as `approve_seeded_bridges.sh` and Offering
Mapping Review approve it (the state Development is in): sync score 100.0 %
(A–E 387/387); F 387/387 Platform, 360/360 Capability, 257/257 Offering; G 120
of 257 productised items ALIGNED (46.7 %), 110 to align, 27 unmapped; H 83
supported, 47 partial, 123 unsupported, 4 without a sub-capability of 257
(32.3 % supported; 50.6 % supported or partial).

## 45. How well the capability catalogue identifies the offering being built — analysis and proposal (2026-10-07)

The product owner, 2026-10-07: a deeper analysis of the capability catalogue, so
that its offerings align with the productised offerings database and the
accuracy of identifying which offering is being built improves.

### 45.1 Method

`qa/offering_map/catalogue_offering_analysis.py` (read only, rolled back, the
state approved as Development is). Report
`docs/qa/2026-10-07_sync/catalogue_offering_analysis.md`; amendment list
`docs/qa/2026-10-07_sync/matrix_amendments_proposed.csv`. The offering mapping of
record is the truth the catalogue is measured against (§37).

### 45.2 Findings

1. **Two offering lists.** The catalogue names 13 offerings, the productised
   database 8; the crosswalk pairs the 8. The other five (Post-Merger
   Integration, API & Integration Platform, Fraud & Compliance, Loyalty, Managed
   Services) carry matrix rows and so the derivation reaches them for 67, 60,
   21, 9 and 8 items of record — offerings nobody sells, diluting every ranking.
2. **The matrix is not specific.** 854 active rows over 458 sub-capabilities;
   227 sub-capabilities map to two or more offerings (one to ten). Items of
   record reach up to ten catalogue offerings; 31 sub-capabilities they deliver
   appear in no matrix at all; 27 items reach no offering.
3. **Identification today.** The catalogue reaches the offering of record for
   120 of 257 productised items (46.7 %) and names it first for 72 (28.0 %):
   Contact Center 84.6 %, Data Modernization 66.7 %, Agentic 55.0 %, but
   Personalized Customer Engagement 4.7 %, FSC Platform 1.9 %, DAO 4.8 %.
   PCE items are named Agentic Workforce (38) or Data Modernization (21); FSC
   items are named DAO; DAO items Contact Center.
4. **The gaps.** 66 (offering, sub-capability) pairs that items of record deliver
   and the twin's matrix does not list; 45 supported by two or more items (PCE
   21, Data Mod 10, FSC 7, DAO 5).
5. **What would move it (simulated).** Adopting the 45 rows: reach 93.4 %, top-1
   59.1 %. Adding the lever the derivation ignores — the item's Platform against
   the offering's declared tech stack (256 of 257 items of record sit on a
   Platform their offering declares) — top-1 41.2 % today and **77.0 %** with the
   45 rows. The residue is FSC Platform items the catalogue names DAO (33): both
   offerings are built on the FSC platform and the DAO matrix lists the account,
   household and onboarding sub-capabilities these items deliver.

### 45.3 Proposal (approved 2026-10-07)

A. **Reference data: adopt the 45 amendment rows** in the capability catalogue
   workbook (`offref.offering_l2_link` is synced from it; the loader never
   invents reference rows). The CSV carries each row with its supporting items.
   The 21 single-item rows are marked "review".
B. **Derivation: rank among the contracted offerings, tech stack first,
   specificity-weighted.** A migration re-stating `mapping.v_scope_item_offering_derived`'s
   `is_primary` and `v_rail_agreement`'s `catalogue_first` (views, no table DDL;
   the catalogue reference tables are untouched). The five uncontracted offerings
   stay reachable as evidence but never win the ranking. Deviation D-29.x.
C. **The FSC / DAO residue** is a catalogue-steward decision: either DAO's matrix
   drops the FSC-platform account/household rows, or FSC Platform's gains them.
   The analysis lists the 33 items.

The sync score (§44) is unaffected by any of these: estimate lines carry the
mapping of record. These raise the evidence rail's agreement with it, from 46.7 %
reached / 28.0 % named to 93.4 % / 77.0 % if A and B are adopted together.

### 45.4 Decision and implementation (v1.34.0, migration 0024)

The product owner, 2026-10-07: "Make the amendments in A. B is approved. For C
kindly align with the productised offerings listed by the new offering table
that has 8 offerings with Data Modernization having additional number of data
products as product", with `Productized_Offerings_GTM_Positioning_2.docx` as
the authoritative copy. Read as: C is not a steward's pick between FSC Platform
and DAO; the catalogue's offering list is to be the productised offerings
table's (8 offerings; Data Modernization's data products stay products under
it), so the five uncontracted catalogue offerings leave the derivation.

**A — the amendments are governed rows, not workbook edits.** The catalogue
reference tables (`offref.*`) stay a verbatim projection of the workbook and
the loader never invents a reference row (CLAUDE.md), so the 66 rows live in a
new table `mapping.offering_matrix_amendment` (release, catalogue offering,
sub-capability, ADD | REMOVE, rationale, the supporting Scope Items, PROPOSED |
APPROVED | REJECTED, who proposed and who reviewed; one row per pair; a row
that is not PROPOSED carries its reviewer). They arrive with the seed from a
checksummed source (`handoff/sources/catalogue_amendments/matrix_amendments_2026-10-07.csv`,
`seed/load_matrix_amendments.py`, ON CONFLICT DO NOTHING so a steward's later
review is never overwritten; `make seed` and the cloud gate run it after the
offering loader): the 45 rows two or more items support arrive APPROVED with
the owner's review of 2026-10-07 recorded, the 21 single-item rows PROPOSED
(`mapping.v_offering_matrix_amendments_pending`, on Data Quality). The rows
cannot sit in the migration: a fresh database receives the catalogue release
they reference only after its migrations.

**C — the effective matrix.** `mapping.v_offering_matrix` = the catalogue's
active rows for the eight crosswalked offerings ∪ approved ADD − approved
REMOVE, with a `source` column (CATALOGUE | AMENDMENT). The five uncontracted
offerings keep their reference rows and `offering.v_catalogue_offering_coverage`
still lists them (items reached 0), but no derivation reads them.

**B — the derivation.** `mapping.v_scope_item_offering_derived` is re-stated
(same columns) over the effective matrix: candidates are ranked by the item's
Platform in the offering's declared tech stack first
(`gsim.scope_item.platform_name` → `offering.offering_catalogue_crosswalk` →
`offering.offering_tech_stack`), then specificity-weighted overlap (each shared
sub-capability counts 1 / the number of offerings listing it), then raw
overlap. **A tie at the top is reported, not broken:** every offering tied at
rank 1 is MULTIPLE_CANDIDATES (the primary row too); ALIGNED and
PARTIALLY_ALIGNED keep their meaning. `mapping.v_scope_item_offering`,
`offering.v_rail_agreement`, `v_scope_item_alignment` and the rails read it
unchanged. Estimate lines do not: they follow the mapping of record (§43), so
the sync score is untouched.

**Measured after 0024** (`catalogue_offering_analysis.py`, section 0, state as
Development): of 257 productised items of record the derivation names the
offering of record uniquely for **164 (63.8 %)**, leaves **79** tied at the top
with the record among the tied (28 FSC Platform + DAO, both on the FSC platform
and both matrices listing the account/household sub-capabilities), names
another for **5** and reaches none for **9**; the effective matrix reaches the
record for 240 (93.4 %). Before: 68 named (26.5 %), 120 reached, and the
alphabetical tie-break silently picked a name. The ties are the catalogue
steward's remaining decision: a REMOVE amendment on the DAO or FSC Platform
rows involved, or the 21 single-item ADD rows, each visible with its evidence.

**Data products.** The docx lists 20 data products under Data Modernization
(including the three Foundation ones); the productised offerings database
carries 21 `DATA_PRODUCT_OFFERING` rows from source set v5.5. The one extra row
is reported to the owner, not removed: the source set is the package owner's.

`validation.sql` is unchanged; `db/check_validation.py`'s section-C offering
figures move with the derivation it reads (1,432 → 1,293 offering rows, 315 → 329
items reached through the matrix, 45 → 31 only through the Platform declaration;
360 items with an offering and with a capability, unchanged), with the reason
recorded beside them. `offering.v_scope_item_alignment` (0020) reads the
effective matrix too, so accuracy and reach agree on what the matrix is:
SUPPORTED 136 / PARTIAL 115 / UNSUPPORTED 2 of 257 (was 37 / 104 / 112).

Deviation D-29.13. Tests: `test_catalogue_alignment.py`,
`test_offering_traceability.py`, `test_mcp_catalogue_walk.py` re-pinned to the
new figures; `test_offering_matrix.py` (amendments seeded, effective matrix,
contracted-only ranking, ties reported, idempotent seed).

## 46. The amendments approved in full, ties listed where an item is traced, and an export that needs a saved estimate only (2026-10-07, v1.35.0)

The product owner, 2026-10-07, after reading the v1.34.0 report:

1. "The 28 FSC can appear on both so long as both are listed when being traced in
   the estimate." — A tie between Financial Services Customer Platform and Digital
   Account Opening is acceptable; the estimate must show both.
2. "I need the proposed amendments implemented." — The 21 single-item ADD rows
   left PROPOSED by §45.4 are approved.
3. "Align the data products with the authoritative docs."
4. "The export to Excel function should enable export directly from the estimate
   line so long as the estimate is saved; it is not a must the user creates a
   full estimate. The review flag or adjustment reason columns should only be
   created if there is a review flag and adjustment reason in the estimate
   line; no blank columns."

### 46.1 Ties are listed, the mapping of record stays the link

No change to the derivation. Two places now name the tied offerings explicitly:
`GET /scope-items/{si_id}/offerings` carries `catalogue_alignment.catalogue_tied`
(the catalogue offerings at MULTIPLE_CANDIDATES for the item), and every line of
a revision carries `catalogue_candidates` (the productised offerings the
derivation reaches for its item, with `tied` and `is_primary`) and
`catalogue_tied`. The Trace panel prints "tied at the top: …", the workspace
line prints "the catalogue reaches X and Y equally (tied); the mapping of record
above is the link". The line's offering, attribution and export column stay the
mapping of record (§43); nothing in the sync score moves.

### 46.2 The 21 single-item amendments are approved

The source CSV (`handoff/sources/catalogue_amendments/matrix_amendments_2026-10-07.csv`,
checksum updated) carries all 66 rows APPROVED, reviewed by the owner on
2026-10-07. The seed's conflict clause changes from DO NOTHING to: an untouched
PROPOSED row (no reviewer) follows the source; a row a person reviewed, approved
or rejected never moves — the same rule the offering loader applies to its
reference decisions. That is how the approval reaches Development, where the 21
rows already exist as PROPOSED. `mapping.v_offering_matrix_amendments_pending`
is empty; the effective matrix has 539 catalogue + 66 amendment rows.

Measured (analysis §0, Development's approval state, 257 items of record): named
uniquely **169 (65.8 %)**, tied **84** with the record among the tied, named
another **0**, unreached **4** (no sub-capability); the matrix reaches the record
for **253 (98.4 %)**. Alignment accuracy SUPPORTED 253, NO_SUB_CAPABILITY 4,
PARTIAL 0, UNSUPPORTED 0; rail agreement ALIGNED 253, CATALOGUE_UNMAPPED 4,
CATALOGUE_TO_ALIGN 0. `db/check_validation.py` section-C figures move with the
derivation: 1,293 → 1,316 offering rows, 329 → 340 items reached through the
matrix, 31 → 20 only through the Platform declaration; `validation.sql` unchanged.

### 46.3 Data products: aligned with the authoritative document

`Productized_Offerings_GTM_Positioning_2.docx`, "The data product catalog",
says "20 data products" in prose, but its Data Products table lists 21 rows: 18
("Cross-referenced against real SOW delivery history …, 18 data products") plus
the three Foundation rows (Cloud Data Platform Foundation & Setup, Data Platform
Foundation and Setup, Enterprise Data Governance Implementation & Enablement).
The offerings database carries exactly those 21 (`OFF-DMOD-D01`–`D21`, source
set v5.5), name for name and category for category, under Data Modernization.
The database is aligned with the table; the "20" is the document's own
inconsistency and is reported back, not acted on. No data row changes.

### 46.4 Export from a saved estimate

`POST /revisions/{id}/export` no longer refuses NO_CALCULATION_RUN or
CALCULATION_STALE. A calculation run is cited only when one computed exactly the
lines as they stand (input hash); otherwise the workbook prints the saved lines'
own figures (`estimate.line_resolved_hours` per line, the rule a run applies,
grouped by role and Platform as `calculation.py` does), says "working figures
from the saved lines (not yet calculated)" in the title block and in a
highlighted Summary row, and records the export with no run
(`export_job.run_id` NULL, already nullable in the schema of record). The one
refusal left is NO_LINES. The response carries `calculated`. The workspace's
Export button already demanded a saved revision; its tooltip now says what is
exported. The Results screen's stale notice says an export made now carries the
saved lines' working figures.

**Columns.** Review Flag and Adjustment Reason are written only when some line
carries a value (`columns_for`); every other column is unchanged, the hours
still read left to right as one calculation, and the total formula follows the
Resolved Hours column wherever it lands.

Deviation D-29.14 (the TRD's "export requires a completed calculation run" is
superseded by the owner's instruction). Tests: `test_import_export.py` (export
before a run, after lines moved, optional columns), `test_review_regressions.py`,
`test_offering_matrix.py` (all approved; the seed follows the source on an
untouched proposed row; a tie listed on the item and on the line).

## 47. The estimate experience redesigned: a lighter card, one estimate header, a line without diagnostics (2026-10-12, proposed)

The product owner, 2026-10-12: the scope item cards "don't look impressive, and the
information is congested"; the estimate experience should be neater without losing any
function already established. Six changes named: strip the capability and offering
explanations and list them; remove the offering override button; remove the frozen
attribution from the screen (the data stays); print sub-capability names rather than
numbers in the Excel export; remove the catalogue-alignment section; make the scope
catalogue lighter. And: "Do not build first before I curate the design and approve your
proposed screenshots."

### 47.1 What this section is

A proposal, not a build. The QA that preceded it, the before-screenshots, the proposed
screens as screenshots and the mockup sources are in
`docs/design/2026-10-12_ui_redesign/` (README.md: findings, the design, five decisions
for the owner, the build plan with the test contract kept). The gate and the backend
suite were run on a fresh database first and recorded in BUILD_LOG (2026-10-12).

### 47.2 The rules it keeps

No DDL, no migration, no change to a database view or function. Only APPROVED linkage
feeds the rails. A line's offering and capability follow the mapping of record (§43).
`estimate_line_capability_attribution`, `estimate_line_offering_attribution`, the
override columns and the workbook's attribution columns are untouched; the screen stops
printing two of them. Hiding the frozen attribution and the override on the line is a
presentation deviation from PRD-FR-021 (category D) and is recorded in
`docs/qa/DEVIATIONS.md` when built.

### 47.3 Status

**Approved by the product owner on 2026-10-12 ("Approved, go ahead and build it") after
four rounds of screens**, and built as v1.36.0. The screens as approved: the card reads
name, description, two labelled facts (the primary productised offering with a state dot,
the sub-capability aligned with it with "+N more"), then one Details & mapping link whose
pane is three drop-downs (offerings, all sub-capabilities by capability, the thirteen
source fields); the estimate line edits tier and quantity on the row and opens only for
the adjustment, the assumptions and the record; one estimate header replaces the two bars;
the catalogue-reach and alignment material is gone from the estimator screens; the workbook
prints sub-capability names. Decisions taken as mocked: an amber dot with "awaiting review"
for a proposed offering decision, all three tiers always shown, Sales Play as a sentence in
the rail note.

### 47.4 What was built (v1.36.0)

- `frontend/src/components/CatalogueBrowser.tsx` — the card; the rail loses the disabled
  Sales Play tab. `TracePanel.tsx` — the Details & mapping pane, native `<details>`, the
  L3 justification and L4 evidence kept behind a "trace" drop-down on each sub-capability
  row so PRD-AC-002 still reads them. `ScopeCatalogue.tsx`, `Workspace.tsx` (one header,
  the line, the panel header), `styles.css`.
- `backend/app/modules/scope_items.py` — the list payload carries `sub_cap_names` and the
  aligned sub-capability (`aligned_sub_cap_id`, `aligned_sub_cap_name`): the item's
  sub-capability that the primary offering's effective matrix lists, else the one with the
  most L4 evidence. A read of `mapping.v_scope_item_capability`, `mapping.v_offering_matrix`
  and `offering.v_scope_item_offering_decision`; no view or DDL change.
- `backend/app/modules/exports.py` — the Sub-capabilities column prints names.
- Deviation D-36.1 (category D). Tests: `test_scope_items.py` (the aligned sub-capability),
  `test_import_export.py` (names). The acceptance suite's test ids are unchanged; AC-042
  opens the pane's source drop-down before reading the record, and the line element keeps
  the `cart-line` class name the suite finds a line by. The pane opens with its two mapping
  sections open and the source fields closed; each sub-capability row keeps the L3
  justification and the L4 evidence behind a "trace" drop-down, so PRD-AC-002 reads them
  where the owner's screens no longer print them.

### 47.5 QA of what was built, and what it found (2026-10-12, v1.36.1)

The product owner asked for a review of the deployed code: accuracy of the offering and
sub-capability linkage the card prints, and the kind of defect then visible on the Admin
Console Overview. Method: every published item in the simulated-approval state, read from
the list payload, the two pane endpoints, the three rails and the workbook, and held to the
views of record (`offering.v_scope_item_offering_decision`, `offering.v_rail`,
`mapping.v_scope_item_capability`, `mapping.v_offering_matrix`, `capref.l2_subcapability`)
and to the database's own gates (`offering.v_integrity_violations`, `v_relationship_violations`,
`v_line_sync_violations`, `v_dq_off_stack`). Kept as `backend/tests/test_linkage_accuracy.py`.

Linkage: no disagreement on any of the 387 items. The card's offering is the decision row's;
where it is productised it is the offering the rail view marks primary and the Offering rail
lists the item under; the card's sub-capabilities are the capability view's rows named by the
catalogue; the aligned one is in the primary offering's effective matrix wherever any of the
item's is, else the one with the most L4 evidence; the pane lists the same rows; the gates
are empty; the workbook prints names. The catalogue steward's worklists are what they were
(49 items whose sub-capabilities the offering's matrix does not list, 4 approved decisions
the catalogue's derivation does not reach, 16 delivery-service disagreements): reviewed
material, not defects, and none of it reaches the card.

Defects found and fixed, all on the console's front page and its links:

- Data Quality ignored the address. The Overview's tiles and attention rows and Offering
  Mapping Review's worklist links all arrive as `/admin/data-quality?view=…`, and the screen
  kept the open view in local state, so every such link landed on the closed cards.
  `DataQuality.tsx` now reads and writes `?view=`; the three Data Quality tiles on the
  Overview name their view.
- The "Linkage rows awaiting a decision" tile's breakdown stopped at the three bridge kinds
  while its figure also counted classifications and offering exceptions, so the number and
  its own sub-line disagreed (916 against 61 + 191 + 637). The breakdown names every part.

Checked and sound: the Offering Mapping Review address parameters the Overview uses
(`state=PROPOSED|UNCONFIRMED|PENDING_RULING`, `panel=rulings|gaps|reference-changes|disagreement`),
`candidates?scouted=true`, the sidebar badge against the attention list, the job cards,
and the browser console on every console screen (no errors). AC-034 now asserts the deep
link and the breakdown. No DDL, no view, no API change; `docs/openapi.json` regenerated for
the version it carries.

## 48. The estimate line: Details and Adjust, no draft badge, a record that reads like a document; one offering column in the workbook (2026-10-13, v1.37.0)

The product owner, 2026-10-13: *"In the estimate line, instead of having the draft opening
the details of the estimate a details that opens the scope item details, the draft icon may
disturb users and remember we need to ensure user experience is amazing for full adoption.
Also, arrange the scope item records properly in the estimate lines with proper formatting
of the titles. In the export excel remove the offering capability column."* No DDL, no view,
no API change.

### 48.1 The line (`Workspace.tsx`, `CartLine`)

| Before (v1.36) | Now |
|---|---|
| An unsaved line carried a dashed **DRAFT** badge and was numbered `d4`; an edited one an **EDITED** badge | No badge. A thin edge in the margin marks an unsaved (teal) or edited (gold) line, the line number carries a tooltip ("Not saved yet — Save commits it"), and the estimate header already counts the unsaved changes. The number is the position: `4` |
| The name was the only control, and it opened the deal editor; the Scope Item's record was a collapsed drop-down at the bottom of that editor | Two labelled controls on the row. **Details** opens the Scope Item's details — the thirteen snapshotted fields, open at once, no nested drop-down. **Adjust** opens the adjusted hours with their reason and the deal assumptions. The name opens Details. One panel at a time |
| Two lines with everything truncated: "Identity Resolution Ruleset - Accounts & Househ…", "SI-D…", "Data Cl…", the offering cut off | Three lines, nothing cut: the name wraps to two lines; the SI-ID, platform and offering of record are a line of their own and wrap; then the tier, the quantity with its unit, and the two controls |
| The library-scout note and "Add to shared library" sat in the deal editor | In Details: they are about the Scope Item, not the deal |

The test ids the acceptance suite uses are unchanged (`line-N`, `.line-head`, `record-N`,
`scope-item-record-N`, `override-N`, `promote-N`, `scout-note-N`); two are added,
`details-N` and `adjust-N`. The deal editor's labels read as titles ("Adjusted hours for
this deal", "Deal assumptions") instead of small capitals.

### 48.2 The record (`ScopeItemRecord.tsx`, everywhere it is used)

The name first, as a heading, then the SI-ID and **Platform › Group** on one line under it
(the line's Details omits the name, which is the row's own heading). Section titles in
sentence case and weight — **Description**, **Assumptions**, **Scoping guidance**,
**Scoping questions**, **Role**, **Estimating factor**, **Hours by complexity** — instead of
10-pixel capitals; the long-text sections separated by rules; the estimating facts in a
tinted band; the hours aligned under Low / Medium / High with their unit ("16 h"). The same
component renders the catalogue's Details & mapping pane, Scope Item Maintenance and the
Candidate drawer, so they read the same way. Blank source fields still read "blank in the
source" (CLAUDE.md).

### 48.3 The workbook

The **Offering Capability** column §42 added beside **Productised Offering** is no longer
written. The workbook keeps one answer to "what is this line sold as": the Productised
Offering column. The line's resolution still carries the capability (the API is
unchanged); only the sheet stops printing it. TRD-EXP-001's attribution is still
met by the Sub-capabilities and Productised Offering columns, so no deviation is recorded.

### 48.4 The catalogue card's footer

The factor and role beside Qty and Add ("Per unit — Profiles and/or Permission Sets ·
Consultant") were held to one line, so a long pair pushed the stepper and **Add** past the
card's right edge, under the estimate lines panel. At 1280 pixels wide the taller lines of
48.1 now reach that spot and covered **Add** (the acceptance suite's AC-046 caught it). The
pair now wraps to a second line inside the card; Qty, Add and Details & mapping never shrink.

## 49. Version 2: the full estimate (2026-10-20, built, v2.0.0)

**Why.** The product owner's decisions D-AUTH, D21, B3, D22 (amended), D22b, D12, D15, D24, RC, MS,
ADM, D23 and UI (handoff_v2/docs/08 §3). Version 2 turns the hours version 1 resolves into a full
estimate (timeline, staffing plan by role and week, revenue, contingency, cost and margin) with the
rules of `Estimating_Rule_Model.xlsx`, governs those rules and the rate card in the Admin Console,
and adds live analytics over every estimate. It is an upgrade: every v1 screen, table, role, job,
rule and test stays unless the handoff names a replacement (doc 13 §11).

**Status.** Built and approved (Phases 0–8, Gates 1–5; Gate 5 approved by the product owner 2026-10-21; `handoff_v2/QA_REPORT.md`; BUILD_LOG.md, one entry per phase). The plan of record is `handoff_v2/BUILD_PLAN.md` (upgrade map, phases 0–8,
approval list, test plan, edge-case catalogue, risks and open questions); the source analysis is
`handoff_v2/ANALYSIS.md`; the prototype walk-through is `handoff_v2/qa/prototype/NOTES.md`. Nothing
is built until this section, the approval list below and the CLAUDE.md amendment are approved.

### 49.1 Inputs verified (2026-10-20)

Both sources verify against `handoff_v2/sources/SHA256SUMS.txt`. The workbook's `Parameters!A5:D44`
holds P1–P40 as doc 11 says; every doc 11 step was checked against the formula in the cell it cites
(`ANALYSIS.md` §3: 51 agree, one row-order difference where the golden file governs, six divergences
that are the documented decisions). The rate card has 34 roles, all USD, equal to
`v2_seed_expected.json`. An independent cell-by-cell transcription of the workbook
(`handoff_v2/qa/edge_cases/workbook_rules.py`) reproduces all 23 golden vectors. On the untouched
repository `make db-gate` passed and the backend suite ran 998 passed.

### 49.2 Schema change register (continues S58)

| ID | Object | Change |
|---|---|---|
| S59 | `estimate.calculation_rule_version` | adds `params jsonb, state, based_on, source_file, source_sha256, created_by, published_by, published_at, change_note, publish_summary`; 4 CHECKs (`calculation_rule_version_state_check`, `rule_version_active_is_published`, `rule_version_params_present`, `rule_version_published_stamped`); partial unique indexes `calculation_rule_version_one_active`, `_one_draft`; trigger `trg_rule_version_published` raising `rule_version_is_published` |
| S60 | `estimate.rate_card_version`, `estimate.rate_card_rate` | **no column**; CHECKs `rate_card_active_is_published`, `rate_card_effective_order`; indexes `rate_card_version_one_active`, `_one_draft` (`effective_from IS NULL`); triggers `trg_rate_card_version_published`, `trg_rate_card_rate_published` raising `rate_card_is_published` |
| S61 | `estimate.calculation_run` | adds `triggered_by text NOT NULL DEFAULT 'USER'` CHECK IN (USER, RULE_PUBLISH, RATE_CARD_PUBLISH); index `(revision_id, run_at DESC)` |
| S62 | `estimate.calculation_result` | adds `build_hours, derived_size, role_tier, builders, build_weeks, contingency_pct, contingency, revenue_with_contingency, margin_before_contingency, calc_complexity, calc_risk_level, calc_new_logo, calc_delivery_location`; CHECKs `calculation_result_derived_size_check`, `_role_tier_check`, `calculation_result_full_or_hours_only` (every v2 column NULL, or every one NOT NULL with margins nullable and amounts ≥ 0) |
| S63 | `estimate.staffing_row` (new) | one row per staffing-plan row of a run: `(run_id, row_key)` PK, `UNIQUE (run_id, seq)`, `role_key` CHECK, `headcount ≥ 1`, `hours > 0`, rates and amounts ≥ 0, `driver_line_ids uuid[]`; ON DELETE CASCADE from the run |
| S64 | `estimate.role_allocation` | adds `row_key`; PK becomes `(run_id, row_key, week_no)` (the table is empty everywhere; the migration aborts otherwise); FK `(run_id, row_key)` → `staffing_row` ON DELETE CASCADE; `CHECK (hours > 0)` |
| S65 | `estimate.line_allocation` (new) | one self-describing row per line per run (identity, snapshot fields, normalised platform, resolution at calculation, category, route, traced `staffed_hours, revenue, cost`), no FK to `estimate_line`; `trg_line_allocation_guard` (BEFORE INSERT: the line is line `line_no` of the run's revision, else `line_allocation_line_of_run`; the revision is editable, via 0022's `assert_revision_editable`, else `revision_is_frozen`) |
| S65b | run outputs immutable | `trg_run_output_immutable` (BEFORE UPDATE, raising `run_output_is_immutable`) on `staffing_row`, `role_allocation`, `line_allocation`, `phase_allocation`, `calculation_result` — a superset of doc 10 (which names the first three): version 1 never updates the other two either |
| S66 | `estimate.phase_allocation` | adds `phase_key, start_week, end_week`; CHECKs `phase_allocation_key_check`, `phase_allocation_weeks_check` (NULL range at 0 weeks, else `end = start + weeks − 1`) |
| S67 | schema `analytics` (new) | views only: `v_estimate_basis`, `v_line_fact`, `v_staffing_fact`; grants to the four roles (guarded in the migration, carried in `roles.sql`) |

Migration: `db/migrations/0025_full_estimate.sql`, authored in the repository against the live
schema (draft: `handoff_v2/approvals/M-1_0025_full_estimate.sql`; the ten differences from the
handoff's reference SQL and why: `handoff_v2/approvals/M-1_vs_reference.md`). Dry-run on a scratch
copy of the seeded v1 database: applied twice without error; the draft proofs give 8 checks true and
13 of 13 rejections; the proposed grants pass every probe. `schema.sql` is not edited. The insight
schema and the `estimate_event` vocabulary are untouched.

### 49.3 Proposals to files of record (each with its diff in `handoff_v2/approvals/`)

- **V-A1** `handoff/database/validation.sql` line 20: `'… 8 app roles; rate card PSA-2026-10-16 (34 rates, active); rule versions v0+v1+v2.0.0, only v2.0.0 active'`, asserting `count(rate_card_rate)=34`, one active card `PSA-2026-10-16`, `count(calculation_rule_version)=3`, one active rule set `v2.0.0`.
- **V-D1** `validation.sql` section D, appended as D2: analytics holds views only; `role_allocation` PK = `(run_id,row_key,week_no)`; the v2 output tables empty at seed; `v2.0.0.params` has every top-level key of doc 10 §4.1; v2.0.0 PUBLISHED, stamped and sourced from the checksummed workbook; every staffed role (via `pricedAs`) and lane role has a rate on `PSA-2026-10-16`; `platforms.canonical` covers `gsim.platform`; the two v1 rule rows untouched.
- **V-C1** `db/check_validation.py`: `--v2` mode with `EXPECTED_V2_REJECTIONS = 13` for `make v2-schema-tests`; `EXPECTED_REJECTIONS` (4) and `EXPECTED_METRICS` unchanged.
- **R-1** `db/bootstrap/roles.sql`: the guarded `analytics` grant block.
- **R-2** `db/bootstrap/verify_grants.sql`: G-V1 (app role cannot write the analytics read model), G-V2 (sync role cannot write `estimate.staffing_row`).
- **M-1** the migration above.
- **CLAUDE.md** amendment (doc 00 §4): the "Version 1 resolves hours only" rule replaced by the five v2 rules.

**Seed:** `seed/load_estimating_rules.py` from `handoff/sources/estimating/` (the two files copied,
two lines appended to `SHA256SUMS.txt`); `v2.0.0` PUBLISHED and active, `v1-hours-only` inactive;
`PSA-2026-10-16` with 34 rates, published and active; idempotent; its output must equal
`handoff_v2/tests/v2_seed_expected.json`. **Tests:** handoff_v2/docs/13, plus the edge-case
catalogue, the property tests and the LibreOffice parity harness of `BUILD_PLAN.md` §4.
**v1 tests replaced:** exactly the list in docs/13 §11 as amended by refinement 1 (2026-10-20):
`test_vertical_slice.py:36` and `test_estimates.py:13` now expect `"v2.0.0"`;
`test_console_release.py:102` and `test_estimate_visibility.py:300` stay unchanged because the
size refusal is raised inside `update_settings` after `_revision_for(write=True)` (403 → 409 → 422);
`test_import_export.py:225` expects the derived size `Small` (B3; confirmed 2026-10-20 during Phase 3). `test_import_export.py:172` and `:231–232` expect the five export sheets of TRD-V2-EXP-002 and the filled Phases sheet (owner, 2026-10-20, during Phase 4: "All old tests must be updated").

Phase 5 readings (2026-10-20): a cleared revision (a run, no lines) is left out of a publication's
recalculation and counted as `skipped_empty`, since `NO_LINES` would refuse it (doc 10 §6 step 2 read with
§11), and for the same reason it is not counted among "estimates on older rules" (which is therefore 0
after every publish, TRD-V2-ADM-006; found by the whole e2e suite in Phase 6);

Phase 7 readings (2026-10-20): the statistical rules of Gate 4 are stricter than doc 12 §5.7 and win
(D-2.0.1); a table of an analytics response downloads as CSV through `format=csv&table=<key>` on the same
route, so the file is the response (ANA-009); the chart colours are four new `styles.css` tokens
(`--viz-1..4`) from the teal, gold and blue families, because the method's validator fails the teal tokens
alone on chroma and on the normal-vision floor; the version 1 job's "latest" row is per item and window. `POST /admin/estimating/rules/draft` (create only) and `POST /admin/estimating/rate-cards/draft/upload`
(multipart) stand beside doc 09's `PUT …/draft`; the rate card's publication record is its
`PUBLISH_RATE_CARD` audit row, S60 adding no column for it.

Phase 8 readings (2026-10-20): the backfill is a command, not a scheduled job (TRD-V2-OPS-001; the sync
role cannot write `estimate`, grant check G6), run once per environment after the first version 2
deployment and recorded in BUILD_LOG for that environment; TRD-V2-OPS-003 is met by `VERSION` 2.0.0, the
Phase 8 BUILD_LOG entry and this heading; the budgets of doc 13 §12 are measured by `make perf` on the
gate's scratch database, the fixture built through the API; the rollback drill
(NFR-005) is the v1.37.0 suite on a version 2 database, whose only failures are the three §11
`rule_version` assertions, because version 1 code stamps the active rule set's name (`v2.0.0`) on an
hours-only run; the code review's four MAJOR findings (C-1 money quantised per row, A-1 lock order,
A-2 validation against the active card, A-3 deviations) are fixed in Phase 8, the minors fixed or
accepted as `QA_REPORT.md` §8 lists, F-1 (per-platform and per-bucket totals in the payload) deferred. NFR-003 was measured over budget by the harness (4 s, then 37 s once the
plan cache went generic) and met after the analytics were rewritten to sum in PostgreSQL (one
GROUPING SETS scan per view; the basis EXISTS on `line_allocation`), every figure and shape unchanged. The isolation gate's
allow-list names 0025's objects outside schema `offering`, as it names 0022–0024's; the analytics test
fixture declares the `approved` precondition; the offering gates run on the fresh database before the
browser suite.

Deployment reading (2026-10-21): the backfill runs in an environment as the on-demand Cloud Run job
`estimator-recalculate-open`, as the API's service account (the only database user holding
`estimator_app` with SET), not through the gate job, whose `postgres` user cannot `SET ROLE
estimator_app` on PostgreSQL 16. It is the "one-off `gcloud run jobs execute`-style command" of
TRD-V2-OPS-002 with the identity doc 10 §6 requires; no schedule, no grant change
(`handoff_v2/qa/deploy_rehearsal/`).

Connector reading (2026-10-21): `add_custom_line` joins the estimating tools (the REST custom-line
route as a tool), and `POST /revisions/{id}/try` takes any subset of its four settings, the rest
being the revision's own — the full body of TRD-V2-API-003 is still accepted unchanged.

### 49.4 Refinement 1 (product owner, 2026-10-20) — the open questions resolved

1. `overall_size` stays in `SettingsUpdate`; `update_settings` raises 422 `SIZE_IS_DERIVED` after `_revision_for(write=True)`, so the refusal order is 403 → 409 → 422 and the two non-owner probes stay unchanged.
2. Phase 0 = migration, R-1, R-2, the schema proofs; `validation.sql` unchanged. Phase 1 = the seed loader with V-A1, V-D1 and V-C1, one change.
3. No routed scope: Principal and Technical Director rows are still produced; their drivers are the first non-empty set of build lines → routed lines → all lines, split 1/n when the drivers total 0 h; non-blocking check `NO_ROUTED_SCOPE`; every stored row has ≥ 1 driver (ENG-007).
4. The Change Management row type is `Scoped hours, spread evenly` (Calc O87); the six rows of the golden file relabelled, no number changed (ENG-009).
5. Roles are matched by `lower(collapse_spaces(trim(role)))` against P36–P39 and the Solution Architect scope labels, no aliases, `snap_role` and `gsim.role` never rewritten (ENG-008).
6. Analytics: seven routes behind six tabs.
7. Publish timeout: no infrastructure change (the Cloud Run service timeout is unset, default 300 s); NFR-002 kept, a batch design proposed only if it fails.

Checked against the sources before accepting: Calc O87 reads "S2: scoped CM hours spread evenly across all weeks"; `estimates.py:767` calls `_revision_for(write=True)` first in `update_settings`; `infra/modules/estimator/main.tf` sets no service timeout (only the probe's `timeout_seconds = 3` and the jobs' 1800 s); Excel's `SUMIFS` (Calc E37) matches case-insensitively but does not trim — the API trims custom roles at the door (`estimates.py` `_trimmed`), so no workbook-representable input differs.

## 50. The staffing plan as the Estimate Scenario Tester lays it out, on Results and in the workbook (2026-10-21, built)

**Why.** The product owner, 2026-10-21, with the Estimate Scenario Tester (an HTML artifact) and a
picture of its "Staffing plan": "The labeling and branding of the role summary is not depicting what
it should, same to the exported full estimate excel. … properly implement the accurate labeling and
branding. Ensure the timelines reflect the rules." The instruction is the approval; it amends the
layout of document 12 §3 rows 6–8 and of TRD-V2-EXP-002's Staffing sheet. No figure, rule, role or
visibility rule changes.

**What the artifact defines, and what is taken.**

| The artifact | Here |
|---|---|
| Timeline bar: a segment a phase, sized by its weeks, coloured by phase, labelled with the phase name and "N wk"; Build reads "Sprints 1–N"; "Week 1 … Week N" below | Results §6 (`Timeline`), every phase with weeks |
| One matrix "Staffing plan · Hours per week by role": Role, Platform, HC, a column a week, Total | Results §7–8 (`StaffingPlan`) replaces the role summary and the week grid; the workbook's Staffing sheet |
| Two header rows: the phase over its weeks, the Build weeks one group a sprint ("Sprint 1", "Sprint 2" …), week numbers below in the phase's colour; a strong rule where a phase or a sprint begins | both |
| Phase palette (pre #D9D9D9, discovery #FFF2CC, sprint 0 and sprints #D9EAD3, UAT #FCE5CD, training #CFE2F3, go live #F4CCCC, post #D9D9D9), header #CFCFCF, a worked week #EEF5EC | `styles.css` `--ph-*`, `--plan-*`, `--cell-on`; `exports.py` `PHASE_FILL`, `PLAN_*` |
| Footer "Total hours", right-aligned in italics, per week and in total; a money row by week in thousands whose last cell is the total with contingency | "Total hours"; "Revenue by week" (last cell: the price with contingency); "Cost by week" for ADMIN and MARGIN_VIEWER |
| "Show cost" toggle, on by default; "Copy as table" (tab-separated, the week headers named "Sprint s wkN") | "Show rates and revenue" ("…, revenue and cost" for those who may see cost), on by default; "Copy as table" |
| Rows in the order Principal, Technical Director, Project Manager, Business Analyst, Solution Architect, build rows, the rest | already the engine's order (document 11 §8, `staffing.ROLE_ORDER`) |

**Labels kept from the system, not the artifact.** The artifact's "Cost" is hours × *bill* rate; here
that is **Revenue**, and **Cost** stays hours × cost rate, shown only to ADMIN and MARGIN_VIEWER and
omitted from everyone else's payload and workbook (TRD-V2-SEC-002). The artifact's "Show roles with no
hours" is not offered: the rules drop a row with no hours (step F, document 11 §8), so there is none to
show. The row type and the priced-as role move to the role cell's hover text. The application's own
font and colours stay; the phase palette is the plan's.

**The timeline reflects the rules.** The payload gains `sprints`: the Build phase cut into sprints of
the rule set's `time.sprintLengthWeeks` (P2) from Build's first week (`full_estimate.sprints_of`, for a
stored run read from the run's own rule version). Results and the workbook head the Build weeks with
it, so a sprint boundary is the rule set's, never the screen's arithmetic; the Phases sheet lists the
sprints under the eight phases.

**The Staffing sheet (TRD-V2-EXP-002 as amended).** Rows 3–4 the two header rows (Role, Platform, HC,
Total, Bill rate, Revenue and — ADMIN and MARGIN_VIEWER — Cost rate, Cost span both); row 5 on the staffing
rows; then "Total hours" (`=SUM()` per week, Total, Revenue, Cost), "Revenue by week"
(`=SUMPRODUCT(week, bill rate)`, in thousands), "Revenue with X % contingency", and "Cost by week" for
those who may see cost. The "Type" column is dropped from the sheet (the artifact has none). Frozen at
D5. A group header whose longest word does not fit across its weeks (a one-week "Training & Prep")
widens its own week columns just enough (`group_header_width`), so a header wraps between words, never
inside one (product owner, 2026-10-21).

**Tests.** `test_v2_sprints.py` (the sprint cut follows P2); `test_v2_api_try_clear.py` API-015 (the
sheet's layout, groups, fills, formulas, and no cost for an estimator); e2e AC-048 (the sprint headers,
the timeline labels, the footer, the toggle), AC-054, AC-068, AC-069 unchanged in intent.

## 51. Results reads as a page, Analytics reads as a report; the offshore margin explained (2026-10-26, built)

**Why.** The product owner, 2026-10-26: Validate on Results "is just there with no functionality";
the hours tables should follow the timeline and the staffing plan; the headline "sounds so
robotic"; the Overview wants a subtitle and the sections want to be clickable; the Analytics area
is "dull and robotic — same graph structure, same dimension across all the tabs, the information
cannot be told at a glance and the insights are shallow": restructure it "like someone doing a
statistical analysis report with an explanation to every figure and a full insights card with
granular details", with other chart forms, and figures that "constantly train on themselves and
adjust as estimates surface". The instruction is the approval; it amends document 12 §3 (rows
1, 2 and the order of 5–8) and §5 (the content of every tab). No figure, rule or visibility rule
changes.

### 51.1 Results (document 12 §3 as amended)

| # | Section | Content |
|---|---|---|
| 1 | Workbar | "← Edit scope", "Full estimate", line count, Try changes, Export to Excel, New revision, My estimates. **Validate is removed**: the review flags it reported are on the lines themselves (`results-fixed-qty-{n}`) and the rules' checks are in the Overview; the endpoint stays for the connector's `validate_revision` |
| — | Section row | OVERVIEW · TIMELINE · STAFFING PLAN · HOURS BY PLATFORM · HOURS BY OFFERING · LINES — each a link to its section; every section heading is the same link (`section-{id}`, `nav-{id}`) |
| 2 | OVERVIEW | The headline leads with the figures and changes with them (`headlineFor`): the price, the scope, the platform carrying most of it (named when the scope spans more than one platform; its share when it carries 60 % or more), the staffed hours, the weeks and the contingency — "Here is your full estimate: $302,452.50 from 390 scope hours across 5 platforms, Financial Services Cloud leading with 210 — 1,190 staffed hours over 14 weeks, with 5 % contingency built in." Before a calculation it says what is waiting. The recap adds the staffing multiplier (staffed ÷ scope). Then the notices, the checks and the stat cards (unchanged) |
| 3 | TIMELINE | §50 |
| 4 | STAFFING PLAN | §50 |
| 5–6 | HOURS BY PLATFORM, HOURS BY PRODUCTISED OFFERING | unchanged, moved below the plan |
| 7 | LINES, provenance | unchanged |

### 51.2 Analytics as a statistical report (document 12 §5 as amended)

The seven routes, the filters, the measure, the CSVs and the statistical rules of Gate 4 are
unchanged; ANA-001..009 and AC-056..062 hold. Each route gains, additively:

- **`readings`** — the statistician's sentences, composed on the server from the route's own figures
  (never on the screen, which formats and never computes): what the store holds and the typical
  estimate (median, interquartile range), how concentrated the offerings are (the leader's share,
  the top three's, the Herfindahl–Hirschman index with its usual reading), the inside/outside
  split, the duration, the mix by size, complexity, location and risk, the latest month against
  the median month, the leading offering and its runner-up, where each offering is delivered, the
  trend or why none can be stated, the override rate and the commonest reason, the drift, the
  library coverage, the staffing multiplier, the correlation of scope with weeks (Pearson's r with
  the usual strength bands), revenue per scope hour, the margin (margin viewers).
- **overview**: `by_size`, `by_complexity`, `by_location`, `by_risk` (estimates, their share, the
  measure and its share, the price, the weeks as median and IQR, suppressed below n = 3; cost and
  margin for margin viewers), `by_month`, `month_stats` (the latest month against the median
  month), `concentration`, `scope_per_estimate`, `price_per_estimate`.
- **delivery**: `staffed_per_scope` (median, IQR, pooled), `correlation`, `by_complexity`,
  `margin_distribution` (margin viewers).
- **estimating-behaviour**: `override_summary` (Σ/Σ shares of the tiers and of the overrides).
- **insights**: each insight carries `detail` (the granular reading) and `evidence` (the rows it
  rests on, as a table); `silent` lists the rules that did not fire with the reason; `summary`
  says how many of the eight rules hold on the basis.

The screen: every tab opens with **What the figures say** (the readings), then the figures, each
with its own reading under it. The forms follow the data's job (the dataviz method): donuts for a
part-to-whole of few, well-separated slices (the mix by size, complexity, location and risk; inside
and outside the offerings; the tier split), columns for the estimates by month, a dot-range of
median and interquartile range for the weeks by size, complexity and location, stacked bars for
the offering by platform, the existing ranked bars, lines, scatter and tables. The Insights tab is
the report: the summary line, each insight numbered with its statement, its granular detail, its
evidence table and its rule, then the rules that did not fire and why. Test IDs added:
`analytics-readings`, `reading-{key}`, `viz-dim-{size|complexity|location|risk}`, `viz-months`,
`viz-weeks-by`, `viz-role-share`, `viz-rps-location`, `kpi-{multiplier|correlation|margin|lines|overridden|tiers|drift}`,
`insights-summary`, `insight-{id}-detail`, `insight-{id}-evidence`, `insights-silent`, `silent-{id}`.

**Plain words** (product owner, same day: "more like a plain report, not statistical jargon"). Every
sentence and label reads in everyday terms, the numbers unchanged: "a typical estimate" and "most
fall between a and b" for the median and the interquartile range; "stands well apart from the rest"
for an outlier beyond 1.5 × IQR; "the two move closely / fairly closely / only loosely together" for
Pearson's r; "the work is spread across many offerings / sits mostly with a few / is concentrated in
one or two" for the HHI bands; "over all estimates" for a pooled Σ/Σ rate; "under 3 estimates" for a
suppressed statistic; "hours changed the same way in most uses" for the drift rule; "times more than
chance" for lift; "how it is judged / it needs" for a rule and its threshold; "not reported yet, and
why" for the silent rules. The method itself (document 09 §8, the Gate 4 rules) is unchanged and the
API keeps its field names.

"The data constantly trains on itself" is met as the brief defines liveness (D23): every figure,
sentence and threshold test is computed from the store on each request, and every comparison is
against the store's own distribution (the median month, the median estimate, the quartiles), so
the baselines move as estimates are added or recalculated; the nightly jobs (drift, co-occurrence,
the scout) keep feeding the behaviour tab as before. No model is fitted and no figure is cached.

### 51.3 The delivery location and the margin — analysis, nothing built

The engine's location rule equals the workbook's (`Parameters!A55:C57` → Calc D37/D38): the lanes'
resource names change with the location and are priced from the rate card; no other row depends on
location. The workbook has no margin; (price − cost) ÷ price is a v2 addition (D22). Offshore raises
the build rows' own margin (Offshore Developer 66.7 % against Developer 58.7 % and Consultant 65.2 %)
but cuts their revenue by 61 %, so the blend is weighted towards the unchanged ratio roles
(Principal 56 %, Technical Director 56 %, Change Management Consultant 24 %); the overall percentage
therefore moves a point or two either way with the deal's build share (LT-01 60.8 → 61.5 %, T01
63.3 → 62.9 %, MS01 61.7 → 64.2 %) while gross profit in dollars always falls. Nearshore is highest
because Nearshore Config Specialist (72 %) takes the consultant lane. If offshore is meant to raise
the margin, the rule set or the rate card would change — a location-mapped PM (Offshore PM exists in
the card unused), the consultant lane's offshore resource, or the CM rate — through the Admin Console
publish flow; none of that is decided here.

## 52. The estimating model refined: shared roles on the weekly build load, gates before a full estimate, a described estimate, an export that recalculates (2026-11-16, amended 2026-11-17, proposed)

**Why.** The product owner, 2026-11-16, after a review of the rules chat, the Estimate Scenario
Tester, `Estimating_Rule_Model.xlsx`, the five-file rules package and this repository: the shared
roles "build on the wrong rule"; a scope with no build hours "should not get a 10 week project" and
"empty scope should not be billed"; custom scope items must not reach the full estimate without
hours and a role; the full estimate is shown without contingency until a box is ticked; the last
table on Results gives way to a description of how the estimate was produced and to checks like
the tester's; the export must hold formulas; Preview and Calculate must use the same hours; the
Codex findings are fixed. This section is the plan. Nothing in it is built.

### 52.1 What was established first

- The engine reproduces the workbook. On 3,000 random scenarios with clean inputs the app engine
  and the package's reference engine give identical grids and prices; the package's cases T01–T09
  are already G-T01..G-T09 here. The workbook, recalculated in LibreOffice (not Excel) on 42
  scenarios, and the tester, driven in a browser, agree with the engine on every rule below.
- No prototype logic runs. One engine (`backend/app/engine`), three callers (Calculate, Try
  changes, the publish preview). The prototype appears only in worksheet-import matching, in the
  seeding of PROPOSED links, and in an inactive rule-set row.
- The seven placeholder parameters (P6, P10, P17, P18, P19–P21) were invented in the rules chat as
  stand-ins (its pages 5, 11 and 17). They are the workbook's values and they stand.

### 52.2 Order of authority for this section

The workbook stays the rule authority (D-AUTH) and **the workbook file is not changed** (the
owner, 2026-11-17: "there is no rule change in excel"). A behaviour in the workbook stands; a rule
that is not in the workbook is not built. The application departs from the workbook in two places
only, both approved, both made in the application and recorded as departures in document 11:
the base of the shared roles (52.3) and the gates, which decide whether an estimate is produced at
all (52.4). A hand adjustment of the staffing plan (52.16) is the estimator's own change on top of
what the rules produced; it is not a rule.

Workbook behaviours reviewed and kept as they are: the builder ladder (1 builder to 4 sprints, 2
from 3 to 6, 3 from 6); full-time people first and one "(additional)" part-timer for the weeks
needed; the part-timer's post-build hours when it is staffed in the final sprint, gap week
included; the post-build share banded (P3–P5); Change Management spread evenly and capped at P5;
the Data Architect assessment at P16 a week from Discovery week 1 (the workbook marks it "rule
under review"); no Solution Architect for MuleSoft; nearest rounding and the lane shortfall it can
leave. The rules add people only on build lanes; every other role is one person capped at P5.

### 52.3 The shared roles: 25 % of the weekly build load (approved 2026-11-16)

**Today** (Calc rows 77–86): weekly = Band(pct × base hours ÷ span weeks).
**From this section:** weekly = Band(pct × weekly build load), flat across the same span.

- *Weekly build load* = the hours staffed on build rows in the first Build week, when every builder
  is on: Σ over lanes of (F37 × G37 + I37), Calc rows 37–48.

| Role | Base | Span (unchanged) | Condition (unchanged) |
|---|---|---|---|
| Project Manager (row 78) | weekly build load, all lanes | week 1 → end | build hours > 0 |
| Business Analyst Consultant (row 77) | weekly build load, all lanes | week 1 → end | build hours > 0 |
| Solution Architect (rows 79–84) | that platform's weekly build load | week 1 → end | platform ≠ P40 and platform build hours ≥ P10 |
| Offshore QA (row 85) | weekly build load, all lanes | Build start → end | role tier ≥ Medium |
| Data Architect, MuleSoft (row 86) | the MuleSoft Developer lane's weekly load | Build start → end | that lane exists |

P7–P9, P11 and P12 keep their values and their meaning as percentages; P10 stays the platform
minimum.

**Rounding of the shared roles: the nearest of 10, 20 or 40 hours** (the owner, 2026-11-17:
"similar to the old rules"). For these five rows only, Band is replaced by the nearest of the
three values, a tie going up, as Sam put it in the rules chat ("14 rounds down to 10, 15 or 16
and above goes to 20"): up to 14.99 gives 10, from 15 to 29.99 gives 20, 30 and above gives 40.
Every other row keeps the workbook's Band (P3–P5). The three values are a new rule-set parameter,
`ratioRoles.bands`, published through the Admin Console; no number is written into the engine.
This is the second point at which the shared roles depart from the workbook, and it is recorded
with the first. One consequence to know: a shared role is never below 10 hours a week, where the
workbook's minimum is 5, so the smallest estimates carry more of them. Change Management (row 87), the Data
Architect assessment (row 88) and the fixed roles (rows 89–90) do not change. Decision D12 (a
platform's Solution Architect row = the larger of its share and its scoped hours) stays, with the
share computed on the new base. **Superseded 2026-11-18 (§53.9 answer 9): decision D12 is removed.
A Solution Architect comes only from the share.**

Worked example, the workbook's own pre-loaded one (one platform, Developer 320 h, Consultant
160 h, Medium, Low risk, Onshore): weekly build load 40 + 20 = 60; 25 % = 15, which rounds up to
20. Each shared role moves from 5 to 20 h a week.

Accepted consequences, put to the owner before approval: staffed hours rise against build hours,
most on small estimates; and the price can fall for one more hour of scope at more points than
today, because an added sprint lowers each builder's weekly rate and the shared roles now follow
it. The figures first quoted to the owner were measured with the workbook's rounding; §53.2 gives
them again with the 10 / 20 / 40 rounding.

**How it is carried** (the owner, 2026-11-17: existing estimates are recalculated and the old
configuration is removed; the workbook is not changed).
- **One formula.** The engine computes the shared roles on the weekly build load only. The
  hours-over-the-span base is removed from the engine and from the tests.
- **The workbook is untouched**, file and checksum. Document 11 §7.2 and §7.3 state the
  application's base beside the workbook's rows 77–86 and name this as the one rule that departs
  from them.
- **One golden file.** `handoff_v2/tests/v2_golden_expected.json` is regenerated. Every figure the
  workbook still governs (the timeline, the build lanes, Change Management, the Data Architect
  assessment, the fixed roles) is taken from the workbook as before. The shared-role rows, and the
  totals that contain them, cannot come from the workbook; they are worked from the wording of
  this section by a calculation that shares no code with the engine (52.12).
- **One new parameter.** `ratioRoles.bands` (10, 20, 40) is added to the rule set and published
  through the Admin Console as a new version; every other parameter keeps its value.
- **Every existing estimate is recalculated** when the release is deployed (52.11).

### 52.4 Gates before a full estimate exists (approved 2026-11-16)

If a gate fails, Calculate, Try changes and validate return no timeline, no staffing plan and no
price, and name the lines to fix.

| Gate | Rule | Where it comes from |
|---|---|---|
| G1 | Every line has a role and resolved hours above zero. A custom line also has a platform and a name that is not a placeholder ("NEW", "Unnamed item") | the owner |
| G2 | Every line's role is one the rule set recognises: P36–P39 and `staffing.solutionArchitectScopeLabels` | workbook: "Unmapped hours (must be 0)" |
| G3 | Every build line's platform is in `platforms.canonical` after normalisation; a blank platform is unmapped | workbook: "Unmapped hours (must be 0)" |
| G4 | The estimate has build hours (a Developer or Consultant lane) | the owner |
| G5 | Complexity, risk, new logo and location were chosen for this estimate | the owner |

- **G4 against the files.** The workbook, the tester and the package all return a 10-week project
  with 50 Principal hours for a scope with no build hours: Build is guarded by `H_Max = 0`, the
  other phases and Calc I89 are not. The workbook is left as it is; the gate is the application's,
  and with it the application never asks for that result. The files hold no rule for a scope of Change Management or Data Architect hours only, so none is
  built: such a scope stops at G4.
- **Solution Architect and Architect on scope lines** (confirmed 2026-11-16: "treat them as it
  does today"). The master carries 21 Marketing Cloud items with the role Solution Architect and
  2 Agentforce items with the role Architect. They keep D12 and pass G2. No rule is added to the
  workbook for them.
  **Superseded 2026-11-18 (§53.9 answer 9).** The owner: "Follow the files but ensure to inform the
  person estimating of this decision and why and the outcome so that they can change the roles."
  The files (the rule workbook's Scope tab; the rules specification §4 and D10; the reference
  engine) count four scope roles: Developer, Consultant, Change Management Consultant and Data
  Architect. Any other role is "Excluded from every calculation. Raises UNMAPPED_ROLE", and a
  warning never stops the calculation. So decision D12 is removed completely: there is no scoped
  term, no `pool:sa` route and no `staffing.solutionArchitectScopeLabels`. A Solution Architect
  comes only from the share of §52.3, for each platform whose build hours reach the minimum, never
  MuleSoft. A scope line whose role is one the library carries and the rules do not count (today
  Solution Architect and Architect) passes G2, its hours are in no calculation, and the estimator
  is told on the line, in a bar above the lines, in a check of the full estimate, in the
  description and in the export: what was left out, why, how many hours, and what to do. G2 still
  fails for a role the library does not carry.
- **This amends decision D24** ("checks never block") for these five conditions only. Every
  other check still reports and never blocks.
- **Where the gates live.** In the calculation module, before the engine is called, not in the
  engine. The engine's contract and its golden cases (G-UNK, G-7P and ENG-007 among them) are
  unchanged; what changes is that the application no longer asks the engine to price a scope that
  fails a gate. A blank platform is reported as `BLANK_PLATFORM`.
- **G5 is met** once the revision's owner has calculated it with the four settings chosen. A
  revision that was never calculated has not met it.
- **Publishing.** Every open revision is recalculated when a rule set or rate card is published.
  One that fails a gate cannot be priced: it is counted and listed in the publish summary, and its
  earlier full estimate is withdrawn (52.11).

### 52.5 The adjusting factors and what is no longer pre-filled

Each factor keeps exactly the workbook's effect: complexity feeds the role tier and, at High, adds
P28 UAT weeks; size is derived from build hours and feeds the role tier; the role tier sets the
fixed roles and switches Offshore QA on; risk sets the contingency percentage; new logo adds a
pre-kickoff week only with High complexity; location chooses the rate-card role of each build lane
and nothing else.

- The four deal settings are **chosen when the full estimate is produced**. The first Calculate of
  a revision carries all four; the screen shows them with nothing selected until then. The columns
  keep their database defaults (no DDL); the application never relies on them. Try changes is
  offered once the revision has a run.
- Size is shown only once a calculation has derived it.
- A custom line's role is a dropdown of the library roles with nothing pre-selected. Its hours are
  its own: no reason is asked.
- **A reason for adjusted library hours becomes optional** (the owner, 2026-11-17). The screen
  offers the field and accepts the adjustment without it. This amends the CLAUDE.md rule "an hours
  override without a reason is rejected" and removes the check `line_override_needs_reason`
  (52.11). The checks report how many adjusted lines carry no reason.
- The worksheet import no longer fills a blank role with "Consultant", a blank Level with Medium,
  a blank quantity with 1 or unreadable hours with 0. The row is kept and marked incomplete (G1).
- A library line added from the catalogue keeps Medium and quantity 1; it is adjusted when
  selected (the owner, 2026-11-16).
- Location: the Offshore map sends both lanes to "Offshore Developer", as the workbook confirms,
  so two rows carry one label; the row label gains the lane kind. One name, "Development team
  location", on the screen, in the export and in the connector.

### 52.6 Text matching (case and spacing)

The rule stays the one document 11 §3 states: a role or a platform is matched on
`lower(collapse_spaces(trim(text)))`, as Excel's `SUMIFS` matches case; platforms also through the
rule set's aliases. The package's §2.1 ("case-sensitive") and the tester's exact match are not
followed. Four places do not yet apply the rule and are fixed:

| # | Found | Fix |
|---|---|---|
| 1 | `platformLabels.mulesoft` is compared exactly. Saved as "Mulesoft" or with a trailing space it passes validation, and MuleSoft silently gains a Solution Architect and loses its Data Architect | compare through the same key; validation requires the label to resolve to a canonical platform |
| 2 | Two scope role labels, or two canonical platforms, that differ only in case pass validation | validation compares on the key; an alias may not collide with another platform's key |
| 3 | The import writes the worksheet's role text onto the line as typed, so "developer" and "Developer" total separately in hours by role | the import resolves the text to the library role on the key and stores the library's spelling; no match leaves the row incomplete (G1) |
| 4 | The exported workbook will use `SUMIFS`, which ignores case but not stray spaces | the Scope sheet carries the normalised platform and role the engine used |

Rate-card role names stay exact; publish validation already refuses a staffed role with no rate.

### 52.7 Contingency: produced without it until ticked

Risk and contingency stay tied and the risk control stays as it is today (Low, Medium, High with
P19–P21 beside them). The engine does not change: the revenue, the revenue with contingency and
both margins are already computed and stored with every run.

- A checkbox, **"Include contingency"**, the same for every estimator. Unticked, the full
  estimate is shown without contingency: the headline, the stat cards, the staffing plan's footer
  and the margin. Ticked, the page reads as it does today: the contingency amount at the risk
  level's percentage, the revenue with contingency and the margin with it.
- **The tick is saved with the estimate** (`estimate_revision.include_contingency`, false until
  ticked; 52.11). It does not enter the input hash: it changes what is shown, not what is
  calculated. Try changes follows it.
- **My Estimates shows the estimate as saved**: with contingency when it was saved ticked,
  without when it was not. The export's Summary and the connector follow the same field.
- **Margin.** The margin follows the box for every estimator: without contingency when unticked,
  with it when ticked. Cost and cost rates stay with ADMIN and MARGIN_VIEWER. This amends
  CLAUDE.md and TRD-V2-SEC-002, which today keep the margin before contingency to those two
  roles; the line in CLAUDE.md is changed with this section.
- The staffing table loses its "Revenue by week" and "Cost by week" rows, on Results and in the
  copy to the clipboard.

### 52.8 Results: the description and the checks in place of the lines-traced table

**Amended 2026-11-18 (§53.9 answer 13):** each entry's explanation is a short paragraph of two to five sentences
instead of one line (the owner: "just a bit of granular description needed to be added instead of one liners");
the entries themselves are unchanged.

The "Lines traced into the full estimate" table leaves Results. The trace is still computed,
stored and reconciled, and the export keeps its "Lines traced" sheet. In its place, in this order:

**1. How this estimate was produced.** One entry for each derived value (build hours, size, role
tier, builders, sprints, each phase, total weeks, contingency) and one for each staffing row,
saying in sentences what was produced and why. The staffing plan carries the numbers; the entries
carry the reasons. For the worked example: "One developer works full time through the build
because the development scope fills one person for the whole build; after the last sprint they
stay at half time until the project ends." Adjusted library lines are described the same way:
what was changed, in which direction, the reason as entered, and what the adjustments did to the
estimate as a whole (the engine run on the same lines without them).

How it is kept from stating anything the calculation did not produce:
- the engine writes a **fact record** with the run: for every derived value and every row, the
  rule that applied, the branch taken, the parameters read and the lines involved;
- the text is built from the fact record only, by fixed templates, so one run always reads the
  same; each entry links to the rows or lines it describes;
- **no language model is used** (the owner, 2026-11-17, after first asking for one). The
  description is written by the application itself, from the fact record, inside the service that
  already runs on Google Cloud. Nothing is sent to a model, no key is needed, and no estimate data
  leaves the application. The sentences are written to read as prose: several phrasings per rule
  and per branch, chosen by the facts of the run and never at random, so one run always reads the
  same.

The Analytics area is unchanged.

**2. Checks**, each always listed as OK or Check with one sentence, as the tester lists them,
beside the build-lane table (scoped, full-time, additional, post-build, allocated, variance):
every lane's scoped hours are covered (`LANE_SHORTFALL`); the Data Architect assessment fits
(`SCOPED_TRUNCATED`); no role exceeds the weekly maximum (`RATIO_CAPPED`); adjusted library lines
with no reason given, as a count; no fixed-estimate line has a quantity above 1; every staffed role has a bill
rate; MuleSoft Consultant hours drive no Data Architect (`MULESOFT_CONSULTANT`); the derived size;
line totals equal the estimate totals; calculated on the active rule set and rate card.

### 52.9 The export of the full estimate: Staffing, Summary and Phases in formulas

The owner confirms the exported workbook in Excel. Sheets: Scope, Parameters, Rates, Calc, Phases,
Staffing, Summary, Description, Lines traced.

- **Staffing** (the sheet that matters most).
  - Each week cell is a formula on its row's segments in Calc (as the rule workbook's Matrix!D6).
  - Across: row total = the sum of its weeks; row revenue = row total × bill rate; row cost = row
    total × cost rate (cost only where the reader may see it).
  - Down: "Total hours" under each week and under the total column; total revenue and total cost.
  - A week cell typed over by a reader moves its row total, its row revenue and cost, its week
    total, and through them the Summary. A cell adjusted in the application (52.16) is written as
    the adjusted number, shaded, with the rule's figure in a note.
  - No revenue-by-week or cost-by-week rows.
- **Phases.** Each phase's weeks by formula from Calc; start week = the previous end + 1; end week
  = start + weeks − 1; total weeks = the last end. The Build sprints follow the same way.
- **Summary.** Every figure a formula on the other sheets: scope and build hours, staffed hours,
  total weeks, revenue, the "Include contingency" cell with the contingency amount and the revenue
  with contingency, cost and both margins where the reader may see them, hours by role, by
  platform and by offering.
- **Scope.** Library hours by formula from the tier; resolved hours = adjusted hours if present,
  else library hours × quantity; the normalised platform and role (52.6).
- **Parameters, Rates.** The run's rule set and rate card. **Calc.** The rule workbook's formulas,
  with the shared roles on the application's base (52.3).
- **Guards.** Hours accept numbers of zero or more; roles and platforms come from lists; the gate
  results show on Summary. Spare lane rows and week columns past the current end, and the limit
  stated on the sheet.
- Cost rates and cost formulas are written only for ADMIN and MARGIN_VIEWER.

### 52.10 Defects fixed with this section

| # | Defect | Fix |
|---|---|---|
| 1 | Try changes, validate and the publish preview run on unrounded hours; Calculate rounds each line to 2 dp first. 97.56 h × 4.10 previews Small and calculates Medium | one figure everywhere: the line's resolved hours rounded as the line stores them, `numeric(10,2)`. A worksheet row's Total Hours is that figure, so the workbook's sum is unchanged |
| 2 | `rule_params.validate` accepts values the package's §16.2 refuses. Zero for P1, P2 or P16 raises a division error in the engine | each rule added, one test each: P1 > 0; P2 a whole number ≥ 1; P4 > 0; P5 ≤ P1; P16 > 0; phase weeks and thresholds whole numbers; P29 ≤ P31; ladder builders consecutive, a rung's maximum ≥ 1, the last rung open; labels distinct and non-empty |
| 3 | A fractional week setting is truncated by the timeline | refused at validation (row 2); the truncation removed |
| 4 | The build lanes are computed and discarded | stored with the run and shown (52.8) |
| 5 | The export holds values | 52.9 |
| 6 | The gates are reported as checks while the estimate still calculates | 52.4 |
| 7 | The import fills blanks | 52.5 |
| 8 | The MuleSoft label and the label-uniqueness checks | 52.6 |

### 52.11 Schema and data

**One migration, `0026`**, approved by the owner (2026-11-17), the table included.

| Object | Why |
|---|---|
| `estimate.calculation_result.lanes jsonb` | the build lanes of the run (52.8) |
| `estimate.calculation_result.fact_record jsonb` | the facts the description is built from (52.8) |
| `estimate.estimate_revision.include_contingency boolean NOT NULL DEFAULT false` | the saved tick (52.7) |
| `estimate.staffing_adjustment` (revision, row key, week, hours, who, when; one row per adjusted cell) | the estimator's adjustments to the staffing plan (52.16) |
| drop the check `line_override_needs_reason` on `estimate.estimate_line` | a reason for adjusted library hours is optional (52.5) |
| `handoff/database/validation.sql` section B check 4, and `EXPECTED_REJECTIONS` in `db/check_validation.py` | the check asserted that an override without a reason is refused; it is reversed to assert that it is **accepted**, and the count of expected rejections goes from 4 to 3. Approved by the owner, 2026-11-18: "An hours adjustment without a reason is accepted … it is an optional thing to do for record keeping" |

**Interconnected, as the owner requires.** Nothing new stands alone:
- `staffing_adjustment.revision_id` references `estimate.estimate_revision` and is removed with
  it; (revision, row key, week) is unique; hours are zero or more; the frozen-revision guard of
  migration 0022 covers the table, so a frozen revision's adjustments cannot change.
- A run records the adjustments it applied: the adjusted cells are part of its input hash and of
  its fact record, so a stored run can always be traced to the adjustments that shaped it.
- `staffing_row` and `role_allocation` of a run hold the adjusted figures; the rule's figures for
  the same rows are in the fact record of that run. Their sums reconcile with
  `calculation_result` and `line_allocation` exactly, as the reconciliation already demands.
- The lanes and the fact record live on the run's own result row, so they cannot outlive it or
  belong to another run.

Apart from the dropped check, no existing column, constraint, view or function changes;
`schema.sql` is not edited to make code easier.

**Existing estimates.** When the release is deployed every open revision is recalculated through
the existing recalculation path, one audit row each.
- A revision that passes the gates gets a new run; its screens, My Estimates and its export show
  that run only.
- A revision that fails a gate cannot be priced. Its earlier full estimate is withdrawn from
  Results, My Estimates, the export and the connector, which show instead what must be completed.
- No screen, list, export or connector shows a figure made on the earlier formula for an open
  revision.

**What is removed.** The hours-over-the-span base and its tests; the pre-filled deal settings and
the import's filled blanks (52.5); the "Revenue by week" and "Cost by week" rows; the lines-traced
table on Results; `UNMAPPED_ROLE`, `UNKNOWN_PLATFORM` and `NO_ROUTED_SCOPE` as application checks
(they are gate results; the engine still names them); the references to the Estimate Scenario
Tester and the five-file package as models of the shared roles, in the documents.

**What is kept, because a rule or the database requires it.** The rule workbook. Stored runs and
their rows are never updated or deleted (the run-output trigger of migration 0025; the audit
trail); they stay as history and are not displayed for an open revision. A published rule set or
rate card is never edited or deleted. A frozen revision (submitted, approved or superseded) is
never recalculated or edited; it keeps its figures.

### 52.12 Tests and acceptance

Principles: (1) synthetic inputs only: no client name, estimate name or data taken from a real or
sample estimate; (2) an expected value never comes from the code under test: the recalculated
workbook where the workbook can express the case, otherwise worked by hand from the rule's wording
and written before the code; (3) each boundary just below, at and just above; (4) every gate,
validation rule and refusal is tested for refusing and for letting the nearest valid input
through; (5) properties on seeded random scopes where a rule holds for all inputs; (6) the
existing fixtures are audited and any taken from a real deal or export (the origin of `G-LT01*`
is to be established) is replaced by a synthetic equivalent.

| Area | Accepted when |
|---|---|
| Shared roles | for random scopes each shared role's weekly hours = Band(pct × its base), flat across its span; in the golden file every figure the workbook governs equals the recalculated workbook, and the shared-role rows equal a calculation written from 52.3 that shares no code with the engine; the engine reproduces the file exactly |
| Staffing adjustments | an adjusted cell changes exactly its row's hours, revenue and cost, its week's total, and the estimate's hours, revenue, cost, contingency and both margins, each equal to the sum worked by hand; the rule's figure stays readable; clearing the adjustment restores the rule's figures to the cent; line totals still equal the estimate totals; a frozen revision refuses an adjustment; cost and cost rates keep their visibility |
| Boundaries | size at P17 and P18; ladder at 320/321 and 960/961 h; Solution Architect at P10; Band at a .5 tie |
| Gates | each gate alone: a minimal failing scope returns no timeline, staffing or price and names its lines; the one correction lets it through |
| One hours figure | for random fractional quantities Calculate, Try changes, validate and the publish preview return identical totals |
| Validation | every rule of 52.10 row 2 refuses its invalid value; no rule set that passes can raise in the engine on any random scope |
| Matching | case and spacing variants of every role and platform, and of the MuleSoft label, give identical output |
| Factors | location never changes hours or weeks; risk changes only contingency; size cannot be set; no factor has a value before it is chosen |
| Contingency | unticked: the figures and the margin shown are the stored ones without contingency; ticked: the stored ones with it; the same for every role; the tick survives a reload; My Estimates, the export and the connector show the estimate as saved; cost and cost rates still reach only ADMIN and MARGIN_VIEWER |
| Custom lines, import, reasons | a custom line is incomplete without a chosen role and hours above zero and asks for no reason; an import row with a blank role, Level, quantity or hours is marked incomplete and nothing is filled; a library line's hours are adjusted with and without a reason, both accepted, and the check counts those without |
| Description | every number, role, platform and phase in the text is in the run's fact record; every derived value and every staffing row has an entry; no entry names a rule or a branch that did not apply; one run always gives the same text; the application makes no call to any model or outside service to produce it |
| Existing estimates | after the publish, every open revision that passes the gates has a run on the new rule set; one that fails shows no price anywhere and lists what to complete; a frozen revision is unchanged |
| Reconciliation | row total = Σ weeks; estimate = Σ rows; line trace = estimate, as today |
| Export | each golden case recalculated in a spreadsheet engine equals the engine on Staffing, Phases and Summary; a week cell typed over moves its row total, revenue and cost, its week total and Summary; an edited quantity, rate and parameter match the engine on the edited inputs; an estimate with adjustments exports the adjusted figures and the same totals as the screen |

`database/validation.sql` passes end to end on a fresh database; the suites of every touched
module pass; the change is recorded in `BUILD_LOG.md`.

### 52.13 Order of work and documents amended

1. Document 11 (§3, §7.2, §7.3, the departures of 52.2), document 09 (the gates, the margin rule,
   staffing adjustments), document 08 (D24 as amended, the decisions of this section), documents
   10, 12 and 13; CLAUDE.md (the margin line); the golden file regenerated (52.3).
2. The engine: the weekly-build-load base, the matching fixes, the fact record, the lanes;
   validation.
3. The gates, the one hours figure, the settings chosen at Calculate, the import and custom lines.
4. Migration `0026`; the saved tick; staffing adjustments; the description.
5. Results: the contingency checkbox, the adjustable staffing plan, the description, the checks
   and the lane table; My Estimates.
6. The export, confirmed by the owner in Excel.
7. Deployment: every open revision recalculated; `BUILD_LOG.md`.

The Estimate Scenario Tester and the five-file package are no longer models of the application on
the shared roles, the gates or text matching.

### 52.14 Decisions of 2026-11-17 and what remains with the owner

Decided: the checkbox is the same for every estimator (52.7); My Estimates shows the estimate as
saved (52.7); migration `0026`, first two columns (52.11); the rule workbook is not changed
(52.2); the export's Staffing, Summary and Phases sheets are in formulas and the owner confirms
the export in Excel (52.9); existing estimates are recalculated and the old configuration removed
(52.3, 52.11); no language model: the application writes the description itself (52.8); the
staffing plan can be adjusted in the application (52.16).

**"LT-01".** It is not an adjusting factor and it is not in the workbook. It is the name this
repository's own QA gave to a made-up test deal: ten lines on library scope items, 390 hours, no
client. It reaches no estimate. The golden cases built on it (G-LT01, G-LT01-OFF, G-LT01-NEAR,
G-LT01-HIGH, G-MS03) are synthetic, so they stay under 52.12 and are regenerated with the rest.

Also decided on 2026-11-17: the `staffing_adjustment` table; no reason on a staffing adjustment;
a reason for adjusted library hours optional; adjustments kept across a recalculation where their
row and week still exist; only rows the rules produced can be adjusted; no upper limit on an
adjusted week.

Remaining with the owner:
1. **The screens.** The proposed screens and an interactive prototype
   (`mockups/prototype.html`) are in `docs/design/2026-11-17_estimate_refinement/`; the owner
   found the screens good and asked for more interactivity and a fuller description, which the
   prototype shows.
2. **The export** is confirmed by the owner in Excel; here it can be recalculated in LibreOffice
   only.

### 52.15 Status

52.3, 52.4, 52.16 and migration `0026` approved by the product owner (2026-11-16, 2026-11-17).
52.5–52.11 are the owner's instructions of those two days. The screens and the interactive
prototype were approved on 2026-11-17 ("Approved, go ahead and write the comprehensive build
plan"). The build plan is §53. Nothing is built.

### 52.16 The staffing plan adjusted in the application (the owner, 2026-11-17)

The feedback: an estimate must still be adjustable after the rules have produced it, and a change
to the staffing plan must carry across hours, cost, revenue and margins.

- **What can be adjusted.** The weekly hours of any staffed row, on an editable revision, by its
  owner. No reason is asked for.
- **A whole row in one entry** (the owner, 2026-11-17: most roles carry the same hours across
  their weeks). Choosing a role offers "set to N hours a week for": the whole row, a phase, a run
  of weeks, or one week. "Back to the rules" restores the row. A single cell can still be typed
  into directly.
- **The page recalculates as the figure changes**: the row total and its revenue, each week's
  total, staffed hours, revenue, cost and margins. The screen shows figures only, never a formula.
  The export does the same through Excel formulas (52.9).
- **What it changes.** The row's hours, revenue and cost; the week's total; the estimate's
  staffed hours, revenue, cost, contingency and both margins. Everything is recomputed from the
  adjusted grid with the run's own rates: hours × bill rate, hours × cost rate, the contingency
  percentage on revenue.
- **The rules' figures stay visible.** An adjusted cell is marked and shows what the rules gave;
  the row and the estimate show the difference. One action clears a cell, a row or all
  adjustments and returns the rule's figures exactly.
- **The engine is not touched.** It still produces the plan from the rules. Adjustments are
  applied after it, in the calculation module, and the result is stored as a new run, so run
  output stays immutable and both the rule's and the adjusted figures are kept. The adjustments
  enter the input hash.
- **The line trace still adds up.** An adjusted row's difference is shared among the lines that
  drive the row in the same proportion as the row itself, so line totals equal estimate totals.
- **Description and checks.** The description names each adjusted row and what the adjustment did
  to the estimate. Checks gain "the staffing plan has hand adjustments" and report a role taken
  above the weekly maximum.
- **Visibility.** Cost, cost rates and margins follow 52.7; nothing new is shown to anyone.
- **Export.** Adjusted cells are written as numbers, shaded, with the rule's figure in a note; all
  totals stay formulas (52.9).

Decided by the owner, 2026-11-17:
1. **No reason or note** is asked for on a staffing adjustment.
2. **When the estimate is recalculated** (scope edited, a rule set or rate card published) an
   adjustment is kept where its row and week still exist, and dropped and listed where they do
   not.
3. **Only rows the rules produced** can be adjusted; a role cannot be added or a row removed. A
   row set to zero in every week drops out of the totals.
4. **No limit** on an adjusted week beyond zero or more; a value above the weekly maximum is
   reported by a check, not refused.

## 53. Build plan for the refined estimating model (2026-11-17, approved, not started)

**Why.** §52 says what changes; the owner approved its screens and asked for the comprehensive
build plan. This section is the order of work, the files, the tests written before the code, and
what each step is accepted on. Nothing here is built.

### 53.1 What is being built

| # | Change | Decided in |
|---|---|---|
| 1 | Shared roles on 25 % of the weekly build load, rounded to the nearest of 10, 20 or 40 | §52.3 |
| 2 | Five gates before a full estimate exists | §52.4 |
| 3 | Adjusting factors chosen when the full estimate is produced; no pre-filled values; a reason for adjusted library hours optional | §52.5 |
| 4 | Text matching fixes | §52.6 |
| 5 | Contingency shown only when ticked; the tick saved; the margin following it for every estimator | §52.7 |
| 6 | The description of how the estimate was produced, and the checks, on Results | §52.8 |
| 7 | An export whose Staffing, Phases and Summary sheets are formulas | §52.9 |
| 8 | The defects of §52.10 | §52.10 |
| 9 | Migration `0026`; every open estimate recalculated | §52.11 |
| 10 | The staffing plan adjustable by row, phase, run of weeks or cell | §52.16 |

The approved screens are `docs/design/2026-11-17_estimate_refinement/` (the prototype is the
reference for behaviour on Results, Scope lines, Adjusting factors, My Estimates and the export).

### 53.2 Measured before the build: the shared roles with 10 / 20 / 40

Run on the seeded rule set and rate card, a single Developer lane, Low complexity, Onshore.

| Build hours | Staffed hours today | Staffed hours after | Multiple of build hours after |
|---|---|---|---|
| 40 | 280 | 400 | 10.0 |
| 140 | 540 | 750 | 5.4 |
| 320 | 840 | 1,125 | 3.5 |
| 480 | 1,480 | 2,080 | 4.3 |
| 960 | 2,480 | 3,430 | 3.6 |
| 2,000 | 5,365 | 5,890 | 2.9 |

- The workbook's own example (Developer 320 h, Consultant 160 h, Medium) goes from 1,315 to 2,320
  staffed hours and from 298,275 to 527,625 revenue.
- One build hour staffs 335 hours (215 today), because no shared role can be below 10.
- **The price falls for one more hour of scope at 13 points between 1 and 3,000 hours**, and the
  falls are far larger than today: 718,300 at 2,881 hours, 615,150 at 2,401, 590,400 at 2,641,
  487,250 at 2,161. At those points one more hour adds a sprint, the weekly build load slips from
  120 to 110 hours, 25 % of it slips under 30, and every shared role halves from 40 to 20 for the
  whole project. Today's largest fall is 45,125.
- This is what the approved rule and rounding produce. It is built as approved unless the owner
  changes it (§53.9, point 1).

### 53.3 Rules of the build

- Tests first. For each package the tests of §53.5 are written and seen to fail before the code.
- Synthetic inputs only, expected values from a source that is not the code under test (§52.12).
- `database/validation.sql` passes end to end on a fresh database after every package.
- One package, one BUILD_LOG entry; a departure from this section goes back to the owner first.
- The engine stays a pure function. The gates, the adjustments and the saved tick live outside it.

### 53.4 Work packages, in order

**P0. Baseline.** `make db-gate` on a fresh database, the whole backend suite and the e2e suite,
recorded in BUILD_LOG as the starting point. Audit of fixtures for client-derived data; none is
expected (`G-LT01*` is the QA's own made-up deal, §52.14).

**P1. Documents and the rules of record.**
- `handoff_v2/docs/11_V2_ENGINE_SPEC.md`: §3 (the MuleSoft label through the key), §7.2 and §7.3
  (the weekly build load; the 10 / 20 / 40 rounding; both named as departures from Calc rows
  77–86), §11 (the fact record and the lanes in the output).
- `handoff_v2/docs/08_V2_BRD.md`: D24 amended; new decisions for the gates, the saved tick, the
  optional reason, staffing adjustments. `09`: the gates, the margin rule, the new endpoints.
  `10`: migration `0026`. `12`: the approved screens. `13`: the acceptance tests of §53.5.
- `CLAUDE.md`, three lines, on this section's approval: the margin follows the contingency tick
  for every estimator, cost and cost rates stay restricted; a reason for an hours override is
  optional; the staffing plan may be adjusted by hand after the engine.
- `docs/qa/DEVIATIONS.md`: the two departures of the shared roles from the workbook, and the
  gates, each with the test that enforces it.

**P2. The rule set and its validation.** `backend/app/rule_params.py`.
- New parameter `ratioRoles.bands` (three ascending positive numbers). Its source is a small
  checksummed file beside the workbook, `handoff/sources/estimating/shared_role_bands.json`,
  citing the owner's decision, read by `seed/load_estimating_rules.py`, so that no seed is
  hand-typed in code. On a deployed database it arrives as a new version published through the
  Admin Console.
- The validations of §52.10 row 2 and §52.6 rows 1–2.
- `frontend/src/screens/console/EstimatingRules.tsx` shows and edits the new parameter.

**P3. The engine.** `backend/app/engine/` (`staffing.py`, `core.py`, `normalise.py`, `trace.py`).
- The shared roles: base = the weekly build load (per platform for the Solution Architect, the
  MuleSoft Developer lane for its Data Architect); rounding = nearest band, a tie up; the spans and
  conditions unchanged; D12 on the new base (D12 removed 2026-11-18, §53.9 answer 9).
- The MuleSoft label through the key. The hours-over-the-span base removed.
- Output gains the lanes (already computed) and a **fact record**: for each derived value and each
  row, the rule, the branch, the parameters read and the driving lines.
- Expected values. `handoff_v2/qa/review/independent_engine.py` is extended first, from the
  wording of §52.3, for the shared roles; `handoff_v2/qa/parity/parity.py` keeps checking every
  other figure against the workbook; `handoff_v2/tests/v2_golden_expected.json` is regenerated
  from those two and the engine must reproduce it exactly.

**P4. Migration `0026`.** `db/migrations/0026_refined_estimate.sql` as §52.11: three columns, the
`estimate.staffing_adjustment` table with its foreign key, uniqueness, non-negative hours and the
frozen-revision trigger of 0022, and the dropped check `line_override_needs_reason`. Grants for
the application role as for the neighbouring tables. `make db-gate` proves it on a fresh database.

**P5. Calculation.** `backend/app/modules/calculation.py`, `full_estimate.py`, `snapshot.py`.
- The gates, evaluated before the engine; a failing revision returns the gate results and no
  full estimate.
- One hours figure for Calculate, Try changes, validate and the publish preview.
- The four settings carried by the first Calculate.
- Staffing adjustments applied after the engine; the adjusted grid priced with the run's rates;
  the line trace shared in the row's own proportions; the existing reconciliation kept.
- The input hash includes the adjustments; the lanes and the fact record stored with the result.
- The margin served to every estimator follows the saved tick; `visible_to` keeps cost and cost
  rates for ADMIN and MARGIN_VIEWER.
- `estimating_admin.py`: a publish recalculates every open revision, lists those that fail a
  gate, and keeps adjustments whose row and week still exist.

**P6. Lines and import.** `backend/app/modules/estimates.py`, `imports.py`, `complexity.py`.
- A custom line has no default role; its completeness is reported per field.
- The import resolves a role on the key to the library's spelling and fills no blank.
- An adjusted library line is saved with or without a reason.

**P7. API and connector.** `estimates.py`, `calculation.py`, `backend/app/mcp/tools.py`.
- Calculate takes the four settings; the revision payload carries the gate results, the saved
  tick, the adjustments, the lanes and the description.
- Endpoints to set, clear and list staffing adjustments (a row, a range of weeks, a cell).
- My Estimates returns the estimate as saved.
- The connector's tools follow; `make openapi-check` passes.

**P8. The description.** `backend/app/modules/describe.py` (new): templates that turn the fact
record into the entries of the approved prototype, one per derived value and per row, each with
its inputs, rule, arithmetic and what would change it; adjusted rows and adjusted library lines
named. No model is called.

**P9. The screens.** `frontend/src/screens/Workspace.tsx`, `Results.tsx`, `MyEstimates.tsx`,
`styles.css`.
- Workspace: incomplete lines first with the missing fields marked; the role dropdown with nothing
  chosen; the optional reason; the gate message.
- The adjusting factors at the full-estimate step, nothing pre-selected.
- Results: the contingency checkbox; the staffing plan editable by row, phase, run of weeks and
  cell, with totals recalculating as a figure changes and saved on confirmation; the description;
  the checks and the lane table; the by-week rows and the lines-traced table removed.
- My Estimates: the saved figure, the contingency state, adjusted and to-complete states.

**P10. The export.** `backend/app/modules/exports.py`.
- Sheets Scope, Parameters, Rates, Calc, Phases, Staffing, Summary, Description, Lines traced, as
  §52.9, with the shared roles on the application's base in Calc.
- Every formula is written **with its calculated value**, so the workbook also reads correctly in
  a viewer that does not calculate. `openpyxl` cannot do that; `XlsxWriter` can (approved, §53.9).
- **Every estimate export is this workbook**: there is no export left that holds plain numbers
  where a formula belongs, including the export of an estimate that has not been calculated.
- `handoff_v2/qa/export/recalc.py` (new): recalculates an export in LibreOffice and compares
  Staffing, Phases and Summary with the engine. The owner confirms one export in Excel.

**P11. Release.** Version 2.1.0. Development first: migration, the new rule-set version published
through the Admin Console, every open revision recalculated, the publish summary kept. The
e2e walk on a synthetic estimate replaces `qa_lt01.spec.ts` screenshots. BUILD_LOG, then Staging
and Production on the owner's word.

### 53.5 Tests, written before the code

| Package | Test file | What it proves |
|---|---|---|
| P2 | `backend/tests/test_v2_publish.py`, `test_engine_params.py` | each validation refuses its invalid value; no accepted rule set can raise in the engine on a random scope; bands ascending and positive |
| P3 | `test_engine_golden.py`, `test_engine_properties.py`, `test_engine_edge_cases.py`, `test_engine_no_constants.py` | the regenerated golden file exactly; shared role = nearest band of pct × its base, flat; ties up at 15 and 30; case and spacing variants identical; no rule number in the package |
| P4 | `test_migration_0026.py` (new), `make db-gate` | columns, keys, the trigger on a frozen revision, the dropped check |
| P5 | `test_calculation.py`, `test_v2_api.py`, `test_v2_api_try_clear.py`, `test_v2_visibility.py`, `test_staffing_adjustments.py` (new), `test_gates.py` (new) | each gate alone; one hours figure on fractional quantities; adjustments carried to hours, revenue, cost, contingency and margins to the cent; cleared adjustments restore the rule's figures; reconciliation; who sees what |
| P6 | `test_import_export.py`, `test_estimates.py` | no blank filled; role resolved on the key; a reason optional |
| P7 | `test_mcp_contract.py`, `make openapi-check` | the contract as documented |
| P8 | `test_description.py` (new) | every number, role, platform and phase in the text is in the fact record; every value and row has an entry; one run, one text |
| P9 | `e2e/tests/acceptance.spec.ts`, `refinement.spec.ts` (new) | the approved screens' behaviour, on a synthetic estimate |
| P10 | `test_import_export.py`, `handoff_v2/qa/export/recalc.py` | formulas present with values in every export state (calculated, adjusted, not yet calculated); no total, revenue, cost or margin cell holds a typed number; recalculated export equals the engine; a typed-over week moves its row, column and Summary |
| P11 | `test_v2_backfill.py`, `test_v2_publish.py` | every open revision recalculated or listed; frozen revisions untouched |

### 53.6 Definition of done, for each package and for the whole

`database/validation.sql` passes on a fresh database; the touched module's suite and the full
backend suite pass; the e2e suite passes; no rule of CLAUDE.md as amended is violated; the change
is in BUILD_LOG with the commands run and their results. For the whole: the owner has confirmed
an export in Excel and walked the screens in Development.

### 53.7 What depends on what

P1 → P2 → P3 → P4 → P5 → (P6, P7, P8 together) → P9 → P10 → P11. P8 needs the fact record of P3;
P9 needs P7 and P8; P10 needs P5.

### 53.8 Not in this build

A language model; any change to the rule workbook; adding or removing a staffed role by hand; a
second person on a shared role; changes to Analytics beyond the figures it already reads; the
Data Architect assessment rule; the size thresholds and the contingency values.

### 53.9 The owner's answers (2026-11-17)

1. **The rounding stays 10, 20 and 40**, with the consequences of §53.2 known.
2. **Every exported estimate carries its formulas.** Today an exported file holds plain numbers,
   so anyone who edits it must recalculate by hand. From this build every estimate export is the
   formula workbook of §52.9, whatever the state of the estimate: calculated, calculated with hand
   adjustments, or saved but not yet calculated (its Scope sheet and totals in formulas, the other
   sheets saying what must be completed). `XlsxWriter` is approved for it. Files exported before
   the build stay as they were stored; exporting again gives the formula workbook.
3. **`shared_role_bands.json`** approved as the checksummed source of the three values.
4. **CLAUDE.md** is amended in P1: the margin is shown without contingency and changes with it
   when the box is ticked, for every estimator, while cost and cost rates stay with ADMIN and
   MARGIN_VIEWER; a reason for adjusted hours is optional; the staffing plan may be adjusted by
   hand after the engine has produced it.

**Further answers of the owner, 2026-11-18** (relayed by the coordinator; built as package P10b, before P11).

5. **A column for "not chosen": migration 0027 approved.** `estimate.estimate_line.to_confirm text[]`,
   nullable, its members limited to `level` and `quantity`. A worksheet row that names a library item
   and leaves the Level or the quantity blank sets it; a line update that sets the Level or the
   quantity clears that member, at any value, the one the column already holds included; a new
   revision's copy carries it; clearing the adjusted hours does not clear it. Gate G1 reads the
   column and nothing else. The reading from the event log built with the review fixes of P6 is
   removed, with its marker on the `LINE_ADDED` event. `handoff/database/schema.sql` is not edited.
6. **Superseded the same day by answer 9.** **A Solution Architect from scoped hours is on the same weekly values as every other shared
   role.** The owner: "For a role as solution architect, that comes from build hours, please
   establish it in a consistent way with the rest. If the rule says 10/20/40, maintain that across."
   The scoped term of D12 (scoped hours ÷ total weeks) is rounded to the nearest of
   `ratioRoles.bands`, a tie going up, as the share is, and no longer to the workbook's Band of
   step 5. The row is still the larger of the share and the scoped term. This amends, for the
   rounding only, the earlier answer that a scoped Architect is treated as today. The golden and
   edge-case expectations are regenerated by QA from its independent calculation.
7. **The staffing grid stays as built**: it scrolls inside its panel.
8. **The adjusting factors are a pop-up** that opens when the estimator proceeds to the full
   estimate, with nothing preselected, and no estimate is produced until the four are chosen. This
   holds on every way in. The other differences from the prototype reported with P9 are accepted.
9. **Scope lines with the role Solution Architect or Architect follow the files** (2026-11-18, later
   the same day; it replaces answer 6 and the answer of 2026-11-16 in §52.4, "treat them as it does
   today"). The owner: "Follow the files but ensure to inform the person estimating of this decision
   and why and the outcome so that they can change the roles." Decision D12 is removed: see the
   paragraph "Solution Architect and Architect on scope lines" of §52.4 for the rule. The estimator
   is informed in the workspace (on the line and in a bar), on Results (a check in the server's list
   and a sentence in the description) and in the export (the check on Summary, the line marked on
   Scope and on Lines traced). Percentages and role names in those texts are read from the rule set.
   The golden and edge-case expectations are regenerated by QA.

**Rulings for the release (the coordinator, 2026-11-18; QA review of P10b, finding U1), built in P11.**

10. **An upgraded database: no calculation and no shown full estimate under the earlier rules.** By
    §52.4 and §52.11 ("existing estimates get recalculated and remove any old configurations"): a
    published rule set that lacks a setting the rules need (`ratioRoles.bands`) or carries one they
    no longer have (`staffing.solutionArchitectScopeLabels`, or any other removed key) is treated as
    needing publishing. Calculate, Try changes, the rate-card publish and the recalculation command
    return 409 `RULES_NEED_PUBLISHING` on it. A full estimate of an open revision that was produced
    under such a rule set, or by a release before 2.1.0, is withdrawn (`RULES_SUPERSEDED`) and shown
    as not produced until the estimate is recalculated after the new set is published. The marker
    needs no DDL: the run's own rule set is read, and a run of an earlier release is known by having
    no fact record. A frozen revision keeps the figures it was calculated on. A draft made from such
    a set does not carry the removed setting on. The runbook states the window between the
    deployment and the publish (RUNBOOK.md §2b).
11. **Wording** (QA review of P10b, F2, F3): the scope total says the part that is not in the
    estimate beside or beneath the figure, in the workspace and on the export's Summary; the
    sentence on where a Solution Architect comes from is given only where a line left out names
    that role.

**The owner, 2026-11-18 (later the same day; built as package P12, after release 2.1.0).**

12. **The role of a library line is chosen on the estimate, never in the library.** The owner: "The
    estimator cannot change the role in the library line but during the estimation upfront it can. Do
    not replace the library items at all cost." This picks option (a) of the three reported with
    answer 9 and **approves migration 0028**. Options (b) (replace the line with a custom one) and (c)
    (as built) are ruled out.
    - Migration 0028: `estimate.estimate_line.chosen_role`, nullable, a foreign key to `gsim.role`, only
      on a library line, and only when it differs from the snapshot's role (NULL means "the library's
      role"). The 13-field snapshot keeps the library's role untouched; `gsim.scope_item` is never
      written. The frozen-revision guard covers the column; a revision's copy carries it. The event
      vocabulary gains `LINE_ROLE_CHOSEN` (the same widening as 0018's).
    - The role in effect, in every calculation, is `chosen_role` when set, else the snapshot's role:
      the engine, the gates, the description, the checks (UNMAPPED_ROLE follows it), the export (Scope
      shows the library role and the role used; the formulas read the role used), the connector, and
      the notice's "what to do", which becomes "change the role on the line".
    - "Upfront": the role may be chosen when a library line is added, and changed on the line while
      the revision is open. The choice offers the rule set's four scope roles, read from the rule set,
      and "Library role (<name>)" to go back. No reason is asked; the change is an event. The screen
      shows the library role beside the role used.
    - The Analytics page is not changed. Every database object and query that reads a line's role is
      listed in BUILD_LOG with whether it should follow the role in effect; no object of `schema.sql`
      is replaced.
    - The worksheet import is not changed; whether a worksheet's own role should become `chosen_role`
      is an open question for the owner.

13. **A more granular explanation in each entry of the description** (the owner, 2026-11-18; package P13, part of
    release 2.1.0). The owner first: "The estimate explanation needs to give a much more granular explanation. The
    prototype has a very shallow description." Then, narrowing it: "The per scope by line is not necessary, the
    current description is okay, just a bit of granular description needed to be added instead of one liners."
    So the description keeps its entries, keys, groups and layout on the screen and in the export. Only each entry's
    explanation changes: from a line to a short paragraph of two to five sentences that says in plain words what the
    figure starts from, which rule applies and why it applies here, each step in between, and what the result means
    for the project; words first, numbers only where they carry a step. The Rule, Arithmetic and What would change it
    rows stay as they are and the paragraph does not repeat them. It is still written by the application from the
    fact record and the run, with no language model, every number traceable, true on every branch, with no cost text
    for an estimator who may not see cost. A scope table, entries split per row or phase, factor alternatives and a
    totals reconciliation are not built.

14. **The rules come from the code at deploy; the Admin Console stays as it was** (the owner, 2026-11-18, after release
    2.1.0 reached Development; release 2.1.1). The owner: "The rules were supposed to be in the code not adjustable
    within the admin console. the admin console has to remain the way it use to be before. now i cannot even test the
    estimates. the rules are in the engine not in the app." This replaces the manual publish of RUNBOOK §2b (steps 3 to
    5 of answer 10's window).
    - On every deploy `seed/load_estimating_rules.py` compares the active rule set with the rules built from the
      checksummed sources (`handoff/sources/estimating/`: the Estimating Rule Model workbook and
      `shared_role_bands.json`; no value typed by hand). When the active set does not satisfy the current parameter
      model, the loader publishes the next version itself (from v2.0.0: v2.1.0, change note "rules of release 2.1.0,
      from the checksummed sources") through the same publish path as the console: validated, one transaction, the
      published version never edited, every open revision that passes the gates recalculated, frozen revisions
      untouched. A second deploy writes nothing; a changed source aborts, as before; an active set that satisfies
      the model is left alone. The gate job's log says what was done.
    - The publish runs in the gate job, as the gate job's database user, as `repair_line_resolutions` already writes
      estimate data there; no `SET ROLE` is needed for it.
    - The Admin Console keeps its release 2.0.0 screens. Two lines differ, both reading a rule set's dotted block
      (`ratioRoles.bands`) by its path: its read-only display, without which the block shows nothing, and its value
      in the draft editor, without which "Edit as draft" opens the block empty and every save is refused (AC-064).
    - The workspace's list of incomplete lines becomes a count by what is missing, a "Show the lines" toggle with a
      compact list, and each line marked (the gates as answer 16 amends them).

15. **Every line is named by its scope details** (the owner, 2026-11-18; release 2.1.1). The owner: "there is no way
    an estimate will have a line with no name … the user either picks scope items, or imports them from an SDW or adds
    a custom scope item, … in each case they must have scope details which constitute the names." The cause, read
    through the connector from Development: the 165-line estimate came from a worksheet imported on release 2.0.0
    (76 rows matched the library, 89 did not). Its 89 rows held only the new-scope marker "NEW" in the Scope Item
    column; 2.0.0's import stripped the marker only when a dash followed it, so each line was named "NEW", a
    placeholder that G1 reports as needing a name (and the rows without readable hours as needing hours too). 2.1.0
    stripped the marker and left the name blank. The import also read only "Scope Item", "Level", "Quantity", a
    header with "hour" in it and a story under "story" + "name", so a worksheet heading its columns "Item",
    "Complexity", "Qty" or "Story" (QA's own fixture E4 in `test_pipeline_qa.py`) lost those cells.
    - A line's name is the first that is not blank and not a placeholder of the item (without the marker), the row's
      story, and its description, as the worksheet gives them (`app/line_name.py`; enforced by
      `backend/tests/test_worksheet_names.py`). Nothing is invented: a row marked "NEW" with neither keeps "NEW" and
      is reported. A line an earlier import left reads its story or description as its name; nothing is written.
    - The columns are recognised under the names worksheets use (`imports.ITEM_HEADERS` and its siblings); the hours
      are the row's total in the column the worksheet keeps it (Total Hours, Hours, the export's Resolved Hours; never
      Library Hours or a Level N Hours).
    - A row that is not scope (a total or subtotal, or a row with no item, story or description) is not imported;
      the import's answer lists it by sheet row (`rows_skipped`). A custom line with none of the three, left by an
      earlier import, stays in its revision (never deleted), is in no gate and no figure, and is counted once in the
      checks (LINES_WITHOUT_SCOPE_DETAILS).

16. **The refinement changes the numbers, not whether an estimate can be produced** (the owner, 2026-11-19; release
    2.1.1). AN AMENDMENT OF §52.4 AND DECISION D25. The owner: "the estimate issue was an error either in your code or
    how you interpreted my prompt. the changes were to impact the estimate only through the numbers not the errors i
    am seeing." An estimate that calculated on 2.0.0 calculates on 2.1.1; the refinement changes its figures (the
    shared roles, the removal of D12, the contingency handling, the description), not whether it is produced.
    - G1 no longer blocks. A line with no role, a blank or placeholder name, 0 hours, or a Level or quantity still to
      confirm is calculated as 2.0.0 calculated it: with its resolved hours, 0 if it has none, so it adds nothing. It
      is reported once in the checks as information (INCOMPLETE_LINES: a count by what is missing and the lines, for a
      "Show the lines" list), in the style of the other checks that never block. `to_confirm` and the per-line marking
      stay; they do not withhold the estimate.
    - G2 and G3 no longer block, because 2.0.0 did not refuse for them (release 2.0.0, commit 13948ec,
      `backend/app/engine/core.py` lines 66 to 73): a role that is none of the scope roles was routed `excluded` with
      the check UNMAPPED_ROLE, and a platform outside the rule set was calculated with the check UNKNOWN_PLATFORM.
      The engine does the same today; both checks are listed on Results.
    - G4 (build hours) and G5 (the four adjusting factors chosen) stay and block: they are the owner's decisions about
      the result itself. Results, My Estimates and the export show the full estimate whenever G4 and G5 pass; the
      withdrawn notice appears only for G4, G5 or the rules transition, which answer 14 ends at deploy. Enforced by
      `gates.BLOCKING_GATES` and `backend/tests/test_gates_inform.py`.
    - A blank quantity beside a stated total (QA review of 2.1.1, REVIEW_2_1_1.md; the owner: the changes affect the
      estimate only through the numbers the rules produce, and nothing is assumed silently). Release 2.0.0 took the
      quantity as 1 and kept the stated hours; 2.1.0 gave such a line 0 hours. Now the line keeps the worksheet's own
      total as its hours (quantity 1, the per-unit base equal to the total, exactly as 2.0.0 stored it) and its quantity
      is marked to confirm, as information only (INCOMPLETE_LINES lists it). Only a row with neither a quantity nor a
      stated total carries 0 hours. Nothing is invented: the total is the worksheet's figure. Enforced by
      `imports._commit_rows` and `backend/tests/test_worksheet_names.py`.
    - A blank Level beside a stated total on a library row, the same ruling (the coordinator for the owner, 2026-11-19:
      a stated total is the worksheet's own figure and is kept). Release 2.0.0 (13948ec, `imports.py`) read a blank
      Level as Medium (`DEFAULT_TIER`) and kept the total, adjusting the line, with the worksheet as its reason, where
      the total differed from the library's Medium hours × quantity. 2.1.1 stores it exactly so, and marks the Level to
      confirm as information (INCOMPLETE_LINES); the estimate calculates. Only a row with neither a Level, a quantity
      nor a stated total carries 0 hours.
    - The export names a line as the screens do (`line_name.name_in_effect`) on its Scope and Lines traced sheets, so a
      line 2.0.0 named "NEW" reads its story or description there too (QA review of 2.1.1, D1).

17. **The factors at Calculate; zero is a number; a worksheet's custom items keep their names and hours** (the owner,
    2026-11-19, after release 2.1.1 reached Development; release 2.1.2). The owner: "The adjusting factors should happen
    when proceeding to calculating the full estimate, not when designing the estimate lines. Also when importing from a
    SDW, the custom scope items should come with their names and hours. The scope item label becomes the name and the
    hours are auto keyed based on the scope definition worksheet. Zero is also a number for hours please."
    - The four adjusting factors are asked only when the estimator presses "Calculate full estimate" in the Workspace
      (or changes them from Results with Try changes). Nothing asks for them while lines are designed: no button at the
      top of the Workspace, none on the bar under the lines, no "factors to choose" anywhere, nothing about factors on
      My Estimates. The server keeps G5 (no full estimate without the four), but G5 is not reported as a problem until
      the estimator calculates: the screens and the estimate list leave it out.
    - Zero is a number. A line with 0 hours is complete: it calculates as 0 and is not "incomplete" or "needs hours" in
      the gates, INCOMPLETE_LINES, the Workspace, Results, the export or the import's `missing`. "No hours" means only a
      blank or unreadable hours cell in a worksheet. A row with an explicit 0 imports as 0 with no flag (a library row's
      0 is the worksheet's figure, an adjustment with the worksheet as its reason); a blank hours cell is reported in the
      import's answer as information (`blank`). A line keeps no mark of it: a mark on the line would need a member
      `hours` in `estimate_line.to_confirm`, whose CHECK (migration 0027) admits only `level` and `quantity`, which is
      DDL and is not proposed here. A library row with a blank hours cell, a Level and a quantity takes the library's
      hours, as 2.0.0 did; with a blank Level or quantity as well it carries 0 hours until they are chosen.
    - Blank is not zero (the coordinator for the owner, the same day, QA's workbook 09): a line made from a blank or
      unreadable hours cell lists "hours" in its `missing`, as information only: it never blocks, calculates as 0 and
      is reported once in INCOMPLETE_LINES. A line with an explicit 0 lists nothing. No column records it: the import
      gives such a line 0 hours, adjusted, with a reason that begins "Incomplete worksheet row:"
      (`line_name.hours_blank`), and entering the hours clears it. Enforced by
      `test_worksheet_names.py::test_an_explicit_zero_imports_as_zero_and_a_blank_hours_cell_is_information`.
    - The worksheet's custom items (their names and hours from the worksheet, the scope item label) are NOT in 2.1.2.
      The owner re-scoped them the same day: "the app should be able to read the entire scope definition worksheet and
      intelligently extract the scope items from it including the custom scope items. On the descriptions, the scope
      items have their description, it is not the description of the worksheet. … [a fixed header list] will hardcode
      the SDW to a static type that has to abide with a specific structure … I need a dynamic well built application
      that is accurate and consistent while deterministic … not … an LLM API because it will produce different results
      per run." That is release 2.2.0, the worksheet reader (§54). No DDL (the proposed migration 0029 was discarded).
    - The owner declined migration 0029 (the label kept beside a library line's name): "The issue with the scope item
      label is minor, the scope item label does the same work as the scope item template … just configure the SDW to
      map the scope item label and other columns to their respective section in the app such that no information is
      lost." A library line keeps its template name; a custom line is named by its label; §54.10 maps every core column.
    - One exception, the worksheet's own layout (the coordinator, from the owner's real worksheet, structure only:
      Platform | Requirement ID | Requirement Name | Scope Item | Scope Item Label | Scope Item Description | Assumptions
      | Role | Level | Estimating Factor | Quantity | Total Hours | Boundary #). 2.0.0 never read Scope Item Label, so
      the 89 rows holding "NEW" in Scope Item were named "NEW". 2.1.2 reads that layout in the 2.1.1 parser: Scope Item
      Label is the name of a custom item (after the item without the marker, before the description); Scope Item
      Description its description; Level 1.0 / 2.0 read as tiers; 0 hours kept. Requirement ID and Name, and
      Boundary #, are recognised and not used (the owner's correction, §54). Enforced by `test_worksheet_names.py::test_the_worksheets_own_layout_lands_each_column_in_its_field`.

18. **The export is release 2.0.0's workbook, with formulas** (the owner, 2026-11-19; release 2.1.2). The owner: "the
    exported excel is not properly formatted and has so many unnecessary worksheets. The previous generated worksheet
    was okay; the only adjustment was to make it have the formulas such that if any adjustment is made, for example
    hours changed, the totals also get adjusted automatically." This replaces §52.9 and the P10 formula workbook.
    - Release 2.0.0's five sheets in its layout (b513bf0, `exports.py`): Full Estimate, Summary, Phases, Staffing and
      Lines traced; the title block, the teal header row, zebra rows, widths, number formats and amber flags. The
      Parameters, Rates, Calc and Description sheets are gone, and so are the "Revenue by week" and "Cost by week"
      rows. The contingency tick and the hand adjustments are shown as the application shows them.
    - Formulas, with no rules engine in Excel: a line's resolved hours are its adjusted hours where typed, else its
      Level hours times its quantity, and the total is a SUM; a staffing row's total is a SUM of its weeks, its revenue
      its total times its bill rate (and its cost its total times its cost rate, for ADMIN and MARGIN_VIEWER only);
      each week's total and the grand totals are SUMs; the Phases' start and end weeks follow their weeks; the
      Summary's hours, revenue, contingency (revenue times the contingency % cell), revenue with contingency, the price
      (following the "Include contingency" Yes/No cell) and the margins are formulas on those sheets; Lines traced's
      totals are SUMs. Every formula carries its value. A plain estimator's file holds no cost and no cost formula; its
      margins are the application's values.
19. **The adjusting factors pop up after "Proceed to full estimate", as in release 2.0.0** (the owner, 2026-11-19;
    release 2.1.2). The owner: "adjusting factors used to have its pop up page after proceeding with full estimate before
    generating the full estimate. That is how it should be." This revises the first point of answer 17.
    - Release 2.0.0's flow is restored (b513bf0, `Workspace.tsx`): the button at the top of the Workspace
      (`proceed-top`, "Proceed to full estimate →") and the bottom bar's (`calculate`, "Proceed to full estimate →",
      "Save & proceed →" with unsaved edits, and 2.0.0's wording beside it) each open the adjusting-factors pop-up. The
      full estimate is generated only by the pop-up's "Calculate full estimate".
    - Kept from the owner's earlier approvals: nothing is preselected in the pop-up, and its Calculate stays disabled
      until all four are chosen.
    - Still nothing else asks for the factors: no banner, no badge, no G5 problem while lines are edited (answer 17).

### 53.10 Status

Approved by the product owner on 2026-11-17, points 1–4 of §53.9 included. The build has not
started; it starts on the owner's word, with P0.

**2026-11-18: built.** Packages P0 to P11 are built on the branch, release 2.1.0 (`VERSION`). The
upgrade is rehearsed on a database of release 2.0.0 (`qa/release/`). Nothing is deployed: Development,
Staging and Production each on the owner's word, by RUNBOOK.md §2b. Open with the owner: a role of
its own for a library line on an estimate (§53.9 answer 9; three options reported), and the
confirmation of the export in Excel.

## 54. The worksheet reader: any layout, read by evidence, deterministic (2026-11-19, proposed for release 2.2.0)

The owner: "the app should be able to read the entire scope definition worksheet and intelligently extract the scope
items from it including the custom scope items. On the descriptions, the scope items have their description, it is not
the description of the worksheet. … [a fixed header list] will hardcode the SDW to a static type … I need a dynamic well
built application that is accurate and consistent while deterministic … not … an LLM API because it will produce
different results per run." It replaces `imports._parse_sdw` and the matching in `_import_worksheet`. No DDL.

The owner, correcting the grouping (2026-11-19), replacing the instruction that kept the grouping as the story: "The
story and requirements are not needed in the estimates, the others are, and that is why I need a robust app that can
synthesize what to pick and what not to." The estimate takes the core fields only. Grouping columns (Requirement ID /
Name, Story ID / Name, Epic / Feature and the like) and every other column outside the core (Boundary # included) are
recognised, so they are never taken for a name or a description, and are not written to the line: `story_name` stays
empty from an import and nothing is folded into the assumptions. The readout lists every column: a core field as
used; anything else as "recognised, not used in the estimate" with its kind, or "not recognised, not used".

The owner, on how worksheets vary (2026-11-19): "some scope definition worksheet comes with story id and story name, so
they vary but the consistent ones are the platform, scope item, scope item label, descriptions, assumptions, role,
level, estimating factor, hours, and quantity. That is the reason why I want a flexible and dynamic app." So the core
fields (platform, scope item, scope item label, description, assumptions, role, Level, estimating factor, hours,
quantity) are scored and tested strongly. The grouping columns vary (Requirement ID / Name, Story ID / Name, Epic,
Feature, …): the grouping is detected by evidence (an ID-like column and a name column whose values repeat over runs
of rows beside distinct items), whatever its headers say, and is not written to the line (the correction above).

**54.1 Read everything.** Every sheet, every cell, values as computed (`data_only`), merged ranges filled from their
anchor cell. A sheet is a grid of typed cells (text, number, blank). Nothing is read by position or by a fixed header.

**54.2 Find the tables.** A header band is one or two consecutive rows whose cells are mostly short text and whose
next rows are mostly data; two-line headers are joined column by column. Each band starts a table that runs until a run
of blank rows, the next header band or the sheet's end. Several tables and several sheets are read; a table with no
column that scores as an item or a description (54.3) is not a scope table and is listed as ignored.

**54.3 Column roles by evidence.** Each column gets a score for each field, from its values and its header together,
by fixed weights: platform (share of values equal to a rule-set platform or alias, after `engine.normalise`), library
item (share equal to a published template name, normalised), role (share equal to a `gsim.role` on the key), Level
(Low/Medium/High or 1/2/3), quantity (small positive numbers), hours (non-negative numbers, plus a bonus when a total
or subtotal row equals the sum of the rows above it), item name (short text, mostly distinct, one per row), item
description (the longest free text on the row), assumptions, story, estimating factor, scoping guidance and questions
(header evidence with text-length profiles). The header adds a fixed bonus where its words match the field's
vocabulary; content outweighs the header. Assignment is greedy by score, highest first, one field per column, ties
broken by column position then field order; a column below a minimum score is "not used". Same input, same result.

**54.3a The owner's worksheet, as measured (structure only).** Hours are mostly a formula, `=IF(K2="","",K2*12)`:
quantity × a per-unit figure. The reader takes the cached value, else evaluates that simple form (an IF on blank, a
cell reference times a constant) deterministically, and keeps the per-unit constant as the line's per-unit base. 51
rows are 0 by such a formula and are 0. "NEW" in the item column is the custom flag. Requirement ID and Name group
several items under one requirement: the reader recognises the grouping (a column whose values repeat over runs of
rows beside a distinct item name) and keeps it as the story. Trailing blank rows (to row 1000) are ignored.

**54.4 Rows by evidence.** A scope row has an item name or a description and is not a total, heading or blank. A total
or subtotal row is one whose label reads as a total, or whose hours equal the sum of the scope rows since the previous
total. A heading row has text in the first text column and nothing in the number columns; its text becomes the row
group (for example a platform or phase) for the rows under it where they have no platform of their own. Every row is
classified and listed: scope, total, heading, blank, note.

**54.5 Matching to the library.** Exact (platform and name), then normalised name, then a deterministic text
similarity on name plus description: scikit-learn TF-IDF (already a dependency) fitted on the published library with a
fixed, sorted vocabulary, no randomness, cosine similarity. At or above a match threshold the row is the library
item's line; below a lower threshold it is a custom item; between them, or when the best two scores are within a
fixed margin, the row is a near-tie shown for the estimator to confirm, never decided silently. The thresholds are
named constants, tested.

**54.6 Each line carries its own details.** A custom line takes the row's name, its own description (the item's, never
the worksheet's), hours as stated (0 is 0; blank stays blank and is reported), role, platform, Level, quantity,
assumptions, estimating factor, story, in the existing line fields. A library line keeps the library snapshot; the
row's own text goes to its deal fields. Nothing the worksheet does not give is filled.

**54.7 Shown, not hidden.** The import becomes two steps again for a worksheet the reader is not certain of: a preview
shows each table, each column's field with its confidence and evidence (for example "18 of 20 values are rule-set
platforms"), each row's classification, and each match with its score and the runner-up. The estimator can change a
column's field or a row's match, and confirms. A file read with every column above the confidence threshold and no
near-tie imports in one step, as today, and its reading is still listed.

**54.8 Tests.** QA builds an independent corpus of synthetic worksheets in many layouts, each with its expected
extraction (`handoff_v2/qa/sdw_corpus/`). The reader must reproduce each exactly; the same file imported twice, and the
file with its columns reordered or its sheets renamed, give identical lines. Unit tests for each scorer, the table
finder, the row classifier and the matcher's thresholds. Performance: a 2,000-row workbook within the import budget.

**54.9 Build order.** (1) the grid and table finder; (2) the column scorers and assignment; (3) the row classifier;
(4) the matcher; (5) the preview and confirm screens and endpoints; (6) the corpus and determinism tests, QA's corpus
first. Each step behind the existing import until the corpus passes.

**54.10 Where each worksheet value lands (the owner, 2026-11-19, declining migration 0029).** The owner: "The issue
with the scope item label is minor, the scope item label does the same work as the scope item template, they are the
same, there is no need to change the naming, just configure the SDW to map the scope item label and other columns to
their respective section in the app such that no information is lost." So a library line is named by its library
template, its snapshot untouched; a custom line is named by its Scope Item Label; and every core value of a row lands in
an existing line field that the app shows. No DDL (0029 stays unmerged on its local branch).

| Core column | Custom line: field | Library line: field | Workspace | Results | Export (Scope sheet) |
|---|---|---|---|---|---|
| Platform | `snap_platform` (the rule set's name for an alias) | `snap_platform` (the library's) | line header | hours by platform | Full Estimate: Platform |
| Scope Item | matching only; the name when there is no label | matching: the line is that item (`si_id`) | line name, SI_ID | – | SI_ID, Scope Item |
| Scope Item Label | `snap_template_name` (the line's name) | `story_name`, where it differs from the library's name | line name; library: "Scope Item Label" in Details | – | Full Estimate: Scope Item; library: Scope Item Label column |
| Scope Item Description | `snap_description` | `deal_assumptions` ("Scope Item Description: …"), where it differs from the library's | Details (custom); Adjust, assumptions (library) | – | Full Estimate: Description; Deal Assumptions |
| Assumptions | `snap_assumptions` and `deal_assumptions` | `deal_assumptions` | Adjust, assumptions | – | Deal Assumptions |
| Role | `snap_role` (the library's spelling) | the library's (`snap_role`); a different worksheet role is reported | line, role | staffing by role | Role, Role used |
| Level | `selected_complexity` | `selected_complexity` | line, Level | – | Complexity, Level |
| Estimating Factor | `snap_estimating_factor` | the library's | line, quantity label | – | Estimating Factor |
| Quantity | `quantity` | `quantity` | line, quantity | – | Quantity |
| Total Hours (0 is 0; blank lists "hours") | the per-unit base, hours ÷ quantity | `adjusted_hours` where it differs from the library's Level hours × quantity | line hours | scope and staffed hours | Adjusted Hours, Resolved Hours |
| Hours per unit (no total) | the per-unit base | `adjusted_hours`, per-unit × quantity, where it differs | line hours | as above | as above |
| New? flag | marks the row a custom item | – | – | – | – |

Not used, and listed so in the import's readout: grouping columns (Requirement ID / Name, Story ID / Name, Epic,
Feature, Area, Phase) and other columns outside the core (Boundary #, a library group, an owner, a status). Each core
column's readout entry says where its values went (`lands_in`). No core value is without a field.

No new terms (the owner, 2026-11-19): "there should be [no] renaming within the app; the app just needs to properly map
the entries from the scope definition worksheet when creating the estimate lines." Wherever the app or the export shows a
worksheet value that has no library equivalent, it is labelled with the worksheet's own column name ("Scope Item
Label", "Scope Item Description", "Assumptions"), never with a term of the application's. The export's sheets are
release 2.0.0's (§53.9 answer 18): the Full Estimate sheet carries the column "Scope Item Label" when a line has one.

---

## 55. The Estimator as a Claude artifact: a prototype beside the governed application (2026-12-02; the prototype built, migration 0029 awaiting the owner)

**55.1 What was asked (the user, 2026-12-02).** "The estimator app as a claude artifact app that can be refined with
claude directly." "Claude needs to have full autonomy over the artifact not confined to the connector limitations. The
link to the gcp is to store the estimates." Two earlier attempts the same day put the application's screens in an
artifact and sent every action through the connector; the user tested the second and found it short of the full
application and its Claude panel "configured as a bot".

**55.2 The four decisions (the user, 2026-12-02, answered in session).**

| Question | Decision |
|---|---|
| Where is an estimate calculated? | In the artifact: the engine is ported into the page with a copy of the rule set and rate card. |
| Where are estimates saved? | The existing Cloud SQL database, through the connector: a new table and three tools. |
| Cost rates and margin? | Shown to everyone who opens the artifact. |
| How to proceed against CLAUDE.md? | Build it as a separate, clearly labelled prototype. The rules stay as they are for the web application. |

**55.3 What this is, and is not.** `prototype/estimator/` is a second, independent application. It does not replace or
change the governed one, and nothing in CLAUDE.md is relaxed for the web application, the API or the engine in
`backend/app/engine/`. What differs in the prototype, each a departure the user chose:

| CLAUDE.md rule (web application) | In the prototype |
|---|---|
| The engine is `backend/app/engine/` | A JavaScript port, `prototype/estimator/engine.js`. `prototype/tests/engine_golden.mjs` holds it to the same 23 golden vectors. |
| Every number comes from `calculation_rule_version.params`; rule sets and rate cards change only by the publish flow | `rules.json` is a copy of the seed rule set and rate card (`handoff_v2/tests/v2_seed_expected.json`). A person, or Claude, can change rules and rates for one estimate. |
| Cost and cost rates reach only ADMIN and MARGIN_VIEWER | The page carries the cost rates and shows cost and margin to everyone who can open it. |
| Estimate lines store the 13-field snapshot; a superseded revision is never edited | An estimate is one JSON document, edited in place. No revisions, no snapshot, no audit ledger. |
| The GSIM comes only from the source workbook | `library.json` is the 387 items as the development database serves them (loaded from that workbook; blanks 13 / 188 / 109 / 239 preserved). It is a copy and goes stale when the library changes. |

The page says PROTOTYPE in its header and footer, and its Excel export says so on the Summary sheet. A prototype
estimate is not an estimate of record.

**55.4 The store on Google Cloud (migration 0029, proposed).** `estimate.prototype_document (owner_user_id, doc_id,
body jsonb, created_at, updated_at)`, primary key (owner, document). `backend/app/modules/prototype_store.py` serves
`GET /api/prototype/estimates`, `PUT` and `DELETE /api/prototype/estimates/{doc_id}`; a document is its owner's alone.
The connector gains `list_prototype_estimates`, `save_prototype_estimate`, `delete_prototype_estimate`. Nothing
governed reads the table. Limits: 1,000,000 bytes a document, 500 documents a person. Saves are not written to the
audit ledger (the page saves on every change).

This is DDL, and CLAUDE.md asks that DDL be proposed here and approved before it is applied. The user chose this store
in session; the account is not the workspace owner (`whoami`: `is_owner` false). **The migration is on the branch and
is not deployed. It needs the owner's approval before it is merged or run against any shared database.** Until then the
prototype saves to the artifact's own storage (Claude storage), private to each person, and switches to the Cloud SQL
store by itself once the connector offers the three tools.

**55.5 Claude.** The page's Claude panel is a normal conversation with tools over the whole application state: read
everything, search the library, create and open estimates, change lines, the deal, the staffing plan, the rules and the
rates. Changes apply at once and one click undoes a turn's changes. Outside the page, Claude in a conversation can edit
the artifact's own files (`app.js`, `engine.js`, `rules.json`, `library.json`), which are published unminified for that
purpose.

**55.6 Not built.** Scope Definition Worksheet import; capability rail; analytics; the Admin Console; revisions.
**Open for the owner:** approve or decline 0029; whether cost rates may be in a page the whole organisation can open;
whether prototype estimates should ever become estimates of record, and by what path.

---

## 56. The whole application as a Claude artifact, with free refinement saved to Google Cloud (2026-12-02; built and tested locally; the two backend switches await the owner)

**56.1 What was asked (the user, 2026-12-02).** The prototype of §55 was rejected: "what you build is not what i
wanted. i need the app as an artifact app in its entirety … copy everything into a claude artifact app and test it.
link it to both claude ai for iteration within the artifact and have it linked to gcp for storage and database. bend the
hardcoded rules, a user can refine an estimate the way they want within the artifact and still get pushed to storage in
gcp and this should not interfere with the operations of the app."

**56.2 What was built.** One artifact, `frontend/dist-artifact/index.html` (`npm run build:artifact`), in three parts.

| Part | What it is | Where |
|---|---|---|
| The application, whole | The web build's own screens, unchanged: My Estimates, the workspace, the full estimate, the catalogue, Analytics and every Admin Console screen. Each request goes through the connector to the same route the web build calls. | `frontend/src/artifact/api.ts` |
| Free refinement | A working copy of one revision in which hours, roles, the deal, the staffing plan, the rates and the rule set can all be changed. Calculated in the page; saved whole to Cloud SQL; the revision is never written to. | `frontend/src/artifact/refine/` |
| Claude | A conversation on the person's own Claude account with the means to act: read the screen, make any API request as the person, go to a screen, and open and change a refinement. No list of scripted actions. | `frontend/src/artifact/ClaudeDock.tsx` |

**56.3 Why the governed application is not interfered with.** The application's screens in the artifact are the same
code calling the same routes, so every rule the server enforces applies exactly as in the browser. A refinement lives
in `estimate.prototype_document` (migration 0029, §55.4), which nothing governed reads: no view, filter, analytics,
export or job. Opening a refinement reads a revision and writes nothing to it; the end-to-end walk asserts the
revision's totals and adjustments are byte-for-byte unchanged afterwards. CLAUDE.md's rules stand for the estimate of
record. What a refinement relaxes, it relaxes only inside the refinement:

| Rule for the estimate of record | In a refinement |
|---|---|
| The engine is `backend/app/engine/` | `refine/engine.js`, the port held to the 23 golden vectors (`prototype/tests/engine_golden.mjs`). On a live revision it starts from the server's figure to the cent. |
| Every number from `calculation_rule_version.params`; rules and rates change only by publishing | It starts from the published rule set and rate card and may change either, for that refinement only. |
| Cost reaches only ADMIN and MARGIN_VIEWER | Cost rates come from the live rate card for an Administrator. For anyone else the bundled copy's cost rates are used (`refine/defaults.ts`), so cost is visible in a refinement. **This is a relaxation the owner should rule on (56.6).** |
| A superseded revision is never edited; lines keep their snapshot | A refinement is a separate document; the revision and its lines are untouched. |

**56.4 The connector's pass-through (`api_request`, proposed).** The catalogue of named tools covers 79 of about 175
routes by design (§19.4), which is why the first artifact build could not serve whole screens. `backend/app/mcp/
passthrough.py` adds one tool that dispatches any route under `/api/` through the same in-process path as every named
tool: the person's session, their roles, the audit ledger, channel `connector`. It reaches nothing outside `/api/`.
Files travel as base64 both ways (exports down, worksheets and rate cards up).

It widens what any client of the connector can ask for, to exactly what the person can already do in the browser.
That includes the routes §19.4 kept out of Claude's reach (access administration, permanent deletion, synchronisation
runs, the rule set and rate card). So it is **off unless `ESTIMATOR_MCP_PASSTHROUGH=1`** in the environment, and
turning it on is the owner's decision.

**56.5 What was tested (`qa/artifact/walk.js`, against a local backend and a freshly gated database).** 29 screens
opened with no error notice. Create an estimate, add four library items, save, choose the factors, calculate, open the
full estimate, export to Excel (a real workbook, through the connector). Open the refinement: it shows the server's
revenue with a difference of $0.00. Change a bill rate and one staffing week: the figure moves, the document is in
`estimate.prototype_document`, the revision is unchanged. Claude's tools: read the screen, read `/api/me` and
`/api/analytics/overview`, rename through `PATCH /api/estimates/{id}`, raise a contingency rule in the refinement, and
a nonsense rule is refused whole. Backend: `tests/test_mcp_passthrough.py` (16), the catalogue walk, the store's
tests; the database gate passes with 0029.

Not tested: the artifact inside Claude against a deployed backend. That needs 56.6.

**56.6 What it needs from the owner before it is live.**

1. Approve migration 0029 (§55.4) and deploy the backend.
2. Set `ESTIMATOR_MCP_PASSTHROUGH=1` on the environment, or decline it. Without it the artifact serves the part of the
   application the named tools cover, and says so on the screens it cannot serve.
3. Rule on cost rates in a refinement for people who are not Margin Viewers (56.3): keep, or serve refinements without
   cost for them.

The self-contained prototype of §55 (`prototype/estimator/`) is superseded by this; its `app.js` was removed at the
user's request and its engine and golden test are kept, because `refine/engine.js` is that engine.

---

## 57. The artifact without blockers: the pass-through on by default, every screen read live, uploads staged (2026-12-02; built and tested locally)

**57.1 What was asked (the user, 2026-12-02).** After testing §56's artifact against the deployed development
environment, where uploads and Analytics were refused: "Update the app such that it can allow the artifact to function
seamlessly in claude and have the claude app and the gcp server in sync without any blocker such that what a user can
do in the app, they can do the same through the artifact with an added feature of iteration in Claude. Be accurate."

**57.2 What blocked it, and what was changed.**

| Blocker | Cause | Change |
|---|---|---|
| Uploads, Analytics and most Admin Console screens refused | They need the pass-through, which §56 left off unless an environment variable was set, and which was not deployed. | The pass-through is **on by default**. `ESTIMATOR_MCP_PASSTHROUGH=0` switches it off. An ordinary deployment now carries everything (RUNBOOK). |
| The refusal read "your organisation's policy blocks this action" | The Claude app reports a tool the connector does not list as `blocked_by_policy`; the page printed that literally. | Until the pass-through has answered once, a refusal of the tool itself says the backend does not offer it yet and how to fix it. |
| Only three reads were kept current | Watching needs a read-only tool, and `api_request` is not one. | A second tool, **`api_read`**: GET only, annotated read-only. Every read of the screen in front of the person, named tool or pass-through, is watched and re-read (16 at most). |
| A workbook over about 750 KB could not be uploaded | A tool call's arguments are limited to 1 MiB, base64 included. | One file is handed to the Claude app to stage beside the call (up to 16 MiB) when the app offers that; otherwise inline as before. |

**57.3 Parity, stated exactly.** In the artifact a person can do what they can do in the web application, because the
screens are the same code and every request reaches the same route as the same person. The differences that remain are
the Claude app's, not the application's:

- **Sync is polling.** The page re-reads the screen every 30 seconds while visible and at once after its own writes. The
  database cannot push to it. A change made elsewhere can take up to 30 seconds to appear.
- **Saving a file asks first.** A download goes through the Claude app, which shows the person a confirmation.
- **There is no address bar.** Screens are reached through the application's own navigation; a link to one screen
  cannot be shared.
- **Signing in is the connector.** A person is whoever authorised their connector; "Sign out" is hidden. After a
  deployment that adds tools, each person reconnects the connector once.
- **One request, 20 MB.** A file up or down through the connector is limited to 20 MB (16 MiB when staged).

**57.4 The governance change, on the record.** With the pass-through on by default, any client of the connector, a
Claude conversation included, can ask for any route the person could use in the browser. §19.4 had kept access
administration, permanent deletion, synchronisation runs and the publish flow out of the connector. The server still
decides: roles, the audit ledger (channel `connector`) and every database rule apply. This was built on the user's
instruction; the workspace owner can restore §19.4's line for an environment with `ESTIMATOR_MCP_PASSTHROUGH=0`.
Migration 0029 is unchanged from §55.4 and is applied by the build's gate job like any migration.

**57.5 Tested** (`qa/artifact/walk.js`, a freshly gated local database, the backend with no environment switch): 29
screens with no error notice; the estimating flow through to a real Excel export; a refinement that starts $0.00 from
the server's figure, diverges, is stored and leaves the revision unchanged; Claude's tools; **a rename made directly in
the API appeared on the open page without navigating**; **the real rate card workbook uploaded through the Admin
Console's file input and became a draft of 34 rates**. `tests/test_mcp_passthrough.py` (17).

**Not tested, and why:** the artifact inside Claude against a deployed backend (nothing can be deployed from this
session: it has no Google Cloud credentials); the staged-file path of an upload (only the Claude app offers it; the
inline path is what the walk exercised).

---

## 58. Estimating by conversation: attachments, one-step building, a Claude-style chat, the desktop app (2026-12-02; built and tested locally)

**58.1 What was asked (the user, 2026-12-02).** The artifact "shared … to the entire organization and when opened in
claude desktop the app can be opened as a desktop application … make the estimation process very easy and the time to
create and change estimates is reduced and is accurate. The chat box should be similar to Claude AI completely and one
can attach scoping materials and use it to build estimate lines and still use the chat to iterate normally and the
usage be consumed by the usage tokens and not api credits."

**58.2 What was built** (all in `frontend/src/artifact/`; no backend change).

| Asked | Built |
|---|---|
| Attach scoping materials | `attachments.ts`: a picked, dropped or pasted file is read in the page. PDF (pdf.js, its worker carried inside the page), Word and PowerPoint (their XML), Excel (each sheet as CSV), text; an image is sent to Claude as an image. 80,000 characters a file, 180,000 a conversation; what is cut is said. Scanned PDFs and old `.doc` / `.ppt` are refused with the reason. |
| Build estimate lines from them | Two tools beside the existing ones. `library`: a platform's scope items in one compact answer (id, name, group, role, the three hour levels, estimating factor). `build_estimate`: an estimate, its library lines, custom lines and deal settings in one call, calculated and shown. Each line's outcome is returned, a refused one with the application's reason. |
| Accurate | The hours are the library's and the estimate is the server's own calculation. Claude is told never to invent hours for a library item, to take level from the complexity shown and quantity from the estimating factor, to ask before building when a gap would change the scope, and otherwise to record its assumption on the line (`deal_assumptions`), where it is visible and editable. |
| A chat like Claude's | `ClaudeDock.tsx`: docked beside the application at full height (the application narrows; nothing is covered), an empty state, user bubbles, Markdown answers as they stream, attachment chips, Stop, New chat, what Claude did listed as it does it. |
| Usage, not API credits | Every call is the artifact's `sample` capability: the viewer's own Claude plan. No API key exists anywhere in the page or the backend. |
| A desktop application | The artifact declares `desktop`. In the Claude desktop app it can be installed as an app with its own window and icon; the page offers the button where the app allows it. It asks for no desktop permission. |

**58.3 Tested** (`qa/artifact/walk.js`, local backend): a text file, a generated PDF, a Word document and an Excel
workbook attached together were each read and reached the model as text; `library` listed the 10 platforms and a
platform's items; `build_estimate` created an estimate with three library lines and one custom line, refused an unknown
item with a reason, calculated the full estimate ($143,200.00 over 12 weeks) and showed it; the recorded assumption was
on the line in the database. Everything of §57.5 still passes.

**Not tested:** a real model doing the reading and choosing (the walk plays the model with a script, so it proves the
plumbing, not Claude's judgement); images; PowerPoint; installing the desktop app. These exist only inside Claude.

**58.4 Sharing with the organisation.** An artifact is shared by its owner from its page in Claude; it cannot be done
from this repository or by the tools used to publish it. The artifact is owned by the account that published it. For
people to save anything they need Contributor access, and each needs the Estimator app connector connected under their
own account, which is what makes their work theirs.

---

## 59. Claude in the artifact behaves as Claude does in a conversation; which model answers (2026-12-02; built, tested with a model in the loop)

**59.1 What was asked (the user, 2026-12-02).** "Confirm the model that the artifact uses and why it is behaving like
an agent and not claude.ai. The kind of iterativeness should be similar to how claude.ai needs to behave in the same
scenario. Please test the artifact fully."

**59.2 The model.** The page asks Claude through the artifact platform's `sample` call. It passed no model choice, so
every answer came from the platform's **default tier**, described by the platform as "the balanced everyday model",
not from the model the person had chosen in Claude. The page is never given a model name. Now the page asks for
`inherit` (the model the person is using in Claude) where the Claude app offers it, and a selector in the chat lets the
person choose that, the most capable tier, the balanced tier or the fastest. The chat says which answered. No API key
or API model is involved in any of these: all draw on the person's Claude plan.

**59.3 Why it behaved like an agent.** Three causes, all in the page's own instructions to Claude (§56, §58):
"Do what they ask without making them confirm each step"; "create everything in ONE `build_estimate` call"; and a
five-step procedure that ended in a built estimate. Claude did what it was told: it ran to completion on the first
message. The instructions are rewritten (`FRAME` in `ClaudeDock.tsx`): a working session, not a job; on scoping
material, read the library, then **propose** (understanding, a table of lines with the reason for each, deal settings,
assumptions, questions) and stop; refine for as many turns as it takes; build on a go-ahead; afterwards a specific
instruction is carried out and an open question is answered with options and figures and changes nothing.

What cannot be made the same as claude.ai, because the artifact platform sets it: each answer is a separate call that
remembers nothing (the page resends the last 24 turns and up to 180,000 characters of attachments), a call has a
limited number of tool rounds, and there is no extended-thinking display, web search, or memory across sessions.

**59.4 Found by the live test, and fixed.** Comparing options through the general API tool returned the whole
77,000-character answer, cut off before its totals, so Claude could not quote a figure. Two compact tools were added:
`estimate` (settings, lines, totals, timeline, staffing: about 6,000 characters) and `compare_options` (the totals of
each option beside the saved ones, changing nothing). The chat's Markdown now draws tables.

**59.5 Tested.**
- `qa/artifact/converse.js`: the published page against the local backend, with **a real model taking every turn**
  (Claude, in the session that wrote this, reading each request the page sent and answering through files). Scenario: a
  new-client RFP for an Agentforce pilot, attached. Turn 1: Claude read the library (3 reads) and answered with a
  proposal of 12 lines, settings, 4 assumptions and 4 questions; **nothing was created**. Turn 2: the person answered,
  changed three things and said go ahead; one `build_estimate` call created 11 lines and calculated $213,150 over 14
  weeks. Turn 3: "what would you cut, do not change anything": Claude read the estimate, compared 4 options and
  answered with a table; **nothing was changed**. Turn 4: "go with offshore": one call, $191,150. The database held
  what the conversation said: Offshore, Medium risk, new logo, 11 lines, 8 with their assumption, 2 counted as
  Consultant.
- `qa/artifact/walk.js` on the same build: all of §57.5 and §58.3 still pass.

**Not tested:** the model the artifact will actually run on, inside Claude. The model in this test was the one in the
development session, given exactly what the page sends; the artifact's own model may reason differently. Images,
PowerPoint and the desktop install are still untested for the reason in §58.3.

---

## 60. Working through the Claude chat, other platforms, and the desktop app (2026-12-03; built and tested locally)

**60.1 What was asked (the user, 2026-12-03).** "Build the artifact accurately such that it can be installed within
claude and even the desktop itself … the artifact interact with claude.ai such that a user can iterate and refine
estimate … a claude powered artifact that can be iterated through using claude.ai chat. The artifact should be able to
be linked with other platforms through connectors."

**60.2 What an artifact can and cannot be.** An artifact cannot contain the Claude chat itself: the only way a page can
ask Claude anything is the platform's `sample` call, which has no memory, no project knowledge, no web search and a
limited number of tool rounds (§59.3). So the design has two doors onto the same estimate, both on the person's own
Claude plan:

| Door | Who talks to Claude | How the estimate changes | Where it shows |
|---|---|---|---|
| The Claude chat (claude.ai, the desktop app) | The person, in an ordinary conversation, with the Estimator app connector | Claude calls the connector's tools; the database changes | The artifact, open beside the chat or installed as the desktop app, with **Follow changes** on |
| The artifact's own Claude panel | The person, in the panel beside the application | Claude calls the page's tools, which call the same API | The same screen |

**60.3 What was built** (`frontend/src/artifact/`; no backend change).

- **Follow changes** (`ClaudeDock.tsx`). A switch in the corner. When on, the page reads the person's estimates every
  15 seconds and goes to whichever one changed, on its full estimate when it is calculated and its scope otherwise. A
  change the page made itself is not followed. This is what makes the chat door work: Claude changes an estimate in the
  conversation and the screen follows.
- **Project instructions** (`docs/claude/PROJECT_INSTRUCTIONS.md`): what a Claude Project needs so that Claude in the
  chat estimates the way the panel does (propose, refine, build on a go-ahead, hours from the library, figures from
  the server), written for the connector's named tools.
- **Other platforms.** The artifact declares four more connectors: Google Drive (search, read, metadata, recent,
  create), Google Sheets (read and write values), Gamma (generate a deck, its status, themes) and Exa (web search and
  fetch). The panel's Claude has `connectors`, `connector_tool_schema` and `connector_call`. Each call is the person's
  own connector with their own access; a connector they have not added is reported as that. Reading is free; creating
  something outside the Estimator only on request.
- **How it was calculated.** `estimate` with `explain` returns the application's own account of each figure
  (`full_estimate.description`, 16 entries), so Claude explains from the server's words.
- **A kept conversation.** The panel's chat is stored in the browser and is there when the page or the desktop app is
  opened again.
- **Desktop.** Declared in §58; no change. The page offers "Install as a desktop app" where the Claude desktop app
  allows it, sets its own icon and a working window size, and asks for no desktop permission.

**60.4 Tested.**
- The built page opened in the artifact viewer's own emulator: it started (`ready`), with no error. That check has no
  connector, so it shows the page's "works inside Claude with the Estimator app connector" card and nothing behind it.
- `qa/artifact/walk.js` on the final build, local backend: a stand-in second connector listed, its schema read, a call
  made and answered; a connector that is absent reported as not connected; 16 explanation entries returned; an estimate
  changed from outside while the page showed another screen, and the page went to it; 12 chat messages still there
  after a reload. Everything of §57.5, §58.3 and §59.5 still passes (29 screens, flow, export, refinement, upload).

**Not tested, and why.** The real Google Drive, Sheets, Gamma and Exa connectors (the walk uses a stand-in; the real
ones answer only inside Claude under a person's consent). The desktop install. The Claude Project with real Claude. And,
as before, anything against a deployed backend: uploads, Analytics, most Admin Console screens and saving a refinement
need the backend on this branch deployed and the connector reconnected (§57).

---

## 61. The artifact as the one place to estimate: automatic model, a visible working trace, kept conversations, only working controls (2026-12-04; built and tested locally)

**61.1 What was asked (the user, 2026-12-04), in seven points.** (1) the artifact to select its model automatically
and work well from Claude Code; (2) the chat to stream and think like a Claude chat; (3) no Claude Project: one
artifact, shared with the organisation, every iteration going to Claude and back, the model following the person's
own; (4) conversations saved with the artifact's database; (5) the Follow changes and desktop-app buttons "perform
absolutely nothing when clicked. Do not include functions that are not working"; (6) a strong estimator that uses
other platforms' connectors when called and stays in step with the GCP database, with research into making it more
robust; (7) it will be moved to the organisation's team account.

**61.2 What was done.**

| Point | Change |
|---|---|
| 1, 3 Model | The page asks for the model the person is using in Claude (`inherit`) whenever the app offers it, and otherwise lets the platform choose. The manual model selector is removed. |
| 2 Streaming and thinking | Answers stream as they are written (unchanged). Under each answer a collapsible trace shows what Claude did, step by step as it happens, and how long it took: "Read the library: Agentforce", "Compared 4 options", "Built and calculated the estimate". The platform does not give a page Claude's private reasoning, so the trace is of actions, not thoughts. |
| 3 No project | `docs/claude/PROJECT_INSTRUCTIONS.md` and Follow changes are removed. The artifact's own Claude panel is the way to work. |
| 4 Conversations | `chats.ts`: each conversation is one document in the artifact's database under the person's private path (`data/users/<id>/chat_<id>`), with a Chats list to reopen or delete them. Without write access they are kept in the browser instead. |
| 5 Only working controls | The Follow changes and desktop buttons are gone. At start the page asks the connected backend what it can serve (`probe`); where the pass-through or the refinement store is not offered, Analytics, Import SDW, Export to Excel, Download CSV, Delete and Refine freely are not drawn. Installing as a desktop app is Claude Desktop's own menu item; the page still declares `desktop` so that item is offered. |
| 6 Robustness | The estimate on screen is read and given to Claude with every message, so its first answer needs no extra round and cannot be about a stale estimate. A read the platform marks retryable is tried once more (the service waking from idle). Atlassian (Jira) is declared beside Drive, Sheets, Gamma and Exa. |
| 7 Moving account | `docs/claude/PUBLISHING.md` and `frontend/artifact.capabilities.json`: the artifact is republished from the repository in the team account; estimates need no move; conversations do not carry over. |

**61.3 What cannot be done, and why.**
- **Claude Code.** A page in an artifact cannot call Claude Code or its tool search; the only route from a page to
  Claude is the platform's `sample` call. What the page can do is follow the person's model, which it now does.
- **Claude's reasoning.** Not exposed to pages. The trace of steps is the nearest honest equivalent.
- **The Admin Console on a backend without the pass-through.** Its screens are a mix: some are served by named tools
  and work; the others say why they cannot. They have no hook to hide them individually. With the backend of this
  branch deployed, all of them work.

**61.4 Tested** (`qa/artifact/walk.js`, local backend): the model asked for is `inherit`; the trace lists six steps
with their outcome (one failed step shown as failed); the conversation is written under `data/users/<id>` and listed
again after a reload; no Follow or desktop control exists; against a backend that refuses the new tools, Analytics,
Import, Delete, Export and Refine freely are absent, Ask Claude is present, and no error notice shows. All earlier
checks pass (29 screens, flow, export, refinement, upload, sync, connectors). The built page starts in the artifact
viewer's emulator with no error.

**Not tested:** inside Claude with the real database capability, real connectors and the person's real model.

## 62. The connector answers a conversation compactly, and says what is true of its answers (2026-12-07; built and tested locally, awaiting the owner; four further changes proposed and not built)

**The need (the hand-off of 2026-12-07 from the account that publishes the artifact).** People now work on
estimates in an ordinary Claude chat through the connector; the artifact's "Ask Claude" opens one, with no prompt of
ours in it. Measured there on a two-line estimate: `calculate_revision` 55 KB, `get_revision` 65 KB,
`try_revision_settings` 109 KB; a chat spent about 95,000 tokens on its first answer and 308,000 after three turns.
Measured here on the local database before any change: `get_revision` on four lines 77 KB, of which the estimate
described in words is 41 KB and the fact record 11 KB; on fifty lines 225 KB. The owner has ruled that the link to
the chat carries no prompt, procedure or rules, so what a chat must know has to be said by the connector itself.

**62.1 `detail` on the three tools that return a full estimate (built).** `get_revision`, `calculate_revision` and
`try_revision_settings` take `detail`: `full` is the application's own answer, unchanged; `summary` is the same
answer with parts left out. It is made in the connector (`backend/app/mcp/compact.py`) from the payload the route
returned for that person: the route, the engine and the roles are the same, nothing is calculated, rounded or
derived, and a cost the person may not see is not in the summary either. Left out, and named in the answer's
`left_out` with the way to read each: the lines' 13-field snapshots, each line's offering and its share of the
staffed hours, revenue and cost, the staffing hours week by week, the fact record, and the estimate in words. The
lines are a table (one list of column names, one row of values per line), and a check or gate names its lines by
line number. Measured: fifty lines 225 KB to 14.7 KB; four lines 77 KB to 8 KB; `calculate_revision` on fifty lines
6.6 KB; `try_revision_settings` 11.8 KB.

**62.2 The default stays `full`, by setting (a departure from the hand-off, which asked for `summary`).** The
artifact's screens read these same named tools and need the whole record; the artifact published today sends no
`detail`. A default of `summary` would empty its Results screen the moment the backend was deployed. So: the
default is `full`; `ESTIMATOR_MCP_DETAIL_DEFAULT=summary` turns it over without a release; the page now asks for
`full` by name (`full: true` in the generated `tools.ts`), and sends the request as before to a backend that
refuses the argument. The order is therefore: deploy the backend; publish the artifact built from this commit;
then set the default to `summary`. Until the last step a chat is steered by the tools' descriptions and the
connector's instructions, which both say to pass `detail='summary'` in a conversation.

**62.3 `explain_revision` (built).** The estimate in words, by topic: without `topics`, the list of topics with
each one's value (2 KB); with them, the text and working of those asked for. It reads the same route as
`get_revision` and changes nothing. The page does not use it and its route table leaves it out.

**62.4 What is true of every answer, in the connector's instructions (built).** Five statements of fact, added to
`INSTRUCTIONS` in `backend/app/mcp/server.py`: where a Scope Item's identifier, role and hours come from; what a
line's hours are and what an adjustment is; that price, weeks, staffing, contingency and margin exist only as the
calculation returns them, and that trying varies settings, not lines; `detail`; and that a write is recorded under
the person, to be described and agreed before it is made.

**62.5 `create_estimate` said what it does not do (built: the description, not the behaviour).** A repeated
`estimate_id` is not refused: it creates nothing and returns the estimate the id already names, unchanged, and
`ID_TAKEN` is for an id that is someone else's. That is the safe behaviour for a retry, so the description now says
it and a test holds it. `add_line` and `add_custom_line` already said only "safe to retry".

**Proposed, not built; each needs the owner.**

- **62.6 `try_revision_lines`: the effect of changing lines, without writing.** A route beside `/try` that applies
  line changes (level, quantity, adjusted hours, role, an added library item, a removed line) to the revision's
  lines in memory and runs the same gates and the same engine, storing nothing. It needs the gates to take lines
  that are not in the database and a snapshot taken for an added item without a line being made, so it is engine
  -adjacent work under document 11 and wants its own TRD entry and tests against the golden vectors.
- **62.7 Publishing and sync as jobs.** Publishing a rule set or a rate card recalculates every open revision
  inside one request. A job with an identifier returned at once, and a route to read its state, needs somewhere to
  keep the job (a table: DDL) and a worker; the existing Cloud Run jobs are the natural home.
- **62.8 Production.** The organisation's connector points at the development backend. Before a wider rollout: the
  same build in production, the connector pointed at it under the same name, and `whoami` reporting production.
- **62.9 Outcomes.** Recording won or lost and delivered hours, and calibrating library hours from them, is out of
  scope in the version 2 requirements and `insight.estimate_outcome` is never written. Listed so it is not lost.

**Also in this change, from the same hand-off.** In the artifact: "Download the template" on the import screen
goes through the file helper the exports use; a link that asks for a new tab is followed as a plain link (a new tab
opens nothing in the Claude desktop app); and the person's identity, once read, answers a later failure to read it
again, so the web build's sign-in screen cannot appear after start-up. `qa/artifact/walk.js` now stages an upload
as the Claude app does by default (`ESTIMATOR_STAGE=refuse` and `inline` are the other two routes).

**62.10 The hand-off's front-end patch (merged the same day, once supplied).** `artifact-changes.patch`, made
in the publishing account against `e3b0cfe`, applied without conflict: a loading screen in the page's own HTML,
told which start-up step is running; `grounding.ts` (the whole library read once and every proposed line checked
against it, a long document read in full part by part with each item's quote looked up in the text, and an audit
of each answer shown to the person); "Ask Claude" as a plain link to a new Claude chat with nothing written in it
(`handoff.ts`), and "Ask here" for the chat in the page; the page re-reading when its window regains focus; no
80,000-character cut-off on an attachment. Two things were changed on the way in: the styles of a hand-off dialog
that no longer exists were left out, and My estimates is given room at the bottom so its last row scrolls clear of
the Claude buttons (the hand-off's defect 4). Its 34 checks are `qa/artifact/grounding/` with `run.sh`. **One
reversal to note:** the chat in the page now asks for the most capable model tier with high effort where there is
material or an estimate, where §61 had it follow the model the person uses in Claude.

**Tested (local database, fresh `make db-gate`).** `backend/tests/test_mcp_compact.py`, 11 tests: `full` is the
default and equals the route's answer; the setting turns the default over; a summary has the same totals, derived
values, staffing rows, phases, lines and flags and none of the bulk, and is under a quarter of the size; cost is in
the summary only where it is in the full answer; calculating and trying in summary; the explanation listed and read
by topic; a revision never calculated; a bad `detail` and a refusal; a repeated estimate id; and the module on a
hand-made payload. The catalogue walk calls the new tool. The connector's four test files: 58 passed. The artifact
walk on the rebuilt page against the new backend: 29 screens, the flow, export, a staged upload, refinement, sync,
0 page errors. **Not tested:** the whole backend suite locally (CI runs it); a real Claude chat's token use with
`summary`, which is the hand-off's own acceptance and can only be measured there.

## 63. Hardening the pipeline for the organisation: the defects and gaps of the readiness QA of 8 December 2026 (2026-12-08; built and tested locally on its own branch, not pushed; four points for the owner)

The pipeline is: the artifact or a Claude chat → the connector → the API → PostgreSQL → the version 2 engine. A
readiness QA on 8 December passed every accuracy and sync test and listed six defects and six gaps. This section
is what was done about each. Nothing here changes the engine's arithmetic, the rule set, the rate card or any
DDL; every change is in the API layer, the connector, an answer's shape or the documents. No tool, argument or
answer field was renamed or removed; what is new is optional or additive. The artifact was not changed.

**The defects (each has a test in `backend/tests/test_pipeline_defects.py` that failed before its fix).**

- **D1. A minted id is a UUID, and the tool now says so.** `create_estimate.estimate_id`, `add_line.line_id` and
  `add_custom_line.line_id` are declared `format: uuid` and described as "a UUID you mint yourself", with an
  example. The routes already refused anything else (422 `VALIDATION`). No other argument is minted by the caller
  (`save_prototype_estimate.doc_id` is free text by design and says so).
- **D2. `level_hours` in a summary is the level's hours for one unit.** It was read from the line's resolved
  figure, so an adjusted line showed its adjustment there (45 where the library's unit figure is 20). It is now
  the snapshot's hours for the selected level; `hours` is what the line contributes now (the database's
  `line_resolved_hours`, the figure the calculation uses; it was the last run's, which is stale after an edit);
  `more.adjusted_hours` carries the adjustment. The summaries of `calculate_revision` and `try_revision_settings`
  carry no line table, so they had no such column.
- **D3. A write no longer answers with the hours from before it.** `add_line`, `add_custom_line` and
  `update_line` answer with `current_hours` (the same resolver), `calculation_stale` (by the same input hash
  `get_revision` compares), and `resolved_hours: null` while the calculation is stale. `resolved_hours` remains
  what the last calculation wrote; a figure from a run that no longer describes the line is not served as the
  line's. A call that changes nothing leaves the calculation current and returns the run's figure, which is true.
- **D4. A staffing row leads to its explanation.** Each row carries `explain_topic`, read from what each entry of
  the description says it `covers` (never rebuilt from the shape of a key), in the full answer and the summary;
  `explain_revision` accepts a row's `row_key` for the topic that explains it.
- **D5. The audit says which client wrote.** Every tool that writes, and `api_request`, takes an optional
  `client`: `artifact` or `chat`. The connector passes it on its own in-process request and `record_audit` writes
  it beside `channel`. It is a label the caller wrote: one of two words, believed only from the connector (the
  same per-process token as the channel), never read when deciding what a person may do, absent when the caller
  did not say. The artifact does not send it yet (the artifact is not changed in this work); until it does, its
  writes carry no `client` and a chat's carry `chat` only where the chat says so.
- **D6. The library answers a conversation compactly.** `search_scope_items` takes `detail`; `summary` is a table
  of id, platform, group, name, role, the three level hours, estimating factor and primary offering (a blank
  factor stays null). The default stays `full` and does not follow `ESTIMATOR_MCP_DETAIL_DEFAULT`: the artifact's
  screens and its grounding read this tool in full.

**The gaps.**

- **G1. Defaults are shown and are not chosen (verified correct, made plain).** A new revision reads Medium,
  Medium, not a new logo, Onshore because the columns are NOT NULL with defaults; gate G5 is met only when a
  calculation carries all four, or the owner has calculated before. That is what `calculate_revision` said. What
  did not say it: `create_estimate` (now does), `set_revision_settings` (now says storing is not choosing), and
  the answer itself: `get_revision` now carries `settings_chosen`. Storing them unset would need the columns to
  allow NULL, which is DDL and is not proposed: the flag says the same thing without it.
- **G2. What each role sees (tests added).** As an estimator with no role, through every read tool and both
  detail levels, the pass-through and the Excel export: no `cost` and no `cost_rate` anywhere, and no sentence of
  the explanation speaks of cost or margin. As a Margin Viewer: both are there. Another person's estimate cannot
  be read or changed by anyone, an Administrator included: seventeen attempts, each 403 with nothing of the
  estimate in it, and the estimate unchanged.
- **G3. Production (settled by the owner, 2026-12-08).** A checklist for a separate production environment was
  written (`docs/DEPLOY_PRODUCTION.md`) and then withdrawn. The owner: "The established production and
  availability is just okay because it serves less than 50 people." The environment that runs today is the
  organisation's. Its name, `development`, changes nothing a person meets: sign-in, secure cookies, roles and the
  connector behave as under `production`; only the dataset snapshot job does not run. Its sizing
  (`infra/development/main.tf`: a shared-core database in one zone, daily backups kept for seven days, no
  point-in-time recovery, no warm instance) was put to the owner and accepted as it is. The checklist stays in
  the history at commit `a110c5e` if a separate environment is ever wanted.
- **G4. Concurrency and idempotency (tests added, on real concurrent connections).** 8 and 20 parallel adds land
  with unique, contiguous line numbers; one `line_id` racing itself eight ways makes one line, one audit row; a
  calculation racing a line change stores a run whose input hash and scope hours are the before's or the
  after's, never a mix, over six rounds.
- **G5. Stale and outdated (verified, with one clarification).** Every write to a line or a setting makes the
  calculation stale and only a calculation clears it, with this exception, which is correct: a write that returns
  the revision to inputs already calculated is served that stored run (same input hash) and is not stale. A
  published rule set or rate card leaves a frozen revision on its own figures with `rules_outdated` or
  `rate_card_outdated` true, and recalculates an open one onto the new versions. The artifact reads all three flags.
- **G6. One shape for every refusal.** `{"status", "refused": {"code", "rule", "fields"?}}` for every tool,
  including the answers that were not the routes' own (a path that does not exist, an argument the connector
  refuses itself). `docs/ERROR_CODES.md` lists every code once, generated from the source by
  `scripts/gen_error_codes.py`; a test fails when the two differ.

**The regression suite** (`backend/tests/test_pipeline_e2e.py`, ten tests through the connector on the seeded
database, asserting computed values with thresholds and percentages read from the active rule set at the time of
the test): line arithmetic; staffing rows and totals; contingency and both margins; size at each threshold;
part-time lanes and `LANE_SHORTFALL`; determinism; a what-if that writes nothing; the refusals; the sync contract
between the connector and the web application's routes; the golden file.

**For the owner.**

1. **Margin.** The QA asked that margin be withheld from estimators. CLAUDE.md and D-2.1.4 show it to every
   estimator. The rule of record was kept and the tests hold it (D-2.2.2). Say if it should change.
2. **G1.** Should `set_revision_settings` with all four count as choosing them? Today only a calculation that
   carries them does. No change was made.
3. **A filter outside its list.** A few list tools answer an unknown filter value (for example a `status` that is
   not one of the tool's) with an empty list, not a refusal. The connector does not enforce the lists itself,
   because the artifact's screens route their own requests through the same tools and the lists in the tool
   definitions are narrower than some routes accept; enforcing them could refuse a screen. It needs a pass over
   each route's own vocabulary first.
4. **The artifact.** To use what is new it needs three small changes, deliberately not made here: send
   `client: "artifact"` on its writes; ask `search_scope_items` for `detail: "full"` by name once the generated
   tool list is regenerated; and it may show `explain_topic` and `settings_chosen`.

## 64. The connector lists a person the tools they can use, and tells Claude when the tools are for (2026-12-09; built and tested locally)

**The need.** Two things said by people using the connector in Claude. The list of tools to approve "is too long
for a user and it is really overwhelming": every person was shown all 82. And: "im finding claude wants to use it
a lot, so wanting to narrow down when its called automatically": the instructions the connector gives Claude said
what the Estimator is and how its tools behave, and nothing about when not to reach for them.

**64.1 A person is listed the tools their roles allow.** `tools/list` now leaves out a tool whose route requires
a role the person does not hold. An estimator with no role is listed 42 tools (27 that read, 15 that write): the
library, their estimates, the calculation, the artifact's store and the pass-through. An Administrator is listed
all 82. The requirement is read from the routes' own `require_roles` dependency (`identity.require_roles` now
carries it as `required_roles`; `main.py` keeps the routers it includes), so no list of administrative tools is
typed anywhere and a new governed route is left out by itself.

It decides nothing. The routes enforce the roles exactly as before; a call to a tool that is not listed is still
dispatched and answers `403 FORBIDDEN` as it always did, never "no such tool"; where a person's roles cannot be
read, every tool is listed. A role granted later adds its tools the next time Claude reads the list, which is when
the person reconnects the connector.

**64.2 The instructions begin with when to use the tools and when not to.** Added at the head of the connector's
`instructions`: use them only when the person asks for something that lives in the Estimator, or names it; not
for general questions about Salesforce, a client or a project; not for writing or summarising unless figures from
an estimate are asked for; not at the start of a conversation (no `whoami`, `list_estimates` or `vocabulary`
before something is asked that needs them); when unclear, ask in one line and call nothing.

**What this does not do.** How readily Claude reaches for a connector is Claude's judgement, steered by these
instructions and the tools' descriptions, not controlled by them; the instructions make an unasked call less
likely, not impossible. What a person can do themselves, today, without any change here: turn the connector off
for a conversation from the tools menu of the chat, or set its tools to ask before each use in Settings →
Connectors. Whether a tool is approved once or each time is Claude's setting and the organisation's, not the
connector's.

**The artifact.** Its declaration names all the tools; a person is given the ones in their own list. An estimator
is not shown the Admin Console, whose tools are the ones left out. Not tested: the artifact in Claude as a person
with no role, where Claude itself refuses a tool that is not in the person's list before the backend is asked;
the page already treats a refused tool as a step that is not available.

**Tested.** `backend/tests/test_mcp_tool_list.py`, 4 tests: an estimator's list and an Administrator's; that a
tool is absent if and only if its route requires a role, and that each absent tool still answers 403 when called;
a granted role adds its tools; the instructions. Three earlier tests that assumed one list for everyone now ask as
an Administrator. The connector's and the pipeline's suites together: 419 passed, on a fresh `make db-gate`
database.

## 65. A short list of tools, for building and changing an estimate end to end (2026-12-09; built and tested locally)

**The owner, after §64 brought the list to 42:** "reduce the tools or merge the ones that are the same. 42 is
still long. focus more on the tools essential for building the estimates in full. Admin activities to be done
within the app. The tools remaining should be able to build change and edit the estimates efficiently end to end."

**65.1 What a person is listed: 19 tools, where it was 82.** `tools.LISTED` in `backend/app/mcp/tools.py`:

| For | Tools |
|---|---|
| Who the connector acts as | `whoami` |
| The library | `list_platforms`, `vocabulary`, `search_scope_items`, `get_scope_item` |
| Estimates and their revisions | `list_estimates`, `get_estimate`, `create_estimate`, `create_revision` |
| The lines | `edit_lines` (new) |
| The price | `calculate_revision`, `try_revision_settings` |
| Reading it | `get_revision`, `explain_revision` |
| What is shown, and the plan | `set_include_contingency`, `set_staffing_adjustment`, `clear_staffing_adjustments` |
| The Estimator page's own way in | `api_read`, `api_request` |

Eight of them write. Nothing of the administration is listed, for anyone, an Administrator included: the
library's review, the rule set and rate card, people and roles, imports and analytics are done in the
application. The same list for every person; the rule of §64 still applies to it.

**65.2 What was merged.** Five tools for the lines (`add_line`, `add_custom_line`, `update_line`, `remove_line`,
`clear_revision_lines`) are one, `edit_lines`. Left off the list because another listed tool already says it:
`set_revision_settings` (`calculate_revision` carries the settings), `validate_revision` and
`list_staffing_adjustments` (`get_revision` carries the gates and the adjustments), `current_release`. Left off
because they are not needed to build an estimate: the capability and offering look-ups, and the page's document
store.

**65.3 `edit_lines`: several line changes in one call, all or nothing.** A new route,
`POST /api/revisions/{revision_id}/lines/batch`, taking `remove`, `update`, `add` and `add_custom`, applied in
that order, at most 200 items. It has no rules of its own: each item is handed to the function the single-line
route uses, in the request's one transaction, so every refusal, snapshot, event and audit row is the one a single
call would have produced. If any item is refused nothing is kept, and the refusal names the item (`item`: the
list and the position). A library line may carry `adjusted_hours` as it is added. A line named in `update` or
`remove` must be a line of that revision. It answers with each line added or changed, the number of lines and
their hours, and whether the calculation is now stale. Building a thirty-line estimate was thirty calls and is one.
No DDL; `docs/openapi.json` gains the route; two refusal codes (`NOTHING_TO_CHANGE`, `TOO_MANY_CHANGES`).

**65.4 Nothing is removed.** Every tool of the catalogue is still answered when called by name, with the roles
enforced by its route as before: a saved conversation that names an older tool, or a script, works.
`ESTIMATOR_MCP_TOOLS=all` on the service lists the whole catalogue again (by the rule of §64) without a release.

**65.5 The Estimator page.** The app in which the page runs calls only tools the connector lists, so a page
that asks for `add_line` by name would be refused once the list is short. The page now asks the connector which
tools it lists (`learnTools` in `frontend/src/artifact/api.ts`) and sends a request whose named tool is not
listed through the pass-through, which serves every route; and where it was not told and a tool is refused, it
sends the request once more that way (nothing reached the Estimator the first time). So the same page works
with a backend that lists everything and one that lists nineteen. Its declaration
(`frontend/artifact.capabilities.json`) now names the nineteen, so the "allow" window a person sees is short too.

**65.6 The order of rollout matters.** The page that is published today asks for tools by name and has no such
fallback. (1) Publish the page built from this commit, and re-declare its tools. (2) Then deploy the backend. In
the other order the published page loses its line editing and its Admin Console until it is republished;
`ESTIMATOR_MCP_TOOLS=all` restores it at once if that happens. (3) Each person reconnects the connector.

**65.7 The instructions** name the short path (find the scope, `create_estimate`, `edit_lines`,
`calculate_revision`, read, change, recalculate) and say that administration is done in the application. The two
pass-through tools are described as the page's and not a conversation's.

**Tested (fresh `make db-gate` database).** `backend/tests/test_mcp_tool_list.py`, 6 tests: the list and what
is on it; an estimate found, built in one call, priced, read, explained, tried, changed, re-priced, adjusted and
revised using only listed tools; all-or-nothing with the item named, the limits, another revision's line, the
audit rows and a repeated `line_id`; an unlisted tool still answered; the whole catalogue by setting; the
instructions. The connector's, the pipeline's and the golden tests together: 477 passed. The grounding checks: 34.
The page, rebuilt, walked by `qa/artifact/walk.js` against the backend's real list of nineteen: 29 screens, the
estimating flow, export, a build from four files, a staged upload, refinement, 0 page errors; and again with the
list withheld from the page, so that refused tools had to fall back: the same. **Not tested:** in Claude itself,
where the app, not this stand-in, decides which tools a page may call; a Claude chat building an estimate with
`edit_lines`.

**65.8 The pass-through and the page cannot fall out of step (the owner, 2026-12-09: "ensure it is properly
included to ensure the artifact app is not interfered with and the pipeline is seamless").** The short list makes
the page depend on `api_read` and `api_request` for every route that has no listed tool, so four things now hold
that dependency in place. (1) Without the pass-through the whole catalogue is listed
(`tools.listed_names`): `ESTIMATOR_MCP_PASSTHROUGH=0` and the short list cannot combine into a page with nothing
to call. (2) A test fails if what the connector lists, what the page declares
(`frontend/artifact.capabilities.json`) and the page's generated route table (`tools.ts`) stop agreeing. (3) The
page marks every change it makes `client: "artifact"`, by a named tool or by the pass-through, so the audit log
tells a save in the page from a change in a chat; a backend that does not know the argument is sent the request
again without it. (4) The message for a change Claude wanted approved and was not says what to choose.
Walked: 29 screens and the flows with the backend's nineteen tools; sixteen changes made by the page, sixteen
audit rows with `channel: connector` and `client: artifact`. The connector's, pipeline's and golden tests: 479
passed. **Still true and not changed:** `api_request` can call any route the person's roles allow, a chat
included; it is described as the page's and the instructions tell Claude not to use it for administration, which
steers and does not prevent. Preventing it needs the connector to know the page from a chat, which it cannot today.

## 66. The redesigned screens in the web application, as a person's choice (2026-12-09; built and tested locally)

**Asked for by the owner:** "Include the UI update to the web application too", after the artifact's redesigned
screens (pull request 42) were published and merged.

### 66.1 What is built

The four redesigned screens (My estimates, the workspace, the full estimate, the Scope catalogue) are the same
components in both builds: `frontend/src/artifact/redesign/`. The artifact always draws them. The web application
draws them for a person who chooses **Try the new screens** in the account menu; **Use the classic screens** returns.
The choice is kept in that browser (`localStorage["estimator.screens"]`), and the build's default is the setting
`VITE_ESTIMATOR_SCREENS` (`classic` unless set to `new`). No route, no API call, no DDL and no engine code changes:
both sets of screens read and write the same routes, so an estimate made in one opens in the other (ZR-04).

### 66.2 Why the classic screens stay the default, and what changing that takes

The browser acceptance suite (`e2e/tests/`, PRD-AC-001 onwards, REF-UI, LT-01) follows the classic screens. With the
new screens drawn for everyone it stops at the first step of each file, because the new screens do not carry the
hooks and several of the behaviours those criteria describe: the catalogue's three rails with their distinct counts
and the trace panel, the unsaved draft at `/estimates/new` with Save, the wording of the saved hint, the working
total, the breadcrumbs, the results' headline and stat tiles by their approved names. Some of these are presentation
and some are approved requirements. Making the new screens the default is therefore a plan change, not a switch:
each acceptance criterion is either met by the new screens (and its test moved to them) or withdrawn by the owner.
Until then nothing approved is removed from the web application, and no test is weakened.

### 66.3 What holds the new screens

`e2e/tests/z_redesign.spec.ts`, five tests, run in the gate with the rest: ZR-01 the switch and its default; ZR-02 an
estimate named, scoped, calculated and read back as an estimator, each figure held to the API's own, the cost never
shown; ZR-03 the Scope catalogue page by its four ways in, with no write sent; ZR-04 the same estimate in the classic
screens; ZR-05 the cost shown to a margin viewer, the API's own figure. `qa/artifact/walk.js` now follows the
redesigned flow in the artifact build.

### 66.4 For the owner

1. Whether the new screens become the web application's default, and so which acceptance criteria move and which go.
2. The catalogue search reads names and descriptions, not identifiers, in both sets of screens (the API's `q`). An
   identifier typed into the new search finds nothing. Left as it is; a change would be to the API.

## 67. The redesigned screens are the web application; no Analytics tab (2026-12-09; the owner's decision on §66.4 point 1)

**The owner, after §66 was deployed:** "the build did not change the ui and ux. What I wanted is to have the web app
after login to look and interact like the artifact in design and remove the analytics tab."

### 67.1 What changes

1. **The default.** A person who signs in to the web application sees the redesigned screens (My estimates, the
   workspace, the full estimate, the Scope catalogue), the same components the artifact draws. `main.tsx` chooses
   them unless the person has chosen otherwise or the build sets `VITE_ESTIMATOR_SCREENS=classic`.
2. **The classic screens are kept, behind the account menu** ("Use the classic screens"; "Use the new screens"
   returns). They hold the behaviours of §66.2 that the redesigned screens do not yet carry, so nothing approved is
   removed from the application.
3. **No Analytics tab.** The link is taken off the navigation bar and the account menu, in the web application and
   the artifact alike (one shared bar). The page and its API stay at `/analytics`; nothing in the application
   leads to it. Removing the page itself is a further decision (§67.3).

No DDL, engine, rule, rate card, route or connector change.

### 67.2 The acceptance suite

The criteria written for the classic screens run in the classic screens: `e2e/playwright.config.ts` makes the
person's choice ("classic") for every test, exactly as the account menu does. No criterion is edited, skipped or
withdrawn. The redesigned screens are held by `e2e/tests/z_redesign.spec.ts`, which starts with no choice made, so
ZR-01 asserts what a person sees after signing in: the redesigned My estimates, no Analytics tab, and the switch
both ways.

This leaves a gap the owner should know of: the approved criteria are proven on screens that are no longer the
default. The default screens are proven by five tests of their own and by the artifact walk, not by the eighty-five.

### 67.3 For the owner

1. Which of the classic screens' behaviours (§66.2) the redesigned screens must gain, and which are withdrawn; then
   the criteria move to the redesigned screens and the classic ones can be retired.
2. Whether the Analytics page itself is removed (its route, its API and its eleven browser tests), or kept at its
   address for administrators.

## 68. Analytics removed from the application; the sign-in page left as it was; the earlier screens withdrawn from use (2026-12-09; the owner's decisions on §67.3)

**The owner:** "Remove the analytics completely, or redesign it in a less overwhelming way [...] not a bunch of
numbers and graphs that nobody can follow along. The only screen being kept from the old design is the landing page.
Try to make it aligned to the artifact design without the ask here and refine here hanging features."

### 68.1 Analytics

Removed, the first of the two options given. The screen (`screens/Analytics.tsx`), its chart kit
(`components/viz.tsx`), its route and its browser tests (`e2e/tests/analytics.spec.ts`, the seven criteria AC-056 to
AC-062, and step 9 of LT-01) are deleted; `/analytics` now leads home. Withdrawn with the
screen: the charts and tables of the five Analytics tabs, their Copy and Download CSV, and the route from "custom
scope delivered repeatedly" to Propose to library (the Admin Console's own candidates and pattern screens remain).

Not removed: the `analytics` schema, its views and jobs, and the `/api/analytics/*` routes. The Admin Console's
overview and the nightly insight job read them, the backend suites test them, and the artifact's chat answers from
them. Removing those is a schema and API change and would be proposed here first.

A redesigned Analytics, should the owner want one later, starts from questions a person asks (what do we sell most,
where do estimates drift from delivery, what custom scope keeps recurring), one plain-language answer each, with the
figure behind it on request. Not built.

### 68.2 The front door

**Withdrawn the same day, at the owner's correction:** "the sign in page was to remain the way it was". The two
pages a person sees before the application (`frontend/public/welcome.html`, and the `Landing` of `App.tsx`) are as
they were on `main`: the restyling and the reworded welcome text of the first draft of this section are reverted in
full. One thing differs: "Live analytics" is off the `Landing`'s list of what the application offers, because the
application no longer has it. What changes is everything after sign-in (§67).

The web application has no "Ask here" and no "Refine freely": those are the artifact's (`artifact/ClaudeDock.tsx`,
`artifact/refine/`), which the web build never includes. ZR-01 and the build confirm it; nothing was added.

### 68.3 The earlier screens

Nothing in the application leads to the earlier My estimates, workspace, results and catalogue screens any more: the
account menu's switch of §66 and §67 is removed. Their code cannot be deleted in the same change, for a reason the
owner needs to decide on. Run against the redesigned screens, 56 of the 78 remaining acceptance tests fail
(measured, each run to its end), because they describe the earlier screens. They fall into four kinds:

1. **Behaviour the redesigned screens deliberately replace.** AC-025, AC-025b, AC-031, AC-029: a workspace that
   writes nothing until Save, and Proceed from a never-saved draft. The redesign asks the name first and saves each
   change as it is made. To be withdrawn or rewritten to the new behaviour.
2. **Features the redesigned screens do not have.** AC-001, AC-002, AC-003, AC-022, AC-027, AC-042: the three rails
   with distinct counts and the trace panel with the thirteen fields as one record. AC-021, AC-026: the home list of
   five with the rest offered. AC-015: the breadcrumbs. To be built into the redesign, or withdrawn.
3. **The same behaviour under different hooks and wording.** Most of the rest (AC-006, AC-007, AC-016, AC-028,
   AC-032, AC-039, AC-045 to AC-055, AC-068, REF-UI-01 to REF-UI-12, LT-01): calculation, adjustments, the factors
   step, try changes, contingency, staffing adjustments, export, worksheets. To be moved to the redesigned screens,
   with their approved wordings checked against what the redesign says.
4. **Console criteria that pass through an earlier screen on the way** (AC-008, AC-009, AC-010, AC-012, AC-014,
   AC-020, AC-033, AC-041, AC-043, AC-044, AC-064, AC-067). To be re-routed; the console itself is unchanged.

Until that is done the acceptance suite, and only it, still reaches the earlier screens, through one key the front
end honours (`main.tsx`). That is a temporary arrangement. It fits none of the categories of
`docs/qa/DEVIATIONS.md`, so it is a plan change and is recorded here, not there.

### 68.4 For the owner

1. For kinds 1 and 2 above: which criteria are withdrawn, and which features the redesign must gain.
2. Whether the `analytics` schema, jobs and API are also to go (§68.1).

## 69. The connector says definitively when a tool is called, and the whole of what it says arrives (2026-12-09; built and tested locally)

**The owner**, with a transcript of Claude reading the connector in a chat: the instructions' when-to-use section is
followed by text that is cut off partway, the tool descriptions say only what each tool does, and "offer the
Estimator only if they want hours or a price" matches any presales conversation. "It should not be called on the
wrong task; its server side instructions need to be definitive."

### 69.1 What was wrong

1. **Length.** The instructions were some 4,900 characters. The client delivered the opening and cut the rest, so
   the rules about answers (only figures a tool returned; say what will change and wait) never reached the model.
2. **Advice, not conditions.** "Use them only when the person asks for something that lives in the Estimator" left
   the model to judge what lives there; "offer the Estimator if they want hours or a price" invited a call.
3. **The tools were silent.** A model chooses a tool by its description. None said when it must not be used, so
   `search_scope_items` read as the natural answer to any scoping question.

### 69.2 What is built

1. **`INSTRUCTIONS` is 1,750 characters, under a limit of 2,000 held by a test** (`INSTRUCTIONS_LIMIT`). Its order is
   fixed: one line of what the connector is; CALL A TOOL ONLY IF, three conditions on what the person has asked in
   this conversation; NEVER CALL A TOOL, five cases, among them general Salesforce, effort and cost questions (the
   Estimator may be mentioned in one sentence, and nothing is called until the person says yes), gathering context,
   and a mention of the Estimator by a skill, a file or an earlier answer; then WHEN YOU DO.
2. **Every listed tool opens with its condition** (`tools.listed_description`, applied where `tools/list` is given;
   the catalogue's stored descriptions are unchanged). A read: "USE ONLY when the person has named the Estimator, or
   asked about one of their estimates or for Scope Items from the library. NOT for a general Salesforce, scoping,
   effort or cost question, and never to gather context." A change: "USE ONLY when the person has asked for this
   change to one of their Estimator estimates and agreed to what will change. NEVER on your own initiative."
3. **What a model needs for one tool is on that tool.** `search_scope_items` now says that `q` reads words and not
   identifiers, that only APPROVED linkage feeds the capability and offering filters, and that an item it does not
   return does not exist. `get_revision` and `calculate_revision` said cost and margin were for Administrators and
   Margin Viewers only; the rule of record (CLAUDE.md, D-2.1.4) is cost only, the margin for every estimator, and
   they now say so.

No tool name, parameter, response field, route or role changes. No engine, rule or schema change.

### 69.3 What this does not do

Server text narrows a model's choice; it cannot forbid one. A chat whose project instructions or skills tell Claude
to use the Estimator will still see it used, and the instruction now says such mentions do not count, which is as
far as a server can go. The certain controls are the person's: switch the connector off in chats that do not need
it, and set its write tools to ask for approval in the connector's settings.

Not verified here: behaviour in real Claude conversations. A person reconnects the connector to receive the new
text; the check is to ask a general Salesforce scoping question with the connector on and see no tool called.

## 70. The connector is automatic for Estimator work and silent for everything else; the decision is in the server's instructions alone (2026-12-09; the owner's correction of §69)

**The owner, after §69 was merged:** "the mcp has been made overly manual. It needs to be automatic and the server
side instructions is what needed to be made definitive, not the tool descriptions. The goal is to have the tools
always allowed and for Claude not to invoke them for any other thing."

### 70.1 What §69 got wrong

§69 answered "called on the wrong task" by adding caution everywhere: a condition in front of every tool
description, "call nothing until they say yes", "ask in one line", "say what will change and wait for a go-ahead".
That made the right task slower and did nothing the instructions could not do alone. The owner wants one switch, not
a set of brakes: Estimator work, use the tools at once; anything else, never.

### 70.2 What is built

1. **The tool descriptions are the catalogue's own again.** `GATE_READ`, `GATE_WRITE` and `listed_description` are
   removed; `tools/list` gives each tool's description as stored. A description says what the tool does. The
   corrections of §69.2 point 3 (what `q` reads; cost and margin) stay: they are about what a tool returns.
2. **`INSTRUCTIONS` decides alone, in 1,802 characters (limit 2,000).** In order: the tools are for Estimator work and
   nothing else; what Estimator work is, as three conditions on the request; FOR ESTIMATOR WORK, USE THE TOOLS AT ONCE
   (the request is the go-ahead; no permission asked, no step confirmed, nothing offered first; the whole job, then a
   report; ask only for what a tool needs and the person has not said); FOR ANYTHING ELSE, DO NOT CALL A TOOL AND DO
   NOT MENTION THE ESTIMATOR, with the cases listed, and the tie-break "if a request is not clearly Estimator work,
   it is not".
3. **Annotations unchanged and accurate.** The ten read tools carry `readOnlyHint: true`, which is what a client
   uses to let a person allow them once. `create_revision` and `edit_lines` stay marked destructive, because one
   supersedes a revision and the other can remove lines; marking them otherwise would be false.

No tool name, parameter, response field, route, role, engine, rule or schema change.

### 70.3 What is the person's to do, and what is not verified

"Always allowed" is a setting in Claude, per person or set by the organisation for everyone: Settings → Connectors
→ the Estimator connector → tool permissions → Always allow. The server cannot set it. With it set, nothing prompts,
and the instructions are the only thing deciding when a tool runs, which is the arrangement asked for.

Not verified here: Claude's behaviour with this text in real conversations. The two checks after a deploy and a
reconnect: "build me an estimate for <work>" runs end to end with no question asked beyond what is missing; a
general Salesforce question, with the connector on, calls nothing and does not mention the Estimator.

## 71. The listed tools are described plainly (2026-12-09; the owner's instruction)

**The owner:** "the tool descriptions are poor for the mcp. Please just have the tool description as they should
describe the tool without heavily specifying the description. That should be the server-side instructions, not the
tool description."

§70 took the calling conditions off the descriptions but left them as they had grown: `calculate_revision` ran to
some 960 characters, `edit_lines` to 730, `create_estimate` to 680, each carrying rules of use, advice for a
conversation and notes on what not to do. Each of the nineteen listed tools now says what it does in one to three
short sentences, 27 to 198 characters, for example:

- `search_scope_items`: "Search the Scope Item library by words in the name or description, filtered by one of:
  platform and group, capability, offering, or delivery service."
- `edit_lines`: "Add, change and remove lines of a revision in one call. All the changes apply, or none do."
- `calculate_revision`: "Calculate and store a revision's full estimate: timeline, staffing plan, revenue, contingency
  and margin. The first calculation takes the four deal settings: complexity, risk, new_logo and location."
- `api_read`: "Read any route of the Estimator's API as the signed-in person (GET only). The Estimator application's
  page uses it."

Where the guidance went: when to call a tool, and how to use the tools in a conversation, is the server
instructions' (§70), which already say it. What a parameter means stays on the parameter (`detail`, `estimate_id`,
the lists of `edit_lines`). What a call refuses is the refusal's own text (`ESTIMATE_GATES_FAILED` and the rest),
given when it happens. The sixty-odd tools that are not listed keep their descriptions; they are shown only with
`ESTIMATOR_MCP_TOOLS=all` or without the pass-through.

No tool name, parameter, response field, route, role, engine, rule or schema change. A test holds each listed
description to 200 characters, three sentences and no directive wording.


## 72. The timeline adjusted by hand: a phase's weeks and Build's sprints, with the plan and every total rebuilt (2026-12-11; approved by the owner 2026-12-12; built, see 72.12)

**The owner (review of 10 December 2026):** a timeline adjustment recomputes the estimate the same way a staffing
adjustment does. Adding one sprint rebuilds the whole staffing plan, and staffed hours, revenue, cost, contingency and
margin are all recalculated. The page (the timeline bar of §A3 of the review's brief, built on
`claude/artifact-timeline-psquote`) already calls `set_timeline_adjustment` and `clear_timeline_adjustments` and shows
what the revision returns; this section is the back end and the connector behind it.

Sections 72.1 to 72.11 are the proposal as it was approved; 72.12 records the approval and what was built.

### 72.1 What was read, and what is mirrored

The staffing adjustment (§52.16) is the model: table `estimate.staffing_adjustment` and its frozen-revision trigger
(migration `0026`); the routes `GET / PUT / DELETE /api/revisions/{id}/staffing-adjustments` (they live in
`backend/app/modules/calculation.py`, not in `estimates.py` as the brief names it; the new routes go beside them);
`adjustments.apply`, applied after the engine inside `perform_calculation`; the cells in the input hash only when
there are any (`snapshot.py`); the copy to a new revision (`estimates.py`); the audit rows `ADJUST_STAFFING` and
`CLEAR_STAFFING_ADJUSTMENTS`; and each set or clear recalculating the revision in the same request.

One thing cannot be mirrored. A staffing adjustment is laid over the engine's finished result. A timeline adjustment
cannot be: the staffing rows are built from the phases (the lanes are split over the Build weeks, the shared and
fixed roles span the project's weeks), so the rows have to be built on the adjusted phases. That needs the engine to
accept the adjustment as an input (72.3), which is why this section asks for approval.

### 72.2 Storage: migration `0030_timeline_adjustment.sql`

`schema.sql` and the existing migrations are not edited.

```
estimate.timeline_adjustment
  revision_id    uuid         NOT NULL  REFERENCES estimate.estimate_revision ON DELETE CASCADE
  phase_key      text         NOT NULL  CHECK (phase_key IN ('pre','disc','s0','build','uat','train','golive','post'))
  delta_weeks    integer      NOT NULL DEFAULT 0
  delta_sprints  integer      NOT NULL DEFAULT 0   CHECK (phase_key = 'build' OR delta_sprints = 0)
  reason         text         NULL                 -- optional; blank is stored as NULL
  adjusted_by    text         NOT NULL
  adjusted_at    timestamptz  NOT NULL DEFAULT now()
  PRIMARY KEY (revision_id, phase_key)
  CHECK (delta_weeks <> 0 OR delta_sprints <> 0)   -- a phase at the calculated length has no row
```

- One row a revision and phase. A phase returned to the calculated length (both differences 0) has its row removed,
  as a staffing cell set to the rules' own figure has.
- The same frozen-revision protection as `staffing_adjustment`: a trigger `trg_frozen_revision` on the table, its own
  function `estimate.trg_frozen_revision_timeline_adjustment()` with the same definition of frozen (any status but
  DRAFT or CALCULATED; `estimate.allow_frozen_write` for the whole-estimate delete) and the constraint name
  `revision_is_frozen`.
- Grants as `staffing_adjustment` has them, guarded the same way.
- A structural bound, not a rule: each difference is held between −520 and 520 by a CHECK, so a mistyped figure
  cannot ask for a plan of a hundred thousand weeks. It is the kind of limit `MAX_HOURS` is on the staffing routes.

### 72.3 Meaning, and the one change to the engine

**The calculated timeline** is the one the rules produce from the scope and the four settings, exactly as today
(`timeline.phases_of`). It is always computed first and is never changed.

**An adjustment** is a phase's whole difference from the calculated timeline, not a step:

- `delta_weeks` on any phase: the phase's weeks = calculated weeks + `delta_weeks`.
- `delta_sprints` on Build only: Build's weeks = (calculated sprints + `delta_sprints`) × `time.sprintLengthWeeks`
  + `delta_weeks`. The sprint length is read from the run's rule set; no number is written in the code.
- Sending +1 twice leaves the phase one week longer. 0 returns that difference to the calculated one. A field left out
  of a call is left as it is on record (the page sends `delta_weeks` or `delta_sprints`, never both).

**Only the adjusted phase changes length.** The phases after it move; their own lengths stay as calculated. In
particular, adding a sprint lengthens Build by one sprint and does not lengthen Discovery, Sprint 0, UAT or Training,
although the rules derive those from the sprint count. Reason: the calculated lengths answer "what does this scope
need", which the adjustment does not change, and every phase can be adjusted on its own. (Decision 1 below.)

**The engine.** `run(lines, deal, params, rates, timeline=None)` gains one optional input: `{phase_key: {delta_weeks,
delta_sprints}}`. With `None` or an empty one, not a line of the existing path runs differently and the result is
the same object as today, so `v2_golden_expected.json` is reproduced exactly (the golden test runs unchanged, and a new
test asserts `run(..., timeline={})` equals `run(...)` on every golden case). With an adjustment:

1. steps A to C and the calculated phases run as now (size, tier, builders and contingency come from the scope and
   are not touched by a timeline adjustment);
2. a new function in `engine/timeline.py`, `adjust(phases, sprints, timeline, params)`, returns the eight phases with
   the adjusted weeks and their start and end weeks recomputed end to end by the same arithmetic as `phases_of`
   (Dn = Cn + Bn − 1; C(n+1) = Dn + 1; a phase at 0 weeks stays in the list with no start or end);
3. steps E to H run on the adjusted phases with the rules as they are: each lane is split over the adjusted Build
   weeks (`lane_staffing`), the shared, fixed and scoped roles span the adjusted weeks, rows are priced and traced
   as now. This is what "rebuilds the whole staffing plan" means: longer Build, the same scoped build hours over more
   weeks (fewer or lighter builders a week), and every role that spans the project staffed for longer.

No rule, percentage, band or rate is changed, and none is written in the code. `derived.build_weeks` and
`derived.total_weeks` are the adjusted ones; `derived.sprints` is the number of sprints Build is cut into
(`full_estimate.sprints[]`, the last one shorter when Build's weeks are not a whole number of sprints), so the three
agree with the phases everywhere. `derived.builders`, size and tier stay the scope's.

The engine records what it did in the fact record: each `phase:{key}` fact carries the adjusted weeks, start and end,
and, when adjusted, `calculated_weeks`; a new fact `timeline_adjustment` carries the calculated and adjusted totals.

This is a stated departure from "the engine follows document 11": document 11 has no such input. It is recorded
here, as §52.3 is, and `CLAUDE.md`'s rule is reworded on approval (72.10).

### 72.4 Order of application, and hand staffing adjustments

Timeline adjustments first (inside the engine run), then the staffing plan on the adjusted timeline, then the hand
staffing adjustments by `adjustments.apply`, as now. "The rules' own figure" for a staffing cell (what it is adjusted
from, and what clears it) becomes the plan on the adjusted timeline.

**A hand staffing adjustment whose week no longer exists or has moved phase** (Decision 2 below). Proposed: exactly
what happens today when a change of scope moves the timeline under a hand adjustment. A staffing adjustment is a row
and a week number. It stays on that week number. If the row is still in the plan and the week is within the project,
it applies there, whichever phase that week now belongs to. If the row has left the plan (for example a lane's
part-time row that the longer Build no longer needs) or the week is past the new end, it is dropped, deleted and
listed in the response (`dropped_adjustments`, reasons `ROW_NOT_IN_PLAN` / `WEEK_NOT_IN_PLAN`), as now. The check
`STAFFING_ADJUSTED` keeps saying which rows carry hand adjustments. Nothing is moved silently to another week.

**A timeline adjustment the calculated timeline can no longer take.** A later change of scope, or a newly published
rule set, can shorten the calculated timeline so that a saved difference would take a phase below zero or Build below
one sprint. At that calculation the adjustment is dropped, deleted and listed (`dropped_timeline_adjustments`, with
the phase and the reason), the way a staffing adjustment is; the calculation itself is never refused for it. Try
changes and the publish impact preview list it and delete nothing, as they do for staffing adjustments.

### 72.5 Refusals (set time)

Each has a code in `docs/ERROR_CODES.md` (by the generator) and a sentence saying what to do.

| Case | Status and code |
|---|---|
| An unknown phase | 422 `UNKNOWN_PHASE`, with the eight keys |
| `delta_sprints` on a phase other than Build | 422 `SPRINTS_ON_BUILD_ONLY` |
| Neither `delta_weeks` nor `delta_sprints` nor `reason` sent | 422 `NOTHING_TO_ADJUST` |
| A phase below zero weeks | 422 `PHASE_BELOW_ZERO`, with the calculated weeks and the lowest difference allowed |
| Build below one sprint (fewer weeks than `time.sprintLengthWeeks`) when the scope has build hours | 422 `BUILD_BELOW_ONE_SPRINT` |
| Build adjusted when the scope has no build hours (no lane, calculated Build 0) | 422 `NO_BUILD_TO_ADJUST` |
| A difference outside the structural bound | 422 (the request model's own validation) |
| A frozen or superseded revision | 409 `REVISION_IMMUTABLE` (from `_revision_for(write=True)`, as now) |
| A revision with no calculation | 409 `NOT_CALCULATED` ("Calculate the full estimate first.") |
| A caller who does not own the estimate | 403, as every write (`_revision_for`) |
| A scope that fails a gate | 409 `ESTIMATE_GATES_FAILED`, before anything is written |

"Below what the scoped build hours need": the rules set no such floor. `lane_staffing` staffs the scoped hours over
whatever Build weeks there are (more full-time builders on a shorter Build), so one sprint is the only floor. The
existing checks (`LANE_SHORTFALL`, `RATIO_CAPPED`) still report what a short Build does.

### 72.6 Routes (in `calculation.py`, beside the staffing ones)

- `GET /api/revisions/{revision_id}/timeline-adjustments`: the eight phases with `calculated_weeks`, `weeks`,
  `delta_weeks`, `delta_sprints` (Build), the lowest difference each allows, the calculated and adjusted totals of
  weeks and sprints, and the adjustments on record.
- `PUT` the same path, body `{phase, delta_weeks?, delta_sprints?, reason?}` (unknown fields refused). A reason left
  out leaves the reason on record; an empty one removes it. A call that changes nothing stores no run and no audit row.
- `DELETE` the same path: clears them all.

`PUT` and `DELETE` use `_revision_for(write=True)` (owner, lock, editable status), validate against the calculated
timeline, write, then recalculate with `perform_calculation` in the same transaction and return the revision
payload (plus `changed` / `cleared`, and both dropped lists). So the stored run is never stale because of an
adjustment. Audit: `ADJUST_TIMELINE` and `CLEAR_TIMELINE_ADJUSTMENTS` on `estimate.estimate_revision`, with the phase,
the differences before and after and the reason; the `CALCULATED` event the recalculation records, as for staffing
adjustments. `docs/openapi.json` regenerated.

Input hash: `timeline_adjustments` (`[phase, delta_weeks, delta_sprints]`, in phase order) joins the snapshot only when
there are any, so every revision without one keeps the hash it has. The reason is not in the hash (it decides no
figure); a change of reason alone still stores a new run so the description carries it.

Copy to a new revision: the rows are copied with the staffing adjustments and applied at its next calculation.

### 72.7 Connector tools (`backend/app/mcp/tools.py`, both in `LISTED`)

- `set_timeline_adjustment(revision_id, phase, delta_weeks?, delta_sprints?, reason?)`: "Lengthen or shorten a phase of
  a revision's timeline, in weeks, or Build in sprints. Each figure is the whole difference from the calculated
  timeline. The staffing plan and totals are recalculated."
- `clear_timeline_adjustments(revision_id)`: "Return a revision's timeline to the calculated one. The staffing plan
  and totals are recalculated."

Each within §71's limits (200 characters, three sentences, no directive wording). They answer compactly as
`set_staffing_adjustment` does. The listed tools become twenty-one.

### 72.8 What the revision returns

As the brief's C5, with these names (none differs from what `TimelineAdjust.tsx` already reads):

- `full_estimate.phases[]`: `key, label, seq, weeks, start_week, end_week`, adjusted, plus `calculated_weeks` on every
  phase of an adjusted timeline. A phase at zero stays, `weeks: 0`, start and end null.
- `full_estimate.sprints[]`: cut from the adjusted Build.
- `full_estimate.derived.total_weeks / build_weeks / sprints`: the adjusted ones (72.3).
- `full_estimate.rows[]`, `lines[]`, `totals`, `checks`: of the adjusted plan. A new check `TIMELINE_ADJUSTED`, listed
  always like `STAFFING_ADJUSTED` ("The timeline is as the rules produced it." / "The timeline was adjusted by hand:
  Build +2 weeks (1 sprint), UAT −1 week; 21 weeks in place of 20.").
- `revision.timeline_adjustments[]`: `{phase, delta_weeks, delta_sprints, reason, adjusted_by, adjusted_at}`
  (`delta_sprints` null off Build); `[]` when none.
- `full_estimate.adjustments.timeline`: `{base_total_weeks, total_weeks, base_build_weeks, build_weeks, base_sprints,
  sprints, phases: [{phase, label, calculated_weeks, weeks, delta_weeks, delta_sprints, reason}], rule_totals}`, where
  `rule_totals` are the staffed hours, revenue, contingency, price and cost of the same scope on the calculated
  timeline (a second engine run, not stored as a run; cost stripped for a reader who may not see it, as everywhere).
  `full_estimate.adjustments` is today either null or the staffing summary; every reader of it (Results, the export,
  the staffing routes, the description, the page) is checked so that a timeline adjustment alone is not shown as a
  hand-adjusted staffing plan.
- `full_estimate.description`: a new entry in the Timeline group, "Timeline adjusted by hand", from the fact record:
  each adjusted phase, the weeks the rules gave and the weeks now, the reason as entered where there is one, the
  project's length before and after, and what the estimate was on the calculated timeline (staffed hours and revenue;
  no cost, as the description names none). The phase entries state the adjusted weeks and say what the rules gave.
  The one-line `explanations.total_weeks` says the timeline is adjusted instead of "sprints × P2".
- The estimates list reads the latest run, so its weeks, staffed hours and price are the adjusted ones; its `adjusted`
  flag also turns on for a timeline adjustment.
- The Excel export reads the stored run, so its timeline and staffing plan are the adjusted ones; the Summary names
  the adjustment (the check's sentence and the reasons).

### 72.9 The page (after the back end; brief C6)

`frontend/src/artifact/tools.ts` regenerated; the two names added to the Estimator MCP entry of
`frontend/artifact.capabilities.json`; `qa/artifact/walk.js` extended. The bar is not redesigned. One small change is
proposed (Decision 3): the bracket on a phase ("12 wk (+2)") reads `weeks − calculated_weeks` from the returned phase
when present, instead of `delta_weeks` on record alone, so that a Build lengthened by a sprint shows its two weeks.
PS Quote needs no change: it reads the same phases, totals and rows; it is checked against the full estimate after an
adjustment, with its enabled and disabled states.

### 72.10 `CLAUDE.md`, the documents and the tests

- `CLAUDE.md`, the staffing rule, reworded on approval: "The staffing plan may be adjusted by hand after the engine has
  produced it, and the timeline may be adjusted by hand, phase by phase (PLAN §72): the engine then builds the plan on
  the adjusted phases. No rule is ever changed by an adjustment."
- `handoff_v2/docs/` are not edited (they are the hand-off of record); the departure from document 11 is this section,
  and `docs/qa/DEVIATIONS.md` records it with the test that enforces it.
- Engine tests: golden unchanged with no adjustment and with an empty one; one more sprint rebuilds the plan and every
  total; a week added to and taken from each of the eight phases; a zero-week phase; set then clear returns the
  calculated figures exactly; a difference is whole, not a step; rows, grid, line trace and totals reconcile on an
  adjusted timeline; no constant (the existing `test_engine_no_constants` covers the new function).
- Route and connector tests: the two tools and the three routes; each refusal of 72.5; ownership; a frozen revision
  (route and trigger); the audit rows; the copy to a new revision; the hash unchanged without an adjustment; a
  staffing adjustment kept, and one dropped, when the timeline moves under it; a timeline adjustment dropped when the
  scope shrinks; cost never served to a reader who may not see it (`rule_totals` included).
- `make db-gate` on a fresh database; `validation.sql` passes unchanged.
- Release 2.2.0 is taken by §54's proposal, so this is recorded in `BUILD_LOG.md` under the version the owner names
  (proposed 2.1.3).

### 72.11 Decisions asked of the owner

1. **Only the adjusted phase changes length** (72.3): one more sprint lengthens Build alone; Discovery, Sprint 0, UAT
   and Training keep their calculated weeks unless adjusted themselves. The alternative (re-deriving them from the
   adjusted sprint count) makes one click move four phases.
2. **A hand staffing adjustment stays on its week number** (72.4) and is dropped and listed only when its row or week
   is no longer in the plan, as today when the scope changes. The alternative is to clear every hand staffing
   adjustment whenever the timeline is adjusted.
3. **The bracket on a phase of the bar** reads the returned `calculated_weeks` (72.9). Without it, a Build lengthened
   by a sprint shows no bracket.
4. **The engine takes the timeline adjustment as an optional input** (72.3) and `CLAUDE.md`'s rule is reworded
   (72.10). There is no way to rebuild the plan on adjusted phases outside the engine.
5. **Migration `0030`** as in 72.2.

### 72.12 The owner's approval (2026-12-12), and as built

**The owner, on the five decisions of 72.11:**

1. "is approved and the changes need to be adjustable efficiently without violating the rules of the estimation
   process"
2. "maintain the staffing hours that exist in the roles for every adjustment made"
3. "approved"
4. "approved, do not change the existing pipeline, just add an optional adjustment"
5. "approved"

"Overall, the goal is to enable an estimator to adjust the project timeline without violating the existing rules such
that they can have a flexible timeline based on their evaluated project timeline. The adjustment is optional in the
same way the role number of hours is adjustable."

How each was applied:

- **1 and 4.** The engine's existing path is not edited: `run(..., timeline=None)` reaches the new lines only when an
  adjustment is given, and the rules of steps E to H are applied unchanged to the adjusted phases. Each change is one
  call that recalculates in the same request.
- **2.** Read as the answer to Decision 2: the hours an estimator set by hand in the roles are kept through every
  timeline adjustment. A hand staffing adjustment stays on its row and week and is applied after the plan is rebuilt;
  it is dropped (and listed in the answer) only when its row or its week is no longer in the plan at all. A test holds
  it: `test_hand_staffing_hours_are_kept_on_their_weeks_through_a_timeline_adjustment`.
- **3.** `full_estimate.phases[]` carries `calculated_weeks` on an adjusted timeline, and the bar's bracket reads it.
- **5.** Migration `0030_timeline_adjustment.sql`, as in 72.2.

As built, where it differs from or adds to 72.1 to 72.10:

- **The reason is part of the input hash** (72.6 said it was not). A change of reason alone stores a new run so the
  description carries it; with the reason outside the hash that run and the one before it had the same hash, and
  which of the two a revision showed was left to the clock. The hash of a revision with no timeline adjustment is
  unchanged.
- **A further refusal, `TIMELINE_EMPTY` (422):** the adjustments together may not leave the project without a week.
- **The connector tools answer with the revision payload**, as `set_staffing_adjustment` does (72.7 said "compactly":
  that tool has no compact form). A third tool, `list_timeline_adjustments`, is in the catalogue for the route's GET
  and is not listed. The listed tools are nineteen, with the pass-through's two: twenty-one.
- **`NO_BUILD_TO_ADJUST`** cannot be reached through the routes today, because gate G4 refuses a scope with no build
  hours first; the rule is kept in `timeline_adjustments.problem_of` for a rule set that changes the gates.
- **The fact record:** each `phase:{key}` fact keeps the weeks the rules gave (its sentence stays true) and takes the
  adjusted first and last week and, where adjusted, `adjusted_weeks`; `total_weeks` takes the adjusted total and
  `calculated_total_weeks`. The summary of 72.8 is stored under `fact_record.adjustments.timeline`.
- **What a longer Build does to the price, by the rules.** The rules staff a lane's scoped hours over the Build weeks
  and size the shared roles on the hours the build team works in a week (§52.3). On the worked estimate (320 Developer
  and 160 Consultant hours, Medium, Medium, Onshore) one more sprint takes the build team from 60 to 45 hours a week,
  so the Project Manager, Business Analyst, Solution Architect and Offshore QA each fall a band: 2,320 staffed hours
  for $527,625 on the calculated 19 weeks become 1,635 for $378,175 on 21. A week added to a phase other than Build
  adds a week of every role that spans the project. Both are the rules applied to the adjusted phases, which is what
  was approved; the first is stated here because it may not be what an estimator expects of a longer project.
