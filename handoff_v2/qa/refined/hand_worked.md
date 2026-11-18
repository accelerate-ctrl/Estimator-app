# The refined shared roles, worked by hand

Source of every rule used here: PLAN.md §52.3 (the shared roles) and `handoff_v2/docs/11_V2_ENGINE_SPEC.md`
§5–§9 as it stood before the refinement (everything else). No figure on this page was taken from
`backend/app/engine` or from any program: the arithmetic was done by hand first, typed into `HAND`
in `make_expected.py`, and only then compared with `independent_shared_roles.py`
(`make_expected.py --check`, check 3). Inputs are synthetic.

Honest note on the process: the staffing rows, hours and contingency below agreed with the script
on the first comparison. Seven **cost** totals (H2, H4 to H9) and one revenue total (H9) had first
been typed without being worked; they were then worked by hand (the sums shown below) before the
script was run, and those are the figures here. No figure was changed to match the script.

## 0. The values used

Rule set: the seeded parameters (`handoff_v2/tests/v2_seed_expected.json`) plus `ratioRoles.bands = [10, 20, 40]`.

| | |
|---|---|
| P1 hours per FTE week 40; P2 sprint length 2 weeks | one builder delivers 80 h a sprint |
| Band (P3–P5) | step 5, minimum 5, maximum 40, half rounds up |
| P6 post-build share | 0.5 |
| P7, P8, P9, P11, P12 | 0.25 each |
| P10 Solution Architect minimum | 80 platform build hours |
| Fixed roles | tier 1: Principal 5, Technical Director 0; tier 2: 5 and 5; tier 3: 10 and 10 |
| Size | Small below 400 build hours; Medium to 1,200; Large above |
| Contingency | Low 0, Medium 5 %, High 10 % |
| Ladder | 1 builder to 4 sprints (lane ≤ 320 h); 2 builders, 3 to 6 sprints (≤ 960 h); 3 builders from 6 sprints |
| Phases | pre-kickoff 1; discovery max(2, sprints ÷ 2 rounded down); sprint 0 1 (2 above 6 sprints); build 2 × sprints; UAT = discovery (+1 at High); training 1 to 3 sprints, 3 above 8, else 2; go-live 1; post go-live 2 |

Rates used (bill / cost): Principal Consultant 280 / 123; Technical Director 295 / 130; Project Manager 255 / 90;
Business Analyst Consultant, priced as Consultant, 230 / 80; Solution Architect 275 / 105; Developer 230 / 95;
Consultant 230 / 80; Nearshore Developer 145 / 50; Nearshore Config Specialist 145 / 40; Offshore QA Engineer 85 / 30;
Data Architect 275 / 105.

## 1. The rule, and the rounding on its boundaries

- Weekly build load of a lane = full-time headcount × full-time weekly rate + part-time weekly rate
  (Calc F37 × G37 + I37): what the lane's build rows are staffed at in the first Build week.
- Weekly hours of a shared role = the nearest of the bands to pct × base, a tie going up, the same
  in every week of its span. A base or a percentage of 0: the role is not staffed.

Midpoints of (10, 20, 40): (10 + 20) ÷ 2 = 15 and (20 + 40) ÷ 2 = 30. So:

| pct × base | distance to 10 / 20 / 40 | result |
|---|---|---|
| 0.01 | 9.99 / 19.99 / 39.99 | 10 (below the lowest band still gives the lowest) |
| 3.75 | 6.25 / 16.25 / 36.25 | 10 |
| 14.99 | 4.99 / 5.01 / 25.01 | 10 |
| 15 | 5 / 5 / 25, a tie | **20** (the tie goes up) |
| 15.01 | 5.01 / 4.99 / 24.99 | 20 |
| 29.99 | 19.99 / 9.99 / 10.01 | 20 |
| 30 | 20 / 10 / 10, a tie | **40** |
| 30.01 | 20.01 / 10.01 / 9.99 | 40 |
| 43.75, 500 | above the highest band | 40 |

The general rule on other bands, to show nothing is tied to 10 / 20 / 40: bands (8, 20, 50) have
midpoints 14 and 35, so 13.99 → 8, 14 → 20, 34.99 → 20, 35 → 50; a single band (5) gives 5 for any
positive value; bands (2.5, 7.5) have the midpoint 5, so 4.99 → 2.5 and 5 → 7.5.

## H1. A tie at exactly 15 (→ 20)

Data Cloud, Developer, 360 h. Medium complexity, Low risk, not a new logo, Onshore.

- Largest lane 360 h is above 320, so 2 builders; sprints = max(3, ⌈360 ÷ 160⌉ = 3) = 3; Build = 6 weeks.
- Phases: 1 + 2 + 1 + 6 + 2 + 1 + 1 + 2 = **16 weeks**. Build is weeks 5–10.
- Size: 360 < 400, Small (tier 1); complexity Medium (tier 2); role tier 2.
- Lane: full-time = ⌊360 ÷ (40 × 6)⌋ = 1 at 40; remainder 360 − 240 = 120; part-time rate Band(120 ÷ 6 = 20) = 20
  for round(120 ÷ 20) = 6 weeks. Post-build: full-time Band(40 × 0.5) = 20; part-time (staffed in the last sprint:
  6 ≥ 6 − 2 + 1) Band(20 × 0.5) = 10.
- **Weekly build load = 1 × 40 + 20 = 60. 25 % = 15: a tie between 10 and 20, so 20.**

| Row | Weekly | Weeks | Hours |
|---|---|---|---|
| Principal Consultant | 5 | 1–16 | 80 |
| Technical Director | 5 | 1–16 | 80 |
| Project Manager | 20 | 1–16 | 320 |
| Business Analyst Consultant | 20 | 1–16 | 320 |
| Solution Architect, Data Cloud (360 ≥ 80) | 20 | 1–16 | 320 |
| Developer, full-time | 40, then 20 | 5–10, 11–16 | 240 + 120 = 360 |
| Developer (additional), part-time | 20, then 10 | 5–10, 11–16 | 120 + 60 = 180 |
| Offshore QA Engineer (tier 2) | 20 | 5–16 (12 weeks) | 240 |

Staffed hours: 80 + 80 + 320 + 320 + 320 + 360 + 180 + 240 = **1,900**.
Revenue: 22,400 + 23,600 + 81,600 + 73,600 + 88,000 + (540 × 230 =) 124,200 + (240 × 85 =) 20,400 = **433,800**.
Cost: 9,840 + 10,400 + 28,800 + 25,600 + 33,600 + (540 × 95 =) 51,300 + 7,200 = **166,740**.
Contingency 0 (Low risk).

## H2. Just below the tie at 15 (→ 10)

Data Cloud, Developer, 330 h. Same deal as H1. Same timeline (sprints = max(3, ⌈330 ÷ 160⌉ = 3); 16 weeks; Build 5–10); role tier 2.

- Lane: full-time ⌊330 ÷ 240⌋ = 1; remainder 90; part-time Band(90 ÷ 6 = 15) = 15 for round(90 ÷ 15) = 6 weeks.
  Post-build: full-time 20; part-time Band(15 × 0.5 = 7.5): 7.5 ÷ 5 = 1.5, half rounds up to 2, so 10.
- **Weekly build load = 40 + 15 = 55. 25 % = 13.75, nearer 10 (3.75 away) than 20 (6.25 away): 10.**

| Row | Weekly | Weeks | Hours |
|---|---|---|---|
| Principal Consultant | 5 | 1–16 | 80 |
| Technical Director | 5 | 1–16 | 80 |
| Project Manager | 10 | 1–16 | 160 |
| Business Analyst Consultant | 10 | 1–16 | 160 |
| Solution Architect, Data Cloud | 10 | 1–16 | 160 |
| Developer, full-time | 40, then 20 | 5–10, 11–16 | 360 |
| Developer (additional), part-time | 15, then 10 | 5–10, 11–16 | 90 + 60 = 150 |
| Offshore QA Engineer | 10 | 5–16 | 120 |

Staffed: 80 + 80 + 160 × 3 + 360 + 150 + 120 = **1,270**.
Revenue: 22,400 + 23,600 + 40,800 + 36,800 + 44,000 + (510 × 230 =) 117,300 + 10,200 = **295,100**.
Cost: 9,840 + 10,400 + 14,400 + 12,800 + 16,800 + (510 × 95 =) 48,450 + 3,600 = **116,290**.

H1 against H2: 30 more build hours move every shared role from 10 to 20 and the revenue from 295,100 to 433,800.

## H3. A tie at exactly 30 (→ 40)

Agentforce, Developer, 1,440 h. Low complexity, Medium risk, not a new logo, Onshore.

- Largest lane above 960: 3 builders; sprints = max(6, ⌈1,440 ÷ 240⌉ = 6) = 6; Build 12 weeks.
- Phases: 1 + 3 + 1 + 12 + 3 + 2 + 1 + 2 = **25 weeks** (discovery = 6 ÷ 2 = 3; sprint 0 = 1 since 6 ≤ 6; training 2). Build is weeks 6–17.
- Size: 1,440 > 1,200, Large; role tier 3.
- Lane: full-time ⌊1,440 ÷ (40 × 12)⌋ = 3; remainder 0; no part-timer. Post-build Band(20) = 20 each, 60 for the three.
- **Weekly build load = 3 × 40 = 120. 25 % = 30: a tie between 20 and 40, so 40.**

| Row | Weekly | Weeks | Hours |
|---|---|---|---|
| Principal Consultant | 10 | 1–25 | 250 |
| Technical Director | 10 | 1–25 | 250 |
| Project Manager | 40 | 1–25 | 1,000 |
| Business Analyst Consultant | 40 | 1–25 | 1,000 |
| Solution Architect, Agentforce | 40 | 1–25 | 1,000 |
| Developer, full-time (headcount 3) | 120, then 60 | 6–17, 18–25 | 1,440 + 480 = 1,920 |
| Offshore QA Engineer | 40 | 6–25 (20 weeks) | 800 |

Staffed: 500 + 3,000 + 1,920 + 800 = **6,220**.
Revenue: 70,000 + 73,750 + 255,000 + 230,000 + 275,000 + (1,920 × 230 =) 441,600 + 68,000 = **1,413,350**.
Contingency 5 % = **70,667.50**; with contingency **1,484,017.50**.
Cost: 30,750 + 32,500 + 90,000 + 80,000 + 105,000 + (1,920 × 95 =) 182,400 + 24,000 = **544,650**.

## H4. Just below the tie at 30 (→ 20)

Agentforce, Developer, 1,380 h. Same deal as H3; same timeline (sprints = max(6, ⌈1,380 ÷ 240⌉ = 6); 25 weeks; Build 6–17); Large; tier 3.

- Lane: full-time ⌊1,380 ÷ 480⌋ = 2; remainder 1,380 − 960 = 420; part-time Band(420 ÷ 12 = 35) = 35 for round(420 ÷ 35) = 12 weeks.
  Post-build: full-time 20 each (40 for two); part-time Band(17.5): 17.5 ÷ 5 = 3.5, rounds up to 4, so 20.
- **Weekly build load = 2 × 40 + 35 = 115. 25 % = 28.75, nearer 20 (8.75 away) than 40 (11.25 away): 20.**

| Row | Weekly | Weeks | Hours |
|---|---|---|---|
| Principal Consultant | 10 | 1–25 | 250 |
| Technical Director | 10 | 1–25 | 250 |
| Project Manager | 20 | 1–25 | 500 |
| Business Analyst Consultant | 20 | 1–25 | 500 |
| Solution Architect, Agentforce | 20 | 1–25 | 500 |
| Developer, full-time (headcount 2) | 80, then 40 | 6–17, 18–25 | 960 + 320 = 1,280 |
| Developer (additional), part-time | 35, then 20 | 6–17, 18–25 | 420 + 160 = 580 |
| Offshore QA Engineer | 20 | 6–25 | 400 |

Staffed: 500 + 1,500 + 1,280 + 580 + 400 = **4,260**.
Revenue: 70,000 + 73,750 + 127,500 + 115,000 + 137,500 + (1,860 × 230 =) 427,800 + 34,000 = **985,550**.
Contingency 5 % = **49,277.50**; with contingency **1,034,827.50**.
Cost: 30,750 + 32,500 + 45,000 + 40,000 + 52,500 + (1,860 × 95 =) 176,700 + 12,000 = **389,450**.

H4 against H3: 60 more build hours move the revenue from 985,550 to 1,413,350.

## H5. Three platforms: one under the Solution Architect minimum; a MuleSoft Developer lane with its Data Architect

Financial Services Cloud Developer 200 h and Consultant 100 h; Experience Cloud Consultant 60 h; MuleSoft Developer 90 h.
Medium complexity, High risk, new logo, Nearshore.

- Largest lane 200 h: 1 builder, sprints = ⌈200 ÷ 80⌉ = 3, Build 6 weeks. New logo adds a week only at High complexity: none.
  **16 weeks**, Build 5–10.
- Build hours 450: Medium; role tier 2.
- Lanes (none reaches 240 h, so no full-time person):

| Lane | Rate: Band(hours ÷ 6) | Weeks: round(hours ÷ rate), at most 6 | Allocated | Post-build: Band(rate × 0.5) |
|---|---|---|---|---|
| FSC Developer 200 | 33.33 → 35 | 5.71 → 6 | 210 | 17.5 → 20 |
| FSC Consultant 100 | 16.67 → 15 | 6.67 → 7, held at 6 | 90 (10 short: LANE_SHORTFALL) | 7.5 → 10 |
| Experience Cloud Consultant 60 | 10 → 10 | 6 | 60 | 5 → 5 |
| MuleSoft Developer 90 | 15 → 15 | 6 | 90 | 7.5 → 10 |

- Weekly build load: FSC 35 + 15 = 50; Experience Cloud 10; MuleSoft 15; **all lanes 75**.
- Project Manager, Business Analyst, Offshore QA: 25 % × 75 = 18.75, between 15 and 30: **20**.
- Solution Architect, FSC (300 h ≥ 80): 25 % × 50 = 12.5, below 15: **10**.
- Solution Architect, Experience Cloud: 60 h < 80: **none**. MuleSoft: **none** (no Solution Architect for MuleSoft).
- Data Architect, MuleSoft: 25 % × 15 (the Developer lane) = 3.75, below the lowest band: **10**.

| Row (in output order) | Weekly | Weeks | Hours |
|---|---|---|---|
| Principal Consultant | 5 | 1–16 | 80 |
| Technical Director | 5 | 1–16 | 80 |
| Project Manager | 20 | 1–16 | 320 |
| Business Analyst Consultant | 20 | 1–16 | 320 |
| Solution Architect, Financial Services Cloud | 10 | 1–16 | 160 |
| Nearshore Developer, FSC | 35, then 20 | 5–10, 11–16 | 210 + 120 = 330 |
| Nearshore Config Specialist, FSC | 15, then 10 | 5–10, 11–16 | 90 + 60 = 150 |
| Nearshore Config Specialist, Experience Cloud | 10, then 5 | 5–10, 11–16 | 60 + 30 = 90 |
| Nearshore Developer, MuleSoft | 15, then 10 | 5–10, 11–16 | 90 + 60 = 150 |
| Offshore QA Engineer | 20 | 5–16 | 240 |
| Data Architect, MuleSoft | 10 | 5–16 | 120 |

Staffed: 160 + 640 + 160 + 330 + 150 + 90 + 150 + 240 + 120 = **2,040**.
Revenue: 22,400 + 23,600 + 81,600 + 73,600 + 44,000 + (480 × 145 =) 69,600 + (240 × 145 =) 34,800 + 20,400 + 33,000 = **403,000**.
Contingency 10 % = **40,300**; with contingency **443,300**.
Cost: 9,840 + 10,400 + 28,800 + 25,600 + 16,800 + (480 × 50 =) 24,000 + (240 × 40 =) 9,600 + 7,200 + 12,600 = **144,840**.

## H6. Role tier Low: no Offshore QA

Marketing Cloud Consultant 200 h; Data Cloud Developer 100 h. Low complexity, Low risk, Onshore.

- Largest 200 h: sprints 3, Build 6 weeks, **16 weeks**, Build 5–10. Build hours 300: Small; **role tier 1**.
- Lanes: Marketing Cloud Consultant 35 a week for 6 weeks, post-build 20; Data Cloud Developer 15 for 6 weeks (90 of 100: LANE_SHORTFALL), post-build 10.
- Weekly build load: Marketing Cloud 35; Data Cloud 15; all lanes 50.
- Project Manager, Business Analyst: 25 % × 50 = 12.5 → **10**.
- Solution Architect, Marketing Cloud (200 ≥ 80): 25 % × 35 = 8.75 → **10**. Data Cloud (100 ≥ 80): 25 % × 15 = 3.75 → **10**.
- **Offshore QA: none (role tier 1).** Technical Director: none (0 hours at tier 1). Principal 5.

| Row | Weekly | Weeks | Hours |
|---|---|---|---|
| Principal Consultant | 5 | 1–16 | 80 |
| Project Manager | 10 | 1–16 | 160 |
| Business Analyst Consultant | 10 | 1–16 | 160 |
| Solution Architect, Marketing Cloud | 10 | 1–16 | 160 |
| Solution Architect, Data Cloud | 10 | 1–16 | 160 |
| Consultant, Marketing Cloud | 35, then 20 | 5–10, 11–16 | 330 |
| Developer, Data Cloud | 15, then 10 | 5–10, 11–16 | 150 |

Staffed: 80 + 640 + 330 + 150 = **1,200**.
Revenue: 22,400 + 40,800 + 36,800 + 44,000 + 44,000 + (330 × 230 =) 75,900 + (150 × 230 =) 34,500 = **298,400**.
Cost: 9,840 + 14,400 + 12,800 + 16,800 + 16,800 + (330 × 80 =) 26,400 + (150 × 95 =) 14,250 = **111,290**.

## H7. Decision D12, the scoped hours win

Marketing Cloud Developer 160 h; Marketing Cloud, role "Solution Architect", 400 h. Medium complexity, Medium risk, Onshore.

Since the owner's answer of 2026-11-18 (PLAN §53.9 point 6) the scoped term is rounded to the nearest of
10 / 20 / 40, a tie going up, exactly as the share is; until then it was the workbook's Band of step 5
(which gave 30 here).

- Largest lane 160: sprints 2, Build 4 weeks. Phases 1 + 2 + 1 + 4 + 2 + 1 + 1 + 2 = **14 weeks**, Build 5–8.
- Build hours 160 (the Solution Architect line is not build): Small; role tier 2 from the complexity.
- Lane: full-time ⌊160 ÷ 160⌋ = 1; no remainder. Weekly build load 40.
- Project Manager, Business Analyst, Offshore QA: 25 % × 40 = 10 → **10**.
- Solution Architect, Marketing Cloud: share = nearest of 25 % × 40 = 10 → 10. Scoped = 400 ÷ 14 = 28.57: distance to
  10 / 20 / 40 is 18.57 / 8.57 / 11.43, so 20.
  **The larger is the scoped 20; the row's type is "Scoped hours".**

| Row | Weekly | Weeks | Hours |
|---|---|---|---|
| Principal Consultant | 5 | 1–14 | 70 |
| Technical Director | 5 | 1–14 | 70 |
| Project Manager | 10 | 1–14 | 140 |
| Business Analyst Consultant | 10 | 1–14 | 140 |
| Solution Architect, Marketing Cloud (Scoped hours) | 20 | 1–14 | 280 |
| Developer, full-time | 40, then 20 | 5–8, 9–14 | 160 + 120 = 280 |
| Offshore QA Engineer | 10 | 5–14 (10 weeks) | 100 |

Staffed: 140 + 280 + 280 + 280 + 100 = **1,080** (the 400 scoped hours are staffed as 280). Scope hours 560.
Revenue: 19,600 + 20,650 + 35,700 + 32,200 + (280 × 275 =) 77,000 + 64,400 + 8,500 = **258,050**.
Contingency 5 % = **12,902.50**; with contingency **270,952.50**.
Cost: 8,610 + 9,100 + 12,600 + 11,200 + (280 × 105 =) 29,400 + 26,600 + 3,000 = **100,510**.

## H8. Decision D12 on a tie at 15; and a scoped Architect on a platform with no lane

Marketing Cloud Developer 960 h; Marketing Cloud "Solution Architect" 375 h; Data Cloud "Architect" 100 h. Medium complexity, Low risk, Onshore.

- Largest lane 960: 2 builders (960 ≤ 960); sprints = max(3, ⌈960 ÷ 160⌉ = 6) = 6; Build 12 weeks; **25 weeks**, Build 6–17.
- Build hours 960: Medium; role tier 2.
- Lane: full-time ⌊960 ÷ 480⌋ = 2; no remainder. Weekly build load 80.
- Project Manager, Business Analyst, Offshore QA: 25 % × 80 = 20 → **20**.
- Solution Architect, Marketing Cloud: share 20; scoped 375 ÷ 25 = 15 exactly, the midpoint of 10 and 20: the tie goes up, **20**.
  The two are equal, 20; this calculation labels the row "Scoped hours" when the scoped term is not below the share.
  (Under the workbook's Band the scoped term was 15 and the row was "Share of build hours"; the hours are the same.)
- Solution Architect, Data Cloud: no lane, so no share; scoped 100 ÷ 25 = 4, below the lowest value, so **10**, type "Scoped hours".
  (Under the workbook's Band it was 5. Any scoped Architect hours now staff at least 10 h a week for the whole project:
  here 100 scoped hours become 250.)

| Row | Weekly | Weeks | Hours |
|---|---|---|---|
| Principal Consultant | 5 | 1–25 | 125 |
| Technical Director | 5 | 1–25 | 125 |
| Project Manager | 20 | 1–25 | 500 |
| Business Analyst Consultant | 20 | 1–25 | 500 |
| Solution Architect, Marketing Cloud (Scoped hours) | 20 | 1–25 | 500 |
| Solution Architect, Data Cloud (Scoped hours) | 10 | 1–25 | 250 |
| Developer, full-time (headcount 2) | 80, then 40 | 6–17, 18–25 | 960 + 320 = 1,280 |
| Offshore QA Engineer | 20 | 6–25 | 400 |

Staffed: 250 + 1,000 + 750 + 1,280 + 400 = **3,680**. Scope hours 1,435.
Revenue: 35,000 + 36,875 + 127,500 + 115,000 + (750 × 275 =) 206,250 + 294,400 + 34,000 = **849,025**.
Cost: 15,375 + 16,250 + 45,000 + 40,000 + (750 × 105 =) 78,750 + 121,600 + 12,000 = **328,975**.

## H10. Decision D12 on the boundary at 30

As H7, with 420 scoped Solution Architect hours instead of 400. Medium complexity, Medium risk, Onshore.

- The timeline, the lane and the other roles are those of H7: 14 weeks, Build 5–8, weekly build load 40.
- Solution Architect, Marketing Cloud: share 10. Scoped = 420 ÷ 14 = **30 exactly**, the midpoint of 20 and 40
  (distance 10 to each): the tie goes up, **40**. With 419 hours, 29.93 is nearer 20 and the row is 20.
  30 is not above the highest value, so no RATIO_CAPPED.

| Row | Weekly | Weeks | Hours |
|---|---|---|---|
| Principal Consultant | 5 | 1–14 | 70 |
| Technical Director | 5 | 1–14 | 70 |
| Project Manager | 10 | 1–14 | 140 |
| Business Analyst Consultant | 10 | 1–14 | 140 |
| Solution Architect, Marketing Cloud (Scoped hours) | 40 | 1–14 | 560 |
| Developer, full-time | 40, then 20 | 5–8, 9–14 | 280 |
| Offshore QA Engineer | 10 | 5–14 | 100 |

Staffed: 140 + 280 + 560 + 280 + 100 = **1,360**. Scope hours 580.
Revenue: 19,600 + 20,650 + 35,700 + 32,200 + (560 × 275 =) 154,000 + 64,400 + 8,500 = **335,050**.
Contingency 5 % = **16,752.50**; with contingency **351,802.50**.
Cost: 8,610 + 9,100 + 12,600 + 11,200 + (560 × 105 =) 58,800 + 26,600 + 3,000 = **129,910**.

## H9. The Solution Architect minimum at P10 and just below it

Agentforce Developer 80 h; Experience Cloud Developer 79 h. Low complexity, Low risk, Onshore.

- Largest lane 80: sprints 1, Build 2 weeks. Phases 1 + 2 + 1 + 2 + 2 + 1 + 1 + 2 = **12 weeks**, Build 5–6. Small; role tier 1.
- Agentforce: full-time ⌊80 ÷ 80⌋ = 1; post-build 20. Experience Cloud: no full-time; part-time Band(79 ÷ 2 = 39.5): 39.5 ÷ 5 = 7.9 → 8, so 40,
  for round(79 ÷ 40 = 1.975) = 2 weeks; post-build Band(20) = 20.
- Weekly build load: Agentforce 40; Experience Cloud 40; all lanes 80.
- Project Manager, Business Analyst: 25 % × 80 = 20 → **20**.
- Solution Architect, Agentforce: 80 h is not below 80, so it is staffed: 25 % × 40 = 10 → **10**.
- Solution Architect, Experience Cloud: 79 < 80: **none**, although its weekly load is the same 40.

| Row | Weekly | Weeks | Hours |
|---|---|---|---|
| Principal Consultant | 5 | 1–12 | 60 |
| Project Manager | 20 | 1–12 | 240 |
| Business Analyst Consultant | 20 | 1–12 | 240 |
| Solution Architect, Agentforce | 10 | 1–12 | 120 |
| Developer, Agentforce, full-time | 40, then 20 | 5–6, 7–12 | 80 + 120 = 200 |
| Developer, Experience Cloud, part-time | 40, then 20 | 5–6, 7–12 | 200 |

Staffed: 60 + 480 + 120 + 400 = **1,060**.
Revenue: 16,800 + 61,200 + 55,200 + 33,000 + (400 × 230 =) 92,000 = **258,200**.
Cost: 7,380 + 21,600 + 19,200 + 12,600 + (400 × 95 =) 38,000 = **98,780**.

## What reproduces these figures

- `make_expected.py --check`, check 3 (HAND): every row key, role, platform, type, headcount, weekly vector and row hours,
  and the staffed hours, revenue, cost, contingency, revenue with contingency and check codes of H1–H10. Check 4 (BANDS): §1.
- `workbook_proof.py --cases hand`: the phases, the lane tables, the build rows, the fixed roles and the weekly build
  load of H1–H10 equal the rule workbook recalculated in LibreOffice (`WORKBOOK_PROOF_HAND.md`).
- `hand_worked_cases.json` carries the same ten cases (inputs, the hand-worked rows, and the full expected output in
  the golden structure) for `test_drafts/test_refined_engine.py`.
