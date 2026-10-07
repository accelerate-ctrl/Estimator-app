# The offering layer's gates

Five scripts prove the offering layer (schema `offering`, migrations 0015 +
0016, reference `MAP-2026-10-06-v5.5`) against the seeded database. They are
run before anything loads on Development and their figures go into
`BUILD_LOG.md`; the rules behind the places they differ from the package are
in `docs/qa/DEVIATIONS.md`.

```
make db-gate                      # fresh database, migrations, roles, seed, validation.sql
make offering-gates               # contract_gate, relationship_gate, isolation_gate, traceability_audit
PGPASSWORD=pg .venv/bin/python qa/offering_map/holdout.py      # 5–10 min, on its own
```

| Script | Proves | Reads | Writes |
|---|---|---|---|
| `contract_gate.py` | the package's own tests against the committed source set (82 collected with `pgserver` and `ESTIMATOR_REPO`, which the gate sets) | the package under `handoff/sources/offering_map/` | nothing in the repository's database (embedded PostgreSQL) |
| `relationship_gate.py` | 32 probes against R1–R4, the four shapes, the stack, the guard, the routing agreement, a retired cluster, the rule guard and the companion target are rejected; `v_integrity_violations` empty before and after | the seeded database | nothing (every probe is rolled back) |
| `isolation_gate.py` | 0001–0014 + the real seed, then 0015 + 0016 + the loader: 0 changed / 0 added / 0 removed outside schema `offering`, no exception list; then 0017/0018 for the record | a database of its own (`estimator_isolation_gate`) | that database only; dropped afterwards |
| `holdout.py` | the linker's blind hold-out gates (AC-20..22) over the 387 reference decisions and 70 targets | the seeded database | nothing |
| `traceability_audit.py` | the traceability audit (PLAN.md §35): ten hard gates on both rails, as found and with every seeded bridge and decision approved (simulated, rolled back); writes `docs/qa/2026-10-06_v55/traceability_audit.md` with the verdict table, the gap register and the catalogue coverage | the seeded database | the report file only |

## Acceptance-criterion crosswalk

Where a package test cannot run here, or a package acceptance criterion is
about this repository rather than the package, this is the gate that proves it.

| Package AC / test | Repository gate | Note |
|---|---|---|
| AC-01..06 (reference counts, shapes) | `backend/tests/test_offering_link_seed.py` | against the seeded database, not the CSVs |
| AC-07..10 (routing) | `backend/tests/test_offering_routing.py` | plus the SQL/Python parity oracle |
| AC-11..15, 27, 38..42 (the linker) | `backend/tests/test_offering_autolink.py` | the 35 new-item cases from the committed set |
| AC-16..19 (the resolver) | `backend/tests/test_offering_resolver.py` | |
| AC-20..22 (hold-out) | `holdout.py` | the package's own `test_05` is the slow test `contract_gate.py --slow` runs |
| AC-23/24 (refusals) | `relationship_gate.py`, `backend/tests/test_offering_link_rules.py` | DEVIATIONS D-29.4 for the refusal order |
| AC-53 (`test_13`, real PostgreSQL) | `contract_gate.py` runs it (needs `pgserver`) | |
| AC-54 (`test_14`, isolation) | `isolation_gate.py` | the package's own tool cannot apply 0017 on `pgserver`; DEVIATIONS D-29.3 |
| the trace for SI-DC-027 | `test_offering_link_seed.py`, e2e AC-044 | offering → data product → capability → catalogue offering |
| traceability both ways, the gap register | `traceability_audit.py`, `test_offering_traceability.py`, e2e AC-044 | the offering mapping of record beside the catalogue per item (`offering.v_rail_agreement`, 0019 verdicts ALIGNED / CATALOGUE_TO_ALIGN / CATALOGUE_UNMAPPED / GAP / NOT_APPLICABLE / NO_DECISION), the gap register (every gap an IP signal), the catalogue coverage; `isolation_gate.py` step 6 proves 0019 and 0020 change nothing outside schema `offering` |
| the catalogue aligned to the offerings, evaluated per Scope Item | `alignment_report.py` (A1–A4, writes `docs/qa/2026-10-07_alignment/catalogue_alignment.md`), `test_catalogue_alignment.py` | `offering.v_scope_item_alignment`: which offerings each item offers, which sub-capabilities it addresses, the offering reach (matrix / inclusion / none) and the accuracy (sub-capabilities vs the twin's matrix); the alignment writes approved inclusions and never changes the accuracy |

## Environment

`pgserver` and `psycopg2-binary` are installed in `.venv` for the package's
`test_13`/`test_14` and its `tools/pg_verify.py`. The embedded server has no
`pg_trgm`/`unaccent`; `contract_gate.py` detects that and deselects `test_14`
with a printed note.
