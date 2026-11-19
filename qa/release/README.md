# Release 2.1.1: the upgrade from 2.0.0 rehearsed (2026-11-19)

The upgrade of RUNBOOK.md §2b, run end to end on a scratch database. Nothing here deploys or
publishes to any environment. There is no Admin Console step: the deploy's rule loader publishes the
rules of the checksummed sources itself (PLAN.md §53.9 answer 14).

| File | What it is |
|---|---|
| `rehearse.sh` | The whole rehearsal: release 2.0.0 (commit 13948ec) checked out beside the repository and its own `make db-gate`; `populate_2_0_0.py`; this release's migrations (0026 to 0028) and roles; `verify_2_1_1.py before`; the rule loader as the deploy runs it; `verify_2_1_1.py after`; the loader a second time (it must write nothing); the grant checks and the version 2 schema tests. Drops and recreates only the database named (default `estimator_upgrade`). |
| `populate_2_0_0.py` | Seven synthetic estimates made through the **2.0.0 API**, calculated on the rule set that release seeded (`v2.0.0`: Solution Architect scope labels, no `ratioRoles.bands`). |
| `verify_2_1_1.py` | `before`: the runs and rule sets as 2.0.0 left them, after the migrations. `after`: v2.1.0 is active, is the rules of the sources and was published by the deploy with the ruling's change note; v2.0.0 is as it was published; no draft is left; frozen and archived runs are byte for byte the same; the open revisions were recalculated and their weeks, hours and revenue equal QA's independent calculation (`handoff_v2/qa/refined/independent_shared_roles.py`); the estimate with no build hours shows no full estimate (G4); Calculate and the export work at once; a library line takes the role Developer on the estimate. |
| `rehearsal_output.txt` | The output of the run recorded in BUILD_LOG.md ("Release 2.1.1"). |

Not rehearsed here: the Cloud Build pipeline, the gate job as Terraform runs it, and the database
roles as Cloud SQL holds them. The rehearsal runs the loader as the local superuser; in the cloud the
gate job runs it as its own database user, which owns the schema, as `repair_line_resolutions`
already writes estimate data there.
