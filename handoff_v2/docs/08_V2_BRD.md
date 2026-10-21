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

All are confirmed by the product owner. Document 09 §2 restates them as technical constraints.

| ID | Decision |
|---|---|
| D-AUTH | The workbook `Estimating_Rule_Model.xlsx` is the only rule authority for the full estimate. The scenario tester is the reference for functionality. The repository's `handoff/reference/prototype_*` engine is not a source. |
| D21 | Every estimate is a full estimate. There is no hours-only mode in version 2; the hours summary of version 1 remains part of the full estimate. |
| B3 | Overall size is derived from build hours by the rules. It is not chosen. |
| D22 (amended 20 Oct 2026) | The full estimate computes **revenue** (staffed hours × bill rate) and **cost** (staffed hours × cost rate) and **gross margin**. |
| D22b | Contingency is a percentage by risk level and is applied to price (revenue), as the workbook does. Cost carries no contingency. |
| D12 | The Solution Architect row for a platform = max(share-of-build weekly allocation, Band(scoped Solution Architect hours ÷ total weeks)) over all weeks. Scoped Solution Architect (or Architect) hours create the row even when the platform has no build lane. No share-of-build Solution Architect for MuleSoft. |
| D15 | Every staffed role is traced to the estimate lines that drive it; shared roles are split in proportion to the driving lines' hours. Line shares add up exactly to the estimate. |
| D24 | Workbook behaviour stays, including rounding results such as a lane shortfall. Checks report it; they never block a calculation. |
| RC | The rate card is the Professional Services rate card loaded **as is** into the existing rate-card tables (bill and cost rate per role). A staffed role missing from the card (Business Analyst Consultant) is priced as another role (Consultant) by the staffing model, not by editing the card. The QA role prints as "Offshore QA Engineer". |
| MS | MuleSoft follows the workbook exactly (no share-of-build Solution Architect; a Data Architect at 25 % of MuleSoft Developer hours with the 5 h/week minimum). Library roles are not changed. Platform names are normalised (case, spacing, known aliases) before any rule runs, as Excel's case-insensitive matching does. |
| ADM | The rule parameters, the staffing model and the rate card are set **only** in the Admin Console. Deal settings (complexity, risk, new logo, delivery location) stay on the estimate. "Try changes" on an estimate changes deal settings only. |
| D23 | Analytics cover the whole application, live, across every estimate in the collective store. |
| D18 | Calibration against actual delivery is parked. |
| UI | The revision label is removed from the build screens; revisions still exist and are kept. A **Clear all** action removes every line of the editable revision at once. |

## 4. Scope

**In scope:** the full-estimate engine; versioned rule sets and rate cards with publish-and-recalculate; the full estimate on the existing Results screen; Try changes; cost and margin; the Excel export extended with the full estimate; the Analytics area; the Admin Console Estimating section; Pattern changes fed by override drift; the connector returning the full estimate; a one-off backfill so existing estimates have a full estimate.

**Out of scope (unchanged decisions):** PS Quote, Google Sheets or any cloud integration (export to Excel only); VS Code integration; risk and readiness automation (a separate manual skill); outcome recording (won/lost) and model training (intelligence layer version 2 per document 07 §7); calibration against actuals (D18); approval workflow beyond what version 1 has.

## 5. Business requirements

### 5.1 Full estimate

| ID | Requirement |
|---|---|
| BR-V2-01 | Every calculated revision shows a timeline of eight phases (Pre-Kick Off, Discovery & Refinement, Sprint 0, Build, UAT, Training & Prep, Go Live, Post Go-Live) with weeks and week ranges. |
| BR-V2-02 | Every calculated revision shows a staffing plan: one row per staffed role and platform scope, hours per week for every week, headcount, total hours, bill rate, revenue, cost rate and cost. |
| BR-V2-03 | The staffing plan reproduces the workbook exactly for any input the workbook can represent: same weeks, same rows, same hours per week, same revenue with contingency. |
| BR-V2-04 | Size is derived from build hours; complexity, risk, new logo and delivery location are chosen per estimate; risk sets contingency. |
| BR-V2-05 | Totals: scope hours, build hours, staffed hours, revenue, contingency, revenue with contingency, cost, gross margin (on revenue with contingency) and margin before contingency. |
| BR-V2-06 | Every estimate line shows the staffed hours, revenue and cost traced to it (D15); line totals equal the estimate totals. |
| BR-V2-07 | Revenue, contingency and gross margin are visible to every estimator; cost, cost rates and margin by role are visible to ADMIN and MARGIN_VIEWER. |
| BR-V2-08 | Checks (unmapped role, unknown platform, lane shortfall, ratio capped, scoped hours truncated, missing bill or cost rate, MuleSoft Consultant hours) are shown with every full estimate and never block it. |
| BR-V2-09 | Each calculation records the rule-set version and the rate-card version it used, and reproduces the same result from the same input on the same versions. |
| BR-V2-10 | "Try changes" lets an estimator change the deal settings, compare every role and total with the calculated estimate, and apply the change, without saving anything until applied. |
| BR-V2-11 | The Excel export carries the full estimate: summary, timeline, staffing plan by week, lines with traced hours, revenue and cost. |

### 5.2 Governance of rules and rates

| ID | Requirement |
|---|---|
| BR-V2-20 | Every workbook parameter (Parameters P1–P40, including the scope-role and MuleSoft labels P36–P40, and the two Calc constants E87, I90), the builder ladder, the location staffing map, the staffed role names, the priced-as mapping and the platform aliases are edited in the Admin Console only. |
| BR-V2-21 | A change is a draft until published; publishing validates it, shows the impact on every open estimate, creates a new immutable version, and recalculates every open estimate in the same step. |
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

1. The 21 workbook-representable acceptance cases (document 13 §3) match the workbook to the hour and the cent, and all 23 golden cases pass.
2. No open estimate is ever shown on a superseded rule set or rate card without a "newer rules published" marker, and publishing recalculates them all in one step.
3. Every line's traced hours, revenue and cost add up to the estimate's totals for every calculation run.
4. Every analytics figure equals the same figure recomputed from the stored calculation results.
5. All version 1 acceptance criteria still pass (except the documented replacements).

## 7. Assumptions and open items

| ID | Item | Status |
|---|---|---|
| OI-1 | Seven rule parameters are marked placeholder in the workbook: P6 post-build share, P10 Solution Architect platform minimum, P17–P18 size thresholds, P19–P21 contingency. They ship as the workbook's values and must be confirmed by the rule owner before Production. | Open — rule owner |
| OI-2 | Cost visibility is ADMIN and MARGIN_VIEWER (BR-V2-07). Widen it if every estimator should see cost. | Default set; confirm |
| OI-3 | The workbook's Data Architect assessment rule (Calc row 88) is labelled "rule under review" in the workbook. It is applied as written. | Workbook behaviour |
