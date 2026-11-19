#!/usr/bin/env bash
# The upgrade from release 2.0.0 to 2.1.1, rehearsed end to end on a scratch database (RUNBOOK.md §2b).
#
#   qa/release/rehearse.sh [database name, default estimator_upgrade]
#
# 1. checks out release 2.0.0 (commit 13948ec) beside the repository and builds a database with its own gate;
# 2. populates it through the 2.0.0 API with synthetic estimates (populate_2_0_0.py);
# 3. deploys this release over it as the gate job does: migrations 0026 to 0028, roles, the rule loader (which publishes
#    the rules of the sources itself: no step in the Admin Console, PLAN.md §53.9 answer 14), recording what 2.0.0 stored
#    after the migrations and before the loader;
# 4. checks the result through this release's API (verify_2_1_1.py), then runs the loader again: it must write nothing.
# It drops and recreates the named database and touches no other. Nothing is deployed anywhere.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
DB="${1:-estimator_upgrade}"
WORK="${REHEARSAL_WORK:-$(mktemp -d)}"
export DATABASE_URL= PGHOST="${PGHOST:-localhost}" PGPORT="${PGPORT:-5432}" PGUSER="${PGUSER:-postgres}" PGPASSWORD="${PGPASSWORD:-pg}" ESTIMATOR_ENV=local
PY="$REPO/.venv/bin/python"

echo "== release 2.0.0 (13948ec): a database built by its own gate"
[ -d "$WORK/v200" ] || git -C "$REPO" worktree add -f --detach "$WORK/v200" 13948ec >/dev/null
make -C "$WORK/v200" db-gate PGDATABASE="$DB" 2>&1 | grep -E "PHASE 0 GATE|rejections fired"
echo "== populated through the 2.0.0 API"
PGDATABASE="$DB" "$PY" "$REPO/qa/release/populate_2_0_0.py" "$WORK/v200" "$WORK/populated.json" >/dev/null
psql -q -h "$PGHOST" -p "$PGPORT" -U "$PGUSER" -d "$DB" -Atc "SELECT 'estimates ' || count(*) FROM estimate.estimate UNION ALL SELECT 'runs on ' || rule_version || ' ' || count(*) FROM estimate.calculation_run GROUP BY rule_version"
echo "== the deploy, as the gate job runs it: migrate, roles, the rule loader"
make -C "$REPO" migrate PGDATABASE="$DB" 2>&1 | grep -E "^applied|migrations complete"
make -C "$REPO" bootstrap PGDATABASE="$DB" >/dev/null
# what release 2.0.0 stored, as the migrations leave it (they add columns to the run's result row): the publish must not touch it
(cd "$REPO" && PGDATABASE="$DB" "$PY" qa/release/verify_2_1_1.py before "$WORK/populated.json" "$WORK/snapshot.json")
(cd "$REPO" && PGDATABASE="$DB" "$PY" seed/load_estimating_rules.py)
(cd "$REPO" && PGDATABASE="$DB" "$PY" qa/release/verify_2_1_1.py after "$WORK/populated.json" "$WORK/snapshot.json")
echo "== the second deploy"
(cd "$REPO" && PGDATABASE="$DB" "$PY" seed/load_estimating_rules.py) | tee "$WORK/second.txt"
grep -q "rule set: nothing to publish (the active rule set is the rules of the sources)" "$WORK/second.txt"
"$PY" - "$WORK/snapshot.json" "$DB" <<'PY'
import hashlib, json, sys, psycopg
from psycopg.rows import dict_row
snap = json.load(open(sys.argv[1]))
with psycopg.connect(dbname=sys.argv[2], row_factory=dict_row) as conn:
    rows = conn.execute("SELECT rule_version, params, state, is_active, published_at, change_note, source_sha256 FROM estimate.calculation_rule_version ORDER BY rule_version").fetchall()
same = hashlib.sha256(json.dumps(rows, default=str, sort_keys=True).encode()).hexdigest() == snap["rules_after"]
print(("PASS  " if same else "FAIL  ") + "the second loader run wrote nothing to the rule sets")
sys.exit(0 if same else 1)
PY
make -C "$REPO" verify-grants PGDATABASE="$DB" 2>&1 | grep -c "PASS(G" | sed 's/^/grant checks passed: /'
make -C "$REPO" v2-schema-tests PGDATABASE="$DB" 2>&1 | grep -E "v2 schema tests"
git -C "$REPO" worktree remove --force "$WORK/v200"
