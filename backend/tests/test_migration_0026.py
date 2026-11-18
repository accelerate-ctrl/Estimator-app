"""Migration 0026, the refined estimate (PLAN.md §52.11, §53.4 P4; handoff_v2/docs/10 §4.10):
two columns on the run's result, the saved contingency tick on the revision, the staffing
adjustments table with its key, cascade and frozen-revision guard, and the dropped check
`line_override_needs_reason`. Everything is read from the database the gate built; every write
is inside the test's rolled-back transaction. The inputs are synthetic.
"""
import psycopg
import pytest
from conftest import make_estimate

FROZEN = ("SUBMITTED", "APPROVED", "SUPERSEDED", "REJECTED")


def _column(conn, table, column):
    return conn.execute(
        """SELECT data_type, is_nullable, column_default, numeric_precision, numeric_scale
             FROM information_schema.columns WHERE table_schema = 'estimate' AND table_name = %s AND column_name = %s""",
        (table, column)).fetchone()


def _revision(conn, name="migration 0026 test", status="DRAFT"):
    est = conn.execute("INSERT INTO estimate.estimate (estimate_name, owner_user_id) VALUES (%s, 'tester@zennify.com') RETURNING estimate_id",
                       (name,)).fetchone()["estimate_id"]
    rev = conn.execute("INSERT INTO estimate.estimate_revision (estimate_id, revision_no, created_by) VALUES (%s, 1, 'tester@zennify.com') "
                       "RETURNING revision_id", (est,)).fetchone()["revision_id"]
    if status != "DRAFT":
        conn.execute("UPDATE estimate.estimate_revision SET status = %s WHERE revision_id = %s", (status, rev))
    return est, rev


def _adjust(conn, rev, row_key="pm", week_no=1, hours=15):
    conn.execute("INSERT INTO estimate.staffing_adjustment (revision_id, row_key, week_no, hours, adjusted_by) VALUES (%s, %s, %s, %s, 'tester@zennify.com')",
                 (rev, row_key, week_no, hours))


def _refused(conn, sql, params, constraint=None, error=psycopg.errors.CheckViolation):
    with pytest.raises(error) as raised:
        with conn.transaction():
            conn.execute(sql, params)
    if constraint:
        assert raised.value.diag.constraint_name == constraint, raised.value.diag.constraint_name


# ---- the three columns -----------------------------------------------------------------------
def test_the_result_carries_the_lanes_and_the_fact_record(conn):
    for column in ("lanes", "fact_record"):
        col = _column(conn, "calculation_result", column)
        assert col is not None, f"estimate.calculation_result.{column} is missing"
        assert col["data_type"] == "jsonb" and col["is_nullable"] == "YES" and col["column_default"] is None


def test_the_result_shape_check_is_unchanged(conn):
    """PLAN §52.11: no existing constraint changes. The two columns are outside
    calculation_result_full_or_hours_only, so a version 1 hours-only result stays valid."""
    definition = conn.execute("SELECT pg_get_constraintdef(oid) AS d FROM pg_constraint WHERE conname = 'calculation_result_full_or_hours_only'").fetchone()["d"]
    assert "lanes" not in definition and "fact_record" not in definition


def test_the_revision_carries_the_saved_tick_false_until_ticked(conn):
    col = _column(conn, "estimate_revision", "include_contingency")
    assert col is not None and col["data_type"] == "boolean" and col["is_nullable"] == "NO" and col["column_default"] == "false"
    _est, rev = _revision(conn)
    assert conn.execute("SELECT include_contingency FROM estimate.estimate_revision WHERE revision_id = %s", (rev,)).fetchone()["include_contingency"] is False
    conn.execute("UPDATE estimate.estimate_revision SET include_contingency = true WHERE revision_id = %s", (rev,))
    assert conn.execute("SELECT include_contingency FROM estimate.estimate_revision WHERE revision_id = %s", (rev,)).fetchone()["include_contingency"] is True


# ---- estimate.staffing_adjustment --------------------------------------------------------------
def test_the_adjustment_table_has_exactly_its_six_columns(conn):
    cols = conn.execute("""SELECT column_name, data_type, is_nullable, column_default, numeric_precision, numeric_scale
                             FROM information_schema.columns WHERE table_schema = 'estimate' AND table_name = 'staffing_adjustment'
                            ORDER BY ordinal_position""").fetchall()
    assert [(c["column_name"], c["data_type"], c["is_nullable"]) for c in cols] == [
        ("revision_id", "uuid", "NO"), ("row_key", "text", "NO"), ("week_no", "integer", "NO"), ("hours", "numeric", "NO"),
        ("adjusted_by", "text", "NO"), ("adjusted_at", "timestamp with time zone", "NO")]      # no reason, no note
    hours = next(c for c in cols if c["column_name"] == "hours")
    assert (hours["numeric_precision"], hours["numeric_scale"]) == (10, 2)
    assert next(c for c in cols if c["column_name"] == "adjusted_at")["column_default"] == "now()"


def test_the_key_is_one_adjustment_per_cell(conn):
    key = conn.execute("""SELECT pg_get_constraintdef(c.oid) AS d FROM pg_constraint c
                           WHERE c.conrelid = 'estimate.staffing_adjustment'::regclass AND c.contype = 'p'""").fetchone()["d"]
    assert key == "PRIMARY KEY (revision_id, row_key, week_no)"
    _est, rev = _revision(conn)
    _adjust(conn, rev, "pm", 1, 15)
    _adjust(conn, rev, "pm", 2, 15)                 # another week of the same row
    _adjust(conn, rev, "ba", 1, 0)                  # another row, and zero hours are allowed
    _refused(conn, "INSERT INTO estimate.staffing_adjustment (revision_id, row_key, week_no, hours, adjusted_by) VALUES (%s, 'pm', 1, 20, 't')",
             (rev,), error=psycopg.errors.UniqueViolation)
    assert conn.execute("SELECT count(*) AS n FROM estimate.staffing_adjustment WHERE revision_id = %s", (rev,)).fetchone()["n"] == 3


def test_hours_are_zero_or_more_with_no_upper_limit_and_weeks_start_at_one(conn):
    _est, rev = _revision(conn)
    _refused(conn, "INSERT INTO estimate.staffing_adjustment (revision_id, row_key, week_no, hours, adjusted_by) VALUES (%s, 'pm', 1, -0.01, 't')", (rev,))
    _refused(conn, "INSERT INTO estimate.staffing_adjustment (revision_id, row_key, week_no, hours, adjusted_by) VALUES (%s, 'pm', 0, 10, 't')", (rev,))
    _adjust(conn, rev, "pm", 1, 0)
    _adjust(conn, rev, "pm", 2, 400)                # above any weekly maximum: reported by a check, never refused here
    assert conn.execute("SELECT hours FROM estimate.staffing_adjustment WHERE revision_id = %s AND week_no = 2", (rev,)).fetchone()["hours"] == 400


def test_an_adjustment_belongs_to_a_revision_and_is_removed_with_it(conn):
    _refused(conn, "INSERT INTO estimate.staffing_adjustment (revision_id, row_key, week_no, hours, adjusted_by) "
                   "VALUES ('00000000-0000-0000-0000-00000000dead', 'pm', 1, 10, 't')", (), error=psycopg.errors.ForeignKeyViolation)
    fk = conn.execute("""SELECT confrelid::regclass::text AS target, confdeltype FROM pg_constraint
                          WHERE conrelid = 'estimate.staffing_adjustment'::regclass AND contype = 'f'""").fetchone()
    assert fk["target"] == "estimate.estimate_revision" and fk["confdeltype"] == "c"          # ON DELETE CASCADE
    _est, rev = _revision(conn)
    _adjust(conn, rev)
    conn.execute("DELETE FROM estimate.estimate_revision WHERE revision_id = %s", (rev,))
    assert conn.execute("SELECT count(*) AS n FROM estimate.staffing_adjustment WHERE revision_id = %s", (rev,)).fetchone()["n"] == 0


@pytest.mark.parametrize("status", ["DRAFT", "CALCULATED"])
def test_an_editable_revision_takes_adjustments(conn, status):
    _est, rev = _revision(conn, status=status)
    _adjust(conn, rev, "pm", 1, 15)
    conn.execute("UPDATE estimate.staffing_adjustment SET hours = 12.5 WHERE revision_id = %s", (rev,))
    conn.execute("DELETE FROM estimate.staffing_adjustment WHERE revision_id = %s", (rev,))


@pytest.mark.parametrize("status", FROZEN)
def test_a_frozen_revisions_adjustments_cannot_change(conn, status):
    """The same definition of frozen as the estimate-line guard of migration 0022: any status but DRAFT or CALCULATED."""
    _est, rev = _revision(conn)
    _adjust(conn, rev, "pm", 1, 15)
    conn.execute("UPDATE estimate.estimate_revision SET status = %s WHERE revision_id = %s", (status, rev))
    _refused(conn, "INSERT INTO estimate.staffing_adjustment (revision_id, row_key, week_no, hours, adjusted_by) VALUES (%s, 'pm', 2, 10, 't')",
             (rev,), "revision_is_frozen")
    _refused(conn, "UPDATE estimate.staffing_adjustment SET hours = 1 WHERE revision_id = %s", (rev,), "revision_is_frozen")
    _refused(conn, "DELETE FROM estimate.staffing_adjustment WHERE revision_id = %s", (rev,), "revision_is_frozen")
    assert conn.execute("SELECT hours FROM estimate.staffing_adjustment WHERE revision_id = %s", (rev,)).fetchone()["hours"] == 15


def test_an_adjustment_never_moves_to_another_revision(conn):
    _est, a = _revision(conn, "migration 0026 a")
    _est, b = _revision(conn, "migration 0026 b")
    _adjust(conn, a)
    _refused(conn, "UPDATE estimate.staffing_adjustment SET revision_id = %s WHERE revision_id = %s", (b, a), "revision_is_frozen")


def test_deleting_an_estimate_with_a_frozen_revision_removes_its_adjustments(client, conn, writer):
    """The whole-estimate delete is the one path that may remove a frozen revision's rows (migration 0022's
    estimate.allow_frozen_write); the adjustments follow their revision."""
    est, rev = make_estimate(client, name="migration 0026 delete")
    _adjust(conn, rev)
    conn.execute("UPDATE estimate.estimate_revision SET status = 'SUBMITTED' WHERE revision_id = %s", (rev,))
    r = client.delete(f"/api/estimates/{est}", headers=writer)
    assert r.status_code in (200, 204), r.text
    assert conn.execute("SELECT count(*) AS n FROM estimate.staffing_adjustment WHERE revision_id = %s", (rev,)).fetchone()["n"] == 0


def test_the_application_role_may_write_adjustments_and_the_sync_role_may_not(conn):
    """Grants as the neighbouring estimate tables have them (db/bootstrap/roles.sql)."""
    def may(role, privilege):
        return conn.execute("SELECT has_table_privilege(%s, 'estimate.staffing_adjustment', %s) AS ok", (role, privilege)).fetchone()["ok"]
    for role in ("estimator_app", "estimator_superuser"):
        assert all(may(role, p) for p in ("SELECT", "INSERT", "UPDATE", "DELETE")), role
    for role in ("estimator_sync", "estimator_readonly"):
        assert may(role, "SELECT") and not any(may(role, p) for p in ("INSERT", "UPDATE", "DELETE")), role
    same = conn.execute("""SELECT bool_and(has_table_privilege(r, 'estimate.staffing_adjustment', p) = has_table_privilege(r, 'estimate.estimate_line', p)) AS ok
                             FROM unnest(ARRAY['estimator_app','estimator_superuser','estimator_sync','estimator_readonly']) r,
                                  unnest(ARRAY['SELECT','INSERT','UPDATE','DELETE']) p""").fetchone()["ok"]
    assert same


# ---- the dropped check -------------------------------------------------------------------------
def test_the_override_reason_check_is_dropped_and_nothing_else_on_the_line(conn):
    names = {r["conname"] for r in conn.execute("SELECT conname FROM pg_constraint WHERE conrelid = 'estimate.estimate_line'::regclass").fetchall()}
    assert "line_override_needs_reason" not in names
    assert {"estimate_line_pkey"} <= names and any("quantity" in n for n in names)      # the line's other rules stand


def test_an_adjusted_line_is_saved_with_no_reason_and_with_one(conn):
    _est, rev = _revision(conn)
    for line_no, reason in ((1, None), (2, "the client supplies the test data")):
        conn.execute(
            """INSERT INTO estimate.estimate_line (revision_id, line_no, line_kind, snap_platform, snap_group, snap_template_name, snap_role,
                                                   snap_level_1_hours, snap_level_2_hours, snap_level_3_hours, adjusted_hours, adjustment_reason)
               VALUES (%s, %s, 'CUSTOM', 'Data Cloud', 'Custom', %s, 'Developer', 4, 8, 16, 6, %s)""",
            (rev, line_no, f"synthetic line {line_no}", reason))
    rows = conn.execute("SELECT line_no, adjusted_hours, adjustment_reason FROM estimate.estimate_line WHERE revision_id = %s ORDER BY line_no", (rev,)).fetchall()
    assert [(r["line_no"], r["adjusted_hours"], r["adjustment_reason"]) for r in rows] == [(1, 6, None), (2, 6, "the client supplies the test data")]


# ---- the gate's own check of validation.sql section B (reversed 2026-11-18, PLAN.md §52.11) ----------
def _gate():
    import importlib.util
    from pathlib import Path
    repo = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location("check_validation", repo / "db" / "check_validation.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, repo


SECTION_B = ("NOTICE:  PASS(1) an unbridged L3 is refused\nNOTICE:  PASS(2) widening is refused\nNOTICE:  PASS(3) approval before its prerequisite is refused\n"
             "NOTICE:  ACCEPTED(4) an hours override without a reason is saved (the rows are rolled back)\n")


def _section_b_problems(gate, text):
    return gate.section_b_problems(text)


def test_the_gate_expects_three_rejections_and_one_acceptance():
    gate, repo = _gate()
    assert gate.EXPECTED_REJECTIONS == 3 and gate.EXPECTED_ACCEPTANCES == (4,)
    assert _section_b_problems(gate, SECTION_B) == []
    sql = (repo / "handoff" / "database" / "validation.sql").read_text()
    assert "ACCEPTED(4)" in sql and "PASS(4)" not in sql and "PLAN.md §52.11" in sql


def test_the_gate_fails_when_the_override_without_a_reason_is_refused_or_not_reported():
    gate, _repo = _gate()
    refused = SECTION_B.replace("NOTICE:  ACCEPTED(4) an hours override without a reason is saved (the rows are rolled back)",
                                "NOTICE:  FAIL: an hours override without a reason was refused: violates check constraint")
    assert any("FAIL notice" in p for p in _section_b_problems(gate, refused))
    assert any("ACCEPTED" in p for p in _section_b_problems(gate, refused))
    assert any("ACCEPTED" in p for p in _section_b_problems(gate, SECTION_B.replace("ACCEPTED(4)", "noted")))
    assert any("ACCEPTED" in p for p in _section_b_problems(gate, SECTION_B.replace("ACCEPTED(4)", "NOTACCEPTED(4)")))   # a whole word only
    # the old notice is not a pass any more: a fourth rejection is as wrong as a missing one
    assert _section_b_problems(gate, SECTION_B + "NOTICE:  PASS(4) override without reason refused\n")
    assert _section_b_problems(gate, SECTION_B.replace("NOTICE:  PASS(2) widening is refused\n", ""))
