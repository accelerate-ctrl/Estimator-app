"""Concurrency and idempotency of the estimate's writes (PLAN.md §63, G4), on REAL concurrent connections.

The contract suite runs each test on one connection in one transaction, where a race cannot happen. These call the
application's own route functions, each on its own committed connection, released together, as eight people or
eight tool calls would arrive. Everything made here is removed afterwards by the application's own delete."""
import threading
import uuid
from decimal import Decimal

import psycopg
import pytest
from psycopg.rows import dict_row

from app import config
from app.identity import User
from app.modules import calculation, estimates

RACER = "race.pipeline@zennify.com"
USER = User(user_id=RACER, email=RACER)


def connect():
    return psycopg.connect(config.conninfo(), row_factory=dict_row)


@pytest.fixture
def raced():
    c = connect()
    c.execute("INSERT INTO auth.app_user (user_id, email) VALUES (%s, %s) ON CONFLICT (user_id) DO NOTHING", (RACER, RACER))
    made = estimates.create_estimate(estimates.EstimateCreate(estimate_name="race"), db=c, user=USER)
    estimate_id, revision_id = made["estimate_id"], made["revisions"][0]["revision_id"]
    items = [r["si_id"] for r in c.execute(
        "SELECT si_id FROM gsim.scope_item WHERE lifecycle_status = 'PUBLISHED' AND platform_name = 'Data Cloud' ORDER BY si_id LIMIT 24").fetchall()]
    c.commit()
    try:
        yield c, estimate_id, revision_id, items
    finally:
        c.rollback()
        estimates.delete_estimate(estimate_id, db=c, user=USER)
        c.execute("DELETE FROM audit.audit_event WHERE actor = %s", (RACER,))
        c.execute("DELETE FROM insight.estimate_event WHERE estimate_id = %s", (estimate_id,))
        c.execute("DELETE FROM auth.app_user WHERE user_id = %s", (RACER,))
        c.commit()
        c.close()


def in_parallel(fn, n):
    """fn(connection, i) on n connections at once; each commits its own work. An exception is that call's result."""
    start = threading.Barrier(n)
    out: list = [None] * n

    def worker(i):
        conn = connect()
        try:
            start.wait(timeout=20)
            out[i] = fn(conn, i)
            conn.commit()
        except Exception as exc:                      # noqa: BLE001 — the outcome is the result
            conn.rollback()
            out[i] = exc
        finally:
            conn.close()

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    return out


def stored_lines(c, revision_id):
    c.rollback()
    return c.execute("SELECT line_id, line_no, si_id FROM estimate.estimate_line WHERE revision_id = %s ORDER BY line_no", (revision_id,)).fetchall()


@pytest.mark.parametrize("n", [8, 20])
def test_parallel_adds_all_land_with_unique_contiguous_line_numbers(raced, n):
    c, _, revision_id, items = raced

    def add(conn, i):
        return estimates.add_gsim_line(revision_id, estimates.GsimLineCreate(si_id=items[i]), db=conn, user=USER)["line_no"]

    results = in_parallel(add, n)
    failures = [r for r in results if isinstance(r, Exception)]
    assert not failures, f"{len(failures)} of {n} adds were lost: {failures[:2]!r}"
    lines = stored_lines(c, revision_id)
    assert sorted(results) == list(range(1, n + 1)) == [l["line_no"] for l in lines]
    assert sorted(l["si_id"] for l in lines) == sorted(items[:n])


def test_a_repeated_line_id_racing_with_itself_makes_exactly_one_line(raced):
    c, _, revision_id, items = raced
    mine = uuid.uuid4()

    def add(conn, i):
        line = estimates.add_gsim_line(revision_id, estimates.GsimLineCreate(si_id=items[0], line_id=mine, quantity=Decimal(2)), db=conn, user=USER)
        return (str(line["line_id"]), line["line_no"])

    results = in_parallel(add, 8)
    failures = [r for r in results if isinstance(r, Exception)]
    assert not failures, repr(failures[:2])
    assert set(results) == {(str(mine), 1)}                      # every caller was told of the same one line
    lines = stored_lines(c, revision_id)
    assert [(str(l["line_id"]), l["line_no"]) for l in lines] == [(str(mine), 1)]
    # and one LINE_ADDED event, one audit row: the retries wrote nothing
    assert c.execute("SELECT count(*) AS n FROM audit.audit_event WHERE entity_id = %s AND action = 'ADD_LINE'", (str(mine),)).fetchone()["n"] == 1


def state(c, revision_id):
    """(input hash of the revision as it stands, its scope hours as the lines resolve now)."""
    c.rollback()
    rev = c.execute("SELECT * FROM estimate.estimate_revision WHERE revision_id = %s", (revision_id,)).fetchone()
    from app.snapshot import adjustment_rows, input_hash, input_snapshot, line_rows
    h = input_hash(input_snapshot(rev, line_rows(c, revision_id), adjustment_rows(c, revision_id)))
    scope = c.execute("SELECT coalesce(sum(estimate.line_resolved_hours(l)), 0) AS s FROM estimate.estimate_line l WHERE revision_id = %s", (revision_id,)).fetchone()["s"]
    return h, Decimal(scope)


def test_a_calculation_racing_a_line_change_stores_the_before_or_the_after_and_never_a_mix(raced):
    c, _, revision_id, items = raced
    for si in items[:3]:
        estimates.add_gsim_line(revision_id, estimates.GsimLineCreate(si_id=si), db=c, user=USER)
    calculation.calculate_revision(revision_id, calculation.CalculateSettings(complexity="Medium", risk="Medium", new_logo=False, location="Onshore"), db=c, user=USER)
    c.commit()
    line_id = stored_lines(c, revision_id)[0]["line_id"]
    orders = set()
    for round_no in range(6):
        before = state(c, revision_id)
        quantity = Decimal(round_no + 2)

        def race(conn, i):
            if i == 0:
                return calculation.calculate_revision(revision_id, calculation.CalculateSettings(), db=conn, user=USER)["input_hash"]
            return estimates.update_line(line_id, estimates.LineUpdate(quantity=quantity), db=conn, user=USER)["quantity"]

        calculated, updated = in_parallel(race, 2)
        assert not isinstance(calculated, Exception) and not isinstance(updated, Exception), (calculated, updated)
        after = state(c, revision_id)
        assert after != before and updated == quantity
        # the run the calculation stored describes one whole state: its hash is the before or the after, and the
        # scope hours stored with it are that state's, to the cent
        run = c.execute("""SELECT r.input_hash, c.scope_hours FROM estimate.calculation_run r JOIN estimate.calculation_result c USING (run_id)
                            WHERE r.revision_id = %s AND r.input_hash = %s ORDER BY r.run_at DESC LIMIT 1""", (revision_id, calculated)).fetchone()
        assert (run["input_hash"], Decimal(run["scope_hours"])) in (before, after), (run, before, after)
        orders.add("calculated first" if run["input_hash"] == before[0] else "changed first")
        # what the revision then reports agrees: stale exactly when the calculation ran before the change
        payload = estimates.get_revision(revision_id, db=c, user=USER)
        assert payload["calculation_stale"] is (run["input_hash"] == before[0])
        # the lines' stored hours sum to the scope hours of the run that wrote them
        per_run = c.execute("""SELECT coalesce(sum(a.resolved_hours), 0) AS s FROM estimate.line_allocation a JOIN estimate.calculation_run r USING (run_id)
                                WHERE r.revision_id = %s AND r.input_hash = %s AND r.run_id = (SELECT run_id FROM estimate.calculation_run
                                      WHERE revision_id = %s AND input_hash = %s ORDER BY run_at DESC LIMIT 1)""", (revision_id, calculated, revision_id, calculated)).fetchone()["s"]
        assert Decimal(per_run) == Decimal(run["scope_hours"])
        c.rollback()
    assert orders, orders
