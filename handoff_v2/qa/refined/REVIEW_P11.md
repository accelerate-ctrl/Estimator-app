# Final QA pass: release 2.1.0 (commit 84eb490; final head a979dbc)

Reviewed in a detached copy of `84eb490`, database `estimator_qa`. The final head `a979dbc` differs from it only in
`e2e/tests/qa_lt01.spec.ts`, the artefacts under `handoff_v2/qa/run`, screenshots and BUILD_LOG.md (no application,
database or backend test file), so items 1 to 3 and the backend steps of item 4 hold for it; the frontend build and
the browser suite were run on `a979dbc` itself. No builder file edited. 2026-11-18, time-boxed.
Scripts: `probes/p10b/upg200_seed.py` and `upg200_check.py` (the upgrade), `probes/qa_probe_p10b.py`,
`probes/qa_probe_p10.py` + `probes/p10/step_ab.py` (engine and export on a fresh database).

## Verdict: GO. Items 1 to 3 pass; every step of the CI-order run passes.

## 1. The upgrade path (U1 of REVIEW_P10B.md): closed

Database built by release 2.0.0's own gate (commit 13948ec, rule set v2.0.0 without `ratioRoles.bands`, with the
Solution Architect scope labels). Three estimates committed through the 2.0.0 API, my own inputs:
H7 (Marketing Cloud Developer 160 + Solution Architect 400; 1,030 h / 258,350 on 2.0.0), E1 (Financial Services
Cloud Developer 320 + Consultant 160; 1,315 h / 298,275), and one never calculated. Then RUNBOOK.md §2b:

| Step | Result |
|---|---|
| 1 gate job (migrate, roles, rule loader, grants, schema tests, run by hand in that order) | `applied 0026…`, `applied 0027…`, `migrations complete: 2 applied`; `rule set v2.0.0: already loaded`; the WARNING about `ratioRoles.bands`; 29 grant checks; `v2 schema tests passed: all checks true, 14 rejections fired`. As written. |
| 2 the window | `healthz` 2.1.0. Calculate and Try: 409 `RULES_NEED_PUBLISHING` on all three, with the sentence the runbook quotes. H7 and E1: no full estimate, `RULES_SUPERSEDED` with the reason; My Estimates: no price, no weeks. Export: 201, nine sheets, `calculated: false`, no revenue or staffed figure, "No full estimate is exported: …". The never-calculated one: unchanged. Runs written: 0. |
| 3 Edit as draft | 201; no scope labels in the draft; one failure, `ratioRoles.bands` "Field required". Publish at this point: 422 `RULES_INVALID`. |
| 4 the bands `[10, 20, 40]`, Save draft | no failure. |
| 5 Preview impact, Publish | preview and publish agree: recalculated 2, skipped_gates 0; nothing written by the preview; version `v2.1.0`, previous `v2.0.0`. |
| 6 a recalculated estimate | H7: 940 h, 219,550, 230,527.50 with contingency, check `UNMAPPED_ROLE`, shared roles 10 a week: exactly hand-worked case H7. E1: 2,320 h, 527,625: my independent figure. Thirteen checks. Calculate works again on the third estimate. Export of H7: calculated, 940 h, 219,550. |
| 8 nothing on the old rule set | `estimates_on_older_rules` 0. Runs: v2.0.0 USER 2 (kept), v2.1.0 RULE_PUBLISH 2, v2.1.0 USER 1. |

No step of §2b was found wrong, missing or out of order. Not exercised: the console by clicking (the same
endpoints were called directly; the change list the runbook describes in steps 3 and 4 was not read on screen),
the Cloud Build job itself, step 7 (a gate-held estimate: none in my set), the dry-run job of step 8, rollback
(the runbook says itself it is not rehearsed), frozen and archived estimates (covered by the builder's rehearsal,
which I did not rerun).

## 2. No regression on a fresh database

- Engine through the API against the files of record: 54 cases, 0 differences (rows, totals, margins, check
  codes, derived values, line trace); 26 not enterable through the API as written, as before.
- Gate probes as in REVIEW_P10B.md: unchanged results.
- 17 exports recalculated in LibreOffice: cached against recalculated 0 differences in 1,592 to 2,784 formulas a
  file, 0 error values, 0 against the application, 0 against my independent calculation.
- Plain estimator: "cost" in 0 parts of 10 files; no hidden sheet.
- Not rerun in this pass: the 94-workbook edit campaign (run on ee60c90; the export changed since only in
  `Check_NotCounted` and the Summary line under Total hours).

## 3. The P10b items

- F1 closed: document 13 §3 carries the figures of the files of record (G-LT01 1,810 / 437,220.00; G-D12a
  2,290 / 549,675.00; G-D12b 1,030 / 251,895.00) and says when it was brought in line.
- F2 closed: the Workspace shows "of which not in the estimate: N hours" under the scope total; the export's
  Summary says "N of them not in the estimate" beside Total hours.
- F3 closed: the Solution Architect sentence is added only when a line left out names that role (server,
  Workspace and export).
- `Check_NotCounted` closed: the sentence is built from the named cells (`Lbl_*`, `Name_SA`, `SA_Pct`). It adds
  SUMPRODUCT, a function every Excel version has.
- Isolation gate: migrations 0026 and 0027 are allowed by exact object names (two tables changed, the
  adjustments table with its key, one function, one trigger); no wildcard.

## 4. The full run, in the order of `.github/workflows/ci.yml`

| Step | Commit | Result |
|---|---|---|
| migration 0001 identical to the schema of record | 84eb490 | identical |
| `make db-gate` (on `estimator_qa`) | 84eb490 | PASSED on a fresh database |
| backend suite | 84eb490 | 2,395 passed, 1 skipped |
| `make openapi-check` | 84eb490 | matches |
| `make offering-gates` | 84eb490 | exit 0 (contract, relationship, isolation, traceability, alignment, line sync) |
| `db/measure_budgets.py` | 84eb490 | exit 0; every budget "ok" (publish recalculating 500 open revisions 7.0 s of 60 s) |
| frontend `tsc --noEmit`, `vite build` | a979dbc | clean, built |
| browser suite, every specification, on `make db-fresh migrate bootstrap seed` | a979dbc | 83 passed |

Differences from CI: database `estimator_qa` instead of `estimator`; no `npm ci` or browser install (the installed
modules were used); `make offering-gates` builds and drops its own scratch database `estimator_isolation_gate`.

## 5. The LT-01 walk (`e2e/tests/qa_lt01.spec.ts`) and the artefacts under `handoff_v2/qa/run` (a979dbc)

- The change to the specification is faithful; nothing is weakened. It adds: no factor is preselected, the
  proceed button is disabled until the four are chosen, 1,810 staffed hours, no revenue-with-contingency figure
  before the box is ticked and $437,220.00 after; it replaces $302,452.50 by $416,400.00 (headline) and by
  $437,220.00 on My Estimates (saved with the box ticked). 23 expectations became 28; none was removed without
  a replacement. The figures are those of my file of record for G-LT01.
- `LT-01 revision payload (estimator).json`: totals 390 / 266 / 1,810 h, 416,400, contingency 20,820, 437,220,
  margins 0.6059 and 0.6247; the 12 staffing rows equal the file of record week by week; 13 checks, only
  `UNMAPPED_ROLE` raised; no cost key anywhere in the payload.
- `LT-01 export.xlsx`: nine sheets; 1,936 formulas, cached against LibreOffice 0 differences; Summary 1,810 h,
  416,400, contingency ticked, 20,820, 437,220, margins as values; rows equal the file of record; no cost column,
  "cost" in 0 parts of the file.
- Observation: the payload names rule set `v2.2.0`, so the artefacts were taken on a database where the rule set
  had been published more than once (a fresh seed is `v2.0.0`, an upgraded one `v2.1.0`). The figures are right.

## Not checked

Real Excel (nobody has opened an export in it). The Admin Console and the Workspace by eye. Cloud Build, the
deployed service, rollback. The edit campaign on this commit.
