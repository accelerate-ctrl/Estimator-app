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
    app.dependency_overrides[db_module.get_db] = lambda: conn
    with TestClient(app) as c:
        yield c


@pytest.fixture
def approved(conn):
    """Simulate the human approval of every seeded bridge (rolled back)."""
    conn.execute("UPDATE mapping.platform_l3_link SET mapping_status='APPROVED', reviewed_by='test', reviewed_at=now()")
    conn.execute("UPDATE mapping.group_l4_link SET mapping_status='APPROVED', reviewed_by='test', reviewed_at=now()")
    conn.execute("UPDATE mapping.scope_item_classification SET mapping_status='APPROVED'")
    # item narrowing rows stay PROPOSED on purpose: items inherit their full Group set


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
