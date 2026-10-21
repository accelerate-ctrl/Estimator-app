# Development deployment rehearsal (2026-10-21)

The version 2 release rehearsed against a database shaped the way Development holds one, before
it is run there. Development itself could not be reached from the session that wrote this (no
Google Cloud credential; see BUILD_LOG.md, "v2 deploy rehearsal").

## What was rehearsed

1. **A Cloud-SQL-shaped cluster.** A separate PostgreSQL 16 cluster (UTF-8) where the database
   is owned by `cs_admin`, a non-superuser with CREATEROLE and CREATEDB — what Cloud SQL's
   `postgres` user is — and the two service accounts exist as login roles named like Cloud SQL
   IAM users (`estimator-api@devsim.iam`, `estimator-jobs@devsim.iam`).
2. **Version 1.37.0 as Development has it.** The v1.37.0 code (commit f6511bc) built the database
   as `cs_admin` (`make db-gate`: migrations 0001–0024, roles, seed, `validation.sql` passed);
   the two service users were granted their roles as the gate job grants them; the linkage was
   approved as Development's stewards have approved it; `populate_v1.py` then made seven estimates
   through the **v1.37.0 API** as the API's database identity — hours-only runs, an override with
   a reason, a superseded revision, an archived estimate, a revision whose lines were all removed
   after its run, and one never calculated.
3. **The release's gate job.** The job's script, extracted verbatim from Terraform
   (`extract_gate_script.py`), run from the merged `main` as `cs_admin`: migration 0025 applied,
   the GSIM not re-seeded, `v2.0.0` and `PSA-2026-10-16` loaded, line resolutions repaired, 0
   line-sync violations, grounding re-asserted, and "this database has been used … the
   fresh-database gate does not apply" (the approvals). Run a second time, every step reported
   "already" — a redeploy is a no-op. Output: `gate_output.txt`.
4. **The backfill.** As the gate's `cs_admin` and as the scheduled jobs' user it is refused —
   `permission denied to set role "estimator_app"` — because on PostgreSQL 16 a role's
   non-superuser creator holds ADMIN on it but not SET, and `estimator_sync` is not
   `estimator_app`. As the API's identity, the way the new `estimator-recalculate-open` job runs
   it, the dry run and the write agree: 4 open revisions recalculated, 2 frozen and 1 cleared
   skipped, 4 of 4 estimates with a full run (`complete: true`); a second run with
   `--reason REPAIR --only-outdated` recalculated 0. Output: `backfill_output.txt`.
5. **After.** (`before_backfill.txt`, `after_backfill.txt`, `verify_output.txt`.) The four runs are
   `v2.0.0` / `PSA-2026-10-16`, `triggered_by RULE_PUBLISH`, by `job:recalculate-open`, with four
   `RECALCULATE_ON_PUBLISH` audit rows carrying `reason BACKFILL` and channel `job`; the seven
   version 1 runs are all still there; the superseded revision's run is byte-identical (same row
   digest before and after); the archived, cleared and uncalculated estimates are untouched.
   `verify_v2.py`: each backfilled estimate equals the independent workbook transcription on its
   stored lines and deal (weeks, staffed hours, price, cost), reads through the v2 API as a
   current full estimate with no cost key for its owner, and recalculating it as its owner gives
   the identical input hash and figures. (`after_backfill.txt` was taken after `verify_v2.py`, so
   it also lists the owners' four recalculations as `USER` runs.)

## What was not rehearsed here

The container image. Its Dockerfile, entrypoint and runtime dependencies are unchanged since
v1.37.0 apart from a test-only extra, and the files the gate runs are the repository's; but this
session's network policy blocks the Debian package mirror the image installs `postgresql-client`
from, so the image was not built here. Cloud Build builds it in Google Cloud, as for every
version 1 release.

## Repeating it

```sh
pg_createcluster 16 devsim --port 5433 --encoding UTF8 --locale C.UTF-8 && pg_ctlcluster 16 devsim start
# as the cluster superuser: CREATE ROLE cs_admin LOGIN CREATEROLE CREATEDB; GRANT pg_checkpoint TO cs_admin;
#   CREATE ROLE "estimator-api@devsim.iam" LOGIN; CREATE ROLE "estimator-jobs@devsim.iam" LOGIN
git worktree add build/v1370 f6511bc && ln -s "$PWD/.venv" build/v1370/.venv
make -C build/v1370 db-gate PGHOST=localhost PGPORT=5433 PGUSER=cs_admin PGPASSWORD=… PGDATABASE=estimator   # stops at verify-grants: the same SET refusal
# as cs_admin: GRANT estimator_app TO "estimator-api@devsim.iam"; GRANT estimator_sync TO "estimator-jobs@devsim.iam"; approve the linkage
(cd build/v1370/backend && ESTIMATOR_ENV=local DATABASE_URL="… user=estimator-api@devsim.iam …" python populate_v1.py ../..)
python3 handoff_v2/qa/deploy_rehearsal/extract_gate_script.py estimator-api@devsim.iam estimator-jobs@devsim.iam > /tmp/gate.sh
PATH=.venv/bin:$PATH PGHOST=127.0.0.1 PGPORT=5433 PGUSER=cs_admin PGPASSWORD=… PGDATABASE=estimator ESTIMATOR_DB_USERS= sh /tmp/gate.sh
cd backend && DATABASE_URL="… user=estimator-api@devsim.iam …" python -m app.jobs.recalculate_open --reason BACKFILL [--dry-run]
```
