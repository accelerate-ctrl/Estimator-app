#!/usr/bin/env python3
"""The stable link, verified over every published Scope Item (PLAN.md §43).

For each of the 387 items: find it through each of the three rails (Platform,
Capability, Offering) with the application's own search, add it to three
estimates — one per rail — through the application's own add-line endpoint,
and check that the three lines are identical and that each equals what the
rails and the GSIM say:

  offering, data product, offering capability   = offering.scope_item_mapping (APPROVED)
  offering attribution set                       = offering.v_rail
  sub-capability set                             = mapping.v_scope_item_capability (current release)
  the 13 fields and the three level hours        = gsim.scope_item
  resolved hours                                 = estimate.line_resolved_hours(l) from those hours

Then the sync view (offering.v_line_sync_violations) must be empty for the
three revisions, and one of them is calculated and exported: the workbook has
one row per item with its Productised Offering filled, and no Offering Capability
column (PLAN.md §48.3: the line still carries the capability, checked above; the
sheet no longer prints it).

Runs inside one transaction that is rolled back: the database is left as it
was. The decisions are approved inside that transaction, exactly as
Offering Mapping Review approves them (the seed leaves them PROPOSED).

    PGPASSWORD=pg ESTIMATOR_ENV=local .venv/bin/python qa/offering_map/line_sync_audit.py [--report docs/qa/.../line_sync_audit.md]
"""
from __future__ import annotations

import io
import json
import os
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "backend"))
os.environ.setdefault("ESTIMATOR_ENV", "local")

import openpyxl  # noqa: E402
import psycopg  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402

from app import config, db as db_module  # noqa: E402
from app.main import create_app  # noqa: E402

USER = {"X-Dev-User": "sync.audit@zennify.com"}
SNAP = ["platform_name", "group_name", "template_name", "description", "assumptions", "estimating_factor", "role_name",
        "level_1_hours", "level_2_hours", "level_3_hours", "scoping_guidance", "scoping_questions", "source_row_hash"]
SNAP_LINE = ["snap_platform", "snap_group", "snap_template_name", "snap_description", "snap_assumptions", "snap_estimating_factor", "snap_role",
             "snap_level_1_hours", "snap_level_2_hours", "snap_level_3_hours", "snap_scoping_guidance", "snap_scoping_questions", "snap_source_row_hash"]


def _res_key(r: dict | None) -> tuple:
    if not r:
        return ("MISSING",)
    return (r["method"], r.get("offering_id"), r.get("sub_offering_id"), r.get("capability_id"), r.get("gap_cluster_id"), r.get("service_type"))


def main() -> int:
    report_path = None
    if "--report" in sys.argv:
        report_path = Path(sys.argv[sys.argv.index("--report") + 1])
    conn = psycopg.connect(config.conninfo(), row_factory=dict_row)
    conn.execute("SET ROLE estimator_app")
    app = create_app()

    def db_override():
        with conn.transaction():
            yield conn
    app.dependency_overrides[db_module.get_db] = db_override

    findings: list[str] = []
    out: dict = {"run_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")}
    try:
        # the approval, as Offering Mapping Review performs it (rolled back below)
        conn.execute("UPDATE offering.scope_item_mapping SET mapping_status='APPROVED', reviewed_by='sync-audit', reviewed_at=now() WHERE mapping_status IN ('PROPOSED','IN_REVIEW')")
        conn.execute("UPDATE offering.scope_item_link SET mapping_status='APPROVED', reviewed_by='sync-audit', reviewed_at=now() WHERE NOT is_primary AND mapping_status IN ('PROPOSED','IN_REVIEW')")
        # the catalogue bridges as infra/scripts/approve_seeded_bridges.sh approves them: verified Platform bridges, Groups,
        # item narrowing and classifications — the state Development is in, so the figures here are Development's
        conn.execute("""UPDATE mapping.platform_l3_link b SET mapping_status='APPROVED', reviewed_by='sync-audit', reviewed_at=now()
                         WHERE b.mapping_status='PROPOSED' AND EXISTS (SELECT 1 FROM mapping.v_platform_bridge_verification v
                           WHERE v.platform_name = b.platform_name AND v.release_id = b.release_id AND v.l3_id = b.l3_id AND v.grounding <> 'UNVERIFIED')""")
        conn.execute("UPDATE mapping.group_l4_link SET mapping_status='APPROVED', reviewed_by='sync-audit', reviewed_at=now() WHERE mapping_status='PROPOSED'")
        conn.execute("UPDATE mapping.scope_item_feature_link SET mapping_status='APPROVED', reviewed_by='sync-audit', reviewed_at=now() WHERE mapping_status='PROPOSED'")
        conn.execute("UPDATE mapping.scope_item_classification SET mapping_status='APPROVED', reviewed_by='sync-audit', reviewed_at=now() WHERE mapping_status='PROPOSED'")
        conn.execute("INSERT INTO auth.app_user (user_id, email) VALUES (%s, %s) ON CONFLICT (user_id) DO NOTHING", (USER["X-Dev-User"], USER["X-Dev-User"]))
        items = conn.execute("SELECT * FROM gsim.scope_item WHERE lifecycle_status = 'PUBLISHED' ORDER BY si_id").fetchall()
        out["items_published"] = len(items)
        decisions = {r["si_id"]: r for r in conn.execute("SELECT * FROM offering.scope_item_mapping WHERE mapping_status = 'APPROVED'").fetchall()}
        rail = {}
        for r in conn.execute("SELECT si_id, offering_id FROM offering.v_rail ORDER BY 1, 2").fetchall():
            rail.setdefault(r["si_id"], set()).add(r["offering_id"])
        caps = {}
        for r in conn.execute("""SELECT c.si_id, c.sub_cap_id, c.l1_key FROM mapping.v_scope_item_capability c
                                   JOIN capref.capability_release rel ON rel.release_id = c.release_id AND rel.is_current""").fetchall():
            caps.setdefault(r["si_id"], {"subs": set(), "l2s": set()})
            caps[r["si_id"]]["subs"].add(r["sub_cap_id"]); caps[r["si_id"]]["l2s"].add(r["l1_key"])

        with TestClient(app) as client:
            # one estimate per rail
            ests = {}
            for name in ("platform", "capability", "offering"):
                body = client.post("/api/estimates", headers=USER, json={"estimate_name": f"sync audit · {name} rail", "client_name": "sync audit"}).json()
                ests[name] = (body["estimate_id"], body["revisions"][0]["revision_id"])
            reach = Counter()
            unreachable: dict = {"platform": [], "capability": [], "offering": []}
            for it in items:
                si = it["si_id"]
                # found through each rail by the application's own search
                found = {r["si_id"] for r in client.get("/api/scope-items", headers=USER, params={"platform": it["platform_name"], "limit": 500}).json()["items"]}
                (reach.__setitem__("platform", reach["platform"] + 1) if si in found else unreachable["platform"].append(si))
                subs = caps.get(si, {}).get("subs", set())      # the Capability rail filters by sub-capability (l2) or capability (l1)
                hit = False
                for sub in sorted(subs):
                    page = client.get("/api/scope-items", headers=USER, params={"l2": sub, "limit": 500}).json()["items"]
                    if si in {r["si_id"] for r in page}:
                        hit = True; break
                (reach.__setitem__("capability", reach["capability"] + 1) if hit else unreachable["capability"].append(si))
                offs = rail.get(si, set())
                hit = False
                for off in sorted(offs):
                    page = client.get("/api/scope-items", headers=USER, params={"offering": off, "limit": 500}).json()["items"]
                    if si in {r["si_id"] for r in page}:
                        hit = True; break
                (reach.__setitem__("offering", reach["offering"] + 1) if hit else unreachable["offering"].append(si))
                for name, (_, rev) in ests.items():
                    r = client.post(f"/api/revisions/{rev}/lines", headers=USER, json={"si_id": si})
                    if r.status_code != 201:
                        findings.append(f"{si}: add-line on the {name} estimate answered {r.status_code} {r.text[:120]}")
            out["reachable_by_rail"] = dict(reach)
            out["unreachable"] = {k: v for k, v in unreachable.items() if v}
            out["unreachable_note"] = ("an item is reachable by the Capability rail only where its catalogue linkage reaches a sub-capability, "
                                       "and by the Offering rail only where its approved decision is PRODUCTISED (enabling, delivery-service and gap items "
                                       "have no offering to be listed under): those counts below the total are the rails' design, not drift")

            # the three lines per item are identical, and equal the rails and the GSIM
            per_rail = {}
            for name, (_, rev) in ests.items():
                payload = client.get(f"/api/revisions/{rev}", headers=USER).json()
                per_rail[name] = {l["si_id"]: l for l in payload["lines"]}
            methods = Counter(); by_offering = Counter(); also = 0
            for it in items:
                si = it["si_id"]
                lines = [per_rail[n][si] for n in ("platform", "capability", "offering")]
                keys = {_res_key(l["offering_resolution"]) for l in lines}
                if len(keys) != 1:
                    findings.append(f"{si}: the three rails gave different resolutions {sorted(keys)}")
                att = {tuple(sorted(a["offering_id"] for a in l["offering_attribution"])) for l in lines}
                if len(att) != 1:
                    findings.append(f"{si}: the three rails gave different offering attribution {sorted(att)}")
                subs = {tuple(sorted({a["sub_cap_id"] for a in l["capability_attribution"]})) for l in lines}
                if len(subs) != 1:
                    findings.append(f"{si}: the three rails gave different sub-capabilities {sorted(subs)}")
                snaps = {tuple(str(l[k]) for k in SNAP_LINE) for l in lines}
                if len(snaps) != 1:
                    findings.append(f"{si}: the three rails gave different snapshots")
                line = lines[0]; res = line["offering_resolution"]; d = decisions.get(si)
                methods[res["method"] if res else "MISSING"] += 1
                if res and res.get("offering_id"):
                    by_offering[res["offering_name"]] += 1
                if res and res.get("also_serves"):
                    also += 1
                # vs the mapping of record
                if d is None:
                    if res and res["method"] != "NEW_ROW":
                        findings.append(f"{si}: no approved decision but resolved {res['method']}")
                else:
                    want = {"PRODUCTISED": ("OF_RECORD", d["offering_id"], d["sub_offering_id"], d["capability_id"], None, None),
                            "DELIVERY_SERVICE": ("DELIVERY_SERVICE", None, None, None, None, d["service_type"]),
                            "GAP": ("NOT_PRODUCTISED", None, None, None, d["gap_cluster_id"], None),
                            "ENABLING": ("ENABLING", None, None, None, None, None)}[d["status"]]
                    if _res_key(res) != want:
                        findings.append(f"{si}: line resolves {_res_key(res)}, the record says {want}")
                if set(a["offering_id"] for a in line["offering_attribution"]) != rail.get(si, set()):
                    findings.append(f"{si}: attribution {sorted(a['offering_id'] for a in line['offering_attribution'])} vs rail {sorted(rail.get(si, set()))}")
                if {a["sub_cap_id"] for a in line["capability_attribution"]} != caps.get(si, {}).get("subs", set()):
                    findings.append(f"{si}: sub-capabilities differ from the capability rail")
                for k, lk in zip(SNAP, SNAP_LINE):
                    a, b = it[k], line[lk]
                    if k.endswith("_hours"):
                        same = (a is None and b is None) or (a is not None and b is not None and float(a) == float(b))
                    else:
                        same = (a is None and b is None) or str(a) == str(b)
                    if not same:
                        findings.append(f"{si}: snapshot {lk} = {b!r}, GSIM {k} = {a!r}")
                tier = line["selected_complexity"]
                lib = [None, it["level_1_hours"], it["level_2_hours"], it["level_3_hours"]][tier]
                if float(line["current_hours"]) != float(lib) * float(line["quantity"]):
                    findings.append(f"{si}: resolved hours {line['current_hours']} are not GSIM level {tier} ({lib}) × quantity {line['quantity']}")
            out["lines_per_estimate"] = len(items)
            out["resolution_methods"] = dict(methods)
            out["lines_by_offering"] = dict(by_offering)
            out["lines_with_also_serves"] = also

            # the sync view and the workbook
            n = conn.execute("SELECT count(*) AS n FROM offering.v_line_sync_violations WHERE revision_id = ANY(%s)", ([r for _, r in ests.values()],)).fetchone()["n"]
            out["line_sync_violations"] = n
            if n:
                findings.append(f"offering.v_line_sync_violations holds {n} row(s) for the three revisions")
            est, rev = ests["offering"]
            # the four deal settings are chosen at Calculate (PLAN.md §52.5, gate G5)
            calc = client.post(f"/api/revisions/{rev}/calculate", headers=USER,
                               json={"complexity": "Medium", "risk": "Medium", "new_logo": False, "location": "Onshore"})
            if calc.status_code not in (200, 201):
                findings.append(f"calculate answered {calc.status_code} {calc.text[:200]}")
            else:
                out["scope_hours"] = calc.json()["scope_hours"]
                job = client.post(f"/api/revisions/{rev}/export", headers=USER).json()
                content = client.get(job["download_url"], headers=USER).content
                wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
                full = wb["Full Estimate"]                  # CHANGED 2026-11-19 (release 2.1.2, PLAN.md §53.9 answer 18): release 2.0.0's lines sheet again
                header = [c.value for c in next(full.iter_rows(min_row=5, max_row=5))]
                col_si, col_off = header.index("SI_ID"), header.index("Productised Offering")
                if "Offering Capability" in header:
                    findings.append("workbook: the Offering Capability column is still written (PLAN.md §48.3 removed it)")
                rows = [(r[col_si].value, r[col_off].value) for r in full.iter_rows(min_row=6, max_row=5 + len(items))]
                out["workbook_rows"] = len(rows)
                unresolved = [r[0] for r in rows if r[1] == "Not resolved to an offering"]
                if unresolved:
                    findings.append(f"workbook: {len(unresolved)} row(s) 'Not resolved to an offering': {unresolved[:10]}")
                off_rows = [r for r in rows if decisions.get(r[0], {}).get("status") == "PRODUCTISED"]
                blank_off = [r[0] for r in off_rows if not r[1]]
                if blank_off:
                    findings.append(f"workbook: {len(blank_off)} productised row(s) without a Productised Offering: {blank_off[:10]}")
                summary = [(r[0].value, r[1].value) for r in wb["Summary"].iter_rows(min_row=1) if r[0].value]      # the whole sheet: it grew past 80 rows with release 2.1.0
                tbl = dict(summary[summary.index(("Hours by productised offering", None)) + 1:]) if ("Hours by productised offering", None) in summary else {}
                out["workbook_hours_by_offering"] = tbl
                if tbl and abs(sum(float(v) for v in tbl.values()) - float(out["scope_hours"])) > 0.001:
                    findings.append("workbook: hours by offering do not sum to the scope total")
        # ---- the score (PLAN.md §44): what the estimate carries, and how far the evidence rail agrees
        agreement = {r["verdict"]: r["n"] for r in conn.execute("SELECT verdict, count(*) AS n FROM offering.v_rail_agreement GROUP BY verdict").fetchall()}
        accuracy = {r["accuracy"]: r["n"] for r in conn.execute("SELECT accuracy, count(*) AS n FROM offering.v_scope_item_alignment GROUP BY accuracy").fetchall()}
        n_items = len(items)
        productised = sum(1 for d in decisions.values() if d["status"] == "PRODUCTISED")
        no_cap = conn.execute("SELECT count(*) AS n FROM dq.v_items_without_capability").fetchone()["n"]
        ds = sum(1 for d in decisions.values() if d["status"] == "DELIVERY_SERVICE")
        def pct(a, b):
            return round(100.0 * a / b, 1) if b else None
        identical = n_items - len({f.split(":")[0] for f in findings if "three rails" in f})
        of_record = n_items - len({f.split(":")[0] for f in findings if "the record says" in f or "no approved decision" in f})
        att_ok = n_items - len({f.split(":")[0] for f in findings if "vs rail" in f})
        caps_ok = n_items - len({f.split(":")[0] for f in findings if "sub-capabilities differ" in f})
        hours_ok = n_items - len({f.split(":")[0] for f in findings if "snapshot" in f or "resolved hours" in f})
        cap_reachable_expected = sum(1 for si in caps if caps[si]["subs"])    # items the capability rail can list at all
        out["score"] = {
            "A_line_identity_across_rails": {"items": identical, "of": n_items, "pct": pct(identical, n_items)},
            "B_offering_of_record": {"items": of_record, "of": n_items, "pct": pct(of_record, n_items)},
            "C_offering_attribution_vs_rail": {"items": att_ok, "of": n_items, "pct": pct(att_ok, n_items)},
            "D_sub_capabilities_vs_catalogue": {"items": caps_ok, "of": n_items, "pct": pct(caps_ok, n_items)},
            "E_hours_from_the_gsim": {"items": hours_ok, "of": n_items, "pct": pct(hours_ok, n_items)},
            "F_rail_completeness": {"platform": {"items": reach["platform"], "of": n_items, "pct": pct(reach["platform"], n_items)},
                                    "capability": {"items": reach["capability"], "of": cap_reachable_expected, "pct": pct(reach["capability"], cap_reachable_expected),
                                                   "excluded_by_design": n_items - cap_reachable_expected},
                                    "offering": {"items": reach["offering"], "of": productised, "pct": pct(reach["offering"], productised),
                                                 "excluded_by_design": n_items - productised}},
            "sync_score_pct": pct(sum([identical, of_record, att_ok, caps_ok, hours_ok]), 5 * n_items),
            "G_catalogue_agrees_with_the_offering_of_record": {"aligned": agreement.get("ALIGNED", 0), "of_productised": productised,
                                                              "pct": pct(agreement.get("ALIGNED", 0), productised),
                                                              "catalogue_to_align": agreement.get("CATALOGUE_TO_ALIGN", 0),
                                                              "catalogue_unmapped": agreement.get("CATALOGUE_UNMAPPED", 0),
                                                              "gap_items": agreement.get("GAP", 0), "not_applicable": agreement.get("NOT_APPLICABLE", 0)},
            "H_sub_capabilities_support_the_offering": {"supported": accuracy.get("SUPPORTED", 0), "partial": accuracy.get("PARTIAL", 0),
                                                        "unsupported": accuracy.get("UNSUPPORTED", 0), "no_sub_capability": accuracy.get("NO_SUB_CAPABILITY", 0),
                                                        "of_productised": productised,
                                                        "supported_pct": pct(accuracy.get("SUPPORTED", 0), productised),
                                                        "supported_or_partial_pct": pct(accuracy.get("SUPPORTED", 0) + accuracy.get("PARTIAL", 0), productised)},
        }
    finally:
        conn.rollback()
        conn.close()

    out["findings"] = findings
    out["verdict"] = "SYNC CONFIRMED" if not findings else f"SYNC BROKEN ({len(findings)} finding(s))"
    print(json.dumps(out, indent=1, default=str))
    print(out["verdict"])
    if report_path:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        lines = [f"# The stable link over every published Scope Item ({out['run_at']})", "",
                 "PLAN.md §43. Every published Scope Item was found through each of the three rails with the application's",
                 "own search, added to three estimates (one per rail) through the application's own add-line endpoint, and",
                 "the three lines compared with each other, with the offering mapping of record, the offering rail, the",
                 "capability rail and the GSIM. Run inside one rolled-back transaction, decisions approved as Offering",
                 "Mapping Review approves them.", "",
                 f"**Verdict: {out['verdict']}**", "",
                 "| Figure | Value |", "|---|---|",
                 f"| published Scope Items | {out['items_published']} |",
                 f"| lines per estimate (three estimates) | {out['lines_per_estimate']} |",
                 f"| found by the Platform rail | {out['reachable_by_rail'].get('platform', 0)} |",
                 f"| found by the Capability rail | {out['reachable_by_rail'].get('capability', 0)} |",
                 f"| found by the Offering rail | {out['reachable_by_rail'].get('offering', 0)} |",
                 f"| resolution methods | {json.dumps(out['resolution_methods'])} |",
                 f"| lines with also-serves offerings | {out['lines_with_also_serves']} |",
                 f"| offering.v_line_sync_violations (three revisions) | {out['line_sync_violations']} |",
                 f"| scope hours (one estimate) | {out.get('scope_hours')} |",
                 f"| workbook rows | {out.get('workbook_rows')} |", "",
                 "## Lines by productised offering of record", "", "| Offering | Lines |", "|---|---|"]
        lines += [f"| {k} | {v} |" for k, v in sorted(out["lines_by_offering"].items(), key=lambda kv: -kv[1])]
        lines += ["", "## Hours by productised offering (workbook summary)", "", "| Row | Hours |", "|---|---|"]
        lines += [f"| {k} | {v} |" for k, v in out.get("workbook_hours_by_offering", {}).items()]
        if out.get("unreachable"):
            lines += ["", "## Not listed by a rail (by design, see note)", "", out["unreachable_note"], ""]
            for k, v in out["unreachable"].items():
                lines.append(f"- {k}: {len(v)} item(s) — {', '.join(v[:12])}{' …' if len(v) > 12 else ''}")
        sc = out.get("score", {})
        if sc:
            g, h, f6 = sc["G_catalogue_agrees_with_the_offering_of_record"], sc["H_sub_capabilities_support_the_offering"], sc["F_rail_completeness"]
            lines += ["", "## Score", "",
                      f"**Sync score: {sc['sync_score_pct']} %** — the five measures of what an estimate line carries, over every published item.", "",
                      "| Measure | Items | Of | % |", "|---|---|---|---|"]
            for key, label in (("A_line_identity_across_rails", "A. the three rails give one identical line"),
                               ("B_offering_of_record", "B. the line's offering, data product and capability are the record's"),
                               ("C_offering_attribution_vs_rail", "C. the line's offering attribution equals the offering rail"),
                               ("D_sub_capabilities_vs_catalogue", "D. the line's sub-capabilities equal the capability rail"),
                               ("E_hours_from_the_gsim", "E. the 13 fields and the hours are the GSIM's")):
                m = sc[key]; lines.append(f"| {label} | {m['items']} | {m['of']} | {m['pct']} |")
            lines += [f"| F. found by the Platform rail | {f6['platform']['items']} | {f6['platform']['of']} | {f6['platform']['pct']} |",
                      f"| F. found by the Capability rail (items that have a capability) | {f6['capability']['items']} | {f6['capability']['of']} | {f6['capability']['pct']} |",
                      f"| F. found by the Offering rail (productised items) | {f6['offering']['items']} | {f6['offering']['of']} | {f6['offering']['pct']} |", "",
                      "The evidence rail — how far the capability catalogue, in its older naming, agrees with the offering",
                      "mapping of record. Not part of the sync score: the catalogue is evidence beside the record (PLAN.md §37),",
                      "and the alignment tool (§38) is what moves it.", "",
                      "| Measure | Value |", "|---|---|",
                      f"| G. catalogue reaches the offering of record (ALIGNED) | {g['aligned']} of {g['of_productised']} productised items ({g['pct']} %) |",
                      f"| G. catalogue to align / catalogue unmapped | {g['catalogue_to_align']} / {g['catalogue_unmapped']} |",
                      f"| G. gap items (IP signal) / not applicable (enabling, delivery service) | {g['gap_items']} / {g['not_applicable']} |",
                      f"| H. sub-capabilities support the offering: supported / partial / unsupported / none | {h['supported']} / {h['partial']} / {h['unsupported']} / {h['no_sub_capability']} |",
                      f"| H. supported | {h['supported_pct']} % of productised items |",
                      f"| H. supported or partial | {h['supported_or_partial_pct']} % of productised items |"]
        lines += ["", "## Findings", ""] + ([f"- {f}" for f in findings] or ["none — every line agrees with every rail and with the GSIM"])
        report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"report: {report_path}")
    return 0 if not findings else 1


if __name__ == "__main__":
    raise SystemExit(main())
