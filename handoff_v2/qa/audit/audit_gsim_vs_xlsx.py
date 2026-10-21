"""Audit: gsim.scope_item equals the checksummed source workbook, cell for cell (13 columns, 387 rows),
blanks stay NULL, and nothing in GSIM comes from anywhere else. Usage: audit_gsim_vs_xlsx.py <dbname>"""
import hashlib, json, os, sys
import pandas as pd
import psycopg
from psycopg.rows import dict_row

XLSX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "handoff", "sources", "Global_Scope_Items_Master_Normalised_1.xlsx")
EXPECTED_SHA = "92c906b66024d4bd764ba9d1b6b05de5d9b36e909b56ad246d362529744bf55b"
COLS = ["SI_ID", "Platform", "Scope Item Group Name", "Scope Item Template Name", "Description", "Assumptions",
        "Estimating Factor", "Role", "Level 1 Hours", "Level 2 Hours", "Level 3 Hours", "Scoping Guidance", "Scoping Questions"]
DBCOLS = ["si_id", "platform_name", "group_name", "template_name", "description", "assumptions", "estimating_factor", "role_name",
          "level_1_hours", "level_2_hours", "level_3_hours", "scoping_guidance", "scoping_questions"]
db = sys.argv[1]
sha = hashlib.sha256(open(XLSX, "rb").read()).hexdigest()
assert sha == EXPECTED_SHA, sha
df = pd.read_excel(XLSX, sheet_name="Scope_Items_Master", dtype=object)
assert list(df.columns) == COLS
nz = lambda v: None if (v is None or (isinstance(v, float) and pd.isna(v)) or (isinstance(v, str) and v.strip() == "")) else v
src = {}
for _, r in df.iterrows():
    row = [nz(r[c]) for c in COLS]
    for i in (8, 9, 10):
        row[i] = float(row[i])
    src[row[0]] = row
conn = psycopg.connect(f"host=localhost user=postgres password=pg dbname={db}", row_factory=dict_row)
rows = conn.execute(f"SELECT {', '.join(DBCOLS)}, lifecycle_status, source_snapshot_id FROM gsim.scope_item ORDER BY si_id").fetchall()
snap = conn.execute("SELECT * FROM gsim.source_snapshot").fetchall()
out = {"db": db, "xlsx_sha256": sha, "xlsx_rows": len(src), "db_rows": len(rows), "snapshots": [(s["source_name"], s["source_checksum"][:12], s["row_count"], s["load_status"]) for s in snap],
       "cell_mismatches": [], "db_only": [], "xlsx_only": []}
seen = set()
for r in rows:
    s = src.get(r["si_id"])
    if s is None:
        out["db_only"].append((r["si_id"], r["lifecycle_status"]))
        continue
    seen.add(r["si_id"])
    got = [r[c] for c in DBCOLS]
    for i in (8, 9, 10):
        got[i] = float(got[i])
    for i, (a, b) in enumerate(zip(got, s)):
        if a != b:
            out["cell_mismatches"].append((r["si_id"], COLS[i], a, b))
out["xlsx_only"] = sorted(set(src) - seen)
blank = conn.execute("SELECT count(*) FILTER (WHERE estimating_factor IS NULL) ef, count(*) FILTER (WHERE assumptions IS NULL) a, "
                     "count(*) FILTER (WHERE scoping_guidance IS NULL) g, count(*) FILTER (WHERE scoping_questions IS NULL) q FROM gsim.scope_item "
                     "WHERE si_id = ANY(%s)", (sorted(src),)).fetchone()
out["blanks_db (EF, Assumptions, Guidance, Questions)"] = [blank["ef"], blank["a"], blank["g"], blank["q"]]
out["blanks_xlsx"] = [sum(1 for s in src.values() if s[i] is None) for i in (6, 5, 11, 12)]
out["expected_blanks"] = [13, 188, 109, 239]
out["uniqueness (platform, group, template)"] = conn.execute("SELECT count(*) = count(DISTINCT (platform_name, group_name, template_name)) AS u FROM gsim.scope_item").fetchone()["u"]
out["verdict"] = "GSIM EQUALS THE WORKBOOK" if not out["cell_mismatches"] and not out["db_only"] and not out["xlsx_only"] and out["blanks_db (EF, Assumptions, Guidance, Questions)"] == out["expected_blanks"] == out["blanks_xlsx"] else "DIFFERENCES"
print(json.dumps(out, indent=1, default=str))
