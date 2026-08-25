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
# psql: the Cloud Build gate step (roles.sql + validation.sql) runs in this image
RUN apt-get update && apt-get install -y --no-install-recommends postgresql-client \
    && rm -rf /var/lib/apt/lists/*
COPY backend/pyproject.toml backend/
COPY backend/app backend/app
RUN pip install --no-cache-dir ./backend psycopg2-binary
COPY --from=frontend /build/frontend/dist frontend/dist
COPY db db
COPY seed seed
COPY handoff/sources handoff/sources
COPY handoff/database handoff/database
COPY handoff/reference/prototype_estimator_standalone.html handoff/reference/prototype_estimator_standalone.html
COPY handoff/discovery/prototype_witness_unresolved.json handoff/discovery/prototype_witness_unresolved.json

ENV PORT=8080
EXPOSE 8080
CMD ["sh", "-c", "uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port ${PORT}"]
