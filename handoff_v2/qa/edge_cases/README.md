# Edge-case catalogue (Gate 1)

`cases.json` holds the cases (47 after refinement 1); `expected.json` their expected results, computed by `workbook_rules.py`, a
cell-by-cell Decimal transcription of the workbook's Calc and Matrix formulas (plus the documented
decisions MS, D12, D15 marked `[beyond workbook]`). It is NOT the engine and shares no code with
`backend/app/engine/`. `compare_golden.py` proves the transcription reproduces all 23 golden vectors
(`23/23 match`). `expected_d12_off.json` is the same catalogue with D12 switched off, for the LibreOffice
parity run of Gate 3. Each case carries a `hand_expectation` written before the script ran; the table
below is the script's answer.

| Case | What it pins | Weeks | Sprints × builders | Size / tier | Build h | Staffed h | Revenue | Price (with contingency) | Checks | Workbook parity |
|---|---|---|---|---|---|---|---|---|---|---|
| EC-01-320 | ladder boundary 320 h | 19 | 4 × 1 | Small / 1 | 320 | 840 | 204,600.00 | 204,600.00 | — | yes |
| EC-01-321 | ladder boundary 321 h | 16 | 3 × 2 | Small / 1 | 321 | 815 | 197,050.00 | 197,050.00 | LANE_SHORTFALL | yes |
| EC-01-480 | ladder boundary 480 h | 16 | 3 × 2 | Medium / 2 | 480 | 1480 | 343,400.00 | 343,400.00 | — | yes |
| EC-01-481 | ladder boundary 481 h | 19 | 4 × 2 | Medium / 2 | 481 | 1315 | 298,275.00 | 298,275.00 | LANE_SHORTFALL | yes |
| EC-01-960 | ladder boundary 960 h | 25 | 6 × 2 | Medium / 2 | 960 | 2480 | 573,275.00 | 573,275.00 | — | yes |
| EC-01-961 | ladder boundary 961 h | 25 | 6 × 3 | Medium / 2 | 961 | 2485 | 574,425.00 | 574,425.00 | — | yes |
| EC-02 | lane total under 5 h | 12 | 1 × 1 | Small / 1 | 3 | 215 | 53,950.00 | 53,950.00 | — | yes |
| EC-03a | 0 lanes: CM only (required case 'CM only') | 10 | 0 × 0 | Small / 2 | 0 | 150 | 40,000.00 | 42,000.00 | — | yes |
| EC-03b | 0 lanes: DA only | 10 | 0 × 0 | Small / 2 | 0 | 160 | 45,250.00 | 47,512.50 | — | yes |
| EC-03c | 0 lanes: scoped SA only (D12) | 10 | 0 × 0 | Small / 2 | 0 | 150 | 42,500.00 | 44,625.00 | — | D12 off |
| EC-04a | Band 7.5 → 10 on PM and BA | 14 | 2 × 1 | Medium / 2 | 420 | 1480 | 346,900.00 | 346,900.00 | — | yes |
| EC-04b | Band 12.5 → 15 on PM and BA; 2.5 → 5 by floor on SA | 14 | 2 × 1 | Medium / 2 | 700 | 2410 | 554,350.00 | 554,350.00 | — | yes |
| EC-05a | ratio above 40 h/wk: CM 500 h in 10 weeks | 10 | 0 × 0 | Small / 1 | 0 | 450 | 104,000.00 | 104,000.00 | RATIO_CAPPED | yes |
| EC-05b | ratio above 40 h/wk on PM/BA with 10 platforms × 320 h (also 7+ platforms) | 19 | 4 × 1 | Large / 3 | 3200 | 8030 | 1,842,600.00 | 1,842,600.00 | RATIO_CAPPED | no (10 platforms > 6) |
| EC-06a | partial ends before the final sprint: no tail | 19 | 4 × 1 | Small / 1 | 341 | 860 | 209,200.00 | 209,200.00 | LANE_SHORTFALL | yes |
| EC-06b | partial ends exactly at the first week of the final sprint: tail | 19 | 4 × 1 | Small / 1 | 355 | 910 | 220,700.00 | 220,700.00 | — | yes |
| EC-07-399 | size 399 → Small | 16 | 3 × 1 | Small / 1 | 399 | 1060 | 257,000.00 | 257,000.00 | — | yes |
| EC-07-400 | size exactly 400 → Medium | 16 | 3 × 1 | Medium / 2 | 400 | 1260 | 290,800.00 | 290,800.00 | — | yes |
| EC-07-1200 | size exactly 1200 → Medium | 19 | 4 × 1 | Medium / 2 | 1200 | 3280 | 746,050.00 | 746,050.00 | — | yes |
| EC-07-1201 | size 1201 → Large | 19 | 4 × 1 | Large / 3 | 1201 | 3475 | 801,825.00 | 801,825.00 | — | yes |
| EC-08 | complexity High with Small size (tier max) | 15 | 2 × 1 | Small / 3 | 100 | 785 | 195,075.00 | 204,828.75 | — | yes |
| EC-09a | new logo without High: pre-kickoff stays 1 | 14 | 2 × 1 | Small / 2 | 100 | 590 | 141,400.00 | 148,470.00 | — | yes |
| EC-09b | High without new logo: pre-kickoff 1, UAT +1 | 15 | 2 × 1 | Small / 3 | 100 | 785 | 195,075.00 | 204,828.75 | — | yes |
| EC-09c | High and new logo: pre-kickoff 2 | 16 | 2 × 1 | Small / 3 | 100 | 820 | 204,625.00 | 214,856.25 | — | yes |
| EC-10-6 | Sprint 0 at 6 sprints (threshold): 1 week | 25 | 6 × 2 | Medium / 2 | 960 | 2480 | 573,275.00 | 573,275.00 | — | yes |
| EC-10-7 | Sprint 0 at 7 sprints: 2 weeks | 28 | 7 × 3 | Large / 3 | 1500 | 4060 | 947,550.00 | 947,550.00 | LANE_SHORTFALL | yes |
| EC-10-t3 | training at 3 sprints: 1 week | 16 | 3 × 1 | Small / 1 | 240 | 680 | 166,000.00 | 166,000.00 | — | yes |
| EC-10-t4 | training at 4 sprints: 2 weeks | 19 | 4 × 1 | Small / 1 | 241 | 725 | 178,150.00 | 178,150.00 | LANE_SHORTFALL | yes |
| EC-10-t8 | training at 8 sprints: 2 weeks | 32 | 8 × 3 | Large / 3 | 1900 | 5040 | 1,157,100.00 | 1,157,100.00 | — | yes |
| EC-10-t9 | training at 9 sprints: 3 weeks | 35 | 9 × 3 | Large / 3 | 2000 | 5365 | 1,229,750.00 | 1,229,750.00 | LANE_SHORTFALL | yes |
| EC-11 | Data Architect assessment longer than the project | 10 | 0 × 0 | Small / 2 | 0 | 280 | 78,250.00 | 82,162.50 | SCOPED_TRUNCATED | yes |
| EC-12a | MuleSoft Developer + Consultant mix | 16 | 3 × 1 | Small / 2 | 300 | 920 | 216,800.00 | 227,640.00 | LANE_SHORTFALL, MULESOFT_CONSULTANT | yes |
| EC-12b | MuleSoft below 80 h: DA at the 5 h/wk floor, still no SA | 12 | 1 × 1 | Small / 2 | 60 | 470 | 112,500.00 | 118,125.00 | — | yes |
| EC-12c | every MuleSoft alias spelling forms one lane | 14 | 2 × 1 | Small / 1 | 110 | 470 | 115,600.00 | 115,600.00 | — | partial (alias rows unmapped in the workbook) |
| EC-13 | unknown platform | 14 | 2 × 1 | Small / 2 | 150 | 695 | 165,550.00 | 173,827.50 | LANE_SHORTFALL, UNKNOWN_PLATFORM | no (unknown platform is unmapped in the workbook) |
| EC-14 | duplicate-looking platform with different case and whitespace | 16 | 3 × 1 | Small / 2 | 250 | 870 | 206,200.00 | 216,510.00 | — | yes |
| EC-15 | quantity > 1 with adjusted hours (resolved = adjusted, not × qty) — API-level: qty 3, adjusted 50 | 12 | 1 × 1 | Small / 2 | 50 | 420 | 99,200.00 | 104,160.00 | — | n/a (API) |
| EC-16 | lines with 0 hours | 14 | 2 × 1 | Small / 2 | 100 | 590 | 141,400.00 | 148,470.00 | — | yes |
| EC-17a | rate 0 (present) — no MISSING_RATE, revenue 0 | 14 | 2 × 1 | Small / 2 | 100 | 590 | 141,400.00 | 148,470.00 | — | n/a (rates) |
| EC-17b | missing rate — MISSING_RATE and MISSING_COST_RATE, revenue 0 | 14 | 2 × 1 | Small / 2 | 100 | 590 | 141,400.00 | 148,470.00 | — | n/a (rates) |
| EC-18 | risk Low: 0 % contingency on the LT-01 lines | 14 | 2 × 1 | Small / 2 | 266 | 1190 | 288,050.00 | 288,050.00 | — | yes |
| EC-19 | every line excluded (unrecognised roles only) | 10 | 0 × 0 | Small / 2 | 0 | 100 | 28,750.00 | 30,187.50 | NO_ROUTED_SCOPE, UNMAPPED_ROLE | yes |
| EC-20 | all three pools without lanes: CM + DA + scoped SA | 12 | 0 × 0 | Small / 3 | 0 | 420 | 115,500.00 | 127,050.00 | — | D12 off |
| EC-21 | 300 lines over 60+ weeks (performance; engine-only, beyond the 52-week Matrix) | 71 | 20 × 3 | Large / 3 | 9168 | 23115 | 4,431,675.00 | 4,874,842.50 | LANE_SHORTFALL, MULESOFT_CONSULTANT, RATIO_CAPPED | no (65 weeks > 52, 10 platforms > 6) |
| EC-22 | every line 0 h | 10 | 0 × 0 | Small / 2 | 0 | 100 | 28,750.00 | 30,187.50 | NO_ROUTED_SCOPE | yes (empty scope) |
| EC-23 | mixed-case imported role (refinement 1 §5) | 19 | 4 × 1 | Small / 1 | 300 | 840 | 204,600.00 | 204,600.00 | UNMAPPED_ROLE | partial (whitespace) |
| EC-24 | ENG-007: no routed scope (Tester 40 h + QA 20 h, Low/Low/Onshore) | 10 | 0 × 0 | Small / 1 | 0 | 50 | 14,000.00 | 14,000.00 | NO_ROUTED_SCOPE, UNMAPPED_ROLE | no (unmapped in the workbook) |

The D15 sums (Σ line staffed hours = staffed hours, Σ line revenue = revenue, Σ line cost = Σ row cost) hold on every case: True.

Hand checks (independent of the script):
- EC-04a: total build 420, total weeks 14 → PM raw 0.25 × 420 / 14 = 7.5 → ROUND(1.5) = 2 → 10 h/wk ✔ (row shows 10 × 14 = 140).
- EC-04b: 700 / 14 × 0.25 = 12.5 → ROUND(2.5) = 3 → 15 ✔; SA 0.25 × 140 / 14 = 2.5 → ROUND(0.5) = 1 → 5 ✔.
- EC-06a: Consultant 21 h over 8 build weeks: 2.625 → Band 5; weeks = round(21 / 5 = 4.2) = 4 < 8 − 2 + 1 = 7 → no tail; allocated 20 < 21 → LANE_SHORTFALL ✔ (row: 5,5,5,5 then 0).
- EC-06b: 35 h: 4.375 → 5; weeks = round(7) = 7 ≥ 7 → tail Band(2.5) = 5 from week 13 ✔.
- EC-07-400: 400 is not < 400 → Medium → tier 2 → Offshore QA appears and TD = 5 ✔ (staffed 1,260 against 1,060 at 399 h).
- EC-10-6/7: 960 h: 2 builders, ceil(960/160) = 6 → Sprint 0 = 1 (6 ≤ 6) ✔; 1,500 h: 3 builders, ceil(1500/240) = 7 → Sprint 0 = 2 ✔.
- EC-11: DA 300 h needs 15 weeks from week 2 (ends week 16); the project has 10 → truncated to weeks 2..10 = 9 × 20 = 180 h, SCOPED_TRUNCATED ✔.
- EC-19: all lines excluded → the fixed rows (Principal 50 h, TD 50 h) are traced to all lines (build → routed → all, refinement 1 §3) in proportion to their hours; NO_ROUTED_SCOPE.
- EC-22: every line 0 h → the drivers carry 0 h in total, so each fixed row splits 1/n: 25 h per line per row.
- EC-24 (ENG-007): Principal 50 h over Tester 40 h and QA 20 h → 50 × 40/60 = 33.333333, 50 × 20/60 = 16.666667, sum 50.000000 exact.
