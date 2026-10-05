"""AC-B09 — the Offering rail, the cards and the trace agree, and the eight
offerings are what the rail lists (PLAN.md §31.2.5).
"""
from conftest import TESTER


def test_the_rail_lists_the_eight_and_only_approved_items_count(client, conn):
    before = client.get("/api/offerings", headers=TESTER).json()["offerings"]
    assert [o["offering_id"] for o in before] == sorted((o["offering_id"] for o in before), key=lambda i: next(x["offering_name"] for x in before if x["offering_id"] == i))
    assert len(before) == 8 and all(o["item_count"] == 0 and o["capability_count"] > 0 for o in before)
    conn.execute("UPDATE mapping.scope_item_offering_link SET mapping_status = 'APPROVED' WHERE confidence = 'H'")
    conn.execute("UPDATE mapping.scope_item_offering_link_secondary x SET mapping_status = 'APPROVED' FROM mapping.scope_item_offering_link l WHERE l.si_id = x.si_id AND l.mapping_status = 'APPROVED'")
    after = client.get("/api/offerings", headers=TESTER).json()["offerings"]
    counted = {o["offering_id"]: o["item_count"] for o in after}
    expected = {r["gtm_offering_id"]: r["n"] for r in conn.execute(
        "SELECT gtm_offering_id, count(DISTINCT si_id) AS n FROM mapping.v_scope_item_offering_link GROUP BY 1").fetchall()}
    assert {k: v for k, v in counted.items() if v} == expected
    assert sum(counted.values()) > 0


def test_card_offering_ids_equal_the_filter_for_every_item(client, conn, approved):
    """The card's offering_ids are the rail's: for every published item, the
    set of offerings whose filter returns it is exactly the array on its card."""
    page = client.get("/api/scope-items", headers=TESTER, params={"limit": 500}).json()["items"]
    assert len(page) == 387
    by_filter: dict[str, set] = {}
    for o in client.get("/api/offerings", headers=TESTER).json()["offerings"]:
        for si in client.get(f"/api/offerings/{o['offering_id']}/scope-items", headers=TESTER).json()["si_ids"]:
            by_filter.setdefault(si, set()).add(o["offering_id"])
    for item in page:
        assert set(item["offering_ids"] or []) == by_filter.get(item["si_id"], set()), item["si_id"]
        if item["offering_ids"]:
            assert item["offering_ids"][0] == item["primary_offering_id"]


def test_the_trace_reached_through_the_offering_rail_equals_the_capability_rail_s(client, approved):
    via_offering = client.get("/api/scope-items", headers=TESTER, params={"offering": "OFF-DMOD", "limit": 500}).json()["items"]
    via_capability = client.get("/api/scope-items", headers=TESTER, params={"l1": "P4C1.4", "limit": 500}).json()["items"]
    a = next(i for i in via_offering if i["si_id"] == "SI-DC-037")
    b = next(i for i in via_capability if i["si_id"] == "SI-DC-037")
    assert (a["sub_cap_ids"], a["offering_ids"], a["primary_capability_id"]) == (b["sub_cap_ids"], b["offering_ids"], b["primary_capability_id"])
    assert a["offering_ids"] == ["OFF-DMOD", "OFF-FSCP"] and a["primary_capability_name"] == "Customer 360 Golden Record"


def test_the_five_non_gtm_catalogue_offerings_are_off_the_rail_but_still_evidence(client, conn, approved):
    rail = {o["offering_id"] for o in client.get("/api/offerings", headers=TESTER).json()["offerings"]}
    assert not rail & {"OFF-PMI", "OFF-API-INTEG", "OFF-FRAUD-COMP", "OFF-LOYALTY", "OFF-MMS", "OFF-DATA-MOD", "OFF-FSC-PLATFORM"}
    r = client.get("/api/offerings/OFF-PMI/scope-items", headers=TESTER).json()
    assert r["total"] == 0
    # the catalogue projection is untouched and the evidence still names them
    assert conn.execute("SELECT count(*) AS n FROM offref.productised_offering WHERE offering_id = 'OFF-PMI'").fetchone()["n"] == 1
    evidence = client.get("/api/scope-items/SI-DC-037/offerings", headers=TESTER).json()["catalogue_evidence"]
    assert "OFF-PMI" in {e["catalogue_offering_id"] for e in evidence}


def test_a_retired_item_leaves_the_offering_rail(client, conn, approved):
    assert "SI-DC-037" in client.get("/api/offerings/OFF-DMOD/scope-items", headers=TESTER).json()["si_ids"]
    conn.execute("UPDATE gsim.scope_item SET lifecycle_status = 'RETIRED' WHERE si_id = 'SI-DC-037'")
    assert "SI-DC-037" not in client.get("/api/offerings/OFF-DMOD/scope-items", headers=TESTER).json()["si_ids"]


def test_the_overview_counts_the_two_new_queues(client, conn, steward):
    counts = client.get("/api/admin/overview", headers=steward).json()["counts"]
    assert counts["offering_links_pending"] == 387 and counts["offering_links_approved"] == 0
    attention = client.get("/api/admin/overview", headers=steward).json()["attention"]
    assert any(a["kind"] == "offering" and "387 offering decision" in a["what"] for a in attention)
    dq = client.get("/api/data-quality", headers=steward).json()
    assert dq["v_items_without_offering_link"]["count"] == 0
    assert "v_offering_link_contradicts_catalogue" in dq
