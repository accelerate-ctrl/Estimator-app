#!/usr/bin/env python3
"""AC-N04 — every relationship probe is rejected on the real database, and both integrity views are empty (PLAN.md §33.7 gate 3).

The package's tools/pg_verify.py proves the composite keys on an embedded
PostgreSQL with stand-in schemas. This gate runs the same probes — and the
0016 governance the repository adds on top — against the seeded database
this repository builds (`make db-gate`), inside a transaction that is rolled
back. A probe is a write that violates one of R1–R4, the status shape, the
tech stack, the platform guard, the routing agreement or the rule guard; the
gate fails if any probe is ACCEPTED, or if either integrity view is
non-empty before or after.

    PGPASSWORD=pg .venv/bin/python qa/offering_map/relationship_gate.py
"""
import json
import os
import sys

import psycopg

DMOD = "OFF-DMOD.C01"
MAP = """INSERT INTO offering.scope_item_mapping (si_id, status, offering_id, sub_offering_id, capability_id, gap_cluster_id, service_type, confidence, decision_status, rationale, mapping_version, method, origin, proposed_by, override_reason)
         VALUES (%s, %s, %s, %s, %s, %s, %s, 'H', 'FINAL', 'probe', 'probe', 'SME', 'USER', 'probe', %s)"""
LINK = """INSERT INTO offering.scope_item_link (si_id, offering_id, sub_offering_id, capability_id, link_type, confidence, is_primary, origin, proposed_by)
          VALUES (%s, %s, %s, %s, %s, 'M', %s, 'USER', 'probe')"""

PROBES = [
    # (name, sql, params, what must appear in the refusal)
    ("R1 decision names a data product as the offering", MAP, ("SI-CHM-001", "PRODUCTISED", "OFF-DMOD-D01", None, DMOD, None, None, "probe"), "fkey|not allowed"),
    ("R1 link names a data product as the offering", LINK, ("SI-CHM-001", "OFF-DMOD-D01", None, None, "ENABLES", False), "fkey"),
    ("R1 routing rule to a data product", "UPDATE offering.routing_rule SET offering_id = 'OFF-DMOD-D01' WHERE rule_id = 'R12a'", (), "routing_rule_offering_is_productised"),
    ("R1 deal offering is a data product", "WITH e AS (INSERT INTO estimate.estimate (estimate_name, owner_user_id) VALUES ('probe', 'probe') RETURNING estimate_id) INSERT INTO offering.estimate_deal_offering (estimate_id, offering_id, added_by) SELECT estimate_id, 'OFF-DMOD-D01', 'probe' FROM e", (), "fkey"),
    ("R2 data product under another offering (decision)", MAP, ("SI-FSC-069", "PRODUCTISED", "OFF-FSCP", "OFF-DMOD-D01", "OFF-FSCP.C01", None, None, "probe"), "check1|fkey"),
    ("R2 data product under another offering (link)", LINK, ("SI-CHM-001", "OFF-PCE", "OFF-DMOD-D01", "OFF-PCE.C01", "DELIVERS", False), "scope_item_link_check|fkey"),
    ("R2 Data Modernization decision without a data product", MAP, ("SI-DC-018", "PRODUCTISED", "OFF-DMOD", None, DMOD, None, None, "probe"), "check1"),
    ("R2 Data Modernization DELIVERS link without a data product", LINK, ("SI-CHM-001", "OFF-DMOD", None, DMOD, "DELIVERS", False), "scope_item_link_check"),
    ("R2 unknown data product", MAP, ("SI-DC-018", "PRODUCTISED", "OFF-DMOD", "OFF-DMOD-D99", DMOD, None, None, "probe"), "fkey"),
    ("R3 capability of another offering (decision)", MAP, ("SI-CHM-001", "PRODUCTISED", "OFF-SPOG", None, "OFF-FSCP.C01", None, None, "probe"), "capability_id_offering_id_fkey"),
    ("R3 capability of another offering (link)", LINK, ("SI-CHM-001", "OFF-SPOG", None, "OFF-FSCP.C01", "DELIVERS", False), "capability_id_offering_id_fkey"),
    ("R3 a second Data Modernization capability", "INSERT INTO offering.offering_capability (capability_id, offering_id, capability_name, description) VALUES ('OFF-DMOD.C02', 'OFF-DMOD', 'x', 'x')", (), "one_dmod_capability"),
    ("R4 capability under a data product", "INSERT INTO offering.offering_capability (capability_id, offering_id, capability_name, description) VALUES ('OFF-DMOD-D01.C01', 'OFF-DMOD-D01', 'x', 'x')", (), "fkey"),
    ("R4 stack row under a data product", "INSERT INTO offering.offering_platform_stack (offering_id, platform_id) VALUES ('OFF-DMOD-D01', 'PLT-DC')", (), "fkey"),
    ("R4 crosswalk under a data product", "INSERT INTO offering.offering_catalogue_crosswalk (offering_id, catalogue_offering_id) VALUES ('OFF-DMOD-D01', 'OFF-X')", (), "fkey"),
    ("R4 a data product under a data product", "INSERT INTO offering.offering (offering_id, offering_name, short_code, parent_offering_id, offering_level, category, source) VALUES ('OFF-DMOD-D99', 'x', 'X99', 'OFF-DMOD-D01', 'DATA_PRODUCT_OFFERING', 'c', 's')", (), "offering_check|fkey"),
    ("R4 a data product under another productised offering", "INSERT INTO offering.offering (offering_id, offering_name, short_code, parent_offering_id, offering_level, category, source) VALUES ('OFF-PCE-D01', 'x', 'X98', 'OFF-PCE', 'DATA_PRODUCT_OFFERING', 'c', 's')", (), "offering_check"),
    ("shape: productised without a capability", MAP, ("SI-CHM-001", "PRODUCTISED", "OFF-SPOG", None, None, None, None, "probe"), "scope_item_mapping_check"),
    ("shape: gap with an offering", MAP, ("SI-CHM-001", "GAP", "OFF-SPOG", None, "OFF-SPOG.C01", "GC-SEC", None, "probe"), "scope_item_mapping_check"),
    ("shape: delivery service with an offering", MAP, ("SI-CHM-001", "DELIVERY_SERVICE", "OFF-SPOG", None, "OFF-SPOG.C01", None, "TRAINING", "probe"), "scope_item_mapping_check"),
    ("shape: PRODUCTISED_SERVICE as a delivery-service type", MAP, ("SI-CHM-001", "DELIVERY_SERVICE", None, None, None, None, "PRODUCTISED_SERVICE", None), "GTM-sold exception"),
    ("shape: ENABLES with a capability", LINK, ("SI-CHM-001", "OFF-SPOG", None, "OFF-SPOG.C01", "ENABLES", False), "scope_item_link_check"),
    ("shape: ENABLES as the primary", LINK, ("SI-CHM-001", "OFF-SPOG", None, None, "ENABLES", True), "scope_item_link_check1"),
    ("shape: a second primary", LINK, ("SI-DC-037", "OFF-PCE", None, "OFF-PCE.C01", "DELIVERS", True), "one_primary_per_item"),
    ("shape: the same link twice", LINK, ("SI-DC-037", "OFF-FSCP", None, "OFF-FSCP.C01", "DELIVERS", False), "one_link_per_target"),
    ("stack: a link outside the offering's tech stack", LINK, ("SI-DC-037", "OFF-CCM", None, "OFF-CCM.C02", "DELIVERS", False), "not in the offering tech stack"),
    ("guard: a Data Cloud item as FSCP", MAP, ("SI-DC-018", "PRODUCTISED", "OFF-FSCP", None, "OFF-FSCP.C01", None, None, "probe"), "not allowed for platform"),
    ("routing: a disagreement without an override reason", MAP, ("SI-FSC-069", "PRODUCTISED", "OFF-CCM", None, "OFF-CCM.C02", None, None, None), "disagrees with routing rule"),
    ("gap: a retired cluster", "UPDATE offering.gap_cluster SET is_active = false WHERE gap_cluster_id = 'GC-SEC'; " + MAP, ("SI-DMG-001", "GAP", None, None, None, "GC-SEC", None, None), "is retired"),
    ("rules: retiring a rule the reference stands on", "UPDATE offering.routing_rule SET is_active = false WHERE rule_id = 'R07'", (), "Rule change refused"),
    ("rules: retiring a service rule the reference stands on", "UPDATE offering.service_rule SET is_active = false WHERE rule_id = 'S03'", (), "Rule change refused"),
    ("companion: a target that is neither a capability nor a data product", "INSERT INTO offering.companion_rule (rule_id, primary_target, companion_target, origin, evidence) VALUES ('T99', 'OFF-AGW.C01', 'OFF-NOPE.C01', 'CURATED', 'probe')", (), "neither a capability nor a data-product offering"),
]


def conninfo() -> str:
    return os.environ.get("DATABASE_URL") or (
        f"host={os.environ.get('PGHOST', 'localhost')} port={os.environ.get('PGPORT', '5432')} dbname={os.environ.get('PGDATABASE', 'estimator')} "
        f"user={os.environ.get('PGUSER', 'postgres')} password={os.environ.get('PGPASSWORD', 'pg')}")


def main() -> int:
    results, accepted = [], []
    with psycopg.connect(conninfo()) as conn:
        def views():
            v = conn.execute("SELECT count(*) FROM offering.v_relationship_violations").fetchone()[0]
            m = conn.execute("SELECT count(*) FROM offering.v_mapping_link_mismatch").fetchone()[0]
            ls = conn.execute("SELECT count(*) FROM offering.v_line_sync_violations").fetchone()[0]   # PLAN.md §43: the lines agree with the rails
            return v, m, ls
        before = views()
        for name, sql, params, expect in PROBES:
            with conn.transaction():
                if sql.startswith("INSERT INTO offering.scope_item_mapping") or sql.endswith(MAP):
                    conn.execute("DELETE FROM offering.scope_item_mapping WHERE si_id = %s", (params[0],))   # the probe item starts without a decision
                try:
                    with conn.transaction():
                        for stmt in [s for s in sql.split("; ") if s.strip()]:
                            conn.execute(stmt, params if "%s" in stmt else None)
                    n = conn.execute("SELECT count(*) FROM offering.v_integrity_violations").fetchone()[0]
                    outcome = "ACCEPTED" if n == 0 else f"ACCEPTED (but {n} violation row(s) in the view)"
                    accepted.append(name)
                except psycopg.Error as exc:
                    msg = str(exc).splitlines()[0]
                    ok = any(e in str(exc) for e in expect.split("|"))
                    outcome = f"rejected: {msg[:110]}" + ("" if ok else f"  [UNEXPECTED WORDING: wanted {expect}]")
                    if not ok:
                        accepted.append(name + " (wording)")
                results.append({"probe": name, "outcome": outcome})
                raise psycopg.Rollback   # noqa: TRY301 — every probe is rolled back
        after = views()
    out = {"probes": len(PROBES), "rejected": len(PROBES) - len(accepted), "accepted": accepted, "results": results,
           "integrity_before": {"relationship_violations": before[0], "mapping_link_mismatch": before[1], "line_sync_violations": before[2]},
           "integrity_after": {"relationship_violations": after[0], "mapping_link_mismatch": after[1], "line_sync_violations": after[2]},
           "all_pass": not accepted and before == (0, 0, 0) and after == (0, 0, 0)}
    print(json.dumps(out, indent=1))
    return 0 if out["all_pass"] else 2


if __name__ == "__main__":
    sys.exit(main())
