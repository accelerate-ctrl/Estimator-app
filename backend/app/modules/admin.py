"""Access administration — the Administrator's own screen (PRD-NFR-003,
TRD-SEC-002: roles are assigned in the application, not by hand in the
database).

Identity itself comes from the Identity-Aware Proxy; this module governs only
what a signed-in Zennify account may do inside the application. Every change
is audited like any other mutation, and an Administrator cannot remove the
last active Administrator — that would lock the workspace out of its own
access control.

Two powers sit above the Administrator, both belonging to the workspace owner
named by ESTIMATOR_OWNER_EMAIL (configuration, so no one who signs in can
change it):

  * The owner's ADMIN role cannot be revoked and their account cannot be
    deactivated. identity.current_user restores both on every request, so the
    protection does not depend on this module catching every route.
  * Deleting an account outright is the owner's alone, and only for an account
    that owns nothing — an address registered by mistake. An account with
    estimates or library proposals behind it is deactivated, never deleted:
    removing it would leave that work naming an owner who no longer exists.
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..db import get_db
from ..events import record_audit
from ..identity import GOVERNED, User, is_owner, require_owner, require_roles

router = APIRouter(tags=["admin"])

ADMINS = GOVERNED


class UserBody(BaseModel):
    email: str = Field(min_length=3)
    display_name: str | None = None


class RoleBody(BaseModel):
    role_code: str


class ActiveBody(BaseModel):
    is_active: bool


def _normalise(email: str) -> str:
    address = email.strip().lower()
    if not address.endswith("@zennify.com"):
        raise HTTPException(status_code=422, detail={
            "code": "EMAIL_NOT_ZENNIFY",
            "rule": "This workspace is restricted to Zennify accounts; the address must end @zennify.com."})
    return address


def _people(db):
    rows = db.execute(
        """
        SELECT u.user_id, u.email, u.display_name, u.is_active, u.created_at,
               coalesce(array_agg(r.role_code ORDER BY r.role_code)
                        FILTER (WHERE r.role_code IS NOT NULL), '{}') AS roles
          FROM auth.app_user u
          LEFT JOIN auth.user_role r ON r.user_id = u.user_id
         GROUP BY u.user_id, u.email, u.display_name, u.is_active, u.created_at
         ORDER BY u.email
        """
    ).fetchall()
    return [{**r, "is_owner": is_owner(r["user_id"])} for r in rows]


def _refuse_touching_the_owner(address: str, what: str) -> None:
    if is_owner(address):
        raise HTTPException(status_code=409, detail={
            "code": "OWNER_PROTECTED",
            "rule": f"{address} is the workspace owner; {what} is not something an Administrator can do."})


def _active_admins(db) -> list[str]:
    return [r["user_id"] for r in db.execute(
        """
        SELECT u.user_id FROM auth.user_role r
          JOIN auth.app_user u ON u.user_id = r.user_id AND u.is_active
         WHERE r.role_code = 'ADMIN'
        """
    ).fetchall()]


@router.get("/admin/roles")
def list_roles(db=Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    """The role vocabulary, from the database — never a list in the interface."""
    return {"roles": db.execute("SELECT role_code, description FROM auth.app_role ORDER BY role_code").fetchall()}


@router.get("/admin/users")
def list_users(db=Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    return {"users": _people(db)}


@router.post("/admin/users", status_code=201)
def add_user(body: UserBody, db=Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    """Register an account before its first sign-in so its roles are ready.
    Signing in registers the account too; this is idempotent either way."""
    address = _normalise(body.email)
    row = db.execute(
        """
        INSERT INTO auth.app_user (user_id, email, display_name)
        VALUES (%(a)s, %(a)s, %(d)s)
        ON CONFLICT (user_id) DO UPDATE
           SET display_name = coalesce(EXCLUDED.display_name, auth.app_user.display_name)
        RETURNING user_id, email, display_name, is_active
        """,
        {"a": address, "d": body.display_name},
    ).fetchone()
    record_audit(db, user.user_id, "ADD_USER", "auth.app_user", address, {"display_name": body.display_name})
    return row


@router.post("/admin/users/{user_id}/roles", status_code=201)
def grant_role(user_id: str, body: RoleBody, db=Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    address = _normalise(user_id)
    if db.execute("SELECT 1 FROM auth.app_user WHERE user_id = %s", (address,)).fetchone() is None:
        raise HTTPException(status_code=404, detail={
            "code": "USER_NOT_FOUND", "rule": "Register the account before granting it a role."})
    if db.execute("SELECT 1 FROM auth.app_role WHERE role_code = %s", (body.role_code,)).fetchone() is None:
        raise HTTPException(status_code=422, detail={
            "code": "UNKNOWN_ROLE", "rule": f"'{body.role_code}' is not one of the application's roles."})
    db.execute(
        """
        INSERT INTO auth.user_role (user_id, role_code, granted_by) VALUES (%s, %s, %s)
        ON CONFLICT (user_id, role_code) DO NOTHING
        """,
        (address, body.role_code, user.user_id),
    )
    record_audit(db, user.user_id, "GRANT_ROLE", "auth.user_role", f"{address}:{body.role_code}", None)
    return {"user_id": address, "role_code": body.role_code}


@router.delete("/admin/users/{user_id}/roles/{role_code}")
def revoke_role(user_id: str, role_code: str, db=Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    address = _normalise(user_id)
    if role_code == "ADMIN":
        _refuse_touching_the_owner(address, "removing their Administrator role")
    if role_code == "ADMIN" and _active_admins(db) == [address]:
        raise HTTPException(status_code=409, detail={
            "code": "LAST_ADMIN",
            "rule": "This is the last active Administrator; grant the role to someone else first."})
    db.execute("DELETE FROM auth.user_role WHERE user_id = %s AND role_code = %s", (address, role_code))
    record_audit(db, user.user_id, "REVOKE_ROLE", "auth.user_role", f"{address}:{role_code}", None)
    return {"user_id": address, "role_code": role_code, "revoked": True}


@router.post("/admin/users/{user_id}/active")
def set_active(user_id: str, body: ActiveBody, db=Depends(get_db), user: User = Depends(require_roles(*ADMINS))):
    address = _normalise(user_id)
    if not body.is_active:
        _refuse_touching_the_owner(address, "deactivating their account")
    if not body.is_active and _active_admins(db) == [address]:
        raise HTTPException(status_code=409, detail={
            "code": "LAST_ADMIN",
            "rule": "This is the last active Administrator; grant the role to someone else first."})
    row = db.execute(
        "UPDATE auth.app_user SET is_active = %s WHERE user_id = %s RETURNING user_id, email, is_active",
        (body.is_active, address),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail={"code": "USER_NOT_FOUND", "rule": "No such account."})
    record_audit(db, user.user_id, "SET_USER_ACTIVE", "auth.app_user", address, {"is_active": body.is_active})
    return row


@router.delete("/admin/users/{user_id}")
def delete_user(user_id: str, db=Depends(get_db), user: User = Depends(require_owner)):
    """Remove an account outright — an address registered by mistake.

    The owner's alone, and refused for an account with work behind it. An
    estimate names its owner and a candidate names its proposer in plain text,
    with no foreign key to stop this: deleting the account would leave those
    rows pointing at an address the workspace can no longer explain. Where that
    is the case the account is deactivated instead, which is what deactivation
    is for. The audit trail keeps the deleted address either way — it records
    what happened, not who currently exists.
    """
    address = _normalise(user_id)
    _refuse_touching_the_owner(address, "deleting their account")
    if address == user.user_id:
        raise HTTPException(status_code=409, detail={
            "code": "CANNOT_DELETE_SELF",
            "rule": "This is your own account; deleting it would end your access to the workspace."})
    if db.execute("SELECT 1 FROM auth.app_user WHERE user_id = %s", (address,)).fetchone() is None:
        raise HTTPException(status_code=404, detail={"code": "USER_NOT_FOUND", "rule": "No such account."})

    estimates = db.execute(
        "SELECT count(*) AS n FROM estimate.estimate WHERE owner_user_id = %s", (address,)).fetchone()["n"]
    proposals = db.execute(
        "SELECT count(*) AS n FROM govern.scope_item_candidate WHERE created_by = %s", (address,)).fetchone()["n"]
    if estimates or proposals:
        held = " and ".join(
            part for part in (
                f"{estimates} estimate(s)" if estimates else "",
                f"{proposals} library proposal(s)" if proposals else "",
            ) if part)
        raise HTTPException(status_code=409, detail={
            "code": "ACCOUNT_HAS_WORK",
            "rule": f"{address} holds {held}; deactivate the account instead — deleting it would leave that "
                    f"work naming an address the workspace no longer has."})

    db.execute("DELETE FROM auth.user_role WHERE user_id = %s", (address,))
    db.execute("DELETE FROM auth.app_user WHERE user_id = %s", (address,))
    record_audit(db, user.user_id, "DELETE_USER", "auth.app_user", address, {"deleted_by_owner": True})
    return {"user_id": address, "deleted": True}
