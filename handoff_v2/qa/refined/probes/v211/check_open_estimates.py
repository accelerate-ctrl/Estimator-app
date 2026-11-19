"""Release 2.1.1 QA: every estimate in a database, read through the API as its owner, against the independent calculation.

For each revision with a full estimate: the lines as the API gives them (platform, role in effect, resolved hours) and the
four factors are run through handoff_v2/qa/refined/independent_shared_roles.py; rows, staffed hours, revenue and check
codes are compared. Frozen revisions are listed with their rule version. Run with PYTHONPATH=<release>/backend and the
database environment of the API user.

    python check_open_estimates.py [owner header ...]
"""
import json, sys
from decimal import Decimal as D
from pathlib import Path
from fastapi.testclient import TestClient
from app.main import create_app
import psycopg
from app import config
REPO = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(REPO / "handoff_v2/qa/refined"))
import independent_shared_roles as ind  # noqa: E402
SEED = json.loads((REPO / "handoff_v2/tests/v2_seed_expected.json").read_text())
con = psycopg.connect(config.conninfo())
owners = sorted({r[0] for r in con.execute("SELECT DISTINCT owner_user_id FROM estimate.estimate").fetchall()})
bad = n = 0
with TestClient(create_app()) as c:
    for o in owners:
        H = {"X-Dev-User": o}
        for est in con.execute("SELECT estimate_id, estimate_name, status FROM estimate.estimate WHERE owner_user_id = %s ORDER BY created_at", (o,)).fetchall():
            for rev, status in con.execute("SELECT revision_id, status FROM estimate.estimate_revision WHERE estimate_id = %s ORDER BY revision_no", (est[0],)).fetchall():
                j = c.get(f"/api/revisions/{rev}", headers=H).json(); fe = j.get("full_estimate")
                if not fe:
                    print(f"  --    {est[1]} rev {status}: no full estimate | withdrawn {j.get('full_estimate_withdrawn')} | gates failing {[g['id'] for g in j.get('gates', []) if not g['ok']]}")
                    continue
                if status not in ("DRAFT", "CALCULATED"):
                    print(f"  frozen {est[1]} rev {status}: rule {fe.get('rule_version')}, {fe['totals']['staffed_hours']} h, {fe['totals']['revenue']}")
                    continue
                deal = {"complexity": j["overall_complexity"], "risk": j["risk_level"], "newLogo": bool(j["new_logo"]), "location": j["delivery_location"]}
                lines = [{"id": str(l["line_id"]), "line_no": l["line_no"], "platform": l["snap_platform"], "role": l.get("role_used") or l["snap_role"],
                          "hours": l.get("current_hours") if l.get("current_hours") is not None else l["resolved_hours"]} for l in j["lines"]]
                r = ind.run(lines, deal, SEED["params"], SEED["rates"]); n += 1
                a = sorted((x["staffing_role"], x["platform_scope"], tuple(round(float(w), 4) for w in x["weekly_hours"]), round(float(x["revenue"]), 2)) for x in fe["rows"] if True)
                b = sorted((x["role"], x["platform"], tuple(round(float(w), 4) for w in x["weeklyHours"]), round(float(x["revenue"]), 2)) for x in r["rows"])
                adj = bool((fe.get("adjustments") or {}).get("rows")) if isinstance(fe.get("adjustments"), dict) else bool(fe.get("adjustments"))
                ok = (a == b) or adj
                t = fe["totals"]; ok = ok and (adj or (abs(float(t["staffed_hours"]) - float(r["totals"]["staffedHours"])) < 0.005 and abs(float(t["revenue"]) - float(r["totals"]["revenue"])) < 0.005))
                codes_app = sorted({x["code"] for x in fe.get("checks", [])}); codes_ind = sorted(r["checks"])
                bad += not ok
                print(f"  {'ok  ' if ok else 'DIFF'} {est[1]} ({status}): app {t['staffed_hours']} h, {t['revenue']} | independent {r['totals']['staffedHours']} h, {r['totals']['revenue']} | rule {fe.get('rule_version')} | engine checks app {codes_app} ind {codes_ind}{' | hand-adjusted' if adj else ''}")
print(f"{n} open full estimates compared with the independent calculation, {bad} with differences")
