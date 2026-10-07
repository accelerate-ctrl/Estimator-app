#!/usr/bin/env python3
"""How well does the capability catalogue identify the offering being built? (PLAN.md §45)

Read only. Inside one rolled-back transaction the seeded state is approved exactly
as `infra/scripts/approve_seeded_bridges.sh` plus Offering Mapping Review approve
it (Platform, Group and item-narrowing bridges, classifications, every offering
decision), then the catalogue's own derivation (mapping.v_scope_item_offering,
from the sub-capability matrix offref.offering_l2_link) is measured against the
offering mapping of record for every productised Scope Item:

  1. the catalogue's offering list against the productised offerings (the crosswalk)
  2. how specific the matrix is (how many offerings each sub-capability maps to)
  3. top-1 identification: does the best-overlap catalogue offering equal the record?
     raw overlap over all 13; over the 8 contracted; specificity-weighted over the 8
  4. the confusion: which offering the catalogue names instead
  5. the matrix gaps: (offering, sub-capability) pairs the items of record deliver that
     the twin's matrix does not list, with the items that support each — the amendment list
  6. simulation: top-1 and reach if the amendments with >= 2 supporting items were adopted

    PGPASSWORD=pg .venv/bin/python qa/offering_map/catalogue_offering_analysis.py --report docs/qa/2026-10-07_sync/catalogue_offering_analysis.md --csv docs/qa/2026-10-07_sync/matrix_amendments_proposed.csv
"""
from __future__ import annotations

import csv
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import psycopg
from psycopg.rows import dict_row


def conninfo() -> str:
    return os.environ.get("DATABASE_URL") or (
        f"host={os.environ.get('PGHOST', 'localhost')} port={os.environ.get('PGPORT', '5432')} dbname={os.environ.get('PGDATABASE', 'estimator')} "
        f"user={os.environ.get('PGUSER', 'postgres')} password={os.environ.get('PGPASSWORD', 'pg')}")


APPROVE = [
    """UPDATE mapping.platform_l3_link b SET mapping_status='APPROVED', reviewed_by='analysis', reviewed_at=now()
        WHERE b.mapping_status='PROPOSED'
          AND EXISTS (SELECT 1 FROM mapping.v_platform_bridge_verification v
                       WHERE v.platform_name = b.platform_name AND v.release_id = b.release_id AND v.l3_id = b.l3_id AND v.grounding <> 'UNVERIFIED')""",
    "UPDATE mapping.group_l4_link SET mapping_status='APPROVED', reviewed_by='analysis', reviewed_at=now() WHERE mapping_status='PROPOSED'",
    "UPDATE mapping.scope_item_feature_link SET mapping_status='APPROVED', reviewed_by='analysis', reviewed_at=now() WHERE mapping_status='PROPOSED'",
    "UPDATE mapping.scope_item_classification SET mapping_status='APPROVED', reviewed_by='analysis', reviewed_at=now() WHERE mapping_status='PROPOSED'",
    "UPDATE offering.scope_item_mapping SET mapping_status='APPROVED', reviewed_by='analysis', reviewed_at=now() WHERE mapping_status IN ('PROPOSED','IN_REVIEW')",
    "UPDATE offering.scope_item_link SET mapping_status='APPROVED', reviewed_by='analysis', reviewed_at=now() WHERE NOT is_primary AND mapping_status IN ('PROPOSED','IN_REVIEW')",
]

SETUP = """
CREATE TEMP TABLE rec AS
  SELECT m.si_id, m.offering_id AS record_offering, o.offering_name AS record_name, x.catalogue_offering_id AS twin
    FROM offering.scope_item_mapping m
    JOIN offering.offering o ON o.offering_id = m.offering_id
    JOIN offering.offering_catalogue_crosswalk x ON x.offering_id = m.offering_id
   WHERE m.status = 'PRODUCTISED' AND m.mapping_status = 'APPROVED';
CREATE TEMP TABLE caps AS
  SELECT DISTINCT c.si_id, c.sub_cap_id, c.sub_cap_name
    FROM mapping.v_scope_item_capability c JOIN capref.capability_release r ON r.release_id = c.release_id AND r.is_current;
CREATE TEMP TABLE mx_raw AS
  SELECT DISTINCT l.offering_id, l.sub_cap_id
    FROM offref.offering_l2_link l JOIN capref.capability_release r ON r.release_id = l.release_id AND r.is_current
   WHERE l.source_status = 'Active';
CREATE TEMP TABLE mx AS
  SELECT DISTINCT m.offering_id, m.sub_cap_id
    FROM mapping.v_offering_matrix m JOIN capref.capability_release r ON r.release_id = m.release_id AND r.is_current;
CREATE TEMP TABLE contracted AS SELECT catalogue_offering_id AS offering_id FROM offering.offering_catalogue_crosswalk;
CREATE TEMP TABLE gaps AS
  SELECT r.twin, c.sub_cap_id, min(c.sub_cap_name) AS sub_cap_name, count(DISTINCT r.si_id) AS items,
         array_agg(DISTINCT r.si_id ORDER BY r.si_id) AS si_ids
    FROM rec r JOIN caps c ON c.si_id = r.si_id
   WHERE NOT EXISTS (SELECT 1 FROM mx WHERE mx.offering_id = r.twin AND mx.sub_cap_id = c.sub_cap_id)
   GROUP BY 1, 2;
"""


def scores_sql(matrix: str, only_contracted: bool) -> str:
    where = "WHERE m.offering_id IN (SELECT offering_id FROM contracted)" if only_contracted else ""
    return f"""
    WITH df AS (SELECT sub_cap_id, count(*) AS n_off FROM {matrix} GROUP BY 1),
    s AS (SELECT c.si_id, m.offering_id, count(*) AS overlap, sum(1.0 / d.n_off) AS weighted
            FROM caps c JOIN {matrix} m ON m.sub_cap_id = c.sub_cap_id JOIN df d ON d.sub_cap_id = c.sub_cap_id {where}
           GROUP BY 1, 2),
    top AS (SELECT si_id, (array_agg(offering_id ORDER BY overlap DESC, offering_id))[1] AS top_raw,
                          (array_agg(offering_id ORDER BY weighted DESC, offering_id))[1] AS top_weighted
              FROM s GROUP BY 1)
    SELECT r.si_id, r.twin, r.record_name, t.top_raw, t.top_weighted,
           EXISTS (SELECT 1 FROM s WHERE s.si_id = r.si_id AND s.offering_id = r.twin) AS reached
      FROM rec r LEFT JOIN top t ON t.si_id = r.si_id
    """


def main() -> int:
    report = Path(sys.argv[sys.argv.index("--report") + 1]) if "--report" in sys.argv else None
    csv_path = Path(sys.argv[sys.argv.index("--csv") + 1]) if "--csv" in sys.argv else None
    out: dict = {"run_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")}
    with psycopg.connect(conninfo(), row_factory=dict_row) as conn:
        try:
            for stmt in APPROVE:
                conn.execute(stmt)
            conn.execute(SETUP)
            q = lambda sql, *p: conn.execute(sql, p).fetchall()  # noqa: E731
            # 1. offering lists
            out["catalogue_offerings"] = q("""
                SELECT p.offering_id, p.offering_name, (x.offering_id IS NOT NULL) AS contracted, x.offering_id AS productised_offering,
                       (SELECT count(*) FROM mx_raw WHERE mx_raw.offering_id = p.offering_id) AS matrix_rows,
                       (SELECT count(*) FROM mx WHERE mx.offering_id = p.offering_id) AS effective_rows,
                       (SELECT count(DISTINCT c.si_id) FROM caps c JOIN mx_raw ON mx_raw.sub_cap_id = c.sub_cap_id WHERE mx_raw.offering_id = p.offering_id) AS items_reached
                  FROM offref.productised_offering p
                  JOIN capref.capability_release r ON r.release_id = p.release_id AND r.is_current
                  LEFT JOIN offering.offering_catalogue_crosswalk x ON x.catalogue_offering_id = p.offering_id
                 ORDER BY contracted DESC, p.offering_id""")
            out["productised_offerings"] = q("SELECT o.offering_id, o.offering_name, x.catalogue_offering_id FROM offering.offering o LEFT JOIN offering.offering_catalogue_crosswalk x ON x.offering_id = o.offering_id WHERE o.offering_level = 'OFFERING' ORDER BY 1")
            # 2. specificity
            out["matrix"] = q("SELECT count(*) AS rows, count(DISTINCT sub_cap_id) AS sub_caps FROM mx")[0]
            out["matrix_raw"] = q("SELECT count(*) AS rows, count(DISTINCT sub_cap_id) AS sub_caps FROM mx_raw")[0]
            out["amendments"] = q("SELECT mapping_status, action, count(*) AS n FROM mapping.offering_matrix_amendment GROUP BY 1, 2 ORDER BY 1, 2")
            # 0. what the database derives now (mapping.v_scope_item_offering_derived, the view the rails and the
            #    alignment read): the primary candidate against the offering of record, ties reported as ties
            out["derived"] = q("""
                WITH d AS (SELECT si_id, offering_id, alignment_status FROM mapping.v_scope_item_offering_derived WHERE is_primary)
                SELECT r.record_name,
                       count(*) AS items,
                       count(*) FILTER (WHERE d.offering_id = r.twin AND d.alignment_status <> 'MULTIPLE_CANDIDATES') AS named,
                       count(*) FILTER (WHERE d.alignment_status = 'MULTIPLE_CANDIDATES') AS tied,
                       count(*) FILTER (WHERE d.offering_id IS NOT NULL AND d.offering_id <> r.twin AND d.alignment_status <> 'MULTIPLE_CANDIDATES') AS named_other,
                       count(*) FILTER (WHERE d.offering_id IS NULL) AS unreached
                  FROM rec r LEFT JOIN d ON d.si_id = r.si_id GROUP BY 1 ORDER BY 2 DESC""")
            out["derived_confusion"] = q("""
                WITH p AS (SELECT r.si_id, r.record_name, r.twin, d.offering_id, d.alignment_status
                             FROM rec r JOIN mapping.v_scope_item_offering_derived d ON d.si_id = r.si_id AND d.is_primary
                            WHERE d.offering_id <> r.twin OR d.alignment_status = 'MULTIPLE_CANDIDATES'),
                     named AS (SELECT p.si_id, p.record_name, p.alignment_status,
                                      CASE WHEN p.alignment_status = 'MULTIPLE_CANDIDATES'
                                           THEN (SELECT string_agg(t.offering_id, ' + ' ORDER BY t.offering_id) FROM mapping.v_scope_item_offering_derived t
                                                  WHERE t.si_id = p.si_id AND t.alignment_status = 'MULTIPLE_CANDIDATES')
                                           ELSE p.offering_id END AS catalogue_names
                                 FROM p)
                SELECT record_name AS record, catalogue_names, alignment_status, count(*) AS items
                  FROM named GROUP BY 1, 2, 3 ORDER BY 4 DESC""")
            out["specificity"] = q("WITH df AS (SELECT sub_cap_id, count(*) AS n_off FROM mx GROUP BY 1) SELECT n_off, count(*) AS sub_caps FROM df GROUP BY 1 ORDER BY 1")
            out["items_of_record"] = q("SELECT count(*) AS n FROM rec")[0]["n"]
            out["items_of_record_with_caps"] = q("SELECT count(DISTINCT r.si_id) AS n FROM rec r JOIN caps c ON c.si_id = r.si_id")[0]["n"]
            out["sub_caps_in_items_in_no_matrix"] = q("SELECT count(DISTINCT c.sub_cap_id) AS n FROM caps c WHERE NOT EXISTS (SELECT 1 FROM mx WHERE mx.sub_cap_id = c.sub_cap_id)")[0]["n"]
            out["reach_breadth"] = q("""WITH s AS (SELECT c.si_id, count(DISTINCT m.offering_id) AS n FROM rec r JOIN caps c ON c.si_id = r.si_id JOIN mx m ON m.sub_cap_id = c.sub_cap_id GROUP BY 1)
                                       SELECT n AS offerings_reached, count(*) AS items FROM s GROUP BY 1 ORDER BY 1""")
            # 3. top-1 identification
            all13 = q(scores_sql("mx_raw", False)); c8 = q(scores_sql("mx", True))
            n = len(all13)
            def hit(rows, key):  # noqa: E306
                return sum(1 for r in rows if r[key] == r["twin"])
            out["top1"] = {"items": n,
                           "raw_all_13": hit(all13, "top_raw"), "raw_contracted_8": hit(c8, "top_raw"), "weighted_contracted_8": hit(c8, "top_weighted"),
                           "reached_by_matrix": sum(1 for r in c8 if r["reached"]), "reached_by_raw_catalogue": sum(1 for r in all13 if r["reached"])}
            by = {}
            for r in c8:
                b = by.setdefault(r["record_name"], {"items": 0, "top1_weighted": 0, "reached": 0})
                b["items"] += 1; b["top1_weighted"] += int(r["top_weighted"] == r["twin"]); b["reached"] += int(r["reached"])
            out["top1_by_record"] = by
            # 4. confusion (weighted, contracted)
            conf = {}
            for r in c8:
                if r["top_weighted"] and r["top_weighted"] != r["twin"]:
                    k = (r["record_name"], r["top_weighted"]); conf[k] = conf.get(k, 0) + 1
            out["confusion"] = [{"record": k[0], "catalogue_names": k[1], "items": v} for k, v in sorted(conf.items(), key=lambda kv: -kv[1])]
            # the uncontracted offerings' pull
            out["uncontracted_pull"] = q("""
                WITH s AS (SELECT c.si_id, m.offering_id FROM rec r JOIN caps c ON c.si_id = r.si_id JOIN mx m ON m.sub_cap_id = c.sub_cap_id GROUP BY 1, 2)
                SELECT s.offering_id, p.offering_name, count(DISTINCT s.si_id) AS items_of_record_reached
                  FROM s JOIN offref.productised_offering p ON p.offering_id = s.offering_id JOIN capref.capability_release rl ON rl.release_id = p.release_id AND rl.is_current
                 WHERE s.offering_id NOT IN (SELECT offering_id FROM contracted) GROUP BY 1, 2 ORDER BY 3 DESC""")
            # 5. gaps
            out["gaps_summary"] = q("SELECT twin, count(*) AS rows, sum(items) AS item_hits, count(*) FILTER (WHERE items >= 2) AS rows_2plus FROM gaps GROUP BY 1 ORDER BY 1")
            gaps = q("SELECT twin, sub_cap_id, sub_cap_name, items, si_ids FROM gaps ORDER BY twin, items DESC, sub_cap_id")
            out["gap_rows"] = len(gaps); out["gap_rows_2plus"] = sum(1 for g in gaps if g["items"] >= 2)
            out["unmapped"] = q("""SELECT r.si_id, r.record_name, (SELECT string_agg(c.sub_cap_id || ' ' || c.sub_cap_name, '; ' ORDER BY c.sub_cap_id) FROM caps c WHERE c.si_id = r.si_id) AS sub_caps
                                     FROM rec r WHERE NOT EXISTS (SELECT 1 FROM caps c JOIN mx m ON m.sub_cap_id = c.sub_cap_id WHERE c.si_id = r.si_id) ORDER BY r.record_name, r.si_id""")
            # 6. simulation
            conn.execute("CREATE TEMP TABLE mx2 AS SELECT * FROM mx UNION SELECT twin, sub_cap_id FROM gaps WHERE items >= 2")
            conn.execute("CREATE TEMP TABLE mx3 AS SELECT * FROM mx UNION SELECT twin, sub_cap_id FROM gaps")
            s2 = q(scores_sql("mx2", True)); s3 = q(scores_sql("mx3", True))
            out["simulation"] = {
                "adopt_rows_with_2plus_items": {"rows_added": out["gap_rows_2plus"], "reached": sum(1 for r in s2 if r["reached"]),
                                                "top1_raw": hit(s2, "top_raw"), "top1_weighted": hit(s2, "top_weighted")},
                "adopt_all_gap_rows": {"rows_added": out["gap_rows"], "reached": sum(1 for r in s3 if r["reached"]),
                                       "top1_raw": hit(s3, "top_raw"), "top1_weighted": hit(s3, "top_weighted")},
            }
            by2 = {}
            for r in s2:
                b = by2.setdefault(r["record_name"], {"items": 0, "top1_weighted": 0})
                b["items"] += 1; b["top1_weighted"] += int(r["top_weighted"] == r["twin"])
            out["simulation"]["adopt_rows_with_2plus_items"]["by_record"] = by2
            conf2 = {}
            for r in s2:
                if r["top_weighted"] and r["top_weighted"] != r["twin"]:
                    k = (r["record_name"], r["top_weighted"]); conf2[k] = conf2.get(k, 0) + 1
            out["simulation"]["adopt_rows_with_2plus_items"]["remaining_confusion"] = [{"record": k[0], "catalogue_names": k[1], "items": v} for k, v in sorted(conf2.items(), key=lambda kv: -kv[1])]
            # 7. one more lever the derivation does not use: the item's Platform against each offering's tech stack
            conn.execute("""CREATE TEMP TABLE stack AS SELECT x.catalogue_offering_id AS twin, t.gsim_platform
                              FROM offering.offering_tech_stack t JOIN offering.offering_catalogue_crosswalk x ON x.offering_id = t.offering_id""")
            conn.execute("""CREATE TEMP TABLE recp AS SELECT r.si_id, s.platform_name FROM rec r JOIN gsim.scope_item s ON s.si_id = r.si_id""")
            def stack_top1(matrix):  # noqa: E306
                rows = conn.execute(f"""
                    WITH df AS (SELECT sub_cap_id, count(*) AS n_off FROM {matrix} GROUP BY 1),
                    s AS (SELECT c.si_id, m.offering_id, sum(1.0 / d.n_off) AS w FROM caps c JOIN {matrix} m ON m.sub_cap_id = c.sub_cap_id JOIN df d ON d.sub_cap_id = c.sub_cap_id
                           WHERE m.offering_id IN (SELECT offering_id FROM contracted) GROUP BY 1, 2),
                    s2 AS (SELECT s.*, EXISTS (SELECT 1 FROM stack st JOIN recp p ON p.si_id = s.si_id WHERE st.twin = s.offering_id AND st.gsim_platform = p.platform_name) AS in_stack FROM s),
                    top AS (SELECT si_id, (array_agg(offering_id ORDER BY in_stack DESC, w DESC, offering_id))[1] AS top FROM s2 GROUP BY 1)
                    SELECT r.si_id, r.twin, r.record_name, t.top FROM rec r LEFT JOIN top t ON t.si_id = r.si_id""").fetchall()
                conf = {}
                for r in rows:
                    if r["top"] and r["top"] != r["twin"]:
                        k = (r["record_name"], r["top"]); conf[k] = conf.get(k, 0) + 1
                return sum(1 for r in rows if r["top"] == r["twin"]), [{"record": k[0], "catalogue_names": k[1], "items": v} for k, v in sorted(conf.items(), key=lambda kv: -kv[1])]
            t_raw, _ = stack_top1("mx_raw"); t_today, c_today = stack_top1("mx"); t_am, c_am = stack_top1("mx2")
            out["stack"] = {"stack_rows": conn.execute("SELECT count(*) AS n FROM stack").fetchone()["n"],
                            "record_platform_in_own_stack": conn.execute("SELECT count(*) AS n FROM rec r JOIN recp p ON p.si_id = r.si_id WHERE EXISTS (SELECT 1 FROM stack s WHERE s.twin = r.twin AND s.gsim_platform = p.platform_name)").fetchone()["n"],
                            "top1_raw_catalogue": t_raw, "top1_today": t_today, "top1_with_amendments": t_am, "remaining_confusion": c_am[:8]}
        finally:
            conn.rollback()

    print(json.dumps({k: v for k, v in out.items() if k not in ("gap_rows_detail",)}, indent=1, default=str)[:4000])
    if csv_path:
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        with csv_path.open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["catalogue_offering_id", "sub_cap_id", "sub_cap_name", "supporting_items", "si_ids", "recommended"])
            for g in gaps:
                w.writerow([g["twin"], g["sub_cap_id"], g["sub_cap_name"], g["items"], " ".join(g["si_ids"]), "yes" if g["items"] >= 2 else "review"])
        print(f"csv: {csv_path}")
    if report:
        report.parent.mkdir(parents=True, exist_ok=True)
        n = out["top1"]["items"]
        pct = lambda a: f"{100.0 * a / n:.1f} %"  # noqa: E731
        L = [f"# How well does the capability catalogue identify the offering being built? ({out['run_at']})", "",
             "PLAN.md §45. Read only; the seeded state approved as `infra/scripts/approve_seeded_bridges.sh` plus Offering Mapping",
             "Review approve it, inside a rolled-back transaction. The offering mapping of record (`offering.scope_item_mapping`,",
             "APPROVED) is the truth the catalogue is measured against, as the owner decided (§37).", "",
             "## 0. What the database derives today", "",
             "`mapping.v_scope_item_offering_derived` is the view the offering rail, the alignment verdicts and the Data Quality",
             "panel read. Since 0024 (§45) it ranks the eight contracted offerings only, by the item's Platform against the",
             "offering's tech stack first, then by specificity-weighted overlap with the effective matrix (`mapping.v_offering_matrix`:",
             "the catalogue's rows plus the approved amendments). A tie at the top is reported as MULTIPLE_CANDIDATES, never",
             "broken alphabetically. Primary candidate against the offering of record:", "",
             "| Offering of record | Items | Named correctly | Tied | Named another | Not reached | Named % |", "|---|---|---|---|---|---|---|"]
        dn = sum(d["named"] for d in out["derived"]); dt = sum(d["tied"] for d in out["derived"]); do = sum(d["named_other"] for d in out["derived"]); du = sum(d["unreached"] for d in out["derived"])
        L += [f"| {d['record_name']} | {d['items']} | {d['named']} | {d['tied']} | {d['named_other']} | {d['unreached']} | {100.0 * d['named'] / d['items']:.1f} % |" for d in out["derived"]]
        L += [f"| **all** | {n} | {dn} | {dt} | {do} | {du} | {pct(dn)} |", "",
              "What the derivation names instead, or leaves tied:", "", "| Offering of record | Catalogue names | Status | Items |", "|---|---|---|---|"]
        L += [f"| {c['record']} | {c['catalogue_names']} | {c['alignment_status']} | {c['items']} |" for c in out["derived_confusion"][:12]]
        L += ["", "Amendments on file (`mapping.offering_matrix_amendment`):", "", "| Status | Action | Rows |", "|---|---|---|"]
        L += [f"| {a['mapping_status']} | {a['action']} | {a['n']} |" for a in out["amendments"]]
        L += ["", "## 1. The two offering lists", "",
             f"The capability catalogue names {len(out['catalogue_offerings'])} offerings; the productised offerings database names {len(out['productised_offerings'])},",
             "and the crosswalk pairs each productised offering with one catalogue twin. The five catalogue offerings without a",
             "productised counterpart carry matrix rows in the source workbook; since 0024 the effective matrix carries the eight",
             "contracted offerings only (effective rows = catalogue rows + approved additions − approved removals):", "",
             "| Catalogue offering | Contracted | Productised twin | Catalogue rows | Effective rows | Items of record the raw rows reach |", "|---|---|---|---|---|---|"]
        L += [f"| {o['offering_id']} {o['offering_name']} | {'yes' if o['contracted'] else 'no'} | {o['productised_offering'] or '—'} | {o['matrix_rows']} | {o['effective_rows']} | {o['items_reached']} |" for o in out["catalogue_offerings"]]
        L += ["", "## 2. How specific the matrix is", "",
              f"Effective matrix: {out['matrix']['rows']} rows over {out['matrix']['sub_caps']} sub-capabilities (the raw catalogue: {out['matrix_raw']['rows']} active rows over",
              f"{out['matrix_raw']['sub_caps']} sub-capabilities across all thirteen offerings). A sub-capability listed under several offerings",
              "cannot, on its own, say which offering is being built:", "", "| Offerings a sub-capability maps to | Sub-capabilities |", "|---|---|"]
        L += [f"| {s['n_off']} | {s['sub_caps']} |" for s in out["specificity"]]
        L += ["", f"{out['sub_caps_in_items_in_no_matrix']} sub-capabilities that items of record deliver appear in no offering's matrix at all.", "",
              "| Catalogue offerings an item of record reaches | Items |", "|---|---|"]
        L += [f"| {r['offerings_reached']} | {r['items']} |" for r in out["reach_breadth"]]
        L += ["", "## 3. Identification: does the catalogue name the offering of record?", "",
              f"Over the {n} productised items of record ({out['items_of_record_with_caps']} with a sub-capability):", "",
              "| Method | Correct | % |", "|---|---|---|",
              f"| the raw catalogue reaches the offering of record at all | {out['top1']['reached_by_raw_catalogue']} | {pct(out['top1']['reached_by_raw_catalogue'])} |",
              f"| the effective matrix reaches the offering of record at all | {out['top1']['reached_by_matrix']} | {pct(out['top1']['reached_by_matrix'])} |",
              f"| top-1 by raw overlap, raw catalogue, all 13 offerings (the derivation before 0024) | {out['top1']['raw_all_13']} | {pct(out['top1']['raw_all_13'])} |",
              f"| top-1 by raw overlap, effective matrix, the 8 contracted only | {out['top1']['raw_contracted_8']} | {pct(out['top1']['raw_contracted_8'])} |",
              f"| top-1 specificity-weighted, effective matrix, the 8 contracted only | {out['top1']['weighted_contracted_8']} | {pct(out['top1']['weighted_contracted_8'])} |", "",
              "(Ties broken alphabetically in this table; section 0 reports them as ties, as the database does.)", "",
              "Per offering of record (specificity-weighted, contracted):", "", "| Offering of record | Items | Reached | Named top-1 | % |", "|---|---|---|---|---|"]
        L += [f"| {k} | {v['items']} | {v['reached']} | {v['top1_weighted']} | {100.0 * v['top1_weighted'] / v['items']:.1f} % |" for k, v in sorted(out["top1_by_record"].items(), key=lambda kv: -kv[1]['items'])]
        L += ["", "## 4. What the catalogue names instead", "", "| Offering of record | Catalogue names | Items |", "|---|---|---|"]
        L += [f"| {c['record']} | {c['catalogue_names']} | {c['items']} |" for c in out["confusion"][:15]]
        L += ["", "The pull of the five catalogue offerings that are not productised:", "", "| Catalogue offering | Items of record it reaches |", "|---|---|"]
        L += [f"| {u['offering_id']} {u['offering_name']} | {u['items_of_record_reached']} |" for u in out["uncontracted_pull"]]
        L += ["", "## 5. The matrix gaps — the amendment list", "",
              f"{out['gap_rows']} (offering, sub-capability) pairs that items of record deliver and the twin's effective matrix does not",
              f"list; {out['gap_rows_2plus']} of them are supported by two or more items. The full list, with the supporting items, is",
              "`matrix_amendments_proposed.csv` beside this report. All 66 rows of the 2026-10-07 analysis are approved by the owner",
              "(the 45 with two or more items with the analysis, the 21 single-item rows on the owner's instruction, v1.35.0) and are in",
              "the effective matrix; a row listed here is a gap that has appeared since.", "",
              "| Catalogue twin | Gap rows | Item hits | Rows with ≥ 2 items |", "|---|---|---|---|"]
        L += [f"| {g['twin']} | {g['rows']} | {g['item_hits']} | {g['rows_2plus']} |" for g in out["gaps_summary"]]
        L += ["", f"Items the catalogue reaches no offering for ({len(out['unmapped'])}):", ""]
        L += [f"- {u['si_id']} ({u['record_name']}): {u['sub_caps'] or 'no sub-capability'}" for u in out["unmapped"]]
        s2 = out["simulation"]["adopt_rows_with_2plus_items"]; s3 = out["simulation"]["adopt_all_gap_rows"]
        L += ["", "## 6. What adopting the amendments would do (simulated)", "",
              "| Scenario | Rows added | Reaches the offering of record | Top-1 raw | Top-1 weighted |", "|---|---|---|---|---|",
              f"| today | 0 | {out['top1']['reached_by_matrix']} ({pct(out['top1']['reached_by_matrix'])}) | {out['top1']['raw_contracted_8']} ({pct(out['top1']['raw_contracted_8'])}) | {out['top1']['weighted_contracted_8']} ({pct(out['top1']['weighted_contracted_8'])}) |",
              f"| adopt rows with ≥ 2 supporting items | {s2['rows_added']} | {s2['reached']} ({pct(s2['reached'])}) | {s2['top1_raw']} ({pct(s2['top1_raw'])}) | {s2['top1_weighted']} ({pct(s2['top1_weighted'])}) |",
              f"| adopt every gap row | {s3['rows_added']} | {s3['reached']} ({pct(s3['reached'])}) | {s3['top1_raw']} ({pct(s3['top1_raw'])}) | {s3['top1_weighted']} ({pct(s3['top1_weighted'])}) |", "",
              "Per offering after adopting the ≥ 2 rows (specificity-weighted, contracted):", "", "| Offering of record | Items | Named top-1 | % |", "|---|---|---|---|"]
        L += [f"| {k} | {v['items']} | {v['top1_weighted']} | {100.0 * v['top1_weighted'] / v['items']:.1f} % |" for k, v in sorted(s2["by_record"].items(), key=lambda kv: -kv[1]['items'])]
        L += ["", "Confusion that remains after adopting the ≥ 2 rows:", "", "| Offering of record | Catalogue names | Items |", "|---|---|---|"]
        L += [f"| {c['record']} | {c['catalogue_names']} | {c['items']} |" for c in s2["remaining_confusion"][:12]]
        st = out["stack"]
        L += ["", "## 7. One more lever: the item's Platform against the offering's tech stack", "",
              f"Every productised offering declares the GSIM Platforms it is built on (`offering.offering_tech_stack`, {st['stack_rows']} rows);",
              f"{st['record_platform_in_own_stack']} of {n} items of record sit on a Platform their offering declares. Since 0024 the derivation ranks",
              "stack-first, then by specificity-weighted overlap (alphabetical tie-break in this table only):", "",
              "| Scenario | Named top-1 | % |", "|---|---|---|",
              f"| raw catalogue, stack-first | {st['top1_raw_catalogue']} | {pct(st['top1_raw_catalogue'])} |",
              f"| today's effective matrix, stack-first | {st['top1_today']} | {pct(st['top1_today'])} |",
              f"| with the ≥ 2 amendments, stack-first | {st['top1_with_amendments']} | {pct(st['top1_with_amendments'])} |", "",
              "What remains confused after both:", "", "| Offering of record | Catalogue names | Items |", "|---|---|---|"]
        L += [f"| {c['record']} | {c['catalogue_names']} | {c['items']} |" for c in st["remaining_confusion"]]
        L += ["", "The one large residue is Financial Services Customer Platform items that tie with Digital Account Opening:",
              "both offerings are built on the FSC platform and the DAO matrix lists the account, household and onboarding",
              "sub-capabilities these items deliver. The database reports these as MULTIPLE_CANDIDATES (section 0) rather than",
              "picking one; only the matrix (or an explicit REMOVE amendment) can separate them, and that is a catalogue-steward",
              "decision. The offering mapping of record, not this derivation, is what estimate lines follow."]
        report.write_text("\n".join(L) + "\n", encoding="utf-8")
        print(f"report: {report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
