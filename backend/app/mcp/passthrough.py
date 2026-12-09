"""`api_read` and `api_request`: any route of this application, through the connector (PLAN.md §56, §57).

The catalogue in tools.py is a curated list: one named tool per route, each with its own words. It
leaves out much of the application on purpose, which is right for a conversation and wrong for the
artifact build of the front end (frontend/src/artifact), whose screens are the application's own and
call every route the web build calls. This one tool closes that gap without adding 100 more names.

IT IS THE SAME DISPATCH AS EVERY OTHER TOOL. The request goes through this ASGI application, in
process, carrying a session minted for the person who authorised the connector, and the channel is
recorded as `connector`. So `require_roles` runs, `record_audit` runs, and every trigger applies: this
tool can do nothing the person could not do in the browser, and it cannot be used to reach anything
that is not a route under /api/.

TWO TOOLS, ONE DISPATCH. `api_read` is GET and nothing else, and says so in its annotations
(readOnlyHint), which is what lets a client cache it and keep a screen current by reading it again.
`api_request` is every method. A page that shows data reads with the first and acts with the second.

WHAT IT CHANGES, stated rather than discovered. The routes the catalogue deliberately left out (access
administration, permanent deletion, synchronisation runs, imports, exports, the rule set and rate card)
become reachable from any client of the connector, for a person whose roles already allow them in the
browser. That was the product owner's line to draw (PLAN.md §19.4). It was proposed switched off in §56;
the user asked on 2026-12-02 for the artifact to work "without any blocker", so it is ON by default
(§57) and ESTIMATOR_MCP_PASSTHROUGH=0 switches it off in an environment that wants the old line back.

Files travel as base64 in both directions: an upload in `files`, a download as `file` in the answer.
"""
import base64
import os
import re

import httpx

from .. import channel, session

NAME = "api_request"
READ_NAME = "api_read"
NAMES = (READ_NAME, NAME)
METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
MAX_FILE_BYTES = 20 * 1024 * 1024

DESCRIPTION = (
    "FOR THE ESTIMATOR PAGE, NOT FOR A CONVERSATION. Any route of the Estimator's own API, as the signed-in "
    "person: the request the application's own screens make. In a conversation, build and change estimates with "
    "the named tools; do not use this for administration, which is done in the application, and do not use it "
    "where a named tool fits. `path` starts with /api/. `query` and "
    "`body` are the route's own. `files` uploads files as multipart form data. A JSON answer is returned as it "
    "is; a file answer is returned as {file: {filename, content_type, content_base64}}. The person's roles "
    "decide what succeeds, and every write is recorded in the audit log under their address."
)
SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["method", "path"],
    "properties": {
        "method": {"type": "string", "enum": list(METHODS)},
        "path": {"type": "string", "description": "A route of the application, starting with /api/."},
        "query": {"type": "object", "description": "Query parameters."},
        "body": {"description": "The JSON body, for a route that takes one."},
        "form": {"type": "object", "description": "Plain form fields sent beside `files`."},
        "client": channel.CLIENT_SPEC,
        "files": {"type": "array", "description": "Files to upload as multipart form data.",
                  "items": {"type": "object", "required": ["field", "filename", "content_base64"],
                            "properties": {"field": {"type": "string"}, "filename": {"type": "string"},
                                           "content_type": {"type": "string"}, "content_base64": {"type": "string"}}}},
    },
}
ANNOTATIONS = {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": False}

READ_DESCRIPTION = (
    "FOR THE ESTIMATOR PAGE, NOT FOR A CONVERSATION. Read any route of the Estimator's own API, as the signed-in "
    "person: a GET, and nothing else; what the application's own screens read. In a conversation use the named "
    "tools. `path` starts with /api/ and `query` is the route's own. A JSON "
    "answer is returned as it is; a file as {file: {filename, content_type, content_base64}}. It changes nothing."
)
READ_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["path"],
    "properties": {"path": SCHEMA["properties"]["path"], "query": SCHEMA["properties"]["query"]},
}
READ_ANNOTATIONS = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True}


def enabled() -> bool:
    """On unless the environment says otherwise (PLAN.md §57)."""
    return (os.environ.get("ESTIMATOR_MCP_PASSTHROUGH") or "1").strip().lower() not in ("0", "false", "no", "off")


def definitions() -> list[dict]:
    return [{"name": READ_NAME, "description": READ_DESCRIPTION, "inputSchema": READ_SCHEMA, "annotations": READ_ANNOTATIONS},
            {"name": NAME, "description": DESCRIPTION, "inputSchema": SCHEMA, "annotations": ANNOTATIONS}]


def _refuse(status: int, why: str) -> tuple[int, object]:
    return status, {"detail": {"code": "API_REQUEST", "rule": why}}


def _filename(disposition: str) -> str:
    found = re.search(r'filename\*?=(?:UTF-8\'\')?"?([^";]+)"?', disposition or "")
    return found.group(1) if found else "download"


async def call(request, email: str, args: dict, read_only: bool = False) -> tuple[int, object]:
    """(status, payload) for one request, in the shape the named tools answer in. `read_only` is
    `api_read`: the method is GET whatever was sent, and a body or a file is not looked at."""
    if read_only:
        args = {"method": "GET", "path": args.get("path"), "query": args.get("query")}
    method = str(args.get("method") or "").upper()
    path = str(args.get("path") or "")
    if method not in METHODS:
        return _refuse(422, f"method is one of {', '.join(METHODS)}.")
    # A route under /api/ and nothing else: not the connector itself, not the sign-in pages, not another host.
    if not path.startswith("/api/") or "://" in path or ".." in path or "\\" in path:
        return _refuse(422, "path is a route of this application and starts with /api/.")
    # which client says it is writing (app/channel.py): a label for the audit log, one of two words, never a permission
    marker = None if read_only else args.get("client")
    if marker is not None and marker not in channel.CLIENTS:
        return 422, {"detail": {"code": "VALIDATION", "rule": f"client is one of {', '.join(channel.CLIENTS)}.",
                                "fields": [{"field": "client", "message": f"must be one of {', '.join(channel.CLIENTS)}"}]}}
    query = args.get("query") or None
    if query is not None and not isinstance(query, dict):
        return _refuse(422, "query is an object.")
    files = args.get("files") or []
    kwargs: dict = {}
    if files:
        try:
            kwargs["files"] = [(f["field"], (f["filename"], base64.b64decode(f["content_base64"], validate=True),
                                             f.get("content_type") or "application/octet-stream")) for f in files]
        except Exception:
            return _refuse(422, "each file has a field, a filename and base64 content.")
        if sum(len(part[1][1]) for part in kwargs["files"]) > MAX_FILE_BYTES:
            return _refuse(413, f"uploads are at most {MAX_FILE_BYTES // (1024 * 1024)} MB in one request.")
        kwargs["data"] = {k: str(v) for k, v in (args.get("form") or {}).items()}
    elif "body" in args and args["body"] is not None:
        kwargs["json"] = args["body"]

    transport = httpx.ASGITransport(app=request.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://estimator.internal", timeout=120.0,
                                 cookies={session.COOKIE_NAME: session.issue(email)},
                                 headers={"X-Dev-User": email, channel.HEADER: "connector",
                                          channel.TOKEN_HEADER: request.app.state.channel_token,
                                          **({channel.CLIENT_HEADER: marker} if marker else {})}) as http:
        response = await http.request(method, path, params=query, **kwargs)

    kind = (response.headers.get("content-type") or "").lower()
    if "json" in kind:
        try:
            return response.status_code, response.json()
        except Exception:
            return response.status_code, {"detail": response.text[:2000]}
    if response.status_code >= 400:
        return response.status_code, {"detail": response.text[:2000]}
    if not response.content:
        return response.status_code, {}
    if len(response.content) > MAX_FILE_BYTES:
        return _refuse(413, f"the file is larger than {MAX_FILE_BYTES // (1024 * 1024)} MB and cannot be returned here.")
    return response.status_code, {"file": {"filename": _filename(response.headers.get("content-disposition", "")),
                                           "content_type": kind.split(";")[0] or "application/octet-stream",
                                           "size": len(response.content),
                                           "content_base64": base64.b64encode(response.content).decode()}}
