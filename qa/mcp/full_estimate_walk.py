"""Can the connector build a full estimate? Drives the running server's /mcp endpoint with JSON-RPC
exactly as a connector does (initialize, tools/list, tools/call), with an access token minted by
the application's own token code for two people: an estimator with no role and an Administrator.

    ESTIMATOR_ENV=local ESTIMATOR_SESSION_SECRET=<s> uvicorn app.main:app --app-dir backend --port 8766 &
    ESTIMATOR_ENV=local ESTIMATOR_SESSION_SECRET=<s> python qa/mcp/full_estimate_walk.py http://127.0.0.1:8766

It builds the workbook's LT-01 deal through the connector, calculates it, and checks the result
against the golden expected figures (handoff_v2/tests/v2_golden_expected.json, G-LT01) and against
the REST API's own payload; then Try changes, visibility, and the refusals a connector must see.
Writes to the database (rebuild with make db-gate afterwards) and prints one line per check."""
import json, os, sys, uuid
from decimal import Decimal as D
from pathlib import Path
import httpx
import psycopg

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(REPO, "backend"))
from app.mcp import tokens  # noqa: E402

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8766"
GOLDEN = json.load(open(os.path.join(REPO, "handoff_v2", "tests", "v2_golden_expected.json")))["G-LT01"]
CASES = {c["id"]: c for c in json.load(open(os.path.join(REPO, "handoff_v2", "tests", "v2_golden_cases.json")))}
ESTIMATOR, ADMIN = "mcp.walk.estimator@zennify.com", "mcp.walk.admin@zennify.com"
results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok)))
    print(("ok   " if ok else "FAIL ") + name + ("" if ok or not detail else f"  -- {str(detail)[:300]}"))


class Connector:
    def __init__(self, email):
        self.token = tokens.mint(tokens.ACCESS, {"email": email, "client_id": "walk"}, tokens.ACCESS_TTL)
        self.http = httpx.Client(base_url=BASE, timeout=60, headers={"Authorization": f"Bearer {self.token}"})
        self.n = 0

    def rpc(self, method, params=None):
        self.n += 1
        r = self.http.post("/mcp", json={"jsonrpc": "2.0", "id": self.n, "method": method, "params": params or {}})
        r.raise_for_status()
        return r.json()

    def call(self, tool, **args):
        out = self.rpc("tools/call", {"name": tool, "arguments": args})["result"]
        body = out.get("structuredContent")
        if body is None:
            text = "".join(c.get("text", "") for c in out.get("content", []))
            try:
                body = json.loads(text)
            except ValueError:
                body = {"text": text}
        return out.get("isError", False), body


def main():
    est = Connector(ESTIMATOR)
    init = est.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "walk", "version": "1"}})["result"]
    instr = init.get("instructions", "")
    check("initialize: the instructions describe version 2 (no 'HOURS ONLY')", "HOURS ONLY" not in instr and "full estimate" in instr.lower(), instr[:200])
    listed = {t["name"]: t for t in est.rpc("tools/list")["result"]["tools"]}
    s = listed["set_revision_settings"]["inputSchema"]
    check("tools/list: set_revision_settings takes the four deal settings, not size",
          set(s["required"]) >= {"revision_id", "overall_complexity", "risk_level", "new_logo", "delivery_location"} and "overall_size" not in s["properties"], s)
    for name in ("calculate_revision", "try_revision_settings", "clear_revision_lines", "get_revision", "add_custom_line"):
        check(f"tools/list: {name} is offered", name in listed)
    check("calculate_revision says it returns the full estimate", "full estimate" in listed["calculate_revision"]["description"].lower(), listed["calculate_revision"]["description"])

    err, me = est.call("whoami")
    release = (Path(__file__).resolve().parents[2] / "VERSION").read_text().strip()      # the release this checkout is
    check(f"whoami: version {release}", not err and me.get("version") == release, me)

    # the LT-01 deal: ten lines, built as custom lines (the workbook's hours on library item names)
    lt01 = CASES["G-LT01"]
    err, e = est.call("create_estimate", estimate_name="MCP walk LT-01", client_name="connector test", estimate_id=str(uuid.uuid4()))
    check("create_estimate", not err, e)
    rev = e["revisions"][0]["revision_id"] if "revisions" in e else e.get("revision_id")
    added = 0
    for ln in lt01["lines"]:
        h = ln["hours"]
        err, out = est.call("add_custom_line", revision_id=rev, template_name=f"{ln['si']} (LT-01 hours)", platform=ln["platform"], role=ln["role"],
                            level_1_hours=h, level_2_hours=h, level_3_hours=h, selected_complexity=2, quantity=1,
                            estimating_factor="Fixed Estimate", description="LT-01 workbook test deal", line_id=str(uuid.uuid4()))
        added += 0 if err else 1
        if err:
            check("add_custom_line", False, out)
            break
    check(f"add_custom_line: the {len(lt01['lines'])} LT-01 lines", added == len(lt01["lines"]))
    d = lt01["deal"]
    err, out = est.call("set_revision_settings", revision_id=rev, overall_complexity=d["complexity"], risk_level=d["risk"], new_logo=d["newLogo"], delivery_location=d["location"])
    check("set_revision_settings (four settings)", not err, out)

    # the four deal settings are chosen at Calculate (PLAN §52.5, gate G5): the first calculation carries them
    err, calc = est.call("calculate_revision", revision_id=rev, complexity=d["complexity"], risk=d["risk"], new_logo=d["newLogo"], location=d["location"])
    fe = (calc or {}).get("full_estimate") or {}
    check("calculate_revision returns a full estimate", not err and fe.get("derived"), calc)
    g = GOLDEN
    dv = fe.get("derived", {})
    check("derived equals the golden G-LT01 (size, tier, builders, sprints, build and total weeks)",
          (dv.get("size"), dv.get("role_tier"), dv.get("builders"), dv.get("sprints"), dv.get("build_weeks"), dv.get("total_weeks")) ==
          (g["derived"]["size"], g["derived"]["roleTier"], g["derived"]["builders"], g["derived"]["sprints"], g["derived"]["buildWeeks"], g["derived"]["totalWeeks"]), (dv, g["derived"]))
    check("the 8 phases equal the golden", [(p["key"], p["weeks"]) for p in fe.get("phases", [])] == [(p["key"], p["weeks"]) for p in g["phases"]], fe.get("phases"))
    rows = fe.get("rows", [])
    check(f"the {len(g['rows'])} staffing rows equal the golden (role, platform, hours, revenue)",
          [(r["staffing_role"], r["platform_scope"], D(str(r["hours"])), D(str(r["revenue"]))) for r in rows] ==
          [(r["role"], r["platform"], D(str(r["hours"])), D(str(r["revenue"]))) for r in g["rows"]], [(r["staffing_role"], r["hours"]) for r in rows][:4])
    t = fe.get("totals", {})
    check("totals equal the golden to the cent (scope, build, staffed, revenue, contingency, price)",
          (D(str(t.get("scope_hours"))), D(str(t.get("build_hours"))), D(str(t.get("staffed_hours"))), D(str(t.get("revenue"))), D(str(t.get("contingency"))), D(str(t.get("revenue_with_contingency")))) ==
          tuple(D(str(g["totals"][k])) for k in ("scopeHours", "buildHours", "staffedHours", "revenue", "contingency", "revenueWithContingency")), (t, g["totals"]))
    blob = json.dumps(calc)
    check("the estimator's result carries no cost or cost rate, and both margins (PLAN §52.7)",
          "cost_rate" not in blob and '"cost"' not in blob and "margin_before_contingency" in blob and '"margin"' in blob)
    check("line traces: every line routed, staffed hours sum to the total",
          len(fe.get("lines", [])) == len(lt01["lines"]) and sum(D(str(l["staffed_hours"])) for l in fe["lines"]) == D(str(t["staffed_hours"])))

    err, got = est.call("get_revision", revision_id=rev)
    check("get_revision carries the stored full estimate, rules in force and not outdated",
          not err and got.get("full_estimate", {}).get("totals", {}).get("revenue_with_contingency") == t.get("revenue_with_contingency")
          and got.get("rules_in_force", {}).get("rule_version") == "v2.0.0" and got.get("rules_outdated") is False, {k: got.get(k) for k in ("rules_in_force", "rules_outdated")})
    rest = est.http.get(f"/api/revisions/{rev}", headers={"X-Dev-User": ESTIMATOR}).json()
    check("the connector's full estimate equals the REST API's for the same revision", rest.get("full_estimate") == got.get("full_estimate"))

    err, tried = est.call("try_revision_settings", revision_id=rev, risk="High")     # only the setting to vary
    tt = (tried or {}).get("tried", {}).get("totals", {})
    check("try_revision_settings (risk High) prices 10 % contingency and writes nothing",
          not err and D(str(tt.get("contingency_pct", -1))) == D("0.1") and D(str(tt.get("revenue_with_contingency"))) == (D(str(t["revenue"])) * D("1.1")).quantize(D("0.01")), tried)
    _, again = est.call("get_revision", revision_id=rev)
    check("…and the stored estimate is unchanged after the try", again.get("full_estimate") == got.get("full_estimate"))

    err, out = est.call("set_revision_settings", revision_id=rev, overall_complexity="Medium", risk_level="Medium", new_logo=False, delivery_location="Onshore", overall_size="Large")
    check("a connector that sends overall_size is refused (size is derived)", err, out)

    # the Administrator role, granted as infra/scripts/grant_roles.sh grants it
    with psycopg.connect(os.environ.get("ESTIMATOR_QA_DB", "host=localhost port=5432 dbname=estimator user=postgres password=pg"), autocommit=True) as db:
        db.execute("INSERT INTO auth.app_user (user_id, email) VALUES (%s, %s) ON CONFLICT DO NOTHING", (ADMIN, ADMIN))
        db.execute("INSERT INTO auth.user_role (user_id, role_code, granted_by) VALUES (%s, 'ADMIN', 'walk') ON CONFLICT DO NOTHING", (ADMIN,))
    adm = Connector(ADMIN)
    err, other = adm.call("get_revision", revision_id=rev)
    check("another person (an Administrator) cannot read the estimator's revision through the connector", err, other)
    err, e2 = adm.call("create_estimate", estimate_name="MCP walk admin", estimate_id=str(uuid.uuid4()))
    rev2 = e2["revisions"][0]["revision_id"] if "revisions" in e2 else e2.get("revision_id")
    err, items = adm.call("search_scope_items", platform="Financial Services Cloud", limit=3)
    sis = [i["si_id"] for i in (items.get("items") or items.get("results") or [])][:3]
    for si in sis:
        adm.call("add_line", revision_id=rev2, si_id=si, line_id=str(uuid.uuid4()))
    adm.call("set_revision_settings", revision_id=rev2, overall_complexity="Medium", risk_level="Medium", new_logo=False, delivery_location="Onshore")
    err, c2 = adm.call("calculate_revision", revision_id=rev2, complexity="Medium", risk="Medium", new_logo=False, location="Onshore")
    t2 = (c2 or {}).get("full_estimate", {}).get("totals", {})
    check("an Administrator's full estimate from library items carries cost and both margins", not err and "cost" in t2 and "margin_before_contingency" in t2 and len(sis) == 3, t2)
    err, cl = adm.call("clear_revision_lines", revision_id=rev2)
    check("clear_revision_lines without confirm is refused", err, cl)
    err, cl = adm.call("clear_revision_lines", revision_id=rev2, confirm=True)
    check("clear_revision_lines empties the revision", not err and (cl.get("removed") or cl.get("lines_removed") or 0) == 3, cl)

    bad = sum(1 for _, ok in results if not ok)
    print(f"\n{len(results) - bad} of {len(results)} checks pass")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
