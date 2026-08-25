"""Zennify Estimator API — one FastAPI service, one PostgreSQL database.

The interface and API are served by the same Cloud Run service (TRD-ARC-005);
the static bundle mounts here in Phase 4. Database rule violations surface as
named errors through the psycopg exception handler (TRD-API-004).
"""
from contextlib import asynccontextmanager

import psycopg
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .db import create_pool
from .errors import translate_db_error
from .modules import (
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
    reference,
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
                   mapping_review, offering_review, sync, audit_log):
        app.include_router(module.router, prefix="/api")

    @app.exception_handler(psycopg.Error)
    async def db_error_handler(request: Request, exc: psycopg.Error):
        translated = translate_db_error(exc)
        return JSONResponse(status_code=translated.status_code, content={"detail": translated.detail})

    return app


app = create_app()
