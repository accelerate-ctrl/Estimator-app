# Release 2.1.0: the upgrade rehearsed (2026-11-18)

The upgrade of RUNBOOK.md §2b, run end to end on a scratch database. Nothing here deploys or
publishes to any environment; the Admin Console steps are driven through the application's own
endpoints against the scratch database.

| File | What it is |
|---|---|
| `rehearse.sh` | The whole rehearsal: release 2.0.0 (commit 13948ec) checked out beside the repository and its own `make db-gate`; `populate_2_0_0.py`; this release's migrations (0026 to 0028), roles and rule loader over the result; `verify_2_1_0.py`. Drops and recreates only the database named (default `estimator_upgrade`). |
| `populate_2_0_0.py` | Seven synthetic estimates made through the **2.0.0 API**, calculated on the rule set that release seeded (`v2.0.0`: Solution Architect scope labels, no `ratioRoles.bands`). |
| `verify_2_1_0.py` | The runbook's steps and their checks, through this release's API: what 2.0.0 stored is intact; everything loads; Calculate and the recalculation command are refused with `RULES_NEED_PUBLISHING`; Edit as draft drops the retired setting and lacks only the bands; publish recalculates the open revisions and lists the one a gate holds; frozen and archived runs are byte for byte the same; the old rule set is as published; a library line of a 2.0.0 estimate takes the role Developer on the estimate after the publish and enters the build lane, the library unchanged. |
| `rehearsal_output.txt` | The output of the run recorded in BUILD_LOG.md ("Release 2.1.0"): every check passed. |

Not rehearsed here: the Cloud Build pipeline, the gate job as Terraform runs it, and the database
roles as Cloud SQL holds them (rehearsed for 2.0.0 in `handoff_v2/qa/deploy_rehearsal/`; the gate
job's script is unchanged by this release apart from the two migrations), and the clicks in the
Admin Console screen itself (the endpoints behind them are what was driven).
