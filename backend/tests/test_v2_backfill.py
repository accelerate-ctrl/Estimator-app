"""The one-off backfill (handoff_v2/docs/13 §13 OPS check, BR-V2-43): after
`recalculate_open --reason BACKFILL`, every non-archived estimate whose latest revision had a run
has a full run; frozen revisions keep their version 1 run; the audit says why."""
from conftest import TESTER, make_estimate
from app.jobs import recalculate_open
from test_v2_api import build


def _v1_run(conn, rev):
    """A version 1 run as the upgrade finds it: hours only, every version 2 column NULL."""
    conn.execute("UPDATE estimate.estimate_line l SET resolved_hours = estimate.line_resolved_hours(l) WHERE l.revision_id = %s", (rev,))
    run = conn.execute(
        "INSERT INTO estimate.calculation_run (revision_id, rule_version, input_hash, status, warnings, run_by) "
        "VALUES (%s, 'v1-hours-only', 'v1hash', 'SUCCEEDED', '[]'::jsonb, 'tester@zennify.com') RETURNING run_id", (rev,)).fetchone()
    conn.execute("INSERT INTO estimate.calculation_result (run_id, scope_hours, hours_by_role, hours_by_platform) "
                 "SELECT %s, coalesce(sum(resolved_hours), 0), '{}'::jsonb, '{}'::jsonb FROM estimate.estimate_line WHERE revision_id = %s", (run["run_id"], rev))
    conn.execute("UPDATE estimate.estimate_revision SET status = 'CALCULATED', rule_version = 'v1-hours-only' WHERE revision_id = %s", (rev,))
    return run["run_id"]


def test_the_backfill_gives_every_open_run_a_full_estimate_and_leaves_frozen_ones(client, conn, writer):
    # three open revisions with version 1 runs, one frozen (superseded) with a version 1 run, one with no run, one archived
    e1, r1 = build(client, "G-T02", name="backfill one")
    e2, r2 = build(client, "G-LT01", name="backfill two")
    e3, r3 = build(client, "G-T08", name="backfill three")
    e4, r4 = build(client, "G-T02", name="backfill frozen")
    e5, r5 = build(client, "G-T02", name="backfill no run")
    e6, r6 = build(client, "G-T02", name="backfill archived")
    for rev in (r1, r2, r3, r4, r6):
        _v1_run(conn, rev)
    r4b = client.post(f"/api/estimates/{e4}/revisions", headers=TESTER).json()["revision_id"]   # r4 is SUPERSEDED (frozen); r4b has no run
    assert client.post(f"/api/estimates/{e6}/archive", headers=TESTER).status_code == 200
    before = conn.execute("SELECT count(*) AS n FROM analytics.v_estimate_basis").fetchone()["n"]
    assert conn.execute("SELECT count(*) AS n FROM analytics.v_estimate_basis WHERE estimate_id IN (%s, %s, %s)", (e1, e2, e3)).fetchone()["n"] == 0

    out = recalculate_open.recalculate_open(conn, reason="BACKFILL")
    assert out["reason"] == "BACKFILL" and out["rule_version"] == conn.execute("SELECT rule_version FROM estimate.calculation_rule_version WHERE is_active").fetchone()["rule_version"]
    assert {r1, r2, r3} <= set(out["revisions"]) and r4 not in out["revisions"] and r4b not in out["revisions"] and r6 not in out["revisions"]
    assert out["complete"] is True and out["estimates_with_a_full_run"] >= out["estimates_expected"]
    # the OPS check: every non-archived estimate whose latest revision had a run has a full run
    assert conn.execute("SELECT count(*) AS n FROM analytics.v_estimate_basis WHERE estimate_id IN (%s, %s, %s)", (e1, e2, e3)).fetchone()["n"] == 3
    assert conn.execute("SELECT count(*) AS n FROM analytics.v_estimate_basis").fetchone()["n"] == before + 3
    for rev in (r1, r2, r3):
        run = conn.execute("SELECT run_id, triggered_by, run_by, rule_version, rate_card_version FROM estimate.calculation_run WHERE revision_id = %s AND rule_version <> 'v1-hours-only'", (rev,)).fetchone()
        assert run["triggered_by"] == "RULE_PUBLISH" and run["run_by"] == "job:recalculate-open" and run["rate_card_version"] is not None
        assert conn.execute("SELECT total_weeks FROM estimate.calculation_result WHERE run_id = %s", (run["run_id"],)).fetchone()["total_weeks"] >= 1
        audit = conn.execute("SELECT detail FROM audit.audit_event WHERE action = 'RECALCULATE_ON_PUBLISH' AND entity_id = %s", (str(rev),)).fetchone()
        assert audit["detail"]["reason"] == "BACKFILL" and audit["detail"]["triggered_by"] == "RULE_PUBLISH"
        payload = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
        assert payload["full_estimate"] is not None and payload["rules_outdated"] is False
    # the frozen revision keeps its version 1 run, untouched (BR-V2-22)
    assert conn.execute("SELECT count(*) AS n FROM estimate.calculation_run WHERE revision_id = %s", (r4,)).fetchone()["n"] == 1
    assert conn.execute("SELECT rule_version FROM estimate.estimate_revision WHERE revision_id = %s", (r4,)).fetchone()["rule_version"] == "v1-hours-only"
    # a second run is a no-op on the revisions already on the active versions when asked for the outdated ones only
    again = recalculate_open.recalculate_open(conn, reason="REPAIR", only_outdated=True)
    assert again["recalculated"] == 0


def test_the_command_line_is_the_same_code_and_refuses_an_unknown_reason(client, conn, writer, capsys):
    import pytest
    with pytest.raises(SystemExit):
        recalculate_open.main(["--reason", "BECAUSE"])
