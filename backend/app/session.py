"""The session this application issues, and the only thing that proves identity
in oauth mode.

A signed cookie, not a stored session: there is no server-side table to keep,
nothing to replicate between Cloud Run instances, and nothing to clean up. The
cost of that choice is that a cookie cannot be revoked one at a time — rotating
ESTIMATOR_SESSION_SECRET ends every session at once, which is the blunt
instrument available and is stated here rather than discovered later.

The value is `<payload>.<signature>`:

  payload    base64url of compact JSON — the address and an expiry, nothing more
  signature  HMAC-SHA256 of the payload bytes under the session secret

Compared with hmac.compare_digest, so a wrong signature takes the same time as a
right one. Everything about the format is deliberate:

  * the expiry is INSIDE the signed payload, not only in the cookie's Max-Age.
    A cookie's own expiry is a request from the server to the browser; a browser
    that ignores it would otherwise hold a session for ever.
  * there is no role, no display name and no user id in the payload. Roles are
    read from the database on every request, so a role revoked at 10:00 is gone
    at 10:00 and not when a cookie happens to expire.
  * the address is re-checked against @zennify.com on every request by
    identity.current_user. A signed cookie proves this application issued it; it
    does not prove the account is still one we admit.
"""
import base64
import hmac
import json
import time
from hashlib import sha256

from . import config

COOKIE_NAME = "estimator_session"
# Long enough not to interrupt a day's estimating, short enough that a laptop
# left open is not an open door for a week.
MAX_AGE_SECONDS = 12 * 60 * 60


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _unb64(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _sign(payload: str, secret: str) -> str:
    return _b64(hmac.new(secret.encode(), payload.encode(), sha256).digest())


def seal(claims: dict, ttl_seconds: int, *, now: float | None = None) -> str:
    """Sign a small dictionary with an expiry inside it. Used for the session and
    for the short-lived cookie that carries a sign-in across the round trip to
    Google — the same guarantee is wanted in both places, so it is the same code."""
    secret = config.session_secret()
    if not secret:
        raise RuntimeError("ESTIMATOR_SESSION_SECRET must be set to sign anything")
    issued = int(now if now is not None else time.time())
    payload = _b64(json.dumps({**claims, "exp": issued + ttl_seconds},
                              separators=(",", ":"), sort_keys=True).encode())
    return f"{payload}.{_sign(payload, secret)}"


def unseal(cookie: str | None, *, now: float | None = None) -> dict | None:
    """What this cookie carries, or None for anything that is not currently valid
    and signed by this application. Every failure is the same answer: a caller
    learns whether it holds a good cookie, never which part of it was wrong."""
    secret = config.session_secret()
    if not cookie or not secret or cookie.count(".") != 1:
        return None
    payload, signature = cookie.split(".", 1)
    if not hmac.compare_digest(signature, _sign(payload, secret)):
        return None
    try:
        claims = json.loads(_unb64(payload))
    except Exception:
        return None
    if not isinstance(claims, dict) or not isinstance(claims.get("exp"), int):
        return None
    if claims["exp"] <= int(now if now is not None else time.time()):
        return None
    return claims


def issue(email: str, *, now: float | None = None) -> str:
    return seal({"email": email}, MAX_AGE_SECONDS, now=now)


def read(cookie: str | None, *, now: float | None = None) -> str | None:
    """The address this session carries, or None.

    A blob carrying `typ` is refused however well signed it is. seal() is used
    for more than this cookie now — app/mcp/tokens.py mints connector access
    and refresh tokens with the same key — and a signature alone does not say
    what a blob was minted FOR. Without this check a connector access token
    pasted into the session cookie would sign its bearer in, which is exactly
    the confusion the `typ` claim exists to prevent. The session is the one
    thing that carries no purpose, so the absence of `typ` is its purpose."""
    claims = unseal(cookie, now=now)
    if claims is None or "typ" in claims:
        return None
    email = claims.get("email")
    return email if isinstance(email, str) else None
