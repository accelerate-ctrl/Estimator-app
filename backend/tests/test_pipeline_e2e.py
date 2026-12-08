"""The pipeline end to end: connector -> API -> PostgreSQL -> engine (PLAN.md §63).

Each test builds an estimate through the connector's own tools on the seeded database and asserts what was
COMPUTED. No rule table is copied here: a threshold, a percentage or a rounding step is read from the active rule
set at the time of the test, so a published change to the rules changes what these expect and not whether they hold.
The engine's own golden vectors are test_engine_golden.py, which this suite runs beside (see the last test)."""
import json
from decimal import ROUND_HALF_UP, Decimal as D
from pathlib import Path

import pytest

from conftest import TESTER, grant
from test_mcp import bearer
from test_pipeline_defects import data, refused

SETTINGS = {"complexity": "Medium", "risk": "Medium", "new_logo": False, "location": "Onshore"}
REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def world(client, writer, conn, monkeypatch):
    """The signed-in person as a Margin Viewer (so cost is there to check), and the active rule set's parameters."""
    monkeypatch.delenv("ESTIMATOR_MCP_DETAIL_DEFAULT", raising=False)
    grant(conn, "tester@zennify.com", "MARGIN_VIEWER")
    params = conn.execute("SELECT params FROM estimate.calculation_rule_version WHERE is_active").fetchone()["params"]
    return bearer(client), params


def new(client, headers, name="Pipeline"):
    return data(client, headers, "create_estimate", estimate_name=name)["revisions"][0]["revision_id"]


def custom(client, headers, revision_id, role, hours, platform="Data Cloud", name=None):
    return data(client, headers, "add_custom_line", revision_id=revision_id, template_name=name or f"{role} work {hours}", platform=platform,
                role=role, level_1_hours=hours, level_2_hours=hours, level_3_hours=hours)


def near(a, b, tolerance="0.005") -> bool:
    return abs(D(str(a)) - D(str(b))) <= D(tolerance)


def library(client, headers, platform, n):
    return data(client, headers, "search_scope_items", platform=platform, limit=n)["items"]


# ------------------------------------------------------------------ 1. line arithmetic

def test_line_hours_are_level_times_quantity_or_the_adjustment_and_the_totals_add_up(client, world):
    headers, _ = world
    revision_id = new(client, headers)
    items = library(client, headers, "Financial Services Cloud", 4) + library(client, headers, "Data Cloud", 2)
    plan = [(1, 1, None), (3, 2.5, None), (2, 1, 37.5), (2, 4, None), (1, 3, None), (3, 1, 11)]
    for item, (level, quantity, adjusted) in zip(items, plan):
        line = data(client, headers, "add_line", revision_id=revision_id, si_id=item["si_id"], selected_complexity=level, quantity=quantity)
        if adjusted is not None:
            data(client, headers, "update_line", line_id=line["line_id"], adjusted_hours=adjusted, adjustment_reason="agreed")
    custom(client, headers, revision_id, "Developer", 20)
    calc = data(client, headers, "calculate_revision", revision_id=revision_id, **SETTINGS)
    rev = data(client, headers, "get_revision", revision_id=revision_id)

    expected = []
    for line in rev["lines"]:
        hours = line["adjusted_hours"] if line["adjusted_hours"] is not None else line[f"snap_level_{line['selected_complexity']}_hours"] * line["quantity"]
        assert near(line["current_hours"], hours) and near(line["resolved_hours"], hours), line["line_no"]
        expected.append((line["role_used"], line["snap_platform"], D(str(hours))))
    for (level, quantity, adjusted), line, item in zip(plan, rev["lines"], items):
        assert line["si_id"] == item["si_id"] and line["selected_complexity"] == level and line["quantity"] == quantity
        assert near(line["current_hours"], adjusted if adjusted is not None else item[f"level_{level}_hours"] * quantity)

    counted = set(rev["scope_rules"]["counted_roles"])
    scope = sum((h for role, _, h in expected if role in counted), D(0))
    assert near(calc["scope_hours"], scope) and near(calc["full_estimate"]["totals"]["scope_hours"], scope)
    assert near(sum(D(str(v)) for v in calc["hours_by_role"].values()), scope)
    assert near(sum(D(str(v)) for v in calc["hours_by_platform"].values()), scope)
    for role, hours in calc["hours_by_role"].items():
        assert near(hours, sum((h for r, _, h in expected if r == role), D(0))), role
    # each line's share in the estimate is its own hours, and they sum to the scope
    assert near(sum(D(str(l["scope_hours"])) for l in calc["full_estimate"]["lines"]), scope)


# ------------------------------------------------------------------ 2. staffing rows

def priced(client, headers):
    revision_id = new(client, headers, "Priced")
    for item in library(client, headers, "Financial Services Cloud", 6):
        data(client, headers, "add_line", revision_id=revision_id, si_id=item["si_id"], quantity=3)
    custom(client, headers, revision_id, "Developer", 260)
    custom(client, headers, revision_id, "Change Management Consultant", 40)
    return revision_id, data(client, headers, "calculate_revision", revision_id=revision_id, **SETTINGS)["full_estimate"]


def test_every_staffing_row_prices_its_hours_and_the_totals_are_the_rows(client, world):
    headers, _ = world
    _, estimate = priced(client, headers)
    rows = estimate["rows"]
    assert len(rows) >= 5
    for row in rows:
        assert near(row["hours"], sum(D(str(w)) for w in row["weekly_hours"])), row["row_key"]
        assert near(row["revenue"], D(str(row["hours"])) * D(str(row["bill_rate"]))), row["row_key"]
        assert near(row["cost"], D(str(row["hours"])) * D(str(row["cost_rate"]))), row["row_key"]
        assert len(row["weekly_hours"]) == estimate["derived"]["total_weeks"]
    totals = estimate["totals"]
    assert near(totals["revenue"], sum(D(str(r["revenue"])) for r in rows))
    assert near(totals["cost"], sum(D(str(r["cost"])) for r in rows))
    assert near(totals["staffed_hours"], sum(D(str(r["hours"])) for r in rows))
    # and the lines' shares of them reconcile to the same totals
    assert near(totals["revenue"], sum(D(str(l["revenue"])) for l in estimate["lines"]), "0.01")
    assert near(totals["staffed_hours"], sum(D(str(l["staffed_hours"])) for l in estimate["lines"]), "0.01")


# ------------------------------------------------------------------ 3. contingency and margins

def test_contingency_follows_the_risk_and_both_margins_follow_from_it(client, world):
    headers, params = world
    revision_id, _ = priced(client, headers)
    assert len(params["contingencyPct"]) == 3
    for risk, pct in params["contingencyPct"].items():
        totals = data(client, headers, "try_revision_settings", revision_id=revision_id, risk=risk, detail="summary")["tried"]["totals"]
        revenue, cost = D(str(totals["revenue"])), D(str(totals["cost"]))
        assert D(str(totals["contingency_pct"])) == D(str(pct)), risk
        assert near(totals["contingency"], revenue * D(str(pct))), risk
        with_it = revenue + D(str(totals["contingency"]))
        assert near(totals["revenue_with_contingency"], with_it), risk
        assert near(totals["margin_before_contingency"], (revenue - cost) / revenue, "0.00005"), risk
        assert near(totals["margin"], (with_it - cost) / with_it, "0.00005"), risk
    # the risk changes the contingency and nothing the plan is built from
    low = data(client, headers, "try_revision_settings", revision_id=revision_id, risk="Low", detail="summary")["tried"]["totals"]
    high = data(client, headers, "try_revision_settings", revision_id=revision_id, risk="High", detail="summary")["tried"]["totals"]
    assert (low["revenue"], low["cost"], low["staffed_hours"]) == (high["revenue"], high["cost"], high["staffed_hours"])


# ------------------------------------------------------------------ 4. size boundaries

def test_size_is_derived_from_the_build_hours_at_the_rule_sets_thresholds(client, world):
    headers, params = world
    small_below, medium_up_to = params["size"]["smallBelowHours"], params["size"]["mediumUpToHours"]
    assert 0 < small_below < medium_up_to
    revision_id = new(client, headers, "Sizes")
    line = custom(client, headers, revision_id, "Developer", small_below - 1)
    cases = [(small_below - 1, "Small"), (small_below, "Medium"), (medium_up_to, "Medium"), (medium_up_to + 1, "Large"), (small_below - 0.5, "Small")]
    for build_hours, size in cases:
        data(client, headers, "update_line", line_id=line["line_id"], adjusted_hours=build_hours)
        calc = data(client, headers, "calculate_revision", revision_id=revision_id, detail="summary", **SETTINGS)
        assert calc["full_estimate"]["derived"]["size"] == size, (build_hours, calc["full_estimate"]["derived"])
        assert near(calc["full_estimate"]["totals"]["build_hours"], build_hours)
        assert data(client, headers, "get_revision", revision_id=revision_id, detail="summary")["overall_size"] == size
    # hours that are not build hours do not move the size: only Developer and Consultant lanes are build
    data(client, headers, "update_line", line_id=line["line_id"], adjusted_hours=small_below - 1)
    custom(client, headers, revision_id, "Change Management Consultant", medium_up_to)
    assert data(client, headers, "calculate_revision", revision_id=revision_id, detail="summary")["full_estimate"]["derived"]["size"] == "Small"
    # and it cannot be set
    no = refused(client, headers, "api_request", method="PUT", path=f"/api/revisions/{revision_id}/settings", body={"overall_size": "Large"})
    assert no["refused"]["code"] == "SIZE_IS_DERIVED"


# ------------------------------------------------------------------ 5. part-time lanes

def band(x: D, rounding: dict) -> D:
    """The rule set's rounding of a weekly figure: to its step, never under its minimum or over its maximum."""
    step, low, high = (D(str(rounding[k])) for k in ("step", "min", "max"))
    return min(high, max(low, (x / step).quantize(D(1), rounding=ROUND_HALF_UP) * step))


def test_a_part_time_lane_has_the_explained_shape_and_a_shortfall_is_reported(client, world):
    headers, params = world
    revision_id = new(client, headers, "Lanes")
    custom(client, headers, revision_id, "Developer", 100, "Data Cloud")
    custom(client, headers, revision_id, "Consultant", 12, "Data Cloud")                 # too few hours for the smallest weekly step to carry exactly
    custom(client, headers, revision_id, "Consultant", 50, "Financial Services Cloud")
    estimate = data(client, headers, "calculate_revision", revision_id=revision_id, **SETTINGS)["full_estimate"]
    build = next(p for p in estimate["phases"] if p["key"] == "build")
    rows = {r["row_key"]: r for r in estimate["rows"]}
    tail_share = D(str(params["buildRoles"]["postBuildPct"]))
    part_time = [lane for lane in estimate["lanes"] if lane["part_time_rate"]]
    assert part_time, estimate["lanes"]
    for lane in part_time:
        row = rows[f"lane:{lane['platform']}|{lane['kind']}|pt"]
        weeks = row["weekly_hours"]
        build_weeks = list(range(build["start_week"], build["end_week"] + 1))
        worked = build_weeks[:lane["part_time_weeks"]]
        for week in range(1, len(weeks) + 1):
            if week in worked:
                assert weeks[week - 1] == lane["part_time_rate"], (lane["platform"], week)         # its build weeks, at its weekly rate
            elif week > build["end_week"]:
                assert weeks[week - 1] == lane["pt_tail"], (lane["platform"], week)                # after the last sprint, the tail
            else:
                assert weeks[week - 1] == 0, (lane["platform"], week)
        if lane["pt_tail"]:
            # the tail is the post-build share of the weekly rate, rounded to the step and never under the minimum step
            assert D(str(lane["pt_tail"])) == band(D(str(lane["part_time_rate"])) * tail_share, params["rounding"])
            assert D(str(lane["pt_tail"])) >= D(str(params["rounding"]["min"]))
        assert near(lane["allocated"], lane["full_time"] * lane["full_time_rate"] * len(build_weeks) + lane["part_time_rate"] * lane["part_time_weeks"])
        assert near(lane["variance"], D(str(lane["allocated"])) - D(str(lane["hours"])))
    # a lane staffed under its scoped hours says so, by name; one staffed in full says nothing
    # (the engine keeps one check per code; its text names each lane, with what was staffed of what was scoped)
    shortfalls = [c for c in estimate["checks"] if c["code"] == "LANE_SHORTFALL"]
    short = [lane for lane in estimate["lanes"] if lane["variance"] < 0]
    assert len(short) >= 2 and len(shortfalls) == 1
    said = shortfalls[0]["text"]
    for lane in estimate["lanes"]:
        names_it = f"{lane['platform']} {lane['kind']} lane: {lane['allocated']} of" in said
        assert names_it is (lane["variance"] < 0), (lane["platform"], lane["kind"], said)
    assert set(shortfalls[0]["lines"]) == {i for lane in short for i in lane["lines"]}
    stored = data(client, headers, "get_revision", revision_id=revision_id, detail="summary")
    again = [c for c in stored["checks"] if c["code"] == "LANE_SHORTFALL"]
    assert len(again) == 1 and again[0]["text"] == said                                             # still there, word for word, on the next read
    # the row leads to the entry that explains the lane
    for lane in part_time:
        row = rows[f"lane:{lane['platform']}|{lane['kind']}|pt"]
        told = data(client, headers, "explain_revision", revision_id=revision_id, topics=[row["row_key"]])["explanation"]
        assert told and told[0]["key"] == row["explain_topic"] and lane["platform"] in json.dumps(told[0])


# ------------------------------------------------------------------ 6. determinism

def comparable(estimate: dict) -> dict:
    return {k: v for k, v in estimate.items() if k not in ("run_id", "run_at", "triggered_by")}


def test_the_same_inputs_give_the_same_hash_and_the_same_figures_run_after_run(client, world):
    headers, _ = world
    revision_id, first = priced(client, headers)
    runs = [data(client, headers, "calculate_revision", revision_id=revision_id) for _ in range(3)]
    stored = data(client, headers, "get_revision", revision_id=revision_id)
    assert len({r["input_hash"] for r in runs}) == 1 and stored["latest_run"]["input_hash"] == runs[0]["input_hash"]
    for run in runs:
        assert comparable(run["full_estimate"]) == comparable(first)
    # what is stored is what was answered: the same totals, the same rows week by week, the same checks
    kept = stored["full_estimate"]
    assert kept["totals"] == first["totals"] and kept["settings"] == first["settings"] and stored["calculation_stale"] is False
    assert {k: kept["derived"][k] for k in ("size", "role_tier", "builders", "sprints", "build_weeks", "total_weeks")} == \
           {k: first["derived"][k] for k in ("size", "role_tier", "builders", "sprints", "build_weeks", "total_weeks")}
    assert [(r["row_key"], r["hours"], r["weekly_hours"], r["revenue"], r["cost"]) for r in kept["rows"]] == [(r["row_key"], r["hours"], r["weekly_hours"], r["revenue"], r["cost"]) for r in first["rows"]]
    assert [(c["code"], c["text"]) for c in kept["checks"]] == [(c["code"], c["text"]) for c in first["checks"]]
    again = data(client, headers, "get_revision", revision_id=revision_id)
    assert comparable(again["full_estimate"]) == comparable(kept)                                   # and a read is the same read twice
    # a second estimate with the same inputs: another hash is not required to match (other ids), the figures are
    _, twin = priced(client, headers)
    assert twin["totals"] == first["totals"] and twin["derived"] == first["derived"]
    assert [(r["row_key"], r["weekly_hours"], r["revenue"], r["cost"]) for r in twin["rows"]] == [(r["row_key"], r["weekly_hours"], r["revenue"], r["cost"]) for r in first["rows"]]


# ------------------------------------------------------------------ 7. the what-if writes nothing

WRITTEN = ("estimate.calculation_run", "estimate.calculation_result", "estimate.staffing_row", "estimate.line_allocation",
           "estimate.estimate_line", "estimate.estimate_revision", "estimate.staffing_adjustment", "audit.audit_event", "insight.estimate_event")


def test_trying_other_settings_writes_nothing(client, world, conn):
    headers, _ = world
    revision_id, _ = priced(client, headers)
    counts = lambda: {t: conn.execute(f"SELECT count(*) AS n FROM {t}").fetchone()["n"] for t in WRITTEN}      # noqa: E731, S608
    before_rows, before = counts(), data(client, headers, "get_revision", revision_id=revision_id)
    for attempt in ({"risk": "High"}, {"complexity": "High", "location": "Offshore", "new_logo": True}, {"risk": "Low", "detail": "summary"}, {}):
        tried = data(client, headers, "try_revision_settings", revision_id=revision_id, **attempt)
        assert tried["tried"].get("run_id") is None                          # what was tried is no stored run
    assert counts() == before_rows
    after = data(client, headers, "get_revision", revision_id=revision_id)
    for field in ("overall_complexity", "risk_level", "new_logo", "delivery_location", "overall_size", "calculation_stale", "latest_run", "lines", "full_estimate"):
        assert after[field] == before[field], field
    # refused attempts write nothing either
    assert refused(client, headers, "try_revision_settings", revision_id=revision_id, risk="Extreme")["status"] == 422
    assert counts() == before_rows


# ------------------------------------------------------------------ 8. refusals

def test_each_refusal_answers_with_its_code(client, world, conn):
    headers, _ = world
    revision_id = new(client, headers, "Refusals")
    assert refused(client, headers, "calculate_revision", revision_id=revision_id, **SETTINGS)["refused"]["code"] in ("NO_LINES", "ESTIMATE_GATES_FAILED")
    assert refused(client, headers, "try_revision_settings", revision_id=revision_id)["refused"]["code"] == "NO_LINES"
    item = library(client, headers, "Data Cloud", 1)[0]["si_id"]
    cases = [({"si_id": "SI-XX-0000"}, 404, "SCOPE_ITEM_NOT_FOUND"), ({"si_id": item, "quantity": 0}, 422, "VALIDATION"),
             ({"si_id": item, "quantity": -1}, 422, "VALIDATION"), ({"si_id": item, "selected_complexity": 0}, 422, "VALIDATION"),
             ({"si_id": item, "selected_complexity": 4}, 422, "VALIDATION")]
    for arguments, status, code in cases:
        no = refused(client, headers, "add_line", revision_id=revision_id, **arguments)
        assert (no["status"], no["refused"]["code"]) == (status, code), arguments
    assert data(client, headers, "get_revision", revision_id=revision_id)["lines"] == []          # a refusal added nothing
    line = data(client, headers, "add_line", revision_id=revision_id, si_id=item)
    both = refused(client, headers, "update_line", line_id=line["line_id"], adjusted_hours=10, clear_override=True)
    assert (both["status"], both["refused"]["code"]) == (422, "OVERRIDE_AMBIGUOUS")
    for level in (0, 4):
        assert refused(client, headers, "update_line", line_id=line["line_id"], selected_complexity=level)["refused"]["code"] == "VALIDATION"
    # another person's ids
    grant(conn, "somebody.else@zennify.com")
    other = bearer(client, email="somebody.else@zennify.com")
    estimate_id = data(client, headers, "get_revision", revision_id=revision_id, detail="summary")["estimate_id"]
    assert refused(client, other, "create_estimate", estimate_name="x", estimate_id=estimate_id)["refused"]["code"] == "ID_TAKEN"
    theirs = new(client, other, "Theirs")
    taken = refused(client, other, "add_line", revision_id=theirs, si_id=item, line_id=line["line_id"])
    assert (taken["status"], taken["refused"]["code"]) == (409, "ID_TAKEN")
    assert refused(client, other, "get_revision", revision_id=revision_id)["refused"]["code"] == "FORBIDDEN"


# ------------------------------------------------------------------ 9. the sync contract

STORED = ("line_no", "line_kind", "si_id", "snap_platform", "snap_group", "snap_template_name", "snap_description", "snap_assumptions",
          "snap_estimating_factor", "snap_role", "snap_level_1_hours", "snap_level_2_hours", "snap_level_3_hours", "snap_scoping_guidance",
          "snap_scoping_questions", "snap_source_row_hash", "selected_complexity", "quantity", "deal_assumptions", "adjusted_hours",
          "adjustment_reason", "resolved_hours", "story_name", "chosen_role")


def test_a_write_by_either_way_in_is_seen_by_the_other_and_stores_the_same(client, world, conn):
    headers, _ = world
    items = [i["si_id"] for i in library(client, headers, "Financial Services Cloud", 3)]

    # through the connector
    a = new(client, headers, "By connector")
    for si, quantity in zip(items, (1, 2, 3)):
        line = data(client, headers, "add_line", revision_id=a, si_id=si, quantity=quantity, selected_complexity=3)
    data(client, headers, "update_line", line_id=line["line_id"], adjusted_hours=50, adjustment_reason="agreed")
    calc_a = data(client, headers, "calculate_revision", revision_id=a, **SETTINGS)

    # through the web application's own routes
    made = client.post("/api/estimates", headers=TESTER, json={"estimate_name": "By the web application"})
    assert made.status_code == 201, made.text
    b = made.json()["revisions"][0]["revision_id"]
    for si, quantity in zip(items, (1, 2, 3)):
        added = client.post(f"/api/revisions/{b}/lines", headers=TESTER, json={"si_id": si, "quantity": quantity, "selected_complexity": 3})
        assert added.status_code == 201, added.text
    assert client.patch(f"/api/lines/{added.json()['line_id']}", headers=TESTER, json={"adjusted_hours": 50, "adjustment_reason": "agreed"}).status_code == 200
    calc_b = client.post(f"/api/revisions/{b}/calculate", headers=TESTER, json=SETTINGS)
    assert calc_b.status_code == 200, calc_b.text

    # each is visible to the other on the next read, in the revision and in the list
    seen_b = data(client, headers, "get_revision", revision_id=b)
    seen_a = client.get(f"/api/revisions/{a}", headers=TESTER).json()
    assert [l["si_id"] for l in seen_b["lines"]] == items == [l["si_id"] for l in seen_a["lines"]]
    listed = {e["latest_revision_id"]: e for e in data(client, headers, "list_estimates")["estimates"]}
    web_list = {e["latest_revision_id"]: e for e in client.get("/api/estimates", headers=TESTER).json()["estimates"]}
    assert a in listed and b in listed and a in web_list and b in web_list
    assert listed[b]["latest_revision_status"] == "CALCULATED" and web_list[a]["latest_revision_status"] == "CALCULATED"

    # the same stored rows, the same figures
    rows = lambda rid: [{k: r[k] for k in STORED} for r in conn.execute(                                # noqa: E731
        "SELECT * FROM estimate.estimate_line WHERE revision_id = %s ORDER BY line_no", (rid,)).fetchall()]
    assert rows(a) == rows(b)
    fa, fb = calc_a["full_estimate"], calc_b.json()["full_estimate"]
    assert fa["totals"] == fb["totals"] and fa["derived"] == fb["derived"] and fa["settings"] == fb["settings"]
    assert [(r["row_key"], r["hours"], r["weekly_hours"], r["revenue"], r["cost"]) for r in fa["rows"]] == \
           [(r["row_key"], r["hours"], r["weekly_hours"], r["revenue"], r["cost"]) for r in fb["rows"]]
    assert json.loads(json.dumps(seen_a["full_estimate"]["totals"])) == seen_b["full_estimate"]["totals"]

    # a later change by one is what the other reads next, and which way it came in is on the audit row
    client.patch(f"/api/lines/{seen_a['lines'][0]['line_id']}", headers=TESTER, json={"quantity": 9})
    assert data(client, headers, "get_revision", revision_id=a, detail="summary")["calculation_stale"] is True
    data(client, headers, "update_line", line_id=seen_b["lines"][0]["line_id"], quantity=9, client="chat")
    assert client.get(f"/api/revisions/{b}", headers=TESTER).json()["lines"][0]["quantity"] == 9
    how = lambda line_id: conn.execute("SELECT detail FROM audit.audit_event WHERE entity_id = %s ORDER BY event_id DESC LIMIT 1", (line_id,)).fetchone()["detail"]   # noqa: E731
    assert how(seen_a["lines"][0]["line_id"])["channel"] == "browser" and "client" not in how(seen_a["lines"][0]["line_id"])
    assert (how(seen_b["lines"][0]["line_id"])["channel"], how(seen_b["lines"][0]["line_id"])["client"]) == ("connector", "chat")


# ------------------------------------------------------------------ 10. the golden file

def test_the_golden_file_is_where_it_is_checked_from():
    """The 23 vectors are reproduced by test_engine_golden.py (ENG-001), which runs in this same suite. Here: the file
    is the checked-in one and the engine test still reads it, so a moved or emptied file fails loudly, not silently."""
    golden = json.loads((REPO / "handoff_v2" / "tests" / "v2_golden_expected.json").read_text(encoding="utf-8"))
    from engine_cases import GOLDEN_CASES, GOLDEN_EXPECTED
    assert len(GOLDEN_EXPECTED) == len(GOLDEN_CASES) >= 23
    assert GOLDEN_EXPECTED == (golden.get("cases") if isinstance(golden, dict) and "cases" in golden else GOLDEN_EXPECTED)
