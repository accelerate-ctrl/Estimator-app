"""AC-25..AC-27: delivery services are detected by rule and never carry an offering."""
from services import detect_service
def test_ac25_service_rules_reproduce_reference_exactly(data):
    d = data["scope_items"].merge(data["mapping"], on="si_id")
    det = [detect_service(p, g, t)[0] for p, g, t in d[["platform", "group_name", "template_name"]].values]
    d = d.assign(det=det)
    svc = d[d.status == "DELIVERY_SERVICE"]; non = d[d.status != "DELIVERY_SERVICE"]
    assert (svc.det == svc.service_type).all(), svc[svc.det != svc.service_type][["si_id", "service_type", "det"]].values.tolist()
    assert not non[non.det.notna() & (non.det != "PRODUCTISED_SERVICE")].shape[0]
def test_ac26_gtm_productised_services_stay_productised(data):
    d = data["mapping"].set_index("si_id")
    for sid in ["SI-AGF-010", "SI-AGF-011", "SI-AGF-014", "SI-CHM-003", "SI-MS-018"]:
        assert d.loc[sid, "status"] == "PRODUCTISED"
def test_ac27_service_probes_never_get_an_offering(linker):
    probes = [("Data Cloud", "Foundation & Provisioning", "Data Cloud Solution Design Workshop"), ("Agentforce", "Agentforce", "Agent User Acceptance Testing Support"),
              ("Financial Services Cloud", "FSC", "Advisor Workflow Discovery Sessions"), ("MuleSoft", "Testing & Quality", "Regression Test Execution (per release)"),
              ("Marketing Cloud Next", "Org Readiness & Licensing", "Admin Training for Campaign Flows"), ("Financial Services Cloud", "Case Management", "Knowledge Base Migration Assessment"),
              ("Experience Cloud", "Experience Cloud", "Portal Hypercare Support"), ("Data Cloud", "Activation", "Activation Runbook & Handoff")]
    for p, g, t in probes:
        o = linker.link(p, g, t, "")
        assert o["status"] == "DELIVERY_SERVICE" and o["offering_id"] is None and o["capability_id"] is None, (t, o)
