"""`api_read` and `api_request` (app/mcp/passthrough.py, PLAN.md §56, §57): any route, as the person, and
nothing more.

What matters is what they cannot do: they reach only routes under /api/, a person's roles refuse them
exactly as they refuse them in the browser, the read tool cannot write, and an environment can switch
both off."""
import base64
import json

import pytest

from app.mcp import passthrough
from app.mcp.tools import CATALOGUE
from conftest import grant
from test_mcp import bearer, rpc


@pytest.fixture
def on(monkeypatch):
    monkeypatch.delenv("ESTIMATOR_MCP_PASSTHROUGH", raising=False)       # the default


def read(client, headers, **arguments):
    return rpc(client, headers, "tools/call", {"name": passthrough.READ_NAME, "arguments": arguments}).json()


def call(client, headers, **arguments):
    return rpc(client, headers, "tools/call", {"name": passthrough.NAME, "arguments": arguments}).json()


def refused(body) -> dict:
    assert body["result"]["isError"] is True
    return json.loads(body["result"]["content"][0]["text"])


def test_an_environment_can_switch_it_off(client, writer, steward, monkeypatch):
    monkeypatch.setenv("ESTIMATOR_MCP_PASSTHROUGH", "0")
    monkeypatch.setenv("ESTIMATOR_MCP_TOOLS", "all")
    headers = bearer(client)
    everything = [t["name"] for t in rpc(client, bearer(client, email="steward@zennify.com"), "tools/list").json()["result"]["tools"]]
    assert len(everything) == len(CATALOGUE)                                    # an Administrator's list: the catalogue and nothing more
    names = [t["name"] for t in rpc(client, headers, "tools/list").json()["result"]["tools"]]
    assert passthrough.NAME not in names and passthrough.READ_NAME not in names and set(names) <= set(everything)
    assert "error" in call(client, headers, method="GET", path="/api/me")      # an unknown tool, as before
    assert "error" in read(client, headers, path="/api/me")


def test_the_read_tool_reads_and_cannot_write(client, writer, on):
    headers = bearer(client)
    tools = {t["name"]: t for t in rpc(client, headers, "tools/list").json()["result"]["tools"]}
    assert tools["api_read"]["annotations"]["readOnlyHint"] is True and "method" not in tools["api_read"]["inputSchema"]["properties"]
    assert read(client, headers, path="/api/me")["result"]["structuredContent"]["email"] == "tester@zennify.com"
    assert len(read(client, headers, path="/api/scope-items", query={"limit": 2})["result"]["structuredContent"]["items"]) == 2
    # a method, a body or a file sent to it is ignored: the request is a GET
    sneaky = rpc(client, headers, "tools/call", {"name": "api_read", "arguments": {"method": "POST", "path": "/api/estimates", "body": {"estimate_name": "Sneaked in"}}}).json()
    assert "estimates" in sneaky["result"]["structuredContent"]                 # GET /api/estimates answered: a list, nothing created
    assert conn_count(client, headers) == 0
    assert refused(read(client, headers, path="/mcp"))["status"] == 422


def conn_count(client, headers) -> int:
    return len(read(client, headers, path="/api/estimates", query={"include_archived": "true"})["result"]["structuredContent"]["estimates"])


def test_it_is_listed_and_answers_as_the_person(client, writer, on):
    headers = bearer(client)
    tools = rpc(client, headers, "tools/list").json()["result"]["tools"]
    # the pass-through is listed for everyone, last, after the tools the person's roles allow (test_mcp_tool_list.py)
    assert [t["name"] for t in tools[-2:]] == [passthrough.READ_NAME, passthrough.NAME] and len(tools) <= len(CATALOGUE) + 2
    assert tools[-1]["annotations"]["readOnlyHint"] is False
    me = call(client, headers, method="GET", path="/api/me")["result"]["structuredContent"]
    assert me["email"] == "tester@zennify.com"


def test_a_route_the_catalogue_leaves_out_is_reachable(client, writer, on):
    headers = bearer(client)
    made = call(client, headers, method="POST", path="/api/estimates", body={"estimate_name": "Through the door"})
    estimate_id = made["result"]["structuredContent"]["estimate_id"]
    # renaming an estimate has no named tool
    renamed = call(client, headers, method="PATCH", path=f"/api/estimates/{estimate_id}", body={"estimate_name": "Renamed"})
    assert "isError" not in renamed["result"], renamed
    again = call(client, headers, method="GET", path=f"/api/estimates/{estimate_id}")["result"]["structuredContent"]
    assert again["estimate_name"] == "Renamed"


def test_a_query_reaches_the_route(client, writer, on):
    found = call(client, bearer(client), method="GET", path="/api/scope-items", query={"limit": 3})
    assert len(found["result"]["structuredContent"]["items"]) == 3


def test_roles_refuse_it_exactly_as_in_the_browser(client, writer, conn, on):
    headers = bearer(client)
    assert refused(call(client, headers, method="GET", path="/api/admin/users"))["status"] == 403
    grant(conn, "tester@zennify.com", "ADMIN")
    assert "isError" not in call(client, headers, method="GET", path="/api/admin/users")["result"]


@pytest.mark.parametrize("path", ["/mcp", "/auth/logout", "/oauth/token", "api/me", "/api/../mcp", "https://example.com/api/me", "/apix/me"])
def test_only_routes_under_api_are_reachable(client, writer, on, path):
    assert refused(call(client, bearer(client), method="GET", path=path))["status"] == 422


def test_a_method_outside_the_five_is_refused(client, writer, on):
    assert refused(call(client, bearer(client), method="TRACE", path="/api/me"))["status"] == 422


def test_a_write_is_recorded_as_coming_through_the_connector(client, writer, conn, on):
    call(client, bearer(client), method="POST", path="/api/estimates", body={"estimate_name": "Ledger"})
    row = conn.execute("SELECT actor, detail->>'channel' AS channel FROM audit.audit_event WHERE entity = 'estimate.estimate' ORDER BY event_id DESC LIMIT 1").fetchone()
    assert row == {"actor": "tester@zennify.com", "channel": "connector"}


def test_a_file_comes_back_as_base64(client, writer, conn, on, tmp_path, monkeypatch):
    monkeypatch.setenv("ESTIMATOR_STORAGE_DIR", str(tmp_path))
    headers = bearer(client)
    est = call(client, headers, method="POST", path="/api/estimates", body={"estimate_name": "Export me"})["result"]["structuredContent"]
    revision_id = est["revisions"][0]["revision_id"]
    si = conn.execute("SELECT si_id FROM gsim.scope_item WHERE role_name = 'Consultant' ORDER BY si_id LIMIT 1").fetchone()["si_id"]
    call(client, headers, method="POST", path=f"/api/revisions/{revision_id}/lines", body={"si_id": si})
    done = call(client, headers, method="POST", path=f"/api/revisions/{revision_id}/calculate",
                body={"complexity": "Low", "risk": "Low", "new_logo": False, "location": "Onshore"})
    assert "isError" not in done["result"], done
    job = call(client, headers, method="POST", path=f"/api/revisions/{revision_id}/export")
    assert "isError" not in job["result"], job
    url = job["result"]["structuredContent"]["download_url"]
    path, _, qs = url.partition("?")
    got = call(client, headers, method="GET", path=path, query=dict(p.split("=", 1) for p in qs.split("&") if p))
    file = got["result"]["structuredContent"]["file"]
    assert file["filename"].endswith(".xlsx") and base64.b64decode(file["content_base64"])[:2] == b"PK"
    assert "content_base64" not in got["result"]["content"][0]["text"]            # the bytes are sent once


def test_an_upload_reaches_the_route_as_multipart(client, writer, conn, on):
    grant(conn, "tester@zennify.com", "ADMIN")
    sheet = base64.b64encode(b"not a workbook").decode()
    answer = call(client, bearer(client), method="POST", path="/api/admin/estimating/rate-cards/draft/upload",
                  files=[{"field": "file", "filename": "rates.xlsx", "content_base64": sheet}])
    # the route read the file and refused its contents: it was reached, with the file, as multipart
    assert refused(answer)["status"] in (400, 409, 422)
