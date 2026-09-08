# QA — the Estimator as a Claude connector (2026-09-08, v1.13.0)

Run before opening the PR, against a live local server (`uvicorn`, stub
identity, a session secret) using the **official MCP Python SDK 2.2.0 as the
client** — not the contract-test harness. The SDK's own `OAuthClientProvider`
performed discovery, dynamic registration, PKCE and the token exchange unaided,
which is what a Claude connector does; the browser half was completed as a
signed-in person, once in real Chromium (screenshot below) and once per run
over HTTP.

What this proves: a conforming MCP client can be installed against this
server and use it end to end. What it cannot prove here: the Google sign-in
leg, which is the production sign-in and is unchanged, and Development itself,
where the endpoint exists only after this is merged and deployed.

## The consent page, as rendered

![the consent page in Chromium](qa/mcp_consent_page.png)

Chromium result: heading `Connect Claude to the Estimator`; names the client
and the person; **Allow** lands on `https://claude.ai/api/mcp/auth_callback`
with `state` round-tripped and a `code` present.

## The live run, step by step

1. **Unauthenticated POST /mcp answers 401 with the RFC 9728 challenge**
   - `status`: 401
   - `www-authenticate`: Bearer resource_metadata="http://127.0.0.1:8765/.well-known/oauth-protected-resource"
2. **SDK built the authorisation URL**
   - `path`: /oauth/authorize
   - `response_type`: ["code"]
   - `code_challenge_method`: ["S256"]
   - `has_state`: true
   - `has_code_challenge`: true
   - `resource`: ["http://127.0.0.1:8765/mcp"]
   - `redirect_uri`: ["https://claude.ai/api/mcp/auth_callback"]
3. **Consent granted as a signed-in person; code captured from the redirect**
   - `redirected_to`: claude.ai/api/mcp/auth_callback
   - `state_returned`: true
4. **SDK completed discovery, dynamic registration, PKCE and the token exchange on its own**
   - `registered_client_name`: Claude
   - `registered_redirect_uris`: ["https://claude.ai/api/mcp/auth_callback"]
   - `token_type`: Bearer
   - `expires_in`: 43200
   - `has_refresh_token`: true
   - `scope`: estimator
5. **MCP session initialised**
   - `protocol_version`: 2025-06-18
   - `server`: zennify-estimator v1
   - `capabilities`: {"tools": {"list_changed": false}}
   - `instructions_mention_hours_only`: true
6. **tools/list**
   - `count`: 38
   - `read_only_marked`: 25
   - `writers_marked`: 13
   - `first_five`: ["whoami", "current_release", "search_scope_items", "get_scope_item", "scope_item_capabilities"]
7. **whoami — the session is the person who consented**
   - `email`: qa@zennify.com
   - `roles`: []
8. **search_scope_items**
   - `total`: 21
   - `first`: SI-DC-016
9. **get_scope_item — 13 supplied fields, blanks left blank**
   - `si_id`: SI-DC-016
   - `template`: Batch Data Transforms
   - `estimating_factor`: # of Transforms
   - `level_2_hours`: 12.0
10. **review_queue as a role-less person is REFUSED, as a result not a crash**
   - `isError`: true
   - `reply`: {  "status": 403,  "refused": {   "code": "FORBIDDEN",   "rule": "Your roles do not permit this action."  } }
11. **…and SUCCEEDS the moment ADMIN is granted — no new token, roles are read per request**
   - `isError`: false
   - `pending_rows`: 916
12. **Estimate built end to end; an override WITHOUT a reason is refused by the database**
   - `estimate_id`: afe8afe0-d492-4aca-92e4-b0492bf960aa
   - `line_added`: 0f3f2447…
   - `override_without_reason`: {  "status": 422,  "refused": {   "code": "OVERRIDE_NEEDS_REASON",   "rule": "An hours override requires a reason."  } }
   - `calculated_total_hours`: ["run_id", "run_at", "rule_version", "input_hash"]
13. **A wrong identifier is a readable refusal**
   - `isError`: true
   - `reply`: {  "status": 404,  "refused": {   "code": "SCOPE_ITEM_NOT_FOUND",   "rule": "No published Scope Item SI-NOPE-999."  } }
14. **The audit ledger holds the estimate creation under the PERSON's address**
   - `actor`: qa@zennify.com
   - `action`: CREATE_ESTIMATE
15. **Expired access token → refresh grant → new token, with NO browser round trip**
   - `refresh_grant_on_the_wire`: true
   - `browser_leg_used`: false
   - `token_sets_grew`: true
   - `still_the_person`: true
16. **SDK built the authorisation URL**
   - `path`: /oauth/authorize
   - `response_type`: ["code"]
   - `code_challenge_method`: ["S256"]
   - `has_state`: true
   - `has_code_challenge`: true
   - `resource`: ["http://127.0.0.1:8765/mcp"]
   - `redirect_uri`: ["https://claude.ai/api/mcp/auth_callback"]
17. **Consent granted as a signed-in person; code captured from the redirect**
   - `redirected_to`: claude.ai/api/mcp/auth_callback
   - `state_returned`: true
18. **Invalid-but-believed-valid token: the SDK recovers (observation of client policy)**
   - `recovered`: true
   - `sdk_re_authorised_via_browser`: true

### The wire, in order

```
→ POST /mcp
← 401 /mcp
→ GET /.well-known/oauth-protected-resource
← 200 /.well-known/oauth-protected-resource
→ GET /.well-known/oauth-authorization-server
← 200 /.well-known/oauth-authorization-server
→ POST /oauth/register
← 201 /oauth/register
→ POST /oauth/token  grant_type=authorization_code
← 200 /oauth/token
→ POST /mcp
← 200 /mcp
→ POST /mcp
← 200 /mcp
→ POST /mcp
← 202 /mcp
→ POST /mcp
← 200 /mcp
→ POST /mcp
← 200 /mcp
→ POST /mcp
← 200 /mcp
→ POST /mcp
← 200 /mcp
→ POST /mcp
← 200 /mcp
→ POST /mcp
← 200 /mcp
→ POST /mcp
← 200 /mcp
→ POST /mcp
← 200 /mcp
→ POST /mcp
← 200 /mcp
→ POST /mcp
← 200 /mcp
→ POST /mcp
← 200 /mcp
→ POST /mcp
← 200 /mcp
---- new session; the provider's recorded expiry has passed ----
→ POST /oauth/token  grant_type=refresh_token
← 200 /oauth/token
→ POST /mcp
← 200 /mcp
→ POST /mcp
← 200 /mcp
→ POST /mcp
← 202 /mcp
→ POST /mcp
← 200 /mcp
→ POST /mcp
← 200 /mcp
---- new session; access token invalid but believed valid ----
→ POST /mcp
← 401 /mcp
→ GET /.well-known/oauth-protected-resource
← 200 /.well-known/oauth-protected-resource
→ GET /.well-known/oauth-authorization-server
← 200 /.well-known/oauth-authorization-server
→ POST /oauth/token  grant_type=authorization_code
← 200 /oauth/token
→ POST /mcp
← 200 /mcp
→ POST /mcp
← 200 /mcp
→ POST /mcp
← 202 /mcp
→ POST /mcp
← 200 /mcp
→ POST /mcp
← 200 /mcp
```

## The whole catalogue, walked

`backend/tests/test_mcp_catalogue_walk.py` calls **every one of the 38 tools**
through `/mcp` with real identifiers from the seeded catalogue, in an order
where each write produces what the next call needs — estimate → settings →
line → override with a reason → calculate → new revision; Platform bridge →
Group bridge → item narrowing → classification; a proposed offering exception
and classification, then their decisions. Every call is asserted to succeed
outright, so a tool whose path or argument shape disagrees with its route
fails by name. It would have caught the placeholder defect on the first run.

| Suite | Result |
|---|---|
| `tests/test_mcp.py` — discovery, the round trip, credential separation, protocol, tools | 27 passed |
| `tests/test_mcp_catalogue_walk.py` — all 38 tools, live through `/mcp` | 1 passed (38 tools walked) |
| Whole contract suite | see BUILD_LOG for this version |

## Findings

1. **The SDK does not use the refresh grant on a bare 401.** Given a token it
   believes valid that the server rejects, it re-authorises through the browser
   rather than refreshing. Given a token it *knows* has expired, it refreshes,
   silently. Both recover; the second is the path Claude takes between
   sessions. Client policy, recorded here so nobody debugs it as a server fault.
2. **Roles are read per request, not per token.** A person refused the review
   queue was allowed it the instant `ADMIN` was granted in the database, on the
   same access token. Revoking a role is therefore immediate for connectors too.
3. **Refusals reach the model as readable results.** A missing role (403), an
   override without a reason (422, `OVERRIDE_NEEDS_REASON`) and a wrong
   identifier (404) each arrive as a result carrying the application's own rule
   text, not as a transport error.
4. The docs said 33 tools; the catalogue has 38. Corrected.

## Repeating this

`qa/mcp/live_client.py` — see the header for the environment it expects. Against
a deployed environment the browser leg needs a real session cookie from a
signed-in browser rather than a minted one.
