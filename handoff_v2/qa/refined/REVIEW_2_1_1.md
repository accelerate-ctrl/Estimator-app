# Review of hotfix release 2.1.1 (commits 4ea50df and 87c04c4, on origin/main 63ef7f7)

Reviewed in detached copies of `87c04c4` (2.1.1), `63ef7f7` (2.1.0 as deployed) and `13948ec` (2.0.0). Database
`estimator_qa` only: on the main cluster for the CI-order run, and on a second local cluster (port 5433) built to stand
for Cloud SQL. No builder file edited. 2026-11-19. Scripts: `probes/v211/`, `probes/whole_build.sh`.

## Verdict: GO. The deploy will work in Development.

One defect is outside the deploy path: the export still names a line imported by 2.0.0 "NEW" (D1). The fix is two
lines and could go in the same push, but it is not needed for the deploy to work.

## 1. The deploy-time publish on Cloud SQL (decisive): it publishes and recalculates

**Set-up.** A second PostgreSQL 16 cluster with:
- `csql_admin`: LOGIN, **NOSUPERUSER**, CREATEROLE, CREATEDB, member of a `cloudsqlsuperuser` role, and owner of
  database `estimator_qa`, as Cloud SQL's `postgres` is;
- the API user `estimator-api@x.iam` and the jobs user `estimator-jobs@x.iam`, logins as Terraform makes them.

**How each gate was run.** Each release's own db-gate script was taken from its `infra/modules/estimator/main.tf`,
unchanged except for the two user names, and run as `csql_admin` in a copy of that commit. The script runs migrate →
roles.sql → the two GRANTs → apply_db_users → verify_sources → loaders → **load_estimating_rules.py** →
repair_line_resolutions → sync check → ground_provenance → ANALYZE → the pristine-database validation. On PG16 a role's
non-superuser creator holds ADMIN on it but not SET, which is the situation RUNBOOK describes.

**The database.** Release 2.0.0's gate (13948ec) built it as `csql_admin` and passed. It was then populated through the
2.0.0 API as the API user (SET ROLE estimator_app), with:
- the rehearsal's estimates: two lanes; Solution Architect lines, custom and library; an adjusted library line; a
  superseded revision; Change Management only; archived; never calculated;
- my H7, E1, NEVER and LIB estimates;
- Development's case: a worksheet whose new-scope rows carry only "NEW" in the item column.

One platform link was then approved, as a steward would.

**Result of 2.1.1's gate (87c04c4) as `csql_admin`: exit 0.**

```
rule set v2.0.0: already loaded (...)
rule set v2.1.0 published from the sources: 7 open revisions recalculated, 1 skipped by the gates (2 frozen and 0 empty left as they are; previous v2.0.0: it has no ratioRoles.bands and it carries staffing.solutionArchitectScopeLabels, which the rules no longer have)
this database has been used (approvals, or Scope Items published or deleted); the fresh-database gate does not apply
```

- There is no `SET ROLE` on this path: the loader publishes and recalculates as the gate user, which owns the schema.
  No "permission denied" occurred. `repair_line_resolutions`, the sync check and `ground_provenance` also passed after it.
- Afterwards the API, as the API user through `estimator_app`, reads every estimate and calculates.
- **Every open full estimate equals my independent calculation:** 7 of 7 with 0 differences, and 8 of 8 on the
  Development path. Figures:

| Estimate | Staffed hours | Revenue | Matches |
|---|---|---|---|
| H7 | 940 | 219,550 | hand-worked H7 |
| E1, and "worked" | 2,320 | 527,625 | independent calculation |
| LIB (the 2.0.0 library SA line, D12 under 2.0.0: 1,030 h / 258,350) | 940 | 219,550 | H13 |
| architect lines | 940 | 219,550 | independent calculation |
| adjusted | 1,090 | 253,700 | independent calculation |
| revised, the open revision | 1,960 | 447,600 | independent calculation |

  The library SA line, chosen as Developer, Consultant and back to its library role, gives H11, H12 and H13 exactly.
- **Frozen and archived runs:** all 10 earlier runs and their staffing rows are byte for byte as before (md5 of every
  row). The superseded revision shows its v2.0.0 figures (1,120 h / 255,000).
- **A second deploy:** `rule set: nothing to publish (the active rule set is the rules of the sources)`, exit 0, and every
  run is byte for byte unchanged.

**Development's real state (2.1.0 code, v2.0.0 active).** This ran on the same Cloud SQL-like cluster:
- 2.1.0's gate (63ef7f7) printed the bands WARNING and published nothing.
- On 2.1.0, the NEW-row estimate shows "needs a name" on its four lines, and Calculate returns 409
  `RULES_NEED_PUBLISHING`, which reproduces Development.
- After 2.1.1's gate: `v2.1.0 published: 8 open revisions recalculated`. The three NEW lines that have a story read it
  as their name. The one with neither story nor description keeps "NEW" and is reported by G1, which now informs and
  does not block. Calculate returns 200: v2.1.0, 1,270 h, 295,100, equal to the independent calculation.
- A second deploy wrote nothing.

**What did not hold in my reproduction, and why it is not a 2.1.1 problem.** On a used database with *no approval*, the
gate's "pristine" heuristic runs the fresh-database validation.sql, and that fails ("empty at seed", "more than one row
returned by a subquery"). Release 2.0.0's own gate fails the same way on the same database (`gate200_rerun`).
Development deployed 2.1.0 with estimates in it, so it is not in that state.

**Fails closed.** The loader run with a Python that lacks the backend (system `python3`) aborts with "publishing them
needs the backend … run this loader with the backend's Python". The image's `python` has the backend installed.

## 2. Upgrade with no console step

Covered in 1 on the Cloud SQL-like cluster, and by `qa/release/rehearse.sh`, which passed with 16 PASS and 0 FAIL
(including "the second loader run wrote nothing"). No step in the Admin Console is needed or used.

## 3. Numbers only

`qa_probe_v211.py` passed **11 of 11** on a fresh 2.1.1 database. The synthetic worksheet has:
- the headers "Scope Item Name", "Resource Role", "Complexity", "Qty", "Hours per unit", "Total Hrs", "Story", "Item
  Description";
- NEW rows; blank hours; Total, "Subtotal - build" and "Grand total" rows; an empty row;
- an unknown role "Tester" and an unknown platform "nCino".

Results:
- It imports and calculates with no block. G1 and G3 fail and only inform.
- The checks list has 15 entries, including UNMAPPED_ROLE (41 h: Tester 25 and Solution Architect 16),
  UNKNOWN_PLATFORM (nCino) and INCOMPLETE_LINES (5 lines).
- Figures: 1,550 h and 348,500, equal row for row to the independent calculation on the role and hours of each line.
- G4 blocks (Change Management and an excluded line only). G5 blocks Calculate and Try changes.

Engine against the files of record through the API: **55 cases, 0 differences** (golden, edge, H1–H10; H11–H13 through
the P12 probe, 33 of 33). 28 cases cannot be entered as written, and are unchanged from 2.1.0:
- unknown platform or role refused at the line;
- G4 holds an estimate with no build lane;
- a chosen role, covered by the P12 probe.

## 4. Import

- Every row with an item, story or description became one line named by its item without the NEW marker, else its
  story, else its description: "Loan origination flow" (NEW + story), "Payment hub" ("NEW – Payment hub"), "Data load
  scripts" (description), the library item by its name, "Segment design", "Loan sync", "UAT scripts", "MC design",
  "Comms plan".
- A row marked "NEW" with nothing else keeps "NEW", and G1 reports it. Nothing is invented.
- Total, Subtotal and Grand total rows were skipped and listed in `rows_skipped`, each with "a total or subtotal row";
  the empty row was skipped and not listed.
- Hours come from the "Total Hrs" column, never from "Hours per unit" (row 1: 120, not 99).
- Observation (an approved rule of P6, not a 2.1.1 change): a row whose quantity is blank carries 0 hours, even with a
  total stated (row 3: 40 h). So does a library row with Level and quantity but no total (row 4). Both are listed as
  incomplete, and the line's `missing` says "hours" while the import's `incomplete_rows` says the blank is the
  quantity. Release 2.0.0 took a blank quantity as 1 and kept the 40 hours. Re-importing such a worksheet on 2.1.x gives
  fewer hours than 2.0.0 did, and the owner may want to know this. Lines already imported by 2.0.0 keep their hours.

## 5. Admin Console

`frontend/src/screens/console/EstimatingRules.tsx` differs from b513bf0 in exactly two lines: the draft blocks'
initial value and the read-only block display, now read through the nested-path `get`. They are identical to release
2.0.0 (13948ec). No other console file changed. The console's backend (`estimating_admin.py`, `rule_params.py`) carries
the 2.1 parameter model.

## 6. CI-order run on a fresh database (87c04c4)

| Step | Result |
|---|---|
| 0001 identical to the schema of record | identical |
| `make db-gate` | PASSED |
| backend suite | **2,522 passed, 0 skipped** |
| `make openapi-check` | matches |
| `make offering-gates` | all hard gates pass; sync confirmed |
| `db/measure_budgets.py` | 30 of 30 inside budget; v2 over budget: none |
| `tsc --noEmit`, `vite build` | clean, built |
| `make db-fresh migrate bootstrap seed`, `CI=true npx playwright test` (every spec) | **85 passed** |
| `handoff_v2/qa/export/recalc.py` | 9 of 9 |
| `qa/release/rehearse.sh` | 16 PASS, 0 FAIL |
| QA regression | engine 55 / 0 differences; P12 33/33; P13 text 14/14; 17 exports recalculated clean; 11 plain exports with no cost and no hidden sheet; isolation gate exact |

Differences from CI: database `estimator_qa`; no `npm ci` or browser install. The last block of `whole_build.sh` (my
2.1.0-era upgrade walk) does not apply to 2.1.1: it ran the loader with the system `python3`, which aborts as above.
The Cloud SQL-like run in 1 replaces it.

## Defects

**D1 (medium; not in the deploy path). The export names a 2.0.0 "NEW" line "NEW".** The application reads such a
line's story or description as its name (`name_used`, the Workspace, G1). The export's Scope sheet ("Scope Item") and
"Lines traced" still write `snap_template_name`.
- Reproduction: Development's case above, on 2.1.1, export: Scope `['NEW', 'NEW', 'NEW', 'NEW']`, Lines traced the same.
  The app shows "Loan origination flow", "Branch configuration", "NEW" (no story) and "Journey design".
- Fix: use `line_name.name_in_effect` for those two columns in `export_workbook.py`.

## Observations

- The archived 2.0.0 estimate's revision (status CALCULATED) shows "No full estimate … RULES_SUPERSEDED". Its run is
  kept byte for byte, as RUNBOOK says, but its figures are not shown and an archived estimate is not recalculated.
- The gate's pristine-database validation fails on any used database without an approval, on every release (see 1).

## Not checked

Cloud SQL itself (the reproduction is a local cluster with the same privileges, not the service); Cloud Build; the
deployed service; the screens by eye (only the browser suite); real Excel; rollback.
