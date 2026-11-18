"""The connector, driven by the official MCP SDK as a real client would drive it.

Run against a live server, never the test client:

    ESTIMATOR_ENV=local ESTIMATOR_SESSION_SECRET=<secret> ESTIMATOR_PUBLIC_URL=http://127.0.0.1:8765 \
      uvicorn app.main:app --app-dir backend --port 8765 &
    ESTIMATOR_SESSION_SECRET=<secret> python qa/mcp/live_client.py

Needs the `mcp` SDK (a test extra). It writes live_client_report.md beside
itself and cleans up what it created, first and last. The consent page in a
real browser is qa/mcp/consent.mjs (node, Playwright).
"""
import asyncio, json, sys, os
import httpx, httpx2, psycopg
from mcp.client.auth import OAuthClientProvider
from mcp.client.client import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.auth import OAuthClientMetadata, OAuthToken
from scaffold import BASE, PERSON, BrowserLeg, MemoryStorage, Report

MCP_URL = f"{BASE}/mcp"
DB = os.environ.get("ESTIMATOR_QA_DB", "host=localhost port=5432 dbname=estimator user=postgres password=pg")
report = Report()
wire: list[str] = []  # every HTTP exchange the SDK made, in order


def text(result):
    return "".join(getattr(c, "text", "") for c in result.content)


def structured(result):
    return result.structured_content or json.loads(text(result))


async def on_request(request):
    line = f"→ {request.method} {request.url.path}{('?' + request.url.query.decode()) if request.url.query else ''}"
    if request.url.path == "/oauth/token":
        body = request.content.decode(errors="replace") if request.content else ""
        grant = [kv.split("=")[1] for kv in body.split("&") if kv.startswith("grant_type=")]
        line += f"  grant_type={grant[0] if grant else '?'}"
    wire.append(line)


async def on_response(response):
    wire.append(f"← {response.status_code} {response.url.path}")


def make_provider(storage: MemoryStorage, leg: BrowserLeg):
    return OAuthClientProvider(
        server_url=MCP_URL,
        client_metadata=OAuthClientMetadata(
            client_name="Claude", redirect_uris=["https://claude.ai/api/mcp/auth_callback"],
            grant_types=["authorization_code", "refresh_token"], response_types=["code"],
            token_endpoint_auth_method="none"),
        storage=storage, redirect_handler=leg.redirect_handler, callback_handler=leg.callback_handler)


def make_client(provider):
    http = httpx2.AsyncClient(auth=provider, event_hooks={"request": [on_request], "response": [on_response]},
                              timeout=60)
    return Client(streamable_http_client(MCP_URL, http_client=http), raise_exceptions=False)


def clean_up():
    """Idempotent, run first and last: a crashed run must not leave the person
    holding a role or the database holding a QA estimate."""
    with psycopg.connect(DB, autocommit=True) as c:
        c.execute("DELETE FROM auth.user_role WHERE user_id = %s AND role_code = 'ADMIN'", (PERSON,))
        for (eid,) in c.execute("SELECT estimate_id FROM estimate.estimate WHERE estimate_name = 'Live SDK QA'").fetchall():
            httpx.delete(f"{BASE}/api/estimates/{eid}", headers={"X-Dev-User": PERSON})


async def main():
    clean_up()
    # 0. what a client sees before it has a token
    r = httpx.post(MCP_URL, json={"jsonrpc": "2.0", "id": 0, "method": "initialize"})
    report.step("Unauthenticated POST /mcp answers 401 with the RFC 9728 challenge",
                {"status": r.status_code, "www-authenticate": r.headers.get("www-authenticate")})

    storage, leg = MemoryStorage(), BrowserLeg(report)
    provider = make_provider(storage, leg)
    async with make_client(provider) as client:
        report.step("SDK completed discovery, dynamic registration, PKCE and the token exchange on its own",
                    {"registered_client_name": storage.client.client_name,
                     "registered_redirect_uris": [str(u) for u in storage.client.redirect_uris],
                     "token_type": storage.tokens.token_type, "expires_in": storage.tokens.expires_in,
                     "has_refresh_token": bool(storage.tokens.refresh_token), "scope": storage.tokens.scope})
        report.step("MCP session initialised",
                    {"protocol_version": client.protocol_version,
                     "server": f"{client.server_info.name} v{client.server_info.version}",
                     "capabilities": json.loads(client.server_capabilities.model_dump_json(exclude_none=True)),
                     "instructions_mention_hours_only": "HOURS ONLY" in (client.instructions or "")})

        tools = await client.list_tools()
        names = [t.name for t in tools.tools]
        report.step("tools/list", {"count": len(names),
                                   "read_only_marked": sum(1 for t in tools.tools if t.annotations and t.annotations.read_only_hint),
                                   "writers_marked": sum(1 for t in tools.tools if t.annotations and t.annotations.read_only_hint is False),
                                   "first_five": names[:5]})

        me = structured(await client.call_tool("whoami"))
        report.step("whoami — the session is the person who consented",
                    {"email": me["email"], "roles": me.get("roles")})
        assert me["email"] == PERSON

        found = structured(await client.call_tool("search_scope_items", {"q": "identity resolution", "limit": 3}))
        report.step("search_scope_items", {"total": found.get("total"), "first": (found["items"] or [{}])[0].get("si_id")})

        one = structured(await client.call_tool("get_scope_item", {"si_id": found["items"][0]["si_id"]}))
        report.step("get_scope_item — 13 supplied fields, blanks left blank",
                    {"si_id": one["si_id"], "template": one["template_name"],
                     "estimating_factor": one.get("estimating_factor"), "level_2_hours": one.get("level_2_hours")})

        # a governed refusal, then the same call after the role is granted in the database
        refused = await client.call_tool("review_queue")
        report.step("review_queue as a role-less person is REFUSED, as a result not a crash",
                    {"isError": refused.is_error, "reply": text(refused)[:160].replace("\n", " ")})
        assert refused.is_error
        with psycopg.connect(DB, autocommit=True) as c:
            c.execute("INSERT INTO auth.user_role (user_id, role_code, granted_by) VALUES (%s,'ADMIN','qa') ON CONFLICT DO NOTHING", (PERSON,))
        allowed = await client.call_tool("review_queue")
        report.step("…and SUCCEEDS the moment ADMIN is granted — no new token, roles are read per request",
                    {"isError": allowed.is_error, "pending_rows": len(structured(allowed)["pending"])})
        assert not allowed.is_error

        est = structured(await client.call_tool("create_estimate", {"estimate_name": "Live SDK QA", "client_name": "QA"}))
        rev = est["revisions"][0]["revision_id"]
        await client.call_tool("set_revision_settings", {"revision_id": rev, "overall_complexity": "Medium",
                               "risk_level": "Low", "new_logo": False, "delivery_location": "Onshore"})
        line = structured(await client.call_tool("add_line", {"revision_id": rev, "si_id": one["si_id"], "selected_complexity": 2}))
        # a reason for adjusted hours is optional since PLAN §52.5 (decision D30): the override is accepted
        adjusted = await client.call_tool("update_line", {"line_id": line["line_id"], "adjusted_hours": 9})
        # the four deal settings are chosen at Calculate (PLAN §52.5, gate G5)
        calc = structured(await client.call_tool("calculate_revision", {"revision_id": rev, "complexity": "Medium", "risk": "Low",
                                                                         "new_logo": False, "location": "Onshore"}))
        report.step("Estimate built end to end; an override WITHOUT a reason is accepted (a reason is optional)",
                    {"estimate_id": est["estimate_id"], "line_added": line["line_id"][:8] + "…",
                     "override_without_reason": text(adjusted)[:140].replace("\n", " "),
                     "calculated_total_hours": calc.get("scope_hours") or list(calc)[:4]})
        assert not adjusted.is_error

        wrong = await client.call_tool("get_scope_item", {"si_id": "SI-NOPE-999"})
        report.step("A wrong identifier is a readable refusal", {"isError": wrong.is_error, "reply": text(wrong)[:120].replace("\n", " ")})

        with psycopg.connect(DB) as c:
            row = c.execute("SELECT actor, action FROM audit.audit_event WHERE entity_id = %s ORDER BY occurred_at LIMIT 1",
                            (est["estimate_id"],)).fetchone()
        report.step("The audit ledger holds the estimate creation under the PERSON's address",
                    {"actor": row[0], "action": row[1]})
        assert row[0] == PERSON

    # refresh, the way Claude does it between sessions: the SAME provider, whose
    # recorded expiry is moved into the past — which is all that twelve hours
    # would do — must renew through the refresh grant with no browser leg.
    import time as _t
    before = storage.token_sets
    provider.context.token_expiry_time = _t.time() - 1
    wire.append("---- new session; the provider's recorded expiry has passed ----")
    async with make_client(provider) as client:
        me = structured(await client.call_tool("whoami"))
    used_refresh = any("grant_type=refresh_token" in w for w in wire)
    report.step("Expired access token → refresh grant → new token, with NO browser round trip",
                {"refresh_grant_on_the_wire": used_refresh, "browser_leg_used": leg.authorize_url_count > 1,
                 "token_sets_grew": storage.token_sets > before, "still_the_person": me["email"] == PERSON})
    ok_refresh = used_refresh and leg.authorize_url_count == 1 and storage.token_sets > before and me["email"] == PERSON

    # and the other case, recorded rather than asserted: a token the client
    # believes valid that the server rejects (rotated secret, tampering). The
    # SDK's policy on that 401 is its own; what matters is that it recovers.
    storage.tokens = OAuthToken(access_token="stale.token", token_type="Bearer", refresh_token=storage.tokens.refresh_token)
    leg3 = BrowserLeg(report)
    wire.append("---- new session; access token invalid but believed valid ----")
    async with make_client(make_provider(storage, leg3)) as client:
        me3 = structured(await client.call_tool("whoami"))
    report.step("Invalid-but-believed-valid token: the SDK recovers (observation of client policy)",
                {"recovered": me3["email"] == PERSON, "sdk_re_authorised_via_browser": leg3.authorize_url is not None})

    clean_up()

    with open("live_client_report.md", "w") as f:
        f.write(report.markdown())
        f.write("\n\n### The wire, in order\n\n```\n" + "\n".join(wire) + "\n```\n")
    print("\nREPORT WRITTEN; wire exchanges:", len(wire))
    assert ok_refresh, "the expired-token path must use the refresh grant"


asyncio.run(main())
