"""Connection pool and per-request database access.

The pool belongs to the app instance (created and closed by the lifespan), so
every app — including each test's — owns a fresh pool. Endpoints receive a
connection through the get_db dependency; the pool's context manager commits
on success and rolls back on exception, keeping transactions request-scoped
and short (document 01 §14.4). Tests override get_db with a single
transaction-bound connection they roll back themselves.
"""
from fastapi import Request
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from . import config


def _configure(conn):
    # every pooled connection works as the restricted application role, so the
    # capref/offref read-only and audit/insight append-only grants apply to the
    # app in every environment, not only in production (TRD-SEC-004)
    role = config.db_role()
    if role:
        conn.execute(f"SET ROLE {role}")
    conn.commit()


def create_pool() -> ConnectionPool:
    return ConnectionPool(
        config.conninfo(),
        min_size=1,
        max_size=10,
        open=False,
        configure=_configure,
        kwargs={"row_factory": dict_row},
    )


def get_db(request: Request):
    """The request's connection, and a handle on it for the commit.

    FastAPI runs a yield-dependency's exit code AFTER the response is sent, and
    the pool's context manager is what commits — so on this path the client can
    hold a 200 for a write whose COMMIT has not run yet. A browser's follow-up
    read goes out on the same keep-alive socket microseconds later, is served on
    a DIFFERENT pooled connection, and sees the state from before the write.
    Measured at 15% of writes on two contended cores (PLAN.md §24).

    The connection is published on request.state so the HTTP middleware can
    commit it while the response is still in hand. This still exits through the
    pool, which rolls back if the endpoint raised."""
    with request.app.state.pool.connection() as conn:
        request.state.db = conn
        yield conn


def commit_request_connection(request) -> bool:
    """Commit this request's connection now, if it has one.

    Called by the HTTP middleware while the response is still in hand, which is
    the whole point: the caller must not be told a write succeeded before it is
    durable. Returns whether there was anything to commit, so the middleware
    stays free of the knowledge of how get_db publishes it.

    A request with no database work, and the contract tests (which override
    get_db with their own transaction-bound connection and publish nothing),
    both land on the None branch and are left alone."""
    conn = getattr(request.state, "db", None)
    if conn is None:
        return False
    conn.commit()
    return True


def current_release_id(conn) -> int:
    row = conn.execute(
        "SELECT release_id FROM capref.capability_release WHERE is_current"
    ).fetchone()
    if row is None:
        raise RuntimeError("no current capability release — has the database been seeded?")
    return row["release_id"]
