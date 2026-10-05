#!/usr/bin/env python3
"""Load the direct GSIM -> Productised Offering mapping contract (PLAN.md §31.2.3).

Reads one versioned source set under handoff/sources/offering_map/<version>/ —
the eight GTM offerings, their seventy capabilities, the nine gap clusters, the
nineteen routing rules, the platform guard, the catalogue crosswalk, and one
decision per Scope Item with its secondary links — and writes migration 0016's
tables. Every decision row is written PROPOSED: the workbook's own Read_Me says
an SME has not reviewed the Mapping tab, and nothing reaches a rail until a
person approves (CLAUDE.md).

IDEMPOTENT, AND NEVER OVERWRITES A DECISION. The cloud gate job runs this on
every deploy against a database that is already in use, so:

  * reference rows (offerings, capabilities, gap clusters, rules, guard) are
    inserted ON CONFLICT DO NOTHING — a row a person has since edited keeps
    its edit;
  * a Scope Item that already has a decision row, in any state, is left alone;
    only items with no row get the contract's row;
  * a Scope Item named by the contract but absent from the master (deleted,
    never loaded) is reported and skipped;
  * the run prints what it did, and exits non-zero on any error, inside one
    transaction.

The loader's own logic is small on purpose: it copies the contract into the
tables and translates nothing except the regex dialect (Python's `\\b` word
boundary is PostgreSQL's `\\y`). Routing agreement and the platform guard are
enforced by the database trigger as the rows go in — inserting the reference
set IS the first test of the rules (PLAN.md §31.2.7 AC-B01/AC-B08).

Connection: DATABASE_URL, else PGHOST/PGPORT/PGDATABASE/PGUSER/PGPASSWORD —
the same contract as seed/load_backend.py and db/migrate.py.
"""
import csv
import json
import os
import sys
from collections import defaultdict
from pathlib import Path

import psycopg2
import psycopg2.extras as ex

REPO = Path(__file__).resolve().parent.parent
SOURCES = REPO / "handoff" / "sources" / "offering_map"
DEFAULT_VERSION = "MAP-2026-10-05-v2"


def connect():
    dsn = os.environ.get("DATABASE_URL")
    if dsn:
        return psycopg2.connect(dsn)
    return psycopg2.connect(
        host=os.environ.get("PGHOST", "localhost"), port=os.environ.get("PGPORT", "5432"),
        dbname=os.environ.get("PGDATABASE", "estimator"), user=os.environ.get("PGUSER", "postgres"),
        password=os.environ.get("PGPASSWORD", "pg"),
    )


def read_csv(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as fh:
        return [{k: (v if v != "" else None) for k, v in row.items()} for row in csv.DictReader(fh)]


def to_postgres_regex(pattern: str | None) -> str | None:
    """The contract's patterns are Python `re`. The one construct that differs
    in PostgreSQL's ARE dialect is the word boundary: `\\b` is a backspace
    there, `\\y` is the boundary. Nothing else in the nineteen rules needs
    translating, and a parity test (test_offering_routing.py) asserts the two
    engines agree on every reference item and every new-item case."""
    if pattern is None:
        return None
    return pattern.replace("\\b", "\\y")


def workbook_reasons(path: Path) -> dict[str, str]:
    """The Mapping tab's Reason column, per item: the row's rationale."""
    try:
        import openpyxl
    except ImportError:  # the gate job image has it; a bare developer machine may not
        print("  (openpyxl not installed: rationale column left blank)")
        return {}
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    rows = wb["Mapping"].iter_rows(values_only=True)
    header = next(rows)
    idx = {name: i for i, name in enumerate(header)}
    out = {}
    for row in rows:
        if row[idx["SI_ID"]]:
            out[row[idx["SI_ID"]]] = row[idx["Reason"]]
    return out


def main() -> int:
    version = os.environ.get("ESTIMATOR_OFFERING_MAP_VERSION", DEFAULT_VERSION)
    src = SOURCES / version
    manifest_path = src / "MANIFEST.json"
    if not manifest_path.exists():
        print(f"ABORT: {manifest_path} is missing", file=sys.stderr)
        return 1
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("mapping_version") != version:
        print(f"ABORT: manifest says {manifest.get('mapping_version')!r}, directory says {version!r}", file=sys.stderr)
        return 1
    proposed_by = f"reference workbook {version}"

    offerings = read_csv(src / "offerings.csv")
    capabilities = read_csv(src / "capabilities.csv")
    gaps = read_csv(src / "gap_clusters.csv")
    rules = read_csv(src / "routing_rules.csv")
    guard = read_csv(src / "platform_guard.csv")
    crosswalk = {r["gtm_offering_id"]: r for r in read_csv(src / "catalogue_crosswalk.csv")}
    platforms = read_csv(src / "offering_platforms.csv")
    mapping = read_csv(src / "mapping.csv")
    # scope_items.csv in the same set is the contract's copy of the GSIM for
    # reconciliation evidence only. It is never loaded: the GSIM comes from the
    # workbook through load_backend.py and nowhere else (CLAUDE.md).
    links = read_csv(src / "links.csv")
    reasons = workbook_reasons(src / "Scope_Item_Offering_Map.xlsx")

    stack = defaultdict(list)
    for p in platforms:
        stack[p["offering_id"]].append(p["platform_name"])

    conn = connect()
    conn.autocommit = False
    cur = conn.cursor()
    try:
        # ---- the reference tables -------------------------------------------------
        ex.execute_values(cur, """
            INSERT INTO offref.gtm_offering (gtm_offering_id, offering_name, short_code, catalogue_offering_id, tech_stack, source_doc, source_version)
            VALUES %s ON CONFLICT (gtm_offering_id) DO NOTHING""",
            [(o["offering_id"], o["offering_name"], o["short_code"],
              crosswalk.get(o["offering_id"], {}).get("catalogue_offering_id"),
              "; ".join(stack.get(o["offering_id"], [])) or None,
              manifest.get("offerings_source", "Productized_Offerings_GTM_Positioning.docx"), version)
             for o in offerings])
        ex.execute_values(cur, """
            INSERT INTO offref.gtm_offering_capability (capability_id, gtm_offering_id, capability_name, capability_type, description)
            VALUES %s ON CONFLICT (capability_id) DO NOTHING""",
            [(c["capability_id"], c["offering_id"], c["capability_name"], c["capability_type"], c["description"]) for c in capabilities])
        ex.execute_values(cur, """
            INSERT INTO mapping.offering_gap_cluster (gap_cluster_id, candidate_offering, finding)
            VALUES %s ON CONFLICT (gap_cluster_id) DO NOTHING""",
            [(g["gap_cluster_id"], g["candidate_offering"], g["finding"]) for g in gaps])
        ex.execute_values(cur, """
            INSERT INTO mapping.offering_routing_rule (rule_id, priority, platform_regex, group_regex, template_regex, gtm_offering_id, rationale, source_version)
            VALUES %s ON CONFLICT (rule_id) DO NOTHING""",
            [(r["rule_id"], int(r["priority"]), to_postgres_regex(r["platform_regex"]), to_postgres_regex(r["group_regex"]),
              to_postgres_regex(r["template_regex"]), r["offering_id"], r["rationale"], version) for r in rules])
        ex.execute_values(cur, """
            INSERT INTO mapping.offering_platform_guard (platform_name, gtm_offering_id, source_version)
            VALUES %s ON CONFLICT DO NOTHING""",
            [(g["platform_name"], g["gtm_offering_id"], version) for g in guard])

        # ---- the decisions, only for items that have none ---------------------------
        cur.execute("SELECT si_id FROM gsim.scope_item")
        in_master = {r[0] for r in cur.fetchall()}
        cur.execute("SELECT si_id FROM mapping.scope_item_offering_link")
        already = {r[0] for r in cur.fetchall()}
        missing = sorted(m["si_id"] for m in mapping if m["si_id"] not in in_master)
        todo = [m for m in mapping if m["si_id"] in in_master and m["si_id"] not in already]

        primary_links = {(l["si_id"], l["offering_id"]): l for l in links if l["link_type"] == "DELIVERS" and l["is_primary"] == "1"}
        inserted = 0
        for m in todo:
            if m["status"] == "PRODUCTISED":
                prim = primary_links.get((m["si_id"], m["offering_id"]))
                if prim is None or prim["capability_id"] != m["capability_id"]:
                    raise RuntimeError(f"{m['si_id']}: mapping.csv and links.csv disagree on the primary link")
            cur.execute("""
                INSERT INTO mapping.scope_item_offering_link
                  (si_id, link_status, gtm_offering_id, capability_id, gap_cluster_id, confidence, method,
                   mapping_version, rationale, capability_confirmed, mapping_status, origin, proposed_by)
                VALUES (%s, %s, %s, %s, %s, %s, 'REFERENCE', %s, %s, true, 'PROPOSED', 'REFERENCE', %s)
                """, (m["si_id"], m["status"], m["offering_id"], m["capability_id"], m["gap_cluster_id"],
                      m["confidence"], version, reasons.get(m["si_id"]), proposed_by))
            inserted += 1
        todo_ids = {m["si_id"] for m in todo}
        secondary = [l for l in links if l["si_id"] in todo_ids and not (l["link_type"] == "DELIVERS" and l["is_primary"] == "1")]
        ex.execute_values(cur, """
            INSERT INTO mapping.scope_item_offering_link_secondary
              (si_id, gtm_offering_id, capability_id, link_type, confidence, mapping_version, mapping_status, origin, proposed_by)
            VALUES %s ON CONFLICT DO NOTHING""",
            [(l["si_id"], l["offering_id"], l["capability_id"], l["link_type"], l["confidence"], version, "PROPOSED", "REFERENCE", proposed_by)
             for l in secondary])

        cur.execute("SELECT count(*) FROM offref.gtm_offering"); n_off = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM offref.gtm_offering_capability"); n_cap = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM mapping.offering_routing_rule"); n_rules = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM mapping.scope_item_offering_link"); n_links = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM mapping.scope_item_offering_link_secondary"); n_sec = cur.fetchone()[0]
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    print(json.dumps({
        "mapping_version": version,
        "offerings": n_off, "capabilities": n_cap, "gap_clusters": len(gaps), "routing_rules": n_rules,
        "platform_guard_rows": len(guard),
        "decisions_inserted_now": inserted, "decisions_already_present": len(already),
        "decisions_total": n_links, "secondary_links_total": n_sec,
        "contract_items_not_in_master": missing,
        "every_decision_proposed": True,
    }, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
