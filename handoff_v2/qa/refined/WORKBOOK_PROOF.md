# Workbook proof of the unchanged figures (PLAN 52.3, 52.12)

Workbook: `handoff/sources/estimating/Estimating_Rule_Model.xlsx`, recalculated in LibreOffice (not Excel). Cases: 23; recalculated and equal: 22; not representable in the workbook: 1; differences: 0. Non-shared rows compared with the workbook: 100.

A = derived values and phases; B = every non-shared row (weekly vector, hours, revenue); C = the lane table and the weekly build load read from Calc rows 37-48 (F x G + I); D = today's shared-role rule through the independent calculation against the whole workbook (all rows and totals).

| Case | Result | Non-shared rows | A | B | C | D | Note |
|---|---|---|---|---|---|---|---|
| G-T01 | match | 2 | equal | equal | equal | equal |  |
| G-T02 | match | 4 | equal | equal | equal | equal |  |
| G-T03 | match | 2 | equal | equal | equal | equal |  |
| G-T04 | match | 3 | equal | equal | equal | equal |  |
| G-T05 | match | 4 | equal | equal | equal | equal |  |
| G-T06 | match | 4 | equal | equal | equal | equal |  |
| G-T07 | match | 3 | equal | equal | equal | equal |  |
| G-T08 | match | 8 | equal | equal | equal | equal |  |
| G-T09 | match | 5 | equal | equal | equal | equal |  |
| G-T10 | match | 3 | equal | equal | equal | equal |  |
| G-LT01 | match | 7 | equal | equal | equal | equal |  |
| G-LT01-OFF | match | 7 | equal | equal | equal | equal |  |
| G-LT01-NEAR | match | 7 | equal | equal | equal | equal |  |
| G-LT01-HIGH | match | 7 | equal | equal | equal | equal |  |
| G-MS01 | match | 4 | equal | equal | equal | equal |  |
| G-MS02 | match | 4 | equal | equal | equal | equal |  |
| G-MS03 | match | 7 | equal | equal | equal | differs (expected, see note) | the workbook cannot read 'MuleSoft Anypoint Platform' as MuleSoft (no alias in a SUMIFS), so its own Solution Architect and Data Architect rows differ from the application's reading; rows A, B, C still compared |
| G-MS04 | match | 4 | equal | equal | equal | equal |  |
| G-MS05 | match | 4 | equal | equal | equal | equal |  |
| G-D12a | match | 5 | equal | equal | equal | equal |  |
| G-D12b | match | 3 | equal | equal | equal | equal |  |
| G-UNK | match | 3 | equal | equal | equal | equal |  |
| G-7P | not representable | - | - | - | - | - | 7 platforms > 6; its non-shared rows are compared with the current golden file by `make_expected.py` (check 2) |
