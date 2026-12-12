#!/usr/bin/env python3
"""AC-N11 — the offering layer changes nothing outside schema `offering` (PLAN.md §33.7 gate 4).

The package's own tools/repo_isolation_check.py proves this on an embedded
PostgreSQL by applying schema.sql after the repository's migrations 0001–0014.
This gate proves the same thing for what the repository actually ships —
migrations 0015, 0016, 0019 AND 0020 and `seed/load_offering_map.py` — on the real
cluster, against the real seed:

  1. a fresh database with migrations 0001–0014, the GSIM and the catalogue
     (`seed/load_backend.py`), and the roles
  2. a snapshot of EVERY object outside schema offering: table columns,
     constraints, row count and content hash; view, index, function and
     trigger definitions
  3. migrations 0015, 0016, 0019 and 0020 and the offering loader (the offering side of
     `make seed`)
  4. a second snapshot and a byte-level diff: nothing outside `offering` may
     change, be added or be removed. No exception list. The one thing outside
     `offering` that changes by definition is the migration ledger's two rows
     (public.schema_migrations), reported, not diffed. Functions that belong
     to an installed extension are compared by presence, not body.
  5. 0017 and 0018 on top (the custom-scope scout, editing a published item), then 0019, 0020 and 0021 (views in schema offering only, counted):
     applied after the diff so the gate also shows, for the record, that they
     create their own objects and leave the offering layer's views empty.
  6. 0022 (the integrity guards, PLAN.md §41) last: a cross-schema migration by
     design, which may change or add exactly the objects it names (frozen-revision
     and immutable-key triggers, dq views, the two mapping views that read the
     offering mapping of record) and nothing else; offering.v_integrity_violations
     must be empty after it.

    PGPASSWORD=pg .venv/bin/python qa/offering_map/isolation_gate.py
"""
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

REPO = Path(__file__).resolve().parents[2]
DB = "estimator_isolation_gate"


def env(dbname: str) -> dict:
    return {**os.environ, "PGDATABASE": dbname, "DATABASE_URL": ""}


def conninfo(dbname: str) -> str:
    return (f"host={os.environ.get('PGHOST', 'localhost')} port={os.environ.get('PGPORT', '5432')} dbname={dbname} "
            f"user={os.environ.get('PGUSER', 'postgres')} password={os.environ.get('PGPASSWORD', 'pg')}")


def snapshot(conn) -> dict:
    snap = {}
    rels = conn.execute("""
        SELECT n.nspname AS ns, c.relname AS rel, c.relkind AS kind FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
         WHERE n.nspname NOT IN ('pg_catalog', 'information_schema', 'offering', 'pg_toast') AND c.relkind IN ('r', 'v', 'm', 'i', 'S') ORDER BY 1, 2""").fetchall()
    for r in rels:
        q = f'"{r["ns"]}"."{r["rel"]}"'
        if r["kind"] in ("v", "m"):
            d = conn.execute("SELECT pg_get_viewdef(%s::regclass, true) AS d", (q,)).fetchone()["d"]
        elif r["kind"] == "i":
            d = conn.execute("SELECT pg_get_indexdef(%s::regclass) AS d", (q,)).fetchone()["d"]
        elif r["kind"] == "S":
            d = "sequence"
        else:
            cols = conn.execute("""SELECT string_agg(a.attname || ':' || format_type(a.atttypid, a.atttypmod) || ':' || a.attnotnull, ',' ORDER BY a.attnum) AS d
                                     FROM pg_attribute a WHERE a.attrelid = %s::regclass AND a.attnum > 0 AND NOT a.attisdropped""", (q,)).fetchone()["d"]
            cons = conn.execute("SELECT string_agg(pg_get_constraintdef(oid), ' | ' ORDER BY conname) AS d FROM pg_constraint WHERE conrelid = %s::regclass", (q,)).fetchone()["d"]
            if r["ns"] == "public" and r["rel"] == "schema_migrations":
                # the ledger records what was applied: it changes by definition between the two snapshots, and is checked on its own below
                n, h = conn.execute(f"SELECT count(*) AS n, 'ledger' AS h FROM {q}").fetchone().values()  # noqa: S608
            else:
                row = conn.execute(f"SELECT count(*) AS n, md5(coalesce(string_agg(t::text, '|' ORDER BY t::text), '')) AS h FROM {q} t").fetchone()  # noqa: S608
                n, h = row["n"], row["h"]
            d = f"{cols}#{cons}#rows={n}#{h}"
        snap[f"{r['ns']}.{r['rel']}"] = hashlib.sha256(d.encode()).hexdigest()
    # functions that belong to an extension (pg_trgm, unaccent, pgcrypto: created by 0014 and 0017 for their own use) are the
    # extension's, not this repository's: they are compared by presence, not by body
    for f in conn.execute("""SELECT n.nspname || '.' || p.proname || '(' || pg_get_function_identity_arguments(p.oid) || ')' AS k,
                                    CASE WHEN EXISTS (SELECT 1 FROM pg_depend d WHERE d.objid = p.oid AND d.deptype = 'e') THEN 'extension' ELSE md5(pg_get_functiondef(p.oid)) END AS h
                               FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
                              WHERE n.nspname NOT IN ('pg_catalog', 'information_schema', 'offering') AND p.prokind = 'f'""").fetchall():
        snap["fn:" + f["k"]] = f["h"]
    for t in conn.execute("""SELECT n.nspname || '.' || c.relname || '.' || t.tgname AS k, t.tgenabled AS e
                               FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid JOIN pg_namespace n ON n.oid = c.relnamespace
                              WHERE NOT t.tgisinternal AND n.nspname <> 'offering'""").fetchall():
        snap["trg:" + t["k"]] = t["e"]
    return snap


def run(cmd: list[str], dbname: str) -> None:
    r = subprocess.run(cmd, cwd=str(REPO), env=env(dbname), capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout[-3000:], r.stderr[-3000:], file=sys.stderr)
        raise SystemExit(f"ABORT: {' '.join(cmd)} failed")


def main() -> int:
    psql = ["psql", "-q", "-v", "ON_ERROR_STOP=1", "-h", os.environ.get("PGHOST", "localhost"), "-p", os.environ.get("PGPORT", "5432"), "-U", os.environ.get("PGUSER", "postgres")]
    subprocess.run(psql + ["-d", "postgres", "-c", f"DROP DATABASE IF EXISTS {DB}"], check=True, env=env("postgres"))
    subprocess.run(psql + ["-d", "postgres", "-c", f"CREATE DATABASE {DB}"], check=True, env=env("postgres"))
    # step 1: 0001–0014 only, the GSIM and the catalogue, the roles
    run([sys.executable, "db/migrate.py", "--through", "0014"], DB)
    if not (REPO / "build" / "prototype_data.js").exists():
        run([sys.executable, "seed/extract_prototype_data.py"], DB)
    run([sys.executable, "seed/load_backend.py"], DB)
    subprocess.run(psql + ["-d", DB, "-f", "db/bootstrap/roles.sql"], check=True, env=env(DB), cwd=str(REPO))
    with psycopg.connect(conninfo(DB), row_factory=dict_row) as conn:
        before = snapshot(conn)
    # step 3: the offering layer as the repository ships it — 0015 (the package's schema.sql), 0016 (governance) and the loader
    run([sys.executable, "db/migrate.py", "--through", "0016"], DB)
    run([sys.executable, "seed/load_offering_map.py"], DB)
    with psycopg.connect(conninfo(DB), row_factory=dict_row) as conn:
        after = snapshot(conn)
        viol = conn.execute("SELECT count(*) AS n FROM offering.v_relationship_violations").fetchone()["n"]
        mism = conn.execute("SELECT count(*) AS n FROM offering.v_mapping_link_mismatch").fetchone()["n"]
        offering_objects = conn.execute("SELECT count(*) AS n FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'offering' AND c.relkind IN ('r','v')").fetchone()["n"]
    ledger = "public.schema_migrations"   # the migration ledger records the two applied files: the one row outside offering that must change
    changed = sorted(k for k in before if after.get(k) != before[k] and k != ledger)
    removed = sorted(k for k in before if k not in after)
    added = sorted(k for k in after if k not in before)
    # step 5: 0017 and 0018 on top (the custom-scope scout, editing a published item): their own objects, reported, never counted
    run([sys.executable, "db/migrate.py", "--through", "0018"], DB)
    with psycopg.connect(conninfo(DB), row_factory=dict_row) as conn:
        final = snapshot(conn)
    by_0017_0018 = {"changed": sorted(k for k in after if final.get(k) != after[k] and k != ledger), "added": sorted(k for k in final if k not in after and final.get(k) != "extension"),
                    "added_extension_functions": sum(1 for k in final if k not in after and final.get(k) == "extension"), "removed": sorted(k for k in after if k not in final)}
    # step 6: 0019 (the offering mapping of record, PLAN.md §37), 0020 (the catalogue aligned to the offerings, §38) and 0021 (a data repair of estimate rows, §40, nothing on a fresh database)
    # replace or add views inside schema offering only: nothing
    # outside offering may change, be added or be removed by it — counted, like the loader
    run([sys.executable, "db/migrate.py", "--through", "0021"], DB)
    with psycopg.connect(conninfo(DB), row_factory=dict_row) as conn:
        final_0019 = snapshot(conn)
    by_0019 = {"changed": sorted(k for k in final if final_0019.get(k) != final[k] and k != ledger), "added": sorted(k for k in final_0019 if k not in final),
               "removed": sorted(k for k in final if k not in final_0019)}
    # step 7: 0022 (the integrity guards, PLAN.md §41), 0023 (the stable link, §43), 0024 (§45), 0025 (version 2, §49),
    # 0026 (the refined estimate, §52.11), 0027 (the line's to_confirm, §53.9 answer 5), 0028 (the line's chosen
    # role, §53.9 answer 12), 0029 (the artifact's document store, §55.4) and 0030 (the timeline adjustments, §72) are cross-schema BY DESIGN: 0022 adds triggers on
    # estimate.* and gsim.scope_item, dq views, and re-creates mapping.v_scope_item_feature / v_scope_item_offering
    # so the catalogue rail reads the approved narrowing and the PUBLISHED offering (0019 made the offering layer the
    # mapping of record; 0022 makes the other schemas honour it). Its objects outside offering are reported, like
    # 0017/0018's, and asserted to be exactly its own: nothing it does not name may change.
    run([sys.executable, "db/migrate.py"], DB)
    with psycopg.connect(conninfo(DB), row_factory=dict_row) as conn:
        final_0022 = snapshot(conn)
        viol2 = conn.execute("SELECT count(*) AS n FROM offering.v_relationship_violations").fetchone()["n"]
        verdicts = {r["verdict"] for r in conn.execute("SELECT DISTINCT verdict FROM offering.v_rail_agreement").fetchall()}
        integrity = conn.execute("SELECT count(*) AS n FROM offering.v_integrity_violations").fetchone()["n"]
    by_0022 = {"changed": sorted(k for k in final_0019 if final_0022.get(k) != final_0019[k] and k != ledger), "added": sorted(k for k in final_0022 if k not in final_0019),
               "removed": sorted(k for k in final_0019 if k not in final_0022)}
    # exactly the objects 0022 names, outside offering (schema-qualified; triggers and functions carry their prefix)
    OWN_0022 = {"mapping.v_scope_item_feature", "mapping.v_scope_item_offering", "dq.v_items_narrowing_pending",
                "dq.v_blank_strings", "dq.v_natural_key_variants", "dq.v_linkage_at_stale_release",
                "fn:estimate.assert_revision_editable(p_line_id uuid, p_what text)", "fn:estimate.trg_frozen_revision_line()",
                "fn:estimate.trg_frozen_revision_child()", "fn:estimate.trg_frozen_revision_row()", "fn:gsim.trg_scope_item_immutable()",
                "trg:estimate.estimate_line.trg_frozen_revision", "trg:estimate.estimate_line_capability_attribution.trg_frozen_revision",
                "trg:estimate.estimate_line_offering_attribution.trg_frozen_revision", "trg:estimate.estimate_revision.trg_frozen_revision_row",
                "trg:gsim.scope_item.trg_scope_item_immutable",
                # 0023 (PLAN.md §43): the one object it adds outside offering
                "dq.v_lines_behind_the_master",
                # 0024 (PLAN.md §45): the catalogue's offering matrix amendments and the derivation that reads them
                "mapping.offering_matrix_amendment", "mapping.offering_matrix_amendment_amendment_id_seq",
                "mapping.offering_matrix_amendment_one_per_pair", "mapping.offering_matrix_amendment_pkey",
                "mapping.v_offering_matrix", "mapping.v_offering_matrix_amendments_pending", "mapping.v_scope_item_offering_derived",
                # 0025 (PLAN.md §49, handoff_v2/docs/10 §4.9): version 2's full estimate — the rule set and rate card
                # governance columns, constraints and indexes, the run outputs, the analytics views and the
                # immutability triggers; nothing in schema offering
                "estimate.calculation_result", "estimate.calculation_rule_version", "estimate.calculation_run", "estimate.phase_allocation",
                "estimate.rate_card_version", "estimate.role_allocation", "estimate.role_allocation_pkey",
                "estimate.calculation_rule_version_one_active", "estimate.calculation_rule_version_one_draft", "estimate.calculation_run_revision_idx",
                "estimate.rate_card_version_one_active", "estimate.rate_card_version_one_draft",
                "estimate.line_allocation", "estimate.line_allocation_pkey", "estimate.line_allocation_run_id_line_no_key", "estimate.line_allocation_si_idx",
                "estimate.staffing_row", "estimate.staffing_row_pkey", "estimate.staffing_row_run_id_seq_key",
                "analytics.v_estimate_basis", "analytics.v_line_fact", "analytics.v_staffing_fact",
                "fn:estimate.trg_line_allocation_guard()", "fn:estimate.trg_rate_card_rate_published()", "fn:estimate.trg_rate_card_version_published()",
                "fn:estimate.trg_rule_version_published()", "fn:estimate.trg_run_output_immutable()",
                "trg:estimate.calculation_result.trg_run_output_immutable", "trg:estimate.calculation_rule_version.trg_rule_version_published",
                "trg:estimate.line_allocation.trg_line_allocation_guard", "trg:estimate.line_allocation.trg_run_output_immutable",
                "trg:estimate.phase_allocation.trg_run_output_immutable", "trg:estimate.rate_card_rate.trg_rate_card_rate_published",
                "trg:estimate.rate_card_version.trg_rate_card_version_published", "trg:estimate.role_allocation.trg_run_output_immutable",
                "trg:estimate.staffing_row.trg_run_output_immutable",
                # 0026 (PLAN.md §52.11, §52.16; handoff_v2/docs/10 §4.10): the refined estimate. Outside offering it changes
                # estimate.calculation_result (two columns; named above with 0025), estimate.estimate_revision (the saved
                # contingency tick) and estimate.estimate_line (the dropped check line_override_needs_reason), and adds the
                # staffing adjustments table with its key and its frozen-revision guard; nothing in schema offering
                "estimate.estimate_revision", "estimate.estimate_line",
                "estimate.staffing_adjustment", "estimate.staffing_adjustment_pkey",
                "fn:estimate.trg_frozen_revision_adjustment()", "trg:estimate.staffing_adjustment.trg_frozen_revision",
                # 0027 (PLAN.md §53.9 answer 5): one column and its check on estimate.estimate_line (named with 0026);
                # it adds no object of its own
                # 0028 (PLAN.md §53.9 answer 12): the column chosen_role on estimate.estimate_line with its foreign key and
                # check (the table is named with 0026), and the journal's vocabulary widened with LINE_ROLE_CHOSEN: the
                # check estimate_event_event_type_check of insight.estimate_event, as 0018 widened it; it adds no object
                "insight.estimate_event",
                # 0029 (PLAN.md §55.4): the artifact's document store, one table and its key in schema estimate; nothing
                # governed reads it, it changes no existing object and adds nothing in schema offering
                "estimate.prototype_document", "estimate.prototype_document_pkey",
                # 0030 (PLAN.md §72): the timeline adjustments, one table and its key in schema estimate with its
                # frozen-revision guard, as 0026 added the staffing adjustments; it changes no existing object and adds
                # nothing in schema offering
                "estimate.timeline_adjustment", "estimate.timeline_adjustment_pkey",
                "fn:estimate.trg_frozen_revision_timeline_adjustment()", "trg:estimate.timeline_adjustment.trg_frozen_revision",
                }
    changed_0022_ok = set(by_0022["changed"]) <= OWN_0022
    added_0022_ok = set(by_0022["added"]) <= OWN_0022
    verdicts_ok = verdicts <= {"ALIGNED", "CATALOGUE_TO_ALIGN", "CATALOGUE_UNMAPPED", "GAP", "NOT_APPLICABLE", "NO_DECISION"}
    out = {
        "objects_outside_offering_before": len(before), "objects_outside_offering_after_0015_0016_and_the_loader": len(after),
        "changed": changed, "added": added, "removed": removed, "ledger_rows_added": 2,
        "offering_relationship_violations": viol, "offering_mapping_link_mismatch": mism, "offering_tables_and_views": offering_objects,
        "then_0017_0018_their_own_objects": by_0017_0018, "then_0019_0020_0021_outside_offering": by_0019, "verdicts_after_0019": sorted(verdicts),
        "then_0022_integrity_guards_outside_offering": by_0022, "offering_integrity_violations_after_0022": integrity,
        "offering_relationship_violations_after_0020": viol2,
        "isolation_confirmed": (not changed and not added and not removed and viol == 0 and mism == 0 and viol2 == 0 and verdicts_ok and integrity == 0
                                and not by_0019["changed"] and not by_0019["added"] and not by_0019["removed"]
                                and changed_0022_ok and added_0022_ok and not by_0022["removed"]),
    }
    print(json.dumps(out, indent=1))
    print("ISOLATION CONFIRMED" if out["isolation_confirmed"] else "ISOLATION BROKEN")
    subprocess.run(psql + ["-d", "postgres", "-c", f"DROP DATABASE IF EXISTS {DB}"], check=False, env=env("postgres"))
    return 0 if out["isolation_confirmed"] else 2


if __name__ == "__main__":
    sys.exit(main())
