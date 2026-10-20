# Independent review of the v2 estimating engine

Reviewer method: a second engine was written from `docs/11_V2_ENGINE_SPEC.md`, `docs/10_V2_BACKEND_SCHEMA.md` §4.1 and the formulas of `sources/Estimating_Rule_Model.xlsx` (read with openpyxl, `data_only=False`), without reading any file under `backend/app/engine/`, `qa/edge_cases/workbook_rules.py`, `backend/tests/test_engine_*.py` or `backend/tests/engine_cases.py`. None of those files was opened at any point. The project engine was only imported (`app.engine.run`) and called as a black box.

Files in this directory:

| File | Purpose |
|---|---|
| `independent_engine.py` | The reviewer's engine, `run(lines, deal, params, rates)`, `decimal.Decimal` throughout, workbook cells cited inline |
| `diff_engines.py` | Runs the 23 golden cases and 1,000 seeded random cases (seed 20261020) through both engines and prints every disagreement |
| `diff_results.json` | Machine-readable output of the last diff run |

Run: `/home/user/Estimator-app/.venv/bin/python handoff_v2/qa/review/diff_engines.py`

## 1. Summary

| Set | Cases compared | Agreeing | Disagreeing |
|---|---|---|---|
| Golden (`tests/v2_golden_cases.json`) | 23 | 23 | 0 |
| Random (seed 20261020) | 1,000 | 732 | 268 |

Every one of the 268 disagreements is in the **check-code set only**. Across all 1,023 cases the two engines are **bit-identical** on: derived (size, roleTier, builders, sprints, buildWeeks, totalWeeks), all eight phases (weeks, start, end, including NULL start/end for 0-week phases), every staffing row (role, platform, type, headcount, weekly vector, hours, bill rate, revenue, cost rate, cost) and row order, all totals (to the cent; margins exact, not just to 1e-6), every line route, and every per-line staffed-hours / revenue / cost allocation (maximum absolute difference 0 in all three).

The 268 check disagreements fall into exactly two categories, both policy questions on which the spec is not explicit:

| # | Cases | Independent engine | Project engine | Verdict |
|---|---|---|---|---|
| D1 | 168 | raises `RATIO_CAPPED` when a scoped Solution Architect's `scoped / totalWeeks` exceeds BandMax (P5) | does not raise it for that branch (it does raise it for PM, BA, QA, DA-MuleSoft and CM) | spec ambiguous; reviewer recommends the project raise it (see §3.1) |
| D2 | 100 | raises `NO_ROUTED_SCOPE` when the line set is empty | raises nothing | spec ambiguous; reviewer recommends raising it, or refusing the calculation (see §3.2) |

The random generator produces 100 empty-line cases (every 50th case plus the `k = 0` draw), which is why D2 has exactly 100. In every random case that has at least one line, the two engines agree on `NO_ROUTED_SCOPE` (including cases where all lines are 0 h or carry unrecognised roles).

The independent engine was also checked on its own against `tests/v2_golden_expected.json` before the diff: all 23 cases agree on everything except the last digit of per-line traceability (see §4.3), which is an artefact of how the expected file was produced, not an engine difference.

## 2. How the independent engine was built, and which cells settled the judgement calls

The spec is close to complete; the workbook was consulted wherever the spec's wording left a choice. Cells are given as `Sheet!Cell`.

| Topic | Choice made | Settled by |
|---|---|---|
| Role matching | `lower(collapse_spaces(trim(role)))` compared with the same key of P36–P39 and the SA scope labels; no aliases | Spec §3 refinement 1; `Calc!E37`, `Calc!B9`, `Calc!B10` are `SUMIFS`, which match text case-insensitively |
| Platform normalisation | alias table, then case-insensitive canonical match, else trimmed as written | Spec §3; `Calc!E37` (`SUMIFS` on `In_Platforms`) |
| `UNKNOWN_PLATFORM` scope | any line with hours > 0 whose normalised platform is not canonical, including lines whose role is excluded | Spec §3 literal wording; `Calc!B11` ("unlisted platform or unknown role"). Both engines agree |
| Route precedence | hours ≤ 0 → none; then Developer, Consultant, CM, Data Architect (any platform), SA labels, else excluded | Spec §4; `Calc!C37/C38`, `B9`, `B10` (role-only `SUMIFS`, so a Data Architect on MuleSoft is still `pool:da`) |
| Lane order | platforms in first appearance over lane-routed lines, Developer before Consultant, a lane only if hours > 0 | `Calc!B37:C48` (`In_Platforms` order × `Lbl_Dev`, `Lbl_Cons`) |
| Size, tiers, contingency | `< P17` Small, `≤ P18` Medium, else Large; tier = max(complexity, size) | `Calc!B12`, `B13`, `B14`, `B15`, `B16` |
| Builder ladder and sprints | first rung with `maxSprints = null` or `largest ≤ builders × P1 × P2 × maxSprints`; sprints = max(minSprints, ceil(largest / (builders × P1 × P2))) | `Calc!B17` (hard-wired 3 rungs) and `Calc!B24` (`INDEX(Ladder_Min, Lead_Builders)`, `ROUNDUP`) |
| Phases | contiguous from week 1; `disc = max(P24, floor(sprints/2))`; UAT = disc + P28 if High; training by sprint thresholds | `Calc!B21:B28`, `C21:D28`. A 0-week phase has `end = start − 1` in the workbook; stored as NULL per spec §6 and document 10 §4.8. Both engines agree |
| Build lane arithmetic | `ft = INT(H/(P1×BW))`, `rem`, `pRate = Band(rem/BW)`, `pWeeks = MIN(BW, MAX(1, ROUND(rem/pRate)))`, tails | `Calc!F37:L37` exactly; ROUND is half-up (Parameters!E7: "7.5 -> 10, 12.5 -> 15") |
| Part-time row platform label | `<p> (additional)` only when the lane has full-time people | `Calc!B54` |
| Full-time tail | `ft × Band(P1 × P6)` (per person × headcount) | `Calc!K37` (per person) and `Calc!L53 = F37*K37` |
| Part-time tail condition | only when `pWeeks ≥ BW − P2 + 1` | `Calc!L37` |
| `LANE_SHORTFALL` | per lane when `allocated − hours < 0` | `Calc!N37`, `Summary!B28` |
| PM / BA | `Band(pct × totalBuild / totalWeeks)` over weeks 1..totalWeeks, only if totalBuild > 0 | `Calc!I77`, `I78` (`IF(OR(D=0,F<=0),0,…)`) |
| Solution Architect eligibility | not MuleSoft and platform lane hours ≥ P10 **and > 0** | `Calc!D79` (`B79=Lbl_Mule → 0`, `< SA_MinHours → 0`) and `Calc!I79` (`D79=0 → 0`). With P10 = 0 and no lane the spec's literal `wR = Band(0)` would give BandMin = 5; the workbook gives 0 via `I79`. Both engines give 0 (probed with modified params) |
| Scoped SA (D12) | not in the workbook; followed spec §7.3 literally: one row, weekly `max(wR, wS)`, type `Scoped hours` if `wS ≥ wR`; candidate platforms = lane platforms in order, then SA-only platforms in first appearance | Spec §7.3 only. Agrees with the project engine and with G-D12a/G-D12b |
| Offshore QA | tier ≥ 2, base totalBuild, span `bS..totalWeeks` | `Calc!D85`, `F85`, `G85` |
| Data Architect, MuleSoft | base = MuleSoft **Developer** lanes only, span `bS..totalWeeks`, platform label P40 | `Calc!D86` (`Lane_Roles = Lbl_Dev`), `F86`, `G86`, `B86` |
| `MULESOFT_CONSULTANT` | any MuleSoft consultant lane | consequence of `Calc!D86` ignoring `Lbl_Cons` |
| Change Management | `Band(changeManagementPct × cmHours / totalWeeks)`, weeks 1..totalWeeks, type `Scoped hours, spread evenly` | `Calc!D87`, `E87 = 1`, `I87`, `O87` |
| Scoped Data Architect | `P16` h/wk for `ceil(daHours / P16)` weeks from Discovery week 1, end capped at totalWeeks; source platforms listed in first-appearance order, comma-separated | `Calc!F88` (`ROUNDUP`), `G88` (`Disc_Start`), `H88` (`MIN(Total_Weeks, …)`), `I88`, `B88`. The separator/order is not in the workbook; both engines agree on 97 random cases with 2+ source platforms |
| Fixed roles | PC: P15 / P14 / P13 by tier; TD: P15 / P14 / `technicalDirectorLowHrsPerWeek` (0); row dropped when 0 | `Calc!I89`, `I90`; spec §8 "rows with 0 hours are dropped" |
| Row order | pc, td, pm, ba, sa…, build (lane order, ft before pt), qa, damule, daa, cm | Spec §8; the Matrix sheet (`Matrix!A6:A43`) keeps the workbook's own order (lanes first, then rows 77–90), so the spec's ordering is a v2 decision, not a workbook one |
| Pricing | `pricedAs` mapping, missing rate = 0 with `MISSING_RATE` / `MISSING_COST_RATE` | `Matrix!BE6` (`IFERROR(INDEX(Rate_Values, MATCH(…)), 0)`); cost rate is not in the workbook (bill only, `Inputs!A19`) |
| Totals | revenue = Σ row revenue; contingency and revenue-with-contingency quantised to 0.01 | `Matrix!BD44`, `BF45`, `BF48`, `BF49` (unquantised in Excel; the quantisation is spec §2/§9) |
| Traceability drivers | PC, TD, PM, BA, QA → build lines (fixed rows fall back to routed lines, then all lines); SA → the platform's lane lines plus its `pool:sa` lines; DA-MuleSoft → MuleSoft developer lines; CM → `pool:cm`; DAA → `pool:da`; build rows → the lane's lines | Not in the workbook (decision D15). Spec §7.3 and §7.5 give the SA and fixed-row drivers; the rest was inferred and confirmed arithmetically against `v2_golden_expected.json` G-T08 (L3 = 280 + 90 + 1190 × 200/1070 = 592.43) |
| Traceability rounding | each row's share quantised to 6 dp half-up for hours, revenue and cost; residual to the driver with most hours, ties by lowest line_no | Spec §10 literally. First draft used 2 dp for money (the expected file shows money at 2 dp); changed to 6 dp on the spec's wording "the same share". Both engines are now bit-identical here |
| `RATIO_CAPPED` | raised when any banded weekly value's uncapped argument exceeds P5, including the scoped SA `wS` | Spec §7.2 wording plus the analogy with `Calc!I87` (CM is a "scoped hours" row banded with pct = 1, and both engines raise `RATIO_CAPPED` for it). See D1 |
| `NO_ROUTED_SCOPE` | raised when no line routes to a lane or a pool, including when there are no lines | Spec §7.5 literal wording. See D2 |

## 3. The disagreements

### 3.1 D1: `RATIO_CAPPED` on a scoped Solution Architect (168 random cases, 0 golden)

Example: `R0083`, deal Medium/High/Onshore, lines `MuleSoft, Solution Architect, 1658.7 h` and `Agentforce, Consultant, 1813 h`. Both engines produce the same SA row (`sa|MuleSoft`, `Scoped hours`, 40 h/wk, i.e. capped), but only the independent engine raises `RATIO_CAPPED`. In a one-line probe (`Data Cloud, Architect, 2500 h`, totalWeeks 10) the project engine staffs 400 of 2,500 scoped hours and raises no check at all.

Deciding cell: there is none, because D12 is not in the workbook. The nearest cells are `Calc!I79` (the SA band formula, which the spec's `RATIO_CAPPED` clearly covers) and `Calc!I87` (Change Management: scoped hours banded with `E87 = 1`, which the spec lists as a ratio row and for which the project engine **does** raise `RATIO_CAPPED`). The scoped SA's `wS = Band(scoped / totalWeeks)` is the same formula as `I87` with pct = 1.

Verdict: **spec ambiguous**. §7.2 defines the check for "a ratio row" and §7.3 never says whether the D12 row counts as one. The reviewer's reading is more consistent (the CM row is treated as a ratio row with pct = 1) and safer (without it, scoped hours above 40 × totalWeeks vanish silently, which is exactly what D24 says a check should make visible). Recommendation: raise `RATIO_CAPPED` (or a dedicated code) when `scoped / totalWeeks > P5`, and add one sentence to §7.3.

### 3.2 D2: `NO_ROUTED_SCOPE` on an empty line set (100 random cases, 0 golden)

With `lines = []`, both engines produce the same timeline (10 weeks) and the same Principal Consultant row (5 h/wk × 10 = 50 h, $14,000 revenue at the seed rate card), but only the independent engine raises `NO_ROUTED_SCOPE`.

Deciding cell: `Calc!B7` / `Calc!B11` are trivially 0 and the workbook has no notion of "no scope rows"; `Calc!I89` still yields `Principal_Small` = 5, so the workbook too would show 50 Principal hours for an empty Scope tab.

Verdict: **spec ambiguous**, with a lean towards the independent engine. §7.5 says the check is raised "when no line routes to a lane or a pool", which is vacuously true for an empty set, and the spec's own invariants break for this input in both engines: "every stored row has at least one driver" (the PC row has none) and the §10 equality Σ line staffed hours = staffedHours (0 ≠ 50). Document 10 §5 step 10 asserts those equalities at the API, so either the API already refuses to calculate a revision with no lines (in which case D2 is moot and should be stated in the spec) or the engine should raise `NO_ROUTED_SCOPE` here. Recommendation: state the empty-input behaviour explicitly in §7.5 and §10.

## 4. Spec findings (unclear or inconsistent with the workbook)

1. **§7.2 / §7.3, `RATIO_CAPPED` for the D12 scoped SA** — see D1.
2. **§7.5 / §10, empty line set** — see D2.
3. **§10 vs `tests/v2_golden_expected.json`.** The spec prescribes per-row quantisation to 6 dp with the residual on the largest driver; both engines implement exactly that and agree bit-for-bit. The expected file was evidently produced by summing exact shares and rounding once at the end: e.g. G-T02 L1 is `876.666667` in the file, while per-row quantisation gives `876.666665` (five rows each round L1's 63.3333… down by 3.3e-7). Money shows the same effect at the cent (G-T08 L1 revenue `320040.15` in the file, `320040.154689` from both engines). The project's golden test must therefore compare lines with a tolerance (≥ 2e-6 h, ≥ 0.01 money) rather than exactly; the expected file should be regenerated from the spec's rule, or document 13 should state the tolerance.
4. **§7.3, `wR` when P10 = 0.** The literal formula `wR = eligible ? Band(P9 × platHours / totalWeeks) : 0` yields `Band(0) = BandMin` (5 h/wk) for a platform with no lane once `solutionArchitectMinPlatformHours` is 0, because `eligible` is then true. `Calc!I79` returns 0 whenever the base is 0. Both engines return 0 (probed with modified params); the spec should add "and platHours > 0" to `eligible`.
5. **§8 row order is not the workbook's.** `Matrix!A6:A43` lists build lanes first (Calc rows 53–76), then BA, PM, SA×6, QA, DA-MuleSoft, CM, DAA, PC, TD. The spec's order (pc, td, pm, ba, sa, build, …) is a v2 presentation decision; it should say so instead of citing "§8 order" as if it were workbook parity.
6. **Role name "Offshore QA".** The workbook's rate table (`Inputs!A29`) and Calc row 85 call the role "Offshore QA"; params `roleNames.offshoreQa` is "Offshore QA Engineer" (the rate-card name). Harmless, but the spec's "row 85" citation implies a name match that does not exist.
7. **§2 quantisation of contingency.** `Matrix!BF48 = BF45*BF47` and `BF49 = BF45+BF48` are not rounded in Excel; the spec quantises each to 0.01 independently. Because revenue is already a multiple of 0.01 the two roundings cannot diverge, so this is a documentation nit only.
8. **§6 labels.** Already acknowledged in the spec: "Pre-Kick Off"/"Post Go-Live" are the scenario tester's labels for `Calc!A21` "Pre-Kickoff" and `Calc!A28` "Hypercare".
9. **§7.4 source-platform list.** The format "(<distinct source platforms>)" does not define order or separator. Both engines use first-appearance order and ", "; the spec should pin it since the string is stored as `row_type`.
10. **Diff-method note.** Matching rows by `(role, platform, type)` is not unique: with `location = Offshore` both lanes of a platform map to "Offshore Developer" (`Parameters!B57:C57`), so a Developer part-time row and a Consultant part-time row collide. `diff_engines.py` adds an occurrence ordinal to the key; anyone reusing the triple as a key (for instance in `staffing_row` uniqueness) should be aware. `row_key` is unique and is the right key.

## 5. Conclusion

On every numeric and structural output the project engine reproduces the workbook (and the spec) exactly; the independent engine, written blind, agrees with it bit-for-bit on 1,023 cases. The only differences are two check-code policies the spec leaves open: `RATIO_CAPPED` for the D12 scoped Solution Architect and `NO_ROUTED_SCOPE` for an empty estimate. Neither affects hours, timeline, rows, money or traceability; both are worth one sentence each in the spec and, in the reviewer's judgement, both checks should be raised.
