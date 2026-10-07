"""The estimating factor is binary, and a fixed row counted more than once is
flagged rather than bent (product owner, 2026-09-30).

Three rules, each tested where it is enforced:

  * A factor reads as "Fixed estimate", "Per unit — <unit>", or "Undefined".
    The label is presentation only: a blank source factor stays NULL in the
    database (CLAUDE.md), and the workbook is the place it is called Undefined.
  * A fixed row resolves as quantity × hours like every other row. Nothing
    holds it flat, and the default quantity is 1.
  * A fixed row with a quantity above 1 carries FIXED_WITH_QUANTITY, in the
    calculation's warnings and on the workbook row, so a reviewer sees it.
"""
import io
from decimal import Decimal

import openpyxl
import pytest

from app.factor import (FIXED, PER_UNIT, UNDEFINED, factor_label, factor_mode,
                        is_fixed_with_quantity)

from conftest import TESTER, make_estimate

FIXED_ITEM = "SI-DC-037"      # Fixed Estimate, 8 / 16 / 24 h
PER_UNIT_ITEM = "SI-DC-001"   # "# of Trigger Patterns", 12 h at Medium
BLANK_ITEM = "SI-FSC-032"     # no estimating factor in the source, 20 h at Medium


# ---- the classification, directly ---------------------------------------------

@pytest.mark.parametrize("text, mode, label", [
    ("Fixed Estimate", FIXED, "Fixed estimate"),
    ("  Fixed Estimate ", FIXED, "Fixed estimate"),
    ("Record Types", PER_UNIT, "Per unit — Record Types"),
    ("# of actions", PER_UNIT, "Per unit — # of actions"),   # the source text, verbatim
    (None, UNDEFINED, "Undefined"),
    ("", UNDEFINED, "Undefined"),
    ("   ", UNDEFINED, "Undefined"),
])
def test_every_factor_reads_as_one_of_three(text, mode, label):
    assert factor_mode(text) == mode
    assert factor_label(text) == label


@pytest.mark.parametrize("text, qty, flagged", [
    ("Fixed Estimate", 1, False),
    ("Fixed Estimate", Decimal("1.00"), False),
    ("Fixed Estimate", Decimal("0.5"), False),     # a part of the item is not "more than once"
    ("Fixed Estimate", 2, True),
    ("Fixed Estimate", Decimal("1.01"), True),
    ("Record Types", 5, False),                    # counting units is what per-unit is for
    (None, 5, False),                              # undefined is its own warning, not this one
    ("Fixed Estimate", None, False),
])
def test_only_a_fixed_row_above_one_is_flagged(text, qty, flagged):
    assert is_fixed_with_quantity(text, qty) is flagged


# ---- through the API -------------------------------------------------------------

def _add(client, rev, si_id, **extra):
    r = client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": si_id, **extra})
    assert r.status_code in (200, 201), r.text
    return r.json()


def _codes(warnings, line_no):
    return [w["warning"] for w in warnings if w["line_no"] == line_no]


def test_a_fixed_row_defaults_to_one_and_is_not_flagged(client, writer, approved):
    _, rev = make_estimate(client)
    line = _add(client, rev, FIXED_ITEM)                    # no quantity sent
    assert Decimal(str(line["quantity"])) == 1
    run = client.post(f"/api/revisions/{rev}/calculate", headers=TESTER).json()
    assert Decimal(str(run["scope_hours"])) == 16           # 16 h × 1
    assert "FIXED_WITH_QUANTITY" not in _codes(run["warnings"], 1)


def test_a_fixed_row_with_a_quantity_resolves_as_quantity_times_hours(client, writer, approved):
    """Not held flat: three of a fixed 16-hour item is 48 hours."""
    _, rev = make_estimate(client)
    _add(client, rev, FIXED_ITEM, quantity=3)
    run = client.post(f"/api/revisions/{rev}/calculate", headers=TESTER).json()
    assert Decimal(str(run["scope_hours"])) == 48
    lines = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"]
    assert Decimal(str(lines[0]["resolved_hours"])) == 48


def test_a_fixed_row_above_one_is_flagged_on_calculate_and_validate(client, writer, approved):
    _, rev = make_estimate(client)
    _add(client, rev, FIXED_ITEM, quantity=2)
    _add(client, rev, PER_UNIT_ITEM, quantity=4)
    run = client.post(f"/api/revisions/{rev}/calculate", headers=TESTER).json()
    flag = [w for w in run["warnings"] if w["warning"] == "FIXED_WITH_QUANTITY"]
    assert [w["line_no"] for w in flag] == [1], "only the fixed row, not the per-unit one"
    assert Decimal(flag[0]["quantity"]) == 2
    checked = client.post(f"/api/revisions/{rev}/validate", headers=TESTER).json()
    assert "FIXED_WITH_QUANTITY" in _codes(checked["warnings"], 1)
    assert "FIXED_WITH_QUANTITY" not in _codes(checked["warnings"], 2)
    # a warning, never a block: the rule is to show the reviewer, not to refuse
    assert checked["blocking"] == []


def test_the_flag_follows_the_quantity_when_it_changes(client, writer, approved):
    _, rev = make_estimate(client)
    line = _add(client, rev, FIXED_ITEM, quantity=2)
    first = client.post(f"/api/revisions/{rev}/validate", headers=TESTER).json()
    assert "FIXED_WITH_QUANTITY" in _codes(first["warnings"], 1)
    client.patch(f"/api/lines/{line['line_id']}", headers=TESTER, json={"quantity": 1})
    second = client.post(f"/api/revisions/{rev}/validate", headers=TESTER).json()
    assert "FIXED_WITH_QUANTITY" not in _codes(second["warnings"], 1)


def _workbook(client, rev):
    client.post(f"/api/revisions/{rev}/calculate", headers=TESTER)
    export = client.post(f"/api/revisions/{rev}/export", headers=TESTER).json()
    download = client.get(export["download_url"], headers=TESTER)
    assert download.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(download.content))
    full = wb["Full Estimate"]
    header = [c.value for c in full[5]]
    rows = []
    for r in full.iter_rows(min_row=6):
        values = [c.value for c in r]
        if values[0] is None or not isinstance(values[0], int):
            break
        rows.append(dict(zip(header, values)))
    summary = {r[0].value: r[1].value for r in wb["Summary"].iter_rows(min_row=3) if r[0].value}
    return rows, summary


def test_the_workbook_reads_each_factor_as_one_of_three(client, writer, approved, conn):
    _, rev = make_estimate(client)
    _add(client, rev, FIXED_ITEM)
    _add(client, rev, PER_UNIT_ITEM, quantity=4)
    _add(client, rev, BLANK_ITEM)
    rows, summary = _workbook(client, rev)
    factors = {r["SI_ID"]: r["Estimating Factor"] for r in rows}
    assert factors == {
        FIXED_ITEM: "Fixed estimate",
        PER_UNIT_ITEM: "Per unit — # of Trigger Patterns",
        BLANK_ITEM: "Undefined",
    }
    # nothing flagged, so the column is empty and the summary does not mention it
    # no line is flagged, so the workbook writes no Review Flag column at all (PLAN.md §46: no blank columns)
    assert all("Review Flag" not in r for r in rows)
    assert "Review flags" not in summary
    # "Undefined" is the workbook's word, never the database's: the blank source
    # field is still NULL on the line and in the master (CLAUDE.md)
    assert conn.execute(
        "SELECT snap_estimating_factor FROM estimate.estimate_line WHERE revision_id = %s AND si_id = %s",
        (rev, BLANK_ITEM)).fetchone()["snap_estimating_factor"] is None
    assert conn.execute(
        "SELECT estimating_factor FROM gsim.scope_item WHERE si_id = %s",
        (BLANK_ITEM,)).fetchone()["estimating_factor"] is None


def test_the_workbook_flags_a_fixed_row_with_a_quantity(client, writer, approved):
    _, rev = make_estimate(client)
    _add(client, rev, PER_UNIT_ITEM, quantity=4)
    _add(client, rev, FIXED_ITEM, quantity=2)
    rows, summary = _workbook(client, rev)
    by_id = {r["SI_ID"]: r for r in rows}
    assert by_id[FIXED_ITEM]["Review Flag"] == "Fixed with quantity"
    assert by_id[FIXED_ITEM]["Resolved Hours"] == 32          # 2 × 16, not a flat 16
    assert by_id[PER_UNIT_ITEM]["Review Flag"] is None
    assert "1 fixed-estimate line has a quantity above 1" in summary["Review flags"]
    assert "(line 2)" in summary["Review flags"]


def test_a_workbook_without_a_client_is_named_for_the_project_alone(client, writer, approved):
    _, rev = make_estimate(client, name="Service Cloud rollout", client_name=None)
    _add(client, rev, FIXED_ITEM)
    client.post(f"/api/revisions/{rev}/calculate", headers=TESTER)
    export = client.post(f"/api/revisions/{rev}/export", headers=TESTER).json()
    assert export["file_name"] == "Service Cloud rollout.xlsx"
    download = client.get(export["download_url"], headers=TESTER)
    assert 'filename="Service Cloud rollout.xlsx"' in download.headers["content-disposition"]
    wb = openpyxl.load_workbook(io.BytesIO(download.content))
    assert wb["Full Estimate"]["A1"].value == "Service Cloud rollout"
    assert wb["Full Estimate"]["A2"].value is None
