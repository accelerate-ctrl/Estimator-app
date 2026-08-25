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

### Full validation.sql output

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
