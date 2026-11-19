"""Every line is named by its scope details (PLAN.md §53.9 answer 15; release 2.1.1).

The owner: "there is no way an estimate will have a line with no name … the user either picks scope items, or imports
them from an SDW or adds a custom scope item, … in each case they must have scope details which constitute the names."
Development's 165-line estimate came from a worksheet on release 2.0.0: 89 rows marked as new scope ("NEW" in the Scope
Item column) were not in the library and became custom lines named "NEW", which gate G1 reports as needing a name.

From 2.1.1 a line's name is the item without the marker, else the row's story, else its description; the worksheet's
columns are recognised under the names worksheets give them; a row that is not scope is not imported and is listed; and
a line an earlier import left reads its story or description as its name, or, with none of the three, is left out of
the gates and the calculation and counted once in the checks. Synthetic worksheets and lines only; no client data.
"""
import io
from decimal import Decimal

import openpyxl
from conftest import TESTER, make_estimate
from refined_estimates import PLATFORM, calculate, raw_line, worked_estimate

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
LIBRARY = "Identity Resolution Ruleset - Accounts & Households"          # SI-DC-037: Data Cloud, Consultant, 8 / 16 / 40 hours
# the layout of the worksheet behind Development's estimate, as the import of record read it (the columns of
# test_import_export.py's worksheet): the Scope Item cell holds "NEW" for scope the library does not have
SDW_HEADER = ["Platform", "Scope Item", "Role", "Level", "Estimating Factor", "Quantity", "Total Hours", "Assumptions", "Story Name"]
# the owner's worksheet names a custom item in a label column (PLAN.md §53.9 answer 17); a story is never a name
LABEL_SDW_HEADER = ["Platform", "Scope Item", "Role", "Level", "Estimating Factor", "Quantity", "Total Hours", "Assumptions",
                    "Scope Item Label"]


def _sheet(header, *rows, banner=True) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Synthetic Scope Definition"
    if banner:
        ws.append(["Synthetic client: scope definition worksheet"])
        ws.append([])
    ws.append(header)
    for row in rows:
        ws.append(list(row))
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _import(client, rev, data: bytes) -> dict:
    r = client.post(f"/api/revisions/{rev}/imports", headers=TESTER, files={"file": ("synthetic-sdw.xlsx", data, XLSX)})
    assert r.status_code == 201, r.text
    return r.json()


def _revision(client, rev) -> dict:
    return client.get(f"/api/revisions/{rev}", headers=TESTER).json()


def _lines(client, rev) -> dict:
    return {l["line_no"]: l for l in _revision(client, rev)["lines"]}


def _g1(client, rev) -> dict:
    return next(g for g in _revision(client, rev)["gates"] if g["id"] == "G1")


# ---- the import -------------------------------------------------------------------------------------------------

def test_a_row_marked_new_is_named_by_its_label_and_is_complete(client, writer):
    """Development's layout: "NEW" in the Scope Item column, the name in the Scope Item Label column, hours in Total Hours.
    CHANGED 2026-11-19 (release 2.1.2, PLAN.md §53.9 answer 17): the name sat in a Story Name column here; a story is not
    written to the estimate any more, nor taken as a name (the owner), so the label column carries it."""
    _est, rev = make_estimate(client, name="names: NEW rows")
    out = _import(client, rev, _sheet(LABEL_SDW_HEADER,
                                      ["Data Cloud", LIBRARY, "Consultant", 2, "", 1, 16, "", ""],
                                      [PLATFORM, "NEW", "Developer", "Medium", "", 2, 40, "", "Synthetic referral intake flow"],
                                      [PLATFORM, "New – Synthetic branch dashboard", "Consultant", 2, "", 1, 12, "", ""],
                                      [PLATFORM, "new", "Consultant", "Low", "", 1, 6, "", "Synthetic welcome email"]))
    assert (out["lines_created"], out["matched_count"], out["unmatched_count"], out["incomplete_count"]) == (4, 1, 3, 0)
    assert out["rows_skipped"] == []
    lines = _lines(client, rev)
    assert [(l["line_kind"], l["name_used"], l["missing"]) for l in lines.values()] == [
        ("GSIM", LIBRARY, []),
        ("CUSTOM", "Synthetic referral intake flow", []),
        ("CUSTOM", "Synthetic branch dashboard", []),
        ("CUSTOM", "Synthetic welcome email", [])]
    assert lines[2]["snap_template_name"] == "Synthetic referral intake flow" and lines[2]["story_name"] is None
    assert [Decimal(str(lines[n]["current_hours"])) for n in (2, 3, 4)] == [40, 12, 6]        # Total Hours, as the worksheet gives them
    assert _g1(client, rev)["ok"]


def test_a_row_marked_new_with_no_story_or_description_keeps_new_and_asks_for_a_name(client, writer):
    _est, rev = make_estimate(client, name="names: NEW and nothing else")
    out = _import(client, rev, _sheet(SDW_HEADER, [PLATFORM, "NEW", "Developer", "Medium", "", 2, 40, "", ""]))
    assert out["lines_created"] == 1 and out["incomplete_rows"] == [{"row_no": 1, "line_no": 1, "blank": ["name"], "missing": ["name"]}]
    line = _lines(client, rev)[1]
    assert line["snap_template_name"] == "NEW" and line["missing"] == ["name"] and line["not_scope"] is False   # nothing is made up
    g1 = _g1(client, rev)
    assert not g1["ok"] and g1["lines"] == [1]


def test_the_columns_are_read_under_the_names_worksheets_give_them(client, conn, writer):
    """QA's worksheet of test_pipeline_qa.py E4 heads its columns "Item", "Complexity" and "Story": up to 2.1.0 the item
    was not read, so the library row did not match and every row arrived with no name. "Qty", "Hours" and "Scope Details"
    are read too."""
    _est, rev = make_estimate(client, name="names: other headers")
    out = _import(client, rev, _sheet(["Platform", "Group", "Item", "Complexity", "Qty", "Hours", "Role", "Assumptions", "Story", "Scope Details"],
                                      ["Data Cloud", "Identity Resolution", LIBRARY, "High", 2, 80, "Consultant", "", "IDRES-2", ""],
                                      [PLATFORM, "Custom", "NEW", "Medium", 1, 24, "Developer", "", "", "Synthetic document upload portal"],
                                      [PLATFORM, "Custom", "", "Low", 3, 9, "Consultant", "", "", "Synthetic three report layouts"],
                                      banner=False))
    assert (out["lines_created"], out["matched_count"], out["incomplete_count"]) == (3, 1, 0)
    lines = _lines(client, rev)
    assert lines[1]["si_id"] == "SI-DC-037" and lines[1]["selected_complexity"] == 3 and Decimal(str(lines[1]["quantity"])) == 2
    assert lines[1]["adjusted_hours"] is None and Decimal(str(lines[1]["current_hours"])) == 80        # 40 × 2: the library's own hours
    assert lines[1]["story_name"] is None                                   # a story is not the estimate's (2.1.2, the owner)
    assert (lines[2]["name_used"], lines[2]["snap_description"]) == ("Synthetic document upload portal", "Synthetic document upload portal")
    assert lines[3]["name_used"] == "Synthetic three report layouts" and Decimal(str(lines[3]["current_hours"])) == 9
    # read back later, the import does not report a name it had: the description named the row
    again = client.get(f"/api/imports/{out['import_id']}", headers=TESTER).json()
    assert again["incomplete_count"] == 0


def test_the_hours_are_the_rows_total_not_the_librarys_or_a_levels(client, writer):
    """The application's own export puts Library Hours, Adjusted Hours, Resolved Hours and the three Level N Hours side by
    side; the row's total is Resolved Hours, and that is what a worksheet laid out like it is read for."""
    _est, rev = make_estimate(client, name="names: export layout")
    header = ["Line", "SI_ID", "Platform", "Group", "Scope Item", "Description", "Role", "Complexity", "Quantity", "Library Hours",
              "Adjusted Hours", "Resolved Hours", "Level", "Level 1 Hours", "Level 2 Hours", "Level 3 Hours"]
    out = _import(client, rev, _sheet(header, [1, "custom", PLATFORM, "Custom", "Synthetic loan checklist", "", "Developer", "Medium", 1,
                                               30, 45, 45, 2, 30, 30, 30]))
    assert out["lines_created"] == 1 and out["incomplete_count"] == 0
    assert Decimal(str(_lines(client, rev)[1]["current_hours"])) == 45


def test_rows_that_are_not_scope_are_not_imported_and_are_listed(client, conn, writer):
    _est, rev = make_estimate(client, name="names: not scope")
    out = _import(client, rev, _sheet(SDW_HEADER,
                                      [PLATFORM, "Synthetic intake form", "Developer", 2, "", 1, 20, "", ""],
                                      [PLATFORM, "", "Developer", "", "", "", 20, "", ""],           # a subtotal with no label
                                      [PLATFORM, "Subtotal – Financial Services Cloud", "", "", "", "", 20, "", ""],
                                      [PLATFORM, "Total", "", "", "", "", 20, "", ""],
                                      [PLATFORM, "", "", "", "", "", "", "", ""],                    # a spacer: not listed
                                      [PLATFORM, "Total Cost of Ownership Review", "Consultant", 2, "", 1, 8, "", ""]))   # scope
    assert out["lines_created"] == 2 and out["incomplete_count"] == 0
    assert [(x["sheet_row"], x["reason"]) for x in out["rows_skipped"]] == [
        (5, "no scope item, label, story or description"), (6, "a total or subtotal row"), (7, "a total or subtotal row")]
    assert [l["name_used"] for l in _lines(client, rev).values()] == ["Synthetic intake form", "Total Cost of Ownership Review"]
    audit = conn.execute("SELECT detail FROM audit.audit_event WHERE action = 'IMPORT_SDW' AND entity_id = %s", (str(out["import_id"]),)).fetchone()
    assert audit["detail"]["rows_skipped"] == 3


# ---- the lines an earlier import left ----------------------------------------------------------------------------

def test_a_line_named_new_reads_its_story_or_description_as_its_name(client, conn, writer):
    """The 2.0.0 shape: a custom line named "NEW" with the row's story beside it; or its description; or neither."""
    _est, rev = worked_estimate(client, name="names: lines left by 2.0.0")
    for no, story, description in ((3, "Synthetic referral intake flow", None), (4, None, "Synthetic statement redesign"), (5, None, None)):
        line_id = raw_line(conn, rev, no, name="NEW", hours=16)
        conn.execute("UPDATE estimate.estimate_line SET story_name = %s, snap_description = %s WHERE line_id = %s", (story, description, line_id))
    lines = _lines(client, rev)
    assert [(lines[n]["name_used"], lines[n]["missing"]) for n in (3, 4, 5)] == [
        ("Synthetic referral intake flow", []), ("Synthetic statement redesign", []), ("NEW", ["name"])]
    assert [l["snap_template_name"] for l in lines.values()][2:] == ["NEW", "NEW", "NEW"]                  # nothing is written
    g1 = _g1(client, rev)
    assert not g1["ok"] and g1["lines"] == [5]                                                          # reported, not invented
    conn.execute("UPDATE estimate.estimate_line SET story_name = 'Synthetic payment reminder' WHERE revision_id = %s AND line_no = 5", (rev,))
    assert _g1(client, rev)["ok"]
    assert calculate(client, rev).status_code == 200


def test_a_line_with_no_scope_details_is_left_out_and_counted_once(client, conn, writer):
    """A custom line with no name, story or description (2.1.0's import of a subtotal row) stays in its revision, is in
    no gate and no figure, and the checks say so once."""
    _est, rev = worked_estimate(client, name="names: not scope")
    assert calculate(client, rev).status_code == 200
    before = _revision(client, rev)["full_estimate"]["totals"]
    for no in (3, 4):
        raw_line(conn, rev, no, name="", role="Developer", hours=120)
    lines = _lines(client, rev)
    assert [(lines[n]["not_scope"], lines[n]["missing"]) for n in (3, 4)] == [(True, []), (True, [])]
    assert _g1(client, rev)["ok"]
    v = client.post(f"/api/revisions/{rev}/validate", headers=TESTER).json()
    left_out = [w for w in v["warnings"] if w.get("warning") == "LINES_WITHOUT_SCOPE_DETAILS"]
    assert len(left_out) == 1 and left_out[0]["count"] == 2 and left_out[0]["lines"] == ["3", "4"]
    assert not any(w.get("line_no") in (3, 4) for w in v["warnings"])                                # no warning of their own
    assert calculate(client, rev).status_code == 200
    payload = _revision(client, rev)
    after = payload["full_estimate"]["totals"]
    assert (after["scope_hours"], after["staffed_hours"], after["revenue"]) == (before["scope_hours"], before["staffed_hours"], before["revenue"])
    assert [l["line_no"] for l in payload["full_estimate"]["lines"]] == [1, 2]
    checks = [c for c in payload["checks"] if c["code"] == "LINES_WITHOUT_SCOPE_DETAILS"]
    assert len(checks) == 1 and not checks[0]["ok"] and checks[0]["text"].startswith("2 lines have no scope details")
    assert conn.execute("SELECT count(*) AS n FROM estimate.estimate_line WHERE revision_id = %s", (rev,)).fetchone()["n"] == 4   # not deleted


def test_a_blank_quantity_beside_a_stated_total_keeps_the_total_and_asks_for_the_quantity(client, conn, writer):
    """PLAN.md §53.9 answer 16 (QA review of 2.1.1): as 2.0.0 stored it, quantity 1 and the per-unit base equal to the total;
    the quantity is to confirm, as information. Only a row with neither a quantity nor a total carries no hours."""
    _est, rev = make_estimate(client, name="names: a blank quantity")
    item = conn.execute("SELECT template_name, level_2_hours FROM gsim.scope_item WHERE si_id = 'SI-DC-037'").fetchone()
    out = _import(client, rev, _sheet(LABEL_SDW_HEADER,
                                      [PLATFORM, "NEW", "Developer", "Medium", "", "", 36, "", "Synthetic loan intake"],
                                      ["Data Cloud", LIBRARY, "Consultant", 2, "", "", 30, "", ""],
                                      [PLATFORM, "Synthetic branch survey", "Consultant", "Medium", "", "", "", "", ""]))
    lines = _lines(client, rev)
    assert (Decimal(str(lines[1]["current_hours"])), Decimal(str(lines[1]["quantity"])), Decimal(str(lines[1]["snap_level_2_hours"]))) == (36, 1, 36)
    assert lines[1]["missing"] == ["quantity"]
    assert Decimal(str(lines[2]["current_hours"])) == 30 and Decimal(str(lines[2]["adjusted_hours"])) == 30     # the worksheet's 30 over the library's 16
    assert "Scope Definition Worksheet" in lines[2]["adjustment_reason"] and lines[2]["missing"] == ["quantity"]
    # CHANGED 2026-11-19 (the coordinator for the owner): a blank hours cell is not zero; the line lists "hours" as information
    assert Decimal(str(lines[3]["current_hours"])) == 0 and lines[3]["missing"] == ["hours"]
    assert [(x["blank"], x["missing"]) for x in out["incomplete_rows"]] == [
        (["quantity"], ["quantity"]), (["quantity"], ["quantity"]), (["quantity", "hours"], ["hours"])]
    assert calculate(client, rev).status_code == 200
    check = next(c for c in _revision(client, rev)["checks"] if c["code"] == "INCOMPLETE_LINES")
    assert [n["line_no"] for n in check["line_needs"]] == [1, 2, 3] and check["line_needs"][0]["needs"] == "a quantity"
    assert Decimal(str(_revision(client, rev)["full_estimate"]["totals"]["scope_hours"])) == 66


def test_the_export_names_a_line_as_the_screens_do(client, conn, writer):
    """QA review of 2.1.1, D1: a line 2.0.0 named "NEW" reads its story on the export's Scope and Lines traced sheets."""
    import openpyxl as _openpyxl
    _est, rev = worked_estimate(client, name="names: the export")
    line_id = raw_line(conn, rev, 3, name="NEW", hours=16)
    conn.execute("UPDATE estimate.estimate_line SET story_name = 'Synthetic referral intake flow' WHERE line_id = %s", (line_id,))
    assert calculate(client, rev).status_code == 200
    job = client.post(f"/api/revisions/{rev}/export", headers=TESTER)
    assert job.status_code == 201, job.text
    wb = _openpyxl.load_workbook(io.BytesIO(client.get(job.json()["download_url"], headers=TESTER).content), data_only=True)
    for sheet in ("Full Estimate", "Lines traced"):
        cells = [c for row in wb[sheet].iter_rows(values_only=True) for c in row if isinstance(c, str)]
        assert "Synthetic referral intake flow" in cells and "NEW" not in cells, sheet


def test_a_blank_level_beside_a_stated_total_keeps_the_total_and_asks_for_the_level(client, conn, writer):
    """PLAN.md §53.9 answer 16: release 2.0.0 (13948ec, imports.py) read a blank Level as Medium (DEFAULT_TIER) and kept the
    stated total, adjusting the line where it differed from the library's Medium hours × quantity. So does 2.1.1, with
    the Level marked to confirm, as information. Only a row with neither a Level, a quantity nor a total has no hours."""
    _est, rev = make_estimate(client, name="names: a blank Level")
    out = _import(client, rev, _sheet(SDW_HEADER,
                                      ["Data Cloud", LIBRARY, "Consultant", "", "", 2, 32, "", ""],     # 16 × 2: the library's Medium
                                      ["Data Cloud", LIBRARY, "Consultant", "", "", 1, 50, "", ""],     # 50 against 16
                                      ["Data Cloud", LIBRARY, "Consultant", "", "", "", 24, "", ""],    # neither Level nor quantity
                                      ["Data Cloud", LIBRARY, "Consultant", "", "", "", "", "", ""]))   # nothing stated
    lines = _lines(client, rev)
    assert [l["selected_complexity"] for l in lines.values()] == [2, 2, 2, 2]
    assert [Decimal(str(l["current_hours"])) for l in lines.values()] == [32, 50, 24, 0]
    assert lines[1]["adjusted_hours"] is None and Decimal(str(lines[2]["adjusted_hours"])) == 50
    assert "Scope Definition Worksheet" in lines[2]["adjustment_reason"]
    # (2.1.2, answer 17: hours are never "missing"; the row with nothing stated carries 0 until its Level and quantity are chosen)
    # CHANGED 2026-11-19 (the coordinator for the owner): a blank hours cell is not zero; the line lists "hours" as information
    assert [l["missing"] for l in lines.values()] == [["level"], ["level"], ["level", "quantity"], ["hours", "level", "quantity"]]
    assert [x["missing"] for x in out["incomplete_rows"]] == [["level"], ["level"], ["level", "quantity"], ["hours", "level", "quantity"]]
    assert calculate(client, rev).status_code == 200
    payload = _revision(client, rev)
    assert Decimal(str(payload["full_estimate"]["totals"]["scope_hours"])) == 32 + 50 + 24
    check = next(c for c in payload["checks"] if c["code"] == "INCOMPLETE_LINES")
    assert [n["needs"] for n in check["line_needs"]] == ["a level", "a level", "a level and a quantity", "hours, a level and a quantity"]


# ---- release 2.1.2: zero is a number (PLAN.md §53.9 answer 17) -------------------------------------------------

def test_an_explicit_zero_imports_as_zero_and_a_blank_hours_cell_is_information(client, conn, writer):
    """The owner: "Zero is also a number for hours please." A row with 0 hours imports as 0 with no flag (a library row's 0 is
    the worksheet's figure, an adjustment with the worksheet as its reason); a blank hours cell is reported in the import's
    answer as information, and its line lacks nothing."""
    _est, rev = make_estimate(client, name="names: zero hours")
    out = _import(client, rev, _sheet(SDW_HEADER,
                                      [PLATFORM, "Synthetic member portal", "Developer", "Medium", "", 1, 0, "", ""],
                                      [PLATFORM, "Synthetic loan dashboard", "Consultant", "Medium", "", 1, 12.5, "", ""],
                                      [PLATFORM, "Synthetic branch survey", "Developer", "Medium", "", 1, "", "", ""],
                                      ["Data Cloud", LIBRARY, "Consultant", 2, "", 1, 0, "", ""]))
    lines = _lines(client, rev)
    assert [Decimal(str(l["current_hours"])) for l in lines.values()] == [0, Decimal("12.5"), 0, 0]
    # CHANGED 2026-11-19 (the coordinator for the owner): a blank hours cell is not zero; the line lists "hours" as information; an explicit
    # 0 lists nothing. Neither blocks: the estimate calculates, and INCOMPLETE_LINES reports the blank cell once
    assert [l["missing"] for l in lines.values()] == [[], [], ["hours"], []]
    assert Decimal(str(lines[4]["adjusted_hours"])) == 0 and "Scope Definition Worksheet" in lines[4]["adjustment_reason"]
    assert [(x["row_no"], x["blank"], x["missing"]) for x in out["incomplete_rows"]] == [(3, ["hours"], ["hours"])]
    assert all(g["ok"] for g in _revision(client, rev)["gates"] if g["id"] not in ("G1", "G5"))
    assert calculate(client, rev).status_code == 200
    check = next(c for c in _revision(client, rev)["checks"] if c["code"] == "INCOMPLETE_LINES")
    assert not check["ok"] and check["line_needs"] == [{"line_no": 3, "needs": "hours"}]
    # the hours entered on the line: the blank is answered, nothing is listed
    line3 = lines[3]
    r = client.patch(f"/api/lines/{line3['line_id']}", headers=TESTER, json={"level_1_hours": 6, "level_2_hours": 6, "level_3_hours": 6})
    assert r.status_code == 200 and r.json()["missing"] == [] and Decimal(str(r.json()["current_hours"] if "current_hours" in r.json() else 6)) == 6
    assert _lines(client, rev)[3]["adjusted_hours"] is None and Decimal(str(_lines(client, rev)[3]["current_hours"])) == 6


# ---- release 2.1.2: the Scope Definition Worksheet's own layout (structure only; every value here is invented) -------

SDW_LAYOUT = ["Platform", "Requirement ID", "Requirement Name", "Scope Item", "Scope Item Label", "Scope Item Description",
              "Assumptions", "Role", "Level", "Estimating Factor", "Quantity", "Total Hours", "Boundary #"]


def test_the_worksheets_own_layout_lands_each_column_in_its_field(client, conn, writer):
    """The owner's worksheet layout, as measured by the coordinator (structure only): "NEW" in Scope Item for a custom item,
    its own name in Scope Item Label and its own description in Scope Item Description; the requirement it traces to; a
    numeric Level; a sizing note in Boundary #; hours of 0 meant as 0; blank rows after the table."""
    _est, rev = make_estimate(client, name="names: the worksheet layout")
    out = _import(client, rev, _sheet(SDW_LAYOUT,
        [PLATFORM, "REQ-01", "Synthetic member onboarding", "NEW", "Synthetic onboarding checklist",
         "A checklist that guides a synthetic member through onboarding", "Two member types", "Consultant", 2.0,
         "Per Item", 3, 36, "Checklists (3)"],
        [PLATFORM, "REQ-01", "Synthetic member onboarding", "NEW", "Synthetic welcome email",
         "An email sent when onboarding completes", "", "Developer", 1.0, "Fixed Estimate", 1, 0, ""],
        ["Data Cloud", "REQ-02", "Synthetic household view", LIBRARY, "Synthetic household rules",
         "Rules that group synthetic accounts into households", "Existing data model", "Consultant", 2.0, "Fixed Estimate", 1, 16, ""],
        [PLATFORM, "REQ-03", "Synthetic reporting", "NEW", "Synthetic branch dashboard",
         "A dashboard of synthetic branch activity", "", "Consultant", 2.0, "Custom Fields (x10)", 2, 12.5, "Fields (20)"],
        [], [], [], banner=False))
    assert (out["lines_created"], out["matched_count"], out["unmatched_count"], out["rows_skipped"]) == (4, 1, 3, [])
    lines = _lines(client, rev)
    assert [l["name_used"] for l in lines.values()] == ["Synthetic onboarding checklist", "Synthetic welcome email", LIBRARY,
                                                        "Synthetic branch dashboard"]
    assert [l["snap_template_name"] for l in lines.values()][:2] == ["Synthetic onboarding checklist", "Synthetic welcome email"]
    assert [Decimal(str(l["current_hours"])) for l in lines.values()] == [36, 0, 16, Decimal("12.5")]
    assert [l["missing"] for l in lines.values()] == [[], [], [], []]                    # 0 is a number
    first = lines[1]
    assert first["snap_description"] == "A checklist that guides a synthetic member through onboarding"   # the item's own
    # the assumptions are as written; the requirement and the sizing note are recognised and not used (the owner)
    assert first["snap_assumptions"] == "Two member types"
    assert first["story_name"] is None                     # the requirement and the boundary are not the estimate's (the owner)
    assert (first["snap_estimating_factor"], first["snap_role"], Decimal(str(first["quantity"]))) == ("Per Item", "Consultant", 3)
    assert Decimal(str(first["snap_level_2_hours"])) == 12                               # the per-unit base: 36 over 3
    assert lines[4]["snap_assumptions"] is None and lines[4]["story_name"] is None
    assert lines[4]["snap_estimating_factor"] == "Custom Fields (x10)"
    library = lines[3]
    assert library["line_kind"] == "GSIM" and library["selected_complexity"] == 2 and library["adjusted_hours"] is None
    # nothing is lost (the owner, PLAN.md §54.10): the library line keeps the library's name and description in its
    # snapshot; the row's label is its Scope Item Label (story_name), its assumptions and own description its deal assumptions
    assert library["snap_template_name"] == LIBRARY and library["name_used"] == LIBRARY
    assert library["story_name"] == "Synthetic household rules"
    assert library["deal_assumptions"] == "Existing data model\n\nScope Item Description: Rules that group synthetic accounts into households"
    assert out["incomplete_count"] == 0
    assert calculate(client, rev).status_code == 200
    assert Decimal(str(_revision(client, rev)["full_estimate"]["totals"]["scope_hours"])) == Decimal("64.5")
