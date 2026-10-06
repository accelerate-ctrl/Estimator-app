"""The Admin Console's endpoints (PLAN.md §19.3): overview, health,
environment, jobs, read-only estimates, files, database access, the
connector, the sync sources, the bulk actions and the offerings picker.

The console's user here is the WORKSPACE OWNER as well as an Administrator:
everyone's estimates, the files and the query runner are the owner's alone
(PLAN.md §28), and this module tests what those screens do, not who may open
them. Who may open them is test_estimate_visibility.py's."""
import pytest

from conftest import TESTER, grant, make_estimate

BOSS = {"X-Dev-User": "console@zennify.com"}


@pytest.fixture(autouse=True)
def _console_user_is_the_owner(monkeypatch):
    monkeypatch.setenv("ESTIMATOR_OWNER_EMAIL", "console@zennify.com")


def _admin(conn):
    grant(conn, "console@zennify.com", "ADMIN")
    return BOSS


def test_the_console_is_closed_to_an_estimator(client, writer):
    for path in ("/api/admin/overview", "/api/admin/health", "/api/admin/environment", "/api/admin/jobs",
                 "/api/admin/estimates", "/api/admin/files/exports", "/api/admin/database/users",
                 "/api/admin/database/console", "/api/admin/connector", "/api/sync/sources"):
        assert client.get(path, headers=TESTER).status_code == 403, path


def test_overview_counts_jobs_and_attention(client, conn):
    headers = _admin(conn)
    ov = client.get("/api/admin/overview", headers=headers).json()
    assert ov["counts"]["items_published"] >= 387 and ov["counts"]["groups_total"] == 72
    assert {j["job_name"] for j in ov["jobs"]} == {"catalogue-sync", "insight-nightly", "dataset-snapshot", "scope-item-import", "custom-scope-scout"}
    assert ov["version"] and ov["environment"] == "local" and ov["release"]["label"].startswith("v7")
    assert any(a["kind"] == "review" for a in ov["attention"])       # seeded bridges await a decision


def test_health_runs_every_check_and_names_the_migrations(client, conn):
    headers = _admin(conn)
    h = client.get("/api/admin/health", headers=headers).json()
    by = {c["check"]: c for c in h["checks"]}
    assert set(by) == {"database", "migrations", "storage", "sources", "release", "version", "connector"}
    assert by["database"]["ok"] and by["database"]["detail"]["role"] == "estimator_app"
    assert by["migrations"]["ok"] and by["migrations"]["detail"]["applied"] >= 11
    assert by["storage"]["ok"] and by["sources"]["ok"] and by["release"]["ok"] and by["version"]["ok"]
    assert h["ok"] is True


def test_environment_never_returns_a_secret_value(client, conn):
    headers = _admin(conn)
    env = client.get("/api/admin/environment", headers=headers).json()
    assert env["environment"] == "local" and env["db_role"] == "estimator_app"
    assert set(env["secrets_set"]) == {"session_secret", "oauth_client", "download_secret"}
    assert all(isinstance(v, bool) for v in env["secrets_set"].values())
    flat = str(env)
    assert "password" not in flat.lower()


def test_a_job_runs_now_in_process_and_lands_in_the_register(client, conn):
    headers = _admin(conn)
    r = client.post("/api/admin/jobs/insight-nightly/run", headers=headers, json={})
    assert r.status_code == 202, r.text
    out = r.json()
    assert out["mode"] == "in-process" and "master_changes" in out["summary"]
    runs = client.get("/api/admin/jobs", headers=headers, params={"job_name": "insight-nightly"}).json()
    assert runs["total"] >= 1 and runs["runs"][0]["status"] == "SUCCEEDED" and runs["runs"][0]["channel"] == "browser"
    one = client.get(f"/api/admin/jobs/{runs['runs'][0]['run_id']}", headers=headers).json()
    assert one["job_name"] == "insight-nightly"
    # the snapshot refuses outside production unless allowed, and the sync is not run from here
    # the dataset snapshot is not run from the app (PLAN.md §29), and the sync is not run from here
    r = client.post("/api/admin/jobs/dataset-snapshot/run", headers=headers, json={})
    assert r.status_code == 404 and r.json()["detail"]["code"] == "NOT_RUNNABLE_HERE"
    assert client.post("/api/admin/jobs/catalogue-sync/run", headers=headers, json={}).status_code == 404


def test_all_estimates_are_listed_read_only_with_their_owners(client, conn, writer):
    est, rev = make_estimate(client, name="Console sees me")
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-037"})
    headers = _admin(conn)
    page = client.get("/api/admin/estimates", headers=headers, params={"q": "console sees"}).json()
    assert page["read_only"] is True and page["total"] >= 1
    row = next(e for e in page["estimates"] if e["estimate_id"] == est)
    assert row["owner_user_id"] == "tester@zennify.com" and row["line_count"] == 1
    assert any(o["owner"] == "tester@zennify.com" for o in page["owners"])
    # and there is no write on this surface
    assert client.post(f"/api/admin/estimates/{est}/archive", headers=headers).status_code in (404, 405)


def test_files_list_exports_and_reissue_a_link(client, conn, writer, approved):
    est, rev = make_estimate(client)
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-037"})
    client.post(f"/api/revisions/{rev}/calculate", headers=TESTER)
    export = client.post(f"/api/revisions/{rev}/export", headers=TESTER).json()
    headers = _admin(conn)
    listed = client.get("/api/admin/files/exports", headers=headers).json()
    assert any(x["export_id"] == export["export_id"] for x in listed["exports"])
    link = client.post(f"/api/admin/files/exports/{export['export_id']}/link", headers=headers).json()
    assert client.get(link["download_url"], headers=headers).status_code == 200
    assert client.get("/api/admin/files/imports", headers=headers).json()["total"] >= 0


def test_database_users_requests_and_console(client, conn):
    headers = _admin(conn)
    users = client.get("/api/admin/database/users", headers=headers).json()
    assert {r["role_name"] for r in users["roles"]} >= {"estimator_app", "estimator_sync", "estimator_readonly", "estimator_superuser"}
    assert users["levels"] == {"READ": "estimator_readonly", "READ_WRITE": "estimator_superuser"}

    r = client.post("/api/admin/database/access-requests", headers=headers,
                    json={"email": "Analyst@zennify.com", "access_level": "READ_WRITE", "reason": "quarterly reconciliation"})
    assert r.status_code == 201, r.text
    req = r.json()
    assert req["email"] == "analyst@zennify.com" and req["status"] == "OPEN"
    assert req["fulfilment"]["database_role"] == "estimator_superuser"
    assert any("GRANT estimator_superuser" in c for c in req["fulfilment"]["gcloud"])
    assert client.post("/api/admin/database/access-requests", headers=headers,
                       json={"email": "x@example.com", "access_level": "READ", "reason": "no"}).status_code == 422

    # marking applied is refused until the database agrees
    r = client.post(f"/api/admin/database/access-requests/{req['request_id']}/status", headers=headers, json={"status": "APPLIED"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "NOT_YET_APPLIED"
    r = client.post(f"/api/admin/database/access-requests/{req['request_id']}/status", headers=headers,
                    json={"status": "DECLINED", "note": "not needed"})
    assert r.status_code == 200 and r.json()["status"] == "DECLINED"
    listed = client.get("/api/admin/database/access-requests", headers=headers, params={"status": "DECLINED"}).json()
    assert any(x["request_id"] == req["request_id"] for x in listed["requests"])

    # the console screen is the query box and two links that open (PLAN.md §29):
    # no connection commands, no Studio or Cloud Shell link, no grants table
    console = client.get("/api/admin/database/console", headers=headers).json()
    assert set(console) == {"environment", "instance", "links"}
    assert console["links"] == []                                  # a local database has no Cloud page


# ---------------- the read-only query console ----------------

def _q(client, headers, statement, **kw):
    return client.post("/api/admin/database/query", headers=headers, json={"statement": statement, **kw})


def test_the_owner_can_ask_the_database_a_question(client, conn):
    headers = _admin(conn)
    r = _q(client, headers, "SELECT count(*) AS n FROM gsim.scope_item")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["columns"] == ["n"] and body["rows"] == [[387]]
    assert body["row_count"] == 1 and body["truncated"] is False and body["elapsed_ms"] >= 0


def test_the_query_console_is_closed_to_an_estimator(client, writer):
    assert _q(client, TESTER, "SELECT 1").status_code == 403


def test_a_write_never_reaches_the_database(client, conn):
    headers = _admin(conn)
    for statement in ("DELETE FROM gsim.scope_item",
                      "UPDATE gsim.scope_item SET si_id = si_id",
                      "INSERT INTO auth.app_user (user_id, email) VALUES ('x', 'x@zennify.com')",
                      "DROP TABLE gsim.scope_item",
                      "-- looks harmless\nDELETE FROM gsim.scope_item"):
        r = _q(client, headers, statement)
        assert r.status_code == 400, statement
        assert r.json()["detail"]["code"] == "QUERY_REFUSED", statement
    # the parser refused each one; the master is untouched
    assert _q(client, headers, "SELECT count(*) FROM gsim.scope_item").json()["rows"] == [[387]]


def test_a_writing_cte_opens_with_select_and_is_still_refused(client, conn):
    # this one gets past the first guard on purpose: it begins WITH. The
    # read-only transaction is what stops it, which is why both exist.
    headers = _admin(conn)
    r = _q(client, headers,
           "WITH gone AS (DELETE FROM auth.app_user WHERE user_id = 'nobody' RETURNING 1) SELECT count(*) FROM gone")
    assert r.status_code == 400
    detail = r.json()["detail"]
    assert detail["code"] == "QUERY_FAILED" and "read-only transaction" in detail["rule"]


def test_one_statement_at_a_time(client, conn):
    headers = _admin(conn)
    r = _q(client, headers, "SELECT 1; DROP TABLE gsim.scope_item")
    assert r.status_code == 400 and r.json()["detail"]["code"] == "QUERY_REFUSED"
    # a single statement with a harmless trailing semicolon is still fine
    assert _q(client, headers, "SELECT 1 AS one;").json()["rows"] == [[1]]


def test_too_many_rows_are_cut_and_say_so(client, conn):
    headers = _admin(conn)
    body = _q(client, headers, "SELECT si_id FROM gsim.scope_item ORDER BY si_id", limit=5).json()
    assert body["row_count"] == 5 and body["truncated"] is True


def test_a_broken_query_answers_with_the_database_s_own_words(client, conn):
    headers = _admin(conn)
    r = _q(client, headers, "SELECT * FROM gsim.no_such_table")
    assert r.status_code == 400
    detail = r.json()["detail"]
    assert detail["code"] == "QUERY_FAILED" and "no_such_table" in detail["rule"]


def test_every_question_is_recorded_against_the_person_who_asked(client, conn):
    headers = _admin(conn)
    _q(client, headers, "SELECT 42 AS answer")
    row = conn.execute(
        """SELECT actor, detail FROM audit.audit_event
            WHERE action = 'DATABASE_QUERY' ORDER BY event_id DESC LIMIT 1"""
    ).fetchone()
    assert row["actor"] == "console@zennify.com"
    assert row["detail"]["statement"] == "SELECT 42 AS answer" and row["detail"]["rows"] == 1
    assert row["detail"]["outcome"] == "ok"


def test_a_refused_statement_is_recorded_too(client, conn):
    """The one class of event the ledger most needs: an Administrator trying to
    write. It used to leave no trace at all — `record_audit` sat after the
    refusal, and an HTTPException rolled the request's transaction back with it."""
    headers = _admin(conn)
    r = _q(client, headers, "DELETE FROM gsim.scope_item")
    assert r.status_code == 400 and r.json()["detail"]["code"] == "QUERY_REFUSED"
    row = conn.execute(
        """SELECT actor, detail FROM audit.audit_event
            WHERE action = 'DATABASE_QUERY' ORDER BY event_id DESC LIMIT 1""").fetchone()
    assert row["actor"] == "console@zennify.com"
    assert row["detail"]["statement"] == "DELETE FROM gsim.scope_item"
    assert row["detail"]["outcome"] == "QUERY_REFUSED"


def test_a_statement_the_database_refuses_is_recorded_too(client, conn):
    headers = _admin(conn)
    r = _q(client, headers,
           "WITH gone AS (DELETE FROM auth.app_user WHERE user_id = 'nobody' RETURNING 1) SELECT count(*) FROM gone")
    assert r.status_code == 400 and r.json()["detail"]["code"] == "QUERY_FAILED"
    row = conn.execute(
        """SELECT detail FROM audit.audit_event
            WHERE action = 'DATABASE_QUERY' ORDER BY event_id DESC LIMIT 1""").fetchone()
    assert row["detail"]["outcome"] == "QUERY_FAILED"
    assert "DELETE FROM auth.app_user" in row["detail"]["statement"]


def test_a_comment_marker_inside_a_string_cannot_hide_a_second_statement(client, conn):
    """The comment stripper was not literal-aware: a `--` inside a quoted string
    swallowed the rest of the line, taking the real semicolon with it, and both
    statements reached the engine. Only the read-only transaction stood between
    that and a write, and the file's own comment says one layer is not enough."""
    headers = _admin(conn)
    for statement in ("SELECT '-- ' AS a FROM gsim.scope_item LIMIT 1; DELETE FROM auth.app_user",
                      "SELECT $x$ -- $x$ AS a; DROP TABLE gsim.scope_item",
                      'SELECT "-- weird" FROM (SELECT 1 AS "-- weird") t; DELETE FROM auth.app_user'):
        r = _q(client, headers, statement)
        assert r.status_code == 400, statement
        assert r.json()["detail"]["code"] == "QUERY_REFUSED", statement


def test_a_semicolon_inside_a_literal_is_not_a_second_statement(client, conn):
    """The same tokenizer, in the other direction: these were refused for
    containing a semicolon that is part of the text, not part of the SQL."""
    headers = _admin(conn)
    assert _q(client, headers, "SELECT 'a;b' AS t").json()["rows"] == [["a;b"]]
    assert _q(client, headers, "SELECT $x$ hello ; world $x$ AS t").json()["rows"] == [[" hello ; world "]]
    assert _q(client, headers, "SELECT 1 AS n /* a ; b */").json()["rows"] == [[1]]


def test_an_unclosed_literal_is_refused_here_rather_than_puzzled_over_there(client, conn):
    headers = _admin(conn)
    r = _q(client, headers, "SELECT 'unterminated")
    assert r.status_code == 400 and r.json()["detail"]["code"] == "QUERY_REFUSED"
    assert "never closed" in r.json()["detail"]["rule"]


def test_a_wide_result_is_bounded_by_size_as_well_as_by_rows(client, conn):
    """1000 rows is a row cap, not a size cap: 1000 × 20 kB is 20 MB in a
    512 MiB container, materialised three times on the way out."""
    headers = _admin(conn)
    body = _q(client, headers, "SELECT repeat('x', 20000) AS big FROM generate_series(1, 1000)",
              limit=1000).json()
    assert body["truncated"] is True
    assert sum(len(r[0]) for r in body["rows"]) <= 5_000_000
    # and one enormous cell is cut with a marker rather than returned whole
    one = _q(client, headers, "SELECT repeat('y', 200000) AS big").json()
    assert one["rows"][0][0].endswith("more characters]")


def test_a_result_with_no_columns_still_reports_its_row(client, conn):
    """`cur.description` is [] — falsy, not None — for a statement that returns
    rows and no columns, and the row count was short-circuited to zero."""
    headers = _admin(conn)
    body = _q(client, headers, "SELECT").json()
    assert body["columns"] == [] and body["row_count"] == 1


def test_the_console_answers_503_rather_than_starving_the_application(client, conn, monkeypatch):
    """The query used to take a second pooled connection while the request held
    the first, so ten at once waited on an eleventh that could not come. It now
    runs outside the pool, on a bounded number of connections of its own, and
    says so when they are all busy."""
    from app.modules import console
    headers = _admin(conn)
    held = [console._query_slots.acquire(timeout=1) for _ in range(console.QUERY_MAX_CONCURRENT)]
    monkeypatch.setattr(console, "QUERY_WAIT_SECONDS", 0.05)
    try:
        r = _q(client, headers, "SELECT 1")
        assert r.status_code == 503
        assert r.json()["detail"]["code"] == "QUERY_BUSY"
    finally:
        for ok in held:
            if ok:
                console._query_slots.release()
    # and the pool is untouched: the ordinary application still answers
    assert client.get("/api/admin/overview", headers=headers).status_code == 200
    # the refusal is in the ledger like any other run
    row = conn.execute(
        """SELECT detail FROM audit.audit_event
            WHERE action = 'DATABASE_QUERY' ORDER BY event_id DESC LIMIT 1""").fetchone()
    assert row["detail"]["outcome"] == "QUERY_BUSY"


def test_the_health_probe_leaves_no_file_behind_when_the_read_fails(client, conn, monkeypatch):
    """Without the finally, one probe file accumulated per failed health check —
    in the directory the check is about."""
    from pathlib import Path
    from app import storage
    from app.modules import console
    headers = _admin(conn)
    seen = {}
    real = storage.save

    def remember(data, folder, name):
        uri = real(data, folder, name)
        seen["path"] = Path(uri.removeprefix("file://"))
        return uri

    monkeypatch.setattr(console.storage, "save", remember)
    monkeypatch.setattr(console.storage, "load", lambda uri: (_ for _ in ()).throw(OSError("disk gone")))
    health = client.get("/api/admin/health", headers=headers).json()
    assert any(c["check"] == "storage" and c["ok"] is False for c in health["checks"])
    assert not seen["path"].exists()


def test_the_connector_page_lists_the_tools_and_counts_its_use(client, conn):
    headers = _admin(conn)
    c = client.get("/api/admin/connector", headers=headers).json()
    names = {t["name"] for t in c["tools"]}
    assert {"search_scope_items", "propose_scope_item", "import_scope_items", "publish_candidate"} <= names
    assert c["counts"]["read"] + c["counts"]["write"] + c["counts"]["destructive"] == len(c["tools"])
    assert "calls_30d" in c["usage"]


def test_sync_sources_lists_the_pillar_files_and_whether_they_match(client, conn):
    headers = _admin(conn)
    src = client.get("/api/sync/sources", headers=headers).json()
    assert src["mode"] == "directory" and src["complete"] is True
    pillars = [f for f in src["files"] if f["name"].startswith("Pillar_")]
    assert len(pillars) == 4 and all(f["recorded"] and f["matches_release"] for f in pillars)


def test_bulk_review_and_bulk_publish_are_all_or_nothing(client, conn):
    headers = _admin(conn)
    ids = []
    for n in range(3):
        r = client.post("/api/candidates", headers=headers, json={
            "platform_name": "Data Cloud", "group_name": "Identity Resolution", "template_name": f"Bulk candidate {n}",
            "description": "d", "role_name": "Consultant", "level_1_hours": 1, "level_2_hours": 2, "level_3_hours": 3})
        ids.append(r.json()["candidate_id"])
    r = client.post("/api/candidates/bulk-review", headers=headers, json={"candidate_ids": ids[:2], "decision": "APPROVE"})
    assert r.status_code == 200 and r.json()["decided"] == 2
    # the third is still SUBMITTED, so a bulk publish over all three is refused and publishes nothing
    r = client.post("/api/candidates/bulk-publish", headers=headers, json={"candidate_ids": ids})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "CANDIDATE_NOT_APPROVED"
    assert conn.execute("SELECT count(*) AS n FROM govern.scope_item_candidate WHERE candidate_id = ANY(%s) AND status = 'PUBLISHED'",
                        (ids,)).fetchone()["n"] == 0
    r = client.post("/api/candidates/bulk-publish", headers=headers, json={"candidate_ids": ids[:2]})
    assert r.status_code == 200, r.text
    assert r.json()["published"] == 2 and all(x["si_id"].startswith("SI-DC-") for x in r.json()["results"])


def test_bulk_linkage_decisions_go_through_the_triggers(client, conn):
    headers = _admin(conn)
    rows = client.get("/api/mapping/platform-links", headers=headers, params={"status": "PROPOSED", "limit": 3}).json()["links"]
    keys = [{"platform_name": r["platform_name"], "l3_id": r["l3_id"]} for r in rows]
    r = client.post("/api/mapping/platform-links/bulk-decision", headers=headers, json={"keys": keys, "decision": "APPROVE"})
    assert r.status_code == 200 and r.json()["decided"] == len(keys)
    # a group row whose Platform bridge is not approved refuses, and the whole request rolls back
    grp = client.get("/api/mapping/group-links", headers=headers, params={"status": "PROPOSED", "limit": 50}).json()["links"]
    locked = [g for g in grp if not g["approvable"]][:1]
    ok = [g for g in grp if g["approvable"]][:1]
    if locked and ok:
        keys = [{"platform_name": g["platform_name"], "group_name": g["group_name"], "l4_key": g["l4_key"]} for g in ok + locked]
        r = client.post("/api/mapping/group-links/bulk-decision", headers=headers, json={"keys": keys, "decision": "APPROVE"})
        assert r.status_code == 409
        still = conn.execute(
            "SELECT mapping_status::text AS s FROM mapping.group_l4_link WHERE platform_name = %s AND group_name = %s AND l4_key = %s",
            (ok[0]["platform_name"], ok[0]["group_name"], ok[0]["l4_key"])).fetchone()["s"]
        assert still == "PROPOSED"


def test_the_offerings_picker_lists_the_release(client, conn):
    headers = _admin(conn)
    o = client.get("/api/offering-review/offerings", headers=headers).json()
    # the eight GTM offerings (schema offering), each with its capabilities for the SME form's picker;
    # Data Modernization's one capability sits beside its twenty-one data products
    assert len(o["offerings"]) == 8 and all("offering_name" in x and x["capabilities"] for x in o["offerings"])
    assert sum(len(x["capabilities"]) for x in o["offerings"]) == 50
    dmod = next(x for x in o["offerings"] if x["offering_id"] == "OFF-DMOD")
    assert len(dmod["capabilities"]) == 1 and len(dmod["data_products"]) == 21
    assert all(x["data_products"] is None for x in o["offerings"] if x["offering_id"] != "OFF-DMOD")
    assert len(o["gap_clusters"]) == 6 and all(g["is_active"] for g in o["gap_clusters"])   # six clusters, none retired on a fresh load
    assert len(o["service_types"]) == 8 and sum(len(t["offering_ids"]) for t in o["tech_stack"]) == 31   # the registry's 31 pairs


def test_the_dataset_snapshot_is_not_run_from_the_app_and_leaves_no_run_behind(client, conn, monkeypatch):
    """Product owner, 2026-10-05 (PLAN.md §29): the dataset snapshot is not the
    console's to run. Only Production forms the dataset, so everywhere else the
    button could only refuse — and Production's monthly schedule takes it.

    It is refused before a run is opened, so nothing reaches the register
    (append-only to the application, so this counts rows rather than clearing
    them) — with or without a Cloud Run job configured, and whatever the body
    says."""
    from app import config
    headers = _admin(conn)
    before = conn.execute(
        "SELECT count(*) AS n FROM govern.job_run WHERE job_name = 'dataset-snapshot'").fetchone()["n"]
    for body in ({}, {"allow_nonprod": True}):
        r = client.post("/api/admin/jobs/dataset-snapshot/run", headers=headers, json=body)
        assert r.status_code == 404 and r.json()["detail"]["code"] == "NOT_RUNNABLE_HERE", r.text
    monkeypatch.setattr(config, "snapshot_job", lambda: "projects/p/locations/us-central1/jobs/estimator-dataset-snapshot")
    assert client.post("/api/admin/jobs/dataset-snapshot/run", headers=headers, json={}).status_code == 404
    assert conn.execute(
        "SELECT count(*) AS n FROM govern.job_run WHERE job_name = 'dataset-snapshot'").fetchone()["n"] == before


def test_the_dataset_snapshot_card_appears_only_where_it_is_scheduled(client, conn, monkeypatch):
    """Development gives the job no schedule, so there it would be a card for a
    job that can never run; Production schedules it monthly and its card stays,
    read-only, so a failed run there is still seen."""
    headers = _admin(conn)
    monkeypatch.setenv("ESTIMATOR_JOB_SCHEDULES",
                       '{"catalogue-sync": "0 6 * * 1", "insight-nightly": "0 3 * * *", "dataset-snapshot": ""}')
    dev = {j["job_name"] for j in client.get("/api/admin/jobs", headers=headers).json()["health"]}
    assert dev == {"catalogue-sync", "insight-nightly", "scope-item-import", "custom-scope-scout"}
    assert "dataset-snapshot" not in {j["job_name"] for j in client.get("/api/admin/overview", headers=headers).json()["jobs"]}
    monkeypatch.setenv("ESTIMATOR_JOB_SCHEDULES",
                       '{"catalogue-sync": "0 6 * * 1", "insight-nightly": "0 3 * * *", "dataset-snapshot": "0 4 1 * *"}')
    prod = {j["job_name"] for j in client.get("/api/admin/jobs", headers=headers).json()["health"]}
    assert "dataset-snapshot" in prod


def _failed_run(conn, job_name="scope-item-import", error="boom"):
    """The job's LATEST run, and it failed.

    started_at is now() rather than an hour ago, and that matters: _job_health
    reads DISTINCT ON (job_name) ORDER BY started_at DESC, run_id DESC, so a
    back-dated row is only the latest until something else writes one. Since
    v1.21.2 a failed commit_import records its failure on a connection of its
    own (register.recorded_alongside), so the import tests commit real rows for
    this very job — and an hour-old fixture row stopped being the one the
    console reports. now() plus the run_id tie-break makes it deterministic
    whatever else has run."""
    return conn.execute(
        """INSERT INTO govern.job_run (job_name, started_at, finished_at, status, actor, channel, error)
           VALUES (%s, now(), now(), 'FAILED', 'qa', 'browser', %s)
           RETURNING run_id""", (job_name, error)).fetchone()["run_id"]


def _attention(client, headers):
    return [a["what"] for a in client.get("/api/admin/overview", headers=headers).json()["attention"]]


def test_a_failure_is_answered_by_a_person_and_stays_on_the_record(client, conn):
    """PLAN.md §23. scope-item-import has no schedule, so no later run can ever
    supersede a failure — it asked for attention for good. A person answers it:
    it leaves the Overview, keeps its status and its error here, and the act is
    in the audit ledger."""
    headers = _admin(conn)
    run_id = _failed_run(conn)
    conn.commit()
    assert any("scope-item-import" in w for w in _attention(client, headers))

    answered = client.post(f"/api/admin/jobs/runs/{run_id}/acknowledge", headers=headers,
                           json={"note": "the instance stopped mid-import; re-run and published"})
    assert answered.status_code == 200, answered.text
    body = answered.json()
    assert body["acknowledged_by"] == "console@zennify.com"
    assert body["acknowledged_note"] == "the instance stopped mid-import; re-run and published"

    # gone from the Overview, unchanged in the register
    assert not any("scope-item-import" in w for w in _attention(client, headers))
    row = client.get(f"/api/admin/jobs/{run_id}", headers=headers).json()
    assert row["status"] == "FAILED" and row["error"] == "boom"
    assert row["acknowledged_at"] and row["acknowledged_by"] == "console@zennify.com"

    # and the ledger says who answered it and why
    audit = client.get("/api/audit?action=ACKNOWLEDGE_JOB_FAILURE", headers=headers).json()
    assert any(str(run_id) == str(e["entity_id"]) for e in audit["events"]), audit


def test_answering_one_run_does_not_mute_the_job(client, conn):
    """Acknowledgement answers a run, not a job. The next failure asks again."""
    headers = _admin(conn)
    first = _failed_run(conn)
    conn.commit()
    client.post(f"/api/admin/jobs/runs/{first}/acknowledge", headers=headers, json={"note": "known, handled"})
    assert not any("scope-item-import" in w for w in _attention(client, headers))

    _failed_run(conn, error="a second, different failure")
    conn.commit()
    assert any("scope-item-import" in w for w in _attention(client, headers))


def test_a_failure_cannot_be_silenced_without_a_reason(client, conn):
    """An hours override without a reason is rejected; so is this."""
    headers = _admin(conn)
    run_id = _failed_run(conn)
    conn.commit()
    for note in ("", "   ", "\n\t "):
        r = client.post(f"/api/admin/jobs/runs/{run_id}/acknowledge", headers=headers, json={"note": note})
        assert r.status_code == 422, (note, r.text)
    assert conn.execute(
        "SELECT acknowledged_at FROM govern.job_run WHERE run_id = %s", (run_id,)
    ).fetchone()["acknowledged_at"] is None


def test_answering_an_abandoned_run_is_what_closes_it(client, conn):
    """A RUNNING row that never finished is closed by the acknowledgement, not
    by a background reaper inventing a finished_at nobody observed."""
    headers = _admin(conn)
    # catalogue-sync, because _job_health reads DISTINCT ON (job_name) the
    # LATEST run and the other tests in this file leave newer scope-item-import
    # rows behind. Its stale threshold is 192 h, so a quarter of that is 48 h.
    run_id = conn.execute(
        """INSERT INTO govern.job_run (job_name, started_at, status, actor, channel)
           VALUES ('catalogue-sync', now() - interval '100 hours', 'RUNNING', 'qa', 'job')
           RETURNING run_id""").fetchone()["run_id"]
    conn.commit()
    assert any("catalogue-sync stale running" in w for w in _attention(client, headers))

    r = client.post(f"/api/admin/jobs/runs/{run_id}/acknowledge", headers=headers,
                    json={"note": "the instance stopped overnight"})
    assert r.status_code == 200, r.text
    row = conn.execute("SELECT * FROM govern.job_run WHERE run_id = %s", (run_id,)).fetchone()
    assert row["status"] == "FAILED" and row["finished_at"] is not None
    assert "abandoned" in row["error"]
    assert not any("catalogue-sync" in w for w in _attention(client, headers))


def test_only_a_failure_can_be_answered_and_only_once(client, conn):
    headers = _admin(conn)
    succeeded = conn.execute(
        """INSERT INTO govern.job_run (job_name, started_at, finished_at, status, actor, channel)
           VALUES ('insight-nightly', now(), now(), 'SUCCEEDED', 'qa', 'job') RETURNING run_id""").fetchone()["run_id"]
    conn.commit()
    r = client.post(f"/api/admin/jobs/runs/{succeeded}/acknowledge", headers=headers, json={"note": "why not"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "NOTHING_TO_ANSWER"

    run_id = _failed_run(conn)
    conn.commit()
    assert client.post(f"/api/admin/jobs/runs/{run_id}/acknowledge", headers=headers,
                       json={"note": "handled"}).status_code == 200
    again = client.post(f"/api/admin/jobs/runs/{run_id}/acknowledge", headers=headers, json={"note": "again"})
    assert again.status_code == 409 and again.json()["detail"]["code"] == "ALREADY_ACKNOWLEDGED"

    missing = client.post("/api/admin/jobs/runs/99999999/acknowledge", headers=headers, json={"note": "x"})
    assert missing.status_code == 404


def test_answering_a_failure_is_an_administrator_s_act(client, conn, writer):
    run_id = _failed_run(conn)
    conn.commit()
    assert client.post(f"/api/admin/jobs/runs/{run_id}/acknowledge", headers=TESTER,
                       json={"note": "not mine to answer"}).status_code == 403


# ---------------------------------------------------------------- commit order

def test_get_db_publishes_its_connection_for_the_middleware_to_commit():
    """The mechanism behind PLAN.md §24.

    FastAPI runs a yield-dependency's exit code after the response is sent, and
    the pool's context manager is what commits — so leaving the commit to it
    tells the caller a write succeeded before it is durable. get_db publishes
    the connection on request.state and the HTTP middleware commits it while the
    response is still in hand. These two halves are what that depends on.
    """
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from app import db as db_module

    # a request that did database work: its connection is committed
    conn = MagicMock()
    request = SimpleNamespace(state=SimpleNamespace(db=conn))
    assert db_module.commit_request_connection(request) is True
    conn.commit.assert_called_once_with()

    # a request that did none — a static file, the welcome page — is left alone
    bare = SimpleNamespace(state=SimpleNamespace())
    assert db_module.commit_request_connection(bare) is False


def test_the_contract_suite_s_own_connection_is_never_committed_by_the_middleware(client, conn):
    """These tests share one transaction they roll back themselves, through a
    get_db override that publishes nothing. If the middleware ever committed it,
    every test in this file would start leaking its fixtures into the database."""
    from types import SimpleNamespace

    from app import db as db_module

    headers = _admin(conn)
    assert client.get("/api/admin/overview", headers=headers).status_code == 200
    # the override yields the shared connection without publishing it
    assert db_module.commit_request_connection(SimpleNamespace(state=SimpleNamespace())) is False
