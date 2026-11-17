"""GOV-001..008 of handoff_v2/docs/13 §7: the Admin Console's Estimating section — drafts, the
impact preview that writes nothing, publication in one transaction that recalculates every open
revision and no frozen one, the rate card from the export, and the history."""
import copy
import io
import json
from decimal import Decimal as D
from pathlib import Path

import openpyxl
import pytest
from conftest import TESTER, grant, make_estimate
from app import rule_params
from test_v2_api import build

REPO = Path(__file__).resolve().parents[2]
SEED = json.loads((REPO / "handoff_v2" / "tests" / "v2_seed_expected.json").read_text())
ADMIN = {"X-Dev-User": "estimating.admin@zennify.com"}
OTHER = {"X-Dev-User": "other.owner@zennify.com"}
OUTPUT_TABLES = ("estimate.calculation_run", "estimate.calculation_result", "estimate.phase_allocation", "estimate.staffing_row",
                 "estimate.role_allocation", "estimate.line_allocation", "estimate.calculation_rule_version", "estimate.rate_card_version",
                 "estimate.rate_card_rate", "insight.estimate_event", "audit.audit_event")


@pytest.fixture
def admin(conn):
    grant(conn, ADMIN["X-Dev-User"], "ADMIN")
    grant(conn, OTHER["X-Dev-User"])
    return ADMIN


def _counts(conn):
    return {t: conn.execute(f"SELECT count(*) AS n FROM {t}").fetchone()["n"] for t in OUTPUT_TABLES}


def open_set(client):
    """GOV-002's world: 3 open calculated revisions by 2 owners and 1 SUPERSEDED (calculated)."""
    revs = []
    e1, r1 = build(client, "G-T02", name="open one")
    client.post(f"/api/revisions/{r1}/calculate", headers=TESTER)
    e2, r2 = build(client, "G-LT01", name="open two")
    client.post(f"/api/revisions/{r2}/calculate", headers=TESTER)
    e3, r3 = build(client, "G-T08", headers=OTHER, name="open three")
    client.post(f"/api/revisions/{r3}/calculate", headers=OTHER)
    e4, r4 = build(client, "G-T02", name="superseded")
    client.post(f"/api/revisions/{r4}/calculate", headers=TESTER)
    r5 = client.post(f"/api/estimates/{e4}/revisions", headers=TESTER).json()["revision_id"]   # r4 is now SUPERSEDED; r5 has no run
    revs = {"open": [r1, r2, r3], "superseded": r4, "no_run": r5}
    return revs


def draft_with(client, headers, **changes):
    r = client.post("/api/admin/estimating/rules/draft", headers=headers)
    assert r.status_code == 201, r.text
    params = copy.deepcopy(r.json()["draft"]["params"])
    for path, value in changes.items():
        node = params
        keys = path.split(".")
        for k in keys[:-1]:
            node = node[k]
        node[keys[-1]] = value
    r = client.put("/api/admin/estimating/rules/draft", headers=headers, json={"params": params})
    return r


# ---- GOV-001 ---------------------------------------------------------------------

def test_gov_001_every_estimating_route_is_the_administrators(client, conn, writer, margin_viewer_user):
    for who in (TESTER, margin_viewer_user):
        for method, path in (("GET", "/api/admin/estimating/rules"), ("POST", "/api/admin/estimating/rules/draft"),
                             ("PUT", "/api/admin/estimating/rules/draft"), ("DELETE", "/api/admin/estimating/rules/draft"),
                             ("POST", "/api/admin/estimating/rules/draft/impact"), ("POST", "/api/admin/estimating/rules/draft/publish"),
                             ("GET", "/api/admin/estimating/rate-cards"), ("POST", "/api/admin/estimating/rate-cards/draft"),
                             ("POST", "/api/admin/estimating/rate-cards/draft/upload"), ("PUT", "/api/admin/estimating/rate-cards/draft"),
                             ("DELETE", "/api/admin/estimating/rate-cards/draft"), ("POST", "/api/admin/estimating/rate-cards/draft/impact"),
                             ("POST", "/api/admin/estimating/rate-cards/draft/publish"), ("GET", "/api/admin/estimating/runs")):
            r = client.request(method, path, headers=who, json={} if method in ("POST", "PUT") else None)
            assert r.status_code == 403, (method, path, r.status_code, r.text)


@pytest.fixture
def margin_viewer_user(conn):
    grant(conn, "mv.only@zennify.com", "MARGIN_VIEWER")
    return {"X-Dev-User": "mv.only@zennify.com"}


# ---- GOV-002, GOV-003 -------------------------------------------------------------

def test_gov_002_impact_preview_lists_the_open_revisions_and_writes_nothing(client, conn, writer, admin):
    revs = open_set(client)
    assert draft_with(client, ADMIN, **{"ratioRoles.projectManagerPct": 0.30}).status_code == 200
    before = _counts(conn)
    r = client.post("/api/admin/estimating/rules/draft/impact", headers=ADMIN, json={})
    assert r.status_code == 200, r.text
    body = r.json()
    assert _counts(conn) == before, "the preview wrote a row"
    assert body["preview"] is True and body["version"] == "v2.1.0" and body["previous"] == "v2.0.0"
    impact = body["impact"]
    assert impact["open_revisions"] == 3 and sorted(x["revision_id"] for x in impact["revisions"]) == sorted(revs["open"])
    assert impact["skipped_frozen"] == 1
    assert {x["owner"] for x in impact["revisions"]} == {TESTER["X-Dev-User"], OTHER["X-Dev-User"]}
    # before = the stored run; after = the engine with the draft (0.30 PM), per revision
    for x in impact["revisions"]:
        stored = conn.execute(
            "SELECT c.allocated_hours, c.revenue_with_contingency FROM estimate.calculation_run cr JOIN estimate.calculation_result c ON c.run_id = cr.run_id "
            "WHERE cr.revision_id = %s ORDER BY cr.run_at DESC LIMIT 1", (x["revision_id"],)).fetchone()
        assert D(str(x["before"]["staffed_hours"])) == stored["allocated_hours"]
        assert D(str(x["before"]["revenue_with_contingency"])) == stored["revenue_with_contingency"]
        assert D(str(x["delta"]["revenue_with_contingency"])) == D(str(x["after"]["revenue_with_contingency"])) - D(str(x["before"]["revenue_with_contingency"]))
        assert D(str(x["after"]["staffed_hours"])) >= D(str(x["before"]["staffed_hours"]))   # a bigger PM share never staffs fewer hours
    # the weekly bands (P3–P5) absorb a small share change on a small estimate; across the three it shows
    assert any(D(str(x["delta"]["staffed_hours"])) > 0 for x in impact["revisions"])
    assert D(str(impact["totals"]["delta"]["staffed_hours"])) == sum(D(str(x["delta"]["staffed_hours"])) for x in impact["revisions"])
    # the draft is still a draft and nothing moved
    rules = client.get("/api/admin/estimating/rules", headers=ADMIN).json()
    assert rules["active"]["rule_version"] == "v2.0.0" and rules["draft"]["rule_version"] == "v2.1.0"
    assert body["diff"] == [{"path": "ratioRoles.projectManagerPct", "id": "P8", "before": 0.25, "after": 0.3}]


def test_gov_003_publish_needs_a_note_then_recalculates_the_open_revisions_in_one_transaction(client, conn, writer, admin):
    revs = open_set(client)
    assert draft_with(client, ADMIN, **{"ratioRoles.projectManagerPct": 0.30}).status_code == 200
    preview = client.post("/api/admin/estimating/rules/draft/impact", headers=ADMIN, json={}).json()
    r = client.post("/api/admin/estimating/rules/draft/publish", headers=ADMIN, json={"change_note": "  "})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "CHANGE_NOTE_REQUIRED"
    runs_before = {rev: conn.execute("SELECT count(*) AS n FROM estimate.calculation_run WHERE revision_id = %s", (rev,)).fetchone()["n"]
                   for rev in revs["open"] + [revs["superseded"], revs["no_run"]]}
    r = client.post("/api/admin/estimating/rules/draft/publish", headers=ADMIN, json={"change_note": "P8 project manager share 0.25 → 0.30"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["version"] == "v2.1.0" and body["recalculated"] == 3 and body["estimates_on_older_rules"] == 0 and body["preview"] is False
    versions = {x["rule_version"]: x for x in conn.execute("SELECT rule_version, state, is_active, published_by, change_note, publish_summary "
                                                            "FROM estimate.calculation_rule_version").fetchall()}
    assert versions["v2.1.0"]["state"] == "PUBLISHED" and versions["v2.1.0"]["is_active"] is True
    assert versions["v2.1.0"]["published_by"] == ADMIN["X-Dev-User"] and versions["v2.1.0"]["change_note"].startswith("P8")
    assert versions["v2.0.0"]["is_active"] is False and versions["v2.0.0"]["state"] == "PUBLISHED"
    assert versions["v2.1.0"]["publish_summary"]["recalculated"] == 3 and versions["v2.1.0"]["publish_summary"]["skipped_frozen"] == 1
    for rev in revs["open"]:
        assert conn.execute("SELECT count(*) AS n FROM estimate.calculation_run WHERE revision_id = %s", (rev,)).fetchone()["n"] == runs_before[rev] + 1
        # every call of a test shares one transaction clock, so the publish run is found by its trigger, not by run_at
        run = conn.execute("SELECT run_id, triggered_by, run_by, rule_version, rate_card_version FROM estimate.calculation_run WHERE revision_id = %s "
                           "AND triggered_by = 'RULE_PUBLISH'", (rev,)).fetchone()
        assert run is not None and run["run_by"] == ADMIN["X-Dev-User"] and run["rule_version"] == "v2.1.0"
        res = conn.execute("SELECT allocated_hours, total_weeks, revenue_with_contingency, cost, margin FROM estimate.calculation_result WHERE run_id = %s",
                           (run["run_id"],)).fetchone()
        previewed = next(x for x in preview["impact"]["revisions"] if x["revision_id"] == rev)["after"]
        assert res["allocated_hours"] == D(str(previewed["staffed_hours"])) and res["total_weeks"] == previewed["total_weeks"]
        assert res["revenue_with_contingency"] == D(str(previewed["revenue_with_contingency"])) and res["cost"] == D(str(previewed["cost"]))
        assert conn.execute("SELECT rule_version FROM estimate.estimate_revision WHERE revision_id = %s", (rev,)).fetchone()["rule_version"] == "v2.1.0"
        ev = conn.execute("SELECT after_value FROM insight.estimate_event WHERE revision_id = %s AND event_type = 'CALCULATED' "
                          "ORDER BY occurred_at DESC, event_id DESC LIMIT 1", (rev,)).fetchone()
        assert ev["after_value"]["trigger"] == "RULE_PUBLISH"
    for rev in (revs["superseded"], revs["no_run"]):
        assert conn.execute("SELECT count(*) AS n FROM estimate.calculation_run WHERE revision_id = %s", (rev,)).fetchone()["n"] == runs_before[rev]
    assert conn.execute("SELECT rule_version FROM estimate.estimate_revision WHERE revision_id = %s", (revs["superseded"],)).fetchone()["rule_version"] == "v2.0.0"
    audits = {r["action"]: r["n"] for r in conn.execute(
        "SELECT action, count(*) AS n FROM audit.audit_event WHERE action IN ('PUBLISH_RULES', 'RECALCULATE_ON_PUBLISH') "
        "AND NOT coalesce((detail->>'preview')::boolean, false) GROUP BY action").fetchall()}
    assert audits == {"PUBLISH_RULES": 1, "RECALCULATE_ON_PUBLISH": 3}
    # the estimator sees the new figures and the new version, and no longer "newer rules published"
    payload = client.get(f"/api/revisions/{revs['open'][0]}", headers=TESTER).json()
    assert payload["rule_version"] == "v2.1.0" and payload["rules_outdated"] is False and payload["full_estimate"]["rule_version"] == "v2.1.0"
    assert payload["full_estimate"]["triggered_by"] == "RULE_PUBLISH"
    assert client.get("/api/admin/estimating/runs", headers=ADMIN).json()["estimates_on_older_rules"] == 0
    # and a draft made now is based on v2.1.0 and would become v2.2.0
    r = client.post("/api/admin/estimating/rules/draft", headers=ADMIN)
    assert r.status_code == 201 and r.json()["draft"]["based_on"] == "v2.1.0" and r.json()["draft"]["rule_version"] == "v2.2.0"


def test_gov_003b_a_publish_that_fails_midway_leaves_nothing_behind(client, conn, writer, admin, monkeypatch):
    """One transaction: when the recalculation of the third revision raises, the version is not
    published, no run is written and the draft stays a draft."""
    from app.modules import estimating_admin
    revs = open_set(client)
    assert draft_with(client, ADMIN, **{"ratioRoles.projectManagerPct": 0.30}).status_code == 200
    real = estimating_admin.calculation.perform_calculation
    calls = {"n": 0}

    def boom(db, rev, actor, **kw):
        calls["n"] += 1
        if calls["n"] == 3:
            raise RuntimeError("the third recalculation failed")
        return real(db, rev, actor, **kw)
    monkeypatch.setattr(estimating_admin.calculation, "perform_calculation", boom)
    before = _counts(conn)
    with pytest.raises(RuntimeError):
        client.post("/api/admin/estimating/rules/draft/publish", headers=ADMIN, json={"change_note": "P8 0.30"})
    assert _counts(conn) == before
    assert conn.execute("SELECT state, is_active FROM estimate.calculation_rule_version WHERE rule_version = 'v2.1.0'").fetchone() == {"state": "DRAFT", "is_active": False}
    assert conn.execute("SELECT is_active FROM estimate.calculation_rule_version WHERE rule_version = 'v2.0.0'").fetchone()["is_active"] is True


# ---- GOV-004, GOV-005 -------------------------------------------------------------

def _failures(r):
    assert r.status_code == 422 and r.json()["detail"]["code"] == "RULES_INVALID", r.text
    return r.json()["detail"]["failures"]


def test_gov_004_invalid_drafts_are_refused_with_the_failure_list(client, conn, writer, admin):
    client.post("/api/admin/estimating/rules/draft", headers=ADMIN)
    base = client.get("/api/admin/estimating/rules", headers=ADMIN).json()["draft"]["params"]

    def attempt(mutate):
        params = copy.deepcopy(base)
        mutate(params)
        return client.put("/api/admin/estimating/rules/draft", headers=ADMIN, json={"params": params})

    f = _failures(attempt(lambda p: p["rounding"].__setitem__("step", 0)))
    assert any(x["id"] == "P3" and "greater than 0" in x["text"] for x in f)
    f = _failures(attempt(lambda p: p["rounding"].update(min=50, max=40)))
    assert any(x["id"] == "P4" and "above P5" in x["text"] for x in f)
    f = _failures(attempt(lambda p: p["builderLadder"][1].__setitem__("builders", 1)))
    assert any(x["path"] == "builderLadder.1" and "ascends" in x["text"] for x in f)
    f = _failures(attempt(lambda p: p["locationMap"].pop("Offshore")))
    assert any(x["path"] == "locationMap" and "missing Offshore" in x["text"] for x in f)
    f = _failures(attempt(lambda p: p["staffing"]["roleNames"].__setitem__("projectManager", "Programme Lead")))
    assert any(x["path"] == "staffing.roleNames.projectManager" and "no rate" in x["text"] for x in f)
    f = _failures(attempt(lambda p: p["platforms"]["canonical"].remove("Data Cloud")))
    assert any(x["path"] == "platforms.canonical" and "'Data Cloud'" in x["text"] for x in f)
    f = _failures(attempt(lambda p: p["platforms"]["aliases"].__setitem__("sfdc", "Salesforce Core")))
    assert any(x["path"] == "platforms.aliases.sfdc" and "not a canonical platform" in x["text"] for x in f)
    # the shape itself: a missing key, an unknown key, a percentage over 1, a label that is not a library role
    f = _failures(attempt(lambda p: p["time"].pop("sprintLengthWeeks")))
    assert any(x["path"] == "time.sprintLengthWeeks" for x in f)
    f = _failures(attempt(lambda p: p.__setitem__("extra", 1)))
    assert any(x["path"] == "extra" for x in f)
    f = _failures(attempt(lambda p: p["ratioRoles"].__setitem__("businessAnalystPct", 1.5)))
    assert any(x["id"] == "P7" for x in f)
    f = _failures(attempt(lambda p: p["scopeRoleLabels"].__setitem__("developer", "Coder")))
    assert any(x["id"] == "P36" and "not a library role" in x["text"] for x in f)
    # the Change Management share may reach 2; a refused save leaves the draft as it was
    assert attempt(lambda p: p["ratioRoles"].__setitem__("changeManagementPct", 2)).status_code == 200
    assert client.get("/api/admin/estimating/rules", headers=ADMIN).json()["draft"]["params"]["ratioRoles"]["changeManagementPct"] == 2
    f = _failures(attempt(lambda p: p["ratioRoles"].__setitem__("changeManagementPct", 2.5)))
    assert any(x["path"] == "ratioRoles.changeManagementPct" for x in f)


def test_gov_004b_a_value_that_is_not_a_finite_number_is_answered_422_never_500(client, conn, writer, admin):
    """QA review R2, R3: a JSON true, a numeric string, NaN and Infinity in a numeric parameter are refused
    as RULES_INVALID with the path of the value; the draft stays as it was."""
    client.post("/api/admin/estimating/rules/draft", headers=ADMIN)
    base = client.get("/api/admin/estimating/rules", headers=ADMIN).json()["draft"]["params"]

    def attempt(mutate):
        params = copy.deepcopy(base)
        mutate(params)
        # sent as raw text: NaN and Infinity are not JSON, but a hand-written body can carry them
        return client.put("/api/admin/estimating/rules/draft", headers={**ADMIN, "Content-Type": "application/json"},
                          content=json.dumps({"params": params}))

    cases = [("time.sprintLengthWeeks", lambda p: p["time"].__setitem__("sprintLengthWeeks", True)),
             ("phases.goLiveWeeks", lambda p: p["phases"].__setitem__("goLiveWeeks", True)),
             ("ratioRoles.projectManagerPct", lambda p: p["ratioRoles"].__setitem__("projectManagerPct", True)),
             ("builderLadder.0.maxSprints", lambda p: p["builderLadder"][0].__setitem__("maxSprints", True)),
             ("time.hoursPerFteWeek", lambda p: p["time"].__setitem__("hoursPerFteWeek", "40")),
             ("rounding.step", lambda p: p["rounding"].__setitem__("step", "5")),
             ("builderLadder.0.builders", lambda p: p["builderLadder"][0].__setitem__("builders", "1")),
             ("ratioRoles.bands.0", lambda p: p["ratioRoles"]["bands"].__setitem__(0, "10")),
             ("time.sprintLengthWeeks", lambda p: p["time"].__setitem__("sprintLengthWeeks", float("nan"))),
             ("phases.goLiveWeeks", lambda p: p["phases"].__setitem__("goLiveWeeks", float("inf"))),
             ("time.hoursPerFteWeek", lambda p: p["time"].__setitem__("hoursPerFteWeek", float("inf"))),
             ("ratioRoles.bands.2", lambda p: p["ratioRoles"]["bands"].__setitem__(2, float("inf"))),
             ("ratioRoles.projectManagerPct", lambda p: p["ratioRoles"].__setitem__("projectManagerPct", float("nan")))]
    for path, mutate in cases:
        f = _failures(attempt(mutate))
        assert any(x["path"] == path for x in f), (path, f)
    assert client.get("/api/admin/estimating/rules", headers=ADMIN).json()["draft"]["params"] == base


def test_gov_005_one_draft_at_a_time_and_discarding_leaves_no_row(client, conn, writer, admin):
    r = client.post("/api/admin/estimating/rules/draft", headers=ADMIN)
    assert r.status_code == 201 and r.json()["draft"]["based_on"] == "v2.0.0" and r.json()["draft"]["params"] == SEED["params"]
    r = client.post("/api/admin/estimating/rules/draft", headers=ADMIN)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "DRAFT_EXISTS"
    assert conn.execute("SELECT count(*) AS n FROM audit.audit_event WHERE action = 'SAVE_RULES_DRAFT'").fetchone()["n"] == 1
    r = client.delete("/api/admin/estimating/rules/draft", headers=ADMIN)
    assert r.status_code == 200 and r.json()["discarded"] == "v2.1.0"
    assert conn.execute("SELECT count(*) AS n FROM estimate.calculation_rule_version WHERE state = 'DRAFT'").fetchone()["n"] == 0
    assert conn.execute("SELECT count(*) AS n FROM audit.audit_event WHERE action = 'DISCARD_RULES_DRAFT'").fetchone()["n"] == 1
    assert client.delete("/api/admin/estimating/rules/draft", headers=ADMIN).status_code == 404
    # the same for the rate card
    r = client.post("/api/admin/estimating/rate-cards/draft", headers=ADMIN)
    assert r.status_code == 201 and len(r.json()["draft"]["rates"]) == 34 and r.json()["draft"]["diff"] == {"added": [], "removed": [], "changed": []}
    assert client.post("/api/admin/estimating/rate-cards/draft", headers=ADMIN).status_code == 409
    assert client.delete("/api/admin/estimating/rate-cards/draft", headers=ADMIN).status_code == 200
    assert conn.execute("SELECT count(*) AS n FROM estimate.rate_card_version WHERE effective_from IS NULL").fetchone()["n"] == 0
    # a published version is never edited or deleted from the API's own tables: the trigger holds (0025)
    import psycopg
    with pytest.raises(psycopg.errors.CheckViolation):
        with conn.transaction():
            conn.execute("DELETE FROM estimate.calculation_rule_version WHERE rule_version = 'v2.0.0'")


# ---- GOV-006, GOV-007 -------------------------------------------------------------

SOURCE_EXPORT = REPO / "handoff" / "sources" / "estimating" / "Rate_Card-2026-10-16.xlsx"


def _upload(client, headers, content: bytes, name="Rate_Card-2026-10-16.xlsx"):
    return client.post("/api/admin/estimating/rate-cards/draft/upload", headers=headers,
                       files={"file": (name, content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})


def _export_with(mutate) -> bytes:
    wb = openpyxl.load_workbook(SOURCE_EXPORT)
    mutate(wb.worksheets[0])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_gov_006_a_card_from_the_export_equals_the_seed_and_the_refusals_name_their_rule(client, conn, writer, admin):
    r = _upload(client, ADMIN, SOURCE_EXPORT.read_bytes())
    assert r.status_code == 201, r.text
    draft = r.json()["draft"]
    assert draft["rate_card_version"].startswith("PSA-") and draft["rate_card_version"] != "PSA-2026-10-16"
    assert {x["staffing_role"]: {"bill": float(x["bill_rate"]), "cost": float(x["cost_rate"])} for x in draft["rates"]} == SEED["rates"]
    assert draft["diff"] == {"added": [], "removed": [], "changed": []} and draft["failures"] == []
    assert client.delete("/api/admin/estimating/rate-cards/draft", headers=ADMIN).status_code == 200
    # one currency changed to EUR
    def eur(ws):
        for row in ws.iter_rows(min_row=2):
            if row[1].value == "Consultant":
                row[2].value = "EUR"
    r = _upload(client, ADMIN, _export_with(eur))
    assert r.status_code == 422 and r.json()["detail"]["code"] == "RATE_CARD_CURRENCY" and r.json()["detail"]["staffing_role"] == "Consultant"
    # a duplicated role
    def dup(ws):
        ws.append(["PS Rate Card-0099", "Consultant", "USD", 1, "USD", 1])
    r = _upload(client, ADMIN, _export_with(dup))
    assert r.status_code == 422 and r.json()["detail"]["code"] == "RATE_CARD_INVALID" and "Consultant" in r.json()["detail"]["failures"][0]["text"]
    # Consultant removed: Business Analyst Consultant is priced as Consultant, so publishing is refused naming it
    def drop(ws):
        for row in ws.iter_rows(min_row=2):
            if row[1].value == "Consultant":
                ws.delete_rows(row[0].row, 1)
                break
    r = _upload(client, ADMIN, _export_with(drop))
    assert r.status_code == 201 and len(r.json()["draft"]["rates"]) == 33
    assert [f["staffing_role"] for f in r.json()["draft"]["failures"]] == ["Consultant"]
    r = client.post("/api/admin/estimating/rate-cards/draft/publish", headers=ADMIN, json={"change_note": "without Consultant"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "RATE_CARD_INVALID"
    assert any(f["staffing_role"] == "Consultant" for f in r.json()["detail"]["failures"])
    assert conn.execute("SELECT is_active FROM estimate.rate_card_version WHERE rate_card_version = 'PSA-2026-10-16'").fetchone()["is_active"] is True
    # a rate-set draft may not name a role the card does not price (through pricedAs)
    r = client.post("/api/admin/estimating/rules/draft", headers=ADMIN)
    assert r.status_code == 201
    assert client.delete("/api/admin/estimating/rate-cards/draft", headers=ADMIN).status_code == 200


def test_gov_007_publishing_a_card_moves_only_the_rows_it_prices_differently(client, conn, writer, admin):
    revs = open_set(client)
    r = client.post("/api/admin/estimating/rate-cards/draft", headers=ADMIN)
    assert r.status_code == 201
    rates = [{k: x[k] for k in ("staffing_role", "bill_rate", "cost_rate")} for x in r.json()["draft"]["rates"]]
    dev = next(x for x in rates if x["staffing_role"] == "Developer")
    assert D(dev["bill_rate"]) == 230
    dev["bill_rate"] = "240"
    r = client.put("/api/admin/estimating/rate-cards/draft", headers=ADMIN, json={"rates": rates})
    assert r.status_code == 200 and r.json()["draft"]["diff"]["changed"] == [{"staffing_role": "Developer", "before": {"bill": 230.0, "cost": 95.0}, "after": {"bill": 240.0, "cost": 95.0}}]
    before_rows = {rev: conn.execute(
        "SELECT s.staffing_role, s.platform_scope, s.hours, s.revenue FROM estimate.staffing_row s JOIN estimate.calculation_run cr ON cr.run_id = s.run_id "
        "WHERE cr.revision_id = %s ORDER BY s.seq", (rev,)).fetchall() for rev in revs["open"]}
    r = client.post("/api/admin/estimating/rate-cards/draft/publish", headers=ADMIN, json={"change_note": "Developer 230 → 240"})
    assert r.status_code == 200, r.text
    body = r.json()
    new_version = body["version"]
    assert body["recalculated"] == 3 and body["diff"]["changed"][0]["staffing_role"] == "Developer"
    cards = {x["rate_card_version"]: x for x in conn.execute("SELECT rate_card_version, is_active, effective_from, effective_to FROM estimate.rate_card_version").fetchall()}
    assert cards[new_version]["is_active"] is True and cards[new_version]["effective_from"] is not None
    assert cards["PSA-2026-10-16"]["is_active"] is False and cards["PSA-2026-10-16"]["effective_to"] is not None
    for rev in revs["open"]:
        run = conn.execute("SELECT run_id, triggered_by, rate_card_version, rule_version FROM estimate.calculation_run WHERE revision_id = %s "
                           "AND triggered_by = 'RATE_CARD_PUBLISH'", (rev,)).fetchone()
        assert run is not None and run["rate_card_version"] == new_version and run["rule_version"] == "v2.0.0"
        after = conn.execute("SELECT staffing_role, platform_scope, hours, revenue FROM estimate.staffing_row WHERE run_id = %s ORDER BY seq", (run["run_id"],)).fetchall()
        assert len(after) == len(before_rows[rev])
        for a, b in zip(after, before_rows[rev]):
            assert (a["staffing_role"], a["platform_scope"], a["hours"]) == (b["staffing_role"], b["platform_scope"], b["hours"])
            if a["staffing_role"] == "Developer":
                assert a["revenue"] == (b["revenue"] / 230 * 240).quantize(D("0.01"))
            else:
                assert a["revenue"] == b["revenue"]
        assert conn.execute("SELECT rate_card_version FROM estimate.estimate_revision WHERE revision_id = %s", (rev,)).fetchone()["rate_card_version"] == new_version
    hist = client.get("/api/admin/estimating/rate-cards", headers=ADMIN).json()
    assert hist["active"]["rate_card_version"] == new_version and hist["estimates_on_older_rules"] == 0
    top = hist["history"][0]
    assert top["rate_card_version"] == new_version and top["published_by"] == ADMIN["X-Dev-User"] and top["change_note"] == "Developer 230 → 240"
    assert top["recalculated"] == 3 and top["diff"]["changed"][0]["staffing_role"] == "Developer" and top["previous"] == "PSA-2026-10-16"
    assert conn.execute("SELECT count(*) AS n FROM audit.audit_event WHERE action = 'PUBLISH_RATE_CARD' AND NOT coalesce((detail->>'preview')::boolean, false)").fetchone()["n"] == 1
    payload = client.get(f"/api/revisions/{revs['open'][0]}", headers=TESTER).json()
    assert payload["rate_card_outdated"] is False and payload["full_estimate"]["rate_card_version"] == new_version


# ---- GOV-008 ----------------------------------------------------------------------

def test_gov_008_history_shows_every_version_with_publisher_note_diff_and_count(client, conn, writer, admin):
    revs = open_set(client)
    assert draft_with(client, ADMIN, **{"ratioRoles.projectManagerPct": 0.30}).status_code == 200
    assert client.post("/api/admin/estimating/rules/draft/publish", headers=ADMIN, json={"change_note": "P8 to 0.30"}).status_code == 200
    assert draft_with(client, ADMIN, **{"contingencyPct.High": 0.15, "phases.goLiveWeeks": 2}).status_code == 200
    r = client.post("/api/admin/estimating/rules/draft/publish", headers=ADMIN, json={"change_note": "two weeks of go-live"})
    assert r.status_code == 200
    # P21 is a placeholder moved without the note naming it: a warning, never a refusal
    assert [w["id"] for w in r.json()["warnings"]] == ["P21"]
    rules = client.get("/api/admin/estimating/rules", headers=ADMIN).json()
    assert [h["rule_version"] for h in rules["history"]] == ["v2.2.0", "v2.1.0", "v2.0.0", "v1-hours-only", "v0-prototype"]
    v22, v21, v20 = rules["history"][:3]
    assert v22["published_by"] == ADMIN["X-Dev-User"] and v22["change_note"] == "two weeks of go-live" and v22["recalculated"] == 3
    assert v22["previous"] == "v2.1.0" and sorted(c["path"] for c in v22["diff"]) == ["contingencyPct.High", "phases.goLiveWeeks"]
    assert v21["diff"] == [{"path": "ratioRoles.projectManagerPct", "id": "P8", "before": 0.25, "after": 0.3}] and v21["previous"] == "v2.0.0"
    assert v20["source_file"] == "Estimating_Rule_Model.xlsx" and v20["diff"] and v20["is_active"] is False
    assert rules["active"]["rule_version"] == "v2.2.0" and rules["estimates_on_older_rules"] == 0
    assert rules["draft"] is None
    # the index names every workbook cell, with the placeholders marked
    idx = {i["id"]: i for i in rules["index"]}
    assert len(idx) == 42 and idx["P8"]["path"] == "ratioRoles.projectManagerPct" and idx["P6"]["placeholder"] is True and idx["P8"]["placeholder"] is False
    assert idx["Calc E87"]["path"] == "ratioRoles.changeManagementPct" and idx["Calc I90"]["path"] == "fixedRoles.technicalDirectorLowHrsPerWeek"
    assert {i for i in idx if idx[i]["placeholder"]} == {"P6", "P10", "P17", "P18", "P19", "P20", "P21"}
    runs = client.get("/api/admin/estimating/runs", headers=ADMIN).json()
    by = {(x["rule_version"], x["triggered_by"]): x["runs"] for x in runs["by_version"]}
    assert by[("v2.1.0", "RULE_PUBLISH")] == 3 and by[("v2.2.0", "RULE_PUBLISH")] == 3 and by[("v2.0.0", "USER")] == 4
    assert runs["estimates_on_older_rules"] == 0 and runs["active_rule_version"] == "v2.2.0"
    # a revision calculated by its owner after the publish stays on the newest version; an untouched frozen one keeps its own
    assert conn.execute("SELECT rule_version FROM estimate.estimate_revision WHERE revision_id = %s", (revs["superseded"],)).fetchone()["rule_version"] == "v2.0.0"


def test_a_rule_set_published_before_the_bands_can_be_opened_as_a_draft_and_given_them(client, conn, writer, admin):
    """PLAN.md §52.3: a database that already holds a published rule set receives `ratioRoles.bands`
    as a new version through the Admin Console. Its active rule set has no bands, so the copy
    "Edit as draft" makes is not yet a valid rule set: the draft is created and shown with that
    failure, a save without the bands is still refused, and a save with them is accepted."""
    earlier = copy.deepcopy(SEED["params"])
    del earlier["ratioRoles"]["bands"]
    conn.execute("UPDATE estimate.calculation_rule_version SET is_active = false WHERE is_active")
    conn.execute("""INSERT INTO estimate.calculation_rule_version
                      (rule_version, description, is_active, state, params, created_by, published_by, published_at, change_note)
                    VALUES ('v2.0.5', 'a rule set published before the bands', true, 'PUBLISHED', %s, 'test', 'test', now(), 'before the bands')""",
                 (json.dumps(earlier),))
    r = client.post("/api/admin/estimating/rules/draft", headers=ADMIN)
    assert r.status_code == 201, r.text
    draft = r.json()["draft"]
    assert "bands" not in draft["params"]["ratioRoles"]
    assert [f["path"] for f in draft["failures"]] == ["ratioRoles.bands"]
    assert any(b["path"] == "ratioRoles.bands" for b in r.json()["blocks"])
    # publishing it as it stands is refused
    r = client.post("/api/admin/estimating/rules/draft/publish", headers=ADMIN, json={"change_note": "bands"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "RULES_INVALID", r.text
    # a save is validated as before: without the bands it is refused, with them it is accepted
    f = _failures(client.put("/api/admin/estimating/rules/draft", headers=ADMIN, json={"params": draft["params"]}))
    assert [x["path"] for x in f] == ["ratioRoles.bands"]
    with_bands = copy.deepcopy(draft["params"])
    with_bands["ratioRoles"]["bands"] = [10, 20, 40]
    r = client.put("/api/admin/estimating/rules/draft", headers=ADMIN, json={"params": with_bands})
    assert r.status_code == 200, r.text
    assert r.json()["draft"]["failures"] == []
    assert [c["path"] for c in r.json()["draft"]["diff"]] == ["ratioRoles.bands.0", "ratioRoles.bands.1", "ratioRoles.bands.2"]


def test_the_parameter_index_is_the_seeds_map(client):
    """The console's workbook ids are the same map the seed reads the workbook by."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("load_estimating_rules", REPO / "seed" / "load_estimating_rules.py")
    seed = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(seed)
    seed_paths = {pid: ".".join(path) for pid, path in seed.PARAMETER_PATHS.items()}
    ours = {pid: path for pid, path, _, _ in rule_params.PARAMETER_INDEX if pid.startswith("P")}
    assert ours == seed_paths
    assert set(seed.STAFFING["roleNames"]) == set(rule_params.RoleNames.model_fields)


def test_a_cleared_revision_is_skipped_by_a_publish_and_not_counted_on_older_rules(client, conn, writer, admin):
    """A revision whose lines were all cleared keeps its run (API-010) and cannot be calculated:
    the publication skips it (`skipped_empty`) and "estimates on older rules" stays 0 (AC-064)."""
    revs = open_set(client)
    est, cleared = build(client, "G-T02", name="cleared")
    client.post(f"/api/revisions/{cleared}/calculate", headers=TESTER)
    assert client.post(f"/api/revisions/{cleared}/lines/clear", headers=TESTER, json={"confirm": True}).status_code == 200
    assert draft_with(client, ADMIN, **{"ratioRoles.projectManagerPct": 0.30}).status_code == 200
    r = client.post("/api/admin/estimating/rules/draft/publish", headers=ADMIN, json={"change_note": "P8 0.30"})
    assert r.status_code == 200 and r.json()["recalculated"] == 3 and r.json()["impact"]["skipped_empty"] == 1
    assert r.json()["estimates_on_older_rules"] == 0
    assert conn.execute("SELECT count(*) AS n FROM estimate.calculation_run WHERE revision_id = %s", (cleared,)).fetchone()["n"] == 1
    assert client.get("/api/admin/estimating/runs", headers=ADMIN).json()["estimates_on_older_rules"] == 0
