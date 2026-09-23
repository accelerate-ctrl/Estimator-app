# Code review sweep — 2026-09-23

Seven agents read the codebase independently (backend config/runtime, auth and access
control, data integrity and transactions, jobs/sync/the register, infrastructure and
deployment, frontend correctness, MCP connector and query console). Each was asked to
hunt one class of defect: correct-looking code that passes its tests and breaks under
concurrency, load, or deployment.

Roughly sixty findings came back. This is the ranked, de-duplicated list. All seven
agents have now reported; items 44-50 came from the last of them (backend configuration and
runtime) plus one I found while checking its work.

**Status: all fifty are fixed** (v1.21.2). Each fix carries a test, and for the ones where
a test could encode the defect rather than the requirement I reverted the fix and watched
the test fail before keeping it. `make db-gate` passes on a fresh database, the backend
suite is green, and all 41 Playwright acceptance tests pass. PLAN.md §25 records the
decisions, including the two DDL changes (migrations 0013 and 0014) and the one fix that was
considered and rejected. Three findings turned out to have a test arguing FOR the defect;
those tests are replaced and say so.

**Read the verification column.** "Verified here" means I reproduced or read it myself
in this session. "Relayed" means it is an agent's claim that I have not independently
checked — agent reports are model output and carry no authority.

---

## Where the code actually is

| | version | carries |
|---|---|---|
| Development (running) | v1.20.1 | — |
| `main` | v1.21.0 | migration 0012, the acknowledge feature |
| `claude/gallant-hamilton-8hbk99` (unmerged) | v1.21.1 | the commit middleware |

Nothing below is live in Development today. Three of the four worst findings are in the
two versions queued to ship.

---

## Tier 1 — before anything ships

### 1. The commit middleware commits a connection the request has already given back
`backend/app/main.py:99` with `backend/app/db.py:47-73` · **v1.21.1, unmerged** · **Verified here**

This is mine, from three commits ago, and it is worse than the bug it replaced.

`get_db` publishes the connection on `request.state.db` and never unpublishes it. FastAPI
builds the response for a *raised* `HTTPException` outside the dependency exit stacks
(`fastapi/routing.py:133-158`), so on any refusal the ordering is: endpoint raises →
stacks unwind → `with pool.connection()` rolls back and **returns the connection to the
pool** → the 422 is built → my middleware calls `commit()` on it.

Reproduced with no database involved:

```
/ok     -> 200    checked out → middleware commits (still checked out=True) → returned
/refuse -> 422    checked out → RETURNED TO POOL → middleware commits (still checked out=False)
```

404, 409 and 422 are ordinary traffic here. Under load another request has that connection
by then, and the stray commit makes its half-finished transaction durable — the data
integrity agent reproduced exactly that: request B inserted a row, B rolled back, the row
survived. Every multi-statement write is exposed: `commit_import`, `delete_scope_item`,
`create_revision`, the SDW import, every bulk decision.

The old bug served a stale read. This one can commit someone else's partial work.

**Independently corroborated and measured.** Two agents found this separately. The second
instrumented the real `get_db` / `commit_request_connection` under load, checking
`txid_status()` afterwards on transactions that *must* all have aborted:

| pool `max_size` | clients | wrongly committed |
|---|---|---|
| 10 (production) | 16, 50 ms hold | 39 of 240 |
| 10 (production) | 16, 1 ms hold | 87 of 320 (27%) |
| 1 | 16 | 118 of 240 (49%) |
| **control — middleware commit disabled** | same load | **0 of 240** |

One line fixes it: clear the handle when the dependency exits, so only a connection the
request still owns is ever committed. Verified that this restores correct behaviour on both
paths and leaves the console's refusal-ledger (`console._answer`, which *returns* rather
than raises) working.

Also: the comment I wrote at `main.py:92-96` claims "a refusal commits what it wrote too".
That is false for a raised refusal — it rolls back. Only `console._answer` behaves as
documented. The comment needs correcting whatever else happens.

### 2. The development identity stub is not gated on the environment
`backend/app/identity.py:116-124`, `config.py:59-60` · on main · **Verified here**

`_asserted_email` dispatches `oauth` → session cookie, `iap` → verified JWT, and
**`else` → trust the raw `X-Dev-User` header**. `config.env()` is never called anywhere in
`identity.py`. Three docstrings promise "only when ESTIMATOR_ENV=local"; nothing implements
it. Any `ESTIMATOR_AUTH_MODE` value that is not exactly `oauth` or `iap` — `""`, `IAP`,
`OAUTH`, a trailing space, a future third mode — makes the service trust an unauthenticated
request header. The agent reproduced full owner impersonation under
`ESTIMATOR_ENV=production ESTIMATOR_AUTH_MODE=IAP`, and `/api/admin/users` returned the
account list.

**Not exploitable today.** `infra/modules/estimator/variables.tf:56` validates the variable
and Terraform is the only writer, so a stack applied only through this repo is safe. It is
one Cloud Run console edit, one `gcloud run deploy --set-env-vars`, or one non-Terraform
deploy away from silent total bypass — with no startup refusal and no log line. The Health
screen would show a green tick: `console.py:188` reports `usable` for `auth_mode in
("oauth","stub")`.

The guard belongs in the code the docstrings claim it is in.

The second agent sharpened this: `auth_mode()` does not `.strip()` or lowercase, while
*every other getter in `config.py` does* — there is a comment at `config.py:72-75` explaining
why they strip. So `ESTIMATOR_AUTH_MODE="oauth "`, one trailing space, is enough. It
reproduced that exact value admitting an `X-Dev-User` header against a process reporting
`env: production`.

### 3. A release never migrates the database
`infra/scripts/release.sh` · **Verified here**

I read the script end to end. It builds, pushes, `terraform apply`s, then diffs
`roles.sql`. Nothing executes `estimator-db-gate`. The only callers of that job are five
operator scripts, none of which `release.sh` invokes.

**v1.21.0 carries migration 0012.** Deploying it with this script puts new code live against
a schema without `acknowledged_at` — every acknowledge call 500s, and `_job_health`'s
SELECT of those columns fails, which takes the Overview with it. This is the same shape as
the roles.sql incident the script's own comment at line 121 describes, for a larger artifact.

Two smaller faults in the same file: the `--promote-from` path `exit 0`s at line 84, before
even the roles.sql check; and that check derives a commit from `${PREVIOUS##*:}`, which on a
digest-pinned promotion is a sha256 hex — so on Staging and Production, the two environments
that use digests, it always falls through to "could not resolve".

### 4. Acknowledging a slow job destroys that job's work
`backend/app/jobs/_register.py:57-59`, migration 0012 · **on main** · **Verified here (by reading)**

This is a regression from the §23 feature you approved on Monday, and it was reproduced.

Acknowledging closes a still-RUNNING run as `FAILED` + `acknowledged_at`. Migration 0012
then pins it with `CHECK (acknowledged_at IS NULL OR status = 'FAILED')`. But the job is
still alive, and `recorded()`'s success branch calls `finish(conn, run_id, "SUCCEEDED")`
**inside the job's own uncommitted transaction** — with no `acknowledged_at IS NULL` guard on
the UPDATE. The check violation is raised from the `else:` branch, outside `recorded`'s
`try`, so nothing catches it and the rollback takes the job's real work with it.

Reproduced: insight-nightly's whole night of statistics discarded, the register left saying
`error = 'abandoned: no finish was recorded'`, which is a lie.

An admin acknowledging a job that was merely slow is the *expected* use of the button we
built. This ships the moment v1.21.0 deploys.

### 5. Publishing a Scope Item edits a SUPERSEDED revision and bricks its export
`schema.sql:789` via `candidates.py:407`; same shape at `scope_item_admin.py:518` · on main · **Relayed, reproduced by the agent**

`govern.publish_candidate` does `UPDATE estimate.estimate_line SET si_id = v_si WHERE
line_id = c.origin_line_id` with no status filter, so a SUPERSEDED revision is edited —
which CLAUDE.md forbids outright. And `si_id` is in `SNAPSHOT_LINE_FIELDS`, so the write
retroactively changes the revision's calculation input hash. Export then refuses
`CALCULATION_STALE`; recalculate refuses `REVISION_IMMUTABLE`. The revision can never be
exported again.

Cross-user: a Steward publishing a candidate silently bricks an estimator's saved,
already-exported revision. The agent reproduced the full sequence.

### 6. In the cloud, "Run offering synchronisation" runs the full catalogue sync
`backend/app/modules/sync.py:93-100` · on main · **Verified here**

`_trigger` ignores its `kind` argument whenever `config.sync_job()` is set:

```python
job = config.sync_job()
if job:
    execution = execute_cloud_job(job)   # always catalogue-sync
```

`ESTIMATOR_SYNC_JOB` is the catalogue-sync job id in every cloud environment
(`main.tf:508-510`). So the button documented as "a report rather than a change" creates a
release, flips `is_current`, and carries/STALEs/RETIREs every bridge row. Locally and in CI
it runs the read-only report, so the tests exercise behaviour the cloud does not have. The
audit row records `{"kind": "offering"}` for a full release application.

---

## Tier 2 — real, with a workaround or a narrower blast radius

7. **`_carry_bridges` strands three reviewed tables** (`sync_catalogue.py:103-223`, on main,
   relayed/reproduced). `scope_item_offering_exception`, `group_review` and
   `candidate_l4_binding` are neither carried nor staled. A release silently revokes an
   APPROVED commercial offering exception with nothing queued for re-review, drops
   `groups_confirmed` to 0, and leaves publication writing linkage onto a dead release. The
   local database already shows this: its one `group_review` row sits at release 1.

8. **`saveAll` never reconciles after a mid-sequence failure** (`Workspace.tsx:177-230`,
   verified here). The catch does `setError(e); return null` with no `reloadAll()` and no
   pruning of what already succeeded, and neither create call sends the `line_id` /
   `estimate_id` idempotency key the backend already implements. One 422 partway through
   the add loop and the next Save re-posts everything before it — duplicate lines, doubled
   hours, silently. A failed DELETE jams Save permanently (the retry 404s).

9. **`commit_import` is a check-then-act** (`scope_item_import.py:268-351`, relayed/reproduced).
   Two concurrent commits both read `STAGED` and both run the loop: 10 candidates for a
   5-row import, no unique key behind it to catch it.

10. **`_next_line_no` allocates with an unguarded `max()+1`** (`estimates.py:137-141`,
    relayed/reproduced). Eight concurrent line adds → 2 stored, 6 lost with an opaque
    `500 DATABASE_ERROR`. Worst case is an SDW import, which calls it per row inside one
    long transaction, so a single concurrent add anywhere in that revision aborts a 200-row
    upload.

11. **`owner_hash` is a bare unsalted SHA-256 of a company email** (`schema.sql:946`, on main,
    verified here by reading). The domain is the staff list in `auth.app_user`. The agent
    reversed the whole table in one query. `dataset_snapshot.pseudonymised` is recorded as
    `true`. The export also carries `estimate_id` and `line_id`, so individual estimates are
    re-identifiable. Needs an HMAC with a per-deployment pepper.

12. **The dataset snapshot writes its file before its record** (`dataset_snapshot.py:48-62`,
    relayed/reproduced). Any failure after the write leaves a pseudonymised export of
    estimate data in a bucket with **no lifecycle rule**, no snapshot row, no checksum and
    no audit event — indistinguishable from a legitimate snapshot.

13. **Export download never checks who owns the estimate** (`exports.py:302`, verified here).
    The signed token is checked and the caller must be signed in, but nothing ties the caller
    to the estimate. Any `@zennify.com` account with the URL — from a chat paste, browser
    history, a proxy log — downloads another person's full workbook, client name and all,
    while `/api/estimates/{id}` correctly 403s them.

14. **The SDW import silently halves hours at fractional quantities** (`imports.py:304`,
    relayed/reproduced). `base_hours = hours / qty if qty > 1 else hours`. A row with
    Quantity 0.5 and Total Hours 10 resolves to 5. Quantities are explicitly allowed to be
    fractional.

15. **`verify_iam.sh` has checks that cannot fail** (verified here). Line 121 puts
    `JOBS_SA="$JOBS"` *after* the `-c` script, so it is an argument, not an env assignment;
    `os.environ["JOBS_SA"]` raises `KeyError`, stderr goes to `/dev/null`, and the script
    prints `ok "no project-level run.invoker"` unconditionally. Two sibling checks have the
    same shape (grepping role and member independently; a `.*` that cannot cross newlines).

16. **The three Cloud Run jobs set no timeout, retries or resources** (`main.tf:870-941`,
    verified here). Defaults apply: 600s, **3 automatic retries**, 512 MiB. The neighbouring
    `db_gate` sets `timeout = "1800s"` and `max_retries = 0` explicitly, so the defaults were
    not the intent. A timed-out job never reaches `finish` and stays RUNNING — for up to ten
    days for dataset-snapshot, given the STALE thresholds. Three silent retries leave four
    such rows. Measured: staging the Pillar files takes 27s and `sync_catalogue.main()` does
    it twice, at 223 MiB of 512.

17. **The console truncates any read ending in a string literal** (`console.py:704,714`,
    verified here). `body = mask.rstrip()` strips the *mask*, where the literal was blanked to
    spaces, then `sql[:len(body)]` cuts the real SQL there:

    ```
    "SELECT si_id FROM gsim.scope_item WHERE platform_name = 'Data Cloud'"
      -> 'SELECT si_id FROM gsim.scope_item WHERE platform_name ='
    ```

    Every `WHERE col = 'value'` without a trailing clause dies on "syntax error at end of
    input". It fails safe — a prefix of a SELECT cannot become a write — but silently wrong is
    harder to diagnose than refused.

18. **`data_quality` ignores its own `limit`** (`data_quality.py:43`, verified here). The
    all-views branch is `LIMIT {ROW_CAP}` with `ROW_CAP = 1000` across ten views, while the
    MCP tool advertises "Rows per view, default 20". One call can return 10,000 rows. The
    contract test cannot see this class: it checks that a tool does not declare a field the
    route *rejects*, not one the route accepts and discards.

19. **No in-flight guard on the actions that create things** (frontend, relayed).
    Double-clicking "Calculate full estimate" creates two estimates; "New revision" creates
    revision 2 *and* 3, immediately superseding 2; "Add to shared library" creates two
    candidates. `useAction` already exposes a `busy` flag and most callers ignore it.

20. **A failed load leaves "Loading…" forever** (frontend, verified here). `useLoad` returns
    `[data, reload, error]`; Workspace, Results and five other screens destructure only the
    first. A deleted estimate, a 403, or a network blip leaves a permanent "Loading…" with
    no message and no retry. `CatalogueBrowser` and `TracePanel` do it correctly.

21. **A blip on the version badge signs you out** (`App.tsx:159-171`, verified here).
    `/api/reference/release` is inside the auth try, so a transient 500 on the endpoint that
    feeds the "Catalogue vX" label sets `authError` and drops a signed-in user to the sign-in
    screen — telling them an administrator is needed.

22. **`promote_line` and `create_candidate` are not idempotent** (`candidates.py:60-198`,
    relayed/reproduced). Three clicks, three candidates for one line, and
    `duplicate_natural_key` is computed against `gsim.scope_item` only — never against the
    candidate queue — so they are not even flagged. Publishing one makes the rest permanently
    un-publishable.

23. **Insight-nightly has no mutual exclusion** (`insight_stats.py`, relayed/reproduced).
    The console's "Run now" and the scheduled firing overlap freely, and `_record_change`
    dedupes with SELECT-then-INSERT against a table with no unique index. Two runs → duplicate
    OPEN pattern changes, exactly what the function's comment promises never happens.

24. **`cloudbuild.yaml` has no `timeout:`** (verified here) while blocking on a 1800s gate
    job, so it dies at the 10-minute default. `_IAP_AUDIENCE` also defaults to `""`.

25. **Alert policies fire into nowhere** (verified here). `alert_notification_channels`
    defaults to `[]` and no environment passes it — the variable is not in any environment's
    module call, so a tfvars file cannot supply it either.

26. **The console's SET ROLE confinement is reversible** (`console.py:700-714`, verified
    here). `_check_statement` only inspects the leading keyword, so
    `select set_config('role','postgres',false)` passes and runs. Writes stay blocked by the
    READ ONLY transaction, so this is a read-confinement break, not a write one — but the
    `"ran_as"` field returned to the operator is a static config string, not what ran.

44. **Two upload endpoints block the event loop for the whole import** (`imports.py:144`,
    `scope_item_import.py:180`, **verified here**). Both are `async def` — they must be, to
    `await file.read()` — but their bodies then do blocking work directly on the loop:
    `_revision_for(db, …)`, openpyxl parsing, `storage.save(…)`, and in `create_import` a
    **per-row `db.execute`** inside a `for` loop. A 200-row worksheet is 200 sequential
    blocking round trips on the event loop, so one person's import freezes every other
    request on that instance — at `max_instance_request_concurrency = 80`, on 1 CPU — for
    its entire duration. Every other route in the app is a sync `def` and correctly runs in
    the threadpool.

45. **`healthz` freezes the whole process for 30 seconds** (`main.py:119-127`, verified here).
    Same defect, different trigger: it is `async def` and opens a pool connection on the loop.
    The pool sets no `timeout`, so psycopg_pool's default 30 s applies. With the database
    unreachable the agent measured `/api/healthz` at 30006 ms and — on the same instance —
    `/` and `/api/startup` at 29506 ms. Those last two were written deliberately to be
    database-independent (`main.py:130-145`), and the startup probe has `timeout_seconds = 3`,
    so a slow database now fails the probe that exists to survive one. Self-inflicted at pool
    exhaustion too: with the loop blocked, no connection can be returned, so the full 30 s is
    guaranteed.

46. **uvicorn never receives SIGTERM** (`Dockerfile:41`, **verified here**). `CMD ["sh","-c",
    "uvicorn … ${PORT}"]` with no `exec`. `entrypoint.sh` correctly `exec`s, so PID 1 becomes
    the shell — and dash forks rather than exec'ing. Reproduced against dash 0.5.12, the shell
    Debian slim ships:

    ```
    pid 1 = the shell (5227), uvicorn = 5229
    SIGTERM to pid 1 -> uvicorn STILL RUNNING: never saw SIGTERM, lifespan shutdown never ran
    ```

    So on every rollout, scale-to-zero and instance replacement, `pool.close()` never runs and
    in-flight requests are cut. Adding `exec` to the CMD fixes it.

47. **Pool exhaustion reaches the user as a 500 blaming the database** (`db.py:28-35`,
    verified here). No explicit `timeout` or `max_waiting`, so psycopg_pool defaults apply:
    30 s and an unbounded queue. `PoolTimeout` subclasses `psycopg.OperationalError`, so the
    handler at `main.py:193` swallows it into `500 DATABASE_ERROR "The change was rejected by
    the database."` — after a 30-second hang, on a read, with nothing telling an operator the
    pool ran dry. The agent showed production's ratio has margin (10/40/80 degraded ~2.6x but
    held) and that a tighter ratio deadlocks outright, because `getconn` and the endpoint draw
    on the same threadpool limiter.

---

## Tier 3 — smaller, real

27. Nothing guards navigation away from the workspace's in-memory working set — no
    `beforeunload`, no router blocker. Thirty staged lines vanish on a top-bar click.
28. `discard()` after a save wipes edits staged *while the save was in flight*, and the
    toast says "Saved N changes."
29. A failed rename inside `saveAll` is swallowed by `act()`, so the typed name is reverted
    while the screen shows both an error and "Saved 2 changes."
30. The custom-line form allows quantity 0, which the API rejects with a 422 — the easiest
    way to trigger finding 8.
31. An error raised while the Settings modal is open renders *underneath* the modal scrim,
    turning "Calculate full estimate" into a dead control for anyone who never named their
    estimate.
32. `commit_import` opens its register row on the *request* connection, so a failed import
    rolls the register row back too — `scope-item-import` can only ever show SUCCEEDED.
33. `run_capability_sync` inserts its sync-run row before staging, so a bad upload leaves
    nothing at all on the screen built to explain sync failures.
34. A SUCCEEDED-but-overdue job whose schedule was removed pins the Overview forever and
    cannot be acknowledged (`409 NOTHING_TO_ANSWER`) — the same shape as the bug 0012 fixed,
    for the other half of the attention list.
35. `create_revision`'s `FOR UPDATE` does not re-pick the newest row after the lock, so a
    concurrent second caller gets `409 REVISION_NUMBER_TAKEN` for a request that should have
    succeeded.
36. `_query_connection` can orphan a connection: `psycopg.connect(...)` then `SET ROLE` and
    `commit()` with no try around them.
37. `GSIM_ITEM_ADDED` is in the CHECK constraint, has a UI label and an explanation, and is
    never written by any code.
38. Insight aggregates count *revisions*, not estimates: one person saving one estimate three
    times manufactures a collective hours-drift signal for the Steward's queue.
39. Paged mapping-review lists order by a non-unique key; latent today (no ties in the current
    data), live as soon as a second release leaves STALE rows sharing a key.
40. `_decide_stale` issues its UPDATE with no `release_id`, so it decides the STALE row of
    every release sharing that natural key while returning one.
41. Six in-VPC operator scripts use `set -uo pipefail` without `-e`, always exit 0, and read
    their "proof" from an unscoped 10-minute log window.
42. Controlled `type="number"` inputs coerce with `Number(e.target.value)` on every keystroke,
    which probably eats the decimal point — the code comments promise `2.5` quantities.
    *Suspected; needs a browser to settle.*
43. `window.open` after an awaited POST is outside the user-gesture window, so Safari and
    Firefox block the export download. *Suspected; needs a browser to settle.*
48. `cloud-sql-proxy` is started with `&` and never supervised; `set -e` does not cover
    background jobs. If it dies after startup, every database call fails for the life of the
    container — and the startup probe deliberately does not touch the database, so Cloud Run
    keeps routing to an instance returning 500s. There is no liveness probe.
49. `InsufficientPrivilege` is translated to a 403 (`errors.py:99-100`), and because the status
    is under 500 the logging branch at `main.py:195-197` is skipped. A missing grant makes whole
    features return a bare "Not permitted." indistinguishable from an ordinary role check, with
    nothing in the logs. This is the exact failure mode the roles.sql incident had.
50. `conninfo()` falls back to `host=localhost user=postgres password=pg` when `DATABASE_URL`
    is unset (`config.py:107-117`) — a hard-coded password in source, and a container with an
    empty `DATABASE_URL` silently retries localhost forever while `/api/startup` reports `ok`.
    Same class: an invalid `ESTIMATOR_DB_ROLE` raises per-connection rather than at boot, and
    `ESTIMATOR_DOWNLOAD_SECRET` unset falls back to a per-process random value, so with four
    instances a link signed by one is rejected by another.

---

## Not defects — your call

- **An ADMIN can read another user's estimate.** Documented in PLAN.md §19.7, and correctly
  refused on PATCH and DELETE. Deliberate.
- **Request concurrency is 80 against a 10-connection pool.** Correct under a pool that
  queues; worth revisiting only if you see waits.
- **The promotion path points the target project at the source project's registry** with no
  IAM binding between them. This is a gap in a path that has not been run yet.
- **`dataset-snapshot` refuses outside Production.** Intended.

---

## What held up under attack

Worth saying, because it is most of the code. The authorisation layer was attacked directly
and did not move: 141 routes enumerated with their full dependency graphs, every `/api/*`
route carrying `current_user`, all 45 admin routes carrying `require_roles('ADMIN')`, no
weaker sibling anywhere, no state-changing GET. Horizontal access on estimates is enforced
in two shared helpers and was verified live as a second user — every one of eleven routes
403s. Owner protections are restored on every request rather than defended endpoint by
endpoint. The credential-type discipline closes session/bearer confusion in both directions.

The query console's write guard held against data-modifying CTEs, `SELECT INTO`,
`FOR UPDATE`, `nextval`, `DO $$`, `CALL` and semicolon-in-literal splitting. The channel
token could not be spoofed. `govern.publish_candidate` is genuinely concurrency-safe.
Snapshots, frozen attribution, override-needs-a-reason and reviewed-only linkage all hold on
every path. The 208-case MCP contract test passes.

The defects cluster in two places. The first is the seam *between* statements: almost every
Tier 1 and Tier 2 finding is a check-then-act, a missing idempotency key, or work ordered
wrongly against a commit. The second only appeared once the last agent looked at the runtime
rather than the code — four defects (44-47) that no test can see because they are about how
the process is packaged and scheduled, not about what it computes.
