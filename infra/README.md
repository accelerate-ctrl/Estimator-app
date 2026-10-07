# Estimator infrastructure (Phase 5)

Three Google Cloud projects — Development, Staging, Production — each
instantiating `modules/estimator` (document 01 §13). Nothing is shared between
them except the container image, promoted by tag.

## What the module builds

- VPC with private services access; Cloud SQL for PostgreSQL 16 with **private
  IP only**, IAM database authentication, daily backups at 02:00 with 14
  retained, 7-day point-in-time recovery, deletion protection, and the flags
  `log_min_duration_statement=500`, `max_connections=100`, pgaudit `ddl,write`.
  Zonal `db-custom-1-3840` for Staging, regional `db-custom-2-7680` for
  Production; Development runs zonal on the shared-core `db-g1-small` with
  `max_connections=50`. `sql_office_hours` can stop an instance outside a stated
  window by patching its activation policy from two Cloud Scheduler jobs.
  **Staging uses it. Development did until v1.17.5 and now runs around the
  clock** (PLAN.md §19.6a). The variable itself defaults to off.
- People with a database login (`database_users`): each address becomes a
  Cloud SQL IAM user with `cloudsql.client` and `cloudsql.instanceUser`, and
  the gate job grants `estimator_readonly` (READ) or `estimator_superuser`
  (READ_WRITE) from the same map — membership is exactly the map. See
  RUNBOOK.md §6a and `scripts/apply_db_users.sh`, `scripts/db_access_check.sh`.
- Cloud Run service `estimator` (API + interface in one container, concurrency
  80, min instances 0 dev / 1 prod). How the outside reaches it is
  `ingress_mode` (PLAN.md §21, RUNBOOK.md §8): `load_balancer` is an external
  HTTPS load balancer with a managed certificate and ingress restricted to it,
  and is what Production uses; `domain_mapping` serves the same hostname
  through Cloud Run with no balancer and no monthly charge, and is what
  Development uses; `run_url` serves on Cloud Run's own address. The two
  cheaper modes open ingress to all and leave the application's own sign-in as
  the gate, and `auth_mode = "iap"` is unavailable in them.
- Database connectivity: the service and jobs use **Direct VPC egress**, and
  the container entrypoint starts the Cloud SQL Auth Proxy
  (`CLOUDSQL_INSTANCE`, `CLOUDSQL_AUTO_IAM=1`) which serves the
  `/cloudsql/<connection name>` socket against the private address with
  automatic IAM database authentication. `DATABASE_URL` is unchanged from the
  managed-socket form; nothing in the application knows the difference.
- Cloud Run jobs + Cloud Scheduler: `catalogue-sync` (weekly, sources bucket
  mounted read-only), `insight-nightly` (nightly statistics and pattern
  changes, then the custom-scope scout as its last step), `dataset-snapshot`
  (monthly, Production only by application guard), and since v1.31.1
  `custom-scope-scout` (no schedule; the console's "Run now" executes it — in
  process the API's database user may not act as `estimator_sync`, PLAN.md §39).
  Schedules are `job_schedules`; Development runs them at 16:00 UTC.
  The console's Jobs screen runs the nightly statistics and the scout on demand
  and every run lands in `govern.job_run`. The service has a startup probe on `GET /api/startup`, which
  reports on the process and never opens the database, so a stopped instance
  does not take the service down with it. The database's own state is reported
  by `GET /healthz` and `GET /api/healthz` — the same check at two addresses;
  call the `/api/` one from outside, because Google's frontend reserves
  `/healthz` on `*.run.app` addresses and answers it with its own 404.
- `estimator-db-gate`: the migration pipeline as an unscheduled in-VPC job.
  On an empty database it runs migrate → roles → IAM-user grants → seed →
  `validation.sql` → checker (the Phase 5 gate); on an initialised database it
  verifies migrations, re-applies roles and never re-seeds. It authenticates
  as the built-in `postgres` user, whose Terraform-generated password lives in
  Secret Manager (`estimator-db-admin-password`). Cloud Build executes this
  job instead of connecting to the database itself, so no database credential
  ever enters the build.
- Four buckets: `sources` (immutable, versioned), `sdw-uploads`, `exports`,
  `datasets`; Secret Manager (`estimator-download-secret`); Artifact Registry;
  log-based alerts for failed synchronisation runs and failed logins.
- Retention, so nothing grows without bound (`bucket_retention`,
  `image_retention`, `sql_disk_autoresize_limit`, `sql_retained_backups`):
  superseded object versions expire everywhere, the exports and uploads
  buckets expire their current objects, Artifact Registry keeps the most
  recent release images and removes older ones, and the database disk has a
  growth ceiling. PLAN.md §20.

## Applying an environment

```sh
cd infra/development   # or staging / production
terraform init -backend-config="bucket=<your tf-state bucket>" -backend-config="prefix=estimator/development"
terraform apply \
  -var project_id=<project> \
  -var image=us-central1-docker.pkg.dev/<project>/estimator/estimator:<tag> \
  -var 'iap_members=["group:estimator-users@zennify.com"]' \
  -var domain=<hostname, e.g. estimator-dev.zennify.com>
```

IAP uses a **Google-managed OAuth client** by default — nothing to create.
`iap_client_id` and `iap_client_secret` exist for the rare case that a custom
client is mandated; set both or neither. A client created by hand in the
Credentials console is not registered with the project's IAP brand and IAP
rejects it with "Error code 11", so prefer the managed client.

Prerequisites done once per project by an organisation admin: the project
itself and a Terraform state bucket.

### First deployment order

The Cloud Run resources reference `var.image`, which must exist before the
full apply, and the image lives in the Artifact Registry this stack creates —
so the first deployment is staged:

1. `terraform apply -target=module.estimator.google_artifact_registry_repository.images`
   (creates the enabled APIs and the registry only).
2. `gcloud builds submit --tag us-central1-docker.pkg.dev/<project>/estimator/estimator:<tag> .`
   (build + push only; the full `cloudbuild.yaml` needs the gate job, which
   does not exist yet).
3. Full `terraform apply` with `-var image=...:<tag>` — Cloud SQL takes
   10–15 minutes; the service deploys but stays unhealthy until the gate runs
   and `ESTIMATOR_IAP_AUDIENCE` is set (it fails closed by design).
4. `gcloud run jobs execute estimator-db-gate --region us-central1 --wait` —
   the migration pipeline (next section); its `validation.sql` output in the
   job's logs is **the Phase 5 gate**, recorded in BUILD_LOG.md.
5. Put the audience under Terraform's control — **not** `gcloud run services
   update`, which the next apply silently reverts, leaving the service failing
   closed with `IAP_NOT_CONFIGURED`:
   `terraform output -raw iap_audience` → add as `iap_audience = "..."` in
   `terraform.tfvars` → `terraform apply`. The value contains the
   backend-service id, which exists only after the first apply, so it is
   supplied on the second.
6. Point the DNS A record for `var.domain` at `terraform output load_balancer_ip`;
   the managed certificate provisions once the record resolves (up to ~1 h).

### Deploying a change

**One command, and the tag is derived rather than typed:**

```sh
infra/scripts/release.sh <project-id>            # development
infra/scripts/release.sh <project-id> staging
```

It builds the image from the working tree — the Dockerfile compiles
`frontend/dist` into it, so the interface in the image is the interface in the
commit, landing page included — pushes it as
`v<VERSION>-<short commit>` (with `-dirty` when the tree is not clean), then
runs `terraform apply` with **that** reference and prints the image the service
actually ended up running. If the printed image is not the one just built, the
apply did not take.

The version lives in the repository's `VERSION` file; the commit comes from
git. Neither is typed at deploy time, which is what stops a stale
`-var image=...` from being applied by hand.

`infra/scripts/release.sh <project> <env> --print-image` prints the reference
without building — useful for scripting or for checking what is current.

Terraform variables the script cannot derive (`iap_members`, `domain`,
`iap_audience`) belong in the environment's own `terraform.tfvars`; the script
passes only `project_id` and `image`, and forwards anything after the third
argument straight to `terraform apply`.

The alternative remains `gcloud builds submit --config cloudbuild.yaml` from a
tagged commit: build → push → gate job → deploy. The Cloud Build service
account needs `roles/run.admin` (update and execute the gate job, deploy the
service) and `roles/iam.serviceAccountUser` on the two runtime service
accounts.

### Promoting to staging and production

Staging and production do **not** rebuild. They run the image that was already
built and tested, resolved to its digest — a tag can be moved, a digest cannot,
so what production runs is exactly what staging was tested on:

```sh
infra/scripts/release.sh <project-id> staging    --promote-from development
infra/scripts/release.sh <project-id> production --promote-from staging
```

The three stacks differ only where document 01 §13.3 and PLAN.md §19.6 say
they should: staging is zonal Cloud SQL at 1 vCPU / 3.75 GB scaling to zero;
production is regional (HA) at 2 vCPU / 7.5 GB with one instance always warm;
development is zonal on a shared-core tier, running around the clock.
Everything else — the module, the image, the jobs, the buckets — is identical, so
a difference between environments is a difference in data or in configuration,
never in code.

Each stack exports `deployed_image`, which is what the promotion reads.

### Granting the first Administrator

The admin layer is gated on one role, `ADMIN`. Nothing governed — the shared
library, the two mapping reviews, Data Quality, Reference Synchronisation,
Audit, Access administration — opens for any other role. Grant the first one
through the in-VPC gate job:

```sh
infra/scripts/grant_roles.sh <project-id> someone@zennify.com ADMIN ESTIMATOR
```

Every later grant belongs in the application, under Access administration,
where it is audited against the Administrator who made it.

## Database roles and the pipeline

The Cloud SQL instance authenticates the two service accounts as IAM database
users; the runtime containers reach the private-IP instance through Direct
VPC egress and the entrypoint's Cloud SQL Auth Proxy (automatic IAM
authentication — no password exists for the runtime identities). Migrations
and seeds are applied only by the `estimator-db-gate` job (TRD-OPS-004),
which connects as the built-in `postgres` user (password in Secret Manager)
and runs, on an empty database:

1. `python db/migrate.py` — the schema of record, byte-identical.
2. `psql -f db/bootstrap/roles.sql` — in-database roles and grants — then
   `GRANT estimator_app TO "estimator-api@<project>.iam"` and
   `GRANT estimator_sync TO "estimator-jobs@<project>.iam"`.
3. `python seed/verify_sources.py && python seed/extract_prototype_data.py && python seed/load_backend.py`
4. `psql -v ON_ERROR_STOP=1 -f handoff/database/validation.sql` piped through
   `db/check_validation.py` — **the Phase 5 gate: the full pass list against
   the environment's instance**, recorded in BUILD_LOG.md.

On an already-initialised database the job verifies the migration ledger,
re-applies roles and grants, and never re-seeds or re-runs the fresh-database
metrics.

## Access model

Every grant is on the individual resource, never the project, except the two
`cloudsql.client` roles the Cloud SQL Auth Proxy requires:

| Identity | May do | Where |
|---|---|---|
| `estimator-api` | read `estimator-download-secret`; read/write the uploads and exports buckets; connect to Cloud SQL as an IAM user with the in-database `estimator_app` role | the secret, two buckets, the instance |
| `estimator-jobs` | read `estimator-db-admin-password`; **read-only** on the sources bucket; read/write the datasets bucket; invoke the four jobs; connect to Cloud SQL as `estimator_sync` (and as `postgres` for the gate) | the secret, two buckets, three jobs, the instance |
| IAP service agent | invoke the Cloud Run service | the service |
| `estimator-api` (added v1.17.0) | list the sources bucket; invoke `insight-nightly`, `dataset-snapshot` and (v1.31.1) `custom-scope-scout` from the console | the bucket, three jobs |
| `estimator-sql-schedule` (Development only) | patch the instance's activation policy | `roles/cloudsql.editor` on the project — no data access |
| each `database_users` address | connect to Cloud SQL as an IAM user with `estimator_readonly` or `estimator_superuser` | the instance |

The service accepts traffic only from the load balancer
(`INGRESS_TRAFFIC_INTERNAL_LOAD_BALANCER`), IAP admits only `iap_members`, and
the application independently verifies the signed IAP assertion — three
independent gates, none of which relies on the others.

### Bootstrapping the first Administrator

Roles live in the application (Access administration), but the first account
needs one before it can reach that screen. Once, per environment:

```sh
infra/scripts/grant_roles.sh <project-id> <name>@zennify.com
```

It grants ADMIN, ESTIMATOR and GSIM_STEWARD through the in-VPC gate job and
prints the account's roles. Every later grant belongs in the application,
where it is audited against the Administrator who made it. The job's arguments
are the `psql` invocation itself, deliberately without a `sh -c` wrapper: a
shell would expand `$$` and any other dollar inside the statement.

Verify the deployed state at any time (read-only):

```sh
infra/scripts/verify_iam.sh <project-id> [region]
```

It checks that each secret is readable by exactly one identity and no other,
that no project-wide Secret Manager role exists, that the IAP agent can invoke
the service while the public cannot, that the jobs identity can invoke only
the estimator's own jobs, that the sources bucket is read-only, and that the
database has no public IP.

## Operations

- A monthly restore test restores the latest backup into a scratch instance
  and runs the acceptance tests (TRD-OPS-002); see RUNBOOK.md.
- Sources are updated by uploading new Pillar files to the `sources` bucket;
  the weekly job (or the Reference Synchronisation screen) stages, validates
  and applies them whole or not at all.
