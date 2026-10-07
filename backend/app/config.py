"""Environment configuration.

ESTIMATOR_ENV: local | development | staging | production. Defaults to
"production" so an unset environment FAILS CLOSED: the development identity
stub is available only when ESTIMATOR_ENV is explicitly "local".

ESTIMATOR_AUTH_MODE: how identity arrives.

  "oauth"  this application signs people in itself, with Google (the deployed
           mode from v1.8.0). It owns the session, which is the whole point:
           only a session this application issued can be ended by this
           application, so signing out can land where we say and signing in can
           ask which address to use. See app/modules/auth.py.
  "iap"    the Identity-Aware Proxy's signed x-goog-iap-jwt-assertion, verified
           against Google's keys (TRD-SEC-001, superseded by PLAN.md §12 with
           the product owner's approval). Kept so a deployment can be put back
           on the proxy without a code change.
  "stub"   the same identity headers unverified, plus X-Dev-User, for local
           development (document 01 §13.4 — a header, not a mock sign-in
           screen). Only reachable when ESTIMATOR_ENV is explicitly "local".

ESTIMATOR_IAP_AUDIENCE: the IAP JWT audience string
(/projects/NUMBER/apps/PROJECT_ID or the backend-service form); required in
"iap" mode.

OAuth mode reads four more, and refuses to start a sign-in without them rather
than producing a request Google will reject:

  ESTIMATOR_OAUTH_CLIENT_ID       the web client's id
  ESTIMATOR_OAUTH_CLIENT_SECRET   its secret, from Secret Manager, never a file
  ESTIMATOR_SESSION_SECRET        the key this application's session cookie is
                                  signed with; rotating it signs everyone out
  ESTIMATOR_PUBLIC_URL            the origin Google redirects back to, e.g.
                                  https://estimator-dev.example.com. Taken from
                                  configuration and never from the Host header,
                                  which a client controls and could point the
                                  authorization round trip somewhere else.

ESTIMATOR_OWNER_EMAIL: the one account no Administrator can demote — the
workspace's owner. It is configuration, not data, on purpose: an Administrator
can reach every row of auth.* through the application, so an owner flag stored
there would be exactly as removable as the powers it is meant to protect. This
value can only be changed by someone who can change the deployment. Unset means
no owner, and the access screen behaves as it did before.

ESTIMATOR_DB_ROLE: database role assumed by every pooled connection (default
estimator_app, the restricted application role from db/bootstrap/roles.sql —
TRD-SEC-004). Set empty only when the connection user itself is the
restricted role.
"""
import json
import os
import re


def env() -> str:
    return os.environ.get("ESTIMATOR_ENV", "production")


AUTH_MODES = ("oauth", "iap", "stub")


class ConfigurationError(RuntimeError):
    """A setting is present but not a value this application recognises."""


def auth_mode() -> str:
    """How identity arrives. Trimmed, lower-cased, and refused if unrecognised.

    THIS GETTER FAILS CLOSED AND THE OTHERS DO NOT, because it is the only one
    whose fall-through decides whether anyone is authenticated at all. Until
    v1.21.2 an unrecognised value — "oauth " with a trailing space, "IAP",
    an empty string from a set-but-blank variable — fell past both the oauth
    and iap branches in identity._asserted_email and landed on the development
    stub, which believes the X-Dev-User header. Reproduced in a process
    reporting env: production (PLAN.md §25). Trimming alone would not have been
    enough: "google" would still have fallen through silently, so an
    unrecognised mode is refused rather than guessed at.
    """
    raw = os.environ.get("ESTIMATOR_AUTH_MODE")
    if raw is None or not raw.strip():
        return "stub" if env() == "local" else "oauth"
    mode = raw.strip().lower()
    if mode not in AUTH_MODES:
        raise ConfigurationError(
            f"ESTIMATOR_AUTH_MODE={raw!r} is not one of {', '.join(AUTH_MODES)}. "
            "Refusing to guess: an unrecognised mode used to mean the unverified "
            "development stub.")
    return mode


def iap_audience() -> str | None:
    return os.environ.get("ESTIMATOR_IAP_AUDIENCE")


def oauth_client_id() -> str | None:
    return (os.environ.get("ESTIMATOR_OAUTH_CLIENT_ID") or "").strip() or None


def oauth_client_secret() -> str | None:
    # trimmed for the same reason the IAP client id is: a value pasted with a
    # trailing newline is accepted by every tool that stores it and then
    # rejected by Google at the token exchange, with a message that names
    # nothing useful
    return (os.environ.get("ESTIMATOR_OAUTH_CLIENT_SECRET") or "").strip() or None


def session_secret() -> str | None:
    return (os.environ.get("ESTIMATOR_SESSION_SECRET") or "").strip() or None


def public_url() -> str | None:
    """The origin Google returns to. Configuration, never the Host header.

    The redirect_uri is part of what Google checks, and a Host header is
    supplied by whoever is calling. Deriving the redirect from it would let a
    request choose where the authorization round trip lands.
    """
    return (os.environ.get("ESTIMATOR_PUBLIC_URL") or "").strip().rstrip("/") or None


def owner_email() -> str | None:
    """The workspace owner's address, lowercased. None when unset."""
    return (os.environ.get("ESTIMATOR_OWNER_EMAIL") or "").strip().lower() or None


def db_role() -> str | None:
    role = os.environ.get("ESTIMATOR_DB_ROLE", "estimator_app").strip()
    if not role:
        return None
    if not re.fullmatch(r"[a-z_][a-z0-9_]*", role):
        raise RuntimeError(f"invalid ESTIMATOR_DB_ROLE {role!r}")
    return role


def conninfo() -> str:
    """How to reach the database.

    The localhost fallback below is for a local checkout and the Makefile, which
    pass PGHOST and friends rather than a URL. It must NOT be reachable from a
    deployed environment: a container with DATABASE_URL missing or blank used to
    fall quietly to localhost, where the pool retried forever in the background
    while /api/startup went on answering `ok`, so the service looked healthy and
    every request failed. An environment that is not local says so instead."""
    url = (os.environ.get("DATABASE_URL") or "").strip()
    if url:
        return url
    if env() != "local" and not os.environ.get("PGHOST"):
        raise ConfigurationError(
            "DATABASE_URL is not set and this is not a local environment "
            f"(ESTIMATOR_ENV={env()}). Refusing to fall back to localhost, which would "
            "look healthy and serve nothing.")
    return (
        f"host={os.environ.get('PGHOST', 'localhost')} "
        f"port={os.environ.get('PGPORT', '5432')} "
        f"dbname={os.environ.get('PGDATABASE', 'estimator')} "
        f"user={os.environ.get('PGUSER', 'postgres')} "
        f"password={os.environ.get('PGPASSWORD', 'pg')}"
    )


def dataset_pepper() -> str | None:
    """The key the training export's owner pseudonym is HMAC'd with.

    Held in Secret Manager and STABLE for the life of a deployment: change it
    and two snapshots can no longer be joined on owner. Without it
    insight.v_training_line yields a NULL owner_hash by design — see migration
    0014 — and the job refuses rather than exporting a column of nulls.

    LOCALLY THERE IS A FIXED FALLBACK, and it is not a secret. A local checkout
    and CI have no Secret Manager, and a per-process random value would make two
    local snapshots unjoinable for no benefit. It applies ONLY when
    ESTIMATOR_ENV is "local"; every other environment must be given a real one,
    and a deployment with none refuses to form a dataset at all."""
    configured = (os.environ.get("ESTIMATOR_DATASET_PEPPER") or "").strip()
    if configured:
        return configured
    if env() == "local":
        return "local-development-pepper-not-a-secret"
    return None


def job_schedules() -> dict[str, str]:
    """What each background job is actually scheduled to do, per environment.

    ESTIMATOR_JOB_SCHEDULES is a JSON object of job name to cron expression, set
    by Terraform from the same `job_schedules` variable that creates the Cloud
    Scheduler entries — so an EMPTY string means exactly what it means there:
    this job has no schedule and runs on demand. Without it the console had only
    a hard-coded description of when each job "should" run, so a job whose
    schedule had been removed went on being reported overdue for ever, and an
    overdue run cannot be answered (PLAN.md §25). Unset or unparseable leaves
    the console's built-in descriptions in charge, which is the old behaviour.
    """
    raw = (os.environ.get("ESTIMATOR_JOB_SCHEDULES") or "").strip()
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except ValueError:
        return {}
    return {str(k): str(v) for k, v in parsed.items()} if isinstance(parsed, dict) else {}


def sync_job() -> str | None:
    """The Cloud Run job the Reference Synchronisation screen executes, as its
    full resource name (projects/P/locations/R/jobs/estimator-catalogue-sync).
    Unset locally and in CI, where the synchronisation runs in process."""
    return (os.environ.get("ESTIMATOR_SYNC_JOB") or "").strip() or None


# ---- the console's facts (PLAN.md §19.3) ----------------------------------

_VERSION_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "VERSION")


def version() -> str:
    """The release this process is running: the repository's VERSION file,
    copied into the image (Dockerfile). "unknown" only when the file is
    absent, which the health check reports rather than hides."""
    try:
        with open(_VERSION_FILE, encoding="utf-8") as fh:
            return fh.read().strip() or "unknown"
    except OSError:
        return "unknown"


def gcp_project() -> str | None:
    """The Google Cloud project this environment runs in (Terraform sets it);
    unset locally. Only used to build console links, never for a credential."""
    return (os.environ.get("ESTIMATOR_GCP_PROJECT") or "").strip() or None


def cloudsql_instance() -> str | None:
    """The Cloud SQL connection name project:region:instance, as the Auth Proxy
    uses it (docker/entrypoint.sh). Unset locally."""
    return (os.environ.get("CLOUDSQL_INSTANCE") or "").strip() or None


def sources_bucket() -> str | None:
    return (os.environ.get("ESTIMATOR_SOURCES_BUCKET") or "").strip() or None


def insight_job() -> str | None:
    """The Cloud Run job for the nightly statistics, as its full resource name;
    unset locally, where the console runs it in process."""
    return (os.environ.get("ESTIMATOR_INSIGHT_JOB") or "").strip() or None


def scout_job() -> str | None:
    """The Cloud Run job for the custom-scope scout on demand (PLAN.md §39), as
    its full resource name; unset locally and in CI, where the console runs
    the scout in process. In the cloud the in-process path cannot work: the
    API's database user may not SET ROLE estimator_sync."""
    return (os.environ.get("ESTIMATOR_SCOUT_JOB") or "").strip() or None


def snapshot_job() -> str | None:
    return (os.environ.get("ESTIMATOR_SNAPSHOT_JOB") or "").strip() or None


def migrations_dir() -> str:
    return os.environ.get("ESTIMATOR_MIGRATIONS_DIR") or os.path.join(
        os.path.dirname(_VERSION_FILE), "db", "migrations")
