"""Zennify Estimator API — one FastAPI service, one PostgreSQL database.

The interface and API are served by the same Cloud Run service (TRD-ARC-005);
the static bundle mounts here in Phase 4. Database rule violations surface as
named errors through the psycopg exception handler (TRD-API-004).
"""
from contextlib import asynccontextmanager
from pathlib import Path

import logging
import psycopg
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

FRONTEND_DIST = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"

from .db import create_pool
from .errors import translate_db_error
from .modules import (
    admin,
    audit_log,
    calculation,
    candidates,
    capabilities,
    data_quality,
    estimates,
    exports,
    imports,
    mapping_review,
    me,
    offering_review,
    offerings,
    pattern_changes,
    reference,
    scope_item_admin,
    scope_items,
    sync,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.pool = create_pool()
    app.state.pool.open()
    yield
    app.state.pool.close()


def create_app() -> FastAPI:
    app = FastAPI(
        title="Zennify Estimator API",
        version="1.0",
        lifespan=lifespan,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
    )
    for module in (me, reference, scope_items, capabilities, offerings, data_quality,
                   estimates, calculation, imports, exports, candidates,
                   mapping_review, offering_review, sync, audit_log, admin, pattern_changes,
                   scope_item_admin):
        app.include_router(module.router, prefix="/api")

    @app.exception_handler(psycopg.Error)
    async def db_error_handler(request: Request, exc: psycopg.Error):
        translated = translate_db_error(exc)
        # a translated rule violation is expected traffic; anything else is a
        # fault (connection, permission, bug) and must not vanish silently -
        # without this a 500 reaches the client with nothing in the logs
        if translated.status_code >= 500:
            logging.getLogger("estimator.db").exception("unhandled database error on %s", request.url.path)
        return JSONResponse(status_code=translated.status_code, content={"detail": translated.detail})

    # the interface is served by the same service (TRD-ARC-005); the SPA
    # fallback never shadows /api, which is matched first
    if FRONTEND_DIST.exists():
        app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        async def spa(path: str):
            if path.startswith("api/"):
                return JSONResponse(status_code=404, content={"detail": {"code": "NOT_FOUND", "rule": "No such API path."}})
            candidate = (FRONTEND_DIST / path).resolve()
            # only files inside the built bundle are served; anything else
            # (including dot-segment traversal) falls back to the SPA shell
            if path and candidate.is_file() and candidate.is_relative_to(FRONTEND_DIST.resolve()):
                return FileResponse(candidate)
            return FileResponse(FRONTEND_DIST / "index.html")

    return app


app = create_app()
