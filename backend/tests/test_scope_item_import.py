"""Adding Scope Items from a spreadsheet and through the connector's rows
(PLAN.md §19.4): automapping, validation the way the form validates, commit as
candidates that wait for a person, and nothing written to the master."""
import io

import openpyxl
from app import importing
from conftest import TESTER, grant

ADMIN = {"X-Dev-User": "importer@zennify.com"}
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _admin(conn):
    grant(conn, "importer@zennify.com", "ADMIN")
    return ADMIN


def _workbook(headers, rows, banner=True, sheet="Scope Items") -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet
    if banner:
        ws.append(["Zennify scope items for import"])
        ws.append([])
    ws.append(headers)
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


MESSY = ["Cloud", "Group", "Scope Item", "What", "Assumption", "Unit", "Resource",
         "Low Hours", "Medium Hours", "High Hours", "Guidance", "Questions", "Type", "Sub-caps", "SI_ID"]


def _upload(client, headers, data, name="items.xlsx", **params):
    return client.post("/api/admin/scope-items/imports", headers=headers, params=params,
                       files={"file": (name, data, XLSX)})


# ---- automapping (no database) ---------------------------------------------------

def test_the_workbooks_own_headers_map_exactly_and_si_id_is_ignored():
    m = importing.automap(["SI_ID", "Platform", "Scope Item Group Name", "Scope Item Template Name", "Description",
                           "Assumptions", "Estimating Factor", "Role", "Level 1 Hours", "Level 2 Hours",
                           "Level 3 Hours", "Scoping Guidance", "Scoping Questions"])
    assert set(m.column_map) == set(importing.FIELDS)
    assert m.ignored == ["SI_ID"] and m.unmapped == [] and m.ambiguous == {}


def test_messy_headers_map_by_synonym_and_an_ambiguous_field_is_left_for_a_person():
    m = importing.automap(MESSY)
    assert m.column_map["template_name"] == "Scope Item" and m.column_map["level_2_hours"] == "Medium Hours"
    assert m.column_map["designation"] == "Type" and m.column_map["sub_capabilities"] == "Sub-caps"
    both = importing.automap(["Name", "Item", "Platform", "Group"])
    assert "template_name" not in both.column_map
    assert set(both.ambiguous["template_name"]) == {"Name", "Item"}
    assert set(both.unmapped) == {"Name", "Item"}


def test_hours_cells_are_read_as_numbers_with_or_without_units():
    assert importing._hours("8") == 8 and importing._hours("8.5 hrs") == importing._hours(8.5)
    try:
        importing._hours("eight")
        raise AssertionError("not a number")
    except ValueError:
        pass


# ---- staging and validation ----------------------------------------------------------

def test_an_upload_is_staged_with_its_map_its_issues_and_no_row_in_the_master(client, conn):
    headers = _admin(conn)
    rows = [
        ["Data Cloud", "Identity Resolution", "Import Ruleset A", "desc A", "", "Fixed Estimate", "Consultant", 4, 8, 16, "", "", "Platform build", "", "SI-XX-999"],
        ["data cloud", "Identity Resolution", "Import Ruleset B", "desc B", "kept", "", "Developer", 8, 4, 16, "", "", "", "", ""],   # hours out of order, platform lower-cased
        ["Data Cloud", "Identity Resolution", "Identity Resolution Ruleset - Accounts & Households", "dupe", "", "", "Consultant", 1, 2, 3, "", "", "", "", ""],  # in the master already
        ["Mars Cloud", "X", "Import Ruleset C", "desc C", "", "", "Consultant", 1, 2, 3, "", "", "", "", ""],   # unknown platform
        ["Data Cloud", "Identity Resolution", "Import Ruleset A", "again", "", "", "Consultant", 1, 2, 3, "", "", "", "", ""],  # duplicate inside the file
        ["Change Management", "Change Management", "Import Workshop", "desc W", "", "Per workshop", "Consultant", 4, 4, 4, "", "Sites?", "Service activity", "P4C1.4.2", ""],  # service activity with a binding
    ]
    before = conn.execute("SELECT count(*) AS n FROM gsim.scope_item").fetchone()["n"]
    r = _upload(client, headers, _workbook(MESSY, rows))
    assert r.status_code == 201, r.text
    staged = r.json()
    assert staged["status"] == "STAGED" and staged["row_count"] == 6 and staged["valid_count"] == 1
    assert staged["column_map"]["template_name"] == "Scope Item" and staged["summary"]["ignored"] == ["SI_ID"]
    assert staged["header_row"] == 3 and staged["sheet_name"] == "Scope Items"
    by_row = {row["row_no"]: row for row in staged["rows"]["items"]}
    assert by_row[4]["status"] == "VALID"
    assert by_row[5]["status"] == "INVALID" and any(i["code"] == "HOURS_NOT_MONOTONIC" for i in by_row[5]["issues"])
    assert any(i["code"] == "NORMALISED" and "Data Cloud" in i["message"] for i in by_row[5]["issues"])
    assert by_row[6]["status"] == "DUPLICATE" and any(i["code"] == "DUPLICATE_OF_MASTER" and "SI-DC-037" in i["message"] for i in by_row[6]["issues"])
    assert by_row[7]["status"] == "INVALID" and any(i["code"] == "UNKNOWN_PLATFORM" for i in by_row[7]["issues"])
    assert by_row[8]["status"] == "DUPLICATE" and any(i["code"] == "DUPLICATE_IN_FILE" for i in by_row[8]["issues"])
    assert by_row[9]["status"] == "INVALID" and any(i["code"] == "SERVICE_ACTIVITY_BINDS_NOTHING" for i in by_row[9]["issues"])
    # blanks are reported, and nothing was filled
    assert any(i["code"] == "BLANK" and i["field"] == "assumptions" for i in by_row[4]["issues"])
    assert by_row[4]["mapped"]["assumptions"] is None
    assert conn.execute("SELECT count(*) AS n FROM gsim.scope_item").fetchone()["n"] == before
    assert conn.execute("SELECT count(*) AS n FROM govern.scope_item_candidate WHERE import_id = %s",
                        (staged["import_id"],)).fetchone()["n"] == 0


def test_a_binding_is_checked_inside_the_legal_set(client, conn, approved):
    headers = _admin(conn)
    rows = [
        ["Data Cloud", "Identity Resolution", "Bound import A", "d", "", "", "Consultant", 1, 2, 3, "", "", "", "P4C1.4.2", ""],
        ["Data Cloud", "Identity Resolution", "Bound import B", "d", "", "", "Consultant", 1, 2, 3, "", "", "", "P1C1.1.1", ""],
    ]
    staged = _upload(client, headers, _workbook(MESSY, rows)).json()
    by_row = {row["row_no"]: row for row in staged["rows"]["items"]}
    assert by_row[4]["status"] == "VALID"
    assert by_row[5]["status"] == "INVALID" and any(i["code"] == "BINDING_OUTSIDE_LEGAL_SET" for i in by_row[5]["issues"])


def test_a_corrected_mapping_re_validates_and_an_unknown_column_is_refused(client, conn):
    headers = _admin(conn)
    cols = ["Name", "Item", "Platform", "Group", "Description", "Role", "Low", "Medium", "High"]
    rows = [["Ignored", "Mapped by hand", "Data Cloud", "Identity Resolution", "d", "Consultant", 1, 2, 3]]
    staged = _upload(client, headers, _workbook(cols, rows)).json()
    assert "template_name" not in staged["column_map"] and staged["valid_count"] == 0
    assert set(staged["summary"]["ambiguous"]["template_name"]) == {"Name", "Item"}

    r = client.put(f"/api/admin/scope-items/imports/{staged['import_id']}/mapping", headers=headers,
                   json={"column_map": {**staged["column_map"], "template_name": "Item"}})
    assert r.status_code == 200, r.text
    fixed = r.json()
    assert fixed["status"] == "MAPPED" and fixed["valid_count"] == 1
    assert fixed["rows"]["items"][0]["mapped"]["template_name"] == "Mapped by hand"
    assert "Name" in fixed["unmapped_columns"]

    bad = client.put(f"/api/admin/scope-items/imports/{staged['import_id']}/mapping", headers=headers,
                     json={"column_map": {"template_name": "Nope"}})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "UNKNOWN_COLUMN"
    worse = client.put(f"/api/admin/scope-items/imports/{staged['import_id']}/mapping", headers=headers,
                       json={"column_map": {"si_id": "Name"}})
    assert worse.status_code == 422 and worse.json()["detail"]["code"] == "UNKNOWN_FIELD"


def test_an_unreadable_file_and_a_non_administrator_are_refused(client, conn, writer):
    headers = _admin(conn)
    r = _upload(client, headers, b"not a workbook", name="items.xlsx")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "UNREADABLE_FILE"
    r = _upload(client, TESTER, _workbook(MESSY, []))
    assert r.status_code == 403


# ---- commit: candidates that wait for a person -----------------------------------------

def test_commit_creates_candidates_that_wait_for_review_and_names_what_it_skipped(client, conn):
    headers = _admin(conn)
    rows = [
        ["Data Cloud", "Identity Resolution", "Committed A", "desc A", "", "Fixed Estimate", "Consultant", 4, 8, 16, "guide", "", "", "", ""],
        ["Data Cloud", "Identity Resolution", "Committed B", "desc B", "", "", "Developer", 8, 4, 16, "", "", "", "", ""],
        ["Change Management", "Change Management", "Committed W", "desc W", "", "Per workshop", "Consultant", 4, 4, 4, "", "", "Service activity", "", ""],
    ]
    staged = _upload(client, headers, _workbook(MESSY, rows)).json()
    before_master = conn.execute("SELECT count(*) AS n FROM gsim.scope_item").fetchone()["n"]
    r = client.post(f"/api/admin/scope-items/imports/{staged['import_id']}/commit", headers=headers, json={})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["status"] == "COMMITTED" and out["candidates_created"] == 2
    assert [s["row_no"] for s in out["skipped"]] == [5]
    assert any(i["code"] == "HOURS_NOT_MONOTONIC" for i in out["skipped"][0]["issues"])

    cands = conn.execute(
        "SELECT * FROM govern.scope_item_candidate WHERE import_id = %s ORDER BY import_row_no", (staged["import_id"],)
    ).fetchall()
    assert [c["template_name"] for c in cands] == ["Committed A", "Committed W"]
    assert all(c["status"] == "SUBMITTED" for c in cands)           # waiting for a person
    assert cands[0]["assumptions"] is None and cands[0]["scoping_guidance"] == "guide"
    assert cands[1]["designation"] == "SERVICE_ACTIVITY" and cands[1]["estimating_factor"] == "Per workshop"
    assert cands[0]["import_row_no"] == 4
    # the master is untouched, the rows say what became of them, the ledger and the register have it
    assert conn.execute("SELECT count(*) AS n FROM gsim.scope_item").fetchone()["n"] == before_master
    statuses = {r["row_no"]: r["status"] for r in conn.execute(
        "SELECT row_no, status FROM govern.scope_item_import_row WHERE import_id = %s", (staged["import_id"],)).fetchall()}
    assert statuses == {4: "CANDIDATE", 5: "INVALID", 6: "CANDIDATE"}
    audited = conn.execute(
        "SELECT count(*) AS n FROM audit.audit_event WHERE action = 'PROPOSE_CANDIDATE' AND detail->>'import_id' = %s",
        (staged["import_id"],)).fetchone()["n"]
    assert audited == 2
    run = conn.execute("SELECT * FROM govern.job_run WHERE job_name = 'scope-item-import' ORDER BY run_id DESC LIMIT 1").fetchone()
    assert run["status"] == "SUCCEEDED" and run["summary"]["candidates"] == 2 and run["channel"] == "browser"

    # the queue lists them by import, and a second commit is refused
    listed = client.get("/api/candidates", headers=headers, params={"import_id": staged["import_id"]}).json()
    assert listed["total"] == 2
    again = client.post(f"/api/admin/scope-items/imports/{staged['import_id']}/commit", headers=headers, json={})
    assert again.status_code == 409 and again.json()["detail"]["code"] == "IMPORT_ALREADY_COMMITTED"


def test_a_published_candidate_from_an_import_inherits_like_any_other(client, conn, approved):
    headers = _admin(conn)
    rows = [["Data Cloud", "Identity Resolution", "Import then publish", "d", "", "", "Consultant", 4, 8, 16, "", "", "", "P4C1.4.2", ""]]
    staged = _upload(client, headers, _workbook(MESSY, rows)).json()
    out = client.post(f"/api/admin/scope-items/imports/{staged['import_id']}/commit", headers=headers, json={}).json()
    cid = out["created"][0]["candidate_id"]
    assert client.post(f"/api/candidates/{cid}/review", headers=headers, json={"decision": "APPROVE"}).status_code == 200
    published = client.post(f"/api/candidates/{cid}/publish", headers=headers).json()
    assert published["si_id"].startswith("SI-DC-")
    trace = client.get(f"/api/scope-items/{published['si_id']}/capabilities", headers=headers).json()
    assert any(c["sub_cap_id"] == "P4C1.4.2" for c in trace["capabilities"])
    row = conn.execute("SELECT status, candidate_id FROM govern.scope_item_import_row WHERE import_id = %s", (staged["import_id"],)).fetchone()
    assert row["status"] == "CANDIDATE" and str(row["candidate_id"]) == cid


def test_only_chosen_rows_commit_and_the_rest_are_skipped(client, conn):
    headers = _admin(conn)
    rows = [["Data Cloud", "Identity Resolution", f"Chosen {n}", "d", "", "", "Consultant", 1, 2, 3, "", "", "", "", ""] for n in range(3)]
    staged = _upload(client, headers, _workbook(MESSY, rows)).json()
    out = client.post(f"/api/admin/scope-items/imports/{staged['import_id']}/commit", headers=headers,
                      json={"only_rows": [4, 6]}).json()
    assert out["candidates_created"] == 2 and [s["row_no"] for s in out["skipped"]] == [5]


def test_choosing_no_rows_commits_none_of_them(client, conn):
    """`if body.only_rows` read an explicit [] as "no filter" and committed the
    lot — the opposite of what someone who deselected every row asked for."""
    headers = _admin(conn)
    rows = [["Data Cloud", "Identity Resolution", f"Unchosen {n}", "d", "", "", "Consultant", 1, 2, 3, "", "", "", "", ""] for n in range(3)]
    staged = _upload(client, headers, _workbook(MESSY, rows)).json()
    out = client.post(f"/api/admin/scope-items/imports/{staged['import_id']}/commit", headers=headers,
                      json={"only_rows": []}).json()
    assert out["candidates_created"] == 0
    assert [s["row_no"] for s in out["skipped"]] == [4, 5, 6]
    assert conn.execute(
        "SELECT count(*) AS n FROM govern.scope_item_candidate WHERE template_name LIKE 'Unchosen %'"
    ).fetchone()["n"] == 0


def test_discard_keeps_the_record_and_needs_a_reason(client, conn):
    headers = _admin(conn)
    staged = _upload(client, headers, _workbook(MESSY, [["Data Cloud", "Identity Resolution", "Discarded", "d", "", "", "Consultant", 1, 2, 3, "", "", "", "", ""]])).json()
    assert client.post(f"/api/admin/scope-items/imports/{staged['import_id']}/discard", headers=headers, json={"reason": " "}).status_code == 422
    r = client.post(f"/api/admin/scope-items/imports/{staged['import_id']}/discard", headers=headers, json={"reason": "wrong file"})
    assert r.status_code == 200 and r.json()["status"] == "DISCARDED"
    # discarding it a second time would overwrite the reason it was discarded
    # for, the way remap already refuses on both closed states
    again = client.post(f"/api/admin/scope-items/imports/{staged['import_id']}/discard", headers=headers,
                        json={"reason": "a different reason"})
    assert again.status_code == 409
    assert again.json()["detail"]["code"] == "IMPORT_ALREADY_DISCARDED"
    assert conn.execute(
        "SELECT summary->>'discard_reason' AS r FROM govern.scope_item_import WHERE import_id = %s",
        (staged["import_id"],)).fetchone()["r"] == "wrong file"
    assert client.get(f"/api/admin/scope-items/imports/{staged['import_id']}", headers=headers).json()["status"] == "DISCARDED"
    assert client.post(f"/api/admin/scope-items/imports/{staged['import_id']}/commit", headers=headers, json={}).status_code == 409


def test_the_connector_rows_go_through_the_same_pipeline(client, conn):
    headers = _admin(conn)
    r = client.post("/api/admin/scope-items/imports/rows", headers=headers, json={"rows": [
        {"Platform": "Data Cloud", "Group": "Identity Resolution", "Scope Item": "From Claude",
         "Description": "proposed by the connector", "Role": "Consultant", "Low": 2, "Medium": 4, "High": 8},
        {"Platform": "Data Cloud", "Group": "Identity Resolution", "Scope Item": "From Claude, wrong",
         "Description": "x", "Role": "Nobody", "Low": 2, "Medium": 4, "High": 8},
    ], "commit": True})
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["candidates_created"] == 1 and out["skipped"][0]["row_no"] == 3
    rec = conn.execute("SELECT source, status FROM govern.scope_item_import WHERE import_id = %s", (out["import_id"],)).fetchone()
    assert rec["source"] == "CONNECTOR" and rec["status"] == "COMMITTED"


def test_the_template_carries_the_headers_and_the_list_pages(client, conn):
    headers = _admin(conn)
    r = client.get("/api/admin/scope-items/imports/template", headers=headers)
    assert r.status_code == 200
    ws = openpyxl.load_workbook(io.BytesIO(r.content)).active
    first = [c.value for c in ws[1]]
    assert first[:3] == ["Platform", "Scope Item Group Name", "Scope Item Template Name"] and "Designation" in first
    listed = client.get("/api/admin/scope-items/imports", headers=headers, params={"limit": 5}).json()
    assert {"total", "limit", "offset", "imports"} <= set(listed)
    # and the maintenance screen still answers for a real identifier
    assert client.get("/api/admin/scope-items/SI-DC-037", headers=headers).status_code == 200
