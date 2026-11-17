# QA review of P2 (`b4a8361`) and P3 (`32e169d`)

Reviewer: QA, 2026-11-17. Reviewed against PLAN §52.3, §52.6, §52.10, §53.4 P2/P3, document 11 as
amended, CLAUDE.md, and the coordinator's rulings of 2026-11-17. No application code was edited.
Severities: **blocker** (must be settled before the release), **should fix**, **note**.

Everything below was run against the tree at `32e169d` plus the two regenerated expected files.
The whole-suite run was made on a separate database, `estimator_qa` (§8).

## Summary

| # | Severity | Finding | Where |
|---|---|---|---|
| R1 | **blocker (release order)** | An active rule set published before the bands makes the engine raise `KeyError: 'bands'`. Between deploying this code and publishing the bands through the Admin Console, every Calculate, Try changes and rate-card publish fails | `backend/app/engine/core.py:85` |
| R2 | should fix | A JSON `true` in a numeric parameter passes validation and makes the engine raise. §52.12 "no rule set that passes can raise in the engine" is not met as worded | `backend/app/rule_params.py` (model and `validate`) |
| R3 | should fix | `validate` itself raises (HTTP 500, not 422) on a numeric string, `NaN` or `Infinity` | `backend/app/rule_params.py:296–330` |
| R4 | should fix | The loader says "already loaded" whatever `shared_role_bands.json` holds; the bands file's checksum is kept only in free text | `seed/load_estimating_rules.py:226–236` |
| R5 | note (owner) | No rule of record bounds the length of a project. P1 = 0.01 is valid and gives 125,000 to 1,500,000 weeks | — |
| R6 | note | The fact record of a Solution Architect row carries a share figure when no share applied | `backend/app/engine/core.py:202` |
| R7 | note | Drivers are listed in lane order, the `Row` comment says line order | `backend/app/engine/staffing.py:34`, `core.py:104` |
| R8 | note | Unused imports left in `staffing.py` | `backend/app/engine/staffing.py:8–9` |
| R9 | note | Line figures can now be compared exactly; the tests still allow 1e-4 h and 0.01 | `backend/tests/engine_cases.py`, `refined_support.py` |
| R10 | note | `parity.py` reports every shared row as a difference (Task 3) | `handoff_v2/qa/parity/parity.py:142–178` |

No blocker was found in the rule itself: the shared roles, D12, `RATIO_CAPPED`, the matching and the
validation rules are as approved and as ruled. No expected number was changed and no assertion
was weakened in the adopted tests.

## 1. Task 1: EC-21 and document 11 §10

**Resolved. The engine was right; my file was wrong for that rule.** My first expected files held
each line's exact share rounded for display (my assumption A9). Document 11 §10 quantises each
share to 6 decimals and gives each row's residual to the driver with the most hours. I implemented
§10 in `independent_shared_roles.py` from the text of §10 (I did not open `engine/trace.py`).

- Check of the implementation: with **today's** rule it reproduces the line figures of the
  pre-refinement edge file (`git show 3002397:handoff_v2/qa/edge_cases/expected.json`) **exactly at
  6 decimals in 47 of 47 cases**, EC-21's 300 lines included. That file followed §10. The
  pre-refinement golden file did not (it held exact shares to 2 decimals of money); it is
  reproduced within the tolerances of document 13.
- What changed in the two regenerated files, against the files committed in `3002397`:

  | File | Derived, phases, rows, totals, checks | Lines changed | Largest change in hours | Largest in money |
  |---|---|---|---|---|
  | golden (23 cases, 113 lines) | **0 differences** | 87 lines in 17 cases | 0.000004 (G-LT01-HIGH L5) | 0.004985 (G-T08 L2) |
  | edge (47 cases, 405 lines) | **0 differences** | 333 lines in 13 cases | 0.000135 (EC-21 L123) | 0.004974 (EC-21 L137) |

  The money changes are the third to sixth decimals that the earlier file had rounded away. EC-21
  L123 is now 192.722029, the engine's figure. No row and no total changed, so there is no finding.
- Files written: `handoff_v2/tests/v2_golden_expected.json` and
  `handoff_v2/qa/edge_cases/expected.json` (`make_expected.py --write-record`), equal to
  `v2_golden_expected.refined.json` and `edge_expected.refined.json`. Line money is now written at
  6 decimals in both, since §10 produces it at 6 decimals.
- The edge file again carries `row_key`, `role_key`, `seq`, `cmHours`, `daHours`, `excludedHours`,
  `platform` as written and `normalized_platform`, all from my calculation, and its checks as
  objects with `code` and `lines`. **Not reproduced: the free-text `text` of a check**, which was
  prose from `workbook_rules.py`; no test reads it.
- After the regeneration the engine equals both files **exactly** on every line: 535 lines in 79
  cases (golden, edge, hand), staffed hours, revenue and cost, with no tolerance.

```
$ cd backend && PG…=estimator ../.venv/bin/python -m pytest -q tests/test_engine_golden.py \
    tests/test_engine_edge_cases.py tests/test_engine_params.py tests/test_refined_engine.py
336 passed in 5.46s
$ cd handoff_v2/qa/refined && python make_expected.py --check     → OK (checks 1 to 8)
```

## 2. The engine (P3)

**Hard-coded numbers: none.** `backend/app/engine/*.py` holds no numeric literal other than 0 and 1
(`test_engine_no_constants.py` passes; read by hand as well). The bands are read at `core.py:85`
from `params["ratioRoles"]["bands"]`; `nearest_band` (`staffing.py:106`) walks whatever list it is
given.

**The old base is gone.** `ratio_row` no longer exists. The only divisions by a span left are
Change Management (`staffing.py:141`, `core.py:232`) and the scoped side of D12 (`core.py:209`),
both of which are meant to keep the workbook's formula. No dead branch.

**Spans and conditions**, read at `core.py:176–227` and confirmed by 500 random scopes against the
independent calculation (`test_the_engine_equals_the_independent_calculation`, passing):

| Role | Base | Span | Condition | Verdict |
|---|---|---|---|---|
| Project Manager, Business Analyst | all lanes | 1 → end | load > 0, pct > 0 | as approved |
| Solution Architect | the platform's lanes | 1 → end | not MuleSoft on the key; platform hours > 0 and ≥ P10 | as approved |
| Offshore QA | all lanes | Build start → end | role tier ≥ 2 | as approved |
| Data Architect, MuleSoft | MuleSoft Developer lane | Build start → end | that lane exists | as approved |

**D12** (`core.py:208–219`): share by the bands, scoped by Band, the larger wins, "Scoped hours"
when scoped ≥ share, a row for scoped lines with no lane. As ruled.
**RATIO_CAPPED** (`staffing.py:125`): raised when pct × load is above the highest band. As ruled.
**A project of 0 weeks** (`core.py:192`): no Solution Architect row, no exception. As ruled.

### R1. blocker (release order): a rule set without bands makes the engine raise

```
>>> run(lines, deal, params_without_bands, rates)
KeyError: 'bands'                      # core.py:85
>>> run(lines, deal, {…"bands": []}, rates)
IndexError: list index out of range    # staffing.py:110
```

On a database that already holds `v2.0.0`, the loader leaves the active rule set as it is (by
design: a published version is never edited), so the active rule set has no bands until an
Administrator publishes a new version. In that window Calculate, Try changes, validate, and a
rate-card publish (which recalculates on the active rules) all reach `core.py:85`. Nothing in
`backend/app/modules/calculation.py` at `32e169d` guards it (`grep -n bands` returns nothing).
`test_v2_publish.py::test_a_rule_set_published_before_the_bands…` covers the draft and the publish
of the new rules only.

This is not a defect of the rule; it is the order of P11. Either the release publishes the bands
in the same step as the deployment, or the calculation refuses with a named error ("the active
rule set has no shared-role bands; publish them") instead of a 500. To be decided before P11, and
tested either way.

### R6. note: a share figure in the facts of a row that took no share

`core.py:202` writes `"share": sa_pct * plat_load` and `weekly_build_load` into the inputs of every
Solution Architect entry, also when the platform is not eligible (branch `scoped_only`, for
example a MuleSoft platform with a scoped line, or a platform under P10). `share_weekly` is 0
there, so the numbers are not wrong, but §52.8 asks that "no entry names a rule or a branch that
did not apply". P8's templates must key on the branch, not on the presence of `share`.

### R7, R8. notes

- `Row.drivers` is commented "in line order (D15)" (`staffing.py:34`); the shared and fixed rows
  receive `build_lines` in lane order (`core.py:104`): G-LT01's Project Manager lists
  `L4, L5, L1, L2, L3, L6, L7`. Nothing depends on the order (§10 breaks ties on hours and
  `line_no`), and the set equals the independent calculation's in all 79 cases. The fact record
  shows that order to the description.
- `staffing.py:8–9` still imports `POOL_CM`, `POOL_DA`, `ceil`, `floor`… of which `POOL_CM`,
  `POOL_DA`, `ceil`, `tier` and `COMPLEXITIES` are unused.

## 3. The fact record

Checked on all 79 cases (23 golden, 47 edge, 9 hand): 1,185 derived entries and 642 row entries,
each recomputed from my independent calculation, not from the engine.

- Every derived value has exactly one entry (`build_hours`, `size`, `role_tier`, `builders`,
  `sprints`, the eight `phase:<key>`, `total_weeks`, `contingency`), and every staffed row has
  exactly one, in row order; none for a row that is not staffed. **0 missing, 0 extra.**
- Every `params` value equals the rule set's value at that path. **0 differences.**
- Every number in `inputs` that my calculation also produces equals it: build hours, lanes count,
  largest lane, tier, builders, sprints, each phase's weeks, start and end, total weeks and the sum
  of the phase weeks, the contingency percentage; for each row its hours, headcount, first week,
  last week of its first segment and weekly hours; for a shared row its load, percentage and share,
  and weekly = nearest band of the share; for a D12 row the scoped hours, the scoped weekly, the
  share weekly and the branch against the row type; for a build row the scoped hours, full-time
  headcount, remainder, part-time rate and weeks, allocated, variance, weekly load and post-build
  hours; for Change Management and the assessment their scoped hours. **0 differences.**
- The only difference found is the order of `lines` on 43 entries (R7).

Not checked: the `branch` names beyond D12 (there is no independent list of them), and the fact
record against the description, which does not exist yet (P8).

## 4. The adopted tests against my drafts, line by line

`diff handoff_v2/qa/refined/test_drafts/<file> backend/tests/<file>`:

| File | Difference | Verdict |
|---|---|---|
| `refined_support.py` | paths found from the repository root; the QA folder put on `sys.path` | justified (the file moved) |
| `refined_support.py` | `GOLDEN_EXPECTED` reads the file of record; `GOLDEN_EXPECTED_QA` added | justified (my assumption E1) |
| `test_refined_engine.py` | import order | justified |
| `test_refined_engine.py` | added `test_the_file_of_record_is_the_independent_file` | justified; it is a stronger guard |
| `test_refined_engine.py` | added section 8: five tests (0-week project, canonical platform of the MuleSoft row, no truncation, the six fields of a fact entry, a held share in the facts) | justified by rulings 3, 4 and 8; all additions |
| `test_refined_validation.py:113` | "P5 below P1" reached by P1 = 40.01, not P5 = 39.99 | justified by ruling 2 (the top band 40 may not exceed P5) |
| `test_refined_validation.py:238` | "two values" and "four values" are no longer refusals; `[8, 20, 50]` and `[10, 20, 40, 80]` are refused for a top band above P5 | justified by ruling 2 |
| `test_refined_validation.py:255` | accepted bands: `[8, 20, 40]` in place of `[8, 20, 50]`; `[10]`, `[10, 20]`, `[5, 10, 20, 40]` added | justified by ruling 2 |

Nothing else differs: no expected number changed, no assertion removed or loosened.

The three existing tests the builder edited:

- `test_engine_params.py`. Recomputed with my calculation (which rows move when one parameter moves):

  | Case as edited | Rows the test expects to move | Independent result | Verdict |
  |---|---|---|---|
  | G-T01, P3 = 1 | the Consultant part-time row | the same | correct |
  | G-D12b, P4 = 10 | `sa|Data Cloud` | the same | correct |
  | G-T02, P5 = 15 | both build rows, `pm`, `ba`, `sa|FSC`, `qa` | the same | correct |
  | G-T02, P8 = 0.5 | `pm` | the same | correct |
  | G-T02, bands = 10 / 30 / 40 and 5 / 15 / 25 | `pm`, `ba`, `sa|FSC`, `qa` | the same | correct |

  The three replaced cases were replaced for a reason: on the refined rule G-T02 with P3 = 1 or
  P4 = 10 moves **no** row, and P8 = 0.30 gives 18, still 20. Not a weakening.
- `test_v2_api.py`, `test_v2_visibility.py`: LT-01 is 1,880 staffed hours, revenue 435,650,
  457,432.50 with contingency, cost 171,460, margins 0.625169 → 0.6252 and 0.606427 → 0.6064 in my
  independent file (G-LT01). The edited figures are these. Correct.

## 5. Validation (P2)

Each rule of §52.10 row 2 and §52.6 rows 1–2 is present and refuses its value; the bands follow
ruling 2 (one or more, strictly ascending, positive, 2 decimals, top ≤ P5); an alias as the MuleSoft
label is refused (ruling 3). `test_refined_validation.py`: all passing, including 1,500 random
rule sets × scopes with no exception in the engine.

Attempts to get an invalid rule set accepted, or a valid one to raise (script in the session;
`validate(params, rates=…, gsim_platforms=…, gsim_roles=…)` then `run`):

### R2. should fix: a boolean is a number to the validation and not to the engine

```
time.sprintLengthWeeks = true      → ACCEPTED; engine: decimal.InvalidOperation (ConversionSyntax)
phases.goLiveWeeks = true          → ACCEPTED; engine: InvalidOperation
ratioRoles.projectManagerPct = true→ ACCEPTED; engine: InvalidOperation
builderLadder[0].maxSprints = true → ACCEPTED; engine: InvalidOperation
ratioRoles.bands = [true]          → refused (the only strict field)
```

Pydantic's `float` and `int` accept `true`; `validate` skips booleans (`rule_params.py:287`); the
engine does `Decimal(str(True))`. Reachable through `PUT /api/admin/estimating/rules/draft` with a
hand-written body, not through the screen. It predates P2 for most leaves, but §52.12 now states
the property for every accepted rule set. The fix is the one already used for the bands
(`Field(strict=True)`) on every numeric field.

### R3. should fix: `validate` raises instead of refusing

```
time.hoursPerFteWeek = "40"   → TypeError: '<=' not supported between 'str' and 'int'
rounding.step = "5"           → TypeError
builderLadder[0].builders="1" → TypeError
time.sprintLengthWeeks = NaN  → ValueError: cannot convert float NaN to integer
phases.goLiveWeeks = NaN      → ValueError;   = Infinity → OverflowError
time.hoursPerFteWeek = Infinity, bands = [Infinity] → decimal.InvalidOperation
```

Same cause (lax coercion accepts the text "40", and nothing asks for a finite number), same fix,
plus "finite". The API answers 500 where 422 `RULES_INVALID` is documented. Nothing invalid is
accepted here. (`NaN` in P1, a percentage, a fixed-role value or a band is refused, by accident of
`NaN != NaN`.)

Tried and correctly handled: a fractional ladder sprint, an alias equal to another platform's key,
an alias spelled as its own platform with capitals (refused as not lower-case), P17 > P18, an empty
MuleSoft label, a step above the maximum (valid, engine runs), Change Management share 2 (valid),
an empty list of Solution Architect labels (valid, engine runs), every phase 0 (valid, engine runs).

### R5. note for the owner: nothing bounds the length of a project

Confirmed: `time.hoursPerFteWeek = 0.01` with `rounding = 0.01 / 0.01 / 0.01` and `bands = [0.01]`
is valid (P5 ≤ P1 and top band ≤ P5 force the others down with it).

```
 300 h → 5,000 sprints, 15,009 weeks, 0.0 s        10,000 h → 500,009 weeks, 4.1 s (engine alone)
2,500 h → 41,667 sprints, 125,009 weeks, 0.7 s     one open rung, 10,000 h → 1,500,009 weeks, 12.1 s
```

The same length is reached without touching P1: `phases.postGoLiveWeeks = 20000` or
`time.sprintLengthWeeks = 5000` are valid. A stored run writes one `role_allocation` row per row
and week, so the cost is in the database, not in these timings.

**What the rules of record justify:** nothing. The workbook has 52 week columns (README!A32), but
the application goes past them on purpose (edge case EC with 65 weeks is "engine-only", and
document 11 §5 says "The engine has none" for the platform limit). §52.10 row 2 lists lower bounds
only. An upper bound on P2, on the phase weeks, or a floor on P1 would be a new rule and needs the
owner. I do not propose a number.

## 6. `estimating_admin._save_rules_draft` (`estimating_admin.py:422–450`)

The change: when there is no draft and the request carries no parameters, the copy of the active
rule set is stored as a DRAFT even if it fails validation.

- **Can it be saved with content?** No. Any request that carries `params` is validated as before
  (`copy_of_active` is false). A `PUT` with no `params` while a draft exists re-validates the
  stored draft and is refused if it is invalid.
- **Can it be published?** No. `_publish_rules` validates the stored draft unconditionally
  (`estimating_admin.py:275–277`), preview included, before anything is recalculated.
- **Can it reach the engine?** Not through a publish or its preview, for the same reason.
- The bypass is not limited to "a rule was added": any active set that no longer validates (a
  library role renamed, a rate removed from the card) can also be opened as a draft. That is the
  same situation and the same safeguards; I see no way from it to a saved-as-valid or published
  invalid rule set.
- `PUT` with no `params` and no draft now also creates the copy (it used to be refused when
  invalid). Harmless, but it is a second door to the same room; `POST` is the documented one.

Verdict: acceptable. Covered by `test_a_rule_set_published_before_the_bands…`.

## 7. The seed

- **CLAUDE.md** ("the v2 seeds come only from `handoff/sources/estimating/` (checksummed) via
  `seed/load_estimating_rules.py`"): met. `shared_role_bands.json` is in that folder, listed in
  `SHA256SUMS.txt` (`149f8d54…`, recomputed and equal), read by the loader, no value typed in code.
- **`seed/verify_sources.py`** checks every listed file, so an edited bands file with an unchanged
  `SHA256SUMS.txt` stops the gate. Met.
- `source_sha256` stays the workbook's. Consistent with "the workbook is not changed", and it keeps
  the idempotence key stable.

### R4. should fix: a changed bands file goes unnoticed by the loader

`load_rule_set` (`seed/load_estimating_rules.py:226–236`) compares only the workbook's digest with
the stored `source_sha256`. If the bands file and its line in `SHA256SUMS.txt` are both changed
(a legitimate new decision), `verify_sources.py` passes, the loader prints
`rule set v2.0.0: already loaded`, and the database keeps the old bands with no word about it.
The same message is printed for a database whose `v2.0.0` has **no** bands at all (R1). The bands
digest lives only inside the free-text `change_note`.

The behaviour (never rewrite a published version) is right; the silence is the defect. The loader
can compare `params.ratioRoles.bands` of the stored row with the file and say, without aborting,
"v2.0.0 holds bands X (or none); the file holds Y; publish a new version through the Admin
Console". That would also announce R1 at deployment.

## 8. The whole backend suite

On my own database, built fresh at `32e169d` (25 migrations) with the two regenerated expected
files in the tree:

```
$ make db-gate PGDATABASE=estimator_qa
PHASE 0 GATE: PASSED on a fresh database           (v2 schema tests: all checks true, 13 rejections)
$ cd backend && PGHOST=localhost PGPORT=5432 PGUSER=postgres PGPASSWORD=pg PGDATABASE=estimator_qa \
    ../.venv/bin/python -m pytest -q
1608 passed, 1 skipped in 614.26s
```

The builder's P3 run was 1,607 passed, 1 failed (EC-21), 1 skipped; EC-21 now passes.

Two earlier attempts are not results and are recorded only so that nobody reads them as such:
- a run on the shared database `estimator` collided with a `make db-gate` there (the database
  was rebuilt under the tests). I stopped that run. One orphaned backend of it (pid 4504 at the
  time, a search query) may have held up the gate's `validation.sql`; I was not permitted to cancel
  it. The cluster has been restarted since, so it is gone.
- a run while the PostgreSQL cluster was down after the session restart (905 passed, 703 connection
  errors). I started the cluster (`pg_ctlcluster 16 main start`); nothing else was changed.

## 9. Task 3: `handoff_v2/qa/parity/parity.py`

`parity.py` compares the **engine** with the workbook; `workbook_proof.py` compares the **expected
files** with the workbook and imports no application code. Since the engine is tested to equal the
expected files exactly, the proof supersedes parity for the question "do the workbook-governed
figures still come from the workbook". Parity remains the only direct engine-to-workbook run, so I
would keep it, restricted. The smallest change (not applied), all inside `compare`:

```python
SHARED = {"Project Manager", "Business Analyst Consultant", "Solution Architect", "Offshore QA Engineer"}

def governed(role, platform):          # PLAN 52.3: rows the workbook still governs
    return role not in SHARED and not (role == "Data Architect" and platform != "Migration Assessment")

    wb_rows = sorted(… for r in wb["rows"] if governed(r["role"], canon_label(r["platform"])))
    en_rows = sorted(… for r in eng.rows   if governed(r.staffing_role, r.platform_scope))
```

and replace the four comparisons of totals (`staffed`, `revenue`, `contingency`, `price`), which
contain the shared rows, by the sums over the governed rows on both sides
(`sum(r[3] for r in wb_rows)` against `sum(r[3] for r in en_rows)`, the same for revenue). The
derived values, the phases and `LANE_SHORTFALL` stay as they are. The header should then say:
"From PLAN §52.3 the shared roles (Calc rows 77–86) are the application's and are not compared
here; `handoff_v2/qa/refined/workbook_proof.py` proves the same rows from the expected files and
adds the lane table and the weekly build load." `PARITY.md` must be regenerated with it.

## 10. What I did not check

- The console screen (`EstimatingRules.tsx`) and the documents changed in P2/P3 beyond document 11.
- The API paths of R1 end to end (the engine error is shown; the absence of a guard is from reading
  `calculation.py` at `32e169d`, a file the builder is changing).
- R2 and R3 through HTTP: shown on `rule_params.validate` and the engine directly.
- Excel: every workbook figure here is LibreOffice's.
