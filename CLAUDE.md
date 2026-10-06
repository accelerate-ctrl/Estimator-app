# CLAUDE.md — Zennify Estimator (version 1 foundation)

Read this file first. It is short on purpose; the detail is in `handoff/docs/`.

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
- An hours override without a reason is rejected. A superseded revision is never edited.
- Version 1 resolves hours only. No rate card, no timeline, no revenue, cost or margin. The seam exists; leave it empty.
- Do not modify DDL in `schema.sql` to make code easier. If a change is needed, propose it in `PLAN.md` with the reason and wait for approval.
- Do not invent Scope Items, offerings, capability rows, users or sample estimates. Seeds are generated from the real files by `discovery/load_backend.py` (adapt its paths; do not change its logic).
- Stop and ask when a source file is missing, a checksum does not match, or a validation check fails.
- A deviation from an approved plan section or from the mapping-contract package is recorded in `docs/qa/DEVIATIONS.md` under one of its categories, with the one named object or test that enforces the rule applied; a deviation that fits no category is a plan change and goes to `PLAN.md` first.

## Definition of done for any task
`database/validation.sql` passes end to end on a fresh database; the automated tests for the touched module pass; no rule above is violated; the change is recorded in `BUILD_LOG.md`.
