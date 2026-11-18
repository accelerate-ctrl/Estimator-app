"""The staffing plan adjusted by hand after the rules have produced it (PLAN.md §52.16, decision D31;
document 09 §4.2), the saved contingency tick (§52.7) and who sees what.

The adjustments are written straight to estimate.staffing_adjustment (the HTTP routes are package
P7) and applied by Calculate, after the engine. Every expected figure is worked by hand from the
table of refined_estimates.py: hours × the rate card's rate. Nothing is read from the engine.
"""
import copy
from decimal import Decimal as D

import pytest
from conftest import TESTER, grant
from refined_estimates import (PLATFORM, SETTINGS, TOTAL_WEEKS, WORKED, WORKED_ROWS, adjust, calculate, d, money, raw_line, rows_by_key,
                               worked_estimate)

ADMIN = {"X-Dev-User": "estimating.admin@zennify.com"}
MARGIN_VIEWER = {"X-Dev-User": "margin.viewer@zennify.com"}
DEV = f"lane:{PLATFORM}|developer|ft"
SA = f"sa|{PLATFORM}"


@pytest.fixture
def viewer(conn):
    """The worked estimate is built by a Margin Viewer, so the cost side can be asserted too."""
    grant(conn, MARGIN_VIEWER["X-Dev-User"], "MARGIN_VIEWER")
    return MARGIN_VIEWER


def _totals(fe):
    return {k: d(v) for k, v in fe["totals"].items() if v is not None}


def _assert_totals(fe, hours, revenue, cost, pct="0.05"):
    want = money(revenue, cost, pct)
    t = _totals(fe)
    assert t["staffed_hours"] == D(hours)
    for key in ("revenue", "cost", "contingency", "revenue_with_contingency", "margin", "margin_before_contingency"):
        assert t[key] == want[key], (key, t[key], want[key])


def _stored(conn, run_id):
    rows = {r["row_key"]: r for r in conn.execute("SELECT row_key, hours, revenue, cost FROM estimate.staffing_row WHERE run_id = %s", (run_id,)).fetchall()}
    grid = {(g["row_key"], g["week_no"]): g["hours"] for g in conn.execute(
        "SELECT row_key, week_no, hours FROM estimate.role_allocation WHERE run_id = %s", (run_id,)).fetchall()}
    result = conn.execute("SELECT * FROM estimate.calculation_result WHERE run_id = %s", (run_id,)).fetchone()
    lines = conn.execute("SELECT line_no, staffed_hours, revenue, cost FROM estimate.line_allocation WHERE run_id = %s ORDER BY line_no", (run_id,)).fetchall()
    return rows, grid, result, lines


# ---- the rules' own figures first: the hand table ---------------------------------------------------------
def test_the_worked_estimate_is_the_hand_table(client, conn, writer, viewer):
    _est, rev = worked_estimate(client, headers=viewer)
    body = calculate(client, rev, headers=viewer).json()
    fe = body["full_estimate"]
    assert fe["derived"]["total_weeks"] == TOTAL_WEEKS and body["dropped_adjustments"] == []
    got = rows_by_key(fe)
    assert list(got) == list(WORKED_ROWS)
    for key, (role, hours, bill, cost_rate) in WORKED_ROWS.items():
        r = got[key]
        assert (r["staffing_role"], d(r["hours"]), d(r["bill_rate"]), d(r["revenue"]), d(r["cost_rate"]), d(r["cost"])) == \
            (role, D(hours), D(bill), D(hours * bill), D(cost_rate), D(hours * cost_rate)), key
    _assert_totals(fe, 2320, 527625, 199635)                # 5 % contingency: 26,381.25, price 554,006.25
    assert d(fe["totals"]["contingency"]) == D("26381.25") and d(fe["totals"]["revenue_with_contingency"]) == D("554006.25")
    assert fe["adjustments"] is None


# ---- a whole row: the Project Manager from 20 to 15 hours a week --------------------------------------------
def test_a_whole_row_adjusted_carries_to_hours_revenue_cost_contingency_and_both_margins(client, conn, writer, viewer):
    """Project Manager 20 → 15 h for all 19 weeks: 285 h, −95 h. Revenue 285 × 255 = 72,675 (−24,225); cost
    285 × 90 = 25,650 (−8,550). Estimate: 2,225 h, revenue 503,400, cost 191,085, contingency 5 % = 25,170,
    price 528,570."""
    _est, rev = worked_estimate(client, headers=viewer)
    first = calculate(client, rev, headers=viewer).json()
    adjust(conn, rev, "pm", range(1, TOTAL_WEEKS + 1), 15)
    body = client.post(f"/api/revisions/{rev}/calculate", headers=viewer).json()
    fe = body["full_estimate"]
    got = rows_by_key(fe)
    pm = got["pm"]
    assert [d(w) for w in pm["weekly_hours"]] == [D(15)] * 19
    assert (d(pm["hours"]), d(pm["revenue"]), d(pm["cost"])) == (D(285), D(72675), D(25650))
    for key, (_role, hours, bill, cost_rate) in WORKED_ROWS.items():          # every other row is exactly the rules'
        if key != "pm":
            assert (d(got[key]["hours"]), d(got[key]["revenue"]), d(got[key]["cost"])) == (D(hours), D(hours * bill), D(hours * cost_rate)), key
    _assert_totals(fe, 2225, 503400, 191085)
    assert d(fe["totals"]["contingency"]) == D("25170.00") and d(fe["totals"]["revenue_with_contingency"]) == D("528570.00")
    # each week's total falls by 5
    week_totals = [sum(d(r["weekly_hours"][w]) for r in fe["rows"]) for w in range(TOTAL_WEEKS)]
    before = [sum(d(r["weekly_hours"][w]) for r in first["full_estimate"]["rows"]) for w in range(TOTAL_WEEKS)]
    assert [b - a for a, b in zip(week_totals, before)] == [D(5)] * 19
    # stored: the run holds the adjusted figures, and it is a new run (run output is immutable)
    assert body["run_id"] != first["run_id"]
    rows, grid, result, lines = _stored(conn, body["run_id"])
    assert (rows["pm"]["hours"], rows["pm"]["revenue"], rows["pm"]["cost"]) == (D(285), D(72675), D(25650))
    assert [grid[("pm", w)] for w in range(1, 20)] == [D(15)] * 19
    assert (result["allocated_hours"], result["revenue"], result["cost"], result["contingency"], result["revenue_with_contingency"]) == \
        (D(2225), D(503400), D(191085), D("25170.00"), D("528570.00"))
    # the line trace still adds up, and the row's difference is shared in the row's own proportions: the
    # Project Manager is driven by the two build lines, 320 h and 160 h, so two thirds and one third of −95 h
    # (−63.333333 and −31.666667), of −24,225 revenue (−16,150 and −8,075) and of −8,550 cost (−5,700 and −2,850)
    _r, _g, _res, first_lines = _stored(conn, first["run_id"])
    assert sum(l["staffed_hours"] for l in lines) == D(2225) and sum(l["revenue"] for l in lines) == D(503400) and sum(l["cost"] for l in lines) == D(191085)
    assert [a["staffed_hours"] - b["staffed_hours"] for a, b in zip(lines, first_lines)] == [D("-63.333333"), D("-31.666667")]
    assert [a["revenue"] - b["revenue"] for a, b in zip(lines, first_lines)] == [D("-16150"), D("-8075")]
    assert [a["cost"] - b["cost"] for a, b in zip(lines, first_lines)] == [D("-5700"), D("-2850")]
    # the rule's figures stay readable: in the payload and in the stored fact record
    adj = fe["adjustments"]
    assert adj["rows"]["pm"]["rule"] == {"hours": 380, "revenue": 96900, "cost": 34200, "weekly_hours": [20] * 19}
    assert adj["rows"]["pm"]["adjusted_weeks"] == list(range(1, 20))
    assert adj["rule_totals"]["staffed_hours"] == 2320 and adj["rule_totals"]["revenue"] == 527625 and adj["rule_totals"]["cost"] == 199635
    assert adj["difference"] == {"staffed_hours": -95, "revenue": -24225, "cost": -8550}
    assert len(adj["applied"]) == 19 and adj["applied"][0] == {"row_key": "pm", "week_no": 1, "hours": 15, "rule_hours": 20}
    assert result["fact_record"]["adjustments"]["rows"]["pm"]["rule"]["hours"] == 380
    assert {"STAFFING_ADJUSTED"} <= {c["code"] for c in fe["checks"]}
    # the same payload when read back
    again = client.get(f"/api/revisions/{rev}", headers=viewer).json()
    assert again["calculation_stale"] is False
    assert _totals(again["full_estimate"]) == _totals(fe) and again["full_estimate"]["adjustments"]["difference"] == adj["difference"]


def test_clearing_the_adjustments_restores_the_rules_figures_to_the_cent(client, conn, writer, viewer):
    _est, rev = worked_estimate(client, headers=viewer)
    first = calculate(client, rev, headers=viewer).json()
    adjust(conn, rev, "pm", range(1, 20), 15)
    adjust(conn, rev, DEV, 7, 32.5)
    assert client.post(f"/api/revisions/{rev}/calculate", headers=viewer).json()["full_estimate"]["adjustments"] is not None
    conn.execute("DELETE FROM estimate.staffing_adjustment WHERE revision_id = %s", (rev,))
    restored = client.post(f"/api/revisions/{rev}/calculate", headers=viewer).json()
    assert restored["input_hash"] == first["input_hash"]
    a, b = restored["full_estimate"], first["full_estimate"]
    assert a["adjustments"] is None and _totals(a) == _totals(b)
    assert [(r["row_key"], r["weekly_hours"], r["hours"], r["revenue"], r["cost"]) for r in a["rows"]] == \
        [(r["row_key"], r["weekly_hours"], r["hours"], r["revenue"], r["cost"]) for r in b["rows"]]
    assert [(l["line_no"], l["staffed_hours"], l["revenue"], l["cost"]) for l in a["lines"]] == [(l["line_no"], l["staffed_hours"], l["revenue"], l["cost"]) for l in b["lines"]]


def test_one_cell_and_a_cell_the_rules_left_empty(client, conn, writer, viewer):
    """The Developer in week 7 from 40 to 32.5 h (−7.5 h, −1,725 revenue at 230, −712.50 cost at 95), and
    Offshore QA in week 2, where the rules staff nobody yet, at 10 h (+10 h, +850 at 85, +300 at 30)."""
    _est, rev = worked_estimate(client, headers=viewer)
    calculate(client, rev, headers=viewer)
    adjust(conn, rev, DEV, 7, 32.5)
    adjust(conn, rev, "qa", 2, 10)
    fe = client.post(f"/api/revisions/{rev}/calculate", headers=viewer).json()["full_estimate"]
    got = rows_by_key(fe)
    assert d(got[DEV]["weekly_hours"][6]) == D("32.5") and d(got[DEV]["hours"]) == D("452.5") and d(got[DEV]["revenue"]) == D("104075") and d(got[DEV]["cost"]) == D("42987.50")
    assert d(got["qa"]["weekly_hours"][1]) == D(10) and d(got["qa"]["hours"]) == D(310) and d(got["qa"]["revenue"]) == D(26350) and d(got["qa"]["cost"]) == D(9300)
    _assert_totals(fe, "2322.5", 527625 - 1725 + 850, D("199635") - D("712.50") + 300)
    assert fe["adjustments"]["difference"] == {"staffed_hours": 2.5, "revenue": -875, "cost": -412.5}


def test_a_row_set_to_zero_in_every_week_drops_out_of_the_totals_and_can_come_back(client, conn, writer, viewer):
    """The Technical Director at 0 in all 19 weeks: −95 h, −28,025 revenue, −12,350 cost."""
    _est, rev = worked_estimate(client, headers=viewer)
    calculate(client, rev, headers=viewer)
    adjust(conn, rev, "td", range(1, 20), 0)
    body = client.post(f"/api/revisions/{rev}/calculate", headers=viewer).json()
    fe = body["full_estimate"]
    assert "td" not in rows_by_key(fe) and len(fe["rows"]) == 7
    _assert_totals(fe, 2225, 527625 - 28025, 199635 - 12350)
    assert fe["adjustments"]["rows"]["td"]["rule"]["hours"] == 95 and body["dropped_adjustments"] == []
    # the facts of the row the rules produced are kept with the run, marked as taken out by hand (QA review S2)
    facts = {e["key"]: e for e in conn.execute("SELECT fact_record FROM estimate.calculation_result WHERE run_id = %s", (body["run_id"],)).fetchone()["fact_record"]["rows"]}
    assert facts["td"]["adjusted_to_zero"] is True and facts["td"]["branch"] == "medium" and facts["td"]["inputs"]["weekly_hours"] == 5
    assert "adjusted_to_zero" not in facts["pc"] and list(facts) == list(WORKED_ROWS)
    assert conn.execute("SELECT count(*) AS n FROM estimate.staffing_adjustment WHERE revision_id = %s", (rev,)).fetchone()["n"] == 19
    conn.execute("DELETE FROM estimate.staffing_adjustment WHERE revision_id = %s AND week_no > 1", (rev,))
    fe = client.post(f"/api/revisions/{rev}/calculate", headers=viewer).json()["full_estimate"]
    assert d(rows_by_key(fe)["td"]["hours"]) == D(90)                       # 18 weeks at the rules' 5 h


def test_a_week_above_the_weekly_maximum_is_accepted_and_reported(client, conn, writer, viewer):
    _est, rev = worked_estimate(client, headers=viewer)
    calculate(client, rev, headers=viewer)
    adjust(conn, rev, "pm", 3, 60)                                          # the weekly maximum P5 is 40
    r = client.post(f"/api/revisions/{rev}/calculate", headers=viewer)
    assert r.status_code == 200, r.text
    fe = r.json()["full_estimate"]
    assert d(rows_by_key(fe)["pm"]["hours"]) == D(420)                      # 18 × 20 + 60
    checks = {c["code"]: c for c in fe["checks"]}
    assert "ADJUSTED_ABOVE_WEEKLY_MAXIMUM" in checks and "Project Manager" in checks["ADJUSTED_ABOVE_WEEKLY_MAXIMUM"]["text"]


def test_an_adjustment_whose_row_or_week_is_gone_is_dropped_and_listed(client, conn, writer, viewer):
    """Only rows the rules produced can be adjusted; a recalculation keeps an adjustment where its row and
    week still exist and drops and lists it where they do not (PLAN §52.16)."""
    _est, rev = worked_estimate(client, headers=viewer)
    calculate(client, rev, headers=viewer)
    adjust(conn, rev, "pm", 1, 15)
    adjust(conn, rev, "pm", 20, 15)                                         # the project has 19 weeks
    adjust(conn, rev, "sa|Marketing Cloud", 1, 10)                          # no such row in this plan
    adjust(conn, rev, "cm", 2, 5)                                           # nor this one
    body = client.post(f"/api/revisions/{rev}/calculate", headers=viewer).json()
    dropped = sorted((x["row_key"], x["week_no"], x["reason"]) for x in body["dropped_adjustments"])
    assert dropped == [("cm", 2, "ROW_NOT_IN_PLAN"), ("pm", 20, "WEEK_NOT_IN_PLAN"), ("sa|Marketing Cloud", 1, "ROW_NOT_IN_PLAN")]
    left = conn.execute("SELECT row_key, week_no FROM estimate.staffing_adjustment WHERE revision_id = %s", (rev,)).fetchall()
    assert [(x["row_key"], x["week_no"]) for x in left] == [("pm", 1)]
    assert d(rows_by_key(body["full_estimate"])["pm"]["hours"]) == D(375)
    assert client.get(f"/api/revisions/{rev}", headers=viewer).json()["calculation_stale"] is False
    # the scope changes so that the row goes: without build hours on the platform's minimum the Solution Architect is not staffed
    adjust(conn, rev, SA, 1, 5)
    assert client.post(f"/api/revisions/{rev}/calculate", headers=viewer).json()["dropped_adjustments"] == []
    conn.execute("UPDATE estimate.estimate_line SET snap_level_2_hours = 30 WHERE revision_id = %s AND line_no = 1", (rev,))
    conn.execute("UPDATE estimate.estimate_line SET snap_level_2_hours = 40 WHERE revision_id = %s AND line_no = 2", (rev,))   # 70 h < P10 = 80
    body = client.post(f"/api/revisions/{rev}/calculate", headers=viewer).json()
    assert [(x["row_key"], x["week_no"]) for x in body["dropped_adjustments"]] == [(SA, 1)]


def test_the_adjustments_are_part_of_the_input_hash_and_the_tick_is_not(client, conn, writer, viewer):
    _est, rev = worked_estimate(client, headers=viewer)
    first = calculate(client, rev, headers=viewer).json()
    assert client.get(f"/api/revisions/{rev}", headers=viewer).json()["calculation_stale"] is False
    adjust(conn, rev, "pm", 1, 15)
    assert client.get(f"/api/revisions/{rev}", headers=viewer).json()["calculation_stale"] is True      # the stored run does not describe the plan
    second = client.post(f"/api/revisions/{rev}/calculate", headers=viewer).json()
    assert second["input_hash"] != first["input_hash"]
    payload = client.get(f"/api/revisions/{rev}", headers=viewer).json()
    assert payload["calculation_stale"] is False and payload["include_contingency"] is False
    # the tick changes what is shown, not what is calculated
    conn.execute("UPDATE estimate.estimate_revision SET include_contingency = true WHERE revision_id = %s", (rev,))
    ticked = client.get(f"/api/revisions/{rev}", headers=viewer).json()
    assert ticked["include_contingency"] is True and ticked["calculation_stale"] is False
    assert ticked["full_estimate"]["include_contingency"] is True and ticked["full_estimate"]["run_id"] == payload["full_estimate"]["run_id"]
    assert _totals(ticked["full_estimate"]) == _totals(payload["full_estimate"])
    third = client.post(f"/api/revisions/{rev}/calculate", headers=viewer).json()
    assert third["input_hash"] == second["input_hash"]


def test_try_changes_carries_the_adjustments_and_changes_nothing(client, conn, writer, viewer):
    _est, rev = worked_estimate(client, headers=viewer)
    calculate(client, rev, headers=viewer)
    adjust(conn, rev, "pm", range(1, 20), 15)
    client.post(f"/api/revisions/{rev}/calculate", headers=viewer)
    out = client.post(f"/api/revisions/{rev}/try", headers=viewer, json={"risk": "High"}).json()
    tried = out["tried"]
    assert d(rows_by_key(tried)["pm"]["hours"]) == D(285)                   # risk changes only contingency: 10 % of 503,400
    _assert_totals(tried, 2225, 503400, 191085, pct="0.10")
    assert d(out["delta"]["totals"]["staffed_hours"]) == 0 and d(out["delta"]["totals"]["revenue"]) == 0
    assert conn.execute("SELECT count(*) AS n FROM estimate.staffing_adjustment WHERE revision_id = %s", (rev,)).fetchone()["n"] == 19


def test_a_frozen_revision_refuses_an_adjustment(client, conn, writer, viewer):
    import psycopg
    est, rev = worked_estimate(client, headers=viewer)
    calculate(client, rev, headers=viewer)
    client.post(f"/api/estimates/{est}/revisions", headers=viewer)          # rev is SUPERSEDED
    with pytest.raises(psycopg.errors.CheckViolation):
        with conn.transaction():
            adjust(conn, rev, "pm", 1, 15)


# ---- who sees what (PLAN §52.7, §52.16; CLAUDE.md) -----------------------------------------------------------
def test_every_estimator_is_served_both_margins_and_no_cost_adjusted_or_not(client, conn, writer):
    """Revenue 503,400 and cost 191,085 after the Project Manager row at 15 h: the margin without contingency
    is (503,400 − 191,085) / 503,400 and with it (528,570 − 191,085) / 528,570, for an estimator with no role."""
    _est, rev = worked_estimate(client)
    plain = calculate(client, rev).json()["full_estimate"]
    want = money(527625, 199635, "0.05")
    assert d(plain["totals"]["margin"]) == want["margin"] and d(plain["totals"]["margin_before_contingency"]) == want["margin_before_contingency"]
    adjust(conn, rev, "pm", range(1, 20), 15)
    fe = client.post(f"/api/revisions/{rev}/calculate", headers=TESTER).json()["full_estimate"]
    want = money(503400, 191085, "0.05")
    assert d(fe["totals"]["margin"]) == want["margin"] and d(fe["totals"]["margin_before_contingency"]) == want["margin_before_contingency"]
    assert d(fe["totals"]["revenue"]) == D(503400) and d(fe["totals"]["revenue_with_contingency"]) == D(528570)

    def keys(node, found=None):
        found = set() if found is None else found
        if isinstance(node, dict):
            for k, v in node.items():
                found.add(k)
                keys(v, found)
        elif isinstance(node, list):
            for v in node:
                keys(v, found)
        return found
    for payload in (fe, client.get(f"/api/revisions/{rev}", headers=TESTER).json()["full_estimate"],
                    client.post(f"/api/revisions/{rev}/try", headers=TESTER, json={}).json()["tried"]):
        assert not {"cost", "cost_rate"} & keys(payload), sorted({"cost", "cost_rate"} & keys(payload))
        assert payload["adjustments"]["rows"]["pm"]["rule"]["revenue"] == 96900 and payload["adjustments"]["difference"]["revenue"] == -24225


def test_a_margin_viewer_sees_the_cost_of_the_adjusted_plan(client, conn, writer, viewer):
    _est, rev = worked_estimate(client, headers=viewer)
    calculate(client, rev, headers=viewer)
    adjust(conn, rev, "pm", range(1, 20), 15)
    fe = client.post(f"/api/revisions/{rev}/calculate", headers=viewer).json()["full_estimate"]
    assert d(fe["totals"]["cost"]) == D(191085) and d(rows_by_key(fe)["pm"]["cost"]) == D(25650) and d(rows_by_key(fe)["pm"]["cost_rate"]) == D(90)
    assert fe["adjustments"]["difference"]["cost"] == -8550


# ---- the lanes and the fact record are stored with the run ------------------------------------------------------
def test_the_lanes_and_the_fact_record_are_stored_and_served(client, conn, writer, viewer):
    _est, rev = worked_estimate(client, headers=viewer)
    body = calculate(client, rev, headers=viewer).json()
    stored = conn.execute("SELECT lanes, fact_record FROM estimate.calculation_result WHERE run_id = %s", (body["run_id"],)).fetchone()
    lanes = stored["lanes"]
    assert [(l["platform"], l["kind"], l["hours"], l["full_time"], l["part_time_rate"], l["weekly_load"], l["allocated"], l["variance"]) for l in lanes] == \
        [(PLATFORM, "developer", 320, 1, 0, 40, 320, 0), (PLATFORM, "consultant", 160, 0, 20, 20, 160, 0)]
    record = stored["fact_record"]
    assert [e["key"] for e in record["rows"]] == list(WORKED_ROWS) and "adjustments" not in record
    pm = next(e for e in record["rows"] if e["key"] == "pm")
    assert pm["inputs"]["weekly_build_load"] == 60 and pm["inputs"]["share"] == 15 and pm["inputs"]["weekly_hours"] == 20
    served = client.get(f"/api/revisions/{rev}", headers=viewer).json()["full_estimate"]
    assert served["lanes"] == lanes and served["fact_record"] == record
    assert body["full_estimate"]["lanes"] == lanes and body["full_estimate"]["fact_record"] == record


# ---- a publish keeps the adjustments whose row and week still exist ---------------------------------------------
def test_a_publish_keeps_the_adjustments_and_lists_the_ones_it_drops(client, conn, writer, viewer):
    """P8 from 0.25 to 0.50: the Project Manager's rule figure becomes 40 h (50 % of 60 = 30, a tie, up). The
    adjustment of week 1 to 15 h is kept: 18 × 40 + 15 = 735 h. An adjustment on a row the new plan no
    longer has is dropped and listed."""
    grant(conn, ADMIN["X-Dev-User"], "ADMIN")
    _est, rev = worked_estimate(client, headers=viewer)
    calculate(client, rev, headers=viewer)
    adjust(conn, rev, "pm", 1, 15)
    adjust(conn, rev, "qa", 6, 25)
    client.post(f"/api/revisions/{rev}/calculate", headers=viewer)
    r = client.post("/api/admin/estimating/rules/draft", headers=ADMIN)
    params = copy.deepcopy(r.json()["draft"]["params"])
    params["ratioRoles"]["projectManagerPct"] = 0.5
    params["ratioRoles"]["offshoreQaPct"] = 0                               # Offshore QA is no longer staffed
    assert client.put("/api/admin/estimating/rules/draft", headers=ADMIN, json={"params": params}).status_code == 200
    preview = client.post("/api/admin/estimating/rules/draft/impact", headers=ADMIN).json()
    r = client.post("/api/admin/estimating/rules/draft/publish", headers=ADMIN, json={"change_note": "P8 0.50, no Offshore QA (test)"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert [(x["revision_id"], x["row_key"], x["week_no"]) for x in body["dropped_adjustments"]] == [(rev, "qa", 6)]
    assert [(x["row_key"], x["week_no"]) for x in preview["dropped_adjustments"]] == [("qa", 6)]
    fe = client.get(f"/api/revisions/{rev}", headers=viewer).json()["full_estimate"]
    assert fe["rule_version"] == body["version"] and "qa" not in rows_by_key(fe)
    assert d(rows_by_key(fe)["pm"]["hours"]) == D(735) and fe["adjustments"]["rows"]["pm"]["rule"]["hours"] == 760
    row = next(x for x in body["impact"]["revisions"] if x["revision_id"] == rev)
    assert d(row["after"]["staffed_hours"]) == d(fe["totals"]["staffed_hours"])                 # the preview is what was stored
    left = conn.execute("SELECT row_key, week_no FROM estimate.staffing_adjustment WHERE revision_id = %s", (rev,)).fetchall()
    assert [(x["row_key"], x["week_no"]) for x in left] == [("pm", 1)]
    # the preview dropped nothing for real
    assert preview["impact"]["revisions"][0]["after"]["staffed_hours"] == row["after"]["staffed_hours"]
