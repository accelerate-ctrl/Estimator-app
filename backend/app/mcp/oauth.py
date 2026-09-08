"""The OAuth 2.1 authorisation server Claude talks to before it talks to /mcp.

WHY THIS APPLICATION IS ITS OWN AUTHORISATION SERVER.

A Claude connector authorises with the resource it is connecting to, so the
token it presents must be one this service issues and can attribute. It cannot
be a Google token: Google can say who a person is, but not which roles this
workspace gave them, and not that they consented to a connector acting for
them here. So this module is a small authorisation server, and the part it does
NOT do itself is authentication — that is delegated to the Google sign-in this
application already performs (app/modules/auth.py). A person authorising a
connector signs in exactly the way they sign in to use the interface, in the
same browser, with the same address check.

THE ROUND TRIP.

  GET  /.well-known/oauth-protected-resource[/mcp]
                          RFC 9728. Names the resource (/mcp) and points at
                          this issuer. Claude reads it after /mcp answers 401.
  GET  /.well-known/oauth-authorization-server[/mcp]
                          RFC 8414. The endpoints below, S256 only, and public
                          clients only — there is no client secret to leak.
  POST /oauth/register    RFC 7591 dynamic registration. Claude registers
                          itself; the client_id it gets back IS its metadata,
                          signed (app/mcp/tokens.py), so nothing is stored.
  GET  /oauth/authorize   With no session, the browser is sent through the
                          ordinary Google sign-in and comes back here. With a
                          session, the person is shown what they are about to
                          grant, and to whom.
  POST /oauth/consent     The grant itself. Issues a 60-second code bound to
                          the client, the redirect URI and the PKCE challenge.
  POST /oauth/token       Code (with verifier) or refresh token, for an access
                          token. No client authentication: a public client's
                          secret would sit in Claude's configuration and prove
                          nothing, which is why PKCE is mandatory here rather
                          than optional.

WHAT IS DELIBERATELY REFUSED: a redirect URI the client did not register (the
check is exact string equality, never a prefix — a prefix match is how an open
redirect gets built by accident); `plain` PKCE; any authorisation request whose
client_id this application did not sign; and a token request that presents a
code minted for a different client or a different redirect URI.
"""
import base64
import hashlib
import hmac
import logging
import secrets
from urllib.parse import urlencode, urlparse

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from .. import config, session
from . import tokens

router = APIRouter(tags=["mcp"], include_in_schema=False)
log = logging.getLogger("estimator.mcp.oauth")

RESOURCE_PATH = "/mcp"
SCOPE = "estimator"


def origin(request: Request) -> str:
    """This service's public origin.

    Configuration first, and the Host header only as the local fallback: behind
    a load balancer the Host header is whatever the caller sent, and an issuer
    taken from it would let a caller mint metadata pointing anywhere. Locally
    there is no configuration and no load balancer, so the request's own base
    URL is both correct and the only thing available.
    """
    return config.public_url() or str(request.base_url).rstrip("/")


def _json(payload: dict, status: int = 200) -> JSONResponse:
    # Discovery documents are fetched by a client that has no session and may
    # be a different origin; they carry no secrets and are meant to be cached.
    return JSONResponse(payload, status_code=status,
                        headers={"Cache-Control": "public, max-age=300",
                                 "Access-Control-Allow-Origin": "*"})


# ----------------------------------------------------------------- discovery

def _protected_resource(request: Request) -> dict:
    base = origin(request)
    return {
        "resource": f"{base}{RESOURCE_PATH}",
        "authorization_servers": [base],
        "scopes_supported": [SCOPE],
        "bearer_methods_supported": ["header"],
        "resource_documentation": f"{base}/welcome",
    }


def _authorization_server(request: Request) -> dict:
    base = origin(request)
    return {
        "issuer": base,
        "authorization_endpoint": f"{base}/oauth/authorize",
        "token_endpoint": f"{base}/oauth/token",
        "registration_endpoint": f"{base}/oauth/register",
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "code_challenge_methods_supported": ["S256"],
        "token_endpoint_auth_methods_supported": ["none"],
        "scopes_supported": [SCOPE],
        "service_documentation": f"{base}/welcome",
    }


# RFC 9728 puts the resource's path after the well-known segment, so a resource
# at /mcp is described at /.well-known/oauth-protected-resource/mcp. Clients
# differ on whether they append it, so both are served rather than guessing.
@router.get("/.well-known/oauth-protected-resource")
@router.get("/.well-known/oauth-protected-resource/mcp")
def protected_resource_metadata(request: Request):
    return _json(_protected_resource(request))


@router.get("/.well-known/oauth-authorization-server")
@router.get("/.well-known/oauth-authorization-server/mcp")
def authorization_server_metadata(request: Request):
    return _json(_authorization_server(request))


# --------------------------------------------------------------- registration

def _acceptable_redirect(uri: str) -> bool:
    """HTTPS anywhere, or plain HTTP only on the loopback interface.

    The loopback exception is what lets a desktop client complete the round trip
    on a local port; "localhost" resolving somewhere unexpected is the reason
    the host is checked against a fixed set rather than by name matching.
    """
    try:
        parsed = urlparse(uri)
    except Exception:
        return False
    if parsed.scheme == "https":
        return bool(parsed.netloc)
    return parsed.scheme == "http" and parsed.hostname in ("localhost", "127.0.0.1", "::1")


@router.post("/oauth/register")
async def register(request: Request):
    try:
        body = await request.json()
    except Exception:
        body = None
    if not isinstance(body, dict):
        return _json({"error": "invalid_client_metadata", "error_description": "a JSON object is required"}, 400)

    uris = body.get("redirect_uris")
    if not isinstance(uris, list) or not uris or not all(isinstance(u, str) for u in uris):
        return _json({"error": "invalid_redirect_uri", "error_description": "redirect_uris must be a non-empty list"}, 400)
    if not all(_acceptable_redirect(u) for u in uris):
        return _json({"error": "invalid_redirect_uri",
                      "error_description": "every redirect URI must be https, or http on the loopback interface"}, 400)

    name = str(body.get("client_name") or "an MCP client")[:120]
    # The nonce is what makes two registrations two clients. Without it a
    # sealed blob is a pure function of its claims, so registering the same
    # metadata twice in the same second returns the same client_id — and a
    # client identifier that is really a content hash cannot distinguish one
    # installation's authorisation from another's.
    client_id = tokens.mint(tokens.CLIENT,
                            {"ru": uris, "nm": name, "n": secrets.token_urlsafe(9)},
                            tokens.CLIENT_TTL)
    log.info("mcp client registered: %s (%d redirect URIs)", name, len(uris))
    # No client_secret: this is a public client and PKCE is what protects it.
    # client_id_issued_at/expires_at are informational — the expiry that counts
    # is the one sealed inside client_id itself.
    return _json({
        "client_id": client_id,
        "client_name": name,
        "redirect_uris": uris,
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "none",
        "scope": SCOPE,
    }, 201)


# ----------------------------------------------------------------- authorize

def _error_page(title: str, detail: str, status: int = 400) -> HTMLResponse:
    return HTMLResponse(_PAGE.format(
        heading=title,
        body=f"<p>{detail}</p>",
        form="",
    ), status_code=status)


def _redirect_error(redirect_uri: str, state: str | None, code: str, detail: str) -> RedirectResponse:
    params = {"error": code, "error_description": detail}
    if state:
        params["state"] = state
    joiner = "&" if "?" in redirect_uri else "?"
    return RedirectResponse(f"{redirect_uri}{joiner}{urlencode(params)}", status_code=302)


@router.get("/oauth/authorize")
def authorize(request: Request):
    p = request.query_params
    client = tokens.read(tokens.CLIENT, p.get("client_id"))
    redirect_uri = p.get("redirect_uri") or ""

    # Two failures must NOT be reported by redirecting, because the redirect
    # itself is the thing in doubt: an unknown client, and a redirect URI that
    # client never registered. Everything after this point can safely be
    # returned to the client, because the destination has been proven.
    if client is None:
        return _error_page("This connector is not registered",
                           "The client identifier is missing, expired, or was not issued by this application. "
                           "Remove the connector in Claude and add it again.")
    if redirect_uri not in client["ru"]:
        return _error_page("That return address was not registered",
                           "The connector asked to be returned to an address it did not register.")

    state = p.get("state")
    if p.get("response_type") != "code":
        return _redirect_error(redirect_uri, state, "unsupported_response_type", "only response_type=code is supported")
    challenge = p.get("code_challenge")
    if not challenge:
        return _redirect_error(redirect_uri, state, "invalid_request", "PKCE is required: send code_challenge")
    if p.get("code_challenge_method") != "S256":
        return _redirect_error(redirect_uri, state, "invalid_request", "code_challenge_method must be S256")

    email = session.read(request.cookies.get(session.COOKIE_NAME))
    if not email:
        # Back through the ordinary sign-in, returning to this exact request.
        # _safe_next in app/modules/auth.py accepts a path on this site, which
        # this is — the query string travels with it inside the signed flow
        # cookie, so nothing here can be tampered with while the person is away.
        nxt = f"/oauth/authorize?{urlencode(dict(p))}"
        return RedirectResponse(f"/auth/login?{urlencode({'next': nxt})}", status_code=302)

    grant = tokens.mint(tokens.AUTHREQ, {
        "email": email, "cid": p.get("client_id"), "ru": redirect_uri,
        "cc": challenge, "st": state, "res": p.get("resource"),
    }, tokens.AUTHREQ_TTL)

    return HTMLResponse(_PAGE.format(
        heading="Connect Claude to the Estimator",
        body=(
            f"<p><strong>{_escape(client['nm'])}</strong> is asking to use the Zennify Estimator "
            f"as <strong>{_escape(email)}</strong>.</p>"
            "<p>It will be able to do what you can do, and nothing more: your roles are read from the "
            "database on every request, exactly as they are in the interface. Anything it changes is "
            "recorded in the audit log under your address, not the connector's.</p>"
            "<p class=\"muted\">Signed in as a different person? "
            "<a href=\"/auth/logout\">Sign out</a> first.</p>"
        ),
        form=(
            '<form method="post" action="/oauth/consent">'
            f'<input type="hidden" name="grant" value="{_escape(grant)}">'
            '<button type="submit" name="decision" value="allow" class="primary">Allow</button>'
            '<button type="submit" name="decision" value="deny">Cancel</button>'
            "</form>"
        ),
    ))


@router.post("/oauth/consent")
def consent(request: Request, grant: str = Form(...), decision: str = Form("deny")):
    req = tokens.read(tokens.AUTHREQ, grant)
    if req is None:
        return _error_page("That request has expired", "Start again from Claude.", 400)

    # The grant names the person it was minted for, and the session says who is
    # here now. They must be the same: a request left open in one browser must
    # not be completable by whoever signs in next.
    email = session.read(request.cookies.get(session.COOKIE_NAME))
    if not email or email != req["email"]:
        return _error_page("Please sign in again", "This authorisation was started by a different session.", 401)

    if decision != "allow":
        return _redirect_error(req["ru"], req["st"], "access_denied", "the request was declined")

    code = tokens.mint(tokens.CODE, {
        "email": email, "cid": req["cid"], "ru": req["ru"], "cc": req["cc"], "res": req.get("res"),
    }, tokens.CODE_TTL)
    params = {"code": code}
    if req["st"]:
        params["state"] = req["st"]
    joiner = "&" if "?" in req["ru"] else "?"
    log.info("mcp authorisation granted to %s by %s", req["cid"][:12], email)
    return RedirectResponse(f"{req['ru']}{joiner}{urlencode(params)}", status_code=302)


# --------------------------------------------------------------------- token

def _token_error(code: str, detail: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"error": code, "error_description": detail}, status_code=status,
                        headers={"Cache-Control": "no-store"})


def _issued(email: str, client_id: str, resource: str | None) -> JSONResponse:
    return JSONResponse({
        "access_token": tokens.mint(tokens.ACCESS, {"email": email, "cid": client_id, "res": resource},
                                    tokens.ACCESS_TTL),
        "token_type": "Bearer",
        "expires_in": tokens.ACCESS_TTL,
        "refresh_token": tokens.mint(tokens.REFRESH, {"email": email, "cid": client_id, "res": resource},
                                     tokens.REFRESH_TTL),
        "scope": SCOPE,
    }, headers={"Cache-Control": "no-store"})


def _verifier_matches(verifier: str, challenge: str) -> bool:
    digest = hashlib.sha256(verifier.encode()).digest()
    computed = base64.urlsafe_b64encode(digest).decode().rstrip("=")
    return hmac.compare_digest(computed, challenge)


@router.post("/oauth/token")
async def token(request: Request):
    form = await request.form()
    grant_type = form.get("grant_type")

    if grant_type == "authorization_code":
        claims = tokens.read(tokens.CODE, form.get("code"))
        if claims is None:
            return _token_error("invalid_grant", "the authorisation code is expired or was not issued here")
        # Bound at issue, checked here: a code is usable only by the client it
        # was issued to, returning to the address it was issued for.
        if form.get("client_id") != claims["cid"]:
            return _token_error("invalid_grant", "this code was issued to a different client")
        if form.get("redirect_uri") != claims["ru"]:
            return _token_error("invalid_grant", "the redirect URI does not match the authorisation request")
        verifier = form.get("code_verifier")
        if not verifier or not _verifier_matches(str(verifier), claims["cc"]):
            return _token_error("invalid_grant", "the PKCE verifier does not match the challenge")
        return _issued(claims["email"], claims["cid"], claims.get("res"))

    if grant_type == "refresh_token":
        claims = tokens.read(tokens.REFRESH, form.get("refresh_token"))
        if claims is None:
            return _token_error("invalid_grant", "the refresh token is expired or was not issued here")
        if form.get("client_id") and form.get("client_id") != claims["cid"]:
            return _token_error("invalid_grant", "this refresh token was issued to a different client")
        return _issued(claims["email"], claims["cid"], claims.get("res"))

    return _token_error("unsupported_grant_type", "authorization_code and refresh_token are supported")


# ----------------------------------------------------------------------- page

def _escape(value: str) -> str:
    return (str(value).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


# Self-contained: the consent page must render before the application shell has
# loaded anything, and it must not depend on a bundle that a release could move.
_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Zennify Estimator</title>
<style>
 :root {{ color-scheme: light dark; }}
 body {{ margin:0; min-height:100vh; display:grid; place-items:center;
        font:16px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif;
        background:#f6f7f9; color:#16181d; padding:24px; }}
 main {{ max-width:34rem; background:#fff; border:1px solid #e3e6ea; border-radius:12px;
        padding:32px; box-shadow:0 1px 3px rgba(0,0,0,.06); }}
 h1 {{ font-size:1.35rem; margin:0 0 1rem; }}
 p {{ margin:0 0 1rem; }}
 .muted {{ color:#5b6270; font-size:.92rem; }}
 form {{ display:flex; gap:.75rem; margin-top:1.5rem; }}
 button {{ font:inherit; padding:.6rem 1.15rem; border-radius:7px; cursor:pointer;
          border:1px solid #c9ced6; background:#fff; color:#16181d; }}
 button.primary {{ background:#1f6feb; border-color:#1f6feb; color:#fff; font-weight:600; }}
 a {{ color:#1f6feb; }}
 @media (prefers-color-scheme: dark) {{
   body {{ background:#0f1115; color:#e6e8ec; }}
   main {{ background:#171a1f; border-color:#2a2f37; }}
   .muted {{ color:#9aa3b2; }}
   button {{ background:#171a1f; color:#e6e8ec; border-color:#39404b; }}
   button.primary {{ background:#2f81f7; border-color:#2f81f7; color:#fff; }}
 }}
</style></head>
<body><main><h1>{heading}</h1>{body}{form}</main></body></html>
"""
