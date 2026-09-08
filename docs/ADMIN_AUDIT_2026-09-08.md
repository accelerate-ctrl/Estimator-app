# Admin console audit (2026-09-08, v1.14.0)

Asked for by the product owner before the next deploy: every function of the
admin console working, the reported failure of Reference Synchronisation
understood, Administrators able to delete Scope Items, and everything fixed in
one merge and one build.

## How it was audited

Three lenses, because the two reported defects share a shape — **works
locally, fails in the cloud** — and that shape is invisible to a test suite
that runs locally.

1. **Route contract.** Every API call the interface makes (76 distinct,
   extracted mechanically from `frontend/src`) matched against the backend's
   89 routes by method and path. Result: every call has a route. Six calls use
   nested template literals the extractor cannot parse and were matched by
   hand.
2. **Tests.** The contract suite and the acceptance suite, which covers the
   admin layer directly: AC-012 (the layer is the Administrator's), AC-013
   (one entry point), AC-014 (library), AC-017 (Group review), AC-018 (pattern
   changes), AC-019 (manual mapping), AC-020 (retire vs delete), AC-023
   (access administration).
3. **Cloud-only dependencies.** Every construct in the backend that behaves
   differently on Cloud Run than locally — `SET ROLE`, file paths, buckets,
   job execution, environment — traced to what the deployed service actually
   has (`infra/modules/estimator/main.tf`, the gate script, the role
   bootstrap).

Live reads of Development through the connector were not possible: the
connector in the auditing session acts as `accelerate@zennify.com`, which
holds no role.

## Area by area

| Area | Backend | Coverage | Cloud lens | Verdict |
|---|---|---|---|---|
| Scope Item Administration (candidates, publish) | `candidates.py` | contract + AC-008/009/014 | none — SQL only | **working** |
| Scope Item Maintenance (map, retire, delete) | `scope_item_admin.py` | contract + AC-019/020 | **delete blocked by derived data** — finding 2 | **fixed** |
| Capability Mapping Review | `mapping_review.py` | contract + AC-004/005/017 | none | **working** (exercised live on Development 2026-09-07/08) |
| Offering Mapping Review | `offering_review.py` | contract + catalogue walk | none | **working** |
| Pattern changes | `pattern_changes.py` | contract + AC-018 | app role holds UPDATE on `insight.pattern_change` | **working** |
| Data Quality | `data_quality.py` | contract + AC-009 | none (row cap 200) | **working** |
| Reference Synchronisation | `sync.py` | contract (functions) | **cannot work in the cloud** — finding 1 | **fixed** |
| Audit | `audit_log.py` | contract | none | **working** |
| Access administration | `admin.py` | contract + AC-012/023 | owner from `ESTIMATOR_OWNER_EMAIL`, set | **working** |

Outside the console but found by the same lens, and fixed in the same build:

| Area | Finding |
|---|---|
| Exports and worksheet imports | **no durable storage on the service** — finding 3 |

## Finding 1 — Reference Synchronisation cannot work in the cloud

The screen's buttons ran the synchronisation **in process**, inside the API
service. Two things stop that on Cloud Run, either alone sufficient:

- **Role.** The code does `SET ROLE estimator_sync`. The gate grants
  `estimator_app` to the API's IAM user and `estimator_sync` to the **jobs'**
  IAM user only (`main.tf`, gate script; TRD-SEC-004 — the application must not
  write the reference schemas). The API user is not a member, so the statement
  is refused. Locally the user is a superuser and it works.
- **Files.** In process, the service reads `handoff/sources` baked into the
  image at build time. Those never change, so even with the grant the button
  could only ever report "no change". A new release is uploaded to the
  **sources bucket**, which only the job mounts.

The module's own docstring said what was meant: "this endpoint is the
on-demand trigger" for the Cloud Run job. **Fix:** with `ESTIMATOR_SYNC_JOB`
set (the service now carries it), the trigger executes
`estimator-catalogue-sync` through the Cloud Run Admin API as the service's own
identity — the same job, the same template, the same account and bucket the
weekly schedule uses — and the screen re-reads the run list for two minutes.
The API service account gets `run.invoker` on that one job. Locally and in CI
the in-process path is unchanged. Either shape writes a `SYNC_TRIGGERED` audit
row. The job now also produces the offering drift report after the capability
run, so both buttons and the schedule do the same work.

What the fix does **not** do: put the Pillar files in the bucket. The job reads
`gs://<project>-estimator-sources`; if that bucket does not hold the current
four Pillar files and the offerings document, the run records a validation
failure naming the missing file. See "Before pressing the button" below.

## Finding 2 — a job's output made Scope Items undeletable

`DELETE /api/admin/scope-items/{si_id}` exists, is audited, records the
thirteen fields to `govern.scope_item_deletion`, and AC-020 covers it. It
refuses while anything "points at" the item — correctly for estimate lines,
journal entries, imports, publications, candidates. But the blocker list also
counted **usage statistics** and **pattern changes**, and both are written by
the nightly job:

- every RETIRED item gets a `GSIM_ITEM_RETIRED` pattern change, nightly;
- an item whose estimate was later deleted keeps its usage-statistics rows.

So on Development, where the nightly job runs, a retired item could never be
deleted and neither could an item whose only use had been undone — and the
refusal named "the usage statistics job" as though it were a person who had
decided something. CI never sees this because no nightly job runs there.

**Fix:** derived rows go with the item — usage statistics, co-occurrence, and
pattern changes still **OPEN** (observations nobody has looked at). A
**decided** pattern change (reviewed or dismissed) is a person's record and
still blocks, named as such. The application role gains `DELETE` on those
three insight tables in `db/bootstrap/roles.sql`, which the gate re-applies on
every deploy; `insight.estimate_event` stays append-only, and
`verify_grants.sql` still proves it.

## Finding 4 — the synchronisation trigger answered 500 when it could not reach Cloud Run

Found by the merge-gate QA (2026-09-08), running the service configured as the
cloud is — `ESTIMATOR_SYNC_JOB` set — and pressing the button. The cloud branch
was correctly taken (no in-process run was recorded), but `google.auth.default()`
raises when the process has no credentials and nothing wrapped it, so the person
got a bare **Internal Server Error**.

On Cloud Run the identity is always present, so this exact failure would not
fire there — but a revoked permission, a timeout or no route to the metadata
server would land in the same uncaught place. **Fix:** any failure to reach
Cloud Run is now a named 502, `SYNC_JOB_UNREACHABLE`, naming the exception and
what the service needs (its own credentials and `run.invoker` on the job). The
screen shows it like any other refusal. A contract test holds it.

## Finding 3 — exports and uploads were written to the container's own disk

`app/storage.py` writes under `ESTIMATOR_STORAGE_DIR`. The jobs set it to a
bucket mount; the **service** set nothing and mounted nothing, so exports and
worksheet uploads went to `/srv/build/storage` inside the running container —
per instance, gone at scale-to-zero, and a download link is served by whichever
instance answers it. The buckets and the service account's `objectAdmin` on
them already existed. **Fix:** the service mounts `exports` and `sdw-uploads`
at `/gcs/storage/…` and sets `ESTIMATOR_STORAGE_DIR=/gcs/storage`, the same
layout the jobs use. No code change.

## Before pressing the button on Development

The catalogue-sync job reads the sources bucket. Put the current source files
there once (they are the checksummed files the master was loaded from):

```sh
gcloud storage cp handoff/sources/*.xlsx handoff/sources/*.docx \
  gs://drive-indexer-493611-estimator-sources/
```

The first run after that records an `APPLIED` run whose impact is "unchanged".
A new release is a new set of files in the same place.

## Verification

See the table in `BUILD_LOG.md` for this version.
