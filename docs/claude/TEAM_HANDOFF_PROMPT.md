# Handoff prompt for the team account's Claude Code session

Open any Claude Code session in the team account (no repository needs to be attached; the repository is public)
and paste everything below the line as the first message.

---

You are taking over a finished piece of work. Your job is to **build and publish it from this account**, not to
redesign or rebuild it. Read this whole message before you run anything.

## 0. Get the code

The repository is public: https://github.com/accelerate-ctrl/Estimator-app (default branch `main`). If it is not
already in your working directory, clone it and work inside it:

```bash
git clone https://github.com/accelerate-ctrl/Estimator-app.git
```

```bash
cd Estimator-app && git log --oneline -1
```

You only need to read and build. You will not push, so you need no write access to it.

## 1. What already exists

The Zennify Estimator is a FastAPI and React application on Google Cloud Run with one PostgreSQL 16 database on
Cloud SQL. On top of it we built a **Claude artifact**: the application's own React front end, compiled to a
single HTML file that runs inside Claude and talks to the backend only through an MCP connector.

```
Claude (web or desktop)
  └─ the artifact: one HTML file, the Estimator's own front end
        ├─ connector "Estimator app" ──► Estimator backend (Cloud Run) ──► Cloud SQL (the one shared database)
        ├─ Claude itself: the chat inside the page (the person's Claude plan; no API key anywhere)
        ├─ the artifact's own database: each person's saved conversations, private to them
        └─ optional connectors: Google Drive, Google Sheets, Gamma, Exa, Atlassian
```

All of this is merged to `main` (merge commit `06b5e6b`) and the backend is deployed (image `v2.1.2-06b5e6b`).
The backend, the engine, the rules and the database are shared with the web application and are **not yours to
change**.

What a person can do in the artifact:

- Everything the web application does: catalogue, estimates, workspace, results, analytics, Admin Console,
  offering review, imports and exports. A screen is hidden when the backend does not offer the tool it needs.
- Chat with Claude in the page: attach scoping material (PDF, Word, PowerPoint, Excel, images, text); Claude
  proposes an estimate, refines it in conversation and builds it only on the person's go-ahead.
- "Refine freely": try changes on a copy calculated in the page, and save the refinement.
- Conversations are saved per person.

There is no separate sign-in. The connector acts as the person who authorised it: their Estimator roles decide
what succeeds, cost figures reach only Administrators and Margin Viewers, and every change is audited under
their address.

## 2. Where it is in the repository

| Part | Location |
|---|---|
| Project rules (read first, they override defaults) | `CLAUDE.md` |
| Artifact entry and start-up | `frontend/artifact.html`, `frontend/src/artifact/main.tsx` |
| Requests routed to connector tools | `frontend/src/artifact/api.ts`, `frontend/src/artifact/tools.ts` (generated) |
| The Claude chat | `frontend/src/artifact/ClaudeDock.tsx`, `chats.ts`, `attachments.ts` |
| Refinement | `frontend/src/artifact/refine/` |
| Build configuration | `frontend/vite.artifact.config.ts`, `frontend/scripts/inline_artifact.mjs` |
| **What the page may use (the configuration to declare)** | `frontend/artifact.capabilities.json` |
| Connector pass-through tools `api_read`, `api_request` | `backend/app/mcp/passthrough.py` |
| Refinement store | `db/migrations/0029_prototype_estimate_document.sql`, `backend/app/modules/prototype_store.py` |
| Test of the built artifact without Claude | `qa/artifact/walk.js` |
| Decisions and reasons | `PLAN.md` §55 to §61 |
| Operating notes | `RUNBOOK.md` section "The Estimator as a Claude artifact", `docs/claude/PUBLISHING.md` |

Read `CLAUDE.md`, `docs/claude/PUBLISHING.md` and that `RUNBOOK.md` section before you start. Skim `PLAN.md` §55
to §61 only if you need the reasoning.

## 3. The configuration

**Connector.** The page reaches the Estimator through a connector it finds by display name. It is built and
declared for two names, `Estimator app` and `Estimator MCP`, and uses whichever one this account has. The
connector points at the backend's MCP endpoint `https://estimator-x6o36palzq-uc.a.run.app/mcp` (development, the
only environment that carries the new tools today). If this account's connector has a third name, do not ask an
administrator to rename it: build with `VITE_ESTIMATOR_CONNECTORS="<that name>,Estimator app"`, add a server of
that name with the same tool list to the declaration, and tell me.

**Capabilities.** Declare exactly what is in `frontend/artifact.capabilities.json`, unchanged:

- `sample` with images: the chat in the page, on the person's Claude plan
- `downloads`: exports
- `desktop`: install as a desktop application
- `db` and `user`: each person's saved conversations, private to them
- `mcp`: the servers `Estimator app` and `Estimator MCP`, each with the tools listed in the file (including `api_read`, `api_request`,
  `list_prototype_estimates`, `save_prototype_estimate`, `delete_prototype_estimate`), and the optional servers
  Google Drive, Google Sheets, Gamma, Exa and Atlassian with the tools listed there

Do not add or remove tools. If the publish tool rejects a server because this account has not connected it,
tell me which one rather than dropping it silently.

**Build.** Node 22. The output `frontend/dist-artifact/index.html` (about 3 MB, everything inlined) is ignored
by git and must be built here.

## 4. What to do, in order

1. Confirm the clone is on `main` and that `git merge-base --is-ancestor 06b5e6b HEAD` succeeds. Make no code
   changes.
2. Build:
   ```bash
   cd frontend && npm ci && npm run build:artifact
   ```
   Then confirm `frontend/dist-artifact/index.html` exists and is about 3 MB.
   If the type check or the build fails, stop and show me the error. Do not patch code to get past it.
3. Read the artifact publishing guidance your tools provide before the first publish.
4. Publish `frontend/dist-artifact/index.html` as a **new** artifact titled `Zennify Estimator`. Publish from the
   file on disk; do not paste its contents.
5. Declare the capabilities from `frontend/artifact.capabilities.json` on that artifact.
6. Leave it private. Give me the link and the artifact's identifier.
7. Give me the checklist in section 5 to run myself in Claude.

## 5. The checks I will run before sharing

| Check | Pass when |
|---|---|
| Opens | Home loads and shows my name and roles |
| Full application | Analytics and Admin Console → Estimating → Rate card load |
| Upload and export | A scope item import previews; an estimate exports to Excel |
| Chat | Claude streams, proposes before acting, and builds an estimate from an attached document after my go-ahead |
| Shared database | That estimate appears in the web application |
| Sync back | A change in the web application shows in the artifact within about 30 seconds |
| Attribution | The audit log shows my address, channel `connector` |
| Permissions | A non-administrator sees no cost figures |
| Conversations | A chat is still listed after closing and reopening |
| Refinement | A saved refinement is still there after reopening |
| Desktop | In Claude desktop the artifact installs and opens as an application |

If I report a failed check, diagnose it from the code and propose the fix to me before changing anything.

## 6. Sharing with other teams

You cannot change who can see an artifact; I do that from the artifact's Share menu. Once the checks pass I will
share it at **Contributor** (a Viewer cannot save conversations). Each person then does three things once: open
it, allow the Estimator connector, allow Claude for the page. They also need an Estimator account, because
the connector signs them in as themselves.

## 7. Things you must not do

- Do not rebuild the artifact by hand, restyle it, or replace the front end. It is the web application's own
  code and must stay that way.
- Do not edit `handoff/database/schema.sql`, add migrations, or change `backend/` or the engine.
- Do not edit `frontend/artifact.capabilities.json` unless `backend/app/mcp/tools.py` has changed; in that case
  run `python frontend/scripts/gen_connector_tools.py` first and tell me.
- Do not add controls that do not work. Unsupported screens are already hidden automatically.
- Do not put an API key anywhere. The chat uses each person's Claude plan.
- Do not deploy to Google Cloud, and do not push, fork or open a pull request unless I ask.
- The repository is public, but its contents are Zennify's working data. Do not copy the scope item master, the
  rate card or the estimating rules into the artifact page, a chat reply or any other service.

## 8. Known limits, so you do not "fix" them

- Sync is by polling every 30 seconds and at once after the page's own writes. There is no push.
- Saved conversations belong to the artifact they were written in. This new artifact starts with none; the
  earlier artifact in a personal account is being retired and its conversations do not carry over.
- Estimates, the library, rules and saved refinements are in Cloud SQL and are the same for every copy of the
  artifact.

## 9. Later updates

After a front-end change on `main`: rebuild with the same command and publish the file **over this same
artifact** so its link does not change.
