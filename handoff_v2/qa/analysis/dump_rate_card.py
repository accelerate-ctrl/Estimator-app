#!/usr/bin/env python3
"""Dump the Professional Services rate card export: row count, distinct roles, currencies, rates."""
import sys
import openpyxl

wb = openpyxl.load_workbook(sys.argv[1], data_only=True)
ws = wb.worksheets[0]
rows = [r[:6] for r in ws.iter_rows(values_only=True) if any(c is not None for c in r[:6])]
print("sheet:", ws.title)
print("header:", rows[0])
data = rows[1:]
print("rows:", len(data), "distinct roles:", len({r[1] for r in data}))
print("currencies:", sorted({r[2] for r in data} | {r[4] for r in data}))
for r in sorted(data, key=lambda r: r[1]):
    print(f"  {r[1]!r}: bill {r[3]} cost {r[5]}")
