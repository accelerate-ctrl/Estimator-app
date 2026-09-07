"""SDW import (prototype parse semantics, preview, confirm) and Excel export."""
import io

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


def test_import_parses_and_matches_like_the_prototype(client, writer):
    _, rev = make_estimate(client)
    job = _upload(client, rev)
    assert job["sheet_name"] == "Client Scope Definition"
    assert job["status"] == "PARSED"
    assert (job["matched_count"], job["unmatched_count"]) == (3, 1)
    by_row = {r["row_no"]: r for r in job["rows"]}
    assert by_row[1]["match_method"] == "PLATFORM_AND_NAME" and by_row[1]["override_detected"] is False
    assert by_row[2]["match_method"] == "PLATFORM_AND_NAME" and by_row[2]["override_detected"] is True
    assert by_row[2]["matched_si_id"] == "SI-DC-037"  # leading "new –" marker stripped before matching
    assert by_row[3]["match_method"] == "NAME_ONLY"
    assert by_row[4]["match_method"] == "NONE" and by_row[4]["matched_si_id"] is None


def test_confirm_requires_a_reason_for_each_override(client, writer):
    _, rev = make_estimate(client)
    job = _upload(client, rev)
    r = client.post(f"/api/imports/{job['import_id']}/confirm", headers=TESTER, json={"override_reasons": {}})
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "OVERRIDE_NEEDS_REASON"
    assert r.json()["detail"]["rows"] == [2]
    # nothing was written to the revision
    assert client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"] == []


def test_confirm_writes_matched_custom_and_override_lines(client, writer):
    _, rev = make_estimate(client)
    job = _upload(client, rev)
    done = client.post(
        f"/api/imports/{job['import_id']}/confirm", headers=TESTER,
        json={"override_reasons": {"2": "from worksheet"}},
    ).json()
    assert done["status"] == "CONFIRMED" and done["lines_created"] == 4
    lines = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"]
    l1, l2, l3, l4 = lines
    assert l1["si_id"] == "SI-DC-037" and l1["quantity"] == 3 and l1["adjusted_hours"] is None
    assert l2["adjusted_hours"] == 99 and l2["adjustment_reason"] == "from worksheet"
    assert l3["si_id"] == "SI-DC-037" and l3["selected_complexity"] == 1
    assert l4["line_kind"] == "CUSTOM" and l4["si_id"] is None
    assert l4["snap_level_2_hours"] == 10  # per-unit base: 20 hours / qty 2
    assert l4["story_name"] == "CUST-1"
    run = client.post(f"/api/revisions/{rev}/calculate", headers=TESTER).json()
    assert run["scope_hours"] == 48 + 99 + 8 + 20
    # confirming twice does not duplicate
    again = client.post(f"/api/imports/{job['import_id']}/confirm", headers=TESTER,
                        json={"override_reasons": {"2": "x"}})
    assert again.status_code == 409


def test_reject_writes_nothing(client, writer):
    _, rev = make_estimate(client)
    job = _upload(client, rev)
    assert client.post(f"/api/imports/{job['import_id']}/reject", headers=TESTER).json()["status"] == "REJECTED"
    assert client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"] == []


def test_export_requires_a_run_then_produces_the_workbook(client, writer, approved):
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
    assert wb.sheetnames == ["Full Estimate", "Phases"]
    full = wb["Full Estimate"]
    header = [c.value for c in full[4]]
    assert "Resolved Hours" in header and "Offerings" in header
    assert "Rate" not in header and "Revenue" not in header  # no financials in version 1
    row = [c.value for c in full[5]]
    line = dict(zip(header, row))
    assert line["SI_ID"] == "SI-DC-037" and line["Resolved Hours"] == 48
    # the workbook names the tier the way every screen does, so a reader never
    # has to work out whether "L2" meant a sub-capability or the middle hours
    assert line["Complexity"] == "Medium"
    assert "OFF-AGENTIC-WORKFORCE" in line["Offerings"]
    phases_note = wb["Phases"]["A1"].value
    assert "version 2" in phases_note

    bad = client.get(f"/api/exports/{export['export_id']}/file?token=0.deadbeef", headers=TESTER)
    assert bad.status_code == 403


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
