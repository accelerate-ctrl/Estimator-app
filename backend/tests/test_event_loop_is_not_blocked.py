"""No route may do blocking work on the event loop.

Every route in this application is a plain `def`, which FastAPI runs in the
threadpool. The exceptions are the two upload routes, which must be `async def`
to `await file.read()` — and for a while they then did a revision lookup, an
openpyxl parse, a storage write and one database round trip per worksheet row
on the loop itself, so one person's import froze every other request on the
instance (PLAN.md §25).

This is a structural test rather than a timing one: it asks which routes are
coroutines and what those coroutines are allowed to contain. A timing test
would be flaky and would only catch the two we already know about.
"""
import inspect

from app.main import create_app

# The only coroutine routes there is a reason for, and why.
ALLOWED_ASYNC = {
    "create_import": "must await UploadFile.read(); hands off to _import_worksheet in the threadpool",
    "upload_import": "must await UploadFile.read(); hands off to _stage_spreadsheet in the threadpool",
}


def _app_routes():
    """Routes this repository wrote. FastAPI's own /api/docs and
    /api/openapi.json are coroutines too; they render a page and touch nothing,
    and they are not ours to change."""
    app = create_app()
    for route in app.routes:
        fn = getattr(route, "endpoint", None)
        if fn is None or not getattr(route, "path", "").startswith("/api"):
            continue
        if not (getattr(fn, "__module__", "") or "").startswith("app."):
            continue
        yield route, fn


def test_every_async_route_is_one_we_decided_on():
    unexpected = {
        f"{sorted(r.methods)[0]} {r.path} ({fn.__name__})"
        for r, fn in _app_routes()
        if inspect.iscoroutinefunction(fn) and fn.__name__ not in ALLOWED_ASYNC
    }
    assert not unexpected, (
        "these routes are async def, so their bodies run on the event loop and any "
        "blocking call in them stops the whole process. Make them plain def (FastAPI "
        f"will run them in the threadpool), or add them to ALLOWED_ASYNC with a reason: {unexpected}")


def test_the_upload_routes_do_no_database_work_on_the_loop():
    """They are allowed to be coroutines. They are not allowed to use the
    connection, which is what makes a coroutine body expensive here."""
    for route, fn in _app_routes():
        if fn.__name__ not in ALLOWED_ASYNC:
            continue
        source = inspect.getsource(fn)
        body = source.split(":", 1)[1]
        for blocking in ("db.execute", "_revision_for(", "storage.save", "read_table("):
            assert blocking not in body, (
                f"{fn.__name__} calls {blocking} directly in an async body; it belongs in the "
                "helper that run_in_threadpool calls")
        assert "run_in_threadpool" in body, f"{fn.__name__} never hands off to the threadpool"


def test_the_health_check_is_not_a_coroutine():
    """It opens a pooled connection, which is blocking. On the loop, with the
    database unreachable, it held the whole process for thirty seconds and took
    the welcome page and the startup probe down with it."""
    app = create_app()
    health = [r for r in app.routes if getattr(r, "path", "") in ("/healthz", "/api/healthz")]
    assert health, "the health routes are not registered"
    for route in health:
        assert not inspect.iscoroutinefunction(route.endpoint), "healthz is back on the event loop"
