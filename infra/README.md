# Estimator infrastructure (Phase 5)

Three Google Cloud projects — Development, Staging, Production — each
instantiating `modules/estimator` (document 01 §13). Nothing is shared between
them except the container image, promoted by tag.

## What the module builds

- VPC with private services access; Cloud SQL for PostgreSQL 16 with **private
  IP only**, IAM database authentication, daily backups at 02:00 with 14
  retained, 7-day point-in-time recovery, deletion protection, and the flags
  `log_min_duration_statement=500`, `max_connections=100`, pgaudit `ddl,write`.
  Zonal `db-custom-1-3840` for Development/Staging, regional `db-custom-2-7680`
  for Production.
- Cloud Run service `estimator` (API + interface in one container, concurrency
  80, min instances 0 dev / 1 prod) behind **Identity-Aware Proxy**; ingress
  restricted to the load balancer; the app verifies the signed IAP assertion
  against `ESTIMATOR_IAP_AUDIENCE`.
- Cloud Run jobs + Cloud Scheduler: `catalogue-sync` (weekly, sources bucket
  mounted read-only), `insight-nightly` (nightly statistics and pattern
  changes), `dataset-snapshot` (monthly, Production only by application guard).
- Four buckets: `sources` (immutable, versioned), `sdw-uploads`, `exports`,
  `datasets`; Secret Manager (`estimator-download-secret`); Artifact Registry;
  log-based alerts for failed synchronisation runs and failed logins.

## Applying an environment

```sh
cd infra/development   # or staging / production
terraform init -backend-config="bucket=<your tf-state bucket>" -backend-config="prefix=estimator/development"
terraform apply \
  -var project_id=<project> \
  -var image=us-central1-docker.pkg.dev/<project>/estimator/estimator:<tag> \
  -var iap_client_id=<oauth client id> \
  -var iap_client_secret=<oauth client secret> \
  -var 'iap_members=["group:estimator-users@zennify.com"]'
```

Prerequisites done once per project by an organisation admin: the project
itself, a Terraform state bucket, and the OAuth consent screen + client for
IAP (created in the console; IAP for Cloud Run is then enabled on the load
balancer fronting the service).

## Database roles and the pipeline

The Cloud SQL instance authenticates the two service accounts as IAM database
users. After `terraform apply`, run the migration pipeline once against the
instance (Cloud Build step `migrate-seed-validate`, or locally through the
Cloud SQL Auth Proxy):

1. `python db/migrate.py` — the schema of record, byte-identical.
2. `psql -f db/bootstrap/roles.sql` — in-database roles and grants; then grant
   the IAM users their roles:
   `GRANT estimator_app TO "estimator-api@<project>.iam";`
   `GRANT estimator_sync TO "estimator-jobs@<project>.iam";`
3. `python seed/verify_sources.py && python seed/extract_prototype_data.py && python seed/load_backend.py`
4. `psql -v ON_ERROR_STOP=1 -f handoff/database/validation.sql` — **the Phase 5
   gate: the full pass list against the environment's instance**, recorded in
   BUILD_LOG.md.

## Operations

- A monthly restore test restores the latest backup into a scratch instance
  and runs the acceptance tests (TRD-OPS-002); see RUNBOOK.md.
- Sources are updated by uploading new Pillar files to the `sources` bucket;
  the weekly job (or the Reference Synchronisation screen) stages, validates
  and applies them whole or not at all.
