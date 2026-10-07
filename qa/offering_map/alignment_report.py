#!/usr/bin/env python3
"""The catalogue aligned to the productised offerings, evaluated per Scope Item
(PLAN.md §38).

Read only. Inside one transaction that ends in ROLLBACK the database is taken to
the approved state the way infra/scripts/approve_seeded_bridges.sh and Offering
Mapping Review would (the same statements traceability_audit.py uses), the
alignment is run exactly as POST /offering-review/alignment runs it
(backend/app/offering_link/alignment.py), and offering.v_scope_item_alignment is
read before and after. The report answers, for every published Scope Item: which
offerings does it offer, which sub-capabilities does it address, does the
catalogue reach those offerings, and are those sub-capabilities ones the
offering's catalogue matrix lists.

    PGPASSWORD=pg .venv/bin/python qa/offering_map/alignment_report.py [--report PATH] [--json]

Hard gates
  A1  after the alignment every approved productised decision is reached by the
      catalogue (offering_reach MATRIX or EXCEPTION; v_dq_catalogue_to_align empty;
      v_rail_agreement has no CATALOGUE_TO_ALIGN / CATALOGUE_UNMAPPED row)
  A2  the alignment is idempotent: a second run writes nothing
  A3  the accuracy of every item is the same before and after: the alignment
      changes the offering reach only, never a sub-capability or the matrix
  A4  offering.v_integrity_violations stays empty
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys

import psycopg
from psycopg.rows import dict_row

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "backend"))
from traceability_audit import APPROVE, conninfo, md_table, one, rows  # noqa: E402

from app.offering_link import alignment  # noqa: E402

ACCURACY = ("SUPPORTED", "PARTIAL", "UNSUPPORTED", "NO_SUB_CAPABILITY")
REACH = ("MATRIX", "EXCEPTION", "NONE")
ITEM_SQL = """SELECT si_id, platform_name, group_name, template_name, link_status, mapping_status, offering_id, data_product_offering_id, capability_id,
                     offerings_of_record, catalogue_twins, sub_cap_ids, sub_cap_names, sub_caps_outside_matrix, matrix_reaches,
                     twins_reached_by_matrix, twins_reached_by_exception, twins_unreached, is_of_record, offering_reach, accuracy
                FROM offering.v_scope_item_alignment ORDER BY si_id"""
SUMMARY_SQL = """SELECT offering_id, offering_name, catalogue_offering_id, items, supported, partial, unsupported, no_sub_capability,
                        reached_by_matrix, reached_by_exception, unreached, accuracy_pct, sub_caps_outside_matrix
                   FROM offering.v_alignment_summary WHERE items > 0 ORDER BY items DESC, offering_id"""


def counts(items: list[dict]) -> dict:
    of = [i for i in items if i["is_of_record"]]
    return {"published": len(items), "of_record": len(of),
            "accuracy": {a: sum(1 for i in of if i["accuracy"] == a) for a in ACCURACY},
            "reach": {r: sum(1 for i in of if i["offering_reach"] == r) for r in REACH},
            "accuracy_pct": round(100.0 * sum(1 for i in of if i["accuracy"] == "SUPPORTED") / len(of), 1) if of else None}


def l2_names(cur) -> dict[str, str]:
    return {r["sub_cap_id"]: r["sub_cap_name"] for r in rows(cur, """SELECT l.sub_cap_id, l.sub_cap_name FROM capref.l2_subcapability l
        JOIN capref.capability_release r ON r.release_id = l.release_id AND r.is_current""")}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", default=os.path.join(HERE, "..", "..", "docs", "qa", "2026-10-07_alignment", "catalogue_alignment.md"))
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    failures: list[str] = []
    with psycopg.connect(conninfo(), row_factory=dict_row) as conn:
        conn.autocommit = False
        with conn.cursor() as cur:
            cur.execute("SET LOCAL statement_timeout = '120s'")
            for sql in APPROVE:
                cur.execute(sql)
            before = rows(cur, ITEM_SQL)
            summary_before = rows(cur, SUMMARY_SQL)
            first = alignment.align(cur, "alignment-report")
            second = alignment.align(cur, "alignment-report")
            after = rows(cur, ITEM_SQL)
            summary_after = rows(cur, SUMMARY_SQL)
            names = l2_names(cur)
            unreached = [i["si_id"] for i in after if i["is_of_record"] and i["offering_reach"] != "MATRIX" and i["offering_reach"] != "EXCEPTION"]
            to_align = one(cur, "SELECT count(*) FROM offering.v_dq_catalogue_to_align")
            bad_verdicts = one(cur, "SELECT count(*) FROM offering.v_rail_agreement WHERE verdict IN ('CATALOGUE_TO_ALIGN', 'CATALOGUE_UNMAPPED')")
            integrity = one(cur, "SELECT count(*) FROM offering.v_integrity_violations")
            exceptions = one(cur, "SELECT count(*) FROM mapping.scope_item_offering_exception WHERE mapping_status = 'APPROVED' AND exception_type = 'INCLUDE'")
            outside_by_l2 = rows(cur, """SELECT sc AS sub_cap_id, array_agg(DISTINCT o ORDER BY o) AS offerings, count(DISTINCT a.si_id) AS items
                                           FROM offering.v_scope_item_alignment a, unnest(a.sub_caps_outside_matrix) sc, unnest(a.offerings_of_record) o
                                          WHERE a.is_of_record GROUP BY sc ORDER BY items DESC, sc""")
        conn.rollback()

    def gate(name, ok, detail):
        if not ok:
            failures.append(f"{name}: {detail}")
        return {"gate": name, "ok": ok, "detail": detail}
    gates = [
        gate("A1 after the alignment the catalogue reaches every offering of record", not unreached and to_align == 0 and bad_verdicts == 0,
             f"unreached {len(unreached)}, v_dq_catalogue_to_align {to_align}, to-align verdicts {bad_verdicts}"),
        gate("A2 the alignment is idempotent", not second["written"] and not second["re_approved"] and not second["retired"],
             f"second run wrote {len(second['written'])}, re-approved {len(second['re_approved'])}, retired {len(second['retired'])}"),
        gate("A3 the accuracy of every item is unchanged by the alignment",
             [(i["si_id"], i["accuracy"], i["sub_cap_ids"]) for i in before] == [(i["si_id"], i["accuracy"], i["sub_cap_ids"]) for i in after], "sub-capabilities or accuracy moved"),
        gate("A4 offering.v_integrity_violations empty", integrity == 0, f"{integrity} rows"),
    ]
    cb, ca = counts(before), counts(after)
    when = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    L = [f"# The catalogue aligned to the productised offerings — evaluated per Scope Item ({when})", "",
         "Produced by `qa/offering_map/alignment_report.py` (read only; the approved state and the alignment are simulated inside a rolled-back "
         "transaction, approving exactly what `infra/scripts/approve_seeded_bridges.sh` approves plus every offering decision, then running the "
         "alignment exactly as `POST /offering-review/alignment` runs it). PLAN.md §38.", "",
         "**What is aligned.** The reviewed offering decision is the mapping of record (§37). For every approved DELIVERS link whose catalogue "
         "twin the catalogue's own sub-capability matrix does not reach, the alignment writes an APPROVED commercial inclusion in "
         "`mapping.scope_item_offering_exception` — the schema of record's one lever for commercial membership to deviate from the derivation — "
         "under the reviewer's name, with the offering of record as the rationale. After it, the catalogue reaches every offering of record for "
         "every productised item, and `v_dq_catalogue_to_align` is empty.", "",
         "**What is measured, and not changed.** For every item: the sub-capabilities it addresses on the capability rail (through the reviewed "
         "Platform and Group bridges) against the sub-capabilities the offering's effective matrix (`mapping.v_offering_matrix`: the catalogue's rows plus the owner's approved amendments, 0024) lists for its twin. "
         "SUPPORTED: every one is listed. PARTIAL: some are. UNSUPPORTED: none is. NO_SUB_CAPABILITY: the item addresses none. This is the accuracy "
         "of the alignment, and it is the catalogue steward's worklist: the matrix or the bridges are what to adjust, later, from the tables below.", "",
         "## Result", "",
         ("**All hard gates pass.**" if not failures else "**FAILED gates:**\n\n" + "\n".join(f"- {f}" for f in failures)), "",
         md_table(["Gate", "Result"], [(g["gate"], "pass" if g["ok"] else "FAIL " + g["detail"]) for g in gates]), "",
         "## Totals (approved state)", "",
         md_table(["Figure", "Before the alignment", "After"], [
             ("published Scope Items", cb["published"], ca["published"]),
             ("approved productised decisions (items of record)", cb["of_record"], ca["of_record"]),
             ("reached by the matrix / by inclusion / not reached", f"{cb['reach']['MATRIX']} / {cb['reach']['EXCEPTION']} / {cb['reach']['NONE']}", f"{ca['reach']['MATRIX']} / {ca['reach']['EXCEPTION']} / {ca['reach']['NONE']}"),
             ("inclusions written / re-approved / retired by the alignment", "—", f"{len(first['written'])} / {len(first['re_approved'])} / {len(first['retired'])}"),
             ("approved INCLUDE exceptions after", "—", exceptions),
             ("accuracy SUPPORTED / PARTIAL / UNSUPPORTED / NO_SUB_CAPABILITY", " / ".join(str(cb["accuracy"][a]) for a in ACCURACY), " / ".join(str(ca["accuracy"][a]) for a in ACCURACY)),
             ("accuracy (% of items of record SUPPORTED)", cb["accuracy_pct"], ca["accuracy_pct"]),
         ]), "",
         "## Per offering of record (after the alignment)", "",
         md_table(["Offering", "Catalogue twin", "Items", "Supported", "Partial", "Unsupported", "No sub-cap", "Accuracy %", "Matrix", "Inclusion", "Not reached", "Sub-capabilities the twin's matrix does not list"],
                  [(f"{r['offering_id']} {r['offering_name']}", r["catalogue_offering_id"], r["items"], r["supported"], r["partial"], r["unsupported"], r["no_sub_capability"],
                    r["accuracy_pct"], r["reached_by_matrix"], r["reached_by_exception"], r["unreached"],
                    "; ".join(f"{sc} {names.get(sc, '')}".strip() for sc in (r["sub_caps_outside_matrix"] or [])) or "—") for r in summary_after]), "",
         "## The catalogue adjustment, by sub-capability", "",
         "Sub-capabilities that delivered items address and that no offering-of-record twin's matrix lists — each row is one matrix line (or one bridge) for the steward to look at.", "",
         md_table(["Sub-capability", "Offerings of record whose items address it", "Items"],
                  [(f"{r['sub_cap_id']} {names.get(r['sub_cap_id'], '')}", ", ".join(r["offerings"]), r["items"]) for r in outside_by_l2]), "",
         "## Every published Scope Item (after the alignment)", "",
         "Which offerings it offers (the offerings of record, primary first; `—` for an item that is enabling, a delivery service, a gap or undecided), "
         "which sub-capabilities it addresses, how the catalogue reaches the offerings, and the accuracy.", "",
         md_table(["Scope Item", "Platform · Group", "Decision", "Offers", "Addresses (sub-capabilities)", "Not in the matrix", "Reach", "Accuracy"],
                  [(i["si_id"], f"{i['platform_name']} · {i['group_name']}", i["link_status"] or "—",
                    ", ".join(i["offerings_of_record"]) or "—",
                    "; ".join(i["sub_cap_names"]) or "—",
                    ", ".join(i["sub_caps_outside_matrix"]) or "—",
                    i["offering_reach"] or "—", i["accuracy"]) for i in after]), ""]
    os.makedirs(os.path.dirname(args.report), exist_ok=True)
    with open(args.report, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L))
    print(f"report: {os.path.relpath(args.report)}")
    for g in gates:
        print(f"  {'PASS' if g['ok'] else 'FAIL'}  {g['gate']}  {'' if g['ok'] else g['detail']}")
    print("after:", json.dumps(ca))
    if args.json:
        print(json.dumps({"before": cb, "after": ca, "first_run": {k: (len(v) if isinstance(v, list) else v) for k, v in first.items()}}, default=str, indent=1))
    if failures:
        print("FAILED:\n  " + "\n  ".join(failures), file=sys.stderr)
        return 1
    print("alignment report: all hard gates pass")
    return 0


if __name__ == "__main__":
    sys.exit(main())
