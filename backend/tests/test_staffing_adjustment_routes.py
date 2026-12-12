"""The staffing adjustment routes, the saved contingency tick and My Estimates as saved (PLAN.md §52.7,
§52.16, §53.4 P7; document 09 TRD-V2-API-007..009). Every change recalculates the revision and answers
with its full estimate, so adjusted cells are never shown beside stale totals. Expected figures are
worked by hand from the table of refined_estimates.py (hours × the rate card).
"""
from decimal import Decimal as D

import pytest
from conftest import TESTER, grant
from refined_estimates import PLATFORM, TOTAL_WEEKS, WORKED_ROWS, add_line, calculate, d, money, raw_line, rows_by_key, worked_estimate

MARGIN_VIEWER = {"X-Dev-User": "margin.viewer@zennify.com"}
DEV = f"lane:{PLATFORM}|developer|ft"
OUTPUTS = ("estimate.calculation_run", "estimate.staffing_adjustment", "estimate.staffing_row", "audit.audit_event", "insight.estimate_event")


@pytest.fixture
def rev(client, conn, writer):
    _est, revision = worked_estimate(client, name="adjustment routes")
    assert calculate(client, revision).status_code == 200
    return revision


def _put(client, rev, headers=TESTER, **body):
    return client.put(f"/api/revisions/{rev}/staffing-adjustments", headers=headers, json=body)


def _cells(conn, rev):
    return {(r["row_key"], r["week_no"]): r["hours"] for r in conn.execute(
        "SELECT row_key, week_no, hours FROM estimate.staffing_adjustment WHERE revision_id = %s", (rev,)).fetchall()}


def _counts(conn):
    return {t: conn.execute(f"SELECT count(*) AS n FROM {t}").fetchone()["n"] for t in OUTPUTS}


# ---- setting ------------------------------------------------------------------------------------------------
def test_the_whole_row_in_one_entry_recalculates_and_answers_with_the_full_estimate(client, conn, rev):
    """Project Manager 20 → 15 h in every week it is staffed: 285 h, revenue 503,400 for the estimate."""
    runs = conn.execute("SELECT count(*) AS n FROM estimate.calculation_run WHERE revision_id = %s", (rev,)).fetchone()["n"]
    r = _put(client, rev, row_key="pm", hours=15, scope="row")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["revision_id"] == rev and body["calculation_stale"] is False
    fe = body["full_estimate"]
    assert d(rows_by_key(fe)["pm"]["hours"]) == 285 and d(fe["totals"]["staffed_hours"]) == 2225 and d(fe["totals"]["revenue"]) == 503400
    assert sorted(_cells(conn, rev)) == [("pm", w) for w in range(1, 20)]
    assert conn.execute("SELECT count(*) AS n FROM estimate.calculation_run WHERE revision_id = %s", (rev,)).fetchone()["n"] == runs + 1
    assert [(a["row_key"], a["week_no"], d(a["hours"]), d(a["rule_hours"])) for a in body["staffing_adjustments"]] == [("pm", w, 15, 20) for w in range(1, 20)]
    assert all(a["adjusted_by"] == "tester@zennify.com" for a in body["staffing_adjustments"])


def test_the_whole_row_of_a_role_that_starts_later_is_the_weeks_the_rules_staff_it(client, conn, rev):
    """Offshore QA is staffed from the first Build week (week 5) to week 19: 15 weeks at 20 h. Its whole row at 10 h is 150 h."""
    fe = _put(client, rev, row_key="qa", hours=10, scope="row").json()["full_estimate"]
    assert sorted(w for (_k, w) in _cells(conn, rev)) == list(range(5, 20))
    assert d(rows_by_key(fe)["qa"]["hours"]) == 150


@pytest.mark.parametrize("phase,weeks", [("build", range(5, 13)), ("after_build", range(13, 20)), ("uat", range(13, 15)),
                                         ("disc", range(2, 4)), ("post", range(18, 20)), ("pre", range(1, 2))])
def test_a_phase_in_one_entry(client, conn, rev, phase, weeks):
    """The phases of the worked estimate: pre 1, discovery 2–3, sprint 0 4, build 5–12, UAT 13–14, training 15–16, go-live 17, post 18–19."""
    r = _put(client, rev, row_key="pm", hours=5, scope="phase", phase=phase)
    assert r.status_code == 200, r.text
    assert sorted(w for (_k, w) in _cells(conn, rev)) == list(weeks)
    assert d(rows_by_key(r.json()["full_estimate"])["pm"]["hours"]) == 380 - 15 * len(weeks)


def test_a_run_of_weeks_and_one_week_and_a_cell_typed_directly(client, conn, rev):
    r = _put(client, rev, row_key=DEV, hours=30, scope="weeks", from_week=7, to_week=9)       # 40 → 30 in three build weeks
    assert r.status_code == 200 and sorted(_cells(conn, rev)) == [(DEV, 7), (DEV, 8), (DEV, 9)]
    r = _put(client, rev, row_key=DEV, hours=0, scope="week", week_no=19)                     # the last post-build week: 20 → 0
    fe = r.json()["full_estimate"]
    assert d(rows_by_key(fe)[DEV]["hours"]) == 460 - 30 - 20
    assert d(fe["totals"]["revenue"]) == 527625 - 50 * 230
    r = _put(client, rev, row_key="pc", hours="7.5", scope="week", week_no=1)                 # a fraction is a number of hours
    assert d(rows_by_key(r.json()["full_estimate"])["pc"]["weekly_hours"][0]) == D("7.5")


def test_setting_a_week_to_the_rules_own_figure_removes_the_adjustment(client, conn, rev):
    _put(client, rev, row_key="pm", hours=15, scope="weeks", from_week=1, to_week=3)
    r = _put(client, rev, row_key="pm", hours=20, scope="week", week_no=2)                    # 20 is what the rules gave
    assert r.status_code == 200 and sorted(_cells(conn, rev)) == [("pm", 1), ("pm", 3)]
    r = _put(client, rev, row_key="pm", hours=20, scope="row")
    body = r.json()
    assert _cells(conn, rev) == {} and body["staffing_adjustments"] == [] and body["full_estimate"]["adjustments"] is None
    assert d(body["full_estimate"]["totals"]["staffed_hours"]) == 2320


def test_a_setting_that_changes_nothing_makes_no_run(client, conn, rev):
    before = _counts(conn)
    r = _put(client, rev, row_key="pm", hours=20, scope="row")                                # already the rules' figure everywhere
    assert r.status_code == 200 and _counts(conn) == before


# ---- refusals ------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("row_key", ["sa|Marketing Cloud", "cm", "", "PM", "lane:Data Cloud|developer|ft"])
def test_a_row_the_rules_did_not_produce_is_refused(client, conn, rev, row_key):
    before = _counts(conn)
    r = _put(client, rev, row_key=row_key, hours=10, scope="row")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "UNKNOWN_STAFFING_ROW", r.text
    assert sorted(r.json()["detail"]["rows"]) == sorted(WORKED_ROWS) and _counts(conn) == before


@pytest.mark.parametrize("body", [
    {"scope": "week", "week_no": 20}, {"scope": "week", "week_no": 0}, {"scope": "weeks", "from_week": 18, "to_week": 20},
    {"scope": "weeks", "from_week": 9, "to_week": 7}, {"scope": "week"}, {"scope": "weeks", "from_week": 3}, {"scope": "phase"},
    {"scope": "phase", "phase": "sprint 9"}, {"scope": "fortnight"},
])
def test_a_week_outside_the_project_or_a_scope_that_names_none_is_refused(client, conn, rev, body):
    before = _counts(conn)
    r = _put(client, rev, row_key="pm", hours=10, **body)
    assert r.status_code == 422 and r.json()["detail"]["code"] in ("WEEK_OUTSIDE_PROJECT", "VALIDATION"), r.text
    assert _counts(conn) == before


def test_negative_hours_are_refused_and_hours_above_the_weekly_maximum_are_not(client, conn, rev):
    r = _put(client, rev, row_key="pm", hours=-1, scope="week", week_no=1)
    assert r.status_code == 422
    r = _put(client, rev, row_key="pm", hours=60, scope="week", week_no=1)                    # P5 is 40: reported, never refused
    assert r.status_code == 200 and "ADJUSTED_ABOVE_WEEKLY_MAXIMUM" in [c["code"] for c in r.json()["full_estimate"]["checks"]]


def test_a_frozen_revision_and_another_persons_revision_are_refused(client, conn, writer):
    est, rev = worked_estimate(client, name="adjustment routes: frozen")
    assert calculate(client, rev).status_code == 200
    grant(conn, "someone.else@zennify.com")
    other = {"X-Dev-User": "someone.else@zennify.com"}
    assert _put(client, rev, headers=other, row_key="pm", hours=15, scope="row").status_code == 403
    assert client.get(f"/api/revisions/{rev}/staffing-adjustments", headers=other).status_code == 403
    assert client.delete(f"/api/revisions/{rev}/staffing-adjustments", headers=other).status_code == 403
    assert _put(client, rev, row_key="pm", hours=15, scope="week", week_no=1).status_code == 200
    client.post(f"/api/estimates/{est}/revisions", headers=TESTER)                             # rev is now SUPERSEDED
    for r in (_put(client, rev, row_key="pm", hours=10, scope="row"), client.delete(f"/api/revisions/{rev}/staffing-adjustments", headers=TESTER)):
        assert r.status_code == 409 and r.json()["detail"]["code"] == "REVISION_IMMUTABLE"
    listed = client.get(f"/api/revisions/{rev}/staffing-adjustments", headers=TESTER)          # reading a frozen revision is allowed
    assert listed.status_code == 200 and [(a["row_key"], a["week_no"]) for a in listed.json()["adjustments"]] == [("pm", 1)]


def test_a_scope_that_fails_a_gate_cannot_be_adjusted(client, conn, rev):
    # CHANGED 2026-11-19 (PLAN.md §53.9 answer 16): the scope fails G4 (no build hours); it failed G2, which now informs
    conn.execute("UPDATE estimate.estimate_line SET snap_role = 'Change Management Consultant', snap_platform = 'Change Management' "
                 "WHERE revision_id = %s", (rev,))
    before = _counts(conn)
    r = _put(client, rev, row_key="pm", hours=15, scope="row")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "ESTIMATE_GATES_FAILED" and _counts(conn) == before


# ---- listing and clearing --------------------------------------------------------------------------------------
def test_listing_gives_each_adjusted_cell_with_the_rules_figure_and_the_rows_that_can_be_adjusted(client, conn, rev):
    empty = client.get(f"/api/revisions/{rev}/staffing-adjustments", headers=TESTER).json()
    assert empty["adjustments"] == [] and empty["total_weeks"] == TOTAL_WEEKS
    assert [r["row_key"] for r in empty["rows"]] == list(WORKED_ROWS)
    pm = next(r for r in empty["rows"] if r["row_key"] == "pm")
    assert (pm["staffing_role"], pm["platform_scope"], [d(w) for w in pm["rule_weekly_hours"]]) == ("Project Manager", "All", [D(20)] * 19)
    assert [(p["key"], p["start_week"], p["end_week"]) for p in empty["phases"]][3] == ("build", 5, 12)
    _put(client, rev, row_key="qa", hours=5, scope="weeks", from_week=3, to_week=5)
    listed = client.get(f"/api/revisions/{rev}/staffing-adjustments", headers=TESTER).json()
    assert [(a["row_key"], a["week_no"], d(a["hours"]), d(a["rule_hours"])) for a in listed["adjustments"]] == [("qa", 3, 5, 0), ("qa", 4, 5, 0), ("qa", 5, 5, 20)]


def test_clearing_a_cell_a_range_a_row_and_everything(client, conn, rev):
    _put(client, rev, row_key="pm", hours=15, scope="row")
    _put(client, rev, row_key="ba", hours=10, scope="row")

    def clear(**params):
        r = client.delete(f"/api/revisions/{rev}/staffing-adjustments", headers=TESTER, params=params)
        assert r.status_code == 200, r.text
        return r.json()

    out = clear(row_key="pm", week_no=1)
    assert out["cleared"] == 1 and ("pm", 1) not in _cells(conn, rev) and len(_cells(conn, rev)) == 37
    out = clear(row_key="pm", from_week=2, to_week=10)
    assert out["cleared"] == 9 and sorted(w for (k, w) in _cells(conn, rev) if k == "pm") == list(range(11, 20))
    out = clear(row_key="pm")                                                                  # "Back to the rules" for the row
    assert out["cleared"] == 9 and {k for (k, _w) in _cells(conn, rev)} == {"ba"}
    assert d(rows_by_key(out["full_estimate"])["pm"]["hours"]) == 380 and d(rows_by_key(out["full_estimate"])["ba"]["hours"]) == 190
    out = clear()                                                                              # "Clear all adjustments"
    assert out["cleared"] == 19 and _cells(conn, rev) == {}
    assert out["full_estimate"]["adjustments"] is None and d(out["full_estimate"]["totals"]["staffed_hours"]) == 2320
    before = _counts(conn)
    assert clear()["cleared"] == 0 and _counts(conn) == before                                 # nothing to clear: no run
    assert client.delete(f"/api/revisions/{rev}/staffing-adjustments", headers=TESTER, params={"week_no": 3}).status_code == 422   # a week needs its row


# ---- the preview for the screen's live totals --------------------------------------------------------------------
def test_a_preview_gives_the_adjusted_totals_and_writes_nothing(client, conn, rev):
    """Proposed, not saved: Project Manager at 15 h in all 19 weeks. Revenue 503,400; with 5 % contingency
    528,570. The margin without contingency for an estimator with no role: (503,400 − 191,085) / 503,400."""
    before = _counts(conn)
    proposed = [{"row_key": "pm", "week_no": w, "hours": 15} for w in range(1, 20)]
    r = client.post(f"/api/revisions/{rev}/staffing-adjustments/preview", headers=TESTER, json={"adjustments": proposed})
    assert r.status_code == 200, r.text
    out = r.json()
    want = money(503400, 191085, "0.05")
    t = out["totals"]
    assert (d(t["staffed_hours"]), d(t["revenue"]), d(t["contingency"]), d(t["revenue_with_contingency"])) == (2225, want["revenue"], want["contingency"], want["revenue_with_contingency"])
    assert d(t["margin"]) == want["margin"] and d(t["margin_before_contingency"]) == want["margin_before_contingency"]
    assert "cost" not in t and not any("cost" in r_ or "cost_rate" in r_ for r_ in out["rows"])
    pm = next(x for x in out["rows"] if x["row_key"] == "pm")
    assert (d(pm["hours"]), d(pm["revenue"]), d(pm["rule_hours"])) == (285, 72675, 380)
    assert [d(w) for w in out["week_totals"]][:5] == [D(65), D(65), D(65), D(65), D(145)]       # 70 − 5 before the build; 150 − 5 in it
    assert out["difference"] == {"staffed_hours": -95, "revenue": -24225}
    assert _counts(conn) == before and _cells(conn, rev) == {}
    # a proposed cell lies over the saved ones: the saved week 1 at 10 h is replaced by the proposed 15 h
    _put(client, rev, row_key="pm", hours=10, scope="week", week_no=1)
    out = client.post(f"/api/revisions/{rev}/staffing-adjustments/preview", headers=TESTER, json={"adjustments": proposed}).json()
    assert d(out["totals"]["staffed_hours"]) == 2225
    # and with nothing proposed the preview is the saved plan
    out = client.post(f"/api/revisions/{rev}/staffing-adjustments/preview", headers=TESTER, json={"adjustments": []}).json()
    assert d(out["totals"]["staffed_hours"]) == 2310
    # refusals are the same as when saving
    bad = client.post(f"/api/revisions/{rev}/staffing-adjustments/preview", headers=TESTER, json={"adjustments": [{"row_key": "cm", "week_no": 1, "hours": 5}]})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "UNKNOWN_STAFFING_ROW"
    bad = client.post(f"/api/revisions/{rev}/staffing-adjustments/preview", headers=TESTER, json={"adjustments": [{"row_key": "pm", "week_no": 40, "hours": 5}]})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "WEEK_OUTSIDE_PROJECT"


def test_a_margin_viewer_previews_the_cost_too(client, conn, writer):
    grant(conn, MARGIN_VIEWER["X-Dev-User"], "MARGIN_VIEWER")
    _est, rev = worked_estimate(client, name="adjustment routes: preview cost", headers=MARGIN_VIEWER)
    assert calculate(client, rev, headers=MARGIN_VIEWER).status_code == 200
    out = client.post(f"/api/revisions/{rev}/staffing-adjustments/preview", headers=MARGIN_VIEWER,
                      json={"adjustments": [{"row_key": "pm", "week_no": w, "hours": 15} for w in range(1, 20)]}).json()
    assert d(out["totals"]["cost"]) == 191085 and out["difference"]["cost"] == -8550
    assert d(next(x for x in out["rows"] if x["row_key"] == "pm")["cost"]) == 25650


# ---- the saved tick and My Estimates as saved ----------------------------------------------------------------------
def test_the_tick_is_saved_through_the_settings_route_and_changes_no_run(client, conn, rev):
    payload = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    assert payload["include_contingency"] is False
    runs = conn.execute("SELECT count(*) AS n FROM estimate.calculation_run WHERE revision_id = %s", (rev,)).fetchone()["n"]
    r = client.put(f"/api/revisions/{rev}/settings", headers=TESTER, json={"include_contingency": True})
    assert r.status_code == 200 and r.json()["include_contingency"] is True
    after = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    assert after["include_contingency"] is True and after["full_estimate"]["include_contingency"] is True
    assert after["calculation_stale"] is False and after["full_estimate"]["run_id"] == payload["full_estimate"]["run_id"]
    assert conn.execute("SELECT count(*) AS n FROM estimate.calculation_run WHERE revision_id = %s", (rev,)).fetchone()["n"] == runs
    assert client.put(f"/api/revisions/{rev}/settings", headers=TESTER, json={"include_contingency": False}).json()["include_contingency"] is False
    assert client.put(f"/api/revisions/{rev}/settings", headers=TESTER, json={"include_contingency": "perhaps"}).status_code == 422


def test_my_estimates_shows_each_estimate_as_it_was_saved(client, conn, writer):
    """Revenue 527,625; at Medium risk the contingency is 26,381.25, so 554,006.25 with it. Saved unticked the list
    shows 527,625; saved ticked, 554,006.25; with the Project Manager row at 15 h and unticked, 503,400."""
    _e1, unticked = worked_estimate(client, name="as saved: unticked")
    _e2, ticked = worked_estimate(client, name="as saved: ticked")
    _e3, adjusted = worked_estimate(client, name="as saved: adjusted")
    _e4, draft = worked_estimate(client, name="as saved: to complete")
    for r in (unticked, ticked, adjusted):
        assert calculate(client, r).status_code == 200
    client.put(f"/api/revisions/{ticked}/settings", headers=TESTER, json={"include_contingency": True})
    _put(client, adjusted, row_key="pm", hours=15, scope="row")
    mine = {e["latest_revision_id"]: e for e in client.get("/api/estimates", headers=TESTER).json()["estimates"]}
    a, b, c, e = mine[unticked], mine[ticked], mine[adjusted], mine[draft]
    assert (a["include_contingency"], d(a["price"]), a["adjusted"], a["to_complete"]) == (False, D("527625"), False, False)
    assert (b["include_contingency"], d(b["price"]), b["adjusted"], b["to_complete"]) == (True, D("554006.25"), False, False)
    assert (c["include_contingency"], d(c["price"]), c["adjusted"], c["to_complete"]) == (False, D("503400"), True, False)
    assert d(a["revenue"]) == 527625 and d(a["revenue_with_contingency"]) == D("554006.25") and d(a["contingency_pct"]) == D("0.05")
    assert a["total_weeks"] == 19 and d(a["staffed_hours"]) == 2320 and d(c["staffed_hours"]) == 2225
    assert (e["price"], e["to_complete"], e["gates_failing"], e["total_weeks"]) == (None, False, [], None)     # never calculated: nothing about the factors (2.1.2, PLAN.md §53.9 answer 17)


# ---- the review of P7 (REVIEW_P6_P8.md A1, A3) ----------------------------------------------------------

def test_a_new_revision_carries_the_tick_and_the_adjustments_of_the_one_it_is_made_from(client, conn, rev):
    """A1. The Project Manager is 20 hours a week for 19 weeks by the rules, 380 hours. Week 1 at 30 makes 390.
    The new revision is the estimate as saved: ticked, and with that adjustment, applied when it is calculated."""
    assert client.put(f"/api/revisions/{rev}/staffing-adjustments", headers=TESTER, json={"row_key": "pm", "hours": 30, "scope": "week", "week_no": 1}).status_code == 200
    assert client.put(f"/api/revisions/{rev}/settings", headers=TESTER, json={"include_contingency": True}).status_code == 200
    est = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["estimate_id"]
    new = client.post(f"/api/estimates/{est}/revisions", headers=TESTER).json()
    assert new["revision_id"] != rev and new["include_contingency"] is True
    assert [(a["row_key"], a["week_no"], d(a["hours"])) for a in new["staffing_adjustments"]] == [("pm", 1, D(30))]
    r = calculate(client, new["revision_id"])
    assert r.status_code == 200, r.text
    fe = r.json()["full_estimate"]
    assert d(rows_by_key(fe)["pm"]["hours"]) == D(390) and fe["adjustments"]["rows"]["pm"]["rule"]["hours"] == 380
    assert fe["include_contingency"] is True
    # the revision it was made from keeps its own
    left = conn.execute("SELECT count(*) AS n FROM estimate.staffing_adjustment WHERE revision_id = %s", (rev,)).fetchone()["n"]
    assert left == 1


@pytest.mark.parametrize("typed, stored", [("12.345", "12.35"), ("12.344", "12.34"), ("12.005", "12.01"), ("0.125", "0.13")])
def test_adjusted_hours_are_rounded_half_up_to_the_cent_as_the_database_stores_them(client, conn, rev, typed, stored):
    """A3. numeric(8,2) rounds a half away from zero; the routes used the banker's rounding, so 12.345 was 12.34
    in the response's arithmetic and 12.35 in the table."""
    r = client.put(f"/api/revisions/{rev}/staffing-adjustments", headers=TESTER, json={"row_key": "pm", "hours": typed, "scope": "week", "week_no": 1})
    assert r.status_code == 200, r.text
    assert d(conn.execute("SELECT hours FROM estimate.staffing_adjustment WHERE revision_id = %s", (rev,)).fetchone()["hours"]) == D(stored)
    assert d(r.json()["staffing_adjustments"][0]["hours"]) == D(stored)
    assert d(rows_by_key(r.json()["full_estimate"])["pm"]["weekly_hours"][0]) == D(stored)
    p = client.post(f"/api/revisions/{rev}/staffing-adjustments/preview", headers=TESTER, json={"adjustments": [{"row_key": "ba", "week_no": 2, "hours": typed}]})
    assert d(next(x for x in p.json()["rows"] if x["row_key"] == "ba")["weekly_hours"][1]) == D(stored)


# ---- the checks, composed once on the server (QA review of P9, item P3) ----------------------------------

# INCOMPLETE_LINES added 2026-11-19 (PLAN.md §53.9 answer 16): the lines G1 names, reported as information
CHECKS = ["UNMAPPED_ROLE", "INCOMPLETE_LINES", "LANE_SHORTFALL", "SCOPED_TRUNCATED", "SCOPED_NOT_STAFFED", "RATIO_CAPPED", "NO_REASON", "FIXED_WITH_QUANTITY", "MISSING_RATE", "MULESOFT_CONSULTANT",
          "SIZE", "TOTALS", "VERSIONS", "TIMELINE_ADJUSTED", "STAFFING_ADJUSTED"]     # TIMELINE_ADJUSTED since PLAN.md §72


def test_the_revision_payload_lists_the_checks_each_ok_or_check_with_one_sentence(client, conn, rev):
    payload = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    assert [c["code"] for c in payload["checks"]] == CHECKS and all(c["ok"] for c in payload["checks"])
    by = {c["code"]: c["text"] for c in payload["checks"]}
    assert by["SIZE"] == "Size is Medium, derived from 480 build hours." and by["SCOPED_TRUNCATED"] == "No Data Architect assessment hours in scope."
    assert by["STAFFING_ADJUSTED"] == "The staffing plan is as the rules produced it."
    assert by["UNMAPPED_ROLE"] == "The hours of every scope line are in the estimate."
    # an adjustment above one person's week: two checks turn, with the application's own sentences
    r = client.put(f"/api/revisions/{rev}/staffing-adjustments", headers=TESTER, json={"row_key": "pm", "hours": 50, "scope": "week", "week_no": 1})
    turned = {c["code"]: c for c in r.json()["checks"]}
    assert [c for c in CHECKS if not turned[c]["ok"]] == ["RATIO_CAPPED", "STAFFING_ADJUSTED"]
    assert "Project Manager" in turned["STAFFING_ADJUSTED"]["text"] and turned["RATIO_CAPPED"]["text"] != "No role exceeds the weekly maximum."
    assert len(r.json()["checks"]) == 15                                    # the raised check is folded into its place, not listed twice


def test_scoped_hours_a_capped_weekly_figure_leaves_unstaffed_are_reported(client, conn, writer):
    """Review of P10, item D; CHANGED 2026-11-18 (it used a scoped Solution Architect, which no longer exists: PLAN §53.9 answer 9).
    2,000 Change Management hours over a project of W weeks ask for more than 40 a week while W is under 50: the role is held at 40,
    40 x W hours are staffed and 2,000 - 40 x W are not. 40 scoped hours are covered by the 5-hour minimum: nothing to report."""
    _est, short = worked_estimate(client, name="checks: scoped hours not staffed")
    add_line(client, short, "Synthetic change management", "Change Management Consultant", 2000, platform="Change Management")
    weeks = calculate(client, short).json()["full_estimate"]["derived"]["total_weeks"]
    assert 0 < weeks < 50
    check = next(c for c in client.get(f"/api/revisions/{short}", headers=TESTER).json()["checks"] if c["code"] == "SCOPED_NOT_STAFFED")
    assert check == {"code": "SCOPED_NOT_STAFFED", "ok": False,
                     "text": f"Change Management Consultant: {2000 - 40 * weeks:,} scoped hours not staffed (2,000 scoped, {40 * weeks:,} staffed at 40 a week)."}
    _est, enough = worked_estimate(client, name="checks: scoped hours all staffed")
    add_line(client, enough, "Synthetic change management", "Change Management Consultant", 40, platform="Change Management")
    assert calculate(client, enough).status_code == 200
    check = next(c for c in client.get(f"/api/revisions/{enough}", headers=TESTER).json()["checks"] if c["code"] == "SCOPED_NOT_STAFFED")
    assert check["ok"] and check["text"] == "Every role staffed from scoped hours is staffed for all of them."


WHY_GENERAL = "The estimating rules count only Developer, Consultant, Change Management Consultant and Data Architect scope hours."
WHY_ARCHITECT = "A Solution Architect is staffed from the platform's build hours (25 % of the weekly build load), not from scope lines."
WHY = WHY_GENERAL + " " + WHY_ARCHITECT
# CHANGED 2026-11-18 (PLAN.md §53.9 answer 12): the role is now changed on the line, library line or custom
WHAT_TO_DO = "If the work should be estimated, change the role on the line to Developer, Consultant, Change Management Consultant or Data Architect."


def test_a_solution_architect_scope_line_is_left_out_said_so_and_enters_the_estimate_once_its_role_is_changed(client, conn, writer):
    """PLAN §53.9 answer 9 (the owner, 2026-11-18): "Follow the files but ensure to inform the person estimating of this decision and
    why and the outcome so that they can change the roles." The worked estimate (320 Developer and 160 Consultant hours) with a
    Solution Architect line of 400 hours and an Architect line of 60: the gates pass, the estimate is the worked estimate's own, and
    the check names both lines, 460 hours, why, and what to do. With the first line's role changed to Developer its 400 hours are
    build hours: 880 in all."""
    _est, plain_rev = worked_estimate(client, name="not counted: the estimate without the lines")
    base = calculate(client, plain_rev).json()["full_estimate"]
    _est, rev = worked_estimate(client, name="not counted: two Architect lines")
    first = add_line(client, rev, "Synthetic architecture", "Solution Architect", 400)
    add_line(client, rev, "Synthetic design authority", "Architect", 60)
    before = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    assert all(g["ok"] for g in before["gates"] if g["id"] != "G5")                       # G2 does not fail for a library role
    assert before["scope_rules"] == {"counted_roles": ["Developer", "Consultant", "Change Management Consultant", "Data Architect"],
                                     "why": WHY_GENERAL, "architect_role": "Solution Architect", "why_architect": WHY_ARCHITECT,
                                     "what_to_do": WHAT_TO_DO}
    r = calculate(client, rev)
    assert r.status_code == 200
    fe = r.json()["full_estimate"]
    assert fe["totals"]["build_hours"] == 480 and fe["totals"]["staffed_hours"] == base["totals"]["staffed_hours"]
    assert fe["totals"]["revenue"] == base["totals"]["revenue"] and [x["row_key"] for x in fe["rows"]] == [x["row_key"] for x in base["rows"]]
    assert [(l["line_no"], l["route"], l["staffed_hours"], l["revenue"]) for l in fe["lines"][2:]] == [(3, "excluded", 0, 0), (4, "excluded", 0, 0)]
    payload = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    assert payload["checks"][0] == {"code": "UNMAPPED_ROLE", "ok": False, "text": (
        "460 hours of scope are not in the estimate: line 3 (Solution Architect, 400 hours) and line 4 (Architect, 60 hours). "
        + WHY + " " + WHAT_TO_DO)}
    assert len(payload["checks"]) == 15                                                  # (15 since TIMELINE_ADJUSTED, PLAN.md §72; 14 since INCOMPLETE_LINES) the engine's raised check is not listed a second time
    said = next(e for e in fe["description"] if e["key"] == "scope_not_counted")
    assert said["value"] == "460 hours" and "2 scope lines carry a role the estimating rules do not count" in said["text"]
    # the role of the line is changed to one the rules count: its hours enter the estimate under that role's rule
    assert client.patch(f"/api/lines/{first['line_id']}", headers=TESTER, json={"role": "Developer"}).status_code == 200
    again = calculate(client, rev).json()["full_estimate"]
    assert again["totals"]["build_hours"] == 880 and again["lines"][2]["route"] == "lane:Financial Services Cloud|developer"
    assert again["lines"][2]["staffed_hours"] > 0 and again["totals"]["staffed_hours"] > fe["totals"]["staffed_hours"]
    check = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["checks"][0]
    # QA review of P10b, F3: with only an "Architect" line left out, the Solution Architect's own rule is not what is explained
    assert check["ok"] is False and check["text"] == "60 hours of scope are not in the estimate: line 4 (Architect, 60 hours). " + WHY_GENERAL + " " + WHAT_TO_DO


def test_a_role_the_library_does_not_carry_fails_g2_which_informs(client, conn, writer):
    """Where the line is drawn: only a role of the library (`gsim.role`) that the rules do not count passes G2. Any other text,
    which no screen and no import can save and only a direct write produces, still fails G2. CHANGED 2026-11-19 (PLAN.md §53.9
    answer 16): G2 informs and no longer stops the full estimate; the line is excluded, as release 2.0.0 excluded it, with the
    engine's UNMAPPED_ROLE check. (The test also no longer commits: its estimate stays in the test's transaction.)"""
    _est, rev = worked_estimate(client, name="not counted: a role the library does not have")
    raw_line(conn, rev, 3, role="Tester", hours=40)
    raw_line(conn, rev, 4, role="Solution Architect", hours=40)
    r = calculate(client, rev)
    assert r.status_code == 200, r.text
    g2 = next(g for g in client.get(f"/api/revisions/{rev}", headers=TESTER).json()["gates"] if g["id"] == "G2")
    assert g2["ok"] is False and g2["lines"] == [3] and g2["blocks"] is False
    unmapped = next(c for c in client.get(f"/api/revisions/{rev}", headers=TESTER).json()["checks"] if c["code"] == "UNMAPPED_ROLE")
    assert not unmapped["ok"] and "line 3" in unmapped["text"] and "line 4" in unmapped["text"]


def test_a_revision_with_no_full_estimate_has_no_checks(client, conn, writer):
    _est, fresh = worked_estimate(client, name="checks: not calculated")
    assert client.get(f"/api/revisions/{fresh}", headers=TESTER).json()["checks"] is None
