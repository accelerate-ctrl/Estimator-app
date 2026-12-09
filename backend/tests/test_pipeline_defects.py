"""The six defects of the org-readiness QA of 2026-12-08 (PLAN.md §63), each held by a test that failed before
its fix. Everything is asked through the connector, as the artifact and a Claude chat ask it."""
import json
import uuid

import pytest

from test_mcp import bearer, rpc


def tool(http, headers, name, /, **arguments):
    return rpc(http, headers, "tools/call", {"name": name, "arguments": arguments}).json()["result"]


def data(http, headers, name, /, **arguments):
    result = tool(http, headers, name, **arguments)
    assert not result.get("isError"), result
    return result["structuredContent"]


def refused(http, headers, name, /, **arguments) -> dict:
    result = tool(http, headers, name, **arguments)
    assert result.get("isError"), result
    return json.loads(result["content"][0]["text"])


def listed(client, headers) -> dict:
    """Every tool's definition as the connector gives it. A person is listed a short list (PLAN.md §65); these
    tests are about the definitions of tools on and off it, so the whole catalogue is asked for."""
    import os
    before = os.environ.get("ESTIMATOR_MCP_TOOLS")
    os.environ["ESTIMATOR_MCP_TOOLS"] = "all"
    try:
        return {t["name"]: t for t in rpc(client, headers, "tools/list").json()["result"]["tools"]}
    finally:
        if before is None:
            os.environ.pop("ESTIMATOR_MCP_TOOLS", None)
        else:
            os.environ["ESTIMATOR_MCP_TOOLS"] = before


@pytest.fixture
def estimate(client, writer, monkeypatch):
    """Three library lines on one platform, calculated."""
    monkeypatch.delenv("ESTIMATOR_MCP_DETAIL_DEFAULT", raising=False)
    headers = bearer(client)
    revision_id = data(client, headers, "create_estimate", estimate_name="Defects")["revisions"][0]["revision_id"]
    for item in data(client, headers, "search_scope_items", platform="Data Cloud", limit=3)["items"]:
        data(client, headers, "add_line", revision_id=revision_id, si_id=item["si_id"])
    data(client, headers, "calculate_revision", revision_id=revision_id, complexity="Medium", risk="Medium", new_logo=False, location="Onshore")
    return headers, revision_id


def table(summary) -> list[dict]:
    return [dict(zip(summary["lines"]["columns"], row)) for row in summary["lines"]["rows"]]


# ------------------------------------------------------------------ D1

def test_d1_a_client_minted_id_is_declared_and_described_as_a_uuid(client, writer):
    headers = bearer(client)
    tools = listed(client, headers)
    minted = [("create_estimate", "estimate_id"), ("add_line", "line_id"), ("add_custom_line", "line_id")]
    for name, argument in minted:
        spec = tools[name]["inputSchema"]["properties"][argument]
        assert spec.get("format") == "uuid", (name, argument, spec)
        assert "UUID" in spec["description"] and "any identifier" not in spec["description"]
        assert "any identifier" not in tools[name]["description"], name
        assert "UUID" in tools[name]["description"], name
    # every other argument a tool declares as minted by the caller says the same
    for t in tools.values():
        for argument, spec in t["inputSchema"]["properties"].items():
            if "you mint" in (spec.get("description") or ""):
                assert spec.get("format") == "uuid", (t["name"], argument)
    # and the server holds what the schema says
    bad = refused(client, headers, "create_estimate", estimate_name="x", estimate_id="my-own-key")
    assert bad["status"] == 422 and bad["refused"]["code"] == "VALIDATION"
    assert any("estimate_id" in f["field"] for f in bad["refused"]["fields"])
    good = data(client, headers, "create_estimate", estimate_name="x", estimate_id=str(uuid.uuid4()))
    assert good["estimate_name"] == "x"


# ------------------------------------------------------------------ D2

def test_d2_level_hours_is_the_levels_one_unit_figure_whatever_the_override(client, estimate):
    headers, revision_id = estimate
    full = data(client, headers, "get_revision", revision_id=revision_id)["lines"][0]
    one_unit = full[f"snap_level_{full['selected_complexity']}_hours"]
    override = one_unit * 2 + 5
    data(client, headers, "update_line", line_id=full["line_id"], adjusted_hours=override, quantity=3)

    row = table(data(client, headers, "get_revision", revision_id=revision_id, detail="summary"))[0]
    assert row["level_hours"] == one_unit            # the selected level, one unit, from the line's snapshot
    assert row["hours"] == override                  # what the line contributes
    assert row["more"]["adjusted_hours"] == override
    assert row["quantity"] == 3

    data(client, headers, "update_line", line_id=full["line_id"], clear_override=True, selected_complexity=3)
    row = table(data(client, headers, "get_revision", revision_id=revision_id, detail="summary"))[0]
    assert row["level_hours"] == full["snap_level_3_hours"] and row["hours"] == full["snap_level_3_hours"] * 3
    assert "adjusted_hours" not in (row["more"] or {})


def test_d2_hours_is_the_lines_figure_now_not_the_last_runs(client, estimate):
    """Before a recalculation the summary's `hours` is what the line says now, as the workspace shows it."""
    headers, revision_id = estimate
    full = data(client, headers, "get_revision", revision_id=revision_id)["lines"][1]
    data(client, headers, "update_line", line_id=full["line_id"], quantity=4)
    row = table(data(client, headers, "get_revision", revision_id=revision_id, detail="summary"))[1]
    assert row["hours"] == full[f"snap_level_{full['selected_complexity']}_hours"] * 4


# ------------------------------------------------------------------ D3

def test_d3_a_changed_line_does_not_answer_with_the_hours_from_before(client, estimate):
    headers, revision_id = estimate
    before = data(client, headers, "get_revision", revision_id=revision_id)["lines"][0]
    assert before["resolved_hours"] is not None       # the run wrote it

    changed = data(client, headers, "update_line", line_id=before["line_id"], adjusted_hours=45)
    assert changed["current_hours"] == 45
    assert changed["resolved_hours"] is None and changed["calculation_stale"] is True

    level = data(client, headers, "update_line", line_id=before["line_id"], clear_override=True, selected_complexity=1)
    assert level["current_hours"] == before["snap_level_1_hours"] * before["quantity"]
    assert level["resolved_hours"] is None and level["calculation_stale"] is True

    # the figure the write answered with is the one the next read and the next calculation use
    read = data(client, headers, "get_revision", revision_id=revision_id)["lines"][0]
    assert read["current_hours"] == level["current_hours"]
    data(client, headers, "calculate_revision", revision_id=revision_id)
    after = data(client, headers, "get_revision", revision_id=revision_id)
    assert after["lines"][0]["resolved_hours"] == level["current_hours"] and after["calculation_stale"] is False

    # a call that changes nothing answers with the run's figure, which is still true
    same = data(client, headers, "update_line", line_id=before["line_id"], selected_complexity=1)
    assert same["resolved_hours"] == level["current_hours"] and same["calculation_stale"] is False


def test_d3_an_added_line_answers_the_same_way(client, estimate):
    headers, revision_id = estimate
    item = data(client, headers, "search_scope_items", platform="Data Cloud", limit=5)["items"][4]
    added = data(client, headers, "add_line", revision_id=revision_id, si_id=item["si_id"], selected_complexity=3, quantity=2)
    assert added["current_hours"] == item["level_3_hours"] * 2
    assert added["resolved_hours"] is None and added["calculation_stale"] is True
    custom = data(client, headers, "add_custom_line", revision_id=revision_id, template_name="Own work", platform="Data Cloud",
                  role="Developer", level_1_hours=4, level_2_hours=8, level_3_hours=12)
    assert custom["current_hours"] == 8 and custom["resolved_hours"] is None and custom["calculation_stale"] is True


# ------------------------------------------------------------------ D4

def test_d4_a_staffing_row_leads_to_its_explanation(client, estimate):
    headers, revision_id = estimate
    topics = {t["key"] for t in data(client, headers, "explain_revision", revision_id=revision_id)["topics"]}
    for detail in ("summary", "full"):
        rows = data(client, headers, "get_revision", revision_id=revision_id, detail=detail)["full_estimate"]["rows"]
        assert rows
        for row in rows:
            assert row["explain_topic"] in topics, (detail, row["row_key"], row.get("explain_topic"))
            by_row = data(client, headers, "explain_revision", revision_id=revision_id, topics=[row["row_key"]])
            assert "unknown_topics" not in by_row, row["row_key"]
            assert [e["key"] for e in by_row["explanation"]] == [row["explain_topic"]]
    # the same on what calculating and trying return
    calc = data(client, headers, "calculate_revision", revision_id=revision_id, detail="summary")["full_estimate"]["rows"]
    tried = data(client, headers, "try_revision_settings", revision_id=revision_id, risk="High", detail="summary")["tried"]["rows"]
    assert all(r["explain_topic"] in topics for r in calc) and all(r.get("explain_topic") for r in tried)
    # a key that is neither a topic nor a row is still unknown
    assert data(client, headers, "explain_revision", revision_id=revision_id, topics=["lane:Nowhere|consultant|pt"])["unknown_topics"]


# ------------------------------------------------------------------ D5

def audit_of(conn, entity_id) -> list[dict]:
    return [r["detail"] for r in conn.execute(
        "SELECT detail FROM audit.audit_event WHERE entity_id = %s ORDER BY event_id", (str(entity_id),)).fetchall()]


def test_d5_the_audit_says_which_client_wrote(client, estimate, conn):
    headers, revision_id = estimate
    line = data(client, headers, "get_revision", revision_id=revision_id)["lines"][0]
    data(client, headers, "update_line", line_id=line["line_id"], quantity=2, client="artifact")
    data(client, headers, "update_line", line_id=line["line_id"], quantity=3, client="chat")
    data(client, headers, "update_line", line_id=line["line_id"], quantity=4)
    marks = [(d["channel"], d.get("client")) for d in audit_of(conn, line["line_id"]) if "quantity" in d]
    assert marks == [("connector", "artifact"), ("connector", "chat"), ("connector", None)]

    # the pass-through carries it too
    done = data(client, headers, "api_request", method="PATCH", path=f"/api/lines/{line['line_id']}", body={"quantity": 5}, client="artifact")
    assert done["quantity"] == 5 and audit_of(conn, line["line_id"])[-1].get("client") == "artifact"

    # a value outside the list is refused before anything is written
    bad = refused(client, headers, "update_line", line_id=line["line_id"], quantity=9, client="admin")
    assert "client" in json.dumps(bad)
    assert data(client, headers, "get_revision", revision_id=revision_id)["lines"][0]["quantity"] == 5

    # every tool that writes offers it, no tool requires it, and it is described as a label and nothing more
    for t in listed(client, headers).values():
        if t["annotations"]["readOnlyHint"] is False:
            spec = t["inputSchema"]["properties"]["client"]
            assert spec["enum"] == ["artifact", "chat"] and "client" not in t["inputSchema"].get("required", [])


def test_d5_the_marker_is_a_label_and_is_believed_only_from_the_connector(client, writer, conn):
    """It gives nothing and is not read from a browser request: roles decide, as before."""
    headers = bearer(client)
    assert "client" not in listed(client, headers)["whoami"]["inputSchema"]["properties"]         # a tool that only reads has no such argument
    denied = refused(client, headers, "api_request", method="POST", path="/api/admin/estimating/rules/draft", body={}, client="artifact")
    assert denied["status"] in (403, 404, 405)
    made = client.post("/api/estimates", json={"estimate_name": "From a browser"},
                       headers={"X-Dev-User": "tester@zennify.com", "x-estimator-client": "artifact", "x-estimator-channel": "connector"})
    if made.status_code == 201:
        detail = audit_of(conn, made.json()["estimate_id"])[-1]
        assert detail["channel"] == "browser" and "client" not in detail


# ------------------------------------------------------------------ D6

def test_d6_the_library_answers_a_conversation_compactly(client, writer):
    headers = bearer(client)
    spec = listed(client, headers)["search_scope_items"]
    assert spec["inputSchema"]["properties"]["detail"]["enum"] == ["summary", "full"]
    # what `summary` gives is said on the parameter, not in the tool's description (PLAN.md §71)
    assert "summary" in spec["inputSchema"]["properties"]["detail"]["description"]

    full = data(client, headers, "search_scope_items", platform="Financial Services Cloud", limit=40)
    assert full == data(client, headers, "search_scope_items", platform="Financial Services Cloud", limit=40, detail="full")
    assert "detail" not in full and "description" in full["items"][0]

    short = data(client, headers, "search_scope_items", platform="Financial Services Cloud", limit=40, detail="summary")
    assert short["detail"] == "summary" and short["total"] == full["total"]
    columns = short["items"]["columns"]
    assert columns == ["si_id", "platform", "group", "name", "role", "low", "medium", "high", "estimating_factor", "primary_offering"]
    assert len(short["items"]["rows"]) == len(full["items"]) == 40
    for row, item in zip(short["items"]["rows"], full["items"]):
        got = dict(zip(columns, row))
        assert got["si_id"] == item["si_id"] and got["name"] == item["template_name"] and got["role"] == item["role_name"]
        assert [got["low"], got["medium"], got["high"]] == [item["level_1_hours"], item["level_2_hours"], item["level_3_hours"]]
        assert got["estimating_factor"] == item["estimating_factor"]        # a blank stays blank (null), never filled
        assert got["platform"] == item["platform_name"] and got["group"] == item["group_name"]
    size = lambda p: len(json.dumps(p, separators=(",", ":"), default=str))   # noqa: E731
    assert size(short) < 12_000 and size(short) < size(full) / 5
    assert refused(client, headers, "search_scope_items", detail="tiny")
