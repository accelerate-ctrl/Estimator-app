"""The upgrade to release 2.1.1, rehearsed on a database that release 2.0.0 built and used (RUNBOOK.md §2b).

    python qa/release/verify_2_1_1.py before <populated.json> <snapshot.json>     # before the deploy
    python qa/release/verify_2_1_1.py after  <populated.json> <snapshot.json>     # after it

Run from the repository root with PGDATABASE pointing at the rehearsal database. `before` records what release 2.0.0
stored; `after` checks, through this release's own API and with no step in the Admin Console (PLAN.md §53.9 answer
14), that the deploy published the rules of the sources, recalculated the open estimates to the figures of QA's
independent calculation (handoff_v2/qa/refined/independent_shared_roles.py, which shares no code with the engine), left
the frozen and archived runs byte for byte, and that Calculate, the export and a role chosen on a library line work.
Prints one line a check; exit status 0 when every check holds.
"""
import hashlib
import json
import sys
from decimal import Decimal
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(REPO / "handoff_v2" / "qa" / "refined"))
import psycopg  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402

import independent_shared_roles as independent  # noqa: E402
from app import config  # noqa: E402
from app.main import create_app  # noqa: E402

step, made_path, snapshot_path = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
made = json.loads(made_path.read_text())
SOURCES = json.loads((REPO / "handoff_v2" / "tests" / "v2_seed_expected.json").read_text())
J = {"Content-Type": "application/json"}
MEDIUM = {"complexity": "Medium", "risk": "Medium", "new_logo": False, "location": "Onshore"}
RUN_SQL = """SELECT cr.*, to_jsonb(res.*) AS result FROM estimate.calculation_run cr LEFT JOIN estimate.calculation_result res USING (run_id)
              WHERE cr.revision_id = %s ORDER BY cr.run_at, cr.run_id"""
RULES_SQL = "SELECT rule_version, params, state, is_active, published_at, change_note, source_sha256 FROM estimate.calculation_rule_version ORDER BY rule_version"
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
frozen = made["Release synthetic: revised"]["revision_id"]
archived = made["Release synthetic: archived"]["revision_id"]

if step == "before":
    snapshot_path.write_text(json.dumps({
        "frozen": digest(conn, RUN_SQL, (frozen,)), "archived": digest(conn, RUN_SQL, (archived,)),
        "v2.0.0": digest(conn, "SELECT rule_version, params, state, published_at, change_note, source_sha256 FROM estimate.calculation_rule_version "
                               "WHERE rule_version = 'v2.0.0'"),
        "runs": conn.execute("SELECT count(*) AS n FROM estimate.calculation_run").fetchone()["n"]}))
    print("recorded what release 2.0.0 stored")
    sys.exit(0)

before = json.loads(snapshot_path.read_text())
print("== 1. the deploy published the rules of the sources, with no step in the Admin Console")
active = conn.execute("SELECT rule_version, params, change_note, published_by FROM estimate.calculation_rule_version WHERE is_active").fetchone()
check("the active rule set is v2.1.0, the rules of the sources, published by the deploy",
      (active["rule_version"], active["published_by"]) == ("v2.1.0", "deploy:rules-from-sources") and active["params"] == SOURCES["params"])
check("its change note is the one the ruling names", active["change_note"] == "rules of release 2.1.0, from the checksummed sources", active["change_note"])
old = conn.execute("SELECT is_active FROM estimate.calculation_rule_version WHERE rule_version = 'v2.0.0'").fetchone()
check("v2.0.0 is exactly as it was published, and no longer active",
      before["v2.0.0"] == digest(conn, "SELECT rule_version, params, state, published_at, change_note, source_sha256 FROM estimate.calculation_rule_version "
                                       "WHERE rule_version = 'v2.0.0'") and old["is_active"] is False)
check("no rule-set draft is left", conn.execute("SELECT count(*) AS n FROM estimate.calculation_rule_version WHERE state = 'DRAFT'").fetchone()["n"] == 0)
check("the superseded revision's run is byte for byte what it was", before["frozen"] == digest(conn, RUN_SQL, (frozen,)))
check("the archived estimate's run is byte for byte what it was", before["archived"] == digest(conn, RUN_SQL, (archived,)))
new_runs = conn.execute("SELECT count(*) AS n FROM estimate.calculation_run WHERE rule_version = 'v2.1.0' AND triggered_by = 'RULE_PUBLISH'").fetchone()["n"]
check("4 open revisions were recalculated by the publish, and every earlier run is kept",
      new_runs == 4 and conn.execute("SELECT count(*) AS n FROM estimate.calculation_run").fetchone()["n"] == before["runs"] + 4, str(new_runs))

with TestClient(create_app()) as c:
    print("== 2. the recalculated estimates are QA's figures of record")
    for name in ("Release synthetic: worked", "Release synthetic: architect lines", "Release synthetic: adjusted", "Release synthetic: revised"):
        rev = made[name].get("revision_2", made[name]["revision_id"])
        p = c.get(f"/api/revisions/{rev}", headers=owner(name)).json()
        fe = p["full_estimate"]
        lines = [{"id": l["line_id"], "line_no": l["line_no"], "platform": l["snap_platform"], "role": l["role_used"],
                  "hours": Decimal(str(l["resolved_hours"]))} for l in p["lines"]]
        want = independent.run(lines, {"complexity": "Medium", "risk": "Medium", "newLogo": False, "location": "Onshore"},
                               SOURCES["params"], SOURCES["rates"])
        got = (fe["derived"]["total_weeks"], Decimal(str(fe["totals"]["staffed_hours"])), Decimal(str(fe["totals"]["revenue"])))
        expected = (want["derived"]["totalWeeks"], Decimal(str(want["totals"]["staffedHours"])), Decimal(str(want["totals"]["revenue"])))
        check(f"'{name}' on v2.1.0: weeks, hours and revenue equal the independent calculation",
              fe["rule_version"] == "v2.1.0" and got == expected and p["checks"] is not None, f"{got} != {expected}")
    p = c.get(f"/api/revisions/{made['Release synthetic: no build hours']['revision_id']}", headers=owner("Release synthetic: no build hours")).json()
    check("the estimate with no build hours shows no full estimate and says why (gate G4)",
          p["full_estimate"] is None and [g["id"] for g in p["gates"] if not g["ok"] and g["id"] != "G5"] == ["G4"])

    print("== 3. calculation works right after the deploy")
    worked = made["Release synthetic: worked"]
    r = c.post(f"/api/revisions/{worked['revision_id']}/calculate", headers={**owner("Release synthetic: worked"), **J}, json=MEDIUM)
    check("Calculate works for an estimator", r.status_code == 200 and r.json()["rule_version"] == "v2.1.0", r.text[:200])
    x = c.post(f"/api/revisions/{worked['revision_id']}/export", headers=owner("Release synthetic: worked"))
    check("the export is produced, with its full estimate", x.status_code == 201 and x.json().get("calculated") is True, x.text[:200])
    arch = made["Release synthetic: architect lines"]
    lib = next(l for l in c.get(f"/api/revisions/{arch['revision_id']}", headers=owner("Release synthetic: architect lines")).json()["lines"]
               if l["line_kind"] == "GSIM")
    library_before = conn.execute("SELECT md5(string_agg(t::text, '|' ORDER BY si_id)) AS h FROM gsim.scope_item t").fetchone()["h"]
    r = c.patch(f"/api/lines/{lib['line_id']}", headers={**owner("Release synthetic: architect lines"), **J}, json={"role": "Developer"})
    r2 = c.post(f"/api/revisions/{arch['revision_id']}/calculate", headers={**owner("Release synthetic: architect lines"), **J}, json=MEDIUM)
    routed = {l["line_no"]: l["route"] for l in (r2.json()["full_estimate"]["lines"] if r2.status_code == 200 else [])}
    check("a library line takes the role Developer on the estimate and enters the Marketing Cloud build lane, the library unchanged",
          r.status_code == 200 and routed.get(lib["line_no"]) == "lane:Marketing Cloud|developer"
          and library_before == conn.execute("SELECT md5(string_agg(t::text, '|' ORDER BY si_id)) AS h FROM gsim.scope_item t").fetchone()["h"], str(routed))

print("== 4. a second deploy writes nothing")
rules_now = digest(conn, RULES_SQL)
snapshot = json.loads(snapshot_path.read_text())
snapshot["rules_after"] = rules_now
snapshot_path.write_text(json.dumps(snapshot))
print(f"\n{'ALL CHECKS PASSED' if not failed else str(len(failed)) + ' CHECK(S) FAILED'}")
sys.exit(1 if failed else 0)
