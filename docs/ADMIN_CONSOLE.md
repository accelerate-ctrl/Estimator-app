# The Admin Console (v1.20.0; estimate visibility v1.23.0–v1.24.0)

What an Administrator sees under `/admin`, what each screen does, and what it
never does. The console is the `ADMIN` role's; every other account builds
estimates and never sees it. Every governed action it takes is a request to the
same API the connector uses, recorded in the audit ledger against the person
and the channel it came through. Design and decisions: `PLAN.md` §19.

## The shell

One sidebar in six sections, a status strip (environment, version, catalogue
release, last synchronisation, last nightly run, and a link to Health), and the
signed-in account. Old addresses redirect: `/admin/gsim` → Candidates,
`/data-quality`, `/sync` and `/audit` → their new homes under `/admin`.

The **Overview** is the console's front page: the master, the review queues,
the people and the jobs as the database counts them (`mapping.v_console_overview`),
a *needs attention* list (a failed or stale job, rows awaiting a decision,
open access requests), and a card for every screen.

## Scope library

| Screen | Does | Never does |
|---|---|---|
| **Candidates** | Lists proposals by state, searchable and paged; approve, reject, publish one or many; add a Scope Item by hand. Since v1.26.0 a *Scouted* filter shows the candidates the custom-scope scout proposed from five or more estimates, each with its evidence (counts, similarity, hours spread, offering preview); *What the scout is watching* lists the clusters forming, those that match an existing item, and the dismissed, which an Administrator may re-open | Fill a blank source field; publish without a person; show whose estimate a scouted line came from (counts and keyed pseudonyms only) |
| **Scope Items** | Find any item across every lifecycle state; read its thirteen fields as one record (v1.27.0); **edit** its Template name, Description, Assumptions, Estimating Factor, Role, hours, Scoping Guidance and Questions with a reason — by default refreshing the snapshot of every line in a DRAFT or CALCULATED revision, never a frozen one, and recording the edit once with its before/after (`govern.scope_item_edit`); map it by hand inside its Group's bridge; classify its capability absence; retire or restore it with a reason; delete permanently with a reason (leaves a deletion record) | Add a capability, level, feature or offering column to `gsim.scope_item`; move an item's Platform or Group (a Group move is a mapping decision); write a frozen revision |
| **Import from spreadsheet** | Upload `.xlsx`/`.xlsm`/`.csv`; columns automapped to the thirteen fields; rows validated like the form; the mapping corrected and re-checked; commit as SUBMITTED candidates; history of past imports | Guess an ambiguous column; import an identifier; reach the master (RUNBOOK §3c) |

## Linkage

| Screen | Does |
|---|---|
| **Capability Mapping Review** | Confirm Groups one by one; approve or reject Platform→L3 bridges, Group→L4 bridges and per-item narrowing rows, singly or in bulk; only APPROVED rows feed the rails |
| **Offering Mapping Review** | The offering decision for every Scope Item, in schema `offering` since v1.29.0 (migrations 0015 + 0016, reference MAP-2026-10-06-v5.5; PLAN.md §31.2, §32, §33): productised — **offering, data-product offering and capability as three separate fields** (Data Modernization houses twenty-one data-product offerings under its one capability; every other offering is described by a capability) — enabling, a named gap, or a **delivery service** with its type (named by a service rule, never given an offering), with the routing rule, confidence and reason behind it. Approve the reference workbook's rows in bulk by confidence band or one at a time; filter Data Modernization by data product; decide the four **business rulings** the reference left open (R1–R4), each changing only its own offering rows; confirm or **revert** the linker's auto-approved decisions; apply or decline what a **later reference** proposed against a reviewed decision (the decision stands until then); approve or reject **companion link proposals** (a capability or a data product); read which targets are **not estimable** (capabilities and data products, derived from the links) and which became estimable; read each item's **trace** (Scope Item → offering → data product → capability → catalogue offering, one row per link with its state); read where the offering layer's delivery-service list and the capability side's SERVICE_ACTIVITY list **disagree** (reported, never aligned by code — each side is decided on its own screen; a delivery service is one kind of item with zero capabilities and zero offerings on both rails, PLAN.md §36, and the console's attention list names every disagreement); read the **gap register and the mapping of record beside the catalogue** (the *Gaps and traceability* panel, PLAN.md §35, re-cut by §37 in v1.30.0): every gap cluster with its items — each gap an **IP signal**, work delivered that no productised offering covers, never graded by the catalogue — the estimate lines and hours in live revisions that resolved to it, what the catalogue reaches for its items (the steward's note) and a hint when the candidate offering is already a catalogue offering by name; a verdict per published item on whether the Capability Catalogue's own derivation has aligned with the decision yet (`offering.v_rail_agreement`: ALIGNED, CATALOGUE_TO_ALIGN, CATALOGUE_UNMAPPED, GAP, NOT_APPLICABLE, NO_DECISION — the decision is the mapping of record; the catalogue bridges are aligned to it later, never the other way round; nothing is written); and which of the catalogue's thirteen productised offerings the contract carries; since v1.31.0 (PLAN.md §38) the panel opens with the **catalogue aligned to the offerings**: per offering of record how many items address sub-capabilities its catalogue twin's matrix lists (the accuracy, SUPPORTED / PARTIAL / UNSUPPORTED / NO_SUB_CAPABILITY), how the catalogue reaches each (matrix, approved inclusion, not yet), the sub-capabilities the matrix does not list, and the button **Align the catalogue to the offerings**, which writes an approved commercial inclusion (`mapping.scope_item_offering_exception`) under your name for every offering of record the matrix does not reach — the accuracy is measured, never changed; each item's trace prints the sub-capabilities it addresses and its accuracy; replace a decision with your own, with a reason (the database refuses a platform-forbidden offering, a link outside the offering's GTM tech stack, a data product under any offering but Data Modernization, a gap decision on a retired cluster, and a rule disagreement without an override reason; an enabling decision names what it enables); read the routing and service rules — retire or restore one only while the active rules still reproduce the reference — and the catalogue's derivation as evidence. The decision row is what you approve: the database keeps its primary link in step and moves a link that no longer fits into a history nobody rewrites; after every save the two relationship views must be empty or nothing is written. An item belongs to **every** offering it builds for; "builds" and "enables" are shown apart |

## Data

| Screen | Does |
|---|---|
| **Data Quality** | The gaps the database can see, view by view, paged; since v1.29.0 the offering layer's own views sit beside the catalogue's (`offering.v_dq_*`, the two relationship views that must stay empty, the delivery-service disagreement, and `v_dq_alignment_unsupported`, since v1.31.0 the catalogue steward's worklist of items whose sub-capabilities the offering's matrix does not list; `v_dq_catalogue_to_align`, which since v1.30.0 is `v_rail_agreement`'s CATALOGUE_TO_ALIGN and CATALOGUE_UNMAPPED rows for approved decisions: the catalogue steward's worklist, to be aligned to the offering mapping of record later; since v1.32.0 the four integrity views of PLAN.md §41 beside them: `dq.v_blank_strings` (an empty string where the rule says NULL), `dq.v_natural_key_variants` (two Groups or Templates that differ only in case or spacing), `dq.v_linkage_at_stale_release` (an approved bridge still pointing at a superseded catalogue release) and `offering.v_integrity_violations`'s status-parity row, all of which must stay empty; since v1.33.0 `offering.v_line_sync_violations` (an editable estimate line whose offering, attribution or sub-capabilities differ from the rails; the deploy gate fails on it) and `dq.v_lines_behind_the_master` (an editable line whose library hours are not its Scope Item's); since v1.34.0 `mapping.v_offering_matrix_amendments_pending` (an ADD or REMOVE to the catalogue's offering matrix still awaiting the catalogue steward, with the Scope Items that support it)) |
| **Pattern changes** | What the collective store noticed: hours moving under live estimates, tiers and quantities drifting, override trends |
| **Reference Synchronisation** | What the sources bucket holds; stage, validate and apply a new Capability Catalogue release; every run listed |

## Estimates

| Screen | Does | Never does |
|---|---|---|
Both screens are the **workspace owner's** (`ESTIMATOR_OWNER_EMAIL`), not every
Administrator's: everyone's estimates are read by the owner, here and nowhere
else (PLAN.md §28). An Administrator who is not the owner does not see them in
the sidebar or on the Overview, and is told whose they are if they open one by
its address. Everyone — the owner included — sees only their own estimates
under My estimates.

| Screen | Does | Never does |
|---|---|---|
| **All estimates** (owner) | Every estimate in the workspace, searchable by name, client or builder, with its lines, scope hours and exports; open one read-only (each read is audited as `READ_ESTIMATE_AS_OWNER`) | Change, archive, delete or reassign an estimate: **an estimate is its builder's** (PLAN.md §19.7); open it in the workspace |
| **Files** (owner) | Every export and worksheet upload, with a fresh download link on request | |

## Access

| Screen | Does |
|---|---|
| **Users & roles** | Register accounts, grant and revoke the roles, deactivate; the workspace owner is protected |
| **Database access** | Who has a database login as the database sees it; record a request to grant or revoke READ or READ_WRITE, with the exact Terraform entry and `gcloud` steps; mark it applied only once `pg_auth_members` agrees (RUNBOOK §6a) |
| **Platforms** (v1.28.0; schema `offering` since v1.29.0) | The GTM platform registry (21 canonical platforms, each offering's tech stack) and which GSIM Platform stands for which. Register a GSIM Platform with **one alias row** — that alone makes links valid for every offering whose stack has the platform; the allowed pairs are a view over registry × alias, never a loaded table; the platform guard (which offering may be a PRIMARY offering for a Platform) is derived from the active routing rules, never maintained by hand. Rows are registered once and never deleted or rewritten from a screen; the first Scope Item on a newly registered Platform still goes to a person until a routing rule exists for it |

## System

| Screen | Does |
|---|---|
| **Audit** | Every governed action, filterable by actor, action, entity, date and **channel** (browser, connector, job) |
| **Jobs** | The register `govern.job_run`: every scheduled and triggered run with its outcome; run the nightly statistics now, and the custom-scope scout now. The scout runs every weeknight as the nightly's last step (under the same lock) and its card reports that step as its last run, named as a step; "Run now" executes the scout's own Cloud Run job in the cloud and runs it in process locally (PLAN.md §39 — until v1.31.1 the cloud button failed, because the API's database user may not act as `estimator_sync`). The dataset snapshot is not run from the app; its card shows only where it is scheduled (Production) |
| **Health** | The checks: database round trip, migrations against the image, storage, catalogue sources, current release, version, connector; the non-secret facts of this deployment (a secret is shown as set or unset, never its value) |
| **Database console** | The query box (below), and links to the instance and its logs in Google Cloud. Nothing else: the Studio and Cloud Shell links and the connection commands described routes that do not reach this private-IP instance, and the grants table was not something anyone acted on (v1.24.0) |
| **Connector** | The MCP endpoint, its sign-in mode, how to add it in Claude, use in the last 30 days, and every tool with its kind and route |

## What the console cannot do, by design

- It cannot change anyone's estimate. The workspace owner reads everyone's;
  only the person who built an estimate changes it.
- It cannot create a database login. It records the request and shows the
  infrastructure steps; Terraform creates the user, the gate job grants the
  role, and the console verifies before it will call a request applied.
- It cannot fill a blank source field, import an identifier, or publish a
  candidate without a person.
- It cannot modify DDL. Migrations are files in `db/migrations`, proposed in
  `PLAN.md` first.
- It cannot show a secret. Health reports whether each is set.

## The theme (v1.19.0)

Dark by default. The console already had a dark top bar and a dark navigation
rail; only the content between them was light, which is the arrangement that
reads worst — a bright panel framed by two dark ones.

The switch sits at the foot of the rail and the choice is remembered in the
browser. It is the console's alone: the estimator workspace stays light,
because people read source text there all day and a light page is the better
surface for that.

It is one scoped block of design tokens (`frontend/src/styles.css`,
`.console[data-theme="dark"]`), not a per-screen rewrite — the stylesheet was
already token-driven, so every screen, table and control followed without an
override. Three tokens were added to make it possible: `--side-bg` for the rail
(a surface that merely shared a value with `--ink`, which is text), and
`--on-accent` / `--accent-hover`, because white-on-bright-teal is the wrong
contrast when the accent brightens for dark.

## Ask the database (System → Database console, v1.18.0)

A box for one `SELECT`, and the rows underneath it. **Every Administrator**
(v1.24.0, PLAN.md §29). For one who is not the workspace owner, the database's
own per-transaction scan counters say whether the statement read estimate data
— through a view, a join, a function or a statement that then failed — and if
it did, nothing is answered: no rows, and no error text, since an error can
carry a value. The owner's statements are not checked. Functions that run a
string as SQL are refused for everyone, and the planner statistics (`pg_stats`)
for anyone but the owner.

It exists because the instance has no public address and answers only inside
its VPC — and neither Cloud Shell nor Cloud SQL Studio is in that VPC. An
Administrator holding every role in this application still had nowhere to run
a query. The service is in the VPC and already holds SELECT on every schema,
so it asks on their behalf.

It will not write, and four separate things see to that: the statement must
begin `SELECT` or `WITH` and carry no second statement; it runs in a
transaction opened READ ONLY, so a data-modifying CTE fails in the engine
rather than in the parser; it runs on its own connection, rolled back either
way; and `statement_timeout` bounds it at 15 seconds.

**What v1.20.0 changed, and why (PLAN.md §22.2).** A QA audit found three of
those four weaker than they read:

- The "no second statement" check was not literal-aware, so a `--` inside a
  quoted string swallowed the real semicolon and both statements reached the
  engine. Only the READ ONLY transaction stopped the second one. It is a
  proper scanner now — `'…'`, `E'…'`, `"…"`, `$tag$…$tag$`, `--`, nested
  `/* … */` — which also stops refusing `SELECT 'a;b'` for a semicolon that is
  part of the text.
- "Its own connection" was a second connection **from the request pool**, taken
  while the request held the first: ten at once waited on an eleventh that
  could not come. It is now a connection outside the pool, four at a time, and
  a fifth is told 503 `QUERY_BUSY` rather than starving the application.
- The audit ledger recorded only the runs that worked. A refusal left no trace
  at all — the one class of event the ledger most needs. Refusals and failures
  are recorded now, each with its `outcome`.

The answer is bounded by rows **and** by size — 4 MB, with a single very wide
value truncated — and the screen says when it cut. Every statement is written
to the audit ledger under the person's address.

Writing is unchanged and deliberately elsewhere: a person's own Cloud SQL IAM
login at READ_WRITE (Access → Database access, RUNBOOK §6a). The console
borrows the application's reach, never its write privileges.

## Cost (PLAN.md §19.6)

Development runs the database on a shared-core tier, around the clock since
v1.17.5: it was stopped outside 07:00–20:00 Pacific on weekdays until the
people who use it turned out to work outside precisely those hours (PLAN.md
§19.6a). Staging still stops outside that window — it exists to prove a
promotion, not to be available — and Production runs around the clock.

While an instance is stopped the Health strip shows the database as
unavailable, but the service itself stays up and serves the welcome page: the
startup probe does not open the database (§19.3). RUNBOOK §2 says how to start
an instance by hand.
