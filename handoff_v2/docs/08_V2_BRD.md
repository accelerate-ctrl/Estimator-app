# Estimator Version 2 — Business Requirements Document

Document 08 of the handoff set. It states what version 2 must achieve for the business and why. The technical design is in documents 09 (architecture and TRD), 10 (backend schema) and 11 (estimating engine); the screens are in document 12; the tests that prove completion are in document 13. Requirement identifiers use the prefix **BR-V2**.

## 1. Purpose

Version 1 turns scope into hours: an estimator picks Scope Items from the governed library (the GSIM, 387 published items), sets a tier and a quantity per line, and the application resolves hours by role, platform and offering, with every line's 13-field snapshot and frozen attribution kept.

Version 2 turns those same estimate lines into a **full estimate**: a timeline, a staffing plan by role and week, revenue, cost and margin — calculated by the rules in the Estimating Rule Model workbook (`Estimating_Rule_Model.xlsx`), versioned and governed in the Admin Console — and adds **live analytics** across every estimate so Zennify can see which offerings it delivers, which work falls outside its offerings, and which custom scope recurs.

Version 2 is an **upgrade of version 1, not a second application**. Every screen, table, rule, role and job of version 1 stays. Where version 1 says something that the version 2 decisions replace (for example "risk is reference only", "size is chosen", "version 1 resolves hours only"), the version 2 decision governs and the version 1 text is updated.

## 2. Stakeholders

| Stakeholder | Interest |
|---|---|
| Sam Friedewald (rule owner) | The workbook rule model is applied exactly; its parameters are changeable in the Admin Console without code |
| Richard Odhiambo (delivery) | A build that can be verified against the workbook, test by test |
| Estimators | A full estimate from the scope they already build, with a staffing plan close to the scenario tester, exportable to sheets |
| Administrators | Governed control of rules, staffing model and rate card, with history and impact before publishing |
| Leadership / offering owners | Traceable view of what is sold and delivered, by offering, outside the offerings, and as recurring custom scope |
| Mishley Otiende (product owner) | Accuracy, completeness, traceability to the IP (offerings), one consistent app |

## 3. Decisions this document rests on

All are confirmed by the product owner. Document 09 §2 restates them as technical constraints. D25–D33 and the amendments marked "(amended 2026-11-17, PLAN §52/§53)" are the product owner's decisions of 2026-11-16 and 2026-11-17, recorded in PLAN.md §52 and §53.

| ID | Decision |
|---|---|
| D-AUTH (amended 2026-11-17, PLAN §52/§53) | The workbook `Estimating_Rule_Model.xlsx` is the only rule authority for the full estimate, and the workbook file is not changed. The application departs from it in two places only: the shared roles (D26, D27) and the gates (D25). The scenario tester is the reference for functionality, except on the shared roles, the gates and text matching, where it is no longer a model of the application (PLAN §52.13). The repository's `handoff/reference/prototype_*` engine is not a source. |
| D21 | Every estimate is a full estimate. There is no hours-only mode in version 2; the hours summary of version 1 remains part of the full estimate. |
| B3 | Overall size is derived from build hours by the rules. It is not chosen. |
| D22 (amended 20 Oct 2026) | The full estimate computes **revenue** (staffed hours × bill rate) and **cost** (staffed hours × cost rate) and **gross margin**. |
| D22b | Contingency is a percentage by risk level and is applied to price (revenue), as the workbook does. Cost carries no contingency. |
| D12 (**removed 2026-11-18**, PLAN §52.4 and §53.9 answer 9) | Removed. The owner: "Follow the files but ensure to inform the person estimating of this decision and why and the outcome so that they can change the roles." A scope line whose role is Solution Architect or Architect is in no calculation, as in the files (four scope roles: Developer, Consultant, Change Management Consultant, Data Architect; any other role is excluded and raises UNMAPPED_ROLE, which never stops the calculation). A Solution Architect comes only from the share of D26 and D27, for each platform whose build hours reach the minimum, never MuleSoft. The estimator is told on the line, above the lines, in a check, in the description and in the export. (Until then: the row was the larger of the share and the scoped hours spread over the project.) |
| D15 | Every staffed role is traced to the estimate lines that drive it; shared roles are split in proportion to the driving lines' hours. Line shares add up exactly to the estimate. |
| D24 (amended 2026-11-17, PLAN §52/§53) | Workbook behaviour stays, including rounding results such as a lane shortfall. Checks report it; they never block a calculation, **except the five gates G1–G5 of D25** (PLAN §52.4). Every other check still reports and never blocks. |
| RC | The rate card is the Professional Services rate card loaded **as is** into the existing rate-card tables (bill and cost rate per role). A staffed role missing from the card (Business Analyst Consultant) is priced as another role (Consultant) by the staffing model, not by editing the card. The QA role prints as "Offshore QA Engineer". |
| MS (amended 2026-11-17, PLAN §52/§53) | MuleSoft follows the workbook's special case (no share-of-build Solution Architect; a Data Architect that follows MuleSoft Developer hours only). As a shared role, that Data Architect is 25 % (P12) of the MuleSoft Developer lane's weekly build load, rounded as D27 says, so its minimum is 10 hours a week and no longer 5. The MuleSoft label (P40) is matched the way platforms are matched: case and spacing do not matter. Library roles are not changed. Platform names are normalised (case, spacing, known aliases) before any rule runs, as Excel's case-insensitive matching does. |
| ADM | The rule parameters, the staffing model and the rate card are set **only** in the Admin Console. Deal settings (complexity, risk, new logo, delivery location) stay on the estimate. "Try changes" on an estimate changes deal settings only. |
| D23 | Analytics cover the whole application, live, across every estimate in the collective store. |
| D18 | Calibration against actual delivery is parked. |
| UI | The revision label is removed from the build screens; revisions still exist and are kept. A **Clear all** action removes every line of the editable revision at once. |
| D25 | **Gates before a full estimate exists** (PLAN §52.4). If a gate fails, Calculate, Try changes and validate return no timeline, no staffing plan and no price, and name the lines to fix. G1: every line has a role and resolved hours above zero; a custom line also has a platform and a name that is not a placeholder ("NEW", "Unnamed item"). G2: no line carries a role that is neither one of the four scope roles (P36–P39) nor a role of the library; a library role the rules do not count passes, its hours are left out and the estimator is told (amended 2026-11-18, D12 removed). G3: every build line's platform is in `platforms.canonical` after normalisation; a blank platform is unmapped. G4: the estimate has build hours (a Developer or Consultant lane). G5: complexity, risk, new logo and location were chosen for this estimate. The gates are the application's; the workbook is left as it is. |
| D26 | **Shared roles on the weekly build load** (PLAN §52.3). The Project Manager, the Business Analyst Consultant, the Solution Architect per platform, Offshore QA and the MuleSoft Data Architect are each their percentage (P7–P9, P11, P12) of the weekly build load, flat across their unchanged span, under their unchanged condition. The weekly build load is the hours staffed on build rows in the first Build week: the sum over lanes of full-time headcount × full-time rate + part-time rate. The Solution Architect uses its own platform's lanes; the MuleSoft Data Architect uses the MuleSoft Developer lane. This departs from workbook Calc rows 77–86, which spread base hours over the span. |
| D27 | **Shared roles rounded to the nearest of 10, 20 or 40 hours**, a tie going up (PLAN §52.3; confirmed with its consequences known, PLAN §53.9 point 1): below 15 gives 10, from 15 to below 30 gives 20, 30 and above gives 40. The three values are the rule-set parameter `ratioRoles.bands`, published through the Admin Console. Every other row keeps the workbook's Band (P3–P5). A shared role is therefore never below 10 hours a week. This is the second point at which the shared roles depart from the workbook. |
| D28 | **Adjusting factors chosen at the full-estimate step, nothing pre-filled** (PLAN §52.5). Complexity, risk, new logo and development team location are chosen when the full estimate is produced; the first Calculate of a revision carries all four and the screen shows them with nothing selected until then. A custom line's role is chosen from the library roles with nothing pre-selected. The worksheet import fills no blank role, Level, quantity or hours: the row is kept and marked incomplete. A library line added from the catalogue keeps Medium and quantity 1. |
| D29 | **Contingency shown only when "Include contingency" is ticked** (PLAN §52.7). Unticked, the full estimate is shown without contingency; ticked, with the contingency amount, the revenue with contingency and the margin with it. The tick is saved on the revision and is the same for every estimator; My Estimates, the export and the connector show the estimate as saved. **The margin follows the tick for every estimator**: without contingency when unticked, with it when ticked. Cost and cost rates stay with ADMIN and MARGIN_VIEWER. |
| D30 | **A reason for adjusted library hours is optional** (PLAN §52.5). The adjustment is accepted with or without a reason; the checks count the adjusted lines that carry none. A custom line's hours are its own and no reason is asked. |
| D31 | **The staffing plan may be adjusted by hand** after the rules have produced it (PLAN §52.16): the weekly hours of any staffed row, on an editable revision, by its owner, by whole row, phase, run of weeks or single week, with no reason asked. Hours, revenue, cost, contingency and both margins follow from the adjusted grid at the run's own rates. Only rows the rules produced can be adjusted; the rule's figures stay visible and can be restored exactly. The engine is not changed by an adjustment. |
| D32 | **Every estimate export carries its formulas** (PLAN §52.9, §53.9 point 2). Every estimate export is one formula workbook whatever the state of the estimate: calculated, calculated with hand adjustments, or saved but not yet calculated. Each formula is written with its calculated value. |
| D33 | **No language model** (PLAN §52.8). The description of how an estimate was produced is written by the application itself, from the fact record of the run, by fixed templates. Nothing is sent to a model and no estimate data leaves the application. |

## 4. Scope

**In scope:** the full-estimate engine; versioned rule sets and rate cards with publish-and-recalculate; the full estimate on the existing Results screen; Try changes; cost and margin; the Excel export extended with the full estimate; the Analytics area; the Admin Console Estimating section; Pattern changes fed by override drift; the connector returning the full estimate; a one-off backfill so existing estimates have a full estimate.

**Out of scope (unchanged decisions):** PS Quote, Google Sheets or any cloud integration (export to Excel only); VS Code integration; risk and readiness automation (a separate manual skill); outcome recording (won/lost) and model training (intelligence layer version 2 per document 07 §7); calibration against actuals (D18); approval workflow beyond what version 1 has.

## 5. Business requirements

### 5.1 Full estimate

| ID | Requirement |
|---|---|
| BR-V2-01 | Every calculated revision shows a timeline of eight phases (Pre-Kick Off, Discovery & Refinement, Sprint 0, Build, UAT, Training & Prep, Go Live, Post Go-Live) with weeks and week ranges. |
| BR-V2-02 | Every calculated revision shows a staffing plan: one row per staffed role and platform scope, hours per week for every week, headcount, total hours, bill rate, revenue, cost rate and cost. |
| BR-V2-03 (amended 2026-11-17, PLAN §52/§53) | The staffing plan reproduces the workbook exactly for any input the workbook can represent, in every figure the workbook still governs: the timeline, the build lanes, Change Management, the Data Architect assessment and the fixed roles. The shared-role rows, and the totals that contain them, follow D26 and D27 instead. |
| BR-V2-04 (amended 2026-11-17, PLAN §52/§53) | Size is derived from build hours; complexity, risk, new logo and development team location are chosen per estimate when the full estimate is produced, with no value pre-filled (D28); risk sets contingency. |
| BR-V2-05 | Totals: scope hours, build hours, staffed hours, revenue, contingency, revenue with contingency, cost, gross margin (on revenue with contingency) and margin before contingency. |
| BR-V2-06 | Every estimate line shows the staffed hours, revenue and cost traced to it (D15); line totals equal the estimate totals. |
| BR-V2-07 (amended 2026-11-17, PLAN §52/§53) | Revenue and contingency are visible to every estimator. The margin is visible to every estimator and follows the "Include contingency" tick: the margin without contingency when unticked, the margin with it when ticked (D29). Cost, cost rates and margin by role are visible to ADMIN and MARGIN_VIEWER only. |
| BR-V2-08 (amended 2026-11-17, PLAN §52/§53) | Checks (lane shortfall, ratio capped, scoped hours truncated, missing bill or cost rate, MuleSoft Consultant hours, and the others of BR-V2-14) are shown with every full estimate and never block it. An unmapped role, an unknown or blank platform and a scope with no build hours are no longer checks: they are gate results (BR-V2-12). |
| BR-V2-09 | Each calculation records the rule-set version and the rate-card version it used, and reproduces the same result from the same input on the same versions. |
| BR-V2-10 (amended 2026-11-17, PLAN §52/§53) | "Try changes" lets an estimator change the deal settings, compare every role and total with the calculated estimate, and apply the change, without saving anything until applied. It is offered once the revision has a run, and it follows the saved "Include contingency" tick. |
| BR-V2-11 (amended 2026-11-17, PLAN §52/§53) | The Excel export carries the full estimate as a workbook in formulas (D32): sheets Scope, Parameters, Rates, Calc, Phases, Staffing, Summary, Description and Lines traced. Cost rates and cost formulas are written only for ADMIN and MARGIN_VIEWER. |
| BR-V2-12 (added 2026-11-17, PLAN §52/§53) | No full estimate exists until the five gates of D25 pass. A failing estimate shows no timeline, staffing plan or price anywhere (Results, My Estimates, the export, the connector) and lists what must be completed. |
| BR-V2-13 (added 2026-11-17, PLAN §52/§53) | The owner of an editable revision can adjust the weekly hours of any staffed row by whole row, phase, run of weeks or single week (D31). The adjustment carries to the row's hours, revenue and cost, the week's total, and the estimate's staffed hours, revenue, cost, contingency and both margins; the rule's figures stay visible; one action clears a cell, a row or all adjustments and returns the rule's figures exactly; line totals still equal the estimate totals. |
| BR-V2-14 (added 2026-11-17, PLAN §52/§53) | Results describes how the estimate was produced: one entry for each derived value and one for each staffing row, built only from the run's fact record (D33). Beside the build-lane table it lists the checks, each as OK or Check with one sentence (PLAN §52.8, §52.16). The "Lines traced into the full estimate" table leaves Results; the trace is still computed, stored, reconciled and exported. |
| BR-V2-15 (added 2026-11-17, PLAN §52/§53) | The full estimate is shown without contingency until "Include contingency" is ticked; the tick is saved with the estimate and My Estimates, the export and the connector show the estimate as saved (D29). |

### 5.2 Governance of rules and rates

| ID | Requirement |
|---|---|
| BR-V2-20 | Every workbook parameter (Parameters P1–P40, including the scope-role and MuleSoft labels P36–P40, and the two Calc constants E87, I90), the builder ladder, the location staffing map, the staffed role names, the priced-as mapping and the platform aliases are edited in the Admin Console only. |
| BR-V2-21 (amended 2026-11-17, PLAN §52/§53) | A change is a draft until published; publishing validates it, shows the impact on every open estimate, creates a new immutable version, and recalculates every open estimate in the same step. An open estimate that fails a gate cannot be priced: it is counted and listed in the publish summary and its earlier full estimate is withdrawn. A staffing adjustment is kept where its row and week still exist, and dropped and listed where they do not. |
| BR-V2-22 | Open means DRAFT or CALCULATED. SUBMITTED, APPROVED, SUPERSEDED and REJECTED revisions keep the versions they were calculated on. |
| BR-V2-23 | The rate card is the Professional Services rate card as exported (34 roles with bill and cost rates); a new export or an edit becomes a new rate-card version through the same publish flow. |
| BR-V2-24 | Every publication, recalculation and rate change is recorded in the audit log and in the rule and rate history. |

### 5.3 Analytics

| ID | Requirement |
|---|---|
| BR-V2-30 | Analytics cover every estimate in the collective store, through each estimate's latest calculated revision, live (recalculating an estimate updates them). |
| BR-V2-31 | Every view can be measured in scope hours, staffed hours, revenue or cost, and filtered by period, offering or category, platform, delivery location and complexity. |
| BR-V2-32 | Traceability: which offerings are delivered most (and their trend), which work is delivered outside the offerings (enabling, delivery services, offering gaps by gap cluster, custom scope), and which custom items recur across estimates and are not in the library, with a way to propose them to the library. |
| BR-V2-33 | Insights are generated from the data on every load; each states its numbers and the rule or threshold behind it. |
| BR-V2-34 | Estimating behaviour: tier mix, overrides and their reasons, items overridden in the same direction in most uses (hours drift, queued to Pattern changes), items scoped together (lift), library coverage. |
| BR-V2-35 | Delivery: duration distribution, scope against duration, staffed hours, revenue, cost and margin by role, size and location. |
| BR-V2-36 | Every chart and table can be exported (copy or download as CSV). |
| BR-V2-37 | Analytics show aggregates; another estimator's estimate is never listed by name (document 07, TRD-INT-041). The workspace owner's All estimates screen remains the only place everyone's estimates are listed. |

### 5.4 Version 1 kept and adjusted

| ID | Requirement |
|---|---|
| BR-V2-40 | All version 1 screens, data, jobs, roles and rules remain and keep working; every version 1 test keeps passing except where a version 2 decision changes the expected behaviour, which is listed in document 13. |
| BR-V2-41 | The Project settings dialog shows size as derived and risk as setting contingency; "reference only" disappears. |
| BR-V2-42 | The build screens no longer show the revision label; a Clear all action removes every line of the editable revision after confirmation. |
| BR-V2-43 | Existing estimates are given a full estimate by a one-off backfill on the first published rule set, so Analytics have history from the first day. |

## 6. Success measures

1. In the 21 workbook-representable acceptance cases (document 13 §3) every figure the workbook governs matches the workbook to the hour and the cent, the shared-role rows match a calculation written from PLAN §52.3 that shares no code with the engine, and all 23 golden cases pass (amended 2026-11-17, PLAN §52/§53).
2. No open estimate is ever shown on a superseded rule set or rate card without a "newer rules published" marker, and publishing recalculates them all in one step.
3. Every line's traced hours, revenue and cost add up to the estimate's totals for every calculation run.
4. Every analytics figure equals the same figure recomputed from the stored calculation results.
5. All version 1 acceptance criteria still pass (except the documented replacements).

## 7. Assumptions and open items

| ID | Item | Status |
|---|---|---|
| OI-1 (amended 2026-11-17, PLAN §52/§53) | Seven rule parameters are marked placeholder in the workbook: P6 post-build share, P10 Solution Architect platform minimum, P17–P18 size thresholds, P19–P21 contingency. They were stand-ins made in the rules chat; they are the workbook's values and they stand (PLAN §52.1). | Closed: the workbook's values stand |
| OI-2 (amended 2026-11-17, PLAN §52/§53) | Cost and cost rates are visible to ADMIN and MARGIN_VIEWER only (BR-V2-07, D29). The margin is no longer part of this item: it follows the "Include contingency" tick for every estimator. | Decided 2026-11-17 (D29) |
| OI-3 | The workbook's Data Architect assessment rule (Calc row 88) is labelled "rule under review" in the workbook. It is applied as written. | Workbook behaviour |
