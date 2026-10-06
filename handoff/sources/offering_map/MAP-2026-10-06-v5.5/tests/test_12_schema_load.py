"""AC-29, AC-50..AC-52: schema.sql + data/*.csv load with every constraint enforced (SQLite emulation of the PostgreSQL DDL with
stub gsim tables; the plpgsql tech-stack trigger is exercised by test_08 and tools/pg_verify.py)."""
import re, sqlite3, pathlib, pytest, pandas as pd
R = pathlib.Path(__file__).resolve().parents[1]; D = R / "data"
import sys as _s; _s.path.insert(0, str(R / "tools"))
from relationship_probes import build as _build
@pytest.fixture(scope="module")
def db():
    return _build(str(R / "schema.sql"))
def test_ac29_loads_clean(db):
    q = lambda s: db.execute(s).fetchall()
    assert q("PRAGMA foreign_key_check") == [] and q("SELECT COUNT(*) FROM v_mapping_link_mismatch")[0][0] == 0
    assert {t: q(f"SELECT COUNT(*) FROM {t}")[0][0] for t in ["offering", "offering_capability", "scope_item_mapping", "scope_item_link", "offering_tech_stack", "v_not_estimable"]} == \
           {"offering": 29, "offering_capability": 50, "scope_item_mapping": 387, "scope_item_link": 483, "offering_tech_stack": 31, "v_not_estimable": 23}
def test_ac50_trace_view_and_constraints(db):
    t = db.execute("SELECT offering_name, data_product_offering_name, capability_name, catalogue_offering_id FROM v_scope_item_offering_trace "
                   "WHERE si_id='SI-DC-027' AND link_type='DELIVERS'").fetchall()
    assert t == [("Data Modernization", "Data Platform Foundation and Setup", "Data Modernization", "OFF-DATA-MOD")]
    for sql in ["INSERT INTO scope_item_link(si_id,offering_id,sub_offering_id,capability_id,link_type,confidence,is_primary) VALUES ('SI-DC-027','OFF-PCE','OFF-DMOD-D20','OFF-PCE.C01','DELIVERS','M',0)",   # data product off DMOD
                "INSERT INTO scope_item_link(si_id,offering_id,sub_offering_id,capability_id,link_type,confidence,is_primary) VALUES ('SI-DC-027','OFF-DMOD',NULL,'OFF-DMOD.C01','DELIVERS','M',0)",          # DMOD without data product
                "INSERT INTO scope_item_link(si_id,offering_id,sub_offering_id,capability_id,link_type,confidence,is_primary) VALUES ('SI-DC-028','OFF-DMOD','OFF-DMOD-D20',NULL,'DELIVERS','M',0)",          # no capability
                "INSERT INTO offering_capability(capability_id,offering_id,capability_name,description) VALUES ('OFF-DMOD.C02','OFF-DMOD','x','y')"]:                                         # second DMOD capability
        with pytest.raises(sqlite3.IntegrityError): db.execute(sql)

# ---- AC-51: every bad relationship is rejected (SQLite emulation here; tools/pg_verify.py runs the same on real PostgreSQL)
import sys as _sys
_sys.path.insert(0, str(R / "tools"))
from relationship_probes import PROBES, CROSS_TABLE
@pytest.mark.parametrize("label,sql", PROBES, ids=[p[0] for p in PROBES])
def test_ac51_bad_relationship_rejected(db, label, sql):
    if label.startswith("trigger"): pytest.skip("tech-stack trigger is plpgsql; covered by test_08 and tools/pg_verify.py")
    db.execute("SAVEPOINT p")
    try:
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(sql)
            if db.execute("PRAGMA foreign_key_check").fetchall(): raise sqlite3.IntegrityError("fk")
    finally:
        db.execute("ROLLBACK TO p")
@pytest.mark.parametrize("label,sql", CROSS_TABLE, ids=[p[0] for p in CROSS_TABLE])
def test_ac52_cross_table_rule_caught_by_violations_view(db, label, sql):
    assert db.execute("SELECT COUNT(*) FROM v_relationship_violations").fetchone()[0] == 0
    db.execute("SAVEPOINT q")
    try:
        db.execute(sql)
        assert db.execute("SELECT COUNT(*) FROM v_relationship_violations").fetchone()[0] > 0, label
    finally:
        db.execute("ROLLBACK TO q")
