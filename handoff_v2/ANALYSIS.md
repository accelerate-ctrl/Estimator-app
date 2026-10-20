# Version 2 source analysis (Phase 0, 2026-10-20)

What this file is: my own reading of the two checksummed sources against document 11 (the engine
specification) and document 10 (the schema and seed). Nothing here is copied from the documents;
every cell was opened with openpyxl (formulas, not cached values) and the rate card was read row by
row. The workbook dump is reproducible with the command in §5.

## 1. Inputs verified

| Item | Result |
|---|---|
| `sha256sum -c handoff_v2/sources/SHA256SUMS.txt` | `Estimating_Rule_Model.xlsx: OK`, `Rate_Card-2026-10-16.xlsx: OK` (exit 0) |
| Workbook sheets | README, Summary, Parameters, Inputs, Scope, Calc, Matrix |
| `Parameters!A5:D44` | P1–P40 present, in order, IDs in column A, values in column D (table in §2) |
| Builder ladder `Parameters!A48:C50` | (1, 0, 4), (2, 3, 6), (3, 6, blank) |
| Location map `Parameters!A55:C57` | Onshore → Developer / Consultant; Nearshore → Nearshore Developer / Nearshore Config Specialist; Offshore → Offshore Developer / Offshore Developer |
| Calc rows 6–31 and 37–90 | Present at the rows doc 11 cites; nothing shifted |
| Defined names | 83 names, all resolve to the cells doc 11 and doc 10 use (`HrsPerFTE=Parameters!$D$5` … `Grand_Cost=Matrix!$BF$45`, `Grand_Cost_Cont=Matrix!$BF$49`, `Grand_Hours=Matrix!$BD$44`) |
| Rate card | one sheet, 34 data rows, 34 distinct `Resource Role` values, every `Bill Rate Currency` and `Cost Rate Currency` is `USD`; columns B, D, F are role, bill, cost as doc 10 §9 says |
| Rate card vs `v2_seed_expected.json → rates` | identical, 34 of 34 (bill and cost) |
| Workbook parameters vs `v2_seed_expected.json → params` | identical for every P1–P40, the ladder, the location map, Calc E87 (= 1) and Calc I90 at tier 1 (= 0) |

## 2. Parameters as read (`Parameters!A5:D44`)

| ID | Name | Value | Placeholder (col E says so) |
|---|---|---|---|
| P1 | HrsPerFTE | 40 | |
| P2 | SprintLen | 2 | |
| P3 | BandStep | 5 | |
| P4 | BandMin | 5 | |
| P5 | BandMax | 40 | |
| P6 | TailPct | 0.5 | yes |
| P7 | BA_Pct | 0.25 | |
| P8 | PM_Pct | 0.25 | |
| P9 | SA_Pct | 0.25 | |
| P10 | SA_MinHours | 80 | yes |
| P11 | QA_Pct | 0.25 | |
| P12 | DA_Mule_Pct | 0.25 | |
| P13 | Principal_Small | 5 | |
| P14 | Fixed_Med | 5 | |
| P15 | Fixed_High | 10 | |
| P16 | ScopeRate | 20 | |
| P17 | Size_SmallMax | 400 | yes |
| P18 | Size_MedMax | 1200 | yes |
| P19 | Cont_Low | 0 | yes |
| P20 | Cont_Med | 0.05 | yes |
| P21 | Cont_High | 0.1 | yes |
| P22 | PreKick_Base | 1 | |
| P23 | PreKick_NewLogoHigh | 2 | |
| P24 | Disc_Min | 2 | |
| P25 | Sprint0_Threshold | 6 | |
| P26 | Sprint0_Base | 1 | |
| P27 | Sprint0_Large | 2 | |
| P28 | UAT_HighAdd | 1 | |
| P29 | Train_SmallMax | 3 | |
| P30 | Train_Small | 1 | |
| P31 | Train_LargeMin | 8 | |
| P32 | Train_Large | 3 | |
| P33 | Train_Mid | 2 | |
| P34 | GoLive_Weeks | 1 | |
| P35 | Hypercare_Weeks | 2 | |
| P36 | Lbl_Dev | Developer | |
| P37 | Lbl_Cons | Consultant | |
| P38 | Lbl_CM | Change Management Consultant | |
| P39 | Lbl_DA | Data Architect | |
| P40 | Lbl_Mule | MuleSoft | |

The seven placeholders are exactly the ones doc 08 OI-1 lists (P6, P10, P17–P21).

## 3. Document 11, step by step, against the workbook

"agrees" means the formula in the cell is what document 11 says it is. Where the engine is
deliberately different from the workbook the row says "agrees (documented divergence)" and names
the decision.

| Doc 11 step | Workbook cell(s) | Verdict | Evidence (formula as read) |
|---|---|---|---|
| §2 roundHalfUp, Band | every `I`, `K`, `L` lane cell, e.g. `I37` | agrees | `MIN(BandMax,MAX(BandMin,ROUND((H37/Build_Weeks)/BandStep,0)*BandStep))`. Excel/LibreOffice `ROUND(x,0)` rounds half away from zero, which equals half-up for x ≥ 0. `Parameters!E7` states 7.5 → 10, 12.5 → 15 |
| §2 ceil / floor | `B24` (`ROUNDUP`), `F37` (`INT`), `B22` (`ROUNDDOWN`), `F88` (`ROUNDUP`) | agrees | `INT` and `ROUNDDOWN(x,0)` are floor for x ≥ 0 |
| §2 Money | `Matrix!BF6:BF43` (`=BD*BE`), `BF45` (`SUM`), `BF47` (`=Cont_Pct`), `BF48` (`=BF45*BF47`), `BF49` (`=BF45+BF48`) | agrees, with one note | The workbook applies **no rounding** to contingency; doc 11 quantises contingency and the price to 0.01. With the seeded card (whole-dollar rates) and banded hours (multiples of 5) the products are multiples of 5 dollars, so 5 % and 10 % never produce a fraction of a cent and the two agree exactly. A future card with cents could differ by half a cent; the quantisation is the documented rule and is kept |
| §2 Tier | `B13` `=IF(In_Complexity="High",3,IF(In_Complexity="Medium",2,1))`, `B14` `=IF(B12="Large",3,IF(B12="Medium",2,1))` | agrees | |
| §3 normalisation | `E37` `SUMIFS(Scope_Hours,Scope_Platform,B37,Scope_Role,C37)`, `B9`, `B10`, `D86` | agrees (documented divergence) | Excel `SUMIFS` matches text case-insensitively, so "Mulesoft" = "MuleSoft" and also "developer" = "Developer". Doc 11 normalises **platforms** (case, spacing, aliases) and matches **roles** exactly after trim (decision MS). A line whose role is spelt "developer" is excluded by the engine and counted by the workbook. Library roles come from `gsim.role` and are spelt exactly, so no library line is affected; the difference exists only for a hand-typed custom role. Recorded as a risk in BUILD_PLAN R-3 |
| §3 UNKNOWN_PLATFORM | `B11` `=B6-B7-B9-B10` ("must be 0"), `Inputs!B11:B16` | agrees (documented divergence) | In the workbook an unlisted platform's Developer/Consultant hours fall into Unmapped; the engine builds them as their own lane and raises the check (G-UNK) |
| §4 routing: Developer, Consultant | `C37 =Lbl_Dev`, `C38 =Lbl_Cons`, `E37/E38` | agrees | lanes are Platform × {Lbl_Dev, Lbl_Cons} |
| §4 routing: Change Management | `B9 =SUMIFS(Scope_Hours,Scope_Role,Lbl_CM)` | agrees | any platform |
| §4 routing: Data Architect | `B10 =SUMIFS(Scope_Hours,Scope_Role,Lbl_DA)`, `D88 =DAA_Hours` | agrees | any platform; `E43` marks the rule "under review" (OI-3) |
| §4 routing: Solution Architect scope labels | none | agrees (documented divergence) | D12: not in the workbook; in the workbook such rows are Unmapped (`B11`) |
| §4 UNMAPPED_ROLE | `B11` | agrees | the engine reports what the workbook calls "must be 0" |
| §5.1 lane order, 6-platform limit | `Inputs!B11:B16`, `Calc!B37:B48` (`INDEX(In_Platforms,n)` × Dev, Cons) | agrees (documented divergence) | platform order then (Dev, Cons); the workbook stops at 6, the engine does not (G-7P). The workbook keeps a 0-hour lane row; the engine drops it. No staffing difference: a 0-hour lane produces 0-hour rows which the Matrix prints as blank rows |
| §5.2 totalBuild, largest | `B7 =SUM(Lane_Hours)`, `B8 =MAX(Lane_Hours)` | agrees | |
| §5.3 cmHours, daHours | `B9`, `B10` | agrees | |
| §5.4 size | `B12 =IF(Total_Build<Size_SmallMax,"Small",IF(Total_Build<=Size_MedMax,"Medium","Large"))` | agrees | strict `<` at P17, `<=` at P18 |
| §5.5 roleTier | `B15 =MAX(B13,B14)` | agrees | |
| §5.6 contingencyPct | `B16 =IF(In_Risk="High",Cont_High,IF(In_Risk="Medium",Cont_Med,Cont_Low))` | agrees | |
| §6 builders | `B17 =IF(H_Max=0,0,IF(H_Max<=HrsPerFTE*SprintLen*Ladder_Max1,1,IF(H_Max<=2*HrsPerFTE*SprintLen*Ladder_Max2,2,3)))` | agrees | the three rungs hard-wired: 1 if ≤ 1×80×4 = 320, 2 if ≤ 2×80×6 = 960, else 3. Doc 11's general ladder rule gives the same answers for the seeded ladder. `Parameters!A51` says a fourth rung needs a formula change; the engine's generalisation is the documented superset |
| §6 sprints, buildWeeks | `B24 =IF(H_Max=0,0,SprintLen*MAX(INDEX(Ladder_Min,Lead_Builders),ROUNDUP(H_Max/(Lead_Builders*HrsPerFTE*SprintLen),0)))`, `B31 =Build_Weeks/SprintLen` | agrees | |
| §6 pre | `B21 =IF(AND(In_NewLogo="Y",In_Complexity="High"),PreKick_NewLogoHigh,PreKick_Base)` | agrees | |
| §6 disc | `B22 =MAX(Disc_Min,ROUNDDOWN(Sprints/2,0))` | agrees | |
| §6 s0 | `B23 =IF(Sprints<=Sprint0_Threshold,Sprint0_Base,Sprint0_Large)` | agrees | |
| §6 build | `B24` | agrees | |
| §6 uat | `B25 =B22+IF(In_Complexity="High",UAT_HighAdd,0)` | agrees | |
| §6 train | `B26 =IF(Sprints<=Train_SmallMax,Train_Small,IF(Sprints>Train_LargeMin,Train_Large,Train_Mid))` | agrees | |
| §6 golive, post | `B27 =GoLive_Weeks`, `B28 =Hypercare_Weeks` | agrees | workbook labels "Go-Live", "Hypercare" |
| §6 contiguity, totalWeeks | `C21 =1`, `Cn =D(n−1)+1`, `Dn =Cn+Bn−1`, `B30 =D28` | agrees | a 0-week phase has `D = C − 1` in the workbook (its "end" precedes its start); doc 10 stores NULL weeks for it, which is the same fact |
| §7.1 resource | `D37 =INDEX(LocMap_Dev,MATCH(In_Location,LocMap_Loc,0))`, `D38` with `LocMap_Cfg` | agrees | |
| §7.1 ft | `F37 =IF(OR(E37=0,Build_Weeks=0),0,INT(E37/(HrsPerFTE*Build_Weeks)))` | agrees | |
| §7.1 ftRate | `G37 =IF(F37>0,HrsPerFTE,0)` | agrees | |
| §7.1 rem | `H37 =E37-F37*G37*Build_Weeks` | agrees | |
| §7.1 pRate | `I37 =IF(OR(H37<=0,Build_Weeks=0),0,Band(H37/Build_Weeks))` | agrees | |
| §7.1 pWeeks | `J37 =IF(I37=0,0,MIN(Build_Weeks,MAX(1,ROUND(H37/I37,0))))` | agrees | |
| §7.1 ftTail | `K37 =IF(OR(F37=0,TailPct=0),0,Band(G37*TailPct))` | agrees | per person; the row carries `F37*K37` (`L53 =F37*K37`) |
| §7.1 pTail | `L37 =IF(OR(I37=0,TailPct=0,J37<Build_Weeks-SprintLen+1),0,Band(I37*TailPct))` | agrees | tail only when the partial is staffed in the final sprint |
| §7.1 allocated, variance | `M37 =F37*G37*Build_Weeks+I37*J37`, `N37 =M37-E37` | agrees | `Summary!B28 =MIN(Calc!N37:N48)` is the workbook's own shortfall check |
| §7.1 full-time row segments | `row 53`: `G53 =Build_Start`, `H53 =Build_End`, `I53 =F37*G37`, `J53 =Build_End+1`, `K53 =Total_Weeks`, `L53 =F37*K37`, `C53 =F37` | agrees | |
| §7.1 part-time row segments | `row 54`: `B54 =IF(F37>0,B37&" (additional)",B37)`, `C54 =IF(I37>0,1,0)`, `G54 =Build_Start`, `H54 =Build_Start+J37-1`, `I54 =I37`, `J54 =Build_End+1`, `K54 =Total_Weeks`, `L54 =L37` | agrees | |
| §7.2 ratio formula | `I77 =IF(OR(D77=0,F77<=0),0,Band(E77*D77/F77))` and the same in rows 78–87 | agrees | the check RATIO_CAPPED is the engine's name for `MIN(BandMax, …)` having clipped |
| §7.2 BA | row 77: `D77 =Total_Build`, `E77 =BA_Pct`, `G77 =1`, `H77 =Total_Weeks` | agrees | |
| §7.2 PM | row 78: `D78 =Total_Build`, `E78 =PM_Pct`, span 1..Total_Weeks | agrees | |
| §7.2 Offshore QA | row 85: `D85 =IF(Tier>=2,Total_Build,0)`, `E85 =QA_Pct`, `F85 =Total_Weeks-Build_Start+1`, `G85 =Build_Start` | agrees | workbook row label is "Offshore QA"; the staffed name "Offshore QA Engineer" is decision RC and the rate-card name |
| §7.2 DA MuleSoft | row 86: `D86 =SUMIFS(Lane_Hours,Lane_Platforms,Lbl_Mule,Lane_Roles,Lbl_Dev)`, `E86 =DA_Mule_Pct`, span Build_Start..Total_Weeks | agrees | Developer lane only, hence MULESOFT_CONSULTANT |
| §7.2 CM | row 87: `D87 =CM_Hours`, `E87 = 1` (a constant, not a Parameter), span 1..Total_Weeks | agrees | doc 10 reads E87 into `ratioRoles.changeManagementPct` |
| §7.3 SA eligibility | `D79 =IF(OR(B79="",B79=Lbl_Mule),0,IF(SUMIFS(Lane_Hours,Lane_Platforms,B79)<SA_MinHours,0,SUMIFS(Lane_Hours,Lane_Platforms,B79)))`, rows 79–84 one per `In_Platforms` slot | agrees | platform build hours = Dev + Cons lanes; no SA for `Lbl_Mule`; `< SA_MinHours` → 0 |
| §7.3 D12 scoped SA | none | agrees (documented divergence) | the max(share, Band(scoped/totalWeeks)) rule is D12 only; the golden cases G-D12a/b are checked against the workbook with D12 off |
| §7.4 DA assessment | row 88: `F88 =IF(D88=0,0,ROUNDUP(D88/ScopeRate,0))`, `G88 =Disc_Start`, `H88 =MIN(Total_Weeks,G88+F88-1)`, `I88 =IF(D88=0,0,ScopeRate)` | agrees | SCOPED_TRUNCATED is the engine's name for `MIN(Total_Weeks, …)` having clipped; `O88` says "rule under review" |
| §7.5 Principal | `I89 =IF(Tier=3,Fixed_High,IF(Tier=2,Fixed_Med,Principal_Small))`, span 1..Total_Weeks | agrees | |
| §7.5 Technical Director | `I90 =IF(Tier=3,Fixed_High,IF(Tier=2,Fixed_Med,0))` | agrees | the tier-1 `0` is a constant in the formula; doc 10 reads it into `fixedRoles.technicalDirectorLowHrsPerWeek` |
| §7.5 rows dropped at 0 hours | `Matrix!C6 =Calc!C53`, `C89 =IF(I89>0,1,0)` | agrees | headcount 0 rows exist on the Matrix as blank-hour rows; the engine does not store them (doc 10 §4.5 `hours > 0`) |
| §8 weeks | `Matrix!D6 =IF(AND(D$5>=Calc!$G53,D$5<=Calc!$H53),Calc!$I53,0)+IF(AND(D$5>=Calc!$J53,D$5<=Calc!$K53),Calc!$L53,0)` | agrees | a week's hours = SegA + SegB where the week falls inside each |
| §8 order | Matrix rows 6–43 = Calc rows 53–90: lanes (Dev ft, Dev pt, Cons ft, Cons pt per platform) then BA, PM, SA ×6, QA, DA Mule, CM, DAA, Principal, TD | **disagrees (documented)** | doc 11 §8 orders principal, technicalDirector, projectManager, businessAnalyst, solutionArchitect, build, offshoreQa, dataArchitectMulesoft, dataArchitectAssessment, changeManagement. The expected vectors (`v2_golden_expected.json`) use the doc 11 order (G-T01 row 1 is Principal Consultant). Totals do not depend on order. The engine follows doc 11 and the golden file; the parity harness compares rows by (role, platform, type), not by position |
| §8 pricing | `Matrix!BE6 =IFERROR(INDEX(Rate_Values,MATCH(A6,Rate_Roles,0)),0)`, `BF6 =BD6*BE6` | agrees | a missing rate is 0 (MISSING_RATE); the workbook has one rate column (bill); cost rates are v2 (D22) |
| §8 pricedAs | `Inputs!A26` "Business Analyst Consultant" is a Rate_Roles entry; the rate card has no such role | agrees (decision RC) | priced as Consultant |
| §9 staffedHours | `Matrix!BD44 =SUM(BD6:BD43)` (`Grand_Hours`) | agrees | |
| §9 revenue | `BF45 =SUM(BF6:BF43)` (`Grand_Cost`) | agrees | the workbook's word is "cost" (doc 11 terminology warning) |
| §9 contingency, price | `BF48 =BF45*BF47`, `BF49 =BF45+BF48` | agrees (see Money note) | |
| §9 cost, margin | none | agrees (D22 amended) | cost rate × hours and the two margins are v2 additions with no workbook cell |
| §10 D15 traceability | none | agrees (D15) | no workbook equivalent |
| §12 size override | `B12` only | agrees | the workbook has no size input (B3) |

**Summary.** 52 steps checked: 51 agree with the cell they cite; one (row order) disagrees with the Matrix order and agrees with the golden file, so the engine follows doc 11 and the parity harness compares rows by key. Six divergences are the documented decisions (MS normalisation of platforms but not roles, UNKNOWN_PLATFORM lanes, 7+ platforms, D12, D15, cost/margin).

## 4. Other things the sources say that the documents do not stress

1. `README!A32`: "6 platforms, 500 scope rows, 52 weeks. The Summary tab warns if the timeline exceeds 52 weeks." The Matrix has 52 week columns (D..BC). A parity run above 52 weeks cannot be read from the Matrix; the 300-line / 60-week performance case (NFR-001) is therefore engine-only, and any parity edge case stays ≤ 52 weeks.
2. `Inputs!A21:A33` rate roles: Developer, Nearshore Developer, Offshore Developer, Consultant, Nearshore Config Specialist, Business Analyst Consultant, Project Manager, Solution Architect, **Offshore QA**, Data Architect, Change Management Consultant, Principal Consultant, Technical Director (13). The seeded `staffing.roleNames` and `locationMap` cover all of them, with "Offshore QA" printed as "Offshore QA Engineer" (RC).
3. `Scope!A2`: roles must be one of the four labels; the sheet has 500 rows (`Scope_Hours = Scope!$F$5:$F$504`).
4. The workbook's cached values are a worked FSC example (480 build h, 19 weeks, 1,315 staffed h, rates blank). They are not a golden case and are not used.
5. `Calc!B11` counts SA-labelled scope rows as unmapped; the D12 cases rely on this to be workbook-checkable with D12 off.

## 5. Reproducing this analysis

```
python3 -I handoff_v2/qa/analysis/dump_workbook.py handoff_v2/sources/Estimating_Rule_Model.xlsx   # formulas and cached values
python3 -I handoff_v2/qa/analysis/dump_rate_card.py handoff_v2/sources/Rate_Card-2026-10-16.xlsx
```
