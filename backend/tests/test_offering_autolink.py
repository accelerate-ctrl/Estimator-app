"""AC-B05 / AC-B11 / AC-M08..M12 / AC-N07 — linking a new Scope Item (contract AC-11..AC-15, AC-27, AC-38..AC-42, and publication).

The linker reads its precedent from the APPROVED decisions (the `approved`
fixture simulates the owner's approval of the reference set) and the routing
rule decides the offering. A target is a capability or, for Data
Modernization, a data-product offering under its one capability. The 35
hand-written new-item cases are the contract's own acceptance cases;
publication is where the linker runs for real.
"""
import csv
from pathlib import Path

import pytest

from app.offering_link import autolink
from conftest import make_estimate

SOURCE = Path(__file__).resolve().parents[2] / "handoff" / "sources" / "offering_map" / "MAP-2026-10-06-v5.5" / "data"
DMOD_CAP = "OFF-DMOD.C01"


def _cases():
    with (SOURCE / "new_item_cases.csv").open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


@pytest.fixture
def linker(conn, approved):
    return autolink.AutoLinker.from_db(conn)


def test_ac11_the_thirty_five_new_items_get_their_expected_outcome(conn, linker):
    fails = []
    for c in _cases():
        o = linker.link(conn, c["platform"], c["group"], c["template"], c["description"])
        if c["expected_status"] == "REVIEW":
            ok = o.action == "REVIEW"
        else:
            ok = o.status == c["expected_status"] and (c["expected_status"] != "PRODUCTISED" or o.offering_id == c["expected_offering"])
        if not ok:
            fails.append((c["case_id"], c["expected_status"], c["expected_offering"], o.status, o.offering_id, o.action))
    assert not fails, fails


def test_ac12_a_forbidden_offering_is_never_returned(conn, linker):
    for c in _cases():
        o = linker.link(conn, c["platform"], c["group"], c["template"], c["description"])
        forbidden = [f for f in (c["forbidden_offerings"] or "").split("|") if f]
        assert o.offering_id not in forbidden, (c["case_id"], o.as_dict())


def test_ac13_an_unknown_platform_goes_to_review_with_no_offering(conn, linker):
    o = linker.link(conn, "Tableau", "Dashboards", "Executive Dashboard", "Build a Tableau dashboard")
    assert o.action == "REVIEW" and o.offering_id is None and o.status is None


def test_ac14_deterministic(conn, linker):
    c = _cases()[0]
    a = linker.link(conn, c["platform"], c["group"], c["template"], c["description"]).as_dict()
    b = linker.link(conn, c["platform"], c["group"], c["template"], c["description"]).as_dict()
    assert a == b


def test_ac15_output_contract(conn, linker):
    for c in _cases():
        o = linker.link(conn, c["platform"], c["group"], c["template"], c["description"]).as_dict()
        assert set(o) >= {"status", "offering_id", "sub_offering_id", "data_product_offering_id", "capability_id", "target_id",
                          "gap_cluster_id", "service_type", "rule_id", "confidence", "action", "reason"}
        assert 0.0 <= o["confidence"] <= 1.0
        assert o["action"] in {"AUTO_LINK", "AUTO_OFFERING_CONFIRM_CAPABILITY", "REVIEW"}
        if o["status"] == "PRODUCTISED" and o["action"] != "REVIEW":
            assert o["capability_id"].startswith(o["offering_id"] + ".")
            if o["offering_id"] == "OFF-DMOD":
                assert o["sub_offering_id"].startswith("OFF-DMOD-D") and o["capability_id"] == DMOD_CAP and o["target_id"] == o["sub_offering_id"]
            else:
                assert o["sub_offering_id"] is None and o["target_id"] == o["capability_id"]
        if o["status"] == "GAP":
            assert o["offering_id"] is None and o["gap_cluster_id"]
        if o["status"] == "DELIVERY_SERVICE":
            assert o["offering_id"] is None and o["capability_id"] is None and o["service_type"]


def test_the_worked_examples_in_the_plan(conn, linker):
    """PLAN.md §31.2.8 (d), as run here; the Data Modernization example names its data product."""
    o = linker.link(conn, "Data Cloud", "Identity Resolution", "Member 360 Household Roll-up",
                    "Build a household roll-up of member accounts across cores with match rules on address and shared account ownership")
    assert (o.status, o.offering_id, o.sub_offering_id, o.capability_id, o.rule_id, o.action) == ("PRODUCTISED", "OFF-DMOD", "OFF-DMOD-D01", DMOD_CAP, "R06", "AUTO_LINK")
    o = linker.link(conn, "Financial Services Cloud", "Salesforce Org Setup", "Permission Set Groups by Persona",
                    "Create permission set groups per user persona and assign them to users.")
    assert (o.status, o.offering_id, o.action) == ("ENABLING", None, "AUTO_LINK")
    o = linker.link(conn, "Financial Services Cloud", "Shield", "Shield Event Monitoring Dashboards",
                    "Configure Shield event monitoring and transaction security policies for login anomalies.")
    assert (o.status, o.gap_cluster_id, o.action) == ("GAP", "GC-SEC", "AUTO_LINK")
    o = linker.link(conn, "Financial Services Cloud", "Case Management", "Case Auto-Close Rules",
                    "Configure rules that close service cases automatically after customer inactivity and notify the customer.")
    # a topic-specific routing rule (R07 names the Group) is evidence of a named
    # capability, so this one clears the offering threshold and waits only for its capability
    assert (o.status, o.offering_id, o.rule_id, o.action) == ("PRODUCTISED", "OFF-CCM", "R07", "AUTO_OFFERING_CONFIRM_CAPABILITY")


def test_with_nothing_approved_the_linker_has_no_precedent_and_asks(conn):
    linker = autolink.AutoLinker.from_db(conn)
    o = linker.link(conn, "Data Cloud", "Identity Resolution", "Member 360", "household roll-up")
    assert o.action == "REVIEW" and o.status is None and "First scope item on this platform" in o.reason


# ---------------- services, the registry, cold start, companions ----------------

SERVICE_PROBES = [
    ("Data Cloud", "Foundation & Provisioning", "Data Cloud Solution Design Workshop"),
    ("Agentforce", "Agentforce", "Agent User Acceptance Testing Support"),
    ("Financial Services Cloud", "FSC", "Advisor Workflow Discovery Sessions"),
    ("MuleSoft", "Testing & Quality", "Regression Test Execution (per release)"),
    ("Marketing Cloud Next", "Org Readiness & Licensing", "Admin Training for Campaign Flows"),
    ("Financial Services Cloud", "Case Management", "Knowledge Base Migration Assessment"),
    ("Experience Cloud", "Experience Cloud", "Portal Hypercare Support"),
    ("Data Cloud", "Activation", "Activation Runbook & Handoff"),
]


def test_ac27_service_probes_never_get_an_offering(conn, linker):
    for p, g, t in SERVICE_PROBES:
        o = linker.link(conn, p, g, t, "")
        assert (o.status, o.offering_id, o.capability_id) == ("DELIVERY_SERVICE", None, None), (t, o.as_dict())
        assert o.service_type and o.action == "AUTO_LINK" and o.rule_id.startswith("S")


def test_ac38_the_first_item_for_an_empty_target_goes_to_review(conn, linker):
    """Cold start on a capability (DLP.C03) and on a data product (DMOD-D15):
    both are in v_not_estimable, so the linker asks a person — whose
    confirmation makes the target estimable."""
    for p, g, t, d, target in [
        ("Financial Services Cloud", "FSC", "Loan Product Catalog & Pricing Configuration", "Configure loan products, pricing tiers and policy rules.", "OFF-DLP.C03"),
        ("Data Cloud", "Insights", "Credit Risk Scoring Model", "Build credit risk scoring and loss forecasting models on unified borrower data.", "OFF-DMOD-D15"),
    ]:
        o = linker.link(conn, p, g, t, d)
        assert o.target_id == target and o.action == "REVIEW" and "first scope item" in o.reason, o.as_dict()
    assert "data product estimable" in o.reason


def test_ac39_platform_remediation_routes_to_spog_never_fscp(conn, linker):
    for t, d in [("Org Health Assessment & Technical Debt Review", "Analyse metadata, automation and usage to identify unused fields and technical debt."),
                 ("Legacy Automation Consolidation", "Consolidate overlapping workflow rules and process builders into flows.")]:
        o = linker.link(conn, "Financial Services Cloud", "Salesforce Org Setup", t, d)
        assert o.routed_offering_id == "OFF-SPOG" and o.rule_id == "R12a" and o.action == "REVIEW", o.as_dict()
        assert o.offering_id in (None, "OFF-SPOG")


def test_ac40_companions_are_proposed_inside_the_stack_and_carry_three_fields(conn, linker):
    from app.offering_link import services
    o = linker.link(conn, "Agentforce", "Agentforce", "Onboarding Exception Triage Agent", "Agent that triages onboarding exceptions and routes them for review.")
    assert "OFF-DAO.C07" in [x["target_id"] for x in o.proposed_secondaries]
    o = linker.link(conn, "MuleSoft", "API Development", "Core Insurance Policy System API (per API)", "System API exposing policy and claims data from the insurance core.")
    dmod = [x for x in o.proposed_secondaries if x["target_id"] == "OFF-DMOD-D03"]
    assert dmod and (dmod[0]["offering_id"], dmod[0]["sub_offering_id"], dmod[0]["capability_id"], dmod[0]["target_type"]) == ("OFF-DMOD", "OFF-DMOD-D03", DMOD_CAP, "DATA_PRODUCT_OFFERING")
    for x in o.proposed_secondaries:
        assert services.platform_in_stack(conn, "MuleSoft", x["offering_id"])


def test_ac42_a_new_platform_needs_one_alias_row_and_then_a_precedent(conn, linker):
    from app.offering_link import services
    o = linker.link(conn, "Tableau", "Dashboards", "Lending Portfolio Dashboard", "Tableau dashboards for lending pipeline.")
    assert o.action == "REVIEW" and "not registered" in o.reason
    conn.execute("INSERT INTO gsim.platform (platform_name, platform_abbr) VALUES ('Tableau', 'TBL') ON CONFLICT DO NOTHING")
    assert not services.platform_in_stack(conn, "Tableau", "OFF-DLP")
    conn.execute("INSERT INTO offering.platform_alias (gsim_platform, platform_id, registered_by) VALUES ('Tableau', 'PLT-TBL', 'test')")
    assert services.platform_in_stack(conn, "Tableau", "OFF-DLP") and not services.platform_in_stack(conn, "nCino", "OFF-PCE")
    o = autolink.AutoLinker.from_db(conn).link(conn, "Tableau", "Dashboards", "Lending Portfolio Dashboard", "Tableau dashboards for lending pipeline.")
    assert o.action == "REVIEW" and "First scope item on this platform" in o.reason


def test_the_sql_service_detector_and_the_python_one_agree_everywhere(conn):
    from app.offering_link import services
    rules = services.load_service_rules(conn)
    assert len(rules) == 11
    items = conn.execute("SELECT platform_name, group_name, template_name FROM gsim.scope_item").fetchall()
    cases = [(c["platform"], c["group"], c["template"]) for c in _cases()]
    for p, g, t in [(i["platform_name"], i["group_name"], i["template_name"]) for i in items] + cases:
        assert services.detect_service(conn, p, g, t) == services.detect_in_python(rules, p, g, t), (p, g, t)


def test_the_sql_companion_rules_and_the_python_ones_agree(conn):
    from app.offering_link import services
    rules, stack = services.load_companion_rules(conn), services.load_stack(conn)
    assert len(rules) == 10 and len(stack) == 31
    probes = [("OFF-AGW.C03", "Agentforce", "Onboarding Exception Triage Agent agent that triages onboarding exceptions"),
              ("OFF-DMOD-D06", "Data Cloud", "Segment Design & Build"), ("OFF-DMOD-D07", "Data Cloud", "activation"),
              ("OFF-AGW.C01", "Agentforce", "service agent for card disputes"), ("OFF-AGW.C07", "Agentforce", "knowledge grounding"),
              ("OFF-FSCP.C04", "MuleSoft", "Core Insurance Policy System API"), ("OFF-FSCP.C01", "Financial Services Cloud", "financial account model"),
              ("OFF-PCE.C01", "Marketing Cloud", "journey"), ("OFF-DLP.C01", "nCino", "loan origination"),
              ("OFF-CCM.C02", "Financial Services Cloud", "case routing"), ("OFF-DAO.C03", "Experience Cloud", "document upload")]
    for target, platform, text in probes:
        assert services.propose_companions(conn, target, platform, text) == services.companions_in_python(rules, stack, target, platform, text), target


# ---------------- publication writes the decision (AC-B11) ----------------

def _publish_custom(client, steward, rev, template, description, group="Identity Resolution", platform="Data Cloud"):
    custom = client.post(f"/api/revisions/{rev}/lines/custom", headers=steward, json={
        "template_name": template, "platform": platform, "group": group, "description": description,
        "role": "Consultant", "level_1_hours": 2, "level_2_hours": 4, "level_3_hours": 8}).json()
    candidate = client.post(f"/api/lines/{custom['line_id']}/promote", headers=steward, json={}).json()
    client.post(f"/api/candidates/{candidate['candidate_id']}/review", headers=steward, json={"decision": "APPROVE"})
    return client.post(f"/api/candidates/{candidate['candidate_id']}/publish", headers=steward).json()


def _clean(conn, si_id):
    assert conn.execute("SELECT count(*) AS n FROM offering.v_relationship_violations WHERE si_id = %s", (si_id,)).fetchone()["n"] == 0
    assert conn.execute("SELECT count(*) AS n FROM offering.v_mapping_link_mismatch WHERE si_id = %s", (si_id,)).fetchone()["n"] == 0


def test_ac_b11_publication_auto_links_a_confident_item_for_a_person_to_confirm(client, conn, writer, steward, approved):
    _, rev = make_estimate(client, headers=steward)
    published = _publish_custom(client, steward, rev, "Member 360 Household Roll-up",
                                "Build a household roll-up of member accounts across cores with match rules on address and shared account ownership")
    link = published["offering_link"]
    assert link["written"] is True and link["action"] == "AUTO_LINK", link
    assert (link["status"], link["offering_id"], link["sub_offering_id"], link["capability_id"], link["rule_id"]) == ("PRODUCTISED", "OFF-DMOD", "OFF-DMOD-D01", DMOD_CAP, "R06")
    row = conn.execute("SELECT * FROM offering.scope_item_mapping WHERE si_id = %s", (published["si_id"],)).fetchone()
    assert row["mapping_status"] == "APPROVED" and row["origin"] == "AUTOLINK" and row["reviewed_by"] == "autolink"
    assert row["method"] == "AUTO_LINK" and row["capability_confirmed"] is True and row["rule_id"] == "R06" and row["sub_offering_id"] == "OFF-DMOD-D01"
    assert row["mapping_version"].startswith("AUTOLINK-v3@MAP-2026-10-06-v5.5")
    assert "nearest SI-DC-037" in row["rationale"]
    # the primary link was written through by the database, with all three fields
    prim = conn.execute("SELECT offering_id, sub_offering_id, capability_id, mapping_status FROM offering.scope_item_link WHERE si_id = %s AND is_primary", (published["si_id"],)).fetchone()
    assert (prim["offering_id"], prim["sub_offering_id"], prim["capability_id"], prim["mapping_status"]) == ("OFF-DMOD", "OFF-DMOD-D01", DMOD_CAP, "APPROVED")
    _clean(conn, published["si_id"])
    # on the rail at once — under the offering and under its data product — marked automatic; the Steward's queue sees it
    assert published["si_id"] in client.get("/api/offerings/OFF-DMOD/scope-items", headers=steward).json()["si_ids"]
    assert published["si_id"] in client.get("/api/offerings/OFF-DMOD/scope-items", headers=steward, params={"data_product": "OFF-DMOD-D01"}).json()["si_ids"]
    card = client.get(f"/api/scope-items/{published['si_id']}", headers=steward).json()
    assert card["offering_ids"] == ["OFF-DMOD"] and card["auto_unconfirmed"] is True and card["primary_data_product_offering_id"] == "OFF-DMOD-D01"
    unconfirmed = client.get("/api/offering-review/items", headers=steward, params={"state": "UNCONFIRMED"}).json()
    assert published["si_id"] in {i["si_id"] for i in unconfirmed["items"]}
    audit = conn.execute("SELECT detail FROM audit.audit_event WHERE action = 'AUTOLINK_SCOPE_ITEM' AND entity_id = %s", (published["si_id"],)).fetchone()
    assert audit["detail"]["action"] == "AUTO_LINK" and audit["detail"]["offering_id"] == "OFF-DMOD"


def test_ac_b11_a_low_confidence_item_is_proposed_and_reaches_no_rail(client, conn, writer, steward, approved):
    # org remediation routes to SPOG by R12a, and SPOG.C01 has no approved item
    # yet (cold start): the suggestion is written PROPOSED for a person
    _, rev = make_estimate(client, headers=steward)
    published = _publish_custom(client, steward, rev, "Org Health Assessment & Technical Debt Review",
                                "Analyse metadata, automation and usage to identify unused fields and technical debt.",
                                group="Salesforce Org Setup", platform="Financial Services Cloud")
    link = published["offering_link"]
    assert link["action"] == "REVIEW" and link["written"] is True and link["mapping_status"] == "PROPOSED", link
    assert link["offering_id"] == "OFF-SPOG" and link["rule_id"] == "R12a"   # the suggestion is pre-filled for the reviewer
    assert "first scope item" in link["reason"]
    assert published["si_id"] not in client.get("/api/offerings/OFF-SPOG/scope-items", headers=steward).json()["si_ids"]
    card = client.get(f"/api/scope-items/{published['si_id']}", headers=steward).json()
    assert card["offering_ids"] is None and card["offering_link_state"] == "PROPOSED"
    pending = client.get("/api/offering-review/items", headers=steward, params={"state": "PROPOSED"}).json()
    assert published["si_id"] in {i["si_id"] for i in pending["items"]}
    _clean(conn, published["si_id"])


def test_ac_m12_a_delivery_service_is_auto_linked_with_its_type_and_no_offering(client, conn, writer, steward, approved):
    _, rev = make_estimate(client, headers=steward)
    published = _publish_custom(client, steward, rev, "Journey Builder Admin Training",
                                "Deliver instructor-led training for marketing users on building and maintaining journeys.",
                                group="MC Engagement", platform="Marketing Cloud")
    link = published["offering_link"]
    assert (link["status"], link["service_type"], link["offering_id"], link["action"]) == ("DELIVERY_SERVICE", "TRAINING", None, "AUTO_LINK"), link
    row = conn.execute("SELECT * FROM offering.scope_item_mapping WHERE si_id = %s", (published["si_id"],)).fetchone()
    assert row["status"] == "DELIVERY_SERVICE" and row["service_type"] == "TRAINING" and row["offering_id"] is None
    assert row["mapping_status"] == "APPROVED" and row["reviewed_by"] == "autolink"
    assert row["rule_id"] is None and "service rule S" in row["rationale"]
    assert conn.execute("SELECT count(*) AS n FROM offering.scope_item_link WHERE si_id = %s", (published["si_id"],)).fetchone()["n"] == 0
    _clean(conn, published["si_id"])
    for o in client.get("/api/offerings", headers=steward).json()["offerings"]:
        assert published["si_id"] not in client.get(f"/api/offerings/{o['offering_id']}/scope-items", headers=steward).json()["si_ids"]
    unconfirmed = client.get("/api/offering-review/items", headers=steward, params={"state": "UNCONFIRMED"}).json()
    assert published["si_id"] in {i["si_id"] for i in unconfirmed["items"]}
    body = client.get(f"/api/scope-items/{published['si_id']}/offerings", headers=steward).json()
    assert body["decision"]["label"] == "Delivery service · Training (auto, unconfirmed)"
    # the capability side was not written: the new service shows in the disagreement view until a person classifies it
    assert conn.execute("SELECT count(*) AS n FROM mapping.scope_item_classification WHERE si_id = %s", (published["si_id"],)).fetchone()["n"] == 0
    assert published["si_id"] in {r["si_id"] for r in client.get("/api/offering-review/disagreement", headers=steward).json()["offering_only"]}


def test_ac_m11_companion_proposals_land_proposed_and_are_never_approved_by_code(client, conn, writer, steward, approved):
    _, rev = make_estimate(client, headers=steward)
    published = _publish_custom(client, steward, rev, "Onboarding Exception Triage Agent",
                                "Agent that triages onboarding exceptions and routes them for review.",
                                group="Agentforce", platform="Agentforce")
    assert "offering_link" in published, published
    link = published["offering_link"]
    assert link["status"] == "PRODUCTISED" and link["offering_id"] == "OFF-AGW"
    assert "OFF-DAO.C07" in [p["target_id"] for p in link["proposed_secondaries"]]
    rows = conn.execute(
        "SELECT offering_id, sub_offering_id, capability_id, mapping_status AS s, origin AS o, rationale FROM offering.scope_item_link WHERE si_id = %s AND NOT is_primary",
        (published["si_id"],)).fetchall()
    assert any(r["capability_id"] == "OFF-DAO.C07" for r in rows)
    assert all(r["s"] == "PROPOSED" and r["o"] == "AUTOLINK" and r["rationale"].startswith("companion rule") for r in rows)
    _clean(conn, published["si_id"])
    # the companion is not membership until a person approves it
    assert published["si_id"] not in client.get("/api/offerings/OFF-DAO/scope-items", headers=steward).json()["si_ids"]
    # confirming the automatic primary decision does not approve the companion
    client.post(f"/api/offering-review/items/{published['si_id']}/confirm", headers=steward)
    still = conn.execute("SELECT mapping_status AS s FROM offering.scope_item_link WHERE si_id = %s AND capability_id = 'OFF-DAO.C07'", (published["si_id"],)).fetchone()
    assert still["s"] == "PROPOSED"


def test_ac_b11_an_enabling_item_inherits_what_its_nearest_precedent_enables(client, conn, writer, steward, approved):
    _, rev = make_estimate(client, headers=steward)
    published = _publish_custom(client, steward, rev, "Permission Set Groups by Persona",
                                "Create permission set groups per user persona and assign them to users.",
                                group="Salesforce Org Setup", platform="Financial Services Cloud")
    assert published["offering_link"]["status"] == "ENABLING" and published["offering_link"]["action"] == "AUTO_LINK"
    assert published["offering_link"]["enables_written"] > 0
    enables = conn.execute("SELECT offering_id FROM offering.scope_item_link WHERE si_id = %s AND link_type = 'ENABLES' ORDER BY 1", (published["si_id"],)).fetchall()
    assert enables, "an enabling item enables the offerings its precedent does"
    _clean(conn, published["si_id"])
    body = client.get(f"/api/scope-items/{published['si_id']}/offerings", headers=steward).json()
    assert body["offerings"] == [] and body["decision"]["link_status"] == "ENABLING"


def test_publication_never_overwrites_an_existing_decision(conn, approved):
    out = autolink.apply(conn, "SI-DC-037", "test")
    assert out == {"si_id": "SI-DC-037", "action": "ALREADY_LINKED", "written": False}
