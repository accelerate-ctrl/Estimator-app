"""What the connector lists a person, and what it tells Claude the tools are for (PLAN.md §64, §65)."""
import json

from app.mcp import passthrough
from app.mcp.server import INSTRUCTIONS, INSTRUCTIONS_LIMIT, _roles_by_route
from app.mcp.tools import BY_NAME, CATALOGUE, LISTED
from conftest import grant
from test_mcp import bearer, rpc
from test_pipeline_defects import data, refused

SETTINGS = {"complexity": "Medium", "risk": "Medium", "new_logo": False, "location": "Onshore"}


def tools(client, headers) -> list[dict]:
    return rpc(client, headers, "tools/list").json()["result"]["tools"]


def names(client, headers) -> list[str]:
    return [t["name"] for t in tools(client, headers)]


def test_everyone_is_listed_the_short_list_and_it_is_short(client, writer, steward):
    estimator = names(client, bearer(client))                              # tester@: signed in, no role
    admin = names(client, bearer(client, email="steward@zennify.com"))     # an Administrator
    assert estimator == admin == [t.name for t in CATALOGUE if t.name in LISTED] + list(passthrough.NAMES)
    assert len(estimator) <= 22, len(estimator)                            # 21 since the two timeline tools (PLAN.md §72)
    # nothing of the administration is in it, for anyone: that is done in the application
    needs = _roles_by_route(client.app)
    assert not [n for n in LISTED if needs.get((BY_NAME[n].method, BY_NAME[n].path))]
    # and of what is listed, few tools write
    writers = [t["name"] for t in tools(client, bearer(client)) if t["annotations"]["readOnlyHint"] is False]
    assert sorted(writers) == sorted(["create_estimate", "create_revision", "edit_lines", "calculate_revision", "set_include_contingency",
                                      "set_staffing_adjustment", "clear_staffing_adjustments",
                                      "set_timeline_adjustment", "clear_timeline_adjustments", "api_request"])


def test_the_short_list_builds_changes_and_prices_an_estimate_end_to_end(client, writer):
    """Only tools that are listed are called here: find scope, create, add every line in one call, calculate,
    read, explain, try, change, recalculate, adjust the plan, open a new revision."""
    headers = bearer(client)
    allowed = set(names(client, headers))

    def use(name, **arguments):
        assert name in allowed, name
        return data(client, headers, name, **arguments)

    platform = use("list_platforms")["platforms"][0]["platform_name"] if "platforms" in use("list_platforms") else "Data Cloud"
    found = use("search_scope_items", platform="Data Cloud", limit=5, detail="summary")
    ids = [row[0] for row in found["items"]["rows"]]
    one = use("get_scope_item", si_id=ids[0])
    assert one["si_id"] == ids[0] and platform
    role = next(r for r in use("vocabulary")["roles"] if r == "Developer")

    revision_id = use("create_estimate", estimate_name="Short list")["revisions"][0]["revision_id"]
    built = use("edit_lines", revision_id=revision_id,
                add=[{"si_id": ids[0]}, {"si_id": ids[1], "selected_complexity": 3, "quantity": 2},
                     {"si_id": ids[2], "adjusted_hours": 30, "adjustment_reason": "agreed with the client"}],
                add_custom=[{"template_name": "Data clean-up", "platform": "Data Cloud", "role": role,
                             "level_1_hours": 10, "level_2_hours": 20, "level_3_hours": 30}])
    assert [l["line_no"] for l in built["added"]] == [1, 2, 3, 4] and built["lines"] == 4 and built["removed"] == []
    assert built["added"][2]["adjusted_hours"] == 30 and built["added"][2]["hours"] == 30 and built["added"][3]["hours"] == 20
    assert built["line_hours"] == sum(l["hours"] for l in built["added"]) and built["calculation_stale"] is False

    priced = use("calculate_revision", revision_id=revision_id, detail="summary", **SETTINGS)["full_estimate"]["totals"]
    assert priced["revenue"] > 0 and priced["scope_hours"] == built["line_hours"]
    read = use("get_revision", revision_id=revision_id, detail="summary")
    assert len(read["lines"]["rows"]) == 4 and read["calculation_stale"] is False
    assert use("explain_revision", revision_id=revision_id)["topics"]
    assert use("try_revision_settings", revision_id=revision_id, risk="High", detail="summary")["tried"]["totals"]["contingency"] > 0

    by_no = {l["line_no"]: l["line_id"] for l in built["added"]}
    changed = use("edit_lines", revision_id=revision_id, remove=[by_no[1]],
                  update=[{"line_id": by_no[2], "quantity": 4}, {"line_id": by_no[3], "clear_override": True}],
                  add=[{"si_id": ids[3]}])
    assert changed["removed"] == [by_no[1]] and changed["lines"] == 4 and changed["calculation_stale"] is True
    assert [u["quantity"] for u in changed["updated"]] == [4, 1] and "adjusted_hours" not in changed["updated"][1]
    again = use("calculate_revision", revision_id=revision_id, detail="summary")["full_estimate"]["totals"]
    assert again["scope_hours"] == changed["line_hours"] != priced["scope_hours"]

    use("set_include_contingency", revision_id=revision_id, include_contingency=True)
    row = use("get_revision", revision_id=revision_id, detail="summary")["full_estimate"]["rows"][0]
    use("set_staffing_adjustment", revision_id=revision_id, row_key=row["row_key"], scope="row", hours=3)
    assert use("get_revision", revision_id=revision_id, detail="summary")["staffing_adjustments"]
    use("clear_staffing_adjustments", revision_id=revision_id)
    estimate_id = read["estimate_id"]
    assert any(e["estimate_id"] == estimate_id for e in use("list_estimates")["estimates"])
    assert len(use("get_estimate", estimate_id=estimate_id)["revisions"]) == 1
    assert use("create_revision", estimate_id=estimate_id)["revision_no"] == 2
    assert use("whoami")["email"] == "tester@zennify.com"


def test_several_line_changes_are_all_or_nothing_and_say_which_item_was_refused(client, writer, conn):
    headers = bearer(client)
    revision_id = data(client, headers, "create_estimate", estimate_name="Batch")["revisions"][0]["revision_id"]
    ids = [i["si_id"] for i in data(client, headers, "search_scope_items", platform="Data Cloud", limit=3)["items"]]
    first = data(client, headers, "edit_lines", revision_id=revision_id, add=[{"si_id": ids[0]}, {"si_id": ids[1]}])
    line = first["added"][0]["line_id"]
    count = lambda: conn.execute("SELECT count(*) AS n FROM estimate.estimate_line WHERE revision_id = %s", (revision_id,)).fetchone()["n"]   # noqa: E731
    audits = lambda: conn.execute("SELECT count(*) AS n FROM audit.audit_event").fetchone()["n"]                                             # noqa: E731
    before = (count(), audits())

    # one bad item among good ones: nothing is applied, and the refusal names the item
    no = refused(client, headers, "edit_lines", revision_id=revision_id, remove=[line],
                 update=[{"line_id": first["added"][1]["line_id"], "quantity": 9}], add=[{"si_id": ids[2]}, {"si_id": "SI-NO-SUCH-ITEM"}])
    assert (no["status"], no["refused"]["code"]) == (404, "SCOPE_ITEM_NOT_FOUND")
    assert no["refused"]["item"] == {"list": "add", "index": 1} and "add[1]" in no["refused"]["rule"] and "Nothing in this request" in no["refused"]["rule"]
    assert (count(), audits()) == before
    assert data(client, headers, "get_revision", revision_id=revision_id)["lines"][1]["quantity"] == 1

    cases = [({"update": [{"line_id": line, "adjusted_hours": 5, "clear_override": True}]}, 422, "OVERRIDE_AMBIGUOUS", {"list": "update", "index": 0}),
             ({"add": [{"si_id": ids[2], "quantity": 0}]}, 422, "VALIDATION", None),
             ({"remove": ["00000000-0000-4000-8000-000000000000"]}, 404, "LINE_NOT_FOUND", {"list": "remove", "index": 0}),
             ({}, 422, "NOTHING_TO_CHANGE", None),
             ({"add": [{"si_id": ids[0]}] * 201}, 422, "TOO_MANY_CHANGES", None)]
    for arguments, status, code, item in cases:
        no = refused(client, headers, "edit_lines", revision_id=revision_id, **arguments)
        assert (no["status"], no["refused"]["code"]) == (status, code), (arguments if len(str(arguments)) < 200 else "201 adds", no)
        if item:
            assert no["refused"]["item"] == item
    assert (count(), audits()) == before

    # a line of another revision is not this revision's to change
    other = data(client, headers, "create_estimate", estimate_name="Other")["revisions"][0]["revision_id"]
    theirs = data(client, headers, "edit_lines", revision_id=other, add=[{"si_id": ids[0]}])["added"][0]["line_id"]
    for arguments in ({"remove": [theirs]}, {"update": [{"line_id": theirs, "quantity": 3}]}):
        assert refused(client, headers, "edit_lines", revision_id=revision_id, **arguments)["refused"]["code"] == "LINE_NOT_FOUND"
    assert data(client, headers, "get_revision", revision_id=other)["lines"][0]["quantity"] == 1

    # each item is recorded exactly as its single call would have been, with the client that made it
    done = data(client, headers, "edit_lines", revision_id=revision_id, remove=[line], add=[{"si_id": ids[2]}], client="chat")
    actions = [r["action"] for r in conn.execute("SELECT action, detail FROM audit.audit_event ORDER BY event_id DESC LIMIT 2").fetchall()]
    assert sorted(actions) == ["ADD_LINE", "REMOVE_LINE"] and done["lines"] == 2
    assert conn.execute("SELECT detail FROM audit.audit_event ORDER BY event_id DESC LIMIT 1").fetchone()["detail"]["client"] == "chat"
    # a repeated line_id in a retried call makes no second line
    mine = "7d0d6b3a-2f39-4e0b-9a55-0e9f2f4b6c11"
    a = data(client, headers, "edit_lines", revision_id=revision_id, add=[{"si_id": ids[0], "line_id": mine}])
    b = data(client, headers, "edit_lines", revision_id=revision_id, add=[{"si_id": ids[0], "line_id": mine}])
    assert a["lines"] == b["lines"] == 3 and a["added"][0]["line_id"] == b["added"][0]["line_id"] == mine


def test_a_tool_that_is_not_listed_is_still_answered(client, writer):
    """The Estimator page and saved conversations may call a tool by its older name; it is dispatched as before."""
    headers = bearer(client)
    listed = set(names(client, headers))
    revision_id = data(client, headers, "create_estimate", estimate_name="Older names")["revisions"][0]["revision_id"]
    si = data(client, headers, "search_scope_items", platform="Data Cloud", limit=1)["items"][0]["si_id"]
    for name in ("add_line", "update_line", "remove_line", "validate_revision", "set_revision_settings", "list_capabilities", "current_release"):
        assert name not in listed and name in BY_NAME
    line = data(client, headers, "add_line", revision_id=revision_id, si_id=si)
    assert data(client, headers, "update_line", line_id=line["line_id"], quantity=2)["quantity"] == 2
    assert data(client, headers, "validate_revision", revision_id=revision_id) is not None
    assert data(client, headers, "remove_line", line_id=line["line_id"])["removed"] == line["line_id"]
    governed = rpc(client, headers, "tools/call", {"name": "console_overview", "arguments": {}}).json()
    assert json.loads(governed["result"]["content"][0]["text"])["refused"]["code"] == "FORBIDDEN"      # dispatched, and the route decided


def test_the_whole_catalogue_can_be_listed_again_by_setting_and_then_follows_the_roles(client, writer, conn, monkeypatch):
    monkeypatch.setenv("ESTIMATOR_MCP_TOOLS", "all")
    estimator = set(names(client, bearer(client)))
    needs = _roles_by_route(client.app)
    assert len(needs) >= 30
    for tool in CATALOGUE:                                  # absent if and only if its route requires a role
        assert (tool.name not in estimator) is bool(needs.get((tool.method, tool.path))), tool.name
    grant(conn, "tester@zennify.com", "ADMIN")
    assert set(names(client, bearer(client))) == {t.name for t in CATALOGUE} | set(passthrough.NAMES)


def test_the_instructions_alone_decide_when_a_tool_is_called_and_arrive_whole(client, writer):
    """PLAN.md §69, §70. The whole text arrives (a client cut the longer one); it says what Estimator work is, that
    the tools are used for it at once and without asking, and that for anything else no tool is called."""
    said = rpc(client, bearer(client), "initialize", {"protocolVersion": "2025-06-18"}).json()["result"]["instructions"]
    assert said == INSTRUCTIONS
    assert len(said) <= INSTRUCTIONS_LIMIT == 2000, len(said)
    what, use, never = said.index("ESTIMATOR WORK is"), said.index("FOR ESTIMATOR WORK, USE THE TOOLS AT ONCE"), said.index("FOR ANYTHING ELSE, DO NOT CALL A TOOL")
    assert said.index("for nothing else") < what < use < never and what < 250
    for phrase in ("names the Estimator", "build, price, change, compare, explain or export an estimate", "which Scope Items cover"):
        assert phrase in said[what:use], phrase
    # automatic: the request is the go-ahead, the whole job is done, nothing is asked that the person already said
    for phrase in ("The request is the go-ahead", "do not ask permission", "do not confirm each step", "do not offer first",
                   "Do the whole job", "edit_lines with every line in one call", "never your own hours or price",
                   "Ask the person only for what a tool needs"):
        assert phrase in said[use:never], phrase
    # and never for anything else
    for phrase in ("DO NOT MENTION THE ESTIMATOR", "questions about Salesforce", "writing, summarising, planning, email",
                   "gathering context", "the start of a conversation", "only a skill, a file or an earlier answer",
                   "If a request is not clearly Estimator work, it is not"):
        assert phrase in said[never:], phrase
    # the wordings that made it manual, or invited a call, are gone
    for gone in ("wait for a go-ahead", "until they say yes", "Ask in one line", "offer the Estimator", "Say what will change"):
        assert gone not in said, gone
    # every tool the instructions name is one a person is listed
    import re
    named = set(re.findall(r"\b([a-z]+(?:_[a-z]+)+)\b", said)) & set(BY_NAME) | {"api_read", "api_request"}
    assert named <= set(LISTED) | set(passthrough.NAMES), sorted(named - set(LISTED) - set(passthrough.NAMES))


def test_a_listed_tool_is_described_plainly_and_the_instructions_carry_the_rest(client, writer):
    """The owner's ruling (PLAN.md §70, §71): a description says what the tool does, in a sentence or two. When to
    call it, how to use it in a conversation and what not to do are the server instructions' to say, once."""
    listed = {t["name"]: t for t in tools(client, bearer(client))}
    assert set(listed) == set(LISTED) | set(passthrough.NAMES)
    for name, tool in listed.items():
        description = tool["description"]
        if name in BY_NAME:
            assert description == BY_NAME[name].description, name
        assert 20 <= len(description) <= 200, (name, len(description))
        assert description.count(". ") <= 2, name                       # two or three short sentences at most
        for directive in ("USE ONLY", "NEVER", "NOT FOR", "In a conversation", "do not", "Do not", "must", "detail=",
                          "go-ahead", "say so", "note the names"):
            assert directive not in description, (name, directive)
    # a tool that only reads says so to the client, which is what lets a person allow it once and for all
    for name in ("whoami", "list_platforms", "vocabulary", "search_scope_items", "get_scope_item", "list_estimates",
                 "get_estimate", "get_revision", "explain_revision", "try_revision_settings", "api_read"):
        assert listed[name]["annotations"]["readOnlyHint"] is True, name


def test_without_the_pass_through_the_whole_catalogue_is_listed(client, writer, steward, monkeypatch):
    """The Estimator page needs every route. With the pass-through it reaches them through two tools; without it,
    it needs the named ones, so they are listed: the two settings cannot leave the page with nothing to call."""
    monkeypatch.setenv("ESTIMATOR_MCP_PASSTHROUGH", "0")
    admin = names(client, bearer(client, email="steward@zennify.com"))
    assert admin == [t.name for t in CATALOGUE] and not set(passthrough.NAMES) & set(admin)
    for name in ("add_line", "update_line", "remove_line", "set_revision_settings", "console_overview"):
        assert name in admin


def test_the_pages_declaration_and_route_table_are_in_step_with_the_connector():
    """Three things have to agree for the page to work in Claude: what the connector lists, what the page
    declares it may call (`frontend/artifact.capabilities.json`), and the page's table of routes and tools
    (`frontend/src/artifact/tools.ts`, generated). A tool added to the list and not declared is one the page is
    refused; a route changed and not regenerated is one the page calls wrongly."""
    import re
    import subprocess
    import sys
    from pathlib import Path
    repo = Path(__file__).resolve().parents[2]
    declared = json.loads((repo / "frontend" / "artifact.capabilities.json").read_text(encoding="utf-8"))
    expected = [t.name for t in CATALOGUE if t.name in LISTED] + list(passthrough.NAMES)
    estimator = [s for s in declared["mcp"]["servers"] if s["server"].startswith("Estimator")]
    assert estimator, "the page declares no Estimator connector"
    for server in estimator:
        assert server["tools"] == expected, server["server"]
    # the pass-through is declared and listed last, both names: the page reads and writes every other route by it
    assert expected[-2:] == ["api_read", "api_request"]

    table = (repo / "frontend" / "src" / "artifact" / "tools.ts").read_text(encoding="utf-8")
    before = table
    try:
        made = subprocess.run([sys.executable, str(repo / "frontend" / "scripts" / "gen_connector_tools.py")], capture_output=True, text=True, cwd=repo)
        assert made.returncode == 0, made.stderr
        assert (repo / "frontend" / "src" / "artifact" / "tools.ts").read_text(encoding="utf-8") == before, \
            "frontend/src/artifact/tools.ts is out of date: run python frontend/scripts/gen_connector_tools.py"
    finally:
        (repo / "frontend" / "src" / "artifact" / "tools.ts").write_text(before, encoding="utf-8")
    # every route the listed tools serve is in the table, so the page prefers a listed tool to the pass-through
    in_table = set(re.findall(r'"name": "([a-z_]+)"', table))
    assert {n for n in LISTED if BY_NAME[n].shape != "explain"} <= in_table
