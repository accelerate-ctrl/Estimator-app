# Review of release 2.1.2 (final head 8a27a68)

Reviewed in a detached copy of `8a27a68` on database `estimator_qa` (never `estimator`). No builder file edited.
2026-11-19. Run: `probes/whole_build.sh 8a27a68` (every step in sequence on a fresh database), then `export_check.py`
again after its expectation was corrected (below). 8a27a68 differs from b70f8fa only in the Workspace, the browser
tests and documents; b70f8fa's run gave the same backend results.

## Verdict: GO for shipping 2.1.2 without migration 0029

## Results

| Step | Result |
|---|---|
| 0001 identical to the schema of record | identical |
| `make db-gate` | PASSED on a fresh database |
| Engine against the files of record, through the API | 55 cases, 0 differences (28 not enterable as custom lines, as before) |
| P12 probe (role chosen on a library line, H11–H13) | 33 of 33 |
| P13 probe, cost for a plain estimator | 9 of 9 with no cost key or "cost" word in payload or export (the export now carries "margin" once, the approved margin) |
| P13 text check (T1–T4, O1–O4) | 14 of 14 |
| Isolation gate names 0028 exactly | OK |
| backend suite | **2,514 passed, 0 skipped** |
| `make openapi-check` | matches |
| `make offering-gates` | all hard gates pass; sync confirmed |
| **Export check** (`export_check/`, five estimates as plain estimator and Margin Viewer) | **10 of 10**: five sheets in 2.0.0's order and layout, no "Revenue/Cost by week" rows, every required cell a formula, figures equal to the independent calculation (cached and after a LibreOffice recalculation), (a) a line's hours +10 moves the Full Estimate total and Summary "Total hours", (b) a staffing week +5 moves its row total, week total, grand total, row and total revenue (and cost for a Margin Viewer), (c) the Include contingency cell moves Price; no cost anywhere in a plain estimator's file |
| v212 probe | zero hours 9 of 9, factors 15 of 15, owner's layout end to end 20 of 20 |
| **SDW corpus** (`check.py`, 36 workbooks, each imported twice and as a shuffled copy, with the `columns` readout and §54.10) | **36 of 36** |
| `db/measure_budgets.py` | 30 of 30 inside budget; v2 over budget: none |
| `tsc --noEmit`, `vite build` | clean, built |
| `make db-fresh migrate bootstrap seed`, `CI=true npx playwright test` (every spec) | **85 passed** |
| `handoff_v2/qa/export/recalc.py` | 5 of 5 |
| `qa/release/rehearse.sh` | 16 PASS, 0 FAIL |

## The points of the brief

1. **Corpus.** All 36 workbooks pass with the owner's rulings: a library line is named by its template, its Scope Item
   Label is in `story_name` (only where it differs), `deal_assumptions` is the Assumptions cell then
   "Scope Item Description: …" (only where it differs from the library's), adjusted hours only where they differ; a custom
   line is named by its label, with the per-unit base = hours ÷ quantity; grouping columns and Boundary # are not used;
   every core column's readout says where it lands. Before the decline, with 0029 cherry-picked onto 1934307, family A
   passed 14 of 14 (moot now).
2. **Numbers only.** The files of record: 0 differences. The owner's layout (A01, formulas without cached values) imports
   with each line's worksheet hours and calculates to 1,730 h / 401,700, equal to the independent calculation.
3. **Factors (8a27a68).** Both "Proceed to full estimate →" buttons are back, as in b513bf0 (top `proceed-top`, bottom
   `calculate`, each disabled with no lines, each opening the pop-up); only the pop-up's "Calculate full estimate"
   calculates, disabled until all four are chosen, with nothing preselected on a revision never calculated (a calculated
   revision opens on its saved four, which b513bf0 also did, there with defaults). The server refuses Calculate with no
   factors or one of four (409, G5), Try changes without them, and PUT settings alone; My Estimates does not ask.
4. **Zero hours.** A 0-hour line lists nothing missing, passes G1, calculates, is not in INCOMPLETE_LINES, and reads 0 in
   the export; a library line adjusted to 0 is complete; an imported explicit 0 is complete and a blank hours cell lists
   "hours" as information, never blocking (the ruling; at 1934307 a blank read as 0, fixed in b7728d6).

## The (c) correction (settled with the coordinator)

My first expectation for (c) set Contingency to 0 and Revenue with contingency to revenue when the cell says "No" (the
reading of P10's export). The application itself reports both whether or not the box is ticked
(`full_estimate.py`) and Results hides the two cards when unticked rather than showing 0; only Price and the margin with
contingency follow the tick. The workbook does the same (Contingency = revenue × the % cell, Revenue with contingency =
revenue + contingency, Price = IF(Include = "Yes", revenue with contingency, revenue), the margin with contingency blank
unless Yes). `make_expected.py` is corrected to that and the check passes 10 of 10.

## Observations

- The description is appended under the fixed text "Scope Item Description:" (§54.10), the owner's column name, even
  when the worksheet heads that column otherwise ("Item Description" in A04): accepted by §54.10, noted.
- My run script had put the QA probes after `measure_budgets.py`, which publishes and fills the database, so the
  owner-layout probe compared against a changed rule set (1,970 h) on b70f8fa; on a fresh database it is exact. The
  script now runs them before.
- No defect found.

## Files changed by QA in this review

The corpus to the rulings (no "Worksheet label" or "Worksheet description" anywhere); `check.py` matching readout
entries by `table_header_row` and refusing `estimator`; the old probes pointed at the five sheets or retired (README);
`export_check/` with the corrected (c).

## Not checked

Real Excel; the screens by eye (the browser suite and the code only); Cloud Build and the deployed service.
