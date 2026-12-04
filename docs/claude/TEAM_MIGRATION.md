# Moving the Estimator artifact into the team account

This is the plan for re-homing the "Zennify Estimator" Claude artifact from the personal account it was first
published from into the organisation's team account. It is written so that a person, or a Claude Code session
signed in to the team account, can pick it up cold: Part 1 says what is already built, Part 2 is the migration,
Part 3 is a brief to paste into the team account's session.

State at the time of writing (2026-12-04): the code is merged to `main` (merge commit `06b5e6b`, pull request
accelerate-ctrl/Estimator-app#37) and the development backend runs image `v2.1.2-06b5e6b`, which includes
migration 0029 and the connector's new tools.

## Part 1. What is already built

### The shape of it

```
Claude (web or desktop)
  └─ the artifact: one HTML file, the Estimator's own React front end
        ├─ "Estimator app" connector ──► the Estimator backend (Cloud Run) ──► Cloud SQL (the one database)
        ├─ Claude itself (the chat in the page; uses the person's Claude plan, no API key)
        ├─ the artifact's own small database (each person's saved conversations, private to them)
        └─ optional connectors: Google Drive, Google Sheets, Gamma, Exa, Atlassian
```

The artifact is not a second application. It is the same front end as the web application, built with one file
swapped: `frontend/src/api.ts` is replaced by `frontend/src/artifact/api.ts`, which sends every request through
the connector instead of over HTTP. The backend, the rules, the engine and the database are untouched and shared
with the web application.

### What a person can do in it

- Everything the web application does: the catalogue, estimates, the workspace, results, analytics, the Admin
  Console, offering review, imports and exports. A screen is hidden when the backend does not offer the tool it
  needs, so nothing shown is a dead button.
- Talk to Claude in the page: attach scoping material (PDF, Word, PowerPoint, Excel, images, text), have Claude
  propose an estimate, refine it in conversation, and build it on the person's go-ahead.
- "Refine freely": try changes against a copy calculated in the page (`frontend/src/artifact/refine/engine.js`,
  a port of the engine that reproduces the 23 golden vectors) and save the refinement.
- Conversations are saved per person and listed under Chats.

### Who a person is in it

There is no separate sign-in. The connector acts as the person who authorised it: their Estimator roles decide
what succeeds, cost figures reach only Administrators and Margin Viewers, and every change is recorded in the
audit log under their address with channel `connector`.

### Where each part lives

| Part | Location |
|---|---|
| Artifact entry, connect and hide-what-cannot-work logic | `frontend/artifact.html`, `frontend/src/artifact/main.tsx` |
| Request routing to connector tools | `frontend/src/artifact/api.ts`, `frontend/src/artifact/tools.ts` (generated) |
| The Claude chat | `frontend/src/artifact/ClaudeDock.tsx`, `chats.ts`, `attachments.ts` |
| Refinement | `frontend/src/artifact/refine/` |
| Build | `frontend/vite.artifact.config.ts`, `frontend/scripts/inline_artifact.mjs`, `npm run build:artifact` |
| What the page is allowed to use | `frontend/artifact.capabilities.json` |
| Connector pass-through (`api_read`, `api_request`) | `backend/app/mcp/passthrough.py` |
| Refinement store | `db/migrations/0029_prototype_estimate_document.sql`, `backend/app/modules/prototype_store.py` |
| End-to-end test without Claude | `qa/artifact/walk.js`, `qa/artifact/converse.js` |
| Decisions and their reasons | `PLAN.md` §55 to §61 |
| Operating notes | `RUNBOOK.md`, "The Estimator as a Claude artifact"; `docs/claude/PUBLISHING.md` |

### The current artifact (to be retired)

- Title "Zennify Estimator", https://claude.ai/artifact/18bAjoCC441J2kJVUMBCb9, owned by the personal account.
- An earlier standalone prototype artifact also exists in that account and is superseded; `prototype/` in the
  repository is kept only for its engine test.

### What is known and not yet proven

- Proven: the backend tests (2,549), the offering gates and the end-to-end suite pass in CI; the built artifact
  passes `qa/artifact/walk.js` against a local backend through the real `/mcp` endpoint.
- Not yet proven: a full run inside Claude against the deployed connector and the real model. Step 2 below is that
  proof and gates everything after it.
- Sync is by polling: the page re-reads what is on screen every 30 seconds and at once after its own writes. A
  change made in the web application can take up to 30 seconds to show.
- Open for the owner (`PLAN.md` §55.4): migration 0029 and the pass-through are deployed to development but still
  recorded as awaiting the owner's approval; and whether cost rates may appear in refinements for everyone.

## Part 2. The migration

An artifact cannot be transferred between accounts. The migration is: publish the same file from the team
account, prove it, share it, then retire the old one. Nothing in the Estimator's database moves, because every
copy of the artifact reads the same database through each person's connector.

### What moves and what does not

| Thing | Moves? |
|---|---|
| The page and its capabilities | Yes, by building and publishing again |
| Estimates, library, rules, saved refinements | Nothing to move; they are in Cloud SQL |
| People's saved conversations | **No.** They belong to the old artifact. The new one starts empty. |
| The artifact's link | **No.** The new artifact has a new link; the old link must be retired and the new one announced. |
| Each person's "allow" choices | No. Each person allows the connector and Claude once on the new artifact. |

### Step 0. Prerequisites (team account administrator)

1. The team account has Claude Code on the web with access to the repository `accelerate-ctrl/Estimator-app`.
2. The Estimator connector is added for the organisation and is named exactly **Estimator app** (the page calls
   it by that name), pointing at the backend's `/mcp` endpoint of the environment to be used.
3. The account that will own the artifact can sign in to the Estimator with a role that can exercise the checks
   in Step 2 (an Administrator sees every screen).
4. Decide which backend the organisation's artifact points at. Today only development
   (`estimator-development`) carries migration 0029 and the new tools. If production is the target, deploy the
   same image there first; that needs the owner's approval of 0029.

### Step 1. Build and publish from the team account

In a Claude Code session of the team account, on `main`:

```bash
cd frontend && npm ci && npm run build:artifact
```

Then have Claude publish `frontend/dist-artifact/index.html` as a new artifact titled "Zennify Estimator" and
declare the capabilities in `frontend/artifact.capabilities.json` on it. The artifact starts private to the
team account. Record its link here: `__________`.

### Step 2. Prove it before anyone else sees it

As the owner, with the connector freshly connected (disconnect and reconnect if it was connected before the
deployment, so Claude reloads its tool list):

| Check | Pass when |
|---|---|
| Opens | The home screen loads and shows the signed-in person's name and roles |
| Full application | Analytics and Admin Console → Estimating → Rate card load (they need `api_read`) |
| Upload and export | A scope item import previews; an estimate exports to Excel and downloads |
| Chat | Claude answers as it streams, proposes before acting, and builds an estimate from an attached scoping document after a go-ahead |
| Saved to the shared database | That estimate appears in the web application |
| Sync back | A change made in the web application shows in the artifact within about 30 seconds |
| Attribution | The audit log shows the change under the person's address, channel `connector` |
| Permissions | A person without Administrator or Margin Viewer sees no cost figures |
| Conversations | A chat is still listed after closing and reopening the artifact |
| Refinement | A saved refinement is still there after reopening |
| Desktop | Opened in Claude desktop, the artifact installs and opens as an application |

Any failure stops the migration; the old artifact stays in use while it is fixed.

### Step 3. Pilot

Share the new artifact with two or three estimators, at **Contributor** (a Viewer cannot save conversations).
Include one person who is not an Administrator. Run for a few working days and collect what breaks.

### Step 4. Cut over

1. Share the new artifact with the organisation at Contributor.
2. Announce the new link, and that saved conversations in the old artifact do not carry over; anything worth
   keeping should be copied out first. Estimates are unaffected.
3. Tell each person what they do once: open it, allow the Estimator app connector, allow Claude for the page.
   Other connectors are asked for only when first used.
4. After a grace period (a week is suggested), unshare the old artifact, then delete it and the superseded
   prototype artifact from the personal account.
5. Update the link in `RUNBOOK.md`, in this file and on the Jira story.

### Rollback

The old artifact is left untouched until Step 4.4, so rolling back before then is: unshare the new artifact and
keep using the old link. Both read the same database, so no data is lost either way. To take the artifact's
extra reach away from an environment altogether, set `ESTIMATOR_MCP_PASSTHROUGH=0` on the `estimator` service;
the page then hides the screens that depended on it.

### After the migration

The team account owns updates. After a front-end change: rebuild and publish the file over the same artifact
(its link does not change). If `backend/app/mcp/tools.py` changed, run
`python frontend/scripts/gen_connector_tools.py` first and update the Estimator app tool list in
`frontend/artifact.capabilities.json`.

### Decisions needed before Step 4

| Decision | Who |
|---|---|
| Approve migration 0029 and the pass-through as permanent (`PLAN.md` §55.4) | Owner |
| Development or production backend behind the organisation's artifact | Owner |
| Whether cost rates may appear in refinements for every estimator | Owner |
| Which team account owns the artifact, and who may republish it | Team administrator |

## Part 3. Brief for the Claude session in the team account

Paste this as the first message of a Claude Code session on this repository in the team account.

> You are taking over the Zennify Estimator artifact. Read `CLAUDE.md` first, then
> `docs/claude/TEAM_MIGRATION.md`, `docs/claude/PUBLISHING.md`, the section "The Estimator as a Claude artifact"
> in `RUNBOOK.md`, and `PLAN.md` §55 to §61. Everything described there is already built and merged; do not
> rebuild or redesign it.
>
> Your task is Part 2, Step 1 of the migration plan: on `main`, run `cd frontend && npm ci && npm run
> build:artifact`, publish `frontend/dist-artifact/index.html` as a new private artifact titled "Zennify
> Estimator", and declare the capabilities in `frontend/artifact.capabilities.json` on it. Do not share it. Give
> me the link and the Step 2 checklist so I can run it. Do not change application code, the database schema or
> the capabilities file unless a Step 2 check fails and I ask you to fix it.
