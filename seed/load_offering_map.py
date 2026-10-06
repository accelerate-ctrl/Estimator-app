#!/usr/bin/env python3
"""Load (and re-base) the GSIM -> Productised Offering mapping contract (PLAN.md §31.2.3, §32).

Reads one versioned source set under handoff/sources/offering_map/<version>/ and writes
the offering layer of migrations 0016 and 0019: the eight GTM offerings and their
seventy capabilities, the gap clusters, the service types and rules, the routing
rules, the platform guard, the platform registry (canonical platforms, each
offering's stack, the GSIM aliases), the companion rules, and one decision per
Scope Item with its links.

THE LOAD IS A SYNC, NEVER AN OVERWRITE (PLAN.md §32.4). The cloud gate job runs
this on every deploy against a database that is already in use, so a later
version of the reference:

  * inserts a decision for an item that has none (PROPOSED, origin REFERENCE);
  * REPLACES IN PLACE a decision that is still the untouched reference
    (PROPOSED, origin REFERENCE);
  * for a decision a person APPROVED or touched (origin not REFERENCE, or any
    reviewed row) that the new reference disagrees with, writes ONE PENDING row
    in mapping.offering_link_reference_change and leaves the decision alone;
  * stamps mapping_version on a decision the reference agrees with;
  * adds the secondary links the reference carries and the database lacks
    (PROPOSED), and REJECTS (never deletes) reference links the new version
    dropped;
  * marks a gap cluster the new version no longer carries inactive;
  * reports every delivery service that has no capability classification and,
    only with --propose-service-classifications (never from `make seed`, whose
    state validation.sql pins), PROPOSES a SERVICE_ACTIVITY classification for
    each (PLAN.md §32.2 — the one list for delivery services);
  * refuses the whole load, inside one transaction, when the reference does not
    reproduce itself: the registry view must equal offering_tech_stack.csv, the
    active service rules must name every delivery service with 0 false
    positives, the routing rules every productised offering, and every primary
    link must agree with its decision row.

The loader translates nothing except the regex dialect (Python's `\\b` is
PostgreSQL's `\\y`). scope_items.csv in the set is reconciliation evidence and is
never loaded: the GSIM comes from the workbook through load_backend.py and
nowhere else (CLAUDE.md).

Connection: DATABASE_URL, else PGHOST/PGPORT/PGDATABASE/PGUSER/PGPASSWORD.
"""
import csv
import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

import psycopg2
import psycopg2.extras as ex
from psycopg2.extras import Json

REPO = Path(__file__).resolve().parent.parent
SOURCES = REPO / "handoff" / "sources" / "offering_map"
DEFAULT_VERSION = "MAP-2026-10-06-v5.2"
PRACTICE_LABELS = ("Change Management", "Data Migration")   # GSIM practice labels, not technologies
# The GTM offerings join offref.productised_offering through this explicit crosswalk only,
# never by string (PLAN.md §32.1). The v2 set carried it as a file; later sets inherit it.
CATALOGUE_CROSSWALK = {
    "OFF-FSCP": "OFF-FSC-PLATFORM", "OFF-PCE": "OFF-PERSONALIZED-ENGAGEMENT", "OFF-DAO": "OFF-DAO",
    "OFF-DLP": "OFF-DIGITAL-LENDING", "OFF-CCM": "OFF-CONTACT-CENTER", "OFF-SPOG": "OFF-SF-OPT",
    "OFF-AGW": "OFF-AGENTIC-WORKFORCE", "OFF-DMOD": "OFF-DATA-MOD",
}
DECISION_FIELDS = ("link_status", "gtm_offering_id", "capability_id", "gap_cluster_id", "service_type", "confidence")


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


def rx(pattern: str | None) -> str | None:
    """Python `re` -> PostgreSQL ARE: the word boundary is the one construct that differs."""
    return None if pattern is None else pattern.replace("\\b", "\\y")


PROPOSE_SERVICE_ACTIVITY_SQL = """
    INSERT INTO mapping.scope_item_classification (si_id, domain, classification, rationale, mapping_status, origin, proposed_by)
    SELECT l.si_id, 'CAPABILITY', 'SERVICE_ACTIVITY',
           'Delivery service in the offering mapping (' || %s || ', service type ' || l.service_type || '): engagement work with no capability binding — proposed so the two rails say one thing',
           'PROPOSED', 'REFERENCE', %s
      FROM mapping.scope_item_offering_link l
     WHERE l.link_status = 'DELIVERY_SERVICE' AND l.origin = 'REFERENCE'
       AND NOT EXISTS (SELECT 1 FROM mapping.scope_item_classification c WHERE c.si_id = l.si_id AND c.domain = 'CAPABILITY')
    RETURNING si_id"""


def main() -> int:
    propose_classifications = "--propose-service-classifications" in sys.argv[1:]
    version = os.environ.get("ESTIMATOR_OFFERING_MAP_VERSION", DEFAULT_VERSION)
    src = SOURCES / version
    data = src / "data" if (src / "data").exists() else src
    manifest_path = src / "MANIFEST.json"
    if not manifest_path.exists():
        print(f"ABORT: {manifest_path} is missing", file=sys.stderr)
        return 1
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("mapping_version") != version:
        print(f"ABORT: manifest says {manifest.get('mapping_version')!r}, directory says {version!r}", file=sys.stderr)
        return 1
    proposed_by = f"reference {version}"

    offerings = read_csv(data / "offerings.csv")
    capabilities = read_csv(data / "capabilities.csv")
    gaps = read_csv(data / "gap_clusters.csv")
    rules = read_csv(data / "routing_rules.csv")
    links = read_csv(data / "links.csv")
    mapping = {r["si_id"]: r for r in read_csv(data / "final_mapping.csv")} if (data / "final_mapping.csv").exists() \
        else {r["si_id"]: {**r, "decision_status": "FINAL", "ruling_id": None, "sme_check": None, "rationale": None, "service_type": None}
              for r in read_csv(data / "mapping.csv")}
    service_types = read_csv(data / "service_types.csv") if (data / "service_types.csv").exists() else []
    service_rules = read_csv(data / "service_rules.csv") if (data / "service_rules.csv").exists() else []
    registry = read_csv(data / "platform_registry.csv") if (data / "platform_registry.csv").exists() else []
    stack = read_csv(data / "offering_platform_stack.csv") if (data / "offering_platform_stack.csv").exists() else []
    aliases = read_csv(data / "platform_alias.csv") if (data / "platform_alias.csv").exists() else []
    expected_stack = read_csv(data / "offering_tech_stack.csv") if (data / "offering_tech_stack.csv").exists() else None
    companions = read_csv(data / "companion_rules.csv") if (data / "companion_rules.csv").exists() else []
    platforms_prose = read_csv(data / "offering_platforms.csv") if (data / "offering_platforms.csv").exists() else []
    guard_file = read_csv(data / "platform_guard.csv") if (data / "platform_guard.csv").exists() else None
    prose_stack = defaultdict(list)
    for p in platforms_prose:
        prose_stack[p["offering_id"]].append(p["platform_name"])

    summary: dict = {"mapping_version": version}
    conn = connect()
    conn.autocommit = False
    cur = conn.cursor()
    try:
        cur.execute("SELECT platform_name FROM gsim.platform")
        gsim_platforms = sorted(r[0] for r in cur.fetchall())

        # ---- reference tables (insert what is new; a row a person edited keeps its edit) ----
        ex.execute_values(cur, """
            INSERT INTO offref.gtm_offering (gtm_offering_id, offering_name, short_code, catalogue_offering_id, tech_stack, source_doc, source_version)
            VALUES %s ON CONFLICT (gtm_offering_id) DO NOTHING""",
            [(o["offering_id"], o["offering_name"], o["short_code"], CATALOGUE_CROSSWALK.get(o["offering_id"]),
              "; ".join(prose_stack.get(o["offering_id"], [])) or None,
              manifest.get("offerings_source", "Productized_Offerings_GTM_Positioning.docx"), version) for o in offerings])
        ex.execute_values(cur, """
            INSERT INTO offref.gtm_offering_capability (capability_id, gtm_offering_id, capability_name, capability_type, description)
            VALUES %s ON CONFLICT (capability_id) DO NOTHING""",
            [(c["capability_id"], c["offering_id"], c["capability_name"], c["capability_type"], c["description"]) for c in capabilities])
        ex.execute_values(cur, """
            INSERT INTO mapping.offering_gap_cluster (gap_cluster_id, candidate_offering, finding)
            VALUES %s ON CONFLICT (gap_cluster_id) DO NOTHING""",
            [(g["gap_cluster_id"], g["candidate_offering"], g["finding"]) for g in gaps])
        # a cluster the new version no longer carries is retired, kept, inactive
        cur.execute("UPDATE mapping.offering_gap_cluster SET is_active = false, retired_version = %s WHERE is_active AND NOT (gap_cluster_id = ANY(%s)) RETURNING gap_cluster_id",
                    (version, [g["gap_cluster_id"] for g in gaps]))
        summary["gap_clusters_retired_now"] = sorted(r[0] for r in cur.fetchall())
        cur.execute("UPDATE mapping.offering_gap_cluster SET is_active = true, retired_version = NULL WHERE NOT is_active AND gap_cluster_id = ANY(%s)",
                    ([g["gap_cluster_id"] for g in gaps],))
        if service_types:
            ex.execute_values(cur, """
                INSERT INTO offref.gtm_service_type (service_type, definition, source_version)
                VALUES %s ON CONFLICT (service_type) DO NOTHING""",
                [(t["service_type"], t["definition"], version) for t in service_types])
        ex.execute_values(cur, """
            INSERT INTO mapping.offering_routing_rule (rule_id, priority, platform_regex, group_regex, template_regex, gtm_offering_id, rationale, source_version)
            VALUES %s ON CONFLICT (rule_id) DO NOTHING""",
            [(r["rule_id"], int(r["priority"]), rx(r["platform_regex"]), rx(r["group_regex"]), rx(r["template_regex"]),
              r["offering_id"], r["rationale"], version) for r in rules])
        if service_rules:
            ex.execute_values(cur, """
                INSERT INTO mapping.offering_service_rule (rule_id, priority, platform_regex, group_regex, template_regex, exclude_regex, service_type, rationale, source_version)
                VALUES %s ON CONFLICT (rule_id) DO NOTHING""",
                [(r["rule_id"], int(r["priority"]), rx(r["platform_regex"]), rx(r["group_regex"]), rx(r["template_regex"]),
                  rx(r["exclude_regex"]), r["service_type"], r["rationale"], version) for r in service_rules])
        # the platform guard for a PRODUCTISED decision: the file where the set carries one,
        # else the (GSIM platform, offering) pairs the routing rules can produce
        if guard_file is not None:
            guard = {(g["platform_name"], g["gtm_offering_id"]) for g in guard_file}
        else:
            guard = set()
            for r in rules:
                for p in gsim_platforms:
                    if re.search(r["platform_regex"], p):
                        guard.add((p, r["offering_id"]))
        ex.execute_values(cur, """
            INSERT INTO mapping.offering_platform_guard (platform_name, gtm_offering_id, source_version)
            VALUES %s ON CONFLICT DO NOTHING""", [(p, o, version) for p, o in sorted(guard)])
        summary["platform_guard_rows"] = len(guard)

        # ---- the platform registry: canonical platforms, each offering's stack, the GSIM aliases ----
        if registry:
            ex.execute_values(cur, """
                INSERT INTO offref.gtm_platform (platform_id, platform_name, in_gsim, source_version)
                VALUES %s ON CONFLICT (platform_id) DO NOTHING""",
                [(p["platform_id"], p["platform_name"], p["in_gsim"] in ("1", "true", "True"), version) for p in registry])
            ex.execute_values(cur, """
                INSERT INTO mapping.offering_platform_stack (gtm_offering_id, platform_id, source_version)
                VALUES %s ON CONFLICT DO NOTHING""", [(s["offering_id"], s["platform_id"], version) for s in stack])
            unknown = sorted({a["gsim_platform"] for a in aliases} - set(gsim_platforms))
            if unknown:
                raise RuntimeError(f"platform_alias.csv names GSIM platforms the master does not have: {unknown}")
            ex.execute_values(cur, """
                INSERT INTO mapping.gsim_platform_alias (gsim_platform, platform_id, registered_by, source_version)
                VALUES %s ON CONFLICT DO NOTHING""", [(a["gsim_platform"], a["platform_id"], proposed_by, version) for a in aliases])
            cur.execute("SELECT gtm_offering_id, gsim_platform FROM mapping.v_offering_tech_stack")
            derived = {tuple(r) for r in cur.fetchall()}
            if expected_stack is not None:
                expected = {(r["offering_id"], r["gsim_platform"]) for r in expected_stack}
                if derived != expected:
                    raise RuntimeError(f"the registry view does not reproduce offering_tech_stack.csv: only derived {sorted(derived - expected)}, only expected {sorted(expected - derived)}")
            summary["tech_stack_pairs"] = len(derived)
        if companions:
            ex.execute_values(cur, """
                INSERT INTO mapping.offering_companion_rule (rule_id, primary_capability, platform_regex, text_regex, companion_capability, origin, evidence, is_active, source_version)
                VALUES %s ON CONFLICT (rule_id) DO NOTHING""",
                [(c["rule_id"], c["primary_capability"], rx(c["platform_regex"]), rx(c["text_regex"]), c["companion_capability"], c["origin"],
                  c["evidence"], c["active"] in ("1", "true", "True"), version) for c in companions])

        # ---- the decisions: a sync ----
        cur.execute("SELECT si_id FROM gsim.scope_item")
        in_master = {r[0] for r in cur.fetchall()}
        cur.execute("SELECT * FROM mapping.scope_item_offering_link")
        cols = [d[0] for d in cur.description]
        existing = {row[0]: dict(zip(cols, row)) for row in cur.fetchall()}
        primary_links = {(l["si_id"], l["offering_id"]): l for l in links if l["link_type"] == "DELIVERS" and l["is_primary"] == "1"}
        missing = sorted(s for s in mapping if s not in in_master)
        counters = defaultdict(int)
        pending_changes = []

        def proposed_row(m):
            return {"link_status": m["status"], "gtm_offering_id": m["offering_id"], "capability_id": m["capability_id"],
                    "gap_cluster_id": m["gap_cluster_id"], "service_type": m.get("service_type"), "confidence": m["confidence"]}

        for si, m in mapping.items():
            if si not in in_master:
                continue
            if m["status"] == "PRODUCTISED":
                prim = primary_links.get((si, m["offering_id"]))
                if prim is None or prim["capability_id"] != m["capability_id"]:
                    raise RuntimeError(f"{si}: final_mapping.csv and links.csv disagree on the primary link")
            new = proposed_row(m)
            ruled = m.get("decision_status") or "FINAL"
            params = {**new, "si": si, "ver": version, "reason": m.get("rationale"), "by": proposed_by,
                      "dec": ruled, "ruling": m.get("ruling_id"), "sme": m.get("sme_check")}
            cur_row = existing.get(si)
            if cur_row is None:
                cur.execute("""
                    INSERT INTO mapping.scope_item_offering_link
                      (si_id, link_status, gtm_offering_id, capability_id, gap_cluster_id, service_type, confidence, method,
                       mapping_version, rationale, capability_confirmed, mapping_status, origin, proposed_by, decision_status, ruling_id, sme_check)
                    VALUES (%(si)s, %(link_status)s, %(gtm_offering_id)s, %(capability_id)s, %(gap_cluster_id)s, %(service_type)s, %(confidence)s, 'REFERENCE',
                            %(ver)s, %(reason)s, true, 'PROPOSED', 'REFERENCE', %(by)s, %(dec)s, %(ruling)s, %(sme)s)""", params)
                counters["decisions_inserted"] += 1
                continue
            same = all((cur_row[f] or None) == (new[f] or None) for f in DECISION_FIELDS)
            untouched = cur_row["origin"] == "REFERENCE" and str(cur_row["mapping_status"]) == "PROPOSED" and cur_row["reviewed_by"] is None
            if same:
                cur.execute("""UPDATE mapping.scope_item_offering_link
                                  SET mapping_version = %(ver)s, decision_status = %(dec)s, ruling_id = %(ruling)s, sme_check = %(sme)s,
                                      rationale = coalesce(%(reason)s, rationale)
                                WHERE si_id = %(si)s AND origin = 'REFERENCE'""", params)
                counters["decisions_unchanged"] += 1
            elif untouched:
                cur.execute("""UPDATE mapping.scope_item_offering_link
                                  SET link_status = %(link_status)s, gtm_offering_id = %(gtm_offering_id)s, capability_id = %(capability_id)s,
                                      gap_cluster_id = %(gap_cluster_id)s, service_type = %(service_type)s, confidence = %(confidence)s,
                                      rule_id = NULL, override_reason = NULL, mapping_version = %(ver)s, rationale = %(reason)s,
                                      decision_status = %(dec)s, ruling_id = %(ruling)s, sme_check = %(sme)s, proposed_by = %(by)s, proposed_at = now()
                                WHERE si_id = %(si)s""", params)
                counters["decisions_replaced_in_place"] += 1
            else:
                changed = [f for f in DECISION_FIELDS if (cur_row[f] or None) != (new[f] or None)]
                cur.execute("UPDATE mapping.offering_link_reference_change SET status = 'SUPERSEDED', decided_at = now(), decided_by = %s, note = 'superseded by a later reference' WHERE si_id = %s AND status = 'PENDING'",
                            (proposed_by, si))
                cur.execute("""INSERT INTO mapping.offering_link_reference_change (si_id, source_version, field_changes, previous, proposed)
                               VALUES (%s, %s, %s, %s, %s)""",
                            (si, version, changed, Json({f: (str(cur_row[f]) if cur_row[f] is not None else None) for f in DECISION_FIELDS} | {"mapping_status": str(cur_row["mapping_status"]), "origin": str(cur_row["origin"])}),
                             Json({**new, "rationale": m.get("rationale"), "decision_status": ruled, "ruling_id": m.get("ruling_id")})))
                counters["reference_changes_pending"] += 1
                pending_changes.append(si)

        # ---- secondary links: add what the reference has, reject what it dropped ----
        secondary = [l for l in links if l["si_id"] in in_master and not (l["link_type"] == "DELIVERS" and l["is_primary"] == "1")]
        ref_keys = {(l["si_id"], l["offering_id"], l["capability_id"], l["link_type"]) for l in secondary}
        cur.execute("SELECT secondary_id, si_id, gtm_offering_id, capability_id, link_type, origin::text, mapping_status::text FROM mapping.scope_item_offering_link_secondary")
        db_rows = cur.fetchall()
        db_keys = {(r[1], r[2], r[3], r[4]) for r in db_rows if r[6] != "REJECTED"}
        ex.execute_values(cur, """
            INSERT INTO mapping.scope_item_offering_link_secondary
              (si_id, gtm_offering_id, capability_id, link_type, confidence, mapping_version, mapping_status, origin, proposed_by)
            VALUES %s ON CONFLICT DO NOTHING""",
            [(l["si_id"], l["offering_id"], l["capability_id"], l["link_type"], l["confidence"], version, "PROPOSED", "REFERENCE", proposed_by)
             for l in secondary if (l["si_id"], l["offering_id"], l["capability_id"], l["link_type"]) not in db_keys])
        counters["secondary_added"] = len([1 for l in secondary if (l["si_id"], l["offering_id"], l["capability_id"], l["link_type"]) not in db_keys])
        # a REJECTED row the reference carries again comes back PROPOSED
        cur.execute("""UPDATE mapping.scope_item_offering_link_secondary x SET mapping_status = 'PROPOSED', reviewed_by = NULL, reviewed_at = NULL, mapping_version = %s
                        WHERE x.mapping_status = 'REJECTED' AND x.origin = 'REFERENCE'
                          AND (x.si_id, x.gtm_offering_id, coalesce(x.capability_id, ''), x.link_type) IN %s""",
                    (version, tuple((k[0], k[1], k[2] or "", k[3]) for k in ref_keys) or (("", "", "", ""),)))
        counters["secondary_restored"] = cur.rowcount
        retire = [r[0] for r in db_rows if r[5] == "REFERENCE" and r[6] != "REJECTED" and (r[1], r[2], r[3], r[4]) not in ref_keys and r[1] in mapping]
        if retire:
            cur.execute("""UPDATE mapping.scope_item_offering_link_secondary SET mapping_status = 'REJECTED', reviewed_by = %s, reviewed_at = now(), mapping_version = %s,
                                  rationale = 'dropped by ' || %s
                            WHERE secondary_id = ANY(%s)""", (proposed_by, version, version, retire))
        counters["secondary_retired"] = len(retire)

        # ---- the one list for delivery services (PLAN.md §32.2) ----
        # A delivery service with no capability classification is reported here
        # and PROPOSED as SERVICE_ACTIVITY only on request (--propose-service-
        # classifications, or the Administrator's action on the Offering Review
        # screen, which runs the same statement). It is not part of the seed:
        # validation.sql (authority #1) pins the freshly seeded capability side
        # at 27 SERVICE_ACTIVITY rows, and a PROPOSED classification already
        # changes the catalogue derivation it measures.
        cur.execute("""
            SELECT l.si_id FROM mapping.scope_item_offering_link l
             WHERE l.link_status = 'DELIVERY_SERVICE' AND l.origin = 'REFERENCE'
               AND NOT EXISTS (SELECT 1 FROM mapping.scope_item_classification c WHERE c.si_id = l.si_id AND c.domain = 'CAPABILITY')
             ORDER BY 1""")
        summary["service_activity_classifications_missing"] = [r[0] for r in cur.fetchall()]
        if propose_classifications:
            cur.execute(PROPOSE_SERVICE_ACTIVITY_SQL, (version, proposed_by))
            summary["service_activity_classifications_proposed"] = sorted(r[0] for r in cur.fetchall())

        # ---- the load gates: the reference must reproduce itself ----
        cur.execute("SELECT * FROM mapping.rules_reproduce_reference()")
        routing_ok, routing_total, service_ok, service_total, service_fp = cur.fetchone()
        if routing_ok != routing_total or service_ok != service_total or service_fp != 0:
            raise RuntimeError(f"the rules do not reproduce the reference: routing {routing_ok}/{routing_total}, service {service_ok}/{service_total}, false positives {service_fp}")
        cur.execute("SELECT count(*) FROM dq.v_offering_link_on_inactive_gap"); on_inactive = cur.fetchone()[0]
        if on_inactive:
            raise RuntimeError(f"{on_inactive} live gap decision(s) sit on a retired cluster")
        cur.execute("SELECT link_status, count(*) FROM mapping.scope_item_offering_link GROUP BY 1 ORDER BY 1")
        summary["decisions_by_status"] = {k: v for k, v in cur.fetchall()}
        cur.execute("SELECT count(*) FROM mapping.scope_item_offering_link WHERE decision_status = 'PENDING_RULING'"); summary["rows_pending_ruling"] = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM mapping.scope_item_offering_link_secondary WHERE mapping_status <> 'REJECTED'"); summary["secondary_links_live"] = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM mapping.offering_routing_rule WHERE is_active"); summary["routing_rules_active"] = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM mapping.offering_service_rule WHERE is_active"); summary["service_rules_active"] = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM mapping.offering_gap_cluster WHERE is_active"); summary["gap_clusters_active"] = cur.fetchone()[0]
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    summary.update(counters)
    summary.update({"rules_reproduce": {"routing": f"{routing_ok}/{routing_total}", "service": f"{service_ok}/{service_total}", "service_false_positives": service_fp},
                    "reference_changes_pending_items": pending_changes, "contract_items_not_in_master": missing,
                    "every_new_decision_proposed": True})
    print(json.dumps(summary, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
