"""API-009, API-010, API-015 and API-016 of handoff_v2/docs/13 §6: Try changes writes nothing, Clear
all removes every line with its confirmation and its records, the export carries the full estimate
on five sheets with cost only for Margin Viewers, and the connector describes version 2."""
import io
from decimal import Decimal as D

import openpyxl
from openpyxl.utils import get_column_letter
from conftest import TESTER, grant, make_estimate, calculate
from app.mcp.tools import CATALOGUE
from app.mcp.server import INSTRUCTIONS
from app.modules import calculation
from test_v2_api import MARGIN_VIEWER, build, margin_viewer  # noqa: F401 (fixture)

OUTPUT_TABLES = ("estimate.calculation_run", "estimate.calculation_result", "estimate.phase_allocation", "estimate.staffing_row",
                 "estimate.role_allocation", "estimate.line_allocation", "estimate.estimate_line", "estimate.estimate_revision",
                 "insight.estimate_event", "audit.audit_event")


def _counts(conn):
    return {t: conn.execute(f"SELECT count(*) AS n FROM {t}").fetchone()["n"] for t in OUTPUT_TABLES}


def _shape(fe):
    """What a calculation and a Try of the same lines and settings must share: every row's figures,
    the phases and the totals, independent of run id, staleness and quantisation of the display."""
    return {
        "rows": [(r["staffing_role"], r["platform_scope"], r["row_type"], r["headcount"], D(str(r["hours"])), D(str(r["revenue"])),
                  [D(str(w)) for w in r["weekly_hours"]]) for r in fe["rows"]],
        "phases": [(p["key"], p["weeks"], p["start_week"], p["end_week"]) for p in fe["phases"]],
        "derived": {k: fe["derived"][k] for k in ("size", "role_tier", "builders", "sprints", "build_weeks", "total_weeks")},
        "totals": {k: D(str(fe["totals"][k])) for k in ("scope_hours", "build_hours", "staffed_hours", "revenue", "contingency_pct",
                                                        "contingency", "revenue_with_contingency", "margin")},
    }


# ---- API-009: Try changes ------------------------------------------------------

def test_api_009_try_changes_equals_a_calculation_and_writes_nothing(client, conn, writer):
    est, rev = build(client, "G-T02")
    assert calculate(client, rev, TESTER).status_code == 200
    before = _counts(conn)
    tried_settings = {"complexity": "High", "risk": "High", "new_logo": True, "location": "Offshore"}
    r = client.post(f"/api/revisions/{rev}/try", headers=TESTER, json=tried_settings)
    assert r.status_code == 200, r.text
    body = r.json()
    assert _counts(conn) == before, "Try changes wrote a row"
    assert body["current"]["settings"] == {"complexity": "Medium", "risk": "Low", "new_logo": False, "location": "Onshore"}
    assert body["tried"]["settings"] == tried_settings and body["tried"]["run_id"] is None and body["tried"]["stale"] is False
    assert body["delta"]["has_current"] is True
    # the delta is tried minus current on the totals, per row and on the derived values
    assert D(str(body["delta"]["totals"]["revenue_with_contingency"])) == \
        D(str(body["tried"]["totals"]["revenue_with_contingency"])) - D(str(body["current"]["totals"]["revenue_with_contingency"]))
    # the derived values: a number's delta is a number (role_tier 1..3, doc 09 §5.2), a label's is before/after
    assert body["tried"]["derived"]["role_tier"] == 3   # High complexity sets the top tier
    assert body["delta"]["derived"]["role_tier"] == body["tried"]["derived"]["role_tier"] - body["current"]["derived"]["role_tier"]
    assert body["delta"]["derived"]["size"] == {"before": body["current"]["derived"]["size"], "after": body["tried"]["derived"]["size"],
                                                 "changed": body["current"]["derived"]["size"] != body["tried"]["derived"]["size"]}
    for key, drow in body["delta"]["rows"].items():
        cur = next((x for x in body["current"]["rows"] if x["row_key"] == key), None)
        new = next((x for x in body["tried"]["rows"] if x["row_key"] == key), None)
        assert D(str(drow["hours"])) == D(str(new["hours"] if new else 0)) - D(str(cur["hours"] if cur else 0))
    # tried equals the calculation with those settings
    assert client.put(f"/api/revisions/{rev}/settings", headers=TESTER, json={
        "overall_complexity": "High", "risk_level": "High", "new_logo": True, "delivery_location": "Offshore"}).status_code == 200
    calc = calculate(client, rev, TESTER).json()["full_estimate"]
    assert _shape(calc) == _shape(body["tried"])
    # the contingency moved with the risk: High risk is the higher percentage
    assert D(str(body["tried"]["totals"]["contingency_pct"])) > D(str(body["current"]["totals"]["contingency_pct"]))


def test_api_009_try_a_subset_of_settings_takes_the_rest_from_the_revision(client, conn, writer):
    # a caller (the connector) varies one setting without restating the other three
    est, rev = build(client, "G-T02")
    assert calculate(client, rev, TESTER).status_code == 200
    before = _counts(conn)
    one = client.post(f"/api/revisions/{rev}/try", headers=TESTER, json={"risk": "High"})
    assert one.status_code == 200, one.text
    full = client.post(f"/api/revisions/{rev}/try", headers=TESTER,
                       json={"complexity": "Medium", "risk": "High", "new_logo": False, "location": "Onshore"}).json()
    assert one.json()["tried"]["settings"] == {"complexity": "Medium", "risk": "High", "new_logo": False, "location": "Onshore"}
    assert _shape(one.json()["tried"]) == _shape(full["tried"])
    nothing = client.post(f"/api/revisions/{rev}/try", headers=TESTER, json={}).json()
    assert nothing["tried"]["settings"] == nothing["current"]["settings"] and _shape(nothing["tried"]) == _shape(nothing["current"])
    assert _counts(conn) == before, "Try changes wrote a row"
    assert client.post(f"/api/revisions/{rev}/try", headers=TESTER, json={"risk": "Extreme"}).status_code == 422


def test_api_009_try_needs_lines_and_the_owner_and_reads_a_frozen_revision(client, conn, writer):
    est, rev = make_estimate(client)
    r = client.post(f"/api/revisions/{rev}/try", headers=TESTER, json={"complexity": "Low", "risk": "Low", "new_logo": False, "location": "Onshore"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "NO_LINES"
    est, rev = build(client, "G-T02")
    # Try changes is offered once the revision has a run (PLAN §52.5): before that the gates refuse it (G5)
    r = client.post(f"/api/revisions/{rev}/try", headers=TESTER, json={"complexity": "Low", "risk": "Low", "new_logo": False, "location": "Onshore"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "ESTIMATE_GATES_FAILED"
    assert [g["id"] for g in r.json()["detail"]["gates"] if not g["ok"]] == ["G5"]
    assert calculate(client, rev, TESTER).status_code == 200
    other = {"X-Dev-User": "someone.else@zennify.com"}
    grant(conn, "someone.else@zennify.com", "ESTIMATOR")
    r = client.post(f"/api/revisions/{rev}/try", headers=other, json={"complexity": "Low", "risk": "Low", "new_logo": False, "location": "Onshore"})
    assert r.status_code == 403
    # a superseded revision can still be tried: Try reads
    new_rev = client.post(f"/api/estimates/{est}/revisions", headers=TESTER).json()["revision_id"]
    assert new_rev != rev
    r = client.post(f"/api/revisions/{rev}/try", headers=TESTER, json={"complexity": "Low", "risk": "Low", "new_logo": False, "location": "Onshore"})
    assert r.status_code == 200 and r.json()["tried"]["derived"]["total_weeks"] >= 1
    r = client.post(f"/api/revisions/{rev}/try", headers=TESTER, json={"complexity": "Enormous", "risk": "Low", "new_logo": False, "location": "Onshore"})
    assert r.status_code == 422


# ---- API-010: Clear all --------------------------------------------------------

def test_api_010_clear_all_removes_every_line_with_its_records(client, conn, writer):
    est, rev = build(client, "G-LT01")
    for si in ("SI-DC-037", "SI-DC-038", "SI-DC-039", "SI-DC-040"):
        assert client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": si, "quantity": 1}).status_code == 201
    assert len(client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"]) == 14
    run_id = calculate(client, rev, TESTER).json()["run_id"]
    r = client.post(f"/api/revisions/{rev}/lines/clear", headers=TESTER, json={})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "CONFIRM_REQUIRED"
    assert len(client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"]) == 14
    r = client.post(f"/api/revisions/{rev}/lines/clear", headers=TESTER, json={"confirm": True})
    assert r.status_code == 200 and r.json()["removed"] == 14
    payload = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    # the run is kept and the revision reads as stale; with no lines the scope fails gate G4, so the full
    # estimate of that run is withdrawn (not served), and nothing of it is: no weeks, no derived size
    assert payload["lines"] == [] and payload["calculation_stale"] is True and payload["latest_run"]["run_id"] == run_id
    assert payload["full_estimate"] is None and payload["full_estimate_withdrawn"]["code"] == "GATES_FAILED"
    assert payload["full_estimate_withdrawn"]["run_id"] == run_id
    assert payload["latest_run"]["total_weeks"] is None and payload["overall_size"] is None
    assert conn.execute("SELECT count(*) AS n FROM insight.estimate_event WHERE revision_id = %s AND event_type = 'LINE_REMOVED'",
                        (rev,)).fetchone()["n"] == 14
    assert conn.execute("SELECT count(*) AS n FROM audit.audit_event WHERE action = 'CLEAR_LINES' AND entity_id = %s",
                        (str(rev),)).fetchone()["n"] == 1
    # the stored run is untouched and still reconciles (SCH check 7)
    assert conn.execute("SELECT count(*) AS n FROM estimate.line_allocation WHERE run_id = %s", (run_id,)).fetchone()["n"] == 14
    calculation.reconcile(conn, run_id)
    r = client.post(f"/api/revisions/{rev}/lines/clear", headers=TESTER, json={"confirm": True})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "NOTHING_TO_CLEAR"


def test_api_010_clear_all_refuses_a_frozen_revision_and_another_owner(client, conn, writer):
    est, rev = build(client, "G-T02")
    other = {"X-Dev-User": "someone.else@zennify.com"}
    grant(conn, "someone.else@zennify.com", "ESTIMATOR")
    r = client.post(f"/api/revisions/{rev}/lines/clear", headers=other, json={"confirm": True})
    assert r.status_code == 403
    client.post(f"/api/estimates/{est}/revisions", headers=TESTER)
    r = client.post(f"/api/revisions/{rev}/lines/clear", headers=TESTER, json={"confirm": True})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "REVISION_IMMUTABLE"
    assert len(client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"]) == 2


# ---- API-015: the export -------------------------------------------------------

COST_WORDS = ("cost rate", "cost", "margin before contingency")


def _workbook(client, rev, headers):
    export = client.post(f"/api/revisions/{rev}/export", headers=headers).json()
    assert export["status"] == "DONE" and export["calculated"] is True, export
    return openpyxl.load_workbook(io.BytesIO(client.get(export["download_url"], headers=headers).content))


def _cells(wb):
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                if c.value is not None:
                    yield ws.title, c.coordinate, c.value


def test_api_015_the_export_carries_the_full_estimate_on_five_sheets(client, conn, writer, margin_viewer):
    est, rev = build(client, "G-LT01", headers=MARGIN_VIEWER)
    fe = calculate(client, rev, MARGIN_VIEWER).json()["full_estimate"]
    wb = _workbook(client, rev, MARGIN_VIEWER)
    assert wb.sheetnames == ["Full Estimate", "Summary", "Phases", "Staffing", "Lines traced"]
    phases = wb["Phases"]
    assert [phases.cell(row=r, column=1).value for r in range(4, 12)] == [p["label"] for p in fe["phases"]]
    assert [phases.cell(row=r, column=2).value for r in range(4, 12)] == [p["weeks"] for p in fe["phases"]]
    assert phases["A12"].value == "Total weeks" and phases["B12"].value == "=SUM(B4:B11)"
    staffing = wb["Staffing"]
    weeks = fe["derived"]["total_weeks"]
    # the staffing plan's layout (PLAN.md §50): Role, Platform, HC, a column a week, Total, then the money
    header = [c.value for c in staffing[3]]
    assert header[:3] == ["Role", "Platform", "HC"] and header[3 + weeks:] == ["Total", "Bill rate", "Revenue", "Cost rate", "Cost"]
    assert [c.value for c in staffing[4]][3:3 + weeks] == list(range(1, weeks + 1))
    # the groups over the weeks are the phases, the Build weeks one group a sprint of the rule set's P2 weeks
    groups = {staffing.cell(row=3, column=3 + w).value: w for w in range(weeks, 0, -1) if staffing.cell(row=3, column=3 + w).value}
    bp = next(p for p in fe["phases"] if p["key"] == "build")
    assert fe["sprints"] and sum(sp["weeks"] for sp in fe["sprints"]) == bp["weeks"] == fe["derived"]["build_weeks"]
    assert len(fe["sprints"]) == fe["derived"]["sprints"] and all(sp["weeks"] == 2 for sp in fe["sprints"])
    assert [groups[sp["label"]] for sp in fe["sprints"]] == [sp["start_week"] for sp in fe["sprints"]]
    assert [groups[p["label"]] for p in fe["phases"] if p["weeks"] and p["key"] != "build"] == \
        [p["start_week"] for p in fe["phases"] if p["weeks"] and p["key"] != "build"]
    assert "Build" not in groups
    assert staffing.cell(row=4, column=3 + bp["start_week"]).fill.fgColor.rgb.endswith("D9EAD3")
    # a one-week phase's header fits its longest word: its column is widened, the others stay narrow
    train = next(p for p in fe["phases"] if p["key"] == "train")
    assert train["weeks"] == 1
    width = staffing.column_dimensions[get_column_letter(3 + train["start_week"])].width
    assert width >= len("Training") * 1.2 + 1.5 > staffing.column_dimensions[get_column_letter(3 + bp["start_week"])].width == 6.5
    tot = 4 + weeks
    last = 4 + len(fe["rows"])
    for i, row in enumerate(fe["rows"], start=5):
        assert [staffing.cell(row=i, column=c).value for c in (1, 2, 3, tot, tot + 2, tot + 3, tot + 4)] == \
            [row["staffing_role"], row["platform_scope"], row["headcount"], float(row["hours"]), float(row["revenue"]), float(row["cost_rate"]), float(row["cost"])]
        assert [staffing.cell(row=i, column=4 + w).value or 0 for w in range(weeks)] == [float(x) for x in row["weekly_hours"]]
    assert staffing.cell(row=last + 1, column=1).value == "Total hours" and staffing.cell(row=last + 1, column=1).font.italic
    T, WK = get_column_letter(tot), get_column_letter(4)
    assert staffing.cell(row=last + 1, column=tot).value == f"=SUM({T}5:{T}{last})" and staffing.cell(row=last + 1, column=4).value == f"=SUM(D5:D{last})"
    R = get_column_letter(tot + 1)
    assert staffing.cell(row=last + 2, column=1).value == "Revenue by week" and staffing.cell(row=last + 2, column=4).value == f"=SUMPRODUCT({WK}5:{WK}{last},{R}5:{R}{last})"
    assert staffing.cell(row=last + 3, column=tot + 2).value == float(fe["totals"]["revenue_with_contingency"])
    assert staffing.cell(row=last + 4, column=1).value == "Cost by week"
    # the phases sheet lists the Build sprints the plan heads its weeks with
    assert phases["A14"].value == "Build sprint" and [phases.cell(row=15 + i, column=1).value for i in range(len(fe["sprints"]))] == [sp["label"] for sp in fe["sprints"]]
    traced = wb["Lines traced"]
    assert [c.value for c in traced[3]] == ["Line", "SI_ID", "Scope Item", "Platform", "Role", "Scope hours", "Route", "Staffed hours", "Revenue", "Cost"]
    assert [traced.cell(row=r, column=1).value for r in range(4, 4 + len(fe["lines"]))] == [l["line_no"] for l in fe["lines"]]
    assert traced.cell(row=4 + len(fe["lines"]), column=10).value == f"=SUM(J4:J{3 + len(fe['lines'])})"
    summary = {r[0].value: r[1].value for r in wb["Summary"].iter_rows(min_row=3) if r[0].value}
    assert summary["Staffed hours"] == float(fe["totals"]["staffed_hours"]) and summary["Revenue with contingency"] == float(fe["totals"]["revenue_with_contingency"])
    assert summary["Cost"] == float(fe["totals"]["cost"]) and summary["Rule set"] == "v2.0.0" and summary["Rate card"] == "PSA-2026-10-16"
    assert summary["Overall size"] == "Small" and "Risk level (sets contingency)" in summary


def test_api_015_a_non_margin_viewer_gets_no_cost_in_any_cell(client, conn, writer, margin_viewer):
    est, rev = build(client, "G-LT01")

    calculate(client, rev, TESTER)
    wb = _workbook(client, rev, TESTER)
    assert wb.sheetnames == ["Full Estimate", "Summary", "Phases", "Staffing", "Lines traced"]
    for title, coord, value in _cells(wb):
        if isinstance(value, str):
            low = value.lower()
            assert not any(low == w or low.startswith(w + " ") for w in COST_WORDS), (title, coord, value)
    assert [c.value for c in wb["Lines traced"][3]] == ["Line", "SI_ID", "Scope Item", "Platform", "Role", "Scope hours", "Route", "Staffed hours", "Revenue"]
    summary = {r[0].value: r[1].value for r in wb["Summary"].iter_rows(min_row=3) if r[0].value}
    assert "Gross margin" in summary and "Cost" not in summary and "Margin before contingency" not in summary
    # and the rows carry exactly the visible fields: the week columns start right after Revenue, so there is
    # no column a cost rate or a cost could sit in, and every figure printed is one the viewer may see
    fe = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["full_estimate"]
    assert not any(k in r for r in fe["rows"] for k in ("cost", "cost_rate"))
    staffing, weeks = wb["Staffing"], fe["derived"]["total_weeks"]
    assert [c.value for c in staffing[3]][3 + weeks:] == ["Total", "Bill rate", "Revenue"]
    for i, row in enumerate(fe["rows"], start=5):
        assert [staffing.cell(row=i, column=c).value for c in (1, 2, 3, 4 + weeks, 5 + weeks, 6 + weeks)] == \
            [row["staffing_role"], row["platform_scope"], row["headcount"], float(row["hours"]), float(row["bill_rate"]), float(row["revenue"])]
        assert [staffing.cell(row=i, column=4 + w).value or 0 for w in range(weeks)] == [float(x) for x in row["weekly_hours"]]
        assert staffing.cell(row=i, column=7 + weeks).value is None
    foot = [staffing.cell(row=r, column=1).value for r in range(5 + len(fe["rows"]), 9 + len(fe["rows"]))]
    assert foot[:3] == ["Total hours", "Revenue by week", "Revenue with 5.00 % contingency"] and "Cost by week" not in foot
    traced = wb["Lines traced"]
    for i, tl in enumerate(fe["lines"], start=4):
        assert traced.cell(row=i, column=9).value == float(tl["revenue"]) and traced.cell(row=i, column=10).value is None


# ---- API-016: the connector ----------------------------------------------------

def test_api_016_the_connector_describes_version_2(client, writer):
    assert "HOURS ONLY" not in INSTRUCTIONS and "full estimate" in INSTRUCTIONS
    tools = {t.name: t for t in CATALOGUE}
    assert "overall_size" not in tools["set_revision_settings"].properties
    assert set(tools["set_revision_settings"].required) == {"revision_id", "overall_complexity", "risk_level", "new_logo", "delivery_location"}
    assert tools["try_revision_settings"].path == "/api/revisions/{revision_id}/try" and tools["try_revision_settings"].writes is False
    assert tools["clear_revision_lines"].path == "/api/revisions/{revision_id}/lines/clear"
    assert tools["clear_revision_lines"].writes is True and tools["clear_revision_lines"].destructive is True
    # that each path is a route this application serves is proven by calling it: test_mcp_catalogue_walk.py
    # walks try_revision_settings and clear_revision_lines with the rest of the catalogue
    url, query, body = tools["try_revision_settings"].split(
        {"revision_id": "r1", "complexity": "High", "risk": "High", "new_logo": True, "location": "Offshore"})
    assert url == "/api/revisions/r1/try" and body == {"complexity": "High", "risk": "High", "new_logo": True, "location": "Offshore"}
    url, query, body = tools["clear_revision_lines"].split({"revision_id": "r1", "confirm": True})
    assert url == "/api/revisions/r1/lines/clear" and body == {"confirm": True}


# ---- TRD-V2-EXP-003: no matching run ------------------------------------------

def test_exp_003_without_a_matching_run_the_v2_sheets_say_calculate(client, writer):
    est, rev = build(client, "G-T02")
    export = client.post(f"/api/revisions/{rev}/export", headers=TESTER).json()
    assert export["calculated"] is False
    wb = openpyxl.load_workbook(io.BytesIO(client.get(export["download_url"], headers=TESTER).content))
    assert wb.sheetnames == ["Full Estimate", "Summary", "Phases", "Staffing", "Lines traced"]
    for name in ("Phases", "Staffing", "Lines traced"):
        assert wb[name]["A2"].value == "Calculate to include the full estimate" and wb[name]["A3"].value is None
    summary = {r[0].value: r[1].value for r in wb["Summary"].iter_rows(min_row=3) if r[0].value}
    assert summary["Figures"].startswith("Working figures") and "Staffed hours" not in summary
    # calculated, then a line changed: the run no longer describes the lines, so the same applies
    calculate(client, rev, TESTER)
    line_id = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"][0]["line_id"]
    assert client.patch(f"/api/lines/{line_id}", headers=TESTER, json={"quantity": 2}).status_code == 200
    export = client.post(f"/api/revisions/{rev}/export", headers=TESTER).json()
    assert export["calculated"] is False
    wb = openpyxl.load_workbook(io.BytesIO(client.get(export["download_url"], headers=TESTER).content))
    assert wb["Staffing"]["A2"].value == "Calculate to include the full estimate"
