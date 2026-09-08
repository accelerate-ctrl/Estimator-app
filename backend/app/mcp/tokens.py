"""What a bearer token is on this service, and why it is not a session.

Everything the connector needs to remember between requests is sealed into the
token itself with app/session.py's HMAC — the same signing this application
already uses for its browser session. Nothing is stored: there is no client
table, no code table and no token table, so there is nothing to replicate
between Cloud Run instances and nothing to clean up.

THE ONE THING THAT MAKES THAT SAFE. A sealed blob proves only that this
application signed it, so without a stated purpose an access token would also
be a valid sign-in cookie, and a sign-in cookie would be a valid bearer token.
Every blob minted here therefore carries `typ`, it is checked on the way back
in, and session.read now refuses any blob that carries one at all. The two
credential systems cannot be confused in either direction, and the test suite
asserts both halves.

The costs, stated rather than discovered:

  * a token cannot be revoked one at a time. Rotating ESTIMATOR_SESSION_SECRET
    ends every connector authorisation AND every browser session at once. That
    is the same blunt instrument app/session.py already documents, and it is
    the price of storing nothing.
  * a client registration is a signed blob rather than a row, so registrations
    cannot be listed. What CAN be listed is what they did: every tool call that
    writes goes through the API and lands in audit.audit_event under the
    person's own address.
"""
from .. import session

# Purposes. Short strings because they are signed on every request.
CLIENT = "mcp_client"   # a registered OAuth client; carries its redirect URIs
AUTHREQ = "mcp_authreq"  # a validated /authorize request, held across the consent page
CODE = "mcp_code"       # a one-shot authorisation code
ACCESS = "mcp_at"       # a bearer token for /mcp
REFRESH = "mcp_rt"      # exchanged for a new access token

# A registration outlives any one authorisation: re-registering on every
# connect would be normal but noisy, and the blob carries no authority of its
# own — it names redirect URIs, and nothing else.
CLIENT_TTL = 365 * 24 * 60 * 60
# Long enough to sign in and read the consent page; short enough to be useless
# if it leaks out of a browser's history.
AUTHREQ_TTL = 10 * 60
# RFC 6749 says a code should be short-lived and single use. It cannot be made
# single use without storing it, so it is made very short instead, and it is
# bound to the client, the redirect URI and the PKCE challenge.
CODE_TTL = 60
ACCESS_TTL = 12 * 60 * 60
REFRESH_TTL = 30 * 24 * 60 * 60


def mint(typ: str, claims: dict, ttl: int) -> str:
    return session.seal({**claims, "typ": typ}, ttl)


def read(typ: str, blob: str | None) -> dict | None:
    """The claims this blob carries, if it is currently valid, signed by this
    application AND minted for exactly this purpose. Otherwise None — one answer
    for every kind of failure, so a caller learns whether it holds a good token
    and never which part of it was wrong."""
    claims = session.unseal(blob)
    if not claims or claims.get("typ") != typ:
        return None
    return claims
