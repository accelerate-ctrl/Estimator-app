# BUILD_LOG — Zennify Estimator

Every phase gate is recorded here before the next phase begins (CLAUDE.md: definition of done).

---

## Phase 0 — Database (the bedrock)

**Date:** 2026-08-25 · **Actor:** accelerate@zennify.com via Claude Code (session-run pipeline)
**Environment:** PostgreSQL 16.13 (Ubuntu 24.04) · Python 3.12 · pandas 3.0.5 · openpyxl 3.1.5 · psycopg2 2.9.12
**Plan approval:** PLAN.md approved by the product owner on 2026-08-25 ("The plan is comprehensive and approved"), including the section-9 approaches: prototype evidence extracted from the asset embedded in `prototype_estimator_standalone.html`, GitHub Actions as the test CI, the handoff committed to the repository.

### What was built

- `db/migrations/0001_schema.sql` — byte-identical to `handoff/database/schema.sql` (sha256 `edd2b21a419b…`); asserted by `db/migrate.py` and by CI on every run, so DDL can never be silently rewritten.
- `db/migrate.py` — ordered, checksummed, transactional migration runner with an advisory lock; re-running is a no-op (verified: "0 applied, 1 already in place").
- `db/bootstrap/roles.sql` + `verify_grants.sql` — the three database roles of document 01 §13.3.7; app role read-only on capref/offref, audit and insight events append-only. All four grant probes fired (G1–G4).
- `seed/verify_sources.py` — all 7 checksums in `SHA256SUMS.txt` verified (hard stop on mismatch).
- `seed/extract_prototype_data.py` — extracts the prototype `DATA` script (gzip+base64 asset `755636da-…`) from the standalone HTML and refuses to proceed unless it matches the facts register: 387 items / 8 crosswalk platforms / 61 rows / 575 links / 27 svc items. All matched.
- `seed/load_backend.py` — the delivered reference loader, wiring-only adaptation (paths, env connection, DDL removed because migrations own it). Its witness-resolution output is diffed against the delivered `prototype_witness_unresolved.json` on every seed: **identical**.
- `Makefile` (`make db-gate` = fresh DB → migrate → bootstrap → seed → validate → grants), `docker-compose.yml` (postgres:16), `.github/workflows/ci.yml` (the same gate on every push).

### Gate result: PASSED end-to-end on a fresh database

- All 18 section-A fidelity checks **true** (387 rows; blanks 13/188/109/239 preserved; 851 L2 / 136 L1 keys / 143 L3 / 5,358 pairs / 12,201 L4 / 24 aliases; 13 offerings / 52 aliases / 854 links; bridges all PROPOSED, nothing approved; derived views empty; no L4-name or Pillar dependence in filters).
- All **4 structural rejections fired**, each naming its rule (unbridged L3; item widening; approval before Platform bridge; override without reason).
- Simulated-approval convergence: **69** groups bridged, **375** items with capability, **342** with ≥1 offering, **1,188** item-offering pairs, 0 unclassified gaps, 3 groups without bridge (the two Change Management groups and Data Migration) — exactly the facts register.
- Narrowing test: SI-DC-037 → ITEM_SUBSET (1 row); SI-DC-038 stays GROUP_INHERITED.
- Publication test: candidate under Data Cloud / Identity Resolution published as **SI-DC-058**, inheriting L1 `P4C1.4`, L2 `P4C1.4.2`, L3 `L3-SF-DATA-CLOUD` and 7 offerings with zero mapping steps; rolled back; post-rollback state clean (387 items, nothing approved).
- Insight checks: 9 tables + training view; owner pseudonymised; smoke line resolves to Level 2 Hours × 3.

### Additional QA beyond validation.sql (rolled-back transaction)

- `SI-DC-037` found by **all three filters** (platform Data Cloud/Identity Resolution; capability P4C1.4 → P4C1.4.2; offering OFF-DATA-MOD) with the identical trace each way.
- Trace coherence: L2 `P4C1.4.2` "Identity Resolution & Unified Customer Profile" → L1 `P4C1.4` "Master & Reference Data Management"; **L3 justification** `L3-SF-DATA-CLOUD` (Salesforce Data Cloud); **L4 evidence** "Calculated Insight for Identity Resolution & Unified Customer Profile".
- All four Identity Resolution items share the identical L2 set (group inheritance coherent).
- Offering display order follows the prototype rule (highest overlap, then offering code); primary is an ordering marker, not a decision.

### Code review of the phase (independent pass + fixes, gate re-run after)

Five findings, all fixed and re-verified: (1) `psql | tee` masked psql's exit code — Makefile now runs bash with `pipefail`, and `check_validation.py` additionally rejects any `ERROR:` line (negative test: validation against an unseeded database exits non-zero); (2) an inherited `DATABASE_URL` could redirect the python steps away from the pipeline's database — the Makefile blanks it; (3) the schema-of-record byte-identity guard in `migrate.py` fired only when `0001_schema.sql` sorted first — it now fires unconditionally and aborts if the file is missing; (4) CI ran twice per PR commit — push trigger narrowed to `main`; (5) the grant smoke test had no positive probes — it now proves the permitted write paths for both the app role (audit insert, event insert, estimate insert, mapping/gsim update: G5) and the sync role (capref update, STALE marking, audit insert: G6–G7). Final gate re-run after all fixes: **PASSED**.

---

## Phase 1 — Backend foundation

**Date:** 2026-08-25 · **Environment:** Python 3.12.3 venv · FastAPI · psycopg 3 (pool) · PostgreSQL 16.13 (seeded via `make db-gate`)

### What was built

- `backend/app`: FastAPI service. `identity.py` reads the Identity-Aware Proxy assertion headers (`X-Goog-Authenticated-User-Email`/`-Id`), with the local stub accepting the same headers plus `X-Dev-User` — the identity contract is identical, no mock sign-in. Every request upserts `auth.app_user` and reads `auth.user_role` (flow F01); non-zennify.com accounts and inactive users are refused with named errors.
- Read endpoints (13 OpenAPI paths): `/api/me`, `/api/reference/release`, `/api/scope-items` (one rail at a time — platform/group, L1/L2, offering — plus search over template, description, guidance, questions), `/api/scope-items/platforms` (rail tree with distinct counts), `/api/scope-items/{id}` (+`/capabilities` with L3 justification, L4 evidence and basis; +`/offerings` in display order), `/api/capabilities/l1` (+L2 drilldown, +items per L2), `/api/offerings` (+items per offering), `/api/data-quality` (role-gated: GSIM Steward, Administrator).
- Item sets come from the three database filter functions; counts are distinct identifiers computed in SQL over the same views the functions read (TRD-API-005). The interface computes nothing.
- `errors.py`: the database-rule → named-error translation layer (constraint names + trigger message patterns), wired as a global psycopg exception handler (TRD-API-004).
- Connection pool per app instance (lifespan-owned); request-scoped transactions.

### Gate result: PASSED — 23 contract tests green against the seeded database

- Identity: request without identity → 401; non-zennify account → 403 `EMAIL_NOT_ZENNIFY`; IAP-prefixed header accepted; sign-in upserts the user record; roles read from `auth.user_role`; inactive user refused; data quality requires the steward role.
- With every proposed bridge approved in the test transaction (rolled back, as in validation.sql): the union of the capability endpoints' item sets across all 136 L1 keys is **375**; the union across all 13 offerings is **342** through **1,188** item-offering pairs — exactly what validation.sql predicts; every per-node count equals its distinct id set (database-computed).
- `SI-DC-037` returns the identical trace via all three rails; its trace panel shows L2 `P4C1.4.2` → L1 `P4C1.4` "Master & Reference Data Management" with **L3 justification** `L3-SF-DATA-CLOUD` and the **L4 evidence** feature, basis GROUP_INHERITED; its 7 offerings arrive in display order with the first marked primary.
- Before approval the capability rail is empty and `SI-DC-037` shows linkage status PROPOSED; Change Management items show NO_CAPABILITY_LINK once classified.
- Live-server smoke test (uvicorn): identity, platform rail and OpenAPI (13 paths) verified over HTTP.
- CI extended: the contract tests now run after the database gate on every PR.

### Code review of the phase (independent pass + fixes, tests re-run after)

Six findings, all fixed: (1) auth failed open — an unset `ESTIMATOR_ENV` now defaults to production, so the identity stub exists only when the environment is explicitly local (test added); (2) plain IAP headers are spoofable — iap mode now verifies the signed `x-goog-iap-jwt-assertion` against Google's IAP public keys and the configured audience, and refuses stub headers (test added); (3) identity was keyed inconsistently (IAP subject vs e-mail) — now keyed on the lowercased e-mail, the workspace invariant the database itself enforces; (4) search treated `%`/`_`/`\` as LIKE wildcards — metacharacters are escaped, verified against the two source rows that contain a literal `%` (test added); (5) an unseeded database crashed the release endpoint with a raw 500 — it now uses the guarded release lookup; (6) the app never assumed the restricted database role, leaving the Phase 0 grant boundary inert — every pooled connection now runs `SET ROLE estimator_app` (configurable via `ESTIMATOR_DB_ROLE`), and the contract tests run under that role too, so the capref/offref read-only and append-only rules are exercised on every test run. Final suite after all fixes: **26 passed**.

---

## Phase 2 — Estimates

**Date:** 2026-08-25 · **Environment:** as Phase 1, plus openpyxl for the worksheet import and Excel export

### What was built

- **Estimate management** (`estimates.py`): estimates with revision 1 on create; adding a GSIM line copies all 13 source fields into `snap_*` columns and freezes capability and offering attribution **in the same transaction** from the derived views; custom lines carry user values (monotonic hours enforced); line edits (tier, quantity, deal assumptions, override with mandatory reason, story) with per-field insight events; new revision copies lines **from their snapshots** (never re-read from gsim) including attribution, supersedes the previous revision; submit/approve/reject with the approver role; archive hides, never deletes; estimates owner-scoped with approver/admin visibility.
- **Calculation seam** (`calculation.py`): rule `v1-hours-only` resolves each line via `estimate.line_resolved_hours()` and aggregates hours by role and platform **inside the database** (no float round-trips); every run records the rule version and a sha256 of the canonical validated-input snapshot; validate reports the three warning kinds (blank Estimating Factor, custom line, override present), nothing blocks in v1; v2 columns stay NULL.
- **Import** (`imports.py`): the prototype's parse exactly — "scope" sheet else first, "Platform" header in the first 20 rows, platform+name then name-only matching with the leading "new –" marker stripped, override flagged when |master tier×qty − sheet| > 0.01; preview stored in `import_job`/`import_row`; **nothing written until confirm**, and every flagged override needs a reason at confirmation; unmatched rows become custom lines with per-unit base hours.
- **Export** (`exports.py`): Full Estimate sheet (lines, tier, quantity, resolved hours, attribution — no rates, no financials) plus the reserved Phases sheet; recorded in `export_job`; served through a signed, expiring link (HMAC token locally, GCS signed URLs in Phase 5).
- **Publication path of F10** (`candidates.py`, completing the vertical slice; full review screens in Phase 3): promote a custom line to a candidate (13 user values, blanks stay blank, duplicate checks recorded), steward review, `govern.publish_candidate()` publication, idempotent on retry.
- Every change appends an `insight.estimate_event` and an `audit.audit_event` in the same transaction.

### Gate result: PASSED — 49 tests green, including the vertical slice end-to-end

1. `SI-DC-037` found through all three filters with the identical trace (L2 `P4C1.4.2`, L1 `P4C1.4`, L3 `L3-SF-DATA-CLOUD`, 7 offerings).
2. Added at Moderate × 3: snapshot exact, attribution frozen, resolved hours **48 = Level 2 Hours × 3**.
3. Calculated with `v1-hours-only`: run recorded with a 64-char input hash; hours by role {Consultant: 48} and platform {Data Cloud: 48}.
4. GSIM changed underneath (description + hours): revision reopens **identically**; recalculation still 48 from the snapshot.
5. Revision 2 supersedes revision 1; both retained; superseded revision refuses edits (`REVISION_IMMUTABLE`).
6. Custom line under Data Cloud / Identity Resolution promoted, approved, published as **`SI-DC-058`**, inheriting L1/L2/L3 and the 7 offerings with zero mapping steps; the originating line linked with its snapshot untouched; publish idempotent.

Also proven: same input ⇒ same hash (and a changed input changes it); override without reason refused as `OVERRIDE_NEEDS_REASON` naming the rule (database check surfaced through the translation layer); one saved line ⇒ exactly one pseudonymised `insight.v_training_line` row; the event log records the full change history in order; import preview/confirm/reject semantics and double-confirm refusal; export workbook carries no rate or revenue column anywhere.

### Code review of the phase (independent pass + fixes, tests re-run after)

Six findings, all fixed with regression tests: (1) the line idempotency lookup could return a line from another owner's revision — it now refuses a line id that belongs to a different revision (`ID_TAKEN`); (2) a changed override silently inherited the reason written for a different value, and a reason-only edit was ignored — a new override value now requires its own reason and a reason-only edit works; (3) export paired the "latest" run with current lines by timestamp — it now selects the run whose **input hash matches the lines as they stand**, refusing `CALCULATION_STALE` otherwise (timestamps proved ambiguous inside one transaction); (4) import confirm could snapshot values the preview never showed — confirm now re-verifies each matched row (still published, override flag unchanged) and refuses `IMPORT_PREVIEW_STALE`; (5) approving/rejecting a revision of an archived estimate resurrected it — both now refuse `ESTIMATE_ARCHIVED`; (6) the revision-copy attribution insert relied on physical column order — rewritten with explicit column lists. Final suite: **53 passed**.

---

## Phase 3 — Governance

**Date:** 2026-08-25 · **Environment:** as Phase 2, plus pandas for the synchronisation staging

### What was built

- **Capability Mapping Review** (`mapping_review.py`, F11): the pending queue (`dq.v_pending_review`), Platform/Group/item-link listings with the implied L2/L1/L3 per row and the structural-check state (rows locked while the Platform bridge is unapproved), propose and decide endpoints. The database triggers stay the enforcement point — violations surface as the rule's own words (`PLATFORM_BRIDGE_NOT_APPROVED`, `ITEM_LINK_WIDENS_GROUP`, …). Every decision audited.
- **Offering Mapping Review** (`offering_review.py`, F12): derived membership with overlap and display order, include/exclude exceptions (always with a rationale), offering classifications with the domain-correct vocabulary; approvals feed the Offering rail instantly through the effective view.
- **Candidate governance completed** (F10): new-Group candidates carry Group-to-L4 bridge proposals (inserted as PROPOSED rows by `publish_candidate()`); sibling-group suggestions (the group capability profile); the unbridged path classifies `NO_CAPABILITY_LINK` so the gap is visible.
- **Reference Synchronisation** (`jobs/catalogue_staging.py` + `jobs/sync_catalogue.py` + `sync.py`, F13): staging parses the four Pillar files with the seed loader's exact expressions (parity is what makes re-runs no-ops); validation checks identifiers, parents, cached status cells and offering-tab drift; the impact report lists added/removed/renamed L2/L3/L4, alias and offering changes; a changed release applies **whole in one transaction** — reference rows, current-flag flip, reviewed bridge rows carried forward where their target survives (origin SYNC, decision provenance preserved) and marked STALE on the old release where it does not; nothing reviewed is ever deleted; runs and issues recorded; identical files ⇒ recorded run, zero changes; changed content under an unchanged label is refused. Runs under the synchronisation role — the app role cannot write the reference schemas.
- **Audit screen** (`audit_log.py`): filterable log, Auditor/Administrator only.

### Gate result: PASSED — 75 tests green after a fresh `make db-gate` (CI parity)

- F10: candidate under a bridged Group inherits linkage (Phase 2 slice); under an unbridged Group it is classified `NO_CAPABILITY_LINK` (PRD-AC-009); new-Group proposals become PROPOSED bridge rows on publication.
- F11: the queue lists exactly the seeded 61/191/637/27 proposals; a Group row cannot be approved before its Platform bridge (PRD-AC-004, named by the trigger); approval order platform→group makes the capability filter return the Group's items instantly; an item cannot be linked wider than its Group (PRD-AC-005); narrowing flips the item to ITEM_SUBSET while siblings stay GROUP_INHERITED; stewards propose but cannot approve; every decision audited.
- F12: EXCLUDE removes the offering from trace and rail together; INCLUDE appears as COMMERCIAL_EXCEPTION; an approved classification clears the data-quality gap (absence is a reviewed state); rationale mandatory.
- F13: re-running on the same files produces zero changes twice, both runs recorded; a v7.2 apply carries approved bridges (origin SYNC, reviewer preserved), marks the orphaned Identity Resolution rows STALE back into the queue, reports the L2 rename (PRD-AC-010), keeps both releases, and leaves the saved estimate line and its revision's release untouched; a validation failure applies nothing; offering sync reports the P3/P4 drift without applying.
- F14: data quality (Phase 1) + audit screen role-gated and filterable.

### Code review of the phase (independent pass + fixes, tests re-run after)

Eight findings, all fixed: (1) staging hard-pinned the v7.1 filenames and label, making the new-release path unreachable in production — the four Pillar files and their common label are now discovered by glob from what is actually present; (2) candidate group-bridge proposals pinned an old release id forever — a sync now re-points unpublished proposals whose target survives and drops (with an audit record) the ones whose target vanished, and re-proposing re-points at the current release; (3) carried rows' old-release copies stayed in the review queue undecidable — they are now RETIRED (a status transition, nothing deleted; STALE rows remain for re-review), so the queue holds one actionable copy per row; (4) the offering-only sync silently dropped offering-status ERRORs — the issue vocabulary now keeps them in the offering filter; (5) four proposers had a select-then-insert race — all now use `ON CONFLICT DO NOTHING` with an idempotent re-read; (6) the unchanged-release check compared checksum *sets* — now the exact per-file map; (7) an unknown sync-run id returned an empty 200 — now 404; (8) an inline current-release query lost the seeded-database guard — replaced with the shared helper. Final suite: **75 passed** after `make bootstrap` re-applied the extended sync-role grants.

---

## Phase 4 — Interface

**Date:** 2026-08-25 · **Environment:** React 18 + TypeScript + Vite (Node 22), served by the same FastAPI service (TRD-ARC-005); Playwright with the preinstalled Chromium

### What was built

- The shell with role-based left navigation and the persistent header showing the current catalogue release; the sign-in panel with the access-denied state (no email field, no mock chooser; the localhost-only development stub sets the same header the proxy would).
- **Scope Catalogue**: the three-pane workspace — rail column (segmented Platform / Capability / Offering / Sales Play‑reserved), results grid with distinct counts from the database, and the trace panel with its three sections: *From the GSIM* (13 fields verbatim, blank markers), *Capability* (L1→L2 with the L3 platform as **Justification**, feature names as **Evidence**, and the basis), *Offerings* (display order, primary marker, alignment, classification when absent).
- **Estimate workspace**: catalogue left two-thirds, cart right third, actions bar (Validate, Calculate, Save, New revision, Import, Export, Submit, Settings, Custom line); cart lines with tier/quantity/deal-assumptions/override-with-mandatory-reason, inline warnings, frozen attribution; settings drawer with risk labelled *reference only* and the release and rule in force read-only; custom-line form (13 fields, monotonic hours); SDW import preview with per-row match method and required override reasons; **Results** with run id, rule version and input hash, and the financial panel present, disabled, labelled *Available in version 2* with no sample figures.
- Governance screens: GSIM Administration (candidate queue, checks, review, publish with the inherited-linkage or NO_CAPABILITY_LINK notice), Capability Mapping Review (three tabs, locked rows naming the unapproved prerequisite), Offering Mapping Review, Data Quality (nine views with owner routing), Reference Synchronisation (releases, runs, impact report), Audit.
- Design tokens from the brief §7 (the prototype palette, DM Sans); database rule violations surface as the rule's own words in the error notices.

### Performance fix found by the acceptance tests

The catalogue endpoints originally joined `mapping.v_scope_item_trace` per row; under full approval the correlated subqueries made a 200-item page take ~9 s and even a single-item trace ~8 s — far beyond TRD-PRF-001's one-second budget, and the browser tests caught it as stuck panels. The API now computes the identical linkage **set-based** (each derived view evaluated once per request): 200-item page ≈ 60 ms, single-item trace ≈ 65 ms. The schema of record is untouched; `validation.sql` still proves the views, and the contract tests prove the API returns exactly the sets the views define.

### Gate result: PASSED — 13/13 Playwright tests green (after `make db-gate`, with the 78-test contract suite green in the same run)

PRD-AC-001 (387 items, fields verbatim, blanks marked) · AC-002 (an L2 filter returns every item of the bridged Group once, with L3 justification and L4 evidence in the panel) · AC-003 (identical trace via the Offering and Capability rails) · AC-004 (a Group row cannot be approved before its Platform bridge — refused with the trigger's own words, and shown locked with the reason) · AC-005 (`ITEM_LINK_WIDENS_GROUP` named on an out-of-bridge item link) · AC-006 (16×3 = 48 hours; the master changed underneath; the revision reopened and recalculated identically) · AC-007 (override without a reason refused; with a reason the override wins: 99 hours) · AC-008 (candidate under the bridged Group published as **SI-DC-058** with L1/L2/L3 and 7 offerings, no mapping step) · AC-009 (unbridged Group ⇒ proposed `NO_CAPABILITY_LINK`, the item visible in Data Quality's items-without-capability) · AC-010 (**a real v7.2 release applied through the UI** from value-frozen copies of the actual files with a renamed L2 and a reworked witness feature: the impact report lists the rename, the orphaned Identity Resolution rows return to the review queue as STALE, both releases retained, and the saved estimate still shows its snapshot-resolved 99 hours) · AC-011 (non-Zennify identity sees access denied; no identity sees only the sign-in panel; group membership itself is IAP, in front of the service).

Issues the browser suite caught and this phase fixed: the two trace-performance defects above; a promote-then-navigate race that cancelled the in-flight request; "Add to GSIM" still offered on a custom line already linked to its published identifier; the review listings hid STALE rows (they live on the old release by design — listings now include them, rejecting a stale row clears the queue, and approving one is refused with `STALE_TARGET_GONE` since its target no longer exists); an anonymous test context silently inheriting the suite's identity headers.

### Code review of the phase (independent pass + fixes, full chain re-run after)

Six findings, all fixed: (1) the SPA fallback allowed path traversal outside the built bundle — now resolved-path-checked; (2) the Cloud Build gate step needed `psql` and the pipeline scripts in the image — the Dockerfile now installs postgresql-client and psycopg2 and carries `db/`, `seed/` and the pipeline inputs; (3) the CI acceptance step assumed a repo-root venv that CI never created — CI now builds the same `.venv` layout local dev uses; (4) the set-based list invented a primary offering when no surviving row carried the marker — now `FILTER (WHERE is_primary)`, NULL exactly when the trace view is NULL; (5) resolved pattern-change records re-opened every night — dedupe now keys on evidence, so only genuinely new evidence re-queues an item; (6) the co-occurrence thresholds were dead constants — the minimum-support gate and the lift-shift detection now exist.

---

## Phase 5 — Google Cloud

**Date:** 2026-08-25

### What was built

- `infra/modules/estimator` + `infra/{development,staging,production}`: per-project Terraform for the topology of document 01 §13 — VPC with private services access; Cloud SQL 16 (private IP only, IAM authentication, backups 02:00 ×14, 7-day PITR, deletion protection, flags `log_min_duration_statement=500` / `max_connections=100` / pgaudit `ddl,write`; zonal `db-custom-1-3840` dev/staging, regional `db-custom-2-7680` production); the Cloud Run service (concurrency 80, min 0/1) behind an **IAP-enabled HTTPS load balancer** (serverless NEG → IAP backend service → managed certificate), ingress restricted to the load balancer, the app verifying the signed IAP assertion; Cloud Run jobs + Scheduler (`catalogue-sync` weekly with the sources bucket mounted read-only, `insight-nightly`, `dataset-snapshot` monthly); the four buckets (sources versioned-immutable, sdw-uploads, exports, datasets); Secret Manager; Artifact Registry; log-based alerts for failed synchronisation runs and failed logins. All `.tf` files parse-validated.
- `cloudbuild.yaml`: image from a tagged commit → push → **migrate + roles + seed + validation.sql against the environment's database** (the deploy stops on any failure — TRD-TST-007) → Cloud Run deploy with the IAP audience from the Terraform output. Promotion between environments reuses the image tag.
- The insight jobs the intelligence layer requires in v1 (document 07 §13): `insight_stats` (nightly per-item usage statistics for 90/365/all windows, co-occurrence with lift, hours-drift flag, and pattern-change records with evidence — GSIM hours changed, item retired, override trend, tier/quantity shifts; never touches GSIM hours) and `dataset_snapshot` (monthly pseudonymised JSONL extract of the training view — no identity, client name or free-text reasons — registered with row count, checksum, GSIM snapshot and release; refuses non-production environments).
- `RUNBOOK.md`: local start, deployment and rollback, synchronisation operations, the monthly backup restore test, the monthly dataset snapshot, access management. `docs/openapi.json`: the generated API specification (59 paths). `Dockerfile`: one container for the service and the jobs.

### Gate status

**CLOSED — 2026-08-26.** The Development environment was provisioned in
Google Cloud project `drive-indexer-493611` and the migration pipeline ran
against its Cloud SQL instance `drive-indexer-493611:us-central1:estimator-development`
(PostgreSQL 16, Enterprise edition, private IP only) as the `estimator-db-gate`
Cloud Run job. Execution `estimator-db-gate-6j27n` **succeeded**: migrate →
roles + IAM-user grants → seed → `validation.sql` → `check_validation.py`.

Recorded from that execution's logs:

- **Migration:** `applied 0001_schema.sql (edd2b21a419b…)` — the byte-identity
  guard against the schema of record passed in the cloud exactly as locally.
- **Sources:** all 7 checksums verified; prototype extraction
  `sha256 6dc6bb876784383e69a191fdb4e5ed93dfb81158f3b9717149752924c1e0cfa7`
  (387 items / 61 crosswalk rows over 8 platforms / 575 item links / 27 service items).
- **Seed:** 387 GSIM rows; release 1 with 851 L2 / 136 L1 / 143 L3 / 5,358 L2–L3
  pairs / 12,201 L4; 13 offerings / 52 aliases / 854 offering-to-L2 links;
  191 group→L4 and 637 item→L4 proposals; 43 witnesses resolved by pair.
- **Every `validation.sql` check returned `t`**, including: GSIM = 387;
  SI_ID unique and well-formed; composite Platform+Group+Template unique;
  10 platforms / 6 roles / 72 groups / 149 factors; blanks preserved
  13 EF / 188 Assumptions / 109 Guidance / 239 Questions; no capability,
  offering or L-columns on `gsim.scope_item`; catalogue and offering counts as
  above; every L4 row on a Tab-2 (L2,L3) pair; no filter depends on L4 names or
  Pillar; derived views empty while nothing is approved; bridges PROPOSED only
  with **0 APPROVED anywhere**; no derived view joins on display names.
- **All four structural rejections fired** as `PASS(1)`–`PASS(4)` notices:
  L4 on an unbridged L3; item linked wider than its Group; group bridge approved
  before its platform bridge; hours override without a reason.
- **Simulated approval, then rolled back:** 69 groups bridged, 375 items with
  capability (375 GROUP_INHERITED / 0 ITEM_SUBSET), 342 items with offerings,
  1,188 item×offering rows, **0** items needing NO_CAPABILITY_LINK review,
  3 groups still unbridged; platforms without an L3 counterpart are exactly
  Change Management and Data Migration.
- **Publication:** `SI-DC-058` — the next Data Cloud sequence — inherited
  `P4C1.4` → `P4C1.4.2` → `L3-SF-DATA-CLOUD` → 7 offerings with zero mapping
  steps, and the audit event was written; state after rollback: nothing
  approved, 387 items.

The gate no longer depends on this repository's local PostgreSQL: the same
pass list now holds on the deployed database.

### Amendment (2026-08-25, post-merge): private-IP database connectivity

Preparing the first real deployment surfaced a connectivity gap in the merged
Phase 5 infrastructure: the instance is private-IP only (TRD-SEC-003), but the
Cloud Run service and jobs had no VPC egress and no mechanism for IAM
database-authentication tokens, and the Cloud Build `migrate-seed-validate`
step cannot reach a private-IP instance from the default build pool at all.
Resolved without touching application code or DDL:

- `docker/entrypoint.sh` + `Dockerfile`: the container entrypoint starts the
  Cloud SQL Auth Proxy (v2.16.0, pinned) when `CLOUDSQL_INSTANCE` is set,
  serving the same `/cloudsql/<connection name>` socket `DATABASE_URL` always
  pointed at, with `--auto-iam-authn` when `CLOUDSQL_AUTO_IAM=1`. Local and
  CI runs are untouched (variable unset → direct exec; verified).
- `infra/modules/estimator`: Direct VPC egress on the service and all jobs;
  managed Cloud SQL volumes replaced by the entrypoint proxy; jobs invoke
  their module entry points via `args` so the entrypoint still runs; new
  unscheduled `estimator-db-gate` job runs the migration pipeline in-VPC as
  the built-in `postgres` user (Terraform-generated password in Secret
  Manager, `estimator-db-admin-password`), including the IAM-user role grants
  that were previously a manual step; on an initialised database it verifies
  migrations and re-applies roles, never re-seeds.
- `cloudbuild.yaml`: the gate step now updates and executes `estimator-db-gate`
  (`--wait`; a failed execution still stops the build before deploy —
  TRD-TST-007). The `_DATABASE_URL` substitution is gone: no database
  credential enters the build.

Validation here: all `.tf` files parse; `cloudbuild.yaml` parses; entrypoint
passthrough and failure branches exercised.

The first real deployment (2026-08-26) then exposed six further faults, each
fixed at the source and re-applied:

1. **Alert policies** used `resource.type!="none"`; Cloud Monitoring rejects
   negated resource-type restrictions. Now names the monitored resource each
   log-based metric draws from (`cloud_run_job`, `cloud_run_revision`).
2. **Cloud SQL edition**: new instances default to Enterprise Plus, which
   rejects the `db-custom-*` tiers document 01 §13.3 specifies. Pinned to
   `ENTERPRISE`, keeping the designed tier and cost.
3. **Load balancer could not invoke Cloud Run**: a serverless NEG carries no
   Cloud Run identity, so every request through IAP would have been refused.
   Added the invoker grant; access control remains the load-balancer-only
   ingress plus IAP plus the app's own assertion check.
4. **The download-signing secret had no version**, so the container could not
   start — `version = "latest"` resolved to nothing. Terraform now generates
   the HMAC key once per environment.
5. **No graph edge to the secret versions or their IAM grants**: the service
   and the gate job referenced only the secret container, so Terraform was
   free to deploy before either existed (Cloud Run reports an unreadable
   secret as "not found", indistinguishable from a missing version). Both are
   now explicit dependencies.
6. **Cloud Run deletion protection** (provider 6.x default) wedged the stack
   after a failed create: Terraform planned a replacement and its own
   protection refused it. The stateless service and jobs are now replaceable;
   Cloud SQL keeps its protection.

Two further faults in the gate job itself: the four structural rejections
arrive as psql NOTICEs on **stderr**, but only stdout was captured, so the
checker saw no PASS notices and failed an otherwise clean run; and validation
sat inside the not-yet-seeded branch, so a second execution would skip it.
Both fixed — see the gate record above, which that corrected job produced.

### Access review (2026-08-26)

Reviewed after the Development deployment, on the product owner's request,
with attention to Secret Manager. `infra/scripts/verify_iam.sh` was added to
make the check repeatable and read-only; it runs against the live project.

The application's own grants were correct: each secret readable by exactly one
identity (`estimator-download-secret` by the API, `estimator-db-admin-password`
by the jobs identity), per-secret rather than project-wide, neither exposed to
`allUsers`, and each with one enabled version; the sources bucket read-only to
the jobs identity; no public IP on the database.

Two grants of ours were wider than the work needs, both narrowed:
`roles/run.invoker` for the jobs identity was project-level (it could invoke
every Cloud Run service in the project, which matters where the project hosts
other applications) and is now scoped to the estimator's three scheduled jobs;
and the service still granted `allUsers` `run.invoker`, redundant once the IAP
service agent had its own binding, now removed.

The review also surfaced a retired application's deployer service account
holding `roles/secretmanager.admin` project-wide, plus `run.admin` and
`iam.serviceAccountUser` — a deploy-as path to whatever the runtime identities
could read. The product owner deleted the account and its stale bindings.
`roles/owner` (two named people) and `roles/editor` (the default compute
service account) remain and are expected; a purpose-built build identity is
the right answer for Production rather than the default with Editor.

The verification script now reports all three classes of reach — explicit
Secret Manager roles, basic roles, and deploy-as paths — so the reachable set
is visible rather than implied. Final run: all checks pass.

### Prototype alignment and linkage coverage (2026-08-26)

On the product owner's direction after first use of the Development
environment: follow the prototype's interface, keep every mapping
database-driven, and prove the linkage coverage rule.

**Linkage coverage, proven on the seeded data under full bridge approval:**
387 items; 375 carry >=1 L1 capability and >=1 L2 sub-capability; the 12
without are exactly the out-of-catalogue exception, enumerated per group
(Change Management Assessment 5, Change Management Delivery 6, Data
Migration 1), each classified NO_CAPABILITY_LINK; unexplained gaps: 0.
342 items also carry >=1 offering; the 33 with capability but no offering are
a source-data fact - their L2s (e.g. P4C1.1.5, P2C1.4.1) have no offering
link in the catalogue's own Tab 12, which maps 458 of 851 L2s - surfaced on
Data Quality for reviewed commercial-exception INCLUDEs, never invented.
New-item seamlessness is the Group-inheritance design, proven by the
SI-DC-058 publication inheriting L2 -> L1 -> L3 -> 7 offerings with zero
mapping steps, locally and on the deployed instance.

**Interface restructured to the prototype's shape** (reference only - no
prototype data): the landing card (shown only when the Identity-Aware Proxy
identity is missing or refused; IAP + Okta federation performs the actual
Zennify sign-in), the home screen with the prototype's hero, live library
count, primary actions and MY ESTIMATES cards, and a slim topbar with the
governance screens behind a role-gated menu. Workspace and Results keep their
database-driven rails, trace, cart and settings drawer, which already follow
the prototype's behaviour. Steward approval of the seeded bridges
(infra/scripts/approve_seeded_bridges.sh, run as a named reviewer) is what
populates the capability and offering rails, per the APPROVED-only rule.

Gate re-run after the change: fresh database PASSED; 78 contract tests and
all 13 acceptance tests green against the new interface.

### Interface rebuilt against the prototype's own stylesheet (2026-08-26)

The product owner reported that the deployed application did not look like the
prototype: no landing screen, navigation the prototype does not have, and no
design to speak of. Two causes, both now addressed.

**What is deployed is v1.0.0** — the first image, built before the interface
work. It carries the original left-hand governance rail, which is what "features
that were not in the prototype" refers to. Nothing after that image has reached
Cloud Run.

**The interface itself was aligned by eye, not by measurement.** The prototype's
real design is embedded in `handoff/reference/prototype_estimator_standalone.html`
as its own HTML template with inline styles; it was extracted and used as the
specification (behavioural and visual reference only — never a data source):

- **Landing** — the prototype's two-panel sign-in: the pitch on the left
  (wordmark, `INTERNAL TOOL · SCOPE & ESTIMATION`, the 46px headline, the three
  capability chips) and the account gate on the right, with the Google mark on
  the button. The copy states version 1's truth — hours only, no rates or
  timeline — rather than the prototype's mockup wording.
- **Shell** — the 48px dark-teal bar: wordmark, `ESTIMATOR`, the release in
  force, the signed-in address, and the governed screens behind one menu.
- **Home** — eyebrow, 38px greeting, the live library count, `New estimate`,
  `MY ESTIMATES · SAVED UNDER …`, the dashed empty state and the estimate rows
  with their revision, status and hours.
- **Workspace** — the prototype's build bar (back to My estimates, the estimate
  identity, every action) over the 274px facet rail with its pill facets and
  `FIND SCOPE BY` label, the search above the item cards, and the cart panel.
- **Results** — the bar you came in through, the headline figure, the statistic
  cards, hours by platform, the lines in the revision, the run provenance, and
  the version 2 panel, present and disabled with no sample figures.
- **Tokens** — the palette, type scale, radii and spacing are the prototype's
  own values (`#f5faf9` ground, `#1c4a4d` ink, `#185f60` primary, 8px controls,
  12px cards, the 10px letter-spaced labels), replacing the approximation.

Gate re-run after the change: fresh database PASSED; 78 contract tests green;
all 13 acceptance tests green (AC-011 now asserts the prototype's own button
wording, "Sign in with Google").

### Interface rebuilt from the prototype's own assets and template (2026-08-26, second pass)

The first alignment pass matched the prototype's measurements but not its
substance: no logo, no artwork, the wrong typeface, an oversized approval
badge the design never had, no way to add scope of your own, and no named
full-estimate structure. The prototype's standalone HTML carries all of it in
a bundler manifest; it was extracted and used directly (behavioural and visual
reference only — never a data source).

**Assets now served by the application itself** (`frontend/public/brand/`): the
Zennify wordmark in both weights, the mark used as the favicon, the two landing
illustrations, and the four DM Sans woff2 files. The interface no longer links
to Google Fonts at all — nothing behind the Identity-Aware Proxy should depend
on an external host, and the typeface was the reason the deployed application
did not look like the prototype.

**Screens rebuilt to the extracted template**: the landing (wordmark, artwork,
the 46px headline and the account gate); the 48px shell bar carrying the
wordmark; home; and the build screen — compact item cards with the L1/L2/L3
hour chips, the Add control with its quantity, an inline Traceability
expander instead of a side panel, and the small state pills the prototype
uses (an approved item says nothing at all; only an exception speaks).

**The two ways of adding scope of your own, which were missing entirely**:
"+ Custom (this estimate)" adds a custom line, and "+ Add to library" proposes
a Scope Item for the Global Scope Item Master. Both are governed: a proposal
creates a `govern.scope_item_candidate` (new endpoint `POST /api/candidates`,
`origin_line_id` NULL — no DDL change), never a GSIM row. Publication remains
the GSIM Steward's decision and still inherits the Group's approved linkage.

**Full estimate**: the results screen now carries the prototype's named
sections — phases, role summary, week-by-week allocation — with the version 2
columns present, empty and labelled, plus Export to Excel.

**Administration**: `POST/GET /api/admin/*` and the Access administration
screen assign roles inside the application (PRD-NFR-003, TRD-SEC-002 — closes
the gap recorded in PLAN.md §10 stage 7.1). The last active Administrator
cannot be removed or deactivated. Scope Item Administration gains an "Add a
Scope Item" form so the steward group can propose straight into the queue.

Gate re-run after the change: fresh database PASSED; 90 contract tests
(12 new: access administration and library proposals) and all 13 acceptance
tests green. One defect the acceptance suite caught during the rebuild: the
rewritten catalogue sent `l1_key`/`sub_cap_id`/`offering_id` where the API
takes `l1`/`l2`/`offering`, so the Capability and Offering rails returned the
whole catalogue — fixed and covered by AC-002/AC-003.

### Nightly insight job: cause and clearance (2026-08-26)

The `estimator-insight-nightly` job failed its 03:05 and 03:06 UTC runs with
`FATAL: Cloud SQL IAM service account authentication failed for user
"estimator-jobs@drive-indexer-493611.iam"` — the same missing
`cloudsql.instances.login` permission that stopped the API earlier, for the
jobs identity. The grant (`roles/cloudsql.instanceUser`, in the module as
`jobs_sql_login`) landed after those runs; nothing else was wrong. Verified on
the deployed project: both IAM database users exist on the instance, the jobs
identity holds `cloudsql.client` and `cloudsql.instanceUser`, and a manual
execution (`estimator-insight-nightly-hs246`) **completed successfully**. The
job's own code was never at fault — it ran clean against a seeded database
locally throughout. `catalogue-sync` (Mondays 06:00 UTC) and `dataset-snapshot`
(monthly, production-guarded) had simply never executed yet.

---

## Corrective Stage A — per-item accuracy and the second offering path (2026-08-26)

The product owner's QA found two defects. Both are fixed; `PLAN.md` §9 is the
plan of record and §9.3 records which of its proposed schema changes survived
contact with the database.

**Defect 1 — every item carried its whole Group's sub-capabilities.**
`mapping.scope_item_feature_link` already holds 637 rows that narrow an item
onto the subset of its Group's L4 features that names it, seeded from the
prototype's item-level evidence. `infra/scripts/approve_seeded_bridges.sh`
never approved them, so `v_scope_item_capability` fell back to the Group for
every item. No new table was needed — the earlier plan's S1, S2, S3, S5 and S6
are withdrawn. Approving them, on a fresh database:

| Metric | Group-inherited (section C) | Item-narrowed (section C2) |
|---|---|---|
| Items with a capability | 375 | 375 |
| Average sub-capabilities per item | 3.18 | **1.75** |
| Groups whose items carry differing sets | 0 | **29** of 69 |
| `SI-AGF-001` | 9 sub-capabilities | **exactly `P4C2.7.4` via `L3-SF-AGENTFORCE`** |

The direction of the read is the one the product owner specified: the item binds
to **L1 and L2**, the Platform's bridged **L3 is the justification**, and the
catalogue **L4 feature is the evidence** — the Scope Item Template sits at L4,
so the template name and the feature name together are what makes the binding
checkable. Nothing joins on a name; the two vocabularies never have to agree.

**Defect 2 — capabilities with no offering.** The catalogue declares an
offering's platforms in Tab 10 `L3_Platforms_Used` as well as its
sub-capabilities in Tab 12, and the loader read only Tab 12. New
`offref.offering_l3_link` (135 rows, 13 offerings, 58 L3s) carries the second
path, and `mapping.v_scope_item_offering` unions it as a **fallback**, not a
peer: the sub-capability matrix is the primary evidence and the platform
declaration speaks only for an item the matrix does not reach at all. Without
that guard the union produced 3,604 pairs against the register's 1,188. With it:
**375 items carry an offering, 329 through the matrix, 46 only through the
platform declaration, and none has a capability without an offering.** The 12
Change Management and Data Migration items remain outside, as they always were —
their platforms have no catalogue L3 at all, which is the accepted exception,
and stating it properly is S4, still open.

Two migrations, because PostgreSQL refuses to use an enum label in the
transaction that adds it: `0002_offering_basis_values.sql` adds
`CATALOGUE_L3` and `PLATFORM_DECLARED`; `0003_offering_platform_link.sql`
creates the table and replaces the view. No DDL in `handoff/database/schema.sql`
was edited.

**Bulk approval, kept but gated.** The product owner asked for the bulk approval
to remain with proper review and QA behind it. `approve_seeded_bridges.sh` now
approves the narrowing rows as well, and refuses to write anything unless three
review queries come back clean — R1 no narrowing row outside its own Group's
approved bridge, R2 no row off the current release, R3 no item narrowed to
nothing — then reports the same metrics `validation.sql` §C2 asserts, so the two
can be compared. The acceptance fixture does the same through the review API and
checks each row's `approvable` flag before deciding it.

**Also fixed:** `backend/pyproject.toml` now sets `pythonpath = ["."]`. Without
it pytest left the backend directory off `sys.path`, an older copy of `app`
installed in the environment won, and the whole of `/api/admin` answered 404 in
12 tests that were testing a build nobody had made.

**Gate:** `make db-gate` passes on a fresh database; 91 contract tests pass; all
13 acceptance tests pass.


---

## Corrective Stages B and C — the prototype's interface, and one admin layer (2026-08-26)

Built against the prototype's own markup, extracted from
`handoff/reference/prototype_estimator_standalone.html` rather than from memory
of it, and against `handoff/reference/prototype_ui_source.js` for the behaviour.
`PLAN.md` §9.5 is the control-by-control specification; §9.6 records what each
stage delivered.

### Stage B — interface parity

The build screen is the prototype's two bars again: a dark 44px bar carrying
**← My estimates**, and a white row beneath it with the estimate's own **name**
and **client** — editable, which they were not before — **Import SDW…**,
**View full estimate** once a calculation exists, and **Proceed to full
estimate →**. The **Validate / Export / New revision / Submit** toolbar is gone
from that bar; those are a revision's lifecycle and now sit on the full
estimate, where a revision is finished. Project settings is the prototype's
modal of option pills ending in **Calculate full estimate**, not a Settings
button in the bar — they are the deal's shape, not the application's
preferences, which is what made them confusing where they were.

**Add to library** is the prototype's form, control for control: name,
platform (which fixes the legal L3 set), group, description, assumptions,
estimating factor with its unit label, role, three rising level hours, scoping
guidance and questions, the **designation** — *Platform build · maps to
capabilities* or *Service activity · no binding* — the **capability binding**
picker with **Use group defaults**, the **derived offerings** computed as the
bindings are chosen, and *Also add it to this estimate*. One form serves both
the build screen and Scope Item Administration, so there is one set of rules.

The picker is stricter than the prototype's, in the direction the database
requires: where a Group already has a bridge, **that bridge is the legal set**,
because an item is never linked wider than its Group. A Group nobody has
bridged yet falls back to the Platform's approved L3s, and those choices become
the Group's proposed bridge when the item publishes. What the picker offers,
the proposal accepts — both resolve the legal set with the same rule, and a
contract test holds them to it.

Also: **Import SDW…** on Home (it opens a new estimate already asking for the
file), **Show more** on the catalogue so a rail longer than a page does not look
complete when it is not, and a way out of every screen — the navigation
complaint.

### Stage C — the admin layer

Seven governed screens, one entry point, one rule. `ADMIN_AREAS` in
`frontend/src/App.tsx` is the single source of truth: the **Administration**
link in the bar, the cards on `/admin` and the route guards all read it, so a
screen cannot be reachable without being listed there with its roles. The
governance menu is gone from the top bar; so is the standalone Settings screen,
whose content (who you are, what you hold) is named on the landing and on the
Administration index instead.

**The library is the admin layer's.** Adding a Scope Item to the Global Scope
Item Master — proposing one, or promoting a custom line into one — now requires
`GSIM_STEWARD` or `ADMIN`. It was open to any `ESTIMATOR`. This is enforced in
three places and tested in all three: the button is not rendered, the route is
refused, and `POST /api/candidates` and `POST /api/lines/{id}/promote` return
403. An Estimator still builds estimates and adds custom lines to their own —
nothing they do reaches the shared master.

### What the tests found

- **A service activity collected ten offerings.** The platform-declared offering
  path added in Stage A reaches an item through its Platform alone, so an item
  designated a service activity — which the sub-capability matrix never reaches,
  by construction — picked up every offering its Platform is delivered on.
  Both derived views now honour the designation.
- **The first `legal-set` query took minutes, not milliseconds**, and held its
  transaction while every other request queued behind the identity upsert. It
  aggregated all 12,201 catalogue features and re-evaluated a correlated
  subquery per group. Reading the catalogue's 5,358 L2-to-L3 pairs instead, with
  one witness feature fetched laterally, answers in 13–38 ms. A contract test
  now holds it to the one-second interface budget (TRD-PRF-001), and the form
  waits for typing to settle rather than asking per keystroke.
- **The catalogue's page size was invisible in the acceptance suite.** An item
  beyond the first page simply could not be found; the suite now pages until it
  is, and the control never asks for more than the API will serve.

### Schema

`db/migrations/0004_candidate_designation_and_bindings.sql` — the candidate's
`designation` column, `govern.candidate_l4_binding`, a replaced
`govern.publish_candidate()`, and the two view changes. Registered in `PLAN.md`
§9.3 as S9 and S10; S4 turned out to need no DDL at all. No DDL in
`handoff/database/schema.sql` was edited.

**Gate:** `make db-gate` passes on a fresh database; 106 contract tests pass;
all 16 acceptance tests pass, including the three new ones — AC-012 (the admin
layer is closed), AC-013 (one entry point holds all seven screens), AC-014 (a
Scope Item added to the library carries its designation and its own binding).


---

## Product-owner changes before Stage D (2026-08-27)

**The admin layer is the Administrator's.** One role gates all of it —
`backend/app/identity.py`, `GOVERNED = ("ADMIN",)` — and every governed
endpoint and every governed route reads that one constant. Previously a GSIM
Steward opened Scope Item Administration and Data Quality, a Capability Mapping
Reviewer opened the mapping queue, an Auditor opened Audit. None of them do now.
The other seven role codes remain in `auth.app_role` and are still granted and
recorded; they are the vocabulary for delegating parts of the layer in version 2
and open nothing on their own. Tested from both sides: the specialist role alone
is refused at the API and at the route, and the Administrator passes.

**A navigation bar, and breadcrumbs.** One bar on every screen carrying every
destination the account can reach, with the current one marked
(`aria-current="page"`); an account menu holding the address, a plain sentence
about what the account may do, and Sign out; breadcrumbs under it naming the
screen with every step back a link. The seven bespoke back-links are gone.

**Save, Export and Import on the estimate.** The estimate bar now carries all
four actions — Save, Import SDW…, Export to Excel, Proceed to full estimate.
Save flushes the name and client fields that have not been left yet, stamps the
time and confirms; Export writes the lines as they stand and is recorded in
Audit; Import was already there and is now beside them rather than tucked in.

**The deployed image can no longer be stale.** The repository carries a
`VERSION`, and `infra/scripts/release.sh <project> [environment]` builds the
working tree, pushes it as `v<VERSION>-<short commit>` (`-dirty` when the tree
is not clean), applies Terraform with that exact reference, and then prints the
image the service is actually running so a failed apply cannot pass unnoticed.
Nothing is typed at deploy time. The Dockerfile has always compiled
`frontend/dist` into the image, so the landing page is in every image built this
way — the deployment that lacked it was running an older tag.

**Gate:** `make db-gate` passes on a fresh database; 107 contract tests pass; all
18 acceptance tests pass, including AC-015 (the navigation bar reaches every
destination the account holds) and AC-016 (an estimate can be saved and exported
from the scope it is built on), with AC-012 extended to prove a specialist role
alone opens nothing.


---

## Stage D — reviewing the seeded linkage, a Group at a time (2026-08-27)

Stage A approved 889 linkage rows in one act, and Stage A's own script stamped
`reviewed_by` on every one of them. That is how the rails got populated at all,
and it is the right trade — but it means the database cannot answer the question
Stage D is accepted on, because `reviewed_by` says "reviewed" the moment the bulk
pass runs. Stage D separates the two: **approving a row is not looking at it.**

**`mapping.group_review`** (migration 0005, register entry S11) is the record of
the looking — one row per Group per catalogue release, written only when a person
opens that Group and gives a verdict. `dq.v_groups_awaiting_review` is the
worklist. Keyed per release, so a Group returns to the queue when the catalogue
moves under it.

**Capability Mapping Review now opens on a By Group worklist.** Each Group shows
its items, its approved L4 rows, how many sub-capabilities those imply, how many
of its items are narrowed onto a subset, and its Platform's bridge status —
enough to see at a glance which Groups are worth opening. Opening one shows the
three things a reviewer has to weigh, in the order the model reads:

- the **justification** — the Platform's bridged catalogue L3s;
- the **evidence** — the Group's L4 rows, each carrying the catalogue's own
  feature name, its customization level and a link to the catalogue reference,
  the L2 and L1 it implies, the L3 that justifies it, and how many of the
  Group's items are narrowed onto it;
- **the items**, each with the sub-capabilities it actually ends up carrying and
  whether that came from its own narrowing or from inheriting the whole Group.

Then: *Confirm this Group*, or *Record a correction* — which is refused without a
note, because a correction nobody explained is not reviewable by the next person.
Progress is on the screen as a bar and a sentence: "N of M Groups reviewed for
this catalogue release", ending in "every Group has been looked at" when it is
true. `approve_seeded_bridges.sh` now closes its own report with the same number,
so the bulk pass says out loud how much looking it did not do.

**The test that states the rule:** with all 191 Group bridge rows APPROVED, all
72 Groups still read as awaiting review. AC-017 does the same through the
interface, and also proves a refused correction leaves the panel open with what
was typed in it — a small bug found while writing it, where any decision closed
the panel whether or not it had worked.

**Gate:** `make db-gate` passes on a fresh database; 116 contract tests pass; all
19 acceptance tests pass.


---

## Stage E — the pattern-change queue, budgets that are measured, promotion by digest (2026-08-27)

### The pattern-change queue

`app.jobs.insight_stats` has detected pattern changes since Phase 2 and written
them to `insight.pattern_change` with their evidence — master hours that moved
under estimates already built on them, tier shares drifting between the 90-day
and 365-day windows, quantity distributions shifting, override trends,
co-occurrence moving. **Nothing read that table**, so the half of TRD-INT-023
that says "reviewed or dismissed by the GSIM Steward" had no way to happen.

`/admin/patterns` is that half: each record with the item it is about, its master
hours, the job's own figures rendered as labelled facts rather than raw JSON, and
a sentence saying what the detection means in the reviewer's language — a queue
nobody understands is a queue nobody uses. Reviewing says "seen, and acted on if
it needed it"; dismissing says "noise". Either way the record and its evidence
stay. A decision is made once. A contract test asserts that every `change_type`
the schema admits has a meaning, read out of the CHECK constraint, so adding a
detection without explaining it fails the build.

### Performance budgets, measured the way production runs

The first attempt measured through the contract tests' fixture — one long-lived
transaction with the whole linkage approved inside it and no statistics. The
numbers were nonsense: `limit=500` swung between 0.25s and 18s there while the
same call is a steady 0.14s against a committed database. That harness was
measuring the fixture. `db/measure_budgets.py` now commits the approval,
analyses, and measures through the application's own connection pool, one
connection per request; `make perf` runs it and CI runs it on the database the
gate just built, printing every figure so "slower but still passing" is visible.

It found two real things:

- **The Offering rail took 1.67s against a one-second budget.** `_select_items`
  evaluated the three derived views over all 387 items to render a page of 40.
  The page is now chosen first and the views restricted to it: **1.67s → 0.36s**,
  and the whole catalogue at the API's 500-item ceiling went 5.1s → 0.14s.
- **The catalogue took 18 seconds right after a bulk approval** — the planner
  choosing plans for tables it believed were empty, because ~900 rows had just
  been written and nothing had analysed them. `approve_seeded_bridges.sh` now
  ends with `ANALYZE` on the four tables it wrote, which is the ordinary end of a
  bulk load, and the acceptance fixture does the same. This was also the cause of
  an intermittent "…" in AC-002 that had looked like a test flake.

All 17 measured interactions are inside budget; the slowest is the Offering rail
at 0.38s.

### Staging and Production

Both stacks already existed and differ from development only where document 01
§13.3 says they should. What was missing was a way to move a tested image up
without rebuilding it: `release.sh <project> staging --promote-from development`
reads what the source environment is running, resolves the tag to its **digest**
— a tag can be moved, a digest cannot — and applies that. Each stack exports
`deployed_image` for it to read.

**Gate:** `make db-gate` passes on a fresh database; 125 contract tests pass; all
20 acceptance tests pass; 17 of 17 interactions inside their budget.


---

## Scope Item Maintenance — mapping an item by hand, and removing one (2026-08-27)

Two things the admin layer could not do. An item already in the master could be
mapped only by proposing one `l4_key` at a time in the review queue and approving
it in a second step — an Administrator does not know `l4_key`s — and an item that
should not be in the master could not be removed at all.

### Removal: two of them, because they are different acts

`gsim.scope_item.lifecycle_status` has carried `PUBLISHED` and `RETIRED` since the
schema of record, and every view, filter and rail already reads only `PUBLISHED`.
So **retirement** needed no DDL: it takes the item out of the catalogue, the rails
and the estimate picker at once, keeps the row, and is reversible. Every estimate
line, import match and publication event pointing at it still resolves — and the
line was reading its own frozen snapshot anyway.

**Permanent deletion** is the other act, for an item that should never have been
in the master. It takes the row and its mapping rows in one transaction, and it is
**refused while anything still points at the item** — an estimate line, an entry in
the append-only estimate journal, an import match, a publication event, a figure a
job computed, a pattern change. Those are records of things that happened;
cascading through them, or nulling the reference, would be rewriting history to
make a delete convenient. The refusal names each blocker with its count and says
what to do instead. The confirmation is typing the identifier back, because a
permanent deletion is not undone by a second click.

What went and why is `govern.scope_item_deletion` (migration `0006`): the thirteen
source fields as they stood, the linkage removed with them, the reason, and the
account. `roles.sql` revokes `UPDATE` and `DELETE` on it from `estimator_app` —
the blanket `govern` grant would otherwise hand the application the power to
rewrite the record of what it deleted — and `verify_grants.sql` proves it on every
build (probes G8, G9).

### Mapping: the Group's bridge is the set, and the database says so

`PUT /api/admin/scope-items/{si_id}/mapping` takes the sub-capabilities the item
delivers and writes them as `mapping.scope_item_feature_link` rows — the same
narrowing rows Stage A approved in bulk — APPROVED in one transaction with the
reason on every row. It **replaces** rather than merges: the rows are the whole
statement of what the item is. An empty list clears them and the item inherits its
Group again, which is a different statement from "no capability" and so is not a
delete.

Nothing new enforces the boundary. `trg_check_item_feature` already refuses a row
outside the item's Group and refuses an approved item row over an unapproved Group
row; the API pre-checks both so the reviewer gets `BINDING_OUTSIDE_LEGAL_SET` or
`GROUP_BRIDGE_NOT_APPROVED` with the offending sub-capabilities named, rather than
a constraint message.

Reaching a capability the Group does not have is therefore a **Group** decision,
and it is presented as one: widening adds the catalogue features of that
sub-capability that sit on an L3 already approved-bridged to the Platform, and the
response says how many of the Group's other items inherit them. A sub-capability
the Platform does not carry is refused (`NOT_ON_A_BRIDGED_PLATFORM_L3`) — approving
a Platform bridge stays Capability Mapping Review's decision.

Offerings are not set on this screen because they are not set anywhere: they are
derived from the item's sub-capabilities through the catalogue's own matrix. The
screen shows them changing as the mapping changes, which is the point.

`SERVICE_ACTIVITY` and `NO_CAPABILITY_LINK` are the two things an item can be
instead of a binding. `NO_CAPABILITY_LINK` is refused on an item that still
resolves — and the check reads what the item would resolve to **with no
classification in the way**, because a `SERVICE_ACTIVITY` row excludes the item
from the effective view and reading that view would report "nothing" for exactly
the item whose classification is being changed.

### Access

Nine areas now, all `roles: ["ADMIN"]`, all behind `identity.GOVERNED`. The
acceptance suite's closure test walks every one of the nine routes as an Estimator
and requires `admin-denied` on each, and calls the API directly to prove the
interface is not the only thing stopping them.

**Gate:** `make db-gate` passes on a fresh database (including migration `0006` and
grant probes G8/G9); 169 contract tests pass; all 22 acceptance tests pass; 22 of
22 measured interactions inside their budget — the new screen's heaviest read is
0.10s against a 1.0s budget.

---

## Eight defects from first real use (2026-08-27, v1.3.2)

Reported by the product owner against the deployed Development environment.
Four of them needed a decision rather than a fix, and were put to them before
anything was written; their answers are recorded with each item.

### 1. A colleague who signed in could not create an estimate

`estimates.WRITERS` demanded `ESTIMATOR`, `GSIM_STEWARD` or `ADMIN`. Roles are
granted by an Administrator, so an account signing in for the first time held
**none** — and could not create an estimate, while an Administrator could. That
is backwards: the admin console is the exception, not the entitlement.

Building estimates is now what signing in buys. The Identity-Aware Proxy has
already established a @zennify.com account by the time a request arrives, and
nothing further is asked of it: every estimate, line, calculation, import and
export endpoint is gated on authentication alone. `ADMIN` is the one role that
adds anything, and what it adds is the console. Two kinds of account, as asked.

An estimate is still its owner's — an Administrator can see across them, nobody
else can — and the admin console is still closed to every account without ADMIN,
asserted endpoint by endpoint.

### 2. "Administration" → "Admin Console"

Relabelled in the bar, the account menu, the entry page and every breadcrumb.

### 3. No way back

Breadcrumbs named the parents but nothing undid the last move. `BackLink` is a
history-aware control at the head of every breadcrumb bar; the workspace and the
results screen carry the same control in their own bars, all under one testid.

### 4. The Platform bridge read "PROTOTYPE" as its origin

Not a leftover: `mapping.mapping_origin` records where a row came from, and
`PROTOTYPE` genuinely means "seeded from the evidence gathered during
discovery" — which is why those rows are PROPOSED and in front of a reviewer.
Printing the enum label raw made the deployed application look like it was still
wired to a prototype. The screen now says what the value means; the database
keeps what it recorded, because provenance that can be edited is not provenance.

### 5. Estimate lines auto-saved

Every tier click, quantity change and assumption blur wrote to the database
immediately. The panel is now a **working set**: adding from the catalogue,
editing a line, adding a custom line and removing a line all change what is in
front of you and nothing else, and Save commits the set in one transaction per
line. Unsaved work is counted in the bar, marked on the row, and Discard puts it
back. *Product owner's decision: a refresh discards the draft silently — no
prompt, no restore.*

The two places that read committed state say so rather than working around it:
Export stays shut while anything is unsaved, and Proceed reads "Save & proceed"
and commits first.

Two things the working set exposed, found in QA rather than reported:

- A draft is a whole line, so an adjustment made on it *before* it is ever saved
  is part of what Save commits. The create endpoints take the line but not its
  adjustment, so Save now follows the create with the adjustment on the line it
  returned. Without this the reason and the hours were silently dropped.
- The catalogue's Add button remembered its own clicks in local state and stayed
  "Added" for good. With Discard that became a lie: the line was gone and the
  button still refused. It now reads the panel as it stands — saved lines and
  unsaved additions, minus anything staged for removal — so Discard puts it back
  along with everything else.

### 6. A Scope Definition Worksheet could not be imported usefully

Three faults in one flow. The preview sat in a modal that could not scroll; the
worksheet's own hours were refused unless a reason was retyped row by row; and
the result was not treated as ordinary estimate lines.

*Product owner's decision: import straight into editable estimate lines.* The
modal is gone — with it the scrolling problem — and `POST /revisions/{id}/imports`
now parses and commits in one step. A worksheet is the agreed output of
requirements and scoping: it is the scope, not a proposal about it.

Where its hours differ from the library's, the line arrives with the adjustment
already made and **the worksheet itself as the reason** — file name and row
number. The rule that an adjustment carries a reason is untouched; the
application simply writes the one the file already gives instead of stopping to
ask a person to retype it. Afterwards the line is ordinary: hours, tier and
quantity all editable.

### 7. Adjusting hours "assumed there were expected reasons"

The reason field appeared only after a number was typed, and the rejection
arrived from the server after pressing Apply — so the edit read as refused
rather than incomplete.

*Product owner's decision: keep the rule, remove the friction.* No schema change.
The reason sits beside the number, Apply is disabled with a hint until it is
filled, and the edit is never rejected mid-typing. `line_override_needs_reason`
still stands in the schema of record, and the override-trend detection still has
something to read.

### 8. Quantity would not take a decimal

`estimate_line.quantity` has been `numeric(10,2)` since the schema of record and
the API took a `Decimal` all along. Three places above it insisted on whole
numbers, and all three are fixed: the line's own quantity input and the custom
line form (`min={1}`, no `step`), the catalogue's QTY box beside Add, and — found
in QA, not reported — the worksheet parser, which clamped with
`max(1.0, quantity)` and so turned a scoped 0.5 into 1 before anything else saw
it. A blank quantity still means one; a stated fraction is now kept.

Half a day of configuration and 2.5 integrations go in as themselves, wherever
they are typed or imported.

### Removed: the sign-off step

Submit / Approve / Reject were gated on `ESTIMATE_APPROVER`, a role no account
was ever granted, so the buttons did nothing. *Product owner's decision: remove
it* — a sign-off nobody performs is worse than none, because the interface
implies one happened. The three endpoints and the button are gone;
`estimate_revision` keeps SUBMITTED/APPROVED/REJECTED in its CHECK (the schema of
record does not change for this) and version 1 simply never writes them.

### Second round, same sitting

Four more, on the same reading of the deployed application.

**The home screen still refused a colleague.** The role gate came out of the API
but a copy of it was left in the interface: `MyEstimates` computed `canWrite`
from the same three roles and, without one, showed "estimates are read-only"
instead of the New estimate form. Fixed at the source of the reading — signing
in is what the home screen asks for now, and nothing else.

**My estimates shows five, and offers the rest.** The list is what you came back
for, not what you scroll past. Five most recent, a count that says so, and "Show
all N estimates" which expands the list in place, scrolling rather than pushing
the page furniture off the bottom of the screen.

**An estimate saved by accident is deleted.** `DELETE /api/estimates/{id}`,
asked once in place on the row. It is the owner's act (an Administrator may do it
on their behalf) and it is permanent, so it is refused when something outside the
estimate would be left pointing at nothing: a Scope Item proposed for the shared
library from one of its lines, or a recorded commercial outcome. Archive stays as
the reversible answer, and the refusal says so.

Two things deliberately survive a deletion. `insight.estimate_event` carries no
foreign key to the estimate — the collective store is decoupled by design — so
the journal keeps its rows and the pattern layer keeps its history.
`audit.audit_event` records the deletion itself with the name, the owner and the
counts, because the insight vocabulary has no event type for it and a permanent
removal that left no trace would not be reviewable by the next person. **No grant
was widened to make this work**: the application role has never held DELETE on
the insight tables and still does not, which is exactly why a recorded outcome
blocks rather than cascades.

**Signing out returns you to the front door.** The link cleared the proxy's
cookie but not this application's own "you have walked through the door" mark,
which lives in `sessionStorage` — so coming back dropped you into a shell you
were no longer signed in to. Sign-out now closes that door first, and takes the
development identity stub with it so it means the same thing locally.

Also corrected here: the landing still told an account with no roles it could
"browse the catalogue; an Administrator grants the rest". It now says what is
true — signing in is all you need to build estimates.

`docs/openapi.json` was regenerated. It had drifted to 59 paths against a
73-path API well before this change; it now matches, and no longer advertises
the submit/approve/reject and import confirm/reject endpoints that are gone.

### QA sweep — what the two rounds left behind

A deliberate hunt for copies of each fix that were missed, rather than a re-run
of the same tests. Five things were found and fixed; the sweep itself is
recorded so the next one starts from what was already checked.

- **The estimate's name and client still wrote themselves on blur.** The lines
  became a working set; the two fields above them did not, so tabbing out of the
  name wrote to the database while the bar said "3 unsaved changes". They are in
  the set now — counted, saved by Save, put back by Discard — and the acceptance
  test asserts the count reaches two before anything is written.
- **The account menu still told a role-less account "No role assigned yet. An
  Administrator grants roles."** — the same false statement as the reported
  defect, in the last place it survived.
- **The Add-to-library hours took `step="0.5"`**, so a browser refused 8.25 on a
  `numeric(8,2)` column. The same class of defect as the quantity one.
- **`imports.py`'s module docstring** still described the preview the change
  removed ("Nothing is written to the revision until the user confirms").
- **`RUNBOOK.md` §6** still read as though a role were needed to use the
  application. It now states the entitlement model in one line.

Checked and found clean: no estimate endpoint still requires a role; no numeric
input still refuses a decimal; no screen renders a mapping origin raw; every
screen except the home screen (which is the root) carries a back control; no
remnant of the SDW preview modal in code, tests or styles; `schema.sql` and
`0001_schema.sql` are still byte-identical to each other and unchanged against
`main`; no OAuth client id or secret anywhere in the tree; `docs/openapi.json`
matches the running application exactly.

### The Platform bridge question, answered with the data

The product owner pushed back on defect 4: if the row says PROTOTYPE, did the
mapping take the prototype's answer instead of the database's? Checked rather
than argued.

**The content did come from the prototype's crosswalk.** `load_backend.py`
inserts the 61 Platform rows straight from `DATA.xwalk`, and the row says so:
`rationale = 'Prototype DATA.xwalk'`.

**There is no other join to run, which is why there is no migration.** Nothing in
the supplied reference data relates a GSIM Platform to a catalogue L3. Document
01 §142 specifies this seed in those words — "61 proposed rows for 8 platforms,
taken from the prototype's crosswalk and verified against real L3 identifiers" —
and §146 gives the reason: the two are different vocabularies, and only 5 of the
72 Groups have an exact name match among their platform's features. If a join
existed, `mapping.platform_l3_link` would not need to be a table.

**What the database does guarantee**, measured on a fresh seed:

| | |
|---|---|
| Platform rows whose L3 is a real catalogue L3 (enforced by FK) | 61 of 61 |
| `platform_l3_link` after seeding | 61 PROPOSED, 0 approved |
| `group_l4_link` / `scope_item_feature_link` | 191 / 637, all PROPOSED |
| `v_scope_item_capability` — what every filter reads | **0 rows** |

Nothing prototype-derived reaches a filter, a trace or an estimate line until a
person approves it. That is the whole point of the bridge being a table.

**Where the last fix fell short.** Relabelling the enum was right, but the word
had been doing work: it was the only thing on screen suggesting these rows were
unreviewed, so reading it as "this came from the prototype" was correct. What the
screen never answered was the question actually being asked — *has anyone
approved this?* The Platform tab now carries a **Reviewed** column (the approver
and the date, or "not yet reviewed") and a line above the table reading "N of 61
reviewed and approved. An unapproved row feeds no filter and no estimate — the
database refuses it." AC-004 asserts both at the point in the run where nothing
is approved yet.

The open item this exposes is operational, not structural: if Development still
holds 61 PROPOSED rows, its Capability and Offering rails are empty by design.
`infra/scripts/approve_seeded_bridges.sh` is the bulk pass, and it says plainly
that approving is not reviewing — the By Group screen is where a person reads
one Group at a time.

**Gate:** `make db-gate` passes end to end on a fresh database (validation.sql
clean, all seven grant probes fired); **177 contract tests pass**; **all 23
acceptance tests pass**; all 22 measured interaction budgets are inside
TRD-PRF-001. Version bumped to 1.3.2, so the release tag names this build.

---

## Delivery and service activities (2026-08-27, v1.4.0)

The product owner asked, before approving any schema change, for an accuracy
audit across all 387 Scope Items: is every GSIM entry tied to a capability and a
sub-capability, since those are what a person filters on while building an
estimate, and since the reason for tying the GSIM to the catalogue at all is
traceability and a correct mapping to the Productised Offerings.

The audit (PLAN.md §10.6) found coverage at 375 of 387 and the structural checks
clean — and one real defect underneath it.

### The defect was one string

Migration `0004` had already built the suppression a service activity needs:
`v_scope_item_feature` and `v_scope_item_offering` both drop an item whose
CAPABILITY classification is an APPROVED `SERVICE_ACTIVITY`. The seed, written
before that vocabulary existed, files the prototype's `svc=1` evidence under
`NO_CAPABILITY_LINK` — a code the suppression does not read. So it never fired.

Fifteen delivery activities inherited their Group's whole bridge. Seven carried
**nine sub-capabilities across five or six L1 capabilities**: Deployment,
Discovery & Ideation Workshops, Executive Readout, Readiness & Prerequisites,
Solution Design, API Consulting, Manual Imports – Training. Between the fifteen
they produced **86 Productised Offering rows, 8.2 each**. Filter the catalogue by
a sub-capability and "Executive Readout" came back beside the capabilities it was
written to deliver.

### What the product owner decided

> *"For every component that has no capability link, classify it as a Delivery /
> Service activity because that is what they are and they are not a must to be
> mapped to capabilities and offerings. So when being filtered in the
> capabilities section it should indicate delivery / service."*

Better than what was proposed. Suppressing an item makes it vanish, and a
vanished item reads as an unfinished mapping. Naming it says what it is.

### What was built

- `seed/load_backend.py` writes `SERVICE_ACTIVITY`. Same selection (`svc == 1`),
  same rationale text; only the code moves to the vocabulary that now exists.
- **Migration `0007`** corrects a database that was already seeded — an
  idempotent UPDATE matched on the rationale — and adds
  `mapping.v_delivery_service_item` and `mapping.filter_delivery_service()`.
  **No DDL in `handoff/database/schema.sql` changes.**
- A fourth rail: `GET /api/scope-items?delivery_service=true`, a
  `delivery_service` block on `GET /api/capabilities/l1`, and a
  `DELIVERY_SERVICE` linkage badge. The Capability rail carries **Delivery &
  Service Activities** above the L1 capabilities with its count and how many
  await review; the card reads "DELIVERY / SERVICE".

### The number that matters

| | |
|---|---|
| Tied to a capability and a sub-capability | **360** |
| Named as delivery / service work | **27** |
| **Total published Scope Items** | **387** |

Nothing is unexplained. Offering rows fell from 1,518 to 1,432 — exactly the 86
the audit predicted — and the average sub-capabilities per narrowed item from
1.75 to 1.60, because the mean is no longer inflated by items that were never
capabilities.

### Files of record that moved with it

`handoff/database/validation.sql` is order-of-authority #1 and asserted
`count(classification='NO_CAPABILITY_LINK') = 27`. That assertion encoded the
same defect; one line now reads `SERVICE_ACTIVITY`, and nothing else in the file
changed. `db/check_validation.py`'s convergence metrics moved with it
(375 → 360, 1518 → 1432, 1.75 → 1.60, 329 → 315, 46 → 45), each documented in
place beside the reason.

### The seeded linkage is approved (product owner, 2026-08-27)

Priority 2 of PLAN.md §10.7 — approve the 637 item-level narrowing rows —
**approved**. It is a steward action rather than a code change, run against the
environment's database by `infra/scripts/approve_seeded_bridges.sh`, which
approves all four layers in the order the triggers require and refuses to write
anything if its three review queries find a defect.

Rehearsed against a fresh v1.4.0 database with the exact payload the script
sends to the gate job, before it is run anywhere real:

| | |
|---|---|
| R1 narrowing rows outside their Group bridge | 0 |
| R2 narrowing rows off the current release | 0 |
| R3 items narrowed to nothing | 0 |
| Platform bridges / Group bridges / narrowing rows / classifications approved | 61 / 191 / 637 / 27 |
| Items with a capability | **360** |
| Average sub-capabilities per item | **1.60** |
| Items with an offering | **360** |
| Items with a capability but no offering | **0** |
| Delivery / service activities | **27** |
| **Accounted for** | **360 + 27 = 387 of 387** |
| Unexplained gaps (`dq.v_items_without_capability`) | **0** |

`SI-AGF-011` — "Executive Readout" — carries zero capabilities and zero
offerings afterwards, where before it carried nine and ten.

The script says the honest thing about itself and it stays true: it stamps
`reviewed_by` on 916 rows without a person reading one of them, and it reports
**72 Groups still awaiting review**. Approving is not reviewing. The By Group
screen is where that work is done, one Group at a time, and it is unaffected by
this pass.

**Gate:** `make db-gate` passes end to end on a fresh database; **183 contract
tests pass**; **all 24 acceptance tests pass**; 22 of 22 interaction budgets
inside TRD-PRF-001.

---

## The front door (2026-08-27, v1.4.1)

Reported against Development: signing out did not land on the landing page, and
the landing should show *Sign in with Google* first, with Google's account
chooser as the next step — "currently that sequence is breaking".

### One cause, both symptoms

The Identity-Aware Proxy authenticates before a single request reaches this
application, so `/api/me` succeeds on the very first load and `me` is always
set. Two consequences followed, and neither was visible from the code alone:

1. **The "Sign in with Google" card was unreachable in production.** It rendered
   only when `authError || !me`, which behind the proxy never happens. What you
   always saw was the other card — "Signed in — Continue to the Estimator".
2. **Sign-out could not work.** `CLEAR_LOGIN_COOKIE` drops the proxy's cookie,
   but the Google session in the browser is untouched, so the redirect back to
   `/` re-authenticated silently. You did return to the landing; it simply had
   the proxy's answer already filled in, so it read as "sign-out does nothing".

### What it is now

The landing **is** the signed-out page and carries one action. Being signed in
means being in — the "Continue to the Estimator" step is gone entirely, which
also removes a click nobody asked for.

- `signOut()` writes a mark into this tab's `sessionStorage` **before** the
  redirect, where the proxy cannot overwrite it. It survives the round trip, and
  while it stands the application shows the front door whatever the proxy says.
  That is what makes sign-out land somewhere.
- The one button hands you to Google's account chooser
  (`accounts.google.com/AccountChooser`) with a `continue` back here, so you pick
  the Zennify address yourself. Choosing it clears the mark.
- On localhost there is no proxy and no Google, so the same button asks the
  application again and the development identity stub still works — the e2e
  suite drives the same page.

### What is verified, and what is not

Verified locally and by the acceptance suite: the landing shows *Sign in with
Google*, sign-out returns to it, and no screen is reachable behind it.

**Not verifiable here:** the hop to Google's account chooser and back through the
proxy. There is no Identity-Aware Proxy in front of a local build and no Google
in the loop, so that step can only be confirmed in a deployed environment. It is
called out rather than assumed.

---

## Removing a line, and adding an Administrator (2026-08-27, v1.5.0)

### An × on the line, where the line is

Removing a Scope Item cost three moves: expand the row, find Remove at the
bottom of the body, click it. The row head is a button that opens the row, and a
button cannot be nested inside a button — which is why the remove had been put
inside the body in the first place.

The head and the × are now siblings in one flex row: the head still opens the
row, and the × removes the line where it sits, closed or open. It is a draft
action like every other one in the panel — it stages, the bar counts it, Save
commits it and Discard puts the line back — so it needs no confirmation. The
expanded body keeps its labelled **Remove** for anyone who looks for it there;
the two are the same act, and the acceptance test drives the × on a row nobody
expanded.

### Adding Administrators — already built, now proven in the browser

Asked for, and already there: **Admin Console → Access administration** lets an
Administrator register an account **by e-mail before it has ever signed in**,
grant it any role including `ADMIN` from the database's own role vocabulary, take
a role back, and deactivate the account. `auth.app_user` is normally written on
first sign-in, so registering first is what makes the roles ready before the
person arrives.

Nothing was built for it. What was missing was proof at the level the request was
made — in the interface — so **AC-023** now registers `second.admin@zennify.com`,
grants it ADMIN, and takes it back. The database-level guard that refuses to
remove the *last* active Administrator stays where it belongs, in
`test_the_last_administrator_cannot_be_removed`; AC-023 says so rather than
implying it demonstrates it.

Also corrected: the Access screen described a role-less account as
"none — read-only", which stopped being true in v1.3.2. It now reads
"none — builds estimates, no Admin Console".

**Gate:** **25 acceptance tests pass** on a fresh database. No backend, database,
seed or infrastructure file changes in this release.

---

## The front door, corrected (2026-08-27, v1.5.1)

v1.4.1 was built on a premise that is wrong, and the deployed result proved it:
signing out landed on Google's sign-in screen rather than this application's
landing page, and the landing page's "Sign in with Google" button answered **400**.

### What was actually wrong

**The button.** It pointed at `accounts.google.com/AccountChooser?continue=…`.
That endpoint was chosen without being tested — BUILD_LOG said at the time that
the hop could not be verified locally — and Google answers 400 for it. A guess,
shipped, and it broke in front of the product owner.

**The design.** The Identity-Aware Proxy is not a library this application calls;
it is a gate in front of the whole origin. Google's documentation on
`CLEAR_LOGIN_COOKIE` is explicit: it clears the proxy's cookies and *navigates
the browser to the application URL*. The proxy then meets that request without a
cookie and hands the browser to Google. Two consequences that v1.4.1 assumed
away:

- **This application cannot render a signed-out page.** With no proxy session,
  our HTML is never served. The `sessionStorage` mark added in v1.4.1 was
  therefore either unreachable, or reached only *after* Google had already
  signed the person back in — an extra sign-in page shown to someone who had
  just signed in.
- **There is no sign-in button this application can own.** Landing on Google's
  screen **is** the sign-out, and it is the honest one: the next person at that
  browser has to authenticate.

### What it is now

Sign-out is the proxy's mechanism and nothing more. The mark, the
sign-out-aware landing and the guessed Google endpoint are gone. The sign-in
button — reachable behind the proxy only when identity is missing or refused,
and locally where there is no proxy — asks the application again instead of
guessing at Google.

The request that started this ("the landing page should only have Sign in with
Google, then Google account selection") cannot be met while the whole origin sits
behind IAP: IAP owns that step and runs it before this application exists.
Meeting it needs an unauthenticated page served outside IAP for sign-out to land
on. That is infrastructure work and a real design decision, so it is **proposed,
not built** — see PLAN.md §11.

### What is asserted, and what is not

AC-021 now asserts the sign-out control invokes `?gcp-iap-mode=CLEAR_LOGIN_COOKIE`
and nothing else. It does not assert the round trip through Google, because
there is no proxy in front of a local build and no Google in the loop — the same
limit as before, but this time the test claims only what it can see.

**Gate:** 25 acceptance tests pass on a fresh database. No backend, database,
seed or infrastructure file changes.

---

## The front door, built (2026-08-27, v1.6.0)

The product owner asked for the whole sequence: *"when someone clicks the url,
they land on the welcoming page … then they get to sign in with Google and only
zennify emails are allowed which then authenticates, then they log in. In case a
user signs out, they land on the same welcoming page and they cannot click back
arrow and get into the application."*

v1.5.1 recorded that this could not be met while the whole origin sat behind IAP,
and proposed the infrastructure change. This release makes it.

### The one fact that changes everything

IAP is attached **per backend service**, and the load balancer picks a backend
service **by path**. So a page can be served before sign-in if — and only if — it
has a path of its own on a backend the proxy is not on. Nothing in v1.4.1 or
v1.5.0 changed that, which is why neither could have worked whatever the code
said.

### The split

| Path | Backend | IAP | Serves |
|---|---|---|---|
| `/`, `/welcome` | `estimator-public` | **off** | the welcome page |
| `/brand/*` | `estimator-public` | **off** | wordmarks, illustrations, DM Sans |
| everything else (**default**) | `estimator-backend` | **on** | `/app`, `/assets`, `/api`, anything added later |

`default_service` on both the URL map and the path matcher is the protected
backend: a path is protected unless it is named public, so forgetting to list
something fails closed.

### What was built

- **`frontend/public/welcome.html`** — the front door, as a plain document. No
  script bundle and no stylesheet link, because `/assets` stays protected and a
  page served before sign-in cannot fetch from it: CSS inline, Google mark inline
  SVG, and the only external files are `/brand/*`. Same pitch, same palette, same
  type as the panel it replaces.
- **The application moved to `/app`** — `BrowserRouter basename="/app"`, so every
  `<Link to="/">` and `navigate("/catalogue")` in the application is untouched
  and resolves under it. `backend/app/main.py` serves the shell at `/app` and
  `/app/*`, the welcome page at `/` and `/welcome`, and — deliberately — the
  welcome page for an unknown path too: an address this service does not have
  must not imply an authenticated one.
- **Sign-in is a link to `/app`.** Following it meets the proxy without a cookie
  and the **proxy** hands the browser to Google. No Google endpoint is named
  anywhere in this repository. That is the direct correction of v1.5.0's 400.
- **Sign-out is `/_gcp_iap/clear_login_cookie`** — Google's documented path for
  clearing every cookie the proxy issued, after which the proxy navigates to the
  application's own URL. What changed is where that URL leads: the root is now a
  page the proxy does not guard.
- **The Back arrow, twice over.** The shell is served
  `Cache-Control: no-store, no-cache, must-revalidate`, keeping it out of the
  back/forward cache; and `main.tsx` reloads on `pageshow` when `event.persisted`
  for anything that restores it anyway. A reload is a network request; a network
  request meets the proxy; the proxy without its cookie goes to Google.
- **`infra/modules/estimator/main.tf`** — `estimator-public-neg`,
  `estimator-public` (no `iap` block), the path matcher above, and
  `roles/run.invoker` for `allUsers`.

### The cost, stated plainly

A backend service without IAP presents no caller identity to Cloud Run, so the
service must accept an anonymous invocation — hence `allUsers`. What that does
**not** open, in order of how much each one carries:

1. **The API does not depend on the load balancer at all.** Every `/api` route
   depends on `identity.current_user`, which requires `x-goog-iap-jwt-assertion`
   verified against Google's IAP public keys and this deployment's audience. A
   request the proxy did not sign gets 401 whatever the load balancer did; the
   plain `X-Goog-*` headers are never trusted on their own. That, not the URL
   map, is the boundary the catalogue and the estimates sit behind. **AC-024
   asserts it directly**: an anonymous caller gets 200 at `/` and 401 at
   `/api/me`.
2. `ingress` stays `INGRESS_TRAFFIC_INTERNAL_LOAD_BALANCER`, so the `run.app` URL
   and the open internet still cannot reach the service.
3. The load balancer defaults to the IAP backend, so anonymous traffic reaches
   the named public paths and nothing else.

### What is asserted, and what is not

**Verified locally**, by AC-024 and by curl against the built bundle: `/` answers
200 to a caller with no identity and renders the sign-in page with no application
shell on it; `/api/me` answers 401 to that same caller; `/app` is the shell and
carries `no-store`; sign-in is a link to `/app`; sign-out names
`/_gcp_iap/clear_login_cookie` and, locally, lands back on the front door with
the signed-out notice; an unknown path falls back to the front door. AC-011 now
checks both addresses refuse an outside identity, in the two different ways they
should.

**Not verifiable without the deployment**, and to be checked on it: that the
proxy intercepts `/app` and produces the Zennify account chooser, and where
exactly the proxy returns the browser after clearing its cookie. The mechanism is
Google's documented one; the redirect target is theirs to choose, not ours. This
is said here before deployment rather than after, which is the lesson v1.5.0 cost.

### One thing the new test caught in itself

AC-024's first draft opened its "anonymous" browser context with a bare
`newContext()`. Playwright inherits the file's `test.use` options, so that
context was still the administrator — and step 1 passed anyway, because the front
door renders for anyone and therefore could not tell the difference. Step 2
could: `/api/me` answered 200 where it should have answered 401. The context now
clears `extraHTTPHeaders` explicitly, as AC-011 already did, and the assertion
means what it says. Worth recording because the failure mode is the interesting
one: a test that passes for a reason unrelated to what it claims to prove.

**Gate:** `make db-gate` passes end to end on a fresh database; 183 contract
tests pass; 26 acceptance tests pass on a fresh seed. No database, schema,
migration or seed file changed.

---

## No estimate until someone names one, and a diagnosis for the empty rails (2026-08-28, v1.6.1)

Three defects reported against v1.6.0 on the deployment. One is fixed here; one
needed evidence before a line was written; one is still awaiting it.

### Fixed: the home screen wrote estimates nobody had made (extended in v1.6.2)

`MyEstimates.create()` defaulted the name — `"Untitled estimate"`, or
`"Imported estimate"` on the SDW path — so clicking **New estimate** wrote a row
to the database at the moment of the click, before an estimate existed in the
person's head, let alone on the screen. The list then filled with estimates
nobody had made, which is what "auto-saving when no estimate is created" is.

Both buttons are now shut until the name is non-empty; whitespace is not a name;
the name is trimmed before it is stored; and the screen says why rather than
leaving a dead button. The workspace has held the opposite rule from the start —
nothing reaches the database until Save — so this is that rule applied one screen
earlier, not a new idea. **AC-025** proves nothing is written while a person sits
on that screen, and that no defaulted name exists anywhere in the list.

### Diagnosed, not yet fixed: Capability and Offering return nothing, Platform works

The three rails do not rest on the same thing, which is exactly why one survives
alone:

- `mapping.filter_by_platform` reads the GSIM directly — no bridges, no release.
- `mapping.filter_by_capability` and `mapping.filter_by_offering` both read
  `mapping.v_scope_item_feature`, which joins `mapping.group_l4_link` **ON
  `mapping_status = 'APPROVED'`**, and both are keyed on a `release_id`
  (`handoff/database/schema.sql:479-487`, `563-571`).

So those two go empty for exactly two reasons, and they need telling apart before
anything is changed: either the Group bridges are not APPROVED on that database,
or they are APPROVED against a release that is no longer current — a catalogue
synchronisation moved it forward underneath them, which `estimator-catalogue-sync`
is scheduled to do.

`infra/scripts/railcheck.sh` answers it without changing anything: a read-only
one-off Cloud Run job that reports the current release, every bridge table's
status counts **by release**, and what each rail can currently return. The API
code was read first and is not at fault — every endpoint resolves
`current_release_id` consistently.

### Awaiting evidence: sign-out still does not land on the welcome page

v1.6.0 pointed sign-out at `/_gcp_iap/clear_login_cookie`, Google's documented
path. It does not land where it should on the deployment. Two guesses have already
been shipped and broken in front of the product owner (v1.4.1's premise, v1.5.0's
400), so a third is not being written. What is needed is what IAP does with that
path — `curl -w "%{redirect_url}"` against it says whether IAP owns the path or
treats it as one more protected address — and where the address bar settles after
a real sign-out. The likely fix puts the destination under this application's
control rather than IAP's (clear the cookie with a same-origin fetch, then
navigate to `/welcome`), but it is not being written until the evidence says so.

**Gate:** 27 acceptance tests pass on a fresh seed. No database, schema, migration
or seed file changed.

---

## An estimate with no saved lines is not an estimate (2026-08-28, v1.6.2)

v1.6.1 required a name before anything was written. That was the smaller half of
what the product owner meant. The rule, in their words: *"they were appearing on
the my estimate lists even when i did not create any estimate lines. That list
should only consist of estimates that have estimate lines and were saved only."*

### Why the row exists at all

The workspace cannot hold a brand-new estimate entirely in the browser: the
catalogue's Add, the SDW import and every line endpoint write against a
`revision_id`, so opening the workspace has to write an estimate and a revision
first. That is not going to change in v1 — making it lazy would push the import
path and the calculation flow through a state neither was built for. So the rule
has to be enforced where it is actually stated: on the list, and on what becomes
of the rows the list will not show.

### The two halves

**What the list shows.** `GET /api/estimates` now requires at least one saved
line, on any revision — superseded included, because a superseded revision's
lines are still work that was done, and an estimate should not vanish because its
newest revision happens to be empty.

**What becomes of the rest.** Walking out of an untouched estimate takes it back.
The workspace's "← My estimates" calls the ordinary delete when the estimate has
no saved lines, no calculation run and is still DRAFT — so ownership and the
deletion blockers apply exactly as they do anywhere else, and a refusal simply
leaves the estimate alone. Leaving never fails because of housekeeping.

### The design that was written and then removed, because the tests caught it

The first attempt reclaimed every empty estimate whenever anyone started a new
one. It was wrong, and `test_the_list_holds_only_estimates_that_have_saved_lines`
failed on it immediately: creating a second estimate destroyed the first while
its workspace was still open, so a Save in that tab would have landed on nothing.
That is a data-loss-shaped failure, and it is worth recording that the assertion
which caught it — *hidden is not destroyed* — is now a permanent part of the test,
with the reason written next to it.

Leaving is the one safe moment: the person has just walked out, so there is no
workspace to strand. Unsaved changes are not a reason to keep the row, because
leaving discards them anyway and the estimate is empty either way.

### Copy that would otherwise have lied

The workspace's Save notice used to promise "Find it again under My estimates."
On an estimate with no lines that is now false, so it says the other thing
instead: add scope to it and save again. The home screen's empty state says the
same rule in the same words. A rule the interface enforces silently and describes
wrongly is worse than no rule.

**Gate:** `make db-gate` passes end to end on a fresh database; 186 contract tests
pass (four new); 28 acceptance tests pass on a fresh seed (AC-026 new, AC-021's
premise corrected — its seven bulk estimates now carry lines, because seven empty
ones are seven the list is right to hide). No database, schema, migration or seed
file changed.

---

## The rails were never a data problem (2026-08-28, v1.6.3)

v1.6.1 diagnosed the empty Capability and Offering rails as a database problem —
either the Group bridges were not APPROVED, or a catalogue release had moved out
from under them — and shipped `infra/scripts/railcheck.sh` to tell those apart
before changing anything. **That diagnosis was wrong, and the script is what
proved it.** On the deployment:

```
A current release                      | v7.1 (release_id 1)
C platform_l3_link by status+release   | APPROVED rel1=61
D group_l4_link by status+release      | APPROVED rel1=191
E feature_link by status+release       | APPROVED rel1=637
F items the CAPABILITY rail can return | 360
G items the OFFERING rail can return   | 360
H items the PLATFORM rail returns      | 387
```

Every bridge approved, on the current release, and both rails able to return 360
items. The database was doing exactly what it should. The fault was in the
request the interface was sending, and it took two defects together to hide it.

### One: the request carried a rail you were no longer on

`CatalogueBrowser` built its query from every piece of filter state at once.
Switching rails changed `rail` and nothing else, so a Platform picked first was
still in the query when a Capability was picked second — and the API refuses that
combination outright:

```
GET /api/scope-items?platform=Data+Cloud&l1=P4C1.4
→ 422 {"code": "ONE_RAIL_AT_A_TIME"}
```

Reproduced against a running service before a line was changed, which is the only
reason this entry can say what the fault was rather than what it might have been.
Platform is the rail the catalogue opens on, so picking a Platform first is the
ordinary way to use it — the defect was on the common path, not an edge.

The query is now built from the rail you are on and nothing else, in one place,
next to the rule it enforces. Picking in any rail also puts down the others'
selections, so a rail you left cannot sit there highlighted — but the request no
longer depends on that having happened.

### Two: the refusal was invisible

`useLoad` keeps the last good data when a request fails — right for a flicker,
wrong for a refusal — and `CatalogueBrowser` destructured only `[result]`,
discarding the error. So the 422 left the previous rail's cards on screen with no
message. From the outside that is not "the filter failed", it is "the filter does
nothing", which is exactly how it was reported. The catalogue now renders the
error, blanks the count, and shows no cards rather than stale ones.

The pairing is the lesson: a defect that silently substitutes a plausible answer
costs far more than one that fails loudly. The first defect is now impossible to
send; the second means that if it ever happens again, it says so.

**AC-027** walks the reported sequence — Platform, pick, switch to Capability,
pick, back to Platform — and asserts each rail answers with its own count and no
error, which the old code could not have passed.

### Also in this release

- The front door is served `Cache-Control: no-cache` instead of `max-age=300`.
  That address served the application shell before v1.6.0, so a browser that
  visited earlier can be holding it; a front door that shows the last release is
  a front door that lies about which release is running.
- Sign-out uses `location.replace` rather than `assign`, so the workspace is not
  left one Back press behind the welcome page. The shell's `no-store` and the
  `pageshow` reload already stop an older entry rendering it; this removes the
  invitation as well.

### Still unexplained: where sign-out lands

`curl` on the deployment settles what IAP does with its own path:

```
GET /_gcp_iap/clear_login_cookie
→ 302 https://estimator-dev.136-68-146-177.nip.io/?__gcp_iap_oauth_prompt=1
```

IAP owns the path and redirects to the site root, and the root is routed to the
backend IAP is not attached to, so that redirect should land on the welcome page.
It reportedly does not. The two changes above remove the likeliest causes — a
cached shell at `/`, and history left pointing into the workspace — but neither
is confirmed to be the cause, and this entry does not claim they are. What is
still needed is the address the browser settles on after a real sign-out.

**Gate:** `make db-gate` passes on a fresh database; 186 contract tests; 29
acceptance tests on a fresh seed. No database, schema, migration or seed file
changed.

---

## New estimate opens a workspace, and nothing is stored until Save (2026-08-28, v1.7.0)

The product owner, plainly: *"the create new estimate should be clickable. What
would be the essence of creating the app if users cannot create estimates? …
Users should be able to click create estimates, create their estimates and save
that is when the estimates get stored."*

### What went wrong, and it was mine

v1.6.1 stopped the home screen writing estimates nobody had built by **disabling
the button until a name was typed**. That is not what was asked for. Nobody asked
for a name gate; it fixed a symptom by removing the feature, and on the
deployment it read as "it is impossible to create new estimates". The gate is
gone. Both buttons are live with nothing typed, and AC-025 asserts that first,
because it is the regression that made the application unusable.

### The rule, implemented where it belongs

`/estimates/new` is a workspace with nothing behind it — no estimate row, no
revision, nothing on anyone's list. You build in it and press Save, and that is
the moment it is stored. The estimate and revision are synthesised locally, so
the catalogue, the lines panel, the working set and the summary read the same
shapes they always did and do not have to know.

Everything that talks to the server about a revision goes through one function,
`materialise()`, which creates the estimate the first time it is needed and is a
no-op afterwards. Callers ask without knowing which kind of workspace they are
in:

| Control | Behaviour on an unsaved workspace |
|---|---|
| **Save** | materialises, writes the lines, and the address stops saying `new` |
| **Import SDW** | materialises first — choosing a worksheet is a commitment, and the file has to land in a revision that exists |
| **Proceed / Calculate** | saves first (as it always did), then calculates against the revision the save returned, not the synthetic one |
| **Export** | disabled until saved: it reads what is stored |
| **Add to library** | disabled until saved: a proposal records the estimate it came from |
| **← My estimates** | writes nothing and leaves nothing behind |

A name is asked for at `materialise()` and nowhere else — the moment a row is
actually written, not the moment someone wanted to start. Pressing Save with no
name says so and focuses the field; it does not take the button away.

### Earlier releases this supersedes

- **v1.6.1's name gate** — removed entirely. It was an invented requirement.
- **v1.6.2's reclaim-on-leave** — kept, and now the narrower case it always
  should have been: an unsaved workspace has nothing to reclaim, so it only fires
  on an estimate that was saved and then left empty.
- **v1.6.2's list rule** — kept unchanged. It is now belt to the braces rather
  than the only defence: the interface no longer makes empty rows at all, but the
  rule still holds for a row that arrives another way, which AC-026 asserts by
  creating one through the API.

**Gate:** `make db-gate` passes on a fresh database; 186 contract tests; 30
acceptance tests on a fresh seed (AC-025 rewritten, AC-025b added, AC-006 setup
and AC-014 updated for the unsaved workspace). No database, schema, migration or
seed file changed.

### Still open: sign-out, and the account chooser that never appears

Both reported again, and they are one fault, not two. Signing out shows a Google
page rather than the welcome page; signing in goes straight into the application
without Google asking which address to use. Both are what a **proxy session that
was never cleared** looks like: nothing to re-authenticate means no chooser, and
a live session means the redirect after clearing lands somewhere else.

`/_gcp_iap/clear_login_cookie` answers `302 → /?__gcp_iap_oauth_prompt=1`, and
`/` is routed to the backend IAP is not attached to, so that redirect should land
on the welcome page. It does not. The one test not yet run is whether the URL
map's exact `/` rule still matches when that query string is present — if it does
not, the request reaches IAP and IAP shows exactly the Google page being
described. That is one `curl` and it has been asked for; nothing is being changed
on a guess until it comes back.

---

## This application signs people in (2026-08-28, v1.8.0)

The product owner named the pattern they wanted: Deal Desk, which is on a
`*.run.app` URL and therefore cannot be behind the Identity-Aware Proxy — it
signs people in itself. Approved on 2026-08-28 as a deliberate change to
TRD-SEC-001, with admission set to any verified `@zennify.com` account.
PLAN.md §12 carries the decision, the reasoning and the cost.

### Why four releases could not fix this

Every version since v1.4.1 worked around the same fact rather than changing it:
**the proxy owns the session**. Sign-out landing, the address chooser, and
"end the app session only" are all decisions that belong to whoever owns the
session, and it was never us. That is not four unlucky bugs; it is one
architectural constraint reported four times.

### The round trip, and what is checked at each step

- `/auth/login` seals a fresh `state` and `nonce` with the return path into a
  signed 10-minute cookie, then sends the browser to Google with
  **`prompt=select_account`** — the chooser that never appeared — and
  `hd=zennify.com` as a hint, not as the enforcement.
- `/auth/callback` requires the returned `state` to equal the sealed one (CSRF),
  exchanges the code over the back channel, **verifies** the `id_token` against
  Google's keys rather than decoding it, requires the verified `nonce` to match
  the sign-in that asked for it (replay), and requires `email_verified` **and**
  an `@zennify.com` address before issuing anything.
- `/auth/logout` deletes the session cookie and lands on `/welcome`, asking
  Google nothing. The person stays signed in to Google elsewhere, which is what
  "end the app session only" means.

### The session, and what it costs

An HMAC-signed cookie carrying an address and an expiry. The expiry is inside
the signature, not only in the cookie's Max-Age, so a browser that ignores the
Max-Age still cannot hold a session for ever. No roles in it: roles are read
from the database on every request, so a role revoked at 10:00 is gone at 10:00.
The cost, written in the module rather than discovered later: a signed cookie
cannot be revoked one at a time — rotating `ESTIMATOR_SESSION_SECRET` ends every
session at once.

### Not trusted

The `Host` header (the redirect origin is configuration; a header a caller
supplies must not choose where the round trip lands), an `id_token`'s contents
without verification, an unverified address, a `next` that is not a path on this
site, and the `X-Goog-*` headers the proxy used to send — nothing strips those
now, and oauth mode ignores them. Each has a test.

### Infrastructure

IAP comes off the backend service, and with it the v1.6.0 split into a protected
default and an unprotected front door — that existed only to have an address the
proxy was not on. `allUsers` keeps `run.invoker`: in this design that is not a
concession but the shape of it, with the load balancer as a router, the
application as the gate, and `ingress` still `INTERNAL_LOAD_BALANCER`. Two
Secret Manager entries are added — the OAuth client secret and a generated
session key. **Rollback is one variable**: `auth_mode = "iap"` puts the proxy
back and the application follows, because it reads the same value.

**This apply destroys resources**, which no apply in this project has done
before: `estimator-public`, `estimator-public-neg`, and the IAP members list.
That is expected and is called out here so a plan showing destroys is not a
surprise.

### The one step Terraform cannot take

The OAuth client's **Authorised redirect URI** must include
`https://<domain>/auth/callback`, set in the Google Cloud console. It is a
property of a manually created client. Without it Google refuses with
`redirect_uri_mismatch` before this application is reached at all.

**Gate:** `make db-gate` passes on a fresh database; **207 contract tests**
(21 new, covering CSRF, nonce replay, domain and verification refusals, open
redirect, forged, tampered and expired sessions, header spoofing, and that
signing out actually ends the session); 30 acceptance tests on a fresh seed. No
database, schema, migration or seed file changed.

---

## The estimating factor becomes a mode, and the prototype stops being a witness (2026-08-28, v1.9.0)

Two product-owner directives drove this release. First: the estimating factor
was being flattened. The source has 184 items marked `Fixed Estimate`, 190
whose factor names a unit (`Environments`, `Record Types`, `# of Reports`…),
and 13 legitimately blank — but the custom-line form offered one hours box and
no way to say *per what*. Second, and standing from now on: **the prototype is
a front-end appearance reference only**. It is never a data source and never
the rationale for a backend decision, and anything that was derived from it
must be re-verified against the GSIM and capability-catalogue structures
themselves.

### Decision 2 — every factor classified, from the source texts

`gsim.estimating_factor_config` existed for exactly this and held nothing.
Migration `0008` adds `gsim.sync_estimating_factor_config()`: every governed
factor text is classified `FIXED` (the one text `Fixed Estimate`) or
`PER_UNIT` with the text itself as the unit label — 149 rows, 1 + 148,
inserted idempotently and re-run after every seed by the Makefile (the seed
logic itself is untouched). Nothing here re-reads the prototype: the
classification is a `CASE` on the source text.

### Decision 1 (option A) — publication grows the vocabulary

Publishing a candidate whose factor was not among the 149 source texts crashed
with a raw foreign-key error (`scope_item_estimating_factor_fkey`, reproduced
live with `# of QA Widgets`). `govern.publish_candidate` now seeds the factor
into `gsim.estimating_factor` and classifies it in the config before creating
the item — a new unit becomes part of the governed vocabulary by being
published, which is the approval the governance layer already provides.

**The lesson this migration nearly shipped:** the first draft replaced
`publish_candidate` with the schema-of-record body plus the factor step —
silently erasing migration `0004`'s designation handling, proposer bindings
and new-group bridge. AC-014 caught it (a published item with no narrowing
rows). The function in `0008` is now `0004`'s body verbatim plus the one
insertion, and the file's header records the rule: a migration that replaces
a function starts from the **latest migrated body**, never from `schema.sql`.

### The prototype's fingerprints, removed from the mapping layer

Every rationale and evidence text in `mapping.*` cited the prototype
(`Prototype DATA.xwalk`, `witnessed by SI-…`, `Prototype svc=1…`). The bridges
themselves were seeded from it, so `0008` adds
`mapping.v_platform_bridge_verification`, which verifies each platform bridge
against the catalogue alone: **30 of 61** are name-grounded (the L3's name and
the Platform's name contain one another), **17** are structure-grounded (Group
bridges under the same L3 witness the pairing), **14 cannot be verified from
the catalogue at all**. Zero name-matching L3s are unbridged, so nothing is
missing — but nothing unverifiable stays silently approved:
`mapping.ground_provenance()` rewrites all 61 platform rationales, 191 group
evidence texts, 637 narrowing rationales and 27 service-activity
classifications from catalogue facts, and demotes any APPROVED platform bridge
that is unverified and witness-less back to IN_REVIEW for a human decision.
On a fresh seed nothing is approved yet, so the demotion count is 0; **on the
deployed database the 14 unverifiable approved bridges will demote and appear
in the review queue** — filters and traces are unaffected, because both rails
still have their approved, witnessed bridges. Guards keep the rewrite honest:
only the seeded or self-written patterns are touched; a rationale typed by a
reviewer, or carried forward by SYNC, is never rewritten. The function is
idempotent and runs after every seed.

### The interface catches up with the database

The custom-line form is rebuilt on the prototype's shape — its legitimate use,
appearance: a Fixed Estimate / Per unit toggle, a unit field with the known
units suggested, quantity, hours per unit, and a live `= N h` total. A
per-unit line stores the unit text as its factor and shows
`QUANTITY · RECORD TYPES` (or whatever the unit is) on the line; resolution
was never wrong — `estimate.line_resolved_hours` already multiplied — the form
just never let anyone say the unit. Roles and units now come from a new
`GET /reference/vocabulary` endpoint reading `gsim.role` and the factor
config; the hand-typed role list in two components — which offered a role the
database does not have and omitted one it does — is gone.

### Accuracy defects from the QA sweep, fixed

- A worksheet row with a blank factor imported as blank, not as an invented
  default (the 13 source blanks stay NULL; the prototype had filled them —
  our database is now more faithful than the reference).
- `scope_item_estimating_factor_fkey` and the role FKs translate to
  `UNKNOWN_ESTIMATING_FACTOR` / `UNKNOWN_ROLE` 422s naming the value; the
  generic foreign-key fallback no longer claims "cannot be removed" on an
  insert (it said so regardless of direction).

**Gate:** `make db-gate` passes on a fresh database; **216 contract tests**
(9 new: the 1 + 148 classification, the vocabulary endpoint, publication
growing the vocabulary, zero prototype-citing rows in all four mapping
tables, the 30/17/14 grounding split, demotion and idempotency of
`ground_provenance()`, and a per-unit custom line resolving 8 × 3 = 24);
**31 acceptance tests** (AC-028 new: the factor is a mode, not a label —
per-unit toggle, live total, unit-labelled quantity, calculated hours).
No DDL in `schema.sql` changed; the seed loader's logic is untouched.

### Reading the result on a deployed database

`migrate.py` applies each file through psycopg2 and never echoes result rows, so
the two functions at the end of 0008 run silently: the deploy log says the
migration applied and nothing more. `infra/scripts/groundcheck.sh <project>`
reads the effect instead of the intention — the factor classification, the
grounding split, the bridge statuses, that no unverifiable bridge is still
APPROVED, that nothing in the mapping layer still cites the prototype, and that
the three rails still return what they returned before. Read-only, in the same
one-off-job shape as `railcheck.sh` and `dbcheck.sh`.

---

## The cart panel learns its own height (2026-08-28, v1.9.1)

Deployed v1.9.0 showed the factor toggle and then cut the form off below it:
no way to reach Add to estimate on a short window. The mechanism, not the
symptom: the estimate-lines panel is sticky with `overflow: hidden` and had no
height cap, and a sticky panel taller than its viewport slot can never scroll
its own bottom into view — the fixed scope bar then sits on top of whatever
falls below. The line list had privately worked around this with its own
`max-height`; the custom form, newly taller, had no such escape.

The panel is now capped to its narrowest home — the space between its natural
position at page top (~151px) and the scope bar (~53px) — as a flex column, and
the two regions inside (the custom form, the line list) scroll themselves
within it. Verified by measurement in a real browser at a 660px-tall viewport:
panel bottom 599, scope bar top 607, Add to estimate reachable by scrolling the
form. CSS only; **31 acceptance tests** pass on a fresh seed; no backend,
database or test file changed.

---

## Add to library was never an act upon an estimate (2026-08-28, v1.9.2)

Reported: "+ Add to library" should work for Administrators. It did not — it
sat disabled on a new workspace behind a rule I had written into the interface
and nowhere else. `POST /api/candidates` inserts
`govern.scope_item_candidate` with **`origin_line_id NULL`**: proposing a
reusable item to the shared library records no line, no revision, no estimate.
The tooltip claiming "a proposal records where it came from" described the
other route (a custom line promoted from inside an estimate), not this one, and
the control it disabled was the only way an Administrator reaches the form.

The gate is gone. What genuinely needs an estimate is the optional "Also add it
to this estimate" — one checkbox — and that now brings the estimate into
existence through the same `saveAll()` every other server-bound action uses, so
the staged lines are carried in with it rather than stranded beside it. The
estimate is created **before** the candidate is posted, because a proposal
already written could not be taken back if the creation then failed for want of
a name.

**Gate:** 216 contract tests; **32 acceptance tests** — AC-014 now asserts the
form opens from an unsaved workspace with no estimate ever written, and AC-029
(new) covers the other half: a line staged, the proposal made with the
checkbox ticked, and the estimate that results holding both lines. Interface
only; no backend, database or migration changed.

## The workspace owner (2026-08-28, v1.10.0)

Asked for: an account no Administrator can demote, and a way to remove an
address registered by mistake. Both are now in place, and the first one is
deliberately **not** in the database.

### Why configuration and not a column

Every Administrator can reach `auth.app_user` and `auth.user_role` through this
application — that is what the access screen is. An `is_owner` column would
therefore be exactly as removable as the powers it was meant to protect: the
first Administrator to think of it could clear the flag and then the role. So
the owner is named by **`ESTIMATOR_OWNER_EMAIL`**, a Terraform variable
(`owner_email`) that reaches the container as an environment variable. Changing
who the owner is takes an apply, which is a different set of hands from signing
in.

### Restored, not merely defended

`identity.current_user` re-establishes the owner's standing on **every
request**: if the ADMIN grant is missing it is re-inserted (`granted_by =
'configuration'`), and if the account was deactivated it is reactivated, each
written to the audit ledger as `OWNER_ADMIN_RESTORED` / `OWNER_REACTIVATED`.
The endpoint guards refuse those acts outright (`OWNER_PROTECTED`, 409), but the
protection does not depend on having caught every route — a change made
directly in the database is undone at the owner's next request, and there is a
test that does exactly that.

### Deleting an account

The owner's alone (`OWNER_ONLY`, 403 for anyone else), and refused for an
account with work behind it (`ACCOUNT_HAS_WORK`, 409, naming what it holds).
`estimate.estimate.owner_user_id` and `govern.scope_item_candidate.created_by`
are plain text with no foreign key, so the database would happily let the row
go and leave that work naming an address the workspace can no longer explain —
deactivation is what that case is for. An address registered by mistake owns
nothing, which is precisely the case this opens. The audit ledger keeps the
deleted address either way: it records what happened, not who currently exists.

### Setting it

`owner_email = "someone@zennify.com"` in the environment's own
`terraform.tfvars` — the gitignored file the OAuth client secret already lives
in. Empty means no owner, and the access screen behaves as it did before, which
is what every environment does until the value is set.

**Gate:** **226 contract tests** (10 new: the owner is an Administrator without
anyone granting it, both refusals, recovery from a change made directly in the
database, the access list's flag, owner-only deletion, deletion of a mistaken
address, the refusal for an account holding an estimate, and no owner
configured changing nothing); **33 acceptance tests** (AC-030 new). No DDL, no
migration, no seed change.

## QA audit — the complexity tiers say Low, Medium and High, and a total says when it is out of date (2026-09-07)

A full pass over the application against the schema of record, the discovery
facts and the delivered documents. Two things it found were worth changing; the
rest are recorded as findings, not edits.

### The complexity tiers were wearing the catalogue's letters

`SI-DC-037` has three hour figures — 8, 16 and 40 — and the catalogue card
rendered them as chips reading **L1 8 · L2 16 · L3 40**, six inches from a
Capability rail whose own note says "Platform is the catalogue L3 level" and
whose nodes are L1 capabilities and L2 sub-capabilities. One screen, one
notation, two unrelated meanings: L3 was both the 40-hour tier and a Salesforce
platform. The library form was worse — "PLATFORM * · FIXES THE LEGAL L3 SET"
sits eight fields above what was "Level 3", and the form refused bad input with
"Level hours must rise: L1 ≤ L2 ≤ L3."

The database is untouched. `selected_complexity` is still 1, 2 or 3 and the
columns are still `level_1_hours`, `level_2_hours` and `level_3_hours` — these
are tiers, and the numbering is the source's. What changed is every place a
person reads one. `backend/app/complexity.py` and the `TIER_LABELS` /
`TIER_SHORT` pair in `frontend/src/components/common.tsx` are now the only
places the words exist:

| Where | Was | Now |
|---|---|---|
| Catalogue card hour chips | `L1` `L2` `L3` | `LOW` `MED` `HIGH` |
| Cart line tier selector, line summary | Low / **Moderate** / High | Low / **Medium** / High |
| Results "Tier" column | its own hardcoded `["", "Low", "Moderate", "High"]` | the shared labels |
| Excel export "Complexity" column | its own hardcoded `{1: "Low", 2: "Moderate", 3: "High"}` | the shared labels |
| Library form hour fields, and the rising-hours rule | "Level 1/2/3", "L1 ≤ L2 ≤ L3" | "Low ≤ Medium ≤ High" |
| Custom-line form, GSIM admin, Scope Item Maintenance, pattern changes | "Hours 1 / 2 / 3", bare triples | named Low / Med / High |
| Trace panel "From the GSIM" | `Level 1 Hours` | `Level 1 Hours (Low complexity)` — the source column name is still verbatim, because that block is the source row; the tier is named beside it so neither reading is guessed at |
| `HOURS_NOT_MONOTONIC` (API and constraint map) | "Level 1 Hours must not exceed Level 2 Hours…" | "Complexity hours must rise: Low must not exceed Medium…" |
| Pattern-change `tier_shares_90d` evidence | three unlabelled numbers | `Low 0.1 / Medium 0.7 / High 0.2` |

**Medium, not Moderate.** The interface had both: the deal settings drawer has
always offered Low / Medium / High (the `overall_complexity` CHECK constraint's
own words), while the line tier said Moderate. Two complexity controls, two
vocabularies. The product owner's instruction settles it on Medium, which is
also what the database already says. This is a deliberate deviation from
`02_ESTIMATOR_UIUX_BRIEF.md` §5.5 and §5.6, which specify "Low, Moderate and
High" for the tier; the brief is not edited, and this entry is the record.

**The worksheet had to learn the words too.** `parseSDW` read the Level column
with `round(number(cell) or 2)`. A cell saying `High` is not a number, so it
became `0`, so it became **2 — Medium** — silently, on every row. Nobody would
have written the word before, because the application never showed it; now that
it does, they will. `complexity.tier_from_cell` reads the column by number or
by word (`low`/`medium`/`moderate`/`high`, and `l1`/`l2`/`l3` for worksheets
already in circulation), keeps the prototype's fall back to Medium for anything
genuinely unreadable, and the import preview gained a **Complexity** column so
what was read is shown rather than assumed.

### A total that no longer described its own lines

Worse than the labelling, and found while tracing the tier through the
calculation. `estimate_line.resolved_hours` is written only by `calculate()`.
Nothing clears it when the line changes afterwards — and the workspace,
Results and My Estimates all read it.

Add `SI-DC-037` at quantity 3, calculate (48 h), then switch the tier to High.
The database is right; the screen is not:

- the line reads **48 h** — the High tier is 40 × 3 = **120**
- the open line renders the arithmetic **"40 × 3 = 48 h"**, contradicting itself
- the scope bar, Results and My Estimates all show 48
- and `POST /export` refuses with `CALCULATION_STALE`

The export has always been right about this: it proves a run describes the lines
in hand by comparing the input hash, and refuses when it does not. The screens
never asked. So the question moved to where every screen can see it:

- `app/snapshot.py` — the validated input snapshot and its hash, lifted out of
  `calculation.py` so calculation, export and the revision payload read one
  definition rather than three that could drift.
- The revision payload gained `calculation_stale`, answered by that same hash,
  and each line gained `current_hours` — resolved by `estimate.line_resolved_hours`,
  the database function the calculation itself uses.
- A line now shows **its own** hours; a *total* is what needs recalculating, and
  the scope bar and Results say so instead of showing a figure their own lines
  contradict. `resolved_hours` is untouched: it is the run's record of what the
  run calculated, which is exactly what it should be.

Choosing the run by input hash rather than by `run_at` also removed a latent
ambiguity the fix exposed: `calculation_run.run_at` defaults to `now()`, the
*transaction* clock, so two runs in one transaction tie and `ORDER BY run_at
DESC LIMIT 1` picks arbitrarily between them. Preferring the run whose hash
matches the lines in hand is deterministic and is the question actually being
asked. No DDL changed.

Reverting a change back to what was calculated is correctly *not* stale — the
test is whether a run describes these lines, not whether anything was touched.

### Verification

| Check | Result |
|---|---|
| `make db-gate` on a fresh database — migrations 0001–0006, roles, seed, `validation.sql`, grant probes | PASSED |
| `0001_schema.sql` byte-identical to `handoff/database/schema.sql` | MATCH — no DDL changed |
| Contract tests | 177 passed (169 before, 8 added) |
| Frontend build (type-checked) | built |
| Acceptance suite (Playwright, fresh seed) | 22 passed — the fixture test now asserts the post-0007 average of 1.60 sub-capabilities per item and that no classified item sits on the capability rail; AC-017 reads the By Group bar's "confirmed by a person" wording; AC-010 reads the renamed entries the sync impact report now lists |

The eight added tests cover the tier vocabulary reaching the workbook, the Level
column read by word (`High` becomes a High line at 40 h, not a Medium one at 16),
`current_hours` against `resolved_hours` after a tier change, and the staleness
flag across calculate / edit / recalculate / revert / new revision.

### Found and not changed

Recorded so the next person does not have to find them again:

- **`GET /api/estimates` still reports the last run's `scope_hours`** for each
  row, with no staleness marker — the revision payload has one, the list does
  not. Low harm (the figure is a hint on a list), but the two now disagree.
- **Adding a GSIM line pre-fills `deal_assumptions` from the source's
  Assumptions** (`coalesce(%(assumptions)s, s.assumptions)`), and the line then
  shows the same text twice: once as the editable deal assumption, once as
  "Source assumptions kept". Deliberate-looking, but it makes a deal-specific
  field arrive non-empty.
- **The catalogue's "Add" button latches per item** for the life of the browsing
  session: remove the line and the card still reads "Added", disabled.
- **"Show more" stops at 500** (the API's ceiling) but the button keeps offering
  more on a rail with more than 500 items.
- **The library form clears the chosen capability bindings when the Platform
  changes but not when the Group does**, though the Group narrows the legal set.
  The API re-checks, so this is a confusing form rather than a bad write.
- **`archive_estimate` returns 409 on an already-archived estimate** rather than
  being idempotent.
- **`validation.sql`'s "groups bridged" check took ~80 s** on a freshly seeded
  database with no `ANALYZE`. It is a build-time check, not a runtime path, and
  the 22 measured interaction budgets are unaffected.

## Stage F — the QA refinements (2026-09-07)

The audit of 2026-09-07 (`docs/QA_REPORT_2026-09-07.md`) named thirty-two
findings; the product owner asked for all of them fixed with the database kept
an exact copy of the source. PLAN.md §10 is the plan of record. **No GSIM row,
no source file and no line of the seed's reading of them changed**: the 387 × 13
comparison still reports zero mismatches, and `0001_schema.sql` is still the
schema of record byte for byte.

### A classification of either kind now governs inheritance (F-01, F-17, F-18)

Fifteen delivery activities the prototype left unbound were classified
`NO_CAPABILITY_LINK` inside Groups that carry an approved bridge, and the
effective-features view — taught by migration 0004 to honour `SERVICE_ACTIVITY`
and nothing else — let them inherit their whole Group. Five of them carried nine
sub-capabilities across five L3s and were the widest items in the master.

Migration `0007_classification_governs_inheritance.sql` (S13) replaces
`mapping.v_scope_item_feature` and `mapping.v_scope_item_offering` to exclude an
item with an approved capability classification of either kind. No data row is
rewritten: the deployed database is corrected by the view on deploy. A new
`dq.v_classification_overrides_bridge` (S14) lists every item whose approved
classification suppresses a live bridge, with what the bridge would give it, so
the disagreement is a Data Quality count with an owner rather than a thing
found by opening one item. Scope Item Maintenance says the same beside the item.

The convergence metrics moved as a consequence and are asserted anew in
`db/check_validation.py` and recorded in the facts register, with the reason:

| Metric (simulated approval, rolled back) | Before | After |
|---|---|---|
| items with capability / with an offering | 375 / 375 | **360 / 360** |
| item × offering rows (section C) | 1518 | 1432 |
| average sub-capabilities per item, narrowed (C2) | 1.75 | 1.60 |
| reached through the matrix / only through the platform declaration | 329 / 46 | 315 / 45 |
| widest item | 9 sub-capabilities (a classified one) | 3 |
| items on the Capability rail while classified | 15 | 0 |

`validation.sql` itself is not edited; its boolean checks all still pass.

### The review screens say what they mean (F-19, F-04, F-02, F-03)

By Group keeps the two facts it always kept — a row's approval, and a person's
confirmation of the Group — and now names both: "approved in bulk by _name_ on
_date_ · not yet confirmed", a "Confirmed by a person" column, and the progress
line counts both. The three row lists were queues of proposed rows, which the
bulk approval emptied without a word; each is now a browser with every status as
a filter carrying its count, awaiting-a-decision as the default, and pages.

The seed resolved 43 of the prototype's 575 witnesses by (L2, L3) pair because
the feature name matched nothing, and those rows were indistinguishable from the
532 exact matches. `group_for_review` now reads
`handoff/discovery/prototype_witness_unresolved.json` and marks them, naming the
items that put them there; they list first. An item whose narrowing rows cover
its whole Group is labelled as mapped onto every row rather than as a subset.

### One page control everywhere (F-20, F-21, F-23, F-24, F-29)

`components/Pager.tsx`: Back · page N of M · Next, fifty per page. The catalogue
and the Workspace picker page through the API's own `limit`/`offset`; Scope Item
Maintenance and Audit (which gains the date filters the API always took) do the
same; Data Quality, Offering review, the candidate queue, the pattern-change
queue and the three review tabs page client-side. Nothing truncates silently.
The acceptance helper that reached a card by "Show more" now pages by Next.

### Everything else

- **Reference links** (§6): labelled "source reference (may have moved)" with
  the address visible; a Salesforce Help article link is opened with the
  `type=5` Salesforce's own site links with. The data is untouched.
- **Roles** (F-05, F-08): `GET /api/reference/roles` reads `gsim.role`; the
  two forms read it; a custom line naming a role the master does not have is
  refused with `UNKNOWN_ROLE`.
- **Approval flow** (F-07, F-31): an approver's Home offers "All estimates";
  the full estimate carries Approve and Reject for a submitted revision when
  the account holds the approver role, and says "awaiting an approver" when it
  does not.
- **Hygiene**: the estimate list carries `calculation_stale` by the same hash
  the workspace and the export use (F-06); sign-in reads before it writes
  (F-09); `docs/openapi.json` regenerated at 79 paths (F-10); the budget script's
  docstring says it asserts, which it does (F-11); `make validate` runs
  `ANALYZE` first — the 80-second query is under a second (F-12); a GSIM line's
  deal assumptions are the deal's, no longer pre-filled from the source (F-13);
  archiving twice is one archive (F-14); Offering review has no invented
  default identifier and its buttons wait for one (F-22); the catalogue's Add
  button follows the cart (F-25); the library form clears bindings when the
  Group changes (F-26); the impact report is rendered as sections (F-28); the
  catalogue card names a service activity (was "not linked").

### Verification

| Check | Result |
|---|---|
| `make db-gate` on a fresh database — migrations 0001–0007, roles, seed, `validation.sql`, grant probes | PASSED |
| `0001_schema.sql` byte-identical to `handoff/database/schema.sql` | MATCH |
| Source workbook vs `gsim.scope_item`, 387 × 13 | 0 mismatches |
| Contract tests | 191 passed (177 before, 14 added; two convergence assertions re-pointed from 375 to 360) |
| Frontend build (type-checked) | built |

Not changed: the UI brief (F-32, recorded in the previous entry), the
bulk-approval script (F-30), the catalogue source files (§6 — a steward's
correction through the next release).

---

## Reconciliation — Stage F re-applied on the deployed line (2026-09-07, v1.11.0)

Two lines of work had diverged from the same commit (`974e2d5`, the v1.3.0
redeploy fix) without either knowing of the other. One — v1.3.2 through
v1.10.0, on the branch behind pull request #3 — is what the Development
environment has been running (`v1.10.0-ca48f4b` at the time of writing): the
sign-in change, the estimating factor as a mode, the catalogue-grounded
provenance, the workspace owner, migrations 0007 and 0008. The other — the QA
audit and Stage F, pull request #4 — was merged to `main` first, so `main`
described an application that was no longer the deployed one, and deploying it
would have been a regression: the interface would have lost seven releases, the
Terraform apply would have put IAP back on a service that v1.8.0 took it off,
and the gate job would have applied a second migration numbered 0007 over the
first.

The deployment was stopped before any of that happened. This entry is the
reconciliation: the deployed line merged whole, and Stage F re-expressed on top
of it. Nothing of the deployed line is lost, and every Stage F finding is still
closed — some of them by the deployed line's own, earlier answer to the same
defect.

### What the two lines had each fixed

The largest overlap was the same defect fixed twice. Stage F's audit found the
fifteen delivery activities inheriting their whole Group (F-01); so had the
product owner on 2026-08-27, and migration 0007 on the deployed line answers it
in the data — the seed's `NO_CAPABILITY_LINK` rows on the prototype's `svc=1`
evidence become `SERVICE_ACTIVITY`, which the views already honoured. Stage F's
answer was in the views: an approved classification of **either** kind governs.
Both are kept. The data correction stands as 0007; the view rule is now
**migration 0009** (`0009_classification_governs_inheritance.sql`, S13 and S14),
reduced to what 0007 does not cover: a `NO_CAPABILITY_LINK` a reviewer records
tomorrow is honoured exactly as the seed's rows are. On the seeded data the two
lines had already converged on the same figures — 360 items with capability,
1,432 item × offering pairs, 1.60 sub-capabilities per item — and
`check_validation.py` asserts them once, with both explanations.

Elsewhere the deployed line's later decision supersedes Stage F's, and Stage F's
change is withdrawn rather than merged:

- **No sign-off step** (v1.3.2): Submit, Approve and Reject were removed as a
  step nobody performed. Stage F's Approve / Reject buttons on the full estimate
  (F-07, F-31) are therefore gone with them; the "All estimates" view on Home
  stays, for an Administrator, because the API has always allowed it.
- **Roles from the vocabulary endpoint** (v1.9.0): `/api/reference/vocabulary`
  carries the roles and the known units. Stage F's `/api/reference/roles` (F-05)
  is dropped in its favour; the `UNKNOWN_ROLE` refusal on a custom line stays.
- **Import commits on arrival** (v1.3.2): there is no preview to confirm. Stage
  F's preview-staleness check goes; its reading of the Level column as a word
  (Low / Medium / High) or a number stays, in the parse and in the commit, where
  the deployed line re-read the stored level as a bare float.
- **The catalogue's Add follows the draft** (v1.7.0): the button reads the
  panel as it stands, unsaved additions included, and disables once an item is
  in. Stage F's "Added · add again" gives way to that.
- **DELIVERY_SERVICE** is the linkage status the card shows for a service
  activity (v1.4.0), where Stage F had shown the classification word.

Stage F's own changes carried across intact: the complexity tiers named Low /
Medium / High everywhere, the stale-total detection by input hash on the
workspace, the results, the list and the export, the review screens as filterable
browsers with "confirmed by a person" beside "approved in bulk", the pair-resolved
evidence flag, the whole-group narrowing label, one page control at fifty on
every list, the reference-link presentation, idempotent archive, deal
assumptions not pre-filled, sign-in reading before it writes, the impact report
as sections, and the QA report itself.

### Two things the merged suites found

- **A freshly loaded database has no planner statistics.** The catalogue's
  sub-capability filter took **28 s** against a database the seed had just
  loaded and **0.15 s** once `ANALYZE` had run — the same cause as the 80-second
  validation query Stage F found (F-12), on a different reader. The Makefile's
  `validate` target already analysed; the `seed` target now does too, and so
  does the `estimator-db-gate` job after its seed step, on either branch, so
  the first person to open the catalogue on a fresh environment is not the one
  who pays for the statistics.
- **The catalogue kept the previous rail's answer on screen while the next
  loaded.** The loader keeps its last result until the new one arrives, so a
  freshly picked Offering briefly showed the last rail's cards and pager as if
  they were its own, and paging through them ran past the end of a list that had
  not come yet ("page 8 of 3"). The browser now shows only the answer to the
  question being asked, and clamps an offset that outlives its list.

Also from the merged acceptance suite: a line shows its own arithmetic (base ×
units) until a run exists, and its live figure after one — Stage F had shown
the live figure from the start, which hid what the quantity counts.

### Verification

| Check | Result |
|---|---|
| `make db-gate` on a fresh database — migrations 0001–0009, roles, seed (with `ANALYZE`), `validation.sql`, grant probes | PASSED — every check `t`, four rejections fired, metrics match the facts register |
| `0001_schema.sql` byte-identical to `handoff/database/schema.sql` | MATCH |
| Contract tests | 249 passed (226 on the deployed line, 14 from Stage F, one added: a reviewer's `NO_CAPABILITY_LINK` governs like a service activity) |
| Frontend build (type-checked) | built |
| Acceptance suite (Playwright, fresh seed) | 33 passed — the fixture asserts 1.60, 360 + 27 = 387 and that no classified item reaches the capability rail; AC-010 reads the carried-forward bridge under the Approved status filter |
| `docs/openapi.json` regenerated | 75 paths |

Pull request #3 is carried by this branch in full — its 26 commits are merged,
not cherry-picked — and is closed with a note saying so.

### Deployed to Development (2026-09-07, 21:14 UTC)

Merged to `main` as `7a5d6b2` and released with
`infra/scripts/release.sh drive-indexer-493611 development`. The image is
`v1.11.0-7a5d6b2` (`sha256:0419c50b…`), built by Cloud Build from that commit —
the interface compiled into it is the interface in the merge.

**The apply.** 0 to add, 5 to change, 0 to destroy: the Cloud Run service and
the four jobs moved to the new image, and the `estimator-db-gate` job's script
gained the one `ANALYZE` line. Nothing touched the instance, the buckets, the
VPC or the load balancer. Terraform also dropped an all-zero `scaling` block on
the service; development already scales to zero, so nothing changed by it.
`deployed_image` reads `v1.11.0-7a5d6b2`, which is what the script built.

**The gate job** (`estimator-db-gate-5cj2f`), recorded from its logs:

- `applied 0009_classification_governs_inheritance.sql (e38fe92acfc6…)` then
  `migrations complete: 1 applied, 8 already in place` — only the new migration
  ran, and the byte-identity guard passed on the eight already in the ledger.
- Roles and grants re-applied; the two IAM users already held `estimator_app`
  and `estimator_sync`, so the grants were notices rather than changes.
- `the Global Scope Item Master has already been loaded here; not re-seeding` —
  the GSIM is untouched, as the redeploy guard intends.
- `ANALYZE` completed. Its warnings name only shared system catalogues
  (`pg_authid`, `pg_database` and the rest), which Cloud SQL grants to nobody,
  including `postgres`; every table the application owns was analysed. This is
  the 28-second catalogue filter closing on the deployed database.
- `this database has been used (approvals, or Scope Items published or
  deleted); the fresh-database gate does not apply` — correct: Development
  carries the stewards' approvals, and the fresh-database metrics are asserted
  by CI on every build instead.
- `Container called exit(0)`.

Migration 0009 replaces two views and adds one. **No data row was written**: on
the seeded population every capability classification already says
`SERVICE_ACTIVITY` (migration 0007), which the views honoured before this
change, so the figures do not move. What 0009 buys is the next
`NO_CAPABILITY_LINK` a reviewer records — it is now governed the same way.

---

## Fourteen prototype-only bridges, approved by a script (2026-09-07, after the v1.11.0 deploy)

> **Superseded in part — see "v1.12.0 deployed, and who had actually
> approved the fourteen" below.** The fourteen were approved by a named
> steward in the review screens, not by the script. The script defect this
> entry describes was real and is fixed; it was not the cause here.

`groundcheck.sh` was run against Development to confirm the deploy. Its row G —
"unverifiable bridges still APPROVED (must be 0)" — came back **14**.

Getting to that answer took two rounds, because groundcheck read its logs by
**job name** over a ten-minute window and printed three executions' tables with
nothing to tell them apart; an old table was read as the current one. Both
diagnostic scripts now read only their own execution, and both take the image
the service is actually running rather than a tag written into the file
(groundcheck's was pinned to `v1.9.1-7882c7d`, two releases stale).

### What was actually wrong

Not the grounding, which works. `mapping.ground_provenance()` demotes an
APPROVED Platform bridge the catalogue cannot corroborate — but it runs only
when migration 0008 is applied and in the `seed` target, and
`approve_seeded_bridges.sh` approved **every** PROPOSED bridge in one
unconditional statement. A bulk approval after the migration put the
unverifiable ones back, and nothing demoted them again.

A new `bridgecheck.sh` named them and measured what depends on them:

| | |
|---|---|
| Approved bridges the catalogue cannot verify | 14 |
| Group bridge rows under those L3s | 0 — structural: `UNVERIFIED` *means* no witnessing rows, which is why demoting them cannot orphan a Group |
| **Scope Items reaching their offerings only through them** | **40** |

`origin = 'PROTOTYPE'` on those rows is not itself the violation: that column
is provenance, and erasing it would destroy the audit trail. Migration 0008
already rewrote every rationale so no row justifies itself by the prototype
(row H is 0). The status was wrong, not the history.

### The fix, and the one thing it must not do

Re-running the grounding on every deploy would have overruled a steward:
Capability Mapping Review sets `mapping_status` and `reviewed_by` but writes no
rationale, so a deliberate approval leaves nothing the function can see and the
next deploy would quietly undo it. The audit ledger is the difference — the
application writes `PLATFORM_LINK_APPROVE`, the psql script writes nothing — so
**migration 0010** adds that as a third guard on the demotion. A deploy asserts
a rule about seeded data; it never overrules a person.

- `approve_seeded_bridges.sh` approves only bridges the catalogue verifies, and
  refuses to run where migration 0008 is absent rather than approving blindly.
- The `estimator-db-gate` job calls `ground_provenance()` after its seed branch,
  beside the `ANALYZE`, so the rule holds on every deploy.
- **The fourteen rows on Development were left alone** (product owner's
  decision): a steward decides each one under Capability Mapping Review, where
  it is audited. The next deploy re-asserts the rule for any still undecided.

| Check | Result |
|---|---|
| `make db-gate` on a fresh database — migrations 0001–0010 | PASSED |
| Contract tests | 250 passed (one added: a person's decision survives the grounding) |

---

## v1.12.0 deployed, and who had actually approved the fourteen (2026-09-08)

`v1.12.0-33103d6` is live on Development. The gate job applied
`0010_grounding_never_overrides_a_person.sql` ("1 applied, 9 already in place"),
`ground_provenance()` ran, `ANALYZE` ran, the fresh-gate branch was correctly
declined on an initialised database, and the container exited 0. Terraform's
first apply failed on nine `google_project_service` reads with
`dial tcp [2a00:1450:...]:443: connect: cannot assign requested address` — an
IPv6 egress failure in Cloud Shell, not a plan defect; nothing had been applied
and a direct retry succeeded.

**The demotion demoted nothing, and that is the correct outcome.** I had
predicted fourteen. `groundcheck.sh` still read `F: APPROVED=61`, `G: 14`.

### The heading above this one is wrong, and this is the evidence

`bridgecheck.sh` was extended to interrogate the ledger the third guard reads.
Query 4: `PLATFORM_LINK_APPROVE` × 14 are the *only* audit rows against
`mapping.platform_l3_link` in the database — no other action, and nothing at
all for the other 47 bridges. Query 5: each of the fourteen carries exactly one.
Query 6 named them:

| | |
|---|---|
| Actor on all fourteen | `richard.odhiambo@zennify.com` |
| Decided | 2026-09-07, 10:54:16 → 10:55:50 — individually, ~7s apart |
| Each bridge's own `reviewed_by` / `reviewed_at` | matches its audit row to the second |

Only one code path in the repository writes that action —
`backend/app/modules/mapping_review.py:153`, the reviewer decision endpoint,
reached from a single row's Approve button (`CapabilityReview.tsx:166`). There
is no bulk-approve endpoint and no bulk control in the UI.
`approve_seeded_bridges.sh` writes no audit at all, which is why the other 47
have none. And `DECIDABLE = ("PROPOSED", "IN_REVIEW", "STALE")` — the endpoint
cannot decide an already-APPROVED row, so at 10:54 the fourteen were sitting in
the review queue where 0008's grounding had put them.

So the sequence on Development was not "a script re-approved them". It was the
grounding demoting them into the queue, and the product owner working that
queue by hand — the governed workflow, doing exactly what it exists to do. The
unconditional approval script was a real latent defect and is fixed, but it did
not cause this state. `PLAN.md` §16.1 and §16.5 carry the correction; the
migration file cannot be edited to say so, because `db/migrate.py` enforces
byte-identity on applied migrations and 0010 is applied on Development.

### What this proves about migration 0010

The guard is the only reason the deploy did not silently overturn fourteen
signed, timestamped human decisions and strip forty Scope Items of their
offerings. Had 0010 shipped with 0008's two guards instead of three, v1.12.0
would have done exactly that, on a product owner's own approvals, with no
record but this log. The rule the migration is named for held.

Nothing on Development requires a further change. The fourteen stand on a named
steward's authority rather than a script's, which was the objective; the gate
re-asserts the rule on every deploy for any bridge nobody has decided.

| Check | Result |
|---|---|
| `estimator-db-gate` execution `estimator-db-gate-8qzrw` | SUCCESS — 0010 applied, `ground_provenance()` and `ANALYZE` ran |
| Bridges the catalogue cannot verify, still APPROVED | 14 — all fourteen decided by a named steward in the audited workflow |
| Bridges demoted by the deploy | 0 — correct: none was undecided |
| Rows citing the prototype as their justification (groundcheck H) | 0 |
| Rails after the deploy | capability 360, offering 360, platform 387 — unchanged |

---

## The Estimator as a Claude connector (2026-09-08, v1.13.0)

Asked for: link this application to Claude. Chosen by the product owner: a
**remote connector** for claude.ai, with the full surface — reading, building
estimates, and making review decisions.

### The design, in one sentence

Every tool call is dispatched as an ordinary HTTP request through this same
ASGI app, carrying a session for the person who authorised the connector.

That is the whole security argument. `require_roles` runs, so a tool refuses
anyone the interface would refuse, with the same message. Every trigger and
snapshot rule runs, so an hours override without a reason is still refused by
the database. `record_audit` runs, so a decision made through Claude lands in
`audit.audit_event` under the person's own address, indistinguishable from one
made in Capability Mapping Review — which is what keeps the ledger answerable
to "who decided this?". A tool is a method, a path and a schema over a route
that already exists, so there is no way to add one that reaches past the API.

### The authorisation server

The application issues its own tokens (a Google token says who someone is, not
which roles this workspace gave them) and delegates authentication to the Google
sign-in it already performs. RFC 8414 and RFC 9728 discovery, RFC 7591 dynamic
registration, PKCE-S256 mandatory, public clients only, plus a consent page
naming the client and the address it will act as.

Nothing is stored: registrations, codes and tokens are HMAC-signed blobs under
the existing session secret. What makes reusing that secret safe is the `typ`
claim — a signature proves this application signed a blob, never what it was
signed *for*, so without a purpose a connector token would also be a valid
sign-in cookie. `session.read` now refuses any blob carrying `typ`, and both
directions are asserted.

### Two defects the tests caught, worth recording

**The path-placeholder pattern was `[a-z_]+`.** Every placeholder containing a
digit — `l3_id`, `l4_key`, `l1_key`, `si_id` — matched nothing, so the
placeholder stayed in the URL and its value went into the request body. Roughly
a third of the catalogue called the wrong path with the wrong shape and came
back "no such mapping row". The test meant to catch this passed **vacuously**:
it looped over what the pattern returned, which was nothing. It now counts the
braces in the path and compares, and a second test asserts one placeholder
reaches the URL rather than the body.

**A registration was a hash of its metadata.** A sealed blob is a pure function
of its claims, so registering the same client twice in one second returned the
same `client_id` — a client identifier that cannot distinguish one
installation's authorisation from another's. Registrations now carry a nonce.

### What was deliberately not exposed

Administration (roles, users, Scope Item deletion), synchronisation, imports and
file exports — rare, consequential, and better done where the whole screen is
visible.

### The choice recorded as the owner's

`decide_platform_link` and its six siblings let an agent approve linkage: the
act the entry above this one spent two days establishing belongs to a named
person. The ledger cannot tell whether the person weighed the evidence or the
model did — it records their address either way. The tool descriptions instruct
the model to put the evidence in front of the person instead of deciding for
them, which is guidance and not a guarantee. The product owner chose this
knowing it. Withdrawing it costs seven deletions from one list in
`backend/app/mcp/tools.py`.

| Check | Result |
|---|---|
| Contract tests | **277 passed** (250 before, 27 added) |
| `docs/openapi.json` after the change | **byte-identical** — the connector's routes are `include_in_schema=False`; the API contract is unchanged |
| Database changes | **none** — no DDL, no migration, no new table |
| Terraform changes | **none** — same Cloud Run service, single default backend, and `ESTIMATOR_PUBLIC_URL`/`ESTIMATOR_SESSION_SECRET` already set for signing in |
| New runtime dependency | `httpx` — the transport the in-process dispatch uses |
| Setup instructions | `docs/MCP_CONNECTOR.md` |

### QA before the PR: installed and driven by a real client (2026-09-08)

Asked for: QA the connector first, and make sure it can be installed in Claude
and everything done from there. Done against a live local server with the
**official MCP Python SDK 2.2.0 as the client**. Its own `OAuthClientProvider`
discovered the server from the 401 challenge, fetched both metadata documents,
registered dynamically, built a PKCE-S256 authorisation URL (with the RFC 8707
`resource`), exchanged the code and opened a session at protocol `2025-06-18`
— unaided. The consent page was driven once in real Chromium and lands on
`https://claude.ai/api/mcp/auth_callback` with state round-tripped.

Then the tools, live: `whoami` is the person who consented; search, item,
capabilities; a role refusal that flips to success the instant `ADMIN` is
granted in the database on the **same token**; an estimate built end to end
with the override-without-reason rule refused by the database; the audit row
under the person's address; the refresh grant on the wire with no browser leg.
Full transcript and wire log: `docs/QA_REPORT_2026-09-08_MCP.md`.

Added as a result:

- **`tests/test_mcp_catalogue_walk.py`** — every one of the 38 tools called
  through `/mcp` with real identifiers, each asserted to succeed. The test the
  placeholder defect needed.
- **`qa/mcp/`** — the live harness (SDK client, browser leg, wire capture),
  parameterised for a deployed environment; `mcp` added to the test extras.
- The docs said 33 tools; the catalogue has 38. Corrected.

One finding recorded as client policy, not a server fault: the SDK refreshes a
token it *knows* has expired and re-authorises through the browser on a bare
401. Both recover.

| Check | Result |
|---|---|
| Live SDK run — 16 steps, all passing | PASSED |
| Catalogue walk — 38 of 38 tools succeed through `/mcp` | PASSED |
| Contract suite after the walk was added | **278 passed** (277 + the catalogue walk), 2 min 40 s |

---

## The connector's icon (2026-09-08, v1.13.1)

Reported by the product owner after connecting Claude to Development: it
connects, but shows no logo.

Two causes, both on this side. `serverInfo` in the `initialize` reply carried a
name and a title and nothing a client could draw — the MCP specification's
`icons` field was not published. And `/favicon.ico`, the conventional name any
fetcher asks the origin for, fell through to the SPA catch-all and was answered
with the welcome page: HTML, status 200, and no icon.

Fixed with the mark the interface already uses (`brand/zennify-mark.png`,
399×400, 10 KB). `serverInfo` now carries `description`, `websiteUrl` and
`icons` — the mark inline as a data URI, so a client can draw it without
fetching from an origin it may not be able to reach, and by URL for clients
that prefer one. `/favicon.ico` serves the same PNG with an image content
type, registered ahead of the catch-all. No API, database or Terraform change.

CI caught the first version of this. The favicon route sat inside the
`if FRONTEND_DIST.exists()` block, and the contract tests in CI run **before**
the interface is built — so there was no bundle, no route, and a 404 where the
test expected an image. Locally the bundle was present and the test passed.
The mark now resolves through `app/brand.py` (built bundle first, source tree
second), the route lives outside the bundle-only block, and the tests were
re-run with `frontend/dist` hidden to reproduce CI's condition before pushing.

| Check | Result |
|---|---|
| `test_mcp.py` (two added: the icon in `serverInfo`, `/favicon.ico` is an image) + catalogue walk | 30 passed |
| Whole contract suite | **280 passed** |

---

## The admin console audit, and three cloud-only defects (2026-09-08, v1.14.0)

Asked for: audit every function of the admin console before deploying;
Reference Synchronisation is not working; Administrators must be able to
delete Scope Items; one merge and one build. Full audit:
`docs/ADMIN_AUDIT_2026-09-08.md`.

Nine areas audited three ways: the route contract (76 interface calls, every
one with a route), the contract and acceptance suites, and a trace of every
construct that behaves differently on Cloud Run than locally. Seven areas are
working. Two were not, and a third defect outside the console was found by the
same lens. All three share one shape: **works locally, fails in the cloud** —
which is why no test had caught them.

1. **Reference Synchronisation could not work in the cloud.** The trigger ran
   in process as the API's database user, which is not a member of
   `estimator_sync` (the gate grants that to the jobs' user only), so
   `SET ROLE` was refused — and it read the Pillar files baked into the image,
   so it could never have loaded a new release anyway. It now executes the
   `estimator-catalogue-sync` job, which reads the sources bucket as the jobs
   account: the same job the weekly schedule runs. In process locally.
2. **A job's output made Scope Items undeletable.** Usage statistics and
   pattern changes counted as history, so every retired item (the nightly job
   records `GSIM_ITEM_RETIRED` for each) and every item whose estimate had been
   deleted was permanently undeletable, with a refusal naming "the usage
   statistics job". Derived rows now go with the item; a decided pattern
   change still blocks.
3. **Exports and uploads went to the container's own disk.** The service set
   no `ESTIMATOR_STORAGE_DIR` and mounted nothing. It now mounts the two
   buckets that already existed for it.

No DDL, no migration; one bootstrap grant; Terraform for the job permission,
the environment and the mounts. One thing the owner does once: copy the
source files into the sources bucket (the audit's last section).

### The merge gate (2026-09-08)

Before merging, the branch was driven as it will ship: the interface built, a
live server, the **official MCP SDK as the client**, and the admin console
exercised over HTTP. Twenty-one checks, and they found a fourth defect.

**The connector, clean and with its logo.** The SDK completed discovery,
registration, PKCE and the token exchange unaided and opened a session at
protocol 2025-06-18. `serverInfo` carries two icons — one inline as a data URI,
**byte-identical to the file the interface uses in its own tab**, and one by
URL that serves a PNG — plus a description and a website. `/favicon.ico`
answers with the 399×400 PNG, not the welcome page. All 38 tools are offered,
every one with a description and an object schema, the 13 writers marked as
writers. A tool acts as the person who consented.

**The admin console.** All thirteen areas answer for an Administrator and all
thirteen refuse a person with no role. The synchronisation trigger records its
run where the screen reads it and audits who asked. A Scope Item carrying a
job's own figures shows nothing blocking, deletes, takes its derived rows with
it, and leaves the record of what went; an item carrying a **decided** pattern
change is still refused, named.

**Finding 4, found here and fixed here:** with the job configured, a failure to
reach Cloud Run answered a bare 500 — `google.auth.default()` raises without
credentials and nothing wrapped it. It is now a named 502,
`SYNC_JOB_UNREACHABLE`, verified live against a server configured as the cloud
is.

| Check | Result |
|---|---|
| `make db-gate` on a fresh database — migrations 0001–0010, bootstrap with the new grant, seed, `validation.sql`, grant probes | PASSED |
| Contract tests, on that fresh database | **288 passed** (280 before; two deletion tests and six trigger tests added) |
| Acceptance suite (fresh local server, real Chromium) | **33 passed** |
| Frontend type-check | clean |
| `docs/openapi.json` | identical |
| Terraform | edited by hand, brace-balanced; `terraform validate` runs at release (no Terraform in the sandbox) |

One lesson recorded for the next person: the acceptance suite **commits** to the database it runs against — it approves every seeded bridge through the review API — so a contract run after it fails by the dozen. CI runs them in the right order on a fresh database; locally, rebuild through the gate first.

---

## Deleting a Scope Item, made findable (2026-09-08, v1.15.0)

The product owner asked five times, across two days, for a way to delete a
Scope Item. It existed the whole time — audited, recording the thirteen
fields, covered by AC-020 — and v1.14.0 had already removed the defect that
made the nightly job's own figures block it. What did not exist was any way to
FIND it.

`admincheck` against Development settled it: **299 of 388 items could be
deleted**, and the eight the diagnostic sampled — SI-AGF-001 to 008, the first
page of an alphabetical list — had every one been used in an estimate, so
every one was correctly refused. Opening items from the top of the list and
finding no delete button was not a fault. It was the shape of the data meeting
a screen that made you open items one at a time to learn anything.

So the list now answers the question it was being asked:

- **a Removal column on every row** — "can be deleted", or "retire only" naming
  what holds it: used in estimates, named in the estimate journal, matched by
  an import, published from a candidate, a decided pattern change;
- **a filter** — Any removal / Can be deleted / Must be retired — so the 299
  are one click away instead of 388 individual openings;
- **the library screen says removal is not done there**, in its own paragraph
  rather than trailing grey text, and links to the screen that does it.

One rule worth knowing, surfaced by the same data. `SI-AGF-008` has no
estimate lines and no statistics, but one row in `insight.estimate_event`:
somebody put it in an estimate and took it out again. That journal is
append-only by design and the application role holds INSERT and nothing else,
so the row cannot be removed and the item can never be deleted — only retired.
The column now says so on the row instead of leaving it to be discovered.

| Check | Result |
|---|---|
| Scope Item maintenance suite | 50 passed (four added) |
| The column is a promise, and it is kept | an item the list calls deletable deletes; one it calls undeletable is refused 409 |
| The two halves account for every item | `deletable=true` + `deletable=false` = the full total |
| Frontend type-check | clean |

---

## The custom Scope Item form, laid out so it can be filled in (2026-09-08, v1.15.0)

Reported with a screenshot: the Description box was cut to a sliver and the
Assumptions field sat on top of it. The form was not merely ugly, it was hard
to complete.

The cause was one line of CSS doing the opposite of what it intended.
`.custom-form` is a column flex container with `overflow-y: auto`, meant to
scroll when the form is taller than the panel. But every flex child defaults to
`flex-shrink: 1`, so the browser had a cheaper option than scrolling: squeeze
the children. It took the height out of the one element that would give it —
the textarea — until it collapsed under the field below. The scrollbar the
author wanted never appeared, because nothing ever overflowed.

Three faults, all in `frontend/src/styles.css`, no markup changed:

- **nothing may shrink** — `.custom-form > * { flex-shrink: 0 }`, so the
  container scrolls as designed and the textarea keeps its height
  (`min-height: 62px`, resizable vertically, the line-height of prose);
- **paired controls share the width** — `.custom-form .two > *` had no
  `flex: 1`, unlike the equivalent rule in every other form in the
  application, so Platform and Role sized themselves by their content and the
  row read as two mismatched offcuts. Same for `.three`, and for the
  Quantity / Hours row, whose stacked label-and-field columns are now genuine
  columns rather than inline text that happened to wrap;
- **one vertical rhythm** — the gap was 7px in the container, 10px in the
  factor row and an extra `margin-bottom: 10px` on that row fighting the gap,
  which left a double-sized hole in one place and none in another. Gaps are
  10px throughout; a section label now sits nearer its own control (6px) than
  to the group above it (16px), so the three sections group visually without
  needing rules or boxes.

| Check | Result |
|---|---|
| Frontend build, type-checked | built |
| Markup | unchanged — every `data-testid` in the form is where it was |
| Contract suite (unaffected, CSS-only change) | 292 passed at `9081f0c` |

---

## An item is an item, whatever put it there (2026-09-08, v1.16.0)

The product owner asked why Scope Items added through the application could not
be deleted while the workbook's own items could, and told us to take the Removal
column off the list: *"all scope items can be deleted or retired, whether added
by an admin or from the original scope items library; they are all the same"*.

Both halves were right, and the first was a defect this log has to name plainly.

### The rule was inverted

`govern.publish_candidate` does two things when a candidate is published
(`schema.sql:788`, `:790`): it sets `scope_item_candidate.published_si_id` and
inserts a `govern.publication_event`. Both were in `BLOCKERS`. So every item an
Administrator added through the application was undeletable **from the instant
it existed** — not after use, at birth — while the 387 workbook items, having no
candidate, deleted freely. The rule read: *an item may be deleted unless it was
created here.*

The principle behind it — a deletion must not rewrite what happened — was right
and applied to the wrong rows. A publication event and its candidate are the
item's own birth certificate; refusing on them says "you may not delete this
because it exists", which is circular.

### What the database always allowed

Checking rather than assuming turned up that the schema was built for this. Of
the six blockers, five were the API's invention:

| Blocker | What the database actually says |
|---|---|
| `estimate_events` | **no foreign key at all** — `insight.estimate_event.si_id` is plain text; the journal is unharmed and goes on saying what it said |
| `import_rows` | `matched_si_id` is nullable — the row stays, and stops naming the item |
| `candidates` | `published_si_id` is nullable — the candidate keeps its record |
| `pattern_changes_decided` | `si_id` is nullable; a pattern change is an observation *about* the item and says nothing without it, so it leaves with it |
| `publication_events` | `si_id` is `NOT NULL`, so this row alone cannot stay — its content is carried into `scope_item_deletion.removed_linkage` first, under `published_from` |

No migration, no DDL, no grant change: `estimator_app` already holds
UPDATE/DELETE across `estimate` and `govern` (`roles.sql:29`).

### The one refusal left, and how narrow it really is

`estimate_line` carries `CONSTRAINT line_gsim_needs_si (line_kind = 'CUSTOM' OR
si_id IS NOT NULL)`. A **library** line must name its Scope Item, so an item
someone has put into an estimate is retired rather than deleted — retirement
keeps the row and the estimate goes on resolving.

A **custom** line is not that, and this mattered: publishing a candidate
back-fills `si_id` onto the custom line it came from and leaves `line_kind`
CUSTOM, which the constraint permits with no `si_id` at all. Without allowing for
that, an Administrator still could not delete the item they had just added —
the line that proposed it was holding it. The blocker now counts library lines
only, and a custom line's reference is released with the estimate untouched: it
keeps the snapshot it always had.

### The Removal column is gone

It was added the same day to answer "can this be deleted?" for all 388 rows —
but it existed to work around a rule that refused most items for the wrong
reason. With the rule corrected the answer is the same for nearly every row, and
the item's own delete control says the rest where it matters. The column, the
Any / Can be deleted / Must be retired filter, the `deletable` query parameter
and the two computed row fields are all removed, and the GSIM library screen no
longer promises a column that is not there.

| Check | Result |
|---|---|
| `make db-gate` on a fresh database | PASSED |
| Contract suite | 292 passed |
| Scope Item maintenance suite | 50 passed |
| An item published from a candidate deletes | asserted end to end, including that the estimate keeps its line and its snapshot |
| A library line still refuses, by name | asserted (409 `SCOPE_ITEM_IN_USE`) |
| A stale `?deletable=false` link cannot silently narrow the list | asserted |
| Acceptance suite (AC-001..030) | 33 passed |
| `docs/openapi.json` | regenerated — 75 paths, 20-line diff |
| Frontend build, type-checked | built |

One honest note on the acceptance run: AC-028 failed once, on the first full
pass, then passed in isolation and passed again on a full re-run from a fresh
database. It exercises the custom-line form, which this change does not touch.
It is recorded here as observed rather than explained away — it was not
root-caused.

---

## The catalogue reference links, measured rather than assumed (2026-09-08, v1.16.0)

The product owner reported that the reference links answer 404. Confirmed by
them on both forms of the same address; this records what was established and
what deliberately was NOT done.

### What the links are, and why the catalogue's own links are fine

`reference_url` is `[SOURCE]` data — four columns of the Pillar workbooks (Tab4
L3, Tab5 L4, Tab10 offerings, Tab12 matrix), copied verbatim by the loader. The
whole interface renders exactly **two** anchors, and only one is data-driven:
`CapabilityReview.tsx`, for **L4 feature rows only**. The Capability Catalogue
screen renders no external link at all — its links are in-app navigation, which
is why they never fail. The two were never the same population.

Ruled out by measurement, not by argument:

| Suspicion | Finding |
|---|---|
| Malformed or scheme-less addresses becoming relative links our own router answers | all 13,211 are absolute, no whitespace, none empty |
| The application 404ing the page itself | it cannot — `/{path:path}` falls back to the front door; only unknown `/api/*` returns 404 |
| A per-feature reference gone stale one at a time | 13,211 rows share **382 distinct addresses**; 100 are `help.salesforce.com/s/articleView`, covering 3,422 L4 rows |

So one dead address takes out hundreds of rows at once, which is why it looked
like every link was broken.

### `type=5` removed

The interface appended `type=5` to every Salesforce Help `articleView` address
before opening it, on the reasoning that Salesforce's own site links that way
(recorded above under Stage F, §6). **Nobody ever measured whether the result
resolved.** Both forms answer 404, so the append bought nothing and cost
something real: the address opened differed from the address displayed, which is
precisely the wrong property when the question is why a link is dead. The link
now opens exactly what it shows.

### `qa/links/check_reference_links.py`

Correcting a `Reference_URL` means editing a workbook pinned in
`SHA256SUMS.txt`, so the correction has to rest on evidence. This checks every
distinct address — HEAD then GET, because a good many documentation sites answer
405 to HEAD and serve the page to GET — and reports the status, the redirect
target, and **how many catalogue rows depend on it**, so a dead address is ranked
by what it costs. It reads the workbooks, not the database, so it needs no Cloud
SQL connection. It writes nothing back.

A status of `0` is not a 404: the `note` column carries `ProxyError` and the
like, so an environment with restricted egress cannot be mistaken for a dead
web. That is not hypothetical — it is this sandbox, which denies every external
host, and is why the run itself is somebody else's to make.

### What was NOT done, and why

**The source workbooks were not edited.** Three reasons, each sufficient:

1. **Nothing could be verified here.** The build environment's proxy refuses
   every outbound host (403 on CONNECT, confirmed against four vendors). Not one
   address was fetched.
2. **Replacement addresses would have been invented.** There is no upstream to
   re-derive them from — `_R1_Source_Reference` is a v5.0 to v7.1 rename map and
   carries no URLs. Writing 100 Salesforce Help addresses from memory is exactly
   what CLAUDE.md forbids, and unverifiable besides.
3. **A checksum would have broken.** All seven sources are pinned and verified
   on every seed; CLAUDE.md says stop and ask.

The governed path is a new version of the Pillar workbook with its checksum
recorded, ingested through Reference Synchronisation — which exists for exactly
this and carries reviewed bridges forward.

### Separately: 1,010 addresses nothing can reach

`reference_url` is returned by one query in the entire backend. The 143 on
`capref.l3_platform`, 13 on `offref.productised_offering` and 854 on
`offref.offering_l2_link` are stored, loaded and shown nowhere. Every offering
carries a reference URL that no screen has ever displayed. Recorded as a
finding; no change made.

| Check | Result |
|---|---|
| Contract suite | 292 passed |
| Acceptance suite | 33 passed |
| Checker harvests the real workbooks | 382 addresses, 13,330 rows, 56 hosts |
| Checker runs end to end | verified; reports `ProxyError`, not a false 404 |
| Frontend build, type-checked | built |

---

## The reference links, measured — and two things I had wrong (2026-09-08, v1.16.0)

The run happened, in Cloud Shell, against the real web. It corrected the
previous section and it corrected the tool that produced it.

### The first tool run manufactured 40% of its own findings

It reported **82 dead addresses covering 3,544 catalogue rows**. Every
ncino.com address came back `429` — because eight workers were hitting one host
at once — and Tableau, Collibra and developer.salesforce.com came back `403`
because they refuse an automated client. Neither is a missing page. Roughly
1,424 of those rows were the checker's own doing, and correcting a
checksum-verified workbook against that list would have rewritten addresses that
work.

Fixed: three verdicts, `DEAD` meaning `404`/`410` **and nothing else**; one
address at a time per host, parallel only across hosts; `429` retried honouring
`Retry-After` and still never called dead.

### The premise this whole investigation started from was false

`Salesforce Help (100 addresses): OK 100.`

This log said, under Stage F §6, that the catalogue's Salesforce Help addresses
were "the form Salesforce has since retired". The interface repeated it in a
comment and appended `type=5` on the strength of it. **Nobody measured it, and
it was wrong.** All 100 answer, and they cover 3,422 L4 rows — the largest block
of references in the catalogue, and it is healthy.

The rot is in vendor **marketing** pages, which get reorganised far more often
than documentation:

| Catalogue rows | Address |
|---:|---|
| 315 | `salesforce.com/industries/banking/` |
| 172 | `salesforce.com/industries/wealth-management/` |
| 111 | `salesforce.com/data-cloud/overview/` |
| 300 | three Slack help articles |
| 101 | `salesforce.com/financial-services/overview/` |

**45 addresses are genuinely gone (404), covering 1,887 catalogue rows** —
14% of the 13,330. 300 addresses covering 9,786 rows are fine. 37 addresses
covering 1,657 rows remain unestablished: the ncino `429`s and the vendor
`403`s, which need a person with a browser, not a rewrite.

One of the dead is ours: `www.zennify.com/post-merger-integration/`, 8 rows.

### Soft 404s, because a status code is not an answer

The product owner, in a browser, saw "not found" on a Salesforce Help address
the checker called `OK`. Both can be true: a JavaScript-rendered site answers
`200` with a shell and decides in the browser. So the checker now fetches one
deliberately nonsensical address per host, and any real page that comes back the
same size as a page that cannot exist is demoted to `UNVERIFIED` with the reason
stated. The control costs one request per host, not one per address.

Until that runs, `OK 100` for Salesforce Help is a status code, not a verdict.

### Still not done: the source workbooks are unedited

Now 45 addresses rather than a guess, but the blocking reason has not moved —
**replacement addresses cannot be invented, and nothing can be verified from the
build environment**, whose proxy refuses every outbound host. The checker now
also writes a locations CSV: every cell in the four workbooks holding a dead
address, by workbook, sheet, column and row, so the correction is mechanical
once the replacements come from someone who can open a browser.

| Check | Result |
|---|---|
| Distinct addresses measured | 382 across 56 hosts, covering 13,330 rows |
| Reachable | 300 addresses, 9,786 rows |
| Gone (404/410) | 45 addresses, 1,887 rows |
| Not established (403/429/transport) | 37 addresses, 1,657 rows |
| Salesforce Help | 100 of 100 answer — the opposite of what this log claimed |
| Frontend build, type-checked | built |

---

## The reference links are removed from the interface (2026-09-08, v1.16.0)

The product owner's decision, on the measurement: *"I need all the links in the
app removed because they are all dead and it would be inaccurate to have them
in the app."*

The interface now renders **no catalogue reference link**. `CapabilityReview`'s
L4 evidence rows used to carry one, labelled "source reference (may have moved)",
and it was the only data-driven external address anywhere in the application.
The customization level, which shared that line, keeps its own.

The reasoning is a judgement about accuracy rather than tidiness. A link shown
beside a feature reads as evidence for it. 45 addresses answer 404 outright,
covering 1,887 catalogue rows, and a rendered check put every Salesforce Help
address — 100 of them, 3,456 rows — in the same condition. An address that reads
as a citation and resolves to nothing is worse than no address: it asserts a
provenance the reader cannot check and would find missing if they did.

**Nothing was deleted.** `Reference_URL` remains in all four Pillar workbooks and
in `capref` and `offref`; the loader, the synchronisation job and `validation.sql`
are untouched; no checksum moved. Only the rendering is gone, and restoring it is
a small change to one component whenever the addresses are corrected. The
measurement tools stay in `qa/links/` — they are how anyone would know the
addresses had been corrected rather than assume it.

One consequence worth stating: `reference_url` is now returned by the API and
displayed nowhere, joining the 1,010 addresses on `l3_platform`,
`productised_offering` and `offering_l2_link` that were never surfaced in the
first place. The API contract is deliberately left alone — the field costs
nothing to carry and removing it would be a breaking change for a connector that
may already read it.

| Check | Result |
|---|---|
| `make db-gate` on a fresh database | PASSED |
| Contract suite | 292 passed |
| Acceptance suite | 33 passed |
| Anchors rendering an external address, application-wide | **0** (sign-out, an internal route, is the only `<a>` left) |
| Frontend build, type-checked | built |
| Source workbooks, checksums, seed, sync | untouched |

---

## "Not permitted" — a grant that never left the repository (2026-09-08, v1.16.1)

Reported: *"i tried deleting a scope item but it says not permitted yet i am the
admin."* The roles were never the problem. This is the root cause of the whole
deletion complaint, and it sat underneath every explanation given for it.

### What the message actually was

`errors.py:100` maps `psycopg.errors.InsufficientPrivilege` to
403 **"Not permitted."** A roles refusal says something else entirely — "Your
roles do not permit this action" (`identity.py:215`). So the message was the
DATABASE role being refused, not the person.

Proved rather than argued, locally:

```
REVOKE DELETE ON insight.scope_item_usage_stats … FROM estimator_app;
SET ROLE estimator_app;
DELETE FROM insight.scope_item_usage_stats WHERE si_id = 'SI-PERS-028';
ERROR:  permission denied for table scope_item_usage_stats
```

and with the grant restored, `DELETE 0`. **Note the zero.** The statement runs
on every deletion whether or not any row matches, and PostgreSQL checks the
privilege when the statement runs. So this refused EVERY Scope Item — including
all 299 the diagnostic reported as deletable.

### Why the grant was missing

v1.14.0 added, correctly:

```sql
GRANT DELETE ON insight.scope_item_usage_stats, insight.scope_item_cooccurrence,
                insight.pattern_change TO estimator_app;
```

to `db/bootstrap/roles.sql` — and stopped there. **`release.sh` builds the image
and runs `terraform apply`; neither touches the database.** `make bootstrap` is
what applies roles.sql, and it runs only inside the gate, which begins with
`db-fresh` and therefore can never be pointed at an environment holding data.

So the grant existed in the repository, in CI, and in every local database, and
did not exist in Development. Three releases shipped code that assumed it. The
v1.14.0 entry in this log called the defect fixed; it was fixed in the source
and not in the environment, and that distinction was never checked.

### `infra/scripts/apply_grants.sh`

Applies `roles.sql` to a deployed environment through the in-VPC gate job, then
proves the privileges with `has_table_privilege` and prints the answer. The file
travels in the image, so the SQL never passes through `--args` — which matters,
because roles.sql is full of `$$` blocks that gcloud's `^~^` split and the local
shell would both mangle.

roles.sql is safe to re-apply to a live database: guarded `CREATE ROLE`, then
nothing but GRANT and REVOKE. No schema change, no data touched.

### The QA harness stopped choosing what to check

`qa/infra/check_scripts.py` audited a hardcoded list of four scripts. It exists
because three broken diagnostics reached the product owner — and a new script
would have escaped it in silence, which is the same failure one level up. It now
**discovers** every script in `infra/scripts/` that hands `--args` to a job.

Doing that surfaced three of its own false alarms, all fixed:

| Reported | Actually |
|---|---|
| `approve_seeded_bridges.sh`: `$` in SQL, unquoted `$SQL`, 5 args not 3 | it is the `psql` form, not `sh -c`; its `\$do\$` are escaped and `$REVIEWER` is deliberate. The harness routed on the wrong signal — now it routes on what the container is told to run |
| `dbcheck.sh`: "SQL blocks lift out of the script" | it writes its statement straight into `--args`; there is nothing to lift. Only a script that REFERS to a block needs one |
| `apply_grants.sh`: a shell variable in the payload | genuine, and mine — a constant path held in `$ROLES` that the local shell would expand before gcloud saw it. Inlined |

A `-c` form script is checked but deliberately never executed: running
`approve_seeded_bridges.sh` to test it would approve the linkage.

| Check | Result |
|---|---|
| The failure reproduced, and the fix verified, at SQL level | `permission denied` → `DELETE 0` |
| `qa/infra/check_scripts.py` | 75 checks, 7 scripts, ALL PASSED |
| `apply_grants.sh` applies roles.sql to a real database | verified by the harness, not asserted |
| Contract suite | 292 passed |

### Applied to Development, and the recurrence closed

The grant landed: `insight.scope_item_usage_stats`, `insight.scope_item_cooccurrence`
and `insight.pattern_change` all report `app_can_delete = t`, both job executions
exited 0, and 22 statements ran.

Two things fixed on the strength of that run:

- **The output came out upside down.** `gcloud logging read` returns newest
  first, so the verification table printed above its own header and below the
  GRANTs that produced it. Piped through `tac`.
- **`release.sh` now says when grants are outstanding.** The image tag carries
  the commit, so the script reads what the environment was running *before* the
  apply, resolves that tag to a commit, and diffs `db/bootstrap/roles.sql`
  against it. If the file moved, the release ends with the command to run and
  what happens if you do not. Tested against the real history: it fires on
  v1.13→v1.14.0, the release that introduced the grant, and stays silent on
  v1.14.0→v1.15.0, which did not touch the file. Where the previous tag cannot
  be resolved to a commit it says the check did not happen, rather than implying
  it passed.

**Confirmed by the product owner on Development: the delete works.** That closes
the complaint this session opened with — "all scope items do not have the delete
button completely, even when you give a reason" — and it is worth being straight
about how long the wrong answer survived. It was explained three times before
the cause was found: first as the shape of the data (299 of 388 deletable, and
the first page happened to be items that had all been used), then as an inverted
rule that refused every item created through the application. Both were real and
both were fixed. Neither was why the button did nothing, because underneath them
the database was refusing the statement outright and the API was reporting that
as 403 "Not permitted." — a message about roles, for a failure that had nothing
to do with roles.

The lesson worth keeping is not about grants. It is that the error text named
the wrong subject, and every explanation built on top of it inherited the
mistake. `errors.py` maps `InsufficientPrivilege` to "Not permitted.", which
reads as a statement about the person; it is a statement about the connection.

---

## The connector logo: nothing to fix here (2026-09-08)

Reported: the connector shows no logo in Claude, while the same server shows its
logo in another MCP client. Investigated, and the answer is that **this server is
already doing everything there is to do.**

Verified on the running application:

| Surface | Result |
|---|---|
| `GET /favicon.ico` | 200, `image/png`, 10,238 bytes |
| `GET /brand/zennify-mark.png` | 200, `image/png`, 10,238 bytes |
| `serverInfo.icons[0]` | `image/png` 399x400, a base64 data URI |
| `serverInfo.icons[1]` | `image/png` 399x400, an absolute URL |

**claude.ai shows a generic globe for every custom connector and reads none of
it.** `anthropics/claude-ai-mcp#152` is open, and its reporter tested and ruled
out all four routes — icons with a URL, icons with a data URI, a favicon at
`/favicon.ico` or `/favicon.png`, and `<link rel="icon">` for favicon discovery.
Only Anthropic's own first-party connectors carry a branded icon, configured on
their side. There is no documented workaround.

Other clients DO read `serverInfo.icons` (SEP-973, spec 2025-11-25) and show the
mark, which is exactly the difference reported.

**A correction to this log.** The v1.13.x entry treated the missing logo as
fixed by resolving `/favicon.ico` through `app/brand.py`. That change was worth
making on its own — the icon no longer depends on the interface having been
built, which the contract tests in CI need — but it could not have fixed the
connector card, because the client does not read a favicon either. Saying it was
fixed was wrong.

No code change. `_icons()` now carries the finding and the issue number so the
next person does not investigate it a third time; when the client starts reading
the field, this already answers it. MCP suite: 29 passed.

---

## The console release: the line editor, the export, the import and the administration layer (2026-09-15, v1.17.0)

The QA pass the product owner asked for found two defects in the estimate
workspace and three gaps behind them; the plan that followed (PLAN.md §19) was
approved with four decisions, and this release carries all of it. The order of
authority did not move: `schema.sql` is untouched, migration `0011` adds tables
and one view, and every rule in CLAUDE.md still holds.

### The two defects (PLAN.md §19.1, D1 and D2)

**D1 — Proceed after lines were created failed.** The workspace sent an empty
settings body when nothing had changed, and the settings model required every
field, so the API answered a list-shaped 422 the interface could not render.
`SettingsUpdate` is now all-optional with a partial UPDATE, the validation
handler answers `{code: "VALIDATION", rule, fields}`, and the workspace saves
lines and settings in one pass, waits for the reload, and only then discards
the working state. AC-031 holds the reproduction.

**D2 — an adjusted line never showed its adjustment.** The "Use library hours"
control did nothing the line could not do itself and is gone. A line is now
edited in place — tier, quantity, hours override with its reason, assumptions —
staged with Apply, saved with "Save this line" or with the whole estimate, and
the scope bar shows library hours against working hours with the arithmetic
beside each line. AC-028 and AC-032 check the display against the figures.

**Estimates belong to their owner.** Every write to an estimate — lines,
settings, archive, delete — is the owner's alone; an Administrator reads. This
is the decision recorded in §19.7 and it is enforced in `_estimate_for(write=True)`.

### The Excel export (§19.4)

The workbook carries the full Scope Item description, no Story column, one
primary offering per line, sized and wrapped columns, a frozen header, an
autofilter, a totals row that is both a formula and the calculated figure, and
Summary and Phases sheets. The test compares the description cell with the API.

### Migration 0011 and the roles (§19.2, S19–S25)

`govern.scope_item_import` and `_row` hold a staged spreadsheet; the candidate
table gains `import_id` and `import_row_no`; `govern.job_run` is the register
every job writes to; `auth.db_access_request` records who asked for a database
login; `mapping.v_console_overview` is the overview in one SELECT. Grants are
guarded on role existence because migrations run before `roles.sql` on a fresh
database. `estimator_superuser` is the READ_WRITE level for a person: every
schema readable, gsim/mapping/estimate/govern/auth writable, and never the audit
ledger, the insight events, a deletion record or the catalogue projections.
`verify_grants.sql` G10–G14 prove each of those.

### The import (§19.3)

A spreadsheet's columns are matched to the thirteen fields by name through a
synonym table; an ambiguous header stays unmapped for the person to place. Every
row is checked the way the form checks one — required fields, known Platform
and Role, monotonic hours, a binding inside the legal set, duplicates against
the master, the candidates and the file itself — and a blank cell stays blank.
Commit makes SUBMITTED candidates, one audit row each, and a job run; nothing
reaches the master without a person under Candidates. This is the decision the
product owner made: autopopulate, then wait for review. The connector has the
same pipeline as `import_scope_items` (JSON rows, source CONNECTOR).

### The console (§19.5) and the channel

Seventeen screens under `/admin` in six sections, one shell with a status
strip, one component set (`frontend/src/console/components.tsx`). New this
release: Overview, Import from spreadsheet, All estimates (read-only), Files,
Database access, Database console, Jobs, Health, Connector. Rebuilt: Candidates
(paged, searchable, bulk approve and publish), Capability Mapping Review (bulk
decisions), Offering Mapping Review (an offering picker instead of a typed
identifier), Audit (channel filter). Every audit row now carries the channel it
came through — browser, connector or job — via a request header the connector
dispatcher sets and a contextvar `record_audit` reads.

The database access screen records a request; it can be marked applied only
when `pg_auth_members` agrees, which is what AC-035 checks. The console screen
links Cloud SQL Studio and shows the Auth Proxy commands — the product owner's
choice over a public address — and the grants as the database reports them.

### Eleven connector tools

`propose_scope_item`, `import_scope_items`, `list_candidates`,
`review_candidate`, `publish_candidate`, `get_scope_item_admin`,
`set_scope_item_mapping`, `set_scope_item_classification`,
`set_scope_item_lifecycle`, `console_overview`, `data_quality_view` — 49 in
all, each an ordinary request through the application as the person who
authorised it. The catalogue walk test exercises every one.

### Infrastructure and cost (Stage G, PLAN.md §19.9)

The service gains a startup probe on `GET /healthz` and the four names the
console builds links and job runs from; the API account may list the sources
bucket and run the two console jobs. `database_users` makes each named address
a Cloud SQL IAM user with the two project bindings, and the gate job grants the
in-database level from the same map through `db/bootstrap/apply_db_users.sh`
— exercised locally: grant, change of level, removal, and the two service
accounts untouched. `apply_db_users.sh` and `db_access_check.sh` are the
operator's two commands between deploys.

Development moves to `db-g1-small` with `max_connections` 50 and is stopped
outside office hours by two Cloud Scheduler jobs patching the activation
policy directly through the Admin API; its job schedules move inside the
window; Terraform ignores the policy so an apply never restarts a stopped
instance. Staging and Production are unchanged. The load balancer stays.

`terraform fmt -check` passes on every file. `terraform validate` against the
provider schemas could not run here (the registry is unreachable from the
build container) and the apply has not been run: both are the Development
release's first step, and its gate log is recorded here when it happens.

### What CI found that the local gate could not (2026-09-15, PR #13)

The first CI run failed three job-register tests with `permission denied for
table job_run`, and the reason is the same shape as v1.16.1's "a grant that
never left the repository". Migration 0011 grants `estimator_sync` INSERT and
UPDATE on `govern.job_run`, guarded on the role existing — and on a fresh
**cluster** the roles do not exist when 0011 runs, because `roles.sql` creates
them after the migrations. Locally the roles are cluster-level and survive
`make db-fresh`, so every local gate saw the grant applied and passed. CI's
container is a new cluster and saw it skipped.

The fix is where the v1.16.1 lesson said grants live: `roles.sql` now carries
the sync role's job-register grant itself (guarded on the table existing), and
narrows the blanket grants back so the register is a record — the application
cannot delete a run and a READ_WRITE person reads it. `verify_grants.sql` G15
opens and closes a register row as the sync role, so the gate proves this on a
fresh cluster from now on. Reproduced locally by dropping the four roles
before the gate: the same three failures, then none.

**On deployment:** this release changes `roles.sql` (the superuser role, the
ledger grant, the job-register grant), so run `infra/scripts/apply_grants.sh
<project>` after the release, exactly as its header says.

### What changed in the tests

- Link lists are paged (default 500, at most 1,000); the acceptance fixture
  asks for 1,000 explicitly, as the review screens do.
- AC-034's Groups tile assertion is by shape: after the v7.2 synchronisation
  every Group awaits re-confirmation for the new release, and the AC-033 import
  publishes a new Group, so 0 / 73 is the true state at that point in the run.
- The settings audit test compares the detail without the `channel` key.

| Check | Result |
|---|---|
| `make db-gate` on a fresh database (15 grant probes, 0011 applied) | PASSED |
| `make db-gate` with the four roles dropped first (a fresh cluster, as CI) | PASSED, G15 included |
| Contract suite | 335 passed |
| Acceptance suite (AC-001..035, 38 tests) | 38 passed |
| Frontend build, type-checked | built |
| `make openapi-check` | 104 paths, matches the application |
| Screens, screenshot pass at 1440 and 390 px | reviewed; phone top bar corrected |
| `terraform fmt -check`, module and three stacks | passes |
| `terraform validate` with provider schemas; `terraform apply` to Development | **not run here** — first step of the Development release |
| `db/bootstrap/apply_db_users.sh` against the local database | grant, level change, revoke, service accounts untouched |
| Source workbooks, checksums, seed logic, `schema.sql` | untouched |

---

## v1.35.0 — the amendments approved in full, ties listed where an item is traced, export from a saved estimate (2026-10-07, PLAN.md §46)

The product owner's four instructions after the v1.34.0 report, all implemented:

- **Ties are listed.** An item the catalogue cannot separate between two offerings (28 FSC
  Platform items tied with Digital Account Opening) shows both wherever it is traced: the item
  endpoint and the Trace panel name the tied catalogue offerings, every estimate line carries the
  catalogue's candidates with the tied ones marked and the workspace line prints them. The line's
  offering of record stays the link; the sync score is untouched.
- **The 21 single-item amendments are approved.** The source CSV carries all 66 rows APPROVED by
  the owner; the seed now follows the source on an untouched PROPOSED row and never moves a
  reviewed one, so the approval reaches Development where the rows already exist. Pending
  worklist empty. Measured: the derivation names the offering of record uniquely for 169 of 257
  (65.8 %), leaves 84 tied with the record among them, names another for 0, reaches none for 4;
  the matrix reaches the record for 253 (98.4 %). Alignment accuracy SUPPORTED 253 / no
  sub-capability 4 / PARTIAL 0 / UNSUPPORTED 0.
- **Data products confirmed against the authoritative docx.** Its table lists 21 (18 plus three
  Foundation rows); the database carries exactly those 21 under Data Modernization. The "20" in the
  document's prose is its own inconsistency, reported, not acted on.
- **Export from a saved estimate.** No calculation run is required: a matching run is cited when
  one exists, otherwise the workbook prints the saved lines' own resolved hours, marked as working
  figures in the title block and the Summary, and records the export with no run. Review Flag and
  Adjustment Reason columns are written only when a line carries one; no blank columns.

| Gate | Result |
|---|---|
| `make db-gate` (0001–0024, validation.sql, grants) | PASSED (section-C offering figures re-pinned to 1,316 / 340 / 20 with the reason in `db/check_validation.py`) |
| `make seed` incl. `load_matrix_amendments.py` (66 approved; a second run changes nothing) | 66 APPROVED, 0 pending; a second run reports rows_after 66 and changes nothing; the DO UPDATE path verified on a database holding the 21 as PROPOSED |
| backend tests | 992 passed (fresh database) |
| `make openapi-check` | regenerated (version 1.35.0), matches |
| `make offering-gates` | all pass; ISOLATION CONFIRMED; traceability G1–G10 (approved: ALIGNED 253, UNMAPPED 4, GAP 25, N/A 105, TO_ALIGN 0); alignment A1–A4; SYNC CONFIRMED, score 100.0 % |
| frontend `tsc --noEmit` + build | pass |
| Playwright | 49 passed |

## v1.34.0 — the catalogue identifies the offering (2026-10-07, PLAN.md §45, migration 0024)

The product owner approved the analysis's proposal: make the matrix amendments (A), rank
tech-stack-first among the contracted offerings (B), and align the catalogue's offering list
with the productised offerings table — 8 offerings, Data Modernization's data products as
products under it (C), with `Productized_Offerings_GTM_Positioning_2.docx` authoritative.

**What changed.** The catalogue reference tables stay a verbatim projection of the workbook;
the amendments are governed rows beside them: `mapping.offering_matrix_amendment` (ADD |
REMOVE, rationale, supporting Scope Items, PROPOSED | APPROVED | REJECTED with reviewer),
seeded from the checksummed `handoff/sources/catalogue_amendments/matrix_amendments_2026-10-07.csv`
by `seed/load_matrix_amendments.py` (ON CONFLICT DO NOTHING; in `make seed` and the cloud
gate after the offering loader): 45 rows two or more items support arrive APPROVED with the
owner's review recorded, 21 single-item rows PROPOSED (`mapping.v_offering_matrix_amendments_pending`,
on Data Quality). `mapping.v_offering_matrix` is the effective matrix — the eight crosswalked
offerings' catalogue rows ∪ approved ADD − approved REMOVE. `mapping.v_scope_item_offering_derived`
is re-stated over it: candidates ranked by the item's Platform in the offering's tech stack,
then specificity-weighted overlap, then raw overlap; a tie at the top is MULTIPLE_CANDIDATES
on every tied row, never broken alphabetically. The rails, `v_rail_agreement` and the
alignment views read it unchanged; estimate lines keep following the mapping of record.

**Measured** (`catalogue_offering_analysis.py` §0, Development's approval state, 257
productised items of record): the derivation names the offering of record uniquely for
**164 (63.8 %)** — before, 68 (26.5 %) with an alphabetical pick among 13 offerings; **79**
tied at the top with the record among the tied (28 are FSC Platform items that DAO's matrix
also lists, both built on the FSC platform), **5** named another, **9** reached by none; the
effective matrix reaches the record for 240 (93.4 %, from 120). Per offering named uniquely:
PCE 95.3 %, CCM 73.1 %, DMOD 68.9 %, DAO 57.1 %, FSCP 24.5 % (the ties), AGW 15.0 %. The
ties and the 21 proposed rows are the catalogue steward's worklist, each with its evidence.
Data products: the docx lists 20 under Data Modernization, the offerings database carries
21 (`OFF-DMOD-D01`–`D21`, source set v5.5) — reported to the owner, not changed.

| Gate | Result |
|---|---|
| `make db-gate` (0001–0024, validation.sql, grants) | PASSED (validation gate: all checks true, 4 rejections fired; section-C offering figures re-pinned to 1,293 / 329 / 31 with the reason in `db/check_validation.py`) |
| `make seed` incl. `load_matrix_amendments.py` (66 rows, 45 approved / 21 proposed, idempotent) | 66 rows, 45 APPROVED / 21 PROPOSED; second run adds nothing; effective matrix 539 CATALOGUE + 45 AMENDMENT rows |
| backend tests | 990 passed (fresh database) |
| `make openapi-check` | regenerated (version 1.34.0), matches |
| `make offering-gates` (contract, relationship, isolation, traceability, alignment, line sync audit) | all pass; ISOLATION CONFIRMED (0024's objects allow-listed); traceability G1–G10 pass (approved: ALIGNED 240, TO_ALIGN 8, UNMAPPED 9, GAP 25, N/A 105); alignment A1–A4 pass; SYNC CONFIRMED, score 100.0 % |
| frontend `tsc --noEmit` + build | pass (no frontend change) |
| Playwright | 49 passed |

## v1.33.0 — the stable link: offering and capability from the mapping of record only (2026-10-07, PLAN.md §43)

The product owner, after reading an export: the offering filter is for finding
Scope Items, not for declaring what a deal is sold as; whichever rail found an
item, the line must carry the same offering and capability; the GSIM is the only
source of hours; the database must be in complete sync.

**Gone:** the deal-offerings header and lead offering, the "not among this
deal's offerings" qualifier, the lead-dependent Enabling / Delivery services /
Unallocated rows. **Now:** a line resolves OF_RECORD to its item's primary
approved offering and capability (OVERRIDE with a reason above it; delivery
service, gap and enabling as their own rows), its attribution and
sub-capabilities follow the rails, and `offering.v_line_sync_violations` (0023)
must stay empty — the deploy gate checks it after the repair step, the
relationship gate asserts it, the console counts it. Catalogue decisions
re-freeze editable lines' sub-capabilities. Hours: `dq.v_lines_behind_the_master`
lists an editable line whose library hours are not its item's.

**Verified over the whole population** (`qa/offering_map/line_sync_audit.py`, report
`docs/qa/2026-10-07_sync/line_sync_audit.md`): all 387 published Scope Items found
by the Platform rail, 375 by the Capability rail (the 11 change-management delivery
services and the one item without a capability have no sub-capability to be listed
under), 257 by the Offering rail (the productised ones); each added to three
estimates, one per rail; the three lines identical for every item and equal to the
mapping of record (257 OF_RECORD, 35 DELIVERY_SERVICE, 70 ENABLING, 25 gap), the
offering rail, the capability rail and the GSIM's 13 fields and hours; sync view
empty; the workbook's 387 rows all carry offering and capability; 5943 scope hours
summing across the offering rows.

**Score (PLAN.md §44):** sync score 100.0 % — A identical across rails 387/387, B offering
of record 387/387, C attribution = offering rail 387/387, D sub-capabilities = capability
rail 387/387, E GSIM fields and hours 387/387; rails list 387/387, 360/360, 257/257 of what
each can list. The evidence rail, not in the score, measured in the state Development is in:
the catalogue reaches the offering of record for 120 of 257 productised items (46.7 %), 110
to align, 27 unmapped; sub-capabilities support the offering for 83 (32.3 %), partially for 47,
not for 123. **Order:** Scope Items are listed alphabetically by Template name on every rail
and in search.

**Catalogue analysis (PLAN.md §45, proposal awaiting approval):** the catalogue names the
offering of record first for 28.0 % of productised items; 13 catalogue offerings against 8
productised, a many-to-many matrix (227 sub-capabilities under several offerings), 66 matrix
gaps (45 with ≥ 2 supporting items). Simulated: adopt the 45 rows and rank tech-stack-first
among the contracted offerings → 93.4 % reached, 77.0 % named. Report and amendment CSV in
`docs/qa/2026-10-07_sync/`.

| Gate | Result |
|---|---|
| `make db-gate` (0001–0023, validation.sql, grants) | PASSED |
| backend tests | 985 passed |
| `make openapi-check` | matches |
| `make offering-gates` (contract, relationship incl. sync view, isolation, traceability, alignment, line sync audit) | all pass; ISOLATION CONFIRMED; SYNC CONFIRMED over 387 items × 3 rails, 0 violations |
| frontend `tsc --noEmit` + build | pass |
| Playwright | 49 passed |

## v1.32.1 — an estimate line's offering follows the mapping of record (2026-10-07, PLAN.md §42)

The product owner, after v1.32.0 reached Development: the workbook still
printed "Not resolved to an offering" for productised Scope Items.

**Root cause.** A line's offering resolution was computed once, when the line
was added, from the decision as it stood, and copied verbatim into every later
revision. Nothing re-resolved it when the decision was approved in bulk,
replaced by the loader, or approved after the line existed. On Development the
387 decisions were approved at 19:21 on 2026-10-06; every line added before
that resolved NEW_ROW and stayed so. Migration 0021 repaired the attribution,
not the resolution. The decisions themselves are all APPROVED and correct.

**Changes (no DDL).** `resolver.repair_editable_revisions` re-resolves every
DRAFT / CALCULATED revision (overrides kept) and refreshes its attribution; the
gate runs it (`python -m app.jobs.repair_line_resolutions`) after the offering
loader on every deploy, and `make seed` runs it locally. A new revision
re-resolves the lines it carries forward. A SUPERSEDED revision whose line
holds no answer prints the mapping of record's current answer, marked
"(current mapping of record; this revision was frozen before the decision was
approved)", and writes nothing. The workbook prints **Productised Offering**
and **Offering Capability** as two columns.

**On Development after this release:** the gate's repair step resolves every
line of every editable revision; superseded revisions print the marked
current answer.

| Gate | Result |
|---|---|
| backend tests | 988 passed |
| `make openapi-check` | matches |
| isolation gate | ISOLATION CONFIRMED |
| frontend `tsc --noEmit` + build | pass |

## v1.32.0 — pipeline QA: the database enforces what the rules say (2026-10-07, PLAN.md §41)

The product owner asked for a QA of the whole pipeline: accuracy, consistency,
coherence and persistence of the database; the backend evaluated as the
foundation of the estimation tool; inaccuracies flagged and refined; integrity
high. Five read-only reviews (one per layer) plus mechanical checks; every
finding verified in the code before it was fixed. The register is
`docs/qa/2026-10-07_pipeline_qa/REPORT.md`: 36 findings fixed, 16 flagged
with their proposed fix.

**Rules the database now enforces itself (migration 0022, additive):** a
frozen revision's lines, attribution and resolution are never written and a
SUPERSEDED revision row never changes (triggers; the whole-estimate delete
sets a transaction-local flag); SI_ID and Platform never change on a Scope
Item (trigger); narrowing a catalogue release left behind never silently
widens an item (`mapping.v_scope_item_feature`; `dq.v_items_narrowing_pending`);
a commercial inclusion reaches a PUBLISHED item only; a target is estimable
through an APPROVED link only; decision / primary-link status parity joins
`offering.v_integrity_violations`. Worklists: `dq.v_blank_strings`,
`dq.v_natural_key_variants`, `dq.v_linkage_at_stale_release`.

**Application fixes.** Estimates: the revision row is locked before a write
(a write could race `create_revision` into history); the workbook's line
column and hours-by-offering read the line as it stands (the last calculate's
figure lagged an edit); imported lines are resolved; review decisions
re-resolve editable lines and their attribution; the audit ledger's estimate
rows are the owner's. GSIM: blanks never reach the master (validators at the
form, the connector, promotion and custom lines); a Group typed in another
casing is the master's Group; the edit refresh touches library lines only.
Catalogue: the sync carries Tab 10's platform-declared projection on a release
(it vanished on the first release after the seed); the aligner never flips a
person's exception and retires with RETIRED. Offering loader (runs on every
deploy): a KEEP ruling, a person's rejection and an R4 SWAP's kept link now
survive the next deploy; a secondary link is added only where it fits the
current decision; a declined reference change is not re-raised. Publication
never writes an off-stack row. Jobs and operations: a lost lock is a refusal
not a FAILED run; answering a run cannot overwrite a success; weekday-only
schedules are not overdue on Sunday; Cloud Build moves the four jobs' image;
the ledger refuses a missing or out-of-order migration; two more deletion
blockers named; job audit rows carry their channel; no connection leak on a
refused role.

**Tests and CI.** `test_pipeline_qa.py` (15, one per guard or fix),
`test_privileges.py` (every API write and function call against the
application role's grants; the one guarded SET ROLE), expectations moved where
semantics changed (not estimable before approval is 49 + 21; a draft follows a
new decision, a frozen revision keeps the old). CI runs `make offering-gates`.
0021 (unreleased) limited to DRAFT / CALCULATED revisions and library lines.

**Development today** (connector): every integrity view 0; no stale narrowing;
0022 moves nothing there. 132 catalogue bridges to align await v1.31.0's
alignment; two duplicate L4 triples are the catalogue release's own.

| Gate | Result |
|---|---|
| `make db-gate` (fresh database, 0001–0022, validation.sql, grants) | pass |
| backend tests | 982 passed |
| `make openapi-check` | matches |
| `make offering-gates` | contract, relationship and isolation (0022 as the reported cross-schema step) pass; traceability audit and alignment report regenerated |
| `db/measure_budgets.py` | pass |
| frontend `tsc --noEmit` + build | pass |
| Playwright | 49 passed |

## v1.31.1 — the scout runs when asked, and one offering per estimate line (2026-10-07, PLAN.md §39, §40)

Two things the product owner noticed on Development.

**The custom-scope scout does not run (PLAN.md §39).** It is meant to run every
weeknight as the last step of `insight-nightly` and on demand from the Jobs
screen; both are kept. The button failed in the cloud: `_run_scout_now` ran
the scout in process on `_sync_connection()`, which does `SET ROLE
estimator_sync`, and the API's database user is a member of `estimator_app`
only — the gate grants `estimator_sync` to the jobs user (TRD-SEC-004). The
same defect the catalogue sync had and documented when it moved to a Cloud Run
job (`sync.py` header); the scout was built later on the in-process path and
the tests, which connect as a superuser, passed. The scout's card also said
NEVER_RUN whatever the nightly did, because the nightly's step writes no
register row of its own.

- `estimator-custom-scope-scout`, a Cloud Run job of its own (no schedule,
  `python -m app.jobs.custom_scope_scout`: the nightly's lock, its own register
  row), invokable by the API service account; `ESTIMATOR_SCOUT_JOB` on the
  service selects it as `ESTIMATOR_INSIGHT_JOB` selects the nightly's. The
  console executes it in the cloud, runs the scout in process locally and in CI.
- `_jobs_connection`: a refused `SET ROLE` is 503 `JOB_NOT_RUNNABLE_IN_PROCESS`
  naming the missing variable, for the scout and the nightly alike — never a
  bare 500 again.
- The scout's card reports the later of its own runs and the latest nightly
  run whose summary carries the scout, marked and printed "as the last step of
  insight-nightly".
- On Development today: `custom-scope-scout` NEVER_RUN; `insight-nightly`'s
  last run is 2026-10-05 16:04 UTC (image v1.24.0, before the scout existed),
  and none on 2026-10-06 is recorded, which the next release's Terraform apply
  and the first 16:00 UTC firing after it will show one way or the other.

**Two offerings on one line in the workbook (PLAN.md §40).** "Primary
Offering" was the frozen attribution's primary — frozen from the catalogue's
derivation until v1.29.0 and copied forward into every later revision — beside
"Offering on this deal", the mapping of record. The workbook now carries ONE
offering column, "Productised Offering" (the line's resolution); the
workspace's frozen block names the offering of record on this deal; migration
0021 (data, not DDL) repairs attribution frozen from the catalogue or left
empty on revisions that are not SUPERSEDED, from `offering.v_rail`, and leaves
superseded revisions as history. New lines have frozen from `offering.v_rail`
since v1.29.0.

**Applied by the next release:** Terraform creates the scout job, its IAM
member and the environment variable; the gate job applies 0021.

| Gate | Result |
|---|---|
| `make db-gate` (fresh database, 0001–0021, validation.sql, grants) | PASSED |
| backend tests | **964 passed** (3 new in `test_scout.py`, 2 in `test_attribution_of_record.py`) |
| `make openapi-check` | matches (regenerated: endpoint descriptions) |
| `make offering-gates` | contract / relationship / ISOLATION CONFIRMED (0019–0021: 0 / 0 / 0 outside `offering`) / G1–G10 / A1–A4 pass |
| frontend `tsc --noEmit` + build | passed |
| Playwright | 49 passed |

## v1.31.0 — the catalogue aligned to the productised offerings, evaluated per Scope Item (2026-10-07, PLAN.md §38)

The product owner: align the catalogue to the productised offerings and
evaluate the accuracy of the alignment, measured per defined Scope Item — for
this SI_ID, which offerings does it offer and which sub-capabilities does it
address.

**The lever.** The catalogue's own derivation reaches an offering through the
item's sub-capabilities matched against the offering's catalogue matrix, or
through an approved commercial exception — `mapping.scope_item_offering_exception`,
which the backend schema names as the only way commercial membership may
deviate from the derivation. The alignment writes that exception: one APPROVED
INCLUDE per approved DELIVERS link whose catalogue twin the matrix does not
reach, under the reviewer's name, with the offering of record as the rationale;
inclusions written earlier for links no longer of record are retired. It is
idempotent, audited once (ALIGN_CATALOGUE_TO_OFFERINGS, with the items), and
leaves the integrity views empty.

**The measure, never changed.** For every item, the sub-capabilities it
addresses on the capability rail against the ones its offering's catalogue
matrix lists: SUPPORTED, PARTIAL, UNSUPPORTED, NO_SUB_CAPABILITY. No bridge,
classification or matrix row moves; the accuracy tables are the catalogue
steward's worklist for the later adjustment the owner described.

**What the evaluation says** (fresh database, simulated approved state, from
`docs/qa/2026-10-07_alignment/catalogue_alignment.md`):

| Figure | Before | After the alignment |
|---|---|---|
| items of record (approved productised decisions) | 257 | 257 |
| reached by the matrix / by inclusion / not reached | 109 / 0 / 148 | 109 / 148 / 0 |
| inclusions written | — | 166 (310 DELIVERS links; 144 already reached) |
| accuracy SUPPORTED / PARTIAL / UNSUPPORTED / NO_SUB_CAPABILITY | 83 / 47 / 123 / 4 | unchanged |
| accuracy (% SUPPORTED) | 32.3 | 32.3 |

By offering (accuracy %): Contact Center 92.9, Digital Lending 85.7, Agentic
Workforce 80.0, Data Modernization 50.0, Digital Account Opening 40.5,
Personalized Customer Engagement 19.4, FSC Platform 15.8, Platform
Optimization 0. The largest adjustment for the steward: P2C3.4.1 Customer
Context Visibility (360), addressed by 33 items of four offerings and listed by
no twin's matrix.

**Code:** migration 0020 (`v_scope_item_alignment`, `v_alignment_summary`,
`v_dq_alignment_unsupported`; views, schema `offering` only);
`backend/app/offering_link/alignment.py`; `GET`/`POST /offering-review/alignment`;
`catalogue_alignment` enriched on `GET /scope-items/{si_id}/offerings`;
connector tools `catalogue_alignment` and `align_catalogue_to_offerings`; the
alignment card and button on the *Gaps and traceability* panel; the trace
panel's accuracy line; Data Quality owner note; `qa/offering_map/alignment_report.py`
(A1–A4, in `make offering-gates`); `test_catalogue_alignment.py` (6 tests);
e2e AC-044 presses the button and checks the accuracy does not move; the
isolation gate counts 0020; DEVIATIONS D-29.12; PLAN.md §38; docs.

**On Development:** nothing is written by this release. After the release the
owner runs `align_catalogue_to_offerings` through the connector (dry run first).

| Gate | Result |
|---|---|
| `make db-gate` (fresh database, 0001–0020, validation.sql, grants) | PASSED |
| backend tests | **959 passed** (run alone; 6 new in `test_catalogue_alignment.py`, the connector walk and the governance test extended) |
| `make openapi-check` | matches (one new path, two methods) |
| `make offering-gates` (contract, relationship, isolation, traceability audit, alignment report) | contract 82 / relationship / ISOLATION CONFIRMED (0019 + 0020: 0 / 0 / 0 outside `offering`) / G1–G10 pass / A1–A4 pass |
| frontend `tsc --noEmit` + build | passed |
| Playwright | 49 passed (AC-044 presses the alignment button; the accuracy does not move) |

## v1.30.0 — the offering mapping is the mapping of record; the catalogue aligns to it (2026-10-07, PLAN.md §37)

The product owner: align the capability side with the established offering
mapping — it is the most accurate; the capability catalogue used the old
naming convention and its customer-need side will be adjusted later. What the
estimator must establish is one clear, accurate link that traces what is
being built to the offerings sold; what is delivered but not offered is a gap
and an IP signal, never a discrepancy in the quote.

**What changed in the model.** The traceability audit (PLAN.md §35) had set
the two rails side by side as peers — AGREES / DIFFERS / CATALOGUE_SILENT, and
a gap graded against the catalogue as outside / in an uncontracted offering /
contested. That read the catalogue as a competing claim. v1.30.0 fixes the
direction: the reviewed offering decision is the mapping of record (Scope
Item → offering capability or data product → productised offering, frozen on
every estimate line); the catalogue's own derivation is printed per item only
as whether it has aligned yet — ALIGNED, CATALOGUE_TO_ALIGN,
CATALOGUE_UNMAPPED — and the two to-align verdicts are the catalogue
steward's worklist for the later adjustment of the catalogue bridges, never a
doubt about the decision. A GAP is a GAP: an IP signal with no sub-verdict,
and the estimate's Results table names the row "Offering gap (IP signal)".
Nothing is written from one rail to the other; no catalogue bridge was moved
by code.

**Data, on Development, through the connector (under the owner's account):**
the four R3 KEEP items the offering mapping keeps productised (SI-AGF-010,
SI-AGF-011, SI-AGF-014, SI-CHM-003) had their SERVICE_ACTIVITY classification
cleared so the capability side follows the offering mapping (the three AGF
items inherit their Group's capabilities again; SI-CHM-003 has no catalogue
capability until the catalogue is adjusted). `v_delivery_service_disagreement`
on Development: 4 → 0.

**Migration 0019** (`0019_offering_mapping_of_record.sql`, schema `offering`
only, views; 0016 is deployed and in the ledger so its views are replaced,
not edited): `v_rail_agreement` with the six verdicts; `v_dq_catalogue_to_align`
replacing `v_dq_contradicts_catalogue`; `v_gap_register` without the grading
columns; `v_overview.offering_catalogue_to_align` replacing
`offering_rails_differ`. On a fresh database in the audit's simulated approved
state: ALIGNED 120, CATALOGUE_TO_ALIGN 110, CATALOGUE_UNMAPPED 27, GAP 25,
NOT_APPLICABLE 105 (the 387 published items; the seed predates the
Development data change above).

**API and screens:** `GET /scope-items/{si_id}/offerings` carries
`catalogue_alignment` (verdict, what the catalogue reaches, contracted or
not, the Platform-declared reach, the sub-capability count) instead of
`catalogue_evidence` + `rail_agreement`; the trace panel prints one alignment
line under the offering of record and the list of competing catalogue
offerings is gone. `GET /offering-review/traceability` counts the new
verdicts and refuses the old names; `GET /offering-review/gaps` is the IP
register (no grading columns; the catalogue's reach is the steward's note).
The Offering Mapping Review *Gaps and traceability* panel, the Data Quality
owner note, the console tile ("catalogue bridges to align") and the Results
table follow. Connector: `offering_traceability` verdict enum and the
descriptions of `scope_item_offerings` and `offering_gaps`.

**Gates:** `traceability_audit.py` G6 (the six verdicts) and G9 (overview
count = `v_dq_catalogue_to_align`); `isolation_gate.py` step 6 applies 0019
after 0018 and asserts nothing outside schema `offering` changed, was added
or removed (confirmed: 0 / 0 / 0). DEVIATIONS D-29.11 (D-29.9's vocabulary
superseded); PLAN.md §37; `docs/ADMIN_CONSOLE.md`, `docs/MCP_CONNECTOR.md`,
`qa/offering_map/README.md`; `make openapi`.

| Gate | Result |
|---|---|
| `make db-gate` (fresh database, 0001–0019, validation.sql, grants) | PASSED |
| backend tests | **945 passed** (run alone; `test_offering_traceability.py` re-pinned to the six verdicts, the old names refused with 422) |
| `make openapi-check` | matches |
| `qa/offering_map/isolation_gate.py` | ISOLATION CONFIRMED (0019: changed 0, added 0, removed 0 outside `offering`) |
| `qa/offering_map/traceability_audit.py` | G1–G10 pass; report regenerated in `docs/qa/2026-10-06_v55/` |
| frontend `tsc --noEmit` + build | passed |
| Playwright | 49 passed (AC-044 asserts the ALIGNED, CATALOGUE_TO_ALIGN and GAP rows and that DIFFERS is gone) |

## One kind across the rails: delivery services with zero capabilities and zero offerings (2026-10-06, PLAN.md §36; after the v1.29.0 release)

The product owner, looking at Development: a Scope Item with no productised
offering listed under a productised offering; delivery services should have
zero offerings the way the capability side's service activities have zero
capabilities, classified separately on their own; the three schemas in sync
without one rail affecting the other.

**Found through the connector.** Every offering's list is exactly its approved
DELIVERS links (310 memberships over 257 productised decisions; none for an
item that is not productised). The card was the contradiction: it printed the
capability side's SERVICE_ACTIVITY as "DELIVERY / SERVICE" whatever the
offering side said, so the four items ruling R3-GTM-SOLD-SERVICE KEEP keeps
productised (SI-AGF-010, SI-AGF-011, SI-AGF-014, SI-CHM-003) showed as
delivery services under Agentic Workforce and Platform Optimization. The other
way round, 12 offering-side delivery services still carried capabilities. 16
disagreements; the console's attention list named none of them.

**Data, on Development, through the connector (audited under the owner's
account):** the 12 — SI-FSC-021, SI-MC-014, SI-MC-016, SI-MC-023, SI-MS-022,
SI-MS-029, SI-MS-032, SI-MS-033, SI-MS-034, SI-PERS-005, SI-PERS-021,
SI-PERS-028 — classified SERVICE_ACTIVITY and approved, each with the service
rule that makes it a delivery service as the reason. `v_delivery_service_disagreement`
on Development: 16 → 4. The four R3 KEEP items are the owner's decision
(PLAN.md §36.4: delivery services on both rails, at the cost of OFF-AGW.C01
becoming not estimable, or capabilities on both) and were not changed.

**Code:** the card's `linkage_status` says DELIVERY_SERVICE only when both
rails agree, SERVICE_ACTIVITY when the offering rail disagrees, and a new
`delivery_service_agreement` field (BOTH / CAPABILITY_ONLY / OFFERING_ONLY)
names the side; the pill prints the disagreement; a console attention row for
the disagreements; connector tool `replace_offering_decision` (the reviewer's
own decision, `PUT /offering-review/items/{si_id}`), walked by the connector
test. DEVIATIONS D-29.10 and feedback F-11 to the package owner.

| Gate | Result |
|---|---|
| backend tests | **945 passed** (4 new in `test_delivery_service_kind.py`, the connector walk extended) |
| `make openapi-check` | matches (no new path; the connector tool reaches an existing one) |
| frontend `tsc --noEmit` + build | passed |
| Playwright | 49 passed (the delivery-service rail test now asserts the disagreement pill on Executive Readout and "DELIVERY / SERVICE" on Deployment) |

## v1.29.0 deployed to Development (2026-10-06)

Released by the product owner from Cloud Shell after PR #22 merged (`73c909f`,
a fast-forward of `main` from `4384dcc`; the tree is byte-identical to the PR
head `dc59b5a` that CI passed). Image `v1.29.0-73c909f`, replacing
`v1.24.0-4384dcc`. **v1.25.0–v1.28.0 were never deployed on their own**, so
this release carried all of PLAN.md §31–§35: the offering layer in schema
`offering` (migrations 0015–0018 on a database that was at 0014), Data
Modernization as twenty-one data-product offerings, the custom-scope scout,
Scope Item editing, the deviations register and the traceability audit.

| Step | Result |
|---|---|
| Checkout | `main` at `73c909f`, `VERSION` 1.29.0; `git pull` fast-forwarded 222 files from `4384dcc` |
| Cloud Build | SUCCESS, 2m29s; `tsc --noEmit` passed inside the image; `psycopg2-binary` installed beside the backend |
| Gate job brought to the new image (targeted apply) | 1 changed: the image, plus the job's command gaining `seed/verify_sources.py` before the seed branch and the offering loader after it |
| Gate job (`estimator-db-gate-slvfk`) | **succeeded** in 2m47s: 0015–0018 applied, `roles.sql`, the database-user map, the GSIM not re-seeded (`source_snapshot` APPLIED), `seed/load_offering_map.py` against the empty schema `offering` with its own gates, `ground_provenance()`, `ANALYZE`; the fresh-database `validation.sql` branch did not apply (the database has approvals) |
| Full apply | 0 / 4 / 0 as expected: the service and the three jobs (catalogue-sync, dataset-snapshot, insight-nightly) moved to `v1.29.0-73c909f`; `deployed_image` output confirms it |

The loader's summary (decisions inserted, targets, the integrity views empty,
the published-items-without-decision worklist) is in the execution's logs:

```
gcloud run jobs executions logs read estimator-db-gate-slvfk --region us-central1 --project drive-indexer-493611
```

What Development now shows that it did not before: the Offering Mapping Review
screen with the 387 reference decisions PROPOSED (approve by confidence band,
then singly), the rulings card, the *Gaps and traceability* panel, the Scope
Item trace with both rails and a verdict per item, the Gap register tile on the
Overview, and the connector's offering tools. Nothing is on the offering rail
until the owner approves decisions; the capability side's approvals from
2026-09-07 are untouched.

## The offering layer isolated in schema `offering`, Data Modernization as twenty-one data-product offerings (2026-10-06, v1.29.0)

PLAN.md §33, approved by the product owner on 2026-10-06 ("approved and evaluate
data integrity in comparision with the existing schema") with D-N1–D-N6 as
recommended (option A: the branch-only migrations 0015–0019 of v1.25.0–v1.28.0
are rewritten, not patched; Development and `main` are at 0014). The
data-integrity evaluation against the existing schema is
`docs/qa/2026-10-06_v55/data_integrity_evaluation.md`. The capability mapping
is untouched; the GSIM → Productised Offering side moves whole into schema
`offering`. **Approved for Development by the product owner on 2026-10-06
("approved").** This session holds no cloud credentials and no Terraform, so
the release is the owner's Cloud Shell run, as every release before it:
`infra/scripts/release.sh <project-id> development` from the merged tree. The
gate job applies 0015–0018 on a database at 0014 (Development runs v1.24.0
from `main`, which stops there and never carried the removed v1.28.0 files, so
the ledger has nothing to refuse), runs `roles.sql` with the offering grants,
skips the GSIM re-seed because `gsim.source_snapshot` is APPLIED, and then
runs `seed/load_offering_map.py` against an empty schema `offering`: the full
load, the same gates (`rules_reproduce_reference`, `v_mapping_link_mismatch`
empty, `v_integrity_violations` empty) and the worklist count printed. The
deployment record goes under this entry when the owner has run it.

### What was built

- **The source set** `handoff/sources/offering_map/MAP-2026-10-06-v5.5/` — the
  v5.5 package committed whole (schema, data, tests, tools, workbook, evidence)
  with an authored `MANIFEST.json` (`mapping_version` v5.5, `data_version`
  v5.4, as the package stamps its rows); every file in `SHA256SUMS.txt` (128
  checksums verified). The v5.2 set stays committed as history.
- **Migration 0015** (`db/migrations/0015_offering_layer.sql`) is the package's
  `schema.sql` **byte for byte** (`cmp` clean): schema `offering` with the
  offering table (8 productised + 21 data-product offerings under `OFF-DMOD`,
  `offering_level`), one capability table (50: 49 + `OFF-DMOD.C01`), the
  catalogue and draft crosswalks, gap clusters, the platform registry (21 / 51
  / 13 → the derived `offering_tech_stack` of 31), service types, one decision
  per item (`scope_item_mapping`, with `sub_offering_id`) and one link table
  (`scope_item_link`, primary + secondary, `is_primary`, DELIVERS / ENABLES),
  the routing, companion and service rules, and the views `v_not_estimable`,
  `v_scope_item_offering_trace`, `v_mapping_link_mismatch`,
  `v_relationship_violations`, `v_delivery_service_disagreement`. R1–R4 are
  composite foreign keys, kept **as written**: nothing relaxed.
- **Migration 0016** (`db/migrations/0016_offering_governance.sql`, S60–S69):
  what the application needs, all of it inside `offering` and all of it
  additive — review columns as text + CHECK (no `mapping.*` enums), `link_id`,
  provenance and `is_active` on the reference tables, R1 on `routing_rule` by
  a composite FK and a companion-target trigger (the two DDL gaps §33.9
  reported), **`scope_item_link_history`** with an AFTER DELETE trigger (a
  link that no longer fits its decision cannot stay as REJECTED history in a
  table whose integrity view forbids it, so it is removed — to a history that
  records who and why — never silently), the functions `route_offering`,
  `detect_service`, `platform_in_stack`, `platform_allowed` (the guard
  **derived** from the active routing rules, D-N3), `propose_companions` (over
  `v_target`: a capability or a data product), `rules_reproduce_reference` and
  the rule-change guard triggers, the validator `trg_check_mapping`,
  **`trg_sync_primary_link`** (the decision row is what a person approves; the
  database writes the primary DELIVERS row through and keeps its status,
  reviewer and version in step), the sync ledger `reference_change`
  (`ON DELETE CASCADE` on the item, so the permanent-delete path never deletes
  a ledger row itself; the deletion record carries them), `v_membership`
  (APPROVED, published), `v_rail`, `v_target` (70), the decision view with the
  three fields apart, `v_newly_estimable`, `estimate_deal_offering` and
  `estimate_line_resolution` (moved out of schema `estimate`, with
  `sub_offering_id` and the frozen data-product name), the `v_dq_*` views and
  `v_overview`, conditional grants. 0017 and 0018 no longer reach into the old
  offering objects (`mapping.v_console_overview` is back to its 0011 shape plus
  the scout counts; the offering counts live in `offering.v_overview` and the
  API merges the two, D-N6). The old 0015/0016/0019 are gone from the branch.
- **The loader as a sync** (`seed/load_offering_map.py`) writes only schema
  `offering`: load order per the package, decisions first (the trigger writes
  the primary rows), then links.csv's non-primary rows; the Data Modernization
  **re-key** (`OFF-DMOD.Dnn` → `sub_offering_id OFF-DMOD-Dnn` +
  `OFF-DMOD.C01`) is the same decision, written in place, never a ledger row
  (§33.6); the untouched / replaced-in-place / PENDING-ledger semantics of
  v1.28.0 are kept; the load refuses itself unless the registry view equals
  `offering_tech_stack.csv`, the rules reproduce 257/257 and 35/35 with 0 false
  positives, and **both integrity views are empty**. The capability side's
  SERVICE_ACTIVITY list is never written (Decision 1 reversed): the
  `--propose-service-classifications` switch is gone.
- **Services** (`backend/app/offering_link/`): the linker (AUTOLINK-v3) votes
  over TARGETS — the 49 capabilities and the 21 data products — so a Data
  Modernization suggestion names its data product under `OFF-DMOD.C01`; cold
  start is per target ("first scope item for OFF-DMOD-D15 … confirming makes
  the data product estimable"); companions carry offering, data product and
  capability; an enabling item that can inherit no ENABLES link gets the routed
  offering's, or goes to a person. The resolver stores the three fields and
  accepts an override by capability **or by data product**. `integrity.py`:
  every write path checks the two views afterwards and rolls back with
  `INTEGRITY_VIOLATION` (the one view row that is a worklist, not a violation
  of a save — a published item with no decision — is excluded there and
  reported by the loader separately).
- **API**: the review API with the three fields (`gtm_offering_id` kept as the
  payload key for the offering, D-N5's `data_product_offering_id` /
  `data_product_offering_name` beside it), a `data_product` filter, the SME
  form's data-product picker (Data Modernization) and `enables_offering_ids`
  (an enabling decision names what it enables, else `ENABLES_REQUIRED`), the
  trace endpoint, the read-only **disagreement** endpoint replacing the
  alignment endpoints; rulings change offering rows only (R3 writes no
  classification; R4 SWAP re-labels the old primary before the decision moves,
  so **both links stay**); the Offering rail drills `OFF-DMOD-Dnn`;
  `/offerings/{id}/data-products`; platforms, data quality (`offering.v_dq_*`,
  the two integrity views and the disagreement beside the catalogue's `dq.*`),
  estimates and exports on the moved tables; `errors.py` names every new
  constraint; three MCP tools added (`list_data_product_offerings`,
  `offering_trace`, `delivery_service_disagreement`), none removed.
- **Screens**: offering, data product and capability printed apart everywhere
  (a Data Modernization decision reads "Data Modernization · Customer 360
  Golden Record"; its capability IS Data Modernization and is not printed
  twice); the review screen filters by data product, picks a data product for
  a Data Modernization decision, names what an enabling decision enables, shows
  the trace and the "Delivery services: two lists" panel; the rail drills
  Data Modernization; the line override takes a data product.

### Gates (local, fresh database, 2026-10-06)

- `make db-gate`: 18 migrations applied; validation.sql **passes** (27
  SERVICE_ACTIVITY, 360/315/45 untouched); grant probes G1–G26 pass.
- Loader: 387 decisions (257/70/25/35), 483 links (257 primary + 70 DELIVERS +
  156 ENABLES), 45 Data Modernization decisions all naming a data product,
  routing 257/257, services 35/35, 0 false positives, tech stack 31, guard 18,
  not estimable 23 (10 capabilities + 13 data products), disagreement 12 / 4,
  both integrity views empty; a re-run: 387 unchanged, 0 inserted, 0 ledger
  rows; the sync paths exercised (a reviewed row → one PENDING ledger row; an
  untouched drifted row → replaced in place; a reviewer's own link left alone).
- **Isolation gate** (`qa/offering_map/isolation_gate.py`, real cluster, 0001–
  0014 + the real seed, then 0015 + 0016 + the loader): 239 objects outside
  `offering` before and after, **0 changed / 0 added / 0 removed**, no exception
  list (extension functions compared by presence; the two ledger rows reported);
  37 tables and views in `offering`; both views empty before and after 0017/0018.
- **Relationship gate** (`qa/offering_map/relationship_gate.py`): 32 probes
  (R1–R4, the four shapes, stack, guard, routing agreement, retired cluster,
  rule guard, companion target) — **32 rejected, 0 accepted**; integrity views
  0 / 0 before and after.
- **Hold-out** (`qa/offering_map/holdout.py`, v5.4 data, 70 targets): known
  group auto-saved 188/387 (48.6 %), status+offering precision 0.9894, full
  AUTO_LINK precision 0.9593, 0 wrong offerings; new group auto-saved 109
  (28.2 %), precision 1.0000 / 0.9833, 0 wrong offerings — all five gates pass.
- **Contract gate** (the package's tests with pgserver, `ESTIMATOR_REPO` set):
  82 collected — **80 passed**, 1 skipped (the slow hold-out, run on its own above), 1 deselected (`test_14`, note 3 below); `test_13` (the DDL, the seed and every relationship probe on real PostgreSQL) passes.
- Backend tests: **916 passed** on a fresh database (the whole suite, after `make db-gate`).
- Playwright acceptance suite: **49 passed** (fresh seed, 2.1 min; frontend built type-checked). AC-044 now also checks the three fields and the trace on SI-DC-027 and the two-lists panel; AC-045 the Data Modernization drill (D06) and the data product on the trace panel.
- Budgets (`make perf`): 30 of 30 interactions inside budget (the Offering rail 0.018 s median, the worklist 0.090 s, one decision with its evidence 0.083 s, the rulings card 0.024 s; budget 1.0 s each).
- `make openapi-check`: the specification regenerated (132 paths) and committed.

### Deviations and notes

Recorded in `docs/qa/DEVIATIONS.md` as D-29.1 … D-29.8 (the register, the five
categories and their standing rules, and the feedback list for the package
owner); the rule itself is in `CLAUDE.md` and PLAN.md §34. The same release
makes the rules persistent in code: `offering.v_integrity_violations` (0016)
is the one named gate every save and the loader check — the package's two
views with the one worklist row kind set aside, the package's views untouched
and reported as written, the worklist counted on the Overview and listed on
Data Quality; `integrity.actor()` is called by every write endpoint so no
link-history row is ever signed by the database role (tested); the console
attention names the worklist as a person's. The eight items below are the
instances, kept here for the release record.

1. **The link history.** v5.5's one link table with `v_relationship_violations`
   leaves no place for a REJECTED link of the wrong kind (a DELIVERS row on an
   item that became ENABLING). v1.28.0 rejected, never deleted; v1.29.0 removes
   the row to `offering.scope_item_link_history` with who and why, by trigger,
   never from a screen and never silently. A link of a kind that still fits
   (an ENABLES row on a productised item) is kept, rejected or approved on its own.
2. **A published item without a decision.** `v_relationship_violations` counts
   it. The loader and the API gate on the view **excluding** that one row kind,
   which is the reviewer's worklist (`offering.v_dq_items_without_decision`,
   the Data Quality screen) after a publication the linker could not place (an
   unregistered Platform, no precedent, no rule). On a fresh seed the view is
   empty either way.
3. **The package's `test_14`** (its own isolation check on an embedded
   PostgreSQL) cannot run here: `pgserver` ships without `pg_trgm` and
   `unaccent`, which this repository's migration 0017 installs. The contract
   gate deselects it when the embedded server lacks the extension and says so;
   the same proof on the real cluster, against what the repository actually
   ships, is `qa/offering_map/isolation_gate.py` (0 / 0 / 0 above).
4. **The guard as a trigger message, not a FK.** A decision naming a data
   product as its offering is refused by the validator first ("Offering
   OFF-DMOD-D01 is not allowed for platform …") because no routing rule routes
   to a data product; the composite FK (R1) refuses it on the link table and on
   a practice-label item. Both are probed.
5. **The capability name of a Data Modernization decision is "Data
   Modernization".** The label prints offering · data product, and adds the
   capability only when its name differs from the offering's. The three fields
   are separate in every payload and on the review drawer.
6. **`migrate.py --through NNNN`** was added for the isolation gate (apply up to
   a prefix). The ledger rules are unchanged; nothing in the migration logic moved.
7. The old alignment endpoints (`/offering-review/alignment`,
   `/alignment/propose`) are gone, not deprecated: nothing may write the
   capability side from the offering layer. The e2e and backend tests that
   pinned them now pin the disagreement view (12 / 4) and that
   `mapping.scope_item_classification` keeps 27 SERVICE_ACTIVITY rows throughout.
8. The API keeps `gtm_offering_id` as the payload key for the offering (beside
   `offering_id`) so the screens, the e2e suite and the connector's callers did
   not have to move; the data-product fields are new keys (D-N5).

### The traceability audit, before the pull request (2026-10-06; PLAN.md §35)

Asked for as the last step before the pull request: "test for the database
accuracy and consistency … a user can trace what was built to a productised
offering as well as the capability catalog … identify offering gaps … the link
is accurate and defendable". `qa/offering_map/traceability_audit.py` (read only;
the approved state simulated inside a rolled-back transaction, approving exactly
what `infra/scripts/approve_seeded_bridges.sh` approves plus every offering
decision) now runs in `make offering-gates`, and its report is
`docs/qa/2026-10-06_v55/traceability_audit.md`.

**Found.** Both rails are internally sound in both states (no dangling L1/L2/L3
or Platform-name reference; every crosswalk row resolves; every Data
Modernization decision names a data product; no decision or link off a published
item, no link without a decision; `v_integrity_violations` and
`v_mapping_link_mismatch` empty; every approved productised decision has a
primary trace row to offering, capability and catalogue twin; in the approved
state 360 items reach a sub-capability and 27 carry SERVICE_ACTIVITY, none
neither; estimate lines freeze their offering from the contract rail only). What
was not sound was the *reading*: the catalogue's own L2-overlap derivation
disagrees with 137 of the 257 productised decisions in the approved state (110
reach other offerings only, 27 reach none), its `is_primary` is an alphabetical
tie-break for 152 items, the catalogue carries thirteen productised offerings
against the contract's eight (the matrix reaches 116 items for OFF-API-INTEG
alone, and gap cluster GC-INT is that offering by name), and "gap" had one
meaning where the 25 gap items needed three: 6 outside every catalogue
offering's matrix, 8 inside a catalogue offering the contract does not carry,
11 contested by a contracted offering. Nothing aggregated what the team builds
that no offering covers across estimates.

**Refined** (additive, schema `offering`, 0016 — unreleased):
`offering.v_rail_agreement` (one row per published item, the decision beside
what the catalogue's sub-capability matrix reaches, Platform-declared reach kept
apart, a verdict in eight named values), `offering.v_gap_register` (items and
their verdict split, estimates / lines / hours resolved NOT_PRODUCTISED in
revisions not superseded, a name-equality hint when the candidate offering is
already a catalogue offering), `offering.v_catalogue_offering_coverage` (the
thirteen against the contract), `v_dq_contradicts_catalogue` re-based on the
agreement view, four `v_overview` counts; `GET /offering-review/traceability`,
`GET /offering-review/gaps`, `rail_agreement` on an item's offerings; connector
tools `offering_traceability` and `offering_gaps`; the trace panel prints the
verdict; the *Gaps and traceability* panel on Offering Mapping Review; an
Overview tile and a console attention row when live estimate lines resolve to a
gap. No decision was moved and the catalogue derivation is unchanged and never
written (D-29.9; feedback F-9, F-10).

| Gate | Result |
|---|---|
| `make db-gate` (fresh database, 0001–0018, roles, seed, validation.sql, grants) | PASSED |
| backend tests | **937 passed** (11 new in `test_offering_traceability.py`; the connector walk covers the two tools) |
| `traceability_audit.py` | 10 hard gates pass, as found and approved; verdicts approved: AGREES 120 · DIFFERS 110 · CATALOGUE_SILENT 27 · GAP_OUTSIDE_CATALOGUE 6 · GAP_IN_UNCONTRACTED_OFFERING 8 · GAP_CONTESTED 11 · NOT_APPLICABLE 105 · NO_DECISION 0 |
| `relationship_gate.py` | 32 / 32 probes rejected |
| `isolation_gate.py` | 0 changed / 0 added / 0 removed outside schema `offering` (239 objects; 41 offering tables and views) |
| `contract_gate.py` | 80 passed, 1 skipped, 1 deselected (D-29.3) |
| `make openapi-check` | 134 paths, matches |
| Playwright | 49 passed (AC-044 extended: the gaps panel, six clusters, thirteen catalogue offerings of which five uncontracted, a verdict per item) |

CI's first run on the pull request failed two tests that re-run
`seed/load_offering_map.py` as a subprocess: the loader is a psycopg2 program
and CI's virtualenv installs only `backend[test]`, which did not carry the
driver (locally it had been installed by hand). `psycopg2-binary` is now in the
`test` extras, and the two tests assert on the loader's exit status with its
stderr in the message rather than a bare `CalledProcessError`, so the next such
failure says why. 937 passed again on a fresh seed.

## The offering mapping re-based on MAP-2026-10-06-v5.2, and a sync for every future Scope Item (2026-10-06, v1.28.0)

PLAN.md §32, approved by the product owner on 2026-10-06 ("approved") after the
write-back of the delivery-service comparison (23 agree, 12 v5-only, 4
capability-side only, MS-018 under R3) and the v5.2 delta. The capability
mapping is untouched; only the GSIM → Productised Offering side is refined.
**Nothing has been loaded on Development: this entry records the gates, and
the load waits for approval.**

### What was built

- **The source set** `handoff/sources/offering_map/MAP-2026-10-06-v5.2/` — the
  v5.2 package committed whole (data, tests, scripts, workbook, evidence) with
  an authored `MANIFEST.json`; every file in `SHA256SUMS.txt` (68 checksums
  verified). v5 was never committed; v5.2 supersedes it.
- **Migration 0019** (`db/migrations/0019_offering_map_v52.sql`, PLAN.md §32.3
  S42–S56): the fourth decision status `DELIVERY_SERVICE` with
  `offref.gtm_service_type` (8) and `mapping.offering_service_rule` (11, with
  `exclude_regex` and the `PRODUCTISED_SERVICE` exception) run BEFORE routing
  by `mapping.detect_service()`; the ruling columns (`decision_status`,
  `ruling_id`, `sme_check`); the platform registry (`offref.gtm_platform` 21,
  `mapping.offering_platform_stack` 51, `mapping.gsim_platform_alias` 13) with
  the allowed pairs **derived** as `mapping.v_offering_tech_stack` (31) and
  `mapping.platform_in_stack()` guarding every link; retired gap clusters kept
  inactive; the companion rules (10) and `mapping.propose_companions()`;
  not-estimable **derived** (`mapping.v_capability_not_estimable`) with
  `dq.v_capability_newly_estimable`; membership as every APPROVED link
  (`mapping.v_scope_item_offering_membership`, `filter_by_offering_link(text,
  boolean)`); the line's resolution learns `service_type`, `also_serves` and a
  `bucket` (OFFERING / UNALLOCATED / NOT_PRODUCTISED / NONE) and the two new
  methods; the sync ledger `mapping.offering_link_reference_change`; the
  rule-change guard `mapping.rules_reproduce_reference()` as an AFTER UPDATE
  trigger on both rule tables; two dq views; the overview counts the new
  queues. 0016's rule-id CHECK widened to allow `R12a`. The `rule_id` FK keeps
  naming routing rules only: a delivery service records its service rule in
  the decision's words and the view's `detected_service_rule_id`.
- **The loader as a sync** (`seed/load_offering_map.py`): an untouched
  reference row is replaced in place; a reviewed row the new reference
  disagrees with becomes ONE PENDING ledger row and the decision stands;
  dropped secondary links are REJECTED, never deleted; retired clusters go
  inactive; the registry view must equal `offering_tech_stack.csv`; the rules
  must reproduce 257/257 and 35/35 with 0 false positives, or the whole load
  rolls back.
- **Services** (`backend/app/offering_link/`): the contract's v2 linker read
  from the database (registry → precedent → service rules → routing → the
  four-status vote with the service definition and a topic-specific rule as
  evidence → capability → stack → cold start → companions), with the pinned
  write policy (a service match or AUTO_LINK ≥ 0.75 → APPROVED under
  `autolink` in the "Auto-approved — confirm" queue; 0.60–0.75 productised →
  capability to confirm; REVIEW → a PROPOSED suggestion; companions always
  PROPOSED); `services.py` (SQL calls plus the Python parity oracles); the
  resolver with HEADER_ENABLING, DELIVERY_SERVICE, UNALLOCATED and
  `also_serves`; the labels on both sides ("Delivery service · Training",
  "Unallocated (no lead offering)").
- **API**: `offering_governance.py` (rulings R1–R4 as the workbook words them,
  decided once per ruling; revert; the ledger's apply and decline; companion
  proposals; not estimable; service rules; retire/restore under the guard;
  the one list for delivery services) and `platforms.py` (the registry and
  the alias row). The review API, offerings, scope items, estimates (the
  *Delivery services* and *Unallocated* rows, `lead_offering_prompt`),
  exports, the console and `errors.py` carry the rest; the connector gains
  `list_offering_rulings`, `apply_offering_ruling`, `revert_auto_link`,
  `register_platform_alias`, `offering_membership`, and
  `scope_items_for_offering` gains `include_enabling` (61 tools).
- **Screens**: Offering Mapping Review with the fourth status, the *Pending
  rulings* card, the *Auto-approved — confirm* queue with revert, *Reference
  changes*, *Companion proposals*, *Not estimable*, *One list for delivery
  services*, "builds" and "enables" apart; Access → **Platforms**; the
  Workspace's non-blocking lead prompt and `also_serves` on the line; the
  Results and workbook rows; the trace panel's enables; the rules screen with
  the service rules and retire/restore; Data Quality's two new views.

### Deviations from PLAN.md §32 as written (four), each for a reason

1. **The 12 SERVICE_ACTIVITY proposals are written on request, not by the
   seed.** `validation.sql` (authority #1) pins the freshly seeded capability
   side at exactly 27 SERVICE_ACTIVITY rows and the catalogue derivation at
   360/315/45, and a PROPOSED classification already changes that derivation;
   writing the 12 at seed time failed the gate (348/305/43). The loader
   reports them on every run (`service_activity_classifications_missing`) and
   writes them only with `--propose-service-classifications`; the same
   statement is an Administrator's action on the review screen (*One list for
   delivery services → Propose*) and the proposals wait on Capability Mapping
   Review. The byte-level gate (AC-M13) holds either way: zero rows change on
   the seed, exactly the 12 declared IDs change on request.
2. **A FINAL row names no ruling.** S42's own CHECK
   (`(decision_status = 'PENDING_RULING') = (ruling_id IS NOT NULL)`) means a
   ruled row cannot keep its `ruling_id`; which ruling decided it is on
   `sme_check` ("ruling R1-INTEGRATION KEEP: …") and in the audit ledger
   (`OFFERING_LINK_RULED` per row, `OFFERING_RULING_APPLIED` once).
3. **R4 SWAP respects the platform guard.** The alternative (Data Modernization
   or Contact Center) may be a secondary link on Agentforce and MuleSoft items
   (the stack allows it) but is not an allowed PRIMARY offering for those
   Platforms under 0016's guard — the contract's own `validate.py` ALLOWED map
   says the same. SWAP therefore swaps the five Data Cloud rows and keeps the
   six Agentforce/MuleSoft rows, saying so for each (`kept_by_guard`); both
   links stay on every row and membership is unchanged. Reported below as a
   v5.2 observation, not changed.
4. **`rationale` on the secondary link table** (0019 addendum to S30): a
   companion proposal names the rule that proposed it and a retired link the
   version that dropped it. One nullable column; no behaviour of 0016 changes.

Also worth knowing: a reviewer's own replacement (PUT) still leaves a saved
line as it stood (the v1.25.0 pin); a ruling or an applied reference change
re-resolves the item's lines in editable revisions only. And the v2 linker's
topic-specific-rule evidence moves one of PLAN §31's worked examples: *Case
Auto-Close Rules* (FSC / Case Management, rule R07) now clears the offering
threshold and waits only for its capability (AUTO_OFFERING_CONFIRM_CAPABILITY)
where v1.25.0 sent it to REVIEW; the test records both.

### Gates (PLAN.md §32.7), with numbers

1. `make db-gate` on a fresh database, `validation.sql` and `check_validation.py`
   unchanged: **PASSED**; 26 grant probes (G1–G25 incl. the new G21–G25). The
   loader's summary: 387 decisions inserted (257 PRODUCTISED / 70 ENABLING /
   35 DELIVERY_SERVICE / 25 GAP), 226 secondary links, 35 rows PENDING_RULING
   (R1 8, R2 11, R3 5, R4 11), 352 FINAL, 20 routing rules, 11 service rules,
   6 gap clusters active, 18 platform-guard pairs, 31 tech-stack pairs,
   routing 257/257, service 35/35, 0 false positives, 0 ledger rows,
   12 delivery services reported without a classification.
2. The package's own tests against the committed source set
   (`qa/offering_map/contract_gate.py`): **47 fast passed, 3 slow passed** (50).
3. The repository suite: **902 backend tests passed** (the offering files
   re-pinned to v5.2 and extended: autolink 23, resolver 14, rules 16,
   governance 17, plus seed, routing, rail, review, labels, filters, MCP
   walk); frontend `tsc` + build clean; `make openapi-check` matches.
4. Service rules 35/35 with 0 false positives; routing 257/257; the registry
   view 31 pairs; 483 links (48 items build for 2+ offerings, 86 link to 2+);
   23 not estimable once the reference is approved; 310 distinct item ×
   offering pairs on the rail over 257 items.
5. The byte-level capability gate: identical before and after the load with
   0 exceptions; with `--propose-service-classifications`, exactly the 12
   declared IDs (FSC-021, MC-014, MC-016, MC-023, MS-022, MS-029, MS-032,
   MS-033, MS-034, PERS-005, PERS-021, PERS-028) and nothing else; the 5 R3
   rows change only at ruling time (tested both ways).
6. The hold-out gates (`qa/offering_map/holdout.py`, v2 linker on the v5.2
   reference, 50 s): known group — 188/387 auto-saved (48.6 %),
   status+offering precision 0.9894, full AUTO_LINK precision 0.9593, 0 wrong
   offering; new group — 109/387 auto-saved, precision 1.0000, full 0.9833,
   0 wrong offering. AC-20, AC-21, AC-22 all pass.
7. Budgets: 30 of 30 interactions inside budget (three new: the rulings card,
   not estimable, the platform registry).
8. Playwright: **49 of 49 acceptance tests pass** on a fresh database (the fixture
   re-pinned to 257 on the rail and 35 delivery services; AC-044, AC-045 and
   AC-046 added for the fourth status and the rulings card, membership on the
   rail with the lead prompt, and the two Results rows).

### Rows in v5.2 the build thinks are worth a look (reported, none changed)

- **R12a vs the ALLOWED map.** Routing rule R12a sends Financial Services
  Cloud org-remediation items to OFF-SPOG, but the contract's `validate.py`
  ALLOWED map has no (Financial Services Cloud, OFF-SPOG) pair, and no
  existing item fires R12a. Here the platform guard is derived from the active
  routing rules × GSIM platforms (18 pairs, SPOG included for FSC) so such a
  decision is accepted; the registry's stack has (SPOG, FSC) too. If the
  ALLOWED map is the intent, R12a cannot ever produce a valid row.
- **R4 SWAP on Agentforce and MuleSoft rows** (AGF-002, AGF-015, MS-023,
  MS-024, MS-025, MS-026): the question offers the Data Modernization /
  Contact Center alternative as primary, but neither is an allowed primary
  offering for those Platforms (ALLOWED map, and the derived guard). The
  build keeps those rows under SWAP and says so; the five Data Cloud rows
  swap.
- **Catalogue derivation (Tab 12), for the catalogue owner, not fixed:**
  Cross-Channel Orchestration (P2C1.5.6) and Real-Time Decisioning (P2C4.2.2)
  link only to Agentic Workforce; Marketing Automation Platform (P2C1.5.1)
  links to no offering. `mapping.v_scope_item_offering` stays as evidence on
  the review screen and in `dq.v_offering_link_contradicts_catalogue`.

### Not done, on purpose

- No load on Development. The branch carries the source set, 0019, the
  loader and the application; `make db-gate` proves them on a fresh database.
  The product owner's approval is awaited before the gate job runs them there.
- The four rulings are not decided by the build: 35 rows wait on the review
  screen (D-M1). The 12 classification proposals are not written by the
  build either (deviation 1).

## The Scope Item as one record, and editing a published item (2026-10-05, v1.27.0)

Release C of PLAN.md §31 (§31.4), built to the approved plan. Two things: the
thirteen fields of a Scope Item now read as **one record** wherever they are
shown, and an Administrator can **edit a published item** with a reason, the
edit reaching the estimates still being built and no further.

**One component, four places.** `ScopeItemRecord` (an identity row; the long
text in full width with blank markers, Scoping Questions one per line; a
compact estimating grid whose hours cells carry the source column names as
tooltips) replaces the trace panel's 26-row ladder, Scope Item Maintenance's
field grid (which had left Scoping Questions out), the Candidate drawer's
field list, and gives the Workspace line editor a *The Scope Item* block
showing the **snapshot** exactly as the line holds it. It renders what it is
given and reads nothing: a snapshot stays a snapshot, and AC-042 proves a
master description changed by SQL around the application does not reach a
saved line.

**Editing (one migration, DDL approved in §31.4.3, `schema.sql` and `0001`
untouched).** `0018_scope_item_edit.sql` adds `govern.scope_item_edit` — one
row per edit: the changed fields before and after, the reason, and how far
the refresh reached — written once (the application role may insert and read
it and may not update or delete it: probes G19, G20); and adds
`LINE_REFRESHED_FROM_LIBRARY` to `insight.estimate_event`'s vocabulary, the
first alteration of a `schema.sql` CHECK by migration (D-C3): a value added,
none removed. `PUT /api/admin/scope-items/{si_id}/fields` (Administrator)
takes the editable fields and a reason. Editable: Template name (the natural
key must stay unique → 409 `NATURAL_KEY_TAKEN`), Description (required),
Assumptions, Estimating Factor (a new one joins the vocabulary as publication
adds one), Role (one of the GSIM's), the three hours (monotonic → 422
`HOURS_NOT_MONOTONIC`), Scoping Guidance and Questions. Not editable:
Platform and Group — a request naming either is refused with the rule (422
`FIELD_NOT_EDITABLE`), because the identifier carries the Platform and a Group
move is a mapping decision. A blank stays blank: an emptied field is stored
NULL and shown with the blank marker. Nothing changed → 422 `NO_CHANGE`.

In one transaction: the row changes, `source_row_hash` is recomputed from the
row by the expression `publish_candidate()` uses, `updated_at` moves and
`source_snapshot_id` stays (lineage to the load that created it); the edit
record is written; then, by default (D-C1, a checkbox on), the snapshot of
every line pointing at the item **whose revision is DRAFT or CALCULATED** is
refreshed — the changed `snap_*` fields and `snap_source_row_hash`, leaving
tier, quantity, adjusted hours, reason, deal assumptions and story name as the
builder set them — with one `LINE_REFRESHED_FROM_LIBRARY` event per line and
one audit row naming the counts. A SUBMITTED, APPROVED, SUPERSEDED or
REJECTED revision is **never written**, and the response says so: *"3 lines in
3 editable revisions refreshed; 2 lines in frozen revisions keep their
snapshot."* A CALCULATED revision whose hours moved reports its run as stale
the way the input hash already does and recalculates to the new figure; a
text-only edit leaves the run current. The nightly `GSIM_HOURS_CHANGED`
detection still raises for an item edited without the refresh and does not
raise for one whose lines were refreshed with it.

**The rule this bends, and why it still holds** (§31.4.2): no screen and no
calculation reads a line from the master; the refresh is an explicit, audited
write by an Administrator into revisions still being built, and a frozen
revision is never written. The builder sees it: the line carries *library
updated* with the date, the editor and the reason, and the header counts the
lines that moved.

**Where it shows.** Scope Item Maintenance gains *Edit fields…* (the editable
fields, the reason, the refresh checkbox) and the edit history with
before/after; the record names a scouted item's provenance. The Workspace
line gains the record block and the *library updated* marker.

| Check | Result |
|---|---|
| `make db-gate` on a fresh database (0017, 0018 applied; `validation.sql` and `check_validation.py` unchanged) | PASSED, 21 grant probes |
| Backend suite (`test_scope_item_edit.py` AC-C02..C06; the review-pass tests for the scout and for this release) | 845 passed |
| Acceptance suite (AC-042 the record in four places from the snapshot; AC-043 the edit, the refreshed line, the blank; AC-006 unchanged) | 46 passed |
| `db/measure_budgets.py` | 27 of 27 inside budget — after one fix: `dq.v_offering_link_contradicts_catalogue` (0016) re-derived the catalogue per decision row and the planner nested it at 11 s for a 50-row page once estimates filled in; 0018 replaces it with the derivation taken once (same rows, 0.4 s) |
| `make openapi-check` | 116 paths, matches the application |
| `terraform fmt -check` | **not run here** — terraform is not installed in this session; no infra file changed in this release |
| Source workbooks, GSIM checksum, `load_backend.py` logic, `schema.sql` | untouched |

**Review pass on this release, before it was closed.** An adversarial read
found twelve items; eleven are fixed here, each pinned where a test can pin
it. The two that mattered: (1) migration 0017 had been edited in place after
being applied — the ledger (`db/migrate.py`) refuses a file whose bytes
changed after it ran, so any database that applied v1.26.0 would have
stopped before 0018. 0017 is restored to its applied bytes and the corrected
`publish_candidate()` lives in 0018, where it belongs chronologically. (2)
That function's new line count had overwritten the inherited-bridge count the
publication event records, so every scouted publication would have said it
inherited nothing; the counts are kept apart. Also: the second back-link no
longer reaches a line the scan held out as divergent; the refresh rewrites
the **whole** snapshot (not only the fields of this edit), so a line whose
item was edited earlier without a refresh cannot carry a hash certifying
text it does not hold, and each line's event lists what moved on that line;
the refresh-event read uses the estimate index; hours are taken at the
column's precision (`numeric(8,2)`, 422 otherwise); a rename racing a
concurrent one answers 409, not 500; the edit form compares hours as numbers;
Scoping Questions keep a trailing non-question fragment as written; a staged
draft line carries guidance and questions into its record; a candidate's
record says *CANDIDATE*, not *CUSTOM*. Not changed: a published cluster does
not record lines typed after publication as members — the workspace note is
found by key, not by membership, so the builder is still told the item exists.

**Review pass on release A, carried in this release.** An adversarial read of
the scout found eleven defects, two of which could abort the nightly job; all
are fixed here, each pinned by a test. (1) A custom line whose Platform is not
the GSIM's (a worksheet import's raw text) hit the cluster table's foreign key
and rolled the whole nightly back; the API now refuses such a line
(`UNKNOWN_PLATFORM`) and the scout counts and skips one it finds. (2)
Descriptions made only of stop words crashed the vectoriser; the stop list is
dropped before giving up. (3) The majority estimating factor crashed on a tie
between a blank and a text; a stated factor now wins. (4) After the first run
every custom line said "estimated in 0 other engagements"; a line alone in a
watching cluster now says nothing. (5) A cluster whose exact natural key was
already published could be proposed and fail at publication; it now names the
item. (6) A refresh after publication rewrote the founding record; a published
cluster keeps it and counts the lines still custom beside it. (7) Trigram
similarity is not transitive, so two groups in one run could claim one
cluster; the second now gets its own. (8) The evidence carried a line
identifier; it does not. (9) Members without text were recorded at similarity
1.0; they are 0.0. (10) Publication now also links the same-key copy of a
member line in an estimate that moved on to a new revision between the scan
and the publication. (11) The Jobs confirm for the scout described the nightly
statistics. A cluster is also now named by its most frequent spelling, not the
first member's by chance.

---

## The custom-scope scout (2026-10-05, v1.26.0)

Release A of PLAN.md §31 (§31.3), built to the approved plan. People invent
the same custom scope item in estimate after estimate, and until now nothing
read across estimates to notice. The scout does: it runs as the last step of
`insight-nightly` (and on demand from Jobs → *Run now*), clusters every custom
line not yet in the library by its normalised Platform, Group and Template,
and asks two questions of each cluster — do five or more **distinct
estimates** carry it, and do their descriptions and scoping guidance describe
the same work? A cluster that answers yes to both becomes one SUBMITTED
candidate in the library queue, built from its medoid line (the member whose
text is closest to all the others) with the evidence beside it, for an
Administrator to approve, reject or publish like any other. Everything else is
*watching*, with the reason written down.

**Schema (one migration, DDL approved in §31.3.3, `schema.sql` and `0001`
untouched).** `0017_custom_scope_scout.sql` adds the extensions `pg_trgm` and
`unaccent`; `govern.scout_norm()` and `govern.scout_key()` (the one
normalisation, used by SQL and mirrored in Python, held equal by a test);
`govern.scout_cluster` (one row per cluster: status WATCHING | PROPOSED |
PUBLISHED | MATCHES_EXISTING | BLOCKED_DUPLICATE | DISMISSED, counts, the
medoid, the matched item, the candidate, the evidence as JSON) and
`govern.scout_cluster_line` (the members, each with its similarity to the
medoid, whether it diverges, and the training view's keyed pseudonym for its
owner); `scope_item_candidate.scout_cluster_id`; the job name
`custom-scope-scout` in `govern.job_run`'s CHECK; `govern.publish_candidate()`
replaced so a scouted candidate's publication links **every member line that
sits in a DRAFT or CALCULATED revision** to the new identifier and leaves a
frozen revision untouched (0013's filter); `v_console_overview` counts the
scouted candidates awaiting review and the clusters forming. The jobs role
writes the clusters and proposes the candidate (probe G18).

**One calibration of §31.3.1, recorded here.** The plan set the near-duplicate
test at trigram similarity ≥ 0.92 on the normalised Template. Measured on the
plan's own example, the spaced forms of "Member 360 Household Roll-up" and
"Member360 household rollup" share only 0.70 of their trigrams, so that test
would never have merged them. The test now runs on the **compact key** (the
normalised text with its spaces removed), where those two are one key
(similarity 1.0) and the tolerance is 0.85: a plural ("Household Rollups",
0.89) merges, a different item ("Member 360 Statement Archive", 0.21) does
not. Two spellings that normalise to one key are recorded in the evidence as
*spelling variants*; a trigram merge is recorded with its similarity. The
tolerance, the five-estimate threshold and the two semantic floors (0.45 to
the medoid, 0.55 mean pairwise) are environment settings
(`ESTIMATOR_SCOUT_*`) with the plan's defaults, printed into every cluster's
evidence (D-A1, D-A2).

**What crosses into the shared queue (D-A4).** The thirteen fields of the
medoid line (blanks stay blank; nothing is composed), counts, the hours
median and inter-quartile range per tier, role and factor agreement, the
offering the autolinker *would* choose at publication (a preview, never a
write), and the owners' keyed pseudonyms. No estimate name, client or user id:
the owner ids are read to count distinct builders and are not stored, and the
candidate's `created_by` is the job. An Estimator reads none of it.

**Where it shows.** Candidates gains a *Scouted* filter, a `scouted · 5
estimates · 2 builders` badge, an *Evidence* block in the drawer and *What the
scout is watching* (the clusters by state, with the reason; a dismissed
cluster is re-opened there). Overview gains a tile and an attention row. Jobs
gains the card with *Run now*. The workspace's custom line carries a quiet
note — "estimated in 4 other engagements; proposed for the library", or "this
looks like SI-FSC-013" with *Use the library line instead* (the existing add
and remove, staged) — and the custom-line form gains optional scoping
guidance and questions (D-A5), which promotion now carries into the
candidate. Scope Item Maintenance names a scouted item's provenance. The
connector gains `scout_clusters` and `reopen_scout_cluster`; `list_candidates`
takes `scouted`.

**Rejecting a scouted candidate dismisses its cluster (D-A3)**: the nightly
run only counts "+N estimates since dismissal" against it, and an
Administrator re-opens it by hand, after which the next run decides it afresh.
Two concurrent runs: the second stands down with `ANOTHER_RUN_IN_PROGRESS`
under the nightly's advisory lock, and no FAILED row is written for a refusal.

| Check | Result |
|---|---|
| `make db-gate` on a fresh database (0017 applied; `validation.sql` and `check_validation.py` unchanged) | PASSED, 18 grant probes |
| Backend suite (`test_scout.py` AC-A01..A10 and the normalisation parity; console, connector and walk tests updated) | 830 passed |
| Acceptance suite (AC-041 added: five estimates by two accounts through the UI, the job run from Jobs, the candidate under Scouted with its evidence, approved, published, the five lines carrying the identifier, the item naming its provenance) | 44 passed |
| `db/measure_budgets.py` (two new interactions) | 27 of 27 inside budget |
| `make openapi-check` | 115 paths, matches the application |
| `terraform fmt -check` | **not run here** — terraform is not installed in this session; no infra file changed in this release (the scout runs inside the existing nightly job and in process) |
| Source workbooks, GSIM checksum, `load_backend.py` logic, `schema.sql` | untouched |

---

## The direct GSIM → Productised Offering link (2026-10-05, v1.25.0)

Release B of PLAN.md §31, built to the approved plan and §31.2.8. Every Scope
Item now carries one reviewed **offering decision** of its own — *productised*
under one of the eight go-to-market offerings with one capability, *not
productised* with a named gap cluster, or *enabling* (platform set-up for the
offerings it serves) — instead of inheriting its offerings from the catalogue
derivation through the Group. The derivation (`mapping.v_scope_item_offering`,
thirteen catalogue offerings) is kept, unchanged, as evidence; the Offering
rail, the cards, the trace, estimate attribution, the Results screen, the
workbook, the connector and the console counts read the decision.

**Schema (two migrations, DDL approved in §31.2, `schema.sql` and `0001`
untouched).** `0015_offering_link_vocabulary.sql` adds the labels. `0016_direct_offering_link.sql`
adds `offref.gtm_offering` (8) and `offref.gtm_offering_capability` (70),
`mapping.offering_gap_cluster` (9), `mapping.offering_routing_rule` (19;
the contract's `\b` word boundary becomes PostgreSQL's `\y`),
`mapping.offering_platform_guard` (17), `mapping.scope_item_offering_link`
(one row per item; CHECKs tie the capability to its offering and the shape of
each status; a trigger refuses an offering the Platform guard disallows and a
disagreement with the routing rule that carries no override reason, and
records the rule that fired), `mapping.scope_item_offering_link_secondary`
(surrogate key; one unique expression index at the (item, offering, relation,
capability) grain because the source carries two capabilities for one pair),
`mapping.route_offering()`, the APPROVED-only views
`v_scope_item_offering_link` (offering grain) and
`v_scope_item_offering_decision`, `mapping.filter_by_offering_link`, two data
quality views (`dq.v_items_without_offering_link`,
`dq.v_offering_link_contradicts_catalogue` — the derivation disagreeing with the
decision is a worklist, not an error), `estimate.estimate_offering` (the
offerings on a deal, one lead) and `estimate.estimate_line_offering_resolution`
(one row per line; an override needs a reason). `v_console_overview` is
replaced to count decisions. `estimator_app` cannot insert or delete rules and
cannot write gap clusters or guards (probes G16, G17).

**The reference set.** `handoff/sources/offering_map/MAP-2026-10-05-v2/`
(14 files, checksummed; `seed/verify_sources.py` now checks 21 files) is
loaded by `seed/load_offering_map.py` after `load_backend.py`, idempotently:
reference rows `ON CONFLICT DO NOTHING`, a decision only for an item that has
none, rationale from the workbook's Reason column. All 387 decisions load
**PROPOSED** with origin REFERENCE — 261 productised, 87 enabling, 39 gaps —
and 238 secondary links. The trigger accepted every reference row, so the
reference and the rules agree. Approval is bulk by confidence (D-B2: High,
Medium, then the eleven Low rows one at a time), audited per row; an
Administrator does it from the Offering review screen or the connector.

**Routing, autolink and the resolver** (`backend/app/offering_link/`).
`routing.route` asks the database; `route_in_python` is the same rules in
Python for the hold-out, and the two agree on all 387 items and the contract's
30 new-item cases (0 mismatches). `AutoLinker` (scikit-learn TF-IDF over the
approved decisions, D-B4) scores a new item and `autolink.apply` writes to
policy D-B1(a): AUTO_LINK (≥ 0.75) → APPROVED, `reviewed_by = 'autolink'`,
listed as *auto-linked, unconfirmed*; AUTO_OFFERING_CONFIRM_CAPABILITY
(≥ 0.60) → APPROVED with the capability to confirm; REVIEW → a PROPOSED
suggestion; a productised score with no routed offering writes nothing. Both
thresholds are environment settings (`ESTIMATOR_AUTOLINK_AUTO_THRESHOLD`,
`ESTIMATOR_AUTOLINK_OFFERING_THRESHOLD`). Publishing a candidate calls it and
audits `AUTOLINK_SCOPE_ITEM`. The resolver places each line on a deal in order
OVERRIDE > HEADER_MATCH > OFF_HEADER_CAPABILITY > NOT_PRODUCTISED > ENABLING >
NEW_ROW; a frozen revision is never re-resolved, a new revision copies its
rows, and *Hours by productised offering* on Results and in the workbook sums
to the scope total because the enabling, not-productised and not-resolved rows
are in the table. Offerings on the header are optional (D-B5). The label
vocabulary is one table on both sides (`labels.py`, `common.tsx`), held equal
by a test.

**Hold-out gate (D-B6), `qa/offering_map/holdout.py`, 59.8 s, all pass.**
Known group (leave-one-out over the 387 reference decisions, each item scored against the other 386): 0 auto-links to a wrong offering,
auto-saved status+offering precision 0.988, full AUTO_LINK precision 0.963,
42.9 % auto-saved. New group (each item scored with its own Platform and Group withheld from training): 0 wrong,
1.0, 1.0, 20.2 % auto-saved.

**One decision surfaced, recorded here because a test changed.** The contract
places the five Agentforce delivery items (SI-AGF-009, -010, -011, -014, -016)
as *productised* under Agentic Workforce. The capability rail still names them
without a capability; the half of the "a service activity reaches no offering"
rule that spoke of offerings is superseded by the decision, and
`test_scope_items` / `test_stage_f` say so.

**What was replaced.** The seven-offering exception and classification
screens, their connector tools (`decide_offering_exception`,
`decide_offering_classification`) and `dq.v_items_without_offering` leave the
application; the Offering review screen (`admin/offering-review`), the rules
page (`admin/offering/rules`) and six connector tools take their place.
`docs/MCP_CONNECTOR.md` and `docs/ADMIN_CONSOLE.md` are updated.

**Review pass, before the release was closed.** An adversarial read of the
whole diff (static, plus read-only probes of the local database) found one
defect that mattered and five smaller ones; all six are fixed here, each with
a test. (1) The validator trigger re-ran the routing check on every UPDATE,
so retiring or re-prioritising a rule made every affected PROPOSED row
undecidable — a reviewer could not even reject it. The trigger now validates
on INSERT and when the decision itself changes (status, offering, capability,
override reason); a review is checked against the rules as they stood when
the decision was written. (2) An override naming an unknown capability was
reported as `OVERRIDE_NEEDS_REASON`; it is `UNKNOWN_CAPABILITY` now. (3) A
reviewer's replacement or a relink that changed an item's kind left the
secondary rows of the old kind standing (an item moved to enabling still
"also delivered" two offerings on the rail); the secondary rows now follow
the decision — the kind that no longer fits is REJECTED, never deleted, and
an enabling decision inherits its ENABLES rows from its nearest precedent.
(4) *Show the Low rows* set two URL filters in two navigations and the second
discarded the first. (5) Saving the deal's offerings deleted and re-inserted
every row, losing who added each and when; the rows that stay keep their
provenance. (6) The link preview refitted the TF-IDF model per keystroke; it
is cached on the approved set's count and latest review. The contract's copy
of the GSIM in the source set (`scope_items.csv`) is reconciliation evidence
and is never loaded; the loader says so.

| Check | Result |
|---|---|
| `make db-gate` on a fresh database (0015, 0016, both loaders; `validation.sql` and `check_validation.py` unchanged) | PASSED, 17 grant probes |
| Backend suite | 807 passed (803 before the review pass) |
| Acceptance suite (AC-003, AC-008, AC-014, AC-022 rewritten for the decision; fixture approves the reference set and asserts 387 approved / 261 productised) | 43 passed |
| Hold-out gate | all five gates pass, figures above |
| SQL / Python routing parity | 387 items + 30 cases, 0 mismatches |
| `db/measure_budgets.py` (three new interactions) | 25 of 25 inside budget |
| `make openapi-check` | 112 paths, matches the application |
| `terraform fmt -check` | **not run here** — terraform is not installed in this session; the gate job's command line gained one step (`load_offering_map.py`) and `verify_sources.py` now runs unconditionally. Run it in the Development release |
| Source workbooks, GSIM checksum, `load_backend.py` logic, `schema.sql` | untouched |

---

## v1.24.0 deployed to Development (2026-10-05)

Released by the product owner from Cloud Shell after PR #21 merged (`4384dcc`).
Image `v1.24.0-4384dcc`, replacing `v1.22.0-830a9c7`. **v1.23.0 was never
deployed on its own**, so this release carried both: estimates visible only to
their builder and everyone's to the workspace owner in the Admin Console
(§28), and the estimate-safe query console, the cut-down Database console and
the dataset snapshot no longer run from the app (§29). Neither version has a
migration. One workspace owner, as before (§29, the withdrawn §30).

| Step | Result |
|---|---|
| Checkout | `main` at `4384dcc`, `VERSION` 1.24.0; tree identical to `aec05c6`, the commit CI tested |
| Cloud Build | SUCCESS, 2m16s; `tsc --noEmit` passed inside the image |
| Gate job brought to the new image (targeted apply) | 1 changed |
| `estimator-db-gate` | execution `estimator-db-gate-4sk5b` completed successfully |
| Full apply, first attempt | **failed before changing anything**: refreshing `google_logging_metric.failed_sync`, Cloud Shell could not open a connection to `logging.googleapis.com` over IPv6 ("connect: cannot assign requested address"). The plan it had computed was the expected 0 / 4 / 0 |
| Full apply, re-run directly (`terraform -chdir=infra/development apply -var image=…`, no rebuild) | 0 added, 4 changed, 0 destroyed: the service and the three jobs |
| Deployed image (`gcloud run services describe`) | `v1.24.0-4384dcc`, as built |

**What this does not prove, stated plainly.** The gate job's own log was not
read here, so "no migrations to apply" is what the release contains, not what
the log was seen to say. Between the first attempt's failure and the re-run,
the gate job already ran the new image while the service still ran the old one.
With no migration in either version that window changed nothing, but it is the
shape of gap the release script exists to close, and it is why a failed final
apply should be re-run promptly rather than left.

---

## Administrators query the database, never anyone's estimates (2026-10-05, v1.24.0)

The product owner asked for three things: Administrators able to query the
database without seeing other people's estimates; the Database console's
unclickable, unnecessary wording cleaned out; and features that cannot be done
through the app — the dataset snapshot named — removed. PLAN.md §29 has the
decisions and what was removed, item by item. No DDL, no grant change.

**The database decides what a statement read, not the console.** The first
idea, scanning the statement's text for `estimate.`, fails to a view, a
function, or a table name built inside a string. So the statement runs, and
then, in the same transaction, PostgreSQL's per-transaction scan counters
(`pg_stat_xact_user_tables`) are asked which tables it scanned. Before any code
was written that was probed on PostgreSQL 16 against fourteen shapes of
statement; every route to an estimate table was counted, including a statement
that failed halfway (under a savepoint, the counters survive the rollback). An
Administrator who is not the owner gets `ESTIMATE_DATA` and no rows — and no
error text either, because `estimate_name::int` answers with the name.

**The same probe found a hole that predates this release.** `query_to_xml`
runs a string as SQL, and a string assembled at run time —
`'select set_con' || 'fig(''role'',''postgres'',true)'` — switched the
console's role away from `estimator_app`, past the guard §25.5 added. Writes
stayed impossible (the transaction is READ ONLY); the read confinement did not
hold. The evaluators are now refused for everyone, the owner included, and a
role that is not the configured one after the statement withholds the answer
as a backstop. `pg_stats` is refused to anyone but the owner: it shows a
column's most common values without scanning the table, so the counters cannot
see it.

**The Database console is the query box and two links.** The facts card, the
Cloud SQL Studio and Cloud Shell links, the Auth Proxy and gate-job commands,
the roles list and the grants table are gone. Studio and the proxy from Cloud
Shell are the two routes v1.18.0 proved do not reach this private-IP instance;
the rest was description. The links that stay — the instance and its logs in
Google Cloud — open and work.

**The dataset snapshot is not run from the app.** Development gives it no
schedule and the app refuses it outside Production, so its Run now could only
ever refuse. The endpoint answers `NOT_RUNNABLE_HERE` before a run is opened,
and its card appears only where Terraform schedules it. The job is untouched.

**One workspace owner, as before.** The same day, three accounts were named
as workspace owners and the setting was changed to take a list (`f1cceeb`).
The product owner withdrew that before it was released: the deployment keeps
exactly one owner, the account whose Google Cloud project the application runs
in. The change was reverted (`git revert`), leaving every file as it is in
`e11db66`, which is the tree the checks below ran on. Each environment's
`owner_email` stays a single address.

Each new behavioural test was run against `main` and watched to fail: all 20
new or changed tests in `test_estimate_visibility.py` and
`test_console_endpoints.py`.

| Check | Result |
|---|---|
| `make db-gate` on a fresh database | PASSED |
| Backend suite | **732 passed** (716 + 16 new) |
| Live check against the running app | an Administrator's catalogue query answered; direct, view, error-path and string-built reads of estimates refused; the owner answered |
| `make openapi-check` | matches the application |
| Frontend typecheck and build | clean |
| Playwright acceptance, fresh database | **43 passed**; AC-035, AC-036, AC-038 and AC-040 updated |
| `schema.sql`, migrations, grants, seed logic, source workbooks | untouched |

---

## An estimate is its builder's; everyone's are the owner's, in the console (2026-09-30, v1.23.0)

The product owner: *"for admin, the app allows view of all estimates within the
my estimate section and the admin console. The owner is the one who should be
able to see all estimates but only on his admin console."* PLAN.md §28 has the
decision, and a table with every route that returns estimate content, what it
did before and what it does now. No DDL.

**My estimates is everyone's own list now, the owner's included.** The "All
estimates" switch that every Administrator had is gone, and the API refuses
`scope=all` for everyone. An estimate opened by its address — read, validate,
export, import — answers only its builder: `_estimate_for` has one ownership
check for read and write alike.

**Everyone's estimates are read in the console, by the workspace owner only.**
All estimates, Files (exports, imports, re-minting a download link) and the
query runner moved from `ADMIN` to `require_owner`. The query runner went with
them because it runs as `estimator_app`, which can `SELECT` the whole estimate
schema: leaving it open would have left the rule one statement away. The rest
of the Database console stays every Administrator's. The console's estimate
drawer used to read through the workspace's own endpoint; it now has its own
read-only one, `GET /api/admin/estimates/{id}`, and each read is audited as
`READ_ESTIMATE_AS_OWNER`. The owner does not open someone else's estimate in the
workspace either — "only on his admin console" was taken literally.

**One real gap found on the way.** `POST /api/lines/{id}/promote` checked the
library role and nothing else, so any Administrator holding a line's id could
promote someone else's custom line into the library queue — copying its name,
description and hours for every Administrator to read. It now requires the
line's builder, through the same `_revision_for` as every estimate route. The
interface only ever offered the button on your own editable estimate, so no
screen changes; the tests that had a Steward promote an estimator's line were
restructured so the Steward builds the estimate they promote from.

**Left as they are, and said so in §28.3:** the audit log still shows estimate
names to Administrators; a direct `READ` database login (`estimator_readonly`)
can still `SELECT` the estimate schema; a deployment with no
`ESTIMATOR_OWNER_EMAIL` has nobody who reads everyone's estimates (Development
sets it); the Estimate Approver role is untouched.

Each new behavioural test was run against the code before its change and
watched to fail: twelve of them, across the new `test_estimate_visibility.py`,
the rewritten Administrator test and the export-link test. The ones that pass
on both sides pin what must not change (the builder's own access, the owner's
download and query).

| Check | Result |
|---|---|
| `make db-gate` on a fresh database | PASSED |
| Backend suite | **716 passed** (702 + 14 new; the 29 that encoded the old rule brought in line) |
| `make openapi-check` | matches the application (one new path) |
| Frontend typecheck and build | clean |
| Playwright acceptance, fresh database | **43 passed**; AC-040 new; AC-013 and AC-036 updated |
| `schema.sql`, migrations, seed logic, source workbooks | untouched |

---

## v1.22.0 deployed to Development (2026-09-30)

Released by the product owner from Cloud Shell after PR #19 merged
(`830a9c7`). Image `v1.22.0-830a9c7`. The Terraform plan was 0 to add, 4 to
change, 0 to destroy — the service and the three jobs moving to the new image.
The product owner confirmed the changes landed. The health endpoint's output
for this release was not shared here, so it is not quoted.

An earlier attempt the same day rebuilt `v1.21.2` twice: the Cloud Shell
checkout could not pull because its GitHub token had expired. It was stopped,
a new fine-grained read-only token was issued, and the release was re-run once
the checkout had pulled `830a9c7` and `VERSION` read 1.22.0.

---

## The workbook reads like a client document (2026-09-30, v1.22.0)

The product owner asked for the Excel output to be polished and the same rules
applied across the application. PLAN.md §27 has the table of what was asked,
what was already true, and what changed. No DDL.

**The file was called estimate.xlsx, whatever it was stored as.** The export
wrote `<client>_<estimate>_FullEstimate.xlsx` to the bucket and then served it
with a hard-coded `Content-Disposition: attachment; filename="estimate.xlsx"`.
It is now `<Project> - <Client>.xlsx`, with an RFC 6266 `filename*` so an
accented client name survives.

**Two of the five rules were already true, and are recorded as such.** A fixed
row defaulted to quantity 1, and resolved as quantity × hours: the database
function has multiplied every row by quantity since migration 0001, and the
existing export test was already asserting that a fixed item at quantity 3
resolves to 48, not 16. What was missing was the flag. `FIXED_WITH_QUANTITY` is
a calculation warning, an amber Review Flag on the workbook row, a count on the
Summary, and a marker on the workspace row and the results table.

**The estimating factor reads one of three ways everywhere:** `Fixed estimate`,
`Per unit — <unit>`, `Undefined`. The last is a label only; a test exports a
blank-factor line and reads the source and snapshot columns back as NULL.

**One stale database, caught before it misled.** The first test run failed on
the Primary Offering assertion — which this release does not touch. It failed
identically on unmodified `main`: the local database was a week old, left over
from the last session. Rebuilt with `make db-gate`, it passed. The local
LibreOffice would not open any workbook at all (a one-cell file included), so
the sample workbook was rendered by reading every cell, fill, font and width
with openpyxl and screenshotting it in Chromium; that caught nothing wrong in
the workbook and one mistake in the renderer.

Each new behavioural test was run against the code before its change and
watched to fail: the two warning tests without the calculation change, the four
workbook tests without the export change.

| Check | Result |
|---|---|
| `make db-gate` on a fresh database | PASSED |
| Backend suite | **702 passed** (680 + 22 new) |
| `make openapi-check` | matches the application |
| Frontend typecheck and build | clean |
| Playwright acceptance, fresh database | **42 passed**, AC-039 new |
| `schema.sql`, migrations, seed logic, source workbooks | untouched |

---

## v1.21.2 deployed to Development (2026-09-23)

Released by the product owner from Cloud Shell with `infra/scripts/release.sh
drive-indexer-493611 development` — the first run of the release path that
migrates before it deploys. Image `v1.21.2-d46f84f`, replacing
`v1.20.1-3be3de2`.

| Step | Result |
|---|---|
| Cloud Build | SUCCESS, 1m51s; `tsc --noEmit` passed inside the image |
| Gate job brought to the new image (targeted apply) | 1 changed |
| `estimator-db-gate` | exit 0 — `migrations complete: 3 applied, 11 already in place` (0012, 0013, 0014); `roles.sql`; `apply_db_users: done`; not re-seeded; `ground_provenance()` |
| Full apply | 4 added (the dataset pepper: `random_password`, secret, version, jobs IAM binding), 4 changed (the service and three jobs) |
| Deployed image | `v1.21.2-d46f84f`, as built |
| `/api/healthz` | `{"status":"ok","version":"1.21.2","env":"development","database":"ok"}`, 200, 0.70s |

**What this does not prove, stated plainly.** The gate printed *"this database
has been used (approvals, or Scope Items published or deleted); the
fresh-database gate does not apply"* and did not run `validation.sql` — correct
for a Development database with approved bridges, but it means the deployment
is evidence that the three migrations apply cleanly to real, used data, and
not evidence that `validation.sql` passes on it. And migration 0014's runtime
path cannot run on Development at all: `dataset-snapshot` refuses outside
Production, so the pepper reaching the view in a deployed environment is first
tested in Production.

The pre-flight found one hazard worth keeping: `database_users` is absent from
Development's `terraform.tfvars`, and the gate treats that map as the complete
membership. `terraform output database_users` returned `{}`, so nothing was
revoked — but an environment where someone does hold a direct login must have
the map in its tfvars before a release, or the gate removes them.

---

## The two migrations are approved (2026-09-23)

The product owner approved migrations 0013 and 0014 on one condition — "If it
doesnt change the schema then it is approved." PLAN.md §25.2 is now marked
approved, §25.7 gives 0014 the proposal it never had, and §25.8 records how the
condition was tested rather than asserted.

A database was built from 0001 to 0012, `pg_dump -s` taken, both migrations
applied, and the dump taken again. Sixty-three lines of difference, containing
pg_dump's own random run label, `CREATE EXTENSION IF NOT EXISTS pgcrypto`, the
`UPDATE` inside `govern.publish_candidate`, and the `owner_hash` expression in
`insight.v_training_line`. Filtering for `CREATE TABLE`, `ALTER TABLE`,
`ADD COLUMN`, `CREATE INDEX`, `ADD CONSTRAINT`, `GRANT` and their siblings
returns nothing. `gsim.scope_item` is byte-identical across the two dumps at its
24 columns.

The conversation also corrected something worth keeping. Adding or deleting a
Scope Item is not a schema change: it is an INSERT or UPDATE on
`gsim.scope_item` through `govern.publish_candidate()` or the importer, and 387
to 388 needs no migration at all. A migration changes the shape of the database,
not its contents.

---

## Fifty findings, answered (2026-09-23, v1.21.2)

Seven agents read the whole tree independently, each hunting one class of
defect: code that reads correctly, passes its tests, and breaks under
concurrency, load or deployment. Fifty findings came back.
`REVIEW_FINDINGS.md` is the ranked list with the evidence; PLAN.md §25 records
the decisions and the two DDL proposals. All fifty are fixed here.

**The worst of them was three commits old and mine.** v1.21.1 moved the commit
into the HTTP middleware so a write was durable before the client heard about
it. FastAPI builds the response for a RAISED exception outside the dependency's
exit stack, so on every 404, 409 and 422 the pool had already rolled that
connection back and taken it before the middleware committed it — and under load
another request held it by then, which made THAT request's half-written
transaction durable. Two agents found it separately; one measured it at 39 of
240 transactions wrongly committed at the production pool size, against 0 of 240
with the middleware commit disabled. The fix is one line: withdraw the handle
when the dependency exits.

**Three findings had a test arguing for them.**
`test_both_buttons_run_the_same_job_in_the_cloud` asserted that the offering
drift report and the catalogue synchronisation dispatch the same Cloud Run job —
which they did, and that was the defect: in the cloud the button documented as
"a report rather than a change" applied a whole catalogue release. The contract
suite overrides `get_db`, so the real dependency ran in none of its 587 tests,
which is how the middleware bug went in and out unnoticed. And
`test_auth_fails_closed_without_explicit_local_env` tested the one case that was
already safe. A test that describes the behaviour rather than the requirement
defends a defect as loyally as it defends a feature.

**What was latent and is now closed.** The development identity stub was reached
by a bare `else`, so any ESTIMATOR_AUTH_MODE that was not exactly "oauth" or
"iap" — one trailing space was enough — trusted an unverified header in any
environment, while three docstrings claimed otherwise and the console put a
green tick on it. A release built an image and applied Terraform and touched the
database not at all, so a release carrying a migration put new code live against
the old schema; the gate now runs first, and applies roles.sql with it. The
training export's owner column was an unsalted SHA-256 of a @zennify.com address
over a domain that IS the staff table, reversible with one join, while
`pseudonymised` was recorded as true.

**Deployment-shaped defects no test could see.** uvicorn was never PID 1, so it
never received SIGTERM and no shutdown was ever graceful. Two upload routes did
a database round trip per worksheet row on the event loop. `healthz` froze the
whole process for thirty seconds whenever the database was slow, taking down the
two endpoints written to survive exactly that. Three checks in `verify_iam.sh`
could not fail, one of them because a variable assignment sat after the `-c`
script and the KeyError went to /dev/null. Alert policies in every environment
fired into nowhere. `cloudbuild.yaml` had no timeout while blocking on a 1800s
job.

**Migrations 0013 and 0014.** Publishing a Scope Item linked the originating
line without filtering on the revision's status, so it edited SUPERSEDED
revisions — forbidden outright — and, because si_id is in the calculation input
snapshot, made their export refuse CALCULATION_STALE for good. Taking si_id out
of the hash was the tempting fix and would have bricked every frozen revision in
the database at once; PLAN.md §25.2 records why it was rejected. 0014 keys the
dataset pseudonym with a per-deployment pepper. Writing 0013 I rebuilt the
function from `handoff/database/schema.sql` and silently reverted migrations
0004 and 0008 with it; the suite caught it. For a function, the live definition
is the last migration that defines it, not the schema of record.

**Gates.** `make db-gate` passes on a fresh database. 652 backend tests pass, up
from 587 — every fix carries one, and for each of the security- and
correctness-critical fixes the fix was reverted and the test watched to fail
before it was kept. All 41 Playwright acceptance tests pass.

## The write was answered before it was durable (2026-09-23, v1.21.1)

Five CI runs, four different acceptance tests, every one of them passing
locally. I spent three of those runs treating it as four flaky tests, and twice
wrote a confident explanation that the next run disproved. The tests were right
and the application was wrong.

**The artefact ended the argument.** The previous release started keeping
Playwright's failure context; the captured page showed the interface saying
`second.admin@zennify.com registered.` above a list of users that did not
contain them — thirty seconds later, and permanently, because nothing refetches.

**The mechanism.** `get_db` yields a pooled connection and the pool's context
manager commits on exit. FastAPI runs a `yield` dependency's exit code *after*
the response is sent. So the caller was told a write succeeded while it was
still uncommitted, and a follow-up read arriving on the same keep-alive socket —
served on a different pooled connection — saw the state from before it.

**Measuring it needed two details, and I got both wrong first.** The first probe
used `urllib`, which opens a fresh TCP connection per call: the handshake alone
is wider than the window, and it reported 0% across 80 writes on a machine whose
real rate was 15%. I nearly abandoned the hypothesis on that evidence. The
second was load — Python threads share the GIL, so my "CPU pressure" was one
core of nothing. With a keep-alive socket and six busy *processes* pinned beside
the server and PostgreSQL on two cores:

| | reads that missed their own write |
|---|---|
| before | 9 of 60 (15%), landing 5.9–21.2 ms late |
| after | 0 of 60 (0%) |

The suite under the same constraint: eight runs, two failures before, none
after. `qa/concurrency/read_after_write.py` keeps the measurement, with both
traps written into it.

**The fix** is where the commit happens, not whether: `get_db` publishes the
connection on `request.state` and the HTTP middleware commits it while the
response is still in hand. Unconditional, so a refusal still commits its ledger
row as before; the contract suite publishes nothing and keeps its rollback.

**What I would do differently.** Three rounds of this were spent adjusting
assertions and timeouts on the theory that CI was slow. The thing that actually
moved the investigation was keeping the failing page — and I only added that
after the fourth failure. A test that cannot say what it saw is a test that
invites exactly the guessing I did.

| Check | Result |
|---|---|
| `qa/concurrency/read_after_write.py`, contended two cores | 15% → 0% |
| Acceptance suite, 8 runs under that constraint | 2 failures → 0 |
| `make db-gate` on a fresh database | PASSED |
| Backend suite | 587 passed |
| `make openapi-check` | 106 paths, matches |
| Frontend typecheck and build | clean |
| `schema.sql`, migrations, seed logic, source workbooks | untouched |

---
## A failure can be answered (2026-09-22, v1.21.0)

The product owner approved PLAN.md §23. An Administrator now answers a failed
job run, with a reason, and it leaves the Overview without leaving the record.

**Why not the cheap fix.** Ageing a failure out of the attention list after N
days needed no schema change and would have shipped in an hour.
`govern.job_run` exists so a dead job is "flagged rather than a silence nobody
notices" — its own table comment — and a failure that goes quiet because time
passed is that silence arriving on a timer. So the run keeps its status and its
error, stays in the Jobs screen marked with who answered it and when and why,
and the act is in the audit ledger. Nothing is deleted and nothing is hidden.
The rule is the one the application already applies to an hours override: an
override without a reason is rejected, so a silenced failure without a reason
is rejected too, in the Pydantic model and again by a CHECK constraint.

**No reaper.** An abandoned `RUNNING` row is closed by the `POST` that answers
it, not by a sweep. Until someone answers it the register goes on saying
truthfully that the run never finished; inventing a `finished_at` the system
never observed would be worse than the stale row. `acknowledged_at IS NULL OR
status = 'FAILED'` holds that shape in the database rather than in the code.

**A gap in my own v1.20.2 fix, found while reading the screen.**
`execute_cloud_job` sends no overrides on purpose, so the button and the
schedule cannot drift apart, and the job template carries no `--allow-nonprod`.
The Jobs screen always sends `allow_nonprod: true`. So my v1.20.2 guard — which
tested `not body.allow_nonprod` — never fired from the console, and a deployed
non-production environment still dispatched a snapshot job that could only
refuse and leave a failure nothing could clear. That is the exact path that
produced the reported symptom. Outside Production the cloud path is now refused
outright, whatever the body says, and a test pins it.

**Three test defects of my own, all the same shape.** `_job_health` reads
`DISTINCT ON (job_name)` the LATEST run, and I twice wrote tests that inserted
an older row and then asserted on it: once against another test in the same
file, once against AC-033's import at the end of the suite. Both passed alone
and failed in company. The lesson is in the comments now: in a suite that
shares a database, a fixture row has to be the newest or it is not the row the
screen reports.

| Check | Result |
|---|---|
| `make db-gate` on a fresh database (migration 0012 applied) | PASSED |
| Backend suite | 585 passed |
| Acceptance suite (AC-001..038, 41 tests) | 41 passed |
| `make openapi-check` | 106 paths, matches |
| Frontend typecheck and build | clean |
| `handoff/database/schema.sql` | untouched |
| Grants, `roles.sql` | unchanged — 0011 already grants table-level UPDATE, so no `apply_grants.sh` |

---
## A guard rail is not a failure (2026-09-22, v1.20.2)

The product owner reported that failures on the Admin Console's Overview are
permanent. I had read the code and proposed a fix. Then I was asked to *test*
it, and testing changed the answer.

**The two I had read were both real, and both reproduced.** A failed
`scope-item-import` stays in the attention list for ever — aged 400 days in the
database it is still there, and there is no route in the whole API to clear it
(`acknowledge`/`dismiss`/`clear`: none). An abandoned `RUNNING` row is never
closed by anything — aged 400 days it still reads `status=RUNNING`,
`finished_at=NULL`. For contrast, a *scheduled* job does self-clear: nightly
failed, nightly succeeded, and the Overview was clean. So the permanence is
specific to the on-demand job, exactly as reported.

**Testing found a third that reading had not, one click from the Jobs screen.**
`dataset-snapshot` is Production-only, and its guard was raised *inside*
`register.recorded()`. That context manager catches every exception —
`HTTPException` included — closes the run `FAILED` and re-raises. So clicking
*Run* outside Production returned the correct refusal and left a
`dataset-snapshot failed` that nothing could ever clear, because the job cannot
succeed outside Production. A refusal was being recorded as a failure.

The fix is placement, not logic: the guard now sits above the run register on
both the in-process and the Cloud Run paths, so a refusal is settled before a
run is opened. Hoisting it above the cloud dispatch matters —
`ESTIMATOR_SNAPSHOT_JOB` is set in the deployed service, so Development takes
that path and the local fix alone would not have reached it.

**What the sweep covered, and what it found.** Every admin `GET` in the
specification, 57 routes, exercised as an Administrator: no 5xx, no transport
error. All eighteen console screens walked in a browser: every one rendered its
own heading, no console error, no uncaught exception, no response at or above
400. The job machinery run for real end to end.

**Three acceptance-suite failures that were mine, not the product's.** A
reseed left an orphaned `uvicorn` on port 8123 holding a pool to the dropped
database, and Playwright's `reuseExistingServer` reused that corpse — so every
page fell back to the landing screen and the first test failed on a missing
release badge. `ss -lptn` had not shown the process, which is why I killed the
wrong thing twice. Worth writing down: when the suite fails at test one with a
signed-out page, suspect the server before the code.

| Check | Result |
|---|---|
| Both reported defects reproduced against the running application | confirmed |
| Third defect found and fixed | refusal no longer opens a run |
| `test_a_refused_job_leaves_no_failure_behind` on the unfixed code | fails (`assert 3 == 2`) |
| Every admin GET route, 57 of them | 0 × 5xx |
| All 18 console screens in a browser | 0 errors, 0 responses >= 400 |
| Backend suite | 578 passed |
| Acceptance suite, clean seed | 40 passed |
| `make db-gate` on a fresh database | PASSED |
| `make openapi-check` | 105 paths, matches |
| `schema.sql`, migrations, seed logic, source workbooks | untouched |

---
## Measuring the dark theme instead of looking at it (2026-09-22, v1.20.1)

The v1.19.0 entry below ends by saying the dark theme was "verified at 1440px in
both themes". It was looked at. Looking is not verification, and a report that
words could not be read in the console's dark mode was correct.

I wrote a contrast audit instead of opening another screenshot: walk every
element that carries its own text, composite its colour and its opacity over the
first opaque background behind it, and hold the pair to WCAG AA. Run across
eighteen console screens it found **11 failing pairs in dark and 32 in light** —
the light theme, which nobody had complained about, was the worse of the two.

**Three defects, none of them visible to `tsc`, `vite build` or a glance.**

- **A rule that outranked every button it had not heard of.** The dark theme's
  fallback for unclassed buttons was written as
  `button:not(.primary):not(.secondary):not(.linklike)`. That selector does not
  mean "a button with no class"; it means "a button that is not one of these
  three", and at six classes of specificity it beat `.pill.role.fixed` (three).
  A role pill arrived with `--deep-teal` behind `--on-accent` and was repainted
  `--paper` behind `--ink`, in the dark theme only. It is now
  `button:not([class])`, which is what the comment above it always claimed.
- **Dimming stacked on dimming, in one theme only.**
  `.console[data-theme="dark"] .console-main button:disabled` added
  `opacity: 0.5` on top of an already-muted ink: 1.82:1 for a disabled
  *← Back*. Light had no such rule. The disabled ink is now a token,
  `--disabled-ink`, deliberately below AA — an inactive control has to read as
  inactive, and WCAG 1.4.3 exempts it — but held to a 3:1 floor in both themes,
  so "inactive" no longer means "invisible".
- **A border value used as text.** `--faint` is documented as "disabled, dashed
  borders". Eleven rules used it for prose: the breadcrumb separator, the tile
  subtitles, the console footer. 2.02:1 in light, 3.37:1 in dark. Text that
  recedes now uses `--faint-ink`; `--faint` keeps the borders it was drawn for.

**The same mistake three times, which is the pattern worth recording.** Each was
one value doing two jobs — a fallback standing in for a class test, a border
colour standing in for an ink, an accent standing in for both the light and the
dark accent. `--side-bg` and `--on-accent` in v1.19.0 were the same mistake. The
palette now separates them: `--faint-ink`, `--disabled-ink`, `--warn-ink` (the
amber as *text*; `--deep-gold` stays the amber *fill* behind `.badge.stale`,
which must stay amber) and `--side-accent` (the rail is dark in both themes, so
its accent cannot be the theme's accent — `--bright-teal` on it was 4.13:1 in
light). `--muted` moved from `#567a7c` to `#4e7173`, which was 4.46:1 on the
application ground and is now 5.07:1.

**Result: every enabled text pair in the console clears AA in both themes.** The
five that remain are disabled controls, at 3.22:1 to 4.13:1 against their 3:1
floor.

**The audit is now AC-037.** A screenshot cannot fail a build. The test runs the
same measurement over twelve screens in both themes and prints the ratio, the
selector, the two colours and the offending words for anything below the line —
confirmed by reverting one token and watching it name every consequence. That is
the correction to the v1.19.0 entry: the check that catches this is arithmetic,
not attention.

| Check | Result |
|---|---|
| Contrast audit, 18 screens, dark | 0 enabled pairs below AA |
| Contrast audit, 18 screens, light | 0 enabled pairs below AA |
| Acceptance suite (AC-001..037, 40 tests) on a fresh seed | 40 passed |
| AC-037 proven to fail: one token reverted | named all 21 consequences |
| Backend suite | 577 passed |
| `make db-gate` on a fresh database | PASSED |
| `make openapi-check` (the spec carries VERSION) | 105 paths, matches |
| Frontend typecheck and build | clean |
| `schema.sql`, migrations, seed logic, source workbooks | untouched |

---
## Answering the QA and connector audit (2026-09-22, v1.20.0)

Three agents were run over v1.19.0. The three gates were green the whole time —
345 backend tests, no OpenAPI drift, a clean typecheck and build — so
everything here is a defect the suite did not reach. Seventeen findings, one
product-owner decision, and one uncomfortable pattern: **the two most serious
findings were in code written five days earlier**, in the query console of
v1.18.0, and both were places where the code's own comment promised something
it did not do.

### The product owner's decision

> "Scope item mapping should not be written straight to approved until confirmed."

`PUT /admin/scope-items/{si_id}/mapping` and `.../classification` wrote their
rows at `APPROVED` with `reviewed_by` set to the caller. They were the only
place in the application where linkage was *declared* rather than reviewed, and
the connector's own server instructions say the opposite to every model that
connects: *"Linkage is reviewed, not computed."*

Both now write `PROPOSED` — the column's own default in `schema.sql`, not a new
state — and the Capability Mapping Review queue confirms them.
`decide_item_link` and `decide_capability_classification` already existed for
exactly these two tables, so nothing was built and no DDL was touched. Until a
reviewer confirms it the item goes on resolving to its Group's approved bridge:
`v_scope_item_feature` counts only APPROVED narrowing and the derived views read
only APPROVED classifications, so a proposal reaches no filter, no offering and
no estimate line. Clearing still takes effect at once, because it returns the
item to a baseline a reviewer already saw.

One thing the audit caught on the way: the classification upsert kept
`mapping_status = 'APPROVED'` on conflict, so changing a classification silently
inherited the approval a reviewer gave the **previous** one. It now returns to
the queue and clears `reviewed_by`.

### The two HIGH findings, both mine

**The ledger recorded only the runs that worked.** `record_audit` sat after the
statement check and after `except psycopg.Error`, and the `HTTPException` rolled
the request's transaction back with it. So the one class of event the ledger
most needs — an Administrator attempting a write — was the only class never
recorded, under a docstring that says "Every run is audited with the statement".
Refusals and failures are now *returned* rather than raised, so the audit row
written in the same transaction is committed with the response, and every row
carries an `outcome`.

**The one-statement guard was bypassable.**

```
SELECT '-- ' AS a FROM gsim.scope_item LIMIT 1; DELETE FROM auth.app_user
```

The comment stripper was not literal-aware. The `--` inside the string made it
discard the rest of the line, taking the real semicolon with it, so the
semicolon check saw one clean statement and psycopg's simple query protocol ran
both. Nothing was written — the read-only transaction held — but the file's own
comment says *"one would not be enough"*, and one was all that was left.

It is now a scanner that understands `'…'`, `E'…'` with backslash escapes,
`"…"`, `$tag$…$tag$`, `--` and nested `/* … */`, masking each to equal length so
offsets still line up with the text sent to PostgreSQL. The same change fixes
the opposite error: `SELECT 'a;b'` and `SELECT $x$ a ; b $x$` were refused for
containing a semicolon that is part of the text.

### The rest of the console

| | |
|---|---|
| 1000 rows × 20 kB = 20 MB in a 512 MiB container | a 4 MB budget beside the row cap, 32k per cell |
| a second pooled connection while holding the first | its own connection outside the pool, four at once, 503 `QUERY_BUSY` beyond that |
| `cur.description` is `[]` — falsy, not `None` | a zero-column result reports its row |
| the storage probe file leaked on a failed check | a `finally` |

### The imports

- **Any unreadable upload was a 500.** `openpyxl.load_workbook` with no guard,
  on flow F08 — an estimator's own path — while its sibling thirty lines away
  answered 422 `UNREADABLE_FILE` for the same file. A renamed .csv or half a
  download is the person's file, not a fault.
- **No size or row bound** on the worksheet upload, where the governed importer
  has had 5 MB and 2000 rows since it was written.
- **`only_rows: []` committed every row.** `if body.only_rows` read an explicit
  empty list as "no filter" — the exact opposite of what someone who deselected
  every row asked for.
- **Re-discarding overwrote the reason** the import was discarded for.

### The connector

Six `decide_*` tools said *"Needs the Reviewer role"*; the routes are gated on
`identity.GOVERNED`, which is `("ADMIN",)`. `CAPABILITY_MAPPING_REVIEWER` is a
real seeded role, so someone holding exactly it got a blanket 403 that read like
a bug. `propose_scope_item` pointed at a legal-set endpoint and "one of the six
roles" that the catalogue did not expose — `vocabulary` and `legal_binding_set`
are tools now, 51 in total. `data_quality_view` took a free string where the
route has a closed list of ten. `create_estimate` and `add_line` hid the
idempotency keys their routes were built for. The three mapping-link lists hid
pagination and truncated at 500 on exactly the lists approvals are decided from.
`create_revision` claimed it was not destructive while permanently superseding.
`update_line` silently preferred `clear_override` over `adjusted_hours`; both
together is 422 now.

And `x-estimator-channel` was read from any inbound request, so any signed-in
caller could stamp `channel = connector` on their own audit rows — the one claim
the field exists to make. It is believed only with a token minted per process
that never leaves it. The test that should have caught this was called
`test_a_forged_channel_header_from_outside_is_still_a_browser_request` and
asserted the opposite of its own name.

### What the tests do now that they did not

- `backend/tests/test_mcp_contract.py` — 208 assertions diffing all 51 tools
  against the application's own OpenAPI document, with no database and no
  requests. FastAPI drops an unknown body field rather than refusing it, so the
  next bug of the `lifecycle_status` shape is a silent no-op the catalogue walk
  cannot see: it asserts reach. **This would have caught the original bug
  without a database.**
- The catalogue walk asserts **effect**: it reads each write back — the five
  settings, the quantity and tier, the override *with its reason*, the cleared
  override, the retired lifecycle — and sends the thirteen optional properties
  it had never sent, so a rename of any one fails CI.
- **AC-036**: the query console had zero end-to-end coverage despite carrying
  four test hooks. It now runs a question, a refused write, a literal semicolon,
  the hidden-comment bypass, the row limit, and checks the refusals reached the
  ledger.
- The export link: tampered token, expired token, a token signed for another
  export, the 410 when the file has expired, `CALCULATION_STALE` against
  `NO_CALCULATION_RUN`.

### Gate result

| Gate | Result |
|---|---|
| `make db-gate` on a fresh database | PASSED |
| Backend suite | PASSED |
| `make openapi-check` | matches (105 paths) |
| `tsc --noEmit`, `vite build` | clean |
| `handoff/database/schema.sql`, `db/migrations/*`, source workbooks | untouched |

Deliberately left, and named in PLAN.md §22.6: `GET /api/estimates` still has no
pagination; there is no client-credentials grant, so no machine-to-machine
integration without a person's refresh token; and there is no external
identifier on any entity, which is DDL and needs approval.

---

## The Admin Console goes dark (2026-09-22, v1.19.0)

The console had a dark top bar and a dark navigation rail with a light panel
between them — the one arrangement that reads worse than either theme on its
own. It is now dark by default, with a switch in the rail's foot and the choice
remembered per browser.

**One scoped token block, no per-screen work.** `.console[data-theme="dark"]`
redefines the palette the whole stylesheet already uses, so 40 console rules,
every table, card, input and button followed with nothing else touched. The
estimator workspace keeps the light theme deliberately: people read source text
there all day.

Three tokens had to be added first, and they are the interesting part:

- `--side-bg` — the rail's background was `var(--ink)`. `--ink` is *text*; the
  rail merely shared its value in the light theme. Flip the palette and the
  navigation inverts to near-white. A surface and a text colour that happen to
  match are still two different things.
- `--on-accent` — `button.primary` hardcoded `color: #fff`. Correct on a deep
  teal, wrong on the brighter teal dark needs.
- `--accent-hover` — the same button hovered to `var(--ink)`, which in dark is
  the text colour: a white button.

**What the screenshots caught that the build could not.** A bare `<button>` in
this stylesheet inherits the font and nothing else, so the browser's own chrome
shows through. On a light page that passes unnoticed for years; on a dark one
it is a glaring white pill. The Database console's *Run* was one, and so was
every *Copy*. Run is now `primary` — it is the primary action and always was —
and unclassed buttons inside the dark console get the secondary treatment.

I found that by running the application and looking at it, not by reading the
diff. `tsc` and `vite build` were clean before the fix and after it; neither has
an opinion about contrast.

Verified at 1440px in both themes on Overview, Health and Database console: no
console errors, the switch survives a reload, and the light theme is unchanged
apart from the three token substitutions. The acceptance suite now asserts the
default, the toggle and the persistence, so a theme that forgets is a failure
rather than a surprise.

## An Administrator could not ask the database anything (2026-09-16, v1.18.0)

The product owner spent the better part of an hour trying to run one `SELECT`
against Development and could not. Not through Cloud SQL Studio, which failed
with a bare "attempt failed". Not through the Cloud SQL Auth Proxy, which said
`instance does not have IP of type "PUBLIC"`. Not as the `postgres` superuser,
whose password was retrievable the whole time and made no difference.

Nothing was broken. Every piece was working as designed, and the design had a
hole in it.

### What the analysis found

The instance has no public address (TRD-SEC-003) and answers only inside its
VPC. **Cloud Shell is not in that VPC, and neither is Cloud SQL Studio's
connect path.** §19.5 built a careful three-step grant — Terraform creates the
Cloud SQL IAM user, the gate job grants the level, the console records and
verifies the request — and every step worked. It granted a login to a door
nobody could walk to.

RUNBOOK §6a made it worse by asserting two things that were not true: that the
proxy with `--private-ip` works "in Cloud Shell", and that Studio reaches the
private-IP instance "with no proxy". Both were written from the shape of the
architecture rather than from a machine that had tried it.

The gate job was the one thing that did work, because it runs *inside* the VPC —
which is the observation the fix turns on.

### The fix

The service is in the VPC too, and `db/bootstrap/roles.sql` already grants
`estimator_app` SELECT on every schema. It can ask on the Administrator's
behalf. `POST /api/admin/database/query` takes one statement and returns rows;
System → Database console grew a box to type it into.

It borrows the application's reach and none of its write privileges. Four
guards, because one is a single point of failure:

| Guard | Stops |
|---|---|
| Must begin `SELECT`/`WITH`, comments stripped first | `DELETE`, `DROP`, `-- harmless\nDELETE …` |
| No second statement | `SELECT 1; DROP TABLE …` |
| Transaction opened READ ONLY | a data-modifying CTE, `SELECT INTO`, a writing function |
| Its own connection, rolled back either way | anything touching the request's transaction |

Plus `statement_timeout` at 15s, since the pool holds ten connections, and a
row cap that says when it cut. Every statement is audited under the person's
address.

Eight tests, one per guard and one for the ledger. The writing-CTE test earns
its place: `WITH gone AS (DELETE …) SELECT` passes the first guard on purpose
and is refused by the third, which is the only way to show both are load-bearing.

### What I got wrong, and what it cost

No DDL, no migration, no new grant — `estimator_app` could already read
everything. The capability was available the whole time and simply had no door.

I spent that hour handing over commands instead of reading the architecture:
the proxy from Cloud Shell, `--private-ip` from Cloud Shell, `make db-gate`
without saying it needs a local PostgreSQL and the repository directory, a
placeholder inside a runnable command twice. Each was a guess dressed as an
instruction. The fix took one pass through `db.py`, `roles.sql`, `console.py`
and `identity.py` — which is where I should have started when the first
`404` arrived, and the same lesson the `/healthz` entry above records.

Gated on ADMIN alone, not on `database_users` as well: that map is Terraform's,
and needing an apply before an Administrator may count a table is exactly the
friction this removes. Writing stays a person's own IAM login at READ_WRITE. A
console that can write to a governed database is a different decision, and one
nobody has asked for.

## OAuth client secret rotated (2026-09-16)

The Development OAuth client secret was exposed in plaintext in an assistant
transcript and in terminal scrollback during the v1.17.2 deployment. It has been
rotated and the exposed value revoked.

| | |
|---|---|
| New secret fingerprint | `sha256[:16] = 886e25e682326328` |
| Secret Manager | `estimator-oauth-client-secret`, new version, old version destroyed |
| Old secret | deleted from the OAuth client; no longer authenticates |
| Verified | tfvars and Secret Manager fingerprints matched; sign-in confirmed after deletion |

The value never appeared in this repository, in a Terraform output, in a plan or
in a commit. `iap_client_secret` is `sensitive` in `variables.tf` and arrives
from `infra/development/terraform.tfvars`, which `.gitignore:12` excludes.

Terraform's plan was `1 to add, 1 to change, 1 to destroy`. The add and destroy
are the secret version, which `secret_data` forces to be replaced rather than
updated; the change was an empty `scaling` block that Cloud Run repopulates
server-side after Terraform removes it — a standing no-op diff on this service,
not a change, and worth declaring explicitly in the module to stop it recurring.

### The handling rule this cost us

A secret moves browser → editor buffer → gitignored file, and nowhere else. Not
through a shell command, where it lands in history and scrollback; not through a
chat, where it is retained. Both of those happened during this work — the
original exposure was mine, in a deployment instruction. Verification never
needs the value: a truncated SHA-256 of the file and of
`gcloud secrets versions access latest` proves they agree without either being
displayed, and that is what confirmed this rotation.

## The office-hours stop, and the probe that turned it into an outage (2026-09-16, v1.17.5)

Development was deployed on v1.17.4 and working. Hours later it answered
`Service Unavailable` — Google's, 19 bytes of it, on every address.

The cause was ours and it was two separate decisions meeting badly.

**The schedule.** v1.17.1 stopped the Cloud SQL instance outside 07:00–20:00
Pacific on weekdays. I set that window from the project's region. The people who
use this environment work outside those hours and at weekends: the session that
found the 503 was at 09:23 UTC, which is 02:23 Pacific, squarely inside the
stop. The window was closed exactly when they arrived. Asked when the Estimator
is actually needed, the answer was "outside hours and on the weekends only" —
the precise complement of what was configured.

**The probe.** The Cloud Run startup probe called `/healthz`, and `/healthz`
opens the database. A probe that opens the database makes the database a
precondition for the service existing at all: with the instance stopped, no
container could ever become ready, Cloud Run had no healthy instance, and it
answered everything with its own bare 503 — including the welcome page, which
needs no database and would have been perfectly able to say what was going on.

Either alone is survivable. A wrong window with a process-level probe is a site
that loads and reports its database is down. A database-coupled probe with an
always-on instance is a latent fault nobody meets. Together they are an outage
with no explanation on the page.

### What changed

`sql_office_hours = { enabled = false }` for Development, which removes both
Cloud Scheduler jobs, the `estimator-sql-schedule` identity and its
`cloudsql.editor` binding. The variable's own default was already `false`, so
nothing new inherits a window.

The startup probe now calls `GET /api/startup`, which returns the release and
the environment and touches nothing. `/healthz` and `/api/healthz` keep the
database round trip, because whether the database is reachable is a real
question — it simply is not the same question as whether this process can
serve. A test replaces the pool with one that raises on every connection and
asserts `/api/startup` answers 200 while `/api/healthz` answers 503 with
`"database": "unreachable"`, so the two cannot be recoupled by accident.

### As deployed to Development (2026-09-16)

Applied from `d5622f7`. Image
`estimator:v1.17.5-d5622f7`, digest `sha256:beb3a99da347602729210f9708bb484d8ab7b07054524e4b633de9584f7533c2`.
`0 added, 5 changed, 4 destroyed` — the service and the four jobs took the new
image, and `estimator-sql-start`, `estimator-sql-stop`, the `cloudsql.editor`
binding and the `estimator-sql-schedule` service account are gone.

Verified on the live service:

```
$ curl -s https://<run address>/api/startup
{"status":"ok","version":"1.17.5","env":"development"}

$ curl -s https://<run address>/api/healthz
{"status":"ok","version":"1.17.5","env":"development","database":"ok"}

$ gcloud scheduler jobs list --location=us-central1 --format='value(name)'
estimator-catalogue-sync
estimator-insight-nightly
```

The two answers are the point of the release: the first is what the platform
probes and it names no database, the second names one and says it is reachable.

The full Development state after this apply: Cloud Run on its own `run.app`
address with `ingress_mode = "run_url"` and no load balancer, `db-g1-small`
zonal Cloud SQL on private IP running around the clock, four Cloud Run jobs,
two schedules at 16:00 UTC, four buckets with lifecycle rules, and Artifact
Registry keeping the ten most recent images.

### What I would keep from this

The saving was real and I reported it as a number. What I did not do was ask
who would be looking at the screen at 02:00 Pacific, and the answer turned out
to be: the only person using it. A saving measured only in dollars is not
measured. The schedule itself is sound and stays in the module for any
environment where a window genuinely fits — with the probe fixed, reinstating
it now costs availability of the database rather than of the whole service.

## Google owns `/healthz` on a run.app address (2026-09-16, v1.17.4)

Development came off the load balancer. `ingress_mode = "run_url"`, the seven
`google_compute_*` resources destroyed, ingress reopened to `all`, and the
service answering on its own address. The forwarding rule that ran whether
anyone used it or not is gone, which was the point.

Then the first verification command failed and stayed failed:

```
$ curl -s -o /dev/null -w '%{http_code}\n' https://<run address>/healthz
404
```

Three facts could not all be true. `/healthz` is registered in `main.py` before
every router and before the SPA mount. The catch-all answers an unknown path
with the welcome page and a 200, so this service has no code path that produces
a 404 for that address. And the Cloud Run startup probe is an HTTP GET on
`/healthz` — a container that 404s it never reaches Ready, yet the revision was
Ready and serving.

The resolution was in the response, not the code. `content-length: 1568`,
`referrer-policy: no-referrer`, and a body titled `Error 404 (Not Found)!!1`:
Google's own error page, manufactured at the frontend before the request
reached Cloud Run. A four-path probe with a negative control settled it:

| Path | Result |
|---|---|
| `/healthz` | 404, Google's page |
| `/healthz2` | **200, the application** |
| `/statusz` | 404, Google's page |
| `/varz` | 404, Google's page |

Google's frontend reserves the `…z` health-path family on `*.run.app` and
answers those addresses itself. A load balancer forwards to the serverless
network endpoint group without that interception, which is why this was
invisible for every release up to now and appeared the moment the balancer
came down. It is a property of the address, not of the removal — nothing about
the cutover was wrong.

Nothing in the product was affected. The console's Health screen calls
`/api/admin/health`; no frontend code calls `/healthz` at all, and the startup
probe reaches the container directly. The only thing that was broken was the
operator's ability to ask the service whether it was alive.

So the check now answers at two addresses. `/healthz` stays for the probe;
`/api/healthz` is the same handler at a name Google does not claim, and it is
what the runbook, uptime monitoring and any external check should call. A test
asserts both answer and that they answer identically, so the pair cannot drift.

I record two wrong turns, because the record is worth more than the appearance
of a clean diagnosis. I first read the 404 as the ingress flip not having
landed, which cost a round of checks against a service that was already
correct. I then proposed an edge-cached negative response, which a
cache-busting query string disproved immediately. Neither guess was grounded in
the response headers, and the headers held the answer the whole time.

## Every Overview tile was a dead link (2026-09-15, v1.17.3)

Found by the product owner on the deployed Development environment, minutes
after v1.17.2 went live: *"The overview section is not working when you click
the components."*

Exactly right, and the cause is one line of mine in `console/components.tsx`.
`StatTile` navigated by hand:

```
window.history.pushState({}, "", to)
```

The router runs under a basename (`main.tsx`: `APP_BASE = "/app"`). A `<Link
to="/admin/candidates">` resolves that to `/app/admin/candidates`; the bare
`pushState` wrote `/admin/candidates`, which is **outside** the basename, so
the catch-all route bounced every tile click to the front page. The synthetic
`PopStateEvent` was the second half of the same mistake: React Router v6 does
not learn about navigation that way.

Every other card in the console used `<Link>` and worked, which is why the job
cards and the screen cards were fine and only the tiles were dead. `StatTile`
now uses `<Link>` like the rest, and no hand-rolled navigation is left in the
frontend.

**Why the tests did not catch it.** AC-034 read the tiles and asserted their
numbers. It never clicked one. A tile is a way in, not a label, and the test
now says so: it clicks the candidates tile, asserts the address is
`/app/admin/candidates`, asserts the destination screen actually rendered, and
goes back. Verified both ways — the test fails on the old component at exactly
the URL assertion, and passes on the new one.

| Check | Result |
|---|---|
| Acceptance suite | 38 passed |
| AC-034 against the OLD component | fails at the URL assertion, as it must |
| Frontend build, type-checked | built |
| `make openapi-check` | matches the application |
| Hand-rolled navigation remaining in the frontend | none |

---

## Serving without a load balancer (2026-09-15, v1.17.2)

§20.3 named the load balancer as a lever I would not pull unasked, because
removing it trades away the network boundary. The product owner asked for it
directly: *"If there is a way this application can properly function without a
load balancer the better. It skyrockets monthly billings."*

It can. The application has been portable since v1.8.0 and nobody noticed: the
session cookie is host-only, the connector falls back to the request origin,
and the module's own comment has said since then that in oauth mode "the load
balancer is a router, and the application is the gate". Only one env var ties
the service to a hostname.

### `ingress_mode`, per environment

| Mode | Hostname | Monthly | Used by |
|---|---|---|---|
| `load_balancer` | `var.domain` | a forwarding rule, always | Production |
| `domain_mapping` | `var.domain`, **unchanged** | nothing | Development |
| `run_url` | Cloud Run's own address | nothing | Staging |

Development takes `domain_mapping` deliberately. The address people already use
does not change, which means the OAuth client's authorised redirect URI does
not change either — and a wrong redirect URI is the failure that breaks every
sign-in at once with no warning. Staging takes `run_url`, because nobody
bookmarks Staging.

### What is honestly given up

In both cheaper modes ingress opens to all. The comment beside `public_invoker`
used to name three independent bounds; the first is gone in those modes and the
comment now says so instead of continuing to claim it. What remains is what the
application enforces and always did: a session cookie this deployment signed on
every `/api` route, a callback that issues one only for a verified
`@zennify.com` account with matching state, and an unauthenticated surface that
is the welcome page, the bundle and the sign-in round trip. Never data.

Removing the router does not move the gate. It does remove a layer, and that
layer is what would otherwise stop an unauthenticated request reaching the
process at all. Production keeps it.

`auth_mode = "iap"` cannot work without a backend service to attach the proxy
to. A **precondition on the Cloud Run service fails the plan** rather than
letting a deployed environment fail every sign-in. So the §12 rollback now
costs a load balancer, which is worth knowing before it is wanted.

### Two sharp edges, both documented in RUNBOOK §8

The DNS cutover for `domain_mapping` has a window: the hostname stops resolving
to a working target between the apply and the new records propagating. And
`run_url` changes the origin, so `<address>/auth/callback` must be added to the
OAuth client before anyone signs in, and `public_url` is supplied on a second
apply from `terraform output run_service_uri` — the pattern `iap_audience`
already established.

| Check | Result |
|---|---|
| `make db-gate` on a fresh database | PASSED |
| Contract suite | 335 passed |
| Acceptance suite | 38 passed |
| Frontend build, type-checked | built |
| `make openapi-check` | matches the application |
| `terraform fmt -check`, module and three stacks | passes |
| `terraform validate` with provider schemas; the apply | **not run here** — the registry is unreachable from this container |
| `google_cloud_run_domain_mapping` against a real region | **not verified** — Google still labels mappings a preview and not every region offers them. `run_url` is a one-line fallback; `load_balancer` restores exactly what is deployed today |
| Application code | unchanged: nothing in it knew about the load balancer |

---

## Keeping a small workload small (2026-09-15, v1.17.1)

v1.17.0 acted on the billing analysis. Asked to look at the whole Google Cloud
component for a small internal workload, I measured it before changing
anything: the fully seeded database is **32 MB**, the largest table is 15 MB,
and TRD-PRF-004 expects fewer than fifty concurrent users. The data is about
one six-hundredth of the disk beneath it.

That finding reframes the bill. Almost none of it is driven by use; it is
fixed overhead per environment. So this release does not chase the tier
further. It bounds the things that grow forever, states the billing mode
rather than inheriting it, and takes the free wins on an environment that is
reseeded from source files anyway.

### What grew without bound, and now does not

**Every bucket had versioning on and no lifecycle rule.** Each superseded
object was kept for ever: every re-uploaded catalogue file, every overwritten
export. All four buckets now bound the archive by count and by age. The two
whose current objects are regenerable — `exports`, because a workbook is
rebuilt from the revision's own frozen snapshot on demand, and `sdw-uploads`,
because a worksheet is consumed at import — expire those too. `sources` and
`datasets` keep their current objects: catalogue releases and pseudonymised
training snapshots cannot be regenerated.

That has a consequence in the application, so the application handles it. An
export **record** now outlives its **file**. The download used to fail on the
missing object; it now answers `EXPORT_FILE_EXPIRED` and says to export the
revision again. A test deletes the file and asserts the message.

**Artifact Registry kept every image ever pushed** — a Node build, Python,
pandas, the Postgres client and the Auth Proxy, once per release. A KEEP
policy now holds the most recent releases whatever their age, so a rollback
target always exists, and a DELETE policy removes what is older.

**The database disk could only grow.** It now has a ceiling, and the module
default drops to 10 GB, still three hundred times the working set. Development
stays at 20: a Cloud SQL disk cannot shrink, and pretending otherwise would
fail the apply.

### The rest

- `cpu_idle = true` on the Cloud Run service, with Cloud Run's own default
  limits written down beside it. Request-based billing is now stated rather
  than inherited; an instance lingering after a burst costs nothing.
- Development gives up point-in-time recovery and keeps 7 backups instead of
  14. The gate job reseeds it from the source files, so a point between two
  daily backups buys nothing there.
- Staging takes the office-hours stop and the same backup posture while
  keeping Production's **size**. It exists to prove a promotion, not to be
  available.
- The monthly dataset snapshot is left unscheduled outside Production. It
  fired on the 1st whatever the weekday, the instance is up only on weekdays,
  and the application refuses it outside Production regardless — so all it
  could ever do elsewhere was write a failed run to the register. It stays
  runnable on demand from the console.

### Three levers deliberately not pulled

The load balancer on each environment, regional high availability on
Production, and whether Staging needs to exist at all. Each is worth real
money, each trades away something a person should choose rather than an agent:
the network boundary, the recovery posture of a system of record, and the
promotion model. PLAN.md §20.3 states the cost and the trade of each.

| Check | Result |
|---|---|
| `make db-gate` on a fresh database | PASSED |
| Contract suite | 335 passed (the expired-export case added to the existing export test) |
| Acceptance suite | 38 passed. One run failed AC-009's save assertion first, and my initial reading of it as load sensitivity was wrong: it reproduced, and only ever when the seed and the suite ran back to back. The loader dirties tens of thousands of pages and the suite then raced the checkpointer for them on this container's disk. `make seed` now ends with a `CHECKPOINT` beside its existing `ANALYZE`, for the same reason — the seed leaves the database settled rather than leaving it to whoever runs next. Verified: fails without it, 38 of 38 with it. No test was changed |
| Frontend build, type-checked | built |
| `make openapi-check` | matches the application |
| `terraform fmt -check`, module and three stacks | passes |
| `terraform validate` with provider schemas; the apply | **not run here** — the registry is unreachable from this container |
| Source workbooks, checksums, seed logic, `schema.sql` | untouched |

---

## Readiness statement (version 1)

Stated truthfully, on the evidence of `validation.sql` passing end-to-end on every fresh build, the 249-test contract suite, the 33-test acceptance suite and the 22 measured interaction budgets:

- **The GSIM contains only the 387 supplied Scope Items with their 13 supplied fields.** The seed is generated from the checksum-verified workbook by the reference loader; the composite key and identifiers are the workbook's; the 13/188/109/239 blanks are preserved as NULL and reported, never filled.
- **No field value, capability relationship or offering relationship has been invented.** Reference data is the four checksum-verified Pillar files; every bridge, item link and classification seeded from the prototype's evidence is PROPOSED, and only human decisions through the review screens approve anything; offering membership derives solely from the catalogue's Offering-to-L2 mapping, with deviations only as reviewed exceptions carrying a rationale.
- **Capability traceability runs from `SI_ID` through the Group's L4 rows to L2 and rolls up to L1, with L3 as the justification.** The three filters are the database's functions over the same derived views; the same item shows the same trace on every rail (AC-002/003), and a published candidate inherits the whole chain through its Group with no per-item mapping (AC-008, `SI-DC-058`).
- **No filter depends on L4 names or on pillars** — asserted structurally by the acceptance tests against the catalog of filter functions and derived views on every build.

The Phase 5 gate closed on 2026-08-26 against the Development Cloud SQL instance (see Phase 5 above). What remains before go-live is operational, not design: the steward work named in document 01 §17 — approving the seeded bridges and classifications, and filling the 13 known-blank Estimating Factors.

### Release QA — merged to `main` (2026-08-27, v1.3.0)

Run against the merged tree at `194a1a6`, not the branch:

| Check | Result |
|---|---|
| Working tree clean, `0001_schema.sql` byte-identical to `handoff/database/schema.sql` | MATCH — the schema of record was not rewritten |
| All 7 source checksums (`seed/verify_sources.py`) | verified |
| `make db-gate` on a fresh database — migrations 0001–0006, roles, seed, `validation.sql`, grant probes | PASSED |
| Contract tests | 169 passed |
| Frontend build (type-checked) | built |
| Interaction budgets (TRD-PRF-001) | 22 of 22 inside budget |
| Acceptance suite (browser, fresh database) | 22 passed |
| Upgrade path: 0001–0005 + roles.sql, then 0006 + roles.sql — the order the `estimator-db-gate` job runs | `estimator_app` holds SELECT, INSERT and nothing else on `govern.scope_item_deletion`; probes U1–U4 pass |
| Secrets scan (client IDs, `client_secret`, private keys, API keys) over tracked files | clean |

The upgrade check matters because Development, Staging and Production already
hold initialised databases. Migration 0006 creates the deletion record, and
`roles.sql` — which the gate job re-runs immediately after — grants the whole
`govern` schema to the application before revoking `UPDATE`/`DELETE` on that one
table. Proving that ordering on a database that already had roles, rather than
only on a fresh one, is what says the deployed environments will come out
append-only too.

### The redeploy blocker this found (2026-08-27)

Analysing the redeploy rather than the build turned up a defect in the
`estimator-db-gate` Cloud Run job that would have stopped the next deployment of
every environment anyone had used.

Its reseed guard asked **"does the GSIM hold exactly 387 items?"** and re-ran
`seed/load_backend.py` when it did not. But the count is not a seed marker:
publishing a Scope Item candidate raises it, and — since this release — deleting
a Scope Item lowers it. On either, the job ran the loader against a populated
database, where the very first statement fails on a duplicate key. Reproduced
against a database in exactly that state:

```
psycopg2.errors.UniqueViolation: duplicate key value violates unique constraint "platform_pkey"
DETAIL:  Key (platform_name)=(Agentforce) already exists.
```

No data is lost — the loader is one transaction and rolls back — but the job
exits non-zero, Cloud Build's `--wait` fails the step, and **nothing deploys**.
The environment stays on its old image with no way forward until the guard is
fixed. It was reachable before this release through publication alone; the
delete feature adds a second route to it, which is why it is fixed here.

The guard now asks the question that was meant — **"has the master ever been
loaded here?"** — against `gsim.source_snapshot`, which the loader writes itself
and no application path touches. The validation guard has the same correction:
the fresh-database pass list is asserted only while the database is still what
the seed made it, which is now "nothing approved **and** the GSIM still holds the
row count the snapshot recorded", not "nothing approved" alone.

Verified by extracting the job's own script from the Terraform and running it,
not by reading it: `sh -n` and `dash -n` clean, then executed against four
database states.

| State | Reseed | Run `validation.sql` | Outcome |
|---|---|---|---|
| Empty database (first deployment) | yes | yes | seeded, gate passed, exit 0 |
| Freshly seeded, nothing approved | no | yes | gate passed, exit 0 |
| Seeded, nothing approved, one item deleted | no | no | exit 0 (**old guard: re-seeded and failed**) |
| Used: approvals present, one item deleted | no | no | exit 0 (**old guard: re-seeded and failed**) |

After the simulated redeploy the used database still held its 386 items, its 61
approved platform bridges and `SELECT, INSERT` — and nothing more — on
`govern.scope_item_deletion`.

Rollback was checked in the same pass and is unaffected: `db/migrate.py` iterates
the files on disk and ignores a ledger row with no file, so an older image
reports "already in place" and never touches the new table.

---

## QA before the front-end redesign (2026-10-12, proposal only — PLAN.md §47)

**Date:** 2026-10-12 · **Actor:** accelerate@zennify.com via Claude Code
**Environment:** PostgreSQL 16.15 (Ubuntu 24.04) · Python 3.13.16 · Node 22.22 · fresh database

| Gate | Result |
|---|---|
| `seed/verify_sources.py` | all 129 source checksums verified |
| `handoff/database/schema.sql` vs `db/migrations/0001_schema.sql` | byte-identical |
| `make db-gate` (fresh database, migrations 0001–0024, bootstrap, seed, `validation.sql`, grants) | **PHASE 0 GATE: PASSED**; `check_validation.py`: all checks true, 4 rejections fired, metrics match the facts register; G1–G18 grant probes PASS |
| `backend/tests` | **992 passed, 0 failed** in 736 s |

Note: a first run (`-x`) stopped at
`test_ac_m04_applying_a_reference_change_writes_audits_and_re_resolves_editable_lines_only`
with `lines_re_resolved == 2`: the screenshot session had an editable estimate
carrying SI-DC-037 in the same database, and the test counts every editable line that
carries the changed item. The estimate was deleted and the suite re-run clean. A
test-isolation sensitivity, not a product defect.

No code changed. The proposal, the before/after screenshots and the mockup sources are
in `docs/design/2026-10-12_ui_redesign/`; PLAN.md §47 is awaiting the product owner's
approval of the screenshots before anything is built.

## v1.36.0 — the estimate experience redesigned (2026-10-12, PLAN.md §47)

**Date:** 2026-10-12 · **Actor:** accelerate@zennify.com via Claude Code
**Approval:** the product owner, 2026-10-12 ("Approved, go ahead and build it"), on the fourth round of screens in `docs/design/2026-10-12_ui_redesign/`
**Environment:** PostgreSQL 16.15 (Ubuntu 24.04) · Python 3.13.16 · Node 22.22 · Playwright 1.49 on the pinned Chromium

| Gate | Result |
|---|---|
| `make db-gate` (fresh database, 0001–0024, bootstrap, seed, `validation.sql`, grants) | **PHASE 0 GATE: PASSED** — run four times across the build, last before the acceptance suite and again before the backend suite |
| Acceptance suite `e2e/tests/acceptance.spec.ts` (PRD-AC-001..011 and the rest) | **49 passed, 0 failed** (3.4 min) on the rebuilt screens |
| `backend/tests` on the fresh database | **993 passed, 0 failed** (10 min 20 s) |
| `tsc --noEmit && vite build` | clean |
| `docs/openapi.json` | regenerated for 1.36.0 (134 paths) |

What changed: `frontend/src/components/CatalogueBrowser.tsx` (the card), `TracePanel.tsx`
(Details & mapping), `screens/ScopeCatalogue.tsx`, `screens/Workspace.tsx` (one header, the
line, the panel header), `styles.css`; `backend/app/modules/scope_items.py` (the aligned
sub-capability and the sub-capability names on the list payload, a read of existing views);
`backend/app/modules/exports.py` (sub-capability names in the workbook). No DDL, no migration,
no change to a database view or function. Deviation D-36.1 (category D) recorded in
`docs/qa/DEVIATIONS.md`. Two test-contract notes: AC-042 opens the pane's source drop-down
before reading the record; the line element keeps the `cart-line` class name.

Three acceptance runs failed before the fourth passed, each on a contract the new screens
had to keep rather than on a defect in them: the capability rows were inside a closed
drop-down (the two mapping sections now open with the pane), the line lost the `cart-line`
class the suite finds a line by (kept), and the estimating factor had left the workspace
card (it is on the card's foot, marked by mode, with the role).

## v1.36.1 — QA of the redesign: the linkage held to the views of record, two Overview defects (2026-10-12, PLAN.md §47.5)

**Date:** 2026-10-12 · **Actor:** accelerate@zennify.com via Claude Code
**Request:** the product owner, 2026-10-12 — review the deployed code, check the accuracy of the offering and sub-capability linkage the card prints, and the kind of defect then visible on the Admin Console Overview
**Environment:** PostgreSQL 16.15 (Ubuntu 24.04) · Python 3.13.16 · Node 22.22 · Playwright 1.49 on the pinned Chromium

| Gate | Result |
|---|---|
| `make db-gate` (fresh database, 0001–0024, bootstrap, seed, `validation.sql`, grants) | **PHASE 0 GATE: PASSED** — before the backend suite and again before the acceptance suite |
| `backend/tests/test_linkage_accuracy.py` (new: every published item, simulated approval) | **5 passed** — no disagreement on any of the 387 items |
| `backend/tests` on the fresh database | **998 passed, 0 failed** (8 min 34 s) |
| Acceptance suite `e2e/tests/acceptance.spec.ts` | **49 passed, 0 failed** (2.7 min) on a rebuilt database; one earlier run failed AC-034 on the new assertion itself, which read the tile before its counts had landed and now waits for the breakdown |
| Screen sweep (30 addresses, every console screen and the Overview's deep links) | no page errors, no console errors, no failed requests |
| `tsc --noEmit && vite build` | clean |

What was checked: the card's primary offering against `offering.v_scope_item_offering_decision`
and the primary row of `offering.v_rail`; the Offering rail lists every item its card places;
the card's sub-capabilities against `mapping.v_scope_item_capability` named by
`capref.l2_subcapability`; the aligned sub-capability is in the primary offering's effective
matrix wherever any of the item's is, else the one with the most L4 evidence; the Capability
rail lists every item under its aligned sub-capability; the Details & mapping pane lists the
same rows; `offering.v_integrity_violations`, `v_relationship_violations`,
`v_line_sync_violations` and `v_dq_off_stack` are empty; the workbook prints sub-capability
names for lines from five platforms. The steward's worklists stand as reviewed material
(49 alignment-unsupported items, 4 to align, 16 delivery-service disagreements).

What changed: `frontend/src/screens/DataQuality.tsx` reads and writes `?view=` (every
`/admin/data-quality?view=…` link had landed on the closed cards); `screens/console/Overview.tsx`
— the "Linkage rows awaiting a decision" breakdown names every part of its figure
(classifications and offering exceptions were counted above and missing below), and the three
Data Quality tiles name their view. AC-034 asserts both. No DDL, no view, no API change;
`docs/openapi.json` regenerated for 1.36.1 (the spec carries VERSION — the first CI run of the
pull request failed `make openapi-check` on exactly that line, the version bump without the
regenerated spec; 998 backend tests had passed before it).

## v1.37.0 — the estimate line opens Details or Adjust, no draft badge; the record reads like a document; one offering column in the workbook (2026-10-13, PLAN.md §48)

**Date:** 2026-10-13 · **Actor:** accelerate@zennify.com via Claude Code
**Request:** the product owner, 2026-10-13 — the line's draft badge and its name opening the deal editor replaced by a Details control that opens the Scope Item's details; the Scope Item record arranged with proper titles; the Offering Capability column removed from the Excel export
**Environment:** PostgreSQL 16 (Ubuntu 24.04) · Python 3.12 · Node 22 · Playwright 1.49 on the pinned Chromium

| Gate | Result |
|---|---|
| `make db-gate` (fresh database, bootstrap, seed, `validation.sql`, grants) | **PHASE 0 GATE: PASSED** — before the backend suite and again before the acceptance suite |
| `backend/tests` on the fresh database | **998 passed, 0 failed** — the two workbook tests now assert one offering column and no Offering Capability column, and both fail on the v1.36.1 export |
| Acceptance suite `e2e/tests/acceptance.spec.ts` | **50 passed, 0 failed** (3.5 min), with the new AC-047 (Details opens the record and not the editor, Adjust the editor and not the record, the name opens Details, no badge, the number reads `1` with its tooltip) |
| `make openapi-check` | spec matches the application (regenerated for 1.37.0) |
| `make offering-gates` (contract, relationship, isolation, traceability, alignment, line-sync audit over all 387 items) | **all pass**, line-sync audit **SYNC CONFIRMED** with 0 findings |
| `db/measure_budgets.py` | 30 of 30 interactions inside budget |
| `tsc --noEmit && vite build` | clean |

What changed: `frontend/src/screens/Workspace.tsx` (`CartLine`) — three rows, nothing truncated; **Details** and **Adjust** controls; no DRAFT or EDITED badge (a margin edge and the number's tooltip instead); the scout note and "Add to shared library" moved into Details. `components/ScopeItemRecord.tsx` — the name as heading, then the SI-ID and Platform › Group; sentence-case section titles; the estimating facts in a band; hours with their unit; a `nameless` mode for the line. `backend/app/modules/exports.py` — the Offering Capability column is no longer written; the API is unchanged. Seven acceptance steps that opened the editor by clicking the name now press `adjust-N`.

Two runs on the way: one acceptance run failed AC-034 (the Overview breakdown not loaded within 10 s); the endpoint answers in about 0.6 s and AC-034 passed alone three times out of three, and in the final full run. Another failed AC-046: at 1280×720 the estimate lines panel covered the catalogue card's **Add** button. The card's factor-and-role text was held to one line and pushed Qty and Add past the card's edge (as on v1.36.1); the taller lines now reach that spot. The text now wraps inside the card (PLAN.md §48.4). No DDL, no view change.

CI on PR #27 then failed the offering gates, which had not been run locally: `qa/offering_map/line_sync_audit.py` read the workbook's Offering Capability column to check that every productised row had one, and stopped on `'Offering Capability' is not in list`. The audit now checks that the column is absent and that every productised row has its Productised Offering. Measure B already checks the line's capability against the mapping of record, and that check is unchanged. `resolution_capability_label` in `backend/app/offering_link/labels.py` served only that column and is removed.

## v2 Phase 0 — the schema seam filled: migration 0025, the schema proofs, the grants (2026-10-20, PLAN.md §49)

**Date:** 2026-10-20 · **Actor:** accelerate@zennify.com via Claude Code
**Approval:** PLAN.md §49, the approval list (M-1, R-1, R-2 in this phase) and the CLAUDE.md amendment, approved by the product owner on 2026-10-20 ("Approved") after refinement 1.
**Environment:** PostgreSQL 16.15 (Ubuntu 24.04) · Python 3.13 · psycopg 3.3.6 · Hypothesis 6.170 · Node 22 · Playwright 1.49 · LibreOffice 24

### What was built

- `db/migrations/0025_full_estimate.sql` — S59–S67 exactly as approved (`handoff_v2/approvals/M-1_0025_full_estimate.sql`): rule-set parameters and lifecycle, rate-card immutability without a new column, `calculation_run.triggered_by`, the full-estimate columns of `calculation_result` with the hours-only-or-complete shape, `estimate.staffing_row`, `role_allocation` re-keyed by `(run_id, row_key, week_no)` on the empty table, `estimate.line_allocation` with its guard, run outputs immutable, phase keys and ranges, schema `analytics` (three views) and the guarded grants. The ten differences from the handoff's reference SQL are in `handoff_v2/approvals/M-1_vs_reference.md`. `schema.sql` untouched; `migrate.py` still asserts 0001 is byte-identical to it.
- `db/tests/v2_schema_tests.sql` + `make v2-schema-tests` (wired into `make db-gate`) — 8 checks and 13 rejections, inside one rolled-back transaction; it publishes its own test versions beside the seeded ones and pins the 14 `insight.estimate_event` types literally.
- `db/bootstrap/roles.sql` (R-1: the `analytics` grant block) and `verify_grants.sql` (R-2: G-V1, G-V2).
- `backend/app/errors.py` — seven constraint mappings: `rule_version_is_published`, `rate_card_is_published`, the two `_one_draft` indexes, `run_output_is_immutable`, `line_allocation_line_of_run` and `revision_is_frozen` (0022's guard, which surfaced as a bare 500 before).
- `CLAUDE.md` — the doc 00 §4 amendment, as approved.

### Gate result

| Gate | Result |
|---|---|
| `make db-gate` on a fresh database (migrations 0001–0025, roles, seed, `validation.sql` **unchanged**, grants, `v2-schema-tests`) | **PHASE 0 GATE: PASSED**; `applied 0025_full_estimate.sql`; G-V1 and G-V2 PASS; v2 schema tests: all checks true, 13 rejections fired |
| `backend/tests` on that database | **998 passed, 0 failed** (10 m 03 s) — the v1 suite unchanged |

No deviation. The cluster stopped once between runs (a stale pid after the container's PostgreSQL service was started by hand at the beginning of the session); it was restarted and the gate re-run from a fresh database.

## v2 Phase 1 — the rule set and the rate card seeded from the checksummed sources; V-A1, V-D1, V-C1 (2026-10-20, PLAN.md §49)

**Date:** 2026-10-20 · **Actor:** accelerate@zennify.com via Claude Code

### What was built

- `handoff/sources/estimating/Estimating_Rule_Model.xlsx`, `Rate_Card-2026-10-16.xlsx` and two lines in `handoff/sources/SHA256SUMS.txt` (`verify_sources.py`: all 131 checksums verified).
- `seed/load_estimating_rules.py` — reads `Parameters!A5:D44` (P1–P40, each ID asserted at its row), the ladder `A48:C50`, the location map `A55:C57`, `Calc!E87` and the tier-1 literal of `Calc!I90`; the staffing block per decisions RC and MS; the platforms from `gsim.platform` plus the MuleSoft spellings; the 34 rates with USD asserted. `v2.0.0` PUBLISHED and active, `v1-hours-only` inactive; `PSA-2026-10-16` loaded as a draft then published. Idempotent on `source_sha256`; a changed source aborts. Wired into `make seed` and the Terraform `db_gate` job (which also runs the v2 schema proofs); `cloudbuild.yaml` only executes that job and is unchanged.
- V-A1 and V-D1 in `handoff/database/validation.sql` and V-C1 in `db/check_validation.py` (`--v2`), byte for byte as approved; `make v2-schema-tests` now asserts through the checker.
- `backend/tests/test_seed_estimating.py` — SEED-001..004.
- The two approved v1 replacements that follow from the active rule set changing: `test_vertical_slice.py:36` and `test_estimates.py:13` now expect `v2.0.0` (handoff_v2/docs/13 §11 as amended by refinement 1).

### Gate result

| Gate | Result |
|---|---|
| `make db-gate` on a fresh database (the seed now loads v2.0.0 and the card; validation with V-A1 and V-D1) | **PHASE 0 GATE: PASSED**; `rule set v2.0.0: loaded`, `rate card PSA-2026-10-16: loaded (34 roles, USD)`; validation line 20 true; the eight D2 rows true; v2 schema tests 13 rejections |
| `test_seed_estimating.py` | **4 passed** (SEED-001..004) |
| `backend/tests` on that database | **1151 passed, 1 failed** (10 m 22 s): the one failure was `test_calculation.py::test_hours_by_role_and_platform` asserting `v1-hours-only`, the first entry of the approved §11 replacement list, applied in Phase 3 with the other three; the count includes the Phase 2 engine tests already in the tree |

## v2 Phase 2 and Gate 3 — the engine, proven (2026-10-20, PLAN.md §49)

**Date:** 2026-10-20 · **Actor:** accelerate@zennify.com via Claude Code

### What was built

`backend/app/engine/` (`normalise`, `route`, `timeline`, `staffing`, `trace`, `core`): the pure Decimal
engine of handoff_v2/docs/11, one workbook cell on every step, every number from `params`; the
package contains no numeric literal but 0 and 1 (`test_engine_no_constants.py` walks its AST; the
tier numbers are positions in the vocabulary, "half" is a shift). Tests: `test_engine_golden.py`
(ENG-001..009), `test_engine_edge_cases.py` (the 47-case catalogue of `handoff_v2/qa/edge_cases/`,
whose expectations come from an independent cell-by-cell transcription of the workbook),
`test_engine_params.py` (every parameter moves only its dependants), `test_engine_properties.py`
(Hypothesis, 10 invariants × 500 examples). The LibreOffice parity harness
`handoff_v2/qa/parity/parity.py` writes each case into a copy of the real workbook, recalculates it
headlessly and compares rows, weeks and totals; the independent review lives in `handoff_v2/qa/review/`.

### Gate 3 result

| Proof | Result |
|---|---|
| ENG-001 golden vectors | **23 of 23**: every row in order, every weekly vector, every total to the cent, every check code, every line trace |
| ENG-002..009 | pass (ENG-007: 10 weeks, Principal 50 h, lines 33.333333 / 16.666667, NO_ROUTED_SCOPE + UNMAPPED_ROLE, sums exact) |
| Edge-case catalogue | **47 of 47** |
| Workbook parity (`handoff_v2/qa/parity/PARITY.md`) | **63 match, 0 unexplained**; 4 explained (G-MS03 alias, EC-12c/EC-14/EC-23 whitespace or alias normalisation, the documented MS decision); 4 engine-only (G-7P, EC-05b, EC-21: more than 6 platforms or 52 weeks; G-UNK beyond the workbook). G-D12a/b match with D12 off |
| Invariants (Hypothesis, ≥ 500 each) | **10 of 10**: exact D15 sums; Σ resolved = scope; routed + excluded = scope; contiguous phases with Build between Sprint 0 and UAT; banded or full-time weekly values; lane capacity or LANE_SHORTFALL; price = round(revenue × (1 + pct), 2) and margin ≤ 1 or NULL only at price 0; determinism and line-order independence; monotonicity of weeks in lane hours **per builder count** and of price in risk |
| Parameter sensitivity | **42 of 42** (P1–P40, Calc E87, Calc I90, the location map, the labels) |
| Independent review | the reviewer's engine, written from doc 11 and the workbook alone, agrees with the project engine on every number of the 23 golden and 1,000 random cases; its two check-code findings adopted (below); after them **0 disagreements on 1,023 cases** |

Findings and decisions:
- The Gate 3 claim "adding hours to a lane never reduces total weeks" does not hold across a rung of the builder ladder: the workbook shortens the build when a builder is added (Calc B17/B24; golden G-T03 320 h → 19 weeks, G-T04 321 h → 16 weeks). The property is stated and tested per builder count.
- Review D1: a scoped Solution Architect whose hours exceed the band maximum now raises RATIO_CAPPED (doc 11 §7.3 amended); D2: an empty line set raises NO_ROUTED_SCOPE (§7.5); the Calc I79 guard `platHours > 0` added to the Solution Architect eligibility. None changes a number in any golden, catalogue or random case.
- The per-line figures of `v2_golden_expected.json` are display roundings of the exact shares (up to 1e-6 h and under a cent from the engine's 6 dp residual rule); document 13 compares lines at 1e-4 and 0.01 and the sums exactly (doc 11 §10 amended to say so).
- `Matrix!BF48/BF49` are unrounded in Excel; with whole-dollar rates and banded hours the quantised price equals the workbook's on every case (ANALYSIS.md §3).

## v2 Phase 3 — the calculation is the full estimate: the payload, the settings refusal, the hash (2026-10-20, PLAN.md §49)

**Date:** 2026-10-20 · **Actor:** accelerate@zennify.com via Claude Code

### What was built

`backend/app/modules/calculation.py` rewritten around the engine in the write order of handoff_v2/docs/10
§5: the active rule set and rate card are resolved, the revision's versions and derived size are
stamped before the input hash is taken (so the hash describes the inputs the run used), then one
run, one result, the phases, the staffing rows, the weekly grid and the line allocations are
inserted, the CALCULATED event carries `triggered_by`, and a reconciliation query compares the
stored sums with the result before the request returns (500 `CALCULATION_UNRECONCILED` otherwise;
the transaction rolls back). `backend/app/modules/full_estimate.py` builds the §5.2 payload from a
stored run or from an engine result (Try changes and the publish preview reuse it), and
`visible_to` omits cost, cost rates and the margin before contingency server-side for anyone who is
neither ADMIN nor MARGIN_VIEWER. `backend/app/snapshot.py` adds `rate_card_version` to the hash only
once a revision carries one, so every version 1 hash is unchanged (TRD-V2-CAL-006).
`update_settings` refuses `overall_size` with 422 `SIZE_IS_DERIVED` after the owner and status checks
(403 → 409 → 422, refinement 1). `errors.py` maps the seven new database refusals.

### Gate result

| Proof | Result |
|---|---|
| `make db-gate` | green (validation.sql, grants, v2 schema proofs) |
| `test_v2_api.py` API-001..008, 011..014 | **12 passed** |
| `backend/tests` full suite | **1165 passed, 3 failed** (10 m 45 s) before the fixes below; the three were (a) `test_stage_f.py::test_the_estimate_list_says_when_a_total_is_out_of_date`, a Phase 3 defect: the estimate list's hash was built from a row that did not carry `rate_card_version`, so every freshly calculated estimate read as stale on My estimates — fixed by selecting the column (`estimates.py`), 15 of 15 stage F tests pass; (b) `test_mcp_catalogue_walk.py:145`, an approved §11 replacement applied in Phase 4 with the connector; (c) `test_import_export.py:172`, the export's sheet list, which TRD-V2-EXP-002 changes and which is **not** in doc 13 §11 — raised to the owner at the Phase 4 close |
| §11 replacements applied | `test_calculation.py` (v2.0.0; the 4 settings), `test_console_release.py` (SIZE_IS_DERIVED), `test_vertical_slice.py:36`, `test_estimates.py:13`, `test_import_export.py:225` ("Small", confirmed 2026-10-20) |

## v2 Phase 4 — Try changes, Clear all, the export's five sheets, the connector (2026-10-20, PLAN.md §49)

**Date:** 2026-10-20 · **Actor:** accelerate@zennify.com via Claude Code

### What was built

`POST /revisions/{id}/try` (TRD-V2-API-003): the engine on the revision's lines as they stand, under
the four deal settings given, beside the calculated estimate, with the difference per staffed row
and on the totals and derived values (`full_estimate.delta`); it writes no row and records no event,
reads a frozen revision, and refuses an empty revision 409 `NO_LINES`. `POST /revisions/{id}/lines/clear`
(TRD-V2-API-004): every line of an editable revision at once, 422 `CONFIRM_REQUIRED` without
`confirm: true`, 409 `NOTHING_TO_CLEAR` when empty, 409 `REVISION_IMMUTABLE` on a superseded
revision, one `LINE_REMOVED` event per line and one `CLEAR_LINES` audit row; stored runs are kept
and still reconcile. The export (TRD-V2-EXP-001..003) adds the full estimate's totals, the rule set
and the rate card to Summary, fills the reserved Phases sheet, and adds Staffing (one row per
staffing row, one column per week, `=SUM` totals) and Lines traced; cost rates, cost and the
margin before contingency appear only for ADMIN and MARGIN_VIEWER, by column, and without a
matching run the three sheets say "Calculate to include the full estimate". The connector
(TRD-V2-MCP-001): the instructions describe the full estimate and the visibility rule,
`set_revision_settings` takes the four settings, `try_revision_settings` (read) and
`clear_revision_lines` (write, destructive) map to the new routes; `docs/MCP_CONNECTOR.md` amended.

### Gate result

| Proof | Result |
|---|---|
| `test_v2_api_try_clear.py` API-009, API-010 (two each), API-015 (two), API-016, EXP-003 | **8 passed** |
| `test_v2_visibility.py` VIS-001..004 (analytics joins in Phase 7) | **4 passed** |
| `test_mcp.py:214`, `test_mcp_catalogue_walk.py:145` (approved §11 replacements; the walk now calls the two new tools) | pass |
| `test_import_export.py`, `test_mcp.py`, `test_mcp_catalogue_walk.py` | 51 passed, 1 failed at first: `test_export_requires_a_run_then_produces_the_workbook` lines 172 and 231–232 asserted the three v1 sheets and an empty reserved Phases sheet, which TRD-V2-EXP-002 contradicts and doc 13 §11 did not list; raised to the owner, whose instruction was "All old tests must be updated" — the two assertions now expect the five sheets and the eight phases summing to the run's total weeks (§11 and PLAN §49.4 record it); **18 of 18 pass** |
| `make db-gate` | green on a fresh database (validation.sql, grants, 13 v2 rejections) |

## v2 Phase 5 — Admin Console › Estimating: drafts, impact, publication, the rate card, history (2026-10-20, PLAN.md §49)

**Date:** 2026-10-20 · **Actor:** accelerate@zennify.com via Claude Code

### What was built

`backend/app/rule_params.py`: the rule set as a validated document — the Pydantic `RuleParams`
shape (every key required, no extra key), the publish validation of document 10 §4.1 as a list of
failures (`RULES_INVALID`: ranges, the step, min ≤ max, the ladder's order and its one open rung,
the three locations, every staffed and lane role priced through `pricedAs`, the canonical platforms
and the aliases, the labels as library roles), the placeholder warnings (`RULES_WARNING`, never
blocking), the workbook index (P1–P40, Calc E87, Calc I90; the same map the seed reads by, pinned by
test) and the minor-version rule. It lives outside `app.engine` so the engine keeps its no-literal
rule. `backend/app/modules/estimating_admin.py` (TRD-V2-ADM-001..006): every route under
`require_roles(ADMIN)`; one rule-set draft at a time, created from the active set (`based_on`) and
validated on every save (`SAVE_RULES_DRAFT`); a rate-card draft from the PSA export
(`RATE_CARD_CURRENCY`, `RATE_CARD_INVALID`) or as a copy of the active card with edits; publishing
as the one transaction of document 10 §6 — the draft locked and validated, the open revisions
locked `FOR UPDATE` in `revision_id` order, their impact computed by the engine beside their latest
run, `publish_summary` written while the row is still DRAFT, the version activated and the previous
one deactivated, every open revision recalculated through `perform_calculation` with
`triggered_by = RULE_PUBLISH | RATE_CARD_PUBLISH` and `run_by` the Administrator, one
`RECALCULATE_ON_PUBLISH` audit row each and one `PUBLISH_RULES | PUBLISH_RATE_CARD` row; the impact
preview is that same function run to its end inside a savepoint that is rolled back, so a preview
cannot differ from the publication. History lists every version with publisher, time, note, the
diff from the version before and the count recalculated; "estimates on older rules" is 0 after every
publish. Console: `EstimatingRules.tsx`, `EstimatingRateCard.tsx`, `EstimatingHistory.tsx` under a
new **Estimating** section (document 12 §6 test ids), `styles.css` tokens only.

Two readings recorded (not deviations; PLAN §49.4):
- Document 10 §6 step 2 selects open revisions "with at least one run"; a revision whose lines were
  all cleared keeps its run and cannot be calculated (`NO_LINES`, §11), so it is left out and counted
  as `skipped_empty` in the summary and the impact.
- Document 09 §5.1 gives `PUT …/draft` as "create or replace"; it does both, and `POST …/draft`
  (create only, 409 `DRAFT_EXISTS` — GOV-005) and `POST …/rate-cards/draft/upload` (the .xlsx) stand
  beside it, because an upload is multipart and a copy is JSON. The rate card has no summary column
  (S60 adds none), so its publisher, note, diff and count are the `PUBLISH_RATE_CARD` audit row, which
  History reads.

### Gate result

| Proof | Result |
|---|---|
| `test_v2_publish.py` GOV-001..008 (+ the one-transaction rollback, the index pin) | **11 passed** |
| e2e AC-063..067 | **5 passed** (the console's publications are permanent on the dev database, so the tests read the values they move from the screen) |
| related backend suites (admin, console, v2, mcp, calculation, estimates, stage F, seed, import/export) | **637 passed** on the fresh gate database (a first run on the dev database the e2e publications had moved showed 19 state-dependent failures: v2.2.0 active, the Developer rate 240; none on the fresh database) |
| `make db-gate` | green on a fresh database |
| Known until Phase 6 | the build screen's settings modal still posts `overall_size`, which Phase 3 refuses (`SIZE_IS_DERIVED`); the e2e flows that calculate through the modal (AC-006/007/025/031 and their dependants) are amended with the modal in Phase 6, as doc 13 §11 lists |

## v2 Phase 6 — Results, the Workspace, the settings modal, My estimates (2026-10-20, PLAN.md §49)

**Date:** 2026-10-20 · **Actor:** accelerate@zennify.com via Claude Code

### What was built

`Results.tsx` rewritten to document 12 §3 in the version 1 order with every reserved place
filled from `full_estimate`: the workbar without a revision number and with Try changes; the
headline ("390 scope hours become a 14-week, 1,190-hour delivery: $302,452.50 with 5 %
contingency") with size, role tier and builders each explained on hover; the stale notice, the
"Newer rules published" notice and the checks panel with its lines linked; the stat cards (cost
and margin before contingency only when the server sent them); the v1 hours tables with a
staffed-hours-and-revenue toggle; the phase strip to scale across the total weeks; the role
summary with active weeks and totals; the week-by-week grid with phase bands, the Build columns
shaded, a sticky first column and horizontal scrolling inside its panel; the lines traced with
their route in words; the provenance naming the rule set, the rate card and the publication that
recalculated the run. Try changes is a side panel: the four settings as pills, every change a
POST /try, current → tried on the totals and per role with up and down markers, Apply saving and
recalculating, Discard closing. `Workspace.tsx`: the revision label is gone from the header (the
status badge stays), Clear all with its inline confirmation ("Remove all 14 lines from this
estimate? This cannot be undone.", Remove all / Keep) and the "N lines removed" notice, and the
settings modal with the size read-only under "SET BY THE RULES" with its rule line, the risk
pills carrying the contingency each sets, the footer "Rules v2.0.0 and rate card PSA-2026-10-16
are in force." and no "reference only". `MyEstimates.tsx`: "390 h · $302,452.50" and a "rules
updated" marker. Backend additions behind them: `full_estimate.route_label` (shared with the
export), `explanations` (document 12 §1 principle 2, one line per derived value naming its
parameter), `rules_in_force` on the revision payload, and `revenue_with_contingency` and
`rules_outdated` on the estimate list. `styles.css` tokens only; the dataviz method's single
sequential hue for the grid heat.

### Gate result

| Proof | Result |
|---|---|
| `test_v2_api.py` (+ the two payload tests), `test_v2_api_try_clear.py`, `test_v2_visibility.py`, `test_import_export.py`, `test_estimates.py`, `test_stage_f.py` | **80 passed** |
| e2e AC-048..055, AC-068, AC-069 | **10 passed** (AC-069 found the role summary and the lines tables wider than a 390 px viewport and the workbar not wrapping; the panels now scroll inside themselves and the workbar wraps below 700 px) |
| e2e amendments of doc 13 §11 (AC-006 setup, AC-006/007/025, AC-031) | applied as listed |
| the whole e2e suite AC-001..069 on a fresh gate database | **65 passed** (3.9 min). Two findings on the way: a cleared revision (a run, no lines) kept "estimates on older rules" at 1 after a publish, so the count now excludes what a publish skips (`_older_versions`, pinned in `test_v2_publish.py`); and the console publications of AC-064/AC-066 changed the rules and the card every later test priced on, so each now ends by publishing the seeded values again (never an edit of a published version). The suite is not repeatable on one database (AC-010 syncs the catalogue to v7.2, AC-033 publishes an item): a full run follows `make db-gate`, as doc 13 §1 says |

## v2 Phase 7 and Gate 4 — Analytics: the collective store, live, exact, and private (2026-10-20, PLAN.md §49)

**Date:** 2026-10-20 · **Actor:** accelerate@zennify.com via Claude Code

### What was built

`backend/app/modules/analytics.py` (TRD-V2-INT-001..010): seven routes under `/api/analytics/<view>`
behind the six tabs of document 12 §5, every figure computed at request time from the three views
of schema `analytics` and version 1's insight tables, the same filters on every route (period by
created month, offering or category, platform, location, complexity, measure), `measure=cost`
refused with 403 `MEASURE_NOT_PERMITTED` for anyone who is not ADMIN or MARGIN_VIEWER, and a
`basis` on every response (estimates, runs, owners count, versions, as-of). Drift, lift and the
recurring custom items are the version 1 job outputs read as written (the latest row per item
and window, per pair; the scout's clusters), never recomputed. The insights of document 12 §5.7
are rule-based statements with their numbers, the rule and the threshold applied, under the
Gate 4 statistical rules (D-2.0.1): Σ/Σ rates with their n, median and interquartile range,
suppression below n = 3, trend halves of at least 3 estimates with the change in points,
outliers beyond 1.5 × IQR counted and never named. `?format=csv&table=<key>` returns any table of
the same response as text/csv. The screen: `frontend/src/screens/Analytics.tsx` under
`/analytics` (a top-bar destination for every account) with one filter row, the measure switch
(scope hours by default, cost for Margin Viewers), six tabs, Copy and Download CSV on every
figure, a table twin for every chart, a bar that filters the other tabs, Propose to library for
an Administrator on a scouted cluster, and the drift link to Pattern changes. The chart kit
`frontend/src/components/viz.tsx` follows the dataviz method: four categorical slots
(`--viz-1..4`, validated on the light surface and the console's dark surface by the method's
six checks — the teal-family tokens alone cannot pass the chroma and normal-vision floors, so the
slots are new `styles.css` tokens drawn from the teal, gold and blue families), one sequential hue,
"Other" for a fifth series, thin marks, hairline grids, legends for two or more series, hover
tooltips that never gate a value, text in text tokens only.

### Gate 4 result

| Proof | Result |
|---|---|
| ANA-001 basis | the fixture's 11 non-archived estimates join the basis through their highest revision with a full run, the archived one does not; counts equal independent SQL over `estimate.*` |
| ANA-002 exactness | **every figure of every view equals independent SQL** for 4 measures × 8 filter combinations (period × location × complexity): KPIs, by category, ranked offerings, the monthly mix and trend series (top four and Other), the outside buckets, enabling by platform, the duration histogram, by role (hours, revenue, cost, margin), by location and size (sums, Σ/Σ rates, suppression), the tier mix |
| ANA-003 buckets | `line_allocation.category` equals the Results screen's `_hours_by_offering` buckets for every basis revision |
| ANA-004 v1 outputs | drift rows equal `insight.scope_item_usage_stats` (flag, rate, ratio, latest per item and window) with the open OVERRIDE_TREND change; pairs equal `insight.scope_item_cooccurrence`; clusters equal `govern.scout_cluster` (the consent-banner cluster: 3 occurrences, 3 estimates, 2 owners, 36 h in the basis) |
| ANA-005 privacy | a recursive key-and-value scan of every view for both viewers finds no estimate name, client name, owner, email or user id |
| ANA-006 measure gate | 403 for an estimator; Σ cost for a Margin Viewer; no cost or margin key for an estimator |
| ANA-007 live | a recalculation with another location moves the delivery-by-location counts on the next request |
| ANA-008 insights | each fires only when its rule holds (most delivered, outside share, recurring, drift) and is silent when it does not (growth with one month, the share insights with fewer than 3 estimates); the numbers are the views' numbers; every insight states its rule and threshold |
| ANA-009 CSV | the CSV of 20 tables equals the response's rows (dates in ISO form) |
| Gate 4 statistics | Σ/Σ (not the mean of ratios), median and IQR by the halves' medians, outliers counted with no identifier, suppression below 3 everywhere with the thresholds stated, a trend only with 3 per half and in points |
| `test_v2_analytics.py` | **15 passed** |
| e2e AC-056..062 (`e2e/tests/analytics.spec.ts`, the v1 jobs run as the scheduler runs them) | **7 passed** |
| `make db-gate` | green on a fresh database |

Found on the way: the nightly job stamps each statistics row with its own `clock_timestamp()`,
so "the latest computation" is per item and window (and per pair), not one timestamp per run;
the analytics read it that way.

## v2 Phase 8 and Gate 5 — budgets, the backfill, the runbook, the release; the full QA (2026-10-20, PLAN.md §49)

**Date:** 2026-10-20 · **Actor:** accelerate@zennify.com via Claude Code

### What was built

`backend/app/jobs/recalculate_open.py` (BR-V2-43, TRD-V2-OPS-001): the one-off backfill,
`python -m app.jobs.recalculate_open --reason BACKFILL [--only-outdated] [--dry-run]`, which gives
every open revision that had a version 1 run a full estimate through the publication's own code
(`estimating_admin.open_revisions` locked in `revision_id` order, `recalculate` with
`triggered_by = RULE_PUBLISH`, one `RECALCULATE_ON_PUBLISH` audit row each carrying the reason),
in one transaction as the application role with the audit channel `job`, and prints the OPS check
of doc 13 §13 (`estimates_with_a_full_run` against `estimates_expected`). Not a scheduled job, no
`govern.job_run` row. `test_v2_backfill.py` proves the check, the frozen revision left alone, the
cleared one skipped, and the REPAIR/only-outdated no-op. `db/measure_budgets.py` gained
`measure_v2` (NFR-001..004 of doc 13 §12, built through the API on the scratch database the way
the version 1 budgets are; `ESTIMATOR_BUDGETS_SMALL=1` scales the fixture down for a developer
run without counting its verdicts). `RUNBOOK.md` §2a: the gate order with the rules seed, the
backfill commands and what to paste where, the publish budget, the rollback. `VERSION` 2.0.0;
`docs/openapi.json` regenerated (147 paths); `README.md` and `docs/MCP_CONNECTOR.md` say what
version 2 is. The rollback drill (NFR-005): a worktree of v1.37.0 (`f6511bc`) ran its own suite
against the version 2 database. An independent code review of the whole upgrade
(`handoff_v2/qa/review/REVIEW_CODE.md`: BLOCKING 0, MAJOR 4, MINOR 14) and the fixes it led to:
row money quantised to the cent in the engine before the totals and the trace, with the weekly-hour
parameters limited to two decimals (C-1); the active rule row and card row locked `FOR UPDATE`, in
that order, before the open revisions (A-1); rule validation against the active card only (A-2);
the deviations D-2.0.2..5 (A-3); `NO_ACTIVE_RULES` / `NO_ACTIVE_RATE_CARD` in `validate` (C-2);
`rules_outdated` and `rate_card_outdated` only with a run (S-1); the Lines traced sheet written
exact with a `0.00` format (S-2); the backfill's audit channel and `skipped_counts` public (J-1);
the connector's server description (F-2); dead code (F-3, A-5). The browser QA walk of LT-01
(`e2e/tests/qa_lt01.spec.ts`) with its screenshots, export and payload in `handoff_v2/qa/run/`.
`handoff_v2/QA_REPORT.md` is the Gate 5 report; PLAN.md §49 is marked built.

Gate 5's own finding: the budget harness measured the analytics views at 4 s (overview) and
37–40 s (every later view, once PostgreSQL's plan cache had switched the parametrised filters to
a generic plan) on the 2,000-estimate fixture, against NFR-003's 0.8 s. `analytics.py` was
rewritten to sum in the database (the basis EXISTS probes `line_allocation` by run; every figure
over lines is one `GROUP BY GROUPING SETS` scan; cluster members, tier mix, adjustment reasons,
library coverage and staffing by role each one aggregate query), with every response shape and
every figure unchanged (`test_v2_analytics.py` unchanged, 15 passed): 0.12–0.49 s a view over
12 requests each. The harness was then re-run end to end (QA_REPORT §5).

Also found by Gate 5 and fixed: the Results phase strip stood a viewport tall (its Build phase's
class `build` met the workspace's `.build { min-height: 100vh }`); the stacked-bar chart cut two
characters off every platform label and stretched non-uniformly, and a one-month series scaled
its text up with the panel (`viz.tsx`: a label formatter for months, short labels with the full
name in the readout, a fixed aspect and a height cap); two of the browser walk's screenshots were
full-page captures of a viewport overlay. `test_v2_analytics.py`'s fixture now declares the
`approved` precondition (on a fresh database every offering decision is PROPOSED, so a library
line resolves NEW_ROW and no line carries an offering; Phase 7's run had passed on a database the
browser suite had approved). `qa/offering_map/isolation_gate.py` names migration 0025's objects
outside schema `offering` in its allow-list, as it names 0022–0024's (schema `offering` itself:
0 changed, 0 added, 0 removed); `make offering-gates` is run on the fresh database before the
browser suite, whose catalogue sync (AC-010) leaves ten lines behind the master.

### Gate 5 result

| Proof | Result |
|---|---|
| `make db-gate` on a fresh database | **PASSED** (migrations 0001–0025, roles, seed with `v2.0.0` and `PSA-2026-10-16`, `validation.sql` with V-A1/V-D1, grants G-V1/G-V2, the 13 v2 rejections) |
| `make offering-gates` on that database | **pass** (contract, relationship `all_pass`, `ISOLATION CONFIRMED`, traceability, alignment, the stable link, `SYNC CONFIRMED`) |
| `backend/tests` on that database | **1218 passed, 0 failed** (9 m 58 s) |
| e2e on that database: `acceptance.spec.ts` AC-001..069, `analytics.spec.ts` AC-056..062, `qa_lt01.spec.ts` | **73 passed** (4.3 min) |
| `make perf` (doc 13 §12) | NFR-001 0.15 s / 1.5 s · NFR-004 0.16 s / 0.7 s · NFR-002 52.5 s for 2,501 open revisions (10.5 s per 500) / 60 s per 500 · NFR-003 0.13–0.52 s a view at 2,501 estimates and 87,550 line facts / 0.8 s — all inside budget after the analytics rewrite (QA_REPORT §5) |
| NFR-005 rollback drill | v1.37.0's suite on the v2 database: 995 passed, 3 failed = the three §11 `rule_version` assertions; no error |
| `make openapi-check` | pass (147 paths, version 2.0.0) |
| Code review | BLOCKING 0 · MAJOR 4 fixed · MINOR 14: 8 fixed, 5 accepted with reasons, F-1 deferred (QA_REPORT §8) |
| Browser QA | 18 screenshots, the export and the estimator's payload in `handoff_v2/qa/run/`; three layout defects found and fixed (above) |

Deviations: D-2.0.2..5 (recorded in Phase 8 from the review's A-3; each standing). No change to
`schema.sql`, `validation.sql`, the grants, the roles or the event vocabulary beyond PLAN §49.

**Gate 5 approved** by the product owner (accelerate@zennify.com), 2026-10-21: version 2.0.0 is
complete on this branch (commits 13948ec and 4b12397).

## v2 deploy rehearsal — the backfill gets its own job; Development not yet deployed (2026-10-21, PLAN.md §49)

**Date:** 2026-10-21 · **Actor:** accelerate@zennify.com via Claude Code

Asked to deploy version 2 to Development and run the backfill. **Not deployed:** the session
had no Google Cloud credential (its token is refused by Google) and no Terraform, and a
deployment is `infra/scripts/release.sh <project> development` from an operator's machine. What
was done instead, so the deployment is a known quantity when it is run:

- **The backfill could not have run in an environment as documented.** RUNBOOK §2a gave a
  `DATABASE_URL=… python -m app.jobs.recalculate_open` command, which needs a direct connection
  that a private-IP Cloud SQL instance does not offer, and doc 09 TRD-V2-OPS-002 points at the
  gate job, whose `postgres` user cannot `SET ROLE estimator_app` on PostgreSQL 16 (it created the
  role, which gives it ADMIN but not SET — proved on a local cluster, see the rehearsal). Added
  `google_cloud_run_v2_job.recalculate_open` (`estimator-recalculate-open`): on demand, never
  scheduled, in the VPC, as the API's service account whose database user holds `estimator_app`,
  running `python -m app.jobs.recalculate_open --reason BACKFILL` (overridable with `--args` for
  `--dry-run`). Cloud Build's update-jobs step brings its image forward with the others. No grant,
  role, schema or application change. `terraform validate` passes on the module (providers
  google/google-beta 6.12.0, random 3.6.3).
- **Rehearsal** (`handoff_v2/qa/deploy_rehearsal/`): a Cloud-SQL-shaped PostgreSQL 16 cluster, a
  v1.37.0 database built by v1.37.0's own code as the non-superuser admin and populated through
  the v1.37.0 API (seven estimates: hours-only runs, an override, a superseded revision, an
  archived estimate, a cleared revision, one uncalculated), then the release's gate script
  extracted verbatim from Terraform: 0025 applied, `v2.0.0` and `PSA-2026-10-16` loaded, no
  re-seed, 0 line-sync violations; a second run is a no-op. The backfill as the API identity:
  4 recalculated, 2 frozen and 1 cleared skipped, `complete: true`, dry run identical, a second
  run 0. Every backfilled estimate equals the independent workbook transcription, reads current
  through the v2 API, and recalculates to the identical hash; the frozen run is byte-identical.
- **Not rehearsed:** the image build (the session's network blocks the Debian mirror the image
  installs `postgresql-client` from); the Dockerfile and entrypoint are unchanged since v1.37.0.

To deploy, from a machine with Development access: `infra/scripts/release.sh <dev-project>
development`, then `gcloud run jobs execute estimator-recalculate-open … --args=…,--dry-run`, then
without `--args`, then paste the job's output here (RUNBOOK §2a).

## v2 connector — tested for full estimates; a custom-line tool and Try with one setting (2026-10-21, PLAN.md §49)

**Date:** 2026-10-21 · **Actor:** accelerate@zennify.com via Claude Code

**The connector attached to Claude today cannot produce a full estimate**, and the reason is
the environment, not the connector: it is served by Development, which runs v1.37.0 (`whoami`:
`version 1.37.0`, `environment development`). Its instructions still say "Version 1 resolves HOURS
ONLY", `set_revision_settings` still requires `overall_size`, `try_revision_settings` and
`clear_revision_lines` are absent, and a stored revision read through it carries
`rule_version v1-hours-only` and no full estimate. It will serve the version 2 tools as soon as
Development runs version 2 (PR #29, then `release.sh` and the backfill).

**The version 2 connector, tested end to end** (`qa/mcp/full_estimate_walk.py`, against a local
server's `/mcp` over JSON-RPC, tokens minted by the application's own token code): the LT-01 deal
built through the connector equals the golden G-LT01 to the cent — derived values, the 8 phases,
the 13 staffing rows, every total — and equals the REST API's own payload; the estimator's result
carries no cost; refusals hold. **28 of 28** after two changes the walk led to:

- **`add_custom_line`** (new tool → `POST /revisions/{id}/lines/custom`): the connector could add
  library items only, so scope the library does not have — which the workspace's "+ Custom" adds,
  and from which the LT-01 workbook deal is built — could not be estimated through it.
- **Try changes with a subset of the settings** (`TrySettings` fields optional; any left out are
  the revision's own; the tool requires only `revision_id`): a connector asked "what if the risk
  were High?" had to restate the three settings it did not mean to change, under names that differ
  from `set_revision_settings`'. The screen still sends all four; TRD-V2-API-003's body is unchanged
  for it. `docs/openapi.json` regenerated.

Tests: `test_v2_api_try_clear.py` (a subset equals the full body; `{}` equals the current
settings; nothing written; a bad value 422), `test_mcp_catalogue_walk.py` (the custom line is
estimated, staffed and priced; Try with one setting). `docs/MCP_CONNECTOR.md` updated.

## v2.0.0 deployed to Development; the backfill run (2026-10-21, PLAN.md §49, RUNBOOK §2a)

**Date:** 2026-10-21 · **Actor:** accelerate@zennify.com (Cloud Shell), recorded via Claude Code

`infra/scripts/release.sh drive-indexer-493611 development` from `main` at b73728b (PRs #28, #29, #30):

| Step | Result |
|---|---|
| Image | Cloud Build `991b837b-37cb-4cac-9e4d-506ef3d4279c`: SUCCESS in 2 m 38 s; `estimator:v2.0.0-b73728b`, digest `sha256:f2838b7282cc4500dc4e83dc485160755114f4f0a14184884f30ce471c811917` |
| Gate job brought forward | targeted apply: 0 added, 1 changed (image `v1.37.0-f6511bc` → `v2.0.0-b73728b`; the script gains `load_estimating_rules.py` and the v2 schema proofs) |
| Gate job run | execution `estimator-db-gate-dhzcq`: completed (migrations through 0025, roles, the v2 rule set and rate card; the database has been used, so the fresh-database proofs do not apply) |
| Full apply | 1 added (`estimator-recalculate-open`), 5 changed (the four jobs and the service, image only), 0 destroyed; `deployed_image` = `v2.0.0-b73728b` |
| Backfill, dry run | execution `estimator-recalculate-open-vzhh9`: `rule_version v2.0.0`, `rate_card_version PSA-2026-10-16`, recalculated 15, skipped_frozen 0, skipped_empty 0, 1.069 s, estimates_with_a_full_run 15 of 15 expected, `complete: true`, `dry_run: true` |
| Backfill, write | execution `estimator-recalculate-open-ztskc`: the same 15 revisions, skipped 0 and 0, 0.993 s, 15 of 15, `complete: true` |

Checked afterwards through the Claude connector (Development): `whoami` reports `version 2.0.0`; revision
`d224b632…` (3 Agentforce Developer lines, 46 h; Low complexity, High risk, new logo, Nearshore), hours
only before, now carries its full estimate from the backfill run (`triggered_by RULE_PUBLISH`, `v2.0.0`,
`PSA-2026-10-16`, not outdated): Small, 12 weeks, 4 staffing rows, 320 staffed hours, $66,200 revenue,
10 % contingency, **$72,820.00**, cost $24,580 — every derived value, row, line trace and total equal to
the independent workbook transcription (`handoff_v2/qa/edge_cases/workbook_rules.py`) run on the same
lines and deal.

Still to do outside the repository: Claude's copy of the connector holds the tool list and instructions
it read before the deployment (no `try_revision_settings`, `add_custom_line`, `clear_revision_lines`;
"Version 1 resolves HOURS ONLY"). The server serves the version 2 list; reconnecting the connector in
Claude refreshes it.

## v2 staffing plan — the Estimate Scenario Tester's labelling and palette on Results and in the workbook (2026-10-21, PLAN.md §50)

**Date:** 2026-10-21 · **Actor:** accelerate@zennify.com via Claude Code

The product owner's instruction, with the Estimate Scenario Tester: the role summary and the exported
Staffing sheet did not read as the staffing plan should, and the timeline must reflect the rules.

- **Payload:** `full_estimate.sprints` — the Build phase cut into sprints of the rule set's
  `time.sprintLengthWeeks` (`sprints_of`), from the engine result and from a stored run (its own rule
  version's params). Nothing else in the payload changes.
- **Results:** the phase strip becomes the artifact's timeline bar (phase colours, Build named
  "Sprints 1–N", "N wk", Week 1 … Week N). The role summary and the week grid become one "Staffing plan ·
  Hours per week by role": Role, Platform, HC, the weeks under their phase and the Build weeks under
  Sprint 1..N, Total, then bill rate and revenue (cost rate and cost for ADMIN and MARGIN_VIEWER) on a
  toggle; footer "Total hours" in italics, revenue (and cost) by week in thousands, the price with
  contingency; Copy as table. Sticky Role and Platform on the left, the figures on the right; the
  table scrolls inside its panel.
- **Workbook:** the Staffing sheet in the same layout and palette (merged phase and sprint headers,
  phase fills, worked weeks shaded, `=SUM()` and `=SUMPRODUCT()` footers, no cost for an estimator);
  the Phases sheet's phases filled in their colour and the Build sprints listed below them.

**Tests:** `make db-gate` PASSED on a fresh database; backend 1,226 passed (new: `test_v2_sprints.py`;
API-015 rewritten to the new sheet); browser 72 of 72 (`acceptance.spec.ts`, `analytics.spec.ts`) on a
fresh database against the built frontend, and the LT-01 walk (`qa_lt01.spec.ts`), whose Results
screenshots and LT-01 export in `handoff_v2/qa/run/` are refreshed.

Follow-up (product owner, same day, after reviewing the screenshots): the one-week "Training & Prep"
header wrapped inside the word in the workbook; a group whose longest word does not fit across its
weeks now widens its own columns (Training & Prep 11.1, Sprint 0 8.7, the rest 6.5). Review of the
change: an unused variable and a name that shadowed a helper removed; no behaviour change. Noted, not
changed here: every sheet of the workbook writes user-typed text (a custom line's platform or name) as
given, so a value beginning with "=" opens as a formula — a pre-existing, workbook-wide matter.
`make db-gate` PASSED; export, sprint and v2 API tests 44 passed; e2e AC-048, AC-054, AC-068, AC-069 pass.

## CI on PR #31: a test that sent two session cookies (2026-10-21)

**Date:** 2026-10-21 · **Actor:** accelerate@zennify.com via Claude Code

The PR's first CI run failed one test of 1,226: `test_auth_oauth.py::test_only_a_session_this_deployment_signed_is_a_session`
(`/api/me` 200, expected 401). Not this change: CI installs the backend's unpinned dependencies fresh, and
`httpx2` 2.16.0 (the client under Starlette's TestClient), released since `main` last passed, changed which
of two same-named cookies reaches the application. The test planted the forged cookie with `cookies.set()`
*beside* the genuine one the sign-in had set, so the request carried both; the server read the forged one
before and the genuine one now. The application never accepted a forged session — the test was not sending
only the cookie it meant to test. Fixed in the test: the cookie jar is cleared before the forged and the
tampered cookie are set. Reproduced and verified in a fresh Python 3.12 environment with CI's versions
(fastapi 0.156.8, httpx2 2.16.0): 5 of 5 failures before, 21 of 21 after; the full backend suite 1,226 passed
there on a fresh database, and 21 of 21 on the local versions.

## Results as a page, Analytics as a report (2026-10-26, PLAN.md §51)

**Date:** 2026-10-26 · **Actor:** accelerate@zennify.com via Claude Code

- **Results:** the Validate button and its modal are removed (the endpoint stays for the connector); the
  sections run Overview → Timeline → Staffing plan → Hours by platform → Hours by offering → Lines, each
  reachable from a row of links under the workbar and from its own heading; the headline leads with the
  figures and changes with them (price, scope, the platform carrying most of it, staffed hours, weeks,
  contingency); the recap adds the staffing multiplier.
- **Analytics:** every route carries `readings` composed on the server from its figures; the overview gains
  the mix by size, complexity, location and risk, the estimates by month against the median month, the
  concentration of the offerings (leader, top three, HHI) and the typical estimate; delivery gains the
  staffing multiplier, Pearson's r for scope against weeks, the mix by complexity and (margin viewers) the
  margin distribution; behaviour gains the override summary; each insight carries its granular detail and
  its evidence table, and the rules that did not fire are listed with the reason. The screen opens every
  tab with "What the figures say", reads every figure, and draws the data's job: donuts, columns,
  dot-ranges of median and IQR, stacked bars, the existing bars, lines, scatter and tables.
- **Offshore and the margin:** analysed, nothing built (§51.3).
- **Plain words** (same day, after review): every sentence, tile and caption of the Analytics area
  rewritten in everyday terms — a typical estimate and the range most fall in, standing well apart,
  moving closely together, over all estimates, under 3 estimates — the numbers and the API unchanged.

**Tests:** `make db-gate` PASSED on a fresh database; backend 1,230 passed on a fresh database (new:
`test_v2_analytics_report.py` — readings on every view, the dimensions and months partitioning the basis,
the Gate 4 rules on the multiplier, the correlation and the margin distribution, the insights' evidence and
silent rules; ANA-001..009 unchanged); browser 65 of 65 (`acceptance.spec.ts`; AC-039 no longer clicks
Validate, AC-048 reads the new headline and the section order), 7 of 7 (`analytics.spec.ts`) and the LT-01
walk (`qa_lt01.spec.ts`, whose Results and Analytics screenshots in `handoff_v2/qa/run/` are refreshed)
against the built frontend. Of six runs of the acceptance file today, three stopped at
AC-034 — the console overview's "Linkage rows awaiting a decision" tile still reading "…" after 10 s —
and three passed in full (65 of 65). Traced with the page's requests logged: the console shell loads
`/api/admin/overview` on every navigation (and every 60 s) in addition to the Overview page's own load,
each call 0.8–1.0 s on the suite's state, so after the test's second `goBack()` three or four of them
queue and the tile's 10 s budget is marginal on this 4-core machine. The console is not touched by
this change; the marginality is pre-existing and recorded here, not papered over by a longer timeout.
After the plain-language rewrite: `test_v2_analytics.py` and `test_v2_analytics_report.py` 19 passed on
a fresh database; `analytics.spec.ts` 7 of 7 and the LT-01 walk on the acceptance suite's state. The offshore analysis ran the engine on the golden deals under the
three locations (`handoff_v2/tests/v2_golden_cases.json`, G-LT01, G-T01, G-MS01).

## Results page and Analytics report deployed to Development (2026-10-26, PLAN.md §50–§51)

**Date:** 2026-10-26 · **Actor:** accelerate@zennify.com (Cloud Shell), recorded via Claude Code

Two releases with `infra/scripts/release.sh drive-indexer-493611 development` since the v2.0.0
deployment above; `VERSION` stays 2.0.0, so the commit suffix tells the images apart. Neither changes
the schema, the rule set or the rate card, so no backfill was run.

| Release | Image | Gate job | Full apply |
|---|---|---|---|
| 347f69c (PR #31: the staffing plan, §50) | Cloud Build `c4419057-2f57-432a-b769-4afb72021a15`: SUCCESS; `estimator:v2.0.0-347f69c`, digest `sha256:b638b272bb4be5ad051a313755d09adfef8dac4398d9be39a611391183523684` | targeted apply 0 added, 1 changed; execution `estimator-db-gate-2lrc8` completed | 0 added, 6 changed (the service and five jobs, image only), 0 destroyed |
| 936a9af (PR #32: Results as a page, Analytics as a report, §51) | Cloud Build `9843f93b-86da-4d6e-967f-8c956641ad53`: SUCCESS in 2 m 37 s; `estimator:v2.0.0-936a9af`, digest `sha256:63c96389224ee5ebd46c780a6adfcd5d8c633c1950c0a735c5dd817316fb03d0` | targeted apply 0 added, 1 changed; execution `estimator-db-gate-lqnx5` completed | 0 added, 6 changed (image only), 0 destroyed; `deployed_image` = `v2.0.0-936a9af` (was `v2.0.0-347f69c`) |

Noted: the image build installs the backend's dependencies unpinned, and the 936a9af build took
fastapi 0.162.0 and starlette 1.10.0 — the same exposure that let httpx2 2.16.0 break a test on
PR #31. The test suite passed on CI against the same fresh install before the merge.

## Results headline shortened; the Delivery & staffing tab tidied (2026-10-26, PLAN.md §51)

**Date:** 2026-10-26 · **Actor:** accelerate@zennify.com via Claude Code

- **Results headline:** one short line that leads with the price and the weeks, then the platform
  carrying the scope ("$302,452.50 over 14 weeks, led by Financial Services Cloud"; "mostly …" when
  one platform holds 60 % or more, "on …" for one platform). Staffed hours and contingency stay in the
  stat cards; a run with hours only reads "390 scope hours across 5 platforms, not yet priced".
- **Delivery & staffing:** the tiles share one row; each sub line is one short phrase. The duration
  columns spread across the card with the empty weeks drawn as gaps, so the 25-week estimate reads as
  standing apart. The scatter's axes start at zero, end on a round number and show whole-number ticks,
  with the labels in the margins. The weeks-by-group ranges carry a drawn scale with Size, Complexity
  and Location headings. A location or role with fewer than 3 estimates reads "under 3", not a $0 bar.
  The three side-by-side breakdown tables, which ran off the page, are one full-width table with a
  heading row for each breakdown.
- **Throughout Analytics:** a figure's Table · Copy · Download CSV links no longer drop under a long
  title; every tab's tiles share the width evenly; the Overview's quarter-width donuts sit above their
  legends, so the names are no longer cut; "most between 14 and 14" now reads "most 14" (readings
  and tiles).
- The figures, the API's fields and the statistics rules are unchanged. Only the display and two
  reading sentences changed.

**Tests:** `make db-gate` PASSED on a fresh database; backend 1,230 passed; browser 73 of 73 (`acceptance.spec.ts` 65, `analytics.spec.ts` 7, the LT-01 walk, whose screenshots in `handoff_v2/qa/run/` are refreshed) on a fresh database. AC-048 now reads the whole headline; AC-052 reads the new price in it. One earlier fresh run stopped at AC-034: the console overview's tile was still "…" after 10 s, the pre-existing marginality recorded above, in a screen this change does not touch.

## The estimating model refined: plan added, nothing built (2026-11-16, PLAN.md §52)

A review of the rules chat, the Estimate Scenario Tester, `Estimating_Rule_Model.xlsx`, the
five-file rules package and this repository, at the product owner's request. The engine was run on
the seeded rule set and rate card; the workbook was recalculated in LibreOffice on 42 scenarios;
the tester was driven in a browser; the package's reference engine and the app engine were compared
on 6,000 random scenarios (identical on clean inputs). The findings and the owner's decisions of
the day are PLAN.md §52.

No code, DDL, seed, source file or test changed. `PLAN.md` gained §52 and this entry was added.
The suites and `database/validation.sql` were not run: nothing they cover was touched.

Amended 2026-11-17 with the owner's decisions of that day (§52.14): the contingency tick is the
same for every estimator and is saved with the estimate; My Estimates shows the estimate as saved;
migration `0026` approved; existing estimates are recalculated and the earlier formula removed; the
description is written by the application itself, with no language model (the owner's final word
that day). Still nothing built.

Further amended the same day: the rule workbook is not changed (the shared-role base and the gates
are departures made in the application); the export's Staffing, Summary and Phases sheets are in
formulas; the staffing plan becomes adjustable in the application (§52.16).

The owner then approved the `staffing_adjustment` table and the behaviour of §52.16, made the
reason for adjusted library hours optional (the check `line_override_needs_reason` is dropped in
`0026`; CLAUDE.md's rule is amended with the build), and asked to see the screens before anything
is built. Ten proposed screens were rendered from a mockup on synthetic figures:
`docs/design/2026-11-17_estimate_refinement/` (README.md, `mockups/refinement.html`, ten PNG).

The owner approved the screens and the interactive prototype and asked for the build plan, which
is PLAN.md §53. Before writing it the shared-role rule was measured again with the 10 / 20 / 40
rounding on the seeded rule set (a single lane, 1 to 3,000 hours): the price falls for one more
hour at 13 points, by up to 718,300 (§53.2).

The owner answered the four points (§53.9): 10 / 20 / 40 kept; every estimate export carries its
formulas, `XlsxWriter` approved; the bands source file approved; the three CLAUDE.md lines
approved. The plan is approved; the build has not started.

## Refined estimating model, P1: the documents and the rules of record (2026-11-17, PLAN.md §53.4 P1)

Documents only; no code, DDL, seed, source file or test changed, so no suite was run for this
package. Commit `4ebada3`, with a follow-up for two files that still carried the earlier text.

- `handoff_v2/docs/11_V2_ENGINE_SPEC.md`: §3 (the MuleSoft label through the key), §7.2 and §7.3
  (the shared roles on the weekly build load, rounded to the nearest of `ratioRoles.bands`; both
  named as departures from Calc rows 77–86; the hours-over-the-span wording removed), §11 (the
  lanes and the fact record in the output).
- `08_V2_BRD.md`: D24 amended, D25–D33 added, the requirements they contradicted brought into
  line. `09_V2_ARCHITECTURE_TRD.md`: the gates, staffing adjustments, the description, the margin
  rule, the export in formulas. `10_V2_BACKEND_SCHEMA.md`: migration `0026`, `ratioRoles.bands`.
  `12_V2_UIUX_BRIEF.md`: the approved screens (§9). `13_V2_ACCEPTANCE_TESTS.md`: §14 (REF-001..014,
  REF-P2..P11, AC-070..076) and the superseded marks.
- `CLAUDE.md`: the three lines approved in PLAN §53.9 point 4, and the shared roles on the engine
  line. `docs/qa/DEVIATIONS.md`: D-2.1.1..5, each approved and not yet built.
- Follow-up: `handoff_v2/docs/00_V2_HANDOFF.md` §4 quoted the earlier CLAUDE.md line on the margin
  and now carries the amended one; `docs/design/2026-11-17_estimate_refinement/README.md` said
  "proposed" and now says approved.

## Refined estimating model, P2: the rule set and its validation (2026-11-17, PLAN.md §53.4 P2)

`ratioRoles.bands` exists, comes from a checksummed source, is validated, and can be shown and
edited in the Admin Console. The engine does not read it yet (P3).

- **Source.** `handoff/sources/estimating/shared_role_bands.json` (10, 20, 40, citing the owner's
  decision, PLAN §52.3 and §53.9 points 1 and 3), listed in `handoff/sources/SHA256SUMS.txt`
  (132 checksums). `handoff_v2/sources/SHA256SUMS.txt` is not touched: it lists only the two
  files that sit in that folder and no script reads it.
- **Seed.** `seed/load_estimating_rules.py` reads the file into `ratioRoles.bands`. The
  idempotence key is unchanged (`source_sha256` is the workbook's checksum): a fresh database is
  seeded with `v2.0.0` carrying the bands, the row's change note recording the bands file and its
  checksum; a database that already holds `v2.0.0` is left as it is and receives the bands as a
  new version through the Admin Console. `handoff_v2/tests/v2_seed_expected.json` gained the
  three values; SEED-005 added.
- **Validation** (`backend/app/rule_params.py`), PLAN §52.10 row 2 and §52.6 rows 1–2 with the
  coordinator's rulings of the day: bands one or more, strictly ascending, positive, 2 decimals,
  the highest not above P5; P1 > 0; P2 a whole number ≥ 1; P4 > 0; P5 ≤ P1; P16 > 0; every value
  under `phases` a whole number; P29 ≤ P31; ladder builders consecutive from 1, a rung's maximum
  ≥ 1, the last rung open; the four scope role labels and the Solution Architect scope labels
  non-empty and mutually distinct on the key; canonical platforms distinct on the key; an alias
  may not be another platform's key; the MuleSoft label itself a canonical platform on the key
  (an alias is refused).
- **Console.** `BLOCKS` gains `ratioRoles.bands`; `EstimatingRules.tsx` reads a block by its dotted
  path. "Edit as draft" on an active rule set that predates the bands creates the draft as a copy
  and lists what it lacks; a save or a publish is still refused until it is valid
  (`estimating_admin._save_rules_draft`). Without this a deployed database could not open the
  draft that gives it the bands.
- **Tests, written first and seen to fail** (46 of 51 failed before the code):
  `backend/tests/test_rule_params_refined.py` (new, 55 tests: each rule refusing and letting the
  nearest valid value through; no accepted rule set raises in the engine),
  `test_seed_estimating.py` (SEED-005), `test_v2_publish.py` (the pre-bands rule set opened as a
  draft). The QA draft `test_refined_validation.py` was run against this package: 177 pass, and
  the 6 that fail need the engine of P3 (the MuleSoft label through the key; a project of 0
  weeks), so the file is adopted with P3.
- **Documents.** Document 10 §4.1 and §9, document 13 (REF-006, REF-007, SEED-005, REF-P2) and
  `docs/qa/DEVIATIONS.md` D-2.1.2 state the rules as built.

Commands and results:
- `make db-gate`: `PHASE 0 GATE: PASSED on a fresh database` (rule set v2.0.0 loaded from the
  workbook and `shared_role_bands.json`; v2 schema tests: all checks true, 13 rejections).
- `cd backend && pytest -q --ignore=tests/test_refined_validation.py`: **1287 passed** (baseline
  1230).
- The frontend was not type-checked: `frontend/node_modules` is not installed in this
  environment. The change is two reads through the screen's existing `get` helper.

## Refined estimating model, P3: the engine on the weekly build load (2026-11-17, PLAN.md §53.4 P3)

The engine computes the five shared roles on the weekly build load, rounded to the nearest of
`ratioRoles.bands`, and its output carries the lanes and a fact record. **One expected value is
not reproduced and is left failing for the coordinator's ruling: edge case EC-21, line L123**
(below). Everything else passes.

- **Engine** (`backend/app/engine/`). `staffing.py`: `LaneStaffing.weekly_load` (Calc F37 × G37 +
  I37), `nearest_band` (a tie going up), `shared_weekly`; the former `ratio_row`
  is now `spread_row` and serves Change Management only, which keeps the workbook's formula and
  Band. `core.py`: Project Manager, Business Analyst, Offshore QA on the load of all lanes; the
  Solution Architect on its platform's lanes; the MuleSoft Data Architect on the MuleSoft
  Developer lane; spans and conditions unchanged; D12 the larger of the share (bands) and the
  scoped hours (Band). The hours-over-the-span base is removed, with no flag and no dead branch.
  `RATIO_CAPPED` for a shared role when pct × load is above the highest band. The MuleSoft label
  is compared on the key (`normalise.same_text`). A project of 0 weeks staffs no scoped Solution
  Architect (it used to divide by zero). `timeline.py`: `whole()` replaces the truncating `int()`
  on every week and sprint setting. `facts.py` (new): the fact record, `{"derived": [...],
  "rows": [...]}`, each entry `{key, rule, branch, params, inputs, lines}`. The lane summaries
  gain `full_time_rate` and `weekly_load`. No rule number is in the package
  (`test_engine_no_constants.py` unchanged and passing).
- **Expected values, none from this engine.** `handoff_v2/tests/v2_golden_expected.json` is
  `handoff_v2/qa/refined/v2_golden_expected.refined.json`, copied unchanged (same structure);
  `handoff_v2/qa/edge_cases/expected.json` is `edge_expected.refined.json`, copied unchanged. The
  edge file's structure differs from the earlier one in fields no test reads: rows have no `seq`
  or `role_key`, totals no `cmHours`, `daHours` or `excludedHours`, lines no
  `normalized_platform`; each case gains `reconciled`.
- **Tests.** Adopted from the QA drafts, with only the adjustments the rulings required (listed
  in the commit): `test_refined_engine.py`, `test_refined_validation.py`, `refined_support.py`.
  Seen failing before the code: 112 of 186 engine tests, and 62 of the existing golden, edge and
  parameter tests once the expected files were replaced. Existing tests changed because the rule
  changed: `test_engine_params.py` (P3, P4, P5 and P8 rows of the dependency table, each with its
  arithmetic; two rows added for the bands); `test_v2_api.py` and `test_v2_visibility.py` (the
  LT-01 figures, from the independent file: 1,880 staffed hours, 457,432.50, cost 171,460,
  margins 0.6252 and 0.6064). `test_engine_golden.py`, `test_engine_edge_cases.py`,
  `test_engine_properties.py`, `test_engine_no_constants.py` and `engine_cases.py` are unchanged.
- **Documents.** Document 11: §2 (row money is kept to the cent), §3 (the label is itself a
  canonical platform), §6 (whole numbers, no truncation), §7.2 (`RATIO_CAPPED` above the highest
  band; a share of 0 is not staffed), §7.3 (0 weeks; D12's two roundings), §11 (the lanes' keys,
  the fact record's format and branches). Document 13: the golden table restated from the file,
  ENG-004's first clause, how the file was established. `docs/qa/DEVIATIONS.md` D-2.1.1, D-2.1.2.

**Open, for the coordinator: EC-21, line L123.** The engine gives 192.722029 staffed hours, the
expected file 192.721894; the test allows 0.0001 and the difference is 0.000135. Every row, every
total and the 299 other lines of the case agree. The cause is not the shared roles: the expected
file holds each line's exact share rounded for display, while document 11 §10 has the engine
quantise each share to 6 decimals and give the residual to the driver with the most hours, which
in this 300-line case is L123. Over 35 rows the residuals add up to 0.000135 on that one line. The
earlier edge file agreed with the engine on this line. The expected file was not edited and the tolerance was
not widened.

Commands and results:
- `make db-gate`: `PHASE 0 GATE: PASSED on a fresh database`.
- `cd backend && pytest -q`: **1607 passed, 1 failed, 1 skipped.** The failure is
  `test_engine_edge_cases.py::test_edge_case[EC-21]`, as above. The skip is the QA draft's own:
  bands above the weekly maximum are refused by validation, so the engine never runs on them.
- Not run: the e2e suite (no `node_modules` here). `e2e/tests/acceptance.spec.ts` (AC-048 and
  the tests that reuse LT-01) and `qa_lt01.spec.ts` still assert 1,190 hours and $302,452.50 and
  will fail until they are restated (LT-01 is now 1,880 hours and $457,432.50).
  `handoff_v2/qa/parity/parity.py` compares every row with the workbook and will report the
  shared rows; `handoff_v2/qa/refined/workbook_proof.py` is the comparison that leaves them out.

## Refined estimating model: fixes from the QA review of P2 and P3 (2026-11-17, `handoff_v2/qa/refined/REVIEW_P2_P3.md`)

The review found no defect in the rule. EC-21 is closed: QA regenerated the two expected files by
document 11 §10 and the engine equals them exactly, so the P3 entry's open point no longer stands.
Fixed here, on the coordinator's instruction:

- **R1, a rule set published before the bands.** `calculation.require_active_versions` refuses
  with 409 `RULES_NEED_PUBLISHING`, naming the version and the remedy, where the engine raised
  `KeyError`. Every path to the engine passes through it: Calculate, Try changes, a rate-card
  publish and its preview, the recalculation job. `validate` answers 200 and reports it as an
  engine check with that code, as it already does for a missing rule set. Nothing is written.
- **R2, R3, strict finite numbers.** Every numeric field of `RuleParams` is strict and finite
  (`Num`, `Whole`); text fields are strict text. A JSON true, a numeric string, NaN and Infinity
  are refused on their own path by the shape, so `validate` never raises and the API answers 422.
- **R4, the loader speaks.** After loading, `seed/load_estimating_rules.py` compares the active
  rule set's `ratioRoles.bands` with `shared_role_bands.json` and prints a `WARNING` naming both
  and the Admin Console publish when the active set has none or differs. It rewrites nothing.
- **R6.** A Solution Architect fact entry carries share figures, and reads the percentage and the
  bands, only when a share was computed; `scoped_only` carries none. **R7.** The `Row.drivers`
  comment states the real order. **R8.** Unused imports removed from `staffing.py`. **R9.** The
  engine tests compare each line's staffed hours, revenue and cost exactly (`engine_cases.py`,
  `refined_support.py`), no tolerance.
- Not changed: R5 (no bound on project length; with the owner). `db/measure_budgets.py` keeps its
  P8 0.30 draft: it times a publish, which recalculates every open revision whatever the draft
  moves. R10 (`parity.py`) is QA's file.
- **Documents.** Document 09 (TRD-V2-CAL-002), document 10 (§4.1 strict numbers, §9 the loader's
  warning, §11 `RULES_NEED_PUBLISHING`), document 11 (§10 and §11), document 13 (ENG-001 exact).

Tests: `test_rules_need_publishing.py` (new, 7, through HTTP), `test_rule_params_refined.py`
(+184: every kind of non-number on twenty fields and on every numeric leaf), `test_v2_publish.py`
(GOV-004b, the same through HTTP), `test_seed_estimating.py` (SEED-006, 6),
`test_refined_engine.py` (+1, R6). The R1 and R2/R3 unit tests were written and seen failing
before the code (80 failed); SEED-006 and GOV-004b were written with their fix.

Commands and results:
- `make db-gate` (database `estimator`): `PHASE 0 GATE: PASSED on a fresh database`; the loader
  printed no warning.
- `cd backend && pytest -q`: **1806 passed, 1 skipped**; GOV-004b was added after that run and
  passes with its file (`pytest tests/test_v2_publish.py`: 13 passed), so the suite stands at 1807.
- P4 (migration 0026) stays held on the local branch `p4-migration-0026-held`: with it,
  `handoff/database/validation.sql` section B check 4 fails the gate. Awaiting the owner.

## Refined estimating model, P4: migration 0026 (2026-11-18, PLAN.md §53.4 P4, §52.11)

`db/migrations/0026_refined_estimate.sql`, exactly PLAN §52.11. It was held on a local branch on
2026-11-17 because it failed the gate: `handoff/database/validation.sql` section B check 4
asserted that an hours override without a reason is refused, and 0026 drops that check. The
product owner ruled on 2026-11-18 ("An hours adjustment without a reason is accepted … it is an
optional thing to do for record keeping"; PLAN §52.11), and the migration is now on the working
branch with the one authorised change to the validation of record.

- **Migration.** `estimate.calculation_result.lanes` and `.fact_record` (jsonb, nullable; set at
  INSERT, since 0025's `trg_run_output_immutable` refuses UPDATE only);
  `estimate.estimate_revision.include_contingency boolean NOT NULL DEFAULT false`;
  `estimate.staffing_adjustment` (revision_id → `estimate_revision` ON DELETE CASCADE, row_key,
  week_no ≥ 1, hours numeric(10,2) ≥ 0, adjusted_by, adjusted_at; primary key (revision_id,
  row_key, week_no); no reason column); its own trigger function
  `estimate.trg_frozen_revision_adjustment()`, keyed on revision_id, with 0022's definition of a
  frozen revision and its `estimate.allow_frozen_write` exemption (0022 is not modified); grants
  as `estimate.estimate_line` has them; `line_override_needs_reason` dropped. Idempotent.
  `schema.sql` is not edited; `db/migrate.py` compares only `0001_schema.sql` with it.
- **The validation of record** (authorised, and nothing else in it): section B check 4 now saves
  an estimate line with adjusted hours and no reason, prints `ACCEPTED(4)` and rolls the rows
  back through a marker exception; it prints a `FAIL` notice if the database refuses the line.
  `db/check_validation.py`: `EXPECTED_REJECTIONS` 4 → 3, `EXPECTED_ACCEPTANCES = (4,)`, the
  section B check moved into `section_b_problems()` so it can be tested, the success line states
  both counts.
- **Other places that quote check 4 or the count.** Updated, because they assert the current
  state: `handoff/docs/04_ESTIMATOR_TRD.md` TRD-TST-004; `infra/modules/estimator/main.tf` (a
  comment); `handoff_v2/docs/10_V2_BACKEND_SCHEMA.md` §4.10 and the V-C1 row of §12. Left as
  they are, because they are history: `handoff_v2/approvals/validation.proposed.sql` and
  `check_validation.proposed.py` (the §49 proposals as approved then), `handoff_v2/BUILD_PLAN.md`
  line 121, PLAN.md §49 V-C1, `handoff/docs/01_ESTIMATOR_BACKEND_SCHEMA.md` §319 (what the
  acceptance run of August 2026 confirmed), the appendix of this log. `handoff/CLAUDE.md` (the
  version 1 copy) still says an override without a reason is rejected; the root `CLAUDE.md` is the
  one in force and was amended in P1. FACTS_REGISTER.json, the CI workflow and `cloudbuild.yaml`
  name the file only.
- **Tests, written first** (`backend/tests/test_migration_0026.py`, 20): the columns, the
  unchanged result-shape check, the saved tick, the six columns and no more, the key, hours and
  weeks, the cascade, editable and frozen revisions (all four frozen statuses, INSERT, UPDATE and
  DELETE), no move between revisions, the whole-estimate delete of a frozen revision, the
  grants, the dropped check, an adjusted line saved with and without a reason, and the gate's
  own checker (three rejections and one acceptance; it fails when the acceptance is refused,
  missing, or reported as a fourth rejection).

Commands and results (database `estimator`):
- `make db-gate`: `PHASE 0 GATE: PASSED on a fresh database` (26 migrations; `validation gate
  passed: all checks true, 3 rejections fired, 1 acceptance accepted`; v2 schema tests 13
  rejections; verify-grants passed).
- `cd backend && pytest -q`: **1827 passed, 1 skipped.**
- The API still asks for a reason on adjusted hours (`OVERRIDE_NEEDS_REASON`); that is P6.

## Refined estimating model, P5: the calculation (2026-11-18, PLAN.md §53.4 P5)

The gates, the one hours figure, the four settings at Calculate, the staffing adjustments applied
after the engine, the lanes and the fact record stored, both margins served, and a publish that
skips and lists what it cannot price. The engine is not touched.

- **Gates** (`backend/app/modules/gates.py`, new: `evaluate` is the one place G1–G5 are stated and
  always returns all five with the line numbers and what is wrong by kind). Calculate and Try
  changes answer 409 `ESTIMATE_GATES_FAILED` with the list and write nothing; validate answers 200
  with the list, `blocking` naming the failing gates, and runs no engine check when one fails;
  409 `NO_LINES` stays for a revision with no lines. G5 is met by a run of the owner's Calculate
  (`triggered_by = 'USER'`) or by a Calculate that carries all four settings.
- **The four settings at Calculate.** `POST /calculate` takes `{complexity, risk, new_logo,
  location}`; a setting sent is saved with the calculation; any other field is refused.
- **One hours figure.** A dry run (Try changes, validate, the publish preview) now reads the
  line's resolved hours as `numeric(10,2)`, the figure Calculate stores.
- **Staffing adjustments** (`backend/app/modules/adjustments.py`, new). After the engine, each
  adjusted cell of a row the rules produced takes its adjusted hours; the row's hours, revenue
  and cost, the totals, the contingency and both margins are recomputed (the engine's own
  `totals_of`), and the line trace is shared again by the engine's own `trace` (document 11 §10).
  A row at zero in every week drops out. An adjustment whose row or week the plan does not have
  is deleted and returned as `dropped_adjustments`. The stored `staffing_row` and
  `role_allocation` hold the adjusted figures; `fact_record.adjustments` of the stored run holds
  the rules' own. The adjusted cells are in the input hash (only when there are any, so every
  other hash is what it was); `include_contingency` is not. Two reports with source
  `adjustment`: `STAFFING_ADJUSTED`, `ADJUSTED_ABOVE_WEEKLY_MAXIMUM`.
- **Stored and served.** `calculation_result.lanes` and `.fact_record` are written with the run;
  `full_estimate.from_run` and `from_engine` return `lanes`, `fact_record`, `adjustments` and
  `include_contingency`. Both margins reach every estimator; cost and cost rates do not, in the
  rules' figures of an adjusted plan either.
- **Publish, preview and the recalculation job** (`estimating_admin.split_by_gates`). A revision
  that fails a gate is skipped, counted (`skipped_gates`) and listed (`gate_failures`) in the
  answer and in `publish_summary`; adjustments are kept or dropped and listed. No run is made
  for it and nothing stored is touched.
- **Withdrawal.** The revision payload serves a full estimate for an open revision only when the
  run shown is on the active rule set and rate card; otherwise `full_estimate` is null and
  `full_estimate_withdrawn` says why; My Estimates shows no price for it. A frozen revision
  keeps its figures. Nothing is updated or deleted.
- **Connector** (needed by its own contract test, ahead of P7): `calculate_revision` declares the
  four settings. `docs/openapi.json` regenerated (`make openapi-check` passes).
- **Scripts.** `db/measure_budgets.py` and `qa/offering_map/line_sync_audit.py` send the four
  settings with Calculate; neither was run here. `qa/mcp/*.py` (walks against a live connector)
  still call `calculate_revision` without them: P7.

Tests, written first (`test_gates.py` 31 and `test_staffing_adjustments.py` 14, failing at
collection before the code; expected money worked by hand in `tests/refined_estimates.py`, hours ×
the rate card). Existing tests changed because the approved rules changed them:
- every test that calculates now does it through `conftest.calculate`, which sends the four
  settings the revision already holds (97 call sites in 26 files; no expected figure changed);
- `test_calculation.py::test_validate_reports_the_three_warning_kinds`: `blocking` is `["G5"]`;
- `test_v2_api.py` API-007 and API-008, as document 13 marks them superseded: the G-UNK lines
  are refused by gates G2 and G3, and once corrected the lane shortfall reports without blocking;
- `test_v2_api_try_clear.py` API-009: Try changes is refused by G5 before the first Calculate;
- `test_v2_visibility.py`: `margin_before_contingency` is no longer a cost key, and VIS-001
  asserts both margins for an estimator with no role;
- `test_rules_need_publishing.py`: the run on the swapped-out rule set is withdrawn, not served;
- `test_mcp_catalogue_walk.py`: the connector's first Calculate carries the four settings.

Commands and results (database `estimator`):
- `make db-gate`: `PHASE 0 GATE: PASSED on a fresh database` (26 migrations).
- `make openapi-check`: `docs/openapi.json matches the application`.
- `cd backend && pytest -q`: **1872 passed, 1 skipped** (P4: 1827).
- Not run: the e2e suite, `make perf`, the offering gates' line-sync audit, the connector walks.

## Refined estimating model, P6: lines, the import, and the fixes from the review of P4 and P5 (2026-11-18, PLAN.md §53.4 P6)

- **An incomplete line can be saved** (PLAN §52.5). A custom line has no default role; with no
  role, no hours, no platform or a placeholder name it is saved and its payload carries
  `missing` (`role`, `hours`, `name`, `platform`). `snap_role` is NOT NULL and no DDL was added:
  "not chosen" is the empty string, read in one place, `gates.missing_fields`, which gate G1 and
  the payload share. A role, when given, must be a library role and is stored in the library's
  spelling (matched on the key). `PATCH /lines/{id}` takes a custom line's own name, platform,
  role and hours; on a library line they are refused (`SNAPSHOT_IS_THE_LIBRARYS`).
- **A reason for adjusted hours is optional** (D30). The API accepts the adjustment with or
  without one; a blank reason is NULL; `errors.py` no longer maps the dropped constraint;
  validate, Calculate and the revision payload report `adjusted_without_reason`, a count.
- **The worksheet import fills no blank** (`imports.py`, `complexity.tier_from_cell` returns None
  for a blank or unreadable Level). A blank role is not "Consultant", a blank Level not Medium, a
  blank quantity not 1, unreadable hours not 0; the cells are kept as written in
  `estimate.import_row`. An unmatched row is a custom line, its role the library's spelling or not
  chosen, with no hours when the row gives no Level, quantity or readable hours. A matched row is
  the library item's line with its hours adjusted to 0 and a reason naming the row and what it
  lacks. The columns `selected_complexity` and `quantity` are NOT NULL in the schema of record,
  so such a line holds the schema's defaults (2 and 1), which decide nothing while it has no
  hours. A row with a platform and neither an item, a role nor hours is a heading and is skipped;
  a row with an item and nothing else is now kept (it used to be dropped). The answer carries
  `incomplete_count` and `incomplete_rows`.
- **Withdrawal, one rule** (`estimates.withdrawal_of`; the coordinator's ruling and the QA review
  of P5, B1, B2, S1). An open revision that fails a gate as it stands serves no full estimate
  (`GATES_FAILED`, with the gate list), as does one whose run is on a superseded rule set or rate
  card (`RULES_SUPERSEDED`). My Estimates evaluates the gates too: no price, `to_complete`,
  `gates_failing`. The export uses the same rule: a withdrawn revision exports its saved lines
  only and says why. A withdrawn payload serves no `latest_run.total_weeks` and no
  `overall_size`. Nothing stored is touched; a frozen revision keeps its figures.
- **Smaller fixes from the review.** S2: a row adjusted to zero in every week keeps its entry in
  the stored `fact_record.rows`, marked `adjusted_to_zero`. N3: a refused Calculate echoes the
  settings it carried (`settings_received`). N4: `ACCEPTED(4)` is matched as a whole word in
  `db/check_validation.py`; an empty `row_key` cannot be a CHECK in migration 0026 (it is applied
  and its checksum is in the ledger), so it is refused in the API with the routes of P7.
- **Also.** `handoff/CLAUDE.md` (the version 1 copy): the one sentence on an override without a
  reason, amended. Documents 09 and 11: `UNKNOWN_PLATFORM` may still appear as a check for a
  line that is not a build line; documents 09, 13 and DEVIATIONS for the above.

Tests, written first (`test_incomplete_lines.py`, 25, all failing before the code). Existing tests
changed because the approved rules changed them:
- `test_estimates.py`: an override without a reason is accepted (it asserted 422);
- `test_review_regressions.py`: a changed override is accepted without a reason and still does
  not inherit the earlier one (it asserted 422);
- `test_import_export.py`: a blank quantity no longer means one; an unreadable Level reads as
  none, not Medium;
- `test_calculation.py`: the custom line of the warnings test is given a role, since none is
  chosen by default;
- `test_v2_api_try_clear.py` API-010: after Clear all the run is kept and its full estimate is
  withdrawn (G4), not served stale;
- `test_gates.py`: the withdrawn code after a publish is `GATES_FAILED`; new cases for a
  revision that fails a gate with no publish, the settings echoed, and the export (three);
- `test_staffing_adjustments.py`: the facts of a row adjusted to zero; `test_migration_0026.py`:
  `NOTACCEPTED(4)` is not an acceptance.

Commands and results (database `estimator`):
- `make db-gate`: `PHASE 0 GATE: PASSED on a fresh database`.
- `make openapi` then `make openapi-check`: `docs/openapi.json matches the application`.
- `cd backend && pytest -q`: **1901 passed, 1 skipped** (P5: 1872).

## Refined estimating model, P7: the API and the connector (2026-11-18, PLAN.md §53.4 P7)

- **Staffing adjustment routes** (`calculation.py`, TRD-V2-API-008): `GET`, `PUT` and `DELETE
  /revisions/{id}/staffing-adjustments`. A set names a row the rules produced and a scope: the
  whole row (every week the rules staff it), a phase (`pre`, `disc`, `s0`, `build`, `uat`,
  `train`, `golive`, `post`, or `after_build`), a run of weeks, or one week. A week set to the
  rule's figure loses its adjustment. A set or clear that changes nothing stores no run. A row
  the rules did not produce is 422 `UNKNOWN_STAFFING_ROW`; a week outside the project is 422
  `WEEK_OUTSIDE_PROJECT`; a frozen revision is 409; a failing gate is 409
  `ESTIMATE_GATES_FAILED`. Set and clear recalculate at once and return the revision payload.
- **Preview** (`POST …/staffing-adjustments/preview`): proposed cells laid over the saved ones,
  nothing written; returns totals (cost only to ADMIN and MARGIN_VIEWER), rows, week totals,
  the difference against the rules and the checks. The screen takes margin and cost from it.
- **The tick** is saved by `PUT /revisions/{id}/settings` (`include_contingency`, alone or with
  the settings); no run is made and no hash changes.
- **Revision payload**: `staffing_adjustments` at the top level (each cell with the rule's
  figure), beside `gates` and `include_contingency`; lanes, fact record and the adjustment
  summary stay inside `full_estimate`.
- **My Estimates as saved** (review item S3): `include_contingency`, `adjusted`, `to_complete`,
  `gates_failing`, `revenue`, `contingency`, `revenue_with_contingency`, `total_weeks`,
  `staffed_hours` and `price` (with contingency when ticked). The run shown is the one made on
  the revision's current inputs. A withdrawn estimate has no price.
- **Connector**: `set_staffing_adjustment`, `clear_staffing_adjustments`,
  `list_staffing_adjustments`, `set_include_contingency`. The server instructions now say cost
  and cost rates are the restricted figures and the margin reaches every estimator.
  `qa/mcp/live_client.py` and `qa/mcp/full_estimate_walk.py` follow the contract (settings at
  Calculate, no `overall_size`, an override without a reason accepted, both margins for an
  estimator); they need a running server and were compiled, not run.
- **Tests**: `test_staffing_adjustment_routes.py` (new, 34), written first; `test_mcp.py` and
  `test_mcp_catalogue_walk.py` extended. `docs/openapi.json` regenerated.
- **Documents**: 09 (API-007, API-008, API-009, MCP-004, §5.1), 13 (REF-P7), `docs/MCP_CONNECTOR.md`.
- **Gates**: whole backend suite 1951 passed, 1 skipped; `make db-gate` passed on a fresh database;
  `make openapi-check` passed.

## Refined estimating model, P8: the description (2026-11-18, PLAN.md §53.4 P8, §52.8)

- **`backend/app/modules/describe.py`** (new): a pure function of fixed templates from the stored
  fact record and the run's phases, rows, settings and revenue totals to the entries of "How this
  estimate was produced", grouped Scope and size, Timeline, Roles, Price. It imports `decimal`
  only: no model, no clock, no chance. Each entry has a title, a value, one to three sentences for
  the branch the engine took, notes on hand adjustments, the working (Inputs, Rule, Arithmetic,
  What would change it, Location), the derived values and rows it covers, and the facts it used,
  each with the path it was read from.
- **Checkable.** No number, role, platform or phase reaches a text except through the reader that
  records it. Cost, cost rates and margins are never read; the description is the same for an
  estimator and a Margin Viewer.
- **Served** as `full_estimate.description` wherever the full estimate is served (the revision,
  Calculate, the adjustment routes, Try changes, the connector). Computed on read; empty for a run
  stored before the fact record.
- **Hand-set line hours.** Calculate stores `fact_record.line_adjustments`: each library line whose
  hours were set by hand (the library's hours, the hours now, the reason as entered) and the
  estimate by the rules on the same lines at the library's hours beside the estimate as calculated
  (scope hours, staffed hours, revenue, total weeks; no cost). A blank library figure is not filled:
  the line is listed without it and no comparison is made.
- **Adjusted rows** are named in their entry with the weeks adjusted and the hours before and after;
  a row adjusted to nothing keeps its entry; Revenue says what the adjustments moved it from.
- **Tests** (`test_description.py`, new, written first, 307): the 23 golden and 47 edge cases through
  a checker written from the contract (every fact found at its path; every number, role, platform
  and phase in a text among the entry's facts); coverage of every derived value and row; the same
  input twice; every branch of the table of document 11 §11 reached (three by synthetic runs) with
  its sentence; an injected number, role or phase refused; no cost or margin; the worked estimate
  against hand arithmetic; the API.
- **Documents**: 09 §4.3 (DSC-005..008), 11 §11 (the fourth key), 13 (REF-P8).
- **Gates**: whole backend suite 2258 passed, 1 skipped; `make db-gate` passed on a fresh database;
  `make openapi-check` passed.

## Refined estimating model, P8 follow-up: the role tier by its name (2026-11-18, coordinator's ruling)

- The description writes the role tier, the complexity and the size by name (Low, Medium, High;
  Small, Medium, Large), from the engine's own vocabulary (`engine/timeline.py`); a reader is never
  shown "tier 2". The value of "Size and role tier" reads as in the prototype ("Medium · Medium").
- `test_description.py`: no tier number, phase key, row key or branch name in any text of the 70
  cases; the tier named on EC-08 and G-T06. 378 tests in the file.

## Refined estimating model: fixes from the QA review of P8 (2026-11-18, `handoff_v2/qa/refined/REVIEW_P6_P8.md` D1 to D5)

- **D1 (blocker).** UAT was described by Discovery's minimum; the rule is Discovery's length (Calc B25).
  The `phase:uat` fact now carries `discovery_weeks` and no longer lists `phases.discoveryMinWeeks`;
  the sentence and the Rule line say "UAT matches Discovery". Tests at 4, 6 and 9 sprints, Medium and High.
- **Every template re-read against the engine** (`timeline.py`, `staffing.py`, `core.py`): pre-kickoff,
  discovery, sprint 0, build, UAT, training, go-live, post go-live, total; builders and sprints; build
  lanes (full-time, part-time, post-build, variance); shared roles and the held share; Solution
  Architect by share and under D12; QA; the MuleSoft Data Architect; Change Management; the
  assessment; the fixed roles; revenue; contingency. Besides D1: three Rule lines assumed a direction
  the rule set does not fix ("longer", "grows", "reduced share") and now say only what the rule is.
- **D2.** Change Management, a scoped Solution Architect and the assessment are described by what is
  staffed, with the cause of any difference and an Arithmetic line.
- **D3.** A build lane never says "210 of the 200": it gives the weekly arithmetic, staffed against
  scoped with the hours over or unstaffed and why, the hours a week after Build and the weeks, and
  reconciles the timeline's builders with the people on the lane.
- **D4.** No internal value in a sentence: tiers by name; the builder ladder in words.
- **D5.** A role the rules could have staffed and did not has an entry saying why (no QA or Technical
  Director at Low; no Solution Architect under the minimum or for MuleSoft; no MuleSoft Data
  Architect on Consultant hours only). "What would change it" names this run's next threshold for the
  size and the builders. "What it drives" on Size and role tier. Revenue has its Arithmetic.
- **The fact record** gains `absent` and the figures these sentences need (document 11 §11), so the
  rule that every number, role, platform and phase in a text is a recorded fact still holds.
  `test_refined_engine.py::test_a_fact_entry_has_the_six_fields_and_plain_json_numbers` now expects the
  third collection.
- **Tests**: `test_description.py` 394 (truth tests that recompute each corrected claim by hand).

## Refined estimating model: fixes from the QA review of P6 and P7 (2026-11-18, `REVIEW_P6_P8.md` I1 to I3, A1, A3)

- **I1.** A matched worksheet row with a blank Level or quantity keeps reading as incomplete, with
  `level` or `quantity` in `missing`, until a person sets that field on the line; `clear_override`
  no longer completes it; G1 names it (`NO_LEVEL`, `NO_QUANTITY`); a new revision's copy still asks.
  No DDL: the line's `LINE_ADDED` event in `insight.estimate_event` carries `to_confirm`, and a
  later `LINE_TIER_CHANGED` or `LINE_QTY_CHANGED` event says the field was set (`gates.to_confirm`).
  The update records that event when the field is named for such a line even at the same value.
- **I2.** An unmatched row with a blank Level keeps the worksheet's hours and quantity; its Level is
  not reported as blank.
- **I3.** The import response lists `role_differences`: matched rows whose role cell is not the
  library item's role. The library's role is used.
- **A1.** A new revision copies `include_contingency` and the staffing adjustments.
- **A3.** Hours on the adjustment routes are rounded half-up to two decimals.
- **Existing tests changed**, each for the ruling beside it: `test_incomplete_lines.py` (two
  unmatched blank-Level rows moved to the I2 test; the all-blank unmatched row no longer lists
  `level`; a matched row's `missing` gains the field), `test_import_export.py`
  (`test_a_blank_worksheet_quantity_no_longer_means_one`: `missing` gains `quantity`).
- **Document 09**: GATE-009; API-008 corrected (the preview's body is `adjustments`).
- **Gates** (with the P8 review fixes before it): whole backend suite 2354 passed, 1 skipped;
  `make db-gate` passed on a fresh database; `make openapi-check` passed.

## Refined estimating model, P9: the screens (2026-11-18, PLAN.md §53.4 P9; document 12 §9)

- **Workspace** (`Workspace.tsx`): incomplete lines first, each marked with what it needs and completed
  in place (a custom line's name, platform, role from the library's list with nothing chosen, and its
  own hours; an imported library line's Level or quantity nobody chose); the gate message naming each
  line; Proceed unavailable until the lines are complete; the reason for adjusted hours optional, with
  the library's hours shown; a custom line form with no role pre-chosen; the import notice counts the
  incomplete rows and names role differences.
- **Adjusting factors**: the four choices with nothing pre-selected, one sentence of effect each, the
  size as derived, Calculate available when all four are chosen and carrying them; the saved choices on
  later calculations.
- **Results** (`Results.tsx`): headline and cards without contingency; "Include contingency" saved
  through `PUT settings`; the staffing plan adjustable by row editor and by cell, live totals, adjusted
  cells marked with the rules' figure, the banner and "Clear all adjustments"; "How this estimate was
  produced" from the payload's description; the build lanes beside the eleven checks; no figures and
  the gate list when the scope cannot be priced. Removed: "Revenue by week", "Cost by week" (and from
  the copy), and the lines-traced table.
- **My Estimates**: the saved figure, the contingency state, Staffing adjusted, Scope to complete,
  Factors to choose.
- **Console**: `ratioRoles.bands` shown on the rule set screen (REF-UI-08).
- **e2e**: `refinement.spec.ts` (new, 8 tests, synthetic estimate, figures worked by hand);
  `acceptance.spec.ts` and `analytics.spec.ts` amended for the approved changes, each change marked
  in the test with its reason; LT-01 figures read from `v2_golden_expected.json`.
  `playwright.config.ts` finds Chromium under `chrome-linux64` as well as `chrome-linux`.
  80 passed (acceptance, analytics, refinement). `qa_lt01.spec.ts` is QA's recorded walk and was not run.
- **Screenshots**: `docs/design/2026-11-17_estimate_refinement/built-01` to `built-11`, synthetic data.
- **Gates**: frontend type-check and build pass; whole backend suite 2354 passed, 1 skipped (no backend
  change in this package); `make db-gate` passed on a fresh database.

## Refined estimating model: fixes from the QA review of P9 (2026-11-18, `handoff_v2/qa/refined/REVIEW_P9.md`)

- **My Estimates** (item 1): the row has fixed columns under one heading (status, scope hours, weeks,
  saved estimate, contingency, state); the name keeps its width; the page is wider. `built-09` retaken.
- **Checks** (item 2): composed once on the server (`full_estimate.check_list`), served as `checks` in
  the revision payload and through the connector, read by Results and by the export's Summary.
- **A scoped Solution Architect on a platform with no share** (item 3) says why: under the minimum
  (the figure from the rule set), no build hours, or MuleSoft by rule.
- **The row editor** (item 4) opens on the row's current figure.
- **LT-01** (item 5): the acceptance spec states 1,880 hours and $435,650 beside the golden-file read.
- **I1, fail closed** (item 6): not done. Nothing but the `LINE_ADDED` event tells an imported line
  from one added by hand (the line has no import column; `story_name` and the adjustment reason are
  optional text), so a line with no event cannot be read as imported. Left as it is.

## Refined estimating model, P10: the export (2026-11-18, PLAN.md §53.4 P10, §52.9)

- **One formula workbook for every export, in every state** (`modules/export_workbook.py`, XlsxWriter;
  `modules/exports.py` keeps the route, the file name and what the workbook may hold). Sheets Scope,
  Parameters, Rates, Calc, Phases, Staffing, Summary, Description, Lines traced. The old openpyxl
  builders are removed; `XlsxWriter` is declared in `backend/pyproject.toml`.
- **Calc** states the rules in formulas on named cells of Parameters, with the shared roles on the
  weekly build load and the nearest weekly value. **Staffing** week cells are formulas on Calc's
  segments; adjusted cells are the adjusted numbers, shaded, the rules' figure in a note; totals,
  revenue and (for a Margin Viewer) cost are formulas. **Summary** reads the other sheets; the
  contingency follows the `Include_Contingency` cell on Parameters.
- **Every formula carries its value**, worked beside it by the same arithmetic.
- **Cost** is written only for ADMIN and MARGIN_VIEWER. For anyone else the two margins are values with
  a note; the file holds no cost rate, column, formula or hidden sheet.
- **`handoff_v2/qa/export/recalc.py`** (new): recalculates in LibreOffice and compares every formula
  cell with the value written; types over a staffing week and checks what moves; types over a scope
  hour and a parameter and compares the plan with the engine. 8 of 8 synthetic checks pass.
- **Tests**: `test_export_workbook.py` (new, 21). Changed, each for the new workbook:
  `test_import_export.py` (the Scope sheet's name, values read as stored, ten spare rows above the
  total), `test_v2_api_try_clear.py` (API-015 rewritten: nine sheets, no by-week rows, the Summary
  following the tick; EXP-003's message), `test_gates.py` (the text scan leaves out Parameters and
  Rates, which name every role), `test_pipeline_qa.py`, `test_offering_resolver.py`,
  `test_resolution_follows_record.py` (sheet name, stored values). e2e AC-068 reads the new Summary.
- **Not as planned**: Lines traced holds the application's trace as values (its totals are formulas),
  so it does not follow an edit made in the workbook. A change larger than the spare rows, lanes and
  weeks is made in the application; the sheets say so. The owner's confirmation in Excel is still to do.
- **Documents**: 09 §9 (EXP-004 to EXP-007, CHK-001), 13 (REF-P10), `docs/MCP_CONNECTOR.md`.
- **Gates** (for this package and the review fixes above it): whole backend suite 2372 passed, 1 skipped;
  `make db-gate` passed on a fresh database; `make openapi-check` passed; `recalc.py` 8 of 8; e2e 80 passed;
  frontend type-check and build pass.

## Refined estimating model, P10b: owner decisions of 2026-11-18 and the QA review of P10 (PLAN.md §53.9 answers 5 to 8; `handoff_v2/qa/refined/REVIEW_P10.md`)

- **Level and quantity nobody chose are held on the line** (answer 5). Migration `0027_line_to_confirm.sql`:
  `estimate.estimate_line.to_confirm text[]`, NULL or a non-empty subset of `level`, `quantity`
  (`handoff/database/schema.sql` is not touched). The import writes it; a line update that names the
  field clears its member at any value, the same value included, with no change event for it; a new
  revision carries it; clearing an hours override leaves it. Gate G1 reads the column only: the
  event-log lookup and the marker on `LINE_ADDED` are removed.
- **Decision D12 is removed; scope lines the rules do not count follow the files** (answer 9, which replaced
  answer 6 the same day; the owner: "Follow the files but ensure to inform the person estimating of this
  decision and why and the outcome so that they can change the roles."). No `pool:sa` route, no scoped term,
  no `staffing.solutionArchitectScopeLabels` (engine, `rule_params.py`, the loader, `v2_seed_expected.json`,
  the export, the description). A Solution Architect comes only from the share. A line whose role is
  Solution Architect or Architect is excluded and raises UNMAPPED_ROLE.
- **Gate G2**: a role that is a row of `gsim.role` passes whether or not the rules count it; any other text
  still fails. Stated once in `gates.evaluate` (`library_roles`).
- **The estimator is told** (`modules/not_counted.py`, the one place the words are composed, every role
  name and the percentage read from the rule set): `scope_rules` in the revision payload; a notice on the
  line and a bar above the lines in the workspace; the check `UNMAPPED_ROLE`, first of thirteen, naming
  each line, its hours and the total; the description entry `scope_not_counted` (from a new derived fact
  of the same key); in the export the column "In the estimate" on Scope and Lines traced, the hours not
  in the estimate under Scope's total, and `Check_NotCounted` on Calc and Summary.
- **Changing the role**: a custom line's role is changed on the line (as before), and its hours then enter
  the estimate under that role's rule. A library line's role cannot be changed on an estimate; a role of
  its own for an estimate line needs a column, which is not added here and is reported for a ruling.
- **The expected files are QA's** (`e9a5ed7`) and are not edited here; the engine reproduces them.
  LT-01 is now 1,810 hours and $416,400 ($437,220.00 with 5 %; cost 164,110).
- **Staffing grid** (answer 7): no change. **Adjusting factors** (answer 8): confirmed a pop-up on each
  way in (the top of the workspace, the complete-scope bar, a new revision), nothing preselected, and
  the server refuses a calculation without the four (409 `ESTIMATE_GATES_FAILED`). No bypass found;
  e2e REF-UI-09 covers each.
- **New check `SCOPED_NOT_STAFFED`** (review D): "N scoped hours not staffed" for the role staffed from
  scoped hours (Change Management) when its rounded or capped weekly figure gives fewer hours than were
  scoped. Reporting only. In the server's `checks`, the description's Arithmetic and the export. The fact
  record carries `scoped_hours_not_staffed`.
- **Export** (review C): 26 spare weeks (were 8); Calc section 5 checks the weeks, the lanes' build
  hours against Scope, the scope rows and the sprints; the Summary
  opens with them and warns beside Staffed hours and Revenue, Staffing above its plan; a spare
  Solution Architect row for each spare lane; lists on the spare lanes' platform and role cells; the
  Summary's checks are headed as the application's at the time of export. `recalc.py` has a ninth
  check for these.
- **Screens** (review E): the row editor of a zeroed row opens on 0; the "lines changed" note of
  My Estimates wraps.
- **Existing tests changed, each for the owner's ruling or the regenerated figures**:
  `test_refined_engine.py` (H7: the row is the share, 10, and the 400 scoped hours are excluded; H8: the
  share of 20 stays and Data Cloud has no row; 350 Architect hours staff nothing; the two tests of D12's
  branches replaced by the fact `scope_not_counted` and by Architect lines that staff no row; a project of
  no weeks routes the Architect line "excluded"; the role-variant scope has no rows from Architect lines),
  `test_gates.py` (G2 with the library's roles), `test_rule_params_refined.py` and
  `test_refined_validation.py` (the label list's cases removed; a rule set that carries it is refused),
  `refined_support.py` (the library's six roles stated), `test_engine_params.py` (the case that shows
  `rounding.min` moving a row is Change Management on G-LT01), `test_description.py` (the two scoped
  Architect tests replaced by the entry on scope hours not counted; the capped Change Management
  Arithmetic ends "190 scoped hours are not staffed."), `test_v2_api.py` and `test_v2_visibility.py`
  (LT-01: 1,810 h, 437,220.00, cost 164,110, margins 0.6247 and 0.6059; its check UNMAPPED_ROLE; the
  route label "Not used by the rules"), `test_staffing_adjustment_routes.py` (thirteen checks; the
  unstaffed-hours case on Change Management), `test_export_workbook.py` (thirteen checks; nine results
  of the script), `test_v2_api_try_clear.py` (26 spare weeks; the column "In the estimate"),
  `db/check_validation.py` (14 rejections), e2e `acceptance.spec.ts` (LT-01 literals) and
  `refinement.spec.ts` (thirteen checks).
  New: `test_migration_0027.py`; in `test_staffing_adjustment_routes.py` the excluded lines, the role
  change and the role the library does not carry; e2e REF-UI-09 and REF-UI-10.
- **Correction to the P10 entry above**: `test_export_workbook.py` had 15 tests, not 21.
- **Documents**: PLAN §53.9; 08 (D12); 09 (GATE-010, EXP-004, EXP-007, EXP-008 new, CHK-001); 10 §4.11;
  11 §3, §4, §7.3 and §11; 12 §9; 13 (REF-P10b); `docs/MCP_CONNECTOR.md`; `docs/qa/DEVIATIONS.md` (one departure fewer).
- **Gates**: whole backend suite 2387 passed, 1 failed, 1 skipped; the one failure
  (`test_offering_resolver.py::test_ac_b10…`, which read only the first 60 rows of a Summary that is now longer)
  was corrected and its file rerun, 11 passed; `make db-gate` passed on a fresh database (14 rejections);
  `make openapi-check` passed; `recalc.py` 9 of 9; frontend type-check and build pass; e2e 82 passed.
  Screenshots `built-11-lines-not-counted.png`, `built-12-check-not-counted.png`.

## Release 2.1.0: the refined estimating model, P11 (2026-11-18, PLAN.md §53.4 P11, §53.9 rulings 10 and 11)

Nothing is deployed and nothing is published to any environment by this entry. Development, Staging and
Production each on the owner's word, by RUNBOOK.md §2b.

- **`VERSION` is 2.1.0** (the health check, the OpenAPI document and the connector's `whoami` state it).
- **The upgrade of a database that release 2.0.0 built and used** (QA review of P10b, U1; no DDL):
  - a published rule set that lacks a setting the rules need or carries one they no longer have is not
    calculated on: 409 `RULES_NEED_PUBLISHING`, naming what it lacks or carries
    (`rule_params.publishing_problem`; before, only a missing `ratioRoles.bands` was asked);
  - a full estimate of an open revision produced under such a rule set, or by a release before 2.1.0 (a
    run with no fact record), is withdrawn as `RULES_SUPERSEDED` on the revision, My Estimates and the
    export (`estimates.basis_problem`); a frozen revision keeps its figures; nothing is written;
  - "Edit as draft" copies the active set without the removed settings (`rule_params.RETIRED_PATHS`);
  - the export no longer fails while the active rule set has no bands (found by the rehearsal): it
    holds the saved lines and says why.
- **RUNBOOK.md §2b** (new): the ordered steps, what the Administrator does in the Admin Console, how
  each step is verified, the window between the deployment and the publish, an interrupted publish,
  the rollback before and after the publish (the second is stated from the code, not rehearsed).
- **Rehearsed**: `qa/release/rehearse.sh` builds a database with release 2.0.0's own gate (commit
  13948ec), populates it through the 2.0.0 API with seven synthetic estimates, applies this release over
  it (0026 and 0027 applied; the loader rewrites nothing and warns) and walks the runbook through the
  application's endpoints: 50 checks, all passed (`qa/release/rehearsal_output.txt`). 4 open revisions
  recalculated on `v2.1.0`, the one with no build hours listed under gate G4, the superseded and the
  archived runs byte for byte the same, `v2.0.0` as published. QA's probes
  (`handoff_v2/qa/refined/probes/p10b/upg_*.py`), run on a database built at `5ba3b38`, now show
  `RULES_SUPERSEDED` and 409.
- **QA review of P10b**: F1, the figures of documents 13 §3, 00 and 12 brought in line with the files
  of record; F2, "of which not in the estimate: N hours" beneath the workspace total and "N of them
  not in the estimate" beside the Summary's Total hours; F3, the sentence on where a Solution
  Architect comes from only where a line left out names that role (the server's `scope_rules`, the
  check, the description, the export); the export's `Check_NotCounted` sentence built from the
  Parameters cells.
- **CI** (pull request 34 was red at `99617e4`): `qa/offering_map/isolation_gate.py` names the objects
  of migrations 0026 and 0027 outside schema `offering`, exactly, as 0023 to 0025 were named
  (`estimate.estimate_revision`, `estimate.estimate_line`, `estimate.staffing_adjustment`, its key,
  `fn:estimate.trg_frozen_revision_adjustment()`, `trg:estimate.staffing_adjustment.trg_frozen_revision`);
  `qa/offering_map/line_sync_audit.py` reads the whole Summary sheet (it read 80 rows of a sheet that is
  now longer, so its hours by offering did not sum).
- **Removed as dead**: the row type `TYPE_SCOPED` of the engine. The sweep for the old shared-role
  base, the old export builders, decision D12, a mandatory reason, the lines-traced table and revenue
  or cost by week found no other reference in the application, the seed or the tests beyond dated
  notes and the assertions that they are gone.
- **DEVIATIONS**: D-2.1.1 to D-2.1.5 are `standing`.
- **Tests**: `test_rules_need_publishing.py` (a rule set of the previous release loads and is refused,
  with and without bands; the draft drops the retired setting; the publish recalculates; a stored full
  estimate under earlier rules is withdrawn while that set is still active; a run of an earlier
  release is withdrawn and a frozen one kept; what makes a set need publishing). Changed:
  `test_staffing_adjustment_routes.py`, `test_description.py`, `test_refined_engine.py` (the wording
  rule and the fact's `architect_lines`), `test_offering_resolver.py` (reads the whole Summary).
  `recalc.py`: the total's note, the wording rule, the sentence following an edit.
- **Not done here**: `e2e/tests/qa_lt01.spec.ts` is QA's and is left as it is (the plan has the
  synthetic walk of `refinement.spec.ts` replace its screenshots). A role of its own for a library
  line waits for the owner. The confirmation of the export in Excel is the owner's.
- **Gates on the release tree** (the CI steps, in CI's order, run locally): `make db-gate` passed on a
  fresh database (14 rejections); whole backend suite 2395 passed, 1 skipped; `make openapi-check`
  matches; `make offering-gates` in full: contract and relationship gates pass, ISOLATION CONFIRMED,
  traceability audit G1 to G10 pass, alignment report A1 to A4 pass, SYNC CONFIRMED;
  `db/measure_budgets.py` (CI's scaled fixture): 30 of 30 interactions inside budget and every version
  2 case ok; the full-scale `make perf` earlier on this package: publish of 501 open revisions 7.2 s
  (budget 60 s), analytics 0.07 to 0.41 s at 2,000 estimates; frontend type-check and build pass;
  `recalc.py` 9 of 9. `npm ci` and `playwright install` were not repeated locally.
- **After the release commit (84eb490)**: the acceptance suite as CI runs it (`CI=true npx playwright
  test`, every spec, fresh database): 82 passed, 1 failed. The failure is `qa_lt01.spec.ts`, QA's walk
  of release 2.0.0, which waits on a Calculate button that is disabled until the four adjusting factors
  are chosen (it has not been able to pass since P9). It was first left out of the suite; that was
  reversed on the coordinator's ruling (a test is not ignored to get green; PLAN §53.4 P11 says the
  synthetic walk replaces its screenshots, not the spec). **Fixed instead**: the walk now finds nothing
  pre-selected, chooses LT-01's four factors, and asserts the figures of record ($416,400.00 and 1,810
  hours; $437,220.00 once "Include contingency" is ticked, on Results and on My Estimates). No
  `testIgnore`. `CI=true npx playwright test` on a fresh database: **83 passed** (4 files). The
  artefacts the walk writes under `handoff_v2/qa/run` are those of that run. The connector walks
  against a locally started server: `qa/mcp/full_estimate_walk.py` 28 of 28 checks pass (LT-01 through
  the connector equal to the golden file, version 2.1.0); `qa/mcp/live_client.py` (the MCP SDK as a
  client, 72 wire exchanges) completed with no failing check.

## P12: the role of a library line, chosen on the estimate (2026-11-18, PLAN.md §53.9 answer 12; part of release 2.1.0)

The owner: "The estimator cannot change the role in the library line but during the estimation upfront it can. Do not
replace the library items at all cost." Option (a) of those reported with answer 9; migration 0028 approved.

- **Migration `0028_line_chosen_role.sql`**: `estimate.estimate_line.chosen_role` (nullable, foreign key
  `line_chosen_role_fkey` to `gsim.role`, check `line_chosen_role_on_a_library_line`: only on a library line and never
  equal to `snap_role`); the journal's vocabulary widened with `LINE_ROLE_CHOSEN` as 0018 widened it. The frozen-revision
  guard of 0022 covers the column. `schema.sql` untouched; `gsim.scope_item` never written.
- **The role in effect** is `coalesce(chosen_role, snap_role)`, stated once in `backend/app/line_role.py` and read by the
  engine's lines, gates G1 to G3, `hours_by_role`, the input hash (with `chosen_role` only when set), UNMAPPED_ROLE, the
  description, the export, the connector and the workspace notices. The remedy now reads "change the role on the line".
- **Chosen upfront or later**: `POST /revisions/{id}/lines` and `PATCH /lines/{id}` take `role` for a library line; the
  offer is the active rule set's four scope roles and the line's library role (which clears the column); anything else is
  422 `ROLE_NOT_OFFERED` with the list. No reason; a change is a `LINE_ROLE_CHOSEN` event, a repeat writes nothing;
  `LINE_ADDED` records the role in effect. A frozen revision answers 409; a revision copy carries the column. Line
  payloads carry `role_used`.
- **Screens**: a role choice beside the Level on every library line, on a draft (sent with the create) and on a saved
  line; "<role used> · library role <name>" when another role is chosen. **Export**: Scope has "Role" (the library's) and
  "Role used"; `Scope_Role`, "Counts as", the hours by role and the excluded-hours sentence read the role used; Lines
  traced shows the role used. **Connector**: `add_line` and `update_line` take `role`; the stale sentence that an
  override needs a reason is corrected.
- **Every reader of a line's role, and whether it follows the role in effect** (item 4; the Analytics page unchanged):

  | Reader | What it is | Follows the role in effect |
  |---|---|---|
  | `calculation.engine_lines`, Try changes, the dry run | the engine's input | yes, changed |
  | `calculation_result.hours_by_role` (written by `calculation.py`) | hours by role on the workspace bar and the export | yes, changed |
  | `gates.evaluate`, `gates.missing_of` | G1 to G3 | yes, changed |
  | `not_counted.check`, `describe` | UNMAPPED_ROLE, the description | yes, changed |
  | `export_workbook` (Scope, Summary hours by role, Lines traced) | the export | yes, changed; "Role" keeps the library's |
  | `snapshot.input_snapshot` | the input hash | yes, `chosen_role` added when set |
  | `estimate.line_allocation.snap_role` (0025), written by `calculation.py` | the run's copy of the line's snapshot | no, by design: it is the snapshot; its `route` records what the role in effect did |
  | `analytics.v_line_fact` (0025) | analytics basis lines | it exposes `la.snap_role`; no analytics figure reads it (they read `route`, `category`, `staffing_role`), so the page is unaffected. To show the role used there, a replacement view would be needed: not built, reported |
  | `insight.v_training_line` (`schema.sql`, re-created by 0014) and `jobs/dataset_snapshot.py` | the pseudonymised training dataset | no: it exports `l.snap_role`. Whether the chosen role should be in the dataset is a question for the owner; it would need a replacement of a `schema.sql` view, so it is not built |
  | `analytics.custom_scope`, `jobs/custom_scope_scout.py`, `scout.py`, `candidates.py` | custom lines only | not applicable (a custom line has no chosen role) |
  | `scope_item_admin` (library refresh), `console.py` (an owner's read-only view) | the snapshot as such | no, by design; the console's read-only view shows `snap_role` |
  | `imports.py` (I3 `role_differences`) | the worksheet import | unchanged (item 5) |

- **Open question for the owner (item 5)**: when a worksheet row names a library item and a different role (I3
  `role_differences`), the import today keeps the library's role and lists the difference. Whether the worksheet's role
  should become the line's `chosen_role` (when it is one of the four) is not decided; the import is not changed.
- **QA's hand-worked H11 to H13** (7cdc2a2) are reproduced exactly by the engine: H11 2,435 h, $554,075, $581,778.75,
  cost $214,010, no UNMAPPED_ROLE; H12 2,200 h, $502,800, $527,940, $186,240, LANE_SHORTFALL; H13 940 h, $219,550,
  UNMAPPED_ROLE. Names: the event is `LINE_ROLE_CHOSEN`; an empty or unknown role ("", "Wizard", "Architect") is 422
  `ROLE_NOT_OFFERED`; the export's "Counts as" column is computed from the role used and drives the formulas.
- **Isolation gate**: 0028 changes `estimate.estimate_line` (named with 0026) and `insight.estimate_event`, now named;
  the gate records a constraint as part of its table's entry, so these are the exact objects it reports.
- **The capability rail budget on CI** (`db/measure_budgets.py`, "Capability rail (L1)" 1.175 s slowest at 0cccc13):
  measured locally, each side's own script on its own fresh database, twice: `origin/main` (b513bf0, migrations to
  0025) L1 median 0.119 s and 0.118 s, slowest 0.139 s and 0.132 s; this branch 0.107 s and 0.094 s, slowest 0.137 s and
  0.098 s. EXPLAIN ANALYZE of `mapping.filter_by_capability(current release, 'P4C1.4', NULL)`: 7.8 ms on main, 5.0 to
  5.6 ms on the branch, 10 rows each. Migrations 0026 to 0028 touch nothing it reads. The branch is not slower; the CI
  runner is about seven times slower than this machine (median 0.769 s), so one slow sample crosses 1.0 s there. The
  budget and the verdict rule are not changed.
- **Tests**: `test_line_chosen_role.py` (new, written before the code: 5 of its 8 failed first); `v2_schema_tests.sql`
  16 rejections; changed, each for the ruling: `test_incomplete_lines.py` (a library line's role is no longer refused),
  `test_staffing_adjustment_routes.py` and `test_description.py` (the remedy's wording), e2e REF-UI-10 (the library
  line's notice); new e2e REF-UI-11; `recalc.py` (typed rows carry the role used); `qa/release/verify_2_1_0.py` (a role
  chosen after the publish on the upgraded database).
- **QA's case files**: the engine harnesses (`backend/tests/refined_support.py`, `engine_cases.py`) pass a case's
  `chosenRole` as the line's role, as the application passes the role in effect; the expected figures are not touched.
- **Gates, every CI step in CI's order on a fresh database** (the tree of this commit): 0001 identical to `schema.sql`;
  `make db-gate` passed (16 rejections); backend suite 2409 passed, 1 skipped (the parametrised case of
  `test_refined_validation.py` whose rule set the validator refuses, present before this package); `make openapi-check`
  matches; `make offering-gates` exit 0 (ISOLATION CONFIRMED, traceability and alignment pass, SYNC CONFIRMED);
  `db/measure_budgets.py` (CI's scaled fixture) 30 of 30 inside budget, every version 2 case ok; frontend type-check
  clean and build passes (its chunk-size notice is not new); `CI=true npx playwright test`, every spec: 84 passed.
  Also: `recalc.py` 9 of 9; `qa/release/rehearse.sh` 53 checks, all passed (0026 to 0028 applied over a 2.0.0
  database); `qa/mcp/full_estimate_walk.py` 28 of 28; `qa/mcp/live_client.py` complete, no failing check.

## P13: a short paragraph for each entry of the description (2026-11-18, PLAN.md §53.9 answer 13; part of release 2.1.0)

The owner: "The estimate explanation needs to give a much more granular explanation. The prototype has a very
shallow description", narrowed to "The per scope by line is not necessary, the current description is okay, just a
bit of granular description needed to be added instead of one liners." A broader first version (a scope table,
entries per row and per phase, factor alternatives, a totals reconciliation) was started and discarded on that
ruling before anything was committed.

- **What changed**: only each entry's `text` in `backend/app/modules/describe.py`, now two to five sentences: what the
  figure starts from, the rule and why it applies here, the steps between, what it means for the project. The entries,
  keys, groups, order, the Rule / Arithmetic / What would change it rows, the screen and the export's Description sheet
  layout are unchanged (the sheet carries the same text). For example the build hours name each lane and its hours;
  the shared roles name the lanes that make up the weekly build load and the weekly result for each role; a lane starts
  from its scope and ends on what it was staffed for, short or over; each phase group says the weeks it runs.
- **True on every branch**: each new sentence is written for its branch (a phase with no weeks, no build, the
  shortfall and the overstaffed lane, a held share, an absent role with or without one staffed elsewhere); every
  number in it is read through the recorded facts.
- **Tests**: `test_description.py` gains `test_each_paragraph_is_true_and_its_figures_are_the_files_of_record`, over
  the 23 golden cases, the edge cases and QA's hand-worked H1 to H13: two to five sentences, no figure that is not a
  fact, and every row, phase, total and derived figure an entry reads equal to QA's files of record; and
  `test_a_paragraph_says_what_it_starts_from_and_what_it_means` (the worked estimate, and no Rule or Arithmetic row
  repeated). Changed, each for the ruling: the shape test (two to five sentences, was one to three), the lane-shortfall
  and absent-role tests (their exact texts, the first sentence as before).
- **Documents**: PLAN §52.8 and §53.9 answer 13; 09 (DSC-005 and DSC-010), 12 §9, 13 (REF-P13).
- **The skip removed** (QA's ruling on V7, c40a87c, `backend/tests/test_qa_v7_rulings.py`): in
  `test_refined_validation.py` the conditional skip is gone and the two phase-0 rule sets are asserted as accepted
  like every other set. The V7 row ([50, 100, 400]) stays in `EXTREME_BUT_VALID` only because QA's file reads it by
  that name; it is no longer among the sets run as accepted (`ACCEPTED_EXTREMES`). Its refusal is QA's test.
- **Gates, every CI step in CI's order on a fresh database**: 0001 identical to `schema.sql`; `make db-gate` passed (16
  rejections); backend suite **2496 passed, 0 skipped**; `make openapi-check` matches; `make offering-gates` exit 0
  (ISOLATION CONFIRMED, SYNC CONFIRMED); `db/measure_budgets.py` (CI's scaled fixture) 30 of 30, every version 2 case
  ok; frontend type-check clean, build passes; `CI=true npx playwright test`, every spec: 84 passed. Also `recalc.py`
  9 of 9; `qa/release/rehearse.sh` 53 checks passed; `qa/mcp/full_estimate_walk.py` 28 of 28; `qa/mcp/live_client.py`
  complete, no failing check. The built screenshots, the description's among them, are those of this run.

## P13, QA review (2026-11-18, `handoff_v2/qa/refined/REVIEW_P13.md`, 4e26cf0: NO-GO, four sentences false on some estimates)

Corrected in `backend/app/modules/describe.py`; every number was right and stays so.
- **T1**: a build lane is named by its scope role (Developer or Consultant, as the rule set names them), its title too,
  and the resource that staffs it is said after it: "100 hours of Consultant scope on Financial Services Cloud, staffed
  by an Offshore Developer". Before, an Offshore Consultant lane was called "Offshore Developer".
- **T2**: a person at a full week is "full time", not "part time, 40 hours a week".
- **T3**: one person is written as one ("at 40 hours a week", "the full-time person stays on").
- **T4**: where a line is excluded the build-hours paragraph says the excluded lines are staffed by no rule.
- **Added, each read from the fact record**: a library line's chosen role ("On this estimate line 2 counts as
  Developer, not as its library role Solution Architect"; the calculation stores `chosen_roles`); the gap weeks of a
  part-time person who stops before the last sprint and comes back ("with no hours in week 17, the rest of Build"); the
  total weekly build load and each shared role's share of it ("95 hours in all", "20 hours (25 % of 95)"); and why a
  smaller team of builders is not enough ("330 hours is above the 320 that 1 builder finishes within 4 sprints"). The
  engine's fact record gains, for the description only, `smaller_team_*` on the builders fact and
  `part_time_gap_from_week` / `part_time_gap_to_week` on a lane row; no result changes (golden, edge and property
  tests unchanged).
- **Tests**: `backend/tests/test_description_qa_p13.py` (new): QA's probe inputs D1 to D9 copied unchanged, every
  paragraph sound, and each correction and addition asserted; D7 through the API. Changed for the corrections: in
  `test_description.py` the branch phrase of a part-time-only lane ("scope fills"), the lane titles of a Nearshore
  estimate (scope role), and the shared-role sentence of the worked estimate.
- **Gates**: `make db-gate` passed on a fresh database; backend suite **2512 passed, 0 skipped**;
  `CI=true npx playwright test`, every spec, fresh database: 84 passed. The browser run came before one last edit,
  which replaced the literal in `rung - 2` (refused by `test_engine_no_constants.py`) with the ladder index; the
  engine's results are the same (the golden, edge, property and no-constant tests pass on the final tree).

## Release 2.1.1: the rules from the code, the names of worksheet lines, and gates that inform (2026-11-19, PLAN.md §53.9 answers 14 to 16)

Hotfix after release 2.1.0 reached Development. Nothing is deployed or published to any environment by this entry.

- **`VERSION` is 2.1.1** (the health check, the OpenAPI document and the connector's `whoami` state it; `docs/openapi.json`
  regenerated).
- **The rules come from the code at deploy** (answer 14). `seed/load_estimating_rules.py`, which the gate job runs on every
  deploy, hands the rules it builds from the checksummed sources to `app.jobs.publish_rules_from_sources`; when the active
  rule set does not satisfy the parameter model it publishes the next version through the console's own publish
  (`_save_rules_draft`, `_publish_rules`): from v2.0.0, v2.1.0 with the change note "rules of release 2.1.0, from the
  checksummed sources", open revisions recalculated, frozen ones untouched, audit actor `deploy:rules-from-sources`. It
  writes nothing when the active set is the sources or satisfies the model, and says so in the log. It runs as the gate
  job's database user (the owner of the schema), as `repair_line_resolutions` already does; no `SET ROLE`. The `seed`
  target runs the loader with the backend's Python when there is one. Tests: `test_rules_from_sources.py` (4),
  `test_seed_estimating.py` SEED-006 (CHANGED: it asserted the warning that told an Administrator to publish; the loader
  now publishes, so it asserts the "nothing to publish" line on a seeded database).
- **The Admin Console is release 2.0.0's** (`EstimatingRules.tsx` restored from b513bf0), with two lines differing,
  both reading the dotted block `ratioRoles.bands` by its path: the read-only display (2.0.0's shows nothing for it)
  and the draft editor's starting value (with 2.0.0's line the block opens empty, the save sends no bands and is
  refused, which the browser suite's AC-064 showed). Nothing else in the console changed.
- **Every line is named by its scope details** (answer 15). Cause, from Development's estimate read through the connector
  by the coordinator: the worksheet's 89 rows outside the library held only "NEW" in the Scope Item column; 2.0.0 stripped
  the marker only before a dash and named each line "NEW" (a G1 placeholder), 2.1.0 named it nothing. The import also
  read only five header spellings (QA's own E4 fixture, headed "Item", "Complexity", "Story", lost its item). Now: the
  name is the item without the marker, else the story, else the description (`app/line_name.py`); columns are read under
  the names worksheets use; hours are the row's total (never Library Hours or Level N Hours); total and subtotal rows and
  rows with no scope details are not imported and are listed (`rows_skipped`); a line an earlier import left reads its
  story or description as its name, and a custom line with none of the three is left out of the gates and the figures
  and counted once (LINES_WITHOUT_SCOPE_DETAILS). Nothing is invented: a "NEW" row with no story or description keeps
  "NEW" and is reported. Tests: `test_worksheet_names.py` (8); `test_incomplete_lines.py` row case 9 CHANGED (a row with
  no item at all is no longer imported; the case is now a row marked only "NEW").
- **The gates inform; only G4 and G5 block** (answer 16, amending §52.4 and D25). Release 2.0.0 (13948ec,
  `engine/core.py` lines 66 to 73) calculated a scope with an unknown role (excluded, UNMAPPED_ROLE) or an unknown
  platform (UNKNOWN_PLATFORM) without refusing, so G2 and G3 now inform as G1 does; G4 and G5 stay
  (`gates.BLOCKING_GATES`). The lines G1 names are one check, INCOMPLETE_LINES, with the lines behind "Show the lines" on
  Results and in the Workspace's information bar; Calculate is no longer disabled by them; the export lists G1 to G3 as
  "Check". Tests: `test_gates_inform.py` (4: the 2.0.0 paths, a "Sample"-shaped estimate of 76 matched and 89 NEW rows,
  both equal to QA's independent calculation, and G4/G5 still blocking). Tests CHANGED because they asserted that G1, G2
  or G3 refused the calculation, each now asserting the calculation and the informing gate, or moved to G4 where the test
  is about a skipped or withdrawn estimate: `test_gates.py` (G1, G2, G3 alone; Try changes; the publish skip; the
  withdrawn payload; the recalculation job), `test_incomplete_lines.py` (four), `test_staffing_adjustment_routes.py`
  (the adjustment refusal moved to G4; the G2 test, which also no longer commits its estimate, which had leaked into
  later tests; the check list is 14 long), `test_export_workbook.py` (14 checks; G1 is a "Check"), `test_v2_api.py`
  (API-007 and API-008), browser REF-UI-01, REF-UI-06 (B is held by G4), AC-053, REF-UI-04 (14 checks); new browser test
  REF-UI-12 (a worksheet with NEW rows, a subtotal, the information bar and its toggle, the check on Results).
- **RUNBOOK.md §2b** rewritten for 2.1.1 (the deploy publishes; step 1 corrected: on a used database the gate prints "the
  fresh-database gate does not apply"; Development, on 2.1.0 with v2.0.0 active, gets v2.1.0 from its next deploy;
  which gates still hold an estimate). `qa/release/` rehearses 2.0.0 to 2.1.1 with no console step
  (`verify_2_1_1.py`, `rehearse.sh`, `README.md`).
- **Checks, in CI's order on a fresh database (2026-11-19)**: migration 0001 identical to the schema of record;
  `make db-gate` passed; backend `pytest tests -q`: 2522 passed, 0 skipped; `make openapi-check` matches;
  `make offering-gates` passed (sync confirmed); `measure_budgets.py` (small) passed; frontend type-check clean and
  build passes; `make db-fresh migrate bootstrap seed` then `CI=true npx playwright test`, every spec: 85 passed.
  Also `handoff_v2/qa/export/recalc.py` 9 of 9; `qa/release/rehearse.sh` all checks passed (v2.1.0 published by the
  loader from the sources: 4 open revisions recalculated, 1 skipped by G4; the second run wrote nothing; grants 29;
  v2 schema tests); `qa/mcp/full_estimate_walk.py` 28 of 28 (it now reads the release from `VERSION`);
  `qa/mcp/live_client.py` 18 checks, none failing.
- **QA review of 2.1.1 (c00d996, REVIEW_2_1_1.md: GO), two fixes before the push** (PLAN.md §53.9 answer 16):
  - D1: the export's Scope sheet ("Scope Item") and Lines traced sheet name each line by `line_name.name_in_effect`,
    as the screens do, so a line 2.0.0 named "NEW" reads its story or description there (`export_workbook.py`; test
    `test_worksheet_names.py::test_the_export_names_a_line_as_the_screens_do`).
  - A blank quantity beside a stated total keeps the total (quantity 1, the per-unit base equal to the total, as
    2.0.0 stored it) and the quantity is to confirm, listed by INCOMPLETE_LINES; only a row with neither a quantity
    nor a total carries 0 hours (`imports._commit_rows`; test
    `test_worksheet_names.py::test_a_blank_quantity_beside_a_stated_total_keeps_the_total_and_asks_for_the_quantity`).
    Tests CHANGED because they asserted 0 hours for such a row: `test_incomplete_lines.py` (three unmatched cases,
    the matched blank-quantity case moved to the new test, `test_a_blank_quantity_stays_to_be_chosen_...`) and
    `test_import_export.py` (`test_a_blank_worksheet_quantity_no_longer_means_one`, now
    `..._beside_a_stated_total_keeps_the_total_and_is_to_confirm`, which also asserts the row with neither).
  - A blank Level beside a stated total on a library row is read as 2.0.0 read it (13948ec: Medium, the total kept,
    adjusted where it differs from the library's Medium hours × quantity), the Level marked to confirm as information
    (`imports._commit_rows`; test `test_worksheet_names.py::test_a_blank_level_beside_a_stated_total_keeps_the_total_and_asks_for_the_level`).
    Tests CHANGED because they asserted 0 hours for such a row: `test_incomplete_lines.py` (the matched blank-Level
    case moved to the new test; `test_a_blank_level_stays_to_be_chosen_...`, `test_the_import_writes_what_is_still_to_choose_...`,
    `test_setting_the_field_clears_its_member_...`, `test_a_new_revision_copies_what_is_still_to_choose`) and
    `test_gates_inform.py` (line 6 now needs only a Level).
  - Run after the fixes: `make db-gate` passed; backend `pytest tests -q` 2523 passed, 0 skipped; frontend build;
    `make db-fresh migrate bootstrap seed` then `CI=true npx playwright test`, every spec: 85 passed.
    After the blank-Level change: `make db-gate` passed; backend 2523 passed, 0 skipped; browser suite on a fresh
    database, every spec: 85 passed.

## Release 2.1.2: the factors only at Calculate, and zero is a number (2026-11-19, PLAN.md §53.9 answer 17)

Nothing is deployed or published by this entry. `VERSION` is 2.1.2 (`docs/openapi.json` regenerated). The worksheet's
custom items were re-scoped by the owner to release 2.2.0 (PLAN §54); the import's column reading is 2.1.1's.

- **The adjusting factors only at "Calculate full estimate".** Places changed:
  1. Workspace header: the "Proceed to full estimate →" button (`proceed-top`) is removed.
  2. Workspace, the bar under the lines: the "Choose the adjusting factors" button (`choose-factors`) is removed; the bar
     says only that the scope is complete or ready.
  3. Workspace, the bottom bar: the one way in, renamed "Calculate full estimate →" ("Save & calculate full estimate →"
     with unsaved changes); its notes say "Calculate full estimate".
  4. Results: G5 is left out of the gate list and of "what to complete"; a never-calculated revision says "Run Calculate
     in the workspace".
  5. My Estimates: the "Factors to choose" badge is removed; the server's estimate list leaves G5 out of `to_complete`
     and `gates_failing` (`estimates.py`).
  The server keeps G5 (`gates.BLOCKING_GATES`); it is reported only by a Calculate that lacks the four. Nothing opened
  the pop-up on a new revision or after an import; REF-UI-09 now asserts that nothing else asks.
- **Zero is a number.** `gates.missing_fields` reports hours only when a line has no figure at all, never for 0; G1's
  sentences no longer ask for hours above zero; the Workspace's own check and the custom line form take 0 as complete;
  INCOMPLETE_LINES follows. The import: an explicit 0 is the row's figure (a library row's 0 is an adjustment with the
  worksheet as its reason; the override no longer needs hours above 0); a blank or unreadable hours cell is reported in
  the import's answer (`blank`), never as `missing`; a library row with a blank hours cell and its Level and quantity
  stated takes the library's hours, as 2.0.0 did. A line keeps no mark of a blank hours cell (that would be DDL on
  `to_confirm`, migration 0027; not proposed).
- **The worksheet reader for the owner's layout** (PLAN §53.9 answer 17 and §54; QA's corpus,
  `handoff_v2/qa/sdw_corpus/`, c53ff18). `app/modules/sdw_reader.py` replaces the 2.1.1 parser: every sheet and cell;
  the scope tables wherever they sit (one or two header rows, merged cells, a header under a title block, several
  sheets, a non-scope table listed as such); the simple hours formulas (`=IF(K2="","",K2*N)`, `=K2*N`, `=SUM(...)`)
  evaluated when the file stores no value; every row classified (blank, section, total or subtotal, scope); one table
  of the words headers use (`FIELDS`), the platform column confirmed by its content. The estimate takes the core fields
  only (the owner): a grouping (Requirement, Story, Epic, Feature) and Boundary # are recognised and not written to the
  line; `story_name` stays empty from an import. The label names every line it gives; a custom line's description is the
  row's own; a platform alias is stored as the canonical platform; a near or ambiguous library name is a custom line with
  the library items it is near offered (`rows[].candidates`); the answer lists every column (`columns`: field, or "not
  used" with its kind) and every skipped row by sheet and row.
  QA's corpus on 2.1.2 (`check.py` on `estimator`): 16 of 36; family A 0 of 14, every failure the name of a library
  line, which must be the label while the snapshot keeps the library's name: there is no place on the line for it
  without DDL. With the proposed migration 0029 (`estimate_line.worksheet_label`, local branch
  `claude/proposal-0029-line-label`, not in 2.1.2): family A 14 of 14 (determinism and shuffled copies included), the
  corpus 30 of 36.
- **Blank is not zero** (the coordinator for the owner, QA's workbook 09): a blank hours cell makes a line that lists
  "hours" as information (0 hours, adjusted, the import's "Incomplete worksheet row:" reason, `line_name.hours_blank`);
  an explicit 0 lists nothing; entering the hours clears it. Tests changed back accordingly (each says so):
  `test_worksheet_names.py` (three), `test_import_export.py` (one), `test_incomplete_lines.py` (three cases),
  `test_gates_inform.py` (two). The corpus: 17 of 36 (09 now passes).
- **Checks, in CI's order on a fresh database (2026-11-19)**: migration 0001 identical to the schema of record;
  `make db-gate` passed; backend `pytest tests -q` 2524 passed, 0 skipped; `make openapi-check` matches;
  `make offering-gates` passed; `measure_budgets.py` (small) passed; frontend type-check clean and build passes;
  `make db-fresh migrate bootstrap seed` then `CI=true npx playwright test`, every spec: 85 passed. Browser tests changed
  on the way: REF-UI-01 sets the hours under Adjust (a line complete at 0 hours no longer shows the completing field),
  AC-055 (a platform alias is stored as the rule set's platform), REF-UI-12 (the name in a label column; the import
  notice says "no scope item, label or description").
- **Tests.** New: `test_worksheet_names.py::test_an_explicit_zero_imports_as_zero_and_a_blank_hours_cell_is_information`,
  `test_gates.py::test_zero_hours_are_a_number_and_complete`,
  `test_incomplete_lines.py::test_a_matched_row_with_a_blank_hours_cell_takes_the_librarys_hours_...`. CHANGED, because
  they asserted 0 hours as missing or G5 as a listed problem (each says so in a comment): `test_incomplete_lines.py`
  (missing lists, the unmatched hours cases, the matched blank-hours test), `test_import_export.py` (the level
  worksheet's hours cell is blank instead of 0; the blank-quantity test), `test_worksheet_names.py` (two),
  `test_gates_inform.py` (two), `test_gates.py` (the NO_HOURS case; the 0-hours case of the role test),
  `test_staffing_adjustment_routes.py` (My Estimates: nothing about factors). Browser: REF-UI-01, REF-UI-02, REF-UI-09,
  REF-UI-12, AC-031, AC-045, AC-051 and the LT-01 walk use "Calculate full estimate" and assert no other way in.
- **Migration 0029 declined; the worksheet mapped with nothing lost** (the owner, 2026-11-19: "The issue with the scope
  item label is minor, the scope item label does the same work as the scope item template, they are the same, there is
  no need to change the naming, just configure the SDW to map the scope item label and other columns to their
  respective section in the app such that no information is lost."). d7a23c3 stays unmerged on
  `claude/proposal-0029-line-label`. A library line keeps its template's name; a custom line is named by its Scope Item
  Label; a library row's label goes to `story_name`, its own description (where it differs from the library's) and its
  assumptions to `deal_assumptions`; grouping columns (Requirement, Story, Epic, Feature, Area, Phase) and other columns
  (Boundary #) are recognised and not used. The readout names where each value went (`lands_in`). PLAN.md §53.9, §54.10.
- **Correction B, no renamed terms** (the owner: "there should be [no] renaming within the app; the app just needs to
  properly map the entries from the scope definition worksheet when creating the estimate lines"): no "Worksheet label"
  and no "Worksheet description:" prefix; values are labelled with the worksheet's own column names ("Scope Item Label",
  "Scope Item Description", "Assumptions") in `imports.py`, `sdw_reader.py` and the Workspace's Details
  (`scope-item-label-N`). PLAN.md §54.10 updated. Test changed: `test_worksheet_names.py` (the deal text's prefixes).
- **Correction A, the export restored with formulas** (PLAN.md §53.9 answer 18; the owner: "the exported excel is not
  properly formatted and has so many unnecessary worksheets. The previous generated worksheet was okay; the only
  adjustment was to make it have the formulas such that if any adjustment is made, for example hours changed, the
  totals also get adjusted automatically."). `exports._build_workbook` writes release 2.0.0's five sheets (b513bf0):
  Full Estimate, Summary, Phases, Staffing, Lines traced, in its layout, with no Parameters, Rates, Calc or Description
  sheet and no by-week money rows. Formulas, each written with its value (XlsxWriter): a line's resolved hours (the
  adjusted hours if typed, else Level hours × quantity) and the total; Staffing's row totals, revenue, cost (ADMIN and
  MARGIN_VIEWER only), week totals and grand totals, an adjusted week shaded; Phases' start, end and total; Summary's
  hours, weeks, revenue, contingency, revenue with contingency, Price on the Yes/No cell, cost and margins for MV,
  hours by role and platform as SUMIFs; Lines traced's totals. `export_workbook.py` and `test_export_workbook.py` are
  removed (the deletions are in QA's commit f53edde, which took the staged paths). `handoff_v2/qa/export/recalc.py`
  rewritten for the five sheets: LibreOffice recalculation, a week typed over, a line's hours typed over, no cost for an
  estimator: 5 of 5. Documents 09 (TRD-V2-EXP-009 supersedes -001, -002, -004, -005, -007, -008), 12 and 13 (API-015,
  AC-068, AC-075, REF-014, REF-P10, the change rows) say so. Tests CHANGED, because they asserted the nine-sheet
  workbook (each says so): `test_v2_api_try_clear.py` (API-015 both, EXP-003: the five sheets and their formulas);
  the sheet named "Scope" read as "Full Estimate" in `test_import_export.py` (also the sheet names; the CHOOSE formula
  gone), `test_pipeline_qa.py`, `test_worksheet_names.py`, `test_offering_resolver.py`,
  `test_resolution_follows_record.py`, `test_attribution_of_record.py`, `test_estimating_factor_modes.py`,
  `test_line_chosen_role.py` (the Summary's role row is a SUMIF on Full Estimate's Role used column, in place of the Calc
  sheet's Counts-as). Browser: AC-068 (the five sheets, Staffing from row 5, Price, and no margin with contingency while
  the box is not ticked, as on Results).
- **Checks after corrections A and B, in CI's order on a fresh database `estimator` (2026-11-19)**: migration 0001
  identical to the schema of record; `make db-gate` passed; backend `pytest tests -q` 2514 passed, 0 skipped (2524 before,
  less the ten tests of the removed `test_export_workbook.py`); `make openapi-check` matches; `make offering-gates`
  passed once `qa/offering_map/line_sync_audit.py` read the lines sheet by its restored name, Full Estimate (CHANGED;
  it read "Scope"; its reports regenerated, the same hours by offering, listed by hours as release 2.0.0 lists them);
  `measure_budgets.py` (small) passed; frontend type-check clean and build passes; `make db-fresh migrate bootstrap
  seed` then `CI=true npx playwright test`: 85 passed. `handoff_v2/qa/export/recalc.py`: 5 of 5.
- **The factors pop up after "Proceed to full estimate"** (PLAN.md §53.9 answer 19; the owner: "adjusting factors used
  to have its pop up page after proceeding with full estimate before generating the full estimate. That is how it should
  be."). `Workspace.tsx` has release 2.0.0's two buttons again: `proceed-top` ("Proceed to full estimate →") and the bottom
  bar's ("Proceed to full estimate →", "Save & proceed →" with unsaved edits, 2.0.0's wording beside it); each opens the
  pop-up, whose "Calculate full estimate" alone generates the estimate. Nothing preselected and Calculate disabled until
  four are chosen, as approved. Browser tests CHANGED (each says so): REF-UI-01 (both buttons present, 2.0.0's labels),
  REF-UI-09 (both ways open the pop-up; only its Calculate calculates), REF-UI-02's comment, AC-031 ("Save & proceed"),
  AC-031's size check, AC-045, AC-051 (two places) and the LT-01 walk (`qa_lt01.spec.ts`) press `proceed-top` as in 2.0.0.
  Frontend type-check clean, build passes; `make db-fresh migrate bootstrap seed` then `CI=true npx playwright test`: 85
  passed.

## Release 2.2.0 in progress: the worksheet reader beyond the owner's layout (2026-11-19, PLAN.md §54)

Separate commits from the proposed migration 0029 (not merged), so either ships alone.

- Header words added to `sdw_reader.FIELDS` (Number of Units, Hours / Unit, Total Est. Hours, Deal Assumptions; Area,
  Phase and Workstream as a grouping). Level letters and case (L, M, H, "low", "HIGH"). Hours written as text ("16 h",
  "12 hrs", "1,200"); an unreadable cell is kept as written and reads as blank. A worksheet with no item column is
  matched to the library by its label. An item column whose header names no field is known by its content (most of its
  values are library names or carry the new-scope marker). Each column in the readout names its table
  (`table_header_row`).
- Tests: `backend/tests/test_sdw_reader.py` (formulas, letters and text hours, an item column by content with totals,
  a grouping recognised and not used, the same reading twice).
- QA's corpus on `estimator`: 21 of 36 (07, 10, 21 and 22 now pass). 15 fails only the runner's column check: its two
  tables sit on one sheet and `check.py` finds a column by sheet and letter, so it reads the first table's entry; the
  answer gives each entry's `table_header_row` for the runner to tell them apart. Family A fails only on library
  lines' names (migration 0029).

## Artifact build of the front end (2026-12-02)

**What was added.** A second build of the same React front end, published as a Claude artifact. The screens are the application's own; only the transport differs. A first hand-written page (`artifact/index.html`) was replaced by this the same day and removed.

- `frontend/src/artifact/api.ts` answers the screens' `api` calls through the "Estimator app" connector. Every connector tool is one API route, so a request is matched back to its tool by method and path. Roles, audit, triggers and cost visibility apply unchanged, and the engine stays in `backend/app/engine/`. A route with no tool is refused with `NOT_IN_CONNECTOR` and its reason; nothing is imitated.
- `frontend/src/artifact/tools.ts` is generated from `backend/app/mcp/tools.py` by `frontend/scripts/gen_connector_tools.py` (76 tools). Re-run it when the catalogue changes.
- `frontend/src/artifact/main.tsx` has no sign-in screen: identity is the account that authorised the connector. `ClaudeDock.tsx` is the "Ask Claude" panel, which changes an estimate only through the same API calls. `dialogs.ts` draws confirm and prompt in the page.
- `npm run build:artifact` (`vite.artifact.config.ts`, then `scripts/inline_artifact.mjs`) writes one HTML document to `frontend/dist-artifact/index.html`.
- Sync: the estimate list, the open estimate and the open revision are watched through the connector, re-read every 30 seconds while the page is visible and after every write. This is polling, not a push from the database.

**Changes to the shared front end, behaviour of the web build unchanged.** `components/common.tsx`: `useLoad` re-reads on a window event `estimator:refresh` that only the artifact build raises, and a `dialogs` object wraps `window.confirm` and `window.prompt`. `Workspace.tsx` (leave with unsaved changes) and `OfferingReview.tsx` (two notes) ask through `dialogs`.

**Not available in the artifact, because the connector has no tool:** renaming and deleting an estimate, Excel export, worksheet import, proposing a custom line to the library, the staffing preview while typing, Analytics, the rule set and rate card screens, access administration, sync runs, jobs, files and the database screens.

**Verification.** `tsc --noEmit` and both builds pass. The artifact was rendered in a browser against recorded connector payloads: My Estimates, the workspace and the full estimate drew with no script error. Not run: the backend tests, the database gate and the browser suite (no backend, schema or seed file changed, but the browser suite does cover the three shared front-end files above and should be run before release). The artifact has not yet been exercised against the live connector from inside Claude.

---

## The Estimator prototype: a self-contained artifact (2026-12-02, PLAN.md §55)

**What was added.** `prototype/estimator/`: a second, independent application, published as a Claude artifact and
labelled PROTOTYPE. It calculates in the page, lets a person or Claude change anything in an estimate (lines, deal,
staffing plan, rules, rates), and saves each estimate as one JSON document. It does not change the governed
application, and CLAUDE.md's rules stand for the web application (§55.3 lists what differs in the prototype).

- `engine.js`: a JavaScript port of `backend/app/engine/` (decimal.js, 28 digits). `prototype/tests/engine_golden.mjs`:
  **23 of 23 golden vectors reproduced exactly** (derived values, phases, rows by week, rates, totals, checks, line
  trace). The fact record and the description are not ported.
- `rules.json`: the seed rule set and rate card (`handoff_v2/tests/v2_seed_expected.json`), cost rates included.
  `library.json`: the 387 Scope Items as the development database serves them (blanks 13 / 188 / 109 / 239 preserved).
- `app.js`: My Estimates, the scope workspace (platform and offering rails, search, custom lines, tier, role,
  quantity, adjusted hours), the adjusting factors, the full estimate (timeline, staffing plan editable by week, build
  lanes, checks, hours by platform and offering), rules and rates per estimate, Excel export, the Claude panel.
- `store.js`: saves to Cloud SQL through the connector when it offers the store, else to the artifact's own storage.

**The store on Google Cloud (proposed, not deployed).** Migration `0029_prototype_estimate_document.sql`,
`backend/app/modules/prototype_store.py`, three connector tools (76 → 79), `docs/openapi.json` regenerated (additive),
`frontend/src/artifact/tools.ts` regenerated. **0029 awaits the owner's approval (PLAN.md §55.4).**

**Verification.** `make db-gate` passes on a fresh database with 0029 (validation, grants, v2 schema tests).
`tests/test_prototype_store.py` (6) and the catalogue walk with the three tools pass. The prototype was driven in a
browser end to end against local files: create, add from the library, calculate, adjust a week, change rules, export,
Claude adding lines and changing rules through its tools, undo; no script error. Not verified: the artifact inside
Claude (its storage, Claude panel and file save run only there), and the Cloud SQL store against a deployed backend.
The browser suite (`e2e/`) was not run.

---

## The whole application as an artifact, free refinement, an open Claude panel (2026-12-02, PLAN.md §56)

**What changed.** The artifact build now serves every screen of the application, adds a refinement space where an
estimate can be changed without limit and saved to Cloud SQL, and replaces the scripted Claude panel with a
conversation that can act on the whole application.

- `backend/app/mcp/passthrough.py`: the connector tool `api_request`, any route under `/api/` as the person, files as
  base64 both ways. Off unless `ESTIMATOR_MCP_PASSTHROUGH=1`. `tests/test_mcp_passthrough.py` (16 tests).
- `frontend/src/artifact/api.ts`: a request with no named tool, an upload or a download goes through `api_request`.
- `frontend/src/artifact/refine/`: `store.ts` (the working copy, its operations, saving), `RefineLayer.tsx` (the
  screen), `engine.js` (the port of the engine), `defaults.ts` (the bundled copy of rules and rates).
- `frontend/src/artifact/ClaudeDock.tsx`: tools `look`, `estimator_api`, `api_routes`, `go_to`, `refine_open`,
  `refine_get`, `refine_rules`, `refine_change`, `refine_close`; Markdown answers.
- Shared front end, web build's behaviour unchanged: `components/common.tsx` gains `files` (download, CSV, save text)
  beside `dialogs`; the remaining `window.confirm` / `window.prompt` calls (Admin, Sync, DatabaseAccess,
  ImportScopeItems, OfferingRules) and the downloads (viz) go through them. `decimal.js` is a new dependency, used by
  the artifact build only.
- `qa/artifact/walk.js`: the end-to-end walk of the artifact against a local backend.

**Verification.** Backend suite before this entry's backend change: 2,532 passed (11 min 43 s, with 0029 and the
store). After it: `test_mcp_passthrough.py`, `test_mcp.py`, the catalogue walk and the store's tests pass. `make
db-gate` passes on a fresh database. `tsc --noEmit`, the web build and the artifact build pass. The walk (PLAN.md
§56.5): 29 screens with no error notice; the estimating flow through to a real Excel export; a refinement that starts
at the server's figure ($0.00 apart), diverges, is stored in `estimate.prototype_document` and leaves the revision
unchanged; Claude's tools exercised. **Not run:** the browser suite in `e2e/`, which covers the shared front-end files
changed here; the artifact inside Claude against a deployed backend.

**Not live.** Migration 0029 and `ESTIMATOR_MCP_PASSTHROUGH` await the owner (PLAN.md §56.6). Nothing was deployed:
this session has no Google Cloud credentials.

---

## The artifact without blockers (2026-12-02, PLAN.md §57)

**What changed.** `backend/app/mcp/passthrough.py`: the pass-through is on unless `ESTIMATOR_MCP_PASSTHROUGH=0`, and a
second tool, `api_read` (GET only, annotated read-only), sits beside `api_request`. `frontend/src/artifact/api.ts`:
every read of the screen on show is watched and re-read (30 s, and after the page's own writes; 16 watches at most);
a read with no named tool goes through `api_read`; one uploaded file is staged by the Claude app where it offers that;
a pass-through the environment does not offer is reported as that. `RUNBOOK.md` gains "The Estimator as a Claude
artifact"; `qa/artifact/walk.js` says how to run it and covers sync and an upload.

**Verification.**
- Backend: `tests/test_mcp_passthrough.py` (17), `test_mcp.py`, the contract tests, the catalogue walk and the store's
  tests: 373 passed on a freshly gated database. The whole suite, run before `api_read` was added: 2,548 passed.
- Front end: `tsc --noEmit`, the web build and the artifact build pass.
- **The browser suite (`e2e/`), against the web build with the shared front-end changes of §56 and §57: 85 passed**
  (5.0 min). The suite rewrites its screenshots and run files as it goes; those 26 regenerated files are committed
  with this entry, as after earlier runs.
- The artifact walk (PLAN.md §57.5), backend with no environment switch: 29 screens without an error notice; the
  estimating flow and a real Excel export; refinement stored and the revision unchanged; Claude's tools; a change made
  elsewhere shown without navigating; the rate card workbook uploaded and drafted (34 rates).

**Not verified.** The artifact inside Claude against a deployed backend, and the staged-file upload path. Nothing was
deployed from this session.

---

## Estimating by conversation (2026-12-02, PLAN.md §58)

**What changed** (front end, artifact build only). `attachments.ts` reads PDF, Word, PowerPoint, Excel, text and image
files in the page. `ClaudeDock.tsx`: a docked, Claude-style chat with attachments; tools `library` and `build_estimate`
for building a whole estimate in one step; instructions to ask on material gaps and record assumptions on the line; an
"Install as a desktop app" control. The artifact now declares `desktop` and `sample` with images. New dependencies,
used by the artifact build only: `pdfjs-dist`, `xlsx`, `fflate`. The artifact is 3.2 MB.

**Verification.** `tsc --noEmit`, the web build and the artifact build pass. The walk (PLAN.md §58.3): four document
kinds read and delivered; an estimate built and calculated in one tool call, an unknown item refused with its reason,
the assumption stored; and everything of the previous entry still passing (29 screens, flow, export, refinement, sync,
upload). No backend file changed, so the backend and browser suites were not re-run.

**Not verified.** Claude's own judgement on real scoping material, images, PowerPoint, and the desktop install, which
run only inside Claude.

---

## Claude in the artifact: conversation before action, and the model (2026-12-02, PLAN.md §59)

**What changed** (`frontend/src/artifact/`, artifact build only). `ClaudeDock.tsx`: the instructions to Claude are
rewritten so it proposes and discusses before it builds, and changes nothing on an open question; the model asked for
is `inherit` where offered, with a selector and a line saying which answered (it had been the platform's default
tier); tools `estimate` and `compare_options`; Markdown tables. `qa/artifact/converse.js`: a conversation with the
page in which a real model takes each turn through files.

**Verification.** `tsc --noEmit`, the web build and the artifact build pass. `converse.js` (PLAN.md §59.5): four turns
on a realistic RFP; a proposal with nothing created, a build on go-ahead ($213,150, 14 weeks), options compared with
nothing changed, the chosen option applied ($191,150), and the database matching. The first run of turn 3 exposed
answers too large to carry their totals; fixed and the conversation replayed. `walk.js` passes on the final build.
No backend file changed.

**Not verified.** The artifact's own model inside Claude.

---

## Working through the Claude chat, other platforms (2026-12-03, PLAN.md §60)

**What changed** (artifact build only; no backend file). `ClaudeDock.tsx`: Follow changes (the page goes to the
estimate that was just changed elsewhere, for example by Claude in a chat); tools `connectors`,
`connector_tool_schema` and `connector_call` over the person's other connectors; `estimate` with `explain`; the
conversation kept in the browser. `api.ts`: the bridge and the time of the page's last write are exported for those.
The artifact declares Google Drive, Google Sheets, Gamma and Exa beside the Estimator app.
`docs/claude/PROJECT_INSTRUCTIONS.md`: instructions for a Claude Project that estimates through the connector.

**Verification.** `tsc --noEmit` and the artifact build pass. The built page starts in the artifact viewer's emulator
with no error. `qa/artifact/walk.js` on the final build: the new checks (a second connector listed, described, called;
an absent one reported; 16 explanation entries; follow mode going to an estimate changed from outside; the chat kept
across a reload) and all earlier ones pass.

**Not verified.** The real Drive, Sheets, Gamma and Exa connectors, the desktop install, the Claude Project with real
Claude, and anything against a deployed backend.

---

## The artifact as the one place to estimate (2026-12-04, PLAN.md §61)

**What changed** (artifact build only; no backend file). `ClaudeDock.tsx`: the model follows the person's Claude
model, no selector; a live trace of Claude's steps under each answer; a Chats list; the estimate on screen sent with
every message; Follow changes and the desktop buttons removed. `chats.ts` (new): conversations in the artifact's
database, private per person, the browser as fallback. `api.ts`: `probe()` and one retry of a retryable read.
`main.tsx`: controls the connected backend cannot serve are not drawn. `frontend/artifact.capabilities.json` and
`docs/claude/PUBLISHING.md` (new); `docs/claude/PROJECT_INSTRUCTIONS.md` removed. The artifact now declares `db`,
`user` and the Atlassian connector.

**Verification.** `tsc --noEmit` and the artifact build pass; the built page starts in the artifact viewer's emulator
with no error. `qa/artifact/walk.js` (PLAN.md §61.4): the new checks and all earlier ones pass, including a pass
against a backend without the new tools.

**Not verified.** Inside Claude: the real database capability, connectors and model.

---

## The isolation gate names migration 0029's objects (2026-12-04, PLAN.md §55.4)

CI on the pull request failed at `make offering-gates`: `qa/offering_map/isolation_gate.py` reported ISOLATION BROKEN
because migration 0029 adds `estimate.prototype_document` and `estimate.prototype_document_pkey` outside schema
`offering`, and the gate allows a cross-schema migration only the objects it names (as it does for 0022 to 0028). The
two objects are now named there with their plan reference. Nothing else changed: 0 changed, 0 removed, 0 relationship
and 0 integrity violations. Verified on a fresh database: `make db-gate` passed, `make offering-gates` passed
(ISOLATION CONFIRMED, SYNC CONFIRMED). Migration 0029 itself still awaits the owner (§55.4).

## The plan for moving the artifact to the team account (2026-12-04)

`docs/claude/TEAM_MIGRATION.md`: what is built and where, the migration in steps (publish again from the team
account, prove it, pilot, cut over, retire the first artifact), what does not carry over (saved conversations, the
link), the rollback, the decisions still with the owner, and a brief for the team account's session. Documentation
only: no code, schema or test changed. The development backend was deployed by the owner today at image
`v2.1.2-06b5e6b`.

## The artifact finds the Estimator connector under either name (2026-12-04)

In the team account the connector was added by an administrator as "Estimator MCP"; the page asked for "Estimator
app" and Claude answered that connector access was not confirmed. The page now carries a list of names
(`NAMES` in `frontend/src/artifact/api.ts`, from `VITE_ESTIMATOR_CONNECTORS`, default "Estimator app,Estimator MCP"),
tries the ones Claude lists for the viewer first and uses the first that answers `whoami`
(`findServer`, called by `main.tsx`). `frontend/artifact.capabilities.json` declares the same tools under both
names. Nothing in the backend changed. Verified: `npm run build:artifact`; `qa/artifact/walk.js` against a local
backend on a fresh `make db-gate` database, once as "Estimator app" and once with
`ESTIMATOR_CONNECTOR="Estimator MCP"`: all screens, upload, export, refinement, 0 page errors both times.

## opentelemetry-api held below 1.46 (2026-12-04)

CI on pull request 38 failed in the backend tests (689 failed, 62 errors) with `TypeError: get_logger() takes 1
positional argument but 3 positional arguments`. Cause, reproduced in a clean environment: `opentelemetry-api`
1.46.0, released today, made `get_logger`'s `version` and `schema_url` keyword-only, and FastAPI 0.165.1 (which
requires `opentelemetry-api`, unbounded) calls it positionally on every request. Nothing in the application
changed. `backend/pyproject.toml` now holds `opentelemetry-api<1.46`, with the reason beside it; lift it when
FastAPI releases against 1.46. The deployed image `v2.1.2-06b5e6b` was built before the release (it carries 1.45.3)
and is not affected; an image built after it and before this change would fail on every request. Verified in a
clean environment with fastapi 0.165.1 and opentelemetry-api 1.45.3 on a fresh `make db-gate` database: the backend
suite ran with no failure for the 88% of it that fit the local time limit; CI runs the whole of it.

## The artifact never falls through to the web sign-in screen (2026-12-04)

In the team account the artifact, once allowed, showed the web build's sign-in page, whose Google button cannot
work inside Claude ("not found"). The application shows that page when its first question, `/api/me`, fails or
comes back empty, and the artifact's gate had only asked the connector `whoami`, not that question. The gate
(`frontend/src/artifact/main.tsx`) now asks `/api/me` itself before it draws the application and, when there is no
account in the answer, stops at its own card with the reason and the connector's error code, and a Try again button.
A tool result that arrives without `payload` is read from its structured content or JSON text (`payloadOf` in
`frontend/src/artifact/api.ts`). The cards name the connector the page was built for. Verified:
`npm run build:artifact`; `qa/artifact/walk.js` with `ESTIMATOR_CONNECTOR="Estimator MCP"` on a fresh database, 0
page errors. Not verified: inside Claude in the team account, where the cause of the empty answer is still to be
read from the new card.

## The artifact build carries one copy of the connector client on every system (2026-12-04)

The artifact built in the team account kept showing the web sign-in screen after the connector was allowed.
Probable cause: `frontend/vite.artifact.config.ts` returned the swapped module's path as the operating system
writes it. On Windows that has backslashes, which the bundler takes for a different module from the same file
imported by `artifact/main.tsx`, so the page held two copies of the connector client: the gate connected one, the
screens asked the other, which had none, and `/api/me` failed. Both paths are now in the bundler's own form
(`normalizePath`); `scripts/inline_artifact.mjs` refuses a page in which the client appears other than once; and the
connector handle and name are also kept on the page (`setMcp`, `held` in `frontend/src/artifact/api.ts`). Verified
on Linux: the build; a build with the swapped path deliberately written in a second form is refused by the new
check; `qa/artifact/walk.js` as "Estimator MCP" on a fresh database, 0 page errors. Not verified: a build on
Windows, which this environment does not have.

## A refused file route no longer stops an upload in the artifact (2026-12-07)

In the team account everything in the artifact worked except building an estimate from a Solution Design Worksheet:
Claude answered `blocked_by_policy`. An upload is the one request the page sends with a file staged by the Claude
app (the `$file` route), which a view or an organisation may refuse before the connector is reached. The page
(`passthrough` in `frontend/src/artifact/api.ts`) now sends the same request once more with the file inside the
call when the staged route is refused, where it fits the platform's 1 MiB limit on a call's arguments, and says so
with the file's size when it does not. A policy refusal that remains names the tool and whether a file was staged.
`qa/artifact/walk.js` takes `ESTIMATOR_STAGE=refuse` for a view that offers the staged route and then refuses it.
Verified: the build; the walk in that mode as "Estimator MCP" on a fresh database (the staged route refused once,
the rate card draft created, 29 screens, 0 page errors). Not verified: that the staged route is what the team
account's organisation refuses; if `api_request` itself is refused there, the new message will say so.

## The artifact laid out for a Claude panel (2026-12-07)

The owner, after a worksheet import in the artifact: "the UI is not similar to the one in the web application".
The screens are the web application's own, laid out for a browser window some 1440 wide; a Claude panel is
commonly 800 to 1200, where the workspace's three columns squeezed the estimate's lines until the role control, the
quantity and "+ Library" were cut off and the Claude buttons lay over the list. `frontend/src/artifact/artifact.css`
(the artifact build only; the web build is unchanged) now, below 1320: lays the platform list across the top of the
catalogue in columns, gives the lines panel a fixed share, lets a line's controls and the panel's head wrap, keeps
the estimate's header in whole groups, and reduces the sync note to its dot; below 1000 the top bar drops its
labels; below 900 the workspace is one column with the estimate's lines first. At every width the role control is
drawn as the Level control beside it. `qa/artifact/walk.js` takes `ESTIMATOR_VIEW=WxH` for the panel's size and
`ESTIMATOR_SHOTS` to keep a picture of every screen (`only`: the pictures and a worksheet imported through the
screen's own control, without the rest of the walk). Verified: the build; the walk at 1100x800 (29 screens, the
estimating flow, export, upload, refinement, sync; 0 page errors); the pictures at 820 and 1100 read by eye for the
workspace after an import, the home screen, analytics and the full estimate. Published to the first account's
artifact for the owner to try before the team account's.

## Compact connector answers for a conversation (2026-12-07, PLAN.md §62)

From the hand-off written in the account that publishes the artifact. `backend/app/mcp/compact.py` (new):
`detail` (`summary` or `full`) on `get_revision`, `calculate_revision` and `try_revision_settings`, the summary made
in the connector from the route's own answer; `explain_revision` (the estimate in words, by topic); five statements
of fact added to the connector's instructions; `create_estimate`'s description corrected to what it does. The
default is `full` and `ESTIMATOR_MCP_DETAIL_DEFAULT=summary` turns it over, because the published artifact's
screens read these tools without `detail` (§62.2). Fifty lines: 225 KB to 14.7 KB. The page asks for `full` by name
(`frontend/scripts/gen_connector_tools.py`, `tools.ts`, `api.ts`) and `frontend/artifact.capabilities.json` lists
`explain_revision`. Three artifact defects from the hand-off fixed (the template download, new-tab links, the
sign-in screen after start-up); the walk stages uploads as Claude does. No DDL, no route, no engine or rule change;
`docs/openapi.json` is unchanged. Tests: `test_mcp_compact.py` (11), the connector's four files 58 passed, the
artifact walk clean. Proposed and not built: `try_revision_lines`, jobs for publishing, production, outcomes
(§62.6 to §62.9). Not supplied and so not merged: the hand-off's front-end patch.

**Order of rollout:** deploy the backend, publish the artifact from this commit (re-declaring its tools, for
`explain_revision`), then set `ESTIMATOR_MCP_DETAIL_DEFAULT=summary` on the `estimator` service.

## The publishing account's front-end patch merged (2026-12-07, PLAN.md §62.10)

`artifact-changes.patch` from the hand-off archive, applied to the branch without conflict: the loading screen
(`frontend/artifact.html`, `main.tsx`), `frontend/src/artifact/grounding.ts` and `handoff.ts` (new),
`ClaudeDock.tsx`, `chats.ts`, `attachments.ts`, `artifact.css`. Left out: the styles of the removed hand-off
dialog. Added: room under My estimates for the Claude buttons. The 34 grounding checks are in
`qa/artifact/grounding/` (`run.sh`): 34 ok. `qa/artifact/walk.js` and `converse.js` open the in-page chat by
"Ask here", give the stand-in `sample.json`, and report that "Ask Claude" is a plain link to
`https://claude.ai/new` with no target. Verified: type check, build (3,289 KB), the full walk against the new
backend (29 screens, the chat's tools including `check_proposal`, a build from four attached files, a staged
upload, refinement; 0 page errors). The archive's file paths use backslashes: it was made on Windows, which is
the system the duplicate-module fault of 2026-12-04 was inferred for. Not verified: the loading screen and the
reader passes inside Claude; the stand-in for Claude here answers no reader call.

## Pipeline hardening after the readiness QA of 8 December 2026 (2026-12-08, PLAN.md §63)

Branch `claude/pipeline-hardening-1796687816`, from `main` at `dac6f1a`. Nothing deployed; no pull request opened.
No engine, rule set, rate card or DDL change; no tool, argument or answer field renamed or removed; the artifact
(`frontend/`) not changed. Deviations recorded: D-2.2.1, D-2.2.2.

**Defects (a failing test first: `backend/tests/test_pipeline_defects.py`, 9 tests, 9 failed before, 9 pass).**
D1 `backend/app/mcp/tools.py` (`_IDEMPOTENCY`: `format: uuid`, the three descriptions). D2
`backend/app/mcp/compact.py` (`_lines`: `level_hours` from the snapshot, `hours` from `current_hours`). D3
`backend/app/modules/estimates.py` (`_written`: `current_hours`, `calculation_stale`, `resolved_hours` null while
stale; the seven places a write answers with a line). D4 `backend/app/modules/full_estimate.py` (`described`:
`explain_topic` from each entry's `covers`) and `compact.explanation` (a row key as an alias). D5
`backend/app/channel.py` (`CLIENTS`, `CLIENT_SPEC`, the request-scoped marker), `main.py` (read only on the
connector's own request), `events.py` (`record_audit` writes it), `mcp/server.py`, `mcp/passthrough.py`,
`mcp/tools.py` (an optional `client` on every tool that writes). D6 `compact.items` and
`search_scope_items(detail=...)`, default `full`.

**Gaps.** G1 `settings_chosen` on the revision payload and in the summary; the descriptions of `create_estimate`
and `set_revision_settings`. G2, G5, G6 `backend/tests/test_pipeline_gaps.py` (9 tests). G4
`backend/tests/test_pipeline_concurrency.py` (4 tests, real concurrent connections). G6 also
`mcp/server.py` (`_refusal`, `_own_refusal`: one shape), `scripts/gen_error_codes.py` and `docs/ERROR_CODES.md`
(200 codes, each once). G3 `docs/DEPLOY_PRODUCTION.md` (a checklist; not performed).

**Regression suite.** `backend/tests/test_pipeline_e2e.py`, 10 tests through the connector on the seeded database.

**Earlier tests brought in line with the corrected meaning.** `test_mcp_compact.py` (two assertions that held the
defective `level_hours`), `test_mcp_contract.py` (the arguments the connector answers itself now include `client`
and the library's `detail`).

**Verified.**

- `make db-gate` on a fresh database: "validation gate passed: all checks true, 3 rejections fired, 1 acceptance
  accepted, metrics match the facts register"; "v2 schema tests passed"; "PHASE 0 GATE: PASSED on a fresh database".
- The new files: defects 9 passed; gaps 9 passed; concurrency 4 passed; end to end 10 passed.
- The connector's files and the golden vectors together (`test_mcp*.py`, `test_engine_golden.py`): 435 passed.
- The whole backend suite: first run 2,594 passed and 3 failed, all three being the earlier tests named above;
  after bringing them in line, on a freshly rebuilt database: `2597 passed in 849.45s`.
- `docs/openapi.json` regenerated with the libraries CI installs: unchanged.
- The unchanged artifact (`npm run build:artifact` from this branch's untouched `frontend/`) walked against the
  changed backend with `qa/artifact/walk.js`: 29 screens, the estimating flow, export, a build from four attached
  files, a staged upload, refinement, sync; 0 page errors.
- Nothing the artifact uses was renamed or removed: `frontend/src/artifact/` was searched for every tool and field
  touched. It reads `current_hours` (kept; now also on write answers), `calculation_stale` (kept), `row_key`
  (kept), `line_id` and `estimate_id` (kept; it mints none itself that is not a UUID), `j.refused` and `j.error`
  on a refusal (both kept), `refused.fields` (kept, `field` and `message`). It does not read `resolved_hours`
  from a write's answer, `explain_topic`, `settings_chosen` or `client`.

**Not verified.** Anything in Claude itself or against the deployed backend (this branch is not deployed); a
build or a test run on Windows; a production deployment (the checklist is written from the repository, and its
callback path, variables and scripts were read from the code, but no step was run).

## The production checklist withdrawn (2026-12-08, PLAN.md §63 G3)

`docs/DEPLOY_PRODUCTION.md` removed at the owner's instruction: the environment that runs today is the
organisation's, and its availability and backups are accepted as they are for fewer than fifty people. Recorded in
`PLAN.md` §63 (G3) and in `RUNBOOK.md`. Documentation only; one docstring in `backend/tests/test_pipeline_gaps.py`
no longer names the removed file. Nothing in the infrastructure was changed.

## A shorter tool list for each person, and instructions that say when not to use the connector (2026-12-09, PLAN.md §64)

From two people's words about the connector in Claude: the list to approve is overwhelming, and Claude reaches for
it too often. `backend/app/mcp/server.py`: `tools/list` leaves out a tool whose route requires a role the person
does not hold (`_roles_by_route`, `_tools_list`), read from the routes' own `require_roles`
(`backend/app/identity.py`: `required_roles`; `backend/app/main.py`: `app.state.api_routers`); the connector's
`INSTRUCTIONS` begin with when the tools are for and when they are not. An estimator with no role: 42 tools
(27 read, 15 write), where everyone was listed 82. No tool renamed or removed; the routes enforce roles as before
and a tool not listed still answers 403. No DDL, engine or rule change; the artifact not changed;
`docs/openapi.json` unchanged (no route changed). Tests: `backend/tests/test_mcp_tool_list.py` (4);
`test_mcp.py`, `test_mcp_passthrough.py` and `test_pipeline_defects.py` ask as an Administrator where they
assumed one list. The connector's and the pipeline's suites: 419 passed on a fresh `make db-gate` database
(PHASE 0 GATE passed). Not verified: Claude's own behaviour with the new instructions, and the artifact in Claude
as a person with no role.

## Nineteen tools, and one call for the lines (2026-12-09, PLAN.md §65)

At the owner's instruction after §64. `backend/app/mcp/tools.py`: `LISTED` (17 named tools; with the two
pass-through tools a person is listed 19, where it was 82), `listed_names` (`ESTIMATOR_MCP_TOOLS=all` lists the
whole catalogue), the tool `edit_lines`. `backend/app/modules/estimates.py`: the route
`POST /api/revisions/{revision_id}/lines/batch` (`edit_lines`, `LineBatch`), each item handed to the single-line
route's own function in one transaction, all or nothing; `_calculation_stale` taken out of `_written` for both.
`backend/app/mcp/server.py`: the list, and the instructions' short path. `backend/app/mcp/passthrough.py`: the
two descriptions. `docs/openapi.json` and `docs/ERROR_CODES.md` regenerated (one route, two codes). No DDL, engine
or rule change; no tool removed: every name is still answered when called.

The page: `frontend/src/artifact/api.ts` (`learnTools`, routing by the tools the connector lists, a fallback to
the pass-through when a tool is refused, the store probed by its route), `main.tsx`, `tools.ts` regenerated,
`frontend/artifact.capabilities.json` naming the nineteen. `qa/artifact/walk.js` reads the backend's own list
and refuses the page any other tool, and takes `ESTIMATOR_LIST=hidden`.

Verified: `make db-gate` PHASE 0 GATE passed on a fresh database; `test_mcp_tool_list.py` 6 passed; the
connector's, the pipeline's and the golden tests 477 passed; grounding 34 ok; the artifact walk twice (the list
told, the list withheld), 29 screens and 0 page errors each. Earlier tests that read the definitions of tools now
off the list ask for the whole catalogue. Not verified: Claude itself.

**Order of rollout: the page first, then the backend** (PLAN.md §65.6).

## The artifact's redesigned screens (2026-12-09)

At the owner's instruction, from team feedback that the artifact was overwhelming. Front end only, artifact build
only: no DDL, engine, rule, route or connector change. Published to the organisation's artifact as version
1796806079-5479 (built on `main` a65fe36 with the nineteen tools declared).

New, artifact-only, in `frontend/src/artifact/redesign/`: `Home.tsx` (My estimates; New estimate asks the name
first, then `POST /api/estimates`; Import SDW), `Studio.tsx` (one workspace: the catalogue beside the estimate
lines; an item added with + Add sits among the lines until its complexity tier is chosen, nothing is written
before; saved estimates write each change as made through the existing line routes, one at a time, ids minted on
the page as idempotency keys; removals can be undone; the adjusting factors last used for an estimate fill the
dialog on a recalculation or new revision), `Catalogue.tsx` (Platform, Capability, Offering and Delivery services,
one level at a time, as cards; search and filters; the existing scope-item routes), `Library.tsx` (the Scope
catalogue page, read-only), `FullEstimate.tsx` (the full estimate in tabs; the timeline and staffing plan are the
application's own components; how it was produced as five steps from `full_estimate.description`), `shared.tsx`,
`redesign.css`, `workspace.css` (the page always draws in light colours; no content starts transparent).

Shared code, behaviour unchanged for the web build: `App.tsx` takes optional screen overrides and a catalogue
label (the web build passes none); `screens/Workspace.tsx` exports `CartLine`, `SettingsModal` and
`CustomLineForm`, and the custom form takes an optional `chooseLevel` (off in the web build); `screens/Results.tsx`
exports its existing components and formatters. Artifact page: `main.tsx` routes the new screens; `ClaudeDock.tsx`
drops the "Ask Claude" link and lets Ask here carry the whole conversation (about 500,000 characters, 400 turns,
documents up to 150,000 characters read whole); `grounding.ts`, `chats.ts` the matching limits; `api.ts` labels the
page's writes `client: "artifact"`; `refine/RefineLayer.tsx` and `artifact.css` give the refinement's scope lines
the full width.

Verified in the browser against the live database: a 56-hour scope built from scratch calculated to $134,000 over
12 weeks, 590 staffed hours, 62.7 % margin, the engine's reference result; rapid quantity changes, tier changes,
overrides with reasons, custom lines, undo and a removal sent before Calculate each matched the database; the home
screen, a workspace and the Admin Console load on the published page, in light and dark system themes.
`tsc --noEmit` clean. Not run: `make db-gate` and the backend suites (no backend file changed); `qa/artifact/walk.js`
(its selectors follow the web screens the artifact no longer draws for Home, the workspace and the results).

## The pass-through held in place for the page (2026-12-09, PLAN.md §65.8)

`backend/app/mcp/tools.py` (`listed_names`: the whole catalogue when the pass-through is off);
`frontend/src/artifact/api.ts` (`client: "artifact"` on every change, with a fallback for a backend that does not
know it; the approval message); `backend/tests/test_mcp_tool_list.py` (two tests: the catalogue without the
pass-through; the connector's list, the page's declaration and the generated `tools.ts` in step);
`qa/artifact/walk.js` (reports the audit rows of the page's changes). Verified on a fresh `make db-gate`
database: the connector's, pipeline's and golden tests 479 passed; the artifact walk, 29 screens, 0 page errors,
16 of 16 changes audited as `client: artifact`.

## The redesigned screens offered in the web application; the whole gate after pull request 42 (2026-12-09, PLAN.md §66)

At the owner's instruction ("include the UI update to the web application too"). Front end and tests only: no DDL,
engine, rule, route or connector change.

`frontend/src/main.tsx`: the web build draws the redesigned screens (`frontend/src/artifact/redesign/`) for a person
who chooses "Try the new screens" in the account menu, kept in `localStorage["estimator.screens"]`; the default is
the build setting `VITE_ESTIMATOR_SCREENS`, `classic` unless set. `frontend/src/App.tsx`: `ScreenOverrides.menu`, one
entry a build may add to the account menu. `e2e/tests/z_redesign.spec.ts`: ZR-01 to ZR-05. `qa/artifact/walk.js`:
the estimating flow follows the redesigned screens (name first, an item waits for its tier, the price by its hook).
`frontend/src/artifact/api.ts`: the merge of pull request 42 with the `client` marker keeps the fallback for a backend
that does not know it. `RUNBOOK.md`, `PLAN.md` §66.

The classic screens stay the default: with the new screens drawn for everyone the acceptance suite stopped at the
first step of each file (5 failed, 75 not run), because it follows hooks and approved behaviours the new screens do
not carry (PLAN.md §66.2). No test was changed to pass.

Verified on a fresh database: `make db-gate` passed; the backend suite, 2609 passed; the browser suite, 90 passed
(the 85 before and ZR-01 to ZR-05); `tsc --noEmit` clean; the web and artifact builds; the grounding checks; the
artifact walk through `/mcp` with the nineteen tools listed: 29 screens, 0 error notices, 0 page errors, the flow to
a calculated estimate and its export, free refinement saved with the governed figures unchanged, 16 of 16 changes
audited as `client: artifact`, the worksheet upload staged. Not verified here: the published artifact and the
deployed backend, which this session cannot reach.

## The redesigned screens are the web application; no Analytics tab (2026-12-09, PLAN.md §67)

The owner's decision after §66 was deployed: the web application is to look and work like the artifact after
sign-in, and the Analytics tab is to go. Front end and tests only.

`frontend/src/main.tsx`: the redesigned screens are the default; the classic ones only by the person's choice or
`VITE_ESTIMATOR_SCREENS=classic`; the menu entry reads "Use the classic screens" / "Use the new screens".
`frontend/src/App.tsx`: the Analytics link removed from the navigation bar and the account menu (web and artifact,
one bar); the route `/analytics` stays. `e2e/playwright.config.ts`: the classic choice made for every test, so the
classic screens' criteria run where they were written; none edited. `e2e/tests/z_redesign.spec.ts`: starts with no
choice; ZR-01 asserts the redesigned screens after sign-in, no Analytics tab, the switch both ways. `RUNBOOK.md`.

Verified on a fresh `make db-fresh migrate bootstrap seed` database: the browser suite, 90 passed; `tsc --noEmit`
clean; the web and artifact builds. No backend file changed, so the backend suite of the entry above stands
(2609 passed). The approved criteria are now proven on screens that are not the default (PLAN.md §67.2).

## Analytics removed; the front door in the artifact's design; the earlier screens withdrawn from use (2026-12-09, PLAN.md §68)

The owner's decisions. Front end, tests and documents only: no DDL, engine, rule, rate card, API or connector change.

Deleted: `frontend/src/screens/Analytics.tsx`, `frontend/src/components/viz.tsx`, the `/analytics` route,
`e2e/tests/analytics.spec.ts` (AC-056 to AC-062) and step 9 of `e2e/tests/qa_lt01.spec.ts`. The `analytics` schema,
jobs and `/api/analytics/*` stay (PLAN.md §68.1). `frontend/src/styles.css`, `frontend/public/welcome.html`,
`App.tsx` (`Landing`): the front door in the artifact's design, markup and hooks unchanged; the welcome page's
version 1 wording replaced. `frontend/src/main.tsx`, `App.tsx`: the account menu's switch removed; the redesigned
screens for everyone; the earlier ones reached only by the acceptance suite's key until their criteria are moved or
withdrawn (PLAN.md §68.3). `artifact/ClaudeDock.tsx`, `qa/artifact/walk.js`: no `/analytics` screen named or walked.
`e2e/tests/z_redesign.spec.ts`: ZR-01 asserts no Analytics tab or page and no way to the earlier screens.

Measured before deciding: with the redesigned screens drawn for the acceptance suite, each test run to its end,
56 of 78 failed (PLAN.md §68.3 sorts them into four kinds). None was edited.

Verified on a fresh `make db-fresh migrate bootstrap seed` database: the browser suite, 83 passed (the 90 before,
less the seven Analytics tests); `tsc --noEmit` clean; the web and artifact builds; the artifact walk through
`/mcp`: 28 screens, 0 error notices, 0 page errors, the flow to a calculated estimate and its export, 16 of 16
changes audited as `client: artifact`, the worksheet upload staged. No backend file changed since the 2609 passed
above.

## The sign-in page as it was; the connector says definitively when a tool is called (2026-12-09, PLAN.md §68.2, §69)

At the owner's correction and instruction.

**Sign-in page.** `frontend/public/welcome.html` restored from `main`; the restyling removed from
`frontend/src/styles.css`; the `Landing` of `App.tsx` as on `main` but for the "Live analytics" entry.

**Connector.** `backend/app/mcp/server.py`: `INSTRUCTIONS` rewritten, 1,750 characters, `INSTRUCTIONS_LIMIT` 2,000;
CALL A TOOL ONLY IF, NEVER CALL A TOOL, WHEN YOU DO, in that order. `backend/app/mcp/tools.py`: `GATE_READ`,
`GATE_WRITE`, `listed_description` (the condition opens each listed description; stored descriptions unchanged);
`search_scope_items` says what `q` reads, that only APPROVED linkage feeds two of its filters and that an unlisted
item does not exist; `get_revision` and `calculate_revision` corrected to cost for Administrators and Margin
Viewers, the margin for every estimator. `backend/tests/test_mcp_tool_list.py`: the instructions' length, order
and phrases; every listed tool's condition. `docs/MCP_CONNECTOR.md`. No tool name, parameter, response field,
route, role, engine, rule or schema change.

Verified on a fresh `make db-gate` database: the gate passed; the backend suite, 2610 passed; the browser suite,
83 passed; `tsc --noEmit` clean; the web and artifact builds. Not verified: how Claude behaves with the new text in a
real conversation (PLAN.md §69.3).

## The connector automatic for Estimator work, silent otherwise; decided in the instructions alone (2026-12-09, PLAN.md §70)

The owner's correction of §69. `backend/app/mcp/server.py`: `INSTRUCTIONS` rewritten (1,802 characters): what
Estimator work is; use the tools at once, the request is the go-ahead; for anything else call nothing and do not
mention the Estimator. `tools/list` gives the stored descriptions again. `backend/app/mcp/tools.py`: `GATE_READ`,
`GATE_WRITE`, `listed_description` removed. `backend/tests/test_mcp_tool_list.py`: the two tests of §69 replaced by
the instructions' order and phrases, the absence of the manual wordings, and descriptions equal to the catalogue's.
`docs/MCP_CONNECTOR.md`: when a tool is called, and how a person sets Always allow. No tool name, parameter, response
field, route, role, engine, rule or schema change; no front-end change.

Verified on a fresh `make db-gate` database: the gate passed; the backend suite, 2610 passed. Not verified: Claude's
behaviour with this text in a real conversation (PLAN.md §70.3).

## The service is given longer, and more CPU, to start (2026-12-09)

The release of `v2.1.2-160b971` built, ran the database gate and updated the five jobs, then failed at the service:
revision `estimator-00060-fqv` did not answer `/api/startup` within the probe's minute and was refused; the previous
revision (`v2.1.2-e683444`) kept serving. The revision's log shows the Cloud SQL proxy ready at 16:00:45 and no line
from uvicorn before the probe gave up: the interpreter was still importing the application. The same commit, installed
as the image installs it with the dependency versions that build resolved, imports in 2 seconds and answers the probe
here, in local and development settings; the release's only code change is the connector's instruction text. So the
cause is taken to be a slow cold start on the service's one CPU, not the code. That is an inference from the log, not
something observed directly.

`infra/modules/estimator/main.tf`: `startup_cpu_boost = true` on the service; the startup probe's
`failure_threshold` 12 to 24 (one minute to two). Nothing else. Not run here: `terraform validate` (no Terraform in
this environment); the release script applies it.

Left for the owner: the image installs its dependencies unpinned, so every build can differ from the one CI tested
(the `opentelemetry-api` break of 2026-12-04 came the same way). A lock file would make the image the tested one.

## The listed tools described plainly (2026-12-09, PLAN.md §71)

The owner's instruction. `backend/app/mcp/tools.py`: the seventeen listed tools' descriptions rewritten to one to
three short sentences each (27 to 198 characters; `calculate_revision` was some 960). `backend/app/mcp/passthrough.py`:
`api_read` and `api_request` likewise. `backend/tests/test_mcp_tool_list.py`: each listed description at most 200
characters and three sentences, with no directive wording; `test_pipeline_gaps.py`, `test_pipeline_defects.py`: two
assertions moved to where those facts now are (the four settings on `calculate_revision`; `summary` on the `detail`
parameter). No tool name, parameter, response field, route, role, engine, rule or schema change.

Verified on a fresh `make db-gate` database: the gate passed; the backend suite, 2610 passed.

## The review of 10 December on the page: Refine reordered, the timeline adjusted in its bar, a PS Quote preview (2026-12-12)

At the owner's instruction after the review with Sam. Front end only: no DDL, engine, rule, route or connector
change. Published to the organisation's artifact as version 1797023008-4a3c.

`frontend/src/artifact/refine/RefineLayer.tsx`: the scope lines are the last section; the Rates and the Rules
sections are no longer drawn (hide only, the owner's ruling: `refine_rules` and `refine_change` in the Claude panel
and `qa/artifact/walk.js` still read and change a refinement's rates and rules, and a refinement that has changed
them calculates with them and no longer says so on the page).

`frontend/src/artifact/redesign/TimelineAdjust.tsx` (new): the timeline bar above the staffing plan, each phase a
button with an "Adjust" strip, Build naming its sprints; a clicked phase opens weeks − / + (Build: sprints too), an
optional reason and Done under the bar. A change is sent as the connector tools `set_timeline_adjustment` and
`clear_timeline_adjustments` and the revision is read again; nothing is worked out on the page. The connector lists
neither tool yet, so the control says "Timeline adjustments arrive with the next Estimator update" and sends
nothing: the sending path is not exercised. `timelineOf` reads total weeks, build weeks and the sprint count from
the phases and sprints the revision returned; `FullEstimate.tsx`, `Studio.tsx` and `screens/Results.tsx`
(`lastWeekOf`: the timeline axis and the staffing plan's week columns) read through it.

`frontend/src/artifact/redesign/PSQuote.tsx` (new): the button "PS Quote" (`PS_QUOTE_LABEL`) leads the full
estimate's bar, enabled for the latest revision when calculated, not stale and with no blocking gate failing
(`psQuoteState`), the reason as its tooltip otherwise; it opens the read-only "PS Quote submission" view (banner
"Submission to Salesforce is not live yet.", totals, timeline, staffing rows; cost for margin viewers), which makes
no call of any kind.

`frontend/src/artifact/api.ts` and `frontend/src/api.ts`: `connectorHas`, `connectorCall` (the web build answers
that no tool is listed). `workspace.css`: the styles; under 1200 px the staffing plan's pinned total and money
columns scroll with the table instead of covering the weeks.

`docs/handoff/REVIEW_10_DEC_HANDOFF_PROMPT.md`: the brief for the whole change (page, PS Quote, back end and connector tools),
with the arguments and the fields this page sends and reads.

Verified in the browser against the live database on one estimate: scope hours, staffed hours, weeks and revenue
as the database lists them, before and after; Refine's order; the bar and a clicked phase at a narrow and a wide
window; the PS Quote view; home, workspace, catalogue and Admin Console load. `psQuoteState` and `timelineOf` by a
scripted check (stale, a blocking gate, not calculated, not the latest revision; labels following returned phases).
`tsc --noEmit` clean; the web build builds. Not run: `make db-gate`, the backend suites, `qa/artifact/walk.js`.

## The timeline adjusted by hand, in the back end and the connector (2026-12-12, PLAN.md §72)

At the owner's instruction (the review of 10 December, Part C). Proposed in `PLAN.md` §72, approved by the owner
(§72.12 records the approval word for word and what was built differently); the deviation from document 11 and from
CLAUDE.md's earlier wording is `docs/qa/DEVIATIONS.md` D-2.2.3. Not deployed, and `VERSION` is not changed: the
release is the owner's.

`db/migrations/0030_timeline_adjustment.sql` (new; `schema.sql` and earlier migrations untouched):
`estimate.timeline_adjustment`, one row per revision and phase holding the whole difference from the calculated
timeline (`delta_weeks`; `delta_sprints` on Build only), an optional reason, who and when; the frozen-revision
trigger refuses a write to a superseded revision.

`backend/app/engine/timeline.py` (`adjust`, `sprints_in`), `core.py` (`run(..., timeline=None)`), `facts.py`
(`amend`): the engine takes the adjustment as an optional fifth input, lengthens or shortens only the adjusted
phase, and builds the staffing rows on the adjusted phases by the unchanged rules. With no adjustment nothing runs
differently: the golden vectors reproduce exactly. No rule constant was added.

`backend/app/modules/timeline_adjustments.py` (new), `calculation.py`, `snapshot.py`, `estimates.py`,
`full_estimate.py`, `describe.py`, `exports.py`: `GET`, `PUT` and `DELETE /api/revisions/{id}/timeline-adjustments`
(the revision is recalculated in the same request and the answer is the revision as `get_revision` gives it); the
refusals `UNKNOWN_PHASE`, `SPRINTS_ON_BUILD_ONLY`, `NO_BUILD_TO_ADJUST`, `BUILD_BELOW_ONE_SPRINT`,
`PHASE_BELOW_ZERO`, `TIMELINE_EMPTY` (422) and `NOT_CALCULATED` (409); the adjustments are in the input hash only
when there are any, are copied to a new revision, and one the calculated timeline can no longer take is dropped and
listed at calculation. The revision carries `timeline_adjustments`, each phase its `calculated_weeks`, the checks a
`TIMELINE_ADJUSTED` line, "How it was produced" an entry with the reason, the Excel summary a row. Staffing
adjustments made by hand stay on their row and week; one whose row or week is gone is dropped and listed, as before.

`backend/app/mcp/tools.py`, `compact.py`: `set_timeline_adjustment` and `clear_timeline_adjustments` (both listed),
`list_timeline_adjustments` (not listed). `docs/openapi.json`, `docs/ERROR_CODES.md` and
`frontend/src/artifact/tools.ts` regenerated by their generators; `docs/MCP_CONNECTOR.md`;
`frontend/artifact.capabilities.json` names the two tools.

`frontend/src/artifact/redesign/TimelineAdjust.tsx`: the bracket beside an adjusted phase reads the returned
`calculated_weeks`. No other page change; Part A's items were checked against the brief and hold.

`qa/artifact/walk.js`: the timeline (one more sprint with a reason, the bar and the totals against `get_revision`,
the reason in "How it was produced", Reset, a change with no reason, the stepper at its limit), the PS Quote view
and its button (fresh, stale, a gate failing), Refine's section order; `ESTIMATOR_SCHEME=dark`. The step that set a
rate through Refine's Rates section, which the page no longer draws, now sets it through `refine_change`.

`docs/handoff/REVIEW_10_DEC_HANDOFF_PROMPT.md` removed: the brief it held is built and recorded here and in §72.

Checks: `make db-gate` PASSED on a fresh database with migration 0030; the backend suite 2705 passed (the golden
vectors, `test_engine_timeline_adjustment.py` and `test_timeline_adjustment_routes.py` among them);
`make openapi-check` matches; `npx tsc --noEmit -p .` clean; `npm run build:artifact` with one `NO_CONNECTOR` in
`dist-artifact/index.html`; `npm run build` builds; `qa/artifact/walk.js` against a local back end at 1440 px and at
800 px, light and dark: 28 screens with no error notice and every check above true. The `e2e/` suite runs in CI on the pull request.

`qa/offering_map/isolation_gate.py`: migration 0030's four objects named as its own, as 0026's were. The first CI
run on the pull request failed at `make offering-gates` (ISOLATION BROKEN) because they were not; that gate had not
been run locally before the push. Run since: it passes.

`e2e/tests/refinement.spec.ts` (REF-UI-04): 15 checks listed, `TIMELINE_ADJUSTED` among them. The second CI run
failed there on the count of 14; the acceptance suite had not been run locally. Run since: that file's 12 pass, and
the other 71 passed in that CI run.

Not published: the artifact named in the brief is not reachable from the session that did this work, and the back
end is not deployed. Until it is, the published page keeps saying that timeline adjustments arrive with the next
Estimator update.

Seen on a worked estimate and left as the rules give it: a longer Build can lower the price, because the shared
roles follow the weekly build load (PLAN §52.3) and a longer Build lowers it (§72.12).

## Appendix — Full validation.sql output (Phase 0)

```
Output format is aligned.
                                                       check                                                       | pass 
-------------------------------------------------------------------------------------------------------------------+------
 GSIM rows = 387                                                                                                   | t
 SI_ID unique & well-formed                                                                                        | t
 composite Platform+Group+Template unique (constraint)                                                             | t
 10 platforms / 6 roles / 72 groups / 149 factors                                                                  | t
 blanks preserved: 13 EF / 188 Assumptions / 109 Guidance / 239 Questions                                          | t
 hours monotonic, non-negative, 3 non-integer values kept                                                          | t
 no capability/offering/L-columns on gsim.scope_item                                                               | t
 key counters = supplied max per platform                                                                          | t
 catalogue: 851 L2 / 136 L1 keys / 135 L1 names / 143 L3 / 5358 L2-L3 / 12201 L4 / 24 alias rows                   | t
 every L4 row sits on a Tab-2 (L2,L3) pair (FK) and every L2 cites >=1 L3                                          | t
 offerings: 13 / 52 aliases / 854 L2 links / 393 L2 without offering                                               | t
 bridges are PROPOSED only: 61 platform->L3, group->L4 rows, item rows, 27 NO_CAPABILITY_LINK; 0 APPROVED anywhere | t
 derived views empty while nothing is approved                                                                     | t
 no filter function depends on L4 names or on Pillar                                                               | t
 estimate/govern/auth/audit schemas present; 8 app roles; rate card empty; rule versions v0+v1                     | t
 every offering alias resolves to exactly one canonical offering (TRD-TST-003)                                     | t
 no derived view joins on display names (TRD-TST-002)                                                              | t
 sales play reserved and empty                                                                                     | t
(18 rows)

psql:handoff/database/validation.sql:48: NOTICE:  PASS(1) L4 L4-fe594fea622f8c865eae-1 sits on L3-SF-FSC which is not bridged to platform Data Cloud 
psql:handoff/database/validation.sql:48: NOTICE:  PASS(2) L4 L4-a838defdd6c10d2a9cd4-1 is not part of the Group bridge for Data Cloud/Identity Resolution — an item cannot be linked wider than its Group
psql:handoff/database/validation.sql:48: NOTICE:  PASS(3) Cannot approve group bridge Data Cloud/Identity Resolution via L3-SF-DATA-CLOUD: platform bridge is PROPOSED
psql:handoff/database/validation.sql:48: NOTICE:  PASS(4) new row for relation "estimate_line" violates check constraint "line_override_needs_reason"
DO
BEGIN
UPDATE 61
UPDATE 191
UPDATE 27
                                   metric                                   |               value               
----------------------------------------------------------------------------+-----------------------------------
 groups bridged                                                             | 69
 items with capability (inherited from Group)                               | 375
 items with GROUP_INHERITED basis / ITEM_SUBSET basis                       | 375 / 0
 items with >=1 offering                                                    | 342
 offering rows (many-to-many, item x offering)                              | 1188
 items without capability and unclassified (need NO_CAPABILITY_LINK review) | 0
 groups still without a bridge                                              | 3
 platforms without L3 (expected: Change Management, Data Migration)         | Data Migration, Change Management
(8 rows)

                              check                               | pass 
------------------------------------------------------------------+------
 every item L3 justification is bridged to its own platform       | t
 all items in a Group share the same L2 set when none is narrowed | t
 offering filter == item trace for every item                     | t
 capability filter (all L1) == every item with capability         | t
 platform filter (all) == 387 distinct                            | t
 no duplicate si_id from fan-out (L1 P4C1.4)                      | t
(6 rows)

UPDATE 1
   si_id   |      basis      | l4_rows 
-----------+-----------------+---------
 SI-DC-037 | ITEM_SUBSET     |       1
 SI-DC-038 | GROUP_INHERITED |       1
(2 rows)

INSERT 0 1
INSERT 0 1
 new_si_id 
-----------
 SI-DC-058
(1 row)

   si_id   | l1_keys  | sub_cap_ids |       l3_ids       |                                                   offering_ids                                                   
-----------+----------+-------------+--------------------+------------------------------------------------------------------------------------------------------------------
 SI-DC-058 | {P4C1.4} | {P4C1.4.2}  | {L3-SF-DATA-CLOUD} | {OFF-AGENTIC-WORKFORCE,OFF-DAO,OFF-DATA-MOD,OFF-FRAUD-COMP,OFF-FSC-PLATFORM,OFF-PERSONALIZED-ENGAGEMENT,OFF-PMI}
(1 row)

                                   check                                   | pass 
---------------------------------------------------------------------------+------
 published item inherited capability and offerings with zero mapping steps | t
 new SI_ID = next Data Cloud sequence (SI-DC-058)                          | t
 audit event written                                                       | t
(3 rows)

ROLLBACK
                       check                       | pass 
---------------------------------------------------+------
 state after rollback: nothing approved, 387 items | t
(1 row)

                              check                               | pass 
------------------------------------------------------------------+------
 insight schema: 9 tables, training view present, empty at seed   | t
 training view pseudonymises the owner (no raw user id column)    | t
 insight schema never references gsim for writing (only FK reads) | t
(3 rows)

BEGIN
INSERT 0 1
INSERT 0 1
INSERT 0 1
INSERT 0 1
                              check                              | pass 
-----------------------------------------------------------------+------
 training row: resolved hours = level_2 x 3, owner pseudonymised | t
(1 row)

ROLLBACK
```
