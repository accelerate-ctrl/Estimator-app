"""Zennify Estimator API — one FastAPI service, one PostgreSQL database.

The interface and API are served by the same Cloud Run service (TRD-ARC-005);
the static bundle mounts here in Phase 4. Database rule violations surface as
named errors through the psycopg exception handler (TRD-API-004).
"""
from contextlib import asynccontextmanager
from pathlib import Path

import logging
import secrets

import psycopg
from starlette.concurrency import run_in_threadpool
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

FRONTEND_DIST = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"

from . import brand, channel, config, db
from .db import create_pool
from .errors import translate_db_error
from .modules import (
    admin,
    analytics,
    auth,
    audit_log,
    calculation,
    candidates,
    capabilities,
    console,
    data_quality,
    estimating_admin,
    estimates,
    exports,
    imports,
    mapping_review,
    me,
    offering_governance,
    offering_review,
    offerings,
    platforms,
    prototype_store,
    scout,
    pattern_changes,
    reference,
    scope_item_admin,
    scope_item_import,
    scope_items,
    sync,
)
from .mcp import oauth as mcp_oauth, server as mcp_server

# How long the health check will wait for a connection before calling the
# database unreachable. Deliberately shorter than the Cloud Run startup probe's
# own timeout_seconds, so this answers rather than being cut off, and far below
# the pool's wait: an unreachable database is a fact to report in a second, not
# a reason to hold a worker for thirty.
HEALTH_TIMEOUT_SECONDS = 2.0


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Read the identity mode once, here, so a container with an unrecognised
    # ESTIMATOR_AUTH_MODE fails to start instead of starting and answering 503
    # to every authenticated request while /api/startup goes on saying "ok" and
    # Cloud Run keeps it in rotation (PLAN.md §25.5).
    config.auth_mode()
    app.state.pool = create_pool()
    app.state.pool.open()
    yield
    app.state.pool.close()


def create_app() -> FastAPI:
    app = FastAPI(
        title="Zennify Estimator API",
        version=config.version(),
        lifespan=lifespan,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
    )
    # Which way did this request come in? The connector's dispatcher says so
    # with a header its in-process requests carry (app/channel.py); everything
    # else is the browser. Read here, once, into a request-scoped variable that
    # record_audit writes into every row.
    #
    # The header is believed only when it arrives with this process's own token,
    # minted here and travelling no further than the in-process ASGI dispatch.
    # Without that, any signed-in caller could stamp their own rows
    # `channel = connector` — and "this decision came through Claude" is the one
    # thing this field is for.
    app.state.channel_token = secrets.token_urlsafe(32)

    @app.middleware("http")
    async def channel_middleware(request: Request, call_next):
        claimed = request.headers.get(channel.HEADER, "browser")
        if request.headers.get(channel.TOKEN_HEADER) != request.app.state.channel_token:
            claimed = "browser"
        token = channel.set_channel(claimed)
        # the client marker is the connector's to pass and nobody else's (app/channel.py)
        client_token = channel.set_client(request.headers.get(channel.CLIENT_HEADER) if claimed == "connector" else None)
        try:
            response = await call_next(request)
            # COMMIT BEFORE THE CLIENT IS TOLD. Without this the commit happens
            # in the dependency's exit code, which FastAPI runs after the
            # response is sent: the caller learns the write succeeded before it
            # is durable, and its next read — on another pooled connection — can
            # still see the state from before it. That is not only a test
            # flake; an Administrator registering an account watched the list
            # come back without it, and nothing refetches, so it stayed missing.
            #
            # Committing here, not on status. That is not the same as
            # committing every refusal: a RAISED refusal has already given its
            # connection back to the pool by this point, and get_db withdraws
            # the handle with it, so this is a no-op for 404, 409 and 422 and
            # the pool's rollback stands. What it does cover is a refusal that
            # RETURNS rather than raises — the query console's ledger, which
            # records an attempted write as a JSONResponse (console._answer).
            # An earlier version of this comment claimed raised refusals commit
            # too; they do not, and acting on that belief is what made this
            # middleware commit other requests' transactions. See db.get_db.
            await run_in_threadpool(db.commit_request_connection, request)
            return response
        finally:
            channel.reset_client(client_token)
            channel.reset(token)

    # Liveness for the platform and the console (PLAN.md §19.3): no session, no
    # data — the database answers or it does not. Registered before the SPA
    # catch-all, which would otherwise answer it with the welcome page.
    #
    # TWO ADDRESSES, ONE CHECK. /healthz is the address the Cloud Run startup
    # probe calls, and a probe is delivered to the container directly. Anyone
    # calling over the internet is not: Google's frontend reserves the /healthz,
    # /statusz, /varz family on *.run.app and answers them itself with its own
    # 404 page, so the request never reaches this service at all. /api/healthz
    # is the same check at an address Google does not claim, and it is the one
    # to use from outside. A load balancer hides the difference — it forwards to
    # the serverless network endpoint group without that interception — so this
    # only shows up on a service published on its own run.app address.
    # A PLAIN def, DELIBERATELY, AND A SHORT TIMEOUT. Opening a pooled
    # connection is blocking I/O; run on the event loop it stops the whole
    # process, not just this request. With the database unreachable and the
    # pool's default 30-second wait this measured at /api/healthz 30006 ms and,
    # on the same instance, / and /api/startup at 29506 ms — the two endpoints
    # written immediately below to survive exactly that, and the startup probe
    # has timeout_seconds = 3. It was self-inflicted at pool exhaustion too:
    # with the loop blocked no connection could be returned, so the full wait
    # was guaranteed (PLAN.md §25). FastAPI runs a sync def in the threadpool,
    # which is where every other route in this application already runs.
    @app.get("/healthz", include_in_schema=False)
    @app.get("/api/healthz", include_in_schema=False)
    def healthz(request: Request):
        try:
            with request.app.state.pool.connection(timeout=HEALTH_TIMEOUT_SECONDS) as conn:
                conn.execute("SELECT 1").fetchone()
        except Exception as exc:  # noqa: BLE001 — the whole point is to report it
            logging.getLogger("estimator.health").warning("healthz: database not reachable: %s", exc)
            return JSONResponse(status_code=503, content={"status": "unavailable", "version": config.version(),
                                                          "env": config.env(), "database": "unreachable"})
        return {"status": "ok", "version": config.version(), "env": config.env(), "database": "ok"}

    # WHAT THE PLATFORM PROBES, AND WHY IT IS NOT /healthz. The Cloud Run
    # startup probe decides when a container may receive traffic. Pointed at a
    # check that opens the database, it makes the database a precondition for
    # the service existing at all: Development stops its instance outside the
    # hours it is used (PLAN.md §19.6), and with the probe on /healthz no
    # container could ever become ready while it was stopped — so Cloud Run had
    # no healthy instance and answered every address, the welcome page included,
    # with its own bare 503. The welcome page needs no database.
    #
    # This answers for the process and nothing else. Whether the database is
    # reachable is a real question with a real answer, and /api/healthz gives
    # it; conflating the two cost the whole site for one stopped instance.
    @app.get("/api/startup", include_in_schema=False)
    def startup():
        return {"status": "ok", "version": config.version(), "env": config.env()}

    # Sign-in is not under /api: it is a browser round trip, not an interface
    # call, and the welcome page links straight to it. Registered before the SPA
    # routes below so /auth/* is never swallowed by the catch-all.
    app.include_router(auth.router)

    # scope_item_import before scope_item_admin: /admin/scope-items/imports would
    # otherwise be read by /admin/scope-items/{si_id} as an identifier
    api_modules = (me, reference, scope_items, capabilities, offerings, data_quality,
                   estimates, calculation, imports, exports, candidates,
                   mapping_review, offering_review, offering_governance, platforms, scout, sync, audit_log, admin, pattern_changes,
                   scope_item_import, scope_item_admin, console, estimating_admin, analytics, prototype_store)
    for module in api_modules:
        app.include_router(module.router, prefix="/api")
    # the routers of the API with the prefix each is served under, for the connector's reading of which routes
    # require a role (app/mcp/server.py); kept here so it does not depend on how the framework nests routers
    app.state.api_routers = [(module.router, "/api") for module in api_modules]

    # The connector. Not under /api: the OAuth discovery documents have fixed
    # well-known paths a client will not look for anywhere else, and /mcp is a
    # transport rather than an interface call. Registered here — before the SPA
    # routes below — because the catch-all answers every remaining GET with the
    # shell, and a discovery document answered with HTML is a connector that
    # cannot be added at all.
    app.include_router(mcp_oauth.router)
    app.include_router(mcp_server.router)

    @app.get("/favicon.ico", include_in_schema=False)
    async def favicon():
        # Anything that asks the origin for an icon by the conventional name —
        # a browser tab, a connector directory — asks here. Without this route
        # the catch-all below answered it with the welcome page: HTML, status
        # 200, and no icon anywhere. Resolved through app/brand.py rather than
        # the built bundle, because the contract tests in CI run before the
        # interface is built and the icon must not depend on that order.
        if brand.MARK_PATH is not None:
            return FileResponse(brand.MARK_PATH, media_type="image/png",
                                headers={"Cache-Control": "public, max-age=86400"})
        return JSONResponse(status_code=404, content={"detail": {"code": "NOT_FOUND", "rule": "No icon."}})

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError):
        # FastAPI's own shape is a list of {loc, msg, type}; every screen reads
        # {code, rule} and showed "Request failed (422)" for it. Same status,
        # the fields named in the rule, the list kept beside it.
        fields = []
        for err in exc.errors():
            loc = [str(x) for x in err.get("loc", []) if x not in ("body", "query", "path")]
            fields.append({"field": ".".join(loc) or "body", "message": err.get("msg", "invalid")})
        rule = "; ".join(f"{f['field']}: {f['message']}" for f in fields) or "The request was not valid."
        return JSONResponse(status_code=422, content={"detail": {"code": "VALIDATION", "rule": rule, "fields": fields}})

    # A SETTING THIS APPLICATION DOES NOT RECOGNISE IS A 503, NOT A MYSTERY.
    #
    # config.auth_mode() refuses an unrecognised ESTIMATOR_AUTH_MODE, which is
    # right — the alternative was falling through to the development identity
    # stub. But it is raised from identity._asserted_email, on EVERY
    # authenticated request, and with no handler it reached the client as
    # Starlette's plain-text "Internal Server Error": not the
    # {"detail": {"code", "rule"}} shape every screen parses, so the interface
    # showed nothing at all. Worse, the two console screens built to diagnose
    # exactly this are behind require_roles, so they 500 too and
    # _auth_mode_report's careful handling never runs (PLAN.md §25.5).
    #
    # 503, because the service is not broken — it is misconfigured, and the
    # answer is to fix the setting and redeploy, not to retry.
    @app.exception_handler(config.ConfigurationError)
    async def configuration_error_handler(request: Request, exc: config.ConfigurationError):
        logging.getLogger("estimator.config").error("refusing to serve: %s", exc)
        return JSONResponse(status_code=503, content={"detail": {
            "code": "MISCONFIGURED", "rule": str(exc)}})

    @app.exception_handler(psycopg.Error)
    async def db_error_handler(request: Request, exc: psycopg.Error):
        translated = translate_db_error(exc)
        # a translated rule violation is expected traffic; anything else is a
        # fault (connection, permission, bug) and must not vanish silently -
        # without this a 500 reaches the client with nothing in the logs
        if translated.status_code >= 500:
            logging.getLogger("estimator.db").exception("unhandled database error on %s", request.url.path)
        return JSONResponse(status_code=translated.status_code, content={"detail": translated.detail})

    # The interface is served by the same service (TRD-ARC-005), but not from
    # the same address any more, and the split is the whole point.
    #
    # THE FRONT DOOR AND THE WORKSPACE ARE DIFFERENT ADDRESSES. The Identity-
    # Aware Proxy is attached per backend service, and a backend service is
    # chosen by path. So a person can only ever see a page before signing in if
    # that page has a path of its own. Root is that path: it serves the welcome
    # page, and the load balancer routes it to a backend with the proxy off
    # (infra/modules/estimator/main.tf). Everything else — the shell at /app,
    # the bundle at /assets, the whole API — stays on the protected default, so
    # forgetting to list a path here fails closed rather than open.
    #
    # This service does not authenticate; it only lays out the paths. Locally
    # there is no proxy at all and the same layout holds, which is what makes
    # the sequence testable without one.
    if FRONTEND_DIST.exists():
        app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

        WELCOME = FRONTEND_DIST / "welcome.html"

        def _welcome() -> FileResponse:
            # REVALIDATED, NEVER SERVED STALE. This address used to serve the
            # application shell, so a browser that visited before the split can
            # be holding that in its cache — and a front door showing the last
            # release is a front door that lies about which release is running.
            # no-cache still allows the ETag round trip, so the page is cheap;
            # it just may never be answered from cache without asking.
            return FileResponse(WELCOME, headers={"Cache-Control": "no-cache"})

        def _shell() -> FileResponse:
            # THE BACK ARROW AFTER SIGN-OUT. no-store keeps the shell out of the
            # back/forward cache, so pressing Back once the proxy's cookie is
            # gone re-requests it over the network and meets the proxy again
            # instead of being restored from memory with the workspace on it.
            # main.tsx carries the same guard for the browsers that keep a
            # no-store document anyway.
            return FileResponse(
                FRONTEND_DIST / "index.html",
                headers={"Cache-Control": "no-store, no-cache, must-revalidate", "Pragma": "no-cache"},
            )

        @app.get("/", include_in_schema=False)
        async def root():
            return _welcome() if WELCOME.is_file() else _shell()

        @app.get("/welcome", include_in_schema=False)
        async def welcome():
            return _welcome() if WELCOME.is_file() else _shell()

        @app.get("/app", include_in_schema=False)
        async def spa_root():
            return _shell()

        @app.get("/app/{path:path}", include_in_schema=False)
        async def spa(path: str):
            return _shell()

        @app.get("/{path:path}", include_in_schema=False)
        async def rest(path: str):
            if path.startswith("api/"):
                return JSONResponse(status_code=404, content={"detail": {"code": "NOT_FOUND", "rule": "No such API path."}})
            candidate = (FRONTEND_DIST / path).resolve()
            # only files inside the built bundle are served; anything else
            # (including dot-segment traversal) is not a file this service has,
            # and the answer is the front door rather than the workspace shell —
            # an unknown address must not imply an authenticated one
            if path and candidate.is_file() and candidate.is_relative_to(FRONTEND_DIST.resolve()):
                return FileResponse(candidate)
            return _welcome() if WELCOME.is_file() else _shell()

    return app


app = create_app()
