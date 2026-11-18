# Estimator Version 2: Architecture and Technical Requirements

Document 09 of the handoff set. It describes how version 2 is built on the version 1 application, and states each technical requirement with an identifier in the repository's style (`TRD-V2-<AREA>-NNN`). The schema is in document 10, the engine in document 11, the screens in document 12, and the proofs in document 13. Every route, module and name below was checked against the repository at v1.37.0.

## 1. Architecture in one picture

```
 Browser (React/Vite SPA at /app)                     Claude connector (MCP at /mcp)
   Workspace ─ Results ─ Try changes ─ Analytics         calculate_revision, get_revision (+ full estimate)
   Admin Console ─ Estimating: Rules · Rate card · History
          │  JSON over /api (one transaction per request, get_db)          │ in-process /api calls as the user
          ▼                                                                ▼
 FastAPI (backend/app) ── modules/estimates.py   (v1, adjusted: settings, clear-lines, payload)
                       ├─ modules/calculation.py (v1 calculate → full estimate, §4)
                       ├─ engine/                (NEW: pure engine, document 11)
                       ├─ modules/estimating_admin.py (NEW: rule sets, rate cards, publish, impact)
                       ├─ modules/analytics.py   (NEW: read-only aggregates over schema analytics)
                       ├─ modules/exports.py     (v1, extended: Phases, Staffing, Lines traced; the formula workbook, §9)
                       ├─ modules/describe.py    (NEW 2026-11-17: the description from the fact record, §4.3)
                       └─ errors.py, events.py, identity.py (v1, extended mappings and gates)
          │ psycopg 3, SET ROLE estimator_app
          ▼
 PostgreSQL 16 ── estimate.*  (v1 tables + S59–S66: rule sets, rate card, runs, staffing_row,
                 │             role_allocation, phase_allocation, line_allocation)
                 ├─ analytics.* (NEW views over stored runs)
                 ├─ insight.*   (v1, unchanged: usage stats, co-occurrence, pattern_change)
                 ├─ govern.*    (v1: scout clusters, job_run)
                 └─ gsim, offering, mapping, capref, offref, auth, audit (v1, unchanged)
 Jobs (Cloud Run): v1 jobs unchanged; insight-nightly and custom-scope-scout feed Analytics as they are (TRD-V2-INT-004..006).
 Seed: seed/load_estimating_rules.py (NEW) after load_backend.py; one-off app.jobs.recalculate_open (backfill).
```

There is **no new service, queue, cache or cloud resource**. Everything runs inside the existing Cloud Run service and the existing Cloud SQL database. The engine is a library called inside the request transaction, so a calculation and its stored outputs commit or roll back together.

## 2. Constraints carried from the decisions (document 08 §3)

| ID | Constraint |
|---|---|
| TRD-V2-ARC-001 (amended 2026-11-17, PLAN §52/§53) | The workbook is the only rule authority and its file is not changed. The engine is written from document 11 and accepted only if it reproduces all 23 golden vectors (document 13 §3). The application departs from the workbook in two places only: the shared roles (document 11 §7.2, §7.3) and the gates (§4.1). The prototype and the repository's `handoff/reference/prototype_*` are not sources. |
| TRD-V2-ARC-002 (amended 2026-11-17, PLAN §52/§53) | The engine is a pure function with Decimal arithmetic in `backend/app/engine/`. It does no I/O. The API loads its inputs and stores its outputs. The gates (§4.1), the staffing adjustments (§4.2) and the saved "Include contingency" tick (§7) live outside it, in the calculation module. |
| TRD-V2-ARC-003 | Every calculation uses the **active** rule set and the **active** rate card, and stamps both on the revision and the run (BR-V2-09). |
| TRD-V2-ARC-004 | Size is derived (B3). `overall_size` is written by `calculate` and refused as input (`SIZE_IS_DERIVED`). |
| TRD-V2-ARC-005 | Rule parameters, the staffing model and the rate card change only through the Admin Console's publish flow (ADM). Nothing per estimate overrides them. |
| TRD-V2-ARC-006 (amended 2026-11-17, PLAN §52/§53) | Checks never block a calculation, except the five gates G1–G5 (D24 as amended, D25; §4.1). Apart from the gates, the only refusals are the structural ones: no lines, no active rules, no active rate card, frozen revision. |
| TRD-V2-ARC-007 | Nothing of version 1 is removed. The v1 hours summary (scope hours, hours by role, platform and offering) stays on Results and in the export. |
| TRD-V2-ARC-008 | `schema.sql` is not edited. DDL arrives in a new migration in `db/migrations/` (next free number), written against the repository's schema from document 10 after PLAN.md §49 is approved. The handoff's reference SQL is never applied. |

## 3. Data flow of one calculation

1. **Workspace** (amended 2026-11-17, PLAN §52/§53). "Proceed to full estimate" saves the lines and opens the adjusting-factors step, where the estimator chooses the 4 deal settings with nothing pre-selected (document 12 §9.2). It then calls `POST /api/revisions/{id}/calculate`, which carries the four settings on the first calculation of a revision (TRD-V2-CAL-009).
2. **calculate** (amended 2026-11-17, PLAN §52/§53). The backend does the following in one transaction (document 10 §5):
   - lock the revision;
   - set resolved hours;
   - write the four settings when the request carries them;
   - load the active rule set and rate card;
   - **evaluate the gates (§4.1); if one fails, return the gate results and no full estimate, and do not call the engine;**
   - run the engine;
   - **apply the revision's staffing adjustments to the engine's grid and price the adjusted grid (§4.2);**
   - stamp the versions and the derived size;
   - hash (the adjustments included);
   - write the run, result (with the lanes and the fact record), phases, staffing rows, weekly grid and line allocations;
   - assert the reconciliation;
   - event and audit.
3. **Results** reads `GET /api/revisions/{id}`, which returns the v1 payload plus `full_estimate` (§5.2) and the additions of TRD-V2-API-007.
4. **Analytics** read the stored runs through `analytics.*`. Nothing is recomputed there, so an analytics figure is always a figure some estimator saw on Results.

## 4. Calculation (`modules/calculation.py`)

| ID | Requirement |
|---|---|
| TRD-V2-CAL-001 | `POST /api/revisions/{id}/calculate` keeps its path, its owner rule and its v1 response fields (`run_id, run_at, rule_version, input_hash, status, warnings, scope_hours, hours_by_role, hours_by_platform`). It adds `rate_card_version` and `full_estimate` (§5.2). |
| TRD-V2-CAL-002 | It refuses with 409 `NO_LINES` when the revision has no lines. v1 calculated an empty revision to 0 h; v2 cannot build a timeline from nothing. It also refuses 409 `NO_ACTIVE_RULES` and 409 `NO_ACTIVE_RATE_CARD`, and 409 `RULES_NEED_PUBLISHING` when the active rule set predates the shared-role rounding (no `ratioRoles.bands`): the text names the version and the remedy, a publish in the Admin Console (added 2026-11-17; document 10 §11). Release 2.1.0 publishes the bands at once after deploying (TRD-V2-OPS-005). |
| TRD-V2-CAL-003 (amended 2026-11-17, PLAN §52/§53) | The engine input is `estimate.line_resolved_hours(l)` per line, in `line_no` order, plus the revision's `overall_complexity, risk_level, new_logo, delivery_location`. **One hours figure everywhere** (PLAN §52.10 row 1): Calculate, Try changes, validate and the publish preview all pass the line's resolved hours rounded as the line stores them, `numeric(10,2)`. No caller passes unrounded hours. |
| TRD-V2-CAL-004 | The write order and the in-transaction reconciliation are those of document 10 §5. On failure, 500 `CALCULATION_UNRECONCILED`; nothing is committed. |
| TRD-V2-CAL-005 (amended 2026-11-17, PLAN §52/§53) | `calculation_run.warnings` = the v1 line warnings (unchanged shapes) followed by the engine checks, each `{"source":"engine","code","text","lines":[…]}`. `POST /validate` returns the gate results (§4.1). When every gate passes it also returns the engine checks of a dry run, as `engine_checks`; when a gate fails it returns no timeline, no staffing plan and no price. `UNMAPPED_ROLE` and `NO_ROUTED_SCOPE` can no longer reach a stored run: a scope that would raise them fails gate G2 or G4. `UNKNOWN_PLATFORM` is a gate result for a build line (G3) and may still appear as a check for a line that is not a build line, for example a scoped Architect line on a platform the rule set does not have: it reports and does not block (the coordinator's ruling on P5). The engine still names all three when it is run on such a scope. `validate` and Calculate also return `adjusted_without_reason`, the number of lines whose hours are adjusted with no reason given: a count, never a refusal (decision D30). |
| TRD-V2-CAL-006 (amended 2026-11-17, PLAN §52/§53) | `snapshot.input_snapshot` adds `rate_card_version` only when not NULL (document 10 §7). v1 hashes are unchanged; a test pins one v1 hash. The revision's staffing adjustments (the adjusted cells) enter the input hash. `include_contingency` does not: it changes what is shown, not what is calculated. |
| TRD-V2-CAL-007 | Event `CALCULATED`, with `after_value` = `{run_id, input_hash, scope_hours, staffed_hours, revenue_with_contingency, total_weeks, rule_version, rate_card_version, trigger}`, where trigger is `USER`, `RULE_PUBLISH` or `RATE_CARD_PUBLISH`. Audit `CALCULATE` as in v1. |
| TRD-V2-CAL-008 | Latency budget: calculate completes in ≤ 1.5 s at p95 for 300 lines over 60 weeks, measured by `db/measure_budgets.py`, which gains a v2 case. |
| TRD-V2-CAL-009 (added 2026-11-17, PLAN §52/§53) | **Calculate carries the four settings on first calculation.** `POST /revisions/{id}/calculate` accepts `{complexity, risk, new_logo, location}`. The first Calculate of a revision carries all four; a later one may carry some or none and uses the stored ones, and `PUT /settings` stays. A setting sent is saved with the calculation (event `SETTINGS_CHANGED`); any other field, `overall_size` included, is refused. The `estimate_revision` columns keep their database defaults (no DDL), and the application never relies on them: a revision that was never calculated with the four settings chosen fails gate G5. Size is never accepted (TRD-V2-ARC-004). |
| TRD-V2-CAL-010 (added 2026-11-17, PLAN §52/§53) | The run's result stores the build lanes and the fact record of the engine (`calculation_result.lanes`, `.fact_record`; document 10 §4.10, document 11 §11). When adjustments were applied, the fact record also holds the rule's figures for the adjusted rows (§4.2). |

### 4.1 The gates (added 2026-11-17, PLAN §52/§53)

Five gates decide whether a full estimate exists (D25; PLAN §52.4). They are evaluated **in the calculation module, before the engine is called, not in the engine**. The engine's contract and its golden cases (G-UNK, G-7P and ENG-007 among them) are unchanged; what changes is that the application no longer asks the engine to price a scope that fails a gate.

| Gate | Rule | Where it comes from |
|---|---|---|
| G1 | Every line has a role and resolved hours above zero. A custom line also has a platform and a name that is not a placeholder ("NEW", "Unnamed item") | the owner |
| G2 | Every line's role is one the rule set recognises: P36–P39 and `staffing.solutionArchitectScopeLabels`, matched on the key of document 11 §3 | workbook: "Unmapped hours (must be 0)" |
| G3 | Every build line's platform is in `platforms.canonical` after normalisation; a blank platform is unmapped and is reported as `BLANK_PLATFORM` | workbook: "Unmapped hours (must be 0)" |
| G4 | The estimate has build hours (a Developer or Consultant lane) | the owner |
| G5 | Complexity, risk, new logo and location were chosen for this estimate | the owner |

| ID | Requirement |
|---|---|
| TRD-V2-GATE-001 | The gates are evaluated by Calculate, Try changes and validate, and by the recalculation of a publish (TRD-V2-ADM-003), each time before the engine. |
| TRD-V2-GATE-002 | **Response when a gate fails** (as built in P5). `POST /calculate` and `POST /try` answer **409 `ESTIMATE_GATES_FAILED`** with `gates`: all five, each `{id, ok, text, lines, problems}`, where `lines` are the line numbers to fix and `problems` says what is wrong by kind (`NO_ROLE`, `NO_HOURS`, `NO_PLATFORM`, `PLACEHOLDER_NAME`; `UNMAPPED_ROLE`; `BLANK_PLATFORM`, `UNKNOWN_PLATFORM`; `NO_BUILD_HOURS`; `SETTINGS_NOT_CHOSEN`). There is no full estimate in the answer, the engine is not called and nothing is written. `POST /validate` answers 200 with the same `gates` list, `blocking` naming the failing gates, and no engine check when one fails. A revision with no lines at all is still 409 `NO_LINES`. The gates are one function, `modules/gates.evaluate`. |
| TRD-V2-GATE-003 | The gate results are part of the revision payload (TRD-V2-API-007), so Results, My Estimates, the export and the connector can show what must be completed in place of a full estimate. |
| TRD-V2-GATE-004 | G5 is met once the revision's owner has calculated it with the four settings chosen: the revision has a run with `triggered_by = 'USER'`, or the Calculate in hand carries all four. A run made by a publish or by the recalculation job is not the owner choosing. A revision that was never calculated has not met it, a new revision of an estimate included. |
| TRD-V2-GATE-005 | The 21 Marketing Cloud items with the role Solution Architect and the 2 Agentforce items with the role Architect pass G2 and keep D12 ("treat them as it does today"). A scope of Change Management or Data Architect hours only stops at G4: the files hold no rule for it, so none is built. |
| TRD-V2-GATE-006 | When every gate passes, every other check still reports and never blocks (D24 as amended). |
| TRD-V2-GATE-008 (added with P5, extended with P6) | **How the withdrawal is decided.** Nothing stored is updated or deleted. The revision payload and My Estimates serve a full estimate for an open revision (DRAFT or CALCULATED) only when (a) the scope passes every gate as it stands, and (b) the run shown was made on the **active** rule set and the **active** rate card. Otherwise `full_estimate` is null and `full_estimate_withdrawn` says why: `GATES_FAILED` with the gate list, or `RULES_SUPERSEDED` with the run's versions. My Estimates shows no price and says the scope is to complete (`to_complete`, `gates_failing`). A publish recalculates every open revision that passes the gates, so the only open revisions left on other versions are those that could not be priced. A frozen revision keeps its figures on the versions it was calculated on. |
| TRD-V2-GATE-007 | **Withdrawal.** An open revision that fails a gate cannot be priced. Its earlier full estimate is withdrawn from Results, My Estimates, the export and the connector, which show instead what must be completed. Stored runs and their rows are never updated or deleted (the run-output trigger of migration 0025); they stay as history and are not displayed for an open revision. No screen, list, export or connector shows a figure made on the earlier formula for an open revision. |

| ID | Requirement |
|---|---|
| TRD-V2-LIN-001 (added with P6) | **A line may be saved incomplete** (PLAN §52.5). A custom line has no default role. Created or updated with no role, no hours, no platform or a placeholder name it is saved, and its payload carries `missing`, a list among `role`, `hours`, `name`, `platform`. `snap_role` is NOT NULL in the schema of record and no DDL is added: "not chosen" is stored as the empty string, and `gates.missing_fields` is the one reader that says what it means. A role, when given, must be a library role and is stored in the library's spelling, matched on the key; a platform, when given, must be a library platform. `PATCH /lines/{id}` takes a custom line's own `template_name`, `platform`, `role` and three hours; on a library line they are refused (`SNAPSHOT_IS_THE_LIBRARYS`). |
| TRD-V2-LIN-002 (added with P6) | **A reason for adjusted hours is optional** (D30). `PATCH /lines/{id}` accepts `adjusted_hours` with or without `adjustment_reason`; a blank reason is stored as NULL; a reason can be added, changed or removed later. `errors.py` no longer maps the dropped constraint. |
| TRD-V2-LIN-003 (added with P6) | **The worksheet import fills no blank** (PLAN §52.5, §52.6 row 3). A blank role is not "Consultant", a blank or unreadable Level not Medium, a blank or unreadable quantity not 1, unreadable hours not 0; the worksheet's cells are kept as written in `estimate.import_row`. An unmatched row becomes a custom line: its role is the library's spelling of the worksheet's role or not chosen, and without a Level, a quantity or readable hours it carries no hours. A matched row is the library item's line: without a Level, a quantity or readable hours its hours are adjusted to 0 with a reason naming the row and what it lacks. `selected_complexity` and `quantity` are NOT NULL in the schema of record, so such a line holds the schema's defaults (2 and 1) there; they decide nothing while the line has no hours. A row with a platform and neither an item, a role nor hours is a heading and is skipped. The import's answer carries `incomplete_count` and `incomplete_rows` (`row_no`, `line_no`, `blank`: what the worksheet does not give; `missing`: what the line lacks). |

### 4.2 Staffing adjustments (added 2026-11-17, PLAN §52/§53)

The owner of an editable revision may adjust the staffing plan after the rules have produced it (D31; PLAN §52.16). The engine is not touched.

| ID | Requirement |
|---|---|
| TRD-V2-ADJ-001 | An adjustment sets the weekly hours of one cell (staffing row × week) of the plan the rules produced. It is stored in `estimate.staffing_adjustment`, one row per adjusted cell (document 10 §4.10). No reason or note is asked for. |
| TRD-V2-ADJ-002 | Only rows the rules produced can be adjusted; a role cannot be added and a row cannot be removed. A row set to zero in every week drops out of the totals. Hours are zero or more with no upper limit; a value above the weekly maximum is reported by a check, not refused. |
| TRD-V2-ADJ-003 | Adjustments are applied **after the engine, in the calculation module**, and the result is stored as a new run, so run output stays immutable and both the rule's and the adjusted figures are kept. `staffing_row` and `role_allocation` of that run hold the adjusted figures; the rule's figures for the same rows are in the fact record of that run. |
| TRD-V2-ADJ-004 | Everything is recomputed from the adjusted grid with the run's own rates: the row's hours, revenue (hours × bill rate) and cost (hours × cost rate); the week's total; the estimate's staffed hours, revenue, cost, contingency (the contingency percentage on revenue) and both margins. |
| TRD-V2-ADJ-005 | The line trace still adds up: an adjusted row's difference is shared among the lines that drive the row in the same proportion as the row itself, so line totals equal estimate totals and the reconciliation of document 10 §5 step 10 holds unchanged. |
| TRD-V2-ADJ-006 | Clearing a cell, a row or all adjustments returns the rule's figures exactly. |
| TRD-V2-ADJ-007 | When the estimate is recalculated (scope edited, a rule set or rate card published) an adjustment is kept where its row and week still exist, and dropped and listed where they do not: the row is one the rules' plan has, and the week is between 1 and the total weeks. Calculate deletes the dropped rows from `estimate.staffing_adjustment` and returns them as `dropped_adjustments` (`ROW_NOT_IN_PLAN`, `WEEK_NOT_IN_PLAN`); a publish lists them per revision in its answer and in `publish_summary`. A week in which the rules staff nobody on that row can be adjusted: the cell exists. |
| TRD-V2-ADJ-011 (added with P5) | **What the run keeps.** `fact_record.adjustments` of the stored run holds `applied` (each cell with the adjusted hours and the rule's hours), `rows` (for each adjusted row the rule's hours, revenue, cost and weekly hours, the adjusted ones, and the adjusted weeks), `rule_totals` and `difference` (staffed hours, revenue, cost against the rules). The payload serves it as `full_estimate.adjustments`. The checks of an adjusted plan have `source: "adjustment"`: `STAFFING_ADJUSTED` and `ADJUSTED_ABOVE_WEEKLY_MAXIMUM`. Try changes and the publish preview apply the adjustments the same way and delete nothing. |
| TRD-V2-ADJ-008 | A frozen revision refuses an adjustment (409 `REVISION_IMMUTABLE`; the frozen-revision guard of migration 0022 covers the table). Only the owner may adjust (v1 `_estimate_for`). |
| TRD-V2-ADJ-009 | Visibility follows §7: an adjustment shows nothing new to anyone. Cost and cost rates of an adjusted row stay MV. |
| TRD-V2-ADJ-010 | The checks gain "the staffing plan has hand adjustments" and report a role taken above the weekly maximum. The description names each adjusted row and what the adjustment did to the estimate (§4.3). |

### 4.3 The description (`modules/describe.py`, new) (added 2026-11-17, PLAN §52/§53)

| ID | Requirement |
|---|---|
| TRD-V2-DSC-001 | The description "How this estimate was produced" has one entry for each derived value (build hours, size, role tier, builders, sprints, each phase, total weeks, contingency) and one for each staffing row, each with its inputs, rule, arithmetic and what would change it. Each entry links to the rows or lines it describes. |
| TRD-V2-DSC-002 | The text is built from the run's fact record only (document 11 §11), by fixed templates: several phrasings per rule and per branch, chosen by the facts of the run and never at random, so one run always reads the same. Every number, role, platform and phase in the text is in the fact record; no entry names a rule or a branch that did not apply. |
| TRD-V2-DSC-003 | **No language model is used** (D33). The application makes no call to any model or outside service to produce the description; no key is needed and no estimate data leaves the application. |
| TRD-V2-DSC-004 | Adjusted library lines are described the same way: what was changed, in which direction, the reason as entered, and what the adjustments did to the estimate as a whole (the engine run on the same lines without them). Adjusted staffing rows are named with what the adjustment did to the estimate. |
| TRD-V2-DSC-005 (as built, P8, 2026-11-18) | **The entries.** `describe.of(full_estimate)` returns a list, served as `full_estimate.description` by `GET /revisions/{id}`, Calculate and every route that returns the full estimate; it is computed on read from the stored run and is empty for a run stored before the fact record. An entry is `{group, key, title, value, text, notes, working, covers, facts}`: `group` is "Scope and size", "Timeline", "Roles" or "Price"; `text` is one to three sentences written for the branch the engine took; `notes` are the sentences on hand adjustments; `working` is a list of `[label, text]` with labels among Inputs, Rule, Arithmetic, What would change it, Location; `covers` lists the derived values and row keys the entry explains (the link to rows and, through the fact record's `lines`, to lines); `facts` lists every figure, role, platform and phase the entry names as `{path, value}`, the path starting at `fact_record`, `phases`, `rows`, `settings` or `totals`. |
| TRD-V2-DSC-006 (as built, P8) | **Grouping.** Every derived value and every staffing row is covered by exactly one entry, and related ones share an entry as in the approved prototype: build hours; size and role tier; (adjusted lines, when any); builders and sprints; pre-kickoff, discovery and sprint 0; build; UAT and training; go-live and post go-live; total length; one entry for each build lane (its full-time and part-time rows); the shared roles (Project Manager, Business Analyst, and each Solution Architect staffed by its share); one entry for each Solution Architect decided under D12; Offshore QA; the MuleSoft Data Architect; Change Management; the Data Architect assessment; the fixed roles; revenue (with the location); contingency (which follows the saved tick). |
| TRD-V2-DSC-007 (as built, P8) | **Phrasing.** The wording of an entry is chosen by the facts of the run: the branch taken, whether a count is one or many, whether a share was held, whether a row has post-build hours, whether a figure can be written exactly. There is no rotation of alternative wordings for the same facts. The role tier, the complexity and the size are written by name (Low, Medium, High; Small, Medium, Large), never as a number, and no phase key, row key or branch name is shown. A figure with more than two decimal places is not worked in the Arithmetic line. No cost, cost rate or margin is read or written, so the description is the same for every reader. |
| TRD-V2-DSC-009 (QA review of P8, 2026-11-18) | **Every sentence is true on every branch.** UAT is described by the length Discovery has in the run. A scoped role (Change Management, a scoped Solution Architect, the Data Architect assessment) is described by what is staffed: the weekly figure, the hours staffed against the hours scoped, and why they differ (rounded to the nearest step, raised to the minimum, capped at the maximum, whole weeks, cut off at the project's end), with an Arithmetic line. A build lane gives its weekly arithmetic, the hours staffed in Build against the hours scoped with the hours unstaffed or over, the hours a week after Build and for which weeks, and says that the timeline's builders set the length of Build while the lane is staffed for its own hours. The builder ladder is told in words. A role the rules could have staffed and did not has its own entry saying why (`covers` holds `absent:<key>`). "What would change it" names the next threshold of this run for the size and for the builders; "What it drives" is on Size and role tier; Revenue has its Arithmetic. |
| TRD-V2-DSC-008 (as built, P8) | **Hand-set line hours.** Calculate stores under `fact_record.line_adjustments` (document 11 §11) each library line whose hours were set by hand (name, the library's hours, the hours now, the reason as entered) and, when every such line has library hours, the estimate by the rules on the same lines at the library's hours (`without`) beside the estimate as calculated before any staffing adjustment (`with`): scope hours, staffed hours, revenue and total weeks, no cost. The "Adjusted lines" entry is written from it. |

## 5. API

### 5.1 New and changed routes

All routes are under `/api`. **U** means any signed-in user plus the v1 owner rule; **A** means `require_roles(*GOVERNED)`; **MV** means the field is visible only to ADMIN or MARGIN_VIEWER (§7).

| Method and path | Role | Purpose | IDs |
|---|---|---|---|
| POST /revisions/{id}/calculate | U | Full estimate (changed). Carries the four settings on first calculation; returns the gate results and no full estimate when a gate fails (changed 2026-11-17) | CAL-001..010, GATE-001..007 |
| GET /revisions/{id} | U | Adds `full_estimate`, `rules_outdated` and `rate_card_outdated` (changed). Adds the gate results, `include_contingency`, the adjustments, the lanes and the description (changed 2026-11-17) | API-001, API-007 |
| PUT /revisions/{id}/settings | U | `overall_size` is refused with 422 `SIZE_IS_DERIVED` (changed). Saves `include_contingency` (changed 2026-11-18) | API-002, API-009 |
| POST /revisions/{id}/try | U | Try changes: runs the engine on the revision's lines with alternative deal settings. Nothing is written. Offered once the revision has a run; evaluates the gates first; follows the saved tick (changed 2026-11-17) | API-003 |
| GET /revisions/{id}/staffing-adjustments | U | Lists the revision's staffing adjustments: each adjusted cell with its row key, week, adjusted hours and the rule's figure (new 2026-11-17) | API-008 |
| PUT /revisions/{id}/staffing-adjustments | U | Sets adjustments: a whole row, a phase or a run of weeks of a row to N hours a week, or one cell (new 2026-11-17) | API-008 |
| DELETE /revisions/{id}/staffing-adjustments | U | Clears adjustments: one cell, one row ("Back to the rules") or all (new 2026-11-17) | API-008 |
| POST /revisions/{id}/staffing-adjustments/preview | U | The totals, margins and checks of proposed adjustments. Nothing is written (new 2026-11-18) | API-008 |
| POST /revisions/{id}/lines/clear | U | Clear all: deletes every line of an editable revision | API-004 |
| POST /revisions/{id}/validate | U | Adds `engine_checks` (changed). Returns the gate results (changed 2026-11-17) | CAL-005, GATE-001 |
| POST /revisions/{id}/export | U | The formula workbook of §9; cost rates and cost formulas follow MV (changed 2026-11-17) | EXP-001..003 |
| GET /admin/estimating/rules | A | Active rule set, open draft, history | ADM-001 |
| PUT /admin/estimating/rules/draft | A | Create or replace the single draft (copy of active + edits) | ADM-002 |
| DELETE /admin/estimating/rules/draft | A | Discard the draft | ADM-002 |
| POST /admin/estimating/rules/draft/impact | A | Impact preview (rolled back) | ADM-004 |
| POST /admin/estimating/rules/draft/publish | A | Publish and recalculate the open revisions (`change_note` required) | ADM-003 |
| GET /admin/estimating/rate-cards | A | Active card, draft, history with rates | ADM-005 |
| POST /admin/estimating/rate-cards/draft | A | New draft, from an uploaded export (.xlsx, same columns as the source) or a copy of active + edits | ADM-005 |
| DELETE /admin/estimating/rate-cards/draft · POST …/draft/impact · POST …/draft/publish | A | As for rules | ADM-003, 004 |
| GET /admin/estimating/runs | A | Runs by rule version and rate card, with open revisions on older versions | ADM-006 |
| GET /analytics/{view} | U | One endpoint per analytics view (§8) with common filters; cost measures follow MV | INT-001..010 |

### 5.2 `full_estimate` payload

`GET /revisions/{id}` and calculate return `full_estimate`, built from the latest run (example values: golden case G-LT01, the workbook test deal LT-01) (the v1 rule: the run whose hash matches the current hash first, then the latest).

```json
{ "run_id": "…", "rule_version": "v2.0.0", "rate_card_version": "PSA-2026-10-16", "stale": false,
  "settings": {"complexity":"Medium","risk":"Medium","new_logo":false,"location":"Onshore"},
  "derived": {"size":"Small","role_tier":2,"builders":1,"sprints":2,"build_weeks":4,"total_weeks":14},
  "phases": [{"key":"pre","label":"Pre-Kick Off","weeks":1,"start_week":1,"end_week":1}, "…8"],
  "rows": [{"row_key":"pc","seq":1,"role_key":"principal","staffing_role":"Principal Consultant","priced_as":"Principal Consultant",
            "platform_scope":"All","row_type":"Fixed weekly","headcount":1,"hours":70,"weekly_hours":[5,5,"…"],
            "bill_rate":280,"revenue":19600,"cost_rate":123,"cost":8610}],
  "lines": [{"line_id":"…","normalized_platform":"MuleSoft","route":"lane:MuleSoft|developer","staffed_hours":"…","revenue":"…","cost":"…"}],
  "totals": {"scope_hours":390,"build_hours":266,"staffed_hours":1190,"revenue":288050,"contingency_pct":0.05,"contingency":14402.5,
             "revenue_with_contingency":302452.5,"cost":118660,"margin":0.6077,"margin_before_contingency":0.5881},
  "checks": [{"code":"LANE_SHORTFALL","text":"…","lines":[]}] }
```

- **MV fields** (amended 2026-11-17, PLAN §52/§53). For a user without ADMIN or MARGIN_VIEWER, the server **omits** these fields entirely: `rows[].cost_rate`, `rows[].cost`, `lines[].cost`, `totals.cost`, the per-role margin, and every `cost` inside `adjustments` and `fact_record`. Hiding them in the browser is not enough. The margin is not an MV field: **both** `totals.margin` and `totals.margin_before_contingency` are served to every estimator, and `include_contingency` says which one the screen shows (BR-V2-07, TRD-V2-SEC-002; the owner decided the margin is visible with and without contingency for everyone, and that the cost can then be derived from it is accepted).
- **Additions of 2026-11-17** (TRD-V2-API-007): the gate results, `include_contingency`, the adjustments, `lanes` and `description`. The example above predates PLAN §52; its staffed hours, money and margins are restated when the golden file is regenerated (document 13 §3).
- `rules_outdated` is true when the revision's `rule_version` is not the active rule set, and `rate_card_outdated` is true when its rate card is not the active card. The UI then shows "Newer rules published" (success measure 2).

| ID | Requirement |
|---|---|
| TRD-V2-API-001 | `full_estimate` is null for a revision with no run, and for one whose latest run is a v1 hours-only run. In the second case the UI shows "Calculate to see the full estimate". The v1 fields are unchanged. |
| TRD-V2-API-002 | `SettingsUpdate` keeps all 5 fields (so an invalid value is still refused as `VALIDATION` naming the field). `update_settings` raises 422 `SIZE_IS_DERIVED` when `overall_size` is sent, **after** `_revision_for(write=True)`, so the refusal order is 403 (not the owner) → 409 (frozen revision) → 422. The MCP `set_revision_settings` tool requires the 4 fields and no longer offers size. |
| TRD-V2-API-003 (amended 2026-11-17, PLAN §52/§53) | `POST /revisions/{id}/try` takes `{complexity, risk, new_logo, location}` and returns `{current: full_estimate, tried: full_estimate, delta: {per row_key and totals}}`. It writes nothing and records nothing. Applying it is the ordinary `PUT settings` followed by `calculate`. Owner only; also allowed on frozen revisions, because it is read-only. It is offered once the revision has a run. It evaluates the gates first and, when one fails, returns the gate results and no full estimate (§4.1). It uses the one hours figure of TRD-V2-CAL-003 and follows the saved tick. |
| TRD-V2-API-004 | `POST /revisions/{id}/lines/clear` takes `{confirm: true}` and runs in one transaction: `_revision_for(write=True)`, then delete every line (attribution and resolution cascade as in `remove_line`), then one `LINE_REMOVED` event per line (`before {line_no, template_name}`), then one audit row `CLEAR_LINES {revision_id, lines}`. Returns `{removed: n}`. It refuses with 409 `NOTHING_TO_CLEAR` when there are no lines, 409 `REVISION_IMMUTABLE` when the revision is frozen, and 422 `CONFIRM_REQUIRED` without `confirm`. Stored runs are untouched, so the revision reads as stale. |
| TRD-V2-API-005 | New error codes are mapped in `errors.py` (document 10 §11), including `revision_is_frozen` → 409 `REVISION_IMMUTABLE`. |
| TRD-V2-API-006 | `docs/openapi.json` is regenerated (`make openapi`), and `make openapi-check` passes in CI. |
| TRD-V2-API-007 (added 2026-11-17, PLAN §52/§53) | **Revision payload additions.** `GET /revisions/{id}` and calculate carry: (1) the **gate results** (§4.1), always, pass or fail; (2) `include_contingency`, the saved tick of the revision (false until ticked); (3) the **adjustments**: each adjusted cell with its row key, week, adjusted hours and the rule's figure, with the row's and the estimate's difference against the rules, and any adjustment dropped at the last recalculation; (4) `lanes`: the build lanes of the run (scoped, full-time, additional, post-build, allocated, variance); (5) `description`: the entries of §4.3. When a gate fails, `full_estimate` is null and (3)–(5) are absent. My Estimates returns each estimate as saved: its figure with contingency when it was saved ticked and without when it was not, the contingency state, and whether it is adjusted or to complete. **As built (P7).** The lanes, the fact record and the adjustment summary (`adjustments`: `applied`, `rows`, `rule_totals`, `difference`) are inside `full_estimate`; the adjusted cells are also served at the top level as `staffing_adjustments` (`row_key`, `week_no`, `hours`, `rule_hours`), present even when the full estimate is withdrawn, with `rule_hours` null then. My Estimates rows carry `include_contingency`, `adjusted`, `to_complete`, `gates_failing`, `revenue`, `contingency_pct`, `contingency`, `revenue_with_contingency`, `total_weeks`, `staffed_hours` and `price` (revenue with contingency when ticked, revenue when not); the run shown is the one made on the revision's current inputs; a withdrawn estimate has no price, weeks or hours. |
| TRD-V2-API-008 (added 2026-11-17, PLAN §52/§53) | **Staffing adjustment endpoints** (§5.1): set, clear and list, for a row, a range of weeks (a phase or a run of weeks) or a cell. All three use `_revision_for`; set and clear use `write=True`, so the refusal order is 403 (not the owner) → 409 `REVISION_IMMUTABLE` (frozen revision). A set that names a row or a week the rules did not produce, or negative hours, is refused. Set and clear save the adjustments and store a new run (TRD-V2-ADJ-003); they return the revision payload. The screen recalculates the totals as a figure changes and saves on confirmation (document 12 §9.3); nothing is stored until then. PLAN §53.4 P7 names these endpoints by purpose only; the paths of §5.1 are named by this document. **As built (P7).** `PUT` takes `row_key`, `hours` (zero or more) and `scope`: `row` (every week the rules staff the row), `phase` (with `phase`: `pre`, `disc`, `s0`, `build`, `uat`, `train`, `golive`, `post`, or `after_build` for everything after Build), `weeks` (with `from_week`, `to_week`) or `week` (with `week_no`). A week set to the rule's own figure has its adjustment removed; a set that changes nothing stores no run and no audit row. `DELETE` takes query parameters: `row_key` with `week_no`, or with `from_week` and `to_week`, or alone, or none for every adjustment; a week without a row is 422 `ROW_REQUIRED`; it returns `cleared`, the count. Refusals: 422 `UNKNOWN_STAFFING_ROW` (detail `rows`, the keys that exist), 422 `WEEK_OUTSIDE_PROJECT`, 409 `ESTIMATE_GATES_FAILED`. `GET` returns `total_weeks`, `phases`, `rows` (each row of the rules' plan with `rule_weekly_hours`) and `adjustments`. `POST /revisions/{id}/staffing-adjustments/preview` takes `cells` (`row_key`, `week_no`, `hours`) laid over the saved cells and `include_contingency`, writes nothing, and returns `totals` (filtered as §5.2), `rows`, `week_totals`, `difference` and `checks`: the screen takes margin and cost from it while a figure changes (ruling of 2026-11-17). Audit actions: `ADJUST_STAFFING`, `CLEAR_STAFFING_ADJUSTMENTS`. |
| TRD-V2-API-009 (added 2026-11-17, PLAN §52/§53) | **Saving the tick.** `include_contingency` is saved on the revision (`estimate_revision.include_contingency`). It changes no run and no hash. **As built (P7).** `PUT /revisions/{id}/settings` takes `include_contingency` (a strict boolean), alone or with the settings; it is saved on an editable revision, audited as `SET_INCLUDE_CONTINGENCY`, and returned. |

## 6. Admin Console: Estimating (`modules/estimating_admin.py`)

| ID | Requirement |
|---|---|
| TRD-V2-ADM-001 | A new console section, **Estimating**, has the areas Rules, Rate card and History (document 12 §6), all roles `["ADMIN"]` (GOVERNED). |
| TRD-V2-ADM-002 | A draft is created only from the active rule set (`based_on`); only one may exist at a time (`DRAFT_EXISTS`). The draft is validated by the Pydantic `RuleParams` model on every save, and a save writes audit `SAVE_RULES_DRAFT`. |
| TRD-V2-ADM-003 (amended 2026-11-17, PLAN §52/§53) | Publish follows the sequence in document 10 §6. Every open revision is recalculated; one that fails a gate cannot be priced: it is counted and listed in the publish summary, and its earlier full estimate is withdrawn (TRD-V2-GATE-007). A staffing adjustment is kept where its row and week still exist, and dropped and listed where they do not (TRD-V2-ADJ-007). It requires `change_note`, assigns the next `rule_version` (minor +1), recalculates every open revision of every owner in the same transaction, and writes `publish_summary` and the audit rows. For more than 500 open revisions it still runs in one transaction; the budget is ≤ 60 s for 500 revisions (NFR-002). No infrastructure change: the Cloud Run service timeout is unset, so its default of 300 s applies; if NFR-002 fails, a batch design is proposed before anything else changes. |
| TRD-V2-ADM-004 | Impact preview uses the same code path inside a transaction that is rolled back. It returns, per open revision, the hours, weeks, revenue with contingency, cost (MV) and margin before → after, plus the totals. **Owner names are shown to the Administrator** (this is the console, the v1 owner-and-admin read path), but never in Analytics. |
| TRD-V2-ADM-005 | A rate-card draft is created from an upload of the PSA export (`.xlsx`). It accepts the columns `Resource Role`, `Bill Rate`, `Cost Rate` and the currency columns; any other currency gives 422 `RATE_CARD_CURRENCY`, and duplicate roles give 422 `RATE_CARD_INVALID`. A draft can also be made as a copy of the active card with edits. Publishing validates that every staffed and lane role (through `pricedAs`) has a rate. Missing rates are listed and refused (`RATE_CARD_INVALID`). |
| TRD-V2-ADM-006 | History lists every rule set and rate card with published_by, published_at, change_note and the diff from the previous version, plus "estimates on older rules": open revisions whose versions are not the active ones. That number is 0 after every publish. |

## 7. Security and visibility

| ID | Requirement |
|---|---|
| TRD-V2-SEC-001 (amended 2026-11-17, PLAN §52/§53) | Estimates stay owner-only (v1 `_estimate_for`). Try changes, Clear all, the staffing adjustment endpoints and the full estimate payload use the same check. |
| TRD-V2-SEC-002 (amended 2026-11-17, PLAN §52/§53) | **Cost and cost rates** are returned only to ADMIN or MARGIN_VIEWER, in the API, the export, the connector and analytics (cost as a measure); margin by role stays with them. **The margin follows the "Include contingency" tick for every estimator**: the margin without contingency when the tick is off, the margin with it when the tick is on (D29, PLAN §52.7). The server enforces both; hiding a field in the browser is not enough. This replaces the earlier rule, which kept the margin before contingency to ADMIN and MARGIN_VIEWER. |
| TRD-V2-SEC-005 (added 2026-11-17, PLAN §52/§53) | **The saved tick.** `estimate_revision.include_contingency` is false until ticked, is the same for every estimator, and decides what Results, Try changes, My Estimates, the export's Summary and the connector show: unticked, the headline, the stat cards, the staffing plan's footer and the margin are without contingency; ticked, the contingency amount at the risk level's percentage, the revenue with contingency and the margin with it. The engine does not change: both revenues and both margins are computed and stored with every run. |
| TRD-V2-SEC-003 | Analytics return aggregates only. They never return an estimate name, a client name or an owner identity. Breakdowns by estimator are counts of distinct owners only. The All estimates console screen (owner-only) stays the only list of everyone's estimates (TRD-INT-041). |
| TRD-V2-SEC-004 | Rule sets and rate cards are written only by ADMIN through the routes in §5.1. The database triggers refuse any edit of a published version (document 10 §4.1, §4.2), whatever the caller. |

## 8. Analytics (`modules/analytics.py`)

All figures are computed from the views in schema `analytics` (document 10 §4.9) plus v1's insight tables. They are computed at request time, which makes them "live" (D23): recalculating an estimate changes them on the next load.

| ID | Requirement |
|---|---|
| TRD-V2-INT-001 | **Filters**, common to every endpoint: `from`, `to` (by estimate `created_month`), `category` (offering id or bucket), `platform` (normalised), `location`, `complexity`, and `measure` ∈ `scope_hours, staffed_hours, revenue, cost`. `cost` is MV-only; for anyone else it gives 403 `MEASURE_NOT_PERMITTED`. |
| TRD-V2-INT-002 | **Views** (one route each, `GET /api/analytics/<name>`): `overview`, `offerings`, `outside-offerings`, `custom-scope`, `estimating-behaviour`, `delivery`, `insights` — seven routes behind the six tabs of document 12 §5 (the tab "Gaps & custom scope" reads `outside-offerings` and `custom-scope`). Each response carries `basis: {estimates, runs, rule_versions[], rate_cards[], as_of}` so the screen can say what it measured. |
| TRD-V2-INT-003 | **Offerings**: measure by `category` over `v_line_fact`; trend by month; the offering with the largest growth over the period (first half against second half of the filtered months, at least 3 estimates in each half). Outside the offerings: the ENABLING, DELIVERY_SERVICES (by `service_type`), NOT_PRODUCTISED (by `gap_cluster_id`) and NOT_RESOLVED buckets, the latter split into custom lines and library lines. |
| TRD-V2-INT-004 | **Custom scope that recurs**: the clusters in `govern.scout_cluster`, as written by the v1 custom-scope scout, unchanged. Each cluster shows its members' measure from `v_line_fact` (lines with `line_kind='CUSTOM'`). The action "Propose to the library" opens the v1 candidate flow (`POST /api/candidates`, origin line). v2 does not cluster by itself. |
| TRD-V2-INT-005 | **Hours drift** uses the v1 rule exactly: `insight_stats.DRIFT_MIN_OVERRIDES = 3`; an item drifts when max(up, down) ÷ override_count > 0.5, over the v1 windows (90, 365, all). It reads `insight.scope_item_usage_stats` and `insight.pattern_change` (`OVERRIDE_TREND`), the nightly job's output. The "Queue to Pattern changes" link goes to `/admin/patterns`. v2 does not compute drift itself. |
| TRD-V2-INT-006 | **Scoped together** uses `insight.scope_item_cooccurrence` as computed by v1: at least 3 estimates together, lift = together × estimates ÷ (pa × pb), over the latest revision of each estimate. |
| TRD-V2-INT-007 | **Estimating behaviour**: tier mix (`selected_complexity`) by platform; the adjusted share of lines (`is_adjusted`); the reasons for adjustment, taken from `estimate_line.adjustment_reason` of the basis lines through `line_id` (the reason text is shown verbatim, without estimate or owner); library coverage, meaning library items used / published per platform from `gsim.scope_item`; items never scoped in the period. |
| TRD-V2-INT-008 | **Delivery**: the duration distribution (`total_weeks`); scope hours against weeks; staffed hours, revenue and cost by `staffing_role` (`v_staffing_fact`); and the same by size and by location. Margin by role is MV. Revenue per scope hour = Σ revenue ÷ Σ scope hours. |
| TRD-V2-INT-009 | **Insights**: rule-based statements generated on each load. Each states its numbers and its rule. Example: "OFF-FSCP is the most delivered offering: 1,820 scope hours in 6 estimates (31 % of scope) — rule: largest share of the measure in the period". An insight is emitted only when its threshold holds, and the thresholds are constants in `analytics.py`, listed in document 12 §5.7. |
| TRD-V2-INT-010 | **Exactness**: every figure equals the same figure recomputed by SQL from `estimate.*` for the same filter. `test_analytics_exact.py` proves this for every view. Every table and chart offers "Copy" and "Download CSV" from the same response (BR-V2-36). |
| TRD-V2-INT-011 | Performance: each analytics view answers in ≤ 800 ms at p95 with 2,000 estimates and 100,000 line facts. If the views fail this budget, the plan is a materialised summary refreshed in the calculate transaction. That would be a schema change and needs PLAN approval first. |

## 9. Export (`modules/exports.py`) (amended 2026-11-17, PLAN §52/§53)

The three requirements below replace the earlier value-only export (PLAN §52.9, §53.9 point 2). The product owner confirms one export in Excel; in the repository an export is recalculated in LibreOffice (`handoff_v2/qa/export/recalc.py`).

| ID | Requirement |
|---|---|
| TRD-V2-EXP-001 | **Every estimate export is the formula workbook.** Its sheets are Scope, Parameters, Rates, Calc, Phases, Staffing, Summary, Description and Lines traced. This holds in every state of the estimate: (1) calculated; (2) calculated with hand adjustments; (3) saved but not yet calculated, or failing a gate: the Scope sheet and its totals are in formulas and the other sheets say what must be completed. No export holds a plain number where a formula belongs: no total, revenue, cost or margin cell holds a typed number. **Every formula is written with its calculated value**, so the workbook also reads correctly in a viewer that does not calculate; `XlsxWriter` is used for this (approved, PLAN §53.9), because `openpyxl` cannot do it. Files exported before this build stay as they were stored; exporting again gives the formula workbook. |
| TRD-V2-EXP-002 | **The sheets** (PLAN §52.9). **Staffing**: each week cell is a formula on its row's segments in Calc; row total = the sum of its weeks; row revenue = row total × bill rate; row cost = row total × cost rate; "Total hours" under each week and under the total column; total revenue and total cost; no revenue-by-week or cost-by-week rows. A week cell typed over by a reader moves its row total, its row revenue and cost, its week total and, through them, the Summary. A cell adjusted in the application (§4.2) is written as the adjusted number, shaded, with the rule's figure in a note; all totals stay formulas. **Phases**: each phase's weeks by formula from Calc; start week = the previous end + 1; end week = start + weeks − 1; total weeks = the last end; the Build sprints the same way. **Summary**: every figure a formula on the other sheets: scope and build hours, staffed hours, total weeks, revenue, the "Include contingency" cell (written as saved, TRD-V2-SEC-005) with the contingency amount and the revenue with contingency, cost and both margins where the reader may see them, hours by role, by platform and by offering; the gate results show on Summary. **Scope**: library hours by formula from the tier; resolved hours = adjusted hours if present, else library hours × quantity; the normalised platform and role the engine used (PLAN §52.6 row 4). **Parameters, Rates**: the run's rule set and rate card. **Calc**: the rule workbook's formulas, with the shared roles on the application's base (document 11 §7.2). **Description**: the entries of §4.3. **Lines traced**: the line trace, as before. **Guards**: hours accept numbers of zero or more; roles and platforms come from lists; spare lane rows and week columns past the current end, and the limit stated on the sheet. |
| TRD-V2-EXP-003 | **Visibility and source.** Cost rates and cost formulas (row cost, total cost) are written only for ADMIN and MARGIN_VIEWER (TRD-V2-SEC-002). The export's Summary follows the saved tick as the screens do (PLAN §52.7). PLAN §52.9 writes "cost and both margins where the reader may see them" and does not say how the Summary of an export without cost shows the margin that every estimator may see (a margin formula needs the cost); that point is put to the owner before package P10 and recorded here then. The export uses the run whose hash matches the current lines and adjustments, as in v1; without one it is in state (3) of TRD-V2-EXP-001. A recalculated export equals the engine on Staffing, Phases and Summary for each golden case; an edited quantity, rate and parameter match the engine on the edited inputs; an estimate with adjustments exports the adjusted figures and the same totals as the screen (document 13 §14). |

## 10. Connector (MCP)

| ID | Requirement |
|---|---|
| TRD-V2-MCP-001 | Server `INSTRUCTIONS` item 3 is replaced by: "Version 2 calculates the full estimate (timeline, staffing, revenue, contingency, cost and margin) from the published rule set and rate card. Cost and margin before contingency are returned only to Administrators and Margin Viewers. Size is derived; do not set it." The descriptions of `calculate_revision` and `get_revision` are updated to match. |
| TRD-V2-MCP-002 | `set_revision_settings` takes 4 fields (no `overall_size`). |
| TRD-V2-MCP-003 | New tools: `try_revision_settings` (POST /revisions/{id}/try, read-only) and `clear_revision_lines` (POST /revisions/{id}/lines/clear, `writes=True, destructive=True`). Publishing rules and cards is **not** exposed, in line with v1's choice not to expose administration that changes everyone's numbers. `test_mcp_catalogue_walk.py` must pass. |
| TRD-V2-MCP-004 (added 2026-11-17, PLAN §52/§53) | The connector's tools follow the API (PLAN §53.4 P7): `calculate_revision` takes the four settings; `get_revision` carries the gate results, the saved tick, the adjustments, the lanes and the description, and shows the estimate as saved; a revision that fails a gate shows what must be completed and no price; tools to set, clear and list staffing adjustments map to the routes of TRD-V2-API-008 (`set_staffing_adjustment`, `clear_staffing_adjustments`, `list_staffing_adjustments`), and `set_include_contingency` saves the tick (TRD-V2-API-009). The sentence of TRD-V2-MCP-001 on visibility is amended to TRD-V2-SEC-002: cost and cost rates are returned only to Administrators and Margin Viewers, and the margin follows the saved tick. The location setting is named "Development team location" in the connector, as on the screen and in the export. `test_mcp_contract.py` and `make openapi-check` pass. |

## 11. Frontend

| ID | Requirement |
|---|---|
| TRD-V2-UI-001 | `Results.tsx` replaces the v2 placeholders (PHASES · VERSION 2, the reserved ROLE SUMMARY cells, the WEEK-BY-WEEK disabled panel, `v2-panel`) with the full estimate (document 12 §3). The v1 sections stay. |
| TRD-V2-UI-002 | `Workspace.tsx` `SETTING_ROWS`: `overall_size` becomes a read-only row ("Overall size · set by the rules", showing the last derived size or "after calculation"); risk becomes "Risk level · sets contingency". The modal text "Risk is captured for reference and does not affect the calculation." is removed. |
| TRD-V2-UI-003 | The revision label is removed from the build screens: the Workspace header and the Results workbar ("Full estimate · revision N" becomes "Full estimate"). It stays in My estimates' row status and in the console, where revisions are managed. |
| TRD-V2-UI-004 | A **Clear all** button sits on the Workspace line list (testid `clear-lines`). It opens an inline confirmation (`confirm-clear-lines`, "Remove all N lines?", buttons Remove all / Keep) and calls TRD-V2-API-004. |
| TRD-V2-UI-005 | New routes: `/analytics` (top-level nav "Analytics"), `/estimates/:estimateId/results/:revisionId/try` (or a Try changes panel on Results), `/admin/estimating/rules`, `/admin/estimating/rate-card`, `/admin/estimating/history`. |
| TRD-V2-UI-006 | The landing text (App.tsx "Version 1 resolves hours only…") is replaced. No new hex values: the tokens of `styles.css` only. Charts follow document 12 §7. |
| TRD-V2-UI-007 (added 2026-11-17, PLAN §52/§53) | The approved screens of `docs/design/2026-11-17_estimate_refinement/` are built as document 12 §9 states them: Scope lines (`Workspace.tsx`), the adjusting-factors step, Results (`Results.tsx`: the contingency checkbox, the adjustable staffing plan, the description, the checks and the lane table; the "Revenue by week" and "Cost by week" rows and the lines-traced table removed) and My Estimates (`MyEstimates.tsx`). The screen shows figures only, never a formula. The frontend still never calculates the rules: while a staffing figure is being changed the page recomputes only the totals of the adjusted grid (the row total and its revenue, each week's total, staffed hours, revenue, cost and margins, PLAN §52.16) from the figures the server has already sent it, and the saved result comes from the server (TRD-V2-ADJ-003). The page of a reader without ADMIN or MARGIN_VIEWER holds no cost rate (TRD-V2-SEC-002); how the margin moves on that page before the adjustment is saved is not settled by PLAN §52.16 and is put to the owner before package P9. This supersedes TRD-V2-UI-002 where it says the deal settings are pre-set in the Project settings dialog. |

## 12. Operations and rollout

| ID | Requirement |
|---|---|
| TRD-V2-OPS-001 | **Order**: the v2 migration (migrate) → roles.sql (amended) → seed, including `load_estimating_rules.py` → validation (amended) → grants → `v2-schema-tests` → deploy → `python -m app.jobs.recalculate_open --reason BACKFILL` once per environment, with output in RUNBOOK.md. |
| TRD-V2-OPS-002 | The Terraform `db_gate` and `cloudbuild.yaml` gain the new seed step and the `v2-schema-tests` step. The backfill runs as a one-off `gcloud run jobs execute estimator-db-gate`-style command documented in RUNBOOK. No new scheduled job. |
| TRD-V2-OPS-003 | `VERSION` becomes `2.0.0`. There is a BUILD_LOG entry and a PLAN §49 heading "(date, v2.0.0)". Deviations go in `docs/qa/DEVIATIONS.md` as `D-2.0.n`. |
| TRD-V2-OPS-004 | **Rollback**: the migration is additive. Rolling back the application leaves v2 rows in place and v1 ignores them. Version 1 code reads `calculation_result` columns it knows only. Reactivating `v1-hours-only` is refused by design: an active rule set must have params (`rule_version_params_present`), so a rollback is a code rollback, not a data one. |
| TRD-V2-OPS-005 (added 2026-11-17, PLAN §52/§53) | **Release 2.1.0** (PLAN §53.4 P11). Development first: migration `0026` (document 10 §4.10); the new rule-set version, carrying `ratioRoles.bands`, published through the Admin Console; every open revision recalculated through the existing recalculation path, one audit row each; the publish summary kept. A revision that passes the gates gets a new run and its screens, My Estimates and its export show that run only; one that fails a gate is withdrawn (TRD-V2-GATE-007). A frozen revision (submitted, approved or superseded) is never recalculated or edited; it keeps its figures. Staging and Production follow on the owner's word. Deviations go in `docs/qa/DEVIATIONS.md` as `D-2.1.n`. |

## 13. Testing

The tests are listed in document 13. In summary:
- the engine golden vectors (23);
- the schema tests (8 checks, 13 rejections);
- API tests per route;
- the analytics exactness tests;
- publish and impact tests;
- the visibility tests;
- the v1 suite with its documented changes;
- the e2e acceptance criteria AC-048 onwards;
- the refinement tests of document 13 §14 (added 2026-11-17, PLAN §52/§53): the gates, the shared roles, the staffing adjustments, the description, the saved tick and the formula export.
