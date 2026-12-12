"""The timeline adjusted by hand: the routes, the connector tools and what the revision returns (PLAN.md §72).

The worked estimate of refined_estimates.py: 320 Developer and 160 Consultant hours, Medium, Medium, Onshore.
The rules calculate 19 weeks: Pre-Kick Off 1, Discovery 2, Sprint 0 1, Build 8 (4 sprints of 2), UAT 2, Training 2,
Go Live 1, Post Go-Live 2; 2,320 staffed hours for 527,625. Expected timelines are worked by hand from that.
"""
from decimal import Decimal as D

import pytest
from conftest import TESTER, grant
from refined_estimates import PLATFORM, WORKED, add_line, calculate, d, rows_by_key, worked_estimate
from test_mcp import bearer
from test_pipeline_defects import data, refused

MARGIN_VIEWER = {"X-Dev-User": "margin.viewer@zennify.com"}
CALCULATED = {"pre": 1, "disc": 2, "s0": 1, "build": 8, "uat": 2, "train": 2, "golive": 1, "post": 2}
OUTPUTS = ("estimate.calculation_run", "estimate.timeline_adjustment", "estimate.staffing_adjustment", "estimate.staffing_row",
           "audit.audit_event", "insight.estimate_event")
URL = "/api/revisions/{}/timeline-adjustments"


@pytest.fixture
def rev(client, conn, writer):
    _est, revision = worked_estimate(client, name="timeline routes")
    assert calculate(client, revision).status_code == 200
    return revision


def _put(client, rev, headers=TESTER, **body):
    return client.put(URL.format(rev), headers=headers, json=body)


def _saved(conn, rev):
    return {r["phase_key"]: (r["delta_weeks"], r["delta_sprints"], r["reason"]) for r in conn.execute(
        "SELECT phase_key, delta_weeks, delta_sprints, reason FROM estimate.timeline_adjustment WHERE revision_id = %s", (rev,)).fetchall()}


def _counts(conn):
    return {t: conn.execute(f"SELECT count(*) AS n FROM {t}").fetchone()["n"] for t in OUTPUTS}


def _weeks(fe):
    return {p["key"]: p["weeks"] for p in fe["phases"]}


def _get(client, rev, headers=TESTER):
    return client.get(f"/api/revisions/{rev}", headers=headers).json()


def _audit(conn, rev, action):
    return [{k: v for k, v in a["detail"].items() if k != "channel"} for a in conn.execute(
        "SELECT detail FROM audit.audit_event WHERE action = %s AND entity_id = %s ORDER BY event_id", (action, str(rev))).fetchall()]


# ---- one more sprint ----------------------------------------------------------------------------------------
def test_one_more_sprint_rebuilds_the_plan_and_every_total_in_the_same_request(client, conn, rev):
    before = _get(client, rev)
    assert before["timeline_adjustments"] == [] and before["full_estimate"]["adjustments"] is None
    runs = conn.execute("SELECT count(*) AS n FROM estimate.calculation_run WHERE revision_id = %s", (rev,)).fetchone()["n"]
    r = _put(client, rev, phase="build", delta_sprints=1)
    assert r.status_code == 200, r.text
    body = r.json()
    fe = body["full_estimate"]
    assert body["changed"] == 1 and body["calculation_stale"] is False and fe["stale"] is False
    assert conn.execute("SELECT count(*) AS n FROM estimate.calculation_run WHERE revision_id = %s", (rev,)).fetchone()["n"] == runs + 1
    # the phases, already adjusted, each with what the rules gave it; only Build changed length
    assert _weeks(fe) == {**CALCULATED, "build": 10}
    assert {p["key"]: p["calculated_weeks"] for p in fe["phases"]} == CALCULATED
    build = next(p for p in fe["phases"] if p["key"] == "build")
    assert (build["start_week"], build["end_week"]) == (5, 14) and fe["phases"][-1]["end_week"] == 21
    # derived, sprints[] and the phases agree
    assert (fe["derived"]["total_weeks"], fe["derived"]["build_weeks"], fe["derived"]["sprints"]) == (21, 10, 5)
    assert [(s["start_week"], s["end_week"]) for s in fe["sprints"]] == [(5, 6), (7, 8), (9, 10), (11, 12), (13, 14)]
    # the plan and every total are of the adjusted timeline
    assert all(len(row["weekly_hours"]) == 21 for row in fe["rows"])
    t, was = fe["totals"], before["full_estimate"]["totals"]
    for key in ("staffed_hours", "revenue", "contingency", "revenue_with_contingency", "margin", "margin_before_contingency"):
        assert t[key] != was[key], key
    assert d(t["staffed_hours"]) == sum(d(row["hours"]) for row in fe["rows"])
    assert d(t["revenue"]) == sum(d(row["revenue"]) for row in fe["rows"]) == sum(d(l["revenue"]) for l in fe["lines"])
    assert d(t["scope_hours"]) == d(was["scope_hours"]) and fe["derived"]["size"] == before["full_estimate"]["derived"]["size"]
    # what is on record, and the calculated figures beside the adjusted ones
    assert [(a["phase"], a["delta_weeks"], a["delta_sprints"], a["reason"], a["adjusted_by"]) for a in body["timeline_adjustments"]] == [
        ("build", 0, 1, None, "tester@zennify.com")]
    tl = fe["adjustments"]["timeline"]
    assert (tl["base_total_weeks"], tl["total_weeks"], tl["base_build_weeks"], tl["build_weeks"], tl["base_sprints"], tl["sprints"]) == (19, 21, 8, 10, 4, 5)
    assert d(tl["rule_totals"]["staffed_hours"]) == WORKED["staffed_hours"] and d(tl["rule_totals"]["revenue"]) == WORKED["revenue"]
    assert "cost" not in tl["rule_totals"] and "cost" not in t                 # the tester holds no margin role
    # the checks say so; the staffing plan itself is not hand-adjusted
    checks = {c["code"]: c for c in body["checks"]}
    assert checks["TIMELINE_ADJUSTED"]["ok"] is False and "Build +2 weeks (+1 sprint); 21 weeks in place of 19" in checks["TIMELINE_ADJUSTED"]["text"]
    assert checks["STAFFING_ADJUSTED"]["ok"] is True and checks["TOTALS"]["ok"] is True
    # the stored run is what was answered, and the list shows the adjusted run
    again = _get(client, rev)
    assert again["full_estimate"]["totals"] == t and again["calculation_stale"] is False
    row = next(e for e in client.get("/api/estimates", headers=TESTER).json()["estimates"] if e["latest_revision_id"] == rev)
    assert row["total_weeks"] == 21 and d(row["staffed_hours"]) == d(t["staffed_hours"]) and row["adjusted"] is True


def test_cost_and_the_calculated_cost_reach_only_a_margin_viewer(client, conn, writer):
    grant(conn, "margin.viewer@zennify.com", "MARGIN_VIEWER")
    _est, rev = worked_estimate(client, name="timeline routes: margin", headers=MARGIN_VIEWER)
    assert calculate(client, rev, headers=MARGIN_VIEWER).status_code == 200
    fe = _put(client, rev, headers=MARGIN_VIEWER, phase="build", delta_sprints=1).json()["full_estimate"]
    assert d(fe["adjustments"]["timeline"]["rule_totals"]["cost"]) == WORKED["cost"]
    assert d(fe["totals"]["cost"]) == sum(d(row["cost"]) for row in fe["rows"]) != WORKED["cost"]


# ---- a difference, not a step; set then clear ---------------------------------------------------------------
def test_a_difference_is_whole_not_a_step_and_a_field_left_out_stays(client, conn, rev):
    assert _weeks(_put(client, rev, phase="uat", delta_weeks=1).json()["full_estimate"])["uat"] == 3
    before = _counts(conn)
    r = _put(client, rev, phase="uat", delta_weeks=1)                          # the same difference again: nothing changes
    assert r.status_code == 200 and r.json()["changed"] == 0 and _weeks(r.json()["full_estimate"])["uat"] == 3 and _counts(conn) == before
    # Build: sprints, then weeks; each call leaves the other figure as it is on record
    _put(client, rev, phase="build", delta_sprints=1)
    fe = _put(client, rev, phase="build", delta_weeks=-1).json()["full_estimate"]
    assert _saved(conn, rev)["build"] == (-1, 1, None) and _weeks(fe)["build"] == 9
    assert fe["derived"]["sprints"] == len(fe["sprints"]) == 5 and fe["sprints"][-1]["weeks"] == 1
    fe = _put(client, rev, phase="build", delta_sprints=0).json()["full_estimate"]
    assert _saved(conn, rev)["build"] == (-1, 0, None) and _weeks(fe)["build"] == 7
    # 0 returns the phase to the calculated length and removes its row
    fe = _put(client, rev, phase="build", delta_weeks=0).json()["full_estimate"]
    assert "build" not in _saved(conn, rev) and _weeks(fe)["build"] == 8 and _weeks(fe)["uat"] == 3


def test_set_then_clear_returns_the_calculated_figures_exactly(client, conn, rev):
    before = _get(client, rev)
    for phase, delta in (("build", {"delta_sprints": 2}), ("disc", {"delta_weeks": 1}), ("post", {"delta_weeks": -2})):
        assert _put(client, rev, phase=phase, **delta).status_code == 200
    adjusted = _get(client, rev)["full_estimate"]
    assert adjusted["derived"]["total_weeks"] == 19 + 4 + 1 - 2 and _weeks(adjusted)["post"] == 0
    post = next(p for p in adjusted["phases"] if p["key"] == "post")
    assert post["start_week"] is None and post["end_week"] is None and len(adjusted["phases"]) == 8      # a phase at zero stays listed
    r = client.delete(URL.format(rev), headers=TESTER)
    assert r.status_code == 200 and r.json()["cleared"] == 3 and _saved(conn, rev) == {}
    after = r.json()
    assert after["timeline_adjustments"] == [] and after["full_estimate"]["adjustments"] is None
    for key in ("phases", "sprints", "derived", "totals", "rows", "lines", "explanations", "description"):
        assert after["full_estimate"][key] == before["full_estimate"][key], key
    assert {c["code"]: c["ok"] for c in after["checks"]} == {c["code"]: c["ok"] for c in before["checks"]}
    assert after["latest_run"]["input_hash"] == before["latest_run"]["input_hash"]                       # no adjustment: the hash it always had
    assert client.delete(URL.format(rev), headers=TESTER).json()["cleared"] == 0


@pytest.mark.parametrize("phase", list(CALCULATED))
def test_a_week_more_and_a_week_fewer_on_every_phase(client, conn, rev, phase):
    for delta in (1, -1):
        fe = _put(client, rev, phase=phase, delta_weeks=delta).json()["full_estimate"]
        assert _weeks(fe) == {**CALCULATED, phase: CALCULATED[phase] + delta} and fe["derived"]["total_weeks"] == 19 + delta
        assert all(len(row["weekly_hours"]) == 19 + delta for row in fe["rows"])
        assert fe["adjustments"]["timeline"]["phases"][0]["phase"] == phase


# ---- the reason ---------------------------------------------------------------------------------------------
def test_a_reason_is_optional_is_kept_and_is_shown_in_how_it_was_produced(client, conn, rev):
    def entry(fe):
        return next((e for e in fe["description"] if e["key"] == "timeline_adjusted"), None)

    assert entry(_get(client, rev)["full_estimate"]) is None
    fe = _put(client, rev, phase="build", delta_sprints=1).json()["full_estimate"]                # no reason: accepted
    said = entry(fe)
    assert said["group"] == "Timeline" and said["value"] == "21 weeks in place of 19"
    assert "Build was lengthened by 2 weeks, from 8 to 10 (1 sprint more)." in said["text"]
    assert "2,320 hours for $527,625" in said["text"] and not any(label == "Reason" for label, _t in said["working"])
    fe = _put(client, rev, phase="build", delta_sprints=1, reason="  The client's release window moved  ").json()["full_estimate"]
    assert _saved(conn, rev)["build"] == (0, 1, "The client's release window moved")
    assert ["Reason", "Build: The client's release window moved."] in entry(fe)["working"]
    assert fe["adjustments"]["timeline"]["phases"][0]["reason"] == "The client's release window moved"
    _put(client, rev, phase="build", delta_sprints=2)                                             # a reason left out stays
    assert _saved(conn, rev)["build"] == (0, 2, "The client's release window moved")
    body = _put(client, rev, phase="build", reason="").json()                                     # an empty one removes it
    assert _saved(conn, rev)["build"] == (0, 2, None) and body["timeline_adjustments"][0]["reason"] is None
    # the phase's own entry states the rules' weeks and the adjusted ones
    build = next(e for e in body["full_estimate"]["description"] if e["key"] == "phase:build")
    assert build["value"] == "12 weeks" and "By the rules Build runs for 8 weeks" in build["text"] and "adjusted by hand to 12 weeks" in build["text"]


# ---- refusals -----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("body,code", [
    ({"phase": "design", "delta_weeks": 1}, "UNKNOWN_PHASE"),
    ({"phase": "uat", "delta_sprints": 1}, "SPRINTS_ON_BUILD_ONLY"),
    ({"phase": "uat", "delta_sprints": 0}, "SPRINTS_ON_BUILD_ONLY"),
    ({"phase": "uat"}, "NOTHING_TO_ADJUST"),
    ({"phase": "uat", "delta_weeks": -3}, "PHASE_BELOW_ZERO"),
    ({"phase": "golive", "delta_weeks": -2}, "PHASE_BELOW_ZERO"),
    ({"phase": "build", "delta_sprints": -4}, "BUILD_BELOW_ONE_SPRINT"),
    ({"phase": "build", "delta_weeks": -7}, "BUILD_BELOW_ONE_SPRINT"),
])
def test_each_refusal_has_a_code_and_a_sentence_and_writes_nothing(client, conn, rev, body, code):
    before = _counts(conn)
    r = client.put(URL.format(rev), headers=TESTER, json=body)
    assert r.status_code == 422, r.text
    detail = r.json()["detail"]
    assert detail["code"] == code and len(detail["rule"]) > 20 and _counts(conn) == before


def test_the_lowest_a_phase_can_go_is_accepted_and_the_request_model_refuses_the_rest(client, conn, rev):
    assert _weeks(_put(client, rev, phase="build", delta_sprints=-3).json()["full_estimate"])["build"] == 2      # one sprint: allowed
    assert _weeks(_put(client, rev, phase="uat", delta_weeks=-2).json()["full_estimate"])["uat"] == 0            # zero weeks: allowed
    for bad in ({"phase": "uat", "delta_weeks": 1.5}, {"phase": "uat", "delta_weeks": 521}, {"phase": "uat", "delta_weeks": 1, "weeks": 3}):
        assert client.put(URL.format(rev), headers=TESTER, json=bad).status_code == 422


def test_a_revision_with_no_calculation_is_refused(client, conn, writer):
    _est, rev = worked_estimate(client, name="timeline routes: not calculated")
    r = _put(client, rev, phase="build", delta_sprints=1)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "NOT_CALCULATED" and _saved(conn, rev) == {}


def test_a_scope_that_fails_a_gate_is_refused_before_anything_is_written(client, conn, rev):
    conn.execute("UPDATE estimate.estimate_line SET snap_role = 'Change Management Consultant', snap_platform = 'Change Management' "
                 "WHERE revision_id = %s", (rev,))
    before = _counts(conn)
    r = _put(client, rev, phase="build", delta_sprints=1)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "ESTIMATE_GATES_FAILED" and _counts(conn) == before


def test_another_person_and_a_frozen_revision_are_refused_and_the_database_holds_the_line(client, conn, writer):
    est, rev = worked_estimate(client, name="timeline routes: frozen")
    assert calculate(client, rev).status_code == 200
    grant(conn, "someone.else@zennify.com")
    other = {"X-Dev-User": "someone.else@zennify.com"}
    assert _put(client, rev, headers=other, phase="build", delta_sprints=1).status_code == 403
    assert client.get(URL.format(rev), headers=other).status_code == 403
    assert client.delete(URL.format(rev), headers=other).status_code == 403
    assert _put(client, rev, phase="build", delta_sprints=1, reason="agreed").status_code == 200
    new = client.post(f"/api/estimates/{est}/revisions", headers=TESTER).json()                          # rev is now SUPERSEDED
    for r in (_put(client, rev, phase="uat", delta_weeks=1), client.delete(URL.format(rev), headers=TESTER)):
        assert r.status_code == 409 and r.json()["detail"]["code"] == "REVISION_IMMUTABLE"
    listed = client.get(URL.format(rev), headers=TESTER)                                                  # reading a frozen revision is allowed
    assert listed.status_code == 200 and [(a["phase"], a["delta_sprints"]) for a in listed.json()["adjustments"]] == [("build", 1)]
    # the trigger, under the application's own role: a frozen revision's timeline adjustments cannot change
    import psycopg
    for statement in ("UPDATE estimate.timeline_adjustment SET delta_weeks = 3 WHERE revision_id = %s",
                      "DELETE FROM estimate.timeline_adjustment WHERE revision_id = %s",
                      "INSERT INTO estimate.timeline_adjustment (revision_id, phase_key, delta_weeks, adjusted_by) VALUES (%s, 'uat', 1, 'x')"):
        with pytest.raises(psycopg.errors.CheckViolation) as refused_by:
            with conn.transaction():
                conn.execute(statement, (rev,))
        assert refused_by.value.diag.constraint_name == "revision_is_frozen"
    # the copy to the new revision: the adjustment and its reason come with it, applied at its next calculation
    new_rev = new["revision_id"]
    assert _saved(conn, new_rev) == {"build": (0, 1, "agreed")}
    assert _get(client, new_rev)["timeline_adjustments"][0]["phase"] == "build"
    assert calculate(client, new_rev).status_code == 200
    assert _weeks(_get(client, new_rev)["full_estimate"])["build"] == 10


def test_the_table_refuses_what_is_not_an_adjustment(conn, rev):
    import psycopg
    for values in ("('{r}', 'uat', 0, 0, 'x')", "('{r}', 'uat', 1, 1, 'x')", "('{r}', 'design', 1, 0, 'x')", "('{r}', 'uat', 521, 0, 'x')"):
        with pytest.raises(psycopg.errors.CheckViolation):
            with conn.transaction():
                conn.execute("INSERT INTO estimate.timeline_adjustment (revision_id, phase_key, delta_weeks, delta_sprints, adjusted_by) VALUES "
                             + values.format(r=rev))


# ---- the audit ----------------------------------------------------------------------------------------------
def test_each_change_is_audited_with_before_and_after(client, conn, rev):
    _put(client, rev, phase="build", delta_sprints=1, reason="agreed")
    _put(client, rev, phase="build", delta_weeks=1)
    client.delete(URL.format(rev), headers=TESTER)
    set_rows = _audit(conn, rev, "ADJUST_TIMELINE")
    assert set_rows[0] == {"phase": "build", "before": None, "after": {"delta_weeks": 0, "delta_sprints": 1, "reason": "agreed"}}
    assert set_rows[1]["before"] == set_rows[0]["after"] and set_rows[1]["after"] == {"delta_weeks": 1, "delta_sprints": 1, "reason": "agreed"}
    assert _audit(conn, rev, "CLEAR_TIMELINE_ADJUSTMENTS") == [{"cleared": [{"phase": "build", "delta_weeks": 1, "delta_sprints": 1, "reason": "agreed"}]}]
    events = conn.execute("SELECT count(*) AS n FROM insight.estimate_event WHERE revision_id = %s AND event_type = 'CALCULATED'", (rev,)).fetchone()["n"]
    assert events == 4                                                                  # the first calculation and one for each change


# ---- with hand staffing adjustments -------------------------------------------------------------------------
def test_hand_staffing_hours_are_kept_on_their_weeks_through_a_timeline_adjustment(client, conn, rev):
    """The owner's ruling (2026-12-12): the staffing hours set by hand in the roles are maintained for every timeline
    adjustment made. Project Manager set to 15 h in weeks 1 to 19; the timeline then grows to 21 weeks."""
    staffing = f"/api/revisions/{rev}/staffing-adjustments"
    assert client.put(staffing, headers=TESTER, json={"row_key": "pm", "hours": 15, "scope": "row"}).status_code == 200
    body = _put(client, rev, phase="build", delta_sprints=1).json()
    assert body["dropped_adjustments"] == [] and len(body["staffing_adjustments"]) == 19
    pm = rows_by_key(body["full_estimate"])["pm"]
    assert [d(h) for h in pm["weekly_hours"][:19]] == [D(15)] * 19                      # the hand hours, each on its own week
    assert pm["weekly_hours"][19] == pm["weekly_hours"][20] != 15                       # the two new weeks: the rules' figure
    checks = {c["code"]: c["ok"] for c in body["checks"]}
    assert checks["STAFFING_ADJUSTED"] is False and checks["TIMELINE_ADJUSTED"] is False
    assert set(body["full_estimate"]["adjustments"]) >= {"applied", "rows", "rule_totals", "difference", "timeline"}
    # a shorter timeline: the hand hours of the weeks that are gone are dropped and listed, the rest stay
    body = _put(client, rev, phase="post", delta_weeks=-2).json()                       # 21 − 2 = 19 weeks: all 19 still in the plan
    assert body["dropped_adjustments"] == []
    client.delete(URL.format(rev), headers=TESTER)
    body = _put(client, rev, phase="post", delta_weeks=-2).json()                       # 19 − 2 = 17 weeks
    assert [(g["row_key"], g["week_no"], g["reason"]) for g in body["dropped_adjustments"]] == [("pm", 18, "WEEK_NOT_IN_PLAN"), ("pm", 19, "WEEK_NOT_IN_PLAN")]
    assert len(body["staffing_adjustments"]) == 17
    assert [d(h) for h in rows_by_key(body["full_estimate"])["pm"]["weekly_hours"]] == [D(15)] * 17


def test_a_timeline_adjustment_the_scope_can_no_longer_take_is_dropped_and_listed_at_the_next_calculation(client, conn, rev):
    """Build −3 sprints leaves one sprint. The scope then shrinks to a build the rules give fewer sprints: the saved
    difference would take Build below one sprint, so it is dropped and listed, and the calculation is not refused."""
    assert _put(client, rev, phase="build", delta_sprints=-3).status_code == 200
    assert _put(client, rev, phase="uat", delta_weeks=1).status_code == 200
    conn.execute("UPDATE estimate.estimate_line SET snap_level_1_hours = 40, snap_level_2_hours = 40, snap_level_3_hours = 40 WHERE revision_id = %s", (rev,))
    assert _get(client, rev)["calculation_stale"] is True
    done = calculate(client, rev)
    assert done.status_code == 200, done.text
    dropped = done.json()["dropped_timeline_adjustments"]
    assert [(g["phase"], g["delta_sprints"], g["reason"]) for g in dropped] == [("build", -3, "BUILD_BELOW_ONE_SPRINT")]
    assert _saved(conn, rev) == {"uat": (1, 0, None)}                                   # the one it can still take stays
    after = _get(client, rev)
    assert after["calculation_stale"] is False and [a["phase"] for a in after["timeline_adjustments"]] == ["uat"]


def test_try_changes_runs_on_the_adjusted_timeline_and_writes_nothing(client, conn, rev):
    _put(client, rev, phase="build", delta_sprints=1)
    before = _counts(conn)
    tried = client.post(f"/api/revisions/{rev}/try", headers=TESTER, json={"risk": "High"})
    assert tried.status_code == 200, tried.text
    assert tried.json()["tried"]["derived"]["total_weeks"] == 21 and tried.json()["tried"]["adjustments"]["timeline"]["base_total_weeks"] == 19
    assert _counts(conn) == before


# ---- listing ------------------------------------------------------------------------------------------------
def test_the_list_gives_each_phase_its_calculated_weeks_and_its_floor(client, conn, rev):
    empty = client.get(URL.format(rev), headers=TESTER).json()
    assert empty["adjustments"] == [] and {p["key"]: (p["calculated_weeks"], p["weeks"], p["lowest_weeks"]) for p in empty["phases"]} == {
        k: (w, w, 2 if k == "build" else 0) for k, w in CALCULATED.items()}
    _put(client, rev, phase="build", delta_sprints=1, reason="agreed")
    listed = client.get(URL.format(rev), headers=TESTER).json()
    build = next(p for p in listed["phases"] if p["key"] == "build")
    assert (build["calculated_weeks"], build["weeks"], build["delta_weeks"], build["delta_sprints"]) == (8, 10, 0, 1)
    assert listed["totals"] == {"calculated_total_weeks": 19, "total_weeks": 21, "calculated_sprints": 4, "sprints": 5, "sprint_length_weeks": 2}
    assert next(p for p in listed["phases"] if p["key"] == "uat")["delta_sprints"] is None


# ---- the connector ------------------------------------------------------------------------------------------
def test_the_two_connector_tools_set_and_clear_and_refuse_as_the_routes_do(client, conn, rev):
    headers = bearer(client)
    body = data(client, headers, "set_timeline_adjustment", revision_id=rev, phase="build", delta_sprints=1, reason="client's window")
    assert body["full_estimate"]["derived"]["total_weeks"] == 21 and body["timeline_adjustments"][0]["reason"] == "client's window"
    assert data(client, headers, "get_revision", revision_id=rev, detail="summary")["timeline_adjustments"][0]["delta_sprints"] == 1
    assert data(client, headers, "list_timeline_adjustments", revision_id=rev)["totals"]["total_weeks"] == 21
    no = refused(client, headers, "set_timeline_adjustment", revision_id=rev, phase="uat", delta_weeks=-9)
    assert "PHASE_BELOW_ZERO" in str(no)
    back = data(client, headers, "clear_timeline_adjustments", revision_id=rev)
    assert back["cleared"] == 1 and back["full_estimate"]["derived"]["total_weeks"] == 19 and back["timeline_adjustments"] == []
    grant(conn, "someone.else@zennify.com")
    assert refused(client, bearer(client, email="someone.else@zennify.com"), "set_timeline_adjustment", revision_id=rev, phase="uat", delta_weeks=1)
