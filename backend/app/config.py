"""Environment configuration.

ESTIMATOR_ENV: local | development | staging | production. Defaults to
"production" so an unset environment FAILS CLOSED: the development identity
stub is available only when ESTIMATOR_ENV is explicitly "local".

ESTIMATOR_AUTH_MODE: "iap" verifies the Identity-Aware Proxy's signed
x-goog-iap-jwt-assertion (TRD-SEC-001); "stub" accepts the same identity
headers unverified plus X-Dev-User for local development (document 01 §13.4 —
the stub is a header, not a mock sign-in screen).

ESTIMATOR_IAP_AUDIENCE: the IAP JWT audience string
(/projects/NUMBER/apps/PROJECT_ID or the backend-service form); required in
"iap" mode.

ESTIMATOR_DB_ROLE: database role assumed by every pooled connection (default
estimator_app, the restricted application role from db/bootstrap/roles.sql —
TRD-SEC-004). Set empty only when the connection user itself is the
restricted role.
"""
import os
import re


def env() -> str:
    return os.environ.get("ESTIMATOR_ENV", "production")


def auth_mode() -> str:
    return os.environ.get("ESTIMATOR_AUTH_MODE", "stub" if env() == "local" else "iap")


def iap_audience() -> str | None:
    return os.environ.get("ESTIMATOR_IAP_AUDIENCE")


def db_role() -> str | None:
    role = os.environ.get("ESTIMATOR_DB_ROLE", "estimator_app").strip()
    if not role:
        return None
    if not re.fullmatch(r"[a-z_][a-z0-9_]*", role):
        raise RuntimeError(f"invalid ESTIMATOR_DB_ROLE {role!r}")
    return role


def conninfo() -> str:
    url = os.environ.get("DATABASE_URL")
    if url:
        return url
    return (
        f"host={os.environ.get('PGHOST', 'localhost')} "
        f"port={os.environ.get('PGPORT', '5432')} "
        f"dbname={os.environ.get('PGDATABASE', 'estimator')} "
        f"user={os.environ.get('PGUSER', 'postgres')} "
        f"password={os.environ.get('PGPASSWORD', 'pg')}"
    )
