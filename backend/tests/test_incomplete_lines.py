"""Lines that can be saved incomplete and completed afterwards (PLAN.md §52.5, §52.6 row 3, §53.4 P6):
a custom line with no role chosen, no hours or a placeholder name; a worksheet import that fills no
blank; a library role resolved on the key; and a reason for adjusted hours that is optional.
Gate G1 keeps an incomplete estimate from being priced. Synthetic lines and worksheets only.
"""
import io

import openpyxl
import pytest
from conftest import TESTER, make_estimate
from refined_estimates import PLATFORM, SETTINGS, calculate, d, worked_estimate

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
HEADER = ["Platform", "Scope Item", "Role", "Level", "Estimating Factor", "Quantity", "Total Hours", "Assumptions", "Story Name"]


def _custom(client, rev, **fields):
    return client.post(f"/api/revisions/{rev}/lines/custom", headers=TESTER, json=fields)


def _lines(client, rev):
    return {l["line_no"]: l for l in client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"]}


def _worksheet(*rows) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Synthetic Scope Definition"
    ws.append(HEADER)
    for row in rows:
        ws.append(list(row))
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _import(client, rev, *rows):
    r = client.post(f"/api/revisions/{rev}/imports", headers=TESTER, files={"file": ("synthetic.xlsx", _worksheet(*rows), XLSX)})
    assert r.status_code == 201, r.text
    return r.json()


# ---- a custom line may be saved incomplete, and says what it lacks --------------------------------------
def test_a_custom_line_has_no_default_role(client, conn, writer):
    _est, rev = make_estimate(client, name="incomplete: no default role")
    r = _custom(client, rev, template_name="Synthetic referral form", platform=PLATFORM, level_1_hours=8, level_2_hours=8, level_3_hours=8)
    assert r.status_code == 201, r.text
    line = r.json()
    assert line["snap_role"] == "" and line["missing"] == ["role"]            # not "Consultant": nothing is chosen for the estimator
    assert _lines(client, rev)[1]["missing"] == ["role"]


def test_a_custom_line_saves_with_nothing_but_its_place_and_names_every_missing_field(client, conn, writer):
    _est, rev = make_estimate(client, name="incomplete: empty custom line")
    r = _custom(client, rev, template_name="NEW", platform="")
    assert r.status_code == 201, r.text
    assert r.json()["missing"] == ["role", "hours", "name", "platform"]
    r = _custom(client, rev, template_name="  unnamed ITEM ", platform=PLATFORM, role="Developer", level_1_hours=0, level_2_hours=0, level_3_hours=0)
    assert r.status_code == 201 and r.json()["missing"] == ["hours", "name"]
    r = _custom(client, rev, template_name="Synthetic complete line", platform=PLATFORM, role="Developer", level_1_hours=4, level_2_hours=8, level_3_hours=16)
    assert r.status_code == 201 and r.json()["missing"] == []
    payload = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    assert [l["missing"] for l in payload["lines"]] == [["role", "hours", "name", "platform"], ["hours", "name"], []]
    g1 = payload["gates"][0]
    assert g1["id"] == "G1" and not g1["ok"] and g1["lines"] == [1, 2]
    r = calculate(client, rev)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "ESTIMATE_GATES_FAILED"


def test_a_custom_lines_role_is_a_library_role_in_the_librarys_spelling(client, conn, writer):
    _est, rev = make_estimate(client, name="incomplete: role on the key")
    for typed, stored in ((" developer ", "Developer"), ("CHANGE  MANAGEMENT consultant", "Change Management Consultant"), ("architect", "Architect")):
        r = _custom(client, rev, template_name=f"Synthetic {stored}", platform=PLATFORM, role=typed, level_1_hours=1, level_2_hours=2, level_3_hours=3)
        assert r.status_code == 201 and r.json()["snap_role"] == stored, r.text
    r = _custom(client, rev, template_name="Synthetic tester", platform=PLATFORM, role="Tester", level_1_hours=1, level_2_hours=2, level_3_hours=3)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "UNKNOWN_ROLE"
    r = _custom(client, rev, template_name="Synthetic other platform", platform="Service Cloud", role="Developer", level_1_hours=1, level_2_hours=2, level_3_hours=3)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "UNKNOWN_PLATFORM"      # a platform, when given, is still a library platform


def test_an_incomplete_custom_line_is_completed_field_by_field_and_the_gate_lifts(client, conn, writer):
    _est, rev = worked_estimate(client, name="incomplete: completed")
    line = _custom(client, rev, template_name="NEW", platform="").json()
    assert line["missing"] == ["role", "hours", "name", "platform"]

    def patch(**fields):
        r = client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json=fields)
        assert r.status_code == 200, r.text
        return r.json()["missing"]

    assert patch(role="consultant") == ["hours", "name", "platform"]
    assert patch(template_name="Synthetic referral form") == ["hours", "platform"]
    assert patch(platform=PLATFORM) == ["hours"]
    assert calculate(client, rev).status_code == 409
    assert patch(level_1_hours=4, level_2_hours=8, level_3_hours=16) == []
    saved = _lines(client, rev)[3]
    assert (saved["snap_role"], saved["snap_template_name"], saved["snap_platform"], d(saved["snap_level_2_hours"])) == \
        ("Consultant", "Synthetic referral form", PLATFORM, 8)
    r = calculate(client, rev)
    assert r.status_code == 200 and d(r.json()["scope_hours"]) == 320 + 160 + 8
    # the fields of a custom line obey the same rules on the way in as at creation
    assert client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json={"role": "Tester"}).json()["detail"]["code"] == "UNKNOWN_ROLE"
    assert client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json={"platform": "Service Cloud"}).json()["detail"]["code"] == "UNKNOWN_PLATFORM"
    assert client.patch(f"/api/lines/{line['line_id']}", headers=TESTER,
                        json={"level_1_hours": 9, "level_2_hours": 8, "level_3_hours": 16}).json()["detail"]["code"] == "HOURS_NOT_MONOTONIC"


def test_a_library_lines_snapshot_cannot_be_rewritten_through_the_custom_fields(client, conn, writer):
    _est, rev = make_estimate(client, name="incomplete: library snapshot")
    line = client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-037"}).json()
    assert line["missing"] == []
    for field in ({"role": "Developer"}, {"template_name": "renamed"}, {"platform": PLATFORM}, {"level_2_hours": 1}):
        r = client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json=field)
        assert r.status_code == 422 and r.json()["detail"]["code"] == "SNAPSHOT_IS_THE_LIBRARYS", (field, r.text)


# ---- a reason for adjusted hours is optional (decision D30) ------------------------------------------------
def test_library_hours_are_adjusted_with_and_without_a_reason_and_those_without_are_counted(client, conn, writer):
    _est, rev = worked_estimate(client, name="incomplete: optional reason")
    with_reason = client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-037"}).json()
    without = client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-038"}).json()
    blank = client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-039"}).json()
    r = client.patch(f"/api/lines/{with_reason['line_id']}", headers=TESTER, json={"adjusted_hours": 6, "adjustment_reason": "the client supplies the test data"})
    assert r.status_code == 200 and r.json()["adjustment_reason"] == "the client supplies the test data"
    r = client.patch(f"/api/lines/{without['line_id']}", headers=TESTER, json={"adjusted_hours": 5})
    assert r.status_code == 200 and d(r.json()["adjusted_hours"]) == 5 and r.json()["adjustment_reason"] is None
    r = client.patch(f"/api/lines/{blank['line_id']}", headers=TESTER, json={"adjusted_hours": 4, "adjustment_reason": "   "})
    assert r.status_code == 200 and r.json()["adjustment_reason"] is None           # a blank reason is no reason, never ''
    v = client.post(f"/api/revisions/{rev}/validate", headers=TESTER).json()
    assert v["adjusted_without_reason"] == 2
    assert sorted((w["line_no"], w["has_reason"]) for w in v["warnings"] if w["warning"] == "OVERRIDE_PRESENT") == [(3, True), (4, False), (5, False)]
    calc = calculate(client, rev)
    assert calc.status_code == 200 and calc.json()["adjusted_without_reason"] == 2
    assert d(calc.json()["scope_hours"]) == 320 + 160 + 6 + 5 + 4
    assert client.get(f"/api/revisions/{rev}", headers=TESTER).json()["adjusted_without_reason"] == 2
    # a reason can be added later, changed, and removed again; the hours stand
    r = client.patch(f"/api/lines/{without['line_id']}", headers=TESTER, json={"adjustment_reason": "agreed in scoping"})
    assert r.status_code == 200 and r.json()["adjustment_reason"] == "agreed in scoping" and d(r.json()["adjusted_hours"]) == 5
    r = client.patch(f"/api/lines/{without['line_id']}", headers=TESTER, json={"adjustment_reason": ""})
    assert r.status_code == 200 and r.json()["adjustment_reason"] is None and d(r.json()["adjusted_hours"]) == 5


def test_the_dropped_constraint_is_no_longer_an_error_of_the_application():
    from app import errors
    assert "line_override_needs_reason" not in errors.CONSTRAINT_RULES
    assert "line_resolution_override_needs_reason" in errors.CONSTRAINT_RULES       # the offering override keeps its rule


# ---- the worksheet import fills no blank (PLAN §52.5, §52.6 row 3) -------------------------------------------
def test_a_complete_worksheet_row_is_a_complete_line_and_its_role_is_in_the_librarys_spelling(client, conn, writer):
    _est, rev = make_estimate(client, name="import: complete rows")
    out = _import(client, rev,
                  [PLATFORM, "Synthetic intake form", "developer", "Medium", "", 2, 40, "", ""],
                  [PLATFORM, "Synthetic branch report", " CONSULTANT ", 2, "", 1, 12, "", ""])
    assert out["lines_created"] == 2 and out["incomplete_count"] == 0 and out["incomplete_rows"] == []
    lines = _lines(client, rev)
    assert [(l["snap_role"], l["missing"]) for l in lines.values()] == [("Developer", []), ("Consultant", [])]
    assert d(lines[1]["current_hours"]) == 40 and d(lines[2]["current_hours"]) == 12
    v = client.post(f"/api/revisions/{rev}/validate", headers=TESTER).json()
    assert [g["id"] for g in v["gates"] if not g["ok"]] == ["G5"]                   # nothing about the lines stands in the way


@pytest.mark.parametrize("row,blank,missing", [
    ([PLATFORM, "Synthetic intake form", "", "Medium", "", 2, 40, "", ""], ["role"], ["role"]),
    ([PLATFORM, "Synthetic intake form", "Tester", "Medium", "", 2, 40, "", ""], ["role"], ["role"]),          # not a library role: not chosen
    ([PLATFORM, "Synthetic intake form", "Developer", "", "", 2, 40, "", ""], ["level"], ["hours"]),
    ([PLATFORM, "Synthetic intake form", "Developer", "sort of", "", 2, 40, "", ""], ["level"], ["hours"]),
    ([PLATFORM, "Synthetic intake form", "Developer", "Medium", "", "", 40, "", ""], ["quantity"], ["hours"]),
    ([PLATFORM, "Synthetic intake form", "Developer", "Medium", "", "a few", 40, "", ""], ["quantity"], ["hours"]),
    ([PLATFORM, "Synthetic intake form", "Developer", "Medium", "", 0, 40, "", ""], ["quantity"], ["hours"]),
    ([PLATFORM, "Synthetic intake form", "Developer", "Medium", "", 2, "", "", ""], ["hours"], ["hours"]),
    ([PLATFORM, "Synthetic intake form", "Developer", "Medium", "", 2, "TBC", "", ""], ["hours"], ["hours"]),
    ([PLATFORM, "Synthetic intake form", "", "", "", "", "", "", ""], ["role", "level", "quantity", "hours"], ["role", "hours"]),
    ([PLATFORM, "", "Developer", "Medium", "", 2, 40, "", ""], ["name"], ["name"]),
])
def test_an_unmatched_row_with_a_blank_is_kept_incomplete_and_nothing_is_filled(client, conn, writer, row, blank, missing):
    _est, rev = make_estimate(client, name="import: a blank")
    out = _import(client, rev, row, [PLATFORM, "Synthetic branch report", "Consultant", 2, "", 1, 12, "", ""])
    assert out["lines_created"] == 2 and out["incomplete_count"] == 1
    assert out["incomplete_rows"] == [{"row_no": 1, "line_no": 1, "blank": blank, "missing": missing}]
    line = _lines(client, rev)[1]
    assert line["line_kind"] == "CUSTOM" and line["missing"] == missing
    if "role" in blank:
        assert line["snap_role"] == ""                                        # never "Consultant"
    if set(blank) & {"level", "quantity", "hours"}:
        assert d(line["current_hours"]) == 0                                  # no figure is made up for the line
    g1 = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["gates"][0]
    assert not g1["ok"] and g1["lines"] == [1]
    stored = conn.execute("SELECT raw_role, raw_level, raw_quantity, raw_hours FROM estimate.import_row WHERE import_id = %s AND row_no = 1",
                          (out["import_id"],)).fetchone()
    assert stored["raw_role"] == str(row[2]) and stored["raw_level"] == str(row[3])   # the worksheet as written is kept beside the line
    assert stored["raw_quantity"] == str(row[5]) and stored["raw_hours"] == str(row[6])


@pytest.mark.parametrize("row,blank", [
    (["Data Cloud", "{item}", "Consultant", "", "", 1, 16, "", ""], ["level"]),
    (["Data Cloud", "{item}", "Consultant", 2, "", "", 16, "", ""], ["quantity"]),
    (["Data Cloud", "{item}", "Consultant", 2, "", 1, "n/a", "", ""], ["hours"]),
    (["Data Cloud", "{item}", "Consultant", 2, "", 1, "", "", ""], ["hours"]),
])
def test_a_matched_row_with_a_blank_is_a_library_line_with_no_hours_until_it_is_completed(client, conn, writer, row, blank):
    """A row that names a library item is still that item's line (its snapshot and its attribution are the
    library's). Without a Level, a quantity or readable hours the worksheet does not say how many hours it
    means, so the line carries none: its hours are adjusted to 0 with the reason naming what the row lacks,
    and gate G1 holds the estimate until the estimator sets it."""
    item = conn.execute("SELECT template_name, role_name FROM gsim.scope_item WHERE si_id = 'SI-DC-037'").fetchone()
    _est, rev = make_estimate(client, name="import: matched with a blank")
    out = _import(client, rev, [c.format(item=item["template_name"]) if isinstance(c, str) else c for c in row])
    assert out["matched_count"] == 1 and out["incomplete_rows"] == [{"row_no": 1, "line_no": 1, "blank": blank, "missing": ["hours"]}]
    line = _lines(client, rev)[1]
    assert line["line_kind"] == "GSIM" and line["si_id"] == "SI-DC-037" and line["snap_role"] == item["role_name"]
    assert d(line["adjusted_hours"]) == 0 and d(line["current_hours"]) == 0 and line["missing"] == ["hours"]
    assert "row 1" in line["adjustment_reason"] and all(word in line["adjustment_reason"].lower() for word in blank)
    # completed the ordinary way: the estimator chooses the level and the quantity and clears the adjustment
    r = client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json={"selected_complexity": 3, "quantity": 2, "clear_override": True})
    assert r.status_code == 200 and r.json()["missing"] == []
    assert d(_lines(client, rev)[1]["current_hours"]) == d(line["snap_level_3_hours"]) * 2


def test_a_matched_row_with_everything_is_unchanged_and_a_row_with_neither_item_role_nor_hours_is_not_a_scope_row(client, conn, writer):
    item = conn.execute("SELECT template_name, level_2_hours FROM gsim.scope_item WHERE si_id = 'SI-DC-037'").fetchone()
    _est, rev = make_estimate(client, name="import: matched and a heading row")
    out = _import(client, rev,
                  ["Data Cloud", item["template_name"], "Consultant", 2, "", 3, float(item["level_2_hours"]) * 3, "", ""],
                  ["Data Cloud", "", "", "", "", "", "", "", ""])                 # a heading or spacer row that happens to carry a platform
    assert out["lines_created"] == 1 and out["incomplete_count"] == 0
    line = _lines(client, rev)[1]
    assert line["adjusted_hours"] is None and line["missing"] == [] and d(line["current_hours"]) == d(item["level_2_hours"]) * 3


def test_the_import_summary_counts_the_incomplete_rows_and_the_import_can_be_read_back(client, conn, writer):
    _est, rev = make_estimate(client, name="import: summary")
    out = _import(client, rev,
                  [PLATFORM, "Synthetic intake form", "", "Medium", "", 2, 40, "", ""],
                  [PLATFORM, "Synthetic branch report", "Consultant", 2, "", 1, 12, "", ""],
                  [PLATFORM, "Synthetic sync job", "Developer", "", "", "", "", "", ""])
    assert (out["lines_created"], out["incomplete_count"]) == (3, 2)
    assert [(x["row_no"], x["blank"]) for x in out["incomplete_rows"]] == [(1, ["role"]), (3, ["level", "quantity", "hours"])]
    again = client.get(f"/api/imports/{out['import_id']}", headers=TESTER).json()
    assert again["incomplete_count"] == 2 and [x["row_no"] for x in again["incomplete_rows"]] == [1, 3]
    audit = conn.execute("SELECT detail FROM audit.audit_event WHERE action = 'IMPORT_SDW' AND entity_id = %s", (str(out["import_id"]),)).fetchone()
    assert audit["detail"]["incomplete"] == 2
