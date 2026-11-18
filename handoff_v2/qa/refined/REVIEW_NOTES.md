# QA review of PLAN §52 and §53: what is ambiguous, contradictory or untestable, and what QA assumed

Written before the engine was changed (2026-11-17). Scope: the shared roles (§52.3), the validation
(§52.10 row 2, §52.6 rows 1–2), the engine output (§52.8, §53.4 P3) and the tests of P2 and P3
(§53.5). The gates, the adjustments, the description text, the export and the screens were read
but not reviewed in depth here.

Where a decision was needed to produce an expected value, the decision taken is stated, with the
golden cases it touches, so that it can be overturned with a known effect.

## 1. The four points QA was asked to rule on

### 1.1 When pct × base is exactly 0

> "up to 14.99 gives 10, from 15 to 29.99 gives 20, 30 and above gives 40" (§52.3)

Read literally, 0 gives 10, so a role with a 0 % share, or with no build load, would be staffed at
10 hours a week. **Ruling: a shared role whose percentage or whose base is 0 is not staffed; the
bands apply only to a value above 0.** Reasons: the table of §52.3 keeps the conditions "build
hours > 0" and "that lane exists"; document 11 §7.2 already requires base > 0 and pct > 0; and a
percentage of 0 is how a rule owner switches a role off. Any value above 0, however small, gives
the lowest band (25 % of a 5-hour lane = 1.25 → 10).

Two things this ruling relies on, both worth knowing:
- The weekly build load of a lane with hours is never 0 **only because P4 (the weekly minimum)
  is above 0**: a part-timer is at least Band's minimum. §52.10 row 2 adds "P4 > 0", so this holds
  for every valid rule set. If P4 = 0 were ever allowed, a small lane could load 0 hours a week and
  lose its shared roles while having build hours.
- A percentage of 0 is valid (0 to 1). Tested: `test_a_zero_share_staffs_no_one`.

### 1.2 Is Change Management a shared role?

No, and the plan says so twice:

> "Change Management (row 87), the Data Architect assessment (row 88) and the fixed roles (rows
> 89–90) do not change." (§52.3)
> "For these five rows only, Band is replaced by the nearest of the three values" (§52.3)

Change Management keeps `Band(changeManagementPct × cmHours ÷ total weeks)` with P3–P5, still
spread over the whole project, still raising `RATIO_CAPPED` above P5. Three things invite the
opposite mistake and are pinned by tests:
- its percentage lives in the same block as the shared roles' (`ratioRoles.changeManagementPct`),
  and the new parameter is `ratioRoles.bands`;
- document 11 §7.2 used to list it in the same table as the ratio roles (Calc rows 77–87);
- §52.3 says "Today (Calc rows 77–86)", which excludes row 87, while the old heading included it.

Evidence: in all 23 golden cases and all 47 edge cases the Change Management rows of the refined
output equal the current files, and in 22 + 37 of them the recalculated workbook.

### 1.3 What happens to RATIO_CAPPED

The brief to QA said it "no longer arises for these rows since 40 is the top band". **It does
arise**, whenever pct × base is above the top band: the role is then held at 40 while its share
asks for more. Golden case G-7P is one: seven lanes of 25 hours a week, load 175, 25 % = 43.75.

> "no role exceeds the weekly maximum (`RATIO_CAPPED`)" (§52.8, the checks)

**Decision taken (assumption A1/E6): `RATIO_CAPPED` is raised for a shared role when pct × base is
strictly above the highest band.** Reasons: it keeps the check's meaning ("one person cannot carry
this share"); §53.8 lists "a second person on a shared role" as not in this build, which is the
same fact; and silently holding a role at 40 against a share of 70 is what the check exists to show.

- Effect on the expected files: G-7P gains `RATIO_CAPPED`; of the edge cases, EC-04b and
  EC-07-1201 gain it; no case loses it. Nothing else depends on the decision. The other reading is
  one argument away: `independent_shared_roles.run(..., shared_cap_check=False)`.
- The builder's draft of document 11 §7.2 (in the working tree) says "raised when
  `pct × weeklyBuildLoad > P5`". With the seeded values P5 = 40 = the top band, so the two readings
  give the same golden file. **They differ as soon as the top band is not P5** (bands 10 / 20 / 30
  with P5 = 40: a share of 35 is held at 30, above the top band, below P5). The threshold should be
  the top band, since that is what the value is held at. Needs a line in document 11.
- Not decided anywhere: at 30 ≤ x < 40 the role is rounded **up** to 40 with no check; at x > 40 it
  is held at 40 with a check. That is consistent with "nearest", but the check text should not say
  "capped at P5".
- `RATIO_CAPPED` still arises as today for Change Management and for the scoped part of D12.

### 1.4 Decision D12 mixes two rounding rules

> "Decision D12 (a platform's Solution Architect row = the larger of its share and its scoped
> hours) stays, with the share computed on the new base." (§52.3)

The plan does not say how the **scoped** side is rounded. The brief (and the draft of document 11
§7.3) keeps the workbook's Band for it. **Followed as instructed**: weekly = max(nearest band of
P9 × platform load, Band(scoped ÷ total weeks)). Consequences the owner has not been shown:

1. A Solution Architect row can be 5, 15, 25, 30 or 35 hours a week, values no other shared role
   can take, and **below the "never below 10" floor** of §52.3: G-LT01 (and its four variants)
   carry "Solution Architect, Marketing Cloud, 5 h" and G-D12b "Solution Architect, Data Cloud, 5 h".
2. The comparison is between two differently rounded figures. A raw scoped 15 stays 15; a raw share
   of 15 becomes 20. So equal raw needs give the row to the share (hand case H8), and a raw scoped
   28 (→ 30) beats a raw share of 29 (→ 20).
3. The two sides have different spans in their arithmetic: the scoped hours are divided by the
   total weeks, the share is not. Lengthening the project lowers the scoped side only.
4. The row's `type` ("Scoped hours" / "Share of build hours") is the only place the branch shows;
   the fact record must carry it (`test_the_fact_record_tells_the_two_d12_branches_apart`).

Alternative, if the owner prefers one rule per row: round the scoped side to the bands too. It
would change G-LT01, G-LT01-OFF/-NEAR/-HIGH, G-MS03 (5 → 10), G-D12a (25 → 20, so the share ties)
and G-D12b (5 → 10). Not done; flagged.

## 2. Other ambiguities and contradictions in §52 and §53

| # | Quote | Problem | What QA did |
|---|---|---|---|
| 5 | "`ratioRoles.bands` (three ascending positive numbers)" (§53.4 P2); "the nearest of 10, 20 or 40" (§52.3) | **Three exactly, or any number?** The builder's working-tree validation accepts three **or more**. Nothing says whether "ascending" is strict, or whether the values need 2 decimals | Draft test assumes exactly three, strictly ascending, each > 0 (V2). The calculation works for any count ≥ 1. `test_bands_are_refused[four values]` fails against the current working tree for this reason; one side must move |
| 6 | "every other role is one person capped at P5" (§52.2) | **Nothing ties the bands to P5.** Bands (50, 100, 400) pass validation and staff a shared role at 400 hours a week with one person. P5 no longer limits the shared roles at all | Not asserted either way (V7). Recommend a validation rule "the highest band ≤ P5", which needs the owner's word since §52.2 says "a rule that is not in the workbook is not built" |
| 7 | "Solution Architect … platform ≠ P40 and platform build hours ≥ P10" with base "that platform's weekly build load" (§52.3) | The condition is in **hours**, the base in **hours a week**. A platform with 80 h gets a 10 h/wk Solution Architect for the whole project (hand case H9: 120 Solution Architect hours for 80 build hours, while a 79 h platform with the same weekly load gets none). Each platform has its own floor of 10: G-7P staffs seven Solution Architects at 10 h = 70 h a week on a 175 h weekly load | Built as written (A3). Shown here because §53.2 measured single-lane scopes only |
| 8 | "the hours staffed on build rows in the first Build week, when every builder is on: Σ over lanes of (F37 × G37 + I37)" (§52.3) | Two definitions. They agree because every part-timer starts in Build week 1 | Proven equal in all 70 golden, hand and edge cases with a build lane (`make_expected.py` check 7), and the Σ is read from the workbook's own cells (`workbook_proof.py`, comparison C) |
| 9 | "compare through the same key; validation requires the label to resolve to a canonical platform" (§52.6 row 1) | **"Resolve" through aliases or not?** The working-tree validation accepts an alias ("anypoint", "mule soft") as the MuleSoft label; the draft of document 11 §3 has the engine compare `key(normalized_platform) == key(label)`, which is false for an alias. That is the same silent defect §52.6 row 1 sets out to remove (MuleSoft gains a Solution Architect and loses its Data Architect), reached by a different spelling | The independent calculation compares against the **resolved** label. Draft test `test_validation_and_the_engine_agree_on_an_alias_used_as_the_mulesoft_label`: whichever is chosen, a label validation accepts must be MuleSoft to the engine. Either refuse aliases as the label, or resolve the label in the engine |
| 10 | "phase weeks and thresholds whole numbers" (§52.10 row 2) | Which thresholds? The three sprint thresholds under `phases` (P25, P29, P31) certainly; P10, P17, P18 are also "thresholds" but are hours | Assumed the fourteen values under `phases` only (V4) |
| 11 | "ladder builders consecutive" (§52.10 row 2) | Starting at 1, or any run? Calc B24 uses `INDEX(Ladder_Min, Lead_Builders)`, which needs 1, 2, 3 | Assumed 1, 2, 3, … (V3); the working-tree text says only "one more on each rung" |
| 12 | "labels distinct and non-empty" (§52.10 row 2); "Two scope role labels, or two canonical platforms, that differ only in case" (§52.6 row 2) | Which labels: P36–P39 only, or also `staffing.solutionArchitectScopeLabels`, P40, `staffing.roleNames`? A Solution Architect label equal to P36 is dead (routing takes Developer first) | Assumed P36–P39 and the Solution Architect labels together, on the key; P40 non-empty (V5). `roleNames` not included: two staffed roles may legitimately share a rate-card name |
| 13 | "no rule set that passes can raise in the engine on any random scope" (§52.12) | **False today for a reason §52.10 does not list** — finding F1 below | Property test and directed test written; the two contested rule sets are conditional (V7) |
| 14 | "for random scopes each shared role's weekly hours = Band(pct × its base)" (§52.12, Shared roles) | "Band" here means the nearest of the bands, while §52.3 says "Band is replaced". One word, two rules | Tests use the nearest band. The acceptance row should say so |
| 15 | "The engine's contract and its golden cases (G-UNK, G-7P and ENG-007 among them) are unchanged" (§52.4) against "`v2_golden_expected.json` is regenerated" (§52.3) | Read alone, §52.4 says G-UNK and G-7P do not change. They do: every one of the 23 cases changes its totals, and G-7P gains a check | Understood as "unchanged by the gates". Worth one word in §52.4 |
| 16 | "`handoff_v2/qa/review/independent_engine.py` is extended first … `parity.py` keeps checking every other figure against the workbook" (§53.4 P3) | (a) QA was told to modify no existing file, so the refined calculation is a **new** file, `handoff_v2/qa/refined/independent_shared_roles.py`; the letter of P3 is not met until someone decides whether to fold it into `independent_engine.py`. (b) `parity.py` imports the engine and compares **every** row with the workbook; after P3 it will report a difference on every shared row unless it is changed to skip them | `workbook_proof.py` (new, imports no application code) does what P3 asks of parity: every non-shared figure against the recalculated workbook |
| 17 | §53.5 P3 lists `test_engine_edge_cases.py`; §52.3 regenerates "One golden file" | **The edge-case expectations are a second expected file the plan does not mention.** `handoff_v2/qa/edge_cases/expected.json` (47 cases, made by `workbook_rules.py`) holds the old shared rows, and `test_engine_edge_cases.py` and `test_engine_params.py` read it. It must be regenerated by a source that is not the engine | Done as an extra: `edge_expected.refined.json` (golden structure plus `row_key`), with today's rule shown to reproduce the current file in 47 of 47 cases first. `test_engine_params.py` also needs its table revisited: P3 and P4 no longer move `pm`, `ba`, `sa` |
| 18 | Row type "Share of build hours" (document 11 §7.2) | The label now describes a share of the weekly load. The plan renames nothing, and `row_type` may be constrained in the schema | Kept (A2) |
| 19 | "Revenue and cost per row = hours × rate, exact" (document 11 §2) | The engine keeps cents per row (code review C-1). With 10 / 20 / 40 and whole rates the two are equal. With a 2-decimal band and a rate in cents they can differ by a fraction of a cent per row, and the export's formulas (§52.9: row revenue = row total × rate) are exact | The differential property compares money to half a cent per row (E7). To settle before P10 |
| 20 | "a shared role is never below 10 hours a week" (§52.3) | True for the share; not for a D12 row (item 1.4 point 1) | Stated |
| 21 | "The first Calculate of a revision carries all four" … "The engine does not change" (§52.5, §52.7) | Not a contradiction; noted that nothing in P2/P3 depends on the deal settings being chosen, so the engine tests still pass a full `deal` | — |

## 3. Findings (defects the drafts already catch)

**F1. A rule set that validation accepts can make the engine divide by zero.** With every phase at
0 weeks (each is "0 or more", so valid today and still valid under §52.10 row 2) and a scope that
has a scoped Solution Architect or Architect line and no build lane, the total is 0 weeks and
D12 computes `scoped ÷ total weeks`: `decimal.DivisionByZero` in `backend/app/engine/core.py`
(observed on the code at HEAD). Gate G4 keeps the application from asking, but §52.12 states the
property for the engine "on any random scope". Two ways out: guard the division in the engine (the
other ratio rows already skip a span of 0), or refuse a rule set whose phases cannot add up to a
week. The first needs no new rule. Tests: `test_an_extreme_rule_set_that_validation_accepts_runs_on_every_scope[every phase 0 weeks…]`,
`test_no_accepted_rule_set_can_raise_in_the_engine`.

**F2. An alias accepted as the MuleSoft label** (item 9). Against the working tree today the three
alias cases fail; they must either be refused by validation or be honoured by the engine in P3.

**F3. Four bands are accepted by the working-tree validation** where the plan says three (item 5).

## 4. Every assumption QA made

In the calculation (`independent_shared_roles.py`):
- A1 `RATIO_CAPPED` for a shared role when pct × base > the highest band (§1.3).
- A2 the row type of a shared row stays "Share of build hours".
- A3 Solution Architect eligibility stays on platform build hours against P10; no Solution Architect for MuleSoft.
- A4 row revenue and cost exact, totals to the cent (document 11 §2).
- A5 a role with pct = 0 or base = 0 is not staffed (§1.1).
- A6 the MuleSoft label is resolved through the aliases and compared on the key.
- A7 D12's scoped side keeps the workbook Band and its own `RATIO_CAPPED` (§1.4), and a scoped row exists without a lane.
- A8 spans: Project Manager, Business Analyst, Solution Architect from week 1; Offshore QA and the MuleSoft Data Architect from the first Build week; all to the last week.
- A9 (WITHDRAWN 2026-11-17, see REVIEW_P2_P3.md §1) ~~the per-line figures of the expected file are the exact shares rounded for display~~. The calculation now follows document 11 §10: each share quantised to 6 decimals, each row's residual to the driver with the most hours (ties: lowest line_no). The expected files were regenerated; only line figures moved.
- A10 when the total is 0 weeks, no Solution Architect row is produced (nothing to divide by).

In the draft tests: V1–V7 at the top of `test_drafts/test_refined_validation.py` and E1–E7 at the
top of `test_drafts/test_refined_engine.py`. The ones most likely to need a decision: V2 (exactly
three bands), V3 (ladder from 1), V5 (which labels), E5 (the shape of the fact record: two
collections, entries with `rule`, `branch`, `params`, `lines`, and the derived keys), E6 (= A1).

## 5. What was checked, and what was not

Checked (commands in the folder; results in the report to the coordinator):
- the independent calculation with **today's** rule reproduces the current golden file (23 of 23,
  every field) and the current edge expectations (47 of 47), so its unchanged parts and its
  formatting are the files of record's;
- the non-shared rows of the refined files equal the current files (109 rows golden, 185 rows
  edge) and the workbook recalculated in LibreOffice (golden 22 cases / 100 rows; hand 9 / 33;
  edge 37 / 128), together with the derived values, the phases, the lane table and the weekly
  build load read from Calc rows 37–48;
- the comparison can fail (`workbook_proof.py --self-test`);
- nine hand-worked cases and the band table are reproduced;
- the figures of §53.2 are reproduced: the six staffed-hour pairs, 335 (215 today) for one hour,
  2,320 hours and 527,625 for the workbook's example, 13 price falls with the four amounts quoted,
  and today's largest fall of 45,125.
- the draft tests are self-consistent: against a throwaway stand-in built on the independent
  calculation and on the assumed validation rules (kept outside the repository), all 311 pass;
  against the working tree as it stood (P2 in progress, P3 not started) 189 pass and 122 fail, for
  the reasons expected.

Not checked:
- Excel. Every recalculation here is LibreOffice's.
- The shared-role rows against any source other than the hand working and the independent
  calculation: by construction the workbook cannot express them.
- G-7P against the workbook (seven platforms): its non-shared rows are compared with the current
  golden file only. Ten edge cases likewise (aliases, doubled spaces, unknown platforms, sizes
  beyond the workbook, rate variants).
- The fact record's content beyond its shape: no expected fact record exists yet; the plan does
  not fix its format (E5).
- Packages P4 to P11.
- Whether `G-LT01*` is synthetic (§52.14 says it is; not audited here).

## Addendum, 2026-11-18: the scoped Solution Architect on 10 / 20 / 40 (PLAN §53.9 point 6)

Item 1.4 is decided by the owner: the scoped term of D12 (scoped hours ÷ total weeks) is rounded to the
nearest of `ratioRoles.bands`, a tie going up, as the share is; the row stays the larger of the two.
`independent_shared_roles.py` (refined model only; the workbook model keeps the workbook's Band) and
`make_expected.py` follow; H7 and H8 were re-worked by hand and H10 (a tie at 30) added before any run.
`RATIO_CAPPED` for the scoped term is raised when scoped ÷ total weeks is above the highest value
(with 10 / 20 / 40 and a weekly maximum of 40 that is the same threshold as before).

Cases that moved (staffed hours; revenue), all through one Solution Architect row:

| Case | Row, weekly | Staffed hours | Revenue |
|---|---|---|---|
| G-LT01, G-MS03, EC-18 | Marketing Cloud 5 → 10 | 1,880 → 1,950 (+70) | 435,650 → 454,900 (+19,250) |
| G-LT01-OFF | Marketing Cloud 5 → 10 | 1,880 → 1,950 (+70) | 362,850 → 382,100 (+19,250) |
| G-LT01-NEAR | Marketing Cloud 5 → 10 | 1,880 → 1,950 (+70) | 391,450 → 410,700 (+19,250) |
| G-LT01-HIGH | Marketing Cloud 5 → 10 | 2,250 → 2,330 (+80) | 530,950 → 552,950 (+22,000) |
| G-D12a | Marketing Cloud 25 → 20 | 2,370 → 2,290 (−80) | 545,500 → 523,500 (−22,000) |
| G-D12b | Data Cloud 5 → 10 | 1,110 → 1,190 (+80) | 261,900 → 283,900 (+22,000) |
| EC-03c | Marketing Cloud 5 → 10 | 150 → 200 (+50) | 42,500 → 56,250 (+13,750) |
| EC-20 | Marketing Cloud 5 → 10 | 420 → 480 (+60) | 115,500 → 132,000 (+16,500) |
| EC-21 | Marketing Cloud 10 = 10; type "Share of build hours" → "Scoped hours" | unchanged | unchanged |

The other 16 golden cases and 43 edge cases are identical to the files written before.

Consequences for the owner to know:
1. Any scoped Solution Architect hours, however few, now staff 10 h a week for the whole project
   (G-LT01: 16 scoped hours over 14 weeks become 140 staffed hours; before, 70).
2. A scoped figure between the values can be staffed below what was scoped (H7: 400 scoped hours over
   14 weeks, 28.57 a week, become 20 a week = 280 hours; G-D12a 25 → 20). No check says so today.
3. On a tie between the share and the scoped term the row is typed "Scoped hours" (EC-21, H8): this
   calculation's reading (scoped not below the share), unchanged from before; the builder's must agree.
4. The acceptance literals of G-LT01 become 1,950 hours and $454,900.
