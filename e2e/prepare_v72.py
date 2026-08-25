"""Build the tampered v7.2 source set for the synchronisation acceptance test
(PRD-AC-010): a copy of the real four Pillar files renamed to v7.2, with the
Pillar 4 workbook carrying (a) a renamed sub-capability P4C1.4.2 and (b) a
renamed Identity Resolution witness feature — the rename shows in the impact
report and the changed feature content changes its l4 key, so the bridge rows
that cite it become STALE. Test scaffolding only; the real sources are never
modified.
"""
import shutil
import sys
from pathlib import Path

import openpyxl

SOURCES = Path(__file__).resolve().parent.parent / "handoff" / "sources"
L2 = "P4C1.4.2"
WITNESS = "Calculated Insight for Identity Resolution & Unified Customer Profile"


def main(target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    for i in (1, 2, 3):
        shutil.copy(
            SOURCES / f"Pillar_{i}_Comprehensive_Capability_Mapping_v7.1.xlsx",
            target / f"Pillar_{i}_Comprehensive_Capability_Mapping_v7.2.xlsx",
        )
    p4 = SOURCES / "Pillar_4_Comprehensive_Capability_Mapping_v7.1.xlsx"
    # data_only=True: the workbook's status columns are formula-driven; loading
    # cached values and saving freezes them, exactly what the parser reads —
    # a plain save would drop the cached results and fail sync validation
    wb = openpyxl.load_workbook(p4, data_only=True)
    tab2 = wb["2_Capability_Map"]
    headers2 = {c.value: n for n, c in enumerate(tab2[1], start=1)}
    for row in tab2.iter_rows(min_row=2):
        if str(row[headers2["Sub_Cap_ID"] - 1].value) == L2:
            row[headers2["Sub_Cap_Name"] - 1].value = "Identity Resolution & Unified Profile (renamed in v7.2)"
    tab5 = wb["5_L4_Detailed_Features"]
    headers5 = {c.value: n for n, c in enumerate(tab5[1], start=1)}
    for row in tab5.iter_rows(min_row=2):
        if str(row[headers5["Feature_Name"] - 1].value) == WITNESS:
            row[headers5["Feature_Name"] - 1].value = WITNESS + " (reworked in v7.2)"
    wb.save(target / "Pillar_4_Comprehensive_Capability_Mapping_v7.2.xlsx")
    (target / ".ready").write_text("ok")
    print(f"v7.2 test sources ready in {target}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
