"""The worksheet reader's parts (PLAN.md §54): formulas, Level letters, hours written as text, a column known by its
content, totals and headings, and the same reading for the same file. Synthetic workbooks only."""
import io

import openpyxl

from app.engine.normalise import key
from app.modules import sdw_reader

PLATFORMS = {key(p) for p in ("Financial Services Cloud", "MuleSoft", "Data Cloud", "fsc", "mule")}
LIBRARY = frozenset({sdw_reader.norm_name("API Specification Design (per API)")})


def _book(*sheets) -> bytes:
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for title, rows in sheets:
        ws = wb.create_sheet(title)
        for row in rows:
            ws.append(list(row))
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _read(data):
    return sdw_reader.read(data, PLATFORMS, library_names=LIBRARY)


HEADER = ["Platform", "Scope Item", "Role", "Level", "Quantity", "Total Hours"]


def test_a_formula_with_no_stored_value_is_evaluated_and_a_blank_reference_is_blank():
    data = _book(("Sheet1", [HEADER,
                             ["MuleSoft", "NEW", "Developer", 2, 3, '=IF(E2="","",E2*12.5)'],
                             ["MuleSoft", "NEW", "Developer", 2, None, '=IF(E3="","",E3*4)'],
                             ["MuleSoft", "NEW", "Developer", 2, 2, "=E4*7"]]))
    rows = _read(data).rows
    assert [r["hours"] for r in rows] == ["37.5", "", "14"]


def test_level_letters_and_case_and_hours_as_text():
    data = _book(("Sheet1", [HEADER,
                             ["MuleSoft", "NEW", "Developer", "h", 1, "16 h"],
                             ["MuleSoft", "NEW", "Developer", "L", 1, "1,200"],
                             ["MuleSoft", "NEW", "Developer", " Medium ", 1, "12 hrs"],
                             ["MuleSoft", "NEW", "Developer", "M", 1, "TBC"]]))
    rows = _read(data).rows
    assert [r["level"] for r in rows] == ["High", "Low", "Medium", "Medium"]
    assert [r["hours"] for r in rows] == ["16", "1200", "12", "TBC"]


def test_an_item_column_is_known_by_its_content_and_totals_and_headings_are_listed():
    data = _book(("Scope", [["Integration scope"],
                            ["Integration", "Platform", "Hours", "Role", "Complexity", "Qty"],
                            ["API Specification Design (per API)", "MuleSoft", 36, "Developer", "Medium", 2],
                            ["NEW - Core ledger sync", "Mule", 40, "Developer", "High", 1],
                            ["Subtotal", None, "=SUM(C3:C4)"],
                            []]))
    reading = _read(data)
    assert [(c["header"], c["field"]) for c in reading.columns][:3] == [("Integration", "scope_item"), ("Platform", "platform"), ("Hours", "hours")]
    assert [r["item"] for r in reading.rows] == ["API Specification Design (per API)", "NEW - Core ledger sync"]
    assert [s["reason"] for s in reading.skipped if s["reason"] != "header"] == ["a total or subtotal row"]


def test_a_grouping_column_is_recognised_and_not_used():
    data = _book(("Sheet1", [["Platform", "Story ID", "Story Name", "Scope Item", "Scope Item Label", "Role", "Total Hours"],
                             ["MuleSoft", "ST-1", "Synthetic story", "NEW", "Synthetic sync", "Developer", 8]]))
    reading = _read(data)
    kinds = {c["header"]: (c["field"], c.get("kind")) for c in reading.columns}
    assert kinds["Story ID"] == ("not used", "grouping") and kinds["Story Name"] == ("not used", "grouping")
    assert reading.rows[0]["story"] == "" and reading.rows[0]["label"] == "Synthetic sync"


def test_the_same_file_reads_the_same_every_time():
    data = _book(("Read me", [["Notes for the reader"]]),
                 ("Rates", [["Platform", "Role", "Rate"], ["MuleSoft", "Developer", 230]]),
                 ("SDW", [HEADER, ["fsc", "NEW", "Consultant", 1, 2, '=IF(E2="","",E2*6)']]))
    first, again = _read(data), _read(data)
    assert (first.rows, first.skipped, first.columns) == (again.rows, again.skipped, again.columns)
    assert first.sheet_names == ["SDW"] and first.rows[0]["hours"] == "12"
