"""Identity from Identity-Aware Proxy, with the local development stub.

Deployed (auth_mode "oauth"): the session cookie this application issued after
signing the person in with Google, verified by its HMAC and its own expiry
(app/session.py, app/modules/auth.py). Nothing else on the request is
identity — a cookie that this application did not sign is not a session.

Also supported (auth_mode "iap"): the signed x-goog-iap-jwt-assertion header,
verified against Google's IAP public keys and the configured audience — the
plain X-Goog-* headers are spoofable by anything that reaches the service
without passing through the proxy, so they are never trusted on their own
(TRD-SEC-001/002). Kept working so a deployment can be put back on the proxy
without a code change.

Local (auth_mode "stub", only when ESTIMATOR_ENV=local): the same identity
headers are accepted unverified, plus X-Dev-User as a shorthand — the identity
contract is identical, there is no mock sign-in.

Identity is keyed on the e-mail address (lowercased): it is the workspace
invariant, auth.app_user enforces its uniqueness and the @zennify.com domain,
and a single key rules out the same person arriving under two identities.
Every request upserts the user record and reads its roles (flow F01); role
assignment itself is an Administrator action.
"""
import logging
from dataclasses import dataclass, field

from fastapi import Depends, HTTPException, Request

from . import config
from .db import get_db
from .events import record_audit

IAP_JWT_HEADER = "x-goog-iap-jwt-assertion"
IAP_EMAIL_HEADER = "x-goog-authenticated-user-email"
DEV_HEADER = "x-dev-user"
IAP_CERTS_URL = "https://www.gstatic.com/iap/verify/public_key"

_NOT_AUTHENTICATED = HTTPException(
    status_code=401,
    detail={"code": "NOT_AUTHENTICATED", "rule": "Sign in with your Zennify Google Workspace account."},
)


@dataclass
class User:
    user_id: str
    email: str
    display_name: str | None = None
    roles: set[str] = field(default_factory=set)
    is_owner: bool = False


def is_owner(email: str) -> bool:
    """Is this address the workspace's owner (config.ESTIMATOR_OWNER_EMAIL)?

    Configuration, not a column: an Administrator can reach auth.user_role and
    auth.app_user through this application, so an owner flag stored there would
    be exactly as removable as the powers it protects. Changing this one takes
    a deployment.
    """
    owner = config.owner_email()
    return owner is not None and email.strip().lower() == owner


def _strip_iap_prefix(value: str) -> str:
    # IAP asserts values as "accounts.google.com:<subject>"
    return value.split(":", 1)[1] if ":" in value else value


def _email_from_verified_assertion(request: Request) -> str:
    assertion = request.headers.get(IAP_JWT_HEADER)
    if not assertion:
        raise _NOT_AUTHENTICATED
    audience = config.iap_audience()
    if not audience:
        raise HTTPException(
            status_code=500,
            detail={"code": "IAP_NOT_CONFIGURED", "rule": "ESTIMATOR_IAP_AUDIENCE must be set in iap auth mode."},
        )
    from google.auth.transport import requests as google_requests
    from google.oauth2 import id_token

    try:
        claims = id_token.verify_token(
            assertion, google_requests.Request(), audience=audience, certs_url=IAP_CERTS_URL
        )
    except Exception:
        # the client still gets a bare 401, but the reason must reach the logs:
        # a swallowed cause here reduces every sign-in failure to guesswork
        logging.getLogger("estimator.identity").exception(
            "IAP assertion rejected (audience=%r)", audience
        )
        raise _NOT_AUTHENTICATED
    email = claims.get("email")
    if not email:
        raise _NOT_AUTHENTICATED
    return email


def _email_from_stub_headers(request: Request) -> str:
    email = request.headers.get(IAP_EMAIL_HEADER) or request.headers.get(DEV_HEADER)
    if not email:
        raise _NOT_AUTHENTICATED
    return _strip_iap_prefix(email)


def _email_from_session_cookie(request: Request) -> str:
    from . import session as app_session
    email = app_session.read(request.cookies.get(app_session.COOKIE_NAME))
    if not email:
        raise _NOT_AUTHENTICATED
    return email


def _asserted_email(request: Request) -> str:
    """Who this request says it is, according to the configured mode.

    THE STUB IS GATED HERE, not only in Terraform. Three docstrings — this
    module's, and two in config.py — have always said the development stub is
    reachable only when ESTIMATOR_ENV is "local". Until v1.21.2 nothing
    implemented it: the branch below was a bare `else`, so any ESTIMATOR_AUTH_MODE
    that was not exactly "oauth" or "iap" trusted the X-Dev-User header, in any
    environment. config.auth_mode() now refuses an unrecognised value, which
    closes the accidental route in; this closes the deliberate one, so a
    hand-set ESTIMATOR_AUTH_MODE=stub on a deployed service is refused too.
    Terraform validating the variable (infra/modules/estimator/variables.tf) is
    a second lock on the same door, not the only one."""
    mode = config.auth_mode()
    if mode == "oauth":
        email = _email_from_session_cookie(request)
    elif mode == "iap":
        email = _email_from_verified_assertion(request)
    elif mode == "stub":
        if config.env() != "local":
            logging.getLogger("estimator.identity").error(
                "refusing the development identity stub: ESTIMATOR_AUTH_MODE=stub with "
                "ESTIMATOR_ENV=%s. The stub trusts an unverified header and is only ever "
                "available locally.", config.env())
            raise _NOT_AUTHENTICATED
        email = _email_from_stub_headers(request)
    else:  # pragma: no cover — config.auth_mode() refuses anything else
        raise _NOT_AUTHENTICATED
    return email.strip().lower()


def current_user(request: Request, db=Depends(get_db)) -> User:
    email = _asserted_email(request)
    if not email.endswith("@zennify.com"):
        raise HTTPException(
            status_code=403,
            detail={"code": "EMAIL_NOT_ZENNIFY", "rule": "This workspace is restricted to Zennify accounts."},
        )
    # a known account is a read; only the first sight of an address writes —
    # an upsert on every request was a write per GET and row churn for nothing
    row = db.execute(
        "SELECT user_id, email, display_name, is_active FROM auth.app_user WHERE user_id = %s", (email,)
    ).fetchone()
    if row is None:
        row = db.execute(
            """
            INSERT INTO auth.app_user (user_id, email)
            VALUES (%(email)s, %(email)s)
            ON CONFLICT (user_id) DO UPDATE SET email = EXCLUDED.email
            RETURNING user_id, email, display_name, is_active
            """,
            {"email": email},
        ).fetchone()
    owner = is_owner(email)
    # The owner's standing is restored on every request rather than merely
    # defended at the endpoints: whatever an Administrator managed to do to
    # this account — revoke ADMIN, deactivate it, or reach the table another
    # way — it is undone the next time the owner is seen.
    if owner:
        if not row["is_active"]:
            row = db.execute(
                "UPDATE auth.app_user SET is_active = true WHERE user_id = %s "
                "RETURNING user_id, email, display_name, is_active",
                (email,),
            ).fetchone()
            record_audit(db, email, "OWNER_REACTIVATED", "auth.app_user", email,
                         {"reason": "the configured owner cannot be deactivated"})
        granted = db.execute(
            "INSERT INTO auth.user_role (user_id, role_code, granted_by) VALUES (%s, 'ADMIN', 'configuration') "
            "ON CONFLICT (user_id, role_code) DO NOTHING RETURNING role_code",
            (email,),
        ).fetchone()
        if granted:
            record_audit(db, email, "OWNER_ADMIN_RESTORED", "auth.user_role", f"{email}:ADMIN",
                         {"reason": "ESTIMATOR_OWNER_EMAIL names this account"})
    elif not row["is_active"]:
        raise HTTPException(
            status_code=403,
            detail={"code": "USER_INACTIVE", "rule": "This account has been deactivated."},
        )
    roles = {
        r["role_code"]
        for r in db.execute(
            "SELECT role_code FROM auth.user_role WHERE user_id = %s", (email,)
        ).fetchall()
    }
    if owner:
        roles.add("ADMIN")
    return User(user_id=row["user_id"], email=row["email"], display_name=row["display_name"],
                roles=roles, is_owner=owner)


def require_owner(user: User = Depends(current_user)) -> User:
    """Only the workspace owner. Used for the one irreversible act in the
    access layer — deleting an account outright — and for reading everyone's
    estimates, which is the owner's alone and only in the Admin Console
    (PLAN.md §28)."""
    if not user.is_owner:
        raise HTTPException(status_code=403, detail={
            "code": "OWNER_ONLY",
            "rule": "Only the workspace owner may do this."})
    return user


# The admin layer is the Administrator's. Every governed surface — the two
# mapping reviews, the shared library, Data Quality, Reference Synchronisation,
# Audit and Access administration — is gated on this one role, granted per
# account by an Administrator (or, for the first one, by the bootstrap script).
# The finer role codes stay in auth.app_role and are recorded on accounts; they
# are the vocabulary for delegating parts of the layer in version 2, and they do
# not open anything on their own today.
GOVERNED = ("ADMIN",)


def require_roles(*codes: str):
    allowed = set(codes)

    def check(user: User = Depends(current_user)) -> User:
        if not (user.roles & allowed):
            raise HTTPException(
                status_code=403,
                detail={"code": "FORBIDDEN", "rule": "Your roles do not permit this action."},
            )
        return user

    # what this dependency asks for, readable without calling it: the connector lists a person the tools whose
    # routes they may use (app/mcp/server.py), and reads the requirement from here, the one place it is stated
    check.required_roles = frozenset(allowed)
    return check
