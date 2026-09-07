"""Sign-in this application performs itself, with Google.

WHY THIS EXISTS AT ALL, since TRD-SEC-001 says the Identity-Aware Proxy.

The proxy authenticates before a request reaches this service, and it owns the
session it creates. Three things the product owner asked for follow from who
owns that session, and none of them are ours to give while the proxy holds it:

  * signing out must land on this application's own welcome page. The proxy
    chooses where the browser goes after it clears its cookie; we can only
    decide what is at the destination it picks.
  * signing in must offer the Zennify addresses to choose from. The proxy
    starts the round trip to Google, so the prompt is its call, and with one
    Google account already signed in that browser Google skips the chooser.
  * signing out must end this application's session and nothing else — not the
    person's Google session, which they are still using elsewhere.

Owning the session is what makes all three ordinary, so this module owns it.
Approved by the product owner on 2026-08-28 as a deliberate change to
TRD-SEC-001; PLAN.md §12 records the decision and what it costs.

THE ROUND TRIP, and what is checked at each step.

  GET /auth/login      a random state and nonce are minted and sealed into a
                       short-lived signed cookie together with where to return
                       to, and the browser is sent to Google with
                       prompt=select_account (always ask which address) and
                       hd=zennify.com (offer the Zennify ones first).

  GET /auth/callback   the state Google returns must equal the one in that
                       cookie, or the response is refused — that is the CSRF
                       check, and without it anyone could hand a person a
                       callback URL of their choosing. The code is then
                       exchanged for an id_token over the back channel, using
                       the client secret, and the token is VERIFIED against
                       Google's public keys rather than decoded: an id_token
                       that is merely well formed proves nothing. The nonce in
                       the verified token must match the one that was minted,
                       which ties this token to this sign-in. Only then is the
                       address checked, and a session issued.

  GET /auth/logout     the session cookie is deleted and the browser is sent to
                       the welcome page. Nothing is asked of Google, because
                       the person's Google account is not ours to sign out of.

WHAT IS DELIBERATELY NOT TRUSTED: the Host header (the redirect origin comes
from configuration — see config.public_url), the id_token's signature-less
contents, an unverified email address, and any `next` that is not a path on
this site.
"""
import logging
import secrets
from urllib.parse import urlencode

import requests
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse

from .. import config, session
from ..db import get_db
from ..events import record_audit

router = APIRouter(tags=["auth"], include_in_schema=False)
log = logging.getLogger("estimator.auth")

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
WORKSPACE_DOMAIN = "zennify.com"

FLOW_COOKIE = "estimator_signin"
FLOW_TTL_SECONDS = 10 * 60          # long enough to choose an account, not to leave open

# where the browser goes when it has no business being anywhere else
FRONT_DOOR = "/welcome"
WORKSPACE = "/app"


def _cookie_kwargs() -> dict:
    # Secure everywhere but a local build, which is served over plain http and
    # would otherwise never receive the cookie it is being asked to send back.
    # Lax, not Strict: the return from Google is a top-level navigation from
    # another site, and Strict would withhold the cookie exactly then.
    return {"httponly": True, "secure": config.env() != "local", "samesite": "lax", "path": "/"}


def _safe_next(value: str | None) -> str:
    """A path on this site, or the workspace.

    Anything else is an open redirect: "//evil.example" is a protocol-relative
    URL a browser reads as another origin, and a value with a scheme is one
    outright. Only a single leading slash is a path.
    """
    if not value or not value.startswith("/") or value.startswith("//"):
        return WORKSPACE
    return value


def _configured() -> tuple[str, str, str]:
    client_id, secret, origin = config.oauth_client_id(), config.oauth_client_secret(), config.public_url()
    missing = [name for name, v in (
        ("ESTIMATOR_OAUTH_CLIENT_ID", client_id),
        ("ESTIMATOR_OAUTH_CLIENT_SECRET", secret),
        ("ESTIMATOR_PUBLIC_URL", origin),
        ("ESTIMATOR_SESSION_SECRET", config.session_secret()),
    ) if not v]
    if missing:
        # a configuration fault, not the caller's: say so here and in the logs
        # rather than sending a request Google will reject for its own reasons
        log.error("oauth sign-in is not configured: %s", ", ".join(missing))
        raise HTTPException(status_code=500, detail={
            "code": "OAUTH_NOT_CONFIGURED",
            "rule": "Sign-in is not configured on this deployment. An administrator has to set it up."})
    return client_id, secret, origin


@router.get("/auth/login")
def login(request: Request, next: str | None = None):
    client_id, _secret, origin = _configured()
    state, nonce = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    url = f"{GOOGLE_AUTH_URL}?" + urlencode({
        "client_id": client_id,
        "redirect_uri": f"{origin}/auth/callback",
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "nonce": nonce,
        # ALWAYS ASK WHICH ADDRESS. Without this Google signs a person straight
        # in on the single account already in the browser, which is what "it
        # never asks me which email" was.
        "prompt": "select_account",
        # a hint, offering the Zennify accounts first. It is not a restriction —
        # the domain is enforced below, on the verified address, where a hint
        # cannot be edited out of a URL.
        "hd": WORKSPACE_DOMAIN,
        "access_type": "online",
    })
    response = RedirectResponse(url, status_code=302)
    response.set_cookie(
        FLOW_COOKIE,
        session.seal({"state": state, "nonce": nonce, "next": _safe_next(next)}, FLOW_TTL_SECONDS),
        max_age=FLOW_TTL_SECONDS, **_cookie_kwargs(),
    )
    return response


def _refuse(reason: str, detail: str) -> RedirectResponse:
    """Back to the front door, saying which of the two things went wrong and
    nothing more. The welcome page turns the code into a sentence; the detail
    is for the logs, where it can be specific without telling a caller which
    part of an attempt failed."""
    log.warning("sign-in refused (%s): %s", reason, detail)
    return RedirectResponse(f"{FRONT_DOOR}?error={reason}", status_code=302)


@router.get("/auth/callback")
def callback(request: Request, code: str | None = None, state: str | None = None,
             error: str | None = None, db=Depends(get_db)):
    client_id, client_secret, origin = _configured()
    if error or not code or not state:
        return _refuse("cancelled", f"google returned error={error!r} code={bool(code)}")

    flow = session.unseal(request.cookies.get(FLOW_COOKIE))
    if not flow or not secrets.compare_digest(state, str(flow.get("state", ""))):
        # the sign-in this callback claims to finish is not one we started
        return _refuse("expired", "state did not match the sign-in cookie, or it had expired")

    try:
        token_response = requests.post(GOOGLE_TOKEN_URL, timeout=10, data={
            "code": code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": f"{origin}/auth/callback",
            "grant_type": "authorization_code",
        })
        token_response.raise_for_status()
        id_token_value = token_response.json().get("id_token")
        if not id_token_value:
            return _refuse("failed", "token response carried no id_token")

        from google.auth.transport import requests as google_requests
        from google.oauth2 import id_token as google_id_token
        claims = google_id_token.verify_oauth2_token(
            id_token_value, google_requests.Request(), client_id)
    except Exception:
        log.exception("token exchange or id_token verification failed")
        return _refuse("failed", "token exchange or verification failed")

    if not secrets.compare_digest(str(claims.get("nonce", "")), str(flow.get("nonce", ""))):
        return _refuse("expired", "nonce did not match the sign-in it claims to finish")

    email = (claims.get("email") or "").strip().lower()
    if not claims.get("email_verified") or not email.endswith(f"@{WORKSPACE_DOMAIN}"):
        # The one refusal a person needs to understand, because it is the one
        # they can act on: they used the wrong account.
        record_audit(db, email or "unknown", "SIGN_IN_REFUSED", "auth.app_user", email or "unknown",
                     {"reason": "not a verified Zennify address"})
        return _refuse("not_zennify", f"refused {email!r}: not a verified @{WORKSPACE_DOMAIN} address")

    response = RedirectResponse(_safe_next(flow.get("next")), status_code=302)
    response.set_cookie(session.COOKIE_NAME, session.issue(email),
                        max_age=session.MAX_AGE_SECONDS, **_cookie_kwargs())
    response.delete_cookie(FLOW_COOKIE, path="/")
    record_audit(db, email, "SIGN_IN", "auth.app_user", email, {"method": "google-oauth"})
    return response


@router.get("/auth/logout")
def logout():
    """Ends this application's session and nothing else.

    Not Google's: the person is still signed in to their Google account, which
    they are using elsewhere and which is not ours to end. What this guarantees
    is that the next visit to this application has no session, so it goes back
    through Google and Google asks which address to use.

    The response is no-store because it is the last page of an authenticated
    session: a cached redirect here would be a sign-out that sometimes does not
    happen.
    """
    response = RedirectResponse(FRONT_DOOR, status_code=302,
                                headers={"Cache-Control": "no-store"})
    response.delete_cookie(session.COOKIE_NAME, path="/")
    response.delete_cookie(FLOW_COOKIE, path="/")
    return response
