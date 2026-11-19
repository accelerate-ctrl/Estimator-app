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
from conftest import TESTER, make_estimate, calculate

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
    # CHANGED 2026-11-19 (release 2.1.2, PLAN.md §53.9 answer 17, the owner: "The story and requirements are not needed in
    # the estimates"): a story column is recognised and not written to the line
    assert l4["story_name"] is None
    run = calculate(client, rev, TESTER).json()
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
    assert calculate(client, rev, TESTER).json()["scope_hours"] == 8

    # and it stays fractional when edited afterwards
    more = client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json={"quantity": 2.5})
    assert more.status_code == 200 and float(more.json()["quantity"]) == 2.5


def test_a_blank_worksheet_quantity_beside_a_stated_total_keeps_the_total_and_is_to_confirm(client, writer):
    """CHANGED 2026-11-19 (PLAN.md §53.9 answer 16, QA review of 2.1.1). From 2.1.0 a blank quantity gave the line no
    hours (adjusted to 0) until it was set. The owner's ruling: the changes affect the estimate only through the numbers
    the rules produce, and nothing is assumed silently. So, as 2.0.0 stored it, the line keeps the worksheet's total
    (quantity 1; here 16, the library's Level 2 hours, so no adjustment) and its quantity is to confirm, as information.
    A row with neither a quantity nor a total still carries no hours."""
    _, rev = make_estimate(client)
    out = client.post(
        f"/api/revisions/{rev}/imports", headers=TESTER,
        files={"file": ("sdw.xlsx", _one_row_sdw("", 16),
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    ).json()
    assert out["incomplete_rows"] == [{"row_no": 1, "line_no": 1, "blank": ["quantity"], "missing": ["quantity"]}]
    line = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"][0]
    assert line["missing"] == ["quantity"] and line["adjusted_hours"] is None and float(line["current_hours"]) == 16
    assert float(line["quantity"]) == 1
    _, rev = make_estimate(client, name="neither a quantity nor a total")
    out = client.post(
        f"/api/revisions/{rev}/imports", headers=TESTER,
        files={"file": ("sdw.xlsx", _one_row_sdw("", ""),
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    ).json()
    line = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"][0]
    # (2.1.2, answer 17: hours are never "missing"; the blank quantity is to confirm and the line carries 0 until it is)
    # (a blank hours cell lists "hours" as information, the coordinator for the owner, 2026-11-19)
    assert line["missing"] == ["hours", "quantity"] and float(line["adjusted_hours"]) == 0 and float(line["current_hours"]) == 0
    assert "row 1" in line["adjustment_reason"] and "quantity" in line["adjustment_reason"]


def test_export_requires_a_run_then_produces_the_workbook(client, writer, approved, conn):
    _, rev = make_estimate(client)
    # nothing saved: nothing to export
    r = client.post(f"/api/revisions/{rev}/export", headers=TESTER)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "NO_LINES"
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-037", "quantity": 3})
    # a saved line exports before any calculation (product owner, 2026-10-07): the workbook carries the
    # saved lines' working figures, says so, and cites no run
    working = client.post(f"/api/revisions/{rev}/export", headers=TESTER)
    assert working.status_code == 201, working.text
    assert working.json()["calculated"] is False
    wbw = openpyxl.load_workbook(io.BytesIO(client.get(working.json()["download_url"], headers=TESTER).content), data_only=True)
    assert "working figures" in wbw["Full Estimate"]["A3"].value
    summary_w = {r[0].value: r[1].value for r in wbw["Summary"].iter_rows(min_row=3) if r[0].value}
    assert summary_w["Total hours"] == 48 and summary_w["Figures"].startswith("Working figures")
    assert conn.execute("SELECT run_id FROM estimate.export_job WHERE export_id = %s", (working.json()["export_id"],)).fetchone()["run_id"] is None

    calculate(client, rev, TESTER)
    export = client.post(f"/api/revisions/{rev}/export", headers=TESTER).json()
    assert export["status"] == "DONE" and export["calculated"] is True

    download = client.get(export["download_url"], headers=TESTER)
    assert download.status_code == 200
    # saved under the project and the client, never as "estimate.xlsx"
    assert export["file_name"] == "Test estimate - Test client.xlsx"
    disposition = download.headers["content-disposition"]
    assert 'filename="Test estimate - Test client.xlsx"' in disposition
    assert "estimate.xlsx\"" not in disposition.replace("Test estimate - Test client.xlsx", "")
    wb = openpyxl.load_workbook(io.BytesIO(download.content), data_only=True)
    # version 2 (handoff_v2/docs/13 §11, as amended 2026-10-20): TRD-V2-EXP-002 fills Phases and adds Staffing and Lines traced
    # CHANGED 2026-11-19 (PLAN.md §53.9 answer 18): release 2.0.0's five sheets again
    assert wb.sheetnames == ["Full Estimate", "Summary", "Phases", "Staffing", "Lines traced"]   # TRD-EXP-001, TRD-V2-EXP-002
    full = wb["Full Estimate"]
    # the title block names the project and the client, and says the revision once
    assert full["A1"].value == "Test estimate"
    assert full["A2"].value == "Client: Test client"
    assert full["A3"].value.startswith("Revision 1 · exported ") and "working figures" not in full["A3"].value
    title_block = " ".join(str(full.cell(row=r, column=1).value or "") for r in (1, 2, 3))
    for noise in ("catalogue release", "rule", "version 1", "hours only"):
        assert noise not in title_block.lower(), noise
    # the header sits on row 5 under the title block, frozen, with a filter
    header = [c.value for c in full[5]]
    assert full.freeze_panes == "C6"
    assert full.auto_filter.ref.startswith("A5:")
    assert "Resolved Hours" in header and "Productised Offering" in header and "Description" in header
    assert "Story" not in header and "Kind" not in header and "Offerings" not in header
    # ONE offering column (PLAN.md §40): the mapping of record on this deal; the frozen attribution's
    # "primary" no longer travels beside it, where it could contradict it
    assert "Primary Offering" not in header and "Offering on this deal" not in header
    assert "Rate" not in header and "Revenue" not in header  # no financials in version 1
    # the figures read left to right as one calculation, resolved hours among them
    i = header.index("Estimating Factor")
    assert header[i:i + 6] == ["Estimating Factor", "Quantity", "Library Hours",
                               "Adjusted Hours", "Resolved Hours", "Review Flag"]
    row = [c.value for c in full[6]]
    line = dict(zip(header, row))
    assert line["SI_ID"] == "SI-DC-037" and line["Resolved Hours"] == 48
    # the sub-capabilities by name, never by catalogue code (product owner, 2026-10-12; PLAN.md §47)
    assert line["Sub-capabilities"] == "Identity Resolution & Unified Customer Profile"
    assert "P4C1" not in line["Sub-capabilities"]
    assert line["Library Hours"] == 16 and line["Quantity"] == 3
    # SI-DC-037 is a Fixed Estimate: at quantity 3 it resolves as 3 × 16, not
    # a flat 16, and it is flagged so a reviewer sees the quantity was deliberate
    assert line["Estimating Factor"] == "Fixed estimate"
    assert line["Review Flag"] == "Fixed with quantity"
    # the full source text travels with the line, not the short name alone
    source = client.get("/api/scope-items/SI-DC-037", headers=TESTER).json()
    assert line["Description"] == source["description"]
    # the workbook names the tier the way every screen does, so a reader never
    # has to work out whether "L2" meant a sub-capability or the middle hours
    assert line["Complexity"] == "Medium"
    # one offering — the productised offering of record on this deal, in the words the screens use
    assert line["Productised Offering"] and line["Productised Offering"].startswith("Data Modernization")
    # widths were set from the content, bounded per column
    widths = {h: full.column_dimensions[openpyxl.utils.get_column_letter(i + 1)].width for i, h in enumerate(header)}
    assert 40 <= widths["Description"] <= 70 and widths["Line"] <= 8
    # ONE total row, a formula, and no second row repeating the same number. CHANGED with P10 (PLAN.md §52.9): ten
    # spare rows for scope added in the workbook sit between the lines and the total, and the hours are formulas
    as_written = openpyxl.load_workbook(io.BytesIO(download.content))["Full Estimate"]
    below = [[c.value for c in r] for r in as_written.iter_rows(min_row=7, max_row=17)]
    labels = [r[0] for r in below if r[0]]
    assert labels == ["Total hours"], labels
    total = next(r for r in below if r[0] == "Total hours")[header.index("Resolved Hours")]
    assert isinstance(total, str) and total.startswith("=SUM(")
    assert as_written.cell(6, header.index("Resolved Hours") + 1).value.startswith("=IF(")   # (2.1.2: the Level hours are the line's figure; the resolved hours the formula)
    summary = {r[0].value: r[1].value for r in wb["Summary"].iter_rows(min_row=3) if r[0].value}
    assert wb["Summary"]["A1"].value == "Test estimate — Test client"
    # version 2 (handoff_v2/docs/13 §11, as amended 2026-10-20): the size is derived by the calculation (B3) — 48 build hours is Small
    assert summary["Total hours"] == 48 and summary["Overall size"] == "Small" and "Figures" not in summary
    assert "line 1" in summary["Review flags"]
    for noise in ("Scope hours", "Run", "Input hash", "Calculation rule", "Catalogue release"):
        assert noise not in summary, noise
    # version 2 (handoff_v2/docs/13 §11, as amended 2026-10-20): the once-reserved sheet carries the eight phases,
    # whose weeks sum to the run's total weeks (TRD-V2-EXP-002)
    assert wb["Phases"]["A1"].value == "Phases"
    phases = [(wb["Phases"].cell(row=r, column=1).value, wb["Phases"].cell(row=r, column=2).value) for r in range(4, 12)]
    assert len(phases) == 8 and all(isinstance(w, int) and w >= 0 for _, w in phases)
    fe = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["full_estimate"]
    assert sum(w for _, w in phases) == fe["derived"]["total_weeks"] and wb["Phases"]["A12"].value == "Total weeks"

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
        # CHANGED 2026-11-19 (release 2.1.2, PLAN.md §53.9 answer 17): the hours cell is blank, so the library's hours for
        # the Level read are taken; it held 0, which was "no hours" then and is a number now
        ws.append(["Data Cloud", DC_ITEM, "Consultant", level, "", 1, "", "", ""])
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
        None,        # unreadable is not turned into Medium any more (PLAN §52.5): the row is kept incomplete
    ]
    # every row's hours cell is blank (2.1.2, answer 17; see `_sdw_with_levels`): reported as information on each row
    assert [(x["row_no"], x["blank"]) for x in job["incomplete_rows"]] == [(n, ["hours"]) for n in range(1, 7)] + [(7, ["level", "hours"])]


def test_a_high_row_becomes_a_high_line(client, writer):
    _, rev = make_estimate(client)
    job = _upload_levels(client, rev, "High")
    client.post(f"/api/imports/{job['import_id']}/confirm", headers=TESTER, json={"override_reasons": {}})
    line = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"][0]
    assert line["selected_complexity"] == 3
    assert line["current_hours"] == 40  # SI-DC-037's High tier, not its Medium 16


# ---------------- a file a person picked is a file a person can get wrong ----------------

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _post(client, rev, data, name="worksheet.xlsx"):
    return client.post(f"/api/revisions/{rev}/imports", headers=TESTER,
                       files={"file": (name, data, XLSX)})


def test_an_unreadable_worksheet_is_the_persons_file_not_a_fault(client, writer):
    """A .csv renamed, a PDF, half a download. The governed importer thirty
    lines away answers 422 UNREADABLE_FILE for exactly this; the estimator's
    own path answered 500 with a traceback, on a core estimating flow."""
    _, rev = make_estimate(client)
    r = _post(client, rev, b"this is not a zip")
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "UNREADABLE_FILE"


def test_a_workbook_with_no_sheets_is_refused_the_same_way(client, writer, monkeypatch):
    """`wb.sheetnames[0]` raised IndexError on one, which was a 500 like any
    other. openpyxl will not *save* a sheetless workbook, so the workbook is
    stood in for — what is pinned here is the guard, not openpyxl."""
    from app.modules import imports as imports_module

    class Sheetless:
        sheetnames: list = []

        def close(self):
            pass

    # (2.1.2: the workbook is opened by the worksheet reader, `sdw_reader`)
    monkeypatch.setattr(imports_module.sdw_reader.openpyxl, "load_workbook", lambda *a, **k: Sheetless())
    _, rev = make_estimate(client)
    r = _post(client, rev, _sdw_bytes())
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "UNREADABLE_FILE"
    assert "no sheets" in r.json()["detail"]["rule"]


def test_a_worksheet_over_five_megabytes_is_refused_before_it_is_parsed(client, writer):
    """The governed importer has bounded this since it was written; the
    estimator's path read the whole upload and then issued statements per row
    against a 512 MiB container."""
    _, rev = make_estimate(client)
    r = _post(client, rev, b"x" * (5 * 1024 * 1024 + 1))
    assert r.status_code == 413
    assert r.json()["detail"]["code"] == "FILE_TOO_LARGE"


def test_a_worksheet_with_too_many_rows_is_refused(client, writer):
    from app.importing import MAX_ROWS
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Client Scope Definition"
    ws.append(["Platform", "Scope Item", "Role", "Level", "Quantity", "Total Hours"])
    for _ in range(MAX_ROWS + 5):
        ws.append(["Data Cloud", DC_ITEM, "Consultant", 2, 1, 16])
    buf = io.BytesIO()
    wb.save(buf)
    _, rev = make_estimate(client)
    r = _post(client, rev, buf.getvalue())
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "FILE_TOO_MANY_ROWS"


# ---------------- the signed, expiring download link ----------------

def _exported(client, rev):
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-037", "quantity": 1})
    calculate(client, rev, TESTER)
    return client.post(f"/api/revisions/{rev}/export", headers=TESTER).json()


def test_a_tampered_download_token_is_refused(client, writer, approved):
    _, rev = make_estimate(client)
    export = _exported(client, rev)
    url = export["download_url"]
    expires, mac = url.split("token=")[1].split(".", 1)
    forged = f"{url.split('?')[0]}?token={expires}.{'0' * len(mac)}"
    r = client.get(forged, headers=TESTER)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "DOWNLOAD_LINK_EXPIRED"


def test_an_expired_download_token_is_refused(client, writer, approved):
    from app import storage
    _, rev = make_estimate(client)
    export = _exported(client, rev)
    stale = storage.sign_download(str(export["export_id"]), ttl_seconds=-1)
    r = client.get(f"/api/exports/{export['export_id']}/file?token={stale}", headers=TESTER)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "DOWNLOAD_LINK_EXPIRED"


def test_a_token_signed_for_another_export_does_not_open_this_one(client, writer, approved):
    from app import storage
    _, rev = make_estimate(client)
    export = _exported(client, rev)
    other = storage.sign_download("00000000-0000-0000-0000-000000000000")
    r = client.get(f"/api/exports/{export['export_id']}/file?token={other}", headers=TESTER)
    assert r.status_code == 403


def test_an_expired_file_says_so_rather_than_failing(client, writer, approved, conn):
    """The record of an export outlives its file — the bucket expires objects
    and the workbook is rebuilt from the revision's own frozen snapshot."""
    from pathlib import Path
    _, rev = make_estimate(client)
    export = _exported(client, rev)
    uri = conn.execute("SELECT storage_uri FROM estimate.export_job WHERE export_id = %s",
                       (export["export_id"],)).fetchone()["storage_uri"]
    Path(uri.removeprefix("file://")).unlink()
    r = client.get(export["download_url"], headers=TESTER)
    assert r.status_code == 410 and r.json()["detail"]["code"] == "EXPORT_FILE_EXPIRED"


def test_exporting_after_the_lines_moved_prints_the_saved_lines_and_says_so(client, writer, approved):
    """A run that no longer describes the lines is not cited: the export carries the
    saved lines' working figures and marks them (product owner, 2026-10-07)."""
    _, rev = make_estimate(client)
    assert _exported(client, rev)["calculated"] is True
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-037", "quantity": 5})
    r = client.post(f"/api/revisions/{rev}/export", headers=TESTER)
    assert r.status_code == 201 and r.json()["calculated"] is False
    wb = openpyxl.load_workbook(io.BytesIO(client.get(r.json()["download_url"], headers=TESTER).content), data_only=True)
    assert "working figures" in wb["Full Estimate"]["A3"].value


def test_the_review_flag_and_adjustment_reason_columns_appear_only_when_a_line_carries_one(client, writer, approved):
    """No blank columns (product owner, 2026-10-07): the two optional columns are written only when some line has a value."""
    _, rev = make_estimate(client)
    # SI-DC-037 at quantity 1 is neither flagged nor adjusted
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-DC-037", "quantity": 1})
    wb = openpyxl.load_workbook(io.BytesIO(client.get(_exported(client, rev)["download_url"], headers=TESTER).content), data_only=True)
    header = [c.value for c in wb["Full Estimate"][5]]
    assert "Review Flag" not in header and "Adjustment Reason" not in header
    i = header.index("Estimating Factor")
    assert header[i:i + 6] == ["Estimating Factor", "Quantity", "Library Hours", "Adjusted Hours", "Resolved Hours", "Deal Assumptions"]
    as_written = openpyxl.load_workbook(io.BytesIO(client.get(_exported(client, rev)["download_url"], headers=TESTER).content))["Full Estimate"]
    total = next(r for r in as_written.iter_rows(min_row=7, max_row=20) if r[0].value == "Total hours")
    assert str(total[header.index("Resolved Hours")].value).startswith("=SUM(")
    # an adjustment with its reason brings the one column back, and only that one
    line_id = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"][0]["line_id"]
    client.patch(f"/api/lines/{line_id}", headers=TESTER, json={"adjusted_hours": 40, "adjustment_reason": "agreed on the call"})
    wb = openpyxl.load_workbook(io.BytesIO(client.get(_exported(client, rev)["download_url"], headers=TESTER).content), data_only=True)
    header = [c.value for c in wb["Full Estimate"][5]]
    assert "Adjustment Reason" in header and "Review Flag" not in header
    row = dict(zip(header, [c.value for c in wb["Full Estimate"][6]]))
    assert row["Adjustment Reason"] == "agreed on the call" and row["Resolved Hours"] == 40
