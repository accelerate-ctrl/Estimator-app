#!/usr/bin/env python3
"""Expected values for the refined estimating model (PLAN.md 52.3, 52.12), made WITHOUT the
application engine: this script imports `independent_shared_roles` (decimal, fractions and re only) and never
`app.*`.

    make_expected.py                 write v2_golden_expected.refined.json, refined_bases.json and
                                     hand_worked_cases.json, then run every check below
    make_expected.py --check         run the checks only (nothing is written); exit 1 on any failure

Checks
  1  LEGACY     with model="workbook" (today's Calc rows 77-86) the independent calculation
                reproduces the CURRENT handoff_v2/tests/v2_golden_expected.json in every field.
                This proves the formatting and every part the refinement leaves alone.
  2  UNCHANGED  in the refined output, the derived values, the phases and every row that is not a
                shared role (build rows, Change Management, Data Architect assessment, fixed roles)
                equal the current golden file, row for row (role, platform, type, headcount, weekly
                vector, hours, rates, revenue, cost).
  3  HAND       every number of hand_worked.md (HAND below, typed from the hand working, not
                computed) is reproduced.
  4  BANDS      the nearest-band function on its boundaries.
  5  PLAN 53.2  the figures the plan quotes for 10 / 20 / 40 are reproduced.
  6  FILE       (--check only) the written v2_golden_expected.refined.json equals a fresh run.
  7  FIRST WEEK the two wordings of the base in PLAN 52.3 agree: "the hours staffed on build rows in
                the first Build week" (read from the build rows' weekly vectors) equals
                "the sum over lanes of F37 x G37 + I37", in every golden and hand-worked case.
  8  EDGE       the 47 edge cases of handoff_v2/qa/edge_cases (which backend/tests/
                test_engine_edge_cases.py and test_engine_params.py read): today's rule through this
                calculation reproduces the current expected.json (rows with their keys, weekly vectors,
                hours, money, derived values, totals, check codes), and their non-shared rows do not
                move in the refined output. The refined expectations are written to
                edge_expected.refined.json (the golden structure, plus "row_key" on every row).

The workbook proof (LibreOffice) is a separate script, workbook_proof.py, because it is slow.
"""
import argparse
import copy
import json
import sys
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import independent_shared_roles as ind  # noqa: E402

V2 = HERE.parents[1]
SEED = json.loads((V2 / "tests" / "v2_seed_expected.json").read_text())
CASES = json.loads((V2 / "tests" / "v2_golden_cases.json").read_text())
BASELINE = "3002397"                       # the last commit whose expected files hold TODAY's rule (before P3 regenerated them)


def at_baseline(path):
    import subprocess
    return json.loads(subprocess.check_output(["git", "-C", str(V2.parent), "show", f"{BASELINE}:{path}"]))


CURRENT = at_baseline("handoff_v2/tests/v2_golden_expected.json")
RECORD_GOLDEN = V2 / "tests" / "v2_golden_expected.json"
RECORD_EDGE = V2 / "qa" / "edge_cases" / "expected.json"
ROLE_KEYS = {"pc": "principal", "td": "technicalDirector", "pm": "projectManager", "ba": "businessAnalyst", "qa": "offshoreQa",
             "damule": "dataArchitectMulesoft", "daa": "dataArchitectAssessment", "cm": "changeManagement"}   # document 11 section 8


def role_key_of(row_key):
    return "solutionArchitect" if row_key.startswith("sa|") else "build" if row_key.startswith("lane:") else ROLE_KEYS[row_key]
BANDS = [10, 20, 40]                       # PLAN 52.3: ratioRoles.bands, the owner's decision of 2026-11-17
RATES = SEED["rates"]
OUT = HERE / "v2_golden_expected.refined.json"
BASES = HERE / "refined_bases.json"
HAND_FILE = HERE / "hand_worked_cases.json"
EDGE_CASES = json.loads((V2 / "qa" / "edge_cases" / "cases.json").read_text())
EDGE_CURRENT = at_baseline("handoff_v2/qa/edge_cases/expected.json")
EDGE_OUT = HERE / "edge_expected.refined.json"
D = Decimal


def refined_params():
    p = copy.deepcopy(SEED["params"])
    p["ratioRoles"]["bands"] = list(BANDS)
    return p


def lines_of(case):
    return [{"id": l.get("id", f"L{i + 1}"), "line_no": i + 1, "platform": l["platform"], "role": l["role"], "hours": l["hours"],
             **({"chosenRole": l["chosenRole"]} if "chosenRole" in l else {})}
            for i, l in enumerate(case["lines"])]


def num(x, places=None):
    """A Decimal as the golden file writes it: an int when whole, else a float; optionally rounded."""
    if x is None:
        return None
    x = D(str(x))
    if places is not None:
        x = x.quantize(D(1).scaleb(-places), rounding=ROUND_HALF_UP)
    return int(x) if x == x.to_integral_value() else float(x)


def to_expected(res):
    """The structure of handoff_v2/tests/v2_golden_expected.json, field for field."""
    rows = [{"role": r["role"], "platform": r["platform"], "type": r["type"], "hc": r["hc"],
             "weeklyHours": [num(w) for w in r["weeklyHours"]], "hours": num(r["hours"]), "billRate": num(r["billRate"]),
             "revenue": num(r["revenue"]), "costRate": num(r["costRate"]), "cost": num(r["cost"])} for r in res["rows"]]
    t = res["totals"]
    totals = {"scopeHours": num(t["scopeHours"]), "buildHours": num(t["buildHours"]), "staffedHours": num(t["staffedHours"]),
              "revenue": num(t["revenue"]), "contingencyPct": num(t["contingencyPct"]), "contingency": num(t["contingency"]),
              "revenueWithContingency": num(t["revenueWithContingency"]), "cost": num(t["cost"]),
              "grossMargin": num(t["grossMargin"], 6), "marginBeforeContingency": num(t["marginBeforeContingency"], 6)}
    lines = [{"id": l["id"], "platform": l["platform"], "role": l["role"], "hours": num(l["hours"]), "route": l["route"],
              **({"libraryRole": l["libraryRole"], "chosenRole": l["chosenRole"]} if "libraryRole" in l else {}),
              "staffedHours": num(l["staffedHours"]), "revenue": num(l["revenue"]), "cost": num(l["cost"])} for l in res["lines"]]   # document 11 section 10: 6 dp by construction
    d = res["derived"]
    return {"derived": {"size": d["size"], "roleTier": d["roleTier"], "builders": d["builders"], "sprints": d["sprints"],
                        "buildWeeks": d["buildWeeks"], "totalWeeks": d["totalWeeks"], "largestLaneHours": num(d["largestLaneHours"])},
            "phases": res["phases"], "rows": rows, "totals": totals, "lines": lines, "checks": res["checks"], "reconciled": res["reconciled"]}


def bases_of(res):
    """Sidecar for the builder's `lanes` and fact-record tests: the lanes and how each shared row was reached."""
    return {"weeklyBuildLoad": num(res["weeklyBuildLoad"]),
            "lanes": [{"platform": ln["platform"], "kind": ln["kind"], "hours": num(ln["hours"]), "resource": ln["resource"],
                       "fullTime": ln["ft"], "fullTimeRate": num(ln["ftRate"]), "partTimeRate": num(ln["pRate"]),
                       "partTimeWeeks": ln["pWeeks"], "ftTail": num(ln["ftTail"]), "ptTail": num(ln["pTail"]),
                       "allocated": num(ln["allocated"]), "variance": num(ln["variance"]), "weeklyLoad": num(ln["weeklyLoad"]),
                       "lines": ln["lines"]} for ln in res["lanes"]],
            "shared": {k: {a: num(b) for a, b in v.items()} for k, v in res["sharedFacts"].items()},
            "rowKeys": [r["key"] for r in res["rows"]]}


def run_case(case, model="refined", params=None, **kw):
    params = params or (refined_params() if model == "refined" else SEED["params"])
    return ind.run(lines_of(case), case["deal"], params, RATES, model=model, **kw)


# ----------------------------------------------------------------------------------------------
# HAND: the cases of hand_worked.md. Every expected number below was typed from the hand working
# in that file. Rows are (row key, staffed role, platform, type, headcount, segments, hours).
# ----------------------------------------------------------------------------------------------
SHARE, FT, PT, FIXED, SCOPED = "Share of build hours", "Build, full-time", "Build, part-time", "Fixed weekly", "Scoped hours"
HAND = [
    {"id": "H1", "name": "tie at exactly 15: weekly build load 60 -> 20 h a week",
     "deal": {"complexity": "Medium", "risk": "Low", "newLogo": False, "location": "Onshore"},
     "lines": [{"platform": "Data Cloud", "role": "Developer", "hours": 360}],
     "expect": {"totalWeeks": 16, "buildStart": 5, "buildEnd": 10, "roleTier": 2, "size": "Small", "weeklyBuildLoad": 60,
                "rows": [("pc", "Principal Consultant", "All", FIXED, 1, [(1, 16, 5)], 80),
                         ("td", "Technical Director", "All", FIXED, 1, [(1, 16, 5)], 80),
                         ("pm", "Project Manager", "All", SHARE, 1, [(1, 16, 20)], 320),
                         ("ba", "Business Analyst Consultant", "All", SHARE, 1, [(1, 16, 20)], 320),
                         ("sa|Data Cloud", "Solution Architect", "Data Cloud", SHARE, 1, [(1, 16, 20)], 320),
                         ("lane:Data Cloud|developer|ft", "Developer", "Data Cloud", FT, 1, [(5, 10, 40), (11, 16, 20)], 360),
                         ("lane:Data Cloud|developer|pt", "Developer", "Data Cloud (additional)", PT, 1, [(5, 10, 20), (11, 16, 10)], 180),
                         ("qa", "Offshore QA Engineer", "All", SHARE, 1, [(5, 16, 20)], 240)],
                "staffedHours": 1900, "revenue": "433800", "cost": "166740", "contingency": "0", "revenueWithContingency": "433800",
                "checks": []}},
    {"id": "H2", "name": "just below 15: weekly build load 55 -> 13.75 -> 10 h a week",
     "deal": {"complexity": "Medium", "risk": "Low", "newLogo": False, "location": "Onshore"},
     "lines": [{"platform": "Data Cloud", "role": "Developer", "hours": 330}],
     "expect": {"totalWeeks": 16, "buildStart": 5, "buildEnd": 10, "roleTier": 2, "size": "Small", "weeklyBuildLoad": 55,
                "rows": [("pc", "Principal Consultant", "All", FIXED, 1, [(1, 16, 5)], 80),
                         ("td", "Technical Director", "All", FIXED, 1, [(1, 16, 5)], 80),
                         ("pm", "Project Manager", "All", SHARE, 1, [(1, 16, 10)], 160),
                         ("ba", "Business Analyst Consultant", "All", SHARE, 1, [(1, 16, 10)], 160),
                         ("sa|Data Cloud", "Solution Architect", "Data Cloud", SHARE, 1, [(1, 16, 10)], 160),
                         ("lane:Data Cloud|developer|ft", "Developer", "Data Cloud", FT, 1, [(5, 10, 40), (11, 16, 20)], 360),
                         ("lane:Data Cloud|developer|pt", "Developer", "Data Cloud (additional)", PT, 1, [(5, 10, 15), (11, 16, 10)], 150),
                         ("qa", "Offshore QA Engineer", "All", SHARE, 1, [(5, 16, 10)], 120)],
                "staffedHours": 1270, "revenue": "295100", "cost": "116290", "contingency": "0", "revenueWithContingency": "295100",
                "checks": []}},
    {"id": "H3", "name": "tie at exactly 30: weekly build load 120 -> 40 h a week",
     "deal": {"complexity": "Low", "risk": "Medium", "newLogo": False, "location": "Onshore"},
     "lines": [{"platform": "Agentforce", "role": "Developer", "hours": 1440}],
     "expect": {"totalWeeks": 25, "buildStart": 6, "buildEnd": 17, "roleTier": 3, "size": "Large", "weeklyBuildLoad": 120,
                "rows": [("pc", "Principal Consultant", "All", FIXED, 1, [(1, 25, 10)], 250),
                         ("td", "Technical Director", "All", FIXED, 1, [(1, 25, 10)], 250),
                         ("pm", "Project Manager", "All", SHARE, 1, [(1, 25, 40)], 1000),
                         ("ba", "Business Analyst Consultant", "All", SHARE, 1, [(1, 25, 40)], 1000),
                         ("sa|Agentforce", "Solution Architect", "Agentforce", SHARE, 1, [(1, 25, 40)], 1000),
                         ("lane:Agentforce|developer|ft", "Developer", "Agentforce", FT, 3, [(6, 17, 120), (18, 25, 60)], 1920),
                         ("qa", "Offshore QA Engineer", "All", SHARE, 1, [(6, 25, 40)], 800)],
                "staffedHours": 6220, "revenue": "1413350", "cost": "544650", "contingency": "70667.50",
                "revenueWithContingency": "1484017.50", "checks": []}},
    {"id": "H4", "name": "just below 30: weekly build load 115 -> 28.75 -> 20 h a week",
     "deal": {"complexity": "Low", "risk": "Medium", "newLogo": False, "location": "Onshore"},
     "lines": [{"platform": "Agentforce", "role": "Developer", "hours": 1380}],
     "expect": {"totalWeeks": 25, "buildStart": 6, "buildEnd": 17, "roleTier": 3, "size": "Large", "weeklyBuildLoad": 115,
                "rows": [("pc", "Principal Consultant", "All", FIXED, 1, [(1, 25, 10)], 250),
                         ("td", "Technical Director", "All", FIXED, 1, [(1, 25, 10)], 250),
                         ("pm", "Project Manager", "All", SHARE, 1, [(1, 25, 20)], 500),
                         ("ba", "Business Analyst Consultant", "All", SHARE, 1, [(1, 25, 20)], 500),
                         ("sa|Agentforce", "Solution Architect", "Agentforce", SHARE, 1, [(1, 25, 20)], 500),
                         ("lane:Agentforce|developer|ft", "Developer", "Agentforce", FT, 2, [(6, 17, 80), (18, 25, 40)], 1280),
                         ("lane:Agentforce|developer|pt", "Developer", "Agentforce (additional)", PT, 1, [(6, 17, 35), (18, 25, 20)], 580),
                         ("qa", "Offshore QA Engineer", "All", SHARE, 1, [(6, 25, 20)], 400)],
                "staffedHours": 4260, "revenue": "985550", "cost": "389450", "contingency": "49277.50",
                "revenueWithContingency": "1034827.50", "checks": []}},
    {"id": "H5", "name": "three platforms: one under the Solution Architect minimum, MuleSoft Developer lane with its Data Architect",
     "deal": {"complexity": "Medium", "risk": "High", "newLogo": True, "location": "Nearshore"},
     "lines": [{"platform": "Financial Services Cloud", "role": "Developer", "hours": 200},
               {"platform": "Financial Services Cloud", "role": "Consultant", "hours": 100},
               {"platform": "Experience Cloud", "role": "Consultant", "hours": 60},
               {"platform": "MuleSoft", "role": "Developer", "hours": 90}],
     "expect": {"totalWeeks": 16, "buildStart": 5, "buildEnd": 10, "roleTier": 2, "size": "Medium", "weeklyBuildLoad": 75,
                "rows": [("pc", "Principal Consultant", "All", FIXED, 1, [(1, 16, 5)], 80),
                         ("td", "Technical Director", "All", FIXED, 1, [(1, 16, 5)], 80),
                         ("pm", "Project Manager", "All", SHARE, 1, [(1, 16, 20)], 320),
                         ("ba", "Business Analyst Consultant", "All", SHARE, 1, [(1, 16, 20)], 320),
                         ("sa|Financial Services Cloud", "Solution Architect", "Financial Services Cloud", SHARE, 1, [(1, 16, 10)], 160),
                         ("lane:Financial Services Cloud|developer|pt", "Nearshore Developer", "Financial Services Cloud", PT, 1, [(5, 10, 35), (11, 16, 20)], 330),
                         ("lane:Financial Services Cloud|consultant|pt", "Nearshore Config Specialist", "Financial Services Cloud", PT, 1, [(5, 10, 15), (11, 16, 10)], 150),
                         ("lane:Experience Cloud|consultant|pt", "Nearshore Config Specialist", "Experience Cloud", PT, 1, [(5, 10, 10), (11, 16, 5)], 90),
                         ("lane:MuleSoft|developer|pt", "Nearshore Developer", "MuleSoft", PT, 1, [(5, 10, 15), (11, 16, 10)], 150),
                         ("qa", "Offshore QA Engineer", "All", SHARE, 1, [(5, 16, 20)], 240),
                         ("damule", "Data Architect", "MuleSoft", SHARE, 1, [(5, 16, 10)], 120)],
                "staffedHours": 2040, "revenue": "403000", "cost": "144840", "contingency": "40300", "revenueWithContingency": "443300",
                "checks": ["LANE_SHORTFALL"]}},
    {"id": "H6", "name": "role tier Low: no Offshore QA, no Technical Director; two Solution Architects at the lowest band",
     "deal": {"complexity": "Low", "risk": "Low", "newLogo": False, "location": "Onshore"},
     "lines": [{"platform": "Marketing Cloud", "role": "Consultant", "hours": 200},
               {"platform": "Data Cloud", "role": "Developer", "hours": 100}],
     "expect": {"totalWeeks": 16, "buildStart": 5, "buildEnd": 10, "roleTier": 1, "size": "Small", "weeklyBuildLoad": 50,
                "rows": [("pc", "Principal Consultant", "All", FIXED, 1, [(1, 16, 5)], 80),
                         ("pm", "Project Manager", "All", SHARE, 1, [(1, 16, 10)], 160),
                         ("ba", "Business Analyst Consultant", "All", SHARE, 1, [(1, 16, 10)], 160),
                         ("sa|Marketing Cloud", "Solution Architect", "Marketing Cloud", SHARE, 1, [(1, 16, 10)], 160),
                         ("sa|Data Cloud", "Solution Architect", "Data Cloud", SHARE, 1, [(1, 16, 10)], 160),
                         ("lane:Marketing Cloud|consultant|pt", "Consultant", "Marketing Cloud", PT, 1, [(5, 10, 35), (11, 16, 20)], 330),
                         ("lane:Data Cloud|developer|pt", "Developer", "Data Cloud", PT, 1, [(5, 10, 15), (11, 16, 10)], 150)],
                "staffedHours": 1200, "revenue": "298400", "cost": "111290", "contingency": "0", "revenueWithContingency": "298400",
                "checks": ["LANE_SHORTFALL"]}},
    {"id": "H7", "name": "Solution Architect scope hours are excluded and reported; the platform keeps its share of 10 (no D12)",
     "deal": {"complexity": "Medium", "risk": "Medium", "newLogo": False, "location": "Onshore"},
     "lines": [{"platform": "Marketing Cloud", "role": "Developer", "hours": 160},
               {"platform": "Marketing Cloud", "role": "Solution Architect", "hours": 400}],
     "expect": {"totalWeeks": 14, "buildStart": 5, "buildEnd": 8, "roleTier": 2, "size": "Small", "weeklyBuildLoad": 40,
                "rows": [("pc", "Principal Consultant", "All", FIXED, 1, [(1, 14, 5)], 70),
                         ("td", "Technical Director", "All", FIXED, 1, [(1, 14, 5)], 70),
                         ("pm", "Project Manager", "All", SHARE, 1, [(1, 14, 10)], 140),
                         ("ba", "Business Analyst Consultant", "All", SHARE, 1, [(1, 14, 10)], 140),
                         ("sa|Marketing Cloud", "Solution Architect", "Marketing Cloud", SHARE, 1, [(1, 14, 10)], 140),
                         ("lane:Marketing Cloud|developer|ft", "Developer", "Marketing Cloud", FT, 1, [(5, 8, 40), (9, 14, 20)], 280),
                         ("qa", "Offshore QA Engineer", "All", SHARE, 1, [(5, 14, 10)], 100)],
                "staffedHours": 940, "revenue": "219550", "cost": "85810", "contingency": "10977.50",
                "revenueWithContingency": "230527.50", "checks": ["UNMAPPED_ROLE"]}},
    {"id": "H8", "name": "Solution Architect and Architect scope hours excluded: the share of 20 stays; a platform with no lane gets no row",
     "deal": {"complexity": "Medium", "risk": "Low", "newLogo": False, "location": "Onshore"},
     "lines": [{"platform": "Marketing Cloud", "role": "Developer", "hours": 960},
               {"platform": "Marketing Cloud", "role": "Solution Architect", "hours": 375},
               {"platform": "Data Cloud", "role": "Architect", "hours": 100}],
     "expect": {"totalWeeks": 25, "buildStart": 6, "buildEnd": 17, "roleTier": 2, "size": "Medium", "weeklyBuildLoad": 80,
                "rows": [("pc", "Principal Consultant", "All", FIXED, 1, [(1, 25, 5)], 125),
                         ("td", "Technical Director", "All", FIXED, 1, [(1, 25, 5)], 125),
                         ("pm", "Project Manager", "All", SHARE, 1, [(1, 25, 20)], 500),
                         ("ba", "Business Analyst Consultant", "All", SHARE, 1, [(1, 25, 20)], 500),
                         ("sa|Marketing Cloud", "Solution Architect", "Marketing Cloud", SHARE, 1, [(1, 25, 20)], 500),
                         ("lane:Marketing Cloud|developer|ft", "Developer", "Marketing Cloud", FT, 2, [(6, 17, 80), (18, 25, 40)], 1280),
                         ("qa", "Offshore QA Engineer", "All", SHARE, 1, [(6, 25, 20)], 400)],
                "staffedHours": 3430, "revenue": "780275", "cost": "302725", "contingency": "0", "revenueWithContingency": "780275",
                "checks": ["UNMAPPED_ROLE"]}},
    {"id": "H9", "name": "Solution Architect minimum: platform build hours 80 (at P10) and 79 (just below)",
     "deal": {"complexity": "Low", "risk": "Low", "newLogo": False, "location": "Onshore"},
     "lines": [{"platform": "Agentforce", "role": "Developer", "hours": 80},
               {"platform": "Experience Cloud", "role": "Developer", "hours": 79}],
     "expect": {"totalWeeks": 12, "buildStart": 5, "buildEnd": 6, "roleTier": 1, "size": "Small", "weeklyBuildLoad": 80,
                "rows": [("pc", "Principal Consultant", "All", FIXED, 1, [(1, 12, 5)], 60),
                         ("pm", "Project Manager", "All", SHARE, 1, [(1, 12, 20)], 240),
                         ("ba", "Business Analyst Consultant", "All", SHARE, 1, [(1, 12, 20)], 240),
                         ("sa|Agentforce", "Solution Architect", "Agentforce", SHARE, 1, [(1, 12, 10)], 120),
                         ("lane:Agentforce|developer|ft", "Developer", "Agentforce", FT, 1, [(5, 6, 40), (7, 12, 20)], 200),
                         ("lane:Experience Cloud|developer|pt", "Developer", "Experience Cloud", PT, 1, [(5, 6, 40), (7, 12, 20)], 200)],
                "staffedHours": 1060, "revenue": "258200", "cost": "98780", "contingency": "0", "revenueWithContingency": "258200",
                "checks": []}},
    {"id": "H10", "name": "Solution Architect scope hours on two platforms: build hours 80 (the share only) and 79 (no row); the scoped hours are excluded",
     "deal": {"complexity": "Low", "risk": "Low", "newLogo": False, "location": "Onshore"},
     "lines": [{"platform": "Agentforce", "role": "Developer", "hours": 80},
               {"platform": "Experience Cloud", "role": "Developer", "hours": 79},
               {"platform": "Agentforce", "role": "Solution Architect", "hours": 120},
               {"platform": "Experience Cloud", "role": "Solution Architect", "hours": 120}],
     "expect": {"totalWeeks": 12, "buildStart": 5, "buildEnd": 6, "roleTier": 1, "size": "Small", "weeklyBuildLoad": 80,
                "rows": [("pc", "Principal Consultant", "All", FIXED, 1, [(1, 12, 5)], 60),
                         ("pm", "Project Manager", "All", SHARE, 1, [(1, 12, 20)], 240),
                         ("ba", "Business Analyst Consultant", "All", SHARE, 1, [(1, 12, 20)], 240),
                         ("sa|Agentforce", "Solution Architect", "Agentforce", SHARE, 1, [(1, 12, 10)], 120),
                         ("lane:Agentforce|developer|ft", "Developer", "Agentforce", FT, 1, [(5, 6, 40), (7, 12, 20)], 200),
                         ("lane:Experience Cloud|developer|pt", "Developer", "Experience Cloud", PT, 1, [(5, 6, 40), (7, 12, 20)], 200)],
                "staffedHours": 1060, "revenue": "258200", "cost": "98780", "contingency": "0", "revenueWithContingency": "258200",
                "checks": ["UNMAPPED_ROLE"]}},
    # P12 (owner, 2026-11-18): the role chosen on the estimate line. "role" is the library item's role, "chosenRole" the role in effect.
    {"id": "H11", "name": "A library Solution Architect item of 400 h chosen as Developer: one Marketing Cloud Developer lane of 560 h",
     "deal": {"complexity": "Medium", "risk": "Medium", "newLogo": False, "location": "Onshore"},
     "lines": [{"platform": "Marketing Cloud", "role": "Developer", "hours": 160},
               {"platform": "Marketing Cloud", "role": "Solution Architect", "chosenRole": "Developer", "hours": 400}],
     "expect": {"totalWeeks": 19, "buildStart": 5, "buildEnd": 12, "roleTier": 2, "size": "Medium", "weeklyBuildLoad": 70,
                "rows": [("pc", "Principal Consultant", "All", FIXED, 1, [(1, 19, 5)], 95),
                         ("td", "Technical Director", "All", FIXED, 1, [(1, 19, 5)], 95),
                         ("pm", "Project Manager", "All", SHARE, 1, [(1, 19, 20)], 380),
                         ("ba", "Business Analyst Consultant", "All", SHARE, 1, [(1, 19, 20)], 380),
                         ("sa|Marketing Cloud", "Solution Architect", "Marketing Cloud", SHARE, 1, [(1, 19, 20)], 380),
                         ("lane:Marketing Cloud|developer|ft", "Developer", "Marketing Cloud", FT, 1, [(5, 12, 40), (13, 19, 20)], 460),
                         ("lane:Marketing Cloud|developer|pt", "Developer", "Marketing Cloud (additional)", PT, 1, [(5, 12, 30), (13, 19, 15)], 345),
                         ("qa", "Offshore QA Engineer", "All", SHARE, 1, [(5, 19, 20)], 300)],
                "staffedHours": 2435, "revenue": "554075", "cost": "214010", "contingency": "27703.75",
                "revenueWithContingency": "581778.75", "checks": []}},
    {"id": "H12", "name": "The same item chosen as Consultant: a second Marketing Cloud lane",
     "deal": {"complexity": "Medium", "risk": "Medium", "newLogo": False, "location": "Onshore"},
     "lines": [{"platform": "Marketing Cloud", "role": "Developer", "hours": 160},
               {"platform": "Marketing Cloud", "role": "Solution Architect", "chosenRole": "Consultant", "hours": 400}],
     "expect": {"totalWeeks": 16, "buildStart": 5, "buildEnd": 10, "roleTier": 2, "size": "Medium", "weeklyBuildLoad": 90,
                "rows": [("pc", "Principal Consultant", "All", FIXED, 1, [(1, 16, 5)], 80),
                         ("td", "Technical Director", "All", FIXED, 1, [(1, 16, 5)], 80),
                         ("pm", "Project Manager", "All", SHARE, 1, [(1, 16, 20)], 320),
                         ("ba", "Business Analyst Consultant", "All", SHARE, 1, [(1, 16, 20)], 320),
                         ("sa|Marketing Cloud", "Solution Architect", "Marketing Cloud", SHARE, 1, [(1, 16, 20)], 320),
                         ("lane:Marketing Cloud|developer|pt", "Developer", "Marketing Cloud", PT, 1, [(5, 10, 25), (11, 16, 15)], 240),
                         ("lane:Marketing Cloud|consultant|ft", "Consultant", "Marketing Cloud", FT, 1, [(5, 10, 40), (11, 16, 20)], 360),
                         ("lane:Marketing Cloud|consultant|pt", "Consultant", "Marketing Cloud (additional)", PT, 1, [(5, 10, 25), (11, 16, 15)], 240),
                         ("qa", "Offshore QA Engineer", "All", SHARE, 1, [(5, 16, 20)], 240)],
                "staffedHours": 2200, "revenue": "502800", "cost": "186240", "contingency": "25140",
                "revenueWithContingency": "527940", "checks": ["LANE_SHORTFALL"]}},
    {"id": "H13", "name": "The same item chosen back to its library role (chosenRole None): equals H7",
     "deal": {"complexity": "Medium", "risk": "Medium", "newLogo": False, "location": "Onshore"},
     "lines": [{"platform": "Marketing Cloud", "role": "Developer", "hours": 160},
               {"platform": "Marketing Cloud", "role": "Solution Architect", "chosenRole": None, "hours": 400}],
     "expect": {"totalWeeks": 14, "buildStart": 5, "buildEnd": 8, "roleTier": 2, "size": "Small", "weeklyBuildLoad": 40,
                "rows": [("pc", "Principal Consultant", "All", FIXED, 1, [(1, 14, 5)], 70),
                         ("td", "Technical Director", "All", FIXED, 1, [(1, 14, 5)], 70),
                         ("pm", "Project Manager", "All", SHARE, 1, [(1, 14, 10)], 140),
                         ("ba", "Business Analyst Consultant", "All", SHARE, 1, [(1, 14, 10)], 140),
                         ("sa|Marketing Cloud", "Solution Architect", "Marketing Cloud", SHARE, 1, [(1, 14, 10)], 140),
                         ("lane:Marketing Cloud|developer|ft", "Developer", "Marketing Cloud", FT, 1, [(5, 8, 40), (9, 14, 20)], 280),
                         ("qa", "Offshore QA Engineer", "All", SHARE, 1, [(5, 14, 10)], 100)],
                "staffedHours": 940, "revenue": "219550", "cost": "85810", "contingency": "10977.50",
                "revenueWithContingency": "230527.50", "checks": ["UNMAPPED_ROLE"]}},
]

# hand_worked.md section 1: the nearest-band table. (bands, x, expected)
BAND_TABLE = [
    ((10, 20, 40), "0.01", 10), ((10, 20, 40), "3.75", 10), ((10, 20, 40), "10", 10), ((10, 20, 40), "14.99", 10),
    ((10, 20, 40), "15", 20), ((10, 20, 40), "15.01", 20), ((10, 20, 40), "20", 20), ((10, 20, 40), "29.99", 20),
    ((10, 20, 40), "30", 40), ((10, 20, 40), "30.01", 40), ((10, 20, 40), "40", 40), ((10, 20, 40), "43.75", 40),
    ((10, 20, 40), "500", 40),
    ((8, 20, 50), "13.99", 8), ((8, 20, 50), "14", 20), ((8, 20, 50), "34.99", 20), ((8, 20, 50), "35", 50),
    ((5,), "0.5", 5), ((5,), "99", 5),
    ((2.5, 7.5), "4.99", 2.5), ((2.5, 7.5), "5", 7.5),
]

# PLAN 53.2: a single Developer lane, Low complexity, Onshore -> staffed hours after
PLAN_53_2 = [(40, 400), (140, 750), (320, 1125), (480, 2080), (960, 3430), (2000, 5890), (1, 335)]


def weekly_from_segments(segs, total_weeks):
    return [sum(D(str(h)) for (a, b, h) in segs if a <= w <= b) for w in range(1, total_weeks + 1)]


def check_hand(problems):
    for case in HAND:
        e = case["expect"]
        res = run_case(case)
        cid = case["id"]

        def bad(what, got, want):
            problems.append(f"HAND {cid} {what}: calculated {got} != hand-worked {want}")
        d = res["derived"]
        for k, got in (("totalWeeks", d["totalWeeks"]), ("roleTier", d["roleTier"]), ("size", d["size"]),
                       ("buildStart", res["buildStart"]), ("buildEnd", res["buildEnd"]), ("weeklyBuildLoad", res["weeklyBuildLoad"])):
            if (got != e[k]) if isinstance(e[k], str) else (D(str(got)) != D(str(e[k]))):
                bad(k, got, e[k])
        got_rows = [(r["key"], r["role"], r["platform"], r["type"], r["hc"]) for r in res["rows"]]
        want_rows = [r[:5] for r in e["rows"]]
        if got_rows != want_rows:
            bad("rows", got_rows, want_rows)
            continue
        for r, w in zip(res["rows"], e["rows"]):
            weekly = weekly_from_segments(w[5], e["totalWeeks"])
            if r["weeklyHours"] != weekly:
                bad(f"row {w[0]} weekly", [str(x) for x in r["weeklyHours"]], [str(x) for x in weekly])
            if r["hours"] != D(str(w[6])):
                bad(f"row {w[0]} hours", r["hours"], w[6])
        t = res["totals"]
        for k in ("staffedHours", "revenue", "cost", "contingency", "revenueWithContingency"):
            if D(str(t[k])) != D(str(e[k])):
                bad(k, t[k], e[k])
        if sorted(res["checks"]) != sorted(e["checks"]):
            bad("checks", res["checks"], e["checks"])


def check_bands(problems):
    for bands, x, want in BAND_TABLE:
        got = ind.nearest_band(D(x), [D(str(b)) for b in bands])
        if got != D(str(want)):
            problems.append(f"BANDS {bands} x={x}: {got} != {want}")


def check_plan_53_2(problems):
    deal = {"complexity": "Low", "risk": "Low", "newLogo": False, "location": "Onshore"}
    for hours, staffed in PLAN_53_2:
        res = run_case({"deal": deal, "lines": [{"platform": "Data Cloud", "role": "Developer", "hours": hours}]})
        if res["totals"]["staffedHours"] != staffed:
            problems.append(f"PLAN 53.2 {hours} h: staffed {res['totals']['staffedHours']} != {staffed}")
    res = run_case({"deal": {**deal, "complexity": "Medium"}, "lines": [
        {"platform": "Financial Services Cloud", "role": "Developer", "hours": 320},
        {"platform": "Financial Services Cloud", "role": "Consultant", "hours": 160}]})
    if (res["totals"]["staffedHours"], res["totals"]["revenue"]) != (2320, D("527625")):
        problems.append(f"PLAN 53.2 workbook example: {res['totals']['staffedHours']} h, {res['totals']['revenue']} != 2320 h, 527625")


def cmp_json(a, b, path, out, margin_paths=("grossMargin", "marginBeforeContingency")):
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a or k not in b:
                out.append(f"{path}.{k}: present on one side only")
            else:
                cmp_json(a[k], b[k], f"{path}.{k}", out)
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            out.append(f"{path}: {len(a)} items != {len(b)}")
        for i, (x, y) in enumerate(zip(a, b)):
            cmp_json(x, y, f"{path}[{i}]", out)
    elif isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool) and not isinstance(b, bool):
        if D(str(a)) != D(str(b)):
            out.append(f"{path}: {a} != {b}")
    elif a != b:
        out.append(f"{path}: {a!r} != {b!r}")


def check_legacy(problems):
    """Check 1: today's rule, through this calculation, equals the current golden file."""
    n = 0
    for case in CASES:
        got = to_expected(run_case(case, model="workbook"))
        want = CURRENT[case["id"]]
        out = []
        got_cmp, want_cmp = dict(got), dict(want)
        got_cmp["checks"], want_cmp["checks"] = sorted(got["checks"]), sorted(want["checks"])
        # the baseline golden file holds each line's exact share rounded for display; this calculation now follows
        # document 11 section 10 (6 dp per row, residual to the largest driver), so lines are compared at the
        # tolerances of document 13 (ENG-001): 1e-4 hours, 0.01 money
        gl, wl = got_cmp.pop("lines"), want_cmp.pop("lines")
        cmp_json(got_cmp, want_cmp, case["id"], out)
        for g, w in zip(gl, wl):
            if (g["id"], g["platform"], g["role"], g["route"]) != (w["id"], w["platform"], w["role"], w["route"]) \
                    or abs(D(str(g["staffedHours"])) - D(str(w["staffedHours"]))) > D("0.0001") \
                    or abs(D(str(g["revenue"])) - D(str(w["revenue"]))) > D("0.01") or abs(D(str(g["cost"])) - D(str(w["cost"]))) > D("0.01"):
                out.append(f"{case['id']}.line {g['id']}: {g} != {w}")
        problems.extend("LEGACY " + o for o in out)
        n += not out
    return n


def non_shared(exp_rows):
    shared_roles = {"Project Manager", "Business Analyst Consultant", "Solution Architect", "Offshore QA Engineer"}
    out = []
    for r in exp_rows:
        if r["role"] in shared_roles:
            continue
        if r["role"] == "Data Architect" and r["platform"] != "Migration Assessment":
            continue                                   # the MuleSoft Data Architect (Calc row 86) is a shared role
        out.append(r)
    return out


def check_unchanged(refined, problems):
    """Check 2: every figure the workbook still governs is the current golden file's."""
    rows = 0
    for cid, new in refined.items():
        old = CURRENT[cid]
        out = []
        cmp_json(new["derived"], old["derived"], f"{cid}.derived", out)
        cmp_json(new["phases"], old["phases"], f"{cid}.phases", out)
        cmp_json(non_shared(new["rows"]), non_shared(old["rows"]), f"{cid}.rows(non-shared)", out)
        for k in ("scopeHours", "buildHours", "contingencyPct"):
            cmp_json(new["totals"][k], old["totals"][k], f"{cid}.totals.{k}", out)
        cmp_json([(l["id"], l["platform"], l["role"], l["hours"], l["route"]) for l in new["lines"]],
                 [(l["id"], l["platform"], l["role"], l["hours"], "excluded" if l["route"].startswith("pool:sa|") else l["route"]) for l in old["lines"]],
                 f"{cid}.lines(routing)", out)   # owner, 2026-11-18: a Solution Architect / Architect scope line is excluded (no D12)
        problems.extend("UNCHANGED " + o for o in out)
        rows += len(non_shared(new["rows"]))
    return rows


def check_first_week(problems):
    n = 0
    for case in CASES + HAND + EDGE_CASES:
        res = run_case(case)
        if not res["lanes"]:
            continue
        first = sum((r["weeklyHours"][res["buildStart"] - 1] for r in res["rows"] if r["key"].startswith("lane:")), D(0))
        if first != res["weeklyBuildLoad"]:
            problems.append(f"FIRST WEEK {case['id']}: build rows in week {res['buildStart']} = {first} != sum of F x G + I = {res['weeklyBuildLoad']}")
        n += 1
    return n


def with_row_keys(res):
    """The edge file's structure: the golden structure plus, on every row, row_key, role_key and seq; on the
    totals, cmHours, daHours and excludedHours; on every line, the platform as written and normalized_platform;
    checks as objects with their code and line ids. All of it from this calculation. The free-text "text" the
    earlier edge file carried on a check is NOT reproduced: it was prose written by workbook_rules.py."""
    exp = to_expected(res)
    for seq, (row, r) in enumerate(zip(exp["rows"], res["rows"]), 1):
        exp["rows"][seq - 1] = {"row_key": r["key"], "role_key": role_key_of(r["key"]), **row, "seq": seq}
    for k in ("cmHours", "daHours", "excludedHours"):
        exp["totals"][k] = num(res["totals"][k])
    exp["lines"] = [{"id": l["id"], "platform": src["rawPlatform"], "normalized_platform": src["platform"],
                     **{k: v for k, v in l.items() if k not in ("id", "platform")}} for l, src in zip(exp["lines"], res["lines"])]
    exp["checks"] = [{"code": c, "lines": list(res["checkLines"][c])} for c in res["checks"]]
    return exp


def check_edge(problems):
    """Check 8. The edge file's rows carry more keys (row_key, role_key, seq) and its checks are
    objects; the comparison is on every field both sides hold, margins to 1e-6."""
    def common(got, want, path, out):
        for k, v in got.items():
            if k not in want or k in ("checks", "reconciled", "lines"):
                continue
            w = want[k]
            if k in ("grossMargin", "marginBeforeContingency"):
                if (v is None) != (w is None) or (v is not None and abs(D(str(v)) - D(str(w))) > D("0.000001")):
                    out.append(f"{path}.{k}: {v} != {w}")
            elif isinstance(v, dict):
                common(v, w, f"{path}.{k}", out)
            elif isinstance(v, list) and v and isinstance(v[0], dict):
                if len(v) != len(w):
                    out.append(f"{path}.{k}: {len(v)} items != {len(w)}")
                for i, (a, b) in enumerate(zip(v, w)):
                    common(a, b, f"{path}.{k}[{i}]", out)
            else:
                cmp_json(v, w, f"{path}.{k}", out)
    legacy_ok, rows, refined = 0, 0, {}
    for case in EDGE_CASES:
        cid, want = case["id"], EDGE_CURRENT[case["id"]]
        out = []
        got = with_row_keys(run_case(case, model="workbook"))
        common(got, want, cid, out)
        if sorted((c["code"], sorted(c["lines"])) for c in got["checks"]) != sorted((c["code"], sorted(c["lines"])) for c in want["checks"]):
            out.append(f"{cid}.checks (codes and line ids): {[(c['code'], len(c['lines'])) for c in got['checks']]} != {[(c['code'], len(c['lines'])) for c in want['checks']]}")
        cmp_json(got["lines"], want["lines"], f"{cid}.lines", out)          # EXACT, 6 dp: both sides follow document 11 section 10
        problems.extend("EDGE legacy " + o for o in out)
        legacy_ok += not out
        new = with_row_keys(run_case(case))
        refined[cid] = new
        out = []
        cmp_json(new["derived"], {k: want["derived"][k] for k in new["derived"]}, f"{cid}.derived", out)
        cmp_json(new["phases"], want["phases"], f"{cid}.phases", out)
        keep = ("role", "platform", "type", "hc", "weeklyHours", "hours", "billRate", "revenue", "costRate", "cost", "row_key")
        cmp_json([{k: r[k] for k in keep} for r in non_shared(new["rows"])], [{k: r[k] for k in keep} for r in non_shared(want["rows"])], f"{cid}.rows(non-shared)", out)
        problems.extend("EDGE unchanged " + o for o in out)
        rows += len(non_shared(new["rows"]))
    return legacy_ok, rows, refined


def build():
    refined, bases = {}, {}
    for case in CASES:
        res = run_case(case)
        refined[case["id"]] = to_expected(res)
        bases[case["id"]] = bases_of(res)
    return refined, bases


def hand_export():
    out = []
    for case in HAND:
        res = run_case(case)
        out.append({"id": case["id"], "name": case["name"], "deal": case["deal"], "lines": case["lines"],
                    "handWorked": {**{k: v for k, v in case["expect"].items() if k != "rows"},
                                   "rows": [{"row_key": r[0], "role": r[1], "platform": r[2], "type": r[3], "hc": r[4],
                                             "weeklyHours": [num(x) for x in weekly_from_segments(r[5], case["expect"]["totalWeeks"])],
                                             "hours": r[6]} for r in case["expect"]["rows"]]},
                    "expected": to_expected(res)})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="run the checks only; write nothing")
    ap.add_argument("--write-record", action="store_true",
                    help="also write the two files of record: handoff_v2/tests/v2_golden_expected.json and handoff_v2/qa/edge_cases/expected.json")
    args = ap.parse_args()
    problems = []
    refined, bases = build()
    legacy_ok = check_legacy(problems)
    rows = check_unchanged(refined, problems)
    before = len(problems)
    check_hand(problems)
    hand_ok = len(problems) == before
    check_bands(problems)
    check_plan_53_2(problems)
    first_week = check_first_week(problems)
    edge_legacy, edge_rows, edge_refined = check_edge(problems)
    if args.check:
        if not OUT.exists():
            problems.append(f"FILE {OUT.name} does not exist")
        else:
            out = []
            cmp_json(json.loads(OUT.read_text()), refined, "file", out)
            if EDGE_OUT.exists():
                cmp_json(json.loads(EDGE_OUT.read_text()), edge_refined, "edge file", out)
            problems.extend("FILE " + o for o in out)
    elif not problems:
        OUT.write_text(json.dumps(refined, indent=1) + "\n")
        BASES.write_text(json.dumps(bases, indent=1) + "\n")
        HAND_FILE.write_text(json.dumps(hand_export(), indent=1) + "\n")
        EDGE_OUT.write_text(json.dumps(edge_refined, indent=1) + "\n")
        if args.write_record:
            RECORD_GOLDEN.write_text(json.dumps(refined, indent=1) + "\n")
            RECORD_EDGE.write_text(json.dumps(edge_refined, indent=1) + "\n")
    changed = [cid for cid in refined if refined[cid]["totals"] != CURRENT[cid]["totals"]]
    capped = [cid for cid in refined if "RATIO_CAPPED" in refined[cid]["checks"]]
    print(f"cases: {len(refined)}")
    print(f"1 LEGACY    today's rule reproduces the current golden file: {legacy_ok} of {len(CASES)} cases")
    print(f"2 UNCHANGED non-shared rows compared with the current golden file: {rows} rows in {len(refined)} cases")
    print(f"3 HAND      hand-worked cases: {len(HAND)}; reproduced: {'yes' if hand_ok else 'NO'}")
    print(f"4 BANDS     boundary table: {len(BAND_TABLE)} points")
    print(f"5 PLAN 53.2 figures: {len(PLAN_53_2) + 1}")
    print(f"7 FIRST WEEK build rows in the first Build week = sum of F x G + I: {first_week} cases with build lanes")
    print(f"8 EDGE      today's rule reproduces the current edge expected.json: {edge_legacy} of {len(EDGE_CASES)} cases; "
          f"non-shared rows unchanged in the refined output: {edge_rows} rows")
    print(f"cases whose totals move against the current file: {len(changed)} of {len(refined)}")
    print(f"cases carrying RATIO_CAPPED (decision A1): {capped}")
    for p in problems:
        print("PROBLEM", p)
    print("OK" if not problems else f"{len(problems)} problem(s)" + ("" if args.check else "; nothing written"))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
