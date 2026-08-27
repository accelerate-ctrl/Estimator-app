#!/bin/sh
# When CLOUDSQL_INSTANCE is set (the Cloud Run service and jobs), start the
# Cloud SQL Auth Proxy before the real command. The proxy serves the unix
# socket at /cloudsql/<connection name> — the same path DATABASE_URL and
# PGHOST already point at — reaching the private-IP instance through the
# service's VPC egress (TRD-SEC-003). CLOUDSQL_AUTO_IAM=1 adds automatic IAM
# database authentication for the service-account users; the db-gate job
# leaves it unset and authenticates as the built-in postgres user instead.
# Local and CI runs leave CLOUDSQL_INSTANCE unset and connect directly.
set -e

if [ -n "${CLOUDSQL_INSTANCE:-}" ]; then
  mkdir -p /cloudsql
  /usr/local/bin/cloud-sql-proxy \
    --unix-socket /cloudsql \
    --private-ip \
    ${CLOUDSQL_AUTO_IAM:+--auto-iam-authn} \
    "${CLOUDSQL_INSTANCE}" &
  i=0
  while [ ! -S "/cloudsql/${CLOUDSQL_INSTANCE}/.s.PGSQL.5432" ]; do
    i=$((i + 1))
    if [ "$i" -gt 60 ]; then
      echo "cloud-sql-proxy: socket for ${CLOUDSQL_INSTANCE} not ready after 30s" >&2
      exit 1
    fi
    sleep 0.5
  done
fi

exec "$@"
