import random
from xl import *
B = "E2_multi_mv"
def build(make, scope_row, setp):
    L = lambda i, h: (lambda ls: ls[i].__setitem__("hours", h))
    # one scope hour
    make("c01_scope_line1_330", B, [("Scope", "L6", 330)], lines=L(0, 330), note="adjusted hours of line 1: 200 -> 330 (second builder rung)")
    make("c02_scope_line1_1300", B, [("Scope", "L6", 1300)], lines=L(0, 1300), note="line 1 -> 1300 (Large, full-time people)")
    make("c03_scope_line3_79", B, [("Scope", "L8", 79), ("Scope", "L7", 0)], lines=lambda ls: (ls[2].__setitem__("hours", 79), ls[1].__setitem__("hours", 0)), note="Experience Cloud 79, FSC cons 0")
    make("c04_scope_level_hours", B, [("Scope", "S6", 240)], lines=L(0, 240), note="Level 2 hours of line 1 -> 240 (library hours formula)")
    make("c05_scope_qty", B, [("Scope", "J7", 2.5)], lines=L(1, 250), note="quantity of line 2 -> 2.5")
    make("c06_cm_2000", B, [("Scope", "L11", 2000)], lines=L(5, 2000), note="Change Management 28 -> 2000 (cap)")
    make("c07_da_600", B, [("Scope", "L12", 600)], lines=L(6, 600), note="assessment 80 -> 600 (runs past the end?)")
    make("c08_sa_scoped_400", B, [("Scope", "L13", 400)], lines=L(7, 400), note="Marketing Cloud SA scoped 16 -> 400 (D12)")
    make("c09_mule_dev_0", B, [("Scope", "L9", 0)], lines=L(3, 0), note="MuleSoft Developer -> 0")
    # deal settings
    for k, cell, v in (("complexity", "B5", "High"), ("complexity", "B5", "Low"), ("newLogo", "B6", "No"), ("location", "B7", "Offshore"), ("location", "B7", "Onshore"), ("risk", "B8", "Low"), ("risk", "B8", "Medium")):
        make(f"c1_{k}_{v}", B, [("Parameters", cell, v), ("Parameters", "B9", "Yes")], deal=lambda d, k=k, v=v: d.__setitem__(k, (v == "Yes") if k == "newLogo" else v), note=f"{k} -> {v}, contingency ticked")
    make("c1_complexity_High_scope", B, [("Parameters", "B5", "High"), ("Scope", "L6", 700)], deal=lambda d: d.__setitem__("complexity", "High"), lines=L(0, 700), note="High + new logo + 700 h")
    # parameters
    P = [("B35", "ratioRoles.projectManagerPct", 0.5), ("B34", "ratioRoles.businessAnalystPct", 0.1), ("B36", "ratioRoles.solutionArchitectPct", 0.6), ("B37", "ratioRoles.solutionArchitectMinPlatformHours", 301),
         ("B38", "ratioRoles.offshoreQaPct", 0.36), ("B39", "ratioRoles.dataArchitectMulesoftPct", 1), ("B40", "ratioRoles.changeManagementPct", 0.5), ("B41", "scopedRoles.dataArchitectAssessmentHrsPerWeek", 15),
         ("B13", "time.sprintLengthWeeks", 3), ("B12", "time.hoursPerFteWeek", 30), ("B14", "rounding.step", 4), ("B15", "rounding.min", 8), ("B16", "rounding.max", 30), ("B17", "buildRoles.postBuildPct", 0.25), ("B17", "buildRoles.postBuildPct", 0),
         ("B18", "size.smallBelowHours", 600), ("B19", "size.mediumUpToHours", 450), ("B22", "phases.discoveryMinWeeks", 4), ("B24", "phases.sprint0Weeks", 0), ("B33", "phases.postGoLiveWeeks", 0), ("B32", "phases.goLiveWeeks", 3),
         ("B44", "fixedRoles.mediumHrsPerWeek", 8), ("B48", "contingencyPct.High", 0.155), ("B23", "phases.sprint0Threshold", 2), ("B27", "phases.trainingSmallMaxSprints", 2)]
    for cell, path, v in P:
        make(f"c2_{path.split('.')[-1]}_{v}", B, [("Parameters", cell, v), ("Parameters", "B9", "Yes")], params=lambda p, path=path, v=v: setp(p, path, v), note=f"{path} -> {v}, contingency ticked")
    make("c2_bands_15_25_40", B, [("Parameters", "A70", 15), ("Parameters", "A71", 25)], params=lambda p: setp(p, "ratioRoles.bands", [15, 25, 40]), note="ratioRoles.bands -> 15/25/40")
    make("c2_bands_5_10_20", B, [("Parameters", "A70", 5), ("Parameters", "A71", 10), ("Parameters", "A72", 20)], params=lambda p: setp(p, "ratioRoles.bands", [5, 10, 20]), note="bands -> 5/10/20 (capped shares?)")
    make("c2_ladder", B, [("Parameters", "C65", 2), ("Parameters", "C66", 3)], params=lambda p: (p["builderLadder"][0].__setitem__("maxSprints", 2), p["builderLadder"][1].__setitem__("maxSprints", 3)), note="ladder most sprints 2 / 3")
    # rates
    make("c3_rate_bill", B, [("Rates", "B31", 333.33)], rates=lambda r: r["Solution Architect"].__setitem__("bill", 333.33), note="Solution Architect bill rate -> 333.33")
    make("c3_rate_cost", B, [("Rates", "C28", 99.5), ("Parameters", "B9", "Yes")], rates=lambda r: r["Project Manager"].__setitem__("cost", 99.5), note="Project Manager cost rate -> 99.5, ticked")
    # limits
    make("c4_new_platform_spare_lane", B, scope_row(14, 9, "Data Cloud", "Developer", 200) + [("Calc", "B50", "Data Cloud"), ("Calc", "C50", "Developer")],
         lines=lambda ls: ls.append({"platform": "Data Cloud", "role": "Developer", "hours": 200}), note="LIMIT new platform (200 h) in a spare scope row + spare lane")
    make("c4_new_row_no_lane", B, scope_row(14, 9, "Data Cloud", "Developer", 200), lines=lambda ls: ls.append({"platform": "Data Cloud", "role": "Developer", "hours": 200}), note="LIMIT new platform row on Scope, no lane typed on Calc")
    make("c4_new_row_existing_lane", B, scope_row(14, 9, "Experience Cloud", "Consultant", 45), lines=lambda ls: ls.append({"platform": "Experience Cloud", "role": "Consultant", "hours": 45}), note="new row on an existing lane (EC 60+45: SA appears at 80)")
    make("c4_new_row_sa_scoped_new_platform", B, scope_row(14, 9, "Experience Cloud", "Solution Architect", 300), lines=lambda ls: ls.append({"platform": "Experience Cloud", "role": "Solution Architect", "hours": 300}), note="scoped SA on a platform that had none")
    make("c4_weeks_past_spare", B, [("Scope", "L6", 2000), ("Parameters", "C65", 40), ("Parameters", "B27", 40), ("Parameters", "B23", 40)],
         lines=L(0, 2000), params=lambda p: (p["builderLadder"][0].__setitem__("maxSprints", 40), setp(p, "phases.trainingSmallMaxSprints", 40), setp(p, "phases.sprint0Threshold", 40)), note="LIMIT project grows past the 8 spare weeks")
    make("c4_sprints_past_spare", B, [("Scope", "L6", 5000)], lines=L(0, 5000), note="LIMIT build grows past 4 spare sprints")
    make("c4_role_text_case", B, [("Scope", "V6", "developer")], note="Counts as typed in lower case (engine: case-sensitive label?)", expect="none")
    random.seed(20261118)
    for i in range(40):
        hs = [random.choice([0, 20, 40, 60, 79, 80, 81, 100, 120, 160, 200, 240, 300, 320, 321, 400, 480, 640, 960, 961, 1200, 1201]) for _ in range(5)] + [random.choice([0, 5, 28, 100, 640]), random.choice([0, 20, 21, 80, 300]), random.choice([0, 16, 40, 160, 500])]
        if not any(hs[:5]): hs[0] = 100
        if sum(hs[:5]) > 2400: hs = [h // 2 for h in hs[:5]] + hs[5:]
        cx, rk, loc, nl = random.choice(["Low", "Medium", "High"]), random.choice(["Low", "Medium", "High"]), random.choice(["Onshore", "Offshore", "Nearshore"]), random.choice(["Yes", "No"])
        ops = [("Scope", f"L{6+j}", h) for j, h in enumerate(hs)] + [("Parameters", "B5", cx), ("Parameters", "B6", nl), ("Parameters", "B7", loc), ("Parameters", "B8", rk), ("Parameters", "B9", "Yes")]
        make(f"r{i:02d}", B, ops, lines=lambda ls, hs=hs: [l.__setitem__("hours", h) for l, h in zip(ls, hs)], deal=lambda d, cx=cx, rk=rk, loc=loc, nl=nl: d.update(complexity=cx, risk=rk, location=loc, newLogo=nl == "Yes"), note=f"random {hs} {cx}/{rk}/{loc}/{nl}")

def extra(name, path, case):
    """P10b: the workbook's own limit checks (Calc Check_*). Returned as a marker line so a difference can be read as flagged or silent."""
    wb = openpyxl.load_workbook(path, data_only=True); dn = wb.defined_names
    out = {}
    for n in ("Check_Weeks", "Check_Lanes", "Check_ScopeRows", "Check_Sprints", "Check_All"):
        if n in dn:
            sh, cell = dn[n].attr_text.replace("'", "").replace("$", "").split("!"); out[n] = str(wb[sh][cell].value)[:60]
    case["flags"] = {k: v for k, v in out.items() if v != "OK"}
    return []
