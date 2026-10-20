# Workbook parity (Gate 3 §2)

Cases: 70 · match: 63 · explained (a documented divergence: alias or whitespace normalisation, D12, 7+ platforms): 3 · engine-only: 4 · unexplained differences: 0

Each representable case was written into a copy of the real workbook (Inputs and Scope), recalculated headlessly with LibreOffice, and compared with the engine row by row (role, platform, weekly vector, hours, revenue), on the derived values, the phases and the totals to the cent.

| Case | Result | Note | Differences |
|---|---|---|---|
| G-T01 | match |  | — |
| G-T02 | match |  | — |
| G-T03 | match |  | — |
| G-T04 | match |  | — |
| G-T05 | match |  | — |
| G-T06 | match |  | — |
| G-T07 | match |  | — |
| G-T08 | match |  | — |
| G-T09 | match |  | — |
| G-T10 | match |  | — |
| G-LT01 | match | D12 off | — |
| G-LT01-OFF | match | D12 off | — |
| G-LT01-NEAR | match | D12 off | — |
| G-LT01-HIGH | match | D12 off | — |
| G-MS01 | match |  | — |
| G-MS02 | match |  | — |
| G-MS03 | explained | partial (alias: the workbook cannot normalise 'MuleSoft Anypoint Platform' to P40; the engine equals G-LT01) | rows: engine [('Business Analyst Consultant', 'All'), ('Change Management Consultant', 'All'), ('Consultant', 'Financial Services Cloud'), ('Data Architect', 'Migration Assessment'), ('Data Architect', 'MuleSoft'), ('Developer', 'Financial Services Cloud'), ('Developer', 'MuleSoft'), ('Offshore QA Engineer', 'All'), ('Principal Consultant', 'All'), ('Project Manager', 'All'), ('Solution Architect', 'Financial Services Cloud'), ('Technical Director', 'All')] != workbook [('Business Analyst Consultant', 'All'), ('Change Management Consultant', 'All'), ('Consultant', 'Financial Services Cloud'), ('Data Architect', 'Migration Assessment'), ('Developer', 'Financial Services Cloud'), ('Developer', 'MuleSoft'), ('Offshore QA Engineer', 'All'), ('Principal Consultant', 'All'), ('Project Manager', 'All'), ('Solution Architect', 'Financial Services Cloud'), ('Technical Director', 'All')]<br>staffed: engine 1120 != workbook 1070<br>revenue: engine 268800.00 != workbook 255050<br>contingency: engine 13440.00 != workbook 12752.5<br>price: engine 282240.00 != workbook 267802.5 |
| G-MS04 | match |  | — |
| G-MS05 | match |  | — |
| G-D12a | match | D12 off | — |
| G-D12b | match | D12 off | — |
| G-UNK | match |  | — |
| G-7P | engine-only | engine-only: 7 platforms > 6 | — |
| EC-01-320 | match |  | — |
| EC-01-321 | match |  | — |
| EC-01-480 | match |  | — |
| EC-01-481 | match |  | — |
| EC-01-960 | match |  | — |
| EC-01-961 | match |  | — |
| EC-02 | match |  | — |
| EC-03a | match |  | — |
| EC-03b | match |  | — |
| EC-03c | match | D12 off | — |
| EC-04a | match |  | — |
| EC-04b | match |  | — |
| EC-05a | match |  | — |
| EC-05b | engine-only | engine-only: 10 platforms > 6 | — |
| EC-06a | match |  | — |
| EC-06b | match |  | — |
| EC-07-399 | match |  | — |
| EC-07-400 | match |  | — |
| EC-07-1200 | match |  | — |
| EC-07-1201 | match |  | — |
| EC-08 | match |  | — |
| EC-09a | match |  | — |
| EC-09b | match |  | — |
| EC-09c | match |  | — |
| EC-10-6 | match |  | — |
| EC-10-7 | match |  | — |
| EC-10-t3 | match |  | — |
| EC-10-t4 | match |  | — |
| EC-10-t8 | match |  | — |
| EC-10-t9 | match |  | — |
| EC-11 | match |  | — |
| EC-12a | match |  | — |
| EC-12b | match |  | — |
| EC-12c | engine-only | engine-only: 9 platforms > 6 | — |
| EC-13 | match |  | — |
| EC-14 | explained | partial (whitespace: 'data  cloud ' is not 'Data Cloud' to a SUMIFS; case alone matches) | sprints: engine 3 != workbook 2<br>build_weeks: engine 6 != workbook 4<br>total_weeks: engine 16 != workbook 14<br>phase build: engine (6,5,10) != workbook (4,5,8)<br>phase uat: engine (2,11,12) != workbook (2,9,10)<br>phase train: engine (1,13,13) != workbook (1,11,11)<br>phase golive: engine (1,14,14) != workbook (1,12,12)<br>phase post: engine (2,15,16) != workbook (2,13,14)<br>row Business Analyst Consultant/All: engine weekly ['5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5'] h=80 rev=18400.00 != workbook ['5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5'] h=70 rev=16100<br>row Consultant/Data Cloud: engine weekly ['0', '0', '0', '0', '10', '10', '10', '10', '10', '0', '5', '5', '5', '5', '5', '5'] h=80 rev=18400.00 != workbook ['0', '0', '0', '0', '15', '15', '15', '0', '10', '10', '10', '10', '10', '10'] h=105 rev=24150<br>row Developer/Data Cloud: engine weekly ['0', '0', '0', '0', '35', '35', '35', '35', '35', '35', '20', '20', '20', '20', '20', '20'] h=330 rev=75900.00 != workbook ['0', '0', '0', '0', '25', '25', '25', '25', '15', '15', '15', '15', '15', '15'] h=190 rev=43700<br>row Offshore QA Engineer/All: engine weekly ['0', '0', '0', '0', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5'] h=60 rev=5100.00 != workbook ['0', '0', '0', '0', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5'] h=50 rev=4250<br>row Principal Consultant/All: engine weekly ['5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5'] h=80 rev=22400.00 != workbook ['5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5'] h=70 rev=19600<br>row Project Manager/All: engine weekly ['5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5'] h=80 rev=20400.00 != workbook ['5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5'] h=70 rev=17850<br>row Solution Architect/Data Cloud: engine weekly ['5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5'] h=80 rev=22000.00 != workbook ['5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5'] h=70 rev=19250<br>row Technical Director/All: engine weekly ['5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5'] h=80 rev=23600.00 != workbook ['5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5'] h=70 rev=20650<br>staffed: engine 870 != workbook 695<br>revenue: engine 206200.00 != workbook 165550<br>contingency: engine 10310.00 != workbook 8277.5<br>price: engine 216510.00 != workbook 173827.5<br>LANE_SHORTFALL: engine False != workbook shortfall -5 |
| EC-15 | match |  | — |
| EC-16 | match |  | — |
| EC-17a | match |  | — |
| EC-17b | match |  | — |
| EC-18 | match | D12 off | — |
| EC-19 | match |  | — |
| EC-20 | match | D12 off | — |
| EC-21 | engine-only | engine-only: 9 platforms > 6 | — |
| EC-22 | match |  | — |
| EC-23 | explained | partial (whitespace) | sprints: engine 4 != workbook 3<br>build_weeks: engine 8 != workbook 6<br>total_weeks: engine 19 != workbook 16<br>phase build: engine (8,5,12) != workbook (6,5,10)<br>phase uat: engine (2,13,14) != workbook (2,11,12)<br>phase train: engine (2,15,16) != workbook (1,13,13)<br>phase golive: engine (1,17,17) != workbook (1,14,14)<br>phase post: engine (2,18,19) != workbook (2,15,16)<br>row Business Analyst Consultant/All: engine weekly ['5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5'] h=95 rev=21850.00 != workbook ['5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5'] h=80 rev=18400<br>row Developer/Data Cloud: engine weekly ['0', '0', '0', '0', '40', '40', '40', '40', '40', '40', '40', '40', '20', '20', '20', '20', '20', '20', '20'] h=460 rev=105800.00 != workbook ['0', '0', '0', '0', '35', '35', '35', '35', '35', '35', '20', '20', '20', '20', '20', '20'] h=330 rev=75900<br>row Principal Consultant/All: engine weekly ['5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5'] h=95 rev=26600.00 != workbook ['5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5'] h=80 rev=22400<br>row Project Manager/All: engine weekly ['5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5'] h=95 rev=24225.00 != workbook ['5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5'] h=80 rev=20400<br>row Solution Architect/Data Cloud: engine weekly ['5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5'] h=95 rev=26125.00 != workbook ['5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5', '5'] h=80 rev=22000<br>staffed: engine 840 != workbook 650<br>revenue: engine 204600.00 != workbook 159100<br>price: engine 204600.00 != workbook 159100 |
| EC-24 | match |  | — |
