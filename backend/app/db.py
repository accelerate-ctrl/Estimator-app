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


# How long a request will wait for a pooled connection, and how many may wait.
# psycopg_pool's defaults are 30 seconds and an UNBOUNDED queue, and neither is
# what a web request wants: exhaustion arrived as a thirty-second hang and then
# a 500 reading "The change was rejected by the database" — on a read, blaming
# the database for the pool running dry, because PoolTimeout subclasses
# psycopg.OperationalError and the generic handler swallowed it (PLAN.md §25).
# A caller is better told quickly that the service is busy.
POOL_WAIT_SECONDS = 3.0
# Below the effective thread budget so it can actually fire. Every route and
# get_db itself run in AnyIO's threadpool, whose default limiter is 40 tokens,
# so at most 40 requests exist at once and at most ~30 can ever be queued at the
# pool — a max_waiting of 40 was unreachable, i.e. dead config dressed as a
# guard rail (PLAN.md §25.5). Twenty means a burst is refused quickly with a
# 503 rather than all of it waiting out the timeout.
POOL_MAX_WAITING = 20


def create_pool() -> ConnectionPool:
    return ConnectionPool(
        config.conninfo(),
        min_size=1,
        max_size=10,
        timeout=POOL_WAIT_SECONDS,
        max_waiting=POOL_MAX_WAITING,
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
    pool, which rolls back if the endpoint raised.

    THE HANDLE IS WITHDRAWN BEFORE THE CONNECTION IS. Everything below the
    `finally` exists because publishing it was not enough: FastAPI builds the
    response for a RAISED exception outside this dependency's exit stack
    (fastapi/routing.py request_response — `wrap_app_handling_exceptions` wraps
    the inner app from outside, and the inner app is what enters the stack). So
    on a 404, 409 or 422 the ordering is: endpoint raises, this generator is
    closed, the pool rolls back and takes the connection BACK, and only then is
    the refusal turned into a response and handed up through the middleware.
    A commit fired at that point lands on a connection this request no longer
    owns — and under load another request already holds it, so the stray commit
    makes ITS half-written transaction durable. Measured at the production pool
    size: 39 of 240 transactions that must all have aborted were committed
    anyway; 0 of 240 with the middleware commit disabled (PLAN.md §25).

    Clearing the handle here closes that window, because a generator's finally
    runs while the `with` is still open — before the connection goes back."""
    with request.app.state.pool.connection() as conn:
        request.state.db = conn
        try:
            yield conn
        finally:
            # the request stops owning this connection the moment its work ends,
            # whether it ended in a response or in a raise
            request.state.db = None


def commit_request_connection(request) -> bool:
    """Commit this request's connection now, if it still has one.

    Called by the HTTP middleware while the response is still in hand, which is
    the whole point: the caller must not be told a write succeeded before it is
    durable. Returns whether there was anything to commit, so the middleware
    stays free of the knowledge of how get_db publishes it.

    Three callers land on the None branch and are left alone: a request that
    touched no database, the contract tests (which override get_db with their
    own transaction-bound connection and publish nothing), and — the one that
    matters — any request whose endpoint raised, because get_db has withdrawn
    the handle by then. See get_db for why that last one is not an optimisation
    but the whole safety property."""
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
