"""The request's connection is committed while it is held, and never after.

These tests deliberately do NOT use the `client` fixture. That fixture replaces
get_db with a savepoint-bound connection of its own, which is why the whole
contract suite passed while get_db was committing connections it had already
returned to the pool (PLAN.md §25). Here the real get_db runs against a real
pool, because the defect lives in the seam between the two.
"""
import psycopg
import pytest
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.testclient import TestClient
from starlette.concurrency import run_in_threadpool

from app import config, db as db_module


@pytest.fixture
def pool():
    p = db_module.create_pool()
    p.open(wait=True, timeout=10)
    try:
        yield p
    finally:
        p.close()


@pytest.fixture
def probe(pool):
    """A miniature of the real app: the real get_db, the real commit, and the
    middleware's exact call — recording what the commit found."""
    app = FastAPI()
    app.state.pool = pool
    seen: dict = {}

    @app.middleware("http")
    async def commit_middleware(request: Request, call_next):
        response = await call_next(request)
        seen["committed"] = await run_in_threadpool(db_module.commit_request_connection, request)
        seen["handle"] = getattr(request.state, "db", None)
        return response

    @app.post("/succeed")
    def succeed(db=Depends(db_module.get_db)):
        db.execute("CREATE TEMP TABLE IF NOT EXISTS probe_marker (n int)")
        return {"ok": True}

    @app.post("/refuse")
    def refuse(db=Depends(db_module.get_db)):
        db.execute("CREATE TEMP TABLE IF NOT EXISTS probe_marker (n int)")
        raise HTTPException(status_code=409, detail={"code": "REFUSED", "rule": "no"})

    with TestClient(app) as c:
        yield c, seen


def test_a_successful_request_is_committed_while_it_still_holds_its_connection(probe):
    client, seen = probe
    assert client.post("/succeed").status_code == 200
    # the whole point of the middleware: the commit runs, and it runs on a
    # connection the request still owns
    assert seen["committed"] is True


def test_a_refused_request_does_not_commit_a_connection_it_has_given_back(probe):
    """The regression. FastAPI builds the response for a raised HTTPException
    outside the dependency's exit stack, so by the time the middleware runs the
    pool has already rolled this connection back and taken it. Committing it
    then would land on whichever request holds it next."""
    client, seen = probe
    assert client.post("/refuse").status_code == 409
    assert seen["committed"] is False, (
        "the middleware committed a connection the request no longer owned")
    assert seen["handle"] is None, "get_db left its handle published after the connection went back"


def test_the_refused_request_rolled_back(probe, pool):
    """And the pool's rollback stands: a refusal writes nothing."""
    client, _ = probe
    client.post("/refuse")
    with pool.connection() as conn:
        # the temp table lived on the refused request's connection; after the
        # rollback and reset nothing of it survives for the next borrower
        present = conn.execute(
            "SELECT to_regclass('pg_temp.probe_marker') IS NOT NULL AS present").fetchone()
        assert present["present"] is False


def test_a_request_that_touched_no_database_is_left_alone(pool):
    app = FastAPI()
    app.state.pool = pool
    seen: dict = {}

    @app.middleware("http")
    async def commit_middleware(request: Request, call_next):
        response = await call_next(request)
        seen["committed"] = await run_in_threadpool(db_module.commit_request_connection, request)
        return response

    @app.get("/static")
    def static():
        return {"ok": True}

    with TestClient(app) as c:
        assert c.get("/static").status_code == 200
    assert seen["committed"] is False
