# Publishing the Estimator artifact, and moving it to another account

The artifact is one file, built from this repository. It is not tied to the account it was first published from:
publishing the same file from another account makes that account's own artifact. Nothing is transferred; there is
no "move" for an artifact.

The full plan for the move to the team account, with its checks and rollback, is `TEAM_MIGRATION.md` beside this file.

## What the artifact is made of

| Thing | Where it lives | Moves with a republish? |
|---|---|---|
| The page | `frontend/dist-artifact/index.html`, built by `cd frontend && npm run build:artifact` | Yes: it is the file you publish |
| What the page may use | `frontend/artifact.capabilities.json` (Claude, files, the desktop app, the database, the connectors and their tools) | Yes: declare it on the new artifact |
| Estimates, the library, rules, refinements | The Estimator's Cloud SQL database | Nothing to move: every copy of the artifact reads the same database through each person's connector |
| People's conversations with Claude | The artifact's own database, private to each person | **No.** They belong to the artifact they were written in. A new artifact starts with none. |

## To publish it from the organisation's team account

1. Sign in to Claude with the team account, in a Claude Code session on this repository.
2. `cd frontend && npm ci && npm run build:artifact`
3. Ask Claude to publish `frontend/dist-artifact/index.html` as a new artifact titled "Zennify Estimator", then to
   declare the capabilities in `frontend/artifact.capabilities.json` on it.
4. In that account, the connector must be named **Estimator app** or **Estimator MCP**: the page is declared for
   both and uses whichever answers. For another name, build with `VITE_ESTIMATOR_CONNECTORS="Name one,Name two"`
   and add a server of that name, with the same tools, to `frontend/artifact.capabilities.json`.
5. Share the artifact with the organisation from its Share menu, at **Contributor**: a Viewer cannot save their
   conversations. Estimates are not affected by the sharing level; they are saved by the connector under each
   person's own Estimator account.
6. Delete or unshare the artifact in the first account, so people do not end up on two copies.

## What each person does once

Open the artifact, allow the Estimator app connector when Claude asks, and allow Claude for the page. Other
connectors (Google Drive, Google Sheets, Gamma, Exa, Atlassian) are asked for only when Claude first uses one, and
only people who have added that connector are asked.

## When the connector's list of tools changes (PLAN.md §65)

The page asks the connector which tools it lists and sends everything else through the pass-through, so it works
with a short list and a long one. A page built before 2026-12-09 does not: it asks for tools by name. **Publish
the page first, then deploy a backend that lists fewer tools.** Declare `frontend/artifact.capabilities.json` as
it is in that commit (for the team account, without the `Estimator app` entry): it names the nineteen.

## After a change to the application

Rebuild and publish the file over the existing artifact. If `backend/app/mcp/tools.py` changed, run
`python frontend/scripts/gen_connector_tools.py` first and update the Estimator app tool list in
`frontend/artifact.capabilities.json`.
