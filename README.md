# Zennify Estimator

A governed catalogue-and-estimate application on one PostgreSQL 16 database.
The database is the bedrock: it holds the Global Scope Item Master (387
reusable Scope Items with 13 source fields), a versioned projection of the
Capability Catalogue (L1–L4), the Productised Offerings, the reviewed linkage
between them, and every estimate with full snapshots. Version 1 resolves
hours only; the timeline, staffing and financial engine is a designed, empty
seam for version 2.

**Read `CLAUDE.md` first** — the non-negotiable rules and the order of
authority. The full design is in `handoff/` (schema of record, acceptance
tests, seven design documents, real source workbooks with checksums).

| Where | What |
|---|---|
| `PLAN.md` | The approved build plan (phases, gates, decisions) |
| `BUILD_LOG.md` | Every phase gate's recorded output |
| `RUNBOOK.md` | Local start, deployment, synchronisation, restore test, dataset snapshot |
| `db/` | Migrations (byte-identical to the schema of record) + role bootstrap |
| `seed/` | Checksum-gated seed pipeline from the real source files |
| `backend/` | FastAPI service (Python 3.12, psycopg 3) and the jobs |
| `frontend/` | React + TypeScript + Vite interface |
| `e2e/` | Playwright acceptance suite (PRD-AC-001..011) |
| `infra/` | Terraform for Development / Staging / Production |
| `docs/openapi.json` | The generated API specification (104 paths) |
| `docs/ADMIN_CONSOLE.md` | The Admin Console: every screen, what it does and what it never does |

Quick start: see RUNBOOK.md §1. The definition of done for any change:
`make db-gate` passes end to end on a fresh database, the touched module's
tests pass, no CLAUDE.md rule is violated, and the change is recorded in
BUILD_LOG.md.
