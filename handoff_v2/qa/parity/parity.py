#!/usr/bin/env python3
"""Workbook parity, re-proven (Gate 3 §2).

For each case, write the deal, the platform list, the bill rates and the scope rows into a copy
of the real workbook (Inputs and Scope sheets only; every formula untouched), recalculate it
headlessly with LibreOffice, read the Calc and Matrix results back, and compare them with the
engine: derived size, tier, builders, sprints, phase weeks and ranges, total weeks, every staffing
row's weekly vector (rows matched by role and platform label), staffed hours (Matrix BD44),
revenue (BF45, the workbook's "Total cost"), contingency (BF48) and the price (BF49).

The workbook holds 6 platform slots, 500 scope rows and 52 week columns (README!A32); a case
beyond those is reported as "engine-only". Cases marked `D12 off` are run with the engine's D12
switched off by routing scoped Solution Architect lines as excluded, which is what the workbook
does with them (Calc B11, unmapped).

Usage: parity.py [--cases golden|edge|all] [--only ID,...] [--keep]
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from decimal import Decimal as D
from pathlib import Path

import openpyxl

REPO = Path(__file__).resolve().parents[3]
V2 = REPO / "handoff_v2"
WORKBOOK = V2 / "sources" / "Estimating_Rule_Model.xlsx"
sys.path.insert(0, str(REPO / "backend"))
from app.engine import run  # noqa: E402

SEED = json.loads((V2 / "tests" / "v2_seed_expected.json").read_text())
PARAMS, RATES = SEED["params"], SEED["rates"]
# Inputs!A21:A33 rate roles → the rate-card role that prices them (decision RC)
RATE_ROLE_MAP = {"Business Analyst Consultant": "Consultant", "Offshore QA": "Offshore QA Engineer"}
MATRIX_ROLE_MAP = {"Offshore QA": "Offshore QA Engineer"}
MAX_PLATFORMS, MAX_ROWS, MAX_WEEKS = 6, 500, 52


def soffice() -> str:
    for name in ("soffice", "libreoffice"):
        path = shutil.which(name)
        if path:
            return path
    raise SystemExit("LibreOffice is not installed; the parity harness cannot run")


def write_case(case, target: Path, d12_off: bool):
    wb = openpyxl.load_workbook(WORKBOOK)
    inputs, scope = wb["Inputs"], wb["Scope"]
    deal = case["deal"]
    inputs["B4"] = deal["complexity"]
    inputs["B5"] = deal["risk"]
    inputs["B6"] = "Y" if deal["newLogo"] else "N"
    inputs["B7"] = deal["location"]
    # the platform list: the distinct platform texts of the lane lines, as written (the workbook's SUMIFS is
    # case-insensitive, so "Mulesoft" is listed once for both spellings); only lines with hours > 0 count
    labels = {k: str(v).strip().lower() for k, v in PARAMS["scopeRoleLabels"].items()}
    platforms = []
    for ln in case["lines"]:
        if D(str(ln["hours"])) > 0 and ln["role"].strip().lower() in (labels["developer"], labels["consultant"]):
            key = ln["platform"].strip().lower()
            if key not in [p.strip().lower() for p in platforms]:
                platforms.append(ln["platform"].strip())
    if len(platforms) > MAX_PLATFORMS:
        return None, f"engine-only: {len(platforms)} platforms > {MAX_PLATFORMS}"
    for i in range(MAX_PLATFORMS):
        inputs[f"B{11 + i}"] = platforms[i] if i < len(platforms) else None
    for row in range(21, 34):
        role = inputs[f"A{row}"].value
        inputs[f"B{row}"] = RATES[RATE_ROLE_MAP.get(role, role)]["bill"]
    for row in range(5, 5 + MAX_ROWS):
        for col in "ABCDEF":
            scope[f"{col}{row}"] = None
    if len(case["lines"]) > MAX_ROWS:
        return None, f"engine-only: {len(case['lines'])} lines > {MAX_ROWS}"
    sa_labels = {s.strip().lower() for s in PARAMS["staffing"]["solutionArchitectScopeLabels"]}
    for i, ln in enumerate(case["lines"]):
        r = 5 + i
        role = ln["role"]
        scope[f"A{r}"] = ln["platform"]
        scope[f"B{r}"] = f"ST-{i + 1:03d}"
        scope[f"C{r}"] = "parity"
        scope[f"D{r}"] = "parity"
        scope[f"E{r}"] = role
        scope[f"F{r}"] = float(ln["hours"])
    wb.save(target)
    return target, None


def recalc(src: Path, outdir: Path) -> Path:
    cmd = [soffice(), "--headless", "--norestore", "--convert-to", "xlsx", "--outdir", str(outdir), str(src)]
    env = {**os.environ, "HOME": str(outdir)}
    subprocess.run(cmd, check=True, capture_output=True, env=env, timeout=180)
    out = outdir / src.name
    if not out.exists():
        raise RuntimeError(f"LibreOffice produced no file for {src.name}")
    return out


def read_results(path: Path) -> dict:
    wb = openpyxl.load_workbook(path, data_only=True)
    calc, matrix, summary = wb["Calc"], wb["Matrix"], wb["Summary"]
    total_weeks = int(calc["B30"].value)
    phases = []
    for i, key in enumerate(("pre", "disc", "s0", "build", "uat", "train", "golive", "post")):
        r = 21 + i
        phases.append({"key": key, "weeks": int(calc[f"B{r}"].value), "start": int(calc[f"C{r}"].value), "end": int(calc[f"D{r}"].value)})
    rows = []
    for r in range(6, 44):
        role, platform = matrix[f"A{r}"].value, matrix[f"B{r}"].value
        hours = matrix[f"BD{r}"].value
        if not role or role == "" or not hours:
            continue
        weekly = [D(str(matrix.cell(row=r, column=4 + w).value or 0)) for w in range(total_weeks)]
        rows.append({"role": MATRIX_ROLE_MAP.get(role, role), "platform": platform, "hc": int(matrix[f"C{r}"].value or 0),
                     "weekly": weekly, "hours": D(str(hours)), "revenue": D(str(matrix[f"BF{r}"].value or 0))})
    return {
        "size": calc["B12"].value, "tier": int(calc["B15"].value), "builders": int(calc["B17"].value), "sprints": int(calc["B31"].value),
        "build_weeks": int(calc["B24"].value), "total_weeks": total_weeks, "phases": phases, "unmapped": D(str(calc["B11"].value)),
        "rows": rows, "staffed": D(str(matrix["BD44"].value)), "revenue": D(str(matrix["BF45"].value)),
        "contingency": D(str(matrix["BF48"].value)), "price": D(str(matrix["BF49"].value)),
        "shortfall": D(str(summary["B28"].value)),
    }


def engine_result(case, d12_off: bool):
    lines = []
    sa_labels = {s.strip().lower() for s in PARAMS["staffing"]["solutionArchitectScopeLabels"]}
    for i, ln in enumerate(case["lines"]):
        role = ln["role"]
        if d12_off and role.strip().lower() in sa_labels:
            role = f"{role} (D12 off)"              # an unrecognised role: excluded, as the workbook treats it
        lines.append({"id": f"L{i + 1}", "line_no": i + 1, "platform": ln["platform"], "role": role, "hours": ln["hours"]})
    return run(lines, case["deal"], PARAMS, RATES)


def compare(case, wb: dict, eng) -> list[str]:
    out = []
    d = eng.derived
    for name, got, want in (("size", d["size"], wb["size"]), ("tier", d["role_tier"], wb["tier"]), ("builders", d["builders"], wb["builders"]),
                            ("sprints", d["sprints"], wb["sprints"]), ("build_weeks", d["build_weeks"], wb["build_weeks"]),
                            ("total_weeks", d["total_weeks"], wb["total_weeks"])):
        if got != want:
            out.append(f"{name}: engine {got} != workbook {want}")
    for p, w in zip(eng.phases, wb["phases"]):
        if p.weeks != w["weeks"] or (p.weeks and (p.start, p.end) != (w["start"], w["end"])):
            out.append(f"phase {p.key}: engine ({p.weeks},{p.start},{p.end}) != workbook ({w['weeks']},{w['start']},{w['end']})")
    # rows matched by (role, platform label) as a multiset; the engine's platform labels are canonical, the
    # workbook's are the Inputs text, so compare on the canonical form of each label
    def canon_label(label):
        from app.engine import canon
        base, add = (label[:-len(" (additional)")], " (additional)") if label.endswith(" (additional)") else (label, "")
        return canon(base, PARAMS) + add if base not in ("All", "Migration Assessment") else base
    wb_rows = sorted(((r["role"], canon_label(r["platform"]), tuple(r["weekly"]), r["hours"], r["revenue"]) for r in wb["rows"]))
    en_rows = sorted(((r.staffing_role, canon_label(r.platform_scope), tuple(r.weekly), r.hours, r.revenue) for r in eng.rows))
    if wb_rows != en_rows:
        wb_keys = [(r[0], r[1]) for r in wb_rows]
        en_keys = [(r[0], r[1]) for r in en_rows]
        if wb_keys != en_keys:
            out.append(f"rows: engine {en_keys} != workbook {wb_keys}")
        else:
            for a, b in zip(en_rows, wb_rows):
                if a != b:
                    out.append(f"row {a[0]}/{a[1]}: engine weekly {[str(x) for x in a[2]]} h={a[3]} rev={a[4]} != workbook {[str(x) for x in b[2]]} h={b[3]} rev={b[4]}")
    t = eng.totals
    for name, got, want in (("staffed", t["staffed_hours"], wb["staffed"]), ("revenue", t["revenue"], wb["revenue"]),
                            ("contingency", t["contingency"], wb["contingency"]), ("price", t["revenue_with_contingency"], wb["price"])):
        if D(got).quantize(D("0.01")) != D(want).quantize(D("0.01")):
            out.append(f"{name}: engine {got} != workbook {want}")
    codes = {c.code for c in eng.checks}
    if ("LANE_SHORTFALL" in codes) != (wb["shortfall"] < 0):
        out.append(f"LANE_SHORTFALL: engine {'LANE_SHORTFALL' in codes} != workbook shortfall {wb['shortfall']}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default="all", choices=["golden", "edge", "all"])
    ap.add_argument("--only", default="")
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--report", default=str(V2 / "qa" / "parity" / "PARITY.md"))
    args = ap.parse_args()
    golden = {c["id"]: c for c in json.loads((V2 / "tests" / "v2_golden_cases.json").read_text())}
    edge = {c["id"]: c for c in json.loads((V2 / "qa" / "edge_cases" / "cases.json").read_text())}
    selected = {}
    if args.cases in ("golden", "all"):
        selected.update(golden)
    if args.cases in ("edge", "all"):
        selected.update(edge)
    if args.only:
        selected = {k: v for k, v in selected.items() if k in args.only.split(",")}
    workdir = Path(tempfile.mkdtemp(prefix="parity-"))
    results = []
    # the golden cases' own parity notes (handoff_v2/docs/13 §3): G-MS03 is LT-01 written with an alias the
    # workbook cannot list under P40 ("MuleSoft Anypoint Platform" is not "MuleSoft" to a SUMIFS), so the
    # workbook staffs it as an ordinary platform; G-UNK and G-7P are beyond the workbook
    golden_notes = {"G-MS03": "partial (alias: the workbook cannot normalise 'MuleSoft Anypoint Platform' to P40; the engine equals G-LT01)",
                    "G-UNK": "beyond the workbook (unknown platform listed on Inputs so the workbook also builds it)",
                    "G-7P": "no (7 platforms > 6)"}
    for case_id, case in selected.items():
        parity = case.get("workbook_parity", golden_notes.get(case_id, "yes"))
        d12_off = case_id in ("G-D12a", "G-D12b") or parity == "D12 off" or any(
            ln["role"].strip().lower() in {s.lower() for s in PARAMS["staffing"]["solutionArchitectScopeLabels"]} for ln in case["lines"])
        target, reason = write_case(case, workdir / f"{case_id}.xlsx", d12_off)
        if target is None:
            results.append((case_id, "engine-only", reason, []))
            print(f"{case_id:12} engine-only   {reason}")
            continue
        eng = engine_result(case, d12_off)
        if eng.derived["total_weeks"] > MAX_WEEKS:
            results.append((case_id, "engine-only", f"{eng.derived['total_weeks']} weeks > {MAX_WEEKS}", []))
            print(f"{case_id:12} engine-only   {eng.derived['total_weeks']} weeks > 52")
            continue
        out = recalc(target, workdir / "out")
        wb = read_results(out)
        problems = compare(case, wb, eng)
        note = "D12 off" if d12_off else ""
        if problems and parity.startswith(("partial", "no")):
            status = "explained"
            note = f"{parity}"
        elif problems:
            status = "DIFF"
        else:
            status = "match"
        results.append((case_id, status, note, problems))
        print(f"{case_id:12} {status:10} {note}  weeks={eng.derived['total_weeks']} staffed={eng.totals['staffed_hours']} price={eng.totals['revenue_with_contingency']}")
        for p in problems[:6]:
            print("     ", p)
    if not args.keep:
        shutil.rmtree(workdir, ignore_errors=True)
    matched = sum(1 for r in results if r[1] == "match")
    diff = [r for r in results if r[1] == "DIFF"]
    lines = ["# Workbook parity (Gate 3 §2)", "",
             f"Cases: {len(results)} · match: {matched} · explained (a documented divergence: alias or whitespace normalisation, D12, 7+ platforms): {sum(1 for r in results if r[1] == 'explained')} · "
             f"engine-only: {sum(1 for r in results if r[1] == 'engine-only')} · unexplained differences: {len(diff)}", "",
             "Each representable case was written into a copy of the real workbook (Inputs and Scope), recalculated "
             "headlessly with LibreOffice, and compared with the engine row by row (role, platform, weekly vector, hours, "
             "revenue), on the derived values, the phases and the totals to the cent.", "",
             "| Case | Result | Note | Differences |", "|---|---|---|---|"]
    for case_id, status, note, problems in results:
        lines.append(f"| {case_id} | {status} | {note} | {'<br>'.join(problems) if problems else '—'} |")
    Path(args.report).write_text("\n".join(lines) + "\n")
    print(f"\n{matched} match, {len(diff)} unexplained differences; report: {args.report}")
    return 1 if diff else 0


if __name__ == "__main__":
    sys.exit(main())
