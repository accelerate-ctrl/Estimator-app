"""The workspace owner (ESTIMATOR_OWNER_EMAIL).

Two powers sit above the Administrator, and both are configuration rather than
data: an Administrator can reach every row of auth.* through this application,
so an owner flag stored there would be exactly as removable as the powers it is
meant to protect.

  * The owner's ADMIN cannot be revoked and their account cannot be
    deactivated — and whatever is done to those rows directly, the next request
    the owner makes puts them back.
  * Deleting an account outright is the owner's alone, and only for an account
    that holds no estimates and no library proposals.
"""
import pytest
from conftest import grant

OWNER = "owner@zennify.com"


@pytest.fixture
def owned(monkeypatch):
    """This deployment has an owner."""
    monkeypatch.setenv("ESTIMATOR_OWNER_EMAIL", OWNER.upper())   # case is not the point
    return {"X-Dev-User": OWNER}


def other_admin(conn):
    grant(conn, "second.admin@zennify.com", "ADMIN")
    return {"X-Dev-User": "second.admin@zennify.com"}


def test_no_owner_configured_changes_nothing(client, conn, monkeypatch):
    monkeypatch.delenv("ESTIMATOR_OWNER_EMAIL", raising=False)
    grant(conn, "admin@zennify.com", "ADMIN")
    me = client.get("/api/me", headers={"X-Dev-User": "admin@zennify.com"}).json()
    assert me["is_owner"] is False


def test_the_owner_is_an_administrator_without_anyone_granting_it(client, conn, owned):
    me = client.get("/api/me", headers=owned).json()
    assert me["is_owner"] is True and "ADMIN" in me["roles"]
    # and the grant is real, recorded against configuration rather than a person
    row = conn.execute(
        "SELECT granted_by FROM auth.user_role WHERE user_id = %s AND role_code = 'ADMIN'", (OWNER,)).fetchone()
    assert row["granted_by"] == "configuration"


def test_an_administrator_cannot_revoke_the_owners_admin(client, conn, owned):
    client.get("/api/me", headers=owned)                      # the owner exists
    headers = other_admin(conn)
    refused = client.delete(f"/api/admin/users/{OWNER}/roles/ADMIN", headers=headers)
    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "OWNER_PROTECTED"
    assert "ADMIN" in client.get("/api/me", headers=owned).json()["roles"]


def test_an_administrator_cannot_deactivate_the_owner(client, conn, owned):
    client.get("/api/me", headers=owned)
    headers = other_admin(conn)
    refused = client.post(f"/api/admin/users/{OWNER}/active", headers=headers, json={"is_active": False})
    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "OWNER_PROTECTED"


def test_the_owner_recovers_from_a_change_made_directly_in_the_database(client, conn, owned):
    client.get("/api/me", headers=owned)
    # the worst case the guards above do not cover: someone with database access
    conn.execute("DELETE FROM auth.user_role WHERE user_id = %s AND role_code = 'ADMIN'", (OWNER,))
    conn.execute("UPDATE auth.app_user SET is_active = false WHERE user_id = %s", (OWNER,))
    me = client.get("/api/me", headers=owned)
    assert me.status_code == 200
    assert "ADMIN" in me.json()["roles"]
    assert conn.execute("SELECT is_active FROM auth.app_user WHERE user_id = %s", (OWNER,)).fetchone()["is_active"]
    actions = [r["action"] for r in conn.execute(
        "SELECT action FROM audit.audit_event WHERE entity_id LIKE %s", (f"{OWNER}%",)).fetchall()]
    assert "OWNER_ADMIN_RESTORED" in actions and "OWNER_REACTIVATED" in actions


def test_the_access_list_says_who_the_owner_is(client, conn, owned):
    client.get("/api/me", headers=owned)
    people = {u["email"]: u for u in client.get("/api/admin/users", headers=owned).json()["users"]}
    assert people[OWNER]["is_owner"] is True
    assert all(not u["is_owner"] for e, u in people.items() if e != OWNER)


def test_only_the_owner_may_delete_an_account(client, conn, owned):
    client.get("/api/me", headers=owned)
    headers = other_admin(conn)
    client.post("/api/admin/users", headers=headers, json={"email": "typo@zennify.com"})
    refused = client.delete("/api/admin/users/typo@zennify.com", headers=headers)
    assert refused.status_code == 403
    assert refused.json()["detail"]["code"] == "OWNER_ONLY"


def test_the_owner_deletes_an_account_registered_by_mistake(client, conn, owned):
    client.post("/api/admin/users", headers=owned, json={"email": "Typo@zennify.com"})
    client.post("/api/admin/users/typo@zennify.com/roles", headers=owned, json={"role_code": "ESTIMATOR"})
    gone = client.delete("/api/admin/users/typo@zennify.com", headers=owned)
    assert gone.status_code == 200 and gone.json()["deleted"] is True
    assert conn.execute("SELECT 1 FROM auth.app_user WHERE user_id = 'typo@zennify.com'").fetchone() is None
    assert conn.execute("SELECT 1 FROM auth.user_role WHERE user_id = 'typo@zennify.com'").fetchone() is None
    # the ledger keeps what happened, including the address that no longer exists
    assert conn.execute(
        "SELECT 1 FROM audit.audit_event WHERE action = 'DELETE_USER' AND entity_id = 'typo@zennify.com'"
    ).fetchone() is not None


def test_an_account_with_an_estimate_is_deactivated_not_deleted(client, conn, owned):
    grant(conn, "worker@zennify.com", "ESTIMATOR")
    made = client.post("/api/estimates", headers={"X-Dev-User": "worker@zennify.com"},
                       json={"estimate_name": "theirs", "client_name": None})
    assert made.status_code == 201
    refused = client.delete("/api/admin/users/worker@zennify.com", headers=owned)
    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "ACCOUNT_HAS_WORK"
    assert "estimate(s)" in refused.json()["detail"]["rule"]
    assert conn.execute("SELECT 1 FROM auth.app_user WHERE user_id = 'worker@zennify.com'").fetchone() is not None


def test_the_owner_cannot_delete_the_owner_or_themselves(client, conn, owned):
    client.get("/api/me", headers=owned)
    mine = client.delete(f"/api/admin/users/{OWNER}", headers=owned)
    assert mine.status_code == 409 and mine.json()["detail"]["code"] == "OWNER_PROTECTED"


# ---- several owners (product owner, 2026-10-05; PLAN.md §30) -------------------
# ESTIMATOR_OWNER_EMAIL takes one address or several, comma-separated. Every
# address listed is an owner in full: protected from Administrators, able to
# delete an account registered by mistake, and reading everyone's estimates in
# the Admin Console.

FIRST, SECOND, THIRD = "first.owner@zennify.com", "second.owner@zennify.com", "third.owner@zennify.com"


@pytest.fixture
def three_owners(monkeypatch):
    # spacing, case and a trailing comma are how a person types a list
    monkeypatch.setenv("ESTIMATOR_OWNER_EMAIL", f"{FIRST}, Second.Owner@Zennify.com ,{THIRD},")
    return [{"X-Dev-User": a} for a in (FIRST, SECOND, THIRD)]


def test_the_setting_reads_as_a_list():
    import os
    from app import config
    before = os.environ.get("ESTIMATOR_OWNER_EMAIL")
    try:
        os.environ["ESTIMATOR_OWNER_EMAIL"] = f" {FIRST} ,{SECOND.upper()},,{FIRST}"
        assert config.owner_emails() == (FIRST, SECOND)        # trimmed, lowered, de-duplicated, blanks ignored
        os.environ["ESTIMATOR_OWNER_EMAIL"] = FIRST                # one address still works as it always did
        assert config.owner_emails() == (FIRST,)
        os.environ["ESTIMATOR_OWNER_EMAIL"] = " , "
        assert config.owner_emails() == ()
    finally:
        if before is None:
            os.environ.pop("ESTIMATOR_OWNER_EMAIL", None)
        else:
            os.environ["ESTIMATOR_OWNER_EMAIL"] = before


def test_every_listed_address_is_an_owner_and_an_administrator(client, conn, three_owners):
    for headers in three_owners:
        me = client.get("/api/me", headers=headers).json()
        assert me["is_owner"] is True and "ADMIN" in me["roles"], me
    grant(conn, "not.listed@zennify.com", "ADMIN")
    assert client.get("/api/me", headers={"X-Dev-User": "not.listed@zennify.com"}).json()["is_owner"] is False
    people = {u["email"]: u["is_owner"] for u in client.get("/api/admin/users", headers=three_owners[0]).json()["users"]}
    assert people[FIRST] and people[SECOND] and people[THIRD] and not people["not.listed@zennify.com"]


def test_every_owner_reads_everyones_estimates_and_an_administrator_does_not(client, conn, three_owners):
    for headers in three_owners:
        assert client.get("/api/admin/estimates", headers=headers).status_code == 200, headers
    grant(conn, "not.listed@zennify.com", "ADMIN")
    refused = client.get("/api/admin/estimates", headers={"X-Dev-User": "not.listed@zennify.com"})
    assert refused.status_code == 403 and refused.json()["detail"]["code"] == "OWNER_ONLY"


def test_every_owner_is_protected_from_administrators_and_from_each_other(client, conn, three_owners):
    for headers in three_owners:
        client.get("/api/me", headers=headers)
    admin = other_admin(conn)
    for address in (FIRST, SECOND, THIRD):
        r = client.delete(f"/api/admin/users/{address}/roles/ADMIN", headers=admin)
        assert r.status_code == 409 and r.json()["detail"]["code"] == "OWNER_PROTECTED", address
    # one owner cannot remove another either: the list is the deployment's to change
    for r in (client.post(f"/api/admin/users/{SECOND}/active", headers=three_owners[0], json={"is_active": False}),
              client.delete(f"/api/admin/users/{THIRD}", headers=three_owners[0])):
        assert r.status_code == 409 and r.json()["detail"]["code"] == "OWNER_PROTECTED", r.text
