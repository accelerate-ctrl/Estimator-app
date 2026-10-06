"""AC-B04 — routing is deterministic, complete and platform-safe (contract AC-07..AC-10).

mapping.route_offering() is the one implementation; route_in_python is the
contract's router over the same stored rules, read back into Python's dialect,
so the two engines are proved to agree on every reference item and every
new-item case.
"""
import csv
import re
from pathlib import Path

from app.offering_link import routing

SOURCE = Path(__file__).resolve().parents[2] / "handoff" / "sources" / "offering_map" / "MAP-2026-10-06-v5.2" / "data"

ALLOWED = {  # platform -> offerings any productised item on that platform may be routed to (the guard table)
    "Agentforce": {"OFF-AGW"}, "Data Cloud": {"OFF-DMOD", "OFF-PCE", "OFF-AGW"}, "Experience Cloud": {"OFF-DAO"},
    "Financial Services Cloud": {"OFF-FSCP", "OFF-CCM", "OFF-DAO", "OFF-DLP", "OFF-SPOG"}, "Marketing Cloud": {"OFF-PCE"},
    "Marketing Cloud Next": {"OFF-PCE"}, "Salesforce Personalization": {"OFF-PCE"},
    "MuleSoft": {"OFF-FSCP", "OFF-DAO", "OFF-SPOG", "OFF-AGW"}, "Change Management": {"OFF-SPOG"}, "Data Migration": set()}


def _cases():
    with (SOURCE / "new_item_cases.csv").open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def test_ac07_rules_well_formed(conn):
    rules = routing.load_rules(conn)
    assert len(rules) == 20   # v5.2: R12a sits between R11 and R12
    assert len({r["rule_id"] for r in rules}) == 20 and len({r["priority"] for r in rules}) == 20
    offerings = {r["gtm_offering_id"] for r in conn.execute("SELECT gtm_offering_id FROM offref.gtm_offering").fetchall()}
    assert {r["gtm_offering_id"] for r in rules} <= offerings
    for r in rules:
        for col in ("platform_regex", "group_regex", "template_regex"):
            if r[col]:
                re.compile(r[col].replace("\\y", "\\b"))
                assert "\\b" not in r[col], "stored patterns are PostgreSQL ARE: a word boundary is \\y"


def test_ac08_rules_reproduce_every_productised_decision(conn):
    rows = conn.execute(
        """SELECT l.si_id, l.gtm_offering_id, s.platform_name, s.group_name, s.template_name
             FROM mapping.scope_item_offering_link l JOIN gsim.scope_item s ON s.si_id = l.si_id
            WHERE l.link_status = 'PRODUCTISED' ORDER BY l.si_id"""
    ).fetchall()
    assert len(rows) == 257
    wrong = [(r["si_id"], r["gtm_offering_id"], routing.route(conn, r["platform_name"], r["group_name"], r["template_name"]))
             for r in rows if routing.route(conn, r["platform_name"], r["group_name"], r["template_name"])[0] != r["gtm_offering_id"]]
    assert not wrong, wrong


def test_ac09_platform_guard_holds_on_the_reference_and_in_the_table(conn):
    rows = conn.execute(
        """SELECT s.platform_name, l.gtm_offering_id FROM mapping.scope_item_offering_link l JOIN gsim.scope_item s ON s.si_id = l.si_id
            WHERE l.link_status = 'PRODUCTISED'"""
    ).fetchall()
    assert all(r["gtm_offering_id"] in ALLOWED[r["platform_name"]] for r in rows)
    guard = {}
    for r in conn.execute("SELECT platform_name, gtm_offering_id FROM mapping.offering_platform_guard").fetchall():
        guard.setdefault(r["platform_name"], set()).add(r["gtm_offering_id"])
    assert guard == {k: v for k, v in ALLOWED.items() if v}


def test_ac09_data_cloud_never_routes_to_a_crm_offering(conn):
    probes = ["Identity Resolution Ruleset - Branches", "Calculated Insight - Deposit Velocity", "Data Stream Refresh",
              "Zero-Copy Connector - BigQuery", "Batch Data Transforms - Loans", "Data Graph - Household", "Segment Design & Build"]
    groups = ["Identity Resolution", "Insights", "External Source Ingestion", "Zero-Copy & Data Federation",
              "Data Modeling & Harmonization", "Segmentation", "Activation"]
    for t in probes:
        for g in groups:
            offering, _ = routing.route(conn, "Data Cloud", g, t)
            assert offering in {"OFF-DMOD", "OFF-PCE", "OFF-AGW"}, (g, t, offering)


def test_ac10_deterministic_and_unknown_platform_is_no_rule(conn):
    assert routing.route(conn, "Data Cloud", "Insights", "X") == routing.route(conn, "Data Cloud", "Insights", "X") == ("OFF-DMOD", "R06")
    assert routing.route(conn, "Tableau", "Dashboards", "Exec dashboard") == (None, "NO_RULE")
    assert routing.route(conn, None, None, None) == (None, "NO_RULE")


def test_the_sql_router_and_the_python_router_agree_everywhere(conn):
    """The parity oracle: the contract's patterns were written for Python's
    `re`; the loader stores them in PostgreSQL's ARE dialect. Both engines must
    answer identically on all 387 reference items and the 35 new-item cases."""
    rules = routing.load_rules(conn)
    items = conn.execute("SELECT platform_name, group_name, template_name FROM gsim.scope_item ORDER BY si_id").fetchall()
    for it in items:
        args = (it["platform_name"], it["group_name"], it["template_name"])
        assert routing.route(conn, *args) == routing.route_in_python(rules, *args), args
    for c in _cases():
        args = (c["platform"], c["group"], c["template"])
        assert routing.route(conn, *args) == routing.route_in_python(rules, *args), args


def test_the_new_item_cases_route_to_their_expected_offering(conn):
    for c in _cases():
        offering, rule = routing.route(conn, c["platform"], c["group"], c["template"])
        if c["expected_status"] == "PRODUCTISED":
            assert offering == c["expected_offering"], (c["case_id"], offering, rule)
        if c["expected_status"] == "DELIVERY_SERVICE":
            continue   # the service rules run before routing; the router alone is not asked about these
        forbidden = [f for f in (c["forbidden_offerings"] or "").split("|") if f]
        assert offering not in forbidden, (c["case_id"], offering)


def test_the_walk_through_in_the_plan_is_what_the_database_does(conn):
    """PLAN.md §31.2.8 (c): FSC / FSC / Mortgage Application Document Checklist
    passes R07..R10 and stops at R11 → Digital Lending Platform."""
    assert routing.route(conn, "Financial Services Cloud", "FSC", "Mortgage Application Document Checklist") == ("OFF-DLP", "R11")
    assert routing.route(conn, "Financial Services Cloud", "Case Management", "Case Auto-Close Rules") == ("OFF-CCM", "R07")
    assert routing.route(conn, "Financial Services Cloud", "FSC", "Financial Accounts") == ("OFF-FSCP", "R12")
    assert routing.route(conn, "Change Management", "Change Management Assessment", "Change Readiness Assessment") == (None, "NO_RULE")
    assert routing.route(conn, "Change Management", "Change Management Delivery", "Platform Governance / CoE Recommendations") == ("OFF-SPOG", "R01")
