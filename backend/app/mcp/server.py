"""The MCP endpoint: JSON-RPC 2.0 over HTTP at /mcp.

TRANSPORT. Streamable HTTP, in the form a server without server-initiated
messages is allowed to take: a POST carrying one JSON-RPC message gets one JSON
response, a POST carrying only notifications gets 202 with no body, and GET is
refused with 405 because there is no stream to open. Nothing is kept between
requests — there is no session id to issue, so an instance restart or a request
landing on a different Cloud Run instance costs nothing.

AUTHENTICATION. A bearer token minted by app/mcp/oauth.py. Anything else gets a
401 carrying the RFC 9728 challenge, which is the pointer a client follows to
discover where to authorise; without that header a connector cannot begin.

EXECUTION. See app/mcp/tools.py: a tool call becomes an ordinary request to
this same application, carrying a session for the token's owner, so roles,
triggers and audit apply unchanged.
"""
import base64
import json
import logging
import time

import httpx
from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from .. import brand, channel, session
from . import oauth, passthrough, tokens
from . import compact
from .tools import BY_NAME, CATALOGUE, listed_names

router = APIRouter(tags=["mcp"], include_in_schema=False)
log = logging.getLogger("estimator.mcp")

SERVER_NAME = "zennify-estimator"

# The brand mark, as the interface already uses it (<link rel="icon"> in
# index.html and welcome.html), resolved by app/brand.py. Published twice in
# serverInfo.icons: as a data URI, which a client can show without fetching
# anything from this origin, and as its URL for clients that prefer one.
_MARK_DATA_URI = ("data:image/png;base64," + base64.b64encode(brand.MARK_PATH.read_bytes()).decode()) if brand.MARK_PATH else None
# Newest first. A client that asks for one of these gets it back; a client that
# asks for anything else is answered with the first, which the specification
# allows and which is friendlier than refusing an unknown revision outright.
SUPPORTED_PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")

INSTRUCTIONS = """The Zennify Estimator: a governed catalogue of 387 Scope Items, the Capability
Catalogue they map to, the Productised Offerings they belong to, and the estimates built from them.

WHEN TO USE THESE TOOLS, AND WHEN NOT TO. Use them only when the person asks for something that lives in
the Estimator: one of their estimates, the price, timeline or staffing of an estimate, the Scope Item
library and its hours, or (for an Administrator) the Estimator's own review and governance screens, or
when they name the Estimator. Do not use them for anything else, and do not call one "to check" or to
gather context:

- not for general questions about Salesforce, its products, a client or a project, even where a Scope
  Item might touch the subject: answer those from what you know, and offer the Estimator only if they
  want hours or a price;
- not for writing, summarising, planning, email, or documents, unless the person asks for figures from
  one of their estimates to go into it;
- not at the start of a conversation: do not call whoami, list_estimates or vocabulary before the person
  has asked for something these tools are needed for;
- when it is unclear whether they want the Estimator, ask them in one line, and do not call a tool to
  find out.

WHAT THESE TOOLS ARE FOR: building, changing and reading a person's own estimates, end to end. The usual
path is short. Find the scope: list_platforms, then search_scope_items with detail='summary' (get_scope_item
for one item's detail). Make the estimate: create_estimate, then edit_lines with every line in one call.
Price it: calculate_revision with detail='summary' (the first one carries complexity, risk, new_logo and
location). Read and explain it: get_revision, explain_revision, try_revision_settings. Change it:
edit_lines again, then calculate_revision. A new version of a finished estimate: create_revision.
Administration (the library's review, the rule set and rate card, people and roles, imports, analytics) is
done in the Estimator application and not through these tools; say so if asked, and do not use api_read or
api_request for it: those two are the application's own screens' way in.

Three things worth knowing before you use these tools.

1. The three rails answer different questions. Platform/Group is where an item lives, capability is
   what it delivers, offering is what it is sold as. search_scope_items takes ONE rail at a time.
2. Linkage is reviewed, not computed. Only APPROVED bridges feed the capability and offering rails;
   anything proposed is a candidate awaiting a person. list_platform_links shows you which is which.
3. Version 2 calculates the full estimate (timeline, staffing, revenue, contingency, cost and margin)
   from the published rule set and rate card. Cost and cost rates are returned only to Administrators
   and Margin Viewers; the margin is returned to every estimator, without contingency and with it,
   and include_contingency says which one the estimate was saved to show. Size is derived; do not
   set it. The four deal settings are chosen when the estimate is calculated: the first
   calculate_revision carries complexity, risk, new_logo and location. An estimate has no timeline,
   staffing plan or price until its scope is complete: calculate_revision and get_revision list the
   gates and the lines to fix. The staffing plan the rules produce can then be adjusted by hand,
   row by row and week by week, and the rules' own figures stay readable.

What is true of every answer here, so that nothing has to be guessed.

- A Scope Item's identifier, name, role, estimating factor and hours are only what search_scope_items
  and get_scope_item return. There is no item these tools do not return.
- A line's hours are its level's hours times its quantity. Any other figure is an adjustment and is
  recorded as one (adjusted_hours); say so when you make one.
- Price, weeks, staffing, contingency and margin exist only as calculate_revision and
  try_revision_settings return them. try_revision_settings varies the deal settings, not the lines:
  the effect of changing a line is known once it is changed and the revision calculated.
- get_revision, calculate_revision and try_revision_settings take detail. Pass detail='summary' in a
  conversation: the same figures in a few KB. 'full' is the application's whole record, 60 KB or more
  for a small estimate. explain_revision says why a figure is what it is.
- Every write is recorded under the person. Say what will change, and wait for their go-ahead,
  before changing an estimate.

You are acting as the person who authorised this connector. Their roles decide what succeeds, and
anything you change is recorded in the audit log under their address. Decisions that approve linkage
are theirs to make: put the evidence in front of them rather than deciding on their behalf."""


def _challenge(request: Request) -> str:
    return f'Bearer resource_metadata="{oauth.origin(request)}/.well-known/oauth-protected-resource"'


def _unauthorised(request: Request, detail: str) -> JSONResponse:
    return JSONResponse({"error": "invalid_token", "error_description": detail}, status_code=401,
                        headers={"WWW-Authenticate": _challenge(request)})


def _rpc_error(msg_id, code: int, message: str, status: int = 200) -> JSONResponse:
    return JSONResponse({"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}},
                        status_code=status)


def _rpc_result(msg_id, result: dict) -> JSONResponse:
    return JSONResponse({"jsonrpc": "2.0", "id": msg_id, "result": result})


async def _call_api(request: Request, email: str, method: str, url: str,
                    query: dict, body: dict | None, client: str | None = None) -> tuple[int, object]:
    """Dispatch one request through this same application as `email`.

    In process, over ASGI — it never leaves the container, so the minted session
    is not exposed anywhere. X-Dev-User is sent alongside the cookie so this
    works under the local stub identity too; in oauth mode the header is ignored
    and the cookie is the only thing trusted.
    """
    transport = httpx.ASGITransport(app=request.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://estimator.internal",
                                 timeout=60.0,
                                 cookies={session.COOKIE_NAME: session.issue(email)},
                                 # the ledger records that this came through the
                                 # connector (app/channel.py); the person is the actor.
                                 # The token is this process's own and goes nowhere
                                 # else, so only an in-process dispatch can claim it.
                                 headers={"X-Dev-User": email, channel.HEADER: "connector",
                                          channel.TOKEN_HEADER: request.app.state.channel_token,
                                          **({channel.CLIENT_HEADER: client} if client else {})}) as http:
        response = await http.request(
            method, url, params=query or None, json=body if body is not None else None,
        )
    try:
        return response.status_code, response.json()
    except Exception:
        return response.status_code, {"detail": response.text[:2000]}


# ONE SHAPE FOR EVERY REFUSAL (PLAN.md §63, G6; docs/ERROR_CODES.md):
#
#     {"status": <HTTP status>, "refused": {"code": ..., "rule": one sentence, "fields": [{"field", "message"}]}}
#
# `fields` is there for a validation refusal and only then. The application's routes already answer
# {"code", "rule"}; what did not were the few answers that are not the routes' own: a path that does not exist
# (a bare string), a validation list from a model the handler in main.py had not shaped, and the connector's
# own refusals of an argument. They are given the same shape here, so a client reads one thing.
_CODE_BY_STATUS = {400: "BAD_REQUEST", 401: "NOT_AUTHENTICATED", 403: "FORBIDDEN", 404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED",
                   409: "CONFLICT", 413: "TOO_LARGE", 422: "VALIDATION", 429: "SERVICE_BUSY", 503: "SERVICE_BUSY"}


def _refusal(status: int, payload: object) -> dict:
    detail = payload.get("detail", payload) if isinstance(payload, dict) else payload
    if isinstance(detail, dict) and isinstance(detail.get("code"), str) and "rule" in detail:
        refused = detail
    elif isinstance(detail, list):                       # a validation list that reached here unshaped
        fields = [{"field": ".".join(str(p) for p in (e.get("loc") or []) if p not in ("body", "query", "path")) or "request",
                   "message": str(e.get("msg", ""))} for e in detail if isinstance(e, dict)]
        refused = {"code": "VALIDATION", "rule": "; ".join(f"{f["field"]}: {f["message"]}" for f in fields) or "The request is not valid.",
                   "fields": fields}
    else:
        code = (detail.get("code") if isinstance(detail, dict) and isinstance(detail.get("code"), str) else None) \
            or _CODE_BY_STATUS.get(status, "SERVER_ERROR" if status >= 500 else "REFUSED")
        rule = detail.get("rule") if isinstance(detail, dict) and detail.get("rule") else detail if isinstance(detail, str) and detail else "The request was refused."
        refused = {**(detail if isinstance(detail, dict) else {}), "code": code, "rule": str(rule) if not isinstance(rule, str) else rule}
    if refused.get("code") == "VALIDATION" and not isinstance(refused.get("fields"), list):
        refused = {**refused, "fields": []}
    return {"isError": True, "content": _content({"status": status, "refused": refused})}


def _own_refusal(rule: str, field: str, **also) -> dict:
    """A refusal of an argument by the connector itself, before any route is asked. `error` (and `missing`) are
    kept as they were for a client that reads them; `status` and `refused` are the shape every refusal has."""
    return {"isError": True, "content": _content({
        "status": 422, "refused": {"code": "VALIDATION", "rule": rule, "fields": [{"field": field, "message": rule}]},
        "error": rule, **also})}


def _content(payload: object) -> list[dict]:
    return [{"type": "text", "text": json.dumps(payload, indent=1, default=str)}]


async def _tools_call(request: Request, email: str, msg_id, params: dict) -> JSONResponse:
    name = params.get("name")
    if name in passthrough.NAMES and passthrough.enabled():
        return await _passthrough_call(request, email, msg_id, params)
    tool = BY_NAME.get(name)
    if tool is None:
        return _rpc_error(msg_id, -32602, f"no such tool: {name}")

    args = params.get("arguments") or {}
    if not isinstance(args, dict):
        return _rpc_error(msg_id, -32602, "arguments must be an object")
    missing = [r for r in tool.required if args.get(r) in (None, "")]
    if missing:
        refusal = _own_refusal("missing required arguments: " + ", ".join(missing), missing[0], missing=missing)
        body = json.loads(refusal["content"][0]["text"])
        body["error"] = "missing required arguments"            # the wording a client may already match on
        body["refused"]["fields"] = [{"field": name, "message": "required"} for name in missing]
        return _rpc_result(msg_id, {"isError": True, "content": _content(body)})

    # what the connector itself answers is taken out before the route sees the rest (app/mcp/compact.py)
    own = {name: args.pop(name) for name in tool.connector_only if name in args}
    detail = own.get("detail") or compact.default_for(tool.shape)
    if tool.shape in compact.SHAPES and detail not in (compact.SUMMARY, compact.FULL):
        return _rpc_result(msg_id, _own_refusal("detail is 'summary' or 'full'", "detail"))
    client = own.get("client")
    if client is not None and client not in channel.CLIENTS:
        return _rpc_result(msg_id, _own_refusal(f"client is one of {', '.join(channel.CLIENTS)}.", "client"))
    topics = own.get("topics")
    if topics is not None and not (isinstance(topics, list) and all(isinstance(t, str) for t in topics)):
        return _rpc_result(msg_id, _own_refusal("topics is a list of topic keys", "topics"))

    url, query, body = tool.split(args)
    started = time.monotonic()
    status, payload = await _call_api(request, email, tool.method, url, query, body, client)
    log.info("mcp tool %s -> %s in %dms (%s)", name, status,
             int((time.monotonic() - started) * 1000), email)

    if status >= 400:
        # A refusal is a RESULT, not a protocol error: the model needs to read
        # why and choose differently, and the application's own rule text is
        # the best explanation there is. A 403 here is the role system doing
        # its job and should be reported as such, not retried.
        return _rpc_result(msg_id, _refusal(status, payload))

    if isinstance(payload, dict):
        if tool.shape == "explain":
            payload = compact.explanation(payload, topics)
        elif tool.shape in compact.SHAPES and detail == compact.SUMMARY:
            payload = compact.SHAPES[tool.shape](payload)
            # the text of a summary is written without indentation: it is read by a model, and the spaces cost
            return _rpc_result(msg_id, {"content": [{"type": "text", "text": json.dumps(payload, separators=(",", ":"), default=str)}],
                                        "structuredContent": payload})
    result = {"content": _content(payload)}
    if isinstance(payload, dict):
        result["structuredContent"] = payload
    return _rpc_result(msg_id, result)


def _icons(base: str) -> list[dict]:
    """The brand mark, offered every way a client might take it.

    WHAT THIS DOES NOT FIX, so nobody investigates it twice. claude.ai shows a
    generic globe for every CUSTOM connector and reads none of this. That is the
    client, not this server: anthropics/claude-ai-mcp#152 is open, and its
    reporter tested and ruled out all four routes — icons with a URL, icons with
    a data URI, a favicon at /favicon.ico, and <link rel="icon"> for favicon
    discovery. Only Anthropic's own first-party connectors carry a branded icon,
    configured on their side. Other clients DO read serverInfo.icons and show the
    mark, which is why this is worth serving and why the two behaviours differ.

    So: nothing here is broken, there is no workaround to add, and when the
    client starts reading the field this already answers it (SEP-973).
    """
    icons = []
    if _MARK_DATA_URI:
        icons.append({"src": _MARK_DATA_URI, "mimeType": "image/png", "sizes": brand.MARK_SIZES})
    icons.append({"src": f"{base}{brand.MARK_URL_PATH}", "mimeType": "image/png", "sizes": brand.MARK_SIZES})
    return icons


def _initialize(params: dict, base: str) -> dict:
    asked = params.get("protocolVersion")
    return {
        "protocolVersion": asked if asked in SUPPORTED_PROTOCOLS else SUPPORTED_PROTOCOLS[0],
        "capabilities": {"tools": {"listChanged": False}},
        "serverInfo": {"name": SERVER_NAME, "title": "Zennify Estimator", "version": "1",
                       "description": "The governed Scope Item catalogue, its capability and offering "
                                      "linkage, and the estimates built from it: full estimates with timeline, staffing, revenue and margin.",
                       "websiteUrl": base, "icons": _icons(base)},
        "instructions": INSTRUCTIONS,
    }


def _roles_by_route(app) -> dict:
    """{(METHOD, path): the roles one of which the route requires} for every route that requires any, read from
    the routes' own `require_roles` dependencies: the one place a role is required, so nothing is typed twice."""
    cached = getattr(app.state, "mcp_roles_by_route", None)
    if cached is not None:
        return cached

    def required(dependant) -> set | None:
        roles = getattr(getattr(dependant, "call", None), "required_roles", None)        # identity.require_roles
        if roles is not None:
            return set(roles)
        for sub in getattr(dependant, "dependencies", None) or []:
            found = required(sub)
            if found is not None:
                return found
        return None

    out = {}
    for router, prefix in getattr(app.state, "api_routers", None) or []:
        for route in router.routes:
            dependant = getattr(route, "dependant", None)
            roles = required(dependant) if dependant is not None else None
            if roles is not None:
                for method in getattr(route, "methods", None) or ():
                    out[(method, prefix + route.path)] = roles
    app.state.mcp_roles_by_route = out
    return out


async def _tools_list(request: Request | None = None, email: str | None = None) -> dict:
    """The tools a person is listed (PLAN.md §64, §65): the short list of `tools.LISTED`, what building and
    changing an estimate end to end takes, and of it only what this person's roles allow. A tool whose route
    requires a role the person does not hold is left out: it would answer 403 FORBIDDEN every time. With
    ESTIMATOR_MCP_TOOLS=all the whole catalogue is listed, by the same rule. Nothing is decided here: the routes enforce the roles exactly as
    before, and a call to a tool that is not listed is still dispatched and still answered by its route. Where the
    person's roles cannot be read, every tool is listed."""
    held = None
    if request is not None and email:
        try:
            status, me = await _call_api(request, email, "GET", "/api/me", {}, None)
            if status == 200 and isinstance(me, dict) and isinstance(me.get("roles"), list):
                held = set(me["roles"])
        except Exception:                                  # noqa: BLE001 — the list is a convenience; the routes decide
            held = None
    needs = _roles_by_route(request.app) if held is not None else {}
    shown = set(listed_names())
    tools = [{"name": t.name, "description": t.description,
              "inputSchema": t.schema(), "annotations": t.annotations()}
             for t in CATALOGUE
             # the short list (tools.LISTED), and of it what the route asks no role for, or a role the person holds
             if t.name in shown and (held is None or not needs.get((t.method, t.path)) or needs[(t.method, t.path)] & held)]
    if passthrough.enabled():                       # PLAN.md §57: on unless the environment turns it off
        tools.extend(passthrough.definitions())
    return {"tools": tools}


async def _passthrough_call(request: Request, email: str, msg_id, params: dict) -> JSONResponse:
    """`api_read` and `api_request` (app/mcp/passthrough.py): answered in the same shape as a named tool."""
    args = params.get("arguments") or {}
    if not isinstance(args, dict):
        return _rpc_error(msg_id, -32602, "arguments must be an object")
    started = time.monotonic()
    read_only = params.get("name") == passthrough.READ_NAME
    status, payload = await passthrough.call(request, email, args, read_only=read_only)
    log.info("mcp tool %s %s %s -> %s in %dms (%s)", params.get("name"), "GET" if read_only else args.get("method"), args.get("path"), status,
             int((time.monotonic() - started) * 1000), email)
    if status >= 400:
        return _rpc_result(msg_id, _refusal(status, payload))
    # a file answer is not repeated as text: the base64 would be sent twice
    if isinstance(payload, dict) and "file" in payload:
        return _rpc_result(msg_id, {"content": [{"type": "text", "text": json.dumps({"file": {k: v for k, v in payload["file"].items() if k != "content_base64"}})}],
                                    "structuredContent": payload})
    result = {"content": _content(payload)}
    if isinstance(payload, dict):
        result["structuredContent"] = payload
    return _rpc_result(msg_id, result)


@router.post("/mcp")
async def mcp(request: Request):
    claims = tokens.read(tokens.ACCESS, (request.headers.get("authorization") or "")
                         .removeprefix("Bearer ").removeprefix("bearer ").strip() or None)
    if claims is None:
        return _unauthorised(request, "a bearer token issued by this application is required")
    email = claims["email"]

    try:
        message = await request.json()
    except Exception:
        return _rpc_error(None, -32700, "parse error", status=400)

    # A batch is a list. Only notifications are accepted in one, which is all
    # the specification requires of a server that never initiates a message.
    if isinstance(message, list):
        return Response(status_code=202)
    if not isinstance(message, dict):
        return _rpc_error(None, -32600, "invalid request", status=400)

    method = message.get("method")
    msg_id = message.get("id")
    params = message.get("params") or {}

    # A notification carries no id and expects no answer.
    if msg_id is None:
        return Response(status_code=202)

    if method == "initialize":
        return _rpc_result(msg_id, _initialize(params, oauth.origin(request)))
    if method == "ping":
        return _rpc_result(msg_id, {})
    if method == "tools/list":
        return _rpc_result(msg_id, await _tools_list(request, email))
    if method == "tools/call":
        return await _tools_call(request, email, msg_id, params)
    if method in ("resources/list", "prompts/list"):
        # Declared unsupported in `capabilities`, but some clients ask anyway;
        # an empty list is a kinder answer than "method not found".
        return _rpc_result(msg_id, {"resources": [], "prompts": []})
    return _rpc_error(msg_id, -32601, f"method not found: {method}")


@router.get("/mcp")
def mcp_stream(request: Request):
    """No server-initiated stream, so no GET stream to open.

    The specification allows exactly this answer, and it must still carry the
    challenge: a client that probes with GET before it has a token needs to
    learn where to authorise from this response as much as from a POST.
    """
    if tokens.read(tokens.ACCESS, (request.headers.get("authorization") or "").removeprefix("Bearer ").strip() or None) is None:
        return _unauthorised(request, "a bearer token issued by this application is required")
    return JSONResponse({"error": "this server does not offer a server-initiated stream"}, status_code=405)
