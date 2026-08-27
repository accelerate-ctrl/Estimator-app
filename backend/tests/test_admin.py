"""Access administration (PRD-NFR-003, TRD-SEC-002): roles are assigned in the
application by an Administrator, every change is audited, and the workspace
can never be locked out of its own access control."""
from conftest import grant


def admin_headers(conn):
    """One Administrator, and only one — inside the test transaction, so the
    last-Administrator rule is exercised whatever the database already holds."""
    conn.execute("DELETE FROM auth.user_role WHERE role_code = 'ADMIN'")
    grant(conn, "admin@zennify.com", "ADMIN")
    return {"X-Dev-User": "admin@zennify.com"}


def test_only_an_administrator_reaches_the_panel(client, conn, writer):
    assert client.get("/api/admin/users", headers=writer).status_code == 403
    assert client.get("/api/admin/roles", headers=admin_headers(conn)).status_code == 200


def test_the_role_vocabulary_comes_from_the_database(client, conn):
    roles = client.get("/api/admin/roles", headers=admin_headers(conn)).json()["roles"]
    codes = {r["role_code"] for r in roles}
    assert codes == {"ESTIMATOR", "GSIM_STEWARD", "CAPABILITY_MAPPING_REVIEWER", "OFFERING_MAPPING_REVIEWER",
                     "ESTIMATE_APPROVER", "MARGIN_VIEWER", "ADMIN", "AUDITOR"}


def test_grant_and_revoke_a_role_are_audited(client, conn):
    headers = admin_headers(conn)
    client.post("/api/admin/users", headers=headers, json={"email": "New.Person@zennify.com"})
    granted = client.post("/api/admin/users/new.person@zennify.com/roles", headers=headers,
                          json={"role_code": "ESTIMATOR"})
    assert granted.status_code == 201
    people = {u["email"]: u for u in client.get("/api/admin/users", headers=headers).json()["users"]}
    assert "ESTIMATOR" in people["new.person@zennify.com"]["roles"]

    client.delete("/api/admin/users/new.person@zennify.com/roles/ESTIMATOR", headers=headers)
    people = {u["email"]: u for u in client.get("/api/admin/users", headers=headers).json()["users"]}
    assert people["new.person@zennify.com"]["roles"] == []

    actions = [r["action"] for r in conn.execute(
        "SELECT action FROM audit.audit_event WHERE entity IN ('auth.app_user','auth.user_role')").fetchall()]
    assert {"ADD_USER", "GRANT_ROLE", "REVOKE_ROLE"} <= set(actions)


def test_a_non_zennify_address_is_refused(client, conn):
    r = client.post("/api/admin/users", headers=admin_headers(conn), json={"email": "someone@example.com"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "EMAIL_NOT_ZENNIFY"


def test_an_unknown_role_is_refused(client, conn):
    headers = admin_headers(conn)
    client.post("/api/admin/users", headers=headers, json={"email": "person@zennify.com"})
    r = client.post("/api/admin/users/person@zennify.com/roles", headers=headers, json={"role_code": "SUPERUSER"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "UNKNOWN_ROLE"


def test_the_last_administrator_cannot_be_removed(client, conn):
    headers = admin_headers(conn)
    r = client.delete("/api/admin/users/admin@zennify.com/roles/ADMIN", headers=headers)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "LAST_ADMIN"
    r = client.post("/api/admin/users/admin@zennify.com/active", headers=headers, json={"is_active": False})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "LAST_ADMIN"

    # with a second Administrator in place the first may step down
    client.post("/api/admin/users", headers=headers, json={"email": "second@zennify.com"})
    client.post("/api/admin/users/second@zennify.com/roles", headers=headers, json={"role_code": "ADMIN"})
    assert client.delete("/api/admin/users/admin@zennify.com/roles/ADMIN", headers=headers).status_code == 200


def test_a_deactivated_account_is_refused_at_the_door(client, conn):
    headers = admin_headers(conn)
    grant(conn, "leaver@zennify.com", "ESTIMATOR")
    client.post("/api/admin/users/leaver@zennify.com/active", headers=headers, json={"is_active": False})
    r = client.get("/api/me", headers={"X-Dev-User": "leaver@zennify.com"})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "USER_INACTIVE"
