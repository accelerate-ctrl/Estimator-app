# QA probe scripts

The scripts QA ran for REVIEW_P4_P5.md, REVIEW_P6_P8.md and REVIEW_P9.md. They are evidence, not a
test suite: each prints what it found (`pytest -s`) and asserts little. They are deliberately not
named `test_*`, so the backend suite never collects them.

To run one, copy it beside the tests it borrows helpers from and name it on the command line:

    cp handoff_v2/qa/refined/probes/qa_probe_p7.py backend/tests/
    cd backend && PGDATABASE=estimator_qa ../.venv/bin/python -m pytest -q -s tests/qa_probe_p7.py
    (qa_probe_p8.py also needs QA_OUT=<a directory> for the description dumps)

    cp handoff_v2/qa/refined/probes/qa_network.spec.ts e2e/tests/
    cd e2e && PGDATABASE=estimator_qa npx playwright test tests/qa_network.spec.ts

Every test runs in a transaction that is rolled back (the backend ones) or on synthetic estimates
(the browser one). Use a database of your own; never `estimator`.

## P10 (the formula export)

- `qa_probe_p10.py`: copy into `backend/tests/`, run with `QA_OUT=<dir>`; writes 17 exports and their figures.
- `qa_probe_p10_i1.py`: copy into `backend/tests/`; times the to_confirm lookup on a large event log (rolled back).
- `p10/xl.py`, `step_ab.py`, `step_c.py` + `cases_c.py`, `step_d.py`: run from one directory with `QA_SCRATCH=<dir holding x/>`; they need LibreOffice (`soffice`).

## P12 (the role chosen on an estimate line)

- `p12/qa_probe_p12.py`: copy into `backend/tests/` (it imports `qa_probe_p10b.py`, copy that too); `QA_OUT=<dir>`; the four API
  paths, revision copy, frozen refusal, gsim.scope_item checksum, snapshot, refusals, events, a plain estimator; expected figures
  are hand-worked H11, H12, H13. `QA_ROLE_FIELD` names the request field (default `role`).
- `p12/p12_export_check.py <QA_OUT>`: the H11 exports recalculated in LibreOffice against H11; Scope's role columns; "Counts as"
  typed as Consultant against H12; no cost for a plain estimator.
- `p12/p12_isolation_check.py <repo>`: every object of migration 0028 named exactly in the isolation gate, no pattern.
- `p12/upg200_seed_p12.py` (on 2.0.0), then the gate-job steps, `p10b/upg200_check.py` (the publish), then
  `p12/upg200_p12_after.py`: the upgrade from 2.0.0 through 0028.
