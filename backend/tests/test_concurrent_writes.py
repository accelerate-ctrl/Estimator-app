"""Races that unique constraints turn into lost writes and opaque 500s.

These use REAL concurrent connections against a real database, because that is
the only way to see them: the contract suite runs every test on one connection
inside one transaction, so a check-then-act reads its own uncommitted work and
looks correct. Every defect below was reproduced exactly this way (PLAN.md §25).
"""
import threading
import uuid

import psycopg
import pytest
from psycopg.rows import dict_row

from app import config


@pytest.fixture
def owned():
    """An estimate and revision of this test's own, committed, with everything
    it creates removed afterwards. It cannot use the shared `conn` fixture:
    concurrency needs separate connections, and they can only see each other's
    work once it is committed."""
    c = psycopg.connect(config.conninfo(), row_factory=dict_row)
    c.execute("INSERT INTO auth.app_user (user_id, email) VALUES ('race@zennify.com','race@zennify.com') "
              "ON CONFLICT (user_id) DO NOTHING")
    est = c.execute(
        "INSERT INTO estimate.estimate (estimate_name, client_name, owner_user_id) "
        "VALUES ('race', 'race', 'race@zennify.com') RETURNING estimate_id"
    ).fetchone()["estimate_id"]
    rev = c.execute(
        """INSERT INTO estimate.estimate_revision
             (estimate_id, revision_no, capability_release_id, rule_version, created_by)
           SELECT %s, 1, (SELECT release_id FROM capref.capability_release WHERE is_current),
                  (SELECT rule_version FROM estimate.calculation_rule_version WHERE is_active LIMIT 1),
                  'race@zennify.com'
           RETURNING revision_id""", (est,)).fetchone()["revision_id"]
    c.commit()
    try:
        yield c, est, rev
    finally:
        c.rollback()
        c.execute("DELETE FROM estimate.estimate_line WHERE revision_id IN "
                  "(SELECT revision_id FROM estimate.estimate_revision WHERE estimate_id = %s)", (est,))
        c.execute("DELETE FROM estimate.estimate_revision WHERE estimate_id = %s", (est,))
        c.execute("DELETE FROM estimate.estimate WHERE estimate_id = %s", (est,))
        # and the user, which the first version left behind: it inflates
        # v_console_overview.users_active and /api/admin/users for every later
        # reader of this database (PLAN.md §25.6)
        c.execute("DELETE FROM auth.app_user WHERE user_id = 'race@zennify.com'")
        c.commit()
        c.close()


def _in_parallel(fn, n):
    """Run fn(i) on n real connections at once, released together."""
    start = threading.Barrier(n)
    out: list = [None] * n

    def worker(i):
        conn = psycopg.connect(config.conninfo(), row_factory=dict_row)
        try:
            start.wait(timeout=20)
            out[i] = fn(conn, i)
            conn.commit()
        except Exception as exc:                      # noqa: BLE001 — the outcome IS the result
            conn.rollback()
            out[i] = exc
        finally:
            conn.close()

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    return out


def test_concurrent_line_adds_all_land(owned):
    """Eight at once stored two and lost six to 500 DATABASE_ERROR before the
    revision lock; every one must now get its own line number."""
    conn, _, rev = owned
    n = 8

    def add(c, i):
        c.execute("SELECT 1 FROM estimate.estimate_revision WHERE revision_id = %s FOR UPDATE", (rev,))
        line_no = c.execute(
            "SELECT coalesce(max(line_no), 0) + 1 AS n FROM estimate.estimate_line WHERE revision_id = %s",
            (rev,)).fetchone()["n"]
        c.execute(
            """INSERT INTO estimate.estimate_line
                 (revision_id, line_no, line_kind, si_id, snap_platform, snap_group, snap_template_name,
                  snap_role, snap_level_1_hours, snap_level_2_hours, snap_level_3_hours,
                  selected_complexity, quantity)
               VALUES (%s, %s, 'CUSTOM', NULL, 'P', 'G', %s, 'R', 1, 2, 3, 1, 1)""",
            (rev, line_no, f"line {i}"))
        return line_no

    results = _in_parallel(add, n)
    failures = [r for r in results if isinstance(r, Exception)]
    assert not failures, f"{len(failures)} of {n} concurrent line adds were lost: {failures[:2]}"
    stored = conn.execute(
        "SELECT count(*) AS n FROM estimate.estimate_line WHERE revision_id = %s", (rev,)).fetchone()["n"]
    assert stored == n
    assert sorted(results) == list(range(1, n + 1)), "line numbers collided or skipped"


def test_concurrent_revision_creation_does_not_reuse_a_number(owned):
    """Locking the latest revision row let a waiter wake holding a superseded
    row as `prev` and reuse its number, so a perfectly good request got a
    409 REVISION_NUMBER_TAKEN."""
    conn, est, _ = owned
    n = 4

    def new_revision(c, i):
        c.execute("SELECT 1 FROM estimate.estimate WHERE estimate_id = %s FOR UPDATE", (est,))
        prev = c.execute(
            "SELECT * FROM estimate.estimate_revision WHERE estimate_id = %s ORDER BY revision_no DESC LIMIT 1",
            (est,)).fetchone()
        row = c.execute(
            """INSERT INTO estimate.estimate_revision
                 (estimate_id, revision_no, capability_release_id, rule_version, created_by)
               VALUES (%s, %s, %s, %s, 'race@zennify.com') RETURNING revision_no""",
            (est, prev["revision_no"] + 1, prev["capability_release_id"], prev["rule_version"])).fetchone()
        c.execute("UPDATE estimate.estimate_revision SET status='SUPERSEDED' WHERE revision_id = %s",
                  (prev["revision_id"],))
        return row["revision_no"]

    results = _in_parallel(new_revision, n)
    failures = [r for r in results if isinstance(r, Exception)]
    assert not failures, f"{len(failures)} of {n} revision creations were refused: {failures[:2]}"
    assert sorted(results) == [2, 3, 4, 5], f"revision numbers were not allocated in sequence: {sorted(results)}"
