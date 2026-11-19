# Scope Definition Worksheet corpus (QA, release 2.2.0, the worksheet reader)

Synthetic worksheets and the lines a correct reader must make of them, written by QA independently of the reader.
No client data: family A reproduces only the *layout* of the worksheet the owner shared (thirteen columns, header in
row 1, NEW for custom items, the label as the name, the Total Hours formula, trailing rows to 1000), with invented content.

- `build_corpus.py`: writes `sheets/`, `shuffled/` (the same workbooks with the columns of every scope table in another
  order, merged header groups kept together) and `expected/`. Each row is written with the line it must become, typed
  by hand; the conventions are in its docstring. Workbooks flagged with cached values are recalculated and saved by
  LibreOffice; the others are written by openpyxl, so their formulas carry no cached value.
- `library.json`: the library items the corpus names, as seeded from the checksummed master.
- `expected/<name>.json`: `columns`, `lines` in order (kind, si_id, name, description, hours, library_hours, adjusted, role, platform,
  level, quantity, assumptions, story, for a library row `worksheet` (its own label, description and assumptions to keep), and the sheet and row), `skipped` (each row that is not scope, with its reason: title,
  header, section, subtotal, total, grand_total, note, blank, platform_only, not a scope table) and `confirm` (the
  library items a near name must offer for confirmation).
- A library line is named by its template name and keeps its row's own label, description and assumptions in
  the fields of PLAN.md §54.10 (the owner declined migration 0029); each expected file's `columns` gives the
  §54.10 fields per core column (`lands_in`), and each library line its exact `deal_assumptions`; a custom line is named by its label.
- An imported line carries only the core fields (the owner, 2026-11-19): platform, scope item, label, the item's
  description, assumptions, role, Level, estimating factor, hours, quantity. Grouping columns (Requirement ID / Name,
  Story ID / Name, Epic / Feature, Area) and other columns (Boundary #, Owner, Status, ...) are recognised and not
  written: every expected `story` is null, and `assumptions` is the Assumptions cell alone, never Boundary.
- `columns` in each expected file: every column of every scope table (its letter in `sheets/` and in `shuffled/`, its
  header), with the field it must be read as or "not used" and its kind (grouping, other). In A11–A13 the grouping
  name column stands right after the label and holds text of the same length, so a reader that picks by position or by
  the look of the text takes the wrong column.
- `check.py`: imports every workbook through the API three times (the file, the file again, the shuffled copy),
  compares the first with `expected/` field by field, and requires the three to give identical lines. Usage in its
  docstring. It writes estimates to the database it is given: use a QA database.

Baseline: on the reader of 2.1.2 (commit 5ea31e3), 8 of the first 22 workbooks and none of family A pass. That is the
reader this corpus is for.

| Workbook | Lines (library / custom) | Confirm | Skipped rows | Cached values | Variations |
|---|---|---|---|---|---|
| 01_standard | 5 (3 / 2) | 0 | 0 | no | header row 1; standard headers; library exact; custom NEW in the item cell |
| 02_title_block_header_row_7 | 3 (2 / 1) | 0 | 0 | no | header row 7; title and instruction rows; header synonyms (Product, Deliverable, Resource, Complexity, Qty, Effort (hrs), Notes) |
| 03_two_line_merged_headers | 3 (2 / 1) | 0 | 0 | no | two-line headers; merged header cells (across and down); per-unit and total both given |
| 04_scope_on_third_sheet | 3 (2 / 1) | 0 | 2 | no | several sheets; scope table not on the first sheet; a decoy table without a Platform column |
| 05_sections_totals_spacers | 4 (3 / 1) | 0 | 8 | no | section and heading rows; subtotal, total and grand-total rows; blank spacer rows |
| 06_new_flag_column | 4 (2 / 2) | 0 | 0 | no | NEW flag in its own column; flag values Y / Yes / blank; custom items |
| 07_label_and_description | 3 (1 / 2) | 0 | 0 | no | item label and item description in separate columns; custom items named by the label |
| 08_per_unit_hours | 3 (1 / 2) | 0 | 0 | no | hours as per-unit times quantity; no total column; fractional quantity |
| 09_zero_and_blank_hours | 4 (2 / 2) | 0 | 0 | no | hours 0; hours blank |
| 10_level_variants | 8 (7 / 1) | 0 | 0 | no | Level as words; Level as numbers; Level as letters |
| 11_library_near_names | 6 (2 / 4) | 4 | 0 | no | library exact (case and spacing); library near names and typos (confirmation); ambiguous name on one platform (confirmation) |
| 12_platform_aliases | 9 (6 / 3) | 0 | 0 | no | platforms as aliases (FSC, DC, MC, Mule, Anypoint, AGF, CHM); platform case |
| 13_role_case | 5 (1 / 4) | 0 | 0 | no | roles in different case |
| 14_columns_reordered_extra | 3 (2 / 1) | 0 | 0 | no | column order; extra unrelated columns (Ref #, Owner, Status, Sprint, Priority) |
| 15_two_tables_one_sheet | 4 (2 / 2) | 0 | 0 | no | one workbook with two scope tables; a heading between tables; second header in another column order |
| 16_two_tables_two_sheets | 3 (1 / 2) | 0 | 0 | no | several sheets; a scope table on each of two sheets; a summary sheet that is not scope |
| 17_same_name_other_platform | 2 (2 / 0) | 0 | 0 | no | library name on two platforms; platform decides the item |
| 18_abbreviated_headers | 2 (1 / 1) | 0 | 0 | no | abbreviated headers (Plat., Item, Lvl, Qty, Hrs, Assump.) |
| 19_notes_and_platform_only_rows | 2 (1 / 1) | 0 | 2 | no | note rows inside the table; footnotes; rows with only a platform |
| 20_table_offset_columns | 2 (1 / 1) | 0 | 0 | no | table not in column A; a row-number column |
| 21_hours_as_text | 5 (0 / 5) | 0 | 0 | no | hours written as text with units or thousands separators |
| 22_everything_mixed | 8 (4 / 4) | 1 | 6 | no | mixed: all of the above in one sheet; header row 4 under a title block; NEW flag column and a description column together |
| A01_base_formulas_no_cache | 14 (8 / 6) | 0 | 0 | no | family A layout (13 columns, header row 1); Scope Item NEW for custom items; the label is the name; Level 1.0 / 2.0 / 3.0; Total Hours =IF(K2="","",K2*N); 0 hours by design; library hours differing (adjustment); fractional per-unit and quantity; Boundary # mostly blank, never in the assumptions; formulas without cached values; trailing formula-only rows to row 1000 |
| A02_base_formulas_cached | 14 (8 / 6) | 0 | 0 | yes | family A layout (13 columns, header row 1); Scope Item NEW for custom items; the label is the name; Level 1.0 / 2.0 / 3.0; Total Hours =IF(K2="","",K2*N); 0 hours by design; library hours differing (adjustment); fractional per-unit and quantity; Boundary # mostly blank, never in the assumptions; formulas with cached values; trailing formula-only rows to row 1000 |
| A03_typed_hours | 14 (8 / 6) | 0 | 0 | no | family A layout; Total Hours typed |
| A04_renamed_reordered_extra | 14 (8 / 6) | 0 | 0 | yes | family A content; renamed headers (Product, Template, Item Label, Item Description, Resource, Complexity, Qty, Est. Hours); column order; extra column |
| A05_header_lower | 14 (8 / 6) | 0 | 0 | no | family A content; header row 6; title block |
| A06_sections_totals | 14 (8 / 6) | 0 | 7 | yes | family A content; section rows; subtotals as =SUM formulas; grand total; blank spacers |
| A07_new_column | 14 (8 / 6) | 0 | 0 | no | family A content; NEW flag in its own column; Scope Item blank on new rows |
| A08_two_line_headers | 14 (8 / 6) | 0 | 0 | yes | family A content; two-line headers; merged header cells |
| A09_several_sheets_rate_decoy | 14 (8 / 6) | 0 | 2 | no | family A content; several sheets; a non-scope table with a Platform header; scope on the third sheet |
| A10_typos_aliases_case | 9 (3 / 6) | 2 | 0 | no | family A content; library names with typos (confirmation); library name in other case; platform aliases; role case |
| A11_story_id_and_name | 14 (8 / 6) | 0 | 0 | no | family A content; grouping columns Story ID / Story Name; Story Name beside the label, of similar text (not the name); grouping not written to the line |
| A12_epic_and_feature | 14 (8 / 6) | 0 | 0 | no | family A content; grouping columns Epic / Feature; Feature beside the label, of similar text (not the name); repeated grouping values; grouping not written to the line |
| A13_story_name_only | 14 (8 / 6) | 0 | 0 | yes | family A content; a grouping name column alone, beside the label (not the name); grouping not written to the line |
| A14_no_grouping | 14 (8 / 6) | 0 | 0 | no | family A content; no grouping column |
