#!/usr/bin/env python3
"""Dump the Estimating Rule Model workbook: defined names, Parameters, Calc (formulas and cached values) and the other sheets."""
import sys, json, openpyxl
path = sys.argv[1]
wbf = openpyxl.load_workbook(path, data_only=False)
wbv = openpyxl.load_workbook(path, data_only=True)
print("SHEETS:", wbf.sheetnames)
print("\nDEFINED NAMES:")
for name, dn in wbf.defined_names.items():
    print(f"  {name} = {dn.attr_text}")
for ws in wbf.worksheets:
    if ws.defined_names:
        for name, dn in ws.defined_names.items():
            print(f"  [{ws.title}] {name} = {dn.attr_text}")
def dump(sheet, rng):
    wsf = wbf[sheet]; wsv = wbv[sheet]
    print(f"\n==== {sheet}!{rng} ====")
    for rowf, rowv in zip(wsf[rng], wsv[rng]):
        cells = []
        for cf, cv in zip(rowf, rowv):
            if cf.value is None: continue
            f = cf.value
            v = cv.value
            if isinstance(f, str) and f.startswith("="):
                cells.append(f"{cf.coordinate}: {f}  => {v!r}")
            else:
                cells.append(f"{cf.coordinate}: {f!r}")
        if cells: print(" | ".join(cells))
dump("Parameters", "A1:F60")
dump("Calc", "A1:P95")
for s in wbf.sheetnames:
    if s not in ("Parameters","Calc"):
        ws = wbf[s]
        print(f"\n==== {s} dims={ws.dimensions} ====")
        dump(s, ws.dimensions)
