#!/bin/sh
# The people who may log in to the database, as the deployment names them.
#
# Runs inside the estimator-db-gate job after roles.sql, as the postgres user.
# ESTIMATOR_DB_USERS is set by Terraform from the environment's database_users
# map as "address=LEVEL,address=LEVEL" (LEVEL is READ or READ_WRITE). Each
# address is already a Cloud SQL IAM user, created by Terraform; this script
# gives it the in-database level and takes every other person's away, so the
# database's membership is exactly the map (PLAN.md §19.5).
#
# READ       -> member of estimator_readonly
# READ_WRITE -> member of estimator_superuser
#
# A "person" here is any role whose name contains @ and does not end in .iam:
# the two service accounts are named estimator-api@<project>.iam and
# estimator-jobs@<project>.iam and hold estimator_app / estimator_sync, which
# this script never touches. Safe to run on every gate execution: it grants
# what is already granted and revokes what is already revoked without error.
#
# Locally: ESTIMATOR_DB_USERS="you@zennify.com=READ_WRITE" sh db/bootstrap/apply_db_users.sh
set -eu

SPEC="${ESTIMATOR_DB_USERS:-}"
# error only: a REVOKE of a membership never held is a WARNING in PostgreSQL 16, and not news here
export PGOPTIONS="${PGOPTIONS:-} -c client_min_messages=error"
PSQL="psql -v ON_ERROR_STOP=1 -qtA"

# 1. the roles named in the map
KEEP=""
OLDIFS="$IFS"; IFS=","
for entry in $SPEC; do
  IFS="$OLDIFS"
  [ -z "$entry" ] && continue
  email="${entry%%=*}"
  level="${entry#*=}"
  case "$level" in
    READ)       role=estimator_readonly;  other=estimator_superuser ;;
    READ_WRITE) role=estimator_superuser; other=estimator_readonly ;;
    *) echo "apply_db_users: '$entry' is not address=READ or address=READ_WRITE"; exit 2 ;;
  esac
  case "$email" in
    *@zennify.com) ;;
    *) echo "apply_db_users: '$email' is not a @zennify.com address"; exit 2 ;;
  esac
  # the IAM user exists only once Cloud SQL has created it; a grant to a role
  # that is not there yet would fail the gate, so it is reported and skipped
  if [ "$($PSQL -c "SELECT count(*) FROM pg_roles WHERE rolname = '$email'")" = "0" ]; then
    echo "apply_db_users: $email has no database login yet (Cloud SQL creates it from database_users); skipped"
    continue
  fi
  $PSQL -c "GRANT $role TO \"$email\"" -c "REVOKE $other FROM \"$email\"" >/dev/null
  echo "apply_db_users: $email is $level ($role)"
  KEEP="${KEEP:+$KEEP,}'$email'"
  IFS=","
done
IFS="$OLDIFS"

# 2. everyone else: revoke both levels from any person the map does not name
[ -z "$KEEP" ] && KEEP="''"
REVOKED="$($PSQL -c "
  SELECT string_agg(quote_ident(m.rolname), ', ')
    FROM pg_auth_members am
    JOIN pg_roles r ON r.oid = am.roleid AND r.rolname IN ('estimator_readonly','estimator_superuser')
    JOIN pg_roles m ON m.oid = am.member
   WHERE m.rolname LIKE '%@%' AND m.rolname NOT LIKE '%.iam' AND m.rolname NOT IN ($KEEP)")"
if [ -n "$REVOKED" ]; then
  $PSQL -c "REVOKE estimator_readonly, estimator_superuser FROM $REVOKED" >/dev/null
  echo "apply_db_users: revoked from $REVOKED (not in database_users)"
fi

# 3. the state, as the database sees it
$PSQL -c "
  SELECT m.rolname || ' -> ' || string_agg(r.rolname, ', ' ORDER BY r.rolname)
    FROM pg_auth_members am
    JOIN pg_roles r ON r.oid = am.roleid AND r.rolname IN ('estimator_readonly','estimator_superuser')
    JOIN pg_roles m ON m.oid = am.member
   WHERE m.rolname LIKE '%@%' AND m.rolname NOT LIKE '%.iam'
   GROUP BY m.rolname ORDER BY m.rolname" | sed 's/^/apply_db_users: member /'
echo "apply_db_users: done"
