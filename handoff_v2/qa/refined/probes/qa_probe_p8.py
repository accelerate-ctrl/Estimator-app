import json, re, os
from decimal import Decimal as D
import pytest
from conftest import TESTER, grant, make_estimate
from refined_estimates import PLATFORM, add_line, adjust, calculate, worked_estimate, rows_by_key
from test_v2_api import MARGIN_VIEWER, margin_viewer  # noqa
OUTDIR = os.environ["QA_OUT"]
def say(*a): print("\nQA>", *a)
CASES = {
 "1 one lane Low": ({"complexity": "Low", "risk": "Low", "new_logo": False, "location": "Onshore"}, [("Data Cloud", "Consultant", 140)]),
 "2 workbook example": ({"complexity": "Medium", "risk": "Low", "new_logo": False, "location": "Onshore"}, [(PLATFORM, "Developer", 320), (PLATFORM, "Consultant", 160)]),
 "3 two builders": ({"complexity": "Medium", "risk": "Low", "new_logo": False, "location": "Onshore"}, [("Data Cloud", "Developer", 360)]),
 "4 three platforms MuleSoft": ({"complexity": "Medium", "risk": "High", "new_logo": True, "location": "Nearshore"}, [(PLATFORM, "Developer", 200), (PLATFORM, "Consultant", 100), ("Experience Cloud", "Consultant", 60), ("MuleSoft", "Developer", 90), ("Change Management", "Change Management Consultant", 28), ("Data Migration", "Data Architect", 80)]),
 "5 D12": ({"complexity": "Medium", "risk": "Low", "new_logo": False, "location": "Onshore"}, [("Marketing Cloud", "Developer", 960), ("Marketing Cloud", "Solution Architect", 375), ("Data Cloud", "Architect", 100)]),
 "5b D12 scoped wins": ({"complexity": "Medium", "risk": "Medium", "new_logo": False, "location": "Onshore"}, [("Marketing Cloud", "Developer", 160), ("Marketing Cloud", "Solution Architect", 400)]),
 "7 High new logo three builders held": ({"complexity": "High", "risk": "High", "new_logo": True, "location": "Offshore"}, [("Agentforce", "Developer", 1440), ("Data Cloud", "Developer", 1440)]),
}
def numbers(node, out=None):
    out = set() if out is None else out
    if isinstance(node, dict):
        for k, v in node.items():
            if k in ("cost", "cost_rate", "margin", "margin_before_contingency", "description", "run_id", "line_id", "driver_line_ids", "lines", "explanations"): continue
            numbers(v, out)
    elif isinstance(node, list):
        for v in node: numbers(v, out)
    elif isinstance(node, bool): pass
    elif isinstance(node, (int, float)): out.add(D(str(node)).normalize())
    elif isinstance(node, str):
        try: out.add(D(node).normalize())
        except Exception: pass
    return out
NUM = re.compile(r"(?<![A-Za-z§])\d[\d,]*(?:\.\d+)?")
def text_of(entry): return " ".join([entry["title"], str(entry["value"]), entry["text"]] + list(entry.get("notes") or []) + [f"{a}: {b}" for a, b in entry.get("working") or []])
def check(fe, label):
    have = numbers({k: v for k, v in fe.items() if k != "description"})
    pct = {(x * 100).normalize() for x in have if abs(x) <= 2}
    probs = []
    roles = {r["staffing_role"] for r in fe["rows"]} | {(a or {}).get("staffing_role") for a in ((fe.get("adjustments") or {}).get("rows") or {}).values()}
    known_roles = ("Principal Consultant", "Technical Director", "Project Manager", "Business Analyst Consultant", "Solution Architect", "Offshore QA Engineer", "Data Architect", "Change Management Consultant", "Nearshore Developer", "Nearshore Config Specialist", "Offshore Developer")
    plats = {r["platform_scope"].replace(" (additional)", "") for r in fe["rows"]} | {l["normalized_platform"] for l in fe["lines"]}
    known_plats = ("Agentforce", "Data Cloud", "Experience Cloud", "Financial Services Cloud", "Marketing Cloud Next", "Marketing Cloud", "MuleSoft", "Salesforce Personalization", "Data Migration", "Change Management")
    for e in fe["description"]:
        t = text_of(e)
        for m in NUM.findall(t):
            v = D(m.replace(",", "")).normalize()
            if v not in have and v not in pct: probs.append((e["key"], "number", m))
        for r in known_roles:
            if r in t and r not in roles: probs.append((e["key"], "role", r))
        for p in known_plats:
            if p in t.replace("Marketing Cloud Next", "MCN") and p not in plats and not (p == "Change Management" and "Change Management Consultant" in t): probs.append((e["key"], "platform", p))
        for w in ("cost", "margin", "rate card"):
            if w in t.lower(): probs.append((e["key"], "word", w))
    return probs

def dump(name, fe):
    with open(os.path.join(OUTDIR, "desc_" + re.sub(r"\W+", "_", name) + ".txt"), "w") as f:
        d = fe["derived"]; t = fe["totals"]
        f.write(f"CASE {name}: {d} | staffed {t['staffed_hours']} revenue {t['revenue']} with contingency {t['revenue_with_contingency']} pct {t['contingency_pct']} tick {fe['include_contingency']}\n")
        f.write("rows: " + "; ".join(f"{r['row_key']} {r['staffing_role']} {r['hours']}h [{min(i+1 for i,w in enumerate(r['weekly_hours']) if w)}..{max(i+1 for i,w in enumerate(r['weekly_hours']) if w)}] first {next(w for w in r['weekly_hours'] if w)}" for r in fe["rows"]) + "\n")
        f.write("phases: " + "; ".join(f"{p['key']} {p['weeks']}w {p['start_week']}-{p['end_week']}" for p in fe["phases"]) + "\n\n")
        for e in fe["description"]:
            f.write(f"[{e['group']}] {e['key']} | {e['title']} | VALUE: {e['value']}\n  TEXT: {e['text']}\n")
            for n in e.get("notes") or []: f.write(f"  NOTE: {n}\n")
            for a, b in e.get("working") or []: f.write(f"  {a}: {b}\n")
            f.write(f"  covers: {e.get('covers')}\n\n")

def test_descriptions(client, conn, writer, margin_viewer):
    allp = {}
    for name, (settings, lines) in CASES.items():
        est, rev = make_estimate(client, name=name)
        for i, (p, role, h) in enumerate(lines): add_line(client, rev, f"Synthetic item {i+1}", role, h, platform=p)
        r = calculate(client, rev, settings=settings); assert r.status_code == 200, r.text
        fe = r.json()["full_estimate"]; dump(name, fe); allp[name] = check(fe, name)
        covered = {c for e in fe["description"] for c in (e.get("covers") or [])}
        fr = fe["fact_record"]; need = {x["key"] for x in fr["derived"]} | {x["key"] for x in fr["rows"]}
        say(name, "| entries", len(fe["description"]), "| fact entries not covered:", sorted(need - covered), "| covers naming nothing in the record:", sorted(covered - need), "| checker problems:", allp[name][:8])
        again = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["full_estimate"]["description"]
        say("   stored description equals the calculate response's:", again == fe["description"])
    # 6 the adjusted case: library lines adjusted with and without a reason, a row zeroed, cells adjusted, ticked
    est, rev = make_estimate(client, name="6 adjusted")
    si = conn.execute("SELECT si_id, role_name, platform_name, level_2_hours FROM gsim.scope_item WHERE lifecycle_status='PUBLISHED' AND role_name IN ('Developer','Consultant') AND level_2_hours >= 16 ORDER BY si_id LIMIT 4").fetchall()
    ids = []
    for s in si:
        j = client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": s["si_id"]}).json(); ids.append(j.get("line_id") or j["lines"][-1]["line_id"])
    add_line(client, rev, "Synthetic development work", "Developer", 320)
    lib = sum(float(s["level_2_hours"]) for s in si)
    client.patch(f"/api/lines/{ids[0]}", headers=TESTER, json={"adjusted_hours": float(si[0]["level_2_hours"]) + 40}); client.patch(f"/api/lines/{ids[1]}", headers=TESTER, json={"adjusted_hours": 4, "adjustment_reason": "the client builds half of it"})
    without = None
    r = calculate(client, rev, settings={"complexity": "Medium", "risk": "Medium", "new_logo": False, "location": "Onshore"}); assert r.status_code == 200, r.text
    fe1 = r.json()["full_estimate"]
    la = fe1["fact_record"].get("line_adjustments"); say("line_adjustments:", json.dumps(la)[:900], "| cost keys:", sorted({k for k in _keys(la) if "cost" in k.lower() or "margin" in k.lower()}))
    # an actual calculation of the same lines without the adjustments
    est2, rev2 = make_estimate(client, name="6 without")
    for s in si: client.post(f"/api/revisions/{rev2}/lines", headers=TESTER, json={"si_id": s["si_id"]})
    add_line(client, rev2, "Synthetic development work", "Developer", 320)
    fe2 = calculate(client, rev2, settings={"complexity": "Medium", "risk": "Medium", "new_logo": False, "location": "Onshore"}).json()["full_estimate"]
    say("ACTUAL without adjustments:", {"scope": fe2["totals"]["scope_hours"], "build": fe2["totals"]["build_hours"], "staffed": fe2["totals"]["staffed_hours"], "weeks": fe2["derived"]["total_weeks"], "revenue": fe2["totals"]["revenue"], "rwc": fe2["totals"]["revenue_with_contingency"], "size": fe2["derived"]["size"]},
        "| WITH:", {"scope": fe1["totals"]["scope_hours"], "staffed": fe1["totals"]["staffed_hours"], "weeks": fe1["derived"]["total_weeks"], "revenue": fe1["totals"]["revenue"]})
    client.put(f"/api/revisions/{rev}/staffing-adjustments", headers=TESTER, json={"row_key": "td", "hours": 0, "scope": "row"})
    client.put(f"/api/revisions/{rev}/staffing-adjustments", headers=TESTER, json={"row_key": "pm", "hours": 10, "scope": "phase", "phase": "after_build"})
    client.put(f"/api/revisions/{rev}/settings", headers=TESTER, json={"include_contingency": True})
    fe = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["full_estimate"]; dump("6 adjusted", fe)
    say("6 adjusted | checker problems:", check(fe, "6")[:10], "| line_adjustments still in stored record:", "line_adjustments" in fe["fact_record"])
    # same description for a margin viewer? (their own estimate)
    est3, rev3 = worked_estimate(client, "mv", headers=MARGIN_VIEWER); a = calculate(client, rev3, headers=MARGIN_VIEWER).json()["full_estimate"]
    est4, rev4 = worked_estimate(client, "pl"); b = calculate(client, rev4).json()["full_estimate"]
    strip = lambda d: json.dumps([{k: v for k, v in e.items() if k != "facts"} for e in d])
    say("description identical for a margin viewer and a plain estimator:", strip(a["description"]) == strip(b["description"]), "| cost/margin in the margin viewer's description:", [w for w in ("cost", "margin") if w in json.dumps(a["description"]).lower()])
def _keys(node, prefix=""):
    if isinstance(node, dict):
        for k, v in node.items():
            yield f"{prefix}{k}"; yield from _keys(v, f"{prefix}{k}.")
    elif isinstance(node, list):
        for v in node: yield from _keys(v, prefix)

def test_more_branches(client, conn, writer):
    X = {"a 961 h (rung minimum)": ({"complexity": "Low", "risk": "Low", "new_logo": False, "location": "Onshore"}, [("Data Cloud", "Developer", 961)], ("builders",)),
         "b assessment truncated, CM capped": ({"complexity": "Low", "risk": "Low", "new_logo": False, "location": "Onshore"}, [("Data Cloud", "Developer", 40), ("Data Migration", "Data Architect", 400), ("Change Management", "Change Management Consultant", 900)], ("daa", "cm")),
         "c MuleSoft consultant only + shortfall": ({"complexity": "Medium", "risk": "Low", "new_logo": True, "location": "Onshore"}, [("MuleSoft", "Consultant", 100)], ("shared", "lane:MuleSoft|consultant", "phases_early")),
         "d 9 sprints": ({"complexity": "Low", "risk": "Low", "new_logo": False, "location": "Onshore"}, [("Data Cloud", "Developer", 2000)], ("phases_early", "phases_late", "lane:Data Cloud|developer"))}
    for name, (settings, lines, keys) in X.items():
        est, rev = make_estimate(client, name=name)
        for i, (p, role, h) in enumerate(lines): add_line(client, rev, f"Synthetic item {i+1}", role, h, platform=p)
        fe = calculate(client, rev, settings=settings).json()["full_estimate"]
        say(name, fe["derived"], "phases", [(p["key"], p["weeks"]) for p in fe["phases"]], "checks", [c["code"] for c in fe["checks"]], "| checker:", check(fe, name)[:5])
        say("   rows:", [(r["row_key"], r["hours"], next(w for w in r["weekly_hours"] if w)) for r in fe["rows"]])
        for e in fe["description"]:
            if e["key"] in keys: say("  ", e["key"], "| TEXT:", e["text"], "| NOTES:", e.get("notes"), "| WORKING:", [f"{a}: {b}" for a, b in e["working"] if a in ("Arithmetic", "Inputs")])

def test_p9_recheck(client, conn, writer):
    X = {"4 sprints Medium": ("Medium", [("Data Cloud", "Developer", 320)]), "4 sprints High": ("High", [("Data Cloud", "Developer", 320)]),
         "6 sprints Medium": ("Medium", [("Data Cloud", "Developer", 960)]), "6 sprints High": ("High", [("Data Cloud", "Developer", 960)]),
         "9 sprints Medium": ("Medium", [("Data Cloud", "Developer", 2000)]), "9 sprints High": ("High", [("Data Cloud", "Developer", 2000)]),
         "low small + absent roles": ("Low", [("Data Cloud", "Consultant", 140), ("Experience Cloud", "Consultant", 60), ("MuleSoft", "Consultant", 50)]),
         "scoped floor + CM floor + shortfall": ("Medium", [(PLATFORM, "Developer", 200), (PLATFORM, "Consultant", 100), ("Change Management", "Change Management Consultant", 28), ("Data Cloud", "Architect", 100), ("Data Migration", "Data Architect", 400)]),
         "CM cap + D12 scoped cap": ("Low", [("Data Cloud", "Developer", 40), ("Change Management", "Change Management Consultant", 900), ("Data Cloud", "Solution Architect", 900)]),
         "two builders": ("Medium", [("Data Cloud", "Developer", 360)])}
    for name, (cx, lines) in X.items():
        est, rev = make_estimate(client, name=name)
        for i, (p, role, h) in enumerate(lines): add_line(client, rev, f"Synthetic item {i+1}", role, h, platform=p)
        fe = calculate(client, rev, settings={"complexity": cx, "risk": "Medium", "new_logo": False, "location": "Onshore"}).json()["full_estimate"]
        ph = {p["key"]: p["weeks"] for p in fe["phases"]}
        say("=====", name, "| sprints", fe["derived"]["sprints"], "disc", ph["disc"], "uat", ph["uat"], "| rows:", [(r["row_key"], r["hours"], next(w for w in r["weekly_hours"] if w)) for r in fe["rows"]], "| checks", [c["code"] for c in fe["checks"]], "| checker:", [p for p in check(fe, name) if p[1] != "word"][:6])
        for e in fe["description"]:
            t = " || ".join([e["title"] + " = " + str(e["value"]), e["text"]] + list(e.get("notes") or []) + [f"{a}: {b}" for a, b in e["working"]])
            if e["key"] in ("phases_late", "size") or (name[0] in "lsCt" and e["group"] == "Roles") or (name.startswith("two") and e["key"] == "builders"): say("  ", e["key"], "::", t)
