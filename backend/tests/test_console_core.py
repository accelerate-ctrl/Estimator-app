"""The console release (PLAN.md §19), stage D: the backend as a console-grade
service — health, version, the audit channel, the job register, the overview
view and the paging contract on governed lists."""
import psycopg
from psycopg.rows import dict_row
import pytest

from app import config
from app.jobs import _register as register, insight_stats
from conftest import TESTER, grant, make_estimate


def test_healthz_answers_without_a_session_and_names_the_version(client):
    r = client.get("/healthz")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok" and body["database"] == "ok"
    assert body["version"] == config.version() and body["version"] not in ("", "unknown")


def test_liveness_answers_at_the_address_reachable_from_outside(client):
    # /healthz is unreachable over the internet on a *.run.app address: Google's
    # frontend reserves that name (with /statusz and /varz) and answers it with
    # its own 404 before the request arrives. The startup probe still uses it —
    # a probe is delivered to the container directly — so both must answer, and
    # they must answer the same thing.
    probe, public = client.get("/healthz"), client.get("/api/healthz")
    assert probe.status_code == 200 and public.status_code == 200
    assert public.json() == probe.json()


def test_the_startup_probe_answers_while_the_database_is_unreachable(client):
    # THE WHOLE POINT OF THE SPLIT. Cloud Run's startup probe decides whether a
    # container may serve. While it called /healthz, a stopped database meant no
    # container ever became ready and Cloud Run answered every address with its
    # own 503 — including the welcome page, which needs no database. The probe
    # must report on the process; /healthz still reports on the database.
    class Unreachable:
        def connection(self):
            raise psycopg.OperationalError("connection refused")

    real = client.app.state.pool
    client.app.state.pool = Unreachable()
    try:
        probe = client.get("/api/startup")
        assert probe.status_code == 200
        assert probe.json()["version"] == config.version()

        health = client.get("/api/healthz")
        assert health.status_code == 503
        assert health.json()["database"] == "unreachable"
    finally:
        # back to the real pool, which the lifespan closes on the way out
        client.app.state.pool = real


def test_me_carries_the_release_and_the_environment(client, writer):
    me = client.get("/api/me", headers=TESTER).json()
    assert me["version"] == config.version()
    assert me["environment"] == "local"


def test_the_version_is_the_repository_version_file(tmp_path):
    from pathlib import Path
    assert config.version() == Path(config._VERSION_FILE).read_text().strip()


# ---- the channel ----------------------------------------------------------------

def test_a_screen_action_is_audited_as_the_browser(client, conn, writer):
    est, _ = make_estimate(client)
    row = conn.execute(
        "SELECT detail FROM audit.audit_event WHERE action = 'CREATE_ESTIMATE' AND entity_id = %s", (est,)
    ).fetchone()
    assert row["detail"]["channel"] == "browser"


def test_a_forged_channel_header_from_outside_is_still_a_browser_request(client, conn, writer):
    """The test's name was always this; the assertion underneath it was not.

    The header was read from any inbound request, so any signed-in caller could
    stamp their own rows `channel = connector` — and "this decision came through
    Claude" is the one claim the field exists to make. It is now believed only
    with this process's own token, which the in-process dispatcher holds and
    nothing else ever sees."""
    for claimed in ("connector", "job", "martian"):
        r = client.post("/api/estimates", headers={**TESTER, "X-Estimator-Channel": claimed},
                        json={"estimate_name": f"Forged {claimed}"})
        assert r.status_code == 201
        row = conn.execute(
            "SELECT detail FROM audit.audit_event WHERE action = 'CREATE_ESTIMATE' AND entity_id = %s",
            (r.json()["estimate_id"],)).fetchone()
        assert row["detail"]["channel"] == "browser", claimed


def test_a_guessed_token_does_not_buy_the_channel_either(client, conn, writer):
    r = client.post("/api/estimates",
                    headers={**TESTER, "X-Estimator-Channel": "connector",
                             "X-Estimator-Channel-Token": "not-the-token"},
                    json={"estimate_name": "Guessed token"})
    row = conn.execute(
        "SELECT detail FROM audit.audit_event WHERE action = 'CREATE_ESTIMATE' AND entity_id = %s",
        (r.json()["estimate_id"],)).fetchone()
    assert row["detail"]["channel"] == "browser"


# ---- the job register ----------------------------------------------------------

@pytest.fixture
def jobs_conn():
    con = psycopg.connect(config.conninfo(), row_factory=dict_row)
    try:
        yield con
    finally:
        con.rollback()
        con.close()


def test_a_job_leaves_a_register_row_that_closes_when_it_ends(jobs_conn):
    jobs_conn.execute("SET ROLE estimator_sync")
    run_id = register.start(jobs_conn, "insight-nightly", "test:register")
    open_row = jobs_conn.execute("SELECT * FROM govern.job_run WHERE run_id = %s", (run_id,)).fetchone()
    assert open_row["status"] == "RUNNING" and open_row["finished_at"] is None and open_row["channel"] == "job"
    result = insight_stats.run_insight_stats(jobs_conn)
    register.finish(jobs_conn, run_id, "SUCCEEDED", result)
    closed = jobs_conn.execute("SELECT * FROM govern.job_run WHERE run_id = %s", (run_id,)).fetchone()
    assert closed["status"] == "SUCCEEDED" and closed["finished_at"] is not None
    assert "master_changes" in closed["summary"]


def test_a_job_that_raises_is_recorded_failed_with_the_error(jobs_conn):
    jobs_conn.execute("SET ROLE estimator_sync")
    jobs_conn.commit = lambda: None          # keep the test transaction open
    jobs_conn.rollback = lambda: None
    with pytest.raises(RuntimeError):
        with register.recorded(jobs_conn, "dataset-snapshot", "test:register"):
            raise RuntimeError("only Production forms the dataset")
    row = jobs_conn.execute(
        "SELECT * FROM govern.job_run WHERE actor = 'test:register' ORDER BY run_id DESC LIMIT 1").fetchone()
    assert row["status"] == "FAILED" and "only Production" in row["error"]


def test_an_unknown_job_name_is_refused_by_the_register(jobs_conn):
    with pytest.raises(ValueError):
        register.start(jobs_conn, "mystery-job", "test")


# ---- the overview view ------------------------------------------------------------

def test_the_overview_view_counts_the_master_and_the_queue(conn):
    row = conn.execute("SELECT * FROM mapping.v_console_overview").fetchone()
    assert row["items_published"] + row["items_retired"] >= 387
    assert row["groups_total"] == 72
    assert row["current_release_label"].startswith("v7")
    assert row["platform_links_pending"] >= 0 and row["users_active"] >= 0


# ---- the paging contract ----------------------------------------------------------

def test_governed_lists_page_and_count(client, conn, writer):
    grant(conn, "boss@zennify.com", "ADMIN")
    boss = {"X-Dev-User": "boss@zennify.com"}

    page = client.get("/api/mapping/group-links", headers=boss, params={"limit": 10, "offset": 20}).json()
    assert page["limit"] == 10 and page["offset"] == 20 and len(page["links"]) == 10
    assert page["total"] > 100 and sum(page["counts"].values()) == page["total"]
    approved = client.get("/api/mapping/group-links", headers=boss, params={"status": "APPROVED", "limit": 5}).json()
    assert approved["total"] == page["counts"].get("APPROVED", 0)
    assert sum(approved["counts"].values()) == page["total"]     # counts are always over the unfiltered set

    found = client.get("/api/mapping/platform-links", headers=boss, params={"q": "data cloud", "limit": 5}).json()
    assert found["total"] >= 1 and all("data cloud" in (r["platform_name"] + r["l3_platform_name"]).lower() for r in found["links"])

    items = client.get("/api/mapping/item-links", headers=boss, params={"limit": 3}).json()
    assert len(items["links"]) == 3 and items["total"] > 3

    cands = client.get("/api/candidates", headers=boss, params={"limit": 5}).json()
    assert {"total", "limit", "offset", "candidates", "counts"} <= set(cands)

    dq = client.get("/api/data-quality", headers=boss, params={"view": "v_blank_estimating_factor", "limit": 5}).json()
    assert dq["view"] == "v_blank_estimating_factor" and dq["total"] == 13 and len(dq["rows"]) == 5
    assert client.get("/api/data-quality", headers=boss, params={"view": "pg_shadow"}).status_code == 404

    runs = client.get("/api/sync/runs", headers=boss, params={"limit": 2}).json()
    assert runs["limit"] == 2 and "total" in runs


def test_the_revision_payload_reads_attribution_in_two_queries(client, writer, approved):
    est, rev = make_estimate(client)
    for si in ("SI-DC-037", "SI-DC-038", "SI-DC-039"):
        client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": si})
    payload = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    assert len(payload["lines"]) == 3
    assert all(line["capability_attribution"] for line in payload["lines"])
    assert all("line_id" not in a for line in payload["lines"] for a in line["capability_attribution"])
