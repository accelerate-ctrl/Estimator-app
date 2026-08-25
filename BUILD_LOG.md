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
