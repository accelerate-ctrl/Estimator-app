"""AC-A01..A10 — the custom-scope scout (PLAN.md §31.3, migration 0017).

Estimates are built through the API by different accounts; the scout runs on
the test connection (rolled back), and its decisions are read back from
govern.scout_cluster, the candidate queue and the workspace payload.
"""
import json

import psycopg
import pytest

from app.jobs import custom_scope_scout as scout
from conftest import TESTER, grant, make_estimate

STEWARD = {"X-Dev-User": "scout.steward@zennify.com"}
OWNERS = [{"X-Dev-User": f"builder{i}@zennify.com"} for i in range(1, 8)]

PLATFORM = "Financial Services Cloud"
GROUP = "Member Services"
TEMPLATE = "Member 360 Household Roll-up"
DESC = ("Roll up every household member's accounts, balances and interactions into one Member 360 view "
        "on the person account, with household hierarchy and relationship rules.")
GUIDE = "Confirm the household model and which balances roll up."


@pytest.fixture
def people(conn):
    for h in OWNERS:
        grant(conn, h["X-Dev-User"])
    grant(conn, STEWARD["X-Dev-User"], "GSIM_STEWARD", "ADMIN")
    grant(conn, TESTER["X-Dev-User"])


def custom(client, headers, name="Scout estimate", template=TEMPLATE, description=DESC, guidance=GUIDE,
           hours=(4, 8, 12), group=GROUP, platform=PLATFORM, role="Consultant", estimate=None):
    if estimate is None:
        est, rev = make_estimate(client, name=name, headers=headers)
    else:
        est, rev = estimate
    r = client.post(f"/api/revisions/{rev}/lines/custom", headers=headers, json={
        "template_name": template, "platform": platform, "group": group, "description": description,
        "scoping_guidance": guidance, "role": role,
        "level_1_hours": hours[0], "level_2_hours": hours[1], "level_3_hours": hours[2]})
    assert r.status_code == 201, r.text
    return est, rev, r.json()


# Rows written in this test carry created_at = now(), the transaction's start;
# anything an earlier suite or the acceptance run committed is older. So the
# helpers read only what this test made, whatever the database holds.
def clusters(conn, template=TEMPLATE):
    return conn.execute(
        """SELECT * FROM govern.scout_cluster WHERE platform_name = %s AND template_name_norm = govern.scout_norm(%s)
            AND first_seen_at >= now() ORDER BY first_seen_at""",
        (PLATFORM, template)).fetchall()


def candidates(conn):
    return conn.execute(
        "SELECT * FROM govern.scope_item_candidate WHERE scout_cluster_id IS NOT NULL AND created_at >= now() ORDER BY created_at").fetchall()


# ---- the definitions are one definition --------------------------------------------------

def test_the_normalisation_is_the_same_in_sql_and_python(conn):
    for text in (TEMPLATE, "Member360 household rollup", "Café Données — Sync (v2)", "  Two   Spaces\tTab ", ""):
        row = conn.execute("SELECT govern.scout_norm(%s) AS n, govern.scout_key(%s) AS k", (text, text)).fetchone()
        assert row["n"] == scout.norm(text), text
        assert row["k"] == scout.compact(text), text
    for a, b in ((TEMPLATE, "Member360 household rollup"), (TEMPLATE, "Member 360 Statement Archive"),
                 (TEMPLATE, "Member 360 Household Rollups"), ("Consent Preference Sync", "Consent Preferences Sync")):
        sql = conn.execute("SELECT similarity(govern.scout_key(%s), govern.scout_key(%s)) AS s", (a, b)).fetchone()["s"]
        assert abs(float(sql) - scout.trigram_similarity(scout.compact(a), scout.compact(b))) < 1e-6, (a, b)


# ---- AC-A01 ----------------------------------------------------------------------------------

def test_ac_a01_five_estimates_by_two_owners_propose_one_candidate_built_from_the_medoid(client, conn, people):
    hours = [(4, 8, 12), (4, 8, 12), (6, 10, 14), (4, 8, 16), (5, 9, 13)]
    owners = [OWNERS[0], OWNERS[0], OWNERS[0], OWNERS[1], OWNERS[1]]
    group_is_new = conn.execute("SELECT 1 FROM gsim.scope_item_group WHERE platform_name = %s AND group_name = %s", (PLATFORM, GROUP)).fetchone() is None
    lines = [custom(client, h, name=f"deal {i}", hours=hours[i]) for i, h in enumerate(owners)]
    summary = scout.run_scout(conn)
    assert summary["proposed"] == 1 and summary["lines_considered"] >= 5
    (c,) = clusters(conn)
    assert c["status"] == "PROPOSED" and c["estimates_count"] == 5 and c["owners_count"] == 2 and c["lines_count"] == 5
    (cand,) = candidates(conn)
    assert cand["status"] == "SUBMITTED" and cand["scout_cluster_id"] == c["cluster_id"]
    assert cand["created_by"] == "job:custom-scope-scout" and cand["origin_line_id"] is None
    assert (cand["platform_name"], cand["group_name"], cand["template_name"]) == (PLATFORM, GROUP, TEMPLATE)
    assert cand["description"] == DESC and cand["scoping_guidance"] == GUIDE and cand["assumptions"] is None
    assert (float(cand["level_1_hours"]), float(cand["level_2_hours"]), float(cand["level_3_hours"])) == (4, 8, 13)
    assert cand["role_name"] == "Consultant" and cand["designation"] == "PLATFORM_BUILD" and cand["is_new_group"] == group_is_new
    ev = c["evidence"]
    assert ev["estimates"] == 5 and ev["owners"] == 2 and ev["settings"]["min_estimates"] == 5
    assert ev["semantic"]["pairwise_mean"] >= 0.55 and ev["hours"]["level_3"]["median"] == 13
    assert ev["autolink_preview"] is not None and "status" in ev["autolink_preview"]
    members = conn.execute("SELECT * FROM govern.scout_cluster_line WHERE cluster_id = %s", (c["cluster_id"],)).fetchall()
    assert len(members) == 5 and len({m["owner_hash"] for m in members}) == 2 and all(m["owner_hash"] for m in members)
    assert {str(m["line_id"]) for m in members} == {ln[2]["line_id"] for ln in lines}
    # the queue reads it with its evidence and the Scouted filter finds it
    listed = client.get("/api/candidates", headers=STEWARD, params={"scouted": "true", "q": TEMPLATE.lower()}).json()
    mine = [x for x in listed["candidates"] if x["candidate_id"] == str(cand["candidate_id"])]
    assert mine and mine[0]["scout_estimates"] == 5 and listed["counts"]["SCOUTED_AWAITING"] >= 1
    detail = client.get(f"/api/candidates/{cand['candidate_id']}", headers=STEWARD).json()
    assert detail["scout"]["estimates_count"] == 5 and len(detail["scout"]["members"]) == 5
    assert sum(1 for m in detail["scout"]["members"] if m["is_medoid"]) == 1


# ---- AC-A02 ----------------------------------------------------------------------------------

def test_ac_a02_five_lines_in_one_estimate_are_one_estimate(client, conn, people):
    est = make_estimate(client, name="one deal", headers=OWNERS[0])
    for i in range(5):
        custom(client, OWNERS[0], estimate=est, template=TEMPLATE)
    scout.run_scout(conn)
    (c,) = clusters(conn)
    assert c["status"] == "WATCHING" and c["estimates_count"] == 1 and c["lines_count"] == 5
    assert "1 estimate(s); 5 distinct estimates needed" in c["evidence"]["reason"]
    assert candidates(conn) == []
    # five revisions of one estimate are still one estimate: the latest revision is its voice
    est2 = make_estimate(client, name="many revisions", headers=OWNERS[1])
    custom(client, OWNERS[1], estimate=est2, template="Revised Thing", description=DESC)
    for _ in range(4):
        client.post(f"/api/estimates/{est2[0]}/revisions", headers=OWNERS[1], json={})
    scout.run_scout(conn)
    (c2,) = clusters(conn, "Revised Thing")
    assert c2["estimates_count"] == 1 and c2["lines_count"] == 1


# ---- AC-A03 ----------------------------------------------------------------------------------

def test_ac_a03_the_fifth_estimate_proposes_and_the_sixth_only_counts(client, conn, people):
    for i in range(4):
        custom(client, OWNERS[i], name=f"deal {i}")
    scout.run_scout(conn)
    (c,) = clusters(conn)
    assert c["status"] == "WATCHING" and c["estimates_count"] == 4 and candidates(conn) == []
    custom(client, OWNERS[4], name="deal 5")
    s = scout.run_scout(conn)
    (c,) = clusters(conn)
    assert c["status"] == "PROPOSED" and s["proposed"] == 1 and len(candidates(conn)) == 1
    custom(client, OWNERS[5], name="deal 6")
    s = scout.run_scout(conn)
    (c,) = clusters(conn)
    assert c["estimates_count"] == 6 and c["status"] == "PROPOSED" and s["proposed"] == 0 and s["proposed_already"] == 1
    assert len(candidates(conn)) == 1


# ---- AC-A04 ----------------------------------------------------------------------------------

UNRELATED = [
    "Migrate legacy loan documents from the shared drive into Files with retention tags.",
    "Configure the marketing consent capture on web forms and sync to the CRM.",
    "Build the quarterly executive dashboard with pipeline and win-rate charts.",
    "Set up single sign-on with the identity provider and MFA enforcement.",
    "Integrate the payments gateway for card-on-file and refunds.",
]


def test_ac_a04_the_same_name_with_unrelated_descriptions_stays_watching_with_the_similarity(client, conn, people):
    for i in range(5):
        custom(client, OWNERS[i], name=f"deal {i}", description=UNRELATED[i], guidance=None)
    scout.run_scout(conn)
    (c,) = clusters(conn)
    assert c["status"] == "WATCHING" and candidates(conn) == []
    reason = c["evidence"]["reason"]
    assert "agree" in reason and ("below" in reason or "of 5 estimates agree" in reason), reason


def test_ac_a04_four_agreeing_and_one_divergent_waits_for_a_sixth(client, conn, people):
    for i in range(4):
        custom(client, OWNERS[i], name=f"deal {i}")
    custom(client, OWNERS[4], name="deal 4", description=UNRELATED[0], guidance=None)
    scout.run_scout(conn)
    (c,) = clusters(conn)
    assert c["status"] == "WATCHING" and "4 of 5 estimates agree" in c["evidence"]["reason"]
    custom(client, OWNERS[5], name="deal 5")
    scout.run_scout(conn)
    (c,) = clusters(conn)
    assert c["status"] == "PROPOSED" and c["estimates_count"] == 6
    members = conn.execute("SELECT diverges, similarity FROM govern.scout_cluster_line WHERE cluster_id = %s", (c["cluster_id"],)).fetchall()
    assert sum(1 for m in members if m["diverges"]) == 1 and c["evidence"]["semantic"]["diverging_lines"] == 1


# ---- AC-A05 ----------------------------------------------------------------------------------

def test_ac_a05_near_duplicate_names_cluster_and_different_ones_do_not(client, conn, people):
    for i in range(3):
        custom(client, OWNERS[i], name=f"deal {i}", template="Member 360 Household Roll-up")
    for i in range(3, 5):
        custom(client, OWNERS[i], name=f"deal {i}", template="Member360 household rollup")
    custom(client, OWNERS[5], name="deal 5", template="Member 360 Statement Archive",
           description="Archive member statements to cold storage with a retention schedule.")
    s = scout.run_scout(conn)
    rows = conn.execute("SELECT * FROM govern.scout_cluster WHERE platform_name = %s AND group_name_norm = govern.scout_norm(%s) AND first_seen_at >= now() ORDER BY estimates_count DESC",
                        (PLATFORM, GROUP)).fetchall()
    assert len(rows) == 2
    merged, other = rows
    assert merged["estimates_count"] == 5 and merged["status"] == "PROPOSED" and merged["template_name_norm"] == "member 360 household roll up"
    # the two spellings normalise to one compact key; the merge is the normalisation's and is recorded
    assert merged["evidence"]["spelling_variants"] == ["member 360 household roll up", "member360 household rollup"]
    assert merged["evidence"]["merged_keys"] == []
    assert other["estimates_count"] == 1 and other["template_name_norm"] == "member 360 statement archive"
    assert s["proposed"] == 1


# ---- AC-A06 ----------------------------------------------------------------------------------

def test_ac_a06_a_cluster_that_is_already_a_library_item_names_it_and_a_queued_key_blocks(client, conn, people):
    existing = conn.execute("SELECT * FROM gsim.scope_item WHERE si_id = 'SI-FSC-013'").fetchone()
    for i in range(5):
        custom(client, OWNERS[i], name=f"deal {i}", template="Case management", group="Service",
               description=existing["description"], guidance=None)
    s = scout.run_scout(conn)
    (c,) = clusters(conn, "Case management")
    assert c["status"] == "MATCHES_EXISTING" and c["matched_si_id"] == "SI-FSC-013" and s["matches_existing"] == 1
    assert "re-typed SI-FSC-013" in c["evidence"]["reason"] and candidates(conn) == []
    # the same natural key already proposed from the form blocks a second proposal
    r = client.post("/api/candidates", headers=STEWARD, json={
        "platform_name": PLATFORM, "group_name": GROUP, "template_name": TEMPLATE, "description": DESC,
        "role_name": "Consultant", "level_1_hours": 4, "level_2_hours": 8, "level_3_hours": 12, "designation": "SERVICE_ACTIVITY"})
    assert r.status_code == 201, r.text
    for i in range(5):
        custom(client, OWNERS[i], name=f"same key {i}")
    s = scout.run_scout(conn)
    (c,) = clusters(conn)
    assert c["status"] == "BLOCKED_DUPLICATE" and s["blocked_duplicate"] == 1 and candidates(conn) == []
    assert c["evidence"]["blocking_candidate"]["created_by"] == STEWARD["X-Dev-User"]


# ---- AC-A07 ----------------------------------------------------------------------------------

def test_ac_a07_rejection_dismisses_until_an_administrator_reopens(client, conn, people):
    for i in range(5):
        custom(client, OWNERS[i], name=f"deal {i}")
    scout.run_scout(conn)
    (cand,) = candidates(conn)
    r = client.post(f"/api/candidates/{cand['candidate_id']}/review", headers=STEWARD, json={"decision": "REJECT", "comment": "too vague"})
    assert r.status_code == 200
    (c,) = clusters(conn)
    assert c["status"] == "DISMISSED" and c["decided_by"] == STEWARD["X-Dev-User"] and c["decision_note"] == "too vague"
    custom(client, OWNERS[5], name="deal 5")
    s = scout.run_scout(conn)
    (c,) = clusters(conn)
    assert c["status"] == "DISMISSED" and c["estimates_since_dismissal"] == 1 and s["proposed"] == 0
    assert len(candidates(conn)) == 1
    # the Watching list shows it; an Administrator re-opens it
    listed = client.get("/api/scout/clusters", headers=STEWARD, params={"status": "DISMISSED"}).json()
    assert str(c["cluster_id"]) in {x["cluster_id"] for x in listed["clusters"]} and listed["counts"]["DISMISSED"] >= 1
    r = client.post(f"/api/scout/clusters/{c['cluster_id']}/reopen", headers=STEWARD, json={"note": "look again"})
    assert r.status_code == 200 and r.json()["status"] == "WATCHING"
    assert client.post(f"/api/scout/clusters/{c['cluster_id']}/reopen", headers=STEWARD, json={}).status_code == 409
    s = scout.run_scout(conn)
    (c,) = clusters(conn)
    assert c["status"] == "PROPOSED" and s["proposed"] == 1
    assert [x["status"] for x in candidates(conn)] == ["REJECTED", "SUBMITTED"]


# ---- AC-A08 ----------------------------------------------------------------------------------

def test_ac_a08_publication_links_every_member_line_in_an_editable_revision_and_no_frozen_one(client, conn, people, approved):
    built = [custom(client, OWNERS[i], name=f"deal {i}") for i in range(5)]
    # the fifth estimate's first revision is frozen by a second one; the copy in
    # revision 2 is the member, the original in revision 1 is not touched
    est5, rev5, line5 = built[4]
    client.post(f"/api/revisions/{rev5}/calculate", headers=OWNERS[4])
    rev5b = client.post(f"/api/estimates/{est5}/revisions", headers=OWNERS[4], json={}).json()["revision_id"]
    hash_before = conn.execute("SELECT input_hash FROM estimate.calculation_run WHERE revision_id = %s", (rev5,)).fetchone()["input_hash"]
    scout.run_scout(conn)
    (cand,) = candidates(conn)
    client.post(f"/api/candidates/{cand['candidate_id']}/review", headers=STEWARD, json={"decision": "APPROVE"})
    r = client.post(f"/api/candidates/{cand['candidate_id']}/publish", headers=STEWARD)
    assert r.status_code == 200, r.text
    si = r.json()["si_id"]
    assert si.startswith("SI-FSC-") and r.json()["offering_link"]["written"]
    (c,) = clusters(conn)
    assert c["status"] == "PUBLISHED" and c["evidence"]["published_si_id"] == si and c["evidence"]["member_lines_linked"] == 5
    for est, rev, line in built[:4]:
        assert conn.execute("SELECT si_id FROM estimate.estimate_line WHERE line_id = %s", (line["line_id"],)).fetchone()["si_id"] == si
    # revision 1 of the fifth estimate is SUPERSEDED: its line and its hash are as they were
    assert conn.execute("SELECT status FROM estimate.estimate_revision WHERE revision_id = %s", (rev5,)).fetchone()["status"] == "SUPERSEDED"
    assert conn.execute("SELECT si_id FROM estimate.estimate_line WHERE line_id = %s", (line5["line_id"],)).fetchone()["si_id"] is None
    assert conn.execute("SELECT input_hash FROM estimate.calculation_run WHERE revision_id = %s", (rev5,)).fetchone()["input_hash"] == hash_before
    # and its copy in the editable revision 2 carries the identifier
    linked = conn.execute("SELECT si_id FROM estimate.estimate_line WHERE revision_id = %s", (rev5b,)).fetchone()["si_id"]
    assert linked == si
    # the published item names its provenance
    assert conn.execute("SELECT scout_cluster_id FROM govern.scope_item_candidate WHERE published_si_id = %s", (si,)).fetchone()["scout_cluster_id"] == c["cluster_id"]


# ---- AC-A09 ----------------------------------------------------------------------------------

def test_ac_a09_the_scout_runs_from_the_console_under_the_nightly_lock(client, conn, people, monkeypatch):
    from app import config
    from app.jobs import insight_stats
    r = client.post("/api/admin/jobs/custom-scope-scout/run", headers=STEWARD, json={})
    assert r.status_code == 202, r.text
    assert r.json()["job_name"] == "custom-scope-scout" and "clusters" in r.json()["summary"]
    runs = client.get("/api/admin/jobs", headers=STEWARD, params={"job_name": "custom-scope-scout"}).json()
    assert runs["runs"][0]["status"] == "SUCCEEDED" and runs["runs"][0]["channel"] == "browser"
    # a second run while the lock is held stands down, and no run row says FAILED for it
    with psycopg.connect(config.conninfo()) as other:
        assert other.execute("SELECT pg_try_advisory_lock(%s)", (insight_stats.INSIGHT_LOCK_KEY,)).fetchone()[0]
        before = client.get("/api/admin/jobs", headers=STEWARD, params={"job_name": "custom-scope-scout"}).json()["total"]
        r = client.post("/api/admin/jobs/custom-scope-scout/run", headers=STEWARD, json={})
        assert r.status_code == 409 and r.json()["detail"]["code"] == "ANOTHER_RUN_IN_PROGRESS"
        assert client.get("/api/admin/jobs", headers=STEWARD, params={"job_name": "custom-scope-scout"}).json()["total"] == before
        other.execute("SELECT pg_advisory_unlock(%s)", (insight_stats.INSIGHT_LOCK_KEY,))
    # a run that raises leaves a FAILED row with the error
    def boom(conn, actor=None):
        raise RuntimeError("the scout tripped")
    monkeypatch.setattr(scout, "run_scout", boom)
    with pytest.raises(RuntimeError):
        client.post("/api/admin/jobs/custom-scope-scout/run", headers=STEWARD, json={})
    runs = client.get("/api/admin/jobs", headers=STEWARD, params={"job_name": "custom-scope-scout", "status": "FAILED"}).json()
    assert runs["total"] >= 1 and "the scout tripped" in runs["runs"][0]["error"]


def test_the_nightly_runs_the_scout_as_a_step(conn, people):
    from app.jobs import insight_stats
    with conn.transaction():
        conn.execute("SET LOCAL ROLE estimator_sync")   # the nightly's own role
        out = insight_stats.run_insight_stats(conn)
    assert "custom_scope_scout" in out and out["custom_scope_scout"]["version"] == scout.SCOUT_VERSION


# ---- PLAN.md §39: the scout runs when it is asked to ------------------------------------------

def test_in_the_cloud_the_console_executes_the_scout_s_own_job_and_runs_nothing_in_process(client, conn, people, monkeypatch):
    from app.modules import console
    started = []
    monkeypatch.setenv("ESTIMATOR_SCOUT_JOB", "projects/p/locations/r/jobs/estimator-custom-scope-scout")
    monkeypatch.setattr(console, "execute_cloud_job", lambda job: started.append(job) or f"{job}/executions/x1")
    monkeypatch.setattr(scout, "run_scout", lambda *a, **k: (_ for _ in ()).throw(AssertionError("ran in process")))
    before = client.get("/api/admin/jobs", headers=STEWARD, params={"job_name": "custom-scope-scout"}).json()["total"]
    r = client.post("/api/admin/jobs/custom-scope-scout/run", headers=STEWARD, json={})
    assert r.status_code == 202, r.text
    assert r.json() == {"mode": "job", "job_name": "custom-scope-scout", "execution": "projects/p/locations/r/jobs/estimator-custom-scope-scout/executions/x1"}
    assert started == ["projects/p/locations/r/jobs/estimator-custom-scope-scout"]
    # no register row here: the job writes its own when it runs; the ask is audited
    assert client.get("/api/admin/jobs", headers=STEWARD, params={"job_name": "custom-scope-scout"}).json()["total"] == before
    ev = conn.execute("SELECT * FROM audit.audit_event WHERE action = 'RUN_JOB' ORDER BY event_id DESC LIMIT 1").fetchone()
    assert ev["detail"]["job"] == "custom-scope-scout" and ev["detail"]["mode"] == "job"
    # the environment report names the job the way it names the nightly's
    from app import config
    assert config.scout_job() == "projects/p/locations/r/jobs/estimator-custom-scope-scout"


def test_a_refused_set_role_is_a_readable_refusal_not_a_500(client, conn, people, monkeypatch):
    from app.modules import console
    import psycopg

    def refused():
        raise psycopg.errors.InsufficientPrivilege("permission denied to set role \"estimator_sync\"")
    monkeypatch.setattr(console, "_sync_connection", refused)
    for job in ("custom-scope-scout", "insight-nightly"):
        r = client.post(f"/api/admin/jobs/{job}/run", headers=STEWARD, json={})
        assert r.status_code == 503 and r.json()["detail"]["code"] == "JOB_NOT_RUNNABLE_IN_PROCESS", r.text
        assert "estimator_sync" in r.json()["detail"]["rule"]


def test_the_scout_s_card_reports_the_nightly_s_step_as_its_last_run(client, conn, people):
    from app.jobs import _register as register, insight_stats
    # the nightly, as the job runs it: its own register row, the scout inside it
    conn.execute("SET ROLE estimator_sync")   # recorded() commits, so no transaction block here
    try:
        with register.recorded(conn, "insight-nightly", "job:insight-nightly") as run:
            run["summary"] = insight_stats.run_insight_stats(conn)
            nightly_run = run["run_id"]
    finally:
        conn.execute("RESET ROLE")
    jobs = {j["job_name"]: j for j in client.get("/api/admin/overview", headers=STEWARD).json()["jobs"]}
    card = jobs["custom-scope-scout"]
    assert card["status"] == "SUCCEEDED" and card["last_run"]["run_id"] == nightly_run and card["last_run"]["as_step_of"] == "insight-nightly"
    assert card["last_run"]["actor"] == "job:insight-nightly"
    assert jobs["insight-nightly"]["last_run"]["as_step_of"] is None
    # a later run of its own wins over the step
    r = client.post("/api/admin/jobs/custom-scope-scout/run", headers=STEWARD, json={})
    assert r.status_code == 202
    card = {j["job_name"]: j for j in client.get("/api/admin/overview", headers=STEWARD).json()["jobs"]}["custom-scope-scout"]
    assert card["last_run"]["run_id"] == r.json()["run_id"] and card["last_run"]["as_step_of"] is None


def test_the_jobs_role_can_run_the_scout(client, conn, people):
    for i in range(5):
        custom(client, OWNERS[i], name=f"deal {i}")
    with conn.transaction():
        conn.execute("SET LOCAL ROLE estimator_sync")
        s = scout.run_scout(conn)
        assert s["proposed"] == 1


# ---- AC-A10 ----------------------------------------------------------------------------------

def test_ac_a10_nothing_identifying_crosses_into_the_queue_and_an_estimator_reads_none_of_it(client, conn, people):
    for i in range(5):
        custom(client, OWNERS[i], name=f"Secret client deal {i}", template=TEMPLATE)
    conn.execute("UPDATE estimate.estimate SET client_name = 'Acme Bank' WHERE estimate_name LIKE 'Secret client deal%'")
    scout.run_scout(conn)
    (cand,) = candidates(conn)
    detail = client.get(f"/api/candidates/{cand['candidate_id']}", headers=STEWARD).json()
    flat = json.dumps(detail, default=str)
    assert "Secret client deal" not in flat and "Acme Bank" not in flat
    assert not any(o["X-Dev-User"] in flat for o in OWNERS)
    for m in detail["scout"]["members"]:
        assert not ({"estimate_id", "line_id", "owner_user_id"} & set(m))
        assert m["owner_hash"] and len(m["owner_hash"]) == 64
    (c,) = clusters(conn)
    assert "Acme Bank" not in json.dumps(c["evidence"]) and not any(o["X-Dev-User"] in json.dumps(c["evidence"]) for o in OWNERS)
    # an Estimator — signed in, no role — reads neither the clusters nor the queue
    assert client.get("/api/scout/clusters", headers=TESTER).status_code == 403
    assert client.get(f"/api/scout/clusters/{c['cluster_id']}", headers=TESTER).status_code == 403
    assert client.get("/api/candidates", headers=TESTER).status_code == 403


# ---- the workspace's quiet note ---------------------------------------------------------------

def test_a_custom_line_in_the_workspace_says_how_many_other_engagements_estimated_it(client, conn, people):
    built = [custom(client, OWNERS[i], name=f"deal {i}") for i in range(5)]
    scout.run_scout(conn)
    est, rev, line = built[0]
    payload = client.get(f"/api/revisions/{rev}", headers=OWNERS[0]).json()
    hint = payload["lines"][0]["scout"]
    assert hint["status"] == "PROPOSED" and hint["other_estimates"] == 4 and hint["candidate_status"] == "SUBMITTED"
    # a line that matches a library item points at it
    existing = conn.execute("SELECT * FROM gsim.scope_item WHERE si_id = 'SI-FSC-013'").fetchone()
    for i in range(5):
        custom(client, OWNERS[i], name=f"cm {i}", template="Case Management", group="Service", description=existing["description"], guidance=None)
    scout.run_scout(conn)
    est, rev, line = custom(client, OWNERS[6], name="cm 6", template="Case Management", group="Service", description=existing["description"], guidance=None)
    hint = client.get(f"/api/revisions/{rev}", headers=OWNERS[6]).json()["lines"][0]["scout"]
    assert hint["status"] == "MATCHES_EXISTING" and hint["matched_si_id"] == "SI-FSC-013" and hint["other_estimates"] == 5
    # a GSIM line carries no note
    _, rev2 = make_estimate(client, name="library", headers=OWNERS[6])
    client.post(f"/api/revisions/{rev2}/lines", headers=OWNERS[6], json={"si_id": "SI-FSC-013"})
    assert client.get(f"/api/revisions/{rev2}", headers=OWNERS[6]).json()["lines"][0]["scout"] is None


# ---- what the review pass found, each pinned ------------------------------------------------

def test_a_custom_line_under_an_unknown_platform_is_refused_and_a_raw_one_is_skipped_not_fatal(client, conn, people):
    est, rev = make_estimate(client, name="raw platform", headers=OWNERS[0])
    r = client.post(f"/api/revisions/{rev}/lines/custom", headers=OWNERS[0], json={
        "template_name": "Anything", "platform": "Salesforce", "group": "Custom", "description": "x",
        "role": "Consultant", "level_1_hours": 1, "level_2_hours": 1, "level_3_hours": 1})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "UNKNOWN_PLATFORM"
    # a worksheet import can still leave a raw Platform on a line; the scout counts it and goes on
    conn.execute(
        """INSERT INTO estimate.estimate_line (revision_id, line_no, line_kind, si_id, snap_platform, snap_group, snap_template_name,
                                              snap_description, snap_role, snap_level_1_hours, snap_level_2_hours, snap_level_3_hours, selected_complexity, quantity)
           VALUES (%s, 1, 'CUSTOM', NULL, 'Salesforce', 'Custom', 'Raw import line', 'from a worksheet', 'Consultant', 1, 1, 1, 2, 1)""", (rev,))
    for i in range(5):
        custom(client, OWNERS[i], name=f"deal {i}")
    s = scout.run_scout(conn)
    assert s["skipped_unknown_platform"] == 1 and s["proposed"] == 1
    assert conn.execute("SELECT count(*) AS n FROM govern.scout_cluster WHERE platform_name = 'Salesforce'").fetchone()["n"] == 0


def test_descriptions_made_only_of_common_words_do_not_stop_the_run(client, conn, people):
    for i in range(5):
        custom(client, OWNERS[i], name=f"deal {i}", description="the same as the other", guidance=None)
    s = scout.run_scout(conn)
    (c,) = clusters(conn)
    # the stop list is dropped before giving up, so these five identical phrases still agree
    assert c["status"] in ("PROPOSED", "WATCHING") and s["clusters"] >= 1
    if c["status"] == "WATCHING":
        assert "comparable" in c["evidence"]["reason"]


def test_the_mode_prefers_a_stated_factor_over_a_blank_on_a_tie():
    assert scout._mode([None, None, "Fixed Estimate", "Fixed Estimate", "Objects"]) == "Fixed Estimate"
    assert scout._mode([None, None]) is None
    assert scout._mode([]) is None
    assert scout._mode(["Consultant", "Architect"]) == "Architect"


def test_a_line_alone_in_a_watching_cluster_carries_no_note(client, conn, people):
    est, rev, line = custom(client, OWNERS[0], name="alone")
    scout.run_scout(conn)
    assert client.get(f"/api/revisions/{rev}", headers=OWNERS[0]).json()["lines"][0]["scout"] is None


def test_an_exact_natural_key_already_published_is_the_item_whatever_the_wording(client, conn, people):
    existing = conn.execute("SELECT * FROM gsim.scope_item WHERE si_id = 'SI-FSC-013'").fetchone()
    for i in range(5):
        custom(client, OWNERS[i], name=f"deal {i}", template=existing["template_name"], group=existing["group_name"],
               description="Entirely different words about tickets and queues and routing to teams.", guidance=None)
    s = scout.run_scout(conn)
    (c,) = clusters(conn, existing["template_name"])
    assert c["status"] == "MATCHES_EXISTING" and c["matched_si_id"] == "SI-FSC-013" and s["proposed"] == 0
    assert c["evidence"]["existing_home"]["exact_natural_key"] == "SI-FSC-013"


def test_the_evidence_names_no_line_or_estimate_identifier(client, conn, people):
    for i in range(5):
        custom(client, OWNERS[i], name=f"deal {i}")
    scout.run_scout(conn)
    (c,) = clusters(conn)
    flat = json.dumps(c["evidence"])
    assert "medoid_line_id" not in flat
    lines = conn.execute("SELECT line_id::text AS l, estimate_id::text AS e FROM govern.scout_cluster_line WHERE cluster_id = %s", (c["cluster_id"],)).fetchall()
    assert not any(x["l"] in flat or x["e"] in flat for x in lines)


def test_publication_reaches_a_copy_in_a_newer_revision_and_a_published_cluster_keeps_its_record(client, conn, people, approved):
    built = [custom(client, OWNERS[i], name=f"deal {i}") for i in range(5)]
    scout.run_scout(conn)
    (cand,) = candidates(conn)
    # between the scan and publication the first estimate moves on: a new
    # revision copies the line (still custom); the scanned line is now frozen
    est0, rev0, line0 = built[0]
    client.post(f"/api/revisions/{rev0}/calculate", headers=OWNERS[0])
    rev0b = client.post(f"/api/estimates/{est0}/revisions", headers=OWNERS[0], json={}).json()["revision_id"]
    client.post(f"/api/candidates/{cand['candidate_id']}/review", headers=STEWARD, json={"decision": "APPROVE"})
    si = client.post(f"/api/candidates/{cand['candidate_id']}/publish", headers=STEWARD).json()["si_id"]
    assert conn.execute("SELECT si_id FROM estimate.estimate_line WHERE line_id = %s", (line0["line_id"],)).fetchone()["si_id"] is None   # frozen
    assert conn.execute("SELECT si_id FROM estimate.estimate_line WHERE revision_id = %s", (rev0b,)).fetchone()["si_id"] == si          # the copy
    (c,) = clusters(conn)
    assert c["status"] == "PUBLISHED" and c["evidence"]["member_lines_linked"] == 5
    # the frozen original is not in any estimate's latest revision, so the next
    # run sees no custom line for this key; the founding record stands as it was
    scout.run_scout(conn)
    (c2,) = clusters(conn)
    assert c2["status"] == "PUBLISHED" and c2["estimates_count"] == 5 and c2["lines_count"] == 5
    assert c2["evidence"]["member_lines_linked"] == 5
    assert conn.execute("SELECT count(*) AS n FROM govern.scout_cluster_line WHERE cluster_id = %s", (c2["cluster_id"],)).fetchone()["n"] == 5
    # a sixth estimate typing the key again after publication is counted beside the record, not into it
    custom(client, OWNERS[5], name="late deal")
    scout.run_scout(conn)
    (c3,) = clusters(conn)
    assert c3["status"] == "PUBLISHED" and c3["estimates_count"] == 5 and c3["evidence"]["custom_lines_remaining"] == 1


def test_publication_of_a_scouted_candidate_records_its_inherited_bridges_and_skips_a_divergent_line(client, conn, people, approved):
    # the Group is one with APPROVED bridges, so inherited_l4_rows must be the bridge count, not a lines count
    group = conn.execute(
        """SELECT g.group_name, count(*) AS n FROM mapping.group_l4_link g
            JOIN capref.capability_release r ON r.release_id = g.release_id AND r.is_current
           WHERE g.platform_name = %s AND g.mapping_status = 'APPROVED' GROUP BY g.group_name ORDER BY n DESC LIMIT 1""", (PLATFORM,)).fetchone()
    built = [custom(client, OWNERS[i], name=f"deal {i}", group=group["group_name"], template="Bridged Scouted Thing") for i in range(5)]
    # a sixth line in the first estimate, same key, unrelated text: held out as divergent
    est0, rev0, _ = built[0]
    client.post(f"/api/revisions/{rev0}/lines/custom", headers=OWNERS[0], json={
        "template_name": "Bridged Scouted Thing", "platform": PLATFORM, "group": group["group_name"],
        "description": UNRELATED[0], "role": "Consultant", "level_1_hours": 1, "level_2_hours": 1, "level_3_hours": 1})
    scout.run_scout(conn)
    (c,) = clusters(conn, "Bridged Scouted Thing")
    assert c["status"] == "PROPOSED" and c["evidence"]["semantic"]["diverging_lines"] == 1
    (cand,) = candidates(conn)
    client.post(f"/api/candidates/{cand['candidate_id']}/review", headers=STEWARD, json={"decision": "APPROVE"})
    out = client.post(f"/api/candidates/{cand['candidate_id']}/publish", headers=STEWARD).json()
    assert out["inherited_l4_rows"] == group["n"] and out["classified_no_capability"] is False
    linked = conn.execute("SELECT count(*) AS n FROM estimate.estimate_line WHERE si_id = %s", (out["si_id"],)).fetchone()["n"]
    assert linked == 5                       # the five agreeing lines; the divergent one in the same revision stays custom
    assert conn.execute(
        "SELECT count(*) AS n FROM estimate.estimate_line WHERE revision_id = %s AND si_id IS NULL AND line_kind = 'CUSTOM'", (rev0,)).fetchone()["n"] == 1
