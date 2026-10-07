#!/usr/bin/env python3
"""Load (and re-base) the GSIM -> Productised Offering mapping contract into schema `offering`
(PLAN.md §33, migrations 0015 + 0016).

Reads one versioned source set under handoff/sources/offering_map/<version>/ and writes
ONLY schema `offering`: the eight productised offerings and the twenty-one data-product
offerings Data Modernization houses, the fifty GTM capabilities, the catalogue crosswalk,
the gap clusters, the platform registry (canonical platforms, each offering's stack, the
GSIM aliases), the service types and rules, the routing rules, the companion rules, one
decision per Scope Item and the links that are not its primary.

Nothing outside schema `offering` is written. `gsim.scope_item`, `gsim.platform` and
`offref.productised_offering` are READ to check keys; `mapping.scope_item_classification`
is never written (the capability side's SERVICE_ACTIVITY list is the capability side's;
`offering.v_delivery_service_disagreement` only reports where the two lists disagree).

THE LOAD IS A SYNC, NEVER AN OVERWRITE (PLAN.md §32.4, kept in §33). The cloud gate job
runs this on every deploy against a database already in use, so a later version of the
reference:

  * inserts a decision for an item that has none (PROPOSED, origin REFERENCE); the
    database's own trigger writes the PRIMARY link row through from the decision, so
    links.csv's is_primary rows are checked against final_mapping.csv and never
    inserted twice;
  * REPLACES IN PLACE a decision that is still the untouched reference
    (PROPOSED, origin REFERENCE, no reviewer);
  * for a decision a person APPROVED or touched that the new reference disagrees with,
    writes ONE PENDING row in offering.reference_change and leaves the decision alone;
  * treats a Data Modernization re-key (capability OFF-DMOD.Dnn -> data product
    OFF-DMOD-Dnn + capability OFF-DMOD.C01) as the SAME decision: re-keyed in place,
    no ledger row (PLAN.md §33.6);
  * stamps mapping_version on a decision the reference agrees with;
  * adds the secondary links the reference carries and the database lacks (PROPOSED),
    and REJECTS (never deletes) reference links the new version dropped — a link that
    no longer fits its item's decision is removed to offering.scope_item_link_history
    by the database, never silently;
  * marks a gap cluster the new version no longer carries inactive;
  * refuses the whole load, inside one transaction, when the reference does not
    reproduce itself: the registry view must equal offering_tech_stack.csv, the active
    rules must reproduce every productised offering and every delivery service with 0
    false positives, and offering.v_integrity_violations (0016: the package's two
    integrity views with the one worklist row kind set aside, docs/qa/DEVIATIONS.md
    D-29.2) must be empty; published items without a decision are reported as the
    reviewer's worklist, never silently.

The loader translates nothing except the regex dialect (Python's `\\b` is PostgreSQL's
`\\y`). scope_items.csv in the set is reconciliation evidence and is never loaded: the
GSIM comes from the workbook through load_backend.py and nowhere else (CLAUDE.md).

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
DEFAULT_VERSION = "MAP-2026-10-06-v5.5"
PRACTICE_LABELS = ("Change Management", "Data Migration")   # GSIM practice labels, not technologies
DECISION_FIELDS = ("status", "offering_id", "sub_offering_id", "capability_id", "gap_cluster_id", "service_type", "confidence")
DMOD_OLD_KEY = re.compile(r"^OFF-DMOD\.D(\d{2})$")           # the v5.2 shape of a data-product target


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


def flag(v) -> bool:
    return str(v) in ("1", "true", "True")


def rekey(row: dict) -> dict:
    """PLAN.md §33.6: a v5.2 target OFF-DMOD.Dnn is the data product OFF-DMOD-Dnn under the one
    Data Modernization capability. Applied to a database row before it is compared with the
    reference, so the re-key is never counted as a change."""
    m = DMOD_OLD_KEY.match(row.get("capability_id") or "")
    if m and row.get("offering_id") == "OFF-DMOD":
        return {**row, "sub_offering_id": f"OFF-DMOD-D{m.group(1)}", "capability_id": "OFF-DMOD.C01"}
    return row


def main() -> int:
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
    crosswalk = read_csv(data / "offering_catalogue_crosswalk.csv")
    draft_crosswalk = read_csv(data / "data_product_draft_crosswalk.csv") if (data / "data_product_draft_crosswalk.csv").exists() else []
    gaps = read_csv(data / "gap_clusters.csv")
    rules = read_csv(data / "routing_rules.csv")
    links = read_csv(data / "links.csv")
    mapping = {r["si_id"]: r for r in read_csv(data / "final_mapping.csv")}
    service_types = read_csv(data / "service_types.csv")
    service_rules = read_csv(data / "service_rules.csv")
    registry = read_csv(data / "platform_registry.csv")
    stack = read_csv(data / "offering_platform_stack.csv")
    aliases = read_csv(data / "platform_alias.csv")
    expected_stack = read_csv(data / "offering_tech_stack.csv")
    companions = read_csv(data / "companion_rules.csv")

    summary: dict = {"mapping_version": version, "data_version": manifest.get("data_version", version)}
    conn = connect()
    conn.autocommit = False
    cur = conn.cursor()
    try:
        # the loader's own writes to the link table are recorded under its name
        cur.execute("SELECT set_config('offering.actor', %s, true), set_config('offering.reason', %s, true)",
                    (proposed_by, f"no longer fits the decision after loading {version}"))
        cur.execute("SELECT platform_name FROM gsim.platform")
        gsim_platforms = sorted(r[0] for r in cur.fetchall())
        cur.execute("SELECT offering_id FROM offref.productised_offering")
        catalogue_offerings = {r[0] for r in cur.fetchall()}
        unknown = sorted({c["catalogue_offering_id"] for c in crosswalk} - catalogue_offerings)
        if unknown:
            raise RuntimeError(f"offering_catalogue_crosswalk.csv names catalogue offerings offref does not have: {unknown}")

        # ---- the offerings: productised first (the data products hang off OFF-DMOD) ----
        ordered = sorted(offerings, key=lambda o: (o["offering_level"] != "OFFERING", o["offering_id"]))
        ex.execute_values(cur, """
            INSERT INTO offering.offering (offering_id, offering_name, short_code, parent_offering_id, offering_level, category, description, source)
            VALUES %s ON CONFLICT (offering_id) DO NOTHING""",
            [(o["offering_id"], o["offering_name"], o["short_code"], o["parent_offering_id"], o["offering_level"], o["category"],
              o["description"], o["source"]) for o in ordered])
        ex.execute_values(cur, """
            INSERT INTO offering.offering_capability (capability_id, offering_id, capability_name, description)
            VALUES %s ON CONFLICT (capability_id) DO NOTHING""",
            [(c["capability_id"], c["offering_id"], c["capability_name"], c["description"]) for c in capabilities])
        ex.execute_values(cur, """
            INSERT INTO offering.offering_catalogue_crosswalk (offering_id, catalogue_offering_id)
            VALUES %s ON CONFLICT (offering_id) DO NOTHING""", [(c["offering_id"], c["catalogue_offering_id"]) for c in crosswalk])
        if draft_crosswalk:
            ex.execute_values(cur, """
                INSERT INTO offering.data_product_draft_crosswalk (offering_id, draft_offering_id, draft_offering_name, draft_status, note)
                VALUES %s ON CONFLICT (offering_id) DO NOTHING""",
                [(d["offering_id"], d["draft_offering_id"], d["draft_offering_name"], d["draft_status"], d["note"]) for d in draft_crosswalk])

        # ---- gap clusters: a cluster the new version no longer carries is retired, kept, inactive ----
        ex.execute_values(cur, """
            INSERT INTO offering.gap_cluster (gap_cluster_id, candidate_offering, finding, source_version)
            VALUES %s ON CONFLICT (gap_cluster_id) DO NOTHING""",
            [(g["gap_cluster_id"], g["candidate_offering"], g["finding"], version) for g in gaps])
        gap_ids = [g["gap_cluster_id"] for g in gaps]
        cur.execute("UPDATE offering.gap_cluster SET is_active = false, retired_version = %s WHERE is_active AND NOT (gap_cluster_id = ANY(%s)) RETURNING gap_cluster_id",
                    (version, gap_ids))
        summary["gap_clusters_retired_now"] = sorted(r[0] for r in cur.fetchall())
        cur.execute("UPDATE offering.gap_cluster SET is_active = true, retired_version = NULL WHERE NOT is_active AND gap_cluster_id = ANY(%s)", (gap_ids,))

        # ---- the platform registry: canonical platforms, each offering's stack, the GSIM aliases ----
        ex.execute_values(cur, """
            INSERT INTO offering.platform_registry (platform_id, platform_name, in_gsim, source_version)
            VALUES %s ON CONFLICT (platform_id) DO NOTHING""",
            [(p["platform_id"], p["platform_name"], flag(p["in_gsim"]), version) for p in registry])
        ex.execute_values(cur, """
            INSERT INTO offering.offering_platform_stack (offering_id, platform_id, source_version)
            VALUES %s ON CONFLICT DO NOTHING""", [(s["offering_id"], s["platform_id"], version) for s in stack])
        unknown = sorted({a["gsim_platform"] for a in aliases} - set(gsim_platforms))
        if unknown:
            raise RuntimeError(f"platform_alias.csv names GSIM platforms the master does not have: {unknown}")
        ex.execute_values(cur, """
            INSERT INTO offering.platform_alias (gsim_platform, platform_id, registered_by, source_version)
            VALUES %s ON CONFLICT DO NOTHING""", [(a["gsim_platform"], a["platform_id"], proposed_by, version) for a in aliases])
        cur.execute("SELECT offering_id, gsim_platform FROM offering.offering_tech_stack")
        derived = {tuple(r) for r in cur.fetchall()}
        expected = {(r["offering_id"], r["gsim_platform"]) for r in expected_stack}
        if derived != expected:
            raise RuntimeError(f"the registry view does not reproduce offering_tech_stack.csv: only derived {sorted(derived - expected)}, only expected {sorted(expected - derived)}")
        summary["tech_stack_pairs"] = len(derived)

        # ---- service types, routing rules, service rules, companion rules ----
        ex.execute_values(cur, """
            INSERT INTO offering.service_type (service_type, definition) VALUES %s ON CONFLICT (service_type) DO NOTHING""",
            [(t["service_type"], t["definition"]) for t in service_types])
        ex.execute_values(cur, """
            INSERT INTO offering.routing_rule (rule_id, priority, platform_regex, group_regex, template_regex, offering_id, rationale, source_version)
            VALUES %s ON CONFLICT (rule_id) DO NOTHING""",
            [(r["rule_id"], int(r["priority"]), rx(r["platform_regex"]), rx(r["group_regex"]), rx(r["template_regex"]),
              r["offering_id"], r["rationale"], version) for r in rules])
        ex.execute_values(cur, """
            INSERT INTO offering.service_rule (rule_id, priority, platform_regex, group_regex, template_regex, exclude_regex, service_type, rationale, source_version)
            VALUES %s ON CONFLICT (rule_id) DO NOTHING""",
            [(r["rule_id"], int(r["priority"]), rx(r["platform_regex"]), rx(r["group_regex"]), rx(r["template_regex"]),
              rx(r["exclude_regex"]), r["service_type"], r["rationale"], version) for r in service_rules])
        ex.execute_values(cur, """
            INSERT INTO offering.companion_rule (rule_id, primary_target, platform_regex, text_regex, companion_target, origin, evidence, active, source_version)
            VALUES %s ON CONFLICT (rule_id) DO NOTHING""",
            [(c["rule_id"], c["primary_target"], rx(c["platform_regex"]), rx(c["text_regex"]), c["companion_target"], c["origin"],
              c["evidence"], flag(c["active"]), version) for c in companions])
        # the platform guard is DERIVED from the routing rules (offering.v_platform_guard); nothing to load
        cur.execute("SELECT count(*) FROM offering.v_platform_guard")
        summary["platform_guard_pairs"] = cur.fetchone()[0]

        # ---- the decisions: a sync ----
        cur.execute("SELECT si_id FROM gsim.scope_item")
        in_master = {r[0] for r in cur.fetchall()}
        cur.execute("SELECT * FROM offering.scope_item_mapping")
        cols = [d[0] for d in cur.description]
        existing = {row[0]: dict(zip(cols, row)) for row in cur.fetchall()}
        primary_links = {l["si_id"]: l for l in links if l["link_type"] == "DELIVERS" and flag(l["is_primary"])}
        if len(primary_links) != sum(1 for l in links if flag(l["is_primary"])):
            raise RuntimeError("links.csv carries more than one primary for an item")
        missing = sorted(s for s in mapping if s not in in_master)
        counters = defaultdict(int)
        pending_changes, rekeyed = [], []

        def reference_row(m):
            return {"status": m["status"], "offering_id": m["offering_id"], "sub_offering_id": m["sub_offering_id"],
                    "capability_id": m["capability_id"], "gap_cluster_id": m["gap_cluster_id"], "service_type": m["service_type"],
                    "confidence": m["confidence"]}

        for si, m in mapping.items():
            if si not in in_master:
                continue
            prim = primary_links.get(si)
            if m["status"] == "PRODUCTISED":
                if prim is None or prim["offering_id"] != m["offering_id"] or prim["capability_id"] != m["capability_id"] \
                        or (prim["sub_offering_id"] or None) != (m["sub_offering_id"] or None):
                    raise RuntimeError(f"{si}: final_mapping.csv and links.csv disagree on the primary link")
            elif prim is not None:
                raise RuntimeError(f"{si}: links.csv carries a primary link for a {m['status']} item")
            new = reference_row(m)
            params = {**new, "si": si, "ver": version, "reason": m["rationale"], "by": proposed_by,
                      "dec": m["decision_status"] or "FINAL", "ruling": m["ruling_id"], "sme": m["sme_check"]}
            cur_row = existing.get(si)
            if cur_row is None:
                cur.execute("""
                    INSERT INTO offering.scope_item_mapping
                      (si_id, status, offering_id, sub_offering_id, capability_id, gap_cluster_id, service_type, confidence,
                       decision_status, ruling_id, sme_check, rationale, mapping_version, method,
                       mapping_status, origin, proposed_by, capability_confirmed)
                    VALUES (%(si)s, %(status)s, %(offering_id)s, %(sub_offering_id)s, %(capability_id)s, %(gap_cluster_id)s, %(service_type)s, %(confidence)s,
                            %(dec)s, %(ruling)s, %(sme)s, %(reason)s, %(ver)s, 'REFERENCE',
                            'PROPOSED', 'REFERENCE', %(by)s, true)""", params)
                counters["decisions_inserted"] += 1
                continue
            compared = rekey(cur_row)
            was_rekeyed = compared is not cur_row and compared["capability_id"] != cur_row["capability_id"]
            same = all((compared[f] or None) == (new[f] or None) for f in DECISION_FIELDS)
            untouched = cur_row["origin"] == "REFERENCE" and cur_row["mapping_status"] == "PROPOSED" and cur_row["reviewed_by"] is None
            if same:
                # the re-key is written in place for any row, reviewed or not: it is the same decision (PLAN.md §33.6).
                # The RULING fields are the reference's only while the row is untouched: a KEEP ruling a person
                # decided leaves the decision fields unchanged, so the row read "same" and every deploy put it
                # back to PENDING_RULING and overwrote the person's sme_check (QA 2026-10-07, PLAN.md §41 L1)
                if untouched:
                    cur.execute("""UPDATE offering.scope_item_mapping
                                      SET sub_offering_id = %(sub_offering_id)s, capability_id = %(capability_id)s,
                                          mapping_version = %(ver)s, decision_status = %(dec)s, ruling_id = %(ruling)s, sme_check = %(sme)s,
                                          rationale = coalesce(%(reason)s, rationale)
                                    WHERE si_id = %(si)s""", params)
                else:
                    cur.execute("""UPDATE offering.scope_item_mapping
                                      SET sub_offering_id = %(sub_offering_id)s, capability_id = %(capability_id)s, mapping_version = %(ver)s
                                    WHERE si_id = %(si)s""", params)
                counters["decisions_unchanged"] += 1
                if was_rekeyed:
                    rekeyed.append(si)
            elif untouched:
                cur.execute("""UPDATE offering.scope_item_mapping
                                  SET status = %(status)s, offering_id = %(offering_id)s, sub_offering_id = %(sub_offering_id)s, capability_id = %(capability_id)s,
                                      gap_cluster_id = %(gap_cluster_id)s, service_type = %(service_type)s, confidence = %(confidence)s,
                                      rule_id = NULL, override_reason = NULL, mapping_version = %(ver)s, rationale = %(reason)s,
                                      decision_status = %(dec)s, ruling_id = %(ruling)s, sme_check = %(sme)s, proposed_by = %(by)s, proposed_at = now()
                                WHERE si_id = %(si)s""", params)
                counters["decisions_replaced_in_place"] += 1
            else:
                changed = [f for f in DECISION_FIELDS if (compared[f] or None) != (new[f] or None)]
                # the same proposal from the same reference version, already pending or already declined, is not
                # raised again: the loader runs on every deploy (QA 2026-10-07, PLAN.md §41 L5)
                proposed_payload = {**new, "rationale": m["rationale"], "decision_status": params["dec"], "ruling_id": m["ruling_id"]}
                cur.execute("""SELECT 1 FROM offering.reference_change
                                WHERE si_id = %s AND source_version = %s AND status IN ('PENDING','DECLINED')
                                  AND proposed::jsonb = %s::jsonb""", (si, version, Json(proposed_payload)))
                if cur.fetchone():
                    counters["reference_changes_already_raised"] = counters.get("reference_changes_already_raised", 0) + 1
                    continue
                cur.execute("UPDATE offering.reference_change SET status = 'SUPERSEDED', decided_at = now(), decided_by = %s, note = 'superseded by a later reference' WHERE si_id = %s AND status = 'PENDING'",
                            (proposed_by, si))
                cur.execute("""INSERT INTO offering.reference_change (si_id, source_version, field_changes, previous, proposed)
                               VALUES (%s, %s, %s, %s, %s)""",
                            (si, version, changed,
                             Json({f: cur_row[f] for f in DECISION_FIELDS} | {"mapping_status": cur_row["mapping_status"], "origin": cur_row["origin"]}),
                             Json(proposed_payload)))
                counters["reference_changes_pending"] += 1
                pending_changes.append(si)

        # ---- the links that are not an item's primary: add what the reference has, reject what it dropped ----
        secondary = [l for l in links if l["si_id"] in in_master and not flag(l["is_primary"])]
        key = lambda si, off, sub, cap, lt: (si, off, sub or "", cap or "", lt)  # noqa: E731
        ref_keys = {key(l["si_id"], l["offering_id"], l["sub_offering_id"], l["capability_id"], l["link_type"]) for l in secondary}
        # every reference link, primaries included: an R4 SWAP keeps the former primary as a secondary DELIVERS
        # link, which the reference still lists as a primary — the retire step must not call it dropped (§41 L3)
        all_ref_keys = ref_keys | {key(l["si_id"], l["offering_id"], l["sub_offering_id"], l["capability_id"], l["link_type"]) for l in links if l["si_id"] in in_master}
        cur.execute("SELECT link_id, si_id, offering_id, sub_offering_id, capability_id, link_type, origin, mapping_status, is_primary FROM offering.scope_item_link")
        db_rows = cur.fetchall()
        db_keys = {key(r[1], r[2], r[3], r[4], r[5]) for r in db_rows if r[7] != "REJECTED"}
        # a reference secondary is added only where it fits the item's CURRENT decision: a person who moved an
        # item to GAP / DELIVERY_SERVICE / ENABLING had its DELIVERS links taken to history by the trigger, and the
        # next deploy re-added them as PROPOSED rows that v_relationship_violations refused — and the load aborted
        # (QA 2026-10-07, PLAN.md §41 L2)
        cur.execute("SELECT si_id, status FROM offering.scope_item_mapping")
        current_status = dict(cur.fetchall())
        def fits(l):
            st = current_status.get(l["si_id"])
            if st is None:
                return True
            if l["link_type"] == "DELIVERS":
                return st == "PRODUCTISED"
            return st in ("PRODUCTISED", "ENABLING")
        to_add = [l for l in secondary if fits(l) and key(l["si_id"], l["offering_id"], l["sub_offering_id"], l["capability_id"], l["link_type"]) not in db_keys]
        ex.execute_values(cur, """
            INSERT INTO offering.scope_item_link
              (si_id, offering_id, sub_offering_id, capability_id, link_type, confidence, is_primary, mapping_status, origin, proposed_by, mapping_version, rationale)
            VALUES %s ON CONFLICT (si_id, offering_id, COALESCE(sub_offering_id, ''), COALESCE(capability_id, ''), link_type) DO NOTHING""",
            [(l["si_id"], l["offering_id"], l["sub_offering_id"], l["capability_id"], l["link_type"], l["confidence"], False,
              "PROPOSED", "REFERENCE", proposed_by, version, f"reference {version}") for l in to_add])
        counters["secondary_added"] = len(to_add)
        # a REJECTED reference row the reference carries again comes back PROPOSED
        # a REJECTED reference row the reference carries again comes back PROPOSED — when the LOADER rejected it
        # ("dropped by vX"); a rejection a person made stands, or every deploy would undo it (PLAN.md §41 L4)
        cur.execute("""UPDATE offering.scope_item_link x SET mapping_status = 'PROPOSED', reviewed_by = NULL, reviewed_at = NULL, mapping_version = %s
                        WHERE x.mapping_status = 'REJECTED' AND x.origin = 'REFERENCE' AND NOT x.is_primary
                          AND x.rationale LIKE 'dropped by %%'
                          AND (x.si_id, x.offering_id, coalesce(x.sub_offering_id, ''), coalesce(x.capability_id, ''), x.link_type) IN %s""",
                    (version, tuple(ref_keys) or (("", "", "", "", ""),)))
        counters["secondary_restored"] = cur.rowcount
        retire = [r[0] for r in db_rows if r[6] == "REFERENCE" and r[7] != "REJECTED" and not r[8]
                  and key(r[1], r[2], r[3], r[4], r[5]) not in all_ref_keys and r[1] in mapping]
        if retire:
            cur.execute("""UPDATE offering.scope_item_link SET mapping_status = 'REJECTED', reviewed_by = %s, reviewed_at = now(), mapping_version = %s,
                                  rationale = 'dropped by ' || %s
                            WHERE link_id = ANY(%s)""", (proposed_by, version, version, retire))
        counters["secondary_retired"] = len(retire)

        # ---- the load gates: the reference must reproduce itself and the relationships must hold ----
        cur.execute("SELECT * FROM offering.rules_reproduce_reference()")
        routing_ok, routing_total, service_ok, service_total, service_fp = cur.fetchone()
        if routing_ok != routing_total or service_ok != service_total or service_fp != 0:
            raise RuntimeError(f"the rules do not reproduce the reference: routing {routing_ok}/{routing_total}, service {service_ok}/{service_total}, false positives {service_fp}")
        cur.execute("SELECT si_id FROM offering.v_mapping_link_mismatch ORDER BY 1")
        mismatch = [r[0] for r in cur.fetchall()]
        if mismatch:
            raise RuntimeError(f"{len(mismatch)} primary link(s) disagree with their decision row: {mismatch[:10]}")
        # the one named gate (0016 v_integrity_violations): the package's two views with the worklist kind set aside
        cur.execute("SELECT si_id, violation FROM offering.v_integrity_violations ORDER BY 1, 2")
        violations = cur.fetchall()
        if violations:
            raise RuntimeError(f"{len(violations)} relationship violation(s) after the load: {violations[:10]}")
        cur.execute("SELECT si_id FROM offering.v_dq_items_without_decision ORDER BY 1")
        summary["published_items_without_decision_worklist"] = [r[0] for r in cur.fetchall()]
        cur.execute("SELECT count(*) FROM offering.v_dq_on_inactive_gap"); on_inactive = cur.fetchone()[0]
        if on_inactive:
            raise RuntimeError(f"{on_inactive} live gap decision(s) sit on a retired cluster")
        cur.execute("SELECT status, count(*) FROM offering.scope_item_mapping GROUP BY 1 ORDER BY 1")
        summary["decisions_by_status"] = {k: v for k, v in cur.fetchall()}
        cur.execute("SELECT count(*) FROM offering.scope_item_mapping WHERE offering_id = 'OFF-DMOD'"); summary["data_modernization_decisions"] = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM offering.scope_item_mapping WHERE decision_status = 'PENDING_RULING'"); summary["rows_pending_ruling"] = cur.fetchone()[0]
        cur.execute("SELECT count(*) FILTER (WHERE is_primary), count(*) FILTER (WHERE NOT is_primary AND mapping_status <> 'REJECTED'), count(*) FROM offering.scope_item_link")
        summary["links_primary"], summary["links_secondary_live"], summary["links_total"] = cur.fetchone()
        cur.execute("SELECT count(*) FROM offering.offering WHERE offering_level = 'OFFERING'"); summary["offerings"] = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM offering.offering WHERE offering_level = 'DATA_PRODUCT_OFFERING'"); summary["data_product_offerings"] = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM offering.offering_capability"); summary["capabilities"] = cur.fetchone()[0]
        cur.execute("SELECT target_type, count(*) FROM offering.v_not_estimable GROUP BY 1 ORDER BY 1"); summary["not_estimable"] = {k: v for k, v in cur.fetchall()}
        cur.execute("SELECT count(*) FILTER (WHERE offering_side_delivery_service AND NOT capability_side_service_activity), count(*) FILTER (WHERE capability_side_service_activity AND NOT offering_side_delivery_service) FROM offering.v_delivery_service_disagreement")
        summary["delivery_service_disagreement"] = dict(zip(("offering_only", "capability_only"), cur.fetchone()))
        cur.execute("SELECT count(*) FROM offering.routing_rule WHERE is_active"); summary["routing_rules_active"] = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM offering.service_rule WHERE is_active"); summary["service_rules_active"] = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM offering.companion_rule WHERE active"); summary["companion_rules_active"] = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM offering.gap_cluster WHERE is_active"); summary["gap_clusters_active"] = cur.fetchone()[0]
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    summary.update(counters)
    summary.update({"rules_reproduce": {"routing": f"{routing_ok}/{routing_total}", "service": f"{service_ok}/{service_total}", "service_false_positives": service_fp},
                    "integrity_views_empty": True, "reference_changes_pending_items": pending_changes, "rekeyed_in_place": rekeyed,
                    "contract_items_not_in_master": missing, "every_new_decision_proposed": True, "writes_outside_schema_offering": 0})
    print(json.dumps(summary, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
