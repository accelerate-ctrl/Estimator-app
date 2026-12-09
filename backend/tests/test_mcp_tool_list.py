"""The connector lists each person the tools their roles allow, and tells Claude when to use them (PLAN.md §64)."""
import json

from app.mcp import passthrough
from app.mcp.server import INSTRUCTIONS, _roles_by_route
from app.mcp.tools import BY_NAME, CATALOGUE
from conftest import grant
from test_mcp import bearer, rpc


def names(client, headers) -> list[str]:
    return [t["name"] for t in rpc(client, headers, "tools/list").json()["result"]["tools"]]


ESTIMATING = {"whoami", "search_scope_items", "get_scope_item", "list_platforms", "list_estimates", "get_estimate", "create_estimate",
              "get_revision", "explain_revision", "create_revision", "set_revision_settings", "set_include_contingency",
              "try_revision_settings", "add_line", "add_custom_line", "update_line", "remove_line", "clear_revision_lines",
              "validate_revision", "calculate_revision", "list_staffing_adjustments", "set_staffing_adjustment",
              "clear_staffing_adjustments", "api_read", "api_request"}


def test_an_estimator_is_listed_the_estimating_tools_and_an_administrator_all_of_them(client, writer, steward):
    estimator = names(client, bearer(client))                              # tester@: signed in, no role
    admin = names(client, bearer(client, email="steward@zennify.com"))     # an Administrator
    assert admin == [t.name for t in CATALOGUE] + list(passthrough.NAMES)  # every tool, in the catalogue's order
    assert ESTIMATING <= set(estimator) < set(admin)
    assert len(estimator) <= 45 and len(admin) - len(estimator) >= 35, (len(estimator), len(admin))
    # the order is the catalogue's, so the two lists differ only by what is left out
    assert estimator == [n for n in admin if n in set(estimator)]


def test_what_is_left_out_is_exactly_what_would_be_refused(client, writer):
    """For every tool: it is absent from an estimator's list if and only if its route requires a role. And the
    route still answers a call to it, with 403 FORBIDDEN, never "no such tool": the list hides nothing that the
    server would have allowed, and decides nothing."""
    headers = bearer(client)
    listed = set(names(client, headers))
    needs = _roles_by_route(client.app)
    assert len(needs) >= 30
    for tool in CATALOGUE:
        governed = bool(needs.get((tool.method, tool.path)))
        assert (tool.name not in listed) is governed, tool.name
    hidden = [t for t in CATALOGUE if t.name not in listed]
    for tool in hidden:
        arguments = {name: "00000000-0000-4000-8000-000000000000" for name in tool.required}
        result = rpc(client, headers, "tools/call", {"name": tool.name, "arguments": arguments}).json()
        assert "error" not in result, tool.name                                  # dispatched, not "no such tool"
        body = json.loads(result["result"]["content"][0]["text"])
        assert result["result"]["isError"] and body["status"] in (403, 422), (tool.name, body)
        if body["status"] == 403:
            assert body["refused"]["code"] == "FORBIDDEN"
    assert sum(1 for t in hidden) >= 35


def test_a_role_adds_its_tools_on_the_next_listing(client, writer, conn):
    before = set(names(client, bearer(client)))
    grant(conn, "tester@zennify.com", "ADMIN")
    after = set(names(client, bearer(client)))
    assert before < after and after == {t.name for t in CATALOGUE} | set(passthrough.NAMES)


def test_the_instructions_say_when_the_tools_are_for_and_when_they_are_not(client, writer):
    said = rpc(client, bearer(client), "initialize", {"protocolVersion": "2025-06-18"}).json()["result"]["instructions"]
    assert said == INSTRUCTIONS
    opening = said[: said.index("Three things worth knowing")]
    assert "WHEN TO USE THESE TOOLS, AND WHEN NOT TO" in opening
    for phrase in ("Use them only when the person asks", "not for general questions about Salesforce", "not at the start of a conversation",
                   "do not call whoami, list_estimates or vocabulary", "ask them in one line"):
        assert phrase in opening, phrase
    assert all(name in BY_NAME for name in ("whoami", "list_estimates", "vocabulary"))     # the tools it names exist
