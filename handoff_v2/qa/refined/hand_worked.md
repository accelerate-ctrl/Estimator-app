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

## H7. Solution Architect scope hours are excluded; the platform keeps its share

The owner, 2026-11-18: "Follow the files". The rule workbook's Scope tab, the rules specification (§4 and D10) and
the reference engine recognise four scope roles: Developer, Consultant, Change Management Consultant, Data Architect.
A scope line with any other role, "Solution Architect" and "Architect" included, is excluded from every calculation
and reported (`UNMAPPED_ROLE`, the line listed with its hours); it never blocks. Decision D12 is removed: a Solution
Architect row comes only from the share.

Marketing Cloud Developer 160 h; Marketing Cloud, role "Solution Architect", 400 h. Medium complexity, Medium risk, Onshore.

- The 400 h line is excluded and reported. Scope hours 560, of which 400 excluded; build hours 160.
- Largest lane 160: sprints 2, Build 4 weeks. Phases 1 + 2 + 1 + 4 + 2 + 1 + 1 + 2 = **14 weeks**, Build 5–8.
- Small; role tier 2 from the complexity. Lane: full-time 1; weekly build load 40.
- Project Manager, Business Analyst, Offshore QA: 25 % × 40 = 10 → **10**.
- Solution Architect, Marketing Cloud: platform build hours 160 ≥ 80; 25 % × 40 = 10 → **10**, "Share of build hours".

| Row | Weekly | Weeks | Hours |
|---|---|---|---|
| Principal Consultant | 5 | 1–14 | 70 |
| Technical Director | 5 | 1–14 | 70 |
| Project Manager | 10 | 1–14 | 140 |
| Business Analyst Consultant | 10 | 1–14 | 140 |
| Solution Architect, Marketing Cloud (Share of build hours) | 10 | 1–14 | 140 |
| Developer, full-time | 40, then 20 | 5–8, 9–14 | 160 + 120 = 280 |
| Offshore QA Engineer | 10 | 5–14 (10 weeks) | 100 |

Staffed: 140 + 280 + 140 + 280 + 100 = **940**. Check: `UNMAPPED_ROLE` (400 h).
Revenue: 19,600 + 20,650 + 35,700 + 32,200 + (140 × 275 =) 38,500 + 64,400 + 8,500 = **219,550**.
Contingency 5 % = **10,977.50**; with contingency **230,527.50**.
Cost: 8,610 + 9,100 + 12,600 + 11,200 + (140 × 105 =) 14,700 + 26,600 + 3,000 = **85,810**.
(With decision D12 this case was 1,220 hours and 296,550.)

## H8. "Solution Architect" and "Architect" scope hours excluded; a platform with no lane gets no row

Marketing Cloud Developer 960 h; Marketing Cloud "Solution Architect" 375 h; Data Cloud "Architect" 100 h. Medium complexity, Low risk, Onshore.

- Both architect lines are excluded and reported (475 h). Build hours 960.
- Largest lane 960: 2 builders; sprints 6; Build 12 weeks; **25 weeks**, Build 6–17. Medium; role tier 2.
- Lane: full-time 2. Weekly build load 80.
- Project Manager, Business Analyst, Offshore QA: 25 % × 80 = 20 → **20**.
- Solution Architect, Marketing Cloud: 25 % × 80 = 20 → **20**, "Share of build hours".
- Data Cloud has no lane: **no Solution Architect row**.

| Row | Weekly | Weeks | Hours |
|---|---|---|---|
| Principal Consultant | 5 | 1–25 | 125 |
| Technical Director | 5 | 1–25 | 125 |
| Project Manager | 20 | 1–25 | 500 |
| Business Analyst Consultant | 20 | 1–25 | 500 |
| Solution Architect, Marketing Cloud (Share of build hours) | 20 | 1–25 | 500 |
| Developer, full-time (headcount 2) | 80, then 40 | 6–17, 18–25 | 960 + 320 = 1,280 |
| Offshore QA Engineer | 20 | 6–25 | 400 |

Staffed: 250 + 1,000 + 500 + 1,280 + 400 = **3,430**. Check: `UNMAPPED_ROLE` (475 h).
Revenue: 35,000 + 36,875 + 127,500 + 115,000 + (500 × 275 =) 137,500 + 294,400 + 34,000 = **780,275**.
Cost: 15,375 + 16,250 + 45,000 + 40,000 + (500 × 105 =) 52,500 + 121,600 + 12,000 = **302,725**.
(With decision D12 this case was 3,555 hours and 814,650.)

## H10. Scoped Solution Architect hours on a platform over the minimum and on one under it

H9 with two more lines: Agentforce "Solution Architect" 120 h and Experience Cloud "Solution Architect" 120 h. Low complexity, Low risk, Onshore.

- Both lines are excluded and reported (240 h). Nothing else moves: build hours 159, 12 weeks, Build 5–6, weekly build load 80.
- Agentforce: build hours 80 ≥ 80, so the share: 25 % × 40 = 10 → **10 h a week, "Share of build hours"**. The 120 scoped hours add nothing.
- Experience Cloud: build hours 79 < 80: **no Solution Architect row**, whatever was scoped.
- Every row and every total is H9's: staffed **1,060**, revenue **258,200**, cost **98,780**; the only difference is the check `UNMAPPED_ROLE`.

## H11. A library Solution Architect item chosen as Developer (the role in effect, package P12)

The owner, 2026-11-18: "The estimator cannot change the role in the library line but during the estimation upfront it
can. Do not replace the library items at all cost." The line keeps its library snapshot (role Solution Architect); the
estimate line carries a chosen role, and every rule reads the role in effect: the chosen role when set, else the
library role.

Marketing Cloud Developer 160 h (custom); a library Marketing Cloud item whose role is Solution Architect, 400 h, chosen
as **Developer**. Medium complexity, Medium risk, Onshore (the deal of H7).

- Both lines are Developer on Marketing Cloud: **one lane of 560 h**. Build hours 560: Medium; role tier 2.
- Largest lane 560 > 320: 2 builders; sprints = max(3, ⌈560 ÷ 160⌉ = 4) = 4; Build 8 weeks.
  Phases 1 + 2 (max(2, 4 ÷ 2)) + 1 + 8 + 2 + 2 (4 sprints: neither ≤ 3 nor > 8) + 1 + 2 = **19 weeks**, Build 5–12.
- Lane: full-time ⌊560 ÷ 320⌋ = 1; remainder 240; part-time Band(240 ÷ 8 = 30) = 30 for 8 weeks (240 staffed: no
  shortfall). After Build: full-time Band(40 × 0.5) = 20; part-time (8 ≥ 8 − 2 + 1) Band(30 × 0.5 = 15) = 15.
  Weekly build load 40 + 30 = **70**.
- Project Manager, Business Analyst, Offshore QA: 25 % × 70 = 17.5, nearest of 10 / 20 / 40 → **20**.
- Solution Architect, Marketing Cloud: platform build hours 560 ≥ 80; 25 % × 70 = 17.5 → **20**. No line is excluded:
  no `UNMAPPED_ROLE`.

| Row | Weekly | Weeks | Hours |
|---|---|---|---|
| Principal Consultant | 5 | 1–19 | 95 |
| Technical Director | 5 | 1–19 | 95 |
| Project Manager | 20 | 1–19 | 380 |
| Business Analyst Consultant | 20 | 1–19 | 380 |
| Solution Architect, Marketing Cloud (Share of build hours) | 20 | 1–19 | 380 |
| Developer, full-time | 40, then 20 | 5–12, 13–19 | 320 + 140 = 460 |
| Developer, part-time (Marketing Cloud (additional)) | 30, then 15 | 5–12, 13–19 | 240 + 105 = 345 |
| Offshore QA Engineer | 20 | 5–19 (15 weeks) | 300 |

Staffed: 95 + 95 + 380 + 380 + 380 + 460 + 345 + 300 = **2,435**. Checks: none.
Revenue: 26,600 + 28,025 + 96,900 + 87,400 + 104,500 + (460 × 230 =) 105,800 + (345 × 230 =) 79,350 + 25,500 = **554,075**.
Contingency 5 % = **27,703.75**; with contingency **581,778.75**.
Cost: 11,685 + 12,350 + 34,200 + 30,400 + 39,900 + (460 × 95 =) 43,700 + (345 × 95 =) 32,775 + 9,000 = **214,010**.

## H12. The same item chosen as Consultant: a second lane

As H11 with the chosen role **Consultant**.

- Two Marketing Cloud lanes: Developer 160, Consultant 400. Build hours 560: Medium; tier 2.
- Largest lane 400 > 320: 2 builders; sprints = max(3, ⌈400 ÷ 160⌉ = 3) = 3; Build 6 weeks.
  Phases 1 + 2 + 1 + 6 + 2 + 1 (3 sprints) + 1 + 2 = **16 weeks**, Build 5–10.
- Developer lane 160: full-time ⌊160 ÷ 240⌋ = 0; part-time Band(160 ÷ 6 = 26.67) = 25 for 6 weeks = 150, 10 h short;
  after Build Band(12.5) = 15 (12.5 ÷ 5 = 2.5 rounds up). Load 25.
- Consultant lane 400: full-time 1 (240); remainder 160, part-time 25 for 6 weeks = 150, 10 h short; after Build
  20 and 15. Load 40 + 25 = 65. Both lanes raise `LANE_SHORTFALL`.
- Weekly build load 25 + 65 = **90**. Project Manager, Business Analyst, Offshore QA, and the Marketing Cloud Solution
  Architect: 25 % × 90 = 22.5 → **20**.

| Row | Weekly | Weeks | Hours |
|---|---|---|---|
| Principal Consultant | 5 | 1–16 | 80 |
| Technical Director | 5 | 1–16 | 80 |
| Project Manager | 20 | 1–16 | 320 |
| Business Analyst Consultant | 20 | 1–16 | 320 |
| Solution Architect, Marketing Cloud | 20 | 1–16 | 320 |
| Developer, part-time (Marketing Cloud) | 25, then 15 | 5–10, 11–16 | 150 + 90 = 240 |
| Consultant, full-time | 40, then 20 | 5–10, 11–16 | 240 + 120 = 360 |
| Consultant, part-time (Marketing Cloud (additional)) | 25, then 15 | 5–10, 11–16 | 240 |
| Offshore QA Engineer | 20 | 5–16 (12 weeks) | 240 |

Staffed: 80 + 80 + 320 + 320 + 320 + 240 + 360 + 240 + 240 = **2,200**. Check: `LANE_SHORTFALL`.
Revenue: 22,400 + 23,600 + 81,600 + 73,600 + 88,000 + 55,200 + (360 × 230 =) 82,800 + 55,200 + 20,400 = **502,800**.
Contingency 5 % = **25,140**; with contingency **527,940**.
Cost: 9,840 + 10,400 + 28,800 + 25,600 + 33,600 + (240 × 95 =) 22,800 + (360 × 80 =) 28,800 + (240 × 80 =) 19,200 + 7,200 = **186,240**.

## H13. The same item chosen back to its library role

As H11 with no chosen role (back to Solution Architect, the library's). The role in effect is Solution Architect, which
the rules do not count: the 400 h are excluded and reported, and every figure is H7's: **940** staffed hours, revenue
**219,550**, with contingency **230,527.50**, cost **85,810**, check `UNMAPPED_ROLE`. The calculation reproduces H7
row for row (`make_expected.py` compares the two).

**Proof in the rule workbook.** `workbook_proof.py --cases hand` writes the role in effect into the Scope tab (H11:
Developer; H12: Consultant; H13: Solution Architect, which the workbook leaves out) and recalculates: H11, H12 and H13
equal the workbook on every non-shared row and on the weekly build load.

## What reproduces these figures

- `make_expected.py --check`, check 3 (HAND): every row key, role, platform, type, headcount, weekly vector and row hours,
  and the staffed hours, revenue, cost, contingency, revenue with contingency and check codes of H1–H13. Check 4 (BANDS): §1.
- `workbook_proof.py --cases hand`: the phases, the lane tables, the build rows, the fixed roles and the weekly build
  load of H1–H13 equal the rule workbook recalculated in LibreOffice (`WORKBOOK_PROOF_HAND.md`).
- `hand_worked_cases.json` carries the same thirteen cases (inputs, the hand-worked rows, and the full expected output in
  the golden structure) for `test_drafts/test_refined_engine.py`.
