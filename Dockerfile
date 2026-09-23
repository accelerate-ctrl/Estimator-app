# One container serves the API and the interface (TRD-ARC-005); built by
# Cloud Build from a tagged commit and promoted by tag (TRD-OPS-006). The same
# image runs the Cloud Run jobs (synchronisation, export) via their module
# entry points.
FROM node:22-slim AS frontend
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim AS runtime
WORKDIR /srv
ENV PYTHONUNBUFFERED=1
# psql: the db-gate job (roles.sql + validation.sql) runs in this image
RUN apt-get update && apt-get install -y --no-install-recommends postgresql-client \
    && rm -rf /var/lib/apt/lists/*
# Cloud SQL Auth Proxy: the entrypoint starts it when CLOUDSQL_INSTANCE is set,
# serving the /cloudsql/<connection name> unix socket against the private-IP
# instance (TRD-SEC-003) with automatic IAM database authentication
ARG CLOUD_SQL_PROXY_VERSION=2.16.0
ADD https://storage.googleapis.com/cloud-sql-connectors/cloud-sql-proxy/v${CLOUD_SQL_PROXY_VERSION}/cloud-sql-proxy.linux.amd64 /usr/local/bin/cloud-sql-proxy
COPY docker/entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod +x /usr/local/bin/cloud-sql-proxy /usr/local/bin/entrypoint.sh
COPY backend/pyproject.toml backend/
COPY backend/app backend/app
RUN pip install --no-cache-dir ./backend psycopg2-binary
COPY --from=frontend /build/frontend/dist frontend/dist
COPY db db
# the release this image is: read by the API's health and overview (PLAN.md §19.3)
COPY VERSION VERSION
COPY seed seed
COPY handoff/sources handoff/sources
COPY handoff/database handoff/database
COPY handoff/reference/prototype_estimator_standalone.html handoff/reference/prototype_estimator_standalone.html
COPY handoff/discovery/prototype_witness_unresolved.json handoff/discovery/prototype_witness_unresolved.json

ENV PORT=8080
EXPOSE 8080
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
# `exec` IS LOad-BEARING. entrypoint.sh ends in `exec "$@"`, so this becomes
# PID 1 — but dash forks for a `sh -c` command rather than exec'ing it, which
# left uvicorn as a CHILD of PID 1. Cloud Run sends SIGTERM to PID 1 on every
# revision rollout, scale-to-zero and instance replacement; the shell died, the
# signal never reached uvicorn, the lifespan shutdown (app.state.pool.close())
# never ran, and in-flight requests were cut when the container was torn down.
# Reproduced against dash 0.5.12, the shell this base image ships (PLAN.md §25).
CMD ["sh", "-c", "exec uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port ${PORT}"]
