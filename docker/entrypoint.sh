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
  PROXY_PID=$!
  i=0
  while [ ! -S "/cloudsql/${CLOUDSQL_INSTANCE}/.s.PGSQL.5432" ]; do
    i=$((i + 1))
    if [ "$i" -gt 60 ]; then
      echo "cloud-sql-proxy: socket for ${CLOUDSQL_INSTANCE} not ready after 30s" >&2
      exit 1
    fi
    sleep 0.5
  done

  # AND THEN KEEP WATCHING IT. Only the proxy's STARTUP was ever checked, and
  # `set -e` does not cover a background job — so a proxy that died afterwards
  # (credential refresh, OOM, the instance restarting) took every database call
  # with it for the life of the container, while Cloud Run went on routing to
  # it: the startup probe is deliberately on /api/startup, which touches no
  # database, and there is no liveness probe. An instance that cannot reach its
  # database should be replaced, not kept in the rotation returning 500s.
  #
  # This runs after the `exec` below has made the application PID 1, so the
  # signal goes to the application and it shuts down the way it would for any
  # other rollout.
  # The state is read from /proc rather than with `kill -0`, and that is not
  # fussiness: after the exec below, the proxy is a child of PID 1, and PID 1 is
  # uvicorn, which does not reap children it knows nothing about. A dead proxy
  # therefore sits as a ZOMBIE — and `kill -0` on a zombie SUCCEEDS, so a
  # liveness check written that way never fires. Z is the state we are watching
  # for as much as the process being gone entirely.
  (
    while :; do
      state=$(awk '/^State:/ {print $2}' "/proc/${PROXY_PID}/status" 2>/dev/null || true)
      case "$state" in
        "" ) break ;;       # gone
        Z  ) break ;;       # dead, not yet reaped
      esac
      sleep 5
    done
    echo "cloud-sql-proxy (pid ${PROXY_PID}) is no longer running; stopping the container so it is replaced" >&2
    kill -TERM 1 2>/dev/null || true
  ) &
fi

exec "$@"
