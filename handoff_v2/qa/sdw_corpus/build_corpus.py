"""Build the Scope Definition Worksheet test corpus (QA, release 2.2.0, the worksheet reader).

    python handoff_v2/qa/sdw_corpus/build_corpus.py          # writes sheets/, shuffled/ and expected/ beside this file

Every workbook is synthetic: no client, deal or row from a real worksheet. The library items it names are real items of
the Global Scope Item Master (library.json, taken from the seeded master; their names, roles, platforms, descriptions and
level hours are what a line made from them must carry).

HOW THE EXPECTED RESULTS ARE MADE. Each row below is written as two things side by side: the cells the worksheet holds
and the line a correct reader must make of it, typed by hand from what the cells say (the helpers `lib` and `custom` only
copy the library item's fixed fields and spell the Level). Nothing here runs the application or its reader. A row that is
not scope is written with the reason it must be skipped. `shuffled/` holds the same workbooks with the columns of every
scope table in another order (merged header groups kept together): a reader must make identical lines from both.

THE CONVENTIONS THE EXPECTATIONS FOLLOW (where a worksheet is silent, nothing is made up):
- kind "library" when the row names a library item exactly (case, spacing and the en/em dash do not matter) on its
  platform; "custom" otherwise. A row that names a library item only nearly (an abbreviation, a typo) or ambiguously
  (one name, two items on that platform) is custom, and the library items it is near must be offered for confirmation
  (`confirm`).
- name: a library line's name is the library's template name (the owner declined migration 0029: the label "does the
  same work as the scope item template"); a custom line's is the label column when the worksheet has one and it is
  filled, else the item cell without the new-scope marker ("NEW -", "New:", "NEW –"), else the story, else the
  description.
- worksheet (library rows only): the row's own label, description and assumptions where they say something the library
  line does not already carry (a label other than the template name, a description other than the library's,
  any assumptions). Nothing of a core column may be lost. Where they land is PLAN.md §54.10: the label in story_name
  (only where it differs from the template name); deal_assumptions = the Assumptions cell, then a blank line, then
  "Scope Item Description: …" (PLAN.md §54.10 at b70f8fa, the worksheet column's name; the last only where the description differs from the library's) — given exactly as
  `deal_assumptions`; the hours in adjusted_hours only where they differ from the Level hours times the quantity.
  A custom line: name = the label (else the Scope Item); snap_description = the description; snap_assumptions and
  deal_assumptions = the assumptions; its per-unit base (the Level's hours) = the total hours divided by the quantity.
- description: a library line's is the library's; a custom line's is the worksheet's description column, else null.
- hours: the row's total hours as written ("0" is 0); per-unit hours times quantity when the worksheet gives those and
  no total; null when it gives none. A total written as the formula =IF(K2="","",K2*N) is quantity times N, whether or
  not the file holds the formula's cached value (some files are written by openpyxl, which stores none; others were
  recalculated and saved by LibreOffice). A library line whose hours differ from its library_hours carries them as an
  adjustment (`adjusted`: true). `library_hours` (library rows) is the tier's hours times the quantity, which a reader
  may use when the worksheet's hours are null.
- role: a library line's is the library's; a custom line's is the worksheet's, spelt as the library spells it.
- platform: a library line's is the library's; a custom line's is the worksheet's after the rule set's aliases
  (platforms.aliases of handoff_v2/tests/v2_seed_expected.json), as written when it is neither canonical nor an alias.
- level: "Low", "Medium" or "High" from words, numbers (1, 2, 3) or letters (L, M, H); null when blank.
- quantity: the number written; null when blank.
- assumptions: the assumptions column as written, else null.
- story: always null. The owner (2026-11-19): an imported line carries only the core fields (platform, scope item, label,
  the item's description, assumptions, role, Level, estimating factor, hours, quantity). Grouping columns (Requirement
  ID / Name, Story ID / Name, Epic / Feature, Area) and other columns (Boundary #, Owner, Status, ...) are recognised but
  not written to the line; the assumptions are the Assumptions cell alone and never absorb Boundary.
- columns (per workbook): every column of every scope table, with the field it must be read as (platform, scope_item,
  label, description, assumptions, role, level, estimating_factor, hours, hours_per_unit, quantity, new_flag), or
  "not used" with its kind ("grouping" or "other").
"""
import copy
import json
import os
import random
import shutil
import subprocess
import tempfile
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

HERE = Path(__file__).resolve().parent
LIB = {i["si_id"]: i for i in json.loads((HERE / "library.json").read_text())["items"]}
LEVEL_WORD = {1: "Low", 2: "Medium", 3: "High"}


# ---- one row of a scope table, and the line it must become ---------------------------------------------------------
def lib(si, *, level, qty, hours=None, item=None, role=None, platform=None, assumptions=None, extra=None, level_cell=None,
        description_cell=None, new=None, story=None):
    """A row naming library item `si` exactly. `level` is 1, 2 or 3 (or None for blank)."""
    it = LIB[si]
    cells = {"platform": platform if platform is not None else it["platform_name"], "item": item if item is not None else it["template_name"],
             "role": role if role is not None else it["role_name"], "level": level_cell if level_cell is not None else (LEVEL_WORD[level] if level else None),
             "qty": qty, "total": hours, "assumptions": assumptions, "description": description_cell, "new": new, "story": story, **(extra or {})}
    tier = it[f"level_{level}_hours"] if level else None
    expected = {"kind": "library", "si_id": si, "name": it["template_name"], "description": it["description"], "hours": hours,
                "library_hours": (tier * qty) if (tier is not None and qty is not None) else None,
                "role": it["role_name"], "platform": it["platform_name"], "level": LEVEL_WORD[level] if level else None,
                "quantity": qty, "assumptions": assumptions, "story": None}
    expected["adjusted"] = hours is not None and expected["library_hours"] is not None and abs(hours - expected["library_hours"]) > 1e-9
    return ("item", cells, expected, None)


def custom(*, name, item=None, platform, platform_cell=None, role, role_cell=None, hours=None, qty=None, level=None, level_cell=None,
           description=None, assumptions=None, new=None, label=None, story=None, unit=None, extra=None, confirm=None):
    cells = {"platform": platform_cell if platform_cell is not None else platform, "item": item, "label": label,
             "role": role_cell if role_cell is not None else role, "level": level_cell if level_cell is not None else (LEVEL_WORD[level] if level else None),
             "qty": qty, "total": hours if unit is None else None, "unit": unit, "assumptions": assumptions, "description": description,
             "new": new, "story": story, **(extra or {})}
    expected = {"kind": "custom", "si_id": None, "name": name, "description": description,
                "hours": (unit * qty) if unit is not None else hours, "library_hours": None,
                "role": role, "platform": platform, "level": LEVEL_WORD[level] if level else None, "quantity": qty, "assumptions": assumptions,
                "story": None}
    return ("item", cells, expected, confirm)


def skip(reason, cells):
    """A row inside the table that is not scope: `reason` is title | section | subtotal | total | grand_total | note | blank | platform_only."""
    return ("skip", cells, None, reason)


BLANK = ("skip", {}, None, "blank")


# ---- workbook specification ---------------------------------------------------------------------------------------
# A sheet is a list of blocks: ("text", [cells...]) a free row above or between tables (skipped as a title or note),
# ("blank",) an empty row, ("table", columns, rows, options). columns: list of (key, header) with header a string or
# (top, bottom) for a two-line header; options: {"start_col": n, "merge_groups": True}.
WORKBOOKS = []


def workbook(name, about, variations, sheets, cached=False):
    WORKBOOKS.append({"name": name, "about": about, "variations": variations, "sheets": sheets, "cached": cached})


STD = [("platform", "Platform"), ("item", "Scope Item"), ("role", "Role"), ("level", "Level"), ("factor", "Estimating Factor"),
       ("qty", "Quantity"), ("total", "Total Hours"), ("assumptions", "Assumptions"), ("story", "Story Name")]

# 01 ------------------------------------------------------------------------------------------------------------
workbook("01_standard", "The release 2.0.0 layout: header in row 1, the nine standard columns.",
         ["header row 1", "standard headers", "library exact", "custom NEW in the item cell"],
         [("Scope Definition", [("table", STD, [
             lib("SI-FSC-001", level=2, qty=1, hours=16),
             lib("SI-FSC-003", level=1, qty=1, hours=2),
             lib("SI-DC-001", level=3, qty=2, hours=48, assumptions="Two trigger patterns"),
             custom(name="Branch visit scheduler", item="NEW - Branch visit scheduler", platform="Financial Services Cloud", role="Developer", hours=40, qty=1, level=2),
             custom(name="Collateral photo upload", item="NEW – Collateral photo upload", platform="Experience Cloud", role="Developer", hours=24, qty=1, level=2,
                    assumptions="Mobile browser only"),
         ], {})])])

# 02 ------------------------------------------------------------------------------------------------------------
workbook("02_title_block_header_row_7", "A title block and instructions above the table; the header in row 7 with synonyms.",
         ["header row 7", "title and instruction rows", "header synonyms (Product, Deliverable, Resource, Complexity, Qty, Effort (hrs), Notes)"],
         [("SDW", [("text", ["Scope Definition Worksheet"]), ("text", ["Prepared for: Synthetic Bank (QA corpus)"]), ("blank",),
                   ("text", ["Instructions: one row per deliverable. Hours are totals."]), ("text", ["Version 3"]), ("blank",),
                   ("table", [("platform", "Product"), ("item", "Deliverable"), ("role", "Resource"), ("level", "Complexity"), ("qty", "Qty"),
                              ("total", "Effort (hrs)"), ("assumptions", "Notes")], [
                       lib("SI-FSC-002", level=2, qty=3, hours=24, assumptions="Three record types"),
                       lib("SI-MS-002", level=1, qty=2, hours=24),
                       custom(name="Fee waiver approval flow", item="NEW: Fee waiver approval flow", platform="Financial Services Cloud", role="Consultant", hours=12, qty=1, level=1),
                   ], {})])])

# 03 ------------------------------------------------------------------------------------------------------------
workbook("03_two_line_merged_headers", "Two-line headers: 'Hours' merged over 'Per unit' and 'Total'; single headers merged down two rows.",
         ["two-line headers", "merged header cells (across and down)", "per-unit and total both given"],
         [("Scope", [("table", [("platform", "Platform"), ("item", ("Scope", "Item")), ("role", "Role"), ("level", ("Complexity", "Level")),
                                ("qty", "Qty"), ("unit", ("Hours", "Per unit")), ("total", ("Hours", "Total")), ("assumptions", "Assumptions")], [
             ("item", {**lib("SI-AGF-001", level=2, qty=1, hours=6)[1], "unit": 6}, lib("SI-AGF-001", level=2, qty=1, hours=6)[2], None),
             ("item", {**lib("SI-AGF-002", level=1, qty=2, hours=30)[1], "unit": 15}, lib("SI-AGF-002", level=1, qty=2, hours=30)[2], None),
             ("item", {**custom(name="Card dispute triage", item="NEW - Card dispute triage", platform="Agentforce", role="Developer", hours=36, qty=3, level=2)[1], "unit": 12},
              custom(name="Card dispute triage", item="NEW - Card dispute triage", platform="Agentforce", role="Developer", hours=36, qty=3, level=2)[2], None),
         ], {"merge_groups": True})])])

# 04 ------------------------------------------------------------------------------------------------------------
workbook("04_scope_on_third_sheet", "Three sheets: a cover, instructions with a sample table, and the scope on the third.",
         ["several sheets", "scope table not on the first sheet", "a decoy table without a Platform column"],
         [("Cover", [("text", ["Synthetic Credit Union — Scope Definition"]), ("text", ["Date", "2026-11-19"])]),
          ("Instructions", [("text", ["How to fill this in"]), ("table", [("x_step", "Step"), ("x_what", "What to do")], [
              ("decoy", {"x_step": 1, "x_what": "List each deliverable"}, None, None), ("decoy", {"x_step": 2, "x_what": "Give total hours"}, None, None)], {})]),
          ("Scope Detail", [("table", STD, [
              lib("SI-MC-004", level=2, qty=1, hours=8),
              lib("SI-MC-005", level=3, qty=2, hours=100, assumptions="Two landing pages"),
              custom(name="Member newsletter redesign", item="NEW - Member newsletter redesign", platform="Marketing Cloud", role="Consultant", hours=20, qty=1, level=2),
          ], {})])])

# 05 ------------------------------------------------------------------------------------------------------------
workbook("05_sections_totals_spacers", "Section headings, subtotal rows per section, a grand total, blank spacer rows.",
         ["section and heading rows", "subtotal, total and grand-total rows", "blank spacer rows"],
         [("Scope", [("table", STD, [
             skip("section", {"platform": "Discovery"}),
             lib("SI-CHM-001", level=1, qty=1, hours=12),
             lib("SI-DMG-001", level=2, qty=1, hours=80),
             skip("subtotal", {"item": "Subtotal", "total": 92}),
             BLANK,
             skip("section", {"item": "Build - Financial Services Cloud"}),
             lib("SI-FSC-001", level=3, qty=1, hours=20),
             custom(name="Teller drawer audit", item="NEW - Teller drawer audit", platform="Financial Services Cloud", role="Developer", hours=32, qty=1, level=2),
             skip("subtotal", {"item": "Sub-total: build", "total": 52}),
             BLANK, BLANK,
             skip("grand_total", {"item": "Grand Total", "total": 144}),
         ], {})])])

# 06 ------------------------------------------------------------------------------------------------------------
workbook("06_new_flag_column", "A 'New?' column flags new scope; the item cell carries only the name.",
         ["NEW flag in its own column", "flag values Y / Yes / blank", "custom items"],
         [("Scope", [("table", [("platform", "Platform"), ("new", "New?"), ("item", "Scope Item"), ("role", "Role"), ("level", "Level"), ("qty", "Quantity"),
                                ("total", "Total Hours"), ("assumptions", "Assumptions")], [
             lib("SI-DC-002", level=2, qty=1, hours=16, new=""),
             custom(name="Partner rebate calculator", item="Partner rebate calculator", new="Y", platform="Data Cloud", role="Consultant", hours=28, qty=1, level=3),
             custom(name="Legacy ledger extract", item="Legacy ledger extract", new="Yes", platform="Data Migration", role="Data Architect", hours=40, qty=1, level=2),
             lib("SI-EXP-002", level=1, qty=1, hours=20, new="N"),
         ], {})])])

# 07 ------------------------------------------------------------------------------------------------------------
workbook("07_label_and_description", "The item's label and its description in separate columns, and a 'Details' column.",
         ["item label and item description in separate columns", "custom items named by the label"],
         [("Scope", [("table", [("platform", "Platform"), ("label", "Item Label"), ("description", "Item Description"), ("role", "Role"),
                                ("level", "Level"), ("qty", "Qty"), ("total", "Hours")], [
             custom(name="Mortgage rate lock alert", label="Mortgage rate lock alert", description="Notify the borrower when the rate lock nears expiry",
                    platform="Financial Services Cloud", role="Developer", hours=18, qty=1, level=2),
             custom(name="Household relationship map", label="Household relationship map", description="Visual map of household members and accounts",
                    platform="Financial Services Cloud", role="Consultant", hours=10, qty=1, level=1),
             ("item", {**lib("SI-FSC-003", level=2, qty=1, hours=4)[1], "label": "Enable Account Teams", "item": None},
              lib("SI-FSC-003", level=2, qty=1, hours=4)[2], None),
         ], {})])])

# 08 ------------------------------------------------------------------------------------------------------------
workbook("08_per_unit_hours", "Hours given per unit with a quantity and no total column; a fractional quantity.",
         ["hours as per-unit times quantity", "no total column", "fractional quantity"],
         [("Scope", [("table", [("platform", "Platform"), ("item", "Scope Item"), ("role", "Role"), ("level", "Level"), ("qty", "Units"), ("unit", "Hours per Unit")], [
             custom(name="Statement archive viewer", item="NEW - Statement archive viewer", platform="Experience Cloud", role="Developer", unit=12, qty=2, level=2),
             custom(name="Overdraft notice template", item="NEW - Overdraft notice template", platform="Marketing Cloud", role="Consultant", unit=8, qty=0.5, level=1),
             ("item", {**lib("SI-MS-001", level=2, qty=3)[1], "unit": 16, "total": None}, {**lib("SI-MS-001", level=2, qty=3)[2], "hours": 48}, None),
         ], {})])])

# 09 ------------------------------------------------------------------------------------------------------------
workbook("09_zero_and_blank_hours", "Hours written as 0, and hours left blank, for library and custom rows.",
         ["hours 0", "hours blank"],
         [("Scope", [("table", STD, [
             lib("SI-FSC-001", level=2, qty=1, hours=0, assumptions="Already configured: 0 by agreement"),
             custom(name="Credit memo workflow", item="NEW - Credit memo workflow", platform="Financial Services Cloud", role="Developer", hours=0, qty=1, level=1),
             lib("SI-DC-001", level=1, qty=1, hours=None),
             custom(name="Loan sync monitor", item="NEW - Loan sync monitor", platform="MuleSoft", role="Developer", hours=None, qty=1, level=2),
         ], {})])])

# 10 ------------------------------------------------------------------------------------------------------------
workbook("10_level_variants", "The Level written as words in any case, as numbers, and as letters.",
         ["Level as words", "Level as numbers", "Level as letters"],
         [("Scope", [("table", STD, [
             lib("SI-FSC-001", level=1, qty=1, hours=12, level_cell="low"),
             lib("SI-FSC-002", level=3, qty=1, hours=10, level_cell="HIGH"),
             lib("SI-FSC-003", level=2, qty=1, hours=4, level_cell=2),
             lib("SI-DC-001", level=3, qty=1, hours=24, level_cell="3"),
             lib("SI-DC-002", level=1, qty=1, hours=8, level_cell="L"),
             lib("SI-MS-001", level=2, qty=1, hours=16, level_cell="M"),
             lib("SI-MS-002", level=3, qty=1, hours=24, level_cell="h"),
             custom(name="Wire cutoff reminder", item="NEW - Wire cutoff reminder", platform="Financial Services Cloud", role="Consultant", hours=6, qty=1, level=2, level_cell=" Medium "),
         ], {})])])

# 11 ------------------------------------------------------------------------------------------------------------
workbook("11_library_near_names", "Library names written exactly with other case and spacing, as near names, with typos, and one ambiguous name.",
         ["library exact (case and spacing)", "library near names and typos (confirmation)", "ambiguous name on one platform (confirmation)"],
         [("Scope", [("table", STD, [
             lib("SI-FSC-001", level=2, qty=1, hours=16, item="account  &  CONTACT management"),
             lib("SI-AGF-001", level=1, qty=1, hours=4, item="  Agentforce Analytics "),
             custom(name="Acount & Contact Managment", item="Acount & Contact Managment", platform="Financial Services Cloud", role="Consultant", hours=16, qty=1, level=2,
                    confirm=["SI-FSC-001"]),
             custom(name="Account & Contact Record Type", item="Account & Contact Record Type", platform="Financial Services Cloud", role="Consultant", hours=8, qty=1, level=2,
                    confirm=["SI-FSC-002"]),
             custom(name="Change Readiness Assesment", item="Change Readiness Assesment", platform="Change Management", role="Change Management Consultant", hours=20, qty=1, level=2,
                    confirm=["SI-CHM-001"]),
             custom(name="Account Setup", item="Account Setup", platform="Marketing Cloud", role="Consultant", hours=8, qty=1, level=2, confirm=["SI-MC-002", "SI-MC-030"]),
         ], {})])])

# 12 ------------------------------------------------------------------------------------------------------------
workbook("12_platform_aliases", "Platforms written as the rule set's aliases and in other case.",
         ["platforms as aliases (FSC, DC, MC, Mule, Anypoint, AGF, CHM)", "platform case"],
         [("Scope", [("table", STD, [
             lib("SI-FSC-001", level=2, qty=1, hours=16, platform="FSC"),
             lib("SI-DC-001", level=2, qty=1, hours=12, platform="dc"),
             lib("SI-MC-004", level=2, qty=1, hours=8, platform="MC"),
             lib("SI-MS-001", level=2, qty=1, hours=16, platform="Mule"),
             lib("SI-AGF-001", level=2, qty=1, hours=6, platform="AGF"),
             lib("SI-CHM-002", level=2, qty=1, hours=10, platform="CHM"),
             custom(name="Rate sheet API", item="NEW - Rate sheet API", platform="MuleSoft", platform_cell="Anypoint Platform", role="Developer", hours=24, qty=1, level=2),
             custom(name="Branch locator page", item="NEW - Branch locator page", platform="Experience Cloud", platform_cell="experience cloud", role="Developer", hours=16, qty=1, level=2),
             custom(name="Core banking adapter", item="NEW - Core banking adapter", platform="nCino", role="Developer", hours=30, qty=1, level=2),
         ], {})])])

# 13 ------------------------------------------------------------------------------------------------------------
workbook("13_role_case", "Roles written in other case and spacing.",
         ["roles in different case"],
         [("Scope", [("table", STD, [
             custom(name="Signature capture", item="NEW - Signature capture", platform="Financial Services Cloud", role="Developer", role_cell="developer", hours=14, qty=1, level=2),
             custom(name="Branch onboarding guide", item="NEW - Branch onboarding guide", platform="Change Management", role="Change Management Consultant",
                    role_cell="change management consultant", hours=16, qty=1, level=2),
             custom(name="Deposit data mapping", item="NEW - Deposit data mapping", platform="Data Migration", role="Data Architect", role_cell="DATA ARCHITECT", hours=24, qty=1, level=2),
             custom(name="Referral queue", item="NEW - Referral queue", platform="Financial Services Cloud", role="Consultant", role_cell="  Consultant", hours=8, qty=1, level=1),
             lib("SI-FSC-002", level=1, qty=1, hours=6, role="CONSULTANT"),
         ], {})])])

# 14 ------------------------------------------------------------------------------------------------------------
workbook("14_columns_reordered_extra", "Columns in another order and unrelated columns between them.",
         ["column order", "extra unrelated columns (Ref #, Owner, Status, Sprint, Priority)"],
         [("Scope", [("table", [("x_ref", "Ref #"), ("total", "Total Hours"), ("x_owner", "Owner"), ("role", "Role"), ("item", "Scope Item"), ("x_status", "Status"),
                                ("platform", "Platform"), ("qty", "Quantity"), ("x_sprint", "Sprint"), ("level", "Level"), ("x_priority", "Priority"),
                                ("assumptions", "Assumptions")], [
             lib("SI-PERS-002", level=2, qty=1, hours=16, extra={"x_ref": "R-1", "x_owner": "QA", "x_status": "Draft", "x_sprint": 2, "x_priority": "High"}),
             lib("SI-MCN-001", level=1, qty=1, hours=12, extra={"x_ref": "R-2", "x_owner": "QA", "x_status": "Agreed", "x_sprint": 3, "x_priority": "Low"}),
             custom(name="Abandoned cart nudges", item="NEW - Abandoned cart nudges", platform="Salesforce Personalization", role="Consultant", hours=20, qty=1, level=2,
                    extra={"x_ref": "R-3", "x_owner": "QA", "x_status": "Draft", "x_sprint": 3, "x_priority": "Medium"}),
         ], {})])])

# 15 ------------------------------------------------------------------------------------------------------------
TAB2 = [("item", "Integration"), ("platform", "Platform"), ("total", "Hours"), ("role", "Role"), ("level", "Complexity"), ("qty", "Qty")]
workbook("15_two_tables_one_sheet", "Two scope tables on one sheet, each with its own header row and column order, separated by a heading.",
         ["one workbook with two scope tables", "a heading between tables", "second header in another column order"],
         [("Scope", [("text", ["Salesforce scope"]), ("table", STD, [
             lib("SI-FSC-001", level=2, qty=1, hours=16),
             custom(name="Loan origination checklist", item="NEW - Loan origination checklist", platform="Financial Services Cloud", role="Consultant", hours=12, qty=1, level=2),
         ], {}), ("blank",), ("blank",), ("text", ["Integration scope"]), ("table", TAB2, [
             lib("SI-MS-002", level=2, qty=2, hours=36),
             custom(name="Core ledger nightly sync", item="NEW - Core ledger nightly sync", platform="MuleSoft", role="Developer", hours=40, qty=1, level=3),
         ], {})])])

# 16 ------------------------------------------------------------------------------------------------------------
workbook("16_two_tables_two_sheets", "A scope table on each of two sheets after a summary sheet.",
         ["several sheets", "a scope table on each of two sheets", "a summary sheet that is not scope"],
         [("Summary", [("text", ["Area", "Hours"]), ("text", ["Salesforce", 36]), ("text", ["Integration", 40]), ("text", ["Total", 76])]),
          ("FSC", [("table", STD, [lib("SI-FSC-017", level=2, qty=4, hours=12), custom(name="KYC refresh reminder", item="NEW - KYC refresh reminder",
                                                                                          platform="Financial Services Cloud", role="Developer", hours=24, qty=1, level=2)], {})]),
          ("MuleSoft", [("table", STD, [custom(name="Card processor webhook", item="NEW - Card processor webhook", platform="MuleSoft", role="Developer", hours=40, qty=1, level=3)], {})])])

# 17 ------------------------------------------------------------------------------------------------------------
workbook("17_same_name_other_platform", "A name the library holds on two platforms: the platform decides.",
         ["library name on two platforms", "platform decides the item"],
         [("Scope", [("table", STD, [
             lib("SI-FSC-017", level=2, qty=2, hours=6),
             lib("SI-EXP-003", level=2, qty=1, hours=8),
         ], {})])])

# 18 ------------------------------------------------------------------------------------------------------------
workbook("18_abbreviated_headers", "Abbreviated headers.",
         ["abbreviated headers (Plat., Item, Lvl, Qty, Hrs, Assump.)"],
         [("Scope", [("table", [("platform", "Plat."), ("item", "Item"), ("role", "Role"), ("level", "Lvl"), ("qty", "Qty"), ("total", "Hrs"), ("assumptions", "Assump.")], [
             lib("SI-EXP-002", level=2, qty=1, hours=40, assumptions="Brand fonts provided"),
             custom(name="Appointment booking widget", item="NEW - Appointment booking widget", platform="Experience Cloud", role="Developer", hours=28, qty=1, level=2),
         ], {})])])

# 19 ------------------------------------------------------------------------------------------------------------
workbook("19_notes_and_platform_only_rows", "Notes inside the table, footnotes below it, and rows that hold only a platform.",
         ["note rows inside the table", "footnotes", "rows with only a platform"],
         [("Scope", [("table", STD, [
             lib("SI-CHM-002", level=1, qty=1, hours=6),
             skip("note", {"item": "* Hours exclude project management"}),
             skip("platform_only", {"platform": "Financial Services Cloud"}),
             custom(name="Escalation matrix", item="NEW - Escalation matrix", platform="Financial Services Cloud", role="Consultant", hours=8, qty=1, level=1),
         ], {}), ("blank",), ("text", ["Notes:"]), ("text", ["1. Hours are estimates and subject to discovery."])])])

# 20 ------------------------------------------------------------------------------------------------------------
workbook("20_table_offset_columns", "The table starts in column C, with a row-number column in B and nothing in A.",
         ["table not in column A", "a row-number column"],
         [("Scope", [("blank",), ("blank",), ("table", [("x_no", "#"), ("platform", "Platform"), ("item", "Scope Item"), ("role", "Role"), ("level", "Level"),
                                                         ("qty", "Quantity"), ("total", "Total Hours")], [
             lib("SI-DC-002", level=3, qty=1, hours=32, extra={"x_no": 1}),
             custom(name="Consent preference centre", item="NEW - Consent preference centre", platform="Data Cloud", role="Consultant", hours=18, qty=1, level=2, extra={"x_no": 2}),
         ], {"start_col": 2})])])

# 21 ------------------------------------------------------------------------------------------------------------
workbook("21_hours_as_text", "Hours written as text: '24', '16 h', '12 hrs', '1,200', '7.5'.",
         ["hours written as text with units or thousands separators"],
         [("Scope", [("table", STD, [
             custom(name="Text hours plain", item="NEW - Text hours plain", platform="Financial Services Cloud", role="Developer", hours=24, qty=1, level=2,
                    extra={"total": "24"}),
             custom(name="Text hours with h", item="NEW - Text hours with h", platform="Financial Services Cloud", role="Developer", hours=16, qty=1, level=2,
                    extra={"total": "16 h"}),
             custom(name="Text hours with hrs", item="NEW - Text hours with hrs", platform="Financial Services Cloud", role="Developer", hours=12, qty=1, level=2,
                    extra={"total": "12 hrs"}),
             custom(name="Thousands separator", item="NEW - Thousands separator", platform="Financial Services Cloud", role="Developer", hours=1200, qty=1, level=2,
                    extra={"total": "1,200"}),
             custom(name="Half hour", item="NEW - Half hour", platform="Financial Services Cloud", role="Consultant", hours=7.5, qty=1, level=1, extra={"total": "7.5"}),
         ], {})])])

# 22 ------------------------------------------------------------------------------------------------------------
MIX = [("x_area", "Area"), ("platform", "Platform"), ("new", "New Scope (Y/N)"), ("item", "Scope Item / Deliverable"), ("description", "Scope Details"),
       ("role", "Role Name"), ("level", "Complexity Tier"), ("qty", "Number of Units"), ("unit", "Hours / Unit"), ("total", "Total Est. Hours"),
       ("assumptions", "Deal Assumptions")]
workbook("22_everything_mixed", "A long worksheet mixing sections, totals, flags, aliases, case, Level styles, per-unit and total hours, near names.",
         ["mixed: all of the above in one sheet", "header row 4 under a title block", "NEW flag column and a description column together"],
         [("Scope of Work", [("text", ["SCOPE OF WORK — QA corpus"]), ("text", ["(synthetic)"]), ("blank",), ("table", MIX, [
             skip("section", {"x_area": "Discovery"}),
             lib("SI-CHM-001", level=2, qty=1, hours=20, platform="chm", level_cell="Medium", extra={"x_area": "Discovery"}),
             lib("SI-DMG-001", level=1, qty=1, hours=40, level_cell=1, extra={"x_area": "Discovery"}),
             skip("subtotal", {"item": "Subtotal Discovery", "total": 60}),
             skip("section", {"x_area": "Build"}),
             lib("SI-FSC-001", level=3, qty=1, hours=20, platform="fsc", role="consultant", level_cell="H", extra={"x_area": "Build"}),
             ("item", {**lib("SI-MS-002", level=2, qty=2, hours=36)[1], "unit": 18, "x_area": "Build"}, lib("SI-MS-002", level=2, qty=2, hours=36)[2], None),
             custom(name="Overdraft protection opt-in", item="Overdraft protection opt-in", new="Y", description="Capture and store opt-in consent",
                    platform="Financial Services Cloud", role="Developer", role_cell="DEVELOPER", hours=22, qty=1, level=2, level_cell="m", extra={"x_area": "Build"}),
             custom(name="Statement insert campaign", item="NEW - Statement insert campaign", platform="Marketing Cloud", platform_cell="mc", role="Consultant",
                    unit=6, qty=3, level=1, level_cell="low", extra={"x_area": "Build"}),
             custom(name="Busines Unit", item="Busines Unit", platform="Marketing Cloud", role="Consultant", hours=8, qty=1, level=2, confirm=["SI-MC-004"], extra={"x_area": "Build"}),
             custom(name="Zero hour placeholder", item="NEW - Zero hour placeholder", platform="Financial Services Cloud", role="Consultant", hours=0, qty=1, level=1,
                    extra={"x_area": "Build"}),
             BLANK,
             skip("total", {"item": "Total", "total": 182}),
             skip("grand_total", {"item": "GRAND TOTAL", "total": 242}),
         ], {})])])


# ---- family A: the layout of the worksheet the owner shared, with invented content ---------------------------------
# One sheet, header in row 1, thirteen columns, trailing rows to row 1000 that hold only the Total Hours formula. "Scope
# Item" is a library template name or the literal "NEW"; "Scope Item Label" is always filled and is the line's name;
# "Scope Item Description" is the item's own description (for a library row the library's description, written out);
# Level 1.0 / 2.0 / 3.0; Total Hours mostly =IF(K2="","",K2*N). Families A02..A10 are derived from it.
A_COLS = [("platform", "Platform"), ("x_reqid", "Requirement ID"), ("x_reqname", "Requirement Name"), ("item", "Scope Item"),
          ("label", "Scope Item Label"), ("description", "Scope Item Description"), ("assumptions", "Assumptions"), ("role", "Role"),
          ("level", "Level"), ("factor", "Estimating Factor"), ("qty", "Quantity"), ("total", "Total Hours"), ("x_boundary", "Boundary #")]

#        si or None, label, description (custom), platform, role, level, qty, N (per unit) or ("typed", hours), assumptions, boundary
A_ROWS = [
    ("SI-FSC-001", "Client profile and contact setup", None, None, None, 2, 1, 16, None, None),
    ("SI-FSC-002", "Additional record types", None, None, None, 2, 3, 8, "Three record types", None),
    (None, "Branch visit scheduler", "Schedule and confirm branch appointments from the member record", "Financial Services Cloud", "Developer", 2, 1, 40, None, None),
    ("SI-DC-001", "Flow-triggered activation", None, None, None, 1, 2, 6, None, None),
    (None, "Member segment refresh", "Nightly refresh of the member segments used by campaigns", "Data Cloud", "Consultant", 1, 2, 7.5, None, None),
    ("SI-MS-002", "System API specifications", None, None, None, 3, 2, 30, None, None),               # 60 against the library's 48: an adjustment
    (None, "Card processor webhook", "Receive card processor events and post them to the core", "MuleSoft", "Developer", 3, 1, 0, "Built by the processor's team", None),  # 0 by design
    ("SI-CHM-001", "Readiness assessment", None, None, None, 1, 1, 12, None, None),
    (None, "Branch onboarding guide", "Guide and short training for branch staff", "Change Management", "Change Management Consultant", 2, 1, 16, None, "B-1"),
    ("SI-EXP-002", "Portal theme", None, None, None, 2, 1, 30, "Brand fonts provided", None),            # 30 against the library's 40: an adjustment
    (None, "Appointment booking widget", "Self-service booking on the member portal", "Experience Cloud", "Developer", 2, 1.5, 20, None, None),
    ("SI-DMG-001", "Migration assessment", None, None, None, 2, 1, 80, None, "B-2"),
    (None, "Legacy ledger extract", "One-off extract of the legacy ledger for migration", "Data Migration", "Data Architect", 2, 1, ("typed", 24), None, None),
    ("SI-AGF-001", "Agent observability", None, None, None, 1, 1, 0, "Covered by the platform team: 0 by agreement", None),  # 0 against 4: an adjustment
]


# names a weak reader could take for the line's name: phrases of the labels' length, in the column beside the label
STORY_NAMES = ["Member contact maintenance", "Record type expansion", "Branch appointment booking", "Activation from member flows",
               "Segment refresh scheduling", "Core system API contracts", "Card event intake", "Change readiness review",
               "Branch staff enablement", "Portal look and feel", "Self-service booking flow", "Data migration planning",
               "Ledger data extraction", "Agent usage reporting"]
FEATURE_NAMES = ["Member profile management", "Branch scheduling", "Member data activation", "Core integration layer",
                 "Change and adoption", "Member portal experience", "Data migration readiness"]
GROUPS = {   # mode: (id value, name value) for row i; the expected story follows from which of the two the worksheet carries
    "requirement": (lambda i: f"REQ-{100 + i:03d}", lambda i: f"Synthetic requirement {i}"),
    "story": (lambda i: f"ST-{200 + i:03d}", lambda i: STORY_NAMES[i - 1]),
    "epic": (lambda i: f"EPIC-{(i - 1) // 4 + 1}", lambda i: FEATURE_NAMES[(i - 1) // 2]),
    "name_only": (lambda i: None, lambda i: STORY_NAMES[i - 1]),
    "none": (lambda i: None, lambda i: None),
}


def a_row(i, spec, *, total="formula", item_override=None, platform_override=None, role_override=None, new_column=False, near=None,
          group="requirement"):
    """One family-A row and the line it must become."""
    si, label, desc, platform, role, level, qty, n, assumptions, boundary = spec
    typed = isinstance(n, tuple)
    hours = n[1] if typed else qty * n
    cell_total = hours if (typed or total == "typed") else ("=F", n)
    gid, gname = GROUPS[group][0](i), GROUPS[group][1](i)
    common = {"x_reqid": gid, "x_reqname": gname, "label": label, "level": float(level), "qty": qty,
              "total": cell_total, "assumptions": assumptions, "x_boundary": boundary}
    if si and not near:
        it = LIB[si]
        cells = {**common, "platform": platform_override or it["platform_name"], "item": item_override or it["template_name"],
                 "description": it["description"], "role": role_override or it["role_name"], "factor": it["estimating_factor"]}
        lib_hours = it[f"level_{level}_hours"] * qty
        expected = {"kind": "library", "si_id": si, "name": it["template_name"], "description": it["description"], "hours": hours, "library_hours": lib_hours,
                    "adjusted": abs(hours - lib_hours) > 1e-9, "role": it["role_name"], "platform": it["platform_name"],
                    "level": LEVEL_WORD[level], "quantity": qty, "assumptions": assumptions, "story": None}
        if new_column:
            cells["new"] = ""
        return ("item", cells, expected, None)
    if near:                                     # a library name written with a typo: custom, and the item offered for confirmation
        it = LIB[si]
        platform, role, desc = it["platform_name"], it["role_name"], f"Description of {label.lower()}"
    cells = {**common, "platform": platform_override or platform, "item": near or ("" if new_column else "NEW"), "description": desc,
             "role": role_override or role, "factor": "Fixed Estimate"}
    if new_column:
        cells["new"] = "Y"
    expected = {"kind": "custom", "si_id": None, "name": label, "description": desc, "hours": hours, "library_hours": None, "adjusted": False,
                "role": role, "platform": platform, "level": LEVEL_WORD[level], "quantity": qty, "assumptions": assumptions, "story": None}
    return ("item", cells, expected, [si] if near else None)


def a_rows(**kw):
    return [a_row(i, spec, **kw) for i, spec in enumerate(A_ROWS, start=1)]


A_VARIATIONS = ["family A layout (13 columns, header row 1)", "Scope Item NEW for custom items", "the label is the name",
                "Level 1.0 / 2.0 / 3.0", 'Total Hours =IF(K2="","",K2*N)', "0 hours by design", "library hours differing (adjustment)",
                "fractional per-unit and quantity", "Boundary # mostly blank, never in the assumptions"]

workbook("A01_base_formulas_no_cache", "Family A as the owner's worksheet is laid out; formulas written by openpyxl, so no cached values; rows to 1000.",
         A_VARIATIONS + ["formulas without cached values", "trailing formula-only rows to row 1000"],
         [("Sheet1", [("table", A_COLS, a_rows(), {"pad_to": 1000})])])

workbook("A02_base_formulas_cached", "Family A recalculated and saved by LibreOffice: the formulas carry cached values; rows to 1000.",
         A_VARIATIONS + ["formulas with cached values", "trailing formula-only rows to row 1000"],
         [("Sheet1", [("table", A_COLS, a_rows(), {"pad_to": 1000})])], cached=True)

workbook("A03_typed_hours", "Family A with every total typed as a number.",
         ["family A layout", "Total Hours typed"],
         [("Sheet1", [("table", A_COLS, a_rows(total="typed"), {})])])

A04_COLS = [("x_reqid", "Req #"), ("label", "Item Label"), ("platform", "Product"), ("item", "Template"), ("x_owner", "Owner"), ("role", "Resource"),
            ("level", "Complexity"), ("qty", "Qty"), ("total", "Est. Hours"), ("factor", "Factor"), ("description", "Item Description"),
            ("x_reqname", "Req Title"), ("assumptions", "Assumption"), ("x_boundary", "Boundary")]
workbook("A04_renamed_reordered_extra", "Family A with renamed headers, another column order and an extra Owner column; cached values.",
         ["family A content", "renamed headers (Product, Template, Item Label, Item Description, Resource, Complexity, Qty, Est. Hours)",
          "column order", "extra column"],
         [("Scope", [("table", A04_COLS, [(k, {**c, "x_owner": "QA"}, e, x) for k, c, e, x in a_rows()], {})])], cached=True)

workbook("A05_header_lower", "Family A under a four-row title block: the header in row 6.",
         ["family A content", "header row 6", "title block"],
         [("Sheet1", [("text", ["Scope Definition Worksheet"]), ("text", ["Synthetic Credit Union (QA corpus)"]), ("text", ["Prepared 2026-11-19"]),
                      ("text", ["All hours are totals"]), ("blank",), ("table", A_COLS, a_rows(), {})])])


def a_with_sections():
    rows = a_rows()
    return ([skip("section", {"platform": "Discovery and assessment"})] + [rows[i] for i in (7, 11)]
            + [skip("subtotal", {"item": "Subtotal", "total": ("=SUM", 2)}), BLANK, skip("section", {"item": "Build"})]
            + [rows[i] for i in (0, 1, 2, 3, 4, 5, 6, 8, 9, 10, 12, 13)]
            + [skip("subtotal", {"item": "Sub-total build", "total": ("=SUM", 12)}), BLANK, skip("grand_total", {"item": "Grand total", "total": 999})])


workbook("A06_sections_totals", "Family A with section rows, subtotal rows written as =SUM formulas, a grand total and spacers; cached values.",
         ["family A content", "section rows", "subtotals as =SUM formulas", "grand total", "blank spacers"],
         [("Sheet1", [("table", A_COLS, a_with_sections(), {})])], cached=True)

A07_COLS = A_COLS[:3] + [("new", "New?")] + A_COLS[3:]
workbook("A07_new_column", "Family A with a 'New?' column flagging new scope; the Scope Item column is blank on new rows.",
         ["family A content", "NEW flag in its own column", "Scope Item blank on new rows"],
         [("Sheet1", [("table", A07_COLS, a_rows(new_column=True), {})])])

A08_COLS = [("platform", "Platform"), ("x_reqid", ("Requirement", "ID")), ("x_reqname", ("Requirement", "Name")), ("item", ("Scope Item", "Template")),
            ("label", ("Scope Item", "Label")), ("description", ("Scope Item", "Description")), ("assumptions", "Assumptions"), ("role", "Role"),
            ("level", "Level"), ("factor", "Estimating Factor"), ("qty", "Quantity"), ("total", ("Hours", "Total")), ("x_boundary", "Boundary #")]
workbook("A08_two_line_headers", "Family A with two-line headers merged over their groups (Requirement, Scope Item); cached values.",
         ["family A content", "two-line headers", "merged header cells"],
         [("Sheet1", [("table", A08_COLS, a_rows(), {"merge_groups": True})])], cached=True)

workbook("A09_several_sheets_rate_decoy", "Family A on the third sheet, after a read-me and a rate table that also has a Platform column.",
         ["family A content", "several sheets", "a non-scope table with a Platform header", "scope on the third sheet"],
         [("Read me", [("text", ["How this worksheet is filled in"]), ("text", ["One row per item. NEW for new scope."])]),
          ("Rates", [("table", [("platform", "Platform"), ("role", "Role"), ("x_rate", "Rate")], [
              ("decoy", {"platform": "Financial Services Cloud", "role": "Developer", "x_rate": 230}, None, None),
              ("decoy", {"platform": "Data Cloud", "role": "Consultant", "x_rate": 230}, None, None)], {})]),
          ("SDW", [("table", A_COLS, a_rows(), {})])])

A10_ROWS = [
    a_row(1, A_ROWS[0], platform_override="FSC"),
    a_row(2, A_ROWS[1], near="Acount & Contact Record Typs"),
    a_row(3, A_ROWS[2], platform_override="fsc", role_override="developer"),
    a_row(4, A_ROWS[3], platform_override="DC", item_override="api activation FROM flow"),
    a_row(5, A_ROWS[4], platform_override="dc", role_override="CONSULTANT"),
    a_row(6, A_ROWS[5], platform_override="Mule"),
    a_row(7, A_ROWS[6], platform_override="mulesoft anypoint"),
    a_row(8, A_ROWS[7], near="Change Readyness Assessment"),
    a_row(9, A_ROWS[8], platform_override="CHM", role_override="change management consultant"),
]
workbook("A10_typos_aliases_case", "Family A rows with typos in library names, platforms as aliases, and roles and names in other case.",
         ["family A content", "library names with typos (confirmation)", "library name in other case", "platform aliases", "role case"],
         [("Sheet1", [("table", A_COLS, A10_ROWS, {})])])


def beside_label(id_cols, name_col):
    """Family A's columns with the grouping ID where the requirement ID was, and the grouping NAME right after the label."""
    cols = A_COLS[:1] + id_cols + A_COLS[3:]
    at = [k for k, _h in cols].index("label") + 1
    return cols[:at] + [name_col] + cols[at:]


def a_cols(group_headers):
    """Family A's columns with the grouping pair replaced: a list of (key, header) for the grouping columns, or [] for none."""
    return A_COLS[:1] + group_headers + A_COLS[3:]


workbook("A11_story_id_and_name", "Family A with Story ID / Story Name in place of the requirement pair.",
         ["family A content", "grouping columns Story ID / Story Name", "Story Name beside the label, of similar text (not the name)", "grouping not written to the line"],
         [("Sheet1", [("table", beside_label([("x_reqid", "Story ID")], ("x_reqname", "Story Name")), a_rows(group="story"), {})])])

workbook("A12_epic_and_feature", "Family A with an Epic / Feature pair as its grouping, an epic spanning four rows and a feature two.",
         ["family A content", "grouping columns Epic / Feature", "Feature beside the label, of similar text (not the name)", "repeated grouping values", "grouping not written to the line"],
         [("Sheet1", [("table", beside_label([("x_reqid", "Epic")], ("x_reqname", "Feature")), a_rows(group="epic"), {})])])

workbook("A13_story_name_only", "Family A with a single grouping column, Story Name, and no ID.",
         ["family A content", "a grouping name column alone, beside the label (not the name)", "grouping not written to the line"],
         [("Sheet1", [("table", beside_label([], ("x_reqname", "Story Name")), a_rows(group="name_only"), {})])], cached=True)

workbook("A14_no_grouping", "Family A with no grouping column at all.",
         ["family A content", "no grouping column"],
         [("Sheet1", [("table", a_cols([]), a_rows(group="none"), {})])])


# ---- writing -------------------------------------------------------------------------------------------------------
def groups_of(columns, merge):
    """Columns kept together when shuffled: a two-line header group sharing its top text (merged), else one column each."""
    out = []
    for c in columns:
        top = c[1][0] if isinstance(c[1], tuple) else None
        if merge and top is not None and out and isinstance(out[-1][-1][1], tuple) and out[-1][-1][1][0] == top:
            out[-1].append(c)
        else:
            out.append([c])
    return out


def shuffled_columns(columns, merge, seed):
    g = groups_of(columns, merge)
    rnd = random.Random(seed)
    order = list(range(len(g)))
    while True:
        rnd.shuffle(order)
        if order != list(range(len(g))) or len(g) < 2:
            break
    return [c for i in order for c in g[i]]


def worksheet_kept(cells, expected):
    """What a library row's label, description and assumptions say beyond the library line's own fields."""
    if expected.get("kind") != "library":
        return None
    it = LIB[expected["si_id"]]
    kept = {}
    if cells.get("label") and str(cells["label"]).strip() != it["template_name"]:
        kept["label"] = str(cells["label"]).strip()
    if cells.get("description") and str(cells["description"]).strip() != (it["description"] or "").strip():
        kept["description"] = str(cells["description"]).strip()
    if cells.get("assumptions"):
        kept["assumptions"] = str(cells["assumptions"]).strip()
    parts = [kept["assumptions"]] if "assumptions" in kept else []
    if "description" in kept:
        parts.append(f"Scope Item Description: {kept['description']}")
    expected["deal_assumptions"] = "\n\n".join(parts) or None
    return kept


def write_workbook(spec, shuffle):
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    lines, skipped, confirm, cols_out = [], [], [], []
    for t_index, (sheet_name, blocks) in enumerate(spec["sheets"]):
        ws = wb.create_sheet(sheet_name)
        r = 1
        for b_index, block in enumerate(blocks):
            kind = block[0]
            if kind == "blank":
                r += 1
                continue
            if kind == "text":
                for j, v in enumerate(block[1]):
                    ws.cell(r, 1 + j, v)
                ws.cell(r, 1).font = Font(bold=True)
                skipped.append({"sheet": sheet_name, "row": r, "reason": "title"})
                r += 1
                continue
            _, columns, rows, opts = block
            merge = opts.get("merge_groups", False)
            if shuffle:
                columns = shuffled_columns(columns, merge, seed=f"{spec['name']}|{sheet_name}|{b_index}")
            c0 = 1 + opts.get("start_col", 0)
            two = any(isinstance(h, tuple) for _k, h in columns)
            for j, (key, h) in enumerate(columns):
                col = c0 + j
                if isinstance(h, tuple):
                    ws.cell(r, col, h[0]); ws.cell(r + 1, col, h[1])
                else:
                    ws.cell(r, col, h)
                    if two:
                        ws.merge_cells(start_row=r, start_column=col, end_row=r + 1, end_column=col)
                ws.cell(r, col).font = Font(bold=True); ws.cell(r, col).alignment = Alignment(wrap_text=True)
            if two and merge:
                j = 0
                for g in groups_of(columns, merge):
                    if len(g) > 1:
                        ws.merge_cells(start_row=r, start_column=c0 + j, end_row=r, end_column=c0 + j + len(g) - 1)
                    j += len(g)
            if any(kind == "item" for kind, *_rest in rows):          # a scope table: every column and what it is read as
                for j, (key, h) in enumerate(columns):
                    field, kind_ = FIELD_OF.get(key, ("not used", "grouping" if key in GROUPING_KEYS else "other"))
                    cols_out.append({"sheet": sheet_name, "table_header_row": r, "key": key, "column": get_column_letter(c0 + j),
                                     "header": " ".join(h) if isinstance(h, tuple) else h, "field": field,
                                     **({"kind": kind_} if field == "not used" else {"lands_in": LANDS[field]})})
            skipped.append({"sheet": sheet_name, "row": r, "reason": "header"})
            if two:
                skipped.append({"sheet": sheet_name, "row": r + 1, "reason": "header"})
            r += 2 if two else 1
            keys = [k for k, _h in columns]
            letter = lambda key: get_column_letter(c0 + keys.index(key))  # noqa: E731
            first_row = r
            for kind, cells, expected, extra in rows:
                for j, key in enumerate(keys):
                    v = cells.get(key)
                    if isinstance(v, tuple) and v[0] == "=F":        # the worksheet's per-row formula: quantity times N
                        v = f'=IF({letter("qty")}{r}="","",{letter("qty")}{r}*{_n(v[1])})'
                    elif isinstance(v, tuple) and v[0] == "=SUM":    # a subtotal or total over the rows above
                        v = f"=SUM({letter('total')}{max(first_row, r - v[1])}:{letter('total')}{r - 1})"
                    if v is not None and v != "":
                        ws.cell(r, c0 + j, v)
                if kind == "item":
                    kept = worksheet_kept(cells, expected) if expected["kind"] == "library" else None   # also sets deal_assumptions
                    lines.append({"sheet": sheet_name, "row": r, **expected, **({"worksheet": kept} if kept is not None else {})})
                    if extra:
                        confirm.append({"sheet": sheet_name, "row": r, "name": expected["name"], "candidates": extra})
                elif kind == "skip":
                    skipped.append({"sheet": sheet_name, "row": r, "reason": extra, "text": " | ".join(("=SUM(...)" if isinstance(v, tuple) else str(v)) for v in cells.values() if v not in (None, ""))})
                elif kind == "decoy":
                    skipped.append({"sheet": sheet_name, "row": r, "reason": "not a scope table"})
                r += 1
            for rr in range(r, opts.get("pad_to", 0) + 1):          # trailing rows that hold only the formula: blank
                ws.cell(rr, c0 + keys.index("total"), f'=IF({letter("qty")}{rr}="","",{letter("qty")}{rr}*1)')
            r = max(r, opts.get("pad_to", 0) + 1)
    return wb, lines, skipped, confirm, cols_out


FIELD_OF = {"platform": ("platform", None), "item": ("scope_item", None), "label": ("label", None), "description": ("description", None),
            "assumptions": ("assumptions", None), "role": ("role", None), "level": ("level", None), "factor": ("estimating_factor", None),
            "total": ("hours", None), "unit": ("hours_per_unit", None), "qty": ("quantity", None), "new": ("new_flag", None)}
# PLAN.md §54.10: the line fields each core column's values land in (custom line; library line)
LANDS = {"platform": {"custom": ["snap_platform"], "library": ["snap_platform (the library's)"]},
         "scope_item": {"custom": ["matching; snap_template_name when there is no label"], "library": ["si_id"]},
         "label": {"custom": ["snap_template_name"], "library": ["story_name, where it differs from the template name"]},
         "description": {"custom": ["snap_description"], "library": ["deal_assumptions ('Scope Item Description: …'), where it differs"]},
         "assumptions": {"custom": ["snap_assumptions", "deal_assumptions"], "library": ["deal_assumptions"]},
         "role": {"custom": ["snap_role"], "library": ["snap_role (the library's)"]},
         "level": {"custom": ["selected_complexity"], "library": ["selected_complexity"]},
         "estimating_factor": {"custom": ["snap_estimating_factor"], "library": ["the library's"]},
         "quantity": {"custom": ["quantity"], "library": ["quantity"]},
         "hours": {"custom": ["the per-unit base, hours / quantity"], "library": ["adjusted_hours, where it differs from Level hours x quantity"]},
         "hours_per_unit": {"custom": ["the per-unit base"], "library": ["adjusted_hours, per-unit x quantity, where it differs"]},
         "new_flag": {"custom": ["marks the row a custom item"], "library": []}}
GROUPING_KEYS = {"x_reqid", "x_reqname", "story", "x_area"}


def _n(x):
    return str(int(x)) if float(x) == int(x) else repr(float(x))


def recalculated(path):
    """The workbook recalculated and saved by LibreOffice, so its formulas carry cached values."""
    out = Path(tempfile.mkdtemp())
    subprocess.run(["soffice", "--headless", "--norestore", "--calc", "--convert-to", "xlsx", "--outdir", str(out), str(path)], check=True,
                   capture_output=True, timeout=300, env={**os.environ, "HOME": str(out)})
    shutil.move(str(out / path.name), str(path))
    shutil.rmtree(out, ignore_errors=True)


def main():
    for d in ("sheets", "shuffled", "expected"):
        (HERE / d).mkdir(exist_ok=True)
    index = []
    for spec in WORKBOOKS:
        wb, lines, skipped, confirm, cols = write_workbook(spec, shuffle=False)
        wb.save(HERE / "sheets" / f"{spec['name']}.xlsx")
        wb2, lines2, skipped2, confirm2, cols2 = write_workbook(copy.deepcopy(spec), shuffle=True)
        where = {(c["sheet"], c["table_header_row"], c["key"]): c["column"] for c in cols2}
        for c in cols:
            c["shuffled_column"] = where[(c["sheet"], c["table_header_row"], c["key"])]
        wb2.save(HERE / "shuffled" / f"{spec['name']}.xlsx")
        if spec.get("cached"):
            recalculated(HERE / "sheets" / f"{spec['name']}.xlsx")
            recalculated(HERE / "shuffled" / f"{spec['name']}.xlsx")
        assert [(l["sheet"], l["row"]) for l in lines] == [(l["sheet"], l["row"]) for l in lines2]
        out = {"file": f"sheets/{spec['name']}.xlsx", "shuffled": f"shuffled/{spec['name']}.xlsx", "about": spec["about"],
               "variations": spec["variations"], "cached_values": bool(spec.get("cached")), "columns": cols, "lines": lines, "skipped": skipped, "confirm": confirm}
        (HERE / "expected" / f"{spec['name']}.json").write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
        index.append({"name": spec["name"], "lines": len(lines), "library": sum(l["kind"] == "library" for l in lines),
                      "custom": sum(l["kind"] == "custom" for l in lines), "confirm": len(confirm),
                      "skipped": sum(s["reason"] not in ("header", "title") for s in skipped), "variations": spec["variations"]})
    (HERE / "index.json").write_text(json.dumps(index, indent=1, ensure_ascii=False) + "\n")
    print(f"{len(WORKBOOKS)} workbooks, {sum(i['lines'] for i in index)} lines "
          f"({sum(i['library'] for i in index)} library, {sum(i['custom'] for i in index)} custom), "
          f"{sum(i['confirm'] for i in index)} confirmations, {sum(i['skipped'] for i in index)} rows to skip")


if __name__ == "__main__":
    main()
