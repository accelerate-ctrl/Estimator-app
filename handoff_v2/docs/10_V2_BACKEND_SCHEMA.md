# Estimator Version 2: Backend Schema

Document 10 of the handoff set. It defines every database change version 2 makes, why each one is needed, and how the application writes and reads it. **The repository's database is the source of truth.** The build writes the v2 migration in `db/migrations/` (next free number) and the schema proofs in `db/tests/`, against the schema of a fresh `make db-gate` database. `reference/sql/*.reference.sql` is the design reference this document was proven with (§10). It is used to cross-check and is never applied. Where this document disagrees with the repository, the repository wins and the difference goes to the plan. The schema of record in the repository, `handoff/database/schema.sql`, is **not edited**. Version 2 adds migration 0025 under `db/migrations/`, and the approval goes through PLAN.md §49 (§12), as CLAUDE.md requires. The refined estimating model adds **one further migration, `0026`** (§4.10), approved by the product owner on 2026-11-17 through PLAN.md §52.11 (amended 2026-11-17, PLAN §52/§53).

## 1. Principles

1. **Additive only.** Nothing that version 1 created is dropped, renamed or loosened. The one structural change is the primary key of `estimate.role_allocation`. That table is empty in every environment, and the migration aborts if it is not (§4.6). **One approved exception** (amended 2026-11-17, PLAN §52/§53): migration `0026` drops the version 1 check `line_override_needs_reason` on `estimate.estimate_line`, because a reason for adjusted library hours is now optional (§4.10). Apart from that dropped check, no existing column, constraint, view or function changes.
2. **The seam is filled, not rebuilt.** Version 1 reserved `calculation_rule_version`, `rate_card_version`, `rate_card_rate`, the NULL v2 columns of `calculation_result`, `role_allocation`, `phase_allocation`, `estimate_revision.rate_card_version` and the `MARGIN_VIEWER` role. Version 2 uses each of them for the purpose it was reserved for.
3. **The rate card tables are unchanged.** The two rate card tables gain no column, per the product owner's instruction "leave the rate card database as is". Draft and published state is read from `effective_from` (NULL means draft). Immutability is added by triggers, and no column is added.
4. **A calculation run is a self-describing record.** Its outputs (totals, phases, staffing rows, the weekly grid and the per-line allocation) are written once and never updated. They stay correct even after the revision's lines change, because a CALCULATED revision is still editable in version 1 (`EDITABLE_REVISION_STATUSES = ("DRAFT","CALCULATED")`).
5. **The insight schema and the event vocabulary are untouched.** `validation.sql` section D pins `insight` at 9 tables with no routines. `insight.estimate_event.event_type` keeps its 14 values. Analytics live in a new schema, `analytics`, which contains views only.
6. **The database enforces what can be enforced**: published rule sets and rate cards are immutable, there is one active version of each, a result is either hours-only or complete, run outputs are immutable, and a line allocation must belong to the run's revision. The engine and API enforce the rest, and each rule says where it is enforced.

## 2. Version 1 objects that version 2 writes or reads

| Object | Version 1 state | Version 2 use |
|---|---|---|
| `estimate.calculation_rule_version (rule_version PK, description, is_active, created_at)` | 2 rows: `v0-prototype` (inactive), `v1-hours-only` (active) | Adds parameters and a lifecycle (S59). `v2.0.0` is seeded from the workbook and becomes the only active rule set (§9) |
| `estimate.rate_card_version (rate_card_version PK, description, effective_from, effective_to, is_active)` | empty | One version per published card; `PSA-2026-10-16` is seeded (§9) |
| `estimate.rate_card_rate (rate_card_version, staffing_role) PK, bill_rate, cost_rate NOT NULL ≥ 0` | empty | 34 rows from the Professional Services rate card export |
| `estimate.estimate_revision.rule_version`, `.rate_card_version` | rule stamped on revision create; rate card NULL | Both stamped by `calculate` with the active versions (§5) |
| `estimate.estimate_revision.overall_size` | chosen in Project settings | **Written by `calculate`** with the derived size (decision B3); the API refuses it as a setting (§11) |
| `estimate.calculation_run (… rule_version FK, rate_card_version FK, input_hash, status, warnings, run_by, run_at)` | `rate_card_version` NULL, `warnings` = v1 line warnings | `rate_card_version` set; `warnings` = v1 line warnings + engine checks (document 11 §9); `triggered_by` added (S61) |
| `estimate.calculation_result` | `scope_hours`, `hours_by_role`, `hours_by_platform`; the v2 columns are NULL | Every column is filled (S62) |
| `estimate.phase_allocation (run_id, phase_name) PK, seq, weeks` | empty | 8 rows per run, plus a key and the week range (S66) |
| `estimate.role_allocation` | empty | The weekly grid, keyed by staffing row (S64) |
| `auth.app_role` `MARGIN_VIEWER` | exists and opens nothing | Opens cost, cost rates and margin by role (document 09 §7) |
| `insight.estimate_event` | 14 event types | `CALCULATED` (`after_value.trigger` carries the cause), `LINE_REMOVED` (one per line on Clear all), `SETTINGS_CHANGED`. No new type |
| `audit.audit_event.action` (no CHECK) | ~80 literals | New literals: `PUBLISH_RULES`, `SAVE_RULES_DRAFT`, `DISCARD_RULES_DRAFT`, `PUBLISH_RATE_CARD`, `SAVE_RATE_CARD_DRAFT`, `DISCARD_RATE_CARD_DRAFT`, `RECALCULATE_ON_PUBLISH`, `CLEAR_LINES` |

## 3. Change register (continues PLAN.md's register after S58)

| ID | Object | Change | Reason |
|---|---|---|---|
| S59 | `estimate.calculation_rule_version` | Adds `params jsonb, state, based_on, source_file, source_sha256, created_by, published_by, published_at, change_note, publish_summary`. Adds 4 CHECKs, 2 partial unique indexes (one active, one draft) and the trigger `trg_rule_version_published` | Rule parameters are edited in the Admin Console, versioned and immutable once published (BR-V2-20, 21) |
| S60 | `estimate.rate_card_version`, `estimate.rate_card_rate` | **No columns.** Adds 2 CHECKs, 2 partial unique indexes and 2 triggers (`trg_rate_card_version_published`, `trg_rate_card_rate_published`) | The card is loaded as is; a published card is immutable (BR-V2-23) |
| S61 | `estimate.calculation_run` | Adds `triggered_by text NOT NULL DEFAULT 'USER' CHECK IN ('USER','RULE_PUBLISH','RATE_CARD_PUBLISH')` and the index `(revision_id, run_at DESC)` | Records whether the user or a publish caused the run (BR-V2-21, 24) |
| S62 | `estimate.calculation_result` | Adds `build_hours, derived_size, role_tier, builders, build_weeks, contingency_pct, contingency, revenue_with_contingency, margin_before_contingency, calc_complexity, calc_risk_level, calc_new_logo, calc_delivery_location`. Adds 3 CHECKs, including `calculation_result_full_or_hours_only` | Full-estimate totals; the deal settings the run actually used |
| S63 | `estimate.staffing_row` (new) | One row per staffing-plan row of a run | The 0001 role_allocation key cannot hold two rows with the same role and platform label (reference case T08) |
| S64 | `estimate.role_allocation` | Adds `row_key`. The primary key becomes `(run_id, row_key, week_no)`. Adds an FK to `staffing_row`, `CHECK (hours > 0)` and an immutability trigger | The weekly grid hangs off its staffing row |
| S65 | `estimate.line_allocation` (new) | One self-describing row per line per run, with a guard trigger and an immutability trigger | D15 traceability; the source for analytics |
| S66 | `estimate.phase_allocation` | Adds `phase_key, start_week, end_week` and 2 CHECKs | The timeline needs week ranges |
| S67 | schema `analytics` (new) | Views `v_estimate_basis`, `v_line_fact`, `v_staffing_fact`; grants | Live analytics (D23) without touching `insight` |
| S68 (added 2026-11-17, PLAN §52/§53) | `estimate.calculation_result` | Adds `lanes jsonb` and `fact_record jsonb` (migration 0026) | The build lanes of the run and the facts the description is built from (PLAN §52.8) |
| S69 (added 2026-11-17, PLAN §52/§53) | `estimate.estimate_revision` | Adds `include_contingency boolean NOT NULL DEFAULT false` (migration 0026) | The saved "Include contingency" tick (PLAN §52.7) |
| S70 (added 2026-11-17, PLAN §52/§53) | `estimate.staffing_adjustment` (new) | One row per adjusted cell of the staffing plan (migration 0026) | The estimator's adjustments to the staffing plan (PLAN §52.16) |
| S71 (added 2026-11-17, PLAN §52/§53) | `estimate.estimate_line` | **Drops** the check `line_override_needs_reason` (migration 0026) | A reason for adjusted library hours is optional (PLAN §52.5) |

## 4. Objects in detail

### 4.1 `estimate.calculation_rule_version` (S59)

| Column | Type | Rule |
|---|---|---|
| rule_version | text PK | Semantic version: `v2.0.0`, then `v2.1.0` and so on. Assigned at publish: minor +1 for any parameter change, major only by migration |
| description | text NOT NULL | One-line summary |
| is_active | boolean | At most one row is true (`calculation_rule_version_one_active`), and only a PUBLISHED row (`rule_version_active_is_published`) |
| state | text NOT NULL DEFAULT 'PUBLISHED' | `DRAFT` → `PUBLISHED` → `RETIRED`; at most one DRAFT (`calculation_rule_version_one_draft`). The default keeps the two v1 rows valid |
| params | jsonb | The rule set (shape below). NOT NULL except for `v0-prototype` and `v1-hours-only` (`rule_version_params_present`) |
| based_on | text FK → rule_version | The version the draft was copied from |
| source_file, source_sha256 | text | For a seeded set, `Estimating_Rule_Model.xlsx` and its SHA-256; NULL for Admin Console edits |
| created_by, published_by, published_at | text, text, timestamptz | Publish stamps are required once the state is not DRAFT (`rule_version_published_stamped`; the v1 rows are exempt) |
| change_note | text | Required by the API at publish (`CHANGE_NOTE_REQUIRED`) |
| publish_summary | jsonb | Written in the publishing transaction **before** the row leaves DRAFT: `{recalculated, skipped_frozen, revisions:[…], deltas:{…}}` (document 09 §6) |

The trigger `trg_rule_version_published` (BEFORE UPDATE OR DELETE) works as follows:
- It refuses to delete any row that is not DRAFT.
- On a non-DRAFT row it refuses every change except two: `is_active` may flip, and `state` may move from PUBLISHED to RETIRED.
- A refusal raises `check_violation` with the constraint name `rule_version_is_published`.

**`params` shape.** Every key is required, and the API validates it with a Pydantic model before saving a draft. The workbook reference is given for each value. The seeded values are the workbook's.

```json
{
  "schema": 1,
  "time":        { "hoursPerFteWeek": 40, "sprintLengthWeeks": 2 },                          // P1, P2
  "rounding":    { "step": 5, "min": 5, "max": 40 },                                         // P3, P4, P5
  "buildRoles":  { "postBuildPct": 0.5 },                                                    // P6 (placeholder)
  "ratioRoles":  { "businessAnalystPct": 0.25, "projectManagerPct": 0.25,                     // P7, P8
                   "solutionArchitectPct": 0.25, "solutionArchitectMinPlatformHours": 80,      // P9, P10 (placeholder)
                   "offshoreQaPct": 0.25, "dataArchitectMulesoftPct": 0.25,                  // P11, P12
                   "changeManagementPct": 1.0,                                               // Calc E87
                   "bands": [10, 20, 40] },                                                  // shared-role rounding (not in the workbook; PLAN §52.3)
  "fixedRoles":  { "principalLowHrsPerWeek": 5, "technicalDirectorLowHrsPerWeek": 0,         // P13, Calc I90 (TD at tier 1)
                   "mediumHrsPerWeek": 5, "highHrsPerWeek": 10 },                            // P14, P15
  "scopedRoles": { "dataArchitectAssessmentHrsPerWeek": 20 },                                // P16
  "size":        { "smallBelowHours": 400, "mediumUpToHours": 1200 },                        // P17, P18 (placeholders)
  "contingencyPct": { "Low": 0, "Medium": 0.05, "High": 0.10 },                              // P19, P20, P21 (placeholders)
  "phases": { "preKickoffWeeks": 1, "preKickoffWeeksNewLogoHigh": 2, "discoveryMinWeeks": 2, // P22, P23, P24
              "sprint0Threshold": 6, "sprint0Weeks": 1, "sprint0WeeksLarge": 2,              // P25, P26, P27
              "uatExtraWeeksHigh": 1,                                                        // P28
              "trainingSmallMaxSprints": 3, "trainingSmallWeeks": 1,                         // P29, P30
              "trainingLargeMinSprints": 8, "trainingLargeWeeks": 3, "trainingMidWeeks": 2,  // P31, P32, P33
              "goLiveWeeks": 1, "postGoLiveWeeks": 2 },                                      // P34, P35
  "scopeRoleLabels": { "developer": "Developer", "consultant": "Consultant",                 // P36, P37
                       "changeManagement": "Change Management Consultant",                   // P38
                       "dataArchitect": "Data Architect" },                                  // P39
  "platformLabels": { "mulesoft": "MuleSoft" },                                              // P40
  "builderLadder": [ { "builders": 1, "minSprints": 0, "maxSprints": 4 },                    // Parameters A48:C50
                     { "builders": 2, "minSprints": 3, "maxSprints": 6 },
                     { "builders": 3, "minSprints": 6, "maxSprints": null } ],
  "locationMap": { "Onshore":   { "developerLane": "Developer",           "consultantLane": "Consultant" },                   // A55:C57
                   "Nearshore": { "developerLane": "Nearshore Developer", "consultantLane": "Nearshore Config Specialist" },
                   "Offshore":  { "developerLane": "Offshore Developer",  "consultantLane": "Offshore Developer" } },
  "staffing": {                                                                              // staffing model (decisions RC, MS)
    "roleNames": { "principal": "Principal Consultant", "technicalDirector": "Technical Director",
                   "projectManager": "Project Manager", "businessAnalyst": "Business Analyst Consultant",
                   "solutionArchitect": "Solution Architect", "offshoreQa": "Offshore QA Engineer",
                   "dataArchitect": "Data Architect", "changeManagement": "Change Management Consultant" },
    "pricedAs": { "Business Analyst Consultant": "Consultant" }
  },                                                    // `solutionArchitectScopeLabels` was removed with decision D12 on 2026-11-18 (PLAN §53.9 answer 9); a rule set that carries it is refused
  "platforms": {                                                                             // normalisation (document 11 §3)
    "canonical": [ "Agentforce", "Change Management", "Data Cloud", "Data Migration", "Experience Cloud",
                   "Financial Services Cloud", "Marketing Cloud", "Marketing Cloud Next", "MuleSoft",
                   "Salesforce Personalization" ],
    "aliases": { "agf": "Agentforce", "chm": "Change Management", "dc": "Data Cloud", "dmg": "Data Migration",
                 "exp": "Experience Cloud", "fsc": "Financial Services Cloud", "mc": "Marketing Cloud",
                 "mcn": "Marketing Cloud Next", "ms": "MuleSoft", "pers": "Salesforce Personalization",
                 "mulesoft": "MuleSoft", "mule soft": "MuleSoft", "mule": "MuleSoft", "anypoint": "MuleSoft",
                 "anypoint platform": "MuleSoft", "mulesoft anypoint": "MuleSoft",
                 "mulesoft anypoint platform": "MuleSoft", "plt-ms": "MuleSoft" }
  }
}
```

**`ratioRoles.bands`** (added 2026-11-17, PLAN §52/§53). One or more numbers, strictly ascending, each greater than 0, kept to 2 decimal places like the other hour parameters, the highest not above P5 (`rounding.max`); published as 10, 20 and 40. The shared roles (document 11 §7.2, §7.3) are rounded to the nearest of them, a tie going up; every other row keeps `rounding` (P3–P5). The parameter is not in the workbook, which is not changed: it is one of the two points at which the shared roles depart from Calc rows 77–86. Its seed source is `handoff/sources/estimating/shared_role_bands.json` (§9). On a deployed database it arrives as a new rule-set version published through the Admin Console; every other parameter keeps its value. No number is written into the engine.

**Publish validation.** The API refuses publication with `RULES_INVALID` and a list of the failures. A rule set is valid only when all of the following hold:
- every number is ≥ 0;
- every percentage is between 0 and 1, except `changeManagementPct`, which may be up to 2;
- `rounding.min ≤ rounding.max` and `step > 0`;
- the builder ladder is non-empty and its rungs are ascending with `builders ≥ 1`, and only the last rung may have `maxSprints: null`;
- `size.smallBelowHours ≤ size.mediumUpToHours`;
- `locationMap` has exactly Onshore, Nearshore and Offshore;
- every `roleNames` value, after the `pricedAs` mapping, and every `locationMap` value exists in the active (or co-published) rate card;
- `platforms.canonical` contains every `gsim.platform.platform_name`, and every alias key is lower-case with single spaces and maps to a canonical name;
- `scopeRoleLabels` values are rows of `gsim.role`.

Rules added on 2026-11-17 (PLAN §52/§53; §52.10 row 2, §52.6 rows 1–2, §53.4 P2), each with one test:
- every numeric value of the rule set is a strict, finite number: a JSON `true` or `false`, a numeric string, `NaN` and `Infinity` are refused on their own path by the shape itself, the ladder's values are whole numbers, and `validate` never raises (the API answers 422 `RULES_INVALID`, never 500);
- `ratioRoles.bands` holds one or more numbers (never text), strictly ascending, each greater than 0, to 2 decimal places, and its highest value is not above P5: a shared role is one person, and one person is capped at P5;
- P1 > 0; P2 is a whole number ≥ 1; P4 > 0; P5 ≤ P1; P16 > 0 (zero for P1, P2 or P16 raised a division error in the engine);
- every value under `phases` (the eleven week counts and the three sprint thresholds P25, P29, P31) is a whole number (a fractional week setting is refused here; the timeline no longer truncates it). A phase of 0 weeks is valid, and so is a rule set whose phases are all 0;
- P29 ≤ P31;
- the ladder's builders are consecutive starting at 1 (1, 2, 3, …), a rung's maximum is ≥ 1 and not below its minimum, and the last rung, and only the last, is open;
- the four `scopeRoleLabels` are non-empty and mutually distinct on the key of document 11 §3;
- `platformLabels.mulesoft` is non-empty and is itself a canonical platform on that key ("Mulesoft" and "MuleSoft " are; an alias such as "anypoint" is refused, because the engine compares the key of the canonical platform with the key of the label);
- canonical platforms are distinct on that key, so two that differ only in case or spacing are refused; an alias may not be the key of a different platform.

Rate-card role names stay exact; publish validation already refuses a staffed role with no rate. No rule set that passes validation can raise in the engine on any scope.

**A rule set published before the bands.** On a database that already holds a published rule set, the active set has no `ratioRoles.bands`. "Edit as draft" still creates the draft as a copy of it and lists what it lacks (`draft.failures`); the Administrator adds the bands in the console (they are edited as a JSON list beside the ratio percentages), and neither a save nor a publish goes through until the draft is valid. This is how a deployed database receives the bands (PLAN §52.3).

A warning (`RULES_WARNING`), which does not block publication, is raised when a placeholder parameter (P6, P10, P17–P21) differs from the seeded value without a change note mentioning it.

### 4.2 `estimate.rate_card_version` and `estimate.rate_card_rate` (S60)

- **Version id**: `PSA-<export date>`, for example `PSA-2026-10-16`.
- **Description**: holds the source in free text, for example `Professional Services rate card export 2026-10-16 (Rate_Card-2026-10-16.xlsx, sha256 b2958aee…)`.
- **States**: a DRAFT card has `effective_from IS NULL`; there is at most one (`rate_card_version_one_draft`). A PUBLISHED card has `effective_from` set to the publish date; at most one is active (`rate_card_version_one_active`), and an active card must be published (`rate_card_active_is_published`). When a newer card is published, the previous card gets `effective_to` set to the day before the new card's `effective_from` (`rate_card_effective_order`).
- **Triggers**:
  - On a published card only `is_active` and `effective_to` may change. The card can never be deleted.
  - `trg_rate_card_rate_published` refuses INSERT, UPDATE and DELETE of the rates of a published card, and refuses moving a rate between cards.
  - The constraint name raised is `rate_card_is_published`.
- **The loader and the console drop two source columns.** The source columns `Professional Service Rate Card Id` and the currency columns have no place in the table. The loader checks that every currency is `USD` and refuses otherwise (`RATE_CARD_CURRENCY`); no column is added for them.
- **`staffing_role` is the role name exactly as exported** (34 rows), and the bill and cost rates are copied unchanged. A role missing from the card is priced through `params.staffing.pricedAs` and never by editing the card. Decision RC: Business Analyst Consultant is priced as Consultant.

### 4.3 `estimate.calculation_run` (S61)

`triggered_by` is `USER` for a calculation from the Estimate screen or the connector. The channel is recorded separately on the audit row, as in version 1. It is `RULE_PUBLISH` or `RATE_CARD_PUBLISH` when publication recalculated the revision (§6). `run_by` is the publishing Administrator for a publish-triggered run. The new index serves "latest run of a revision".

### 4.4 `estimate.calculation_result` (S62)

| Column | Meaning (v2) | Precision |
|---|---|---|
| scope_hours | Σ `estimate_line.resolved_hours` (v1 meaning, unchanged) | numeric(12,2) |
| hours_by_role, hours_by_platform | scope hours by the role in effect (`coalesce(chosen_role, snap_role)`; `snap_role` until migration 0028), and by `snap_platform` as written | jsonb |
| build_hours | Σ lane hours, i.e. Developer and Consultant lines after normalisation | numeric(12,2) |
| derived_size | Small / Medium / Large from build_hours (P17, P18) | text CHECK |
| role_tier | max(complexity tier, size tier), 1–3 | smallint CHECK |
| builders, sprints, build_weeks, total_weeks | the builder ladder result and the timeline | smallint / integer |
| phases | `[{key,label,seq,weeks,start_week,end_week}]`; the same data is in `phase_allocation` | jsonb |
| allocated_hours | **staffed hours**, Σ of `role_allocation.hours` for the run | numeric(12,2) |
| revenue | Σ staffing_row.revenue, **before contingency** (D22) | numeric(14,2) |
| contingency_pct | `params.contingencyPct[calc_risk_level]` | numeric(5,4) |
| contingency | round(revenue × contingency_pct, 2) | numeric(14,2) |
| revenue_with_contingency | round(revenue × (1 + contingency_pct), 2); the price (D22b) | numeric(14,2) |
| cost | Σ staffing_row.cost; carries no contingency | numeric(14,2) |
| margin | (revenue_with_contingency − cost) ÷ revenue_with_contingency, rounded to 4 dp; **NULL when revenue_with_contingency = 0** | numeric(6,4) |
| margin_before_contingency | (revenue − cost) ÷ revenue; NULL when revenue = 0 | numeric(6,4) |
| calc_complexity, calc_risk_level, calc_new_logo, calc_delivery_location | the deal settings the run used | text / boolean |

`calculation_result_full_or_hours_only` allows only two shapes:
- every v2 column NULL, which is a version 1 run; or
- every v2 column NOT NULL, with `margin` and `margin_before_contingency` nullable, the settings inside their vocabularies, and every amount ≥ 0.

A half-written full estimate cannot be stored.

### 4.5 `estimate.staffing_row` (S63)

| Column | Rule |
|---|---|
| run_id | FK → calculation_run ON DELETE CASCADE |
| row_key | Stable engine key (document 11 §8): `lane:<platform>\|developer\|ft`, `lane:<platform>\|developer\|pt`, `…\|consultant\|ft/pt`, `pm`, `ba`, `sa\|<platform>`, `qa`, `damule`, `cm`, `daa`, `pc`, `td` |
| seq | Display order, unique per run (document 11 §8) |
| role_key | CHECK IN (`principal, technicalDirector, projectManager, businessAnalyst, solutionArchitect, build, offshoreQa, dataArchitectMulesoft, dataArchitectAssessment, changeManagement`) |
| staffing_role | The staffed role as printed |
| priced_as | The rate-card role the rates came from; equals staffing_role unless `pricedAs` maps it |
| platform_scope | `All`, a canonical platform, `<platform> (additional)` for a part-time lane alongside full-time builders, or `Migration Assessment` |
| row_type | `Build, full-time` · `Build, part-time` · `Share of build hours` · `Scoped hours` · `Scoped hours, spread evenly` (the Change Management row, Calc O87) · `Fixed weekly` · `Scoped hours from Discovery week 1 (<source platforms>)` |
| headcount | ≥ 1 |
| hours | > 0 (rows with 0 hours are not stored, as in the workbook) |
| bill_rate, revenue, cost_rate, cost | Rates from the run's rate card through `priced_as`; 0 when missing, in which case the `MISSING_RATE` or `MISSING_COST_RATE` check is raised |
| driver_line_ids | uuid[] of the lines this row is traced to (D15), in line order; never empty (document 11 §7.5: build lines → routed lines → all lines) |

PK `(run_id, row_key)`, UNIQUE `(run_id, seq)`; immutable (`trg_run_output_immutable`).

### 4.6 `estimate.role_allocation` (S64)

The 0001 columns stay: `run_id, staffing_role, platform_scope, week_no, hours`. The changes are:
- `row_key text NOT NULL` is added;
- the PK becomes `(run_id, row_key, week_no)`;
- `(run_id, row_key)` references `staffing_row` ON DELETE CASCADE;
- `CHECK (hours > 0)` is added, so weeks with zero hours are not stored;
- the table becomes immutable.

`staffing_role` and `platform_scope` repeat the row's labels so the grid can be read alone. The migration aborts if the table holds any row. It is empty everywhere because version 1 never writes it, and validation section A and the v1 tests both show this.

### 4.7 `estimate.line_allocation` (S65)

One row per estimate line per run, written in the same transaction as the run. **It has no foreign key to `estimate_line`.** A CALCULATED revision stays editable, and removing a line after calculating must not delete rows from a stored run, or that run would stop adding up. The row therefore carries the line as calculated:
- the identity fields `line_id, line_no, line_kind, si_id`;
- the snapshot fields `snap_platform, snap_group, snap_template_name, snap_role`;
- `selected_complexity, quantity, library_hours, is_adjusted, resolved_hours`;
- the platform after normalisation;
- the offering resolution at the moment of calculation: `resolution_method, offering_id, category, category_label, capability_id, gap_cluster_id, service_type`;
- the engine route;
- the traced `staffed_hours, revenue, cost`.

`category` follows the Results screen's buckets exactly (`estimates._hours_by_offering`):

| Condition on `offering.estimate_line_resolution` | category | category_label |
|---|---|---|
| offering_id NOT NULL and method IN (OF_RECORD, OVERRIDE, HEADER_MATCH, OFF_HEADER_CAPABILITY, HEADER_ENABLING) | offering_id | offering_name |
| method = ENABLING | `ENABLING` | Enabling (platform set-up) |
| method = DELIVERY_SERVICE | `DELIVERY_SERVICES` | Delivery services |
| method = NOT_PRODUCTISED | `NOT_PRODUCTISED` | Offering gap (IP signal) |
| anything else, including no row and NEW_ROW (custom lines) | `NOT_RESOLVED` | Not resolved to an offering |

The guard trigger `trg_line_allocation_guard` (BEFORE INSERT) does two things:
- it proves the line exists **now**, is line `line_no` of the run's revision, and that revision is DRAFT or CALCULATED, through `estimate.assert_revision_editable` from 0022;
- otherwise it raises `line_allocation_line_of_run` or `revision_is_frozen`.

The table is immutable after insert. Shares are rounded to 6 dp, and the residual goes to one line so that the sums are exact (document 11 §10). For every run:
- Σ staffed_hours = `allocated_hours`
- Σ revenue = `revenue`
- Σ cost = `cost`
- Σ resolved_hours = `scope_hours`

### 4.8 `estimate.phase_allocation` (S66)

There are 8 rows per run. `phase_name` is the label (Pre-Kick Off, Discovery & Refinement, Sprint 0, Build, UAT, Training & Prep, Go Live, Post Go-Live) and `seq` runs 1–8. The new columns are:
- `phase_key`: `pre`, `disc`, `s0`, `build`, `uat`, `train`, `golive` or `post`;
- `start_week` and `end_week`: NULL when `weeks = 0` (Build has 0 weeks when there are no lanes).

### 4.9 Schema `analytics` (S67)

The schema holds views only (no tables, no functions), and the schema proofs check this.

- **`v_estimate_basis`** has one row per non-archived estimate that has a full-estimate run. The row comes from that estimate's highest-numbered revision with a SUCCEEDED full run, and from that revision's latest such run. Its columns are the run's totals and its `calc_*` settings. It carries **no estimate name and no client name** (BR-V2-37, TRD-INT-041).
- **`v_line_fact`** is `v_estimate_basis` × `line_allocation`: every line fact as calculated.
- **`v_staffing_fact`** is `v_estimate_basis` × `staffing_row`.

The API computes every analytics figure from these three views, together with v1's `insight.scope_item_usage_stats`, `insight.scope_item_cooccurrence`, `insight.pattern_change` and `govern.scout_cluster`. The owner pseudonymisation rule of `insight.v_training_line` applies to any exported row: the API never returns `owner_user_id`, only aggregates or a count of distinct owners.

### 4.10 Migration `0026`: the refined estimate (S68–S71) (added 2026-11-17, PLAN §52/§53)

`db/migrations/0026_refined_estimate.sql`, exactly as PLAN §52.11. It was approved by the product owner on 2026-11-17, the table included. `schema.sql` is not edited.

| Object | Definition | Why |
|---|---|---|
| `estimate.calculation_result.lanes` | `jsonb` | the build lanes of the run (document 11 §11; PLAN §52.8) |
| `estimate.calculation_result.fact_record` | `jsonb` | the facts the description is built from (document 11 §11; PLAN §52.8) |
| `estimate.estimate_revision.include_contingency` | `boolean NOT NULL DEFAULT false` | the saved tick (PLAN §52.7) |
| `estimate.staffing_adjustment` | new table, below | the estimator's adjustments to the staffing plan (PLAN §52.16) |
| `line_override_needs_reason` on `estimate.estimate_line` | **dropped** | a reason for adjusted library hours is optional (PLAN §52.5) |

**`estimate.staffing_adjustment`**: one row per adjusted cell.

| Column | Rule |
|---|---|
| revision_id | FK → `estimate.estimate_revision` **ON DELETE CASCADE**: an adjustment is removed with its revision |
| row_key | The staffing row adjusted, by the engine's stable key (§4.5; document 11 §8) |
| week_no | The week adjusted |
| hours | The adjusted hours of that cell; `CHECK (hours >= 0)`. There is no upper limit: a value above the weekly maximum is reported by a check, not refused |
| adjusted_by | Who made the adjustment |
| adjusted_at | When |

- `UNIQUE (revision_id, row_key, week_no)`: one adjustment per cell.
- **Frozen revisions.** The table is covered by the frozen-revision trigger of migration 0022, so a frozen revision's adjustments cannot change: an INSERT, UPDATE or DELETE on a revision that is not DRAFT or CALCULATED raises `revision_is_frozen` (409 `REVISION_IMMUTABLE`, §11).
- No reason column: no reason or note is asked for on a staffing adjustment.
- **Grants**: for the application role as for the neighbouring tables (§8).

**Interconnected, as the owner requires.** Nothing new stands alone:
- A run records the adjustments it applied: the adjusted cells are part of its input hash (§7) and of its fact record, so a stored run can always be traced to the adjustments that shaped it.
- `staffing_row` and `role_allocation` of a run hold the adjusted figures; the rule's figures for the same rows are in the fact record of that run. Their sums reconcile with `calculation_result` and `line_allocation` exactly, as the reconciliation of §5 step 10 already demands.
- The lanes and the fact record live on the run's own result row, so they cannot outlive it or belong to another run. They are written once with the run (`trg_run_output_immutable`).

**The validation of record follows the dropped check** (the product owner, 2026-11-18, PLAN §52.11: "An hours adjustment without a reason is accepted … it is an optional thing to do for record keeping"). `handoff/database/validation.sql` section B check 4 is reversed: it saves an estimate line with adjusted hours and no reason, prints `ACCEPTED(4)` and rolls the rows back, and prints a `FAIL` notice if the database refuses it. `db/check_validation.py` expects three rejections, `PASS(1)`..`PASS(3)`, and that one acceptance. No other check of the file changed; `schema.sql` is not edited.

**What stays as it is.** `calculation_result_full_or_hours_only` is not changed, so `lanes` and `fact_record` are outside it and are NULL on every run stored before migration 0026. The `estimate_revision` deal-setting columns keep their database defaults (no DDL); the application never relies on them (document 09 TRD-V2-CAL-009). Stored runs and their rows are never updated or deleted; they stay as history. `make db-gate` proves the migration on a fresh database, and `backend/tests/test_migration_0026.py` proves the columns, the keys, the trigger on a frozen revision and the dropped check (document 13 §14).

### 4.11 Migration `0027`: a Level or quantity nobody has chosen (S72) (added 2026-11-18, PLAN §53.9 answer 5)

`db/migrations/0027_line_to_confirm.sql`, approved by the product owner on 2026-11-18. `schema.sql` is not edited.

| Object | Definition | Why |
|---|---|---|
| `estimate.estimate_line.to_confirm` | `text[]`, nullable | the Level or quantity a worksheet row left blank and nobody has set on the line since; NULL when there is nothing to choose |
| `line_to_confirm_members` | `CHECK (to_confirm IS NULL OR (cardinality(to_confirm) > 0 AND to_confirm <@ ARRAY['level','quantity']))` | only those two members; an empty list is not a state |

No existing column, constraint, trigger, view or function changes. The frozen-revision trigger of 0022 covers the column as it covers every column of the line. Proofs: `db/tests/v2_schema_tests.sql` (the fourteenth rejection) and `backend/tests/test_migration_0027.py`.

### 4.12 Migration `0028`: the role of a library line, chosen on the estimate (S73) (added 2026-11-18, PLAN §53.9 answer 12)

`db/migrations/0028_line_chosen_role.sql`, approved by the product owner on 2026-11-18 ("The estimator cannot change the role in the library line but during the estimation upfront it can. Do not replace the library items at all cost."). `schema.sql` is not edited.

| Object | Definition | Why |
|---|---|---|
| `estimate.estimate_line.chosen_role` | `text`, nullable | the role this library line counts as on this estimate; NULL is the library's role (`snap_role`) |
| `line_chosen_role_fkey` | `FOREIGN KEY (chosen_role) REFERENCES gsim.role(role_name)` | a role of the library |
| `line_chosen_role_on_a_library_line` | `CHECK (chosen_role IS NULL OR (line_kind = 'GSIM' AND chosen_role <> snap_role))` | only on a library line, and only when it differs (a custom line's own role is `snap_role`) |
| `insight.estimate_event` `estimate_event_event_type_check` | widened with `LINE_ROLE_CHOSEN`, the way 0018 widened it | the change is an event of the journal |

The frozen-revision trigger of 0022 covers the column. The role in effect is `coalesce(chosen_role, snap_role)`. `estimate.line_allocation.snap_role` keeps the snapshot's role, the run's copy of the line; its `route` records what the role in effect did. Proofs: `db/tests/v2_schema_tests.sql` (the fifteenth and sixteenth rejections, and the vocabulary of fifteen event types) and `backend/tests/test_line_chosen_role.py`.

## 5. What `calculate` writes (one transaction)

This ordering is required. Steps 1–4 are what makes the stored hash describe what was calculated.

1. Lock the revision (`_revision_for(write=True)`, as in v1). Refuse when the revision is not DRAFT or CALCULATED (409 `REVISION_IMMUTABLE`) or has no lines (409 `NO_LINES`).
2. Set `resolved_hours` on every line (v1 statement, unchanged).
3. Read the active rule set and the active rate card. If either is missing: 409 `NO_ACTIVE_RULES` or `NO_ACTIVE_RATE_CARD`, and nothing is written. **Evaluate the gates** (document 09 §4.1) (amended 2026-11-17, PLAN §52/§53): if one fails, return the gate results and no full estimate; the engine is not called. Otherwise run the engine (document 11) on the lines and the revision's 4 deal settings, then **apply the revision's `staffing_adjustment` rows** to the engine's grid and price the adjusted grid with the run's own rates (document 09 §4.2). An adjustment whose row and week no longer exist is dropped and listed.
4. `UPDATE estimate_revision SET rule_version = <active>, rate_card_version = <active>, overall_size = <derived_size>`.
5. Compute the input hash (§7) on the revision **as updated in step 4** and the lines **as updated in step 2**.
6. INSERT `calculation_run` (`status 'SUCCEEDED'`, `rate_card_version`, `triggered_by`, `warnings` = v1 line warnings + engine checks).
7. INSERT `calculation_result`, with the v1 aggregates computed exactly as in v1 plus every v2 column, and `lanes` and `fact_record` (§4.10) (amended 2026-11-17, PLAN §52/§53).
8. INSERT 8 `phase_allocation` rows, then the `staffing_row` rows, then the `role_allocation` rows (one per row-week with hours > 0), then one `line_allocation` row per line. With adjustments, these rows hold the adjusted figures, and an adjusted row's difference is shared among its driving lines in the row's own proportions (document 09 TRD-V2-ADJ-005) (amended 2026-11-17, PLAN §52/§53).
9. DRAFT → CALCULATED, then `record_event('CALCULATED', after={run_id, input_hash, scope_hours, staffed_hours, revenue_with_contingency, total_weeks, rule_version, rate_card_version, trigger})`, then `record_audit('CALCULATE', …)`.
10. Before commit, check in the database that the sums in §4.7 hold. If one does not, raise, so that nothing is committed (500 `CALCULATION_UNRECONCILED`). A unit test proves this can never fire on the golden vectors.

## 6. What publishing writes (one transaction, the Administrator's request)

Publishing a rule-set draft or a rate-card draft does the following:

1. Lock the draft row `FOR UPDATE`. Validate it (§4.1 or §4.2).
2. Select the **open revisions**: `status IN ('DRAFT','CALCULATED')`, of non-archived estimates, that have at least one `calculation_run`. Lock them `FOR UPDATE` in `revision_id` order, to avoid deadlocks. A DRAFT revision with no run is not calculated; it picks up the new versions at its first calculation.
3. For each, run the engine with the draft's versions and record the delta against its latest run. This produces the impact list (§6 of document 09). The same code path serves the **impact preview** endpoint, which does all of this in a transaction that is rolled back.
4. Write `publish_summary` on the draft, then publish it:
   - for a rule set: `state = 'PUBLISHED'`, `published_by`, `published_at`, `rule_version` = next version, `is_active = true`; the previous active rule set becomes `is_active = false` (its state stays PUBLISHED);
   - for a rate card: set `effective_from = current_date` and `is_active = true`; the previous card gets `is_active = false, effective_to = current_date − 1`.
5. Recalculate each open revision through the same code as §5, with `triggered_by = 'RULE_PUBLISH'` or `'RATE_CARD_PUBLISH'` and `run_by` = the Administrator. A `CALCULATED` event is written per revision with `after_value.trigger` set.
6. `record_audit('PUBLISH_RULES' | 'PUBLISH_RATE_CARD', …, {version, change_note, recalculated, skipped_frozen})` and one `RECALCULATE_ON_PUBLISH` audit row per revision.

Frozen revisions (SUBMITTED, APPROVED, SUPERSEDED, REJECTED) keep the versions they were calculated on (BR-V2-22). The 0022 triggers would refuse any write to them anyway.

**Gates and adjustments at a publish** (amended 2026-11-17, PLAN §52/§53). Step 5 evaluates the gates for each open revision. One that fails a gate cannot be priced: it is counted and listed in `publish_summary`, and its earlier full estimate is withdrawn (document 09 TRD-V2-GATE-007); its stored runs stay as history. A staffing adjustment is kept where its row and week still exist, and dropped and listed where they do not. The same recalculation path runs once per environment when release 2.1.0 is deployed, one audit row per revision (document 09 TRD-V2-OPS-005).

**Backfill** (BR-V2-43) is not a job. When the seed (§9) activates `v2.0.0` on a database that already holds estimates, the first deployment runs `python -m app.jobs.recalculate_open --reason BACKFILL`. This one-off console command calls the §6 step 2–5 code path as `estimator_app`, with `triggered_by = 'RULE_PUBLISH'` and audit `RECALCULATE_ON_PUBLISH {reason:'BACKFILL'}`. It is not added to `govern.job_run`'s CHECK or to `_register.JOBS`, because it runs once per environment and as the app role (`estimator_sync` cannot write `estimate`, grant check G6).

## 7. The input hash

`snapshot.input_snapshot` keeps its v1 fields. For v2 it adds `"rate_card_version"` **only when it is not NULL**. Every v1 run therefore keeps its hash, and a v1 revision does not read as stale merely because version 2 shipped. `overall_size` stays in `SETTINGS_FIELDS`; it is now written by step 4 of §5 before hashing, so a fresh run is never stale on arrival. Changing the rules or the card changes `rule_version` or `rate_card_version` in the snapshot, so a revision calculated on older versions reads as stale. Publishing recalculates every open one (§6).

**Additions of 2026-11-17** (PLAN §52/§53). The revision's staffing adjustments (the adjusted cells of `estimate.staffing_adjustment`) enter the input hash, so setting or clearing an adjustment makes the latest run stale until the adjusted result is stored as a new run. `include_contingency` does **not** enter the hash: it changes what is shown, not what is calculated.

## 8. Grants

`db/bootstrap/roles.sql` already grants `SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA estimate` to `estimator_app` and `SELECT` to `estimator_readonly`. The new estimate tables are covered when roles.sql runs after migrate, which is the db-gate order. The immutability rules are carried by triggers, not by grants. The new schema needs a guarded block appended to roles.sql. This is a proposal (PLAN.md §49), because on a fresh cluster the roles do not exist when the v2 migration's conditional grants run:

```sql
-- the analytics read model (v2 migration, PLAN.md §49): views only, read by every role
DO $analytics$ BEGIN
  IF to_regnamespace('analytics') IS NOT NULL THEN
    GRANT USAGE ON SCHEMA analytics TO estimator_app, estimator_sync, estimator_readonly, estimator_superuser;
    GRANT SELECT ON ALL TABLES IN SCHEMA analytics TO estimator_app, estimator_sync, estimator_readonly, estimator_superuser;
  END IF;
END $analytics$;
```

Proposed `verify_grants.sql` probes:
- **G-V1**: the app role cannot INSERT into `analytics.v_estimate_basis`, which raises `insufficient_privilege` or `object_not_in_prerequisite_state`.
- **G-V2**: the sync role cannot INSERT into `estimate.staffing_row`.

## 9. Seed: `seed/load_estimating_rules.py` (new, generated from the real files)

- **Sources**: `handoff/sources/estimating/Estimating_Rule_Model.xlsx` (sha256 `9f714353d92a2b0ae723567c114963c06d5cf9252bdae4d4bcb4bb82c19424e5`) and `handoff/sources/estimating/Rate_Card-2026-10-16.xlsx` (sha256 `b2958aeee57c3fdc0af9c326471781c7a587e615f474e51fd5ad77175affce19`). Both are added to `handoff/sources/SHA256SUMS.txt`, and `seed/verify_sources.py` checks them.
- **Rule set**:
  - Read `Parameters!A5:D44` and map ID → value through the table in §4.1.
  - Read the ladder from `Parameters!A48:C50` and the location map from `Parameters!A55:C57`.
  - Read `Calc!E87` (Change Management share, workbook value `1`) and the tier-1 Technical Director value (Calc I90 evaluates to 0 at tier 1).
  - Take `staffing` from decisions RC and MS: the role names are the rate-card names for those roles.
  - Take `platforms.canonical` from `gsim.platform.platform_name`, and `platforms.aliases` from the lower-cased `platform_abbr` plus the MuleSoft spellings.
  - INSERT `v2.0.0` with `state 'PUBLISHED'`, `is_active true`, `published_by 'seed'`, `published_at now()`, and `source_file` and `source_sha256` set; set `v1-hours-only.is_active = false`.
  - It is idempotent: if `v2.0.0` exists with the same `source_sha256` it does nothing, and with a different one it aborts.
- **Rate card**:
  - INSERT `PSA-2026-10-16` as a draft, then 34 rows `(staffing_role, bill_rate, cost_rate)` from columns B, D and F; assert column C and E = `USD` and that there are 34 distinct roles.
  - Then publish it: `effective_from = DATE '2026-10-16'`, `is_active = true`.
  - Idempotent in the same way.
- **Shared-role bands** (added 2026-11-17, PLAN §52/§53): `handoff/sources/estimating/shared_role_bands.json`, a small checksummed file beside the workbook, citing the owner's decision (approved as the source of the three values, PLAN §53.9 point 3). It is listed in `handoff/sources/SHA256SUMS.txt` and read by `seed/load_estimating_rules.py` into `ratioRoles.bands`, so that no seed is hand-typed in code. **Idempotence is unchanged**: `source_sha256` stays the workbook's checksum. A fresh database is seeded with `v2.0.0` carrying the bands, and the row's change note records the bands file and its checksum; a database that already holds `v2.0.0` is left exactly as it is and receives the bands as a new version published through the Admin Console. The loader is not silent about it: after loading it compares the **active** rule set's `ratioRoles.bands` with the file and, when the active set has none or holds other values, prints a `WARNING` naming both and the remedy (publish in the Admin Console). It rewrites nothing and exits 0.
- Runs after `load_backend.py` in `make seed` and in the Terraform `db_gate`.

## 10. Proof

These runs used PostgreSQL 16 on a fresh database. The full repository pipeline `make db-gate` (migrate → roles → seed → validation → grants) ran with the reference migration added to a copy of `db/migrations/`:
- **`PHASE 0 GATE: PASSED`**. `validation.sql` passes unchanged, because the seed of §9 is not yet applied; once it is, §12 V-A1 applies.
- the reference migration re-applied on the same database: no error (idempotent).
- the reference schema proofs, rolled back: **8 of 8 checks true, 13 of 13 rejections raised**. The checks are:
  - the T08 collision now coexists;
  - the basis view carries the run's settings;
  - no names are exposed;
  - line facts reconcile;
  - analytics holds views only;
  - insight is unchanged;
  - a stored run still reconciles after one of its lines is removed;
  - deleting a run cascades.

  The rejections are:
  - published rule params immutable;
  - published rule never deleted;
  - one draft;
  - a v2 rule carries params;
  - published rates immutable;
  - no rate added to a published card;
  - effective date fixed;
  - only a published card is active;
  - run outputs immutable;
  - a result is hours-only or complete;
  - an allocation must be a line of the run's revision;
  - nothing written to a frozen revision's run;
  - closed `triggered_by` vocabulary.
- `delete_estimate` needs no change. It deletes `calculation_result` and then `calculation_run`, and `staffing_row`, `role_allocation`, `phase_allocation` and `line_allocation` follow by ON DELETE CASCADE. `remove_line` needs no change either: `line_allocation` has no FK to the line.

## 11. Error mapping (add to `errors.CONSTRAINT_RULES`)

| Constraint | HTTP | code | rule |
|---|---|---|---|
| rule_version_is_published | 409 | RULES_PUBLISHED | A published rule set is never edited; save a new draft instead. |
| rate_card_is_published | 409 | RATE_CARD_PUBLISHED | A published rate card is never edited; load a new card instead. |
| calculation_rule_version_one_draft / rate_card_version_one_draft | 409 | DRAFT_EXISTS | There is already a draft; open it or discard it. |
| run_output_is_immutable | 409 | RUN_IMMUTABLE | A calculation is never edited; calculate again. |
| line_allocation_line_of_run | 500 | CALCULATION_UNRECONCILED | (internal: the calculation wrote a line that is not in the revision) |
| revision_is_frozen | 409 | REVISION_IMMUTABLE | A frozen revision is never edited; create a new revision instead. (Closes the v1 gap where it surfaced as 500.) |

Removed on 2026-11-17 (PLAN §52/§53): the mapping of `line_override_needs_reason` no longer has a constraint behind it, because migration 0026 drops the check (§4.10). An hours adjustment without a reason is accepted.

API-level refusals new in version 2:
- `SIZE_IS_DERIVED` (422): `overall_size` sent to `PUT /revisions/{id}/settings`, raised after the owner and status checks (403 → 409 → 422).
- `NO_ACTIVE_RULES` and `NO_ACTIVE_RATE_CARD` (409).
- `NO_LINES` (409, calculate).
- `ESTIMATE_GATES_FAILED` (409, calculate and try; added with P5): a gate of document 09 §4.1 fails; the detail lists all five gates.
- `RULES_NEED_PUBLISHING` (409; added 2026-11-17): the active rule set predates the shared-role rounding (it has no `ratioRoles.bands`), so no estimate can be calculated on it until an Administrator publishes a new version. Raised in the calculation module (`calculation.require_active_versions`), never in the engine, for Calculate, Try changes, a rate-card publish and its preview, and the recalculation job; `validate` answers 200 and reports it as an engine check with that code, as it does for a missing rule set. **Widened in release 2.1.0** (PLAN §53.9 ruling 10): any published rule set that lacks a setting the rules need or carries one they no longer have is refused the same way, and the message names what it lacks or carries.
- `RULES_INVALID` and `RATE_CARD_INVALID` (422, with a `failures` list).
- `CHANGE_NOTE_REQUIRED` (422).
- `RATE_CARD_CURRENCY` (422).
- `NOTHING_TO_CLEAR` (409).

## 12. Proposals that need approval (PLAN.md §49)

| ID | File | Change | Why |
|---|---|---|---|
| V-A1 (Phase 1, with the seed) | `handoff/database/validation.sql` line 20 | `'… 8 app roles; rate card PSA-2026-10-16 (34 rates, active); rule versions v0+v1+v2.0.0, only v2.0.0 active'`, asserting `count(rate_card_rate)=34`, `count(calculation_rule_version)=3`, `(SELECT rule_version FROM … WHERE is_active)='v2.0.0'` | The seed of §9 fills the card and adds the rule set; the v1 pin says "empty" and "v0+v1" |
| V-D1 (Phase 1, with the seed) | `validation.sql` section D (append) | Checks for: analytics holds views only; `role_allocation` PK = `(run_id,row_key,week_no)`; `line_allocation`, `staffing_row` and `role_allocation` are empty at seed; `v2.0.0.params` has every key of §4.1; every `params.staffing.roleNames` value (via `pricedAs`) and every `locationMap` value has a rate in `PSA-2026-10-16` | Pins the v2 seam the way v1 pinned the v1 one |
| V-C1 (Phase 1, with the seed) | `db/check_validation.py` | No change to `EXPECTED_REJECTIONS` (4; it became 3 with one expected acceptance on 2026-11-18, §4.10) or `EXPECTED_METRICS`. Add `EXPECTED_V2_REJECTIONS = 13` for a new step `make v2-schema-tests` that runs `db/tests/v2_schema_tests.sql` | The v2 proofs run in the gate |
| R-1 (Phase 0) | `db/bootstrap/roles.sql` | Append the block in §8 | Fresh-cluster grants for `analytics` |
| R-2 (Phase 0) | `db/bootstrap/verify_grants.sql` | Add G-V1 and G-V2 | Grant proof |
| M-1 (Phase 0) | `db/migrations/<next>_full_estimate.sql` | The v2 migration, authored in the repository against its schema (cross-checked with the reference SQL) | S59–S67 |
