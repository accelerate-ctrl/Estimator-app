# QA review of P4 (`e183be1`) and P5 (`11d06a4`)

Reviewer: QA, 2026-11-18. Reviewed as committed, in a detached copy of `11d06a4` outside the
repository, against PLAN §52.4, §52.5, §52.7, §52.10 row 1, §52.11, §52.16, §53.4 P4/P5, document
10 §4.10 and the coordinator's rulings. Databases used: `estimator_qa` (fresh `make db-gate` at
`11d06a4`: passed, 26 migrations, 3 rejections, 1 acceptance) and a second scratch database
`estimator_qa2` for the destructive checks. `estimator` was not touched. No application code was
edited, nothing committed. Probe scripts were kept in the scratch copy only.

Severities: **blocker** (must be settled before the release), **should fix**, **note**.

## Summary

| # | Severity | Finding | Where |
|---|---|---|---|
| B1 | **blocker** (ruling not yet built) | An open revision that fails a gate after being calculated on the current rules still shows its full estimate and its price (builder's decision 2). Confirmed | `estimates.py:386–396`, `:553` |
| B2 | **blocker** (§52.11) | The export of a withdrawn open revision still carries the old full estimate: Summary, Phases, Staffing, Lines traced, with revenue | `exports.py:712` |
| S1 | should fix | A withdrawn revision's payload still serves `latest_run.total_weeks` and `overall_size` of the withdrawn estimate | `estimates.py` `_revision_payload` |
| S2 | should fix | A row adjusted to zero in every week loses its entry in the stored fact record (rule, branch, parameters); only its hours and revenue survive, under `adjustments` | `adjustments.py:93` |
| S3 | should fix | My Estimates returns one price, always with contingency, and no `include_contingency`; §52.7 asks for the estimate "as saved" | `estimates.py:483–557` |
| N1 | note | The frozen guard on `staffing_adjustment` can be switched off by the application role itself (`SET LOCAL estimate.allow_frozen_write = 'on'`), as on `estimate_line` since 0022 | `0026_refined_estimate.sql:63` |
| N2 | note | Both margins plus revenue give the cost back to anyone, to about a basis point | ruling §52.7 |
| N3 | note | A Calculate refused by G5 rolls back the settings it carried | `calculation.py:358–372` |
| N4 | note | `row_key` may be empty; `ACCEPTED(4)` is matched without a word boundary | `0026`, `db/check_validation.py:89` |
| N5 | note | `validate` on a never-calculated revision always lists G5 in `blocking` | `calculation.py:320` |

Everything else asked for was checked and is as approved: the migration, the reversed validation
check, the five gates, the one hours figure, the arithmetic of the adjustments, the visibility of
cost, the withdrawal on superseded versions, the publish, and the adopted test changes.

## P4: migration 0026

**What changed in the catalog** (`pg_dump -s` of a database migrated through 0025, then through
0026; `diff`): the two jsonb columns and their comments on `calculation_result`;
`include_contingency boolean DEFAULT false NOT NULL` and its comment on `estimate_revision`; the
table `staffing_adjustment` with its two CHECKs, its primary key `(revision_id, row_key, week_no)`,
its foreign key `ON DELETE CASCADE`, its trigger and trigger function, its comment and four
grants; and **one removal**, `line_override_needs_reason`. Nothing else differs (127 diff lines,
all of the above). `handoff/database/schema.sql` and `db/migrate.py` are unchanged between
`32e169d` and `11d06a4`; `migrate.py` still asserts that `0001` is byte-identical to the schema
of record, and it ran.

**Idempotence.** The file applied a second and a third time with `psql -v ON_ERROR_STOP=1`: exit 0
both times, the schema dump unchanged (the only diff is pg_dump's random `\restrict` token), and
`migrate.py` afterwards reports "0 applied, 26 already in place".

**The frozen-revision trigger**, every statement as `estimator_app` on a revision in each status:

| Status | insert | update hours | update key | move to another revision | upsert | delete | truncate |
|---|---|---|---|---|---|---|---|
| DRAFT, CALCULATED | ok | ok | ok | refused | ok | ok | no privilege |
| SUBMITTED, APPROVED, SUPERSEDED | refused | refused | refused | refused | refused | refused | no privilege |

Every refusal carries the constraint name `revision_is_frozen`. Moving an adjustment to another
revision is refused in every status, also between two editable revisions.

**Constraints**: hours −0.01 refused, 0 accepted, 99,999,999.99 accepted, 100,000,000 out of range
(numeric(10,2)), 5.005 stored as 5.01; week 0 and −1 refused; a duplicate cell refused by the
primary key; an unknown revision refused by the foreign key; deleting the whole estimate removes
its adjustments (5 → 0). `lanes` and `fact_record` of a stored run cannot be updated
(`run_output_is_immutable`). An hours override without a reason is saved.

**Grants**: `staffing_adjustment` has exactly the grants of `estimate_line`, `estimate_revision`
and `calculation_result`: `estimator_app` and `estimator_superuser` SELECT, INSERT, UPDATE, DELETE;
`estimator_readonly` and `estimator_sync` SELECT.

**N1.** `estimator_app` can run `SET LOCAL estimate.allow_frozen_write = 'on'` and then delete a
frozen revision's adjustment (done: `ok(1)`). The trigger takes the exemption from a session
setting any role may set. It is the 0022 mechanism for the whole-estimate delete, copied as the
migration says, so it is not new; the database's guarantee is "the application does not do this",
not "it cannot".

**N4.** No CHECK keeps `row_key` non-empty. An empty key matches no row, is dropped at the next
Calculate and reported, so it is harmless.

### The reversed validation check

- `git diff 32e169d 11d06a4 -- handoff/database/validation.sql`: nine changed lines, all in
  section B: its heading and check 4. Nothing else in the file changed.
- **It fails the gate when the database refuses the override.** On `estimator_qa2`, migrated to
  0026, I put the constraint back (`ALTER TABLE … ADD CONSTRAINT line_override_needs_reason …`),
  then ran `make bootstrap`, `make seed`, `make validate`:

  ```
  NOTICE:  PASS(1) … PASS(2) … PASS(3) …
  NOTICE:  FAIL: an hours override without a reason was refused: new row … violates check constraint "line_override_needs_reason"
  validation output FAILED the gate:
    - a check of section B did not behave as required (FAIL notice present) …
    - expected the acceptance notices [4] …, saw ACCEPTED notices []
  make: exit 2
  ```
- `db/check_validation.py`, `section_b_problems` on crafted output:

  | Output | Result |
  |---|---|
  | PASS(1..3) and ACCEPTED(4) | passes |
  | no ACCEPTED(4) | fails |
  | the old format: PASS(1..4), no ACCEPTED | fails (twice: a fourth rejection, no acceptance) |
  | PASS(1..4) and ACCEPTED(4) | fails |
  | a FAIL notice | fails |
  | PASS(2) missing | fails |
  | an extra ACCEPTED(3) | fails |
  | V2PASS(4) present (the other script's notices) | passes, correctly |
  | `NOTACCEPTED(4)` in place of `ACCEPTED(4)` | **passes** (N4: no word boundary; `validation.sql` prints no such text) |

## P5

### Gates (§52.4)

Each built as a synthetic revision through the API (lines the API refuses to save were written to
the table, as an incomplete import row would be). For every failing case: Calculate answers 409
`ESTIMATE_GATES_FAILED` with the five gates listed; Try answers the same 409; validate answers 200
with the failing gates in `blocking`; **the six run-output tables have the same row counts before
and after**; the revision payload has no full estimate. The one correction then gives 200.

| Case | Gates failing | Problem codes |
|---|---|---|
| a line with no role | G1 | NO_ROLE |
| a line with 0 hours; a line with 0.004 h (stored 0.00) | G1 | NO_HOURS |
| a custom line named " new ", "Unnamed Item", "NEW", "unnamed  item", "" | G1 | PLACEHOLDER_NAME |
| a custom line named "New feature" | none | — |
| a custom Change Management line with a blank platform | G1 only | NO_PLATFORM (not G3: it is not a build line) |
| a role "Tester" | G2 | UNMAPPED_ROLE |
| a role "developer " (case and trailing space) | none | — |
| scope lines "Solution Architect" and "architect" | none; rows `sa|Financial Services Cloud`, `sa|Data Cloud` | — |
| a build line on "nCino" | G3 | UNKNOWN_PLATFORM |
| a build line on the alias "fsc" | none | — |
| a custom build line with a blank platform | G1 and G3 | NO_PLATFORM, BLANK_PLATFORM |
| Change Management hours only | G4 | NO_BUILD_HOURS |
| three of the four settings; no settings | G5 | SETTINGS_NOT_CHOSEN |
| all four, then a second Calculate with none | none (as ruled) | — |
| `overall_size` sent to Calculate | 422 | — |
| a new revision of a calculated estimate, Calculate with no settings | G5 | — |

A library line with a blank platform could not be built: the table accepts only `GSIM` and
`CUSTOM`, and a GSIM line takes its platform from the library.

**N3.** The refused three-setting Calculate leaves the revision's settings as they were (the
request's transaction is rolled back). The estimator must send them again. Consistent, worth
knowing for the screen.
**N5.** validate on a revision that was never calculated lists G5 in `blocking` whatever else is
true, because only a Calculate can meet it. Correct by the rule; the screen should not present G5
as something to fix on the lines.

### One hours figure (§52.10 row 1)

Developer 97.56 × 4.10 (399.996, stored 400.00) and Consultant 33.33 × 1.37 (45.6621, stored 45.66):

| Path | Size | Build hours | Staffed hours | Revenue with contingency |
|---|---|---|---|---|
| Calculate | Medium | 445.66 | 2,040 | 489,300.00 |
| Try changes (no change) | Medium | 445.66 | 2,040 | 489,300.00 |
| publish preview (`after`) | — | — | 2,040 | 489,300.00, delta 0 on every figure |
| validate | no gate failing; engine check LANE_SHORTFALL, the same as Calculate | | | |

Identical. 399.996 is Medium everywhere (it used to preview Small).

### Staffing adjustments (§52.16), worked by hand

The worked estimate of `refined_estimates.py` (2,320 h, 527,625, cost 199,635, Medium risk),
adjustments written to the table:

| Adjustment | By hand |
|---|---|
| Project Manager, weeks 1–3 to 10 (rule 20) | −30 h; row 350 h, revenue 350 × 255 = 89,250; cost −30 × 90 = −2,700 |
| Offshore QA, week 5 to 45 (rule 20) | +25 h; row 325 h, revenue 325 × 85 = 27,625; cost +25 × 30 = +750 |
| Technical Director, all 19 weeks to 0 | −95 h; −28,025 revenue; −12,350 cost; the row leaves the plan |
| Project Manager, week 25 (the project has 19) | not applied |
| `sa|Nope`, week 2 | not applied |

By hand: staffed 2,320 − 30 + 25 − 95 = **2,220**; revenue 527,625 − 7,650 + 2,125 − 28,025 =
**494,075**; cost 199,635 − 2,700 + 750 − 12,350 = **185,335**; contingency 5 % = **24,703.75**;
with contingency **518,778.75**; margin (518,778.75 − 185,335) ÷ 518,778.75 = **0.6427**; margin
before contingency (494,075 − 185,335) ÷ 494,075 = **0.6249**.

The application: 2,220; 494,075.00; cost 185,335.00; 24,703.75; 518,778.75; 0.6427; 0.6249.
**Equal on every figure.** Also:
- rows: `pm` 350 h, 89,250, weeks 10, 10, 10, 20 …; `qa` 325 h, 27,625, week 5 = 45; no `td` row;
- line trace: Σ staffed 2,220.000000, Σ revenue 494,075.000000, Σ cost 185,335.000000; weekly grid
  2,220.00; Σ rows 2,220 / 494,075 / 185,335. The reconciliation holds;
- the two adjustments with no cell are returned in `dropped_adjustments` with `WEEK_NOT_IN_PLAN`
  and `ROW_NOT_IN_PLAN` and are deleted from the table; the 23 others stay;
- checks `STAFFING_ADJUSTED` and `ADJUSTED_ABOVE_WEEKLY_MAXIMUM` are raised;
- the stored fact record keeps the rule's figures: the `pm` entry still says 380 h at 20 a week,
  and `adjustments.rows` holds the rule's hours, revenue, cost and weekly vector of `pm`, `qa` and
  `td`, with `rule_totals` 2,320 / 527,625 / 554,006.25 / cost 199,635;
- **cleared**: after deleting the adjustments and calculating again, rows, totals, lines, phases
  and derived values equal the first run exactly, and `adjustments` is null;
- **input hash**: writing an adjustment makes the stored run stale at once; the hash of the
  adjusted run differs from the first; after clearing it is the first hash again. An estimate
  without adjustments has the hash it always had (`snapshot.py` adds the key only when there are
  adjustments).

**S2.** For the zeroed `td` row the stored `fact_record.rows` has no entry at all
(`adjustments.py:93` drops entries of rows that left the plan). Its rule, branch and parameters
are lost from the run; only its figures remain under `adjustments.rows.td.rule`. §52.16 asks the
description to name each adjusted row and §52.11 that "the rule's figures for the same rows are in
the fact record of that run". P8 will need the entry to say why the rule had staffed the row.
Keep the entry, marked as adjusted out.

### Visibility (§52.7 as ruled)

Every key whose name contains "cost", in each payload, for each viewer (an estimate with one
adjustment, so `adjustments` and `fact_record.adjustments` are populated):

| Viewer | calculate | revision | try | list | estimate | validate |
|---|---|---|---|---|---|---|
| plain estimator | none | none | none | none | none | none |
| MARGIN_VIEWER, ADMIN | `rows.cost`, `rows.cost_rate`, `lines.cost`, `totals.cost`, and `cost` under `adjustments` (`difference`, `rule_totals`, `rows.*.rule`, `rows.*.adjusted`) and under `fact_record.adjustments` | the same | the same under `current` and `tried` | none | none | none |

Both margins (`totals.margin`, `totals.margin_before_contingency`) reach all three, in calculate,
revision and try (and their deltas). The only "rate" keys a plain estimator receives are
`bill_rate`, the lanes' `full_time_rate` and `part_time_rate` (hours a week) and version names.
`lanes` and the engine's fact record hold no cost. As ruled.

**N2.** With revenue and a margin to four decimals, cost = revenue × (1 − margin) to within about
0.005 % of revenue (here ±25 on 494,075). That is the owner's decision of §52.7, not a defect; the
restriction now protects the cost **rates** and the per-row costs, not the total.

### Withdrawal and publish (§52.4, §52.11)

Three revisions: one passing with two adjustments (week 2 and week 19), one made to fail G2 after
its Calculate, one frozen (SUPERSEDED). A rule set with one week less after go-live (18 weeks) was
previewed, then published.

- **The preview wrote nothing**: row counts and md5 checksums of the six run-output tables
  unchanged. It lists the failing revision (`skipped_gates` 1, `failing: [G2]`) and the adjustment
  that will be dropped.
- **The publish**: `recalculated` 1, `skipped_gates` 1, the failing revision named, the dropped
  adjustment (`pm`, week 19, `WEEK_NOT_IN_PLAN`) listed. Run-output rows grew by exactly one run
  (runs 4 → 5, results 4 → 5, phases 32 → 40, staffing rows 32 → 40, lines 8 → 10), and **the rows
  of the four earlier runs are byte-identical** (checksums over those runs before and after).
- The passing revision is on the new version, 18 weeks, its week-2 adjustment applied (20, 30,
  20 …); in the table only the week-2 adjustment remains.
- The failing revision: `full_estimate` null, `full_estimate_withdrawn.code = RULES_SUPERSEDED`,
  no run on the new version; My Estimates shows `revenue_with_contingency: null`,
  `full_estimate_withdrawn: true`.
- The frozen revision keeps its full estimate, unchanged, on the old version.

### B1. blocker: decision 2 as built today (for the coordinator's ruling to be applied)

A revision calculated on the **current** rules, then given a line the gates refuse:

```
GET /api/revisions/{id}   full_estimate: served (stale: true)   full_estimate_withdrawn: null   gates failing: [G2]
GET /api/estimates        revenue_with_contingency: 554006.25   full_estimate_withdrawn: false   calculation_stale: true
```

So today the stale run and its price are shown, with the gates listed beside them. The rule in
`estimates.py:388–396` withdraws only on a version mismatch, and the list at `:553` only on
`rules_outdated`. For the ruling ("an open revision that currently fails a gate shows no full
estimate, reason `GATES_FAILED`") both places need the gate result, which `_revision_payload`
already computes (`gate_results`); the list does not evaluate gates today.

### B2. blocker: the export of a withdrawn revision still carries the full estimate

§52.11: "Its earlier full estimate is withdrawn from Results, My Estimates, **the export** and the
connector". `exports.py:712` writes the full estimate whenever a run matches the lines' input
hash; it does not ask whether the run is on the versions in force. Reproduced: a revision with a
custom "Architect" line, calculated; a rule set published without "Architect" among the Solution
Architect labels, so the revision fails G2 and is skipped; its lines are unchanged, so its hash
still matches.

```
revision payload   full_estimate: null, withdrawn RULES_SUPERSEDED
POST …/export      201, calculated: true
workbook sheets    Full Estimate, Summary, Phases, Staffing, Lines traced
  Summary:  Staffed hours, Total weeks, Revenue, Contingency (5.00 % for Medium risk), Revenue with contingency
  Staffing: Revenue, Revenue by week, Revenue with 5.00 % contingency
```

The same will hold for B1's case once it is withdrawn on screen, unless the export shares the
rule. P10 rewrites the export; whichever package owns it, the acceptance row "one that fails shows
no price anywhere" is not met at `11d06a4`. (When the gate fails because a line was edited, the
hash no longer matches and the export already prints the saved lines only; the leak needs a gate
that fails with the lines unchanged, which a rule-set publish can cause.)

### S1. should fix: figures of the withdrawn estimate left in the revision payload

For the same withdrawn revision the payload still has `latest_run.total_weeks: 19` and
`overall_size: "Medium"`. §52.4: "no timeline"; §52.5: "Size is shown only once a calculation has
derived it". Both are figures of the estimate that was withdrawn.

### S3. should fix (or assign): My Estimates and the saved tick

The list row carries `revenue_with_contingency` and no `include_contingency` and no revenue
without contingency. §52.7: "My Estimates shows the estimate as saved: with contingency when it
was saved ticked, without when it was not." No endpoint sets `include_contingency` yet either
(it is always false). If this is P7's, it should be written there; at P5 the list shows the price
with contingency for an estimate saved unticked.

### The Calculate call sites moved to `conftest.calculate`

`git diff e183be1 11d06a4 -- backend/tests`, 28 modified files. 95 changed lines are the helper
substitution and nothing else (compared after normalising the call). The other hunks, all read:

| File | Change | Verdict |
|---|---|---|
| most files | the import of `calculate` | — |
| `test_calculation.py` | validate's `blocking` on a never-calculated revision: `[]` → `["G5"]` | justified (G5) |
| `test_mcp_catalogue_walk.py` | the connector's first calculation carries the four settings | justified |
| `test_rules_need_publishing.py` | a run on superseded rules: "still served" → withdrawn, `RULES_SUPERSEDED` | justified (§52.11) |
| `test_v2_api.py` API-007 | G-UNK is now refused by G2 and G3, no run written; after correcting the two lines it calculates and reports the lane shortfall | justified (D25); stronger than before |
| `test_v2_api.py` API-008 | validate on G-UNK lists G2, G3, G5 and runs no engine check; a passing scope's checks equal Calculate's | justified |
| `test_v2_api_try_clear.py` | Try before any run is refused (G5); added | justified |
| `test_v2_visibility.py` | `margin_before_contingency` no longer a cost key; both margins asserted for a plain estimator (0.6064) | justified (ruling) |

No expected figure changed. The helper sends the settings the revision already holds, so a test
that is not about settings calculates on the values it used before; it does not swallow a status
code (every caller still asserts on the response), and when the caller may not read the revision
it sends nothing, so the refusal under test is Calculate's own. What it does hide, by design, is
G5: none of the 26 files now exercises a first Calculate without settings; `test_gates.py` does.

## The whole backend suite

In the copy of `11d06a4`, on `estimator_qa` (fresh `make db-gate` first: passed):

```
$ cd backend && PGHOST=localhost PGPORT=5432 PGUSER=postgres PGPASSWORD=pg PGDATABASE=estimator_qa \
    ../.venv/bin/python -m pytest -q
1872 passed, 1 skipped in 575.69s
```

The same counts as the builder's P5 run. My probe scripts are not named `test_*` and were not
collected.

## What I did not check

- The connector (`mcp/tools.py`) beyond the fact that its tools call the same routes; Analytics
  (whether it still counts open revisions whose run is withdrawn); the Admin Console's runs page.
- The recalculation job `recalculate_open.py` by running it (read only; it uses the same
  `split_by_gates`).
- A rate-card publish (only a rule-set publish was run).
- Concurrency: an adjustment written while a Calculate is in flight.
- The screens, the OpenAPI document, and the documents changed in P4/P5.
- REJECTED revisions in the trigger matrix (the trigger treats every status but DRAFT and
  CALCULATED alike; five statuses were run).
- Excel. Nothing here needed it.
