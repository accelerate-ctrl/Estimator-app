# CLAUDE.md — Zennify Estimator (version 2 on the version 1 foundation)

Read this file first. It is short on purpose; the detail is in `handoff/docs/` (version 1) and `handoff_v2/docs/` (version 2; its `00_V2_HANDOFF.md` §3 extends the order of authority below).

## What this repository builds
A governed catalogue-and-estimate application on one PostgreSQL 16 database. The database is the bedrock: it holds the Global Scope Item Master (GSIM), a versioned projection of the Capability Catalogue (levels L1 to L4), the Productised Offerings, the reviewed linkage between them, and every estimate with full snapshots. The application reads views and calls functions that already exist in `handoff/database/schema.sql`. It does not reinvent rules the database already enforces.

## Order of authority when documents disagree
1. `handoff/database/schema.sql` and `handoff/database/validation.sql` (the schema of record; executed and passing on the real data)
2. `handoff/discovery/FACTS_REGISTER.json` (every verified number)
3. `handoff/docs/01_ESTIMATOR_BACKEND_SCHEMA.md`
4. `handoff/docs/04_ESTIMATOR_TRD.md` and `07_ESTIMATOR_TRD_INTELLIGENCE_LAYER.md`
5. `handoff/docs/03_ESTIMATOR_PRD.md`, `06_ESTIMATOR_APP_FLOWS.md`, `02_ESTIMATOR_UIUX_BRIEF.md`
6. `handoff/reference/prototype_*` (behavioural reference only; never a data source)

## Non-negotiable rules
- The GSIM comes only from `handoff/sources/Global_Scope_Items_Master_Normalised_1.xlsx` (387 rows, 13 columns). Never from the prototype. Never hand-typed. Checksum in `sources/SHA256SUMS.txt`.
- Never fill a blank source field. 13 Estimating Factors, 188 Assumptions, 109 Scoping Guidance, 239 Scoping Questions are legitimately blank and stay NULL.
- Never add a capability, level, feature or offering column to `gsim.scope_item`. Linkage lives in `mapping.*` and is derived by views.
- Platform is the catalogue L3 level, Scope Item Group is the L4 level, Scope Item Template is the leaf. `(Platform, Group, Template)` is unique; `SI_ID` is the immutable reference key.
- Only APPROVED bridge rows feed the Capability and Offering filters. Everything seeded from the prototype is PROPOSED.
- Estimate lines store the 13-field snapshot and frozen attribution; they are never re-read from the GSIM.
- A reason for an hours override is optional: the override is accepted with or without one. A superseded revision is never edited.
- Version 2 calculates the full estimate from the active rule set and rate card. The engine is `backend/app/engine/` and follows `handoff_v2/docs/11_V2_ENGINE_SPEC.md`; it must reproduce `handoff_v2/tests/v2_golden_expected.json` exactly. No rule constant is hard-coded; every number comes from `calculation_rule_version.params`. The shared roles follow PLAN §52.3 (the weekly build load, rounded to `ratioRoles.bands`) as the approved departure from the workbook.
- Rule sets and rate cards are changed only by the Admin Console publish flow. A published version is never edited.
- Size is derived, never set. Cost and cost rates reach only ADMIN and MARGIN_VIEWER, enforced by the server. The margin is shown without contingency, and with it when "Include contingency" is ticked, for every estimator.
- The staffing plan may be adjusted by hand after the engine has produced it, and the timeline may be adjusted by hand, phase by phase (PLAN §72): the engine takes the timeline adjustment as an optional input and builds the plan on the adjusted phases. No rule is ever changed by an adjustment, and with no adjustment the engine runs exactly as the rules alone.
- Library roles and platforms are not relabelled. Platform text is normalised by the rule set's aliases before any rule runs.
- The v2 seeds come only from `handoff/sources/estimating/` (checksummed) via `seed/load_estimating_rules.py`.
- Do not modify DDL in `schema.sql` to make code easier. If a change is needed, propose it in `PLAN.md` with the reason and wait for approval.
- Do not invent Scope Items, offerings, capability rows, users or sample estimates. Seeds are generated from the real files by `discovery/load_backend.py` (adapt its paths; do not change its logic).
- Stop and ask when a source file is missing, a checksum does not match, or a validation check fails.
- A deviation from an approved plan section or from the mapping-contract package is recorded in `docs/qa/DEVIATIONS.md` under one of its categories, with the one named object or test that enforces the rule applied; a deviation that fits no category is a plan change and goes to `PLAN.md` first.

## Definition of done for any task
`database/validation.sql` passes end to end on a fresh database; the automated tests for the touched module pass; no rule above is violated; the change is recorded in `BUILD_LOG.md`.
