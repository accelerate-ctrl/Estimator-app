# Estimate refinement: the approved screens (2026-11-17)

Status: **approved by the product owner on 2026-11-17** (PLAN.md §52.15), with the interactive
prototype below. PLAN.md §52 is the plan these screens illustrate and §53 is the build plan;
`handoff_v2/docs/12_V2_UIUX_BRIEF.md` §9 states the screens. They are built in package P9.

The screens are mockups rendered from `mockups/refinement.html`, not the application. Every figure
is synthetic: one platform, Developer 320 hours and Consultant 320 hours, Medium complexity,
priced on the seeded rate card with the shared roles on the weekly build load (§52.3). No client
or real estimate is used.

| # | File | What it shows | Plan |
|---|---|---|---|
| 1 | `01-results-without-contingency.png` | Results opens on the full estimate without contingency; the staffing plan without the by-week revenue and cost rows; a cell open for adjustment | §52.7, §52.16 |
| 2 | `02-results-with-contingency.png` | "Include contingency" ticked: the page as it reads today | §52.7 |
| 3 | `03-staffing-adjusted.png` | A whole row set in one entry (or a phase, a run of weeks, one week); the rules' figures struck through; hours, revenue, cost and margin recalculated on the page | §52.16 |
| 4 | `04-how-it-was-produced.png` | The description of how the timeline and each role were produced | §52.8 |
| 5 | `05-checks-and-lanes.png` | The checks and the build-lane table | §52.8 |
| 6 | `06-scope-to-complete.png` | No full estimate until the scope is complete: the gates | §52.4 |
| 7 | `07-adjusting-factors.png` | The adjusting factors chosen when the full estimate is produced, nothing pre-selected | §52.5 |
| 8 | `08-custom-line-and-library-hours.png` | A custom line with a role dropdown and its own hours; a library line's hours adjusted with an optional reason | §52.5 |
| 9 | `09-my-estimates.png` | My Estimates showing each estimate as it was saved | §52.7 |
| 10 | `10-export-staffing-sheet.png` | The exported workbook opened in Excel: figures on the sheet, an Excel formula behind every total. Not a screen of the application | §52.9 |

To render again: open `mockups/refinement.html` in a browser, or screenshot each `.screen` element.

## Interactive prototype

`mockups/prototype.html` is a working sample of the full estimate page on the same made-up
figures: the contingency tick and risk level, the location, a staffing plan whose whole rows,
phases, runs of weeks or single cells can be changed, totals that recalculate as a figure changes,
and the description with the working behind each entry. `11-`, `12-` and `13-prototype-*.png` are
captures of it. Its other screens are also live: Scope lines (complete a custom line, adjust a
library line with an optional reason, and watch the gate lift), Adjusting factors (nothing chosen
until picked), My Estimates (the first row follows the saved state) and the Excel export (click a
cell to see the formula behind it, on Staffing, Phases and Summary); `14-` to `18-prototype-*.png`.
It contains no engine: the rules' figures for the sample are fixed and only the
adjustments, the contingency and the location's rates are computed on the page.
