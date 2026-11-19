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
    assert g1["id"] == "G1" and not g1["ok"] and g1["lines"] == [1, 2] and g1["blocks"] is False
    # CHANGED 2026-11-19 (PLAN.md §53.9 answer 16): G1 informs; the estimate is calculated, the two lines adding nothing
    r = calculate(client, rev)
    assert r.status_code == 200 and d(r.json()["scope_hours"]) == 8
    check = next(c for c in client.get(f"/api/revisions/{rev}", headers=TESTER).json()["checks"] if c["code"] == "INCOMPLETE_LINES")
    assert not check["ok"] and check["lines"] == ["1", "2"]


def test_a_custom_lines_role_is_a_library_role_in_the_librarys_spelling(client, conn, writer):
    _est, rev = make_estimate(client, name="incomplete: role on the key")
    for typed, stored in ((" developer ", "Developer"), ("CHANGE  MANAGEMENT consultant", "Change Management Consultant"), ("architect", "Architect")):
        r = _custom(client, rev, template_name=f"Synthetic {stored}", platform=PLATFORM, role=typed, level_1_hours=1, level_2_hours=2, level_3_hours=3)
        assert r.status_code == 201 and r.json()["snap_role"] == stored, r.text
    r = _custom(client, rev, template_name="Synthetic tester", platform=PLATFORM, role="Tester", level_1_hours=1, level_2_hours=2, level_3_hours=3)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "UNKNOWN_ROLE"
    r = _custom(client, rev, template_name="Synthetic other platform", platform="Service Cloud", role="Developer", level_1_hours=1, level_2_hours=2, level_3_hours=3)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "UNKNOWN_PLATFORM"      # a platform, when given, is still a library platform


def test_an_incomplete_custom_line_is_completed_field_by_field_and_g1_clears(client, conn, writer):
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
    r = calculate(client, rev)                     # CHANGED 2026-11-19 (PLAN.md §53.9 answer 16): it was refused (G1); the line adds 0
    assert r.status_code == 200 and d(r.json()["scope_hours"]) == 320 + 160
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
    # CHANGED 2026-11-18 (PLAN.md §53.9 answer 12, migration 0028): the role is no longer among these. A library line's role
    # is chosen on the estimate (`chosen_role`, test_line_chosen_role.py) and its snapshot keeps the library's role
    for field in ({"template_name": "renamed"}, {"platform": PLATFORM}, {"level_2_hours": 1}):
        r = client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json=field)
        assert r.status_code == 422 and r.json()["detail"]["code"] == "SNAPSHOT_IS_THE_LIBRARYS", (field, r.text)
    r = client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json={"role": "Developer"})
    assert r.status_code == 200 and r.json()["snap_role"] == line["snap_role"]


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
    # CHANGED 2026-11-19 (PLAN.md §53.9 answer 16, QA review of 2.1.1): a blank or unreadable quantity beside a stated
    # total keeps the total (quantity 1, as 2.0.0 stored it) and is only to confirm; it used to carry 0 hours
    ([PLATFORM, "Synthetic intake form", "Developer", "Medium", "", "", 40, "", ""], ["quantity"], ["quantity"]),
    ([PLATFORM, "Synthetic intake form", "Developer", "Medium", "", "a few", 40, "", ""], ["quantity"], ["quantity"]),
    ([PLATFORM, "Synthetic intake form", "Developer", "Medium", "", 0, 40, "", ""], ["quantity"], ["quantity"]),
    ([PLATFORM, "Synthetic intake form", "Developer", "Medium", "", 2, "", "", ""], ["hours"], ["hours"]),
    ([PLATFORM, "Synthetic intake form", "Developer", "Medium", "", 2, "TBC", "", ""], ["hours"], ["hours"]),
    # the Level decides nothing for a custom line, so its blank is not reported (review of P6, I2)
    ([PLATFORM, "Synthetic intake form", "", "", "", "", "", "", ""], ["role", "quantity", "hours"], ["role", "hours"]),
    # a row the worksheet marks as new scope and names nowhere else is kept, and asks for a name: none is made up. (Up to
    # 2.1.0 this case was a row with no item at all; from 2.1.1 that row is not scope and is not imported, PLAN.md §53.9
    # answer 15, test_worksheet_names.py)
    ([PLATFORM, "NEW", "Developer", "Medium", "", 2, 40, "", ""], ["name"], ["name"]),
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
    if "hours" in missing:
        assert d(line["current_hours"]) == 0                                  # no figure is made up for the line
    else:
        assert d(line["current_hours"]) == d(row[6])                         # the worksheet's own total, nothing else
    g1 = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["gates"][0]
    assert not g1["ok"] and g1["lines"] == [1]
    stored = conn.execute("SELECT raw_role, raw_level, raw_quantity, raw_hours FROM estimate.import_row WHERE import_id = %s AND row_no = 1",
                          (out["import_id"],)).fetchone()
    assert stored["raw_role"] == str(row[2]) and stored["raw_level"] == str(row[3])   # the worksheet as written is kept beside the line
    assert stored["raw_quantity"] == str(row[5]) and stored["raw_hours"] == str(row[6])


@pytest.mark.parametrize("row,blank", [
    # (a blank Level beside a stated total keeps the total since 2.1.1, PLAN.md §53.9 answer 16: that case is in
    # test_worksheet_names.py::test_a_blank_level_beside_a_stated_total_keeps_the_total_and_asks_for_the_level)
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
    # the Level or the quantity the worksheet left blank is itself named as missing (review of P6, I1)
    missing = ["hours"] + [f for f in ("level", "quantity") if f in blank]
    assert out["matched_count"] == 1 and out["incomplete_rows"] == [{"row_no": 1, "line_no": 1, "blank": blank, "missing": missing}]
    line = _lines(client, rev)[1]
    assert line["line_kind"] == "GSIM" and line["si_id"] == "SI-DC-037" and line["snap_role"] == item["role_name"]
    assert d(line["adjusted_hours"]) == 0 and d(line["current_hours"]) == 0 and line["missing"] == missing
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
    assert [(x["row_no"], x["blank"]) for x in out["incomplete_rows"]] == [(1, ["role"]), (3, ["quantity", "hours"])]   # an unmatched row: its Level decides nothing (I2)
    again = client.get(f"/api/imports/{out['import_id']}", headers=TESTER).json()
    assert again["incomplete_count"] == 2 and [x["row_no"] for x in again["incomplete_rows"]] == [1, 3]
    audit = conn.execute("SELECT detail FROM audit.audit_event WHERE action = 'IMPORT_SDW' AND entity_id = %s", (str(out["import_id"]),)).fetchone()
    assert audit["detail"]["incomplete"] == 2


# ---- the review of P6 (REVIEW_P6_P8.md I1, I2, I3) ------------------------------------------------------

ITEM = "SI-DC-037"            # the library's tiers are 8 / 16 / 40 hours, its role Consultant


def _item(conn):
    return conn.execute("SELECT template_name, role_name, level_2_hours FROM gsim.scope_item WHERE si_id = %s", (ITEM,)).fetchone()


def _g1(client, rev):
    return client.get(f"/api/revisions/{rev}", headers=TESTER).json()["gates"][0]


def test_a_blank_level_stays_to_be_chosen_until_a_person_sets_it_and_clearing_the_adjustment_does_not_choose_it(client, conn, writer):
    """I1. The row names a library item, quantity 3, 48 hours, and no Level. The line holds the schema's
    Medium, which nobody chose. Clearing the adjustment used to make Medium the answer (16 × 3 = 48 hours,
    nothing missing). Now the line reads `level` as missing, and G1 holds the estimate, until the Level is
    set on the line, at Medium or at anything else."""
    item = _item(conn)
    _est, rev = make_estimate(client, name="import: a Level nobody chose")
    _import(client, rev, ["Data Cloud", item["template_name"], "Consultant", "", "", 3, 48, "", ""])
    line = _lines(client, rev)[1]
    # CHANGED 2026-11-19 (PLAN.md §53.9 answer 16): the stated 48 hours are kept at the schema's Medium, as 2.0.0 stored
    # them (16 × 3, so no adjustment); the line used to carry 0 hours until the adjustment was cleared
    assert line["missing"] == ["level"] and line["selected_complexity"] == 2 and line["adjusted_hours"] is None
    r = client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json={"clear_override": True})
    assert r.status_code == 200 and r.json()["missing"] == ["level"]             # the Level is still not chosen
    assert d(_lines(client, rev)[1]["current_hours"]) == 48 and _lines(client, rev)[1]["missing"] == ["level"]
    g1 = _g1(client, rev)
    assert not g1["ok"] and [(p["code"], p["lines"]) for p in g1["problems"]] == [("NO_LEVEL", [1])]
    # CHANGED 2026-11-19 (PLAN.md §53.9 answer 16): G1 informs; the line is calculated with its 48 hours, as 2.0.0 did
    made = calculate(client, rev)
    assert made.status_code == 200 and d(made.json()["scope_hours"]) == 48
    # a change of something else does not choose it
    assert client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json={"deal_assumptions": "as scoped"}).json()["missing"] == ["level"]
    # the person chooses Medium: the value the column already held, now a choice
    r = client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json={"selected_complexity": 2})
    assert r.status_code == 200 and r.json()["missing"] == [] and _g1(client, rev)["ok"]
    assert calculate(client, rev).status_code == 200


def test_a_blank_quantity_stays_to_be_chosen_and_a_new_revision_still_asks(client, conn, writer):
    item = _item(conn)
    _est, rev = make_estimate(client, name="import: a quantity nobody chose")
    out = _import(client, rev, ["Data Cloud", item["template_name"], "Consultant", "Medium", "", "", 16, "", ""])
    # CHANGED 2026-11-19 (PLAN.md §53.9 answer 16): the stated 16 hours are kept (quantity 1, as 2.0.0 stored it) and
    # the quantity is to confirm; the line used to carry 0 hours until it was completed
    assert out["incomplete_rows"][0]["missing"] == ["quantity"]
    line = _lines(client, rev)[1]
    assert line["adjusted_hours"] is None and d(line["current_hours"]) == 16 and d(line["quantity"]) == 1
    assert client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json={"clear_override": True}).json()["missing"] == ["quantity"]
    assert [(p["code"], p["lines"]) for p in _g1(client, rev)["problems"]] == [("NO_QUANTITY", [1])]
    # choosing the Level does not choose the quantity
    assert client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json={"selected_complexity": 3}).json()["missing"] == ["quantity"]
    # a new revision copies the line, and the copy still asks
    est = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["estimate_id"]
    copy = client.post(f"/api/estimates/{est}/revisions", headers=TESTER).json()
    copied = copy["lines"][0]
    assert copied["line_id"] != line["line_id"] and copied["missing"] == ["quantity"]
    assert not copy["gates"][0]["ok"]
    r = client.patch(f"/api/lines/{copied['line_id']}", headers=TESTER, json={"quantity": 1})          # one, chosen
    assert r.status_code == 200 and r.json()["missing"] == []
    assert _g1(client, copy["revision_id"])["ok"]


def test_a_line_added_by_hand_or_imported_complete_never_asks_for_its_level(client, conn, writer):
    item = _item(conn)
    _est, rev = make_estimate(client, name="import: nothing to choose")
    _import(client, rev, ["Data Cloud", item["template_name"], "Consultant", "Medium", "", 1, 16, "", ""])
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-038"})
    assert [l["missing"] for l in _lines(client, rev).values()] == [[], []] and _g1(client, rev)["ok"]


@pytest.mark.parametrize("level", ["", "sort of"])
def test_an_unmatched_row_with_a_blank_level_keeps_the_hours_and_quantity_the_worksheet_states(client, conn, writer, level):
    """I2. A custom line has one figure for every Level, so a blank Level is no reason to drop the row's
    own hours: 40 hours for a quantity of 2 is 20 a unit, 40 in all."""
    _est, rev = make_estimate(client, name="import: custom, no Level")
    out = _import(client, rev, [PLATFORM, "Synthetic intake form", "Developer", level, "", 2, 40, "", ""])
    assert out["incomplete_count"] == 0 and out["incomplete_rows"] == []
    line = _lines(client, rev)[1]
    assert line["line_kind"] == "CUSTOM" and line["missing"] == [] and d(line["quantity"]) == 2
    assert d(line["snap_level_2_hours"]) == 20 and d(line["current_hours"]) == 40 and line["adjusted_hours"] is None
    assert _g1(client, rev)["ok"]


def test_a_matched_rows_role_cell_that_differs_from_the_library_is_reported_and_the_librarys_role_is_used(client, conn, writer):
    """I3. Library roles are never relabelled: the line carries the library's role, and the import says the
    worksheet said otherwise. A blank cell, or the same role in another case, is not a difference."""
    item = _item(conn)
    assert item["role_name"] == "Consultant"
    _est, rev = make_estimate(client, name="import: a role that differs")
    out = _import(client, rev,
                  ["Data Cloud", item["template_name"], "developer", "Medium", "", 1, 16, "", ""],
                  ["Data Cloud", item["template_name"], "", "Medium", "", 1, 16, "", ""],
                  ["Data Cloud", item["template_name"], " CONSULTANT ", "Medium", "", 1, 16, "", ""])
    assert out["role_differences"] == [{"row_no": 1, "line_no": 1, "worksheet": "developer", "library": "Consultant"}]
    assert out["rows"][0]["role_used"] == {"worksheet": "developer", "library": "Consultant"} and "role_used" not in out["rows"][1]
    assert [l["snap_role"] for l in _lines(client, rev).values()] == ["Consultant"] * 3
    assert client.get(f"/api/imports/{out['import_id']}", headers=TESTER).json()["role_differences"][0]["row_no"] == 1


# ---- migration 0027: "not chosen" is a column of the line (PLAN.md §53.9 answer 5) -----------------------

def _stored(conn, line_id):
    return conn.execute("SELECT to_confirm, selected_complexity, quantity FROM estimate.estimate_line WHERE line_id = %s", (line_id,)).fetchone()


def _events(conn, line_id):
    return [r["event_type"] for r in conn.execute("SELECT event_type FROM insight.estimate_event WHERE line_id = %s ORDER BY event_id", (line_id,)).fetchall()]


def test_the_import_writes_what_is_still_to_choose_on_the_line_and_the_gate_does_not_depend_on_the_event_log(client, conn, writer):
    """The gate used to read the estimate's event log; with that log's rows gone it passed. It now reads the line."""
    item = _item(conn)
    _est, rev = make_estimate(client, name="import: the column")
    _import(client, rev,
            ["Data Cloud", item["template_name"], "Consultant", "", "", "", 16, "", ""],          # neither Level nor quantity
            ["Data Cloud", item["template_name"], "Consultant", "Medium", "", 1, 16, "", ""],    # everything stated
            [PLATFORM, "Synthetic intake form", "Developer", "", "", 2, 40, "", ""])              # custom: its Level decides nothing
    lines = _lines(client, rev)
    assert _stored(conn, lines[1]["line_id"])["to_confirm"] == ["level", "quantity"]
    assert _stored(conn, lines[2]["line_id"])["to_confirm"] is None and _stored(conn, lines[3]["line_id"])["to_confirm"] is None
    assert lines[1]["missing"] == ["level", "quantity"]           # CHANGED 2026-11-19: the stated 16 hours are kept (answer 16)
    # the LINE_ADDED event no longer carries a marker, and losing the log changes nothing
    added = conn.execute("SELECT after_value FROM insight.estimate_event WHERE line_id = %s AND event_type = 'LINE_ADDED'", (lines[1]["line_id"],)).fetchone()
    assert "to_confirm" not in added["after_value"]
    conn.execute("RESET ROLE")                                   # the application role may not delete from the log; the test's owner may
    conn.execute("DELETE FROM insight.estimate_event WHERE revision_id = %s", (rev,))
    conn.execute("SET ROLE estimator_app")
    assert _events(conn, lines[1]["line_id"]) == []
    assert client.patch(f"/api/lines/{lines[1]['line_id']}", headers=TESTER, json={"clear_override": True}).json()["missing"] == ["level", "quantity"]
    g1 = _g1(client, rev)
    assert not g1["ok"] and [(p["code"], p["lines"]) for p in g1["problems"]] == [("NO_LEVEL", [1]), ("NO_QUANTITY", [1])]
    assert calculate(client, rev).status_code == 200            # CHANGED 2026-11-19 (PLAN.md §53.9 answer 16): it was 409 (G1)


def test_setting_the_field_clears_its_member_at_any_value_and_writes_no_change_that_did_not_happen(client, conn, writer):
    item = _item(conn)
    _est, rev = make_estimate(client, name="import: clearing the column")
    _import(client, rev, ["Data Cloud", item["template_name"], "Consultant", "", "", "", 16, "", ""])
    line = _lines(client, rev)[1]
    before = _events(conn, line["line_id"])
    # the Level, at the value the column already holds: chosen, and no LINE_TIER_CHANGED event, because nothing changed
    r = client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json={"selected_complexity": 2})
    assert r.status_code == 200 and r.json()["missing"] == ["quantity"]       # CHANGED 2026-11-19: the stated 16 hours are kept
    assert _stored(conn, line["line_id"])["to_confirm"] == ["quantity"] and _events(conn, line["line_id"]) == before
    # clearing the adjusted hours chooses nothing
    client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json={"clear_override": True})
    assert _stored(conn, line["line_id"])["to_confirm"] == ["quantity"]
    # the quantity, at another value: chosen, the column empty again (NULL, never an empty list), and that change is an event
    r = client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json={"quantity": 3})
    assert r.json()["missing"] == [] and _stored(conn, line["line_id"])["to_confirm"] is None
    # CHANGED 2026-11-19: the line carries the worksheet's 16 hours, the library's Medium, so there was no adjustment to clear
    events = _events(conn, line["line_id"])
    assert events[:len(before)] == before and events[-1] == "LINE_QTY_CHANGED" and "LINE_TIER_CHANGED" not in events
    assert _g1(client, rev)["ok"]


def test_a_new_revision_copies_what_is_still_to_choose(client, conn, writer):
    item = _item(conn)
    est, rev = make_estimate(client, name="import: the copy carries the column")
    _import(client, rev, ["Data Cloud", item["template_name"], "Consultant", "", "", 2, 32, "", ""])
    copy = client.post(f"/api/estimates/{est}/revisions", headers=TESTER).json()
    copied = copy["lines"][0]
    # CHANGED 2026-11-19 (answer 16): the stated 32 hours are kept, so only the Level is to choose
    assert _stored(conn, copied["line_id"])["to_confirm"] == ["level"] and copied["missing"] == ["level"]
    assert _events(conn, copied["line_id"]) == []                                 # no event stands in for the column
