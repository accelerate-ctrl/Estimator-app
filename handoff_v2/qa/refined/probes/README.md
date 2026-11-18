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
