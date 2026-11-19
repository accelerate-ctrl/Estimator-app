# Release 2.1.1 QA probes

- `run_gate.sh <commit> <worktree>`: the db-gate job's own script of that commit (extracted from
  `infra/modules/estimator/main.tf`), run as `csql_admin` on a second local cluster (port 5433): NOSUPERUSER, CREATEROLE,
  CREATEDB, member of `cloudsqlsuperuser`, owner of the database, as Cloud SQL's `postgres` is. Needs
  `/tmp/.../qa/gate_<commit>.sh` extracted first (see REVIEW_2_1_1.md for the commands).
- `build200.sh`: a release 2.0.0 database built by 2.0.0's gate as `csql_admin`, populated through the 2.0.0 API as the API
  user (`estimator-api@x.iam`, holding `estimator_app`).
- `devpath.sh`: Development's path: 2.0.0 with estimates and a NEW-row worksheet import, a steward approval, 2.1.0's gate
  (v2.0.0 stays active), the window on 2.1.0, 2.1.1's gate, a second 2.1.1 deploy.
- `import_200.py`, `check_dev_window.py`, `check_open_estimates.py`, `export_new.py`: the API checks those scripts run.
- `qa_probe_v211.py`: copy into `backend/tests/`; the synthetic worksheet (odd headers, NEW rows, blank hours, total rows,
  an unknown role and platform), its import, its figures against the independent calculation, G4 and G5.
