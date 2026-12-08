# Pointing the organisation's connector at production

A checklist. Nothing here has been done: the organisation's connector, **Estimator MCP**, still reaches the
development backend, and `whoami` says `environment: development`. Written 2026-12-08 from the repository as it
stands (`infra/production/main.tf`, `infra/modules/estimator`, `infra/scripts/release.sh`, `backend/app/config.py`,
`backend/app/mcp/oauth.py`). Where a value is the owner's to choose, the line says so and gives no value.

No secret is written in this document, and none belongs in a variable file that is committed. Secrets are created
by Terraform in Secret Manager or supplied on the command line of an apply.

## 0. Decisions needed first (owner)

- [ ] Production is approved to carry migration 0029 (the artifact's document store) and the connector's
      pass-through tools. Both are in the image; `PLAN.md` §55.4 and §57 still record them as awaiting the owner.
- [ ] How people reach production: `ingress_mode` is `load_balancer` by default in `infra/production/main.tf`;
      development runs on `run_url`. The choice sets the public address, and so the connector's address.
- [ ] `auth_mode`: `oauth` (the application signs people in; what development uses and what the connector's own
      sign-in is built on) or `iap`. The connector needs `oauth`, or an IAP arrangement that lets Claude reach
      `/mcp`, `/oauth/*` and `/.well-known/*` without the proxy's own sign-in page.
- [ ] Who is the workspace owner in production (`owner_email`), and who holds ADMIN and MARGIN_VIEWER there.
      Roles are per database: nobody's development roles carry over.
- [ ] Whether production starts empty or with estimates copied from development. This checklist assumes empty:
      development estimates are test data, and their runs name development's rule and rate card versions.

## 1. What differs between the two environments

| Thing | Development (today) | Production (to set) |
|---|---|---|
| Terraform root | `infra/development` | `infra/production` |
| `environment` → `ESTIMATOR_ENV` | `development` | `production` (set by the module from the root; never by hand) |
| Cloud SQL instance | `estimator-development` | the instance the production root creates (`estimator-production`); `REGIONAL`, `db-custom-2-7680` |
| `DATABASE_URL`, `CLOUDSQL_INSTANCE` | development's connection name | production's, written by the module from the instance it creates |
| Database users | `estimator-api@…`, `estimator-jobs@…` (IAM) on the development instance | the same two service accounts as IAM users on the production instance, created by the module |
| Cloud Run service, jobs | `estimator`, `estimator-db-gate`, four scheduled jobs, `estimator-recalculate-open` | the same names in the production root's state (a separate project, or the same project if the owner so decides; the names collide in one project) |
| `ESTIMATOR_PUBLIC_URL` | the development service's address | production's public origin (the domain, or the service address for `run_url`) |
| `ESTIMATOR_OAUTH_CLIENT_ID`, `…_CLIENT_SECRET` | the development web client | a Google OAuth web client for production, its secret in Secret Manager |
| `ESTIMATOR_SESSION_SECRET`, `ESTIMATOR_DOWNLOAD_SECRET`, `ESTIMATOR_DATASET_PEPPER` | generated for development | generated afresh by the production apply; never copied |
| `ESTIMATOR_OWNER_EMAIL` | the development owner | the owner named in section 0 |
| Buckets | `…-estimator-{datasets,exports,sdw-uploads,sources}` | production's own four |
| `ESTIMATOR_MCP_DETAIL_DEFAULT` | not set (`full`) | `summary`, once every published artifact asks for `full` by name (`PLAN.md` §62.2). **Not yet in Terraform**: add it to the module's service environment, or a release removes a value set by hand |
| `ESTIMATOR_MCP_PASSTHROUGH` | not set (on) | not set, unless the owner declines the pass-through (then `0`) |

## 2. Google sign-in (the OAuth audience and its allowed origins)

- [ ] Create, or choose, the Google OAuth **web application** client for production. Its client id is what
      `ESTIMATOR_OAUTH_CLIENT_ID` carries and what Google signs tokens for (the audience).
- [ ] Authorised JavaScript origin: production's public origin, exactly as `ESTIMATOR_PUBLIC_URL` will hold it
      (scheme and host, no trailing slash).
- [ ] Authorised redirect URI: that origin followed by `/auth/callback` (`backend/app/modules/auth.py`), the same
      path development's client lists on its own host.
- [ ] The consent screen is Internal to the Zennify Google Workspace, as development's is. Sign-in is refused for
      an address outside `@zennify.com` by the application as well (`EMAIL_NOT_ZENNIFY`).
- [ ] Supply the client id and secret to the production apply as `iap_client_id` and `iap_client_secret`: the
      module uses the same two variables for both modes, writes the id to `ESTIMATOR_OAUTH_CLIENT_ID` and puts the
      secret in Secret Manager (`estimator-oauth-client-secret`). Pass the secret on the command line or from the
      environment (`TF_VAR_iap_client_secret`), never from a committed file.
- [ ] If `auth_mode = "iap"`: after the first apply, set `iap_audience` from `terraform output iap_audience` and
      apply again, and list who may pass the proxy in `iap_members`.

## 3. The connector's own sign-in

The connector is an OAuth server of its own, at the application's origin. Nothing in it is configured per client:
Claude registers itself (dynamic client registration) and is sent to the application's Google sign-in.

- [ ] `ESTIMATOR_PUBLIC_URL` is set in production. The connector's issuer, its `/.well-known/oauth-protected-resource`
      and the resource a token is bound to are all built from it; with it unset the metadata would be built from
      the request's Host header, which `backend/app/mcp/oauth.py` allows only locally.
- [ ] From outside the network, without signing in, these answer: `GET <origin>/.well-known/oauth-protected-resource`
      (its `resource` ends in `/mcp` and its `authorization_servers` is the origin) and `POST <origin>/mcp` with no
      token (401 with a `WWW-Authenticate` header naming that metadata).
- [ ] Redirect addresses: the connector accepts an `https` redirect, and `http` only to `localhost`. Claude's is
      `https`. No allow-list is kept to edit.
- [ ] Tokens issued by development are signed with development's session secret and are not valid in production.
      Every person signs in to the connector again after the switch; nothing is migrated.

## 4. Build nothing: promote the tested image

Production runs the image development ran, by digest. From Cloud Shell, in the repository at the commit that is
live in development:

- [ ] `infra/scripts/release.sh <project-id> staging --promote-from development`, if staging is used.
- [ ] `infra/scripts/release.sh <project-id> production --promote-from staging` (or `--promote-from development`).
      The script runs `estimator-db-gate` first (migrations, roles, database users) and stops if it fails.
- [ ] Read the plan before `yes`. On a first production apply it creates the instance, the service and the jobs;
      on later ones it should be image changes only. A plan that destroys or replaces the SQL instance is a stop.

## 5. The database of record

The gate job applies the schema and the migrations. The catalogue is loaded by the seed, from the checksummed
sources in the image; nothing is typed.

- [ ] The gate job succeeded on the production instance.
- [ ] `make validate` (or the release's `dbcheck.sh`) against production: `database/validation.sql` passes end to end.
- [ ] The GSIM is the 387 rows of the checksummed workbook, and the capability release is the current one
      (`current_release` through the connector, or the Admin Console overview).
- [ ] An ACTIVE rule set and an ACTIVE rate card exist (`seed/load_estimating_rules.py`, from
      `handoff/sources/estimating/`). Without them every calculation answers `NO_ACTIVE_RULES` or `NO_ACTIVE_RATE_CARD`.
- [ ] Only APPROVED bridges feed the capability and offering filters. Bridges approved in development were
      approved there; approve in production through the review screens, or by the owner's decision with
      `infra/scripts/approve_seeded_bridges.sh`, and record which.
- [ ] `infra/scripts/grant_roles.sh` (or the Admin Console) gives ADMIN to the people named in section 0.
      Check with `infra/scripts/admincheck.sh`.
- [ ] Point-in-time recovery and the backup retention of the production root are on (they are, by default).

## 6. Switch the connector

- [ ] In Claude's organisation settings, edit the existing connector **Estimator MCP** and change its address to
      `<production origin>/mcp`. **Keep the name**: the published artifact is built for it and finds it by name.
      If the address cannot be edited in place, remove it and add it again under exactly the same name.
- [ ] Each person reconnects once (Settings → Connectors → Estimator MCP → connect). Until they do, their calls
      fail with `needs_reauth`, and the artifact says so.
- [ ] Publish nothing new for the artifact: it has no address in it. It reads whichever backend the connector
      of that name reaches.

## 7. Prove it

As an Administrator, then as someone with no role:

- [ ] `whoami` says `environment: production`, the person's own address, and their production roles.
- [ ] `search_scope_items` with `detail: "summary"` returns items; `total` over the whole library is 387.
- [ ] Build a three-line estimate, calculate it with all four settings, read it back with `get_revision`. The
      rule and rate card versions it names are production's active ones.
- [ ] The person with no role sees no `cost` and no `cost_rate` in `get_revision`, in either detail; the
      Administrator does.
- [ ] The audit log shows those writes under the person, `channel: connector`.
- [ ] The artifact opens to the home screen, lists that estimate, and exports it to Excel.
- [ ] A change made in the web application at the production address shows in the artifact within thirty seconds.
- [ ] Delete the test estimate.

## 8. Afterwards

- [ ] Set `ESTIMATOR_MCP_DETAIL_DEFAULT=summary` in Terraform for production, when the published artifact is
      built from a commit that asks for `full` by name.
- [ ] Decide what becomes of development's connector access: a second connector under another name (for example
      "Estimator MCP (development)") keeps testing possible without touching what the organisation uses.
- [ ] Record the switch in `BUILD_LOG.md` with the image digest, the date and who did it.

## Rolling back

Point **Estimator MCP** back at the development address and have people reconnect. Estimates built in production
stay in production; nothing is copied back. The production service and database can be left running.
