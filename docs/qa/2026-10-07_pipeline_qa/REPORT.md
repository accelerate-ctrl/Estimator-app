# Pipeline QA — accuracy, consistency, persistence and integrity (2026-10-07, v1.32.0)

The product owner asked for a QA and review of the whole codebase: an accuracy
evaluation of the entire pipeline, so that the application database is accurate,
consistent, coherent and persistent; an evaluation of the backend as the
foundation of a persistent, accurate estimation tool; inaccuracies and
inconsistencies flagged and then refined; integrity high.

## How it was done

- **Five read-only reviews**, one per layer, each returning findings with the
  file and line and a one-line fix: the GSIM source-to-database path; the
  capability catalogue (sync, bridges, derived views); the offering layer
  (decisions, links, resolver, loader, alignment); estimates (persistence,
  hours, exports, visibility); operations (roles, migrations, jobs, audit,
  backups, CI).
- **Mechanical checks** against a fresh database: every table the API writes
  and every function it calls compared with the application role's grants
  (`backend/tests/test_privileges.py`, now part of the suite); the backend
  suite run with the application connecting as a login member of
  `estimator_app` rather than the superuser (the shape of the §39 scout
  defect) — every denial traced to a test fixture, none to an application
  write path; Development's data-quality views read through the connector
  (every integrity view 0; 132 catalogue bridges to align, which v1.31.0's
  alignment addresses; two duplicate L4 triples in the catalogue release
  itself, reference data).
- **Every finding verified in the code before it was fixed.** What is fixed is
  below with the object that now enforces it; what is flagged and left is
  listed with the reason. Figures that moved are recorded.

## Fixed in v1.32.0

| # | Layer | Finding (severity) | Fix | Enforced by |
|---|---|---|---|---|
| E1 | estimates | "A superseded revision is never edited" was application-only: no trigger refused a write to a frozen revision's lines, attribution or resolution (HIGH) | Triggers on `estimate.estimate_line`, both attribution tables, `offering.estimate_line_resolution` and `estimate.estimate_revision` refuse any write when the revision is not DRAFT or CALCULATED; the whole-estimate delete sets a transaction-local flag | 0022 `trg_frozen_revision*`; `test_pipeline_qa.py::test_e1` |
| E2 | estimates | A write could race `create_revision`: the status check ran unlocked, the copy ran, then the old revision was marked SUPERSEDED, and a write that had passed the check landed in history (HIGH) | `_revision_for(write=True)` locks the revision row; `create_revision` locks the previous revision before copying | `estimates.py`; E1's trigger as backstop; `test_e2` |
| E3 | estimates | The workbook's line column and the hours-by-offering table used the figure the LAST calculate wrote, while the Summary came from the hash-matched run: edit → calculate → edit back without recalculating made them disagree (MEDIUM) | Both read `estimate.line_resolved_hours(l)`, the line as it stands, which is the matched run's figure by construction | `exports.py`, `estimates._hours_by_offering`; `test_e3` |
| E4 | estimates | Lines created by the SDW worksheet import were never resolved to an offering: they sat under "Not resolved" until the deal's offerings changed (MEDIUM) | `_commit_rows` resolves every line it creates | `imports.py`; `test_e4` |
| E5 | estimates / offering | Offering Mapping Review decisions (approve, reject, replace, relink) did not re-resolve lines in editable revisions; governance paths did. A draft kept a resolution the decision no longer supported until the next header change (MEDIUM) | Each review write re-resolves the item's lines in DRAFT / CALCULATED revisions; frozen revisions keep theirs | `offering_review.py`; `test_offering_review.py::test_a_frozen_revision_keeps…` |
| E6 | estimates | Every Administrator read every estimate's audit detail (names, clients, line text, override reasons) through `/audit`, against PLAN §28 (MEDIUM) | An Administrator who is not the workspace owner reads estimate events only where they are the actor | `audit_log.py`; `test_e6`, `test_governance_candidates.py` |
| E7 | estimates | Re-resolution refreshed the resolution but not the attribution, so a draft could name one offering in its resolution and another in "also builds for" (LOW) | Re-resolution refreshes library lines' attribution from the membership of record, editable revisions only | `resolver.resolve_editable_revisions_for_item` |
| E8 | estimates | Migration 0021 (unreleased) rewrote attribution on every non-SUPERSEDED revision, including SUBMITTED / APPROVED / REJECTED, and on custom lines (MEDIUM) | 0021 limited to DRAFT / CALCULATED revisions and library lines before it runs anywhere | 0021; `test_attribution_of_record.py` |
| G1 | GSIM | `''` or whitespace could reach `gsim.scope_item` and `gsim.estimating_factor` in place of NULL through the candidate form, the connector, promotion and custom lines; publication's `IS NOT NULL` let it through (HIGH) | Pydantic validators turn blank optional fields into NULL and refuse blank required ones at every door; `dq.v_blank_strings` watches the master and the queue | `candidates.py`, `estimates.py`; 0022 `dq.v_blank_strings`; `test_g1` |
| G2 | GSIM | Editing a published item refreshed every line with its `si_id`, CUSTOM lines included, so a builder's own text and hours were overwritten with the library's (HIGH) | The refresh and the frozen count are limited to `line_kind = 'GSIM'` | `scope_item_admin.py`; `test_g2` |
| G3 | GSIM | Case or whitespace variants of a Group created a second Group next to the master's, with no bridge (HIGH) | The form, the connector and promotion snap the Group to the master's casing where it exists; `dq.v_natural_key_variants` lists published items whose triple differs only by case or spacing | `candidates.py`; 0022 `dq.v_natural_key_variants` |
| G4 | GSIM | SI_ID and Platform were immutable by application code only (MEDIUM) | A trigger refuses a change to either | 0022 `gsim.trg_scope_item_immutable`; `test_g4` |
| C1 | catalogue | A new catalogue release never filled `offref.offering_l3_link`, so the platform-declared offering path vanished on the first release after the seed (HIGH) | Staging parses Tab 10 `L3_Platforms_Used` as the seed does and the sync inserts it | `catalogue_staging.py`, `sync_catalogue.py` |
| C2 | catalogue | An item whose approved narrowing could not be carried to a new release (its L4 vanished) had no approved narrowing there and silently inherited its whole Group — wider than reviewed, nobody asked (HIGH) | `mapping.v_scope_item_feature` gives an item with a STALE narrowing row and no approved narrowing at the current release NO Group feature until a person re-narrows or rejects; `dq.v_items_narrowing_pending` lists them; the card says STALE. A PROPOSED narrowing stays a suggestion; all-REJECTED inherits as before | 0022; `test_c2` |
| C3 | catalogue | An approved commercial INCLUDE ignored the item's lifecycle: a retired item still appeared under the offering (MEDIUM) | The INCLUDE branch of `mapping.v_scope_item_offering` joins PUBLISHED items | 0022; `test_c3` |
| C4 | catalogue / alignment | The aligner treated any exception as its own: an APPROVED EXCLUDE counted as aligned, a person's pending or rejected exception of either type was flipped to an approved INCLUDE, and its retirements were written REJECTED (MEDIUM) | Only this module's own rows (by rationale prefix) are re-approved; an EXCLUDE or a person's INCLUDE is reported as a conflict and never written; retirement is RETIRED | `offering_link/alignment.py`; `test_c4`, `test_catalogue_alignment.py` |
| C5 | catalogue | Narrowing that went stale showed NONE on the card (LOW) | The card reads `dq.v_items_narrowing_pending` | `scope_items.py` |
| C6 | catalogue | No view watched bridge rows left PROPOSED / IN_REVIEW / APPROVED at a release that is no longer current (MEDIUM) | `dq.v_linkage_at_stale_release` | 0022 |
| L1 | offering loader | The loader (run by the gate job on every deploy) put a KEEP ruling a person decided back to PENDING_RULING and overwrote their `sme_check`, because the decision fields read "same" (HIGH) | The ruling fields are written from the reference only for an untouched row; a reviewed row keeps the person's | `seed/load_offering_map.py` |
| L2 | offering loader | The loader re-added reference secondary links to items a person had moved to GAP / DELIVERY_SERVICE / ENABLING, then its own gate aborted the load on the violation (HIGH) | A secondary link is added only where its type fits the item's current decision | `load_offering_map.py` |
| L3 | offering loader | An R4 SWAP keeps the former primary as a secondary DELIVERS link; the loader's retire step rejected it as "dropped" because it compared against secondaries only (HIGH) | The retire step compares against every reference link, primaries included | `load_offering_map.py` |
| L4 | offering loader | A link a person REJECTED came back PROPOSED on every deploy (HIGH) | Only the loader's own "dropped by vX" rejections are restored | `load_offering_map.py` |
| L5 | offering loader | A declined (or pending) reference change was re-raised on every deploy (MEDIUM) | The same proposal from the same version is not raised twice | `load_offering_map.py` |
| O1 | offering | `v_not_estimable` counted DELIVERS links of any status, so a target with a PROPOSED or REJECTED link looked estimable (LOW) | The view counts APPROVED links only (before anything is approved, nothing is estimable: 49 capabilities + 21 data products) | 0022; `test_o1`, `test_offering_link_seed.py`, `test_offering_rail.py` |
| O2 | offering | Status parity between a decision and its primary link was kept by the trigger and watched by nothing (LOW) | A row kind in `offering.v_integrity_violations`, the gate every load and save checks | 0022; `test_o2` |
| O7 | offering | Publication of a candidate whose routed offering is outside the Platform's stack wrote a PRODUCTISED row the trigger refused, and the publication failed (MEDIUM) | The linker leaves such an item undecided (the worklist) instead of writing the row | `offering_link/autolink.py` |
| J1 | jobs | A scheduled nightly that met the console's or the scout's lock wrote a FAILED run and exited non-zero: a refusal recorded as a failure (MEDIUM) | `insight_stats.main` takes the lock before opening a register row and stands down cleanly | `insight_stats.py` |
| J2 | jobs | Answering a run could overwrite a success that landed between the read and the write (MEDIUM) | The UPDATE is guarded on status and `acknowledged_at`; 409 when nothing matched | `console.py`; `test_j2` |
| J3 | jobs | The nightly showed overdue every weekend on Development and Staging (weekday-only schedule, 48-hour threshold) and could not be answered (MEDIUM) | A weekday-only cron raises the threshold to 80 hours | `console.py` |
| J4 | release | The tag-triggered Cloud Build path left the four Cloud Run jobs on the previous image (MEDIUM) | The build updates the four jobs' image before deploying the service | `cloudbuild.yaml` |
| J5 | migrations | The ledger did not detect an applied file missing from disk or a new file sorting before an applied one; `--through` without a value crashed (LOW) | `migrate.py` aborts on both and prints usage | `db/migrate.py` |
| J6 | CI / roles | CI ran no offering gates, and every connection was the superuser, so a missing grant could not fail a test (MEDIUM) | `make offering-gates` in CI; `test_privileges.py` scans every API write and function call against `estimator_app`'s grants | `.github/workflows/ci.yml`; `test_privileges.py` |
| J7 | operations | Scope Item deletion failed with a bare database error where `govern.scope_item_edit` or `govern.scout_cluster.matched_si_id` named the item (MEDIUM) | Both are named blockers with the reason ("retire instead") | `scope_item_admin.py` |
| J8 | audit | Audit rows written by the jobs carried no `channel`, so the "job" filter found none of them (LOW) | Every job insert carries `channel: job` | `jobs/*.py` |
| J9 | operations | `_sync_connection` leaked a connection when SET ROLE was refused and had no connect timeout (LOW) | Closed on refusal; 10-second connect timeout | `sync.py` |

## Flagged, not changed here

| # | Layer | Finding | Why it is left, and where it goes |
|---|---|---|---|
| F1 | infrastructure | Development runs without point-in-time recovery and keeps 7 daily backups, with a comment saying the database is reseeded by the gate job. The gate does not reseed a used database, and Development holds real estimates and approvals: up to a day of work can be lost | A cost decision for the owner: `sql_point_in_time_recovery = true` in `infra/development/main.tf` turns it on (the module default). The comment is wrong either way |
| F2 | catalogue | Three Administrator paths change the rails at once, without review: `set_mapping` deletes approved narrowing before the replacement is approved; clearing or re-proposing a classification removes an approved one; `widen_group_bridge` inserts Group rows as APPROVED | A design question (PLAN §22.1 says rows land PROPOSED): supersede on approval, not on proposal. PLAN §41.4 |
| F3 | catalogue | `approve_seeded_bridges.sh` approves every PROPOSED row of any origin at any release, not only the seeded ones; its R2 check is dead and R3 reads backwards | Operator tooling run once per environment by hand; restricting to `origin = 'PROTOTYPE'` at the current release is the fix. PLAN §41.4 |
| F4 | catalogue | Group confirmations are carried to a new release unconditionally, even where the Group's rows were staled | Carry only when every row carried unchanged; otherwise drop and report. PLAN §41.4 |
| F5 | catalogue | Publishing a candidate into an existing Group that has no bridge rows at the current release fails (the Group is not "new", so no rows are proposed, and the narrowing trigger refuses) | `publish_candidate` should propose Group rows from the bindings in that case. PLAN §41.4 |
| F6 | offering | Pending AUTOLINK companion proposals are approved along with the decision by approve / bulk approve / replace, against "a person approves a companion" | Approve only REFERENCE / USER links, or companions whose target matches. PLAN §41.4 |
| F7 | offering | A promoted secondary link demoted later keeps the decision's status; a link a person rejected can come back as approved membership | Store the link's prior state at promotion and restore it at demotion (DDL on the offering package). PLAN §41.4 |
| F8 | offering | Retiring a gap cluster that has approved GAP decisions makes every later load fail its own gate | Make the gate a warning for rows with a pending reference change; refuse approval of a GAP decision on a retired cluster. PLAN §41.4 |
| F9 | offering | The loader never updates reference tables that already have rows (offerings, crosswalk, rules); a renamed catalogue offering id breaks the crosswalk and the alignment's FK | Upsert with a diff report; validate the crosswalk against the current release at sync. PLAN §41.4 |
| F10 | GSIM | The scout's candidate takes role and factor by vote and hours by median, not the medoid's own; a Group literally named "Custom" or a template "Unnamed item" can be proposed | By design (PLAN §31.3 D-A decisions) for the first; the placeholders should be refused at propose and publish. PLAN §41.4 |
| F11 | GSIM | `snap_source_row_hash` is computed two incompatible ways (JSON array by the loader, `concat_ws` by publication and edit) and never verified | One canonical algorithm that encodes NULLs, with a validation check. PLAN §41.4 |
| F12 | estimates | SDW import: role and platform are stored as typed; `base_hours = hours / qty` can lose cents; blanks default to "Consultant" and "Unnamed item" | Validate role and platform; store the worksheet total as the adjustment when base × qty differs. PLAN §41.4 |
| F13 | estimates | A CALCULATED revision stays CALCULATED after an edit (the list shows the status beside a staleness flag) | Put the revision back to DRAFT on any edit, or drop the status in favour of the hash. PLAN §41.4 |
| F14 | estimates | Deleting an estimate leaves its exported workbooks and uploads in storage | Collect the storage URIs and remove the files. PLAN §41.4 |
| F15 | offering | The 0019 verdict counts an approved inclusion as reach, so after the alignment `v_dq_catalogue_to_align` empties while `v_scope_item_alignment` still distinguishes MATRIX from EXCEPTION | By design (§38): the steward's worklist after the alignment is `v_dq_alignment_unsupported`. Documented |
| F16 | audit | Connector consent (granting Claude the right to act as a person) is logged, not audited | One audit row at consent. PLAN §41.4 |

## What was verified sound

The GSIM loader and its blank handling; the SI_ID counter; publication as one
transaction refusing exact duplicates; the migration ledger's hash check,
per-file transactions and advisory lock; the gate's order (migrate, roles,
grants, users); every HTTP write endpoint audited; the override-reason CHECK;
the 13-field snapshot and the input hash; export download signing and
ownership; estimate visibility (builder, and the owner through the console
only); the decision-to-primary-link trigger and the integrity gate on every
save; data-product constraints; the resolver's methods and buckets; the
catalogue sync's carry-forward of every release-scoped reviewed table except
the one fixed above; backups, versioned buckets and deletion protection in
production.

## Figures that moved

| Figure | Before | After | Why |
|---|---|---|---|
| `offering.v_not_estimable` on the seed (nothing approved) | 10 capabilities, 13 data products | 49 capabilities, 21 data products | O1: an APPROVED link is what makes a target estimable |
| the Overview's `offering_targets_not_estimable` before approval | 23 | 70 | same |
| backend tests | 964 | see BUILD_LOG | 18 new in `test_pipeline_qa.py` and `test_privileges.py` |

Development today (through the connector): every integrity view 0, no STALE
narrowing, 637 approved narrowing rows, so 0022's view change moves nothing
there.
