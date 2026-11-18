import pytest, psycopg
from conftest import TESTER
from refined_estimates import worked_estimate, calculate

def say(*a): print("\nQA>", *a)

def attempt(conn, sql, args=()):
    try:
        with conn.transaction():
            cur = conn.execute(sql, args)
            return f"ok({cur.rowcount})"
    except psycopg.Error as e:
        return f"REFUSED[{getattr(e.diag,'constraint_name',None) or type(e).__name__}]"

def test_trigger_matrix(client, conn, writer):
    est, rev = worked_estimate(client, "p4"); calculate(client, rev)
    est2, rev2 = worked_estimate(client, "p4 other"); calculate(client, rev2)
    for status in ("DRAFT", "CALCULATED", "SUBMITTED", "APPROVED", "SUPERSEDED"):
        conn.execute("RESET ROLE")
        conn.execute("SET LOCAL estimate.allow_frozen_write = 'on'")
        conn.execute("DELETE FROM estimate.staffing_adjustment WHERE revision_id = %s", (rev,))
        conn.execute("UPDATE estimate.estimate_revision SET status = 'DRAFT' WHERE revision_id = %s", (rev,))
        conn.execute("INSERT INTO estimate.staffing_adjustment (revision_id,row_key,week_no,hours,adjusted_by) VALUES (%s,'pm',1,10,'seed')", (rev,))
        conn.execute("UPDATE estimate.estimate_revision SET status = %s WHERE revision_id = %s", (status, rev))
        conn.execute("SET LOCAL estimate.allow_frozen_write = 'off'")
        conn.execute("SET ROLE estimator_app")
        res = {
            "insert": attempt(conn, "INSERT INTO estimate.staffing_adjustment (revision_id,row_key,week_no,hours,adjusted_by) VALUES (%s,'pm',2,10,'t')", (rev,)),
            "update hours": attempt(conn, "UPDATE estimate.staffing_adjustment SET hours = 11 WHERE revision_id=%s AND week_no=1", (rev,)),
            "update key": attempt(conn, "UPDATE estimate.staffing_adjustment SET row_key='ba', week_no=3 WHERE revision_id=%s AND week_no=1 AND row_key='pm'", (rev,)),
            "move to other revision": attempt(conn, "UPDATE estimate.staffing_adjustment SET revision_id=%s WHERE revision_id=%s", (rev2, rev)),
            "upsert": attempt(conn, "INSERT INTO estimate.staffing_adjustment (revision_id,row_key,week_no,hours,adjusted_by) VALUES (%s,'pm',1,12,'t') ON CONFLICT (revision_id,row_key,week_no) DO UPDATE SET hours=EXCLUDED.hours", (rev,)),
            "delete": attempt(conn, "DELETE FROM estimate.staffing_adjustment WHERE revision_id=%s", (rev,)),
            "truncate": attempt(conn, "TRUNCATE estimate.staffing_adjustment"),
        }
        say(status, res)
    say("frozen: app role sets the exemption itself and deletes:", attempt(conn, "SET LOCAL estimate.allow_frozen_write='on'"),
        attempt(conn, "DELETE FROM estimate.staffing_adjustment WHERE revision_id=%s", (rev,)))
    # constraints, on the editable revision
    for label, vals in (("hours -0.01", ("pm", 1, -0.01)), ("hours 0", ("pm", 1, 0)), ("hours 1e7", ("pm", 1, 10_000_000)), ("hours 99999999.99", ("pm", 2, 99999999.99)), ("hours 100000000", ("pm", 2, 100000000)),
                        ("week 0", ("pm", 0, 5)), ("week -1", ("pm", -1, 5)), ("empty row_key", ("", 4, 5)), ("hours 5.005 (rounds)", ("pm", 6, 5.005))):
        say(label, attempt(conn, "INSERT INTO estimate.staffing_adjustment (revision_id,row_key,week_no,hours,adjusted_by) VALUES (%s,%s,%s,%s,'t') ON CONFLICT DO NOTHING", (rev2, *vals)))
    say("duplicate key:", attempt(conn, "INSERT INTO estimate.staffing_adjustment (revision_id,row_key,week_no,hours,adjusted_by) VALUES (%s,'qa',7,5,'t')", (rev2,)),
        attempt(conn, "INSERT INTO estimate.staffing_adjustment (revision_id,row_key,week_no,hours,adjusted_by) VALUES (%s,'qa',7,6,'t')", (rev2,)))
    say("unknown revision:", attempt(conn, "INSERT INTO estimate.staffing_adjustment (revision_id,row_key,week_no,hours,adjusted_by) VALUES (gen_random_uuid(),'qa',7,5,'t')"))
    # cascade
    n = conn.execute("SELECT count(*) n FROM estimate.staffing_adjustment WHERE revision_id=%s", (rev2,)).fetchone()["n"]
    r = client.delete(f"/api/estimates/{est2}", headers=TESTER)
    say("delete the whole estimate:", r.status_code, "adjustments before", n, "after", conn.execute("SELECT count(*) n FROM estimate.staffing_adjustment WHERE revision_id=%s", (rev2,)).fetchone()["n"])
    # the run output columns are immutable
    run = conn.execute("SELECT run_id FROM estimate.calculation_run WHERE revision_id=%s LIMIT 1", (rev,)).fetchone()["run_id"]
    say("update lanes / fact_record of a stored run:", attempt(conn, "UPDATE estimate.calculation_result SET lanes='[]' WHERE run_id=%s", (run,)), attempt(conn, "UPDATE estimate.calculation_result SET fact_record='{}' WHERE run_id=%s", (run,)))
    say("override without a reason:", attempt(conn, "UPDATE estimate.estimate_line SET adjusted_hours = 5, adjustment_reason = NULL WHERE revision_id=%s", (rev,)))
    conn.execute("RESET ROLE")
    for t in ("staffing_adjustment", "estimate_line", "estimate_revision", "calculation_result"):
        say("grants", t, conn.execute("SELECT grantee, string_agg(privilege_type, ',' ORDER BY privilege_type) p FROM information_schema.role_table_grants WHERE table_schema='estimate' AND table_name=%s GROUP BY 1 ORDER BY 1", (t,)).fetchall())
    say("columns", conn.execute("SELECT table_name, column_name, data_type, numeric_precision, numeric_scale, is_nullable, column_default FROM information_schema.columns WHERE table_schema='estimate' AND (table_name='staffing_adjustment' OR column_name IN ('lanes','fact_record','include_contingency')) ORDER BY 1, ordinal_position").fetchall())
    conn.execute("SET ROLE estimator_app")
