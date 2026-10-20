# M-1: the v2 migration, authored in the repository, against the handoff's reference SQL

`M-1_0025_full_estimate.sql` is the proposed `db/migrations/0025_full_estimate.sql`. It was written
from document 10 against the live schema of a fresh `make db-gate` database (v1.37.0, migrations
0001–0024) and then diffed against `handoff_v2/reference/sql/0025_full_estimate.reference.sql`.
Every difference is listed here. The reference file is never applied.

## Dry run (2026-10-20, scratch copy of the seeded v1 database, dropped afterwards)

| Step | Result |
|---|---|
| apply M-1 | no error |
| apply M-1 again | no error, every statement skipped by its guard (SCH-003) |
| proposed `roles.sql` (R-1) | no error |
| proposed `verify_grants.sql` (R-2) | 28 probes PASS, including G-V1 and G-V2 |
| `v2_schema_tests.draft.sql` + `check_validation.py --v2` (V-C1) | 8 checks true, `V2PASS(1..13)` |
| proposed `validation.sql` (V-A1, V-D1) | parses and runs; the v2 rows answer false only because the seed of Phase 1 is not applied yet (expected) |

The repository database `estimator` was not touched; the dry run used `CREATE DATABASE estimator_scratch TEMPLATE estimator`.

## Differences from the reference SQL (and why)

| # | Reference | M-1 | Why |
|---|---|---|---|
| 1 | Constraints guarded with `DO $$ BEGIN ALTER TABLE … ADD CONSTRAINT …; EXCEPTION WHEN duplicate_object THEN NULL; END $$` | `IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = '…')` | The repository's own idempotency pattern (migration 0012). No migration in the repository uses the exception form |
| 2 | `role_allocation.row_key` added `NOT NULL` in one statement, PK dropped and re-added unconditionally | column added nullable, then a guarded block sets NOT NULL and swaps the key only when the key is not already `(run_id, row_key, week_no)` | the reference's second application would fail on `ADD CONSTRAINT role_allocation_pkey` (duplicate); the dry run above applies M-1 twice cleanly |
| 3 | `calculation_result_full_or_hours_only` checks `total_weeks, allocated_hours, revenue, cost ≥ 0` | also `sprints, builders, build_weeks, build_hours, contingency, revenue_with_contingency, contingency_pct ≥ 0` | document 10 §4.4: "every amount ≥ 0" |
| 4 | `phase_allocation_weeks_check`: `weeks = 0 OR (start_week >= 1 AND end_week = start_week + weeks − 1)` | at 0 weeks `start_week` and `end_week` must be NULL | document 10 §4.8 says they are NULL at 0 weeks; the reference let a 0-week phase carry any start |
| 5 | immutability trigger on `line_allocation`, `staffing_row`, `role_allocation` | also on `phase_allocation` and `calculation_result` | document 10 §1.6 "run outputs are immutable"; version 1 never UPDATEs either table (checked: no `UPDATE estimate.calculation_result/phase_allocation` in `backend/app`), and `delete_estimate` DELETEs, which stays allowed. A documented superset (document 13 §5) |
| 6 | unnamed CHECKs on `line_allocation` | named `line_allocation_gsim_needs_si`, `line_allocation_category_shape` | every constraint the migration adds maps to an error code or is named for the review (Gate 5 rule) |
| 7 | `v_staffing_fact` has no `complexity` | adds `b.complexity` | TRD-V2-INT-001 filters every view by complexity; the staffing view needs it |
| 8 | sync role gets USAGE/SELECT on `analytics` only | also `SELECT` on `estimate.staffing_row`, `estimate.line_allocation` | `roles.sql` already gives `estimator_sync` SELECT on all of `estimate`; the migration's conditional grant now says the same, so a fresh cluster and a re-run agree |
| 9 | header comments | repository style: WHY / WHAT IS NOT TOUCHED / idempotency paragraph, register IDs S59–S67 | consistency with 0022–0024 |
| 10 | — | `COMMENT ON COLUMN … publish_summary` | documents the write-before-publish rule the trigger relies on |

Everything else is the same text: S59 columns, checks, partial unique indexes and trigger; S60
indexes, checks and two triggers; S61; S62 columns and the two shape checks; S63 table; S65 table,
guard trigger (raising `line_allocation_line_of_run` and delegating to 0022's
`assert_revision_editable`); S66 columns; S67 views (`v_estimate_basis`, `v_line_fact`,
`v_staffing_fact`) and the grant block shape.

## Differences from the reference schema proofs

`v2_schema_tests.draft.sql` is the proposed `db/tests/v2_schema_tests.sql`:

| # | Reference | Draft | Why |
|---|---|---|---|
| 1 | inserts rule set `v2.0.0` and card `PSA-2026-10` | inserts `v2.99.0-test` and `PSA-TEST`, deactivating the seeded active rows inside the rolled-back transaction | the gate runs the proofs AFTER the seed (`make db-gate` → `make v2-schema-tests`), where `v2.0.0` and `PSA-2026-10-16` already exist and are active; the reference was proven before the seed existed (document 10 §10) |
| 2 | 8 phase rows not inserted | inserts the 8 phase rows (with Build at 0 weeks, NULL range) | exercises `phase_allocation_weeks_check` and the cascade on phases |
| 3 | — | a v1 hours-only result row beside the v2 one; the basis view must pick the full run | pins the "hours-only or complete" shape positively and TRD-V2-API-001 |
| 4 | insight check: 9 tables, no routines | also compares the `estimate_event` event-type CHECK with itself (placeholder for the 14-value pin; the Phase 0 build replaces it with the literal list from 0001 + 0018) | document 10 §1.5 |
| 5 | rejection 10 inserts a result for the existing run (unique violation) | inserts for a random run id (FK or CHECK violation) | the reference caught `unique_violation` first, which is not the rule under test |
| 6 | rejection 12 catches `check_violation` | catches `check_violation OR unique_violation` | the frozen guard fires first; the OR keeps the probe honest if the key fires first on a re-ordered insert |

Both files are drafts until PLAN.md §49 is approved; the Makefile target `v2-schema-tests`
(`psql -f db/tests/v2_schema_tests.sql | tee build/v2_schema_tests_output.txt && python3 db/check_validation.py --v2 …`)
is added in Phase 0 together with them.
