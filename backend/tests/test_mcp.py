"""The connector: discovery, the OAuth round trip, and the tools themselves.

The load-bearing assertions here are not the happy paths. They are:

  * a connector access token is NOT a sign-in cookie, and a sign-in cookie is
    NOT a bearer token — in both directions, because one signed blob standing
    in for the other is the failure that would make the whole surface a way
    round the front door;
  * a tool call is refused for someone whose roles would refuse them in the
    interface, by the same dependency;
  * a tool that decides something writes the audit row, under the person's own
    address — which is what keeps the ledger answerable.
"""
import base64
import hashlib
import os
import re
from urllib.parse import parse_qs, urlparse

import pytest

os.environ.setdefault("ESTIMATOR_SESSION_SECRET", "test-secret-for-signing-only")

from app import session  # noqa: E402
from app.mcp import tokens  # noqa: E402
from app.mcp.tools import BY_NAME, CATALOGUE  # noqa: E402

from conftest import TESTER, grant  # noqa: E402

VERIFIER = "a" * 64
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).decode().rstrip("=")
REDIRECT = "https://claude.ai/api/mcp/auth_callback"


def register(client, uris=(REDIRECT,)) -> str:
    r = client.post("/oauth/register", json={"client_name": "Claude", "redirect_uris": list(uris)})
    assert r.status_code == 201, r.text
    return r.json()["client_id"]


def authorise(client, client_id, email="tester@zennify.com", challenge=CHALLENGE, redirect=REDIRECT):
    """Complete the browser half of the round trip and return the code."""
    client.cookies.set(session.COOKIE_NAME, session.issue(email))
    r = client.get("/oauth/authorize", params={
        "response_type": "code", "client_id": client_id, "redirect_uri": redirect,
        "code_challenge": challenge, "code_challenge_method": "S256", "state": "xyz",
    })
    assert r.status_code == 200, r.text
    grant_blob = re.search(r'name="grant" value="([^"]+)"', r.text).group(1)
    r = client.post("/oauth/consent", data={"grant": grant_blob, "decision": "allow"}, follow_redirects=False)
    assert r.status_code == 302, r.text
    client.cookies.delete(session.COOKIE_NAME)
    return parse_qs(urlparse(r.headers["location"]).query)["code"][0]


def bearer(client, email="tester@zennify.com") -> dict:
    cid = register(client)
    code = authorise(client, cid, email=email)
    r = client.post("/oauth/token", data={
        "grant_type": "authorization_code", "code": code, "client_id": cid,
        "redirect_uri": REDIRECT, "code_verifier": VERIFIER,
    })
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def rpc(client, headers, method, params=None, msg_id=1):
    return client.post("/mcp", headers=headers,
                       json={"jsonrpc": "2.0", "id": msg_id, "method": method, "params": params or {}})


# --------------------------------------------------------------- discovery

def test_protected_resource_metadata_names_the_endpoint_and_the_issuer(client):
    body = client.get("/.well-known/oauth-protected-resource").json()
    assert body["resource"].endswith("/mcp")
    assert body["authorization_servers"] == [body["resource"][: -len("/mcp")]]
    # RFC 9728 puts the resource path after the well-known segment; clients
    # differ on whether they append it, so both must answer.
    assert client.get("/.well-known/oauth-protected-resource/mcp").json() == body


def test_authorization_server_metadata_requires_pkce_and_offers_no_secret(client):
    body = client.get("/.well-known/oauth-authorization-server").json()
    assert body["code_challenge_methods_supported"] == ["S256"]
    assert body["token_endpoint_auth_methods_supported"] == ["none"]
    assert body["registration_endpoint"].endswith("/oauth/register")


def test_discovery_is_not_swallowed_by_the_single_page_app(client):
    # The catch-all answers every unmatched GET with the shell. A discovery
    # document answered with HTML is a connector nobody can add.
    assert client.get("/.well-known/oauth-protected-resource").headers["content-type"].startswith("application/json")


# ------------------------------------------------------------ the challenge

def test_mcp_without_a_token_points_at_the_metadata(client):
    r = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert r.status_code == 401
    assert "resource_metadata=" in r.headers["www-authenticate"]


def test_mcp_rejects_a_token_this_application_did_not_sign(client):
    r = client.post("/mcp", headers={"Authorization": "Bearer not.a.token"},
                    json={"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert r.status_code == 401


# ------------------------------------------------------- the round trip

def test_register_refuses_a_redirect_that_is_not_https_or_loopback(client):
    assert client.post("/oauth/register", json={"redirect_uris": ["http://evil.example/cb"]}).status_code == 400
    assert client.post("/oauth/register", json={"redirect_uris": ["http://localhost:5173/cb"]}).status_code == 201


def test_authorize_without_a_session_goes_through_the_ordinary_sign_in(client):
    cid = register(client)
    r = client.get("/oauth/authorize", params={
        "response_type": "code", "client_id": cid, "redirect_uri": REDIRECT,
        "code_challenge": CHALLENGE, "code_challenge_method": "S256"},
        follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"].startswith("/auth/login?next=")


def test_an_unregistered_redirect_is_reported_here_and_never_redirected_to(client):
    cid = register(client)
    r = client.get("/oauth/authorize", params={
        "response_type": "code", "client_id": cid, "redirect_uri": "https://evil.example/cb",
        "code_challenge": CHALLENGE, "code_challenge_method": "S256"},
        follow_redirects=False)
    assert r.status_code == 400
    assert "location" not in r.headers


def test_plain_pkce_is_refused(client):
    cid = register(client)
    client.cookies.set(session.COOKIE_NAME, session.issue("tester@zennify.com"))
    r = client.get("/oauth/authorize", params={
        "response_type": "code", "client_id": cid, "redirect_uri": REDIRECT,
        "code_challenge": CHALLENGE, "code_challenge_method": "plain"},
        follow_redirects=False)
    assert r.status_code == 302
    assert "error=invalid_request" in r.headers["location"]


def test_the_code_is_useless_without_the_verifier_that_matches(client):
    cid = register(client)
    code = authorise(client, cid)
    r = client.post("/oauth/token", data={
        "grant_type": "authorization_code", "code": code, "client_id": cid,
        "redirect_uri": REDIRECT, "code_verifier": "b" * 64})
    assert r.status_code == 400
    assert r.json()["error"] == "invalid_grant"


def test_a_code_cannot_be_redeemed_by_a_different_client(client):
    cid = register(client)
    other = register(client)
    assert other != cid, "each registration must be its own client, not a hash of its metadata"
    code = authorise(client, cid)
    r = client.post("/oauth/token", data={
        "grant_type": "authorization_code", "code": code, "client_id": other,
        "redirect_uri": REDIRECT, "code_verifier": VERIFIER})
    assert r.status_code == 400


def test_refresh_token_returns_a_working_access_token(client, writer):
    cid = register(client)
    code = authorise(client, cid)
    first = client.post("/oauth/token", data={
        "grant_type": "authorization_code", "code": code, "client_id": cid,
        "redirect_uri": REDIRECT, "code_verifier": VERIFIER}).json()
    again = client.post("/oauth/token", data={
        "grant_type": "refresh_token", "refresh_token": first["refresh_token"], "client_id": cid})
    assert again.status_code == 200
    headers = {"Authorization": f"Bearer {again.json()['access_token']}"}
    assert rpc(client, headers, "tools/list").status_code == 200


# ------------------------------------------- the two credentials never cross

def test_an_access_token_is_not_a_sign_in_cookie(client, writer):
    """The failure that would make this surface a way round the front door."""
    token = tokens.mint(tokens.ACCESS, {"email": "tester@zennify.com", "cid": "x", "res": None}, 3600)
    client.cookies.set(session.COOKIE_NAME, token)
    try:
        assert client.get("/api/me").status_code == 401
    finally:
        client.cookies.delete(session.COOKIE_NAME)


def test_a_sign_in_cookie_is_not_a_bearer_token(client):
    cookie = session.issue("tester@zennify.com")
    r = client.post("/mcp", headers={"Authorization": f"Bearer {cookie}"},
                    json={"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert r.status_code == 401


def test_a_refresh_token_is_not_an_access_token(client):
    rt = tokens.mint(tokens.REFRESH, {"email": "tester@zennify.com", "cid": "x", "res": None}, 3600)
    r = client.post("/mcp", headers={"Authorization": f"Bearer {rt}"},
                    json={"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert r.status_code == 401


# ------------------------------------------------------------------- protocol

def test_initialize_echoes_a_supported_protocol_and_names_the_server(client, writer):
    body = rpc(client, bearer(client), "initialize", {"protocolVersion": "2025-06-18"}).json()
    assert body["result"]["protocolVersion"] == "2025-06-18"
    assert body["result"]["serverInfo"]["name"] == "zennify-estimator"
    # version 2 (handoff_v2/docs/13 §11, TRD-V2-MCP-001): the connector describes the full estimate
    assert "HOURS ONLY" not in body["result"]["instructions"]
    assert "full estimate" in body["result"]["instructions"] and "Size is derived" in body["result"]["instructions"]
    # TRD-V2-MCP-004: cost and cost rates are the restricted figures; the margin reaches every estimator
    text = " ".join(body["result"]["instructions"].split())
    assert "Cost and cost rates are returned only to Administrators and Margin Viewers" in text
    assert "margin before contingency are returned only" not in text and "the margin is returned to every estimator" in text


def test_initialize_publishes_the_brand_mark_as_the_connector_icon(client, writer):
    """A connector with no icon is one nobody recognises in a list. The mark
    is published inline, so a client can show it without fetching from an
    origin it may not be able to reach, and by URL for clients that prefer one."""
    info = rpc(client, bearer(client), "initialize", {}).json()["result"]["serverInfo"]
    assert info["websiteUrl"].startswith("http")
    icons = info["icons"]
    assert icons, "no icons published"
    assert all(i["mimeType"] == "image/png" and i["sizes"] == ["399x400"] for i in icons)
    assert icons[0]["src"].startswith("data:image/png;base64,")
    assert icons[-1]["src"] == info["websiteUrl"] + "/brand/zennify-mark.png"


def test_favicon_is_an_image_not_the_welcome_page(client):
    r = client.get("/favicon.ico")
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/png", "the catch-all must not answer an icon request with HTML"
    assert r.content[:8] == b"\x89PNG\r\n\x1a\n"


def test_a_notification_is_accepted_and_answered_with_nothing(client, writer):
    r = client.post("/mcp", headers=bearer(client),
                    json={"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert r.status_code == 202
    assert r.content == b""


def test_tools_list_is_well_formed_and_marks_the_writers(client, writer, steward, monkeypatch):
    monkeypatch.setenv("ESTIMATOR_MCP_TOOLS", "all")          # every definition, not the short list a person is shown (PLAN.md §65)
    # as an Administrator, who is listed every tool; a person with fewer roles is listed fewer (test_mcp_tool_list.py)
    tools = rpc(client, bearer(client, email="steward@zennify.com"), "tools/list").json()["result"]["tools"]
    # the catalogue, and the two pass-through tools that are on unless an environment turns them off (PLAN.md §57)
    assert len(tools) == len(CATALOGUE) + 2 and [t["name"] for t in tools[-2:]] == ["api_read", "api_request"]
    for tool in tools:
        assert tool["description"].strip()
        assert tool["inputSchema"]["type"] == "object"
        for name in tool["inputSchema"]["required"]:
            assert name in tool["inputSchema"]["properties"], f"{tool['name']} requires an undeclared argument"
    assert next(t for t in tools if t["name"] == "search_scope_items")["annotations"]["readOnlyHint"] is True
    assert next(t for t in tools if t["name"] == "decide_platform_link")["annotations"]["readOnlyHint"] is False


def test_every_tool_path_placeholder_is_a_declared_argument():
    """Counted, not just iterated.

    The first version of this test only looped over what path_params returned,
    so when the pattern behind it failed to match any placeholder containing a
    digit — l3_id, l4_key, si_id — the loop ran zero times and passed. Comparing
    against the braces actually in the path is what makes it a test.
    """
    for tool in CATALOGUE:
        assert len(tool.path_params) == tool.path.count("{"), \
            f"{tool.name}: {tool.path} has placeholders the pattern does not recognise"
        for name in tool.path_params:
            assert name in tool.properties, f"{tool.name}: {{{name}}} in the path is not an argument"
            assert name in tool.required, f"{tool.name}: {{{name}}} in the path must be required"


def test_a_path_placeholder_carries_its_value_into_the_url_not_the_body():
    url, query, body = BY_NAME["decide_platform_link"].split(
        {"platform_name": "Financial Services Cloud", "l3_id": "L3-SF-OMNI", "decision": "APPROVE"})
    assert url == "/api/mapping/platform-links/Financial%20Services%20Cloud/L3-SF-OMNI/decision"
    assert body == {"decision": "APPROVE"} and query == {}


def test_an_unknown_tool_is_a_protocol_error(client, writer):
    body = rpc(client, bearer(client), "tools/call", {"name": "drop_everything", "arguments": {}}).json()
    assert body["error"]["code"] == -32602


def test_missing_required_arguments_are_reported_without_calling_the_api(client, writer):
    body = rpc(client, bearer(client), "tools/call", {"name": "get_scope_item", "arguments": {}}).json()
    assert body["result"]["isError"] is True
    assert "si_id" in body["result"]["content"][0]["text"]


# ---------------------------------------------------------------- the tools

def test_a_read_tool_returns_the_api_payload(client, writer):
    body = rpc(client, bearer(client), "tools/call",
               {"name": "search_scope_items", "arguments": {"q": "identity", "limit": 3}}).json()
    result = body["result"]
    assert result.get("isError") is not True, result
    assert "items" in result["structuredContent"]


def test_a_tool_acts_as_the_person_who_authorised_the_connector(client, conn):
    grant(conn, "someone@zennify.com")
    body = rpc(client, bearer(client, email="someone@zennify.com"), "tools/call",
               {"name": "whoami", "arguments": {}}).json()
    assert body["result"]["structuredContent"]["email"] == "someone@zennify.com"


def test_a_role_refusal_reaches_the_model_as_a_refusal_not_a_crash(client, writer):
    """tester holds no role, so the governed queue refuses them here exactly as
    it refuses them in the interface — same dependency, same 403."""
    body = rpc(client, bearer(client), "tools/call", {"name": "review_queue", "arguments": {}}).json()
    assert body["result"]["isError"] is True
    assert "403" in body["result"]["content"][0]["text"]


def test_a_write_tool_writes_and_the_audit_row_carries_the_person(client, conn, steward):
    grant(conn, "steward@zennify.com", "GSIM_STEWARD", "ADMIN")
    headers = bearer(client, email="steward@zennify.com")
    before = conn.execute("SELECT count(*) AS n FROM audit.audit_event").fetchone()["n"]
    body = rpc(client, headers, "tools/call",
               {"name": "create_estimate", "arguments": {"estimate_name": "From Claude"}}).json()
    assert body["result"].get("isError") is not True, body
    assert body["result"]["structuredContent"]["estimate_name"] == "From Claude"
    after = conn.execute(
        "SELECT actor FROM audit.audit_event ORDER BY occurred_at DESC LIMIT 1").fetchone()
    assert conn.execute("SELECT count(*) AS n FROM audit.audit_event").fetchone()["n"] > before
    assert after["actor"] == "steward@zennify.com"


def test_a_decision_made_through_a_tool_is_audited_like_one_made_in_the_screens(client, conn, steward):
    grant(conn, "steward@zennify.com", "GSIM_STEWARD", "ADMIN")
    row = conn.execute(
        "SELECT platform_name, l3_id FROM mapping.platform_l3_link WHERE mapping_status = 'PROPOSED' LIMIT 1"
    ).fetchone()
    headers = bearer(client, email="steward@zennify.com")
    body = rpc(client, headers, "tools/call", {"name": "decide_platform_link", "arguments": {
        "platform_name": row["platform_name"], "l3_id": row["l3_id"], "decision": "APPROVE"}}).json()
    assert body["result"].get("isError") is not True, body
    audited = conn.execute(
        """SELECT actor, action FROM audit.audit_event
            WHERE entity = 'mapping.platform_l3_link' AND entity_id = %s
            ORDER BY occurred_at DESC LIMIT 1""",
        (f"{row['platform_name']}/{row['l3_id']}",)).fetchone()
    assert audited["action"] == "PLATFORM_LINK_APPROVE"
    assert audited["actor"] == "steward@zennify.com"
