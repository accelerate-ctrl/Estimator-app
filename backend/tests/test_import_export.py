"""SDW import and Excel export.

A Scope Definition Worksheet is the agreed output of requirements and scoping,
so it is the scope rather than a proposal about it: uploading it produces
ordinary estimate lines in one step, editable like any other. Where its hours
differ from the library's the line arrives adjusted, with the worksheet itself
recorded as the reason — the rule that an adjustment carries a reason still
holds, the application just writes the one the file already gives.
"""
import io
from pathlib import Path

import openpyxl
from conftest import TESTER, make_estimate

DC_ITEM = "Identity Resolution Ruleset - Accounts & Households"  # SI-DC-037, tiers 8/16/40


def _sdw_bytes() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Client Scope Definition"
    ws.append(["Some banner text"])
    ws.append([])
    ws.append(["Platform", "Scope Item", "Role", "Level", "Estimating Factor",
               "Quantity", "Total Hours", "Assumptions", "Story Name"])
    ws.append(["Data Cloud", DC_ITEM, "Consultant", 2, "", 3, 48, "", "IDRES-1"])          # exact match, 16x3, no override
    ws.append(["Data Cloud", f"new – {DC_ITEM}", "Consultant", 2, "", 1, 99, "", ""])       # marker stripped, override 99 vs 16
    ws.append(["Salesforce Data Cloud", DC_ITEM, "Consultant", 1, "", 1, 8, "", ""])        # wrong platform -> NAME_ONLY
    ws.append(["Data Cloud", "Totally Custom Thing", "Consultant", 2, "Per unit", 2, 20, "custom work", "CUST-1"])  # no match
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def _upload(client, rev):
    return client.post(
        f"/api/revisions/{rev}/imports", headers=TESTER,
        files={"file": ("sdw.xlsx", _sdw_bytes(),
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    ).json()


def test_a_worksheet_becomes_estimate_lines_in_one_step(client, writer):
    _, rev = make_estimate(client)
    job = _upload(client, rev)
    assert job["sheet_name"] == "Client Scope Definition"
    assert job["status"] == "CONFIRMED"                     # no preview to confirm
    assert (job["matched_count"], job["unmatched_count"]) == (3, 1)
    assert job["lines_created"] == 4

    by_row = {r["row_no"]: r for r in job["rows"]}
    assert by_row[1]["match_method"] == "PLATFORM_AND_NAME" and by_row[1]["override_detected"] is False
    assert by_row[2]["match_method"] == "PLATFORM_AND_NAME" and by_row[2]["override_detected"] is True
    assert by_row[2]["matched_si_id"] == "SI-DC-037"        # leading "new –" marker stripped before matching
    assert by_row[3]["match_method"] == "NAME_ONLY"
    assert by_row[4]["match_method"] == "NONE" and by_row[4]["matched_si_id"] is None

    lines = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"]
    l1, l2, l3, l4 = lines
    assert l1["si_id"] == "SI-DC-037" and l1["quantity"] == 3 and l1["adjusted_hours"] is None
    assert l3["si_id"] == "SI-DC-037" and l3["selected_complexity"] == 1
    assert l4["line_kind"] == "CUSTOM" and l4["si_id"] is None
    assert l4["snap_level_2_hours"] == 10                   # per-unit base: 20 hours / qty 2
    assert l4["story_name"] == "CUST-1"
    run = client.post(f"/api/revisions/{rev}/calculate", headers=TESTER).json()
    assert run["scope_hours"] == 48 + 99 + 8 + 20


def test_the_worksheets_own_hours_are_never_refused(client, writer):
    """Row 2 scopes 99 hours where the library says 16. That is the point of a
    worksheet: it carries what requirements and scoping agreed. The import used
    to stop and demand a typed reason for it, which blocked the whole file."""
    _, rev = make_estimate(client)
    _upload(client, rev)
    line = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"][1]
    assert line["adjusted_hours"] == 99
    assert "Scope Definition Worksheet" in line["adjustment_reason"]
    assert "sdw.xlsx" in line["adjustment_reason"] and "row 2" in line["adjustment_reason"]


def test_an_imported_line_is_an_ordinary_line(client, writer):
    """Nothing about an imported line is special afterwards: its hours, tier and
    quantity are editable exactly as a line added from the catalogue is."""
    _, rev = make_estimate(client)
    _upload(client, rev)
    line = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"][1]

    changed = client.patch(f"/api/lines/{line['line_id']}", headers=TESTER,
                           json={"adjusted_hours": 120, "adjustment_reason": "two legacy systems in scope"})
    assert changed.status_code == 200
    assert changed.json()["adjusted_hours"] == 120

    # and it can be put back on the library's hours
    cleared = client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json={"clear_override": True})
    assert cleared.status_code == 200 and cleared.json()["adjusted_hours"] is None


def _one_row_sdw(quantity, hours) -> bytes:
    """A worksheet with a single matched row, so a quantity can be varied without
    disturbing the totals the other tests assert on."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Client Scope Definition"
    ws.append(["Platform", "Scope Item", "Role", "Level", "Estimating Factor",
               "Quantity", "Total Hours", "Assumptions", "Story Name"])
    ws.append(["Data Cloud", DC_ITEM, "Consultant", 2, "", quantity, hours, "", ""])
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def test_a_worksheet_quantity_may_be_fractional(client, writer):
    """Scoping does not always land on whole units — half a day of configuration,
    2.5 integrations. estimate_line.quantity is numeric(10,2) and always was."""
    _, rev = make_estimate(client)
    client.post(
        f"/api/revisions/{rev}/imports", headers=TESTER,
        files={"file": ("sdw.xlsx", _one_row_sdw(0.5, 8),
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    line = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"][0]
    assert float(line["quantity"]) == 0.5          # not rounded up to a whole unit
    assert line["adjusted_hours"] is None          # 16 x 0.5 is exactly the worksheet's 8
    assert client.post(f"/api/revisions/{rev}/calculate", headers=TESTER).json()["scope_hours"] == 8

    # and it stays fractional when edited afterwards
    more = client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json={"quantity": 2.5})
    assert more.status_code == 200 and float(more.json()["quantity"]) == 2.5


def test_a_blank_worksheet_quantity_still_means_one(client, writer):
    _, rev = make_estimate(client)
    client.post(
        f"/api/revisions/{rev}/imports", headers=TESTER,
        files={"file": ("sdw.xlsx", _one_row_sdw("", 16),
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    line = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"][0]
    assert float(line["quantity"]) == 1


def test_export_requires_a_run_then_produces_the_workbook(client, writer, approved, conn):
    _, rev = make_estimate(client)
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-037", "quantity": 3})
    r = client.post(f"/api/revisions/{rev}/export", headers=TESTER)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "NO_CALCULATION_RUN"

    client.post(f"/api/revisions/{rev}/calculate", headers=TESTER)
    export = client.post(f"/api/revisions/{rev}/export", headers=TESTER).json()
    assert export["status"] == "DONE"

    download = client.get(export["download_url"], headers=TESTER)
    assert download.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(download.content))
    assert wb.sheetnames == ["Full Estimate", "Summary", "Phases"]
    full = wb["Full Estimate"]
    # the header sits on row 5 under the title block, frozen, with a filter
    header = [c.value for c in full[5]]
    assert full.freeze_panes == "C6"
    assert full.auto_filter.ref.startswith("A5:")
    assert "Resolved Hours" in header and "Primary Offering" in header and "Description" in header
    assert "Story" not in header and "Kind" not in header and "Offerings" not in header
    assert "Rate" not in header and "Revenue" not in header  # no financials in version 1
    row = [c.value for c in full[6]]
    line = dict(zip(header, row))
    assert line["SI_ID"] == "SI-DC-037" and line["Resolved Hours"] == 48
    assert line["Library Hours"] == 16 and line["Quantity"] == 3
    # the full source text travels with the line, not the short name alone
    source = client.get("/api/scope-items/SI-DC-037", headers=TESTER).json()
    assert line["Description"] == source["description"]
    # the workbook names the tier the way every screen does, so a reader never
    # has to work out whether "L2" meant a sub-capability or the middle hours
    assert line["Complexity"] == "Medium"
    # one offering — the primary — not the derived list
    assert line["Primary Offering"] and "," not in line["Primary Offering"].split("(")[0]
    assert "OFF-" in line["Primary Offering"]
    # widths were set from the content, bounded per column
    widths = {h: full.column_dimensions[openpyxl.utils.get_column_letter(i + 1)].width for i, h in enumerate(header)}
    assert 40 <= widths["Description"] <= 70 and widths["Line"] <= 8
    # a totals row with a formula, and the calculated figure beside it
    totals = [[c.value for c in r] for r in full.iter_rows(min_row=7, max_row=9)]
    assert any(r[0] == "Total" and isinstance(r[header.index("Resolved Hours")], str)
               and r[header.index("Resolved Hours")].startswith("=SUM(") for r in totals)
    summary = {r[0].value: r[1].value for r in wb["Summary"].iter_rows(min_row=3) if r[0].value}
    assert summary["Scope hours"] == 48 and summary["Overall size"] == "Medium"
    phases_note = wb["Phases"]["A1"].value
    assert "version 2" in phases_note

    bad = client.get(f"/api/exports/{export['export_id']}/file?token=0.deadbeef", headers=TESTER)
    assert bad.status_code == 403

    # The exports bucket expires its objects, because a workbook is rebuilt
    # from the revision's own frozen snapshot on demand. The export RECORD
    # outlives the file, so the download says so instead of failing on it.
    uri = conn.execute("SELECT storage_uri FROM estimate.export_job WHERE export_id = %s",
                       (export["export_id"],)).fetchone()["storage_uri"]
    Path(uri.removeprefix("file://")).unlink()
    gone = client.get(export["download_url"], headers=TESTER)
    assert gone.status_code == 410 and gone.json()["detail"]["code"] == "EXPORT_FILE_EXPIRED"


# ---- the Level column speaks the words the application shows ---------------
# The interface names the complexity tiers Low, Medium and High, so an
# estimator writes those words back into the worksheet's Level column. They used
# to parse as a number, fail, and fall silently to Medium — every High row
# arriving as Medium with no sign that anything had been misread.

def _sdw_with_levels(*levels) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Client Scope Definition"
    ws.append(["Platform", "Scope Item", "Role", "Level", "Estimating Factor",
               "Quantity", "Total Hours", "Assumptions", "Story Name"])
    for level in levels:
        ws.append(["Data Cloud", DC_ITEM, "Consultant", level, "", 1, 0, "", ""])
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def _upload_levels(client, rev, *levels):
    return client.post(
        f"/api/revisions/{rev}/imports", headers=TESTER,
        files={"file": ("sdw.xlsx", _sdw_with_levels(*levels),
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    ).json()


def test_level_column_is_read_by_word_as_well_as_by_number(client, writer):
    _, rev = make_estimate(client)
    job = _upload_levels(client, rev, "Low", "Medium", "High", "moderate", 3, "L1", "nonsense")
    assert [r["complexity"] for r in job["rows"]] == [
        "Low", "Medium", "High",
        "Medium",    # the label this application used to use for tier 2
        "High",      # a plain number still reads as it always did
        "Low",       # and so does the notation the interface no longer uses
        "Medium",    # unreadable falls back, as the prototype's parse did
    ]


def test_a_high_row_becomes_a_high_line(client, writer):
    _, rev = make_estimate(client)
    job = _upload_levels(client, rev, "High")
    client.post(f"/api/imports/{job['import_id']}/confirm", headers=TESTER, json={"override_reasons": {}})
    line = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"][0]
    assert line["selected_complexity"] == 3
    assert line["current_hours"] == 40  # SI-DC-037's High tier, not its Medium 16
