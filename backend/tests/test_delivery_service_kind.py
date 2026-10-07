"""One kind across the rails (PLAN.md §36): a delivery service is SERVICE_ACTIVITY
on the capability side and status DELIVERY_SERVICE on the offering side, each
decided on its own screen and never written from the other. The card says
DELIVERY_SERVICE only when both agree; the console names the disagreements; the
connector can make the reviewer's own decision.
"""
from app.mcp.tools import CATALOGUE
from conftest import TESTER, grant

REVIEWER = {"X-Dev-User": "offering.reviewer@zennify.com"}


def _reviewer(conn):
    grant(conn, REVIEWER["X-Dev-User"], "OFFERING_MAPPING_REVIEWER", "GSIM_STEWARD", "ADMIN")
    return REVIEWER


def test_the_card_never_calls_a_productised_item_a_delivery_service(client, conn, approved):
    # Executive Readout: SERVICE_ACTIVITY on the capability side, productised under Agentic Workforce by the reference
    item = client.get("/api/scope-items/SI-AGF-011", headers=TESTER).json()
    assert item["capability_classification"] == "SERVICE_ACTIVITY" and item["offering_link_status"] == "PRODUCTISED"
    assert item["linkage_status"] == "SERVICE_ACTIVITY" and item["delivery_service_agreement"] == "CAPABILITY_ONLY"
    # Deployment: a delivery service on both rails
    both = client.get("/api/scope-items/SI-AGF-009", headers=TESTER).json()
    assert both["linkage_status"] == "DELIVERY_SERVICE" and both["delivery_service_agreement"] == "BOTH" and both["offering_ids"] is None
    # Integration Testing: a delivery service on the offering side while the capability side still binds it
    only = client.get("/api/scope-items/SI-MS-032", headers=TESTER).json()
    assert only["offering_link_status"] == "DELIVERY_SERVICE" and only["delivery_service_agreement"] == "OFFERING_ONLY"
    assert only["linkage_status"] != "DELIVERY_SERVICE" and only["sub_cap_ids"]
    # a built item: no agreement field at all
    assert client.get("/api/scope-items/SI-DC-037", headers=TESTER).json()["delivery_service_agreement"] is None


def test_the_two_rails_agree_once_each_side_is_decided_on_its_own_screen(client, conn, approved):
    reviewer = _reviewer(conn)
    before = conn.execute("SELECT count(*) AS n FROM offering.v_delivery_service_disagreement").fetchone()["n"]
    assert before == 16
    # the capability side: Integration Testing classified SERVICE_ACTIVITY and approved (Scope Item Maintenance + review)
    r = client.put("/api/admin/scope-items/SI-MS-032/classification", headers=reviewer,
                   json={"classification": "SERVICE_ACTIVITY", "reason": "testing leaves no built component"})
    assert r.status_code == 200, r.text
    r = client.post("/api/mapping/capability-classifications/SI-MS-032/decision", headers=reviewer, json={"decision": "APPROVE"})
    assert r.status_code == 200, r.text
    # the offering side: Platform Governance / CoE Recommendations replaced by the reviewer with a delivery service
    r = client.put("/api/offering-review/items/SI-CHM-003", headers=reviewer,
                   json={"link_status": "DELIVERY_SERVICE", "service_type": "CHANGE_MANAGEMENT", "reason": "recommendations only; no built component"})
    assert r.status_code == 200, r.text
    assert conn.execute("SELECT count(*) AS n FROM offering.v_delivery_service_disagreement").fetchone()["n"] == before - 2
    a = client.get("/api/scope-items/SI-MS-032", headers=TESTER).json()
    b = client.get("/api/scope-items/SI-CHM-003", headers=TESTER).json()
    assert (a["linkage_status"], a["delivery_service_agreement"], a["sub_cap_ids"], a["offering_ids"]) == ("DELIVERY_SERVICE", "BOTH", None, None)
    assert (b["linkage_status"], b["delivery_service_agreement"], b["offering_ids"]) == ("DELIVERY_SERVICE", "BOTH", None)
    # neither side was written by the other: the classification row is the reviewer's, the decision row is the reviewer's
    k = conn.execute("SELECT origin, reviewed_by FROM mapping.scope_item_classification WHERE si_id = 'SI-MS-032'").fetchone()
    m = conn.execute("SELECT origin, method, reviewed_by, offering_id FROM offering.scope_item_mapping WHERE si_id = 'SI-CHM-003'").fetchone()
    assert k["origin"] == "USER" and m["origin"] == "USER" and m["method"] == "SME" and m["offering_id"] is None
    # the offering it left no longer lists it; the eight offerings only ever list items that build for them
    assert "SI-CHM-003" not in client.get("/api/offerings/OFF-SPOG/scope-items", headers=TESTER).json()["si_ids"]


def test_every_item_an_offering_lists_is_productised_for_that_offering(client, conn, approved):
    productised = {r["si_id"] for r in conn.execute("SELECT si_id FROM offering.scope_item_mapping WHERE status = 'PRODUCTISED' AND mapping_status = 'APPROVED'").fetchall()}
    for o in client.get("/api/offerings", headers=TESTER).json()["offerings"]:
        listed = client.get(f"/api/offerings/{o['offering_id']}/scope-items", headers=TESTER).json()["si_ids"]
        assert set(listed) <= productised, (o["offering_id"], set(listed) - productised)
        for si in listed:
            assert o["offering_id"] in conn.execute(
                "SELECT array_agg(offering_id) AS a FROM offering.v_rail WHERE si_id = %s", (si,)).fetchone()["a"], (o["offering_id"], si)
    # and no delivery service is in any offering's list
    services = {r["si_id"] for r in conn.execute("SELECT si_id FROM offering.scope_item_mapping WHERE status = 'DELIVERY_SERVICE'").fetchall()}
    assert not conn.execute("SELECT count(*) AS n FROM offering.v_rail WHERE si_id = ANY(%s)", (list(services),)).fetchone()["n"]


def test_the_console_names_the_disagreements_and_the_connector_can_decide(client, conn, approved):
    grant(conn, "steward@zennify.com", "GSIM_STEWARD", "ADMIN")
    body = client.get("/api/admin/overview", headers={"X-Dev-User": "steward@zennify.com"}).json()
    assert body["counts"]["offering_delivery_service_disagreements"] == 16
    row = next(a for a in body["attention"] if "one rail only" in a["what"])
    assert row["to"] == "/admin/offering?panel=disagreement" and row["what"].startswith("16 ")
    tool = next(t for t in CATALOGUE if t.name == "replace_offering_decision")
    assert tool.method == "PUT" and tool.path == "/api/offering-review/items/{si_id}" and tool.writes and set(tool.required) == {"si_id", "link_status", "reason"}
