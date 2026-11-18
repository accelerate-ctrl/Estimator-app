#!/usr/bin/env bash
# The upgrade from release 2.0.0 to 2.1.0, rehearsed end to end on a scratch database (RUNBOOK.md §2b).
#
#   qa/release/rehearse.sh [database name, default estimator_upgrade]
#
# 1. checks out release 2.0.0 (commit 13948ec) beside the repository and builds a database with its own gate;
# 2. populates it through the 2.0.0 API with synthetic estimates (populate_2_0_0.py);
# 3. applies this release over it: migrations 0026 to 0028, roles, the rule loader (which rewrites nothing and warns);
# 4. walks the runbook through this release's API and checks every step (verify_2_1_0.py).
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
echo "== this release over it: migrate, roles, the rule loader"
make -C "$REPO" migrate PGDATABASE="$DB" 2>&1 | grep -E "^applied|migrations complete"
make -C "$REPO" bootstrap PGDATABASE="$DB" >/dev/null
(cd "$REPO" && PGDATABASE="$DB" python3 seed/load_estimating_rules.py)
make -C "$REPO" verify-grants PGDATABASE="$DB" 2>&1 | grep -c "PASS(G" | sed 's/^/grant checks passed: /'
make -C "$REPO" v2-schema-tests PGDATABASE="$DB" 2>&1 | grep -E "v2 schema tests"
(cd "$REPO" && PGDATABASE="$DB" "$PY" qa/release/verify_2_1_0.py "$WORK/populated.json")
git -C "$REPO" worktree remove --force "$WORK/v200"
