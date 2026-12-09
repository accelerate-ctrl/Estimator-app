# RUNBOOK — Zennify Estimator (release 2.1.1; version 1 foundation)

## 1. Local start

Prerequisites: Docker (or a local PostgreSQL 16), Python 3.12, Node 22.

```sh
docker compose up -d db          # PostgreSQL 16 on localhost:5432 (postgres/pg)
python3.12 -m venv .venv && .venv/bin/pip install -e "backend[test]"
make db-gate                     # fresh DB -> migrate -> bootstrap -> seed -> validation.sql -> grants
cd frontend && npm ci && npm run build && cd ..
ESTIMATOR_ENV=local .venv/bin/uvicorn app.main:app --app-dir backend --port 8000
```

Open http://localhost:8000. On localhost the sign-in panel offers the
development identity stub (the same header contract as the Identity-Aware
Proxy; there is no mock sign-in in any deployed environment). Grant roles in
the database, e.g.:

```sql
INSERT INTO auth.app_user (user_id, email) VALUES ('you@zennify.com','you@zennify.com') ON CONFLICT DO NOTHING;
INSERT INTO auth.user_role (user_id, role_code, granted_by) VALUES ('you@zennify.com','ADMIN','bootstrap');
```

Tests: `cd backend && ../.venv/bin/python -m pytest tests` (contract suite,
rolled back). Acceptance suite: `make db-gate` first, then
`cd e2e && npm ci && npx playwright test` (mutates the local database; reset
with `make db-gate` afterwards).

`make db-gate` is the definition-of-done check: it stops on a checksum
mismatch, a missing source file, or any failed validation check.

## 2. Deployment (Development → Staging → Production)

1. Provision the environment once: `infra/README.md` (Terraform per project;
   the **first** deployment is staged — registry first, image, full apply,
   gate job, IAP audience, DNS — see "First deployment order" there).
2. Tag a commit. Cloud Build (`cloudbuild.yaml`) builds the image, pushes it
   to Artifact Registry, executes the in-VPC `estimator-db-gate` job —
   **migrate → roles → seed → validation.sql** against the environment's
   database (the deploy stops if the job fails; on an already-initialised
   database it verifies migrations and does not re-seed) — and deploys the
   Cloud Run service. Promotion to Staging/Production reuses the same image
   tag; only the target project changes.
3. Record the environment's validation.sql output (in the gate job's logs:
   `gcloud logging read 'resource.labels.job_name="estimator-db-gate"'`) in
   BUILD_LOG.md — that is the Phase 5 gate for that environment.

**Redeploying an environment that is already in use.** The gate job decides
what to do from the database, not from a count. It re-seeds only when
`gsim.source_snapshot` holds no APPLIED row — that is, only on a database the
master has never been loaded into — and it asserts the fresh-database
`validation.sql` pass list only while the database is still exactly what the
seed made it (nothing approved, and the GSIM still holding the row count the
snapshot recorded). A database where stewards have approved bridges, published
candidates or deleted Scope Items redeploys through both guards untouched, and
its job log says so in those words. If you ever see `duplicate key value
violates unique constraint` from the gate job, it is trying to re-seed a
populated database: stop, and check `SELECT * FROM gsim.source_snapshot`.

Rollback: redeploy the previous image tag (`gcloud run services
update-traffic` / `gcloud run deploy --image ...:<previous tag>`); the
database schema of record does not change within version 1, so images are
freely interchangeable across v1 tags.

**Development runs around the clock as of v1.17.5.** It was stopped outside a
07:00–20:00 Pacific weekday window until then; the people who use it work
outside those hours and at weekends, so the window was closed exactly when they
arrived. `sql_office_hours = { enabled = false }` in `infra/development/main.tf`
removes both Cloud Scheduler jobs and the identity that ran them.

To reinstate a window for an environment, set `enabled = true` with a `start`,
`stop` and `time_zone` that match the hours actually worked. While an instance
is stopped, the service reports `"database": "unreachable"` on `/api/healthz`,
the Health screen is red on `database`, and a deploy's gate job fails with `the
database system is not accepting connections` — but the service itself stays up
and serves the welcome page, because the startup probe does not open the
database (PLAN.md §19.3). Start an instance by hand with:

```sh
gcloud sql instances patch estimator-development --activation-policy ALWAYS --project PROJECT_ID
```

Terraform ignores the activation policy on purpose, so an apply never restarts
a stopped instance. Staging and Production run around the clock; the schedule
is `sql_office_hours.enabled` in `infra/development/main.tf`.

## 2a. Version 2: the rule set, the rate card, the backfill, the rollback (PLAN.md §49)

Version 2 is an upgrade of the same service on the same database: one additive migration
(`db/migrations/0025_full_estimate.sql`), a seed step that loads the rule set and the rate card
from the checksummed sources, and the version 1 objects untouched. The order the gate job runs on
every deployment (TRD-V2-OPS-001): **migrate → roles → seed (`load_backend.py`, then
`load_estimating_rules.py`) → validation.sql → grants → `v2-schema-tests`**, then the service
deploys. The seed is idempotent on the sources' SHA-256: a database that already holds `v2.0.0`
with the same checksum is left alone; a different checksum aborts the gate (a changed source is a
new release's sources, never a rewrite). Since release 2.1.1 the loader also publishes the rules of the
sources when the active rule set does not satisfy the parameter model (§2b).

**The backfill, once per environment, after the first version 2 deployment.** Every open revision
that had a version 1 (hours-only) run gets a full estimate through the same code a publication
uses, in one transaction, as the application role, with `triggered_by = RULE_PUBLISH` and one
`RECALCULATE_ON_PUBLISH` audit row per revision carrying `reason: BACKFILL`:

```sh
# in an environment: the on-demand Cloud Run job estimator-recalculate-open (Terraform), inside the VPC
gcloud run jobs execute estimator-recalculate-open --project PROJECT_ID --region us-central1 --wait \
    --args=python,-m,app.jobs.recalculate_open,--reason,BACKFILL,--dry-run      # report, roll back
gcloud run jobs execute estimator-recalculate-open --project PROJECT_ID --region us-central1 --wait   # write
gcloud logging read 'resource.labels.job_name="estimator-recalculate-open"' --project PROJECT_ID \
    --limit 50 --format='value(textPayload)'                                    # the output to paste

# locally, against a database you can reach directly
cd backend && DATABASE_URL=... python -m app.jobs.recalculate_open --reason BACKFILL --dry-run
```

**Why its own job, and not the gate job.** The command recalculates as `estimator_app`
(`SET ROLE estimator_app`), and on Cloud SQL only the API's database user may switch into that
role. The gate job's `postgres` user created the role in roles.sql, and on PostgreSQL 16 a role's
non-superuser creator holds ADMIN on it but not SET, so the gate job is refused with `permission
denied to set role "estimator_app"`; the scheduled jobs' user holds `estimator_sync`, which cannot
write schema estimate. `estimator-recalculate-open` therefore runs as the API's service account,
in the VPC, with the image of the release (Terraform and Cloud Build bring its image forward
with the others; Terraform creates it, so apply once with this release — `release.sh` does — before
a tagged Cloud Build release, whose update step expects it). It has no schedule. Running it needs `run.jobs.run` on the job, which the
person who releases already holds. Rehearsed on a populated version 1.37.0 database built the way
Cloud SQL holds it: `handoff_v2/qa/deploy_rehearsal/`.

It prints the count recalculated, the frozen and the cleared revisions it skipped, the seconds it
took, and the OPS check of document 13 §13 (`estimates_with_a_full_run` against
`estimates_expected`, `complete: true`). Paste the output into BUILD_LOG.md for the environment.
Frozen revisions (submitted, approved, superseded, rejected) keep the version they were calculated
on and are never recalculated (BR-V2-22). `--reason REPAIR --only-outdated` recalculates only the
open revisions not on the active versions, which a publication would do anyway; it exists for an
interrupted publication. The command is not a scheduled job and writes no `govern.job_run` row.

**The rules come from the code** (PLAN.md §53.9 answer 14): a deploy publishes the rules of the
checksummed sources when the active set does not satisfy the parameter model (§2b). **Rate card
changes** are made in the Admin Console › Estimating (a draft, the impact preview, a change note,
publish), whose screens are those of release 2.0.0. Publishing recalculates every open revision in the same
transaction; the Cloud Run request timeout is the service default (300 s), and the budget is 60 s
for 500 open revisions (NFR-002, measured by `make perf`). If an environment ever carries more
open revisions than that budget allows, publish from a quiet hour and read the publish summary.

**Rollback (NFR-005, TRD-V2-OPS-004).** Redeploy the previous image tag, as for any release. The
version 2 migration is additive: the version 1.37.0 code runs on a version 2 database and ignores
the version 2 columns, tables, views and the seeded rule set. A v1.37.0 calculation stamps its hours-only run
with the name of the active rule set (`v2.0.0`), leaves every version 2 column NULL, and reads
back as an hours-only run when version 2 is redeployed (its full estimate arrives with the next
calculation or the backfill). The drill is recorded in handoff_v2/QA_REPORT.md: the v1.37.0
backend test suite run against the version 2 database. What is lost on a rollback is only what version 2 added: the full-estimate
columns of runs made under v2 stay in the database and are shown again when v2 is redeployed.

## 2b. Release 2.1.1 (the refined estimating model of 2.1.0, the rules published by the deploy)

Release 2.1.1 is an upgrade of the same service on the same database: three additive migrations
(`0026_refined_estimate.sql`, `0027_line_to_confirm.sql`, `0028_line_chosen_role.sql`), no reseeding,
and **no step in the Admin Console**. The owner (PLAN.md §53.9 answer 14): "The rules were supposed
to be in the code not adjustable within the admin console." On every deploy the gate job's
`seed/load_estimating_rules.py` builds the rule set from the checksummed sources
(`handoff/sources/estimating/`: the Estimating Rule Model workbook and `shared_role_bands.json`) and,
when the active rule set does not satisfy the current parameter model, publishes the next version from
them itself, through the application's own publish: validated, in one transaction, the old version
never edited, every open revision that passes the gates recalculated, frozen revisions untouched. It
runs as the gate job's own database user, which owns the schema (the same user that already runs
`repair_line_resolutions`), so it needs no `SET ROLE` and no other job. Per environment, Development
first; Staging and Production on the owner's word. Rehearsed end to end on a database built and used by
release 2.0.0: `qa/release/` (`rehearse.sh`, output in `rehearsal_output.txt`).

**Before.** Take the usual backup (§4). Note the number of open estimates
(`SELECT count(*) FROM analytics.v_estimate_basis`).

| # | Step | Who | How to verify |
|---|---|---|---|
| 1 | Tag the release commit (`VERSION` is `2.1.1`). Cloud Build builds the image and runs the gate job: migrate, roles, seed (the rule loader publishes the rules), the repair of line resolutions, the sync check, the grounding. | Releaser | Gate job log (`gcloud logging read 'resource.labels.job_name="estimator-db-gate"'`): `applied 0026_refined_estimate.sql`, `applied 0027_line_to_confirm.sql`, `applied 0028_line_chosen_role.sql` (only the ones not yet applied); `rule set v2.0.0: already loaded`; **`rule set v2.1.0 published from the sources: N open revisions recalculated, M skipped by the gates (…)`**; and, on a database already in use, `this database has been used (approvals, or Scope Items published or deleted); the fresh-database gate does not apply` (the validation and schema-test lines appear only on a fresh database). |
| 2 | The service deploys. | Cloud Build | `GET /api/healthz` answers `"version": "2.1.1"`. Open an estimate: Results shows rule set `v2.1.0`, the description and thirteen checks; Calculate works. A frozen revision opens with the figures it was calculated on. |
| 3 | Tell the owners of the estimates the gates held (the `M` of step 1; each named in the publish summary under `gate_failures`) what is missing. Since 2.1.1 only two gates hold an estimate (PLAN.md §53.9 answer 16): no build hours (G4), and an estimate its owner has never calculated, whose four adjusting factors were never chosen (G5). Incomplete lines, an unrecognised role or a platform outside the rule set no longer hold one: they are listed in the checks. | Releaser | Opening such an estimate shows "No full estimate yet" with the reason; its earlier run is kept. |
| 4 | Paste the gate job's rule-set line into BUILD_LOG.md for the environment. | Releaser | |

**A second deploy writes nothing.** The loader then finds the active rule set equal to the sources and
prints `rule set: nothing to publish (the active rule set is the rules of the sources)`. A changed source
file still aborts the gate (its checksum no longer matches `handoff/sources/SHA256SUMS.txt`). An active
rule set that differs from the sources but satisfies the model (one an Administrator published) is left
as published, and the line says so.

**An environment already on 2.1.0 with v2.0.0 active (Development since the 2.1.0 deploy).** Every
estimate there is refused with `RULES_NEED_PUBLISHING` and open estimates show no full estimate. Deploy
2.1.1 as above: its gate job publishes `v2.1.0` from the sources, recalculates the open revisions, and
estimates calculate again as soon as the gate job has finished. Nothing is done in the Admin Console. A
rule-set draft left there is replaced by the rules of the sources, and the line says so.

**If the gate job fails after the migrations.** The publish is one transaction: either `v2.1.0` is active
with every passing open revision recalculated, or nothing of it was written. Rerun the deploy; the
loader publishes on the rerun if it did not before.

**What is and is not changed by the publish.** Frozen revisions (submitted, approved, superseded,
rejected) and archived estimates keep the runs they have, byte for byte. Every earlier run stays stored;
a recalculated revision gains a new run on `v2.1.0` (`triggered_by RULE_PUBLISH`, one
`RECALCULATE_ON_PUBLISH` audit row each, the publish itself audited as `PUBLISH_RULES` by
`deploy:rules-from-sources`). `v2.0.0` stays in History exactly as published, no longer active. The
hours of lines whose role is Solution Architect or Architect are in no calculation (decision D12
removed), so estimates that had such lines are smaller; the publish summary holds each delta.

**Migration 0028 needs nothing from anyone.** Every existing line has `chosen_role` NULL, so it keeps
the library's role and the input hash it had.

**Rollback.** Not rehearsed; stated from the code. The three migrations are additive, so an earlier
image runs on the migrated database. Once `v2.1.0` is published, the 2.0.0 code cannot calculate on
it (it reads `staffing.solutionArchitectScopeLabels`, which `v2.1.0` does not have); returning to 2.0.0
needs the backup taken before the release, or `v2.0.0` made the active rule set again by a database
statement, which is the owner's decision. Runs made since stay stored either way.

**Rehearse it first, anywhere PostgreSQL 16 runs.** `qa/release/rehearse.sh [database]` builds a
release 2.0.0 database with that release's own gate, populates it through the 2.0.0 API with synthetic
estimates, applies this release over it as the gate job does (migrations, roles, the rule loader), and
checks through the application's own endpoints that the rules were published, the open estimates
recalculated to QA's figures of record, the frozen ones untouched, Calculate works, and a second
loader run writes nothing. It drops and recreates only the database it is given.

## 3. Reference synchronisation (catalogue releases)

- Weekly by Cloud Scheduler, or on demand from the Reference Synchronisation
  screen (Administrator), or `python -m app.jobs.sync_catalogue <sources dir>`.
- New releases arrive as the four Pillar files uploaded to the `sources`
  bucket (versioned, immutable). The job stages and validates them
  (identifiers, parents, cached status cells, offering-tab drift), produces
  the impact report, and applies the release whole or not at all. Identical
  files produce a recorded run and zero changes. Reviewed bridge rows are
  carried forward where their targets survive and marked STALE where they do
  not; stale rows reappear in the Capability Mapping Review queue. Estimates
  never move.
- A FAILED run raises the `estimator-failed-sync` alert; read the run's
  issues on the Reference Synchronisation screen, fix the source files, and
  re-run. Nothing was applied.

## 3a. Removing a Scope Item from the master

Scope Item Maintenance (`/admin/scope-items`, Administrator). Two removals,
and they are not interchangeable.

- **Retire** the item when it should no longer be offered. It leaves the
  catalogue, the three rails and the estimate picker immediately, and the row
  stays — every estimate line, import match and publication event pointing at
  it still resolves, and it can be restored from the same screen. This is the
  normal answer, and it is reversible.
- **Delete permanently** only for an item that should never have been in the
  master. The row and its mapping rows go in one transaction. It is refused
  while anything still points at the item (estimate lines, the append-only
  estimate journal, import matches, publication events, computed usage
  figures, pattern changes) — the screen names each one. Confirmation is
  typing the identifier back.

Both require a reason. A permanent deletion is recorded in
`govern.scope_item_deletion` with the item's thirteen source fields, the
linkage removed with it, the reason and the account; the application can
write that record and cannot rewrite it. Read it back on the screen's
"Deleted permanently" tab, or:

```sql
SELECT si_id, template_name, reason, deleted_by, deleted_at
  FROM govern.scope_item_deletion ORDER BY deleted_at DESC;
```

A deletion does not return the identifier to the pool: `gsim.si_key_counter`
only counts up, so the next item on that Platform takes the next number and
the deleted identifier is never reissued.

## 3b. Mapping a Scope Item by hand

Same screen. An item inherits its Group's approved bridge by default; mapping
it by hand narrows it to the sub-capabilities it actually delivers, writing
the item's own `mapping.scope_item_feature_link` rows with the reason on each.
Saving replaces the item's rows outright; saving with nothing chosen clears
them and returns the item to its Group.

The Group's bridge is the boundary — the database refuses an item row outside
it. To reach a capability the Group does not have, use **Bring a
sub-capability into this Group** on the same screen: that widens the *Group*,
so it also reaches the Group's other items, and the screen says how many
before and after. A sub-capability the Platform does not carry is refused;
approving a Platform bridge stays a Capability Mapping Review decision.

Offerings are never set by hand anywhere. They derive from the item's
sub-capabilities through the catalogue's Offering-to-L2 matrix, and the screen
shows them change as the mapping changes. Commercial deviations remain
include/exclude exceptions with a rationale, on the Offering Mapping Review
screen.

## 3c. Scope Items from a spreadsheet

Admin Console → Scope library → **Import from spreadsheet** (PLAN.md §19.4).
The same pipeline as adding one Scope Item by hand, applied to a file:

1. **Download the template** from the screen, or use any `.xlsx`, `.xlsm` or
   `.csv` up to 5 MB and 2,000 rows whose header row names the master's
   fields (Platform, Scope Item Group Name, Scope Item Template Name,
   Description, Assumptions, Estimating Factor, Role, Level 1/2/3 Hours,
   Scoping Guidance, Scoping Questions; optionally Designation and
   Sub-capabilities). A Google Sheet is exported as `.xlsx` first.
2. **Upload.** The sheet and the header row are detected; every column is
   matched to a field by name through a synonym table. A column it cannot
   place is listed as unmapped, never guessed; `SI_ID` is recognised and
   ignored — identifiers are minted at publication, never imported.
3. **Correct the mapping** if a column landed wrong, and re-check. Every row
   is validated the way the form validates one: required fields, a Platform
   and a Role the database knows, numeric and monotonic hours, sub-capabilities
   inside the Group's legal set, duplicates against the master, against
   waiting candidates and inside the file. A blank cell stays blank — the
   import never fills a source field.
4. **Commit.** Each valid row becomes a candidate in SUBMITTED state under
   its own audit row, and the run lands in the job register. Invalid rows are
   listed with their reason and are not committed; fix the file and import
   again — a row already waiting as a candidate is reported as a duplicate.
5. **Review under Candidates**, one at a time or many at once. Publication is
   `govern.publish_candidate()`, exactly as for a hand-typed proposal: the
   identifier is minted and the item inherits its Group's approved linkage.
   Nothing reaches the master without a person.

The connector's `import_scope_items` tool feeds the same pipeline with JSON
rows (source CONNECTOR); its candidates wait in the same queue, and the audit
row says which channel they came through.

## 4. Backup restore test (monthly, TRD-OPS-002)

```sh
gcloud sql backups list --instance=estimator-production
gcloud sql instances clone estimator-production estimator-restore-test \
  --point-in-time <RFC3339 within the 7-day PITR window>
# through the Cloud SQL Auth Proxy against the clone:
psql -v ON_ERROR_STOP=1 -f handoff/database/validation.sql | tee restore-validation.txt
python db/check_validation.py restore-validation.txt
gcloud sql instances delete estimator-restore-test
```

The full pass list is the acceptance criterion; record the output and date in
BUILD_LOG.md.

## 5. Monthly dataset snapshot (document 07 §9)

Runs monthly by scheduler (`estimator-dataset-snapshot`, Production only —
the job refuses other environments) or on demand:
`python -m app.jobs.dataset_snapshot`. It writes a pseudonymised JSONL
extract of `insight.v_training_line` to the datasets bucket and registers it
(row count, checksum, GSIM snapshot and release in force) in
`insight.dataset_snapshot`. The extract carries no user identity, client name
or free-text override reason. BigQuery loading and model training are
version 2; the register and files accumulate from version 1.

Nightly, `estimator-insight-nightly` computes per-item usage statistics and
co-occurrence and fills the pattern-change queue for the GSIM Steward
(Data Quality → pending review; `insight.pattern_change`).

## 6. Access

Users reach the app only through the Identity-Aware Proxy as members of the
Estimator Workspace group. **Membership is the entitlement**: a @zennify.com
account that signs in can build, calculate, import and export estimates with no
role granted at all, and its estimates are its own. `ADMIN` is the one role that
adds anything, and what it adds is the Admin Console — so the two kinds of
account are "signed in" and "signed in with ADMIN". Roles are assigned in the
application database by an Administrator (`auth.user_role`,
`infra/scripts/grant_roles.sh`). Deactivate a user by setting
`auth.app_user.is_active = false`; a deletion request removes the user record
and re-pseudonymises events per TRD-INT-007 — estimate lines carry no
personal data and stay.

### 6a. Database access for a person (PLAN.md §19.5)

Someone who needs to query or correct the database directly logs in to Cloud
SQL **as their own Google account** — no password exists — at one of two
levels: **READ** (a member of `estimator_readonly`, SELECT on every schema) or
**READ_WRITE** (a member of `estimator_superuser`: SELECT everywhere;
INSERT/UPDATE/DELETE on `gsim`, `mapping`, `estimate`, `govern` and `auth`;
never the audit ledger, the insight events, a deletion record or the catalogue
projections; never CREATE). pgaudit logs every write under their address. The
instance stays private-IP only: the product owner chose the Cloud SQL Auth
Proxy over a public address.

Granting is three steps, and the console walks through them:

1. **Record the request.** Admin Console → Access → **Database access** →
   *Request access*: the address, the level, the reason. The request is OPEN
   and shows the exact entry to add.
2. **Apply it in Terraform.** In `infra/<environment>/terraform.tfvars` (or
   `main.tf`), add the address to `database_users` and apply:

   ```hcl
   database_users = {
     "name@zennify.com" = { level = "READ_WRITE" }
   }
   ```

   ```sh
   cd infra/development && terraform apply
   infra/scripts/apply_db_users.sh <project-id>      # the in-database role, now rather than at the next deploy
   infra/scripts/db_access_check.sh <project-id> name@zennify.com
   ```

   `terraform apply` creates the Cloud SQL IAM user and the two project
   bindings (`roles/cloudsql.client`, `roles/cloudsql.instanceUser`). The gate
   job grants the in-database level on every deploy from the same map;
   `apply_db_users.sh` runs that one step between deploys. `db_access_check.sh`
   proves all three agree. **Membership is exactly the map**: removing an
   address and applying removes the login, and the next gate run (or
   `apply_db_users.sh`) revokes the role.
3. **Mark it applied** in the console. The console checks `pg_auth_members`
   first and refuses the mark if the database does not agree — an OPEN request
   is a to-do, an APPLIED one is a fact.

Revoking is the same three steps with *Revoke* and the entry removed.

**Asking it a question (the short way).** Admin Console → System → **Database
console**. Type one `SELECT` and read the answer. It runs
inside the service, which is in the VPC, read-only on a connection of its own
under a 15-second limit, and every statement is audited under your address —
the ones it refuses and the ones the database refuses included (v1.20.0). Any
Administrator can use it, with no database login of their own and no
infrastructure change. An Administrator who is not the workspace owner is not
answered when the statement reads estimate data (PLAN.md §29); the owner is.
This is the route to reach for; everything below is for work it cannot do,
which is writing.

What it will tell you if it declines:

| Answer | What it means |
|---|---|
| `QUERY_REFUSED` | it did not run: not a `SELECT`/`WITH`, a second statement, an unclosed quote, a function that runs a string as SQL (`query_to_xml`, `ts_stat`), or — for anyone but the owner — the planner statistics (`pg_stats`) |
| `ESTIMATE_DATA` (403) | it ran, read estimate data, and the answer is withheld: you are not the workspace owner. Your own estimates are under My estimates |
| `QUERY_FAILED` | the database ran it and refused, in its own words — a write, a bad name, a timeout |
| `QUERY_BUSY` (503) | four console queries are already running; it will not take a connection the application needs |

The answer is cut short at the row limit you set **or** at 4 MB, whichever
comes first, and a single very wide value is truncated with a marker: the
service has 512 MiB and a query that returns a gigabyte would take everyone
else's request down with it.

**Connecting directly.** The instance has **no public IP** (TRD-SEC-003), so
this needs a machine inside the VPC — a jump box, or a workload on the VPC.
**Cloud Shell is not such a machine**, and neither is Cloud SQL Studio's
connect path: both sit outside your network and fail, Studio with a bare
"attempt failed" and the proxy with `instance does not have IP of type
"PUBLIC"`. From a machine with a route to the VPC:

```sh
curl -o cloud-sql-proxy https://storage.googleapis.com/cloud-sql-connectors/cloud-sql-proxy/v2.16.0/cloud-sql-proxy.linux.amd64 && chmod +x cloud-sql-proxy
./cloud-sql-proxy --auto-iam-authn --private-ip --port 5433 <project>:us-central1:estimator-<environment> &
psql "host=127.0.0.1 port=5433 dbname=estimator user=name@zennify.com sslmode=disable"
```

**One statement without any of that.** The `estimator-db-gate` job runs in the
VPC with `PGHOST`, `PGUSER` and `PGPASSWORD` already set, so it can carry a
statement as the `postgres` user. Two and a half minutes per statement, and
`postgres` is outside the role model, so prefer the console above; this is for
the rare write that has to happen from outside:

```sh
gcloud run jobs execute estimator-db-gate --region us-central1 --project PROJECT_ID --wait \
  --args='^~^sh~-c~psql -qtA -c "SELECT count(*) FROM gsim.scope_item"'
gcloud logging read 'resource.type="cloud_run_job" AND resource.labels.job_name="estimator-db-gate"' \
  --project PROJECT_ID --limit 20 --freshness=5m --format='value(textPayload)' | tac
```

`--args` replaces the job's own arguments, so this runs only the statement —
it does not migrate or reseed. `~` is the separator, so it cannot appear in
the SQL.

## 7. Cost (PLAN.md §19.6 and §20)

Development was $48.44 a month, 72% of it the database at 12% CPU. The
instance now runs on `db-g1-small` (shared core, 1.7 GB, `max_connections`
50) and runs around the clock since v1.17.5 (§2 above); the load balancer stays,
because it is the custom domain and the certificate. Staging and Production
keep the document 01 §13.3 sizing. The service scales to zero and the startup
probe keeps nothing warm. Check the bill a month after the change; if
Development is idle for a whole month, `sql_office_hours.stop` can be set to
every day and the instance started on demand.

Since v1.17.1 the storage side is bounded too (PLAN.md §20). Superseded object
versions expire in every bucket; the current objects of the exports and
uploads buckets expire after 180 days, because a workbook is rebuilt from the
revision's own snapshot on demand. A download whose file has aged out answers
`EXPORT_FILE_EXPIRED` and invites the person to export again, rather than
failing. Artifact Registry keeps the ten most recent release images whatever
their age and removes what is older, so a rollback target always exists.

Three levers are left deliberately unpulled and are decisions rather than
oversights: the load balancer on each environment, regional high availability
on Production, and whether Staging needs to exist at all. PLAN.md §20.3 states
what each costs and what it buys.

## 8. Serving without a load balancer (PLAN.md §21)

`ingress_mode` in each environment's stack decides how the outside reaches it.
`load_balancer` is what Production uses and what Development used until
v1.17.2. The other two do the same job without the monthly forwarding rule.

### Moving an environment to `domain_mapping` (keeps the hostname)

The address people use does not change, so the OAuth client needs no edit.
What changes is DNS, and that is a cutover with a window.

1. Verify the domain for the project, once, if it is not already:
   `gcloud domains verify <hostname>`.
2. Set `ingress_mode = "domain_mapping"` for the environment and apply. The
   balancer, its certificate and its address are destroyed; a Cloud Run domain
   mapping is created. **The hostname stops resolving to a working target at
   this point**, so do it in a quiet window.
3. Read the records the mapping asks for and replace the old A record with
   them:

   ```sh
   gcloud beta run domain-mappings describe --domain <hostname> --region us-central1 --project <project>
   ```

4. Wait for DNS and for the managed certificate to provision, which can take
   up to an hour. Then sign in and check Admin Console → System → Health.

If the apply refuses the mapping because the region does not offer one, set
`ingress_mode = "run_url"` and follow the next section, or set it back to
`load_balancer` to restore exactly what was there.

### Moving an environment to `run_url` (no hostname at all)

1. Set `ingress_mode = "run_url"` and apply. The service now answers on its own
   address; `terraform output run_service_uri` prints it.
2. **Add `<that address>/auth/callback` to the OAuth client's authorised
   redirect URIs** in the Cloud console. Sign-in fails until you do, because
   Google checks the redirect against its own list.
3. Put the address in the environment's `terraform.tfvars` as
   `public_url = "https://…"` and apply again. Until this second apply the
   application has no origin to sign people in against and fails closed, the
   same way an unset `iap_audience` does.
4. Check liveness at **`/api/healthz`**, not `/healthz`. On a `*.run.app`
   address Google's frontend reserves `/healthz` (with `/statusz` and `/varz`)
   and answers it with its own `Error 404 (Not Found)!!1` page, so `/healthz`
   never reaches the service and says nothing about it. The startup probe calls
   `/api/startup` instead, which reports on the process and opens no database,
   so a stopped instance no longer takes the service down with it. Point uptime
   monitoring at `/api/healthz`.

   ```sh
   curl -s https://<run address>/api/healthz
   # {"status":"ok","version":"…","env":"development","database":"ok"}
   ```

### What this gives up

In both modes the service accepts traffic directly instead of only from a load
balancer in the project. The application's own sign-in is then the whole of the
gate: a session cookie on every `/api` route, and a callback that issues one
only for a verified `@zennify.com` account. That was always the real gate, but
a layer is gone, which is why Production keeps the balancer. `auth_mode = "iap"`
is unavailable without it and the plan will say so.


---

## The Estimator as a Claude artifact (PLAN.md §56, §57)

The artifact is the web application's own front end, published as a page inside Claude. It talks to
this backend only through the "Estimator app" connector, so it is live for an environment when that
environment's backend offers what it needs.

**What a deployment must carry.** Nothing is configured by hand: an ordinary tagged build
(`cloudbuild.yaml`) does all of it.

| Needed | Where it comes from |
|---|---|
| `estimate.prototype_document` (refinements) | migration 0029, applied by the `estimator-db-gate` job in the build |
| Connector tools `api_read`, `api_request` | `backend/app/mcp/passthrough.py`, on by default |
| Connector tools `list_`, `save_`, `delete_prototype_estimate` | `backend/app/mcp/tools.py` |

**After the deployment, once per person.** Claude keeps the list of a connector's tools from when it
was connected. In Claude: Settings → Connectors → Estimator app → disconnect, then connect again.
Until then the artifact says a step "is not available here yet" on screens that need the new tools.

**To check it.** `curl` the connector's tool list with a bearer token, or simply open the artifact:
Analytics and Admin Console → Estimating → Rate card load only when `api_read` is offered.

**This environment is the organisation's (PLAN.md §63, G3; the owner, 2026-12-08).** There is one
environment. It is named `development` in Terraform and `whoami` says so; the name changes nothing a
person meets. It is sized for fewer than fifty people, by the owner's decision: a shared-core database
in one zone, a daily backup kept for seven days and no point-in-time recovery (so a restore goes back
to the last daily backup), and no warm instance (the first request after a quiet spell waits for a
start). The settings are in `infra/development/main.tf` should that change.

**Compact answers for a Claude chat (PLAN.md §62).** `get_revision`, `calculate_revision` and
`try_revision_settings` take `detail`; a call that does not say gets `full`. Once every published
artifact is built from a commit that asks for `full` by name, set `ESTIMATOR_MCP_DETAIL_DEFAULT=summary`
on the `estimator` service so a chat gets the short answer without asking. Setting it before then
empties the Results screen of an older artifact.

**To switch the pass-through off** in one environment (the artifact then serves only what the named
tools cover): set `ESTIMATOR_MCP_PASSTHROUGH=0` on the `estimator` service.

**To rebuild and republish the artifact** after a front-end change: `cd frontend && npm run
build:artifact`, then publish `frontend/dist-artifact/index.html` over the artifact. When
`backend/app/mcp/tools.py` changes, run `python frontend/scripts/gen_connector_tools.py` first.

**To test it without Claude:** `qa/artifact/walk.js` drives the built artifact against a local
backend through the real `/mcp` endpoint (29 screens, the estimating flow, export, upload,
refinement, live sync). Its header says how to run it.

**The redesigned screens in the web application** (PLAN.md §66, §67). They are what a person sees after signing
in. "Use the classic screens" in the account menu returns to the earlier ones, and "Use the new screens" comes back;
the choice is kept in that browser. To make the classic screens a build's default, build the front end with
`VITE_ESTIMATOR_SCREENS=classic`. There is no Analytics tab; the page is still served at `/app/analytics`.

**Sync.** The page re-reads what is on screen every 30 seconds while it is visible, and at once
after its own writes. It is not pushed to: a change made elsewhere can take up to 30 seconds to show.
