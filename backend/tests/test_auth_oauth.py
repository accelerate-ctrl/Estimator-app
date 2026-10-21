"""Signing in, which this application now does itself.

The proxy used to own the session, and three things the product owner asked for
were impossible while it did (PLAN.md §12). Owning it makes them ordinary — and
puts the whole authentication surface inside this repository, where it has to be
tested rather than assumed. These are the checks that matter: what proves
identity, what does not, and what a refusal must never leak or allow.
"""
import os
import time
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from app import config, session
from app.main import create_app
from app.modules import auth as auth_module

OAUTH_ENV = {
    "ESTIMATOR_AUTH_MODE": "oauth",
    "ESTIMATOR_OAUTH_CLIENT_ID": "test-client-id.apps.googleusercontent.com",
    "ESTIMATOR_OAUTH_CLIENT_SECRET": "test-client-secret",
    "ESTIMATOR_SESSION_SECRET": "test-session-secret",
    "ESTIMATOR_PUBLIC_URL": "https://estimator-dev.example.com",
}


@pytest.fixture
def oauth(monkeypatch, conn):
    for k, v in OAUTH_ENV.items():
        monkeypatch.setenv(k, v)
    app = create_app()

    def db_override():
        with conn.transaction():
            yield conn

    from app.db import get_db
    app.dependency_overrides[get_db] = db_override
    with TestClient(app, follow_redirects=False) as c:
        yield c


def _start(client) -> tuple[dict, str, str]:
    """Begin a sign-in and return (query params, state, nonce)."""
    r = client.get("/auth/login")
    assert r.status_code == 302
    q = {k: v[0] for k, v in parse_qs(urlparse(r.headers["location"]).query).items()}
    return q, q["state"], q["nonce"]


# ---------------- starting a sign-in ----------------

def test_sign_in_always_asks_which_address(oauth):
    """The reported defect in one assertion: people were landing in the
    application without ever being asked which account to use, because Google
    signs a browser straight in on its single session unless told otherwise."""
    q, _, _ = _start(oauth)
    assert q["prompt"] == "select_account"
    assert q["hd"] == "zennify.com"
    assert q["client_id"] == OAUTH_ENV["ESTIMATOR_OAUTH_CLIENT_ID"]
    assert q["redirect_uri"] == "https://estimator-dev.example.com/auth/callback"
    assert q["response_type"] == "code"
    assert "openid" in q["scope"] and "email" in q["scope"]


def test_the_redirect_origin_comes_from_configuration_not_the_host_header(oauth):
    """A Host header is supplied by whoever is calling. If the redirect_uri were
    built from it, a request could choose where the authorization round trip
    lands — so it is built from ESTIMATOR_PUBLIC_URL and nothing else."""
    q = {k: v[0] for k, v in parse_qs(urlparse(
        oauth.get("/auth/login", headers={"Host": "evil.example"}).headers["location"]
    ).query).items()}
    assert q["redirect_uri"].startswith("https://estimator-dev.example.com/")


def test_state_and_nonce_are_fresh_every_time(oauth):
    _, s1, n1 = _start(oauth)
    _, s2, n2 = _start(oauth)
    assert s1 != s2 and n1 != n2
    assert len(s1) >= 20 and len(n1) >= 20


@pytest.mark.parametrize("target", ["//evil.example", "https://evil.example/x", "javascript:alert(1)"])
def test_an_off_site_next_never_survives_the_round_trip(oauth, target):
    """?next= decides where the browser goes once signed in. Anything that is
    not a path on this site is an open redirect, and a protocol-relative
    "//host" is one a single leading-slash check would miss."""
    oauth.get(f"/auth/login?next={target}")
    flow = session.unseal(oauth.cookies.get(auth_module.FLOW_COOKIE))
    assert flow["next"] == "/app"


def test_a_path_on_this_site_is_kept(oauth):
    oauth.get("/auth/login?next=/app/catalogue")
    assert session.unseal(oauth.cookies.get(auth_module.FLOW_COOKIE))["next"] == "/app/catalogue"


# ---------------- finishing one, and refusing to ----------------

def test_a_callback_we_did_not_start_is_refused(oauth):
    """The CSRF check. Without it anyone could hand a person a callback URL and
    have this application act on a code of their choosing."""
    _start(oauth)
    r = oauth.get("/auth/callback?code=whatever&state=not-the-one-we-issued")
    assert r.status_code == 302
    assert r.headers["location"] == "/welcome?error=expired"
    assert session.COOKIE_NAME not in (r.headers.get("set-cookie") or "")


def test_a_callback_with_no_sign_in_cookie_at_all_is_refused(oauth):
    r = oauth.get("/auth/callback?code=x&state=y")
    assert r.headers["location"] == "/welcome?error=expired"


def test_a_cancelled_sign_in_says_so_and_issues_nothing(oauth):
    _start(oauth)
    r = oauth.get("/auth/callback?error=access_denied")
    assert r.headers["location"] == "/welcome?error=cancelled"
    assert session.COOKIE_NAME not in (r.headers.get("set-cookie") or "")


def test_an_expired_sign_in_cannot_be_finished(oauth, monkeypatch):
    """The sign-in cookie carries its own expiry inside the signature, so a
    browser that keeps it past its life still cannot use it."""
    _start(oauth)
    stale = session.seal({"state": "s", "nonce": "n", "next": "/app"}, 1,
                         now=time.time() - auth_module.FLOW_TTL_SECONDS - 10)
    oauth.cookies.set(auth_module.FLOW_COOKIE, stale)
    assert oauth.get("/auth/callback?code=x&state=s").headers["location"] == "/welcome?error=expired"


def _finish(client, monkeypatch, claims, *, state=None, nonce=None):
    """Drive a callback with the token exchange and Google's verification stubbed:
    what is under test is what this application does with a verified token, not
    Google's cryptography."""
    q, real_state, real_nonce = _start(client)
    monkeypatch.setattr(auth_module.requests, "post", lambda *a, **k: type("R", (), {
        "raise_for_status": lambda self: None,
        "json": lambda self: {"id_token": "stub"},
    })())
    from google.oauth2 import id_token as google_id_token
    monkeypatch.setattr(google_id_token, "verify_oauth2_token",
                        lambda *a, **k: {**claims, "nonce": nonce or real_nonce})
    return client.get(f"/auth/callback?code=code&state={state or real_state}")


def test_a_verified_zennify_address_gets_a_session_and_the_workspace(oauth, monkeypatch):
    r = _finish(oauth, monkeypatch, {"email": "Someone@Zennify.com", "email_verified": True})
    assert r.status_code == 302 and r.headers["location"] == "/app"
    cookie = oauth.cookies.get(session.COOKIE_NAME)
    assert session.read(cookie) == "someone@zennify.com", "the address is stored lowercased"
    # and it is now the thing that proves identity
    assert oauth.get("/api/me").status_code == 200


def test_an_address_outside_zennify_is_refused_and_gets_no_session(oauth, monkeypatch):
    r = _finish(oauth, monkeypatch, {"email": "someone@gmail.com", "email_verified": True})
    assert r.headers["location"] == "/welcome?error=not_zennify"
    assert not oauth.cookies.get(session.COOKIE_NAME)


def test_an_unverified_address_is_refused_even_on_the_right_domain(oauth, monkeypatch):
    """Google reports whether it has verified the address. An unverified one on
    a Workspace domain is not proof of anything."""
    r = _finish(oauth, monkeypatch, {"email": "someone@zennify.com", "email_verified": False})
    assert r.headers["location"] == "/welcome?error=not_zennify"
    assert not oauth.cookies.get(session.COOKIE_NAME)


def test_a_lookalike_domain_is_refused(oauth, monkeypatch):
    r = _finish(oauth, monkeypatch, {"email": "someone@notzennify.com", "email_verified": True})
    assert r.headers["location"] == "/welcome?error=not_zennify"


def test_a_token_for_a_different_sign_in_is_refused(oauth, monkeypatch):
    """The nonce ties the token to the sign-in that asked for it. Without this
    check a token obtained elsewhere for the same client could be replayed."""
    r = _finish(oauth, monkeypatch, {"email": "someone@zennify.com", "email_verified": True},
                nonce="a-nonce-from-somewhere-else")
    assert r.headers["location"] == "/welcome?error=expired"
    assert not oauth.cookies.get(session.COOKIE_NAME)


# ---------------- what the session is, and is not ----------------

def test_only_a_session_this_deployment_signed_is_a_session(oauth, monkeypatch):
    _finish(oauth, monkeypatch, {"email": "someone@zennify.com", "email_verified": True})
    good = oauth.cookies.get(session.COOKIE_NAME)
    assert oauth.get("/api/me").status_code == 200

    # the same payload signed with another key is not this deployment's session
    monkeypatch.setenv("ESTIMATOR_SESSION_SECRET", "a-different-key")
    forged = session.issue("someone@zennify.com")
    monkeypatch.setenv("ESTIMATOR_SESSION_SECRET", OAUTH_ENV["ESTIMATOR_SESSION_SECRET"])
    # the good cookie goes first: set() beside it would send both, and which of two same-named
    # cookies a server reads is the HTTP client's ordering, not what is under test (httpx2 2.16
    # changed it, and the genuine cookie then signed the request in)
    oauth.cookies.clear()
    oauth.cookies.set(session.COOKIE_NAME, forged)
    assert oauth.get("/api/me").status_code == 401

    # and neither is a tampered one
    oauth.cookies.clear()
    oauth.cookies.set(session.COOKIE_NAME, good[:-1] + ("a" if good[-1] != "a" else "b"))
    assert oauth.get("/api/me").status_code == 401


def test_an_expired_session_is_not_a_session(oauth):
    oauth.cookies.set(session.COOKIE_NAME,
                      session.issue("someone@zennify.com", now=time.time() - session.MAX_AGE_SECONDS - 5))
    assert oauth.get("/api/me").status_code == 401


def test_the_identity_headers_the_proxy_used_to_send_are_not_trusted_in_oauth_mode(oauth):
    """They were never trusted on their own under the proxy either. Saying so
    again here matters because the proxy is gone: nothing strips these now."""
    for headers in ({"X-Goog-Authenticated-User-Email": "accounts.google.com:someone@zennify.com"},
                    {"X-Dev-User": "someone@zennify.com"}):
        assert oauth.get("/api/me", headers=headers).status_code == 401


def test_signing_out_ends_this_session_and_lands_on_the_welcome_page(oauth, monkeypatch):
    """The whole point of owning the session: this is a promise this
    application can keep, and it keeps it without asking Google anything."""
    _finish(oauth, monkeypatch, {"email": "someone@zennify.com", "email_verified": True})
    assert oauth.get("/api/me").status_code == 200

    r = oauth.get("/auth/logout")
    assert r.status_code == 302
    assert r.headers["location"] == "/welcome"
    assert r.headers.get("cache-control") == "no-store"
    assert oauth.get("/api/me").status_code == 401, "the session is over, not merely redirected away from"


def test_sign_in_refuses_to_start_when_it_is_not_configured(monkeypatch, conn):
    """A configuration fault is named as one, rather than sending a request
    Google will reject for reasons that name nothing useful."""
    for k in OAUTH_ENV:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("ESTIMATOR_AUTH_MODE", "oauth")
    with TestClient(create_app(), follow_redirects=False) as c:
        r = c.get("/auth/login")
        assert r.status_code == 500
        assert r.json()["detail"]["code"] == "OAUTH_NOT_CONFIGURED"
