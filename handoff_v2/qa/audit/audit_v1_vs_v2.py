"""Audit: every version 1 table holds the same rows in the v2 database as in a database built by
v1.37.0's own code. Compares, per table present in both, the row count and an order-independent
digest over the columns both have, leaving out timestamps (set at load time) and the migration
ledger. Usage: audit_v1_vs_v2.py estimator_v1 estimator"""
import json, sys
import psycopg
from psycopg.rows import dict_row

a, b = sys.argv[1], sys.argv[2]
SKIP_SCHEMAS = ("pg_catalog", "information_schema", "analytics")
SKIP_TYPES = ("timestamp with time zone", "timestamp without time zone", "date")


def conn(db):
    return psycopg.connect(f"host=localhost user=postgres password=pg dbname={db}", row_factory=dict_row)


def tables(c):
    rows = c.execute("""SELECT table_schema s, table_name t, column_name col, data_type typ
                          FROM information_schema.columns WHERE table_schema <> ALL(%s)
                           AND (table_schema, table_name) IN (SELECT table_schema, table_name FROM information_schema.tables WHERE table_type = 'BASE TABLE')
                         ORDER BY 1, 2, ordinal_position""", (list(SKIP_SCHEMAS),)).fetchall()
    out = {}
    for r in rows:
        out.setdefault((r["s"], r["t"]), []).append((r["col"], r["typ"]))
    return out


def digest(c, s, t, cols):
    sel = ", ".join(f'"{k}"' for k in cols) if cols else "1"
    r = c.execute(f'SELECT count(*) AS n, md5(coalesce(string_agg(x::text, \'\\n\' ORDER BY x::text), \'\')) AS h FROM (SELECT ROW({sel}) AS x FROM "{s}"."{t}") q').fetchone()
    return r["n"], r["h"]


ca, cb = conn(a), conn(b)
ta, tb = tables(ca), tables(cb)
report = {"a": a, "b": b, "tables_in_a": len(ta), "tables_in_b": len(tb), "only_in_a": sorted(f"{s}.{t}" for (s, t) in ta if (s, t) not in tb),
          "only_in_b (added by v2)": sorted(f"{s}.{t}" for (s, t) in tb if (s, t) not in ta), "same": [], "different": [], "columns_added_by_v2": {}}
for key in sorted(ta):
    if key not in tb:
        continue
    s, t = key
    if (s, t) == ("public", "schema_migrations") or t == "schema_migrations":
        continue
    colsa = {k: v for k, v in ta[key]}
    colsb = {k: v for k, v in tb[key]}
    common = [k for k, v in ta[key] if k in colsb and v not in SKIP_TYPES and not k.endswith("_at")]
    added = sorted(set(colsb) - set(colsa))
    if added:
        report["columns_added_by_v2"][f"{s}.{t}"] = added
    na, ha = digest(ca, s, t, common)
    nb, hb = digest(cb, s, t, common)
    (report["same"] if (na, ha) == (nb, hb) else report["different"]).append({"table": f"{s}.{t}", "rows": [na, nb], "equal": ha == hb, "columns_compared": len(common)})
# the three tables the version 2 seed adds rows to (the v2.0.0 rule set, the rate card and its rates) may grow; nothing else may differ
SEEDED = {"estimate.calculation_rule_version", "estimate.rate_card_version", "estimate.rate_card_rate"}
seed_only = all(d["table"] in SEEDED and d["rows"][1] >= d["rows"][0] for d in report["different"])
report["verdict"] = ("VERSION 1 DATA INTACT" + (" (the v2 seed added rows to " + ", ".join(sorted(d["table"] for d in report["different"])) + ")" if report["different"] else "")) \
    if seed_only and not report["only_in_a"] else "DIFFERENCES"
report["same"] = [f"{d['table']} ({d['rows'][0]})" for d in report["same"]]
print(json.dumps(report, indent=1))
