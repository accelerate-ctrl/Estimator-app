# QA review of P6 (`f18197c`), P7 (`3546131`) and P8 (`09cdf19`)

Reviewer: QA, 2026-11-18. Reviewed as committed, in a detached copy of `09cdf19` outside the
repository, on `estimator_qa` rebuilt with `make db-gate` at that commit (passed). `estimator` was
not touched; no application code was edited; nothing committed. Every figure below comes from a
synthetic estimate built through the API in a transaction that was rolled back.

Severities: **blocker**, **should fix**, **note**. Sentences quoted from the description are the
application's, word for word.

## Summary

| # | Severity | Finding | Where |
|---|---|---|---|
| D1 | **blocker** (P8: a false sentence) | The description says UAT follows "the minimum for Discovery & Refinement". UAT follows Discovery's actual length. False whenever Discovery is longer than its minimum (6 sprints or more) | `describe.py:359–374` (`_late_phases`); the `phase:uat` fact reads `phases.discoveryMinWeeks` (`engine/core.py:318`) |
| D2 | should fix | A scoped role rounded up to the 5-hour minimum is described as its scoped hours "spread evenly", with no rounding and no staffed total: 28 h become 80 h, 100 h become 125 h | `describe.py` `_change_management`, `_scoped_architect` |
| D3 | should fix | "210 of the 200 scoped hours are staffed in Build"; a shortfall ("1,980 of the 2,000") is stated without the reason; no lane entry gives the weekly arithmetic or the post-build hours | `describe.py` `_lane` |
| D4 | should fix | Internal values in the text: "role tier 2", "complexity tier 2; size tier 2", "rung 1 of the builder ladder" | `describe.py` `_size`, `_builders`, `_qa_opening` |
| D5 | should fix | Nothing says why a role is absent: no Offshore QA and no Technical Director at Low, no Solution Architect for a platform under 80 h or for MuleSoft, no Data Architect for MuleSoft Consultant hours | `describe.py` `_roles` |
| I1 | **for the coordinator's ruling** | A blank Level or quantity is not filled at import (the line has 0 hours and G1 holds it), but Medium and 1 are already on the line, and one "clear the adjustment" makes it complete at Medium × quantity with no trace that nobody chose them | `imports.py:361–363`, `estimates.py` `clear_override` |
| I2 | for the coordinator's ruling | An unmatched row with a blank Level loses the hours and the quantity the worksheet does state | `imports.py:359` (`no_hours`) |
| I3 | note | A matched row's role cell is ignored without a word, also when it contradicts the library | `imports.py` `_blanks` |
| A1 | note (ruling asked) | A new revision copies neither the staffing adjustments nor the "Include contingency" tick | `estimates.py` create revision |
| A2 | note | `scope: "row"` covers only the weeks the rules staff; a phase or a single week can put hours where the rules left none | `calculation.py:493` |
| A3 | note | 5.005 hours is saved as 5.00 by the route and as 5.01 by the database | `calculation.py:583` |

Everything asked about P7 passed; P7 has no finding above "note".

## 1. The earlier findings, re-run with my own reproductions

| Finding | Before | At `09cdf19` |
|---|---|---|
| B1 a revision failing a gate after its Calculate | full estimate served, price in the list | `full_estimate: null`, `full_estimate_withdrawn.code: GATES_FAILED` with the five gates; list row: `price`, `revenue`, `revenue_with_contingency`, `total_weeks`, `staffed_hours` all null, `to_complete: true`, `gates_failing: ["G2"]`. **Fixed** |
| B2 the export of a revision withdrawn with unchanged lines | Summary, Phases and Staffing with revenue | `calculated: false`; Summary says "Working figures from the saved lines. No full estimate is exported: This estimate has no timeline, staffing plan or price until the points listed are completed: G2."; no revenue, weeks or staffed hours on any sheet. **Fixed** (the Phases, Staffing and Lines traced sheets still exist, empty) |
| S1 `latest_run.total_weeks`, `overall_size` of a withdrawn estimate | 19, "Medium" | both null. **Fixed** |
| S2 a row adjusted to zero loses its fact entry | no entry | the `td` entry is kept (branch `medium`, the rule's 5 h a week, 95 h) while the row is out of the plan. **Fixed** |
| S3 My Estimates as saved | one price with contingency | `price` follows the tick (527,625 unticked, 554,006.25 ticked), with `include_contingency`, `revenue`, `contingency`, `adjusted`. **Fixed** |
| N3 a Calculate refused by G5 loses its settings | lost | still not stored (the request is rolled back), now echoed in the refusal as `settings_received`. **Addressed as designed** |
| N4 | `NOTACCEPTED(4)` passed; empty `row_key` accepted | the checker now fails on `NOTACCEPTED(4)`. The table still accepts an empty `row_key` by direct insert; the routes refuse any row the rules did not produce, so it is unreachable through the application |

## 2. P6: lines and import

### What a worksheet row becomes

One worksheet, 19 rows, uploaded once. "Matched" is a row whose item is the library's
"Identity Resolution Ruleset - Accounts & Households" (tiers 8 / 16 / 40, role Consultant).

| Row | Line stored | Import says (`blank` / `missing`) | Line payload `missing` | G1 |
|---|---|---|---|---|
| matched, complete (Level 2, qty 3, 48 h) | tier 2, qty 3, 48 h | — | — | passes |
| matched, **blank Level** | tier **2**, qty 3, hours adjusted to **0** with the reason "Incomplete worksheet row: … gives no Level, so no hours are taken from it…" | `level` / `hours` | `hours` | **held** |
| matched, **blank quantity** | tier 2, qty **1**, adjusted to 0, reason names the quantity | `quantity` / `hours` | `hours` | held |
| matched, hours "tbd" | tier 2, qty 1, adjusted to 0, reason "no readable hours" | `hours` / `hours` | `hours` | held |
| matched, **blank role** | role **Consultant** (the library's), 16 h | — | — | passes |
| matched, role "developer" (the library says Consultant) | role **Consultant**, 16 h | — | — | passes |
| unmatched, complete (Developer, qty 2, 20 h) | custom, Developer, 10 h a unit × 2 | — | — | passes |
| unmatched, blank role | custom, role `''`, 20 h | `role` / `role` | `role` | held |
| unmatched, **blank Level** (qty 2, 20 h given) | custom, Developer, tier 2, qty 2, **0 h** | `level` / `hours` | `hours` | held |
| unmatched, blank quantity (20 h given) | custom, tier 2, qty 1, 0 h | `quantity` / `hours` | `hours` | held |
| unmatched, hours "tbd" | custom, 0 h | `hours` / `hours` | `hours` | held |
| unmatched, role "developer" / " DEVELOPER " | custom, role **Developer** (the library's spelling) | — | — | passes |
| unmatched, role "Tester" | custom, role `''` (not chosen); "Tester" kept in `import_row.raw_role` | `role` / `role` | `role` | held |
| unmatched, Level "High" | custom, tier 3 | — | — | passes |
| unmatched, quantity 0 | custom, qty 1, 0 h | `quantity` / `hours` | `hours` | held |
| unmatched, hours 0 | custom, 0 h | — / `hours` | `hours` | held |
| unmatched, no item name; name "new – " | custom, name `''` | `name` / `name` | `name` | held |

No row was dropped; `import_row` keeps every cell as written; `incomplete_count` 12. Calculate is
refused with `NO_ROLE [8, 14]`, `NO_HOURS [2, 3, 4, 9, 10, 11, 16, 17]`, `PLACEHOLDER_NAME [18, 19]`.

### I1. For your ruling: what "blank Level" and "blank quantity" come to

Precisely, in answer to your question:

1. **At import nothing passes silently.** A row with a blank Level or quantity becomes a line with
   0 hours, reported incomplete (`missing: ["hours"]`), and G1 holds the estimate.
2. **But the line already holds Medium and 1.** `selected_complexity = 2` and `quantity = 1` are
   written at import (`imports.py:361–363`, the schema's NOT NULL defaults). The line payload says
   only `hours` is missing; `level` and `quantity` are named only in the import response and in
   the adjustment's reason text.
3. **One action then makes them the answer.** On the matched blank-Level row, `PATCH
   /lines/{id} {"clear_override": true}`:

   ```
   before: tier 2, qty 3, adjusted 0, missing ["hours"]
   after:  tier 2, qty 3, adjusted null, reason null, resolved 48.00, missing []
   ```
   On the blank-quantity row the same action gives quantity 1 and 40 h, `missing []`. G1 then
   passes for both. Nothing on the line records that Medium (or 1) was never chosen, and the
   reason that said so is erased with the adjustment. The reason text itself tells the estimator
   to "choose the level and the quantity and clear this adjustment", but the application does not
   check that they did.

So: not silent at import, and one click from silent afterwards. If the owner's "nothing is
assumed" is to hold through completion, the line needs to say `level` / `quantity` are missing
until the estimator sets them (the payload already has the list for it), and G1 needs to read
that. That requires remembering "not chosen", which the two NOT NULL columns cannot hold; the
import row can (`import_row.raw_level` is blank and is linked to the line's job).

### I2. For your ruling: stated hours discarded on an unmatched row

Unmatched row "Developer, Level blank, quantity 2, total hours 20": the line gets 0 hours. A custom
line's three tier hours are the same number, so the Level changes nothing for it; the worksheet's
own 20 hours and quantity 2 are dropped because another cell is blank. It errs on the safe side
(G1 holds it), but the estimator must retype hours the file gave.

### I3. note: a matched row's role cell

A matched row takes the library's role. A blank role cell is therefore not incomplete (correct:
the library answers), and a cell that says "developer" on a Consultant item is ignored without a
word. The worksheet's text stays in `import_row`. If a contradiction should be shown, it is not.

### Custom lines through the API

| Request | Result |
|---|---|
| no `role`, `role: ""`, `role: null` | 201, role `''`, `missing: ["role"]` |
| role "developer", " DEVELOPER " | 201, stored "Developer" |
| role "Tester" | 422 `UNKNOWN_ROLE` |
| 0 hours | 201, `missing: ["hours"]` |
| name "NEW", "Unnamed item", "" | 201, `missing: ["name"]` |
| blank platform | 201, `missing: ["platform"]`; gates G1 and G3 |
| no `selected_complexity`, no `quantity` | 201, complete (the API's defaults 2 and 1; hours are the line's own) |

**A reason is optional.** Library hours adjusted without a reason: 200; with one: 200; a reason of
spaces is stored as NULL. `validate` and Calculate return `adjusted_without_reason: 1`, and the
`OVERRIDE_PRESENT` warnings carry `has_reason` false and true.
**Hours by role no longer split by spelling.** Three custom lines entered as "developer",
"DEVELOPER " and "Developer": `hours_by_role: {"Developer": 163.0}`.

## 3. P7: adjustment routes, the tick, My Estimates, the connector

**Scopes** (worked estimate, 19 weeks, Build 5–12; every change made exactly one new run and
returned the revision payload with its full estimate):

| Request | Weeks set |
|---|---|
| `row` on `qa` (rules staff weeks 5–19) | 5–19 only (15 cells) |
| `row` on `pm` | 1–19 |
| `phase`: pre / disc / s0 / build / uat / train / golive / post | 1 / 2–3 / 4 / 5–12 / 13–14 / 15–16 / 17 / 18–19 |
| `phase: after_build` | 13–19 |
| `weeks` 3–6 | 3–6 |
| `week` 19 = 0 | 19 |

**A2, confirmed.** "Whole row" means the weeks the rules staff. A role can still be put on weeks
the rules left empty: `phase: pre` on `qa` set week 1 to 7 h, and `week 2` on `qa` set 8 h, both
accepted. So the consequence is only that "whole row" on Offshore QA does not reach weeks 1–4;
the estimator uses a phase, a run of weeks or a cell for those. On a row that was adjusted to
zero, `row` covers the rules' weeks again (all 19 for the Technical Director).

**Refusals**: unknown row 422 `UNKNOWN_STAFFING_ROW`; week 20, week 0, weeks 6–3, a missing
`from_week`/`to_week`, an unknown phase: 422 `WEEK_OUTSIDE_PROJECT`; negative hours 422; a frozen
(superseded) revision: PUT 409, DELETE 409, preview 200 (it reads); another person's revision 403.
45 hours in a week is accepted and reported (`ADJUSTED_ABOVE_WEEKLY_MAXIMUM`).
**The rules' figure removes the adjustment**: week 1 set to 10 then back to 20 leaves no cell,
totals equal the first run, `adjustments: null`; setting it to 20 again changes nothing and makes
no run. DELETE by cell, by run of weeks, by row and for the whole revision each clear what they
name and make one run; a week without a row is 422 `ROW_REQUIRED`.

**The preview** (a saved cell plus six proposed, one of them returning a saved cell to the rules):

| Viewer | Wrote nothing (9 tables counted) | Preview totals = totals after saving the same cells | Cost keys |
|---|---|---|---|
| plain estimator | yes | equal: 2,310 h, 520,625.00, 26,031.25, 546,656.25, margins 0.6396 / 0.6215; every row's hours and revenue equal | none |
| MARGIN_VIEWER | yes | equal, with cost 197,035.00 | `totals.cost`, `rows.cost`, `difference.cost` |

**The tick.** `PUT settings {"include_contingency": true}` on a calculated revision: 200, no new
run, the run is not stale (hash unchanged), the payload and the list follow it. On a frozen
revision: 409.

**My Estimates** (keys shown: `price`, `revenue`, `revenue_with_contingency`, `include_contingency`,
`adjusted`, `to_complete`, `gates_failing`, `full_estimate_withdrawn`, `total_weeks`, `staffed_hours`):

| State | Row |
|---|---|
| as the rules, unticked | price 527,625.00; revenue 527,625; with contingency 554,006.25; 19 weeks; 2,320 h |
| ticked | price 554,006.25; `include_contingency: true` |
| adjusted (one cell) | price 525,075.00; `adjusted: true`; 2,310 h |
| failing a gate | every figure null; `to_complete: true`; `gates_failing: ["G1"]`; `full_estimate_withdrawn: true` |
| never calculated | every figure null; `to_complete: true`; `gates_failing: ["G5"]` |
| superseded rules, then failing | every figure null; `rules_outdated: true`; `gates_failing: ["G2"]`; withdrawn |

**A1, for a ruling.** Creating revision 2 of an estimate whose revision 1 is ticked and adjusted:
the new revision has `include_contingency: false` and 0 adjustments. Lines are copied; the two
things the estimator set on Results are not. The plan does not say; an estimator who makes a new
revision to change one line will find the hand adjustments gone without a message.

**Visibility.** A plain estimator's payloads of PUT, GET revision, the adjustments list, the
preview, DELETE, My Estimates and PUT settings contain no key and no value with "cost" in it.
Through the connector (`tools/call` on `/mcp` as a user with no role): `calculate_revision`,
`set_staffing_adjustment`, `list_staffing_adjustments`, `set_include_contingency`, `get_revision`,
`try_revision_settings`, `validate_revision`, `list_estimates`, `get_estimate`,
`clear_staffing_adjustments`: all succeed, none returns a cost key.

`make openapi-check`: "docs/openapi.json matches the application".

## 4. P8: the description

Read for eleven runs: a one-lane Low case; the workbook example; a two-builder case; three
platforms with MuleSoft, Change Management and an assessment, Nearshore; D12 with the share
winning and a scoped Architect on a platform with no lane; D12 with the scoped hours winning;
High, new logo, Offshore, two three-builder lanes; an adjusted case (library hours set by hand
with and without a reason, a row zeroed, the tick on); 961 h; a truncated assessment with capped
Change Management; MuleSoft Consultant only; nine sprints.

**My own check** (not the builder's): every number in every title, value, text, note and working
line was looked up in the run's fact record, phases, rows, settings, lanes and revenue totals
(cost and margins excluded from the lookup). **No number is missing.** Every fact-record entry,
derived or row, is covered by an entry, and no entry covers something that is not in the record.
The stored description equals the one Calculate returned. The description of a MARGIN_VIEWER is
identical to a plain estimator's and contains neither "cost" nor "margin" (the only near word is
"rate card", in "priced at its bill rate on the rate card").

So the numbers are the run's. The sentences are not all true:

### D1. blocker: UAT is described by the wrong quantity

Rule (document 11 §6; Calc B25): UAT = Discovery's weeks, plus P28 at High complexity. The text
uses Discovery's **minimum** instead.

| Run | The application's sentence | The run |
|---|---|---|
| 6 sprints, Medium | "UAT is 3 weeks, as long as the minimum for Discovery & Refinement." Rule line: "UAT takes the minimum for Discovery & Refinement, 2 weeks, and more at High complexity." | Discovery 3 (half of 6 sprints), minimum 2, UAT 3 |
| 6 sprints, High | "UAT is 4 weeks: the minimum for Discovery & Refinement plus 1 for High complexity." | minimum 2, 2 + 1 = 3; UAT is 4 = Discovery 3 + 1 |
| 9 sprints | "UAT is 4 weeks, as long as the minimum for Discovery & Refinement." | Discovery 4, minimum 2 |

It reads true only while Discovery sits at its minimum (5 sprints or fewer). §52.12 asks that "no
entry names a rule or a branch that did not apply". The cause is upstream of the template: the
fact for `phase:uat` lists `phases.discoveryMinWeeks` as the parameter read; it should carry
Discovery's weeks as an input. The prototype has it right: "UAT matches Discovery".

### D2. should fix: scoped roles at the 5-hour minimum

- Change Management, 28 h in a 16-week project: "The 28 hours of Change Management Consultant in
  scope are spread evenly over the 16 weeks of the project, 5 hours a week." 28 ÷ 16 = 1.75, raised
  to the 5-hour minimum; the row is **80 hours**, almost three times the scope. The sentence reads
  as if 28 hours were staffed.
- Scoped Architect, 100 h over 25 weeks: "The 100 hours in scope are spread over the 25 weeks of
  the project, 5 hours a week." 100 ÷ 25 = 4, rounded to 5; the row is 125 hours.

Neither entry has an Arithmetic line. The capped case is described well ("would be more than one
person works, so the role is capped at 40 hours a week"); the floor is not described at all.

### D3. should fix: the build-lane entries

- "Arithmetic: 210 of the 200 scoped hours are staffed in Build." (also "120 of the 114"). More
  than all of something is not "of" it; the reason (35 a week × 6 weeks, the nearest 5 to 33.3) is
  not given.
- A shortfall is stated bare: "1,980 of the 2,000 scoped hours are staffed in Build", "90 of the
  100". The run raises `LANE_SHORTFALL`; the description does not say that 20 hours are unstaffed
  or why (the part-timer's rate is rounded to the nearest 5).
- No lane entry shows how the weekly figure came about or what "a reduced share" is in hours. The
  prototype: "320 hours ÷ 8 build weeks = 40 hours a week each. After build: 50 % of 40 = 20."
  The text says only "stay at a reduced share"; the 20 (or 10) appears nowhere.
- "2 builders" in the timeline entry, then "1 person works full time … One additional person
  works part time" in the lane entry of the same run (360 h). Both are the rules' figures; a
  reader will ask where the second builder went. One clause would settle it.

### D4. should fix: internal values where a reader expects a word

- "Medium · role tier 2"; "The chosen complexity and the size are at the same tier, 2."; "Inputs:
  Build hours 480; complexity tier 2; size tier 2."; "staffed because the role tier, 2, is above
  the lowest"; "so it sets the role tier at 2". The prototype writes "Medium · Medium".
- "it falls on rung 1 of the builder ladder". The prototype says what the rung means: "one person
  can finish either within four sprints, so no second builder is added".
- Keys are fine where they are keys (`phase:uat` in `covers`); none leaks into a sentence.

### D5. should fix: absent roles are not explained

The entries describe what is staffed. For a Low, Small run there is no sentence saying there is no
Offshore QA and no Technical Director because the role tier is Low. With three platforms, nothing
says Experience Cloud (60 h) has no Solution Architect because it is under 80 hours. With MuleSoft
Consultant hours only, nothing says there is no MuleSoft Data Architect because that role follows
Developer hours (the run raises `MULESOFT_CONSULTANT`). The prototype carries these under "What
would change it" ("A Small, Low-complexity project has no QA."; "Under 400 build hours with Low
complexity … no Technical Director and no QA."). The built "What would change it" lines are
generic ("A different complexity, or build hours that cross a size boundary").

### Against the prototype's entries

| Prototype | Built |
|---|---|
| Inputs, Rule, Arithmetic, What would change it, Location | all five labels exist; Arithmetic is missing on the lanes' weekly figure, on Change Management, on a scoped Architect and on Revenue |
| "What it drives" on Size and role tier | absent |
| "What would change it" names the next threshold ("One more hour in the largest lane brings in a second builder and shortens the build to three sprints") | generic ("More or fewer hours in the largest build lane") |
| Shared roles "for 19 weeks", QA "for 15 weeks" | the span is in the text ("from the first week to the last", "week 5 … to week 19"); the row's hours are not |
| one entry for both build lanes | one per lane (better with several platforms) |
| Fixed roles: "Low gives a Principal only; Medium and High give both" | "A fixed number of hours a week, set by the role tier" |

### What is right

The timeline sentences other than UAT are true in every run read, including the branches: "Pre-Kick
Off is 2 weeks because this is a new logo at High complexity"; a new logo at Medium stays "at its
standard 1 week"; "Sprint 0 is 2 weeks because there are more than 6 sprints"; "The hours alone
would need 5 sprints, but the rung has a minimum, and 6 sprints apply" (961 h). The shared-role
arithmetic is exact in every run ("25 % of 60 = 15, so 20 hours a week"; "25 % of 15 = 3.75, so 10";
"25 % of 240 = 60, so 40", with "held at the highest value" only for the roles whose share is
above 40, not for the Solution Architects at exactly 30). D12 names the branch correctly both ways.
The truncated assessment is explained. The adjusted case names the zeroed row ("Technical Director:
adjusted by hand in 19 weeks, 95 → 0 hours."), the lines set by hand with their direction and the
reason as entered, and the contingency follows the tick ("5 % · $19,275", which is 5 % of 385,500).

### `fact_record.line_adjustments`

Two library lines set by hand (30 → 70 without a reason, 30 → 4 with one), plus a 320 h custom line.

```
line_adjustments.without   scope 420   staffed 1,735   revenue 410,075   19 weeks
an actual Calculate of the same lines at the library's hours:
                           scope 420   staffed 1,735   revenue 410,075   19 weeks
line_adjustments.with      scope 434   staffed 1,750   revenue 413,525   19 weeks   (= this run before staffing adjustments)
```

Equal. It holds no key containing "cost" or "margin". The description quotes it exactly: "At the
library's hours the rules would staff 1,735 hours over 19 weeks, for $410,075; with the changes
they staff 1,750 hours over 19 weeks, for $413,525."

## 5. The whole backend suite

In the copy of `09cdf19`, on `estimator_qa` (fresh `make db-gate` first: passed):

```
$ cd backend && PGHOST=localhost PGPORT=5432 PGUSER=postgres PGPASSWORD=pg PGDATABASE=estimator_qa \
    ../.venv/bin/python -m pytest -q
2258 passed, 1 skipped in 540.93s
```

My probe scripts are not named `test_*` and were not collected.

## 6. What I did not check

- The description on screen; only the payload was read.
- The description for a version-1 (hours-only) run and for a run stored before 0026.
- Every phrasing of every branch: eleven runs were read, not the template table exhaustively.
- The import with a file of many rows, another sheet layout, or merged cells.
- The connector's other tools; the Admin Console; Analytics.
- The recalculation job by running it; a rate-card publish.
- `frontend/` and `e2e/`, which were moving.
