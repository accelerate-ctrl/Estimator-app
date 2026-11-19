"""Check the restored release 2.0.0 export with formulas against export_cases.json (QA; make_expected.py builds it).

    cd backend && PYTHONPATH=$PWD DATABASE_URL= PGHOST=localhost PGPORT=5432 PGUSER=postgres PGPASSWORD=pg \
      PGDATABASE=estimator_qa ESTIMATOR_ENV=local ../.venv/bin/python ../handoff_v2/qa/refined/export_check/export_check.py

Writes estimates (owned by qa.export.check@zennify.com and a Margin Viewer) to the database it is given: estimator_qa, never
`estimator`. Needs LibreOffice (`soffice`) for the recalculation. For each of the five estimates, as a plain estimator and as a
Margin Viewer: the sheets and their order; the Full Estimate header row and the Total hours row; the Staffing header rows, its
rows and its footer, and no "Revenue by week" or "Cost by week" row; the cells that must be formulas; the figures as exported
(each cell's cached value, and its value after a LibreOffice recalculation) against the independent figures; then the three
edits of make_expected.py typed into copies, recalculated, against the totals worked out there. A plain estimator's file must
hold no cost: no Cost or Cost rate column, and the word "cost" in no part of the file.
"""
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import openpyxl
from fastapi.testclient import TestClient

from app.main import create_app

HERE = Path(__file__).resolve().parent
CASES = json.loads((HERE / "export_cases.json").read_text())
PLAIN = {"X-Dev-User": "qa.export.check@zennify.com"}
MV = {"X-Dev-User": "qa.export.mv@zennify.com"}
TOL = 0.005


def refuse_shared_database():
    if os.environ.get("PGDATABASE", "").strip() in ("", "estimator"):
        sys.exit("export_check.py: set PGDATABASE=estimator_qa (never the builder's `estimator`)")


def grant_mv(client):
    """The Margin Viewer is a role an Administrator grants; in a QA database the probe grants it directly."""
    import psycopg
    from app import config
    with psycopg.connect(config.conninfo(), autocommit=True) as c:
        c.execute("INSERT INTO auth.app_user (user_id, email) VALUES (%s, %s) ON CONFLICT (user_id) DO NOTHING", (MV["X-Dev-User"],) * 2)
        c.execute("INSERT INTO auth.user_role (user_id, role_code, granted_by) VALUES (%s, 'MARGIN_VIEWER', 'qa export check') ON CONFLICT DO NOTHING", (MV["X-Dev-User"],))


def build(client, name, case, who):
    e = client.post("/api/estimates", headers=who, json={"estimate_name": f"Export check {name}", "client_name": "QA synthetic"}).json()
    rev = e["revisions"][0]["revision_id"]
    for i, l in enumerate(case["lines"], start=1):
        if l[0] == "custom":
            r = client.post(f"/api/revisions/{rev}/lines/custom", headers=who, json={"template_name": f"Synthetic item {i}", "platform": l[1], "role": l[2],
                            "level_1_hours": l[3], "level_2_hours": l[3], "level_3_hours": l[3], "selected_complexity": 2, "quantity": 1,
                            "estimating_factor": "Fixed Estimate"})
        else:
            r = client.post(f"/api/revisions/{rev}/lines", headers=who, json={"si_id": l[1], "selected_complexity": l[2], "quantity": l[3]})
            if r.status_code == 201 and l[4] is not None:
                client.patch(f"/api/lines/{r.json()['line_id']}", headers=who, json={"adjusted_hours": l[4]})
        assert r.status_code == 201, r.text
    d = case["deal"]
    c = client.post(f"/api/revisions/{rev}/calculate", headers=who, json={"complexity": d["complexity"], "risk": d["risk"], "new_logo": d["newLogo"], "location": d["location"]})
    assert c.status_code == 200, c.text
    x = client.post(f"/api/revisions/{rev}/export", headers=who)
    assert x.status_code == 201, x.text
    return client.get(x.json()["download_url"], headers=who).content


def recalc(path: Path) -> Path:
    out = Path(tempfile.mkdtemp())
    subprocess.run(["soffice", "--headless", "--norestore", "--calc", "--convert-to", "xlsx", "--outdir", str(out), str(path)], check=True,
                   capture_output=True, timeout=300, env={**os.environ, "HOME": str(out)})
    return out / path.name


def near(a, b):
    try:
        return abs(float(a) - float(b)) <= TOL
    except (TypeError, ValueError):
        return False


def is_formula(v):
    return isinstance(v, str) and v.startswith("=")


class Book:
    """The places the checks read, found by their labels (never by fixed cells beyond the reference layout's rows)."""

    def __init__(self, path):
        self.f = openpyxl.load_workbook(path)
        self.v = openpyxl.load_workbook(path, data_only=True)

    # Full Estimate
    def fe(self):
        ws = self.f["Full Estimate"]
        hdr = [c.value for c in ws[5]]
        total_row = next(r for r in range(6, ws.max_row + 1) if ws.cell(r, 1).value == "Total hours")
        return ws, hdr, total_row, hdr.index("Resolved Hours") + 1

    # Staffing
    def st(self):
        ws = self.f["Staffing"]
        h1 = [c.value for c in ws[3]]
        weeks = {c.value: c.column for c in ws[4] if isinstance(c.value, (int, float))}
        cols = {v: i + 1 for i, v in enumerate(h1) if isinstance(v, str)}
        foot = next(r for r in range(5, ws.max_row + 1) if ws.cell(r, 1).value == "Total hours")
        return ws, h1, weeks, cols, foot

    def summary_row(self, label):
        """The Summary row labelled `label`: exactly, else `label` followed by a parenthesis (2.0.0's "Contingency (5.00 %
        for Medium risk)"); never "Contingency %", the rate."""
        ws = self.f["Summary"]
        texts = {r: str(ws.cell(r, 1).value or "").strip() for r in range(1, ws.max_row + 1)}
        return (next((r for r, t in texts.items() if t == label), None)
                or next((r for r, t in texts.items() if t.startswith(label + " (")), None))


def check_structure(b: Book, exp, cost_shown, fail):
    if b.f.sheetnames != exp["sheets"]:
        fail(f"sheets {b.f.sheetnames} != {exp['sheets']}")
        return False
    ws, hdr, total_row, hcol = b.fe()
    want = exp["full_estimate"]["headers_in_order"]
    got = [h for h in hdr if h in want]
    if got != want:
        fail(f"Full Estimate header row 5: {hdr} lacks or reorders {want}")
    if total_row != 6 + exp["full_estimate"]["lines"]:
        fail(f"Full Estimate: Total hours in row {total_row}, expected {6 + exp['full_estimate']['lines']}")
    if not is_formula(ws.cell(total_row, hcol).value):
        fail("Full Estimate: the Total hours cell is not a formula")
    st, h1, weeks, cols, foot = b.st()
    if h1[:3] != ["Role", "Platform", "HC"]:
        fail(f"Staffing row 3 starts {h1[:3]}")
    if sorted(weeks) != list(range(1, exp["staffing"]["weeks"] + 1)):
        fail(f"Staffing row 4: weeks {sorted(weeks)}, expected 1..{exp['staffing']['weeks']}")
    after = exp["staffing"]["after_weeks_cost" if cost_shown else "after_weeks_plain"]
    tail = [v for v in h1 if v in ("Total", "Bill rate", "Revenue", "Cost rate", "Cost")]
    if tail != after:
        fail(f"Staffing: the columns after the weeks are {tail}, expected {after}")
    n_rows = foot - 5
    if n_rows != len(exp["staffing"]["rows"]):
        fail(f"Staffing: {n_rows} rows, expected {len(exp['staffing']['rows'])}")
    labels = [str(st.cell(r, 1).value or "") for r in range(1, st.max_row + 1)]
    for bad in exp["staffing"]["no_rows_labelled"]:
        if any(l.startswith(bad) for l in labels):
            fail(f"Staffing has a '{bad}' row (the owner: none)")
    need = ["Total", "Revenue"] + (["Cost"] if cost_shown else [])
    for r in range(5, foot):
        for h in need:
            if h in cols and not is_formula(st.cell(r, cols[h]).value):
                fail(f"Staffing row {r} ({st.cell(r, 1).value}): {h} is not a formula")
                break
    for w, col in weeks.items():
        if not is_formula(st.cell(foot, col).value):
            fail(f"Staffing footer: week {w} total is not a formula")
            break
    for h in need:
        if h in cols and not is_formula(st.cell(foot, cols[h]).value):
            fail(f"Staffing footer: the {h} total is not a formula")
    for label in ("Total hours", "Contingency", "Revenue with contingency", "Price"):
        r = b.summary_row(label)
        if r is None:
            fail(f"Summary has no '{label}' row")
        elif not is_formula(b.f["Summary"].cell(r, 2).value):
            fail(f"Summary: '{label}' is not a formula")
    if b.summary_row("Include contingency") is None:
        fail("Summary has no 'Include contingency' cell")
    return True


def check_figures(path: Path, exp, cost_shown, fail, label):
    """The figures read from `path` (a recalculated file) against the expected ones."""
    b = Book(path)
    ws, hdr, total_row, hcol = b.fe()
    v = b.v["Full Estimate"]
    if not near(v.cell(total_row, hcol).value, exp["total_hours"]):
        fail(f"{label}: Full Estimate total {v.cell(total_row, hcol).value} != {exp['total_hours']}")
    st, h1, weeks, cols, foot = b.st()
    sv = b.v["Staffing"]
    if "grand_total" in exp and not near(sv.cell(foot, cols["Total"]).value, exp["grand_total"]):
        fail(f"{label}: Staffing grand total {sv.cell(foot, cols['Total']).value} != {exp['grand_total']}")
    if "revenue" in exp and not near(sv.cell(foot, cols["Revenue"]).value, exp["revenue"]):
        fail(f"{label}: Staffing revenue total {sv.cell(foot, cols['Revenue']).value} != {exp['revenue']}")
    if cost_shown and "cost" in exp and not near(sv.cell(foot, cols["Cost"]).value, exp["cost"]):
        fail(f"{label}: Staffing cost total {sv.cell(foot, cols['Cost']).value} != {exp['cost']}")
    s = b.v["Summary"]
    for key, row_label in (("summary_total_hours", "Total hours"), ("contingency", "Contingency"), ("revenue_with_contingency", "Revenue with contingency"),
                           ("price", "Price")):
        if key in exp:
            r = b.summary_row(row_label)
            if r is None or not near(s.cell(r, 2).value, exp[key]):
                fail(f"{label}: Summary '{row_label}' {s.cell(r, 2).value if r else None} != {exp[key]}")
    return b


def run_case(client, name, exp, who, cost_shown, work: Path):
    fails = []
    fail = fails.append
    data = build(client, name, exp, who)
    path = work / f"{name}_{'mv' if cost_shown else 'plain'}.xlsx"
    path.write_bytes(data)
    b = Book(path)
    if not check_structure(b, exp, cost_shown, fail):
        return fails
    # as exported: cached values and recalculated values against the independent figures
    base = {"total_hours": exp["full_estimate"]["total_hours"], "summary_total_hours": exp["summary"]["total_hours"],
            "grand_total": exp["staffing"]["staffed_hours"], "revenue": exp["staffing"]["revenue"], "cost": exp["staffing"]["cost"]}
    # cached values: a file written without them shows blanks until it is recalculated (a preview, a viewer that does not
    # recalculate); reported as a note, not a failure, since Excel recalculates on opening
    check_figures(path, base, cost_shown, lambda m: fails.append("NOTE " + m), "as exported (cached values)")
    check_figures(recalc(path), base, cost_shown, fail, "as exported (recalculated)")
    st, h1, weeks, cols, foot = b.st()
    rows = {(st.cell(r, 1).value, st.cell(r, 2).value): r for r in range(5, foot)}
    for x in exp["staffing"]["rows"]:
        r = rows.get((x["role"], x["platform"]))
        if r is None:
            fail(f"Staffing has no row {x['role']} / {x['platform']}")
            continue
        sv = b.v["Staffing"]
        if not near(sv.cell(r, cols["Total"]).value, x["hours"]) or not near(sv.cell(r, cols["Revenue"]).value, x["revenue"]):
            fail(f"Staffing {x['role']} / {x['platform']}: {sv.cell(r, cols['Total']).value} h, {sv.cell(r, cols['Revenue']).value} != {x['hours']} h, {x['revenue']}")
    try:
        edits(b, path, exp, rows, cols, weeks, foot, cost_shown, fail, work)
    except Exception as e:                                   # noqa: BLE001 - a missing place is a failure, not a crash
        fail(f"the edits could not be made: {type(e).__name__}: {e}")
    if not cost_shown:
        z = zipfile.ZipFile(path)
        hits = [n for n in z.namelist() if re.search(rb"cost", z.read(n), re.I)]
        if hits:
            fail(f"plain estimator: 'cost' in {hits}")
    return fails


def edits(b, path, exp, rows, cols, weeks, foot, cost_shown, fail, work):
    # (a) line 1's Resolved Hours typed over
    ed = exp["edits"]
    wb = openpyxl.load_workbook(path)
    ws, hdr, total_row, hcol = Book(path).fe()
    wb["Full Estimate"].cell(6, hcol).value = float(exp["full_estimate"]["resolved_hours"][0]) + 10
    pa = work / f"{path.stem}_a.xlsx"; wb.save(pa)
    check_figures(recalc(pa), {"total_hours": ed["a_line_hours_plus_10"]["total_hours"], "summary_total_hours": ed["a_line_hours_plus_10"]["summary_total_hours"],
                               "grand_total": ed["a_line_hours_plus_10"]["staffed_hours"], "revenue": ed["a_line_hours_plus_10"]["revenue"]},
                  cost_shown, fail, "(a) line 1 +10 h")
    # (b) the first staffing row's week-1 cell typed over
    x0 = exp["staffing"]["rows"][ed["b_staffing_week1_plus_5"]["row"]]
    r0 = rows.get((x0["role"], x0["platform"]))
    wb = openpyxl.load_workbook(path)
    wb["Staffing"].cell(r0, weeks[1]).value = x0["weekly"][0] + 5
    pb = work / f"{path.stem}_b.xlsx"; wb.save(pb)
    e = ed["b_staffing_week1_plus_5"]
    bb = check_figures(recalc(pb), {"total_hours": exp["full_estimate"]["total_hours"], "grand_total": e["grand_total"], "revenue": e["revenue_total"],
                                    "cost": e["cost_total"]}, cost_shown, fail, "(b) staffing week 1 +5 h")
    sv = bb.v["Staffing"]
    if not near(sv.cell(r0, cols["Total"]).value, e["row_total"]):
        fail(f"(b): the row total {sv.cell(r0, cols['Total']).value} != {e['row_total']}")
    if not near(sv.cell(foot, weeks[1]).value, e["week1_total"]):
        fail(f"(b): week 1's total {sv.cell(foot, weeks[1]).value} != {e['week1_total']}")
    if not near(sv.cell(r0, cols["Revenue"]).value, e["row_revenue"]):
        fail(f"(b): the row revenue {sv.cell(r0, cols['Revenue']).value} != {e['row_revenue']}")
    if cost_shown and not near(sv.cell(r0, cols["Cost"]).value, e["row_cost"]):
        fail(f"(b): the row cost {sv.cell(r0, cols['Cost']).value} != {e['row_cost']}")
    # (c) the Include contingency cell
    inc = Book(path).summary_row("Include contingency")
    if inc is None:
        fail("(c) not made: there is no Include contingency cell")
        return
    for answer, want in ed["c_include_contingency"].items():
        wb = openpyxl.load_workbook(path)
        wb["Summary"].cell(inc, 2).value = answer
        pc = work / f"{path.stem}_c_{answer}.xlsx"; wb.save(pc)
        check_figures(recalc(pc), {"total_hours": exp["full_estimate"]["total_hours"], **want}, cost_shown, fail, f"(c) Include contingency {answer}")


def main():
    refuse_shared_database()
    work = Path(tempfile.mkdtemp(prefix="export_check_"))
    bad = 0
    with TestClient(create_app()) as client:
        grant_mv(client)
        for name, exp in CASES.items():
            for who, cost_shown in ((PLAIN, False), (MV, True)):
                f = run_case(client, name, exp, who, cost_shown, work)
                bad += any(not x.startswith("NOTE ") for x in f)
                f = sorted(f, key=lambda x: x.startswith("NOTE "))
                print(f"{'PASS' if not any(not x.startswith('NOTE ') for x in f) else 'FAIL'}  {name} ({'Margin Viewer' if cost_shown else 'plain estimator'})")
                for x in f[:14]:
                    print("       ", x[:300])
    print(f"\n{2 * len(CASES) - bad} of {2 * len(CASES)} exports pass (files in {work})")
    shutil.rmtree(work, ignore_errors=True) if not bad else None
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
