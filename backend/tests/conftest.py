"""Contract-test fixtures.

Every test runs inside one database transaction on one connection, shared with
the application through a get_db override, and rolled back at the end — so
approving the seeded bridges in a fixture never persists, exactly like the
simulated-approval transaction in validation.sql. Approval in production is a
person's action; these fixtures simulate it only inside the rollback.
"""
import os

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

os.environ.setdefault("ESTIMATOR_ENV", "local")

from app import config, db as db_module  # noqa: E402
from app.main import create_app  # noqa: E402

TESTER = {"X-Dev-User": "tester@zennify.com"}


@pytest.fixture
def conn():
    con = psycopg.connect(config.conninfo(), row_factory=dict_row)
    con.execute("SET ROLE estimator_app")  # tests run under the restricted application role
    try:
        yield con
    finally:
        con.rollback()
        con.close()


@pytest.fixture
def client(conn):
    app = create_app()

    def db_override():
        # each request runs in a savepoint, mirroring production where every
        # request has its own transaction that rolls back on error; the outer
        # test transaction (opened by the SET ROLE above) stays healthy
        with conn.transaction():
            yield conn

    app.dependency_overrides[db_module.get_db] = db_override
    with TestClient(app) as c:
        yield c


@pytest.fixture
def approved(conn):
    """Simulate the human approval of every seeded bridge (rolled back)."""
    conn.execute("UPDATE mapping.platform_l3_link SET mapping_status='APPROVED', reviewed_by='test', reviewed_at=now()")
    conn.execute("UPDATE mapping.group_l4_link SET mapping_status='APPROVED', reviewed_by='test', reviewed_at=now()")
    conn.execute("UPDATE mapping.scope_item_classification SET mapping_status='APPROVED'")
    # item narrowing rows stay PROPOSED on purpose: items inherit their full Group set
    # The offering decisions (schema offering, 0015 + 0016) arrive PROPOSED like
    # the bridges, and the owner approves them on Offering Mapping Review; this
    # is that approval, simulated inside the rollback. The primary link follows
    # the decision by trigger; the other links go with their items, exactly as
    # the review endpoint approves them.
    conn.execute("UPDATE offering.scope_item_mapping SET mapping_status='APPROVED', reviewed_by='test', reviewed_at=now()")
    conn.execute("UPDATE offering.scope_item_link SET mapping_status='APPROVED', reviewed_by='test', reviewed_at=now() WHERE NOT is_primary")


@pytest.fixture
def writer(conn):
    """A signed-in Zennify account, holding no role at all.

    Building estimates is what the application is for, so it is what signing in
    buys: the fixture grants nothing, and every estimate endpoint must still
    work. ADMIN is the one role that adds anything, and it adds the admin
    console."""
    grant(conn, "tester@zennify.com")
    return TESTER


@pytest.fixture
def steward(conn):
    """The person who runs the governed screens. Under the admin-layer rule that
    means an Administrator: ADMIN is what opens the layer, and GSIM_STEWARD is
    recorded alongside it as the vocabulary for delegating part of it later."""
    grant(conn, "steward@zennify.com", "GSIM_STEWARD", "ADMIN")
    return {"X-Dev-User": "steward@zennify.com"}


@pytest.fixture
def steward_only(conn):
    """A GSIM Steward who is not an Administrator — which today opens nothing."""
    grant(conn, "steward.only@zennify.com", "GSIM_STEWARD")
    return {"X-Dev-User": "steward.only@zennify.com"}


def make_estimate(client, name="Test estimate", client_name="Test client", headers=TESTER):
    """An estimate built by `headers` (TESTER unless said otherwise). An
    estimate is visible only to the person who built it (PLAN.md §28), so a
    test that has someone act on their own estimate builds it as them."""
    body = client.post(
        "/api/estimates", headers=headers,
        json={"estimate_name": name, "client_name": client_name},
    ).json()
    return body["estimate_id"], body["revisions"][0]["revision_id"]


SETTING_FIELDS = {"complexity": "overall_complexity", "risk": "risk_level", "new_logo": "new_logo", "location": "delivery_location"}


def calculate(client, rev, headers=TESTER, **settings):
    """Calculate the way an estimator does since the four deal settings are chosen when the full estimate
    is produced (PLAN.md §52.5, gate G5): the request carries all four. A test that is not about the
    settings chooses the values the revision already holds (the ones it saved with PUT settings, or
    the column defaults), so its expected figures are what they were; `settings` overrides any of
    them. When the caller may not read the revision, nothing is chosen and the refusal under test
    is Calculate's own."""
    seen = client.get(f"/api/revisions/{rev}", headers=headers)
    body = {k: seen.json()[col] for k, col in SETTING_FIELDS.items()} if seen.status_code == 200 else {}
    body.update(settings)
    return client.post(f"/api/revisions/{rev}/calculate", headers=headers, json=body)


def grant(conn, email: str, *roles: str):
    conn.execute(
        "INSERT INTO auth.app_user (user_id, email) VALUES (%s, %s) ON CONFLICT (user_id) DO NOTHING",
        (email, email),
    )
    for role in roles:
        conn.execute(
            "INSERT INTO auth.user_role (user_id, role_code, granted_by) VALUES (%s, %s, 'test') ON CONFLICT DO NOTHING",
            (email, role),
        )
