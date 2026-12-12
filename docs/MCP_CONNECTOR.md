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
| Tools | 51, listed below |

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
  message. The `decide_*` tools say **Administrator**, which is what
  `identity.GOVERNED` is; they used to say "Reviewer role", and someone holding
  `CAPABILITY_MAPPING_REVIEWER` and not ADMIN got a blanket 403 that read like
  a bug.
- everything it changes is written to `audit.audit_event` under **your** address.
  A bridge approved through Claude is indistinguishable in the ledger from one
  approved in Capability Mapping Review, because it went through the same
  endpoint. `channel: connector` is a claim only the in-process dispatcher can
  make: since v1.20.0 the header carries a token minted per process that never
  leaves it, so a signed-in caller can no longer stamp their own rows with it.
- every database rule still applies. An hours override without a reason is
  refused. A superseded revision cannot be edited. A Group bridge cannot be
  approved before the Platform bridge beneath it.

**It cannot reach past the API.** There is no database access, no access
administration (roles, users, database logins), no permanent deletion of a
Scope Item, no synchronisation runs, no worksheet imports and no file exports.
Those are rare and consequential and belong on a screen where you can see the
whole picture. Adding to the library is open (below), and what it adds waits
for a person.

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
`list_offerings`, `offering_capabilities`, `list_data_product_offerings` (since
v1.29.0: Data Modernization's twenty-one data-product offerings, a separate
field from its one capability), `scope_items_for_offering` (with
`include_enabling` since v1.28.0 and `data_product` since v1.29.0),
`offering_membership`, `preview_offering_link`, `current_release`, `whoami`,
`vocabulary`, `legal_binding_set`. The last two were added in v1.20.0 because
`propose_scope_item`'s own description pointed at them and they were not in the
catalogue, so a model had to guess a Role name and a legal set and be told 422.

**Estimating** — `list_estimates`, `get_estimate`, `create_estimate`,
`get_revision`, `create_revision`, `set_revision_settings`, `add_line`,
`add_custom_line`, `update_line`, `remove_line`, `validate_revision`,
`calculate_revision`, and since version 2 `try_revision_settings` (the full
estimate under other deal settings, beside the calculated one; nothing written;
send only the settings to vary, the others are the revision's own) and
`clear_revision_lines` (every line of an editable revision at once, with
`confirm: true`). `add_custom_line` adds scope the library does not have, with
its own three hour levels, as the workspace's "+ Custom" does; without it a
connector could estimate only library items.
`set_revision_settings` takes the four settings the rules use — complexity,
risk, new logo, delivery location; the size is derived by the calculation and
cannot be set.
Every one of them acts on the caller's own estimates only: since v1.23.0 the
connector has no way to list or open anyone else's, whatever the caller's
roles (PLAN.md §28). Everyone's estimates are read by the workspace owner in
the Admin Console, which the connector does not expose.

**Reviewing** — `review_queue`, `list_platform_links`, `decide_platform_link`,
`list_group_links`, `decide_group_link`, `list_item_links`, `decide_item_link`,
`decide_capability_classification`, `list_groups_for_review`,
`get_group_review`, `offering_review_items`, `decide_offering_link`,
`confirm_offering_link`, `bulk_approve_offering_links`, and since v1.28.0
`revert_auto_link`, `list_offering_rulings`, `apply_offering_ruling` and
`register_platform_alias` (PLAN.md §32.5: the auto-approved queue, the four
business rulings the reference left open, and the platform registry), and
since v1.29.0 `offering_trace` (one item's Scope Item → offering → data
product → capability → catalogue offering, per link) and
`delivery_service_disagreement` (where the offering layer's delivery-service
list and the capability side's SERVICE_ACTIVITY list differ — read only;
neither is written from the other, PLAN.md §33); and, from the traceability
audit (PLAN.md §35, re-cut by §37 in v1.30.0), `offering_traceability` (the
offering mapping of record beside the catalogue for every published Scope
Item, counted by verdict — ALIGNED, CATALOGUE_TO_ALIGN, CATALOGUE_UNMAPPED,
GAP, NOT_APPLICABLE, NO_DECISION — with `verdict` to list one verdict's
items) and `offering_gaps` (the gap register: each cluster's items, each gap
an IP signal, the estimate lines and hours resolved to it in live revisions,
what the catalogue reaches for its items as the steward's note, a name hint
when the candidate offering is already a catalogue offering; plus the
catalogue offering coverage — which of the thirteen the contract carries).
The decision is the mapping of record; where the catalogue's own derivation
reads differently, the catalogue bridges are aligned to it later, never the
other way round; `scope_item_offerings` prints that per item under
`catalogue_alignment`, with the offerings of record, the sub-capabilities the
item addresses and the accuracy. Since v1.31.0 (PLAN.md §38)
`catalogue_alignment` evaluates the alignment per Scope Item — which offerings
it offers, which sub-capabilities it addresses, whether the catalogue reaches
the offerings (MATRIX / EXCEPTION / NONE) and whether the matrix lists those
sub-capabilities (SUPPORTED / PARTIAL / UNSUPPORTED / NO_SUB_CAPABILITY), with
the per-offering accuracy — and `align_catalogue_to_offerings` writes the
alignment: an approved commercial inclusion under your name for every offering
of record the matrix does not reach (idempotent; `dry_run` first; the accuracy
is measured, never changed). `replace_offering_decision`
(PLAN.md §36) is the reviewer's own decision for one item — productised,
enabling, gap or delivery service with its type — replacing whatever stood,
with a reason; a delivery service has zero offerings, and
`set_scope_item_classification` makes the capability side say the same, so
both rails can be made to agree from the connector. Offering, data-product
offering and capability are three separate fields in every answer; never
match them by name (Campaign Performance Analytics is both a PCE capability
and a Data Modernization data product).
`decide_offering_link`, `confirm_offering_link` and `bulk_approve_offering_links` replaced
`decide_offering_exception` and `decide_offering_classification` in v1.25.0:
an item's offering is now one reviewed decision (migration 0016, PLAN.md
§31.2) — status, offering, capability, rule and confidence — and the connector
approves, rejects or confirms that decision rather than an exception against a
derivation.

**Governance** — `data_quality`, `data_quality_view`, `audit_log`, `console_overview`.

**The library** (opened by the product owner on 2026-09-15, PLAN.md §19.4) —
`propose_scope_item`, `import_scope_items`, `list_candidates`,
`review_candidate`, `publish_candidate`, `get_scope_item_admin`,
`set_scope_item_mapping`, `set_scope_item_classification`,
`set_scope_item_lifecycle`, and since v1.26.0 `scout_clusters` and
`reopen_scout_cluster` (PLAN.md §31.3): what the custom-scope scout has
noticed across everyone's estimates, and the one decision it leaves to a
person. `list_candidates` takes `scouted` to show only the candidates the
scout proposed. All need the Administrator role.

`set_scope_item_mapping` and `set_scope_item_classification` **propose**; they
do not decide. Until v1.20.0 they wrote their rows straight to APPROVED, which
was the one place in the system where linkage was declared rather than reviewed
— and the server's own instructions tell the model the opposite. The product
owner settled it on 2026-09-22: the rows land PROPOSED and Capability Mapping
Review confirms them, so until a person says so the item goes on resolving to
its Group's approved bridge. Clearing a binding or a classification still takes
effect at once, because it returns the item to a baseline a reviewer already
saw. A proposed or imported row is a candidate that **waits for a person**; `publish_candidate` is
the one act that changes the master, and it is the same database function the
console calls. Every audit row written through the connector carries
`channel: connector`, so the Audit screen can be filtered to what came through
Claude.

Since version 2 the calculation is the **full estimate**: timeline, staffing,
revenue, contingency, cost and margin from the published rule set and rate card
(`handoff_v2/docs/09`). `get_revision` and `calculate_revision` return it under
`full_estimate`; cost and cost rates are omitted server-side for a caller who is
neither an Administrator nor a Margin Viewer, and the server's own instructions
say so, so a model does not invent them. The margin reaches every estimator,
without contingency and with it; `include_contingency` (saved with
`set_include_contingency`) says which the estimate shows. The first
`calculate_revision` carries the four deal settings. A revision whose scope is
incomplete returns its gates and no full estimate. The staffing plan the rules
produce is adjusted by hand with `set_staffing_adjustment`, returned to the
rules with `clear_staffing_adjustments`, and read with
`list_staffing_adjustments`. The timeline the rules calculate is adjusted by hand with
`set_timeline_adjustment` (a phase in weeks, Build in sprints too; each figure is the
phase's whole difference from the calculated timeline, and a reason is optional),
returned to the calculated one with `clear_timeline_adjustments`, and read with
`list_timeline_adjustments`; each change recalculates the staffing plan and every
total on the adjusted timeline (PLAN.md §72). `get_revision` also carries `checks`: the thirteen
checks of the full estimate, each OK or not with one sentence, as Results and
the export's Summary show them.

**The role a line counts as** (release 2.1.0, PLAN.md §53.9 answer 12). `add_line` and
`update_line` take `role`: for a library line, the role it counts as on this estimate, one of the
rule set's four scope roles or the item's own library role to go back to it; the library item is
never changed. Every line returned carries `snap_role` (the library's, as snapshotted),
`chosen_role` (NULL for the library's own) and `role_used`, the one every calculation reads.
A role outside that offer is refused with `ROLE_NOT_OFFERED` and the list. A reason for adjusted
hours is optional.

**Proof.** `qa/mcp/full_estimate_walk.py` drives a running server's `/mcp` endpoint over JSON-RPC
as a connector does: it builds the workbook's LT-01 deal with `add_custom_line`, sets the four
settings, calculates, and checks the full estimate against the golden G-LT01 figures (derived
values, the 8 phases, the 12 staffing rows, the totals to the cent), against the REST API's own
payload, Try changes with one setting, the refusals (size, another person's revision, Clear all
without `confirm`) and an Administrator's cost and margins — 28 checks.

**Which version a connector reaches is the deployment's.** The connector serves whatever the
environment runs: `whoami` returns `version`, and a server still on 1.x describes itself as
"HOURS ONLY" and offers the version 1 tools. Nothing in the connector's own configuration selects
the version; deploying version 2 to the environment does.

## Which tools a person is listed, and when Claude uses them (PLAN.md §64, §65)

A person is listed nineteen tools: what building, changing and reading an estimate end to end takes.

| For | Tools |
|---|---|
| Who the connector acts as | `whoami` |
| The library | `list_platforms`, `vocabulary`, `search_scope_items`, `get_scope_item` |
| Estimates and their revisions | `list_estimates`, `get_estimate`, `create_estimate`, `create_revision` |
| The lines, several changes in one call | `edit_lines` |
| The price | `calculate_revision`, `try_revision_settings` |
| Reading it | `get_revision`, `explain_revision` |
| What is shown, and the plan | `set_include_contingency`, `set_staffing_adjustment`, `clear_staffing_adjustments` |
| The timeline | `set_timeline_adjustment`, `clear_timeline_adjustments` |
| The Estimator page's own way in | `api_read`, `api_request` |

Administration is done in the application and is not on the list for anyone. Every other tool described below is
still answered when called by name; it is only not listed. `ESTIMATOR_MCP_TOOLS=all` on the service lists the
whole catalogue again, each person seeing what their roles allow.

**When a tool is called (PLAN.md §69, §70).** The connector's instructions decide this alone; the tool descriptions
say only what each tool does. The instructions are under 2,000 characters, so the whole text arrives.

- **Estimator work** is a request that names the Estimator, one of the person's estimates, a Scope Item or the
  library; or asks to build, price, change, compare, explain or export an estimate; or asks which Scope Items cover
  a piece of work, or for their hours. For it Claude uses the tools at once: the request is the go-ahead, no
  permission is asked and no step confirmed, the whole job is done and then reported.
- **Anything else**: no tool is called and the Estimator is not mentioned. That covers general Salesforce, client and
  project questions, writing and planning, gathering context, the start of a conversation, and a mention of the
  Estimator by a skill, a file or an earlier answer. A request that is not clearly Estimator work is treated as not.

**Always allowed.** So that nothing prompts, set the connector's tools to "Always allow" in Claude: Settings →
Connectors → the Estimator connector → tool permissions (an organisation owner can set it for everyone). The server
cannot set this. After a deploy that changes the instructions, reconnect the connector to receive them.

## What every answer keeps to (PLAN.md §62, §63)

- **`detail`.** `get_revision`, `calculate_revision` and `try_revision_settings` take `detail`: `summary` (the same
  figures in a few KB) or `full` (the application's whole record). A call that does not say gets `full`, unless the
  service sets `ESTIMATOR_MCP_DETAIL_DEFAULT=summary`. `search_scope_items` takes it too, and its default is always
  `full`. In a summary, a line's `level_hours` is the selected level's hours for one unit, `hours` is what the line
  contributes now, and `more.adjusted_hours` is an adjustment.
- **A write's answer.** `add_line`, `add_custom_line` and `update_line` answer with `current_hours` (what the line
  contributes now), `calculation_stale`, and `resolved_hours`, which is what the last calculation wrote and is null
  while that calculation is stale.
- **From a staffing row to its explanation.** Each row carries `explain_topic`; `explain_revision` takes that, or
  the row's own `row_key`.
- **Settings.** `get_revision` says `settings_chosen`. A new revision shows default settings nobody chose; the
  first `calculate_revision` must carry all four.
- **`client`.** A tool that writes takes an optional `client`, `artifact` or `chat`, recorded beside the change in
  the audit log with `channel: connector`. It is a label and gives no permission.
- **An id you mint** (`estimate_id`, `line_id`) is a UUID.
- **A refusal** is always `{"status", "refused": {"code", "rule", "fields"?}}`. Every code is in
  `docs/ERROR_CODES.md`.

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
