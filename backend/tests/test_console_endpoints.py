"""The Admin Console's endpoints (PLAN.md §19.3): overview, health,
environment, jobs, read-only estimates, files, database access, the
connector, the sync sources, the bulk actions and the offerings picker."""
from conftest import TESTER, grant, make_estimate

BOSS = {"X-Dev-User": "console@zennify.com"}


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
    assert {j["job_name"] for j in ov["jobs"]} == {"catalogue-sync", "insight-nightly", "dataset-snapshot", "scope-item-import"}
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
    r = client.post("/api/admin/jobs/dataset-snapshot/run", headers=headers, json={})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "PRODUCTION_ONLY"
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

    console = client.get("/api/admin/database/console", headers=headers).json()
    assert console["private_ip_only"] is True and console["connections"]
    audit_grant = next(g for g in console["grants"] if g["grantee"] == "estimator_superuser" and g["table_schema"] == "audit")
    assert "DELETE" not in audit_grant["privileges"] and "UPDATE" not in audit_grant["privileges"]


# ---------------- the read-only query console ----------------

def _q(client, headers, statement, **kw):
    return client.post("/api/admin/database/query", headers=headers, json={"statement": statement, **kw})


def test_an_administrator_can_ask_the_database_a_question(client, conn):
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
    assert len(o["offerings"]) == 13 and all("offering_name" in x for x in o["offerings"])
