# Estimator Version 2: Handoff to Claude Code

Read this file first. It tells Claude Code what version 2 is, which files govern it, the order in which to build it, and where to stop and ask. The detail is in documents 08–13.

## 1. What version 2 is

Version 2 is an **upgrade** of the Zennify Estimator v1.37.0 in `estimator-app`: the same application, database, screens, roles and jobs. It turns the hours that version 1 resolves into a **full estimate**: timeline, staffing plan by role and week, revenue, contingency, cost and margin. It does this with the rules of `Estimating_Rule_Model.xlsx`. The rules and the rate card are governed in the Admin Console, and live analytics run over every estimate. Where version 1's text conflicts with a version 2 decision, the decision governs (document 08 §1).

## 2. Package contents

| Path | What it is |
|---|---|
| `docs/00_V2_HANDOFF.md` | This file |
| `docs/08_V2_BRD.md` | Business requirements BR-V2-xx and the decisions they rest on |
| `docs/09_V2_ARCHITECTURE_TRD.md` | Architecture and technical requirements TRD-V2-xxx-nnn (API, admin, analytics, export, connector, frontend, operations) |
| `docs/10_V2_BACKEND_SCHEMA.md` | Every database change S59–S67, the write sequences, grants, seed, error mapping, proposals |
| `docs/11_V2_ENGINE_SPEC.md` | The engine, step by step, traced to workbook cells |
| `docs/12_V2_UIUX_BRIEF.md` | Screens, components, insight rules, test IDs |
| `docs/13_V2_ACCEPTANCE_TESTS.md` | Every test that defines "complete", the v1 test replacements, traceability |
| `reference/sql/0025_full_estimate.reference.sql`, `reference/sql/v2_schema_tests.reference.sql` | Design reference only, used to cross-check. **Not applied.** The migration and schema proofs are authored in the repository against the repository's schema (§3) |
| `tests/v2_golden_cases.json`, `tests/v2_golden_expected.json` | 23 engine vectors (21 checked against the real workbook) |
| `tests/v2_seed_expected.json` | The exact `params` and 34 rates the seed must produce |
| `sources/Estimating_Rule_Model.xlsx`, `sources/Rate_Card-2026-10-16.xlsx`, `sources/SHA256SUMS.txt` | The two sources, checksummed |
| `reference/estimator-v2-prototype.html` | Behavioural reference for screens only. **Not a source** of numbers, rules or data |

## 3. Order of authority for version 2 (extends CLAUDE.md)

1. **The repository's database**: `handoff/database/schema.sql`, `validation.sql`, `db/migrations/`, `db/bootstrap/`, and a fresh `make db-gate` database. The v2 migration is written in the repository against this, from doc 10, and applied once PLAN §49 is approved.
2. **`sources/Estimating_Rule_Model.xlsx`**: the only rule authority (D-AUTH). Then `sources/Rate_Card-2026-10-16.xlsx` for rates.
3. `tests/v2_golden_expected.json`, `tests/v2_seed_expected.json` (the workbook made executable), then `handoff/discovery/FACTS_REGISTER.json`.
4. `docs/10`, then `docs/11`, then `docs/09`, then `docs/13`.
5. `docs/08`, then `docs/12`, then v1 documents 01–07 where version 2 is silent.
6. `reference/*` and the repository's `handoff/reference/prototype_*`: behaviour only, never data or rules.

## 4. Proposed CLAUDE.md amendment (needs owner approval)

The following replaces the rule "Version 1 resolves hours only. No rate card, no timeline, no revenue, cost or margin. The seam exists; leave it empty." with:

> - Version 2 calculates the full estimate from the active rule set and rate card. The engine is `backend/app/engine/` and follows `handoff_v2/docs/11_V2_ENGINE_SPEC.md`; it must reproduce `handoff_v2/tests/v2_golden_expected.json` exactly. No rule constant is hard-coded; every number comes from `calculation_rule_version.params`.
> - Rule sets and rate cards are changed only by the Admin Console publish flow. A published version is never edited.
> - Size is derived, never set. Cost and cost rates reach only ADMIN and MARGIN_VIEWER, enforced by the server. The margin is shown without contingency, and with it when "Include contingency" is ticked, for every estimator. (Amended 2026-11-17, PLAN §52/§53: the line first kept the margin before contingency to ADMIN and MARGIN_VIEWER. CLAUDE.md as it stands is the text of record; it also carries the optional reason for an hours override, the hand-adjustable staffing plan and the shared roles of PLAN §52.3.)
> - Library roles and platforms are not relabelled. Platform text is normalised by the rule set's aliases before any rule runs.
> - The v2 seeds come only from `handoff/sources/estimating/` (checksummed) via `seed/load_estimating_rules.py`.

## 5. PLAN.md §49 (proposal text to add, then wait for approval)

> ## 49. Version 2: the full estimate (2026-10-20, proposed, v2.0.0)
> **Why.** The product owner's decisions D-AUTH, D21, B3, D22 (amended), D22b, D12, D15, D24, RC, MS, ADM, D23 and UI (handoff_v2/docs/08 §3).
> **Schema** (register S59–S67, handoff_v2/docs/10 §3): a new migration in `db/migrations/` (next free number), written against the repository schema from doc 10. It is additive; the role_allocation key changes on an empty table.
> **Proposals to files of record** (handoff_v2/docs/10 §12):
> - V-A1: validation.sql line 20, the seeded rule set and rate card.
> - V-D1: validation.sql section D, the v2 pins.
> - V-C1: check_validation.py `--v2`.
> - R-1: roles.sql, analytics grants.
> - R-2: verify_grants.sql G-V1 and G-V2.
> - M-1: the v2 migration authored in the repository.
>
> **Seed**: `seed/load_estimating_rules.py`; sources added to SHA256SUMS. **Tests**: handoff_v2/docs/13. **v1 tests replaced**: exactly the list in docs/13 §11.

## 6. Build order (each phase ends green before the next starts)

| Phase | Work | Done when |
|---|---|---|
| 0 | Approve PLAN §49 and the CLAUDE.md amendment. Copy the sources to `handoff/sources/estimating/` and extend SHA256SUMS. Author the v2 migration in `db/migrations/` and the schema proofs in `db/tests/`. Amend roles.sql and verify_grants (R-1, R-2) as approved. `validation.sql` is not changed in this phase | `make db-gate` passes unchanged and `make v2-schema-tests` gives 8/8 and 13/13 (SCH-001..004) |
| 1 | `seed/load_estimating_rules.py`, landed together with V-A1, V-D1 and V-C1 as one change | SEED-001..004; `validation.sql` with V-A1 and V-D1 true |
| 2 | `backend/app/engine/` from document 11 | ENG-001 (23 cases), ENG-002..006 |
| 3 | `calculate` v2, the payload, settings refusal, hash, errors | API-001..008, 011..014; the v1 suite with the §11 replacements |
| 4 | Try changes, Clear all, export, connector | API-009, 010, 015, 016; VIS-001..004 |
| 5 | Admin Estimating API and console screens; publish, impact, history | GOV-001..008, AC-063..067 |
| 6 | Results, Workspace, settings modal, My estimates | AC-048..055, AC-068, AC-069 |
| 7 | Analytics API and screen | ANA-001..009, AC-056..062 |
| 8 | Budgets, RUNBOOK, backfill command, VERSION 2.0.0, BUILD_LOG, openapi | NFR-001..005, backfill check (docs/13 §13), `make openapi-check` |

## 7. Stop and ask when

- A source checksum does not match, or the workbook's Parameters sheet no longer has P1–P40 at A5:D44.
- A golden vector fails and the engine follows document 11 as written. The document or the vector may be wrong; report the case, the row and the cell.
- Any change to `schema.sql`, `validation.sql`, roles, grants or the event vocabulary that is not in PLAN §49.
- A v1 test fails that is not listed in document 13 §11.
- A placeholder parameter (P6, P10, P17–P21, open item OI-1) or the Data Architect assessment rule (OI-3) seems wrong. These are the rule owner's to change, through the console, never in code.

## 8. Facts proven during design (do not re-derive)

- **Workbook parity.** 21 of 21 representable cases match the recalculated real workbook, including the "Mulesoft" spelling.
- **Spec sufficiency.** An independent Decimal implementation written from document 11 alone, with parameters built from the workbook by the document 10 §9 rule, reproduces all 23 vectors and the exact D15 sums.
- **Schema design.** The reference migration passed `make db-gate` on a fresh PostgreSQL 16 copy of the repository, was idempotent, and gave 8/8 checks and 13/13 rejections. This shows that the doc 10 design fits the repository. The build still authors its own migration in the repository.
- **MuleSoft root cause.** Text matching versus Excel's case-insensitive SUMIFS. A worksheet import writes the raw platform ("Mulesoft") on custom lines, and the exact match dropped the MuleSoft Data Architect (LT-01: −50 h, −$13,750). The fix is normalisation only; the workbook logic and the library roles are unchanged.
- **LT-01.** At release 2.1.0 (the file of record, `handoff_v2/tests/v2_golden_expected.json`, G-LT01): 390 scope h, 266 build h, 14 weeks, 1,810 staffed h, revenue $416,400, contingency 5 % $20,820, price $437,220, cost $164,110, margin 62.47 % with contingency and 60.59 % without; its 16 Solution Architect scope hours are in no calculation. (At release 2.0.0, before the refined model: 1,190 staffed h, revenue $288,050, price $302,452.50, cost $118,660, 60.77 %.)
