#!/usr/bin/env python3
"""The traceability audit: can a person follow every published Scope Item to the
Capability Catalogue and to a Productised Offering, and is the link defendable?

Read only. Everything runs inside one transaction that ends in ROLLBACK: the
database is measured as found, then once more with every seeded bridge and
decision approved the way infra/scripts/approve_seeded_bridges.sh approves
them (verified Platform bridges only; narrowing, classifications, decisions),
because a fresh seed has nothing approved and both rails read APPROVED rows
only. Hard gates fail the run; figures go into the report.

    PGPASSWORD=pg .venv/bin/python qa/offering_map/traceability_audit.py [--report PATH]

Hard gates (both states unless noted)
  G1  the capability chain has no dangling reference (L1, L2, L3 of every capability
      row exist in the current release; every Platform bridge names a GSIM Platform)
  G2  every crosswalk row resolves to a catalogue offering of the current release
  G3  every Data Modernization decision names a data product
  G4  no decision or link on an unpublished item; no link without a decision
  G5  offering.v_integrity_violations and v_mapping_link_mismatch are empty
  G6  offering.v_rail_agreement has exactly one row per published item, every
      verdict is one of the named six (0019: ALIGNED, CATALOGUE_TO_ALIGN,
      CATALOGUE_UNMAPPED, GAP, NOT_APPLICABLE, NO_DECISION)
  G7  every approved PRODUCTISED decision has a primary trace row carrying the
      offering, the capability and the catalogue twin (approved state)
  G8  every published item reaches a capability or carries an approved
      classification (approved state)
  G9  the overview's offering_catalogue_to_align equals v_dq_catalogue_to_align
      (the catalogue steward's worklist; the decision is the mapping of record)
  G10 every library estimate line has a frozen resolution; none names a retired
      gap cluster
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys

import psycopg
from psycopg.rows import dict_row

VERDICTS = ("ALIGNED", "CATALOGUE_TO_ALIGN", "CATALOGUE_UNMAPPED", "GAP", "NOT_APPLICABLE", "NO_DECISION")

APPROVE = [
    # exactly what infra/scripts/approve_seeded_bridges.sh approves, in its order
    """UPDATE mapping.platform_l3_link b SET mapping_status = 'APPROVED', reviewed_by = 'audit', reviewed_at = now()
        WHERE b.mapping_status = 'PROPOSED' AND EXISTS (SELECT 1 FROM mapping.v_platform_bridge_verification v
          WHERE v.platform_name = b.platform_name AND v.release_id = b.release_id AND v.l3_id = b.l3_id AND v.grounding <> 'UNVERIFIED')""",
    "UPDATE mapping.group_l4_link SET mapping_status = 'APPROVED', reviewed_by = 'audit', reviewed_at = now() WHERE mapping_status = 'PROPOSED'",
    "UPDATE mapping.scope_item_feature_link SET mapping_status = 'APPROVED', reviewed_by = 'audit', reviewed_at = now() WHERE mapping_status = 'PROPOSED'",
    "UPDATE mapping.scope_item_classification SET mapping_status = 'APPROVED', reviewed_by = 'audit', reviewed_at = now() WHERE mapping_status = 'PROPOSED'",
    # the offering decisions, as Offering Mapping Review approves them (the primary link follows by trigger)
    "SELECT set_config('offering.actor', 'audit', true), set_config('offering.reason', 'traceability audit (rolled back)', true)",
    "UPDATE offering.scope_item_mapping SET mapping_status = 'APPROVED', reviewed_by = 'audit', reviewed_at = now() WHERE mapping_status IN ('PROPOSED', 'IN_REVIEW')",
    "UPDATE offering.scope_item_link SET mapping_status = 'APPROVED', reviewed_by = 'audit', reviewed_at = now() WHERE NOT is_primary AND mapping_status = 'PROPOSED'",
]


def conninfo() -> str:
    return (f"host={os.environ.get('PGHOST', 'localhost')} port={os.environ.get('PGPORT', '5432')} "
            f"dbname={os.environ.get('PGDATABASE', 'estimator')} user={os.environ.get('PGUSER', 'postgres')} "
            f"password={os.environ.get('PGPASSWORD', '')}")


def one(cur, sql, params=()):
    cur.execute(sql, params)
    row = cur.fetchone()
    return list(row.values())[0] if row else None


def rows(cur, sql, params=()):
    cur.execute(sql, params)
    return cur.fetchall()


def measure(cur, state: str, failures: list[str]) -> dict:
    m: dict = {"state": state}

    def gate(name, ok, detail=""):
        m.setdefault("gates", []).append({"gate": name, "ok": bool(ok), "detail": detail})
        if not ok:
            failures.append(f"[{state}] {name}: {detail}")

    # ---- the capability rail
    m["published"] = one(cur, "SELECT count(*) FROM gsim.scope_item WHERE lifecycle_status = 'PUBLISHED'")
    m["items_with_capability"] = one(cur, """SELECT count(DISTINCT c.si_id) FROM mapping.v_scope_item_capability c
        JOIN capref.capability_release r ON r.release_id = c.release_id AND r.is_current""")
    m["capability_classifications"] = {r["classification"]: r["n"] for r in rows(cur,
        "SELECT classification, count(*) AS n FROM mapping.scope_item_classification WHERE domain = 'CAPABILITY' AND mapping_status = 'APPROVED' GROUP BY 1 ORDER BY 1")}
    m["items_without_capability_or_classification"] = one(cur, """SELECT count(*) FROM gsim.scope_item s WHERE s.lifecycle_status = 'PUBLISHED'
        AND NOT EXISTS (SELECT 1 FROM mapping.v_scope_item_capability c JOIN capref.capability_release r ON r.release_id = c.release_id AND r.is_current WHERE c.si_id = s.si_id)
        AND NOT EXISTS (SELECT 1 FROM mapping.scope_item_classification k WHERE k.si_id = s.si_id AND k.domain = 'CAPABILITY' AND k.mapping_status = 'APPROVED')""")
    m["platform_bridges"] = {r["mapping_status"]: r["n"] for r in rows(cur, "SELECT mapping_status::text, count(*) AS n FROM mapping.platform_l3_link GROUP BY 1")}
    m["platform_bridges_unverified"] = one(cur, "SELECT count(*) FROM mapping.v_platform_bridge_verification WHERE grounding = 'UNVERIFIED'")
    m["group_bridges"] = {r["mapping_status"]: r["n"] for r in rows(cur, "SELECT mapping_status::text, count(*) AS n FROM mapping.group_l4_link GROUP BY 1")}
    dangling = {
        "l1": one(cur, "SELECT count(*) FROM mapping.v_scope_item_capability c LEFT JOIN capref.l1_capability l ON l.l1_key = c.l1_key AND l.release_id = c.release_id WHERE l.l1_key IS NULL"),
        "l2": one(cur, "SELECT count(*) FROM mapping.v_scope_item_capability c LEFT JOIN capref.l2_subcapability l ON l.sub_cap_id = c.sub_cap_id AND l.release_id = c.release_id WHERE l.sub_cap_id IS NULL"),
        "l3": one(cur, "SELECT count(*) FROM mapping.v_scope_item_capability c LEFT JOIN capref.l3_platform l ON l.l3_id = c.l3_id AND l.release_id = c.release_id WHERE l.l3_id IS NULL"),
        "platform_name": one(cur, "SELECT count(*) FROM mapping.platform_l3_link b LEFT JOIN gsim.platform p ON p.platform_name = b.platform_name WHERE p.platform_name IS NULL"),
    }
    m["dangling"] = dangling
    gate("G1 capability chain has no dangling reference", not any(dangling.values()), json.dumps(dangling))

    # ---- the offering rail
    m["decisions"] = {f"{r['mapping_status']}/{r['status']}": r["n"] for r in rows(cur,
        "SELECT mapping_status, status, count(*) AS n FROM offering.scope_item_mapping GROUP BY 1, 2 ORDER BY 1, 2")}
    m["worklist"] = one(cur, "SELECT count(*) FROM offering.v_dq_items_without_decision")
    m["not_estimable_targets"] = one(cur, "SELECT count(*) FROM offering.v_not_estimable")
    m["delivery_service_disagreement"] = {
        "offering_only": one(cur, "SELECT count(*) FROM offering.v_delivery_service_disagreement WHERE offering_side_delivery_service AND NOT capability_side_service_activity"),
        "capability_only": one(cur, "SELECT count(*) FROM offering.v_delivery_service_disagreement WHERE capability_side_service_activity AND NOT offering_side_delivery_service"),
    }
    unresolved = one(cur, """SELECT count(*) FROM offering.offering_catalogue_crosswalk x WHERE NOT EXISTS (
        SELECT 1 FROM offref.productised_offering p JOIN capref.capability_release r ON r.release_id = p.release_id AND r.is_current WHERE p.offering_id = x.catalogue_offering_id)""")
    gate("G2 every crosswalk row resolves to a current catalogue offering", unresolved == 0, f"{unresolved} unresolved")
    dmod = one(cur, "SELECT count(*) FROM offering.scope_item_mapping WHERE offering_id = 'OFF-DMOD' AND status = 'PRODUCTISED' AND sub_offering_id IS NULL")
    gate("G3 every Data Modernization decision names a data product", dmod == 0, f"{dmod} without")
    unpub = one(cur, """SELECT (SELECT count(*) FROM offering.scope_item_mapping m JOIN gsim.scope_item s USING (si_id) WHERE s.lifecycle_status <> 'PUBLISHED')
                             + (SELECT count(*) FROM offering.scope_item_link l JOIN gsim.scope_item s USING (si_id) WHERE s.lifecycle_status <> 'PUBLISHED')""")
    orphan = one(cur, "SELECT count(*) FROM offering.scope_item_link l WHERE NOT EXISTS (SELECT 1 FROM offering.scope_item_mapping m WHERE m.si_id = l.si_id)")
    gate("G4 no decision or link on an unpublished item; no link without a decision", unpub == 0 and orphan == 0, f"unpublished {unpub}, orphan links {orphan}")
    iv = one(cur, "SELECT count(*) FROM offering.v_integrity_violations")
    mm = one(cur, "SELECT count(*) FROM offering.v_mapping_link_mismatch")
    gate("G5 integrity views empty", iv == 0 and mm == 0, f"integrity {iv}, mismatch {mm}")

    # ---- the two rails side by side
    m["verdicts"] = {r["verdict"]: r["n"] for r in rows(cur, "SELECT verdict, count(*) AS n FROM offering.v_rail_agreement GROUP BY 1 ORDER BY 2 DESC")}
    m["verdicts_approved"] = {r["verdict"]: r["n"] for r in rows(cur,
        "SELECT verdict, count(*) AS n FROM offering.v_rail_agreement WHERE mapping_status = 'APPROVED' GROUP BY 1 ORDER BY 2 DESC")}
    n_rows = one(cur, "SELECT count(*) FROM offering.v_rail_agreement")
    distinct = one(cur, "SELECT count(DISTINCT si_id) FROM offering.v_rail_agreement")
    bad = [v for v in m["verdicts"] if v not in VERDICTS]
    gate("G6 one agreement row per published item, verdicts in the named set",
         n_rows == m["published"] == distinct and not bad, f"rows {n_rows}, distinct {distinct}, published {m['published']}, unknown {bad}")
    m["catalogue_first_is_tie_break"] = one(cur, "SELECT count(*) FROM offering.v_rail_agreement WHERE catalogue_first_is_tie_break")
    m["catalogue_pairs"] = {f"{r['mapping_basis']}/{r['alignment_status']}": r["n"] for r in rows(cur, """
        SELECT mapping_basis::text, alignment_status::text, count(*) AS n FROM mapping.v_scope_item_offering o
        JOIN capref.capability_release r ON r.release_id = o.release_id AND r.is_current GROUP BY 1, 2 ORDER BY 1, 2""")}
    m["differs_by_offering"] = rows(cur, """
        SELECT a.offering_id, a.catalogue_offering_id, count(*) AS items,
               (SELECT array_agg(DISTINCT c ORDER BY c) FROM offering.v_rail_agreement a2, unnest(a2.catalogue_reaches) c
                 WHERE a2.offering_id = a.offering_id AND a2.verdict = 'CATALOGUE_TO_ALIGN' AND a2.mapping_status = 'APPROVED') AS catalogue_reaches
          FROM offering.v_rail_agreement a WHERE a.verdict = 'CATALOGUE_TO_ALIGN' AND a.mapping_status = 'APPROVED' GROUP BY 1, 2 ORDER BY 3 DESC""")
    m["differs_items"] = rows(cur, """SELECT si_id, platform_name, offering_id, catalogue_offering_id, catalogue_reaches, catalogue_first, catalogue_first_is_tie_break
          FROM offering.v_rail_agreement WHERE verdict IN ('CATALOGUE_TO_ALIGN', 'CATALOGUE_UNMAPPED') AND mapping_status = 'APPROVED' ORDER BY 1""")
    if state == "approved":
        missing_trace = one(cur, """SELECT count(*) FROM offering.scope_item_mapping m
            WHERE m.mapping_status = 'APPROVED' AND m.status = 'PRODUCTISED' AND NOT EXISTS (
              SELECT 1 FROM offering.v_scope_item_offering_trace_approved t
               WHERE t.si_id = m.si_id AND t.is_primary AND t.offering_id = m.offering_id AND t.capability_id = m.capability_id
                 AND t.catalogue_offering_id IS NOT NULL
                 AND t.data_product_offering_id IS NOT DISTINCT FROM m.sub_offering_id)""")
        gate("G7 every approved productised decision has a primary trace row (offering, capability, catalogue twin)", missing_trace == 0, f"{missing_trace} without")
        gate("G8 every published item reaches a capability or carries an approved classification",
             m["items_without_capability_or_classification"] == 0, f"{m['items_without_capability_or_classification']} with neither")
    ov = one(cur, "SELECT offering_catalogue_to_align FROM offering.v_overview")
    dq = one(cur, "SELECT count(*) FROM offering.v_dq_catalogue_to_align")
    gate("G9 the overview's catalogue-to-align count equals v_dq_catalogue_to_align", ov == dq, f"overview {ov}, dq {dq}")

    # ---- the gap register and the catalogue coverage
    m["gap_register"] = rows(cur, """SELECT gap_cluster_id, candidate_offering, is_active, item_count,
        catalogue_reaches, catalogue_offering_named_alike, estimates, estimate_lines, estimate_hours
        FROM offering.v_gap_register ORDER BY item_count DESC, gap_cluster_id""")
    m["coverage"] = rows(cur, """SELECT catalogue_offering_id, offering_name, contract_offering_id, is_contracted, items_reached, items_first_pick, items_decided,
        first_pick_productised_elsewhere, first_pick_enabling, first_pick_delivery_service, first_pick_gap
        FROM offering.v_catalogue_offering_coverage ORDER BY is_contracted, items_first_pick DESC, catalogue_offering_id""")

    # ---- the catalogue aligned to the offerings (0020, PLAN.md §38): measured here, written by alignment_report.py / the endpoint
    m["alignment"] = {f"{r['accuracy']}/{r['offering_reach']}": r["n"] for r in rows(cur,
        "SELECT accuracy, offering_reach, count(*) AS n FROM offering.v_scope_item_alignment WHERE is_of_record GROUP BY 1, 2 ORDER BY 1, 2")}
    m["alignment_summary"] = rows(cur, """SELECT offering_id, items, supported, partial, unsupported, no_sub_capability, reached_by_matrix, reached_by_exception, unreached, accuracy_pct
        FROM offering.v_alignment_summary WHERE items > 0 ORDER BY items DESC, offering_id""")

    # ---- estimates
    m["estimates"] = {
        "estimates": one(cur, "SELECT count(*) FROM estimate.estimate"),
        "lines": one(cur, "SELECT count(*) FROM estimate.estimate_line"),
        "library_lines": one(cur, "SELECT count(*) FROM estimate.estimate_line WHERE si_id IS NOT NULL"),
        "resolutions": one(cur, "SELECT count(*) FROM offering.estimate_line_resolution"),
        "by_method": {r["method"]: r["n"] for r in rows(cur, "SELECT method, count(*) AS n FROM offering.estimate_line_resolution GROUP BY 1 ORDER BY 1")},
    }
    unresolved_lines = one(cur, "SELECT count(*) FROM estimate.estimate_line l WHERE l.si_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM offering.estimate_line_resolution r WHERE r.line_id = l.line_id)")
    retired = one(cur, "SELECT count(*) FROM offering.estimate_line_resolution r JOIN offering.gap_cluster g USING (gap_cluster_id) WHERE NOT g.is_active")
    gate("G10 every library line has a frozen resolution; none names a retired gap cluster", unresolved_lines == 0 and retired == 0, f"unresolved {unresolved_lines}, retired {retired}")
    return m


def md_table(headers, body_rows):
    out = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    for r in body_rows:
        out.append("| " + " | ".join("" if v is None else (", ".join(v) if isinstance(v, list) else str(v)) for v in r) + " |")
    return "\n".join(out)


def report(found: dict, approved: dict, failures: list[str], when: str) -> str:
    a = approved
    L = [f"# Traceability audit — both rails, every published Scope Item ({when})", "",
         "Produced by `qa/offering_map/traceability_audit.py` (read only; the approved state is simulated inside a rolled-back transaction, "
         "approving exactly what `infra/scripts/approve_seeded_bridges.sh` approves plus every offering decision). "
         "The reviewed decision in `offering.scope_item_mapping` is the mapping of record: the Scope Item's link to a Productised Offering "
         "through its offering capability or data product (PLAN.md §37). The Capability Catalogue is reached through the reviewed Platform "
         "and Group bridges; where its own sub-capability derivation (`mapping.v_scope_item_offering`) reaches other offerings or none, the "
         "catalogue bridges are the steward's worklist to align to the decision, never the other way round; a GAP is an IP signal. "
         "`offering.v_rail_agreement` prints the alignment per item; this report is that view, counted.", "",
         "## Result", "",
         ("**All hard gates pass.**" if not failures else "**FAILED gates:**\n\n" + "\n".join(f"- {f}" for f in failures)), "",
         "| Gate | As found | Approved (simulated) |", "|---|---|---|"]
    fg = {g["gate"]: g for g in found["gates"]}
    ag = {g["gate"]: g for g in a["gates"]}
    for name in dict.fromkeys(list(fg) + list(ag)):
        f_ = fg.get(name); a_ = ag.get(name)
        L.append(f"| {name} | {'pass' if f_ and f_['ok'] else ('—' if not f_ else 'FAIL ' + f_['detail'])} | {'pass' if a_ and a_['ok'] else ('—' if not a_ else 'FAIL ' + a_['detail'])} |")
    L += ["", "## The capability rail (Scope Item → Platform/Group bridges → L1–L4)", "",
          md_table(["Figure", "As found", "Approved"], [
              ("published Scope Items", found["published"], a["published"]),
              ("items reaching a sub-capability", found["items_with_capability"], a["items_with_capability"]),
              ("approved capability classifications", json.dumps(found["capability_classifications"]), json.dumps(a["capability_classifications"])),
              ("items with neither", found["items_without_capability_or_classification"], a["items_without_capability_or_classification"]),
              ("Platform bridges by status", json.dumps(found["platform_bridges"]), json.dumps(a["platform_bridges"])),
              ("Platform bridges the catalogue cannot verify (stay PROPOSED for a person)", found["platform_bridges_unverified"], a["platform_bridges_unverified"]),
              ("Group bridges by status", json.dumps(found["group_bridges"]), json.dumps(a["group_bridges"])),
              ("dangling L1 / L2 / L3 / Platform-name references", json.dumps(found["dangling"]), json.dumps(a["dangling"])),
          ]), "",
          "## The offering rail (Scope Item → decision → offering · data product · capability → catalogue offering)", "",
          md_table(["Figure", "As found", "Approved"], [
              ("decisions by review state / status", json.dumps(found["decisions"]), json.dumps(a["decisions"])),
              ("worklist (published, no decision)", found["worklist"], a["worklist"]),
              ("targets not estimable (no item delivers them)", found["not_estimable_targets"], a["not_estimable_targets"]),
              ("delivery-service two-list disagreement (offering only / capability only)", json.dumps(found["delivery_service_disagreement"]), json.dumps(a["delivery_service_disagreement"])),
          ]), "",
          "## The mapping of record beside the catalogue (`offering.v_rail_agreement`)", "",
          "A PRODUCTISED decision is ALIGNED when the catalogue's derivation reaches the decided offering's catalogue twin for the item, "
          "CATALOGUE_TO_ALIGN when it reaches other offerings only, and CATALOGUE_UNMAPPED when the item reaches no catalogue offering at all "
          "(a service-activity item has no capability, so no derivation); the last two are the catalogue steward's worklist and never a doubt "
          "about the decision. A GAP decision is an IP signal, whatever the catalogue reaches for its items. ENABLING and DELIVERY_SERVICE "
          "rows are NOT_APPLICABLE: they are not a claim about a built capability.", "",
          md_table(["Verdict", "As found", "Approved (all)", "Approved (approved rows)"],
                   [(v, found["verdicts"].get(v, 0), a["verdicts"].get(v, 0), a["verdicts_approved"].get(v, 0)) for v in VERDICTS]), "",
          f"The catalogue derivation's first pick is an alphabetical tie-break among equally overlapping offerings for "
          f"{a['catalogue_first_is_tie_break']} items in the approved state (pairs by basis/alignment: `{json.dumps(a['catalogue_pairs'])}`). "
          "It is printed for the record and is never the offering of an item or an estimate line.", "",
          "### Catalogue bridges to align, by decided offering (approved state)", "",
          md_table(["Decided offering", "Catalogue twin", "Items", "What the catalogue reaches today"],
                   [(r["offering_id"], r["catalogue_offering_id"], r["items"], r["catalogue_reaches"]) for r in a["differs_by_offering"]]), "",
          "## The gap register (`offering.v_gap_register`)", "",
          "Every gap is an IP signal: work delivered that no productised offering covers. What the catalogue reaches for its items is the steward's note.", "",
          md_table(["Cluster", "Candidate offering", "Active", "Items", "Catalogue reaches", "Named like a catalogue offering", "Estimates", "Lines", "Hours"],
                   [(r["gap_cluster_id"], r["candidate_offering"], r["is_active"], r["item_count"],
                     r["catalogue_reaches"], r["catalogue_offering_named_alike"], r["estimates"], r["estimate_lines"], r["estimate_hours"]) for r in a["gap_register"]]), "",
          "## Catalogue offering coverage (`offering.v_catalogue_offering_coverage`, approved state)", "",
          md_table(["Catalogue offering", "Contract offering", "Items reached", "First pick", "Items decided", "First pick productised elsewhere", "…enabling", "…delivery service", "…gap"],
                   [(f"{r['catalogue_offering_id']} {r['offering_name']}", r["contract_offering_id"] or "— not in the contract", r["items_reached"], r["items_first_pick"], r["items_decided"],
                     r["first_pick_productised_elsewhere"], r["first_pick_enabling"], r["first_pick_delivery_service"], r["first_pick_gap"]) for r in a["coverage"]]), "",
          "## The catalogue aligned to the offerings (`offering.v_scope_item_alignment`, approved state, before any alignment is written)", "",
          "Per offering of record: how many items address sub-capabilities the twin's catalogue matrix lists (accuracy), and how the catalogue reaches "
          "the offering (matrix, approved inclusion, not yet). `qa/offering_map/alignment_report.py` runs the alignment and writes the per-item evaluation.", "",
          md_table(["Offering", "Items", "Supported", "Partial", "Unsupported", "No sub-cap", "Accuracy %", "Matrix", "Inclusion", "Not reached"],
                   [(r["offering_id"], r["items"], r["supported"], r["partial"], r["unsupported"], r["no_sub_capability"], r["accuracy_pct"],
                     r["reached_by_matrix"], r["reached_by_exception"], r["unreached"]) for r in a["alignment_summary"]]), "",
          f"accuracy × reach: `{json.dumps(a['alignment'])}`", "",
          "## Estimates (as found)", "",
          f"`{json.dumps(found['estimates'])}`", "",
          "## The catalogue steward's worklist: items to align or to bridge (approved state)", "",
          md_table(["Scope Item", "Platform", "Decided", "Twin", "Catalogue reaches", "Catalogue first pick", "Tie-break"],
                   [(r["si_id"], r["platform_name"], r["offering_id"], r["catalogue_offering_id"], r["catalogue_reaches"], r["catalogue_first"], "yes" if r["catalogue_first_is_tie_break"] else "") for r in a["differs_items"]]), ""]
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", default=os.path.join(os.path.dirname(__file__), "..", "..", "docs", "qa", "2026-10-06_v55", "traceability_audit.md"))
    ap.add_argument("--json", action="store_true", help="print the figures as JSON too")
    args = ap.parse_args()
    failures: list[str] = []
    with psycopg.connect(conninfo(), row_factory=dict_row) as conn:
        conn.autocommit = False
        with conn.cursor() as cur:
            cur.execute("SET LOCAL statement_timeout = '120s'")
            found = measure(cur, "as found", failures)
            for sql in APPROVE:
                cur.execute(sql)
            approved = measure(cur, "approved", failures)
        conn.rollback()
    when = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    text = report(found, approved, failures, when)
    with open(args.report, "w", encoding="utf-8") as fh:
        fh.write(text)
    print(f"report: {os.path.relpath(args.report)}")
    for g in approved["gates"]:
        print(f"  {'PASS' if g['ok'] else 'FAIL'}  {g['gate']}  {'' if g['ok'] else g['detail']}")
    print("verdicts (approved):", json.dumps(approved["verdicts"]))
    if args.json:
        print(json.dumps({"found": found, "approved": approved}, default=str, indent=1))
    if failures:
        print("FAILED:\n  " + "\n  ".join(failures), file=sys.stderr)
        return 1
    print("traceability audit: all hard gates pass")
    return 0


if __name__ == "__main__":
    sys.exit(main())
