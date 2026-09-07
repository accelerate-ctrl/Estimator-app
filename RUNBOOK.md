# RUNBOOK — Zennify Estimator (version 1)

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
