# Connecting Claude to the Estimator

The application publishes a Model Context Protocol endpoint, so Claude can be
given the catalogue, the linkage and the estimates as tools rather than as
pasted screenshots. This is the whole of what you need to set it up, and the
whole of what it can do.

## What it is

| | |
|---|---|
| Endpoint | `https://<your estimator domain>/mcp` |
| Transport | Streamable HTTP (JSON-RPC 2.0) |
| Authentication | OAuth 2.1 with PKCE, issued by the Estimator itself |
| Who you are to it | The person who authorised it — signed in with the same Google account you use for the interface |
| Tools | 38, listed below |

## Adding it in Claude

1. In Claude, add a custom connector and give it the URL `https://<domain>/mcp`.
2. Claude registers itself and opens the Estimator's authorisation page.
3. If you are not signed in, you get the ordinary Google sign-in first — the
   same one, with the same `@zennify.com` check.
4. The page names the connector and the address it will act as. Choose **Allow**.
5. Claude comes back with a token and lists the tools.

The connector shows the Zennify mark as its icon: the server publishes it in
`serverInfo.icons` (inline and by URL), and the origin serves it at
`/favicon.ico` as well.

Nothing is installed and nothing is configured on your machine. Access lasts 12
hours and Claude refreshes it silently for 30 days, after which you authorise
again.

## What it can do, and what it cannot

**It acts as you.** Every tool call is dispatched as an ordinary request through
the application, carrying a session for your address. So:

- your roles decide what succeeds. Without the Administrator role the review
  queues refuse Claude exactly as they refuse you in the browser, with the same
  message.
- everything it changes is written to `audit.audit_event` under **your** address.
  A bridge approved through Claude is indistinguishable in the ledger from one
  approved in Capability Mapping Review, because it went through the same
  endpoint.
- every database rule still applies. An hours override without a reason is
  refused. A superseded revision cannot be edited. A Group bridge cannot be
  approved before the Platform bridge beneath it.

**It cannot reach past the API.** There is no database access, no
administration (roles, users, deleting Scope Items), no synchronisation runs,
no imports and no file exports. Those are rare and consequential and belong on
a screen where you can see the whole picture.

**It has the review decisions.** `decide_platform_link`, `decide_group_link`,
`decide_item_link` and the classification and offering decisions are exposed and
they do approve linkage. That was a deliberate choice by the product owner on
2026-09-08. It is worth being clear about what it means: the audit ledger is
this system's answer to "who decided this?", and a decision made through a
connector is recorded under your name whether you weighed the evidence or the
model did. The tool descriptions tell the model to put the evidence in front of
you rather than decide for you; that is guidance, not a guarantee. If you would
rather the queues stayed human-only, removing those seven tools from
`CATALOGUE` in `backend/app/mcp/tools.py` is a one-line change each and nothing
else has to move.

## The tools

**Finding things** — `search_scope_items`, `get_scope_item`,
`scope_item_capabilities`, `scope_item_offerings`, `list_platforms`,
`list_capabilities`, `list_sub_capabilities`, `scope_items_for_sub_capability`,
`list_offerings`, `scope_items_for_offering`, `current_release`, `whoami`.

**Estimating** — `list_estimates`, `get_estimate`, `create_estimate`,
`get_revision`, `create_revision`, `set_revision_settings`, `add_line`,
`update_line`, `remove_line`, `validate_revision`, `calculate_revision`.

**Reviewing** — `review_queue`, `list_platform_links`, `decide_platform_link`,
`list_group_links`, `decide_group_link`, `list_item_links`, `decide_item_link`,
`decide_capability_classification`, `list_groups_for_review`,
`get_group_review`, `offering_review_items`, `decide_offering_exception`,
`decide_offering_classification`.

**Governance** — `data_quality`, `audit_log`.

Version 1 resolves **hours only**. There is no rate card, no timeline and no
revenue, cost or margin anywhere in this system, and the server says so in its
own instructions so a model does not invent them.

## Operating it

**Nothing to deploy beyond the image.** The endpoint is part of the same Cloud
Run service and the load balancer has a single default backend, so no Terraform
change was needed to expose it. It needs `ESTIMATOR_PUBLIC_URL` and
`ESTIMATOR_SESSION_SECRET`, both of which the service already sets for
signing in.

**Revoking access is blunt.** Nothing is stored: a client registration, an
authorisation code and an access token are all signed blobs, which is why there
is no table to replicate between instances and nothing to clean up. The cost is
that a single connector cannot be revoked on its own. Rotating
`ESTIMATOR_SESSION_SECRET` ends every connector authorisation **and every
browser session** at once. That is the same instrument `app/session.py` already
documents for sessions, and it is the honest price of storing nothing.

**Auth modes.** The connector works in `oauth` mode (deployed) and `stub` mode
(local development). It does not work under `iap`: the proxy would intercept the
round trip before the application saw it, and a machine client has no way
through it.

**Where to look when something is wrong.** Every tool call logs one line —
`mcp tool <name> -> <status> in <n>ms (<address>)`. A refusal reaches Claude as
a result rather than an error, carrying the application's own rule text, so the
model can read why and choose differently instead of retrying.
