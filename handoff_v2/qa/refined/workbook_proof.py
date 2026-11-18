#!/usr/bin/env python3
"""Proof of the figures the workbook still governs (PLAN.md 52.3 "One golden file", 52.12).

For every golden case the workbook can hold (6 platform slots, 500 scope rows, 52 weeks), the case
is written into a COPY of handoff/sources/estimating/Estimating_Rule_Model.xlsx (Inputs and Scope
only; no formula is touched; the source file is never opened for writing), recalculated headlessly
in LibreOffice, and read back. Three comparisons are made with v2_golden_expected.refined.json:

  A  derived values (size, role tier, builders, sprints, build weeks, total weeks) and the eight
     phases (weeks, start, end)                                             Calc B12..B31, B21:D28
  B  every row that is NOT a shared role, as a multiset of (role, platform, weekly vector, hours,
     revenue): build full-time and part-time rows, Change Management, the Data Architect
     assessment, Principal Consultant, Technical Director                   Matrix rows 6-43
  C  the BASE of the refined shared roles, read from the workbook's own cells: for each lane
     F x G + I (Calc rows 37-48), in total, per platform and for the MuleSoft Developer lane,
     against refined_bases.json; and the lane table itself (hours, full-time headcount, part-time
     rate and weeks, both tails, allocated, variance)

and one more, which says the harness and the independent calculation can be trusted:

  D  the independent calculation run with TODAY's shared-role rule (model="workbook") equals the
     recalculated workbook on every row and on staffed hours, revenue, contingency and price.
     Scoped Solution Architect lines are unmapped in the workbook (decision D12 is the
     application's), so for D they are given an unrecognised role, as parity.py does.

The shared-role rows of the refined model cannot be compared with the workbook: they are the
approved departure. This script imports nothing from the application.

With --cases hand the same four comparisons are made for the hand-worked cases of hand_worked.md
(hand_worked_cases.json), so the weekly build load each of them starts from is also the workbook's.

With --self-test one expected weekly figure of a non-shared row and one lane figure are altered in
memory, and the script must then report differences (a comparison that cannot fail proves nothing).

With --cases edge the same is done for the edge cases the workbook can hold as written
(edge_expected.refined.json).

Usage: workbook_proof.py [--cases golden|hand|edge] [--only ID,...] [--keep] [--scratch DIR] [--self-test]
"""
import argparse
import copy
import json
import os
import shutil
import subprocess
import sys
from decimal import Decimal as D
from pathlib import Path

import openpyxl

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import independent_shared_roles as ind  # noqa: E402

REPO = HERE.parents[2]
V2 = REPO / "handoff_v2"
WORKBOOK = REPO / "handoff" / "sources" / "estimating" / "Estimating_Rule_Model.xlsx"
SEED = json.loads((V2 / "tests" / "v2_seed_expected.json").read_text())
PARAMS, RATES = SEED["params"], SEED["rates"]
CASES = json.loads((V2 / "tests" / "v2_golden_cases.json").read_text())
REFINED = json.loads((HERE / "v2_golden_expected.refined.json").read_text())
BASES = json.loads((HERE / "refined_bases.json").read_text())
RATE_ROLE_MAP = {"Business Analyst Consultant": "Consultant", "Offshore QA": "Offshore QA Engineer"}   # Inputs A21:A33 -> rate card
MATRIX_ROLE_MAP = {"Offshore QA": "Offshore QA Engineer"}
MAX_PLATFORMS, MAX_ROWS, MAX_WEEKS = 6, 500, 52
SHARED_ROLES = {"Project Manager", "Business Analyst Consultant", "Solution Architect", "Offshore QA Engineer"}
DEFAULT_SCRATCH = "/tmp/claude-0/-home-user-Estimator-app/2d47641a-4c66-5175-8b49-f8e0c97b49d1/scratchpad/qa"


def key(s):
    return ind.key(s)


def canon(p):
    k = key(p)
    if k in PARAMS["platforms"]["aliases"]:
        return PARAMS["platforms"]["aliases"][k]
    for c in PARAMS["platforms"]["canonical"]:
        if key(c) == k:
            return c
    return str(p).strip()


def canon_label(label):
    if label in ("All", "Migration Assessment"):
        return label
    suffix = " (additional)"
    if label.endswith(suffix):
        return canon(label[:-len(suffix)]) + suffix
    return canon(label)


def is_shared(role, platform):
    if role in SHARED_ROLES:
        return True
    return role == "Data Architect" and platform != "Migration Assessment"


def ROLE(ln):
    """The role in effect of a case line (package P12): the chosen role when one is set, else the line's library role."""
    c = ln.get("chosenRole")
    return c if (c is not None and str(c).strip() != "") else ln["role"]


def write_case(case, target: Path):
    wb = openpyxl.load_workbook(WORKBOOK)
    inputs, scope = wb["Inputs"], wb["Scope"]
    deal = case["deal"]
    inputs["B4"], inputs["B5"] = deal["complexity"], deal["risk"]
    inputs["B6"], inputs["B7"] = ("Y" if deal["newLogo"] else "N"), deal["location"]
    labels = {k: key(v) for k, v in PARAMS["scopeRoleLabels"].items()}
    platforms = []
    for ln in case["lines"]:
        if D(str(ln["hours"])) > 0 and key(ROLE(ln)) in (labels["developer"], labels["consultant"]):
            if key(ln["platform"]) not in [key(p) for p in platforms]:
                platforms.append(ln["platform"].strip())
    if len(platforms) > MAX_PLATFORMS:
        return f"{len(platforms)} platforms > {MAX_PLATFORMS}"
    if len(case["lines"]) > MAX_ROWS:
        return f"{len(case['lines'])} lines > {MAX_ROWS}"
    for i in range(MAX_PLATFORMS):
        inputs[f"B{11 + i}"] = platforms[i] if i < len(platforms) else None
    for row in range(21, 34):
        role = inputs[f"A{row}"].value
        inputs[f"B{row}"] = RATES[RATE_ROLE_MAP.get(role, role)]["bill"]
    for row in range(5, 5 + MAX_ROWS):
        for col in "ABCDEF":
            scope[f"{col}{row}"] = None
    for i, ln in enumerate(case["lines"]):
        r = 5 + i
        scope[f"A{r}"], scope[f"B{r}"], scope[f"C{r}"], scope[f"D{r}"] = ln["platform"], f"ST-{i + 1:03d}", "proof", "proof"
        scope[f"E{r}"], scope[f"F{r}"] = ROLE(ln), float(ln["hours"])          # the role in effect is what the Scope tab holds
    wb.save(target)
    return None


def recalc(files, outdir: Path, home: Path):
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        raise SystemExit("LibreOffice is not installed; the workbook proof cannot run")
    outdir.mkdir(parents=True, exist_ok=True)
    cmd = [soffice, "--headless", "--norestore", "--calc", "--convert-to", "xlsx", "--outdir", str(outdir)] + [str(f) for f in files]
    subprocess.run(cmd, check=True, capture_output=True, env={**os.environ, "HOME": str(home)}, timeout=900)


def dec(v):
    return D(str(v if v not in (None, "") else 0))


def read_results(path: Path) -> dict:
    wb = openpyxl.load_workbook(path, data_only=True)
    calc, matrix = wb["Calc"], wb["Matrix"]
    total_weeks = int(calc["B30"].value)
    phases = [{"key": k, "weeks": int(calc[f"B{21 + i}"].value), "start": int(calc[f"C{21 + i}"].value), "end": int(calc[f"D{21 + i}"].value)}
              for i, k in enumerate(("pre", "disc", "s0", "build", "uat", "train", "golive", "post"))]
    lanes = []
    for r in range(37, 49):                                                    # Calc rows 37-48
        platform, hours = calc[f"B{r}"].value, dec(calc[f"E{r}"].value)
        if not platform or hours == 0:
            continue
        lanes.append({"platform": canon(platform), "kind": "developer" if key(calc[f"C{r}"].value) == key(PARAMS["scopeRoleLabels"]["developer"]) else "consultant",
                      "resource": calc[f"D{r}"].value, "hours": hours, "fullTime": int(dec(calc[f"F{r}"].value)), "fullTimeRate": dec(calc[f"G{r}"].value),
                      "partTimeRate": dec(calc[f"I{r}"].value), "partTimeWeeks": int(dec(calc[f"J{r}"].value)), "ftTail": dec(calc[f"K{r}"].value),
                      "ptTail": dec(calc[f"L{r}"].value), "allocated": dec(calc[f"M{r}"].value), "variance": dec(calc[f"N{r}"].value),
                      "weeklyLoad": dec(calc[f"F{r}"].value) * dec(calc[f"G{r}"].value) + dec(calc[f"I{r}"].value)})   # PLAN 52.3: F37 x G37 + I37
    rows = []
    for r in range(6, 44):                                                     # Matrix rows 6-43
        role, platform, hours = matrix[f"A{r}"].value, matrix[f"B{r}"].value, matrix[f"BD{r}"].value
        if not role or not hours:
            continue
        weekly = tuple(dec(matrix.cell(row=r, column=4 + w).value) for w in range(total_weeks))
        rows.append((MATRIX_ROLE_MAP.get(role, role), canon_label(platform), weekly, dec(hours), dec(matrix[f"BF{r}"].value)))
    return {"size": calc["B12"].value, "roleTier": int(calc["B15"].value), "builders": int(calc["B17"].value), "sprints": int(calc["B31"].value),
            "buildWeeks": int(calc["B24"].value), "totalWeeks": total_weeks, "phases": phases, "lanes": lanes, "rows": rows,
            "staffed": dec(matrix["BD44"].value), "revenue": dec(matrix["BF45"].value), "contingency": dec(matrix["BF48"].value),
            "price": dec(matrix["BF49"].value), "unmapped": dec(calc["B11"].value)}


def expected_rows(rows, shared):
    return sorted((r["role"], canon_label(r["platform"]), tuple(D(str(w)) for w in r["weeklyHours"]), D(str(r["hours"])), D(str(r["revenue"])))
                  for r in rows if is_shared(r["role"], r["platform"]) == shared)


def compare(case, wb):
    cid = case["id"]
    exp, bases = REFINED[cid], BASES[cid]
    out = {"A": [], "B": [], "C": [], "D": []}
    for k in ("size", "roleTier", "builders", "sprints", "buildWeeks", "totalWeeks"):
        if exp["derived"][k] != wb[k]:
            out["A"].append(f"{k}: expected {exp['derived'][k]} != workbook {wb[k]}")
    for p, w in zip(exp["phases"], wb["phases"]):
        if p["weeks"] != w["weeks"] or (p["weeks"] and (p["start"], p["end"]) != (w["start"], w["end"])):
            out["A"].append(f"phase {p['key']}: expected ({p['weeks']},{p['start']},{p['end']}) != workbook ({w['weeks']},{w['start']},{w['end']})")
    want = expected_rows(exp["rows"], shared=False)
    got = sorted(r for r in wb["rows"] if not is_shared(r[0], r[1]))
    n_rows = len(want)
    if want != got:
        if [(r[0], r[1]) for r in want] != [(r[0], r[1]) for r in got]:
            out["B"].append(f"rows: expected {[(r[0], r[1]) for r in want]} != workbook {[(r[0], r[1]) for r in got]}")
        else:
            for a, b in zip(want, got):
                if a != b:
                    out["B"].append(f"row {a[0]}/{a[1]}: expected weekly {[str(x) for x in a[2]]} h={a[3]} rev={a[4]} != workbook {[str(x) for x in b[2]]} h={b[3]} rev={b[4]}")
    # C: lanes and the bases
    fields = ("hours", "fullTime", "fullTimeRate", "partTimeRate", "partTimeWeeks", "ftTail", "ptTail", "allocated", "variance", "weeklyLoad")
    want_lanes = sorted(((l["platform"], l["kind"], l["resource"]) + tuple(D(str(l[f])) for f in fields)) for l in bases["lanes"])
    got_lanes = sorted(((l["platform"], l["kind"], l["resource"]) + tuple(D(str(l[f])) for f in fields)) for l in wb["lanes"])
    if want_lanes != got_lanes:
        out["C"].append(f"lanes: expected {[[str(x) for x in l] for l in want_lanes]} != workbook {[[str(x) for x in l] for l in got_lanes]}")
    wb_load = sum((l["weeklyLoad"] for l in wb["lanes"]), D(0))
    if wb_load != D(str(bases["weeklyBuildLoad"])):
        out["C"].append(f"weekly build load: expected {bases['weeklyBuildLoad']} != workbook cells {wb_load}")
    mule = canon(PARAMS["platformLabels"]["mulesoft"])
    for rk, fact in bases["shared"].items():
        if "base" not in fact:
            continue
        if rk in ("pm", "ba", "qa"):
            cells = wb_load
        elif rk == "damule":
            cells = sum((l["weeklyLoad"] for l in wb["lanes"] if l["platform"] == mule and l["kind"] == "developer"), D(0))
        else:
            cells = sum((l["weeklyLoad"] for l in wb["lanes"] if l["platform"] == rk.split("|", 1)[1]), D(0))
        if cells != D(str(fact["base"])):
            out["C"].append(f"base of {rk}: expected {fact['base']} != workbook cells {cells}")
    # D: today's rule through the independent calculation = the workbook
    sa_labels = {key(s) for s in PARAMS["staffing"].get("solutionArchitectScopeLabels", ["Solution Architect", "Architect"])}
    lines = [{"id": f"L{i + 1}", "line_no": i + 1, "platform": ln["platform"],
              "role": (ROLE(ln) + " (D12 off)") if key(ROLE(ln)) in sa_labels else ROLE(ln), "hours": ln["hours"]}
             for i, ln in enumerate(case["lines"])]
    legacy = ind.run(lines, case["deal"], PARAMS, RATES, model="workbook")
    leg_rows = sorted((r["role"], canon_label(r["platform"]), tuple(r["weeklyHours"]), r["hours"], r["revenue"]) for r in legacy["rows"])
    if leg_rows != sorted(wb["rows"]):
        out["D"].append(f"rows differ: calculation {[(r[0], r[1], str(r[3])) for r in leg_rows]} != workbook {[(r[0], r[1], str(r[3])) for r in sorted(wb['rows'])]}")
    t = legacy["totals"]
    for name, a, b in (("staffed", t["staffedHours"], wb["staffed"]), ("revenue", t["revenue"], wb["revenue"]),
                       ("contingency", t["contingency"], wb["contingency"]), ("price", t["revenueWithContingency"], wb["price"])):
        if D(a).quantize(D("0.01")) != D(b).quantize(D("0.01")):
            out["D"].append(f"{name}: calculation {a} != workbook {b}")
    return out, n_rows


# the one golden case where the workbook cannot read the platform text the way the application does;
# it bears on comparison D only (the shared rows of today's rule), never on A, B or C
KNOWN_D = {"G-MS03": "the workbook cannot read 'MuleSoft Anypoint Platform' as MuleSoft (no alias in a SUMIFS), so its own "
                     "Solution Architect and Data Architect rows differ from the application's reading; rows A, B, C still compared"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--scratch", default=DEFAULT_SCRATCH)
    ap.add_argument("--cases", default="golden", choices=["golden", "hand", "edge"])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--report", default="")
    args = ap.parse_args()
    global CASES
    if args.cases == "hand":
        import make_expected as mk
        CASES = json.loads((HERE / "hand_worked_cases.json").read_text())
        for c in CASES:
            REFINED[c["id"]] = c["expected"]
            BASES[c["id"]] = mk.bases_of(mk.run_case(c))
    if args.cases == "edge":
        # the edge catalogue says itself which cases the workbook can hold as written ("yes", "D12 off");
        # the others (aliases, doubled spaces, unknown platforms, more than 6 platforms or 52 weeks, rate
        # variants) are left to check 8 of make_expected.py, which compares them with the current expected.json
        import make_expected as mk
        every = json.loads((V2 / "qa" / "edge_cases" / "cases.json").read_text())
        CASES = [c for c in every if c.get("workbook_parity", "yes").startswith("yes") or c.get("workbook_parity") == "D12 off"]
        print(f"edge cases the workbook holds as written: {len(CASES)} of {len(every)}")
        edge = json.loads((HERE / "edge_expected.refined.json").read_text())
        for c in CASES:
            REFINED[c["id"]] = edge[c["id"]]
            BASES[c["id"]] = mk.bases_of(mk.run_case(c))
    if args.self_test:
        first = CASES[0]["id"]
        row = next(r for r in REFINED[first]["rows"] if not is_shared(r["role"], r["platform"]))
        row["weeklyHours"][-1] += 5
        BASES[first]["lanes"][0]["partTimeRate"] += 5
    args.report = args.report or str(HERE / {"golden": "WORKBOOK_PROOF.md", "hand": "WORKBOOK_PROOF_HAND.md", "edge": "WORKBOOK_PROOF_EDGE.md"}[args.cases])
    scratch = Path(args.scratch)
    work = scratch / "workbook_proof"
    shutil.rmtree(work, ignore_errors=True)
    (work / "in").mkdir(parents=True)
    selected = [c for c in CASES if not args.only or c["id"] in args.only.split(",")]
    todo, results = [], []
    for case in selected:
        target = work / "in" / f"{case['id']}.xlsx"
        reason = write_case(case, target)
        if reason is None and REFINED[case["id"]]["derived"]["totalWeeks"] > MAX_WEEKS:
            reason = f"{REFINED[case['id']]['derived']['totalWeeks']} weeks > {MAX_WEEKS}"
        if reason:
            results.append((case["id"], "not representable", reason, 0, {}))
        else:
            todo.append((case, target))
    recalc([t for _, t in todo], work / "out", scratch)
    total_rows = 0
    for case, target in todo:
        wb = read_results(work / "out" / target.name)
        out, n_rows = compare(case, wb)
        total_rows += n_rows
        hard = out["A"] + out["B"] + out["C"]
        d_known = bool(out["D"]) and case["id"] in KNOWN_D
        status = "DIFF" if hard or (out["D"] and not d_known) else "match"
        note = KNOWN_D[case["id"]] if d_known else ""
        results.append((case["id"], status, note, n_rows, out))
    results.sort(key=lambda r: [c["id"] for c in CASES].index(r[0]))
    proven = [r for r in results if r[1] == "match"]
    diffs = [r for r in results if r[1] == "DIFF"]
    skipped = [r for r in results if r[1] == "not representable"]
    lines = ["# Workbook proof of the unchanged figures (PLAN 52.3, 52.12)", "",
             f"Workbook: `handoff/sources/estimating/Estimating_Rule_Model.xlsx`, recalculated in LibreOffice (not Excel). "
             f"Cases: {len(results)}; recalculated and equal: {len(proven)}; not representable in the workbook: {len(skipped)}; "
             f"differences: {len(diffs)}. Non-shared rows compared with the workbook: {total_rows}.", "",
             "A = derived values and phases; B = every non-shared row (weekly vector, hours, revenue); C = the lane table and the "
             "weekly build load read from Calc rows 37-48 (F x G + I); D = today's shared-role rule through the independent "
             "calculation against the whole workbook (all rows and totals).", "",
             "| Case | Result | Non-shared rows | A | B | C | D | Note |", "|---|---|---|---|---|---|---|---|"]
    for cid, status, note, n_rows, out in results:
        if status == "not representable":
            lines.append(f"| {cid} | not representable | - | - | - | - | - | {note}; its non-shared rows are compared with the current golden file by `make_expected.py` (check 2) |")
            continue
        cell = lambda k: "equal" if not out[k] else "<br>".join(out[k])   # noqa: E731
        d_cell = "equal" if not out["D"] else ("differs (expected, see note)" if cid in KNOWN_D else "<br>".join(out["D"]))
        lines.append(f"| {cid} | {status} | {n_rows} | {cell('A')} | {cell('B')} | {cell('C')} | {d_cell} | {note} |")
    if not args.self_test:
        Path(args.report).write_text("\n".join(lines) + "\n")
    for cid, status, note, n_rows, out in results:
        print(f"{cid:12} {status:18} rows={n_rows:2} {note[:70]}")
        for k in "ABCD":
            for p in out.get(k, [])[:4]:
                if k != "D" or cid not in KNOWN_D:
                    print(f"      {k}: {p[:400]}")
    print(f"\n{len(proven)} equal, {len(skipped)} not representable, {len(diffs)} with differences; {total_rows} non-shared rows compared; report: {args.report}")
    if not args.keep:
        shutil.rmtree(work, ignore_errors=True)
    if args.self_test:
        ok = [r[0] for r in diffs] == [CASES[0]["id"]]
        print("self-test:", "the altered case, and only it, is reported" if ok else "FAILED")
        return 0 if ok else 1
    return 1 if diffs else 0


if __name__ == "__main__":
    sys.exit(main())
