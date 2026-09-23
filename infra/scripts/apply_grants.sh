#!/usr/bin/env bash
# Apply db/bootstrap/roles.sql to a deployed environment, and prove it took.
#
# WHY THIS EXISTS. Grants are not part of the schema of record and are not
# applied by a release: `release.sh` builds the image and runs `terraform apply`,
# and neither touches the database. `make bootstrap` is what runs roles.sql, and
# locally and in CI it runs as part of the gate — but the gate begins with
# db-fresh, so it can never be run against an environment holding real data.
#
# The consequence reached the product owner. v1.14.0 added
#
#   GRANT DELETE ON insight.scope_item_usage_stats, insight.scope_item_cooccurrence,
#                   insight.pattern_change TO estimator_app;
#
# because deleting a Scope Item takes its derived insight rows with it. The line
# went into roles.sql, the release shipped, and the grant never reached the
# database. Every deletion attempt since then failed with
#
#   ERROR: permission denied for table scope_item_usage_stats
#
# which psycopg raises as InsufficientPrivilege and the API returns as
# 403 "Not permitted." — indistinguishable, to the person clicking, from being
# denied by their own roles. And it failed for EVERY item, including ones with
# no statistics at all: PostgreSQL checks the privilege when the statement runs,
# not when it matches a row.
#
#   infra/scripts/apply_grants.sh <project-id> [region]
#
# roles.sql is safe to re-apply to a live database. It creates the three roles
# only if they are absent, and otherwise contains nothing but GRANT and REVOKE:
# no schema change, no data touched. Run it after any release whose diff
# includes db/bootstrap/roles.sql.
set -uo pipefail
PROJECT="${1:?usage: apply_grants.sh <project-id> [region]}"
REGION="${2:-us-central1}"
JOB=estimator-db-gate

# The file travels in the image (Dockerfile: WORKDIR /srv, COPY db db), so the
# SQL never passes through --args. That matters: roles.sql is full of $$ blocks
# and gcloud's ^~^ splitting plus the local shell would mangle them. An absolute
# path, and nothing to quote.
# Written out in full below rather than held in a variable: the QA harness
# rightly flags any shell variable inside an --args payload, because the local
# shell expands it before gcloud ever sees the string, and that is how an
# earlier diagnostic died. A constant has no business being a variable here.

echo "== applying db/bootstrap/roles.sql in $PROJECT ($REGION) =="
gcloud run jobs execute "$JOB" --region "$REGION" --project "$PROJECT" --wait \
  --args="^~^psql~-v~ON_ERROR_STOP=1~-f~/srv/db/bootstrap/roles.sql" \
  || echo "   the execution failed - the log below says why"

echo
echo "== proving the application role can now do what the delete needs =="
# Single quotes only, no ~, no $, no double quote: this string is split on ~ by
# gcloud and passed through a shell before that.
VERIFY="SELECT n.nspname || '.' || c.relname AS table_name, \
has_table_privilege('estimator_app', c.oid, 'DELETE') AS app_can_delete \
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace \
WHERE n.nspname = 'insight' \
AND c.relname IN ('scope_item_usage_stats','scope_item_cooccurrence','pattern_change') \
ORDER BY 1;"

gcloud run jobs execute "$JOB" --region "$REGION" --project "$PROJECT" --wait \
  --args="^~^psql~-v~ON_ERROR_STOP=1~-c~$VERIFY" \
  || echo "   the verification execution failed"

echo
echo "== output =="
sleep 5
# `gcloud logging read` returns newest first, which printed the verification
# table upside down - rows above their own header, and the GRANTs that produced
# them below the result they produced. tac puts it back in the order it happened.
# Scope the log read to THIS execution.
#
# These scripts used to read `--freshness=10m` filtered only by job name, so the
# "proof" printed underneath could belong to somebody else's run of the same job
# minutes earlier — or to the previous attempt of this one. Two people applying
# grants at once, or a retry, and the output says the opposite of what just
# happened. The execution name is captured from the execute call and every log
# read is filtered by it (the pattern admincheck.sh already uses).
# BOTH EXECUTIONS, because this script runs two: roles.sql, then the
# verification SELECT. Scoping to the newest alone pointed the reader at the
# verification query — so when roles.sql failed, the line above said "the log
# below says why" and then printed a log that by construction could not contain
# the reason (PLAN.md §25.5). The header further down describes the two
# interleaved, which is what this restores.
EXECUTIONS="$(gcloud run jobs executions list --job "$JOB" --region "$REGION" --project "$PROJECT" \
  --limit 2 --sort-by=~createTime --format='value(name)' 2>/dev/null || true)"
EXECUTION="$(printf '%s\n' "$EXECUTIONS" | sed -n '1p')"
if [ -n "$EXECUTION" ]; then
  LOG_FILTER=""
  for e in $EXECUTIONS; do
    [ -n "$LOG_FILTER" ] && LOG_FILTER="$LOG_FILTER OR "
    LOG_FILTER="${LOG_FILTER}labels.\"run.googleapis.com/execution_name\"=\"$e\""
  done
  LOG_FILTER="($LOG_FILTER)"
else
  LOG_FILTER="resource.type=\"cloud_run_job\" AND resource.labels.job_name=\"$JOB\""
  echo "   (could not read the execution name; falling back to the job-wide log window,"
  echo "    which may show another run of the same job)"
fi
gcloud logging read "$LOG_FILTER" \
  --project "$PROJECT" --limit 60 --freshness=10m --format='value(textPayload)' \
  | grep -vE "Accepted connection|closed the connection|Authorizing with|Listening on|proxy has started|GCSFuse|severity=INFO" \
  | tac

echo
echo "Every row above must read 't'. An 'f' means the grant did not apply, and"
echo "deleting a Scope Item will still answer 403 Not permitted."
