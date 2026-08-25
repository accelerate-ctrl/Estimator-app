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
    with request.app.state.pool.connection() as conn:
        yield conn


def current_release_id(conn) -> int:
    row = conn.execute(
        "SELECT release_id FROM capref.capability_release WHERE is_current"
    ).fetchone()
    if row is None:
        raise RuntimeError("no current capability release — has the database been seeded?")
    return row["release_id"]
