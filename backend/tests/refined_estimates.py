"""Synthetic estimates for the tests of the refined estimating model (PLAN.md §52.12 principle 1: no
client, no estimate taken from a real or sample one), and the hand working of the one they share.

THE WORKED ESTIMATE. One platform, Developer 320 h and Consultant 160 h, Medium complexity, not a
new logo, Onshore: PLAN §52.3's own example. The timeline is the workbook's (19 weeks, Build weeks
5 to 12). The weekly build load is 40 + 20 = 60, 25 % of it is 15, which rounds up to 20, so each
shared role is 20 h a week. Hours × the rate card (handoff/sources/estimating/Rate_Card-2026-10-16.xlsx):

    row                               hours   bill    revenue   cost rate   cost
    Principal Consultant     5 × 19      95    280     26,600      123     11,685
    Technical Director       5 × 19      95    295     28,025      130     12,350
    Project Manager         20 × 19     380    255     96,900       90     34,200
    Business Analyst        20 × 19     380    230     87,400       80     30,400   (priced as Consultant)
    Solution Architect      20 × 19     380    275    104,500      105     39,900
    Developer        40 × 8 + 20 × 7    460    230    105,800       95     43,700
    Consultant       20 × 8 + 10 × 7    230    230     52,900       80     18,400
    Offshore QA Engineer    20 × 15     300     85     25,500       30      9,000
                                      2,320           527,625             199,635

PLAN §53.2 gives the same 2,320 hours and 527,625 for this example.
"""
from decimal import Decimal as D

from conftest import TESTER, make_estimate

PLATFORM = "Financial Services Cloud"
SETTINGS = {"complexity": "Medium", "risk": "Medium", "new_logo": False, "location": "Onshore"}
TOTAL_WEEKS = 19
# row_key: (staffed role, hours, bill rate, cost rate)
WORKED_ROWS = {
    "pc": ("Principal Consultant", 95, 280, 123),
    "td": ("Technical Director", 95, 295, 130),
    "pm": ("Project Manager", 380, 255, 90),
    "ba": ("Business Analyst Consultant", 380, 230, 80),
    f"sa|{PLATFORM}": ("Solution Architect", 380, 275, 105),
    f"lane:{PLATFORM}|developer|ft": ("Developer", 460, 230, 95),
    f"lane:{PLATFORM}|consultant|pt": ("Consultant", 230, 230, 80),
    "qa": ("Offshore QA Engineer", 300, 85, 30),
}
WORKED = {"staffed_hours": D(2320), "revenue": D(527625), "cost": D(199635)}
assert sum(h for _r, h, _b, _c in WORKED_ROWS.values()) == 2320
assert sum(h * b for _r, h, b, _c in WORKED_ROWS.values()) == 527625
assert sum(h * c for _r, h, _b, c in WORKED_ROWS.values()) == 199635


def d(x):
    return D(str(x))


def money(revenue, cost, contingency_pct):
    """Contingency on revenue, the price and both margins, by the arithmetic of document 11 §9."""
    revenue, cost = D(revenue), D(cost)
    contingency = (revenue * D(str(contingency_pct))).quantize(D("0.01"))
    price = revenue + contingency
    return {"revenue": revenue, "cost": cost, "contingency": contingency, "revenue_with_contingency": price,
            "margin": ((price - cost) / price).quantize(D("0.0001")), "margin_before_contingency": ((revenue - cost) / revenue).quantize(D("0.0001"))}


def add_line(client, rev, name, role, hours, platform=PLATFORM, headers=TESTER, quantity=1):
    r = client.post(f"/api/revisions/{rev}/lines/custom", headers=headers, json={
        "template_name": name, "platform": platform, "role": role, "level_1_hours": hours, "level_2_hours": hours,
        "level_3_hours": hours, "selected_complexity": 2, "quantity": quantity, "estimating_factor": "Fixed Estimate"})
    assert r.status_code == 201, r.text
    return r.json()


def worked_estimate(client, name="refined worked example", headers=TESTER):
    """The worked estimate above, saved and not yet calculated."""
    est, rev = make_estimate(client, name=name, headers=headers)
    add_line(client, rev, "Synthetic development work", "Developer", 320, headers=headers)
    add_line(client, rev, "Synthetic configuration work", "Consultant", 160, headers=headers)
    return est, rev


def calculate(client, rev, headers=TESTER, settings=SETTINGS):
    return client.post(f"/api/revisions/{rev}/calculate", headers=headers, json=settings)


def raw_line(conn, rev, line_no, *, name="Synthetic line", platform=PLATFORM, role="Developer", hours=40, kind="CUSTOM"):
    """A line written straight to the table, for the shapes the API refuses to save today
    (a blank role, a blank platform, no hours): what an incomplete import row or custom line is."""
    return conn.execute(
        """INSERT INTO estimate.estimate_line (revision_id, line_no, line_kind, snap_platform, snap_group, snap_template_name, snap_role,
                                               snap_level_1_hours, snap_level_2_hours, snap_level_3_hours, snap_estimating_factor)
           VALUES (%s, %s, %s, %s, 'Custom', %s, %s, %s, %s, %s, 'Fixed Estimate') RETURNING line_id""",
        (rev, line_no, kind, platform, name, role, hours, hours, hours)).fetchone()["line_id"]


def adjust(conn, rev, row_key, weeks, hours, by="tester@zennify.com"):
    """Staffing adjustments written straight to the table (the HTTP routes are package P7)."""
    for week in ([weeks] if isinstance(weeks, int) else weeks):
        conn.execute(
            """INSERT INTO estimate.staffing_adjustment (revision_id, row_key, week_no, hours, adjusted_by) VALUES (%s, %s, %s, %s, %s)
               ON CONFLICT (revision_id, row_key, week_no) DO UPDATE SET hours = EXCLUDED.hours""", (rev, row_key, week, hours, by))


def rows_by_key(full_estimate):
    return {r["row_key"]: r for r in full_estimate["rows"]}
