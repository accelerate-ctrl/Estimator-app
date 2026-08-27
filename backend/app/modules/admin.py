"""Access administration — the Administrator's own screen (PRD-NFR-003,
TRD-SEC-002: roles are assigned in the application, not by hand in the
database).

Identity itself comes from the Identity-Aware Proxy; this module governs only
what a signed-in Zennify account may do inside the application. Every change
is audited like any other mutation, and an Administrator cannot remove the
last active Administrator — that would lock the workspace out of its own
access control.
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..db import get_db
from ..events import record_audit
from ..identity import GOVERNED, User, require_roles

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
    return db.execute(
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
