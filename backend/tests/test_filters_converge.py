"""Phase 1 gate: with every proposed bridge approved in the test transaction,
the capability and offering endpoints return the item sets validation.sql
predicts (360 items with capability and with offerings since migration 0007:
the fifteen classified delivery activities no longer inherit their Group), all counts distinct,
and the same item shows the same trace on every rail."""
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
    assert len(union) == 360


def test_offering_endpoints_union_is_every_linked_item(client, approved):
    offerings = client.get("/api/offerings", headers=TESTER).json()["offerings"]
    assert len(offerings) == 13
    union: set[str] = set()
    pairs = 0
    for row in offerings:
        body = client.get(f"/api/offerings/{row['offering_id']}/scope-items", headers=TESTER).json()
        assert body["total"] == row["item_count"] == len(set(body["si_ids"]))
        union.update(body["si_ids"])
        pairs += body["total"]
    # every item that carries a capability carries an offering: the catalogue
    # maps offerings both by sub-capability (tab 12) and by the platforms the
    # offering declares it is delivered on (tab 10)
    assert len(union) == 360
    assert pairs == 1432  # item x offering pairs, many-to-many (1518 before 0007)


def test_same_item_same_trace_on_every_rail(client, approved):
    by_platform = client.get(
        "/api/scope-items", headers=TESTER,
        params={"platform": "Data Cloud", "group": "Identity Resolution"},
    ).json()["items"]
    by_capability = client.get(
        "/api/scope-items", headers=TESTER, params={"l2": "P4C1.4.2", "limit": 500}
    ).json()["items"]
    by_offering = client.get(
        "/api/scope-items", headers=TESTER, params={"offering": "OFF-DATA-MOD", "limit": 500}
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

    offs = client.get("/api/scope-items/SI-DC-037/offerings", headers=TESTER).json()["offerings"]
    assert [o["offering_id"] for o in offs][:1] == ["OFF-AGENTIC-WORKFORCE"]  # display order: overlap, then code
    assert len(offs) == 7
    assert offs[0]["is_primary"] is True


def test_no_capability_items_carry_their_classification(client, approved):
    r = client.get(
        "/api/scope-items", headers=TESTER, params={"platform": "Change Management", "limit": 500}
    ).json()
    assert all(i["linkage_status"] == "NO_CAPABILITY_LINK" for i in r["items"])


def test_linkage_status_is_proposed_before_approval(client):
    item = client.get("/api/scope-items/SI-DC-037", headers=TESTER).json()
    assert item["linkage_status"] == "PROPOSED"
    assert item["sub_cap_ids"] is None
