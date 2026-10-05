"""Who sees an estimate (product owner, 2026-09-30; PLAN.md §28).

  * The person who built an estimate sees it, in My estimates and by address.
  * Nobody else sees it in the workspace: not another estimator, not an
    Administrator, and not the workspace owner either. My estimates is always
    your own.
  * The workspace owner (ESTIMATOR_OWNER_EMAIL) reads everyone's, in the Admin
    Console and only there: the list, one estimate in full, the files, the
    export links, and the query runner that can read the estimate schema.
  * Reading is all the owner does there. Changing an estimate stays its
    builder's alone (§19.7).

Until v1.23.0 every Administrator read everyone's estimates — the "All
estimates" switch on My estimates, the console's list, opening one by address,
and exporting it. Each of those is asserted closed below, one surface at a time,
so a regression names the door that reopened.
"""
import pytest

from conftest import TESTER, grant, make_estimate

OWNER_EMAIL = "owner@zennify.com"
OWNER = {"X-Dev-User": OWNER_EMAIL}
ADMIN = {"X-Dev-User": "plain.admin@zennify.com"}      # an Administrator who is not the owner
OTHER = {"X-Dev-User": "other.estimator@zennify.com"}  # signed in, no role


@pytest.fixture
def owned(monkeypatch):
    monkeypatch.setenv("ESTIMATOR_OWNER_EMAIL", OWNER_EMAIL)
    return OWNER


@pytest.fixture
def admin(conn):
    grant(conn, "plain.admin@zennify.com", "GSIM_STEWARD", "ADMIN")
    return ADMIN


def _testers_estimate(client, name="Somebody else's deal"):
    """TESTER's estimate with a library line and a custom line, calculated and
    exported — everything a reader could reach."""
    est, rev = make_estimate(client, name=name, client_name="Their client")
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-037"})
    custom = client.post(f"/api/revisions/{rev}/lines/custom", headers=TESTER, json={
        "template_name": "Their Private Widget", "platform": "Data Cloud", "group": "Data Cloud Setup",
        "description": "only its builder should read this", "role": "Consultant",
        "level_1_hours": 1, "level_2_hours": 2, "level_3_hours": 3,
    }).json()
    assert client.post(f"/api/revisions/{rev}/calculate", headers=TESTER).status_code == 200
    export = client.post(f"/api/revisions/{rev}/export", headers=TESTER)
    assert export.status_code in (200, 201), export.text
    return est, rev, custom["line_id"], export.json()


def _ids(listing):
    return {e["estimate_id"] for e in listing["estimates"]}


# ---- the builder -------------------------------------------------------------------

def test_the_builder_sees_their_own_everywhere_in_the_workspace(client, conn, writer, approved):
    est, rev, _, export = _testers_estimate(client)
    assert est in _ids(client.get("/api/estimates", headers=TESTER).json())
    assert client.get(f"/api/estimates/{est}", headers=TESTER).status_code == 200
    assert client.get(f"/api/revisions/{rev}", headers=TESTER).status_code == 200
    assert client.get(export["download_url"], headers=TESTER).status_code == 200


def test_another_estimator_sees_none_of_it(client, conn, writer, approved):
    est, rev, _, export = _testers_estimate(client)
    grant(conn, "other.estimator@zennify.com")
    assert est not in _ids(client.get("/api/estimates", headers=OTHER).json())
    for r in (client.get(f"/api/estimates/{est}", headers=OTHER),
              client.get(f"/api/revisions/{rev}", headers=OTHER),
              client.get(export["download_url"], headers=OTHER)):
        assert r.status_code == 403, (r.request.url, r.text)


# ---- an Administrator who is not the owner -----------------------------------------

def test_an_administrator_does_not_see_another_persons_estimate_in_the_workspace(client, conn, writer, admin, approved):
    est, rev, _, export = _testers_estimate(client)
    mine = client.get("/api/estimates", headers=admin)
    assert mine.status_code == 200 and est not in _ids(mine.json())
    refused = [
        client.get("/api/estimates", headers=admin, params={"scope": "all"}),   # the old "All estimates" switch
        client.get(f"/api/estimates/{est}", headers=admin),                      # by address
        client.get(f"/api/revisions/{rev}", headers=admin),
        client.post(f"/api/revisions/{rev}/validate", headers=admin),            # validate reads every line
        client.post(f"/api/revisions/{rev}/export", headers=admin),              # a fresh workbook
        client.get(export["download_url"], headers=admin),                       # the builder's own link
    ]
    for r in refused:
        assert r.status_code == 403, (r.request.method, r.request.url, r.text)
        assert r.json()["detail"]["code"] == "FORBIDDEN"


def test_an_administrator_cannot_promote_another_persons_custom_line(client, conn, writer, admin, approved):
    """Promoting copies the line's name, description and hours into the library
    queue, so it is reading the line. It used to check the role alone."""
    _, _, line_id, _ = _testers_estimate(client)
    r = client.post(f"/api/lines/{line_id}/promote", headers=admin, json={})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "FORBIDDEN", r.text
    assert conn.execute(
        "SELECT count(*) AS n FROM govern.scope_item_candidate WHERE origin_line_id = %s",
        (line_id,)).fetchone()["n"] == 0


def test_an_administrator_cannot_open_the_owners_console_screens(client, conn, writer, admin, owned, approved):
    est, _, _, export = _testers_estimate(client)
    refused = [
        client.get("/api/admin/estimates", headers=admin),
        client.get(f"/api/admin/estimates/{est}", headers=admin),
        client.get("/api/admin/files/exports", headers=admin),
        client.get("/api/admin/files/imports", headers=admin),
        client.post(f"/api/admin/files/exports/{export['export_id']}/link", headers=admin),
    ]
    for r in refused:
        assert r.status_code == 403, (r.request.method, r.request.url, r.text)
        assert r.json()["detail"]["code"] == "OWNER_ONLY"
    # the rest of the console is still theirs, the query runner included
    # (PLAN.md §29) — test_an_administrator_queries_everything_but_estimates
    assert client.get("/api/admin/overview", headers=admin).status_code == 200
    assert client.get("/api/admin/database/console", headers=admin).status_code == 200


def test_without_an_owner_nobody_reads_everyones_estimates(client, conn, writer, admin, monkeypatch):
    """A deployment that names no owner has no one to hold this view. It stays
    closed rather than falling back to every Administrator."""
    monkeypatch.delenv("ESTIMATOR_OWNER_EMAIL", raising=False)
    assert client.get("/api/admin/estimates", headers=admin).status_code == 403


# ---- the workspace owner -------------------------------------------------------------

def test_the_owners_my_estimates_is_their_own(client, conn, writer, owned, approved):
    theirs, _, _, _ = _testers_estimate(client)
    own, own_rev = make_estimate(client, name="The owner's own deal", headers=owned)
    client.post(f"/api/revisions/{own_rev}/lines", headers=owned, json={"si_id": "SI-DC-037"})
    listed = _ids(client.get("/api/estimates", headers=owned).json())
    assert own in listed and theirs not in listed
    assert client.get("/api/estimates", headers=owned, params={"scope": "all"}).status_code == 403


def test_the_owner_does_not_open_someone_elses_estimate_in_the_workspace(client, conn, writer, owned, approved):
    """The owner reads everyone's in the Admin Console — never through the
    workspace, whose screens are for building and would offer edits."""
    est, rev, _, _ = _testers_estimate(client)
    for r in (client.get(f"/api/estimates/{est}", headers=owned),
              client.get(f"/api/revisions/{rev}", headers=owned)):
        assert r.status_code == 403, (r.request.url, r.text)


def test_the_owner_reads_everyones_estimates_in_the_console(client, conn, writer, owned, approved):
    est, rev, _, _ = _testers_estimate(client, name="Read by the owner")
    page = client.get("/api/admin/estimates", headers=owned, params={"q": "read by the owner"}).json()
    row = next(e for e in page["estimates"] if e["estimate_id"] == est)
    assert row["owner_user_id"] == "tester@zennify.com" and page["read_only"] is True

    one = client.get(f"/api/admin/estimates/{est}", headers=owned)
    assert one.status_code == 200, one.text
    body = one.json()
    assert body["read_only"] is True and body["owner_user_id"] == "tester@zennify.com"
    assert [r["revision_id"] for r in body["revisions"]] == [rev]
    assert float(body["revisions"][0]["scope_hours"]) == 18       # 16 h library + 2 h custom at Medium
    assert [(l["line_no"], l["si_id"]) for l in body["latest_lines"]] == [(1, "SI-DC-037"), (2, None)]
    # the read is on the record, against the owner, naming whose estimate it was
    audit = conn.execute(
        """SELECT actor, detail FROM audit.audit_event
            WHERE action = 'READ_ESTIMATE_AS_OWNER' AND entity_id = %s""", (est,)).fetchone()
    assert audit["actor"] == OWNER_EMAIL and audit["detail"]["owner"] == "tester@zennify.com"

    assert client.get("/api/admin/estimates/00000000-0000-0000-0000-000000000000",
                      headers=owned).status_code == 404


def test_the_owner_reads_the_files_and_can_use_a_reissued_link(client, conn, writer, owned, admin, approved):
    _, _, _, export = _testers_estimate(client)
    listed = client.get("/api/admin/files/exports", headers=owned).json()
    assert any(x["export_id"] == export["export_id"] for x in listed["exports"])
    link = client.post(f"/api/admin/files/exports/{export['export_id']}/link", headers=owned)
    assert link.status_code == 200, link.text
    assert client.get(link.json()["download_url"], headers=owned).status_code == 200
    # the link the owner minted is still no use to an Administrator who is not the owner
    assert client.get(link.json()["download_url"], headers=admin).status_code == 403
    assert client.get("/api/admin/files/imports", headers=owned).status_code == 200


def test_the_owner_can_run_the_query_console(client, owned):
    r = client.post("/api/admin/database/query", headers=owned, json={"statement": "SELECT 1 AS one"})
    assert r.status_code == 200, r.text
    assert r.json()["rows"] == [[1]]


# ---- the query console (product owner, 2026-10-05; PLAN.md §29) -----------------
# Every Administrator may query the database; one who is not the owner is not
# answered when the statement read estimate data. The database's own scan
# counters decide, so the shape of the statement does not matter. The console
# runs on its own connection, outside the test's transaction, so these tables
# may be empty to it: a scan of an empty table is still a scan, and still
# refused — which is the point, since `count(*)` alone is someone's data.

def _q(client, headers, statement):
    return client.post("/api/admin/database/query", headers=headers, json={"statement": statement})


def test_an_administrator_queries_everything_but_estimates(client, conn, admin, owned):
    ok = _q(client, admin, "SELECT count(*) AS n FROM gsim.scope_item")
    assert ok.status_code == 200, ok.text
    assert ok.json()["rows"] == [[387]]
    # the estimate schema's reference tables say nothing about anyone's estimate
    assert _q(client, admin, "SELECT rule_version FROM estimate.calculation_rule_version").status_code == 200


@pytest.mark.parametrize("statement", [
    "SELECT estimate_name, client_name FROM estimate.estimate",
    "SELECT count(*) FROM estimate.estimate_line",                                   # a count is data too
    "SELECT * FROM insight.v_training_line",                                         # through a view
    "SELECT si_id FROM gsim.scope_item s WHERE EXISTS (SELECT 1 FROM estimate.estimate_line l WHERE l.si_id = s.si_id)",
    "WITH e AS (SELECT * FROM estimate.estimate_revision) SELECT count(*) FROM e",
    "SELECT table_to_xml('estimate.estimate'::regclass, false, false, '')",          # a table named in a string
    "SELECT * FROM insight.estimate_event",                                          # who did what, per estimate
    "SELECT \"estimate_name\" FROM \"estimate\".\"estimate\"",                       # quoted identifiers
])
def test_an_administrator_is_not_answered_when_the_statement_read_estimates(client, conn, admin, owned, statement):
    r = _q(client, admin, statement)
    assert r.status_code == 403, r.text
    body = r.json()["detail"]
    assert body["code"] == "ESTIMATE_DATA" and body["tables"]
    assert "rows" not in r.json()


def test_a_failing_statement_that_read_estimates_does_not_answer_with_the_error(client, conn, admin, owned):
    """An error can carry a value — `estimate_name::int` answers with the name —
    so a statement that read estimate data and then failed is refused the same
    way, not answered with the database's words."""
    r = _q(client, admin, "SELECT 1 / ((SELECT count(*) FROM estimate.estimate) * 0)")
    assert r.status_code == 403 and r.json()["detail"]["code"] == "ESTIMATE_DATA", r.text
    assert "division" not in r.text
    # a failure that read nothing protected keeps its own words
    plain = _q(client, admin, "SELECT 1 / 0")
    assert plain.status_code == 400 and "division by zero" in plain.json()["detail"]["rule"]


def test_the_planner_statistics_are_not_available_to_an_administrator(client, conn, admin, owned):
    """pg_stats shows a column's most common values — estimate names among them —
    without reading the table, so the scan count never sees it."""
    for statement in ("SELECT * FROM pg_stats WHERE schemaname = 'estimate'",
                      'SELECT * FROM "pg_stats"', "SELECT * FROM pg_catalog.pg_stats_ext"):
        r = _q(client, admin, statement)
        assert r.status_code == 400 and r.json()["detail"]["code"] == "QUERY_REFUSED", (statement, r.text)
    assert _q(client, owned, "SELECT count(*) FROM pg_stats").status_code == 200


@pytest.mark.parametrize("statement", [
    "SELECT query_to_xml('sel' || 'ect 1', false, false, '')",
    'SELECT "query_to_xml"(\'select 1\', false, false, \'\')',
    "SELECT * FROM ts_stat('select to_tsvector(''x'')')",
])
def test_nobody_runs_a_string_as_sql(client, conn, owned, statement):
    """A statement built at run time is one no reading of the text can check.
    `query_to_xml('select set_con' || 'fig(''role'', ...)')` changed the role past
    the console's guard (reproduced 2026-10-05), so these are refused for the
    owner as well."""
    r = _q(client, owned, statement)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "QUERY_REFUSED", r.text


def test_a_statement_that_changed_its_role_is_not_answered(client, conn, owned, monkeypatch):
    """The backstop behind the guards: if the role is not the one the console
    set, whatever happened, the answer is withheld rather than reported."""
    from app.modules import console
    real = console._query_connection

    def escaped():
        c = real()
        c.execute("RESET ROLE")          # the tests connect as postgres
        c.commit()
        return c
    monkeypatch.setattr(console, "_query_connection", escaped)
    r = _q(client, owned, "SELECT 1")
    assert r.status_code == 400 and "changed the role" in r.json()["detail"]["rule"], r.text


def test_the_owner_is_answered_and_every_refusal_is_on_the_record(client, conn, admin, owned):
    assert _q(client, owned, "SELECT estimate_name FROM estimate.estimate").status_code == 200
    _q(client, admin, "SELECT estimate_name FROM estimate.estimate")
    row = conn.execute(
        """SELECT actor, detail FROM audit.audit_event
            WHERE action = 'DATABASE_QUERY' ORDER BY event_id DESC LIMIT 1""").fetchone()
    assert row["actor"] == "plain.admin@zennify.com" and row["detail"]["outcome"] == "ESTIMATE_DATA"


def test_the_owner_still_changes_nothing_that_is_not_theirs(client, conn, writer, owned, approved):
    """Reading everyone's is the owner's; changing one is still its builder's."""
    est, rev, line_id, _ = _testers_estimate(client)
    refused = [
        client.patch(f"/api/estimates/{est}", headers=owned, json={"estimate_name": "renamed by the owner"}),
        client.put(f"/api/revisions/{rev}/settings", headers=owned, json={"overall_size": "Large"}),
        client.post(f"/api/revisions/{rev}/lines", headers=owned, json={"si_id": "SI-DC-038"}),
        client.patch(f"/api/lines/{line_id}", headers=owned, json={"quantity": 9}),
        client.post(f"/api/estimates/{est}/archive", headers=owned),
        client.delete(f"/api/estimates/{est}", headers=owned),
        client.post(f"/api/lines/{line_id}/promote", headers=owned, json={}),
    ]
    for r in refused:
        assert r.status_code == 403, (r.request.method, r.request.url, r.text)
    # and the console has no write for an estimate at all
    assert client.post(f"/api/admin/estimates/{est}/archive", headers=owned).status_code in (404, 405)


# ---- the connector ----------------------------------------------------------------

def test_the_connector_offers_no_way_to_ask_for_everyones_estimates():
    from app.mcp.tools import CATALOGUE
    (tool,) = [t for t in CATALOGUE if t.name == "list_estimates"]
    assert "scope" not in tool.properties
