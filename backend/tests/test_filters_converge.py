"""Phase 1 gate: with every proposed bridge approved in the test transaction,
the capability and offering endpoints return the same item sets, all counts
distinct, and the same item shows the same trace on every rail.

360 of the 387 items carry a capability and an offering; the other 27 are
delivery and service activities, named on their own rail and carrying neither by
design (product owner, v1.4.0). 360 + 27 = 387: nothing is unexplained."""
from conftest import TESTER


def test_capability_endpoints_union_is_360(client, approved):
    l1_rows = client.get("/api/capabilities/l1", headers=TESTER).json()["l1"]
    assert len(l1_rows) == 136
    union: set[str] = set()
    for row in l1_rows:
        if row["item_count"] == 0:
            continue
        body = client.get(
            "/api/scope-items", headers=TESTER, params={"l1": row["l1_key"], "limit": 500}
        ).json()
        ids = [i["si_id"] for i in body["items"]]
        assert body["total"] == row["item_count"] == len(set(ids))  # distinct, database-computed
        union.update(ids)
    assert len(union) == 360        # + 27 delivery/service = 387


def test_offering_endpoints_union_is_every_productised_item(client, conn, approved):
    """The direct, reviewed decision (migration 0016, PLAN.md §31.2): eight
    offerings, and an item is in an offering because a person approved that it
    delivers one of its capabilities — not because the catalogue's matrix
    reached it. v5.2: 257 productised items; 310 item x offering pairs once the
    70 secondary "also builds" rows are counted per distinct offering (17 name
    a second capability of an offering already counted). Membership is every
    DELIVERS link, never the primary alone (48 items build for two or more
    offerings). The catalogue derivation gave 1,432 pairs over 360 items, 440
    of them on offerings Zennify does not sell."""
    offerings = client.get("/api/offerings", headers=TESTER).json()["offerings"]
    assert len(offerings) == 8
    assert {o["offering_id"] for o in offerings} == {"OFF-AGW", "OFF-CCM", "OFF-DAO", "OFF-DLP", "OFF-DMOD", "OFF-FSCP", "OFF-PCE", "OFF-SPOG"}
    union: set[str] = set()
    pairs = 0
    for row in offerings:
        body = client.get(f"/api/offerings/{row['offering_id']}/scope-items", headers=TESTER).json()
        assert body["total"] == row["item_count"] == len(set(body["si_ids"]))
        union.update(body["si_ids"])
        pairs += body["total"]
    productised = {r["si_id"] for r in conn.execute(
        "SELECT si_id FROM offering.scope_item_mapping WHERE status = 'PRODUCTISED'").fetchall()}
    assert union == productised and len(union) == 257
    assert pairs == 310
    multi = conn.execute("SELECT count(*) AS n FROM (SELECT si_id FROM offering.v_membership WHERE link_type = 'DELIVERS' GROUP BY si_id HAVING count(DISTINCT offering_id) >= 2) t").fetchone()["n"]
    assert multi == 48
    # an enabling, gap or delivery-service item is in no offering: it carries its status instead
    enabling = conn.execute("SELECT si_id FROM offering.scope_item_mapping WHERE status <> 'PRODUCTISED' LIMIT 1").fetchone()["si_id"]
    assert enabling not in union


def test_same_item_same_trace_on_every_rail(client, approved):
    by_platform = client.get(
        "/api/scope-items", headers=TESTER,
        params={"platform": "Data Cloud", "group": "Identity Resolution"},
    ).json()["items"]
    by_capability = client.get(
        "/api/scope-items", headers=TESTER, params={"l2": "P4C1.4.2", "limit": 500}
    ).json()["items"]
    by_offering = client.get(
        "/api/scope-items", headers=TESTER, params={"offering": "OFF-DMOD", "limit": 500}
    ).json()["items"]

    def trace(items, si_id):
        (item,) = [i for i in items if i["si_id"] == si_id]
        return (item["sub_cap_ids"], item["l1_keys"], item["l3_ids"], item["offering_ids"])

    assert trace(by_platform, "SI-DC-037") == trace(by_capability, "SI-DC-037") == trace(by_offering, "SI-DC-037")


def test_trace_panel_shows_l3_justification_and_l4_evidence(client, approved):
    caps = client.get("/api/scope-items/SI-DC-037/capabilities", headers=TESTER).json()["capabilities"]
    (cap,) = caps
    assert cap["sub_cap_id"] == "P4C1.4.2"
    assert cap["l1_key"] == "P4C1.4"
    assert cap["l1_name"] == "Master & Reference Data Management"
    assert cap["l3_id"] == "L3-SF-DATA-CLOUD"  # justification, bridged to Data Cloud by construction
    assert cap["evidence_features"] == ["Calculated Insight for Identity Resolution & Unified Customer Profile"]
    assert cap["basis"] == "GROUP_INHERITED"

    body = client.get("/api/scope-items/SI-DC-037/offerings", headers=TESTER).json()
    offs = body["offerings"]
    # the reviewed decision, primary first: Data Modernization · Customer 360
    # Golden Record, also delivering FSCP · Unified Client & Household Management
    assert [(o["offering_id"], o["is_primary"], o["data_product_offering_id"], o["capability_id"]) for o in offs] == [
        ("OFF-DMOD", True, "OFF-DMOD-D01", "OFF-DMOD.C01"), ("OFF-FSCP", False, None, "OFF-FSCP.C01")]
    assert body["decision"]["link_status"] == "PRODUCTISED" and body["decision"]["rule_id"] == "R06"
    assert body["decision"]["label"] == "Productised · Data Modernization · Customer 360 Golden Record"
    # the catalogue's own derivation is still readable, as the steward's note,
    # and shows why it could not decide: five contracted offerings tied at overlap 1/1 (0024: the uncontracted five are no longer ranked)
    assert len(body["catalogue_alignment"]["catalogue_reaches"]) == 5 and body["catalogue_alignment"]["verdict"] == "ALIGNED"


def test_delivery_activities_are_named_as_what_they_are(client, conn, approved):
    """Change Management has no catalogue L3 in v7.1, so nothing there could ever
    bridge. The card says "delivery / service" rather than "no capability link":
    the first is what the item is, the second reads like an unfinished mapping."""
    conn.execute("UPDATE mapping.scope_item_classification SET mapping_status = 'APPROVED'")
    r = client.get(
        "/api/scope-items", headers=TESTER, params={"platform": "Change Management", "limit": 500}
    ).json()
    assert r["total"] == 11
    # ten are a delivery service on both rails; Platform Governance / CoE Recommendations is SERVICE_ACTIVITY on the
    # capability side while the reference keeps it productised (ruling R3 KEEP), and the card says so (PLAN.md §36)
    by = {i["si_id"]: i for i in r["items"]}
    assert {i["linkage_status"] for i in r["items"] if i["si_id"] != "SI-CHM-003"} == {"DELIVERY_SERVICE"}
    assert by["SI-CHM-003"]["linkage_status"] == "SERVICE_ACTIVITY" and by["SI-CHM-003"]["delivery_service_agreement"] == "CAPABILITY_ONLY"
    assert all(i["delivery_service_agreement"] == "BOTH" for i in r["items"] if i["si_id"] != "SI-CHM-003")


def test_linkage_status_is_proposed_before_approval(client):
    item = client.get("/api/scope-items/SI-DC-037", headers=TESTER).json()
    assert item["linkage_status"] == "PROPOSED"
    assert item["sub_cap_ids"] is None
