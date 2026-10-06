"""AC-07..AC-10: offering routing is deterministic, complete and platform-safe."""
import re
from router import route
ALLOWED = {  # platform -> offerings any productised item on that platform may be routed to
    "Agentforce": {"OFF-AGW"}, "Data Cloud": {"OFF-DMOD", "OFF-PCE", "OFF-AGW"}, "Experience Cloud": {"OFF-DAO"},
    "Financial Services Cloud": {"OFF-FSCP", "OFF-CCM", "OFF-DAO", "OFF-DLP"}, "Marketing Cloud": {"OFF-PCE"},
    "Marketing Cloud Next": {"OFF-PCE"}, "Salesforce Personalization": {"OFF-PCE"},
    "MuleSoft": {"OFF-FSCP", "OFF-DAO", "OFF-SPOG", "OFF-AGW"}, "Change Management": {"OFF-SPOG"}, "Data Migration": set()}
def test_ac07_rules_well_formed(data):
    r = data["routing_rules"].fillna("")
    assert r.rule_id.is_unique and r.priority.is_unique
    assert set(r.offering_id) <= set(data["offerings"].offering_id)
    for col in ["platform_regex", "group_regex", "template_regex"]:
        for x in r[col]:
            if x: re.compile(x)
def test_ac08_rules_reproduce_every_productised_mapping(data):
    m = data["mapping"].merge(data["scope_items"], on="si_id")
    p = m[m.status == "PRODUCTISED"]
    wrong = [(r.si_id, r.offering_id, route(r.platform, r.group_name, r.template_name)) for r in p.itertuples()
             if route(r.platform, r.group_name, r.template_name)[0] != r.offering_id]
    assert not wrong, wrong
def test_ac09_platform_guard_on_reference(data):
    m = data["mapping"].merge(data["scope_items"], on="si_id"); p = m[m.status == "PRODUCTISED"]
    assert all(o in ALLOWED[pl] for pl, o in p[["platform", "offering_id"]].values)
def test_ac09_data_cloud_never_routes_to_crm_offerings():
    probes = ["Identity Resolution Ruleset - Branches", "Calculated Insight - Deposit Velocity", "Data Stream Refresh",
              "Zero-Copy Connector - BigQuery", "Batch Data Transforms - Loans", "Data Graph - Household", "Segment Design & Build"]
    for t in probes:
        for g in ["Identity Resolution", "Insights", "External Source Ingestion", "Zero-Copy & Data Federation", "Data Modeling & Harmonization", "Segmentation", "Activation"]:
            assert route("Data Cloud", g, t)[0] in {"OFF-DMOD", "OFF-PCE", "OFF-AGW"}
            assert route("Data Cloud", g, t)[0] not in {"OFF-FSCP", "OFF-CCM", "OFF-DAO", "OFF-DLP"}
def test_ac10_routing_deterministic_and_unknown_platform():
    assert route("Data Cloud", "Insights", "X") == route("Data Cloud", "Insights", "X")
    assert route("Tableau", "Dashboards", "Exec dashboard") == (None, "NO_RULE")
