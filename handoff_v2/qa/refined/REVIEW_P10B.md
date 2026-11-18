# Review of P10b (commits f3b3211 and ee60c90)

Reviewed in a detached copy of `ee60c90`, on database `estimator_qa`. No builder file edited. 2026-11-18.
Scripts (mine): `probes/qa_probe_p10b.py` (engine through the API against the files of record, gate G2, the
notice, migration 0027), `probes/qa_probe_p10b_g5.py` (the four factors on the server), `probes/p10b/upg_*.py`
(the upgrade path), `probes/qa_probe_p10.py` + `probes/p10/*` (the export, as in REVIEW_P10.md).

## Verdict

No blocker in the calculation or in the export. One finding needs a decision before any database that already
holds a published rule set is upgraded (U1). Three small defects (documentation and wording).

## Findings

**U1 (decision needed; defect against the stated expectation). After the upgrade the application calculates on
the old published rule set; it does not refuse.** Reproduction: database built at `5ba3b38` (migrations to 0026,
rule set v2.0.0 published with `staffing.solutionArchitectScopeLabels` and `ratioRoles.bands`), two estimates
committed by the old code (one calculated, with a 60 h Solution Architect scope line); then `make migrate` at
`ee60c90` (0027 applied, nothing else) and the new code:
- the application starts, lists and opens both estimates; the stored full estimate is shown as it was, not
  marked outdated or withdrawn (`rules_outdated` false);
- `POST /calculate` returns 200 on v2.0.0 for both; no `RULES_NEED_PUBLISHING`. `rules_need_publishing` only
  asks whether `ratioRoles.bands` exists; the left-over `solutionArchitectScopeLabels` is ignored;
- the recalculated estimate now carries `UNMAPPED_ROLE` for the 60 hours (figures unchanged in this case only
  because the share had won: 2,320 h, 527,625).
So the same published version, v2.0.0, gives different results before and after the deployment for any estimate
with a Solution Architect or Architect scope line (G-LT01: 1,880 h / 435,650 before, 1,810 h / 416,400 after),
and a stored estimate calculated under D12 stays on screen with no sign that the rules changed. Either refuse
(as for a set without bands) until an Administrator publishes a set without the labels, or accept it and say so
in PLAN and the release note; in both cases stored D12 results need a marker (withdrawn or outdated). A fresh
`db-gate` is not affected: the seed no longer carries the key.

**F1 (low, documents).** `handoff_v2/docs/13_V2_ACCEPTANCE_TESTS.md` §3 still lists the figures of before:
G-LT01 and G-MS03 1,880 / 457,432.50, G-LT01-OFF, -NEAR, -HIGH, G-D12a 2,370 / 572,775.00 "MATCH with D12 off",
G-D12b 1,110 / 274,995.00. The files of record say 1,810 / 437,220 (G-LT01), 2,290 / 549,675 (G-D12a),
1,030 / 251,895 (G-D12b). The acceptance spec itself is right (1,810 and 416,400).

**F2 (low, wording).** The Workspace bar "SCOPE TOTAL", and "Total hours" on the export's Summary, include the
hours that are not in the estimate, and the figure itself does not say so (P1: 480 shown, 160 of them left out).
The notice bar and the line notices stand beside it on the Workspace, and the Summary has the "Scope hours not
in the estimate" row, so the information is on the page; the total alone can still be misread as the estimated
scope. Suggest "480 hrs, 160 not in the estimate".

**F3 (low).** The notice always explains the Solution Architect ("A Solution Architect is staffed from the
platform's build hours (25 % …)") even when the only excluded role is another one (the library's "Architect").
True, but the sentence about the excluded role itself would be clearer.

Observations
- Migration 0025's check on `full_estimate_line.route` still allows `pool:sa|…`. Nothing in `backend/app`,
  `seed` or `db` can write it any more (the route was removed from `engine/route.py`; grep finds no writer);
  only direct SQL could. A historical migration is rightly not edited.
- Migration 0027 leaves `to_confirm` NULL on existing lines, so a line imported with a blank Level under the
  event-log marker of the P6 fixes loses that marker on upgrade. No released database has such lines.
- The adjusting-factors pop-up opens prefilled with the four values when this revision has been calculated
  before (gate G5 already passed); with nothing preselected otherwise. "Apply and recalculate" in Try changes
  starts from the estimate's own four settings; an estimate exists only after the pop-up, so this is not a way
  round it. On the server: calculate with no body, with one of four, after `PUT settings` alone, `try`, and on a
  new revision all return 409 with G5 until the four are sent with the calculation.
- The row editor and the My Estimates note were not re-examined beyond the browser suite.

## What was checked

1. **Engine against the files of record.** Through the API, as MARGIN_VIEWER: 54 cases (golden, edge, the ten
   hand-worked) compared on every row (role, platform, type, weekly vector, hours, revenue, cost), the totals,
   both margins, check codes, derived values and the line trace: 0 differences. 26 cases cannot be entered
   through the API as written (unknown platform or role refused at the line, or a gate): those are covered by
   the builder's engine tests, which pass against my files of record. No D12 in `backend/app`, `frontend/src`,
   `seed`, the seed expectation, the export's Calc (no scoped columns; verified by recalculation), or the
   description; documents 08, 10, 11 state its removal. See F1.
2. **Gate G2.** Custom line "Solution Architect": 200, excluded, reported. Library item SI-MC-003 (Solution
   Architect): 200, excluded, reported. Only excluded lines (Solution Architect + Architect): 409, G4 fails, no
   project. Change Management + excluded, no build: 409 G4. A platform whose only lines are excluded
   (Marketing Cloud): no row for it, estimate produced. Role "Wizard" written to the table: 409 G2; through the
   API the line itself is refused (422 UNKNOWN_ROLE). `gsim.role` holds the six library roles.
3. **The notice.** Check `UNMAPPED_ROLE` on the revision payload (which the connector returns) and on the
   export's Summary and Calc: the hours, each line with its role and hours, why, and what to do. Description
   entry "Scope hours not in the estimate": lines, hours, "in no part of this estimate: not the build hours,
   the timeline, the staffing or the price", the rule and what would change it. The role names and the 25 % are
   read from the rule set (`not_counted.py`). In the export the sentence of `Check_NotCounted` is written as text at
   export, so it does not follow a role label or percentage changed on Parameters (the hours in it do). Each
   statement is true. Workspace line notice and bar: read in the code and exercised by REF-UI-10. See F2, F3.
4. **Migration 0027.** Fresh `db-gate` passes. Import with blank Level and quantity stores
   `{level, quantity}`; G1 fails; after deleting the estimate's events G1 still fails; `clear_override` leaves
   the list; a new revision copies it and its G1 fails; setting the Level to the value it already has clears
   `level`, then the quantity likewise clears the column, with no event written for the line; G1 then passes.
   The constraint refuses another member and an empty list. Upgrade from 0026 with existing lines: applied,
   lines NULL, the application reads and calculates them.
5. **Export.** 17 exports rebuilt (three with excluded Solution Architect or Architect lines): cached value
   against LibreOffice: 0 differences in 1,591 to 2,783 formulas per file; error values 0; against the
   application 0; against my independent calculation 0. Edit campaign: 94 edited workbooks; 90 compared with the
   engine's rules on the edited input are equal to the cent (one more is the lower-case role, not compared);
   3 differ and **all 3 are flagged by the workbook** (`Check_Weeks`, `Check_Lanes`, shown at the top of
   Summary and beside Staffed hours); 0 silent differences; no false flag on an in-capacity edit.
   D1: 26 spare weeks; beyond them the check names the week count. D2: a platform typed into a spare lane gets
   its Solution Architect row, equal to the engine (also MuleSoft added to a workbook that had none).
   D3: build hours with no lane are flagged with the hours; the spare lane cells now have list validation.
   D4: the block is titled as the application's checks at export. Excluded lines stay on Scope with
   "Excluded: …" beside them, a blank "Counts as", and are in no build total. A typed week cell, a rate, the
   contingency cell: exact. Plain estimator: "cost" occurs 0 times in any part of 10 files, no hidden sheet.
   Functions: the P10 list plus ABS, COUNTIF, COUNTIFS; no array or dynamic-array formula, no `_xlfn`, no
   external link. Still not opened in Excel.
6. **Factors pop-up.** See the observation; the browser suite (82 tests) passes on it.
7. **Upgrade path.** See U1.
8. **Suites at ee60c90.** `make db-gate PGDATABASE=estimator_qa`: passed. `make openapi-check`: matches.
   Backend: 2,388 passed, 1 skipped. Frontend: `tsc --noEmit` clean, `vite build` built. End to end
   (acceptance, analytics, refinement): 82 passed. The builder's `recalc.py`: 9 of 9 passed.

## Not checked

Real Excel. The Workspace notice, the row editor and the My Estimates note by eye (only through the browser
suite and the code). Publishing a new rule set on the upgraded database.
