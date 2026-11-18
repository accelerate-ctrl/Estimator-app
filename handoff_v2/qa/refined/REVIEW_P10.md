# Review of P10 (the formula export) and of the P9 review fixes

Commits reviewed: `76d5212` (P9 review fixes) and `5ba3b38` (P10), in a detached copy of `5ba3b38`.
Database `estimator_qa` only. No builder file was edited. Date: 2026-11-18.

Scripts: `probes/qa_probe_p10.py` (builds 17 synthetic exports through the API as a plain estimator and
as a MARGIN_VIEWER), `probes/p10/step_ab.py` (cached value against LibreOffice recalculation, the
application's figures and the independent calculation), `probes/p10/step_c.py` + `cases_c.py` (82 edited
workbooks against the independent calculation run on the edited input), `probes/p10/step_d.py` (a typed
week cell, the hand-adjusted export, the plain export), `probes/qa_probe_p10_i1.py` (timing).
The expected figures come from `independent_shared_roles.py`, never from the builder's code or `recalc.py`.

## Verdict

No blocker. Inside its stated capacity the workbook is exact: every formula cell of every export equals
its cached value, the application's stored figures and the independent calculation, and 60 of 60
in-capacity edits (scope hours, quantity, level hours, the four deal settings, 27 parameters, the bands,
the ladder, bill and cost rates, the contingency cell) recalculate to exactly what the engine's rules
give on the edited input. Three defects, all of one kind: **beyond its capacity the workbook is wrong
silently**, and one of the three limits is not stated anywhere.

## Defects

**D1 (high). A project that grows past the last week column loses the hours of the later weeks, with
no flag.** Staffing has the current weeks plus 8. `Total weeks` and Phases follow the edit correctly,
but Staffing, and through it Summary's staffed hours, revenue, contingency, cost and margins, stop at the
last column.
Reproduction: export of `E2_multi` (16 weeks, columns to week 24); type 1300 in `Scope!L6` (adjusted
hours of line 1, was 200). Recalculated: Total weeks 25, Staffed hours 6,640 (engine 6,900), Revenue
1,357,900 (engine 1,411,400), Cost 506,920 (engine 527,025). 9 of 40 random scope edits hit this
(25 to 27 weeks); at 80 weeks the workbook shows revenue 650,300 against 2,351,600. The limit is stated
in `Staffing!A2` ("8 weeks past the current end are kept"), as §52.9 asks, but nothing says it has been
passed. Proposed: one cell on Summary and on Staffing, for example
`=IF(Total_Weeks>24,"Check: the project is longer than the week columns of Staffing; totals are short","OK")`
(the 24 being the last week written), or more spare columns plus that cell.

**D2 (high). A platform added through a spare lane gets no Solution Architect, and nothing says so.**
The Solution Architect rows are written only for the platforms the estimate had at export; the four
spare lanes have full-time and part-time rows but no architect row.
Reproduction: `E2_multi`; a new Scope row "Data Cloud / Developer / 200" in row 14 and
`Calc!B50 = Data Cloud`, `C50 = Developer`, exactly as `Scope!A26` instructs. The lane appears and every
other shared role follows, but Solution Architect / Data Cloud (10 h a week for 16 weeks) is missing:
Staffed hours 3,570 against 3,730, Revenue 700,050 against 744,050. This limit is not stated on any
sheet. Proposed: one spare architect row per spare lane, on the lane's platform when that platform has no
row yet (or state it and flag it).

**D3 (medium). Scope hours on a platform and role with no lane are left out of the build silently.**
Reproduction: the same new Scope row without the Calc lane: Total hours 824, Build hours 500 (engine
700), Revenue unchanged 476,600 (engine 744,050). `Scope!A26` says the lane is needed, but no cell shows
that hours are not in a lane. Proposed: a check
`SUMIFS(Scope_Hours,Scope_Counts,Lbl_Dev)+SUMIFS(Scope_Hours,Scope_Counts,Lbl_Cons)<>Total_Build`.
Related: the spare lane cells `Calc!B50:C53` have no list validation (§52.9: "roles and platforms come
from lists"), so a mistyped platform gives a lane of 0 hours, also silently.

**D4 (low). The Checks list on Summary is the application's and does not follow an edit, and is not
labelled so.** "Lines traced" and the two margins of a plain estimator carry that sentence; the Checks
block (rows 30 to 41) does not. After the edit of D1 it still reads "No role exceeds the weekly maximum"
and "Line totals equal the estimate totals".

## What was checked, by item

1. **Nine sheets in every state.** 17 exports (calculated, with hand adjustments, ticked, saved and not
   calculated, failing gate G1, library lines with adjusted hours; plain and MARGIN_VIEWER): each has
   Scope, Parameters, Rates, Calc, Phases, Staffing, Summary, Description, Lines traced, in that order,
   none hidden. `exports.py` holds no workbook builder and no `openpyxl` import; the remaining
   `openpyxl` uses in `backend/app` are the imports and the import template. The not-calculated and
   gate-failing exports carry 43 formulas (Scope and its totals) and the five gate results on Summary.
2. **Formula correctness.** Per calculated file 964 to 1,831 formulas: cached value different from the
   LibreOffice value: 0; error values: 0; Staffing rows, Summary and Phases against the application: 0
   differences; against the independent calculation: 0 differences. Covered: shared roles on 10, 20 and
   40; D12 with the share winning and with the scoped hours winning; Change Management at the cap; the
   assessment; post-build banding; the gap week; Low, Medium and High risk; Onshore, Offshore and
   Nearshore; MuleSoft Developer and Consultant lanes with the MuleSoft Data Architect; seven platforms;
   full-time plus additional rows; the hand-adjusted plan (against the application's adjusted figures).
   63 formulas on blank spare rows have an empty cached value where recalculation gives 0 or ""
   (cosmetic; the file asks for a full calculation on load).
3. **Edit propagation.**
   - A week cell (`Staffing!H10` 10 to 25, and week 17 of a 16-week project): row total 175, row revenue
     48,125, row cost 18,375, week total 220, Staffed 2,380, Revenue 482,125, Contingency 48,212.50,
     Revenue with contingency 530,337.50, Cost 180,630, both margins: all equal to my arithmetic.
   - Rates: Solution Architect bill 333.33 and Project Manager cost 99.5: equal to the independent
     calculation on the edited rate card.
   - Scope: 9 single edits and 40 random sets of eight hours with random deal settings (ladder at 320/321
     and 960/961, architect at 79/80/81, size at the boundaries): every one that fits the week columns
     equals the engine's rules on the edited input, to the cent. No tie or boundary disagreement found.
   - `Include_Contingency`: follows; with High risk 0.155 the contingency is the rounded product.
   - Parameters: 25 named cells one at a time, the bands as 15/25/40 and 5/10/20, the ladder: all equal.
   - Limits: scope rows 11 and beyond and lanes 5 and beyond need inserted rows, which only Excel does
     (not testable here); weeks, see D1; sprints past the 4 spare are simply not listed on Phases (the
     totals are right until D1 applies); a new platform, see D2 and D3.
   - The hand-adjusted export: adjusted cells are typed numbers with the rule's figure in a note, so they
     do not follow a later scope edit, and an adjusted whole row does not extend if the project grows.
     That is what a typed-over cell means; noted, not a defect.
4. **Hygiene for Excel.** Functions used: AND, CHOOSE, COUNT, IF, IFERROR, INDEX, INT, LOOKUP, MATCH,
   MAX, MIN, OR, ROUND, ROUNDDOWN, ROUNDUP, ROWS, SUM, SUMIFS: all in Excel 2007 and later. No array
   formula, no dynamic-array function, no `_xlfn`, no volatile function, no external link, no circular
   reference (LibreOffice reports none), no `#NAME?` or `#REF!`; 102 to 104 defined names, each a
   single-sheet absolute range. Behaviour to know in Excel:
   - `fullCalcOnLoad` makes Excel recalculate on opening and ask to save on closing.
   - `SUMIFS` compares text without regard to case and reads `*`, `?` and a leading `=`, `<`, `>` in a
     platform or role as a pattern. No platform of the rule set has one today.
   - `LOOKUP` on `Band_From` needs the bands ascending (the rule set guarantees it; a reader who types
     them out of order gets a wrong band, not an error).
   - `ROUND` rounds a half away from zero, as the engine does for positive hours; binary fractions were
     scanned at the 15 and 30 midpoints without a disagreement.
   **Nobody has opened a file in Excel yet**: there is none in this environment. This stays open.
5. **Cost.** As a plain estimator, every part of every file (sheets, sharedStrings, workbook names,
   comments, docProps): the word "cost" occurs 0 times; Rates has Role and Bill rate only; no hidden
   sheet; the only notes are those on adjusted cells. The plain Summary shows the two margins as values,
   so revenue × (1 − margin) gives the total cost to about ±0.005 % of revenue. That follows from the
   approved rule that the margin is shown to every estimator; noted for the owner, not a defect. As
   MARGIN_VIEWER the cost rates, row cost, total cost and both margins are formulas and recalculate
   correctly after every edit above.
6. **The seven departures.**
   1. Lines traced as values: acceptable. §52.9 names Staffing, Summary and Phases as the formula
      sheets; the sheet says it does not follow edits.
   2. Bounded edits: §52.9 foresees spare rows and columns "and the limit stated on the sheet". Accepted
      as a design, but D1 to D3 must be closed: one limit is not stated and none is flagged when passed.
   3. Unticked "Revenue with contingency" equals revenue: acceptable; "Include contingency: No" and
      "Contingency % 0" stand directly above it.
   4. Margins as two values for a non-viewer: unavoidable without the cost; it departs from the letter
      of the P10 test row ("no … margin cell holds a typed number"); the sentence beside them is right.
      For the owner to confirm. Note also that the margin with contingency is shown when the box is not
      ticked, in both kinds of file.
   5. Scope columns (Level, the three level hours, Platform (rules), Counts as, Summary group): needed
      by §52.9's own Scope formulas. Acceptable.
   6. Summary labels renamed to the wording of CLAUDE.md: acceptable; the acceptance suite follows.
   7. Excel not verified: open, see item 4.
7. **P9 fixes.**
   - My Estimates (`built-09`): fixed columns under one heading row. Closed. Cosmetic: the scope-hours
     cell of a stale row is cut ("320 h · lines cha…").
   - `checks` is composed in `full_estimate.check_list` and served on the revision payload (which the
     connector returns) and written to Summary; Results reads it. Closed. See D4 for the export.
   - The scoped Solution Architect sentence now gives the reason (under the minimum, no build hours,
     MuleSoft by rule). Closed.
   - The row editor opens on the row's first week above zero; a row adjusted to zero opens on the
     rule's figure. Closed for the reported case.
   - LT-01 literals (1,880 h, $435,650) are asserted in `acceptance.spec.ts`. Closed.
   - I1 (the marker on the event log, superseded by the owner's approval of migration 0027): the lookup
     is now inside the estimate's events and uses `estimate_event_est_idx (estimate_id, occurred_at)`;
     no new index was added. Timed: 0.8 ms on an empty log; 1.1 ms with 300,000 events of 3,000 other
     estimates (was 73 ms on a sequential scan); 12.9 ms when the estimate itself has 20,000 events.
8. **Suites at `5ba3b38`.** `make db-gate PGDATABASE=estimator_qa`: passed. `make openapi-check`: matches.
   Backend: 2,372 passed, 1 skipped. Frontend: `tsc --noEmit` clean, `vite build` built.
   End to end (acceptance, analytics, refinement): 80 passed.

## Not checked

Real Excel. Inserting rows beyond the spare scope rows and lanes. The builder's
`handoff_v2/qa/export/recalc.py` was not run: the figures above are from my own scripts.
