"""Expected results for the restored release 2.0.0 export with formulas (QA, independent of the application).

    python handoff_v2/qa/refined/export_check/make_expected.py      # writes export_cases.json beside this file

Five synthetic estimates. For each: the sheets in order, the header rows, the cells that must be formulas, the figures of
the export as calculated (from handoff_v2/qa/refined/independent_shared_roles.py on the active rule set and rate card of
the seed), and the figures after three edits typed into the workbook, worked out here:
  (a) line 1's Resolved Hours typed over (+10): the Full Estimate total and Summary "Total hours" move by 10; nothing
      else (the engine is not in the workbook);
  (b) the first staffing row's week-1 cell typed over (+5): that row's total +5, week 1's total +5, the grand total +5,
      the row's revenue +5 x its bill rate and the revenue total with it (cost +5 x its cost rate where cost is shown);
  (c) the Include contingency cell set to "Yes" and to "No": "Contingency" (= revenue x the contingency % cell) and
      "Revenue with contingency" (= revenue + contingency) stay what they are, and "Price" follows the cell: revenue with
      contingency on Yes, revenue on No (TRD-V2-EXP-009 as built in 2.1.2; QA had first expected Contingency itself to drop
      to 0 on No, the reading of the nine-sheet export of P10).
Layout of reference: b513bf0's export (Full Estimate, Summary, Phases, Staffing, Lines traced; no Revenue or Cost by
week rows), as the owner asked it back.
"""
import json
import sys
from decimal import Decimal as D, ROUND_HALF_UP
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
sys.path.insert(0, str(HERE.parent))
import independent_shared_roles as ind  # noqa: E402

SEED = json.loads((REPO / "handoff_v2/tests/v2_seed_expected.json").read_text())
LIB = {i["si_id"]: i for i in json.loads((REPO / "handoff_v2/qa/sdw_corpus/library.json").read_text())["items"]}
FSC, MC, MS, DC, EXP, AGF = "Financial Services Cloud", "Marketing Cloud", "MuleSoft", "Data Cloud", "Experience Cloud", "Agentforce"

# a line: ("custom", platform, role, hours) or ("library", si_id, level 1-3, quantity, adjusted hours or None)
CASES = {
    "X1_two_lanes": ({"complexity": "Medium", "risk": "Medium", "newLogo": False, "location": "Onshore"},
                     [("custom", FSC, "Developer", 320), ("custom", FSC, "Consultant", 160)]),
    "X2_multi_mulesoft_cm_da": ({"complexity": "Medium", "risk": "High", "newLogo": True, "location": "Nearshore"},
                                [("custom", FSC, "Developer", 200), ("custom", FSC, "Consultant", 100), ("custom", EXP, "Consultant", 60),
                                 ("custom", MS, "Developer", 90), ("custom", MS, "Consultant", 50),
                                 ("custom", "Change Management", "Change Management Consultant", 28), ("custom", "Data Migration", "Data Architect", 80),
                                 ("custom", MC, "Solution Architect", 16)]),
    "X3_library_lines": ({"complexity": "Low", "risk": "Low", "newLogo": False, "location": "Onshore"},
                         [("library", "SI-FSC-001", 2, 1, None), ("library", "SI-FSC-002", 3, 2, None), ("library", "SI-DC-001", 2, 1, 30),
                          ("custom", DC, "Developer", 100)]),
    "X4_large": ({"complexity": "Low", "risk": "Low", "newLogo": False, "location": "Onshore"},
                 [("custom", AGF, "Developer", 1440), ("custom", DC, "Developer", 1380), ("custom", DC, "Consultant", 79)]),
    "X5_high_offshore_cm_da": ({"complexity": "High", "risk": "Medium", "newLogo": True, "location": "Offshore"},
                               [("custom", MC, "Developer", 960), ("custom", "Change Management", "Change Management Consultant", 200),
                                ("custom", "Data Migration", "Data Architect", 600)]),
}
FE_HEADERS = ["Line", "SI_ID", "Platform", "Group", "Scope Item", "Description", "Role", "Complexity", "Estimating Factor", "Quantity",
              "Library Hours", "Adjusted Hours", "Resolved Hours"]          # in this order; the optional and later columns may follow


def money(x):
    return float(D(str(x)).quantize(D("0.01"), ROUND_HALF_UP))


def line_hours(l):
    if l[0] == "custom":
        return D(str(l[3]))
    it = LIB[l[1]]
    return D(str(l[4])) if l[4] is not None else D(str(it[f"level_{l[2]}_hours"])) * D(str(l[3]))


def platform_role(l):
    if l[0] == "custom":
        return l[1], l[2]
    it = LIB[l[1]]
    return it["platform_name"], it["role_name"]


def main():
    params, rates = SEED["params"], SEED["rates"]
    out = {}
    for name, (deal, lines) in CASES.items():
        ls = [{"id": f"L{i+1}", "line_no": i + 1, "platform": platform_role(l)[0], "role": platform_role(l)[1], "hours": line_hours(l)} for i, l in enumerate(lines)]
        r = ind.run(ls, deal, params, rates)
        t = r["totals"]
        pct = D(str(params["contingencyPct"][deal["risk"]]))
        rows = [{"role": x["role"], "platform": x["platform"], "hours": float(x["hours"]), "weekly": [float(w) for w in x["weeklyHours"]],
                 "bill_rate": float(x["billRate"]), "cost_rate": float(x["costRate"]), "revenue": money(x["revenue"]), "cost": money(x["cost"])} for x in r["rows"]]
        scope = float(sum(line_hours(l) for l in lines))
        revenue, cost, staffed = money(t["revenue"]), money(t["cost"]), float(t["staffedHours"])
        first = rows[0]
        rev_b = money(D(str(revenue)) + 5 * D(str(first["bill_rate"])))
        expected = {
            "deal": deal, "lines": [list(l) for l in lines],
            "sheets": ["Full Estimate", "Summary", "Phases", "Staffing", "Lines traced"],
            "full_estimate": {"header_row": 5, "headers_in_order": FE_HEADERS, "first_line_row": 6, "lines": len(lines),
                              "total_row_label": "Total hours", "resolved_hours": [float(line_hours(l)) for l in lines], "total_hours": scope},
            "staffing": {"header_rows": [3, 4], "fixed_headers": ["Role", "Platform", "HC"], "weeks": r["derived"]["totalWeeks"],
                         "after_weeks_plain": ["Total", "Bill rate", "Revenue"], "after_weeks_cost": ["Total", "Bill rate", "Revenue", "Cost rate", "Cost"],
                         "rows": rows, "total_label": "Total hours", "no_rows_labelled": ["Revenue by week", "Cost by week"],
                         "staffed_hours": staffed, "revenue": revenue, "cost": cost},
            "summary": {"total_hours": scope, "staffed_hours": staffed, "revenue": revenue, "contingency_pct": float(pct),
                        "contingency_if_yes": money(D(str(revenue)) * pct), "revenue_with_contingency_if_yes": money(D(str(revenue)) * (1 + pct)),
                        "cost": cost},
            "formulas": {"full_estimate": ["the Total hours cell"],
                         "staffing": ["every row's Total", "every row's Revenue", "every row's Cost (where shown)", "every week's total",
                                      "the grand total", "the revenue total", "the cost total (where shown)"],
                         "summary": ["Total hours", "Contingency", "Revenue with contingency"]},
            "edits": {
                "a_line_hours_plus_10": {"total_hours": scope + 10, "summary_total_hours": scope + 10, "staffed_hours": staffed, "revenue": revenue},
                "b_staffing_week1_plus_5": {"row": 0, "row_total": first["hours"] + 5, "week1_total": sum(x["weekly"][0] for x in rows) + 5,
                                            "grand_total": staffed + 5, "row_revenue": money(D(str(first["revenue"])) + 5 * D(str(first["bill_rate"]))),
                                            "revenue_total": rev_b, "row_cost": money(D(str(first["cost"])) + 5 * D(str(first["cost_rate"]))),
                                            "cost_total": money(D(str(cost)) + 5 * D(str(first["cost_rate"])))},
                "c_include_contingency": {"Yes": {"contingency": money(D(str(revenue)) * pct), "revenue_with_contingency": money(D(str(revenue)) * (1 + pct)),
                                                  "price": money(D(str(revenue)) * (1 + pct))},
                                          "No": {"contingency": money(D(str(revenue)) * pct), "revenue_with_contingency": money(D(str(revenue)) * (1 + pct)),
                                                 "price": revenue}},
            },
        }
        out[name] = expected
        print(f"{name}: {scope:g} scope h, {staffed:g} staffed h, revenue {revenue:,.2f}, {len(rows)} staffing rows, {r['derived']['totalWeeks']} weeks, contingency {float(pct):.0%}")
    (HERE / "export_cases.json").write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
