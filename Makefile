# Zennify Estimator — build pipeline.
# The same chain runs locally, in CI and against cloud environments:
#   verify-sources -> extract-proto -> migrate -> bootstrap -> seed -> validate
# `make db-gate` runs it end to end on a FRESH database (the Phase 0 gate).

# pipefail so `psql | tee` cannot mask a psql failure
SHELL      := /bin/bash
.SHELLFLAGS := -o pipefail -ec

PGHOST     ?= localhost
PGPORT     ?= 5432
PGUSER     ?= postgres
PGPASSWORD ?= pg
PGDATABASE ?= estimator
# DATABASE_URL is blanked so an inherited value can never redirect the python
# steps away from the database this pipeline dropped, created and validates
PG_ENV      = DATABASE_URL= PGHOST=$(PGHOST) PGPORT=$(PGPORT) PGUSER=$(PGUSER) PGPASSWORD=$(PGPASSWORD)
PSQL        = $(PG_ENV) psql -q -v ON_ERROR_STOP=1 -h $(PGHOST) -p $(PGPORT) -U $(PGUSER)

.PHONY: verify-sources extract-proto db-fresh migrate bootstrap seed validate verify-grants db-gate v2-schema-tests openapi openapi-check offering-gates

verify-sources:
	python3 seed/verify_sources.py

extract-proto:
	python3 seed/extract_prototype_data.py

db-fresh:
	$(PSQL) -d postgres -c "DROP DATABASE IF EXISTS $(PGDATABASE)"
	$(PSQL) -d postgres -c "CREATE DATABASE $(PGDATABASE)"

migrate:
	$(PG_ENV) PGDATABASE=$(PGDATABASE) python3 db/migrate.py

bootstrap:
	$(PSQL) -d $(PGDATABASE) -f db/bootstrap/roles.sql

seed: verify-sources extract-proto
	$(PG_ENV) PGDATABASE=$(PGDATABASE) python3 seed/load_backend.py
	@# the GSIM -> Productised Offering mapping contract in schema offering (0015 +
	@# 0016, PLAN.md §33): every decision row arrives PROPOSED; idempotent, so the
	@# cloud gate job runs it on a database already in use
	$(PG_ENV) PGDATABASE=$(PGDATABASE) python3 seed/load_offering_map.py
	@# the owner's amendments to the catalogue's offering matrix (PLAN.md §45, migration
	@# 0024): governed rows in mapping.offering_matrix_amendment from a checksummed source,
	@# ON CONFLICT DO NOTHING, so a steward's later review is never overwritten
	$(PG_ENV) PGDATABASE=$(PGDATABASE) python3 seed/load_matrix_amendments.py
	@# the version 2 rule set and rate card (PLAN.md §49, migration 0025): v2.0.0 from the
	@# Estimating Rule Model workbook and PSA-2026-10-16 from the rate card export, both
	@# checksummed in handoff/sources/SHA256SUMS.txt; idempotent, aborts on a changed source
	@# On a database whose active rule set is not the sources' (an earlier release's) the loader publishes
	@# the rules of the sources itself (PLAN.md §53.9 answer 14). That step needs the backend, so the
	@# backend's Python is used when there is one; a fresh database never needs it.
	@if [ -x .venv/bin/python ]; then LOADER_PY=.venv/bin/python; else LOADER_PY=python3; fi; \
	  $(PG_ENV) PGDATABASE=$(PGDATABASE) $$LOADER_PY seed/load_estimating_rules.py
	@# editable revisions follow the mapping of record the loader asserted (PLAN.md §42).
	@# The step needs the backend (psycopg 3), which CI's Phase 0 gate installs only
	@# later; a fresh database holds no estimates, so there the step has nothing to do.
	@if [ -x .venv/bin/python ]; then \
	  (cd backend && $(PG_ENV) PGDATABASE=$(PGDATABASE) ../.venv/bin/python -m app.jobs.repair_line_resolutions); \
	else echo "repair_line_resolutions: no .venv here; skipped (a fresh database has no estimate lines to re-resolve)"; fi
	@diff -q build/prototype_witness_unresolved.json handoff/discovery/prototype_witness_unresolved.json \
	  && echo "witness-resolution fidelity: matches the delivered discovery output" \
	  || (echo "ABORT: witness resolution differs from the delivered discovery output" && exit 1)
	@# ground the seeded provenance in the catalogue and classify the factors
	@# (functions from migration 0008; the seed's own logic is untouched)
	$(PG_ENV) psql -v ON_ERROR_STOP=1 -h $(PGHOST) -p $(PGPORT) -U $(PGUSER) -d $(PGDATABASE) \
	  -c "SELECT gsim.sync_estimating_factor_config(); SELECT mapping.ground_provenance();"
	@# a freshly loaded database has no planner statistics, and the catalogue's
	@# sub-capability filter took 28 s without them against 0.15 s with them —
	@# so the seed leaves the statistics behind rather than the first reader
	$(PSQL) -d $(PGDATABASE) -c "ANALYZE"
	@# and it leaves the buffers flushed, for the same reason it leaves the
	@# statistics: the loader dirties tens of thousands of pages, and whoever
	@# runs next would otherwise race the checkpointer for them. On a slow disk
	@# that raced the acceptance suite — AC-009's save timed out against a
	@# five-second assertion while the checkpoint was still flushing, and only
	@# ever when the seed and the suite ran back to back. Settling here costs a
	@# second and makes the post-seed state the same every time.
	$(PSQL) -d $(PGDATABASE) -c "CHECKPOINT"

validate:
	mkdir -p build
	# a freshly seeded database has no planner statistics; one validation query
	# took 80 s without them and under a second with them
	$(PSQL) -d $(PGDATABASE) -c "ANALYZE"
	# PGOPTIONS, NOT AN EDIT TO validation.sql. Migration 0014 keys
	# insight.v_training_line's owner_hash with estimator.dataset_pepper, so a
	# session that does not set it reads NULL there — and validation.sql's last
	# check is `length(owner_hash) = 64`, which then answers NULL, prints blank,
	# and used to slip past check_validation.py entirely (PLAN.md §25.5). The
	# key is supplied to the session instead, so the file that is authority #1
	# stays exactly as delivered.
	$(PG_ENV) PGOPTIONS="-c estimator.dataset_pepper=validation-gate-key" \
	  psql -v ON_ERROR_STOP=1 -h $(PGHOST) -p $(PGPORT) -U $(PGUSER) -d $(PGDATABASE) \
	  -f handoff/database/validation.sql 2>&1 | tee build/validation_output.txt
	python3 db/check_validation.py build/validation_output.txt

perf:
	$(PG_ENV) PGDATABASE=$(PGDATABASE) .venv/bin/python db/measure_budgets.py

verify-grants:
	$(PSQL) -d $(PGDATABASE) -f db/bootstrap/verify_grants.sql

# The version 2 schema proofs (migration 0025, PLAN.md §49; handoff_v2/docs/13 §5): run on the
# gate's database inside one rolled-back transaction. SCH-001: every check row true;
# SCH-002: V2PASS(1..13), asserted by db/check_validation.py --v2 (proposal V-C1).
v2-schema-tests:
	mkdir -p build
	$(PG_ENV) psql -v ON_ERROR_STOP=1 -h $(PGHOST) -p $(PGPORT) -U $(PGUSER) -d $(PGDATABASE) \
	  -f db/tests/v2_schema_tests.sql 2>&1 | tee build/v2_schema_tests_output.txt
	python3 db/check_validation.py --v2 build/v2_schema_tests_output.txt

db-gate:
	$(MAKE) db-fresh
	$(MAKE) migrate
	$(MAKE) bootstrap
	$(MAKE) seed
	$(MAKE) validate
	$(MAKE) verify-grants
	$(MAKE) v2-schema-tests
	@echo "PHASE 0 GATE: PASSED on a fresh database"

# The API specification is generated, never edited: `make openapi` writes it,
# and CI fails when the committed file differs from the application (PLAN.md
# §19.3) — it had drifted nineteen paths behind once before.
openapi:
	ESTIMATOR_ENV=local .venv/bin/python -c "import json, sys; sys.path.insert(0, 'backend'); from app.main import create_app; print(json.dumps(create_app().openapi(), indent=2, sort_keys=True))" > docs/openapi.json
	@echo "docs/openapi.json: $$(python3 -c "import json; print(len(json.load(open('docs/openapi.json'))['paths']))") paths"

# Generated to a file first, not piped: `diff -q` stops reading at the first
# difference, and the writer then died of a broken pipe instead of showing
# what differed. The spec carries VERSION, so a version bump regenerates it.
openapi-check:
	@mkdir -p build
	@ESTIMATOR_ENV=local .venv/bin/python -c "import json, sys; sys.path.insert(0, 'backend'); from app.main import create_app; print(json.dumps(create_app().openapi(), indent=2, sort_keys=True))" > build/openapi.generated.json
	@diff build/openapi.generated.json docs/openapi.json \
	  && echo "docs/openapi.json matches the application" \
	  || (echo "ABORT: docs/openapi.json is out of date (the diff above) — run make openapi and commit it" && exit 1)

# The offering layer's gates (PLAN.md §33.8), against the seeded database:
# the package's own 82 tests (pgserver; ESTIMATOR_REPO is set by the gate),
# every relationship probe rejected with both integrity views empty, and the
# byte-level isolation of schema offering (0 changed / 0 added / 0 removed
# outside it, no exception list). The hold-out (5–10 min) is run on its own:
# `.venv/bin/python qa/offering_map/holdout.py`.
offering-gates:
	.venv/bin/python qa/offering_map/contract_gate.py
	$(PG_ENV) PGDATABASE=$(PGDATABASE) .venv/bin/python qa/offering_map/relationship_gate.py
	$(PG_ENV) .venv/bin/python qa/offering_map/isolation_gate.py
	$(PG_ENV) PGDATABASE=$(PGDATABASE) .venv/bin/python qa/offering_map/traceability_audit.py
	$(PG_ENV) PGDATABASE=$(PGDATABASE) .venv/bin/python qa/offering_map/alignment_report.py
	@# the stable link over every published Scope Item (PLAN.md §43): three rails, three
	@# estimates, one answer per item; rolled back; writes the report
	$(PG_ENV) PGDATABASE=$(PGDATABASE) ESTIMATOR_ENV=local .venv/bin/python qa/offering_map/line_sync_audit.py --report docs/qa/2026-10-07_sync/line_sync_audit.md
