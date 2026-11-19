"""The refinement changes the numbers, not whether an estimate can be produced (PLAN.md §53.9 answer 16; release 2.1.1).

The owner: "the estimate issue was an error either in your code or how you interpreted my prompt. the changes were to
impact the estimate only through the numbers not the errors i am seeing." An estimate that calculated on release 2.0.0
calculates on 2.1.1. G1 (a line with no role, no name, a placeholder name, no hours, or a Level or quantity to
confirm), G2 (a role the rules do not recognise) and G3 (a platform outside the rule set) are listed and inform; only
G4 (no build hours) and G5 (the adjusting factors not chosen) withhold the full estimate. Synthetic lines and
worksheets only; the figures are compared with QA's independent calculation, which shares no code with the engine.
"""
import io
import sys
from decimal import Decimal
from pathlib import Path

import openpyxl
from conftest import TESTER, make_estimate
from refined_estimates import PLATFORM, SETTINGS, calculate, raw_line, worked_estimate

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "handoff_v2" / "qa" / "refined"))
import independent_shared_roles as independent  # noqa: E402  QA's file, read only

from app.modules import calculation, gates  # noqa: E402

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
# the owner's worksheet names a custom item in a label column (2.1.2: a story is never a name, PLAN.md §53.9 answer 17)
HEADER = ["Platform", "Scope Item", "Role", "Level", "Estimating Factor", "Quantity", "Total Hours", "Assumptions", "Scope Item Label"]
DEAL = {"complexity": SETTINGS["complexity"], "risk": SETTINGS["risk"], "newLogo": SETTINGS["new_logo"], "location": SETTINGS["location"]}


def _import(client, rev, rows) -> dict:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Synthetic Scope Definition"
    ws.append(HEADER)
    for row in rows:
        ws.append(list(row))
    out = io.BytesIO()
    wb.save(out)
    r = client.post(f"/api/revisions/{rev}/imports", headers=TESTER, files={"file": ("synthetic-sample.xlsx", out.getvalue(), XLSX)})
    assert r.status_code == 201, r.text
    return r.json()


def _independent(conn, payload) -> dict:
    """QA's calculation on the lines as the revision holds them: the role in effect and the resolved hours."""
    rules = calculation.active_rules(conn)
    card = calculation.active_rate_card(conn)
    lines = [{"id": l["line_id"], "line_no": l["line_no"], "platform": l["snap_platform"], "role": l["role_used"],
              "hours": Decimal(str(l["resolved_hours"] or 0))} for l in payload["lines"]]
    return independent.run(lines, DEAL, rules["params"], calculation.rates_of(conn, card["rate_card_version"]))


def _same_figures(fe, want):
    got = (fe["derived"]["total_weeks"], Decimal(str(fe["totals"]["scope_hours"])), Decimal(str(fe["totals"]["staffed_hours"])),
           Decimal(str(fe["totals"]["revenue"])))
    expected = (want["derived"]["totalWeeks"], Decimal(str(want["totals"]["scopeHours"])), Decimal(str(want["totals"]["staffedHours"])),
                Decimal(str(want["totals"]["revenue"])))
    assert got == expected, f"{got} != {expected}"


def test_only_g4_and_g5_block():
    assert gates.BLOCKING_GATES == ("G4", "G5")
    results = [{"id": g, "ok": g != "G1", "blocks": g in gates.BLOCKING_GATES} for g in gates.GATE_IDS]
    assert gates.all_pass(results) and gates.failing(results) == [] and gates.informing(results) == ["G1"]
    results[3]["ok"] = False
    assert not gates.all_pass(results) and gates.failing(results) == ["G4"]


def test_an_estimate_built_through_the_200_paths_calculates_and_its_incomplete_lines_are_one_check(client, conn, writer):
    """Library lines, a worksheet with rows marked NEW (named and not) and rows with no hours, a custom line with no role,
    one on a platform outside the rule set and one with a role the rules do not know: Calculate is not refused."""
    _est, rev = make_estimate(client, name="inform: the 2.0.0 paths")
    for si in ("SI-DC-037", "SI-FSC-001"):
        assert client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": si}).status_code == 201
    out = _import(client, rev, [
        [PLATFORM, "NEW", "Developer", "Medium", "", 1, 120, "", "Synthetic referral intake flow"],
        [PLATFORM, "NEW", "Consultant", "Medium", "", 1, 40, "", ""],                     # no name anywhere: kept as "NEW"
        [PLATFORM, "NEW", "Developer", "Medium", "", 1, "", "", "Synthetic overdraft notice"],   # no hours
        ["Data Cloud", "Identity Resolution Ruleset - Accounts & Households", "Consultant", "", "", 1, 16, "", ""],   # no Level
    ])
    assert out["lines_created"] == 4
    raw_line(conn, rev, 7, name="Synthetic scheduling", role="", hours=10)               # no role chosen
    raw_line(conn, rev, 8, name="Synthetic kiosk", platform="Kiosk Cloud", role="Developer", hours=24)   # outside the rule set
    raw_line(conn, rev, 9, name="Synthetic regression pack", role="Tester", hours=30)    # a role the rules do not recognise
    payload = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    by_id = {g["id"]: g for g in payload["gates"]}
    assert [i for i in gates.GATE_IDS if not by_id[i]["ok"]] == ["G1", "G2", "G3", "G5"]
    assert [by_id[i]["blocks"] for i in gates.GATE_IDS] == [False, False, False, True, True]

    r = calculate(client, rev)
    assert r.status_code == 200, r.text
    payload = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    fe = payload["full_estimate"]
    assert fe is not None and payload["full_estimate_withdrawn"] is None
    _same_figures(fe, _independent(conn, payload))
    checks = {c["code"]: c for c in payload["checks"]}
    incomplete = checks["INCOMPLETE_LINES"]
    # line 5 (no hours) holds 0, a number, and is complete (2.1.2, PLAN.md §53.9 answer 17); line 6 keeps its 16 hours
    assert not incomplete["ok"] and [n["line_no"] for n in incomplete["line_needs"]] == [4, 6, 7]
    assert [n["needs"] for n in incomplete["line_needs"]] == ["a name", "a level", "a role"]
    assert incomplete["text"].startswith("3 lines are incomplete and are calculated with the hours they have, 0 where there are none")
    assert not checks["UNMAPPED_ROLE"]["ok"] and not checks["UNKNOWN_PLATFORM"]["ok"]
    # the export carries the full estimate too
    x = client.post(f"/api/revisions/{rev}/export", headers=TESTER)
    assert x.status_code == 201 and x.json().get("calculated") is True


def test_g4_and_g5_still_withhold_the_estimate(client, conn, writer):
    _est, rev = make_estimate(client, name="inform: G4 and G5")
    raw_line(conn, rev, 1, name="Synthetic change plan", platform="Change Management", role="Change Management Consultant", hours=40)
    r = calculate(client, rev)
    assert r.status_code == 409 and calculation.GATES_FAILED == r.json()["detail"]["code"]
    assert [g["id"] for g in r.json()["detail"]["gates"] if not g["ok"]] == ["G4"]
    _est, rev = worked_estimate(client, name="inform: G5")
    r = client.post(f"/api/revisions/{rev}/calculate", headers=TESTER, json={})
    assert r.status_code == 409 and "G5" in r.json()["detail"]["rule"]


def test_an_estimate_shaped_like_sample_gives_the_figures_of_the_independent_calculation(client, conn, writer):
    """Development's "Sample": one worksheet, 76 rows that match the library and 89 rows marked NEW, some named by their
    story, some not, some with no hours. Synthetic rows, not the client's."""
    items = conn.execute("""SELECT platform_name, template_name, level_2_hours FROM gsim.scope_item
                             WHERE lifecycle_status = 'PUBLISHED' ORDER BY si_id LIMIT 76""").fetchall()
    rows = [[i["platform_name"], i["template_name"], "", 2, "", 1, float(i["level_2_hours"]), "", ""] for i in items]
    platforms = (PLATFORM, "Data Cloud", "MuleSoft", "Marketing Cloud")
    for n in range(89):
        rows.append([platforms[n % 4], "NEW", ("Developer", "Consultant")[n % 2], "Medium", "", 1,
                     "" if n % 10 == 0 else 8 + (n % 7) * 4, "", f"Synthetic new scope {n + 1}" if n % 3 else ""])
    _est, rev = make_estimate(client, name="inform: Sample shape")
    out = _import(client, rev, rows)
    assert (out["lines_created"], out["matched_count"], out["unmatched_count"]) == (165, 76, 89)
    r = calculate(client, rev)
    assert r.status_code == 200, r.text
    payload = client.get(f"/api/revisions/{rev}", headers=TESTER).json()
    assert payload["full_estimate"] is not None
    _same_figures(payload["full_estimate"], _independent(conn, payload))
    incomplete = next(c for c in payload["checks"] if c["code"] == "INCOMPLETE_LINES")
    # 30 rows named nowhere but "NEW" (every third): reported, nothing invented. The 9 of the 89 with a blank hours cell
    # hold 0, a number, and are not incomplete (2.1.2, PLAN.md §53.9 answer 17); the import's answer reports the blank cells
    unnamed = sum(1 for n in range(89) if n % 3 == 0)
    no_hours = sum(1 for n in range(89) if n % 10 == 0)
    assert sum(1 for x in incomplete["line_needs"] if "a name" in x["needs"]) == unnamed
    assert not any("hours" in x["needs"] for x in incomplete["line_needs"])
    assert sum(1 for x in out["incomplete_rows"] if "hours" in x["blank"]) == no_hours
