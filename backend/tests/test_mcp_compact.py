"""The connector's compact answers (app/mcp/compact.py, PLAN.md §62).

`summary` is the full answer with parts left out: the same route, the same figures, never a second
calculation. These tests hold it to that, and hold `full` to being the application's answer unchanged.
"""
import json

import pytest

from app.mcp import compact
from test_mcp import bearer, rpc


def tool(client, headers, name, **arguments):
    return rpc(client, headers, "tools/call", {"name": name, "arguments": arguments}).json()["result"]


def data(client, headers, name, **arguments):
    result = tool(client, headers, name, **arguments)
    assert not result.get("isError"), result
    return result["structuredContent"]


def size(payload) -> int:
    return len(json.dumps(payload, separators=(",", ":"), default=str))


@pytest.fixture
def calculated(client, writer, monkeypatch):
    """An estimate of three library lines, one of them adjusted, calculated."""
    monkeypatch.delenv("ESTIMATOR_MCP_DETAIL_DEFAULT", raising=False)
    headers = bearer(client)
    revision_id = data(client, headers, "create_estimate", estimate_name="Compact answers")["revisions"][0]["revision_id"]
    items = data(client, headers, "search_scope_items", platform="Financial Services Cloud", page_size=3)["items"]
    for item in items:
        data(client, headers, "add_line", revision_id=revision_id, si_id=item["si_id"], quantity=2)
    first = data(client, headers, "get_revision", revision_id=revision_id)["lines"][0]
    data(client, headers, "update_line", line_id=first["line_id"], adjusted_hours=77, adjustment_reason="agreed with the client")
    data(client, headers, "calculate_revision", revision_id=revision_id, complexity="Medium", risk="Medium", new_logo=False, location="Onshore")
    return headers, revision_id


def test_the_three_tools_offer_detail_and_the_explanation_is_a_read(client, writer):
    tools = {t["name"]: t for t in rpc(client, bearer(client), "tools/list").json()["result"]["tools"]}
    for name in ("get_revision", "calculate_revision", "try_revision_settings"):
        assert tools[name]["inputSchema"]["properties"]["detail"]["enum"] == ["summary", "full"]
        assert "detail" not in tools[name]["inputSchema"]["required"]
    assert "detail" not in tools["get_estimate"]["inputSchema"]["properties"]
    explain = tools["explain_revision"]
    assert explain["annotations"]["readOnlyHint"] is True and "topics" in explain["inputSchema"]["properties"]


def test_full_is_the_default_and_is_the_applications_own_answer(client, calculated):
    headers, revision_id = calculated
    plain = data(client, headers, "get_revision", revision_id=revision_id)
    full = data(client, headers, "get_revision", revision_id=revision_id, detail="full")
    route = client.get(f"/api/revisions/{revision_id}", headers={"X-Dev-User": "tester@zennify.com"})
    assert plain == full
    assert "detail" not in plain and plain["full_estimate"]["description"] and "snap_description" in plain["lines"][0]
    if route.status_code == 200:                    # where the test client may ask the route itself
        assert json.loads(json.dumps(plain, default=str)) == route.json()


def test_the_default_can_be_turned_over_without_a_release(client, calculated, monkeypatch):
    headers, revision_id = calculated
    monkeypatch.setenv("ESTIMATOR_MCP_DETAIL_DEFAULT", "summary")
    assert data(client, headers, "get_revision", revision_id=revision_id)["detail"] == "summary"
    assert "detail" not in data(client, headers, "get_revision", revision_id=revision_id, detail="full")


def test_a_summary_has_the_same_figures_and_none_of_the_bulk(client, calculated):
    headers, revision_id = calculated
    full = data(client, headers, "get_revision", revision_id=revision_id)
    short = data(client, headers, "get_revision", revision_id=revision_id, detail="summary")

    assert short["detail"] == "summary" and "explain_revision" in json.dumps(short["left_out"])
    estimate, whole = short["full_estimate"], full["full_estimate"]
    for part in ("totals", "derived", "settings", "explanations", "sprints", "run_id", "rule_version", "rate_card_version"):
        assert estimate[part] == whole[part], part
    assert [(r["row_key"], r["hours"], r["revenue"]) for r in estimate["rows"]] == [(r["row_key"], r["hours"], r["revenue"]) for r in whole["rows"]]
    assert [(p["label"], p["weeks"]) for p in estimate["phases"]] == [(p["label"], p["weeks"]) for p in whole["phases"]]
    for flag in ("new_logo", "include_contingency", "calculation_stale"):
        assert short[flag] == full[flag]            # a false is kept: it is an answer

    table = short["lines"]
    at = {name: i for i, name in enumerate(table["columns"])}
    assert len(table["rows"]) == len(full["lines"])
    for row, line in zip(table["rows"], full["lines"]):
        assert row[at["line_id"]] == line["line_id"] and row[at["si_id"]] == line["si_id"]
        assert row[at["quantity"]] == line["quantity"] and row[at["level"]] == line["selected_complexity"]
        # level_hours is the selected level's hours for one unit; hours is what the line contributes now (PLAN.md §63, D2)
        assert row[at["level_hours"]] == line[f"snap_level_{line['selected_complexity']}_hours"]
        assert row[at["hours"]] == line["current_hours"] == line["resolved_hours"]
    adjusted = table["rows"][0][at["more"]]
    assert adjusted["adjusted_hours"] == 77 and adjusted["adjustment_reason"] == "agreed with the client"

    text = json.dumps(short)
    for bulk in ("snap_description", "weekly_hours", "fact_record", "driver_line_ids", '"description"'):
        assert bulk not in text, bulk
    assert size(short) < size(full) / 4
    assert [g["id"] for g in short["gates"]] == [g["id"] for g in full["gates"]]


def test_a_cost_the_person_may_not_see_is_not_in_the_summary_either(client, calculated):
    """The summary chooses fields from what the route returned for this person; it adds nothing back."""
    headers, revision_id = calculated
    full = data(client, headers, "get_revision", revision_id=revision_id)["full_estimate"]
    short = data(client, headers, "get_revision", revision_id=revision_id, detail="summary")["full_estimate"]
    assert ("cost" in short["totals"]) == ("cost" in full["totals"])
    assert all(("cost_rate" in s) == ("cost_rate" in f) for s, f in zip(short["rows"], full["rows"]))


def test_calculating_and_trying_answer_in_summary_too(client, calculated):
    headers, revision_id = calculated
    full = data(client, headers, "calculate_revision", revision_id=revision_id)
    short = data(client, headers, "calculate_revision", revision_id=revision_id, detail="summary")
    assert short["input_hash"] == full["input_hash"] and short["scope_hours"] == full["scope_hours"]
    assert short["full_estimate"]["totals"] == full["full_estimate"]["totals"]
    assert "description" not in short["full_estimate"] and size(short) < size(full) / 4

    tried_full = data(client, headers, "try_revision_settings", revision_id=revision_id, risk="High")
    tried = data(client, headers, "try_revision_settings", revision_id=revision_id, risk="High", detail="summary")
    assert tried["delta"] == tried_full["delta"]
    assert tried["tried"]["totals"] == tried_full["tried"]["totals"] and tried["current"]["totals"] == tried_full["current"]["totals"]
    assert size(tried) < size(tried_full) / 4
    # trying wrote nothing: the stored settings are the ones calculated with
    assert data(client, headers, "get_revision", revision_id=revision_id, detail="summary")["risk_level"] == "Medium"


def test_the_explanation_is_listed_then_read_by_topic(client, calculated):
    headers, revision_id = calculated
    whole = data(client, headers, "get_revision", revision_id=revision_id)["full_estimate"]["description"]
    listed = data(client, headers, "explain_revision", revision_id=revision_id)
    assert [t["key"] for t in listed["topics"]] == [e["key"] for e in whole]
    assert all("text" not in t for t in listed["topics"])

    key = whole[0]["key"]
    one = data(client, headers, "explain_revision", revision_id=revision_id, topics=[key, "no-such-topic"])
    assert [e["key"] for e in one["explanation"]] == [key]
    assert one["explanation"][0]["text"] == whole[0]["text"] and one["explanation"][0]["value"] == whole[0]["value"]
    assert one["unknown_topics"] == ["no-such-topic"] and key in one["topics"]
    assert "facts" not in one["explanation"][0]


def test_a_revision_never_calculated_has_nothing_to_explain(client, writer):
    headers = bearer(client)
    revision_id = data(client, headers, "create_estimate", estimate_name="Nothing yet")["revisions"][0]["revision_id"]
    answer = data(client, headers, "explain_revision", revision_id=revision_id)
    assert answer["explanation"] is None and "calculate_revision" in answer["why"]
    assert data(client, headers, "get_revision", revision_id=revision_id, detail="summary")["full_estimate"] is None


def test_a_detail_that_is_neither_is_refused_and_a_refusal_is_not_shortened(client, calculated):
    headers, revision_id = calculated
    bad = tool(client, headers, "get_revision", revision_id=revision_id, detail="tiny")
    assert bad["isError"] and "summary" in bad["content"][0]["text"]
    assert tool(client, headers, "explain_revision", revision_id=revision_id, topics="build_hours")["isError"]
    missing = tool(client, headers, "get_revision", revision_id="00000000-0000-4000-8000-000000000000", detail="summary")
    assert missing["isError"] and json.loads(missing["content"][0]["text"])["status"] == 404


def test_a_repeated_estimate_id_returns_the_first_estimate_unchanged(client, writer):
    """What create_estimate's description now says (the hand-off of 2026-12-07 found it said otherwise)."""
    headers = bearer(client)
    mine = "5b1b0b3e-7c1d-4a57-9f5e-0c2f2a9d1e11"
    first = data(client, headers, "create_estimate", estimate_name="First name", estimate_id=mine)
    again = data(client, headers, "create_estimate", estimate_name="Another name", estimate_id=mine)
    assert again["estimate_id"] == first["estimate_id"] == mine and again["estimate_name"] == "First name"
    assert len(again["revisions"]) == 1


def test_the_summary_only_chooses_fields():
    """No rule and no rate is known to the module: given a payload, every number it returns was in it."""
    payload = {"revision_id": "r", "new_logo": False, "include_contingency": False,
               "lines": [{"line_id": "a", "line_no": 1, "line_kind": "CUSTOM", "si_id": None, "name_used": "Thing",
                          "snap_platform": "P", "role_used": "Developer", "selected_complexity": 2, "quantity": 3.0,
                          "snap_level_1_hours": 4.0, "snap_level_2_hours": 8.0, "snap_level_3_hours": 12.0,
                          "current_hours": 24.0, "resolved_hours": 20.0, "snap_description": "long", "not_scope": False}],
               "full_estimate": {"totals": {"revenue": 1234.5}, "derived": {"size": "Small"}, "settings": {}, "phases": [],
                                 "rows": [{"row_key": "dev", "hours": 24.0, "weekly_hours": [8, 8, 8]}],
                                 "lines": [{"line_id": "a", "line_no": 1}],
                                 "checks": [{"code": "X", "text": "t", "lines": ["a", "zz"]}], "description": [{"key": "k"}]},
               "gates": [{"id": "G1", "ok": True, "blocks": False, "text": "t", "lines": ["a"], "problems": []}],
               "checks": [{"code": "OK", "ok": True, "text": "fine"}, {"code": "NO", "ok": False, "text": "not", "lines": ["a"]}]}
    out = compact.revision(payload)
    assert out["lines"]["rows"] == [[1, "a", None, "Thing", "P", "Developer", 2, 3.0, 8.0, 24.0, {"kind": "CUSTOM"}]]
    assert out["full_estimate"]["rows"] == [{"row_key": "dev", "hours": 24.0}]
    assert out["full_estimate"]["checks"] == [{"code": "X", "text": "t", "line_nos": [1]}]
    assert out["gates"] == [{"id": "G1", "text": "t", "ok": True, "blocks": False, "line_nos": [1]}]
    assert out["checks"] == [{"code": "NO", "ok": False, "text": "not", "line_nos": [1]}]
    assert out["new_logo"] is False and compact.estimate(None) is None
