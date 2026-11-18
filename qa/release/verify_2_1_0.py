"""The upgrade to release 2.1.0, rehearsed on a database that release 2.0.0 built and used.

    python qa/release/verify_2_1_0.py <populated.json of populate_2_0_0.py>

Run from the repository root with PGDATABASE pointing at the rehearsal database, after this release's
migrations (0026, 0027) and `seed/load_estimating_rules.py` have run over it. It walks the runbook
(RUNBOOK.md §2b) through the application's own API, the Admin Console's endpoints included, and prints
one line a check. It writes to the rehearsal database only. Exit status 0 when every check holds.
"""
import hashlib
import json
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "backend"))
import psycopg  # noqa: E402
from fastapi import HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402

from app import config  # noqa: E402
from app.jobs.recalculate_open import recalculate_open  # noqa: E402
from app.main import create_app  # noqa: E402

made = json.loads(Path(sys.argv[1]).read_text())
ADMIN = {"X-Dev-User": "release.admin@zennify.com"}
J = {"Content-Type": "application/json"}
BANDS = json.loads((REPO / "handoff" / "sources" / "estimating" / "shared_role_bands.json").read_text())["bands"]
failed = []


def check(what: str, ok: bool, detail=""):
    print(("PASS  " if ok else "FAIL  ") + what + (f"  [{detail}]" if detail and not ok else ""))
    if not ok:
        failed.append(what)


def digest(conn, sql, params=()):
    return hashlib.sha256(json.dumps(conn.execute(sql, params).fetchall(), default=str, sort_keys=True).encode()).hexdigest()


def owner(name):
    return {"X-Dev-User": made[name]["owner"]}


conn = psycopg.connect(config.conninfo(), row_factory=dict_row, autocommit=True)
conn.execute("INSERT INTO auth.app_user (user_id, email) VALUES (%s, %s) ON CONFLICT (user_id) DO NOTHING", (ADMIN["X-Dev-User"],) * 2)
conn.execute("INSERT INTO auth.user_role (user_id, role_code, granted_by) VALUES (%s, 'ADMIN', 'rehearsal') ON CONFLICT DO NOTHING", (ADMIN["X-Dev-User"],))

print("== 1. after the migrations: what release 2.0.0 stored is as it was")
counts = conn.execute("""SELECT (SELECT count(*) FROM estimate.calculation_run) AS runs, (SELECT count(*) FROM estimate.estimate_line) AS lines,
                                (SELECT count(*) FROM estimate.estimate_revision) AS revisions,
                                (SELECT count(*) FROM estimate.estimate_line WHERE to_confirm IS NOT NULL) AS to_confirm,
                                (SELECT count(*) FROM estimate.estimate_revision WHERE include_contingency) AS ticked,
                                (SELECT count(*) FROM estimate.staffing_adjustment) AS adjustments""").fetchone()
check("7 runs, 12 lines and 8 revisions are still there", (counts["runs"], counts["lines"], counts["revisions"]) == (7, 12, 8), str(dict(counts)))
check("no line waits for a Level or quantity, no revision is ticked, no staffing adjustment exists",
      (counts["to_confirm"], counts["ticked"], counts["adjustments"]) == (0, 0, 0))
adjusted = conn.execute("SELECT adjusted_hours, adjustment_reason FROM estimate.estimate_line WHERE adjusted_hours IS NOT NULL").fetchall()
check("the adjusted line keeps its hours and its reason", [(float(a["adjusted_hours"]), a["adjustment_reason"]) for a in adjusted] == [(12.0, "synthetic reason")])
old_rules = digest(conn, "SELECT rule_version, params, state, published_at, change_note, source_sha256 FROM estimate.calculation_rule_version WHERE rule_version = 'v2.0.0'")
active = conn.execute("SELECT rule_version, params FROM estimate.calculation_rule_version WHERE is_active").fetchone()
check("the active rule set is still v2.0.0 as release 2.0.0 published it: the Solution Architect scope labels, no bands",
      active["rule_version"] == "v2.0.0" and "solutionArchitectScopeLabels" in active["params"]["staffing"] and "bands" not in active["params"]["ratioRoles"])
frozen_rev = made["Release synthetic: revised"]["revision_id"]
RUN_SQL = """SELECT cr.*, to_jsonb(res.*) AS result FROM estimate.calculation_run cr LEFT JOIN estimate.calculation_result res USING (run_id)
              WHERE cr.revision_id = %s ORDER BY cr.run_at"""
frozen_before = digest(conn, RUN_SQL, (frozen_rev,))
archived_before = digest(conn, RUN_SQL, (made["Release synthetic: archived"]["revision_id"],))

with TestClient(create_app()) as c:
    print("== 2. before the new rule set is published: everything loads, nothing is calculated")
    for name, v in made.items():
        r = c.get(f"/api/revisions/{v.get('revision_2', v['revision_id'])}", headers=owner(name))
        check(f"the revision of '{name}' loads", r.status_code == 200, str(r.status_code))
    worked = made["Release synthetic: worked"]
    payload = c.get(f"/api/revisions/{worked['revision_id']}", headers=owner("Release synthetic: worked")).json()
    w = payload["full_estimate_withdrawn"] or {}
    check("the window: an open estimate calculated by release 2.0.0 shows no full estimate, and says it was calculated under earlier rules",
          payload["full_estimate"] is None and w.get("code") == "RULES_SUPERSEDED" and "v2.0.0" in w.get("text", ""), str(w)[:200])
    mine = c.get("/api/estimates", headers=owner("Release synthetic: worked")).json()["estimates"]
    check("the window: My Estimates shows no price for the open estimates",
          len(mine) > 1 and all(e["price"] is None and (e["full_estimate_withdrawn"] or "never calculated" in e["estimate_name"]) for e in mine), str([(e["estimate_name"], e["price"]) for e in mine]))
    revised = made["Release synthetic: revised"]
    frozen = c.get(f"/api/revisions/{revised['revision_id']}", headers=owner("Release synthetic: revised")).json()
    check("the window: the superseded revision still shows the figures it was calculated on",
          frozen["status"] == "SUPERSEDED" and frozen["full_estimate"] is not None and frozen["full_estimate"]["rule_version"] == "v2.0.0")
    x = c.post(f"/api/revisions/{worked['revision_id']}/export", headers=owner("Release synthetic: worked"))
    check("the window: an export is still produced (the saved lines)", x.status_code == 201, f"{x.status_code} {x.text[:120]}")
    check("My Estimates loads", c.get("/api/estimates", headers=owner("Release synthetic: worked")).status_code == 200)
    console = c.get("/api/admin/estimating/rules", headers=ADMIN)
    check("the Admin Console shows the active rule set as published", console.status_code == 200 and console.json()["active"]["rule_version"] == "v2.0.0")
    r = c.post(f"/api/revisions/{worked['revision_id']}/calculate", headers={**owner("Release synthetic: worked"), **J},
               json={"complexity": "Medium", "risk": "Medium", "new_logo": False, "location": "Onshore"})
    check("Calculate is refused with RULES_NEED_PUBLISHING and says what to do",
          r.status_code == 409 and r.json()["detail"]["code"] == "RULES_NEED_PUBLISHING" and "Admin Console" in r.json()["detail"]["rule"]
          and "ratioRoles.bands" in r.json()["detail"]["rule"] and "staffing.solutionArchitectScopeLabels" in r.json()["detail"]["rule"], r.text[:300])
    try:
        conn.execute("BEGIN")
        recalculate_open(conn, reason="REPAIR")
        check("the recalculation command is refused the same way", False)
    except HTTPException as e:
        check("the recalculation command is refused the same way", e.status_code == 409 and e.detail["code"] == "RULES_NEED_PUBLISHING")
    finally:
        conn.execute("ROLLBACK")
    check("nothing was written by the refusals", conn.execute("SELECT count(*) AS n FROM estimate.calculation_run").fetchone()["n"] == 7)

    print("== 3. the Administrator publishes the new rule set in the Admin Console (Estimating, Rules)")
    r = c.post("/api/admin/estimating/rules/draft", headers={**ADMIN, **J})
    draft = r.json()["draft"] if r.status_code == 201 else {}
    check("Edit as draft makes a draft from v2.0.0", r.status_code == 201, r.text[:200])
    check("the draft does not carry the Solution Architect scope labels", "solutionArchitectScopeLabels" not in draft["params"]["staffing"])
    check("the draft says the one thing it lacks: the weekly values of the shared roles", {f["path"] for f in draft["failures"]} == {"ratioRoles.bands"},
          str(draft["failures"])[:200])
    r = c.post("/api/admin/estimating/rules/draft/publish", headers={**ADMIN, **J}, json={"change_note": "release 2.1.0"})
    check("it cannot be published before they are given", r.status_code == 422 and r.json()["detail"]["code"] == "RULES_INVALID")
    params = json.loads(json.dumps(draft["params"]))
    params["ratioRoles"]["bands"] = BANDS
    r = c.put("/api/admin/estimating/rules/draft", headers={**ADMIN, **J}, json={"params": params})
    check(f"the weekly values {BANDS} are saved in the draft, which is now valid", r.status_code == 200 and r.json()["draft"]["failures"] == [], r.text[:200])
    r = c.post("/api/admin/estimating/rules/draft/impact", headers={**ADMIN, **J})
    impact = r.json() if r.status_code == 200 else {}
    check("the impact preview lists what a publish will do and writes nothing", r.status_code == 200
          and conn.execute("SELECT count(*) AS n FROM estimate.calculation_run").fetchone()["n"] == 7, r.text[:200])
    print("      preview:", json.dumps({k: impact.get(k) for k in ("recalculated", "skipped_gates") if k in impact}))
    r = c.post("/api/admin/estimating/rules/draft/publish", headers={**ADMIN, **J},
               json={"change_note": "Release 2.1.0: the shared roles follow the weekly build load, rounded to 10, 20 or 40; Solution Architect scope labels removed (PLAN §52, §53)."})
    published = r.json() if r.status_code == 200 else {}
    check("Publish succeeds", r.status_code == 200, r.text[:300])
    print("      publish:", json.dumps({"version": published.get("version"), "previous": published.get("previous"), "recalculated": published.get("recalculated"),
                                        "skipped_gates": published.get("skipped_gates"),
                                        "gate_failures": [(g["estimate_name"], g["failing"]) for g in published.get("gate_failures", [])]}))
    check("the new version is v2.1.0, made from v2.0.0", (published.get("version"), published.get("previous")) == ("v2.1.0", "v2.0.0"))
    # open with a run and lines: worked, architect lines, adjusted, revised (revision 2), no build hours. The last cannot be priced.
    check("4 open revisions were recalculated and the one with no build hours was listed, not priced",
          published.get("recalculated") == 4 and published.get("skipped_gates") == 1
          and [(g["estimate_name"], g["failing"]) for g in published.get("gate_failures", [])] == [("Release synthetic: no build hours", ["G4"])])

    print("== 4. after the publish")
    check("v2.0.0 is exactly as it was published, and no longer active",
          old_rules == digest(conn, "SELECT rule_version, params, state, published_at, change_note, source_sha256 FROM estimate.calculation_rule_version WHERE rule_version = 'v2.0.0'")
          and conn.execute("SELECT is_active FROM estimate.calculation_rule_version WHERE rule_version = 'v2.0.0'").fetchone()["is_active"] is False)
    new = conn.execute("SELECT rule_version, params, publish_summary FROM estimate.calculation_rule_version WHERE is_active").fetchone()
    check("the active rule set carries the weekly values and no Solution Architect scope labels, and keeps its publish summary",
          new["params"]["ratioRoles"]["bands"] == BANDS and "solutionArchitectScopeLabels" not in new["params"]["staffing"] and new["publish_summary"] is not None)
    for name in ("Release synthetic: worked", "Release synthetic: architect lines", "Release synthetic: adjusted", "Release synthetic: revised"):
        rev = made[name].get("revision_2", made[name]["revision_id"])
        p = c.get(f"/api/revisions/{rev}", headers=owner(name)).json()
        fe = p["full_estimate"]
        last = conn.execute("SELECT rule_version, triggered_by FROM estimate.calculation_run WHERE revision_id = %s ORDER BY run_at DESC LIMIT 1", (rev,)).fetchone()
        check(f"'{name}' has a full estimate on v2.1.0, made by the publish, with its description and its 13 checks",
              fe is not None and fe["rule_version"] == "v2.1.0" and (last["rule_version"], last["triggered_by"]) == ("v2.1.0", "RULE_PUBLISH")
              and len(fe["description"]) > 0 and len(p["checks"]) == 13 and p["calculation_stale"] is False)
        shared = {x["row_key"]: set(w for w in x["weekly_hours"] if w) for x in fe["rows"] if x["row_key"] in ("pm", "ba") or x["row_key"].startswith("sa|")}
        check(f"  its shared roles are on {BANDS} hours a week", all(v <= set(BANDS) for v in shared.values()), str(shared))
    p = c.get(f"/api/revisions/{made['Release synthetic: architect lines']['revision_id']}", headers=owner("Release synthetic: architect lines")).json()
    excluded = [l["line_no"] for l in p["full_estimate"]["lines"] if l["route"] == "excluded"]
    check("the two Solution Architect scope lines are in no calculation, and the first check says so",
          excluded == [2, 3] and p["checks"][0]["code"] == "UNMAPPED_ROLE" and p["checks"][0]["ok"] is False
          and "408 hours of scope are not in the estimate" in p["checks"][0]["text"], p["checks"][0]["text"][:120])
    sa = [x for x in p["full_estimate"]["rows"] if x["row_key"].startswith("sa|")]
    check("its one Solution Architect row is the share of the build", [(x["row_key"], x["row_type"]) for x in sa] == [("sa|Marketing Cloud", "Share of build hours")])
    check("the superseded revision's run is byte for byte what it was", frozen_before == digest(conn, RUN_SQL, (frozen_rev,)))
    check("the archived estimate's run is byte for byte what it was", archived_before == digest(conn, RUN_SQL, (made["Release synthetic: archived"]["revision_id"],)))
    nb = made["Release synthetic: no build hours"]
    p = c.get(f"/api/revisions/{nb['revision_id']}", headers=owner("Release synthetic: no build hours")).json()
    check("the estimate with no build hours shows no full estimate and says why (gate G4); its earlier run is kept",
          p["full_estimate"] is None and p["full_estimate_withdrawn"] is not None and [g["id"] for g in p["gates"] if not g["ok"] and g["id"] != "G5"] == ["G4"]
          and conn.execute("SELECT count(*) AS n FROM estimate.calculation_run WHERE revision_id = %s", (nb["revision_id"],)).fetchone()["n"] == 1)
    never = made["Release synthetic: never calculated"]
    check("the estimate never calculated still has no run",
          conn.execute("SELECT count(*) AS n FROM estimate.calculation_run WHERE revision_id = %s", (never["revision_id"],)).fetchone()["n"] == 0)
    check("every run release 2.0.0 made is still stored (7), with 4 new ones", conn.execute(
        "SELECT count(*) FILTER (WHERE rule_version = 'v2.0.0') AS old, count(*) FILTER (WHERE rule_version = 'v2.1.0') AS new FROM estimate.calculation_run").fetchone()
          == {"old": 7, "new": 4})
    audit = conn.execute("SELECT count(*) AS n FROM audit.audit_event WHERE action = 'RECALCULATE_ON_PUBLISH'").fetchone()["n"]
    check("one RECALCULATE_ON_PUBLISH audit row a recalculated revision, and one PUBLISH_RULES", audit == 4
          and conn.execute("SELECT count(*) AS n FROM audit.audit_event WHERE action = 'PUBLISH_RULES'").fetchone()["n"] == 1, str(audit))
    r = c.post(f"/api/revisions/{worked['revision_id']}/calculate", headers={**owner("Release synthetic: worked"), **J},
               json={"complexity": "Medium", "risk": "Medium", "new_logo": False, "location": "Onshore"})
    check("Calculate works again for an estimator", r.status_code == 200, r.text[:200])
    # migration 0028 (PLAN.md §53.9 answer 12): on the upgraded database a library line's role is chosen on the estimate
    arch = made["Release synthetic: architect lines"]
    p = c.get(f"/api/revisions/{arch['revision_id']}", headers=owner("Release synthetic: architect lines")).json()
    lib = next(l for l in p["lines"] if l["line_kind"] == "GSIM")
    library_before = conn.execute("SELECT md5(string_agg(t::text, '|' ORDER BY si_id)) AS h FROM gsim.scope_item t").fetchone()["h"]
    r = c.patch(f"/api/lines/{lib['line_id']}", headers={**owner("Release synthetic: architect lines"), **J}, json={"role": "Developer"})
    check("migration 0028: a library line of an estimate made by release 2.0.0 takes the role Developer on the estimate",
          r.status_code == 200 and r.json()["chosen_role"] == "Developer" and r.json()["snap_role"] == "Solution Architect", r.text[:200])
    r = c.post(f"/api/revisions/{arch['revision_id']}/calculate", headers={**owner("Release synthetic: architect lines"), **J},
               json={"complexity": "Medium", "risk": "Medium", "new_logo": False, "location": "Onshore"})
    fe = r.json()["full_estimate"] if r.status_code == 200 else {}
    routed = {l["line_no"]: l["route"] for l in fe.get("lines", [])}
    check("  and its hours enter the Marketing Cloud build lane, while the custom Solution Architect line stays excluded",
          routed.get(lib["line_no"]) == "lane:Marketing Cloud|developer" and routed.get(2) == "excluded", str(routed))
    check("  and the library is unchanged", library_before == conn.execute(
        "SELECT md5(string_agg(t::text, '|' ORDER BY si_id)) AS h FROM gsim.scope_item t").fetchone()["h"])
    x = c.post(f"/api/revisions/{worked['revision_id']}/export", headers=owner("Release synthetic: worked"))
    check("the export of a recalculated estimate is produced", x.status_code in (200, 201), f"{x.status_code} {x.text[:120]}")

print("== 5. the recalculation command finds nothing left to do")
conn.execute("BEGIN")
conn.execute("SET LOCAL ROLE estimator_app")
again = recalculate_open(conn, reason="REPAIR", only_outdated=True)
conn.execute("ROLLBACK")
print("      ", json.dumps({k: again[k] for k in ("recalculated", "skipped_gates", "estimates_with_a_full_run", "estimates_expected", "complete")}))
check("--reason REPAIR --only-outdated recalculates 0 revisions and lists the one a gate holds", again["recalculated"] == 0 and again["skipped_gates"] == 1)

print(f"\n{'ALL CHECKS PASSED' if not failed else str(len(failed)) + ' CHECK(S) FAILED'}")
sys.exit(1 if failed else 0)
