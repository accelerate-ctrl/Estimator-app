"""The rules come from the code at deploy (PLAN.md §53.9 answer 14; release 2.1.1).

The owner: "The rules were supposed to be in the code not adjustable within the admin console. ... the rules are in the
engine not in the app." The loader hands the rules it builds from the checksummed sources to
`app.jobs.publish_rules_from_sources`, which publishes them over an active rule set that does not satisfy the current
parameter model, through the console's own publish, and does nothing otherwise. Synthetic estimates; every write in the
test's rolled-back transaction.
"""
import hashlib
import json

from conftest import TESTER, calculate, grant
from test_rules_need_publishing import ADMIN, SEED, _activate_rules_of_the_previous_release
from test_v2_api import build

from app.jobs.publish_rules_from_sources import line_for_the_log, publish_from_sources

SOURCES = SEED["params"]                                   # what seed/load_estimating_rules.py builds from the sources (SEED-001)
RUN_SQL = """SELECT cr.run_id, cr.rule_version, cr.input_hash, to_jsonb(c.*) AS result FROM estimate.calculation_run cr
              JOIN estimate.calculation_result c USING (run_id) WHERE cr.revision_id = %s ORDER BY cr.run_at, cr.run_id"""


def _digest(conn, sql, params=()):
    return hashlib.sha256(json.dumps(conn.execute(sql, params).fetchall(), default=str, sort_keys=True).encode()).hexdigest()


def _rule_rows(conn):
    return conn.execute("SELECT rule_version, state, is_active, params, published_at FROM estimate.calculation_rule_version ORDER BY rule_version").fetchall()


def test_over_an_earlier_releases_rule_set_the_sources_are_published_once(client, conn, writer):
    """An open estimate, a frozen revision and an estimate a gate holds, all calculated on the seeded rules; then the active
    set replaced by one of the previous release (no bands, the Solution Architect scope labels). The publish from the
    sources makes v2.1.0, recalculates the open revision, lists the held one, leaves the frozen run byte for byte, and
    Calculate works at once. A second call writes nothing."""
    grant(conn, ADMIN["X-Dev-User"], "ADMIN")
    est_open, rev_open = build(client, "G-LT01", name="rules from sources: open")
    assert calculate(client, rev_open, TESTER).status_code == 200
    est_frozen, rev_frozen = build(client, "G-T02", name="rules from sources: frozen")
    assert calculate(client, rev_frozen, TESTER).status_code == 200
    assert client.post(f"/api/estimates/{est_frozen}/revisions", headers=TESTER).status_code == 201   # rev_frozen is superseded
    rev_frozen_next = client.get(f"/api/estimates/{est_frozen}", headers=TESTER).json()["revisions"][-1]["revision_id"]
    assert calculate(client, rev_frozen_next, TESTER).status_code == 200
    earlier = _activate_rules_of_the_previous_release(conn, with_bands=False)
    frozen_before = _digest(conn, RUN_SQL, (rev_frozen,))
    assert calculate(client, rev_open, TESTER).status_code == 409                     # what Development shows today

    outcome = publish_from_sources(conn, SOURCES)
    assert (outcome["action"], outcome["version"], outcome["previous"]) == ("published", "v2.1.0", "v2.0.5")
    assert outcome["recalculated"] == 2 and outcome["skipped_frozen"] >= 1 and outcome["draft_replaced"] is None
    assert "staffing.solutionArchitectScopeLabels" in outcome["why"] and "ratioRoles.bands" in outcome["why"]
    assert line_for_the_log(outcome).startswith("rule set v2.1.0 published from the sources: 2 open revisions recalculated, 0 skipped by the gates")

    new = conn.execute("SELECT params, change_note, published_by, publish_summary FROM estimate.calculation_rule_version WHERE is_active").fetchone()
    assert new["params"] == SOURCES and new["change_note"] == "rules of release 2.1.0, from the checksummed sources"
    assert new["published_by"] == "deploy:rules-from-sources" and new["publish_summary"] is not None
    old = conn.execute("SELECT params, is_active, state FROM estimate.calculation_rule_version WHERE rule_version = 'v2.0.5'").fetchone()
    assert old["params"] == earlier and old["is_active"] is False and old["state"] == "PUBLISHED"       # never edited
    assert _digest(conn, RUN_SQL, (rev_frozen,)) == frozen_before                                        # frozen untouched
    fe = client.get(f"/api/revisions/{rev_open}", headers=TESTER).json()["full_estimate"]
    assert fe is not None and fe["rule_version"] == "v2.1.0"
    assert (fe["totals"]["staffed_hours"], fe["totals"]["revenue"]) == (1810, 416400)                    # G-LT01, QA's file of record
    assert calculate(client, rev_open, TESTER).status_code == 200                                       # calculation works at once
    audit = conn.execute("SELECT count(*) AS n FROM audit.audit_event WHERE action = 'PUBLISH_RULES' AND actor = 'deploy:rules-from-sources'").fetchone()
    assert audit["n"] == 1

    rows = _rule_rows(conn)
    again = publish_from_sources(conn, SOURCES)
    assert again["action"] == "none" and "is the rules of the sources" in again["reason"]
    assert _rule_rows(conn) == rows


def test_an_estimate_a_gate_holds_is_listed_not_priced(client, conn, writer):
    est, rev = build(client, "G-T02", name="rules from sources: held")
    assert calculate(client, rev, TESTER).status_code == 200
    conn.execute("UPDATE estimate.estimate_line SET snap_role = 'Change Management Consultant', snap_platform = 'Change Management' "
                 "WHERE revision_id = %s", (rev,))                                    # no build hours left: gate G4
    _activate_rules_of_the_previous_release(conn, with_bands=True)
    outcome = publish_from_sources(conn, SOURCES)
    assert outcome["action"] == "published" and outcome["skipped_gates"] == 1
    assert ", 1 skipped by the gates" in line_for_the_log(outcome)
    assert conn.execute("SELECT count(*) AS n FROM estimate.calculation_run WHERE revision_id = %s AND rule_version = 'v2.1.0'", (rev,)).fetchone()["n"] == 0


def test_an_active_rule_set_that_satisfies_the_model_is_left_as_published(conn):
    """An Administrator's published set that the model accepts (here the sources with one percentage changed) is not
    overwritten by a deploy."""
    other = json.loads(json.dumps(SOURCES))
    other["ratioRoles"]["projectManagerPct"] = 0.3
    conn.execute("UPDATE estimate.calculation_rule_version SET is_active = false WHERE is_active")
    conn.execute("""INSERT INTO estimate.calculation_rule_version
                      (rule_version, description, is_active, state, params, created_by, published_by, published_at, change_note)
                    VALUES ('v2.0.7', 'an Administrator''s set', true, 'PUBLISHED', %s, 'test', 'test', now(), 'thirty percent')""",
                 (json.dumps(other),))
    rows = _rule_rows(conn)
    outcome = publish_from_sources(conn, SOURCES)
    assert outcome["action"] == "none" and "satisfies the current parameter model" in outcome["reason"]
    assert _rule_rows(conn) == rows


def test_a_draft_left_in_the_console_is_replaced_by_the_sources_and_said_so(conn, writer):
    _activate_rules_of_the_previous_release(conn, with_bands=False)
    conn.execute("""INSERT INTO estimate.calculation_rule_version (rule_version, description, is_active, state, params, based_on, created_by)
                    VALUES ('v2.1.0', 'a draft', false, 'DRAFT', %s, 'v2.0.5', 'someone')""", (json.dumps(SOURCES),))
    outcome = publish_from_sources(conn, SOURCES)
    assert outcome["action"] == "published" and outcome["draft_replaced"] == "v2.1.0" and outcome["version"] == "v2.1.0"
    assert line_for_the_log(outcome).endswith("the draft v2.1.0 was replaced by the rules of the sources")
    assert conn.execute("SELECT count(*) AS n FROM estimate.calculation_rule_version WHERE state = 'DRAFT'").fetchone()["n"] == 0
