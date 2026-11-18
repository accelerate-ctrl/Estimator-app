# Review of P12: the role chosen on a library line (commit 253f9bf)

Reviewed in a detached copy of `253f9bf` (local, on top of `7cdc2a2`), database `estimator_qa` only. No builder file
edited. 2026-11-18. Expected figures: hand-worked H11, H12, H13 (`hand_worked.md`, `hand_worked_cases.json`) and the
files of record, never the code under test. Scripts: `probes/p12/*`, `probes/qa_probe_p10b.py`, `probes/qa_probe_p10.py`,
`probes/p10/step_ab.py`.

## Verdict: GO for the final push

No blocker, no defect. Item 4 adds one QA test file (`backend/tests/test_qa_v7_rulings.py`); the skip it replaces
disappears once the builder deletes one table row and the conditional in `test_refined_validation.py` (below). That
is a hygiene change, not a condition of the push.

## 1. The P12 probes

`qa_probe_p12.py`: **33 of 33 passed** (fresh database at 253f9bf, as MARGIN_VIEWER unless said):
- Add a library Solution Architect item (SI-MC-003) with `role: "Developer"`: 201; stored `chosen_role` Developer,
  `snap_role` Solution Architect; payload `role_used` Developer. Adjusted to 400 h without a reason: 200.
- **H11** through the API: rows, totals, margins, check codes, derived values and line trace equal the hand-worked
  case (2,435 h; 554,075; 581,778.75; cost 214,010); no UNMAPPED_ROLE; every gate passes; no "not in the estimate"
  description entry.
- Changed later to Consultant: **H12** equal (2,200 h; 502,800; LANE_SHORTFALL). The same role again: no event.
- Back to the library role by name: `chosen_role` NULL; **H13** equal (= H7: 940 h; 219,550; UNMAPPED_ROLE).
- Every change logged `LINE_ROLE_CHOSEN` with the role in effect and the library role.
- Refusals: add with "Architect", and change to "Wizard", "Architect", "Solution Architect (D12 off)", "": all
  **422 `ROLE_NOT_OFFERED`**; the refused add wrote no line. Another estimator: refused.
- A new revision's copy carries `chosen_role` and calculates to H11. The superseded revision refuses a change with
  **409** (value unchanged) and refuses a new line.
- `gsim.scope_item`: the item's row and the whole table are byte for byte as before (md5 of every row), no
  `updated_at` moved. The line's `snap_*` columns are unchanged after every change.
- A plain estimator: H11's 2,435 h and 554,075, no cost in the payload.

`p12_export_check.py`: **OK**. H11 (MV and plain), H12 and H13 exports: cached against LibreOffice 0 differences in
1,643 to 1,829 formulas a file, 0 error values, rows and Summary equal to H11, H12, H13. Scope carries "Role" (the
library's: Solution Architect) and "Role used" (Developer, Consultant, Solution Architect); `Scope_Role` is the "Role
used" column, so "Hours by role" shows Developer 560 for H11; "Counts as" is Developer, Consultant, or blank and
excluded for H13. Typing "Counts as" = Consultant on line 2 of the H11 workbook: flagged by `Check_Lanes` until the
lane is typed in a spare Calc row, as the sheet says; with the lane, the recalculated workbook equals H12 row for row
(2,200 h, 502,800). Plain estimator: "cost" in no part of the file.

`p12_isolation_check.py`: **OK**. Migration 0028 alters `estimate.estimate_line` (column `chosen_role`, constraints
`line_chosen_role_fkey` → `gsim.role`, `line_chosen_role_on_a_library_line`) and `insight.estimate_event` (its
`estimate_event_event_type_check`, widened by `LINE_ROLE_CHOSEN`); it creates no table, index, function or trigger.
Both tables are named exactly in the isolation gate (constraints under their table); no pattern; nothing missing.

Upgrade, 2.0.0 → 2.1.0 through 0028 (`upg200_seed_p12.py` on 13948ec, the gate-job steps by hand,
`p10b/upg200_check.py`, `upg200_p12_after.py`):
- gate-job log as RUNBOOK §2b step 1 now states it: `applied 0026`, `0027`, `0028`, `migrations complete: 3
  applied`, the bands WARNING, 29 grant checks, `v2 schema tests passed: all checks true, 16 rejections fired`;
- the window: every calculate and try 409 `RULES_NEED_PUBLISHING`, every stored 2.0.0 full estimate withdrawn
  (`RULES_SUPERSEDED`), exports hold the saved lines only, 0 runs written; the publish recalculates 3, skips 0;
  H7 940 h / 219,550, E1 2,320 h / 527,625;
- every existing line has `chosen_role` NULL (7 lines); the 2.0.0 library SA line (1,030 h / 258,350 under D12)
  chosen Developer, Consultant and back to its library role gives H11, H12 and H13 exactly; `gsim.scope_item`
  unchanged.

## 2. Isolation gate

See above: exact names only, both tables 0028 touches, nothing missing.

## 3. No regression

- Engine through the API against the files of record: the 54 golden, edge and hand cases of before: 0 differences.
  (The probe also tried H11 and H12 as custom lines, which carry no chosen role, and so of course differ; the probe
  now leaves cases with a chosen role to `qa_probe_p12.py`.)
- 17 exports recalculated in LibreOffice: 0 cached-against-recalculated differences, 0 errors, 0 against the
  application, 0 against my independent calculation; plain estimator: "cost" in 0 parts of 10 files.

## 4. The skipped test

`test_refined_validation.py::test_an_extreme_rule_set_that_validation_accepts_runs_on_every_scope[bands above the
weekly maximum (V7)]` skips "when the validator refuses its rule set". That was right while V7 was open; it was
decided (bands ascending, positive, top not above P5; a rule set with every phase at 0 weeks is valid and the engine
must not raise). A skip is now the wrong expression, for two reasons: the row is not an "extreme valid" rule set but a
refusal, and the conditional would pass silently if validation stopped refusing it (and equally if it began wrongly
refusing the two phase-0 sets, which share the conditional).
- New file, mine: `backend/tests/test_qa_v7_rulings.py` (3 tests, pass): [50, 100, 400] is refused on
  `ratioRoles.bands` for the P5 reason; both phase-0 rule sets are accepted and the engine runs on every scope and
  both deals of the table.
- Needed from the builder (its file): delete the V7 row from `EXTREME_BUT_VALID` and empty `CONTESTED` (or delete the
  conditional). Then the suite has 0 skipped. My draft (`test_drafts/test_refined_validation.py`) is changed the same way.

## 5. Every CI step, in CI's order (253f9bf plus my test file)

| Step | Result |
|---|---|
| 0001 identical to the schema of record | identical |
| `make db-gate` | PHASE 0 GATE: PASSED on a fresh database |
| backend suite | 2,412 passed, 1 skipped (the V7 row above; 3 of the passed are my new file) |
| `make openapi-check` | matches |
| `make offering-gates` | exit 0, sync confirmed |
| `db/measure_budgets.py` | 30 of 30 interactions inside budget; v2 over budget: none |
| `tsc --noEmit`, `vite build` | clean, built |
| `make db-fresh migrate bootstrap seed`, `CI=true npx playwright test` (every specification) | 84 passed |

Differences from CI: database `estimator_qa` instead of `estimator`; no `npm ci` or browser install.

## Observations (no action needed)

- `role: null` in a PATCH is "not sent" (200, nothing changes); going back is done by naming the library role. The
  connector's tool description says so ("or the item's own role").
- On a custom line the same field sets the line's own role (`snap_role`), and `chosen_role` stays NULL, which the
  check `line_chosen_role_on_a_library_line` enforces.
- Analytics still read `snap_role`, as the owner asked.

## Not checked

Real Excel. The Workspace role chooser by eye (only through the browser suite, which passes, and the screenshot
`built-13-role-chosen-on-the-line.png`, not inspected by me). Cloud Build and the deployed service.
