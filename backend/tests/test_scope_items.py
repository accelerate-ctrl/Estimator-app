"""GSIM catalogue reads: filters, cards, search, trace."""
from conftest import TESTER


def test_all_published_items_are_387(client):
    r = client.get("/api/scope-items?limit=1", headers=TESTER)
    assert r.status_code == 200
    assert r.json()["total"] == 387


def test_platform_rail_returns_the_identity_resolution_group(client):
    r = client.get(
        "/api/scope-items", headers=TESTER,
        params={"platform": "Data Cloud", "group": "Identity Resolution"},
    )
    body = r.json()
    ids = [i["si_id"] for i in body["items"]]
    assert body["total"] == 4
    assert ids == ["SI-DC-037", "SI-DC-038", "SI-DC-039", "SI-DC-040"]


def test_source_fields_are_verbatim_with_blanks(client):
    item = client.get("/api/scope-items/SI-DC-037", headers=TESTER).json()
    assert item["template_name"] == "Identity Resolution Ruleset - Accounts & Households"
    assert item["role_name"] == "Consultant"
    assert [item["level_1_hours"], item["level_2_hours"], item["level_3_hours"]] == [8, 16, 40]
    assert item["estimating_factor"] == "Fixed Estimate"
    assert item["assumptions"] is None  # legitimate blank stays blank


def test_two_rails_at_once_is_rejected(client):
    r = client.get("/api/scope-items", headers=TESTER, params={"platform": "Data Cloud", "l1": "P4C1.4"})
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "ONE_RAIL_AT_A_TIME"


def test_search_matches_template_name(client):
    r = client.get("/api/scope-items", headers=TESTER, params={"q": "Identity Resolution Ruleset"})
    ids = {i["si_id"] for i in r.json()["items"]}
    assert "SI-DC-037" in ids


def test_search_matches_scoping_questions(client):
    r = client.get(
        "/api/scope-items", headers=TESTER,
        params={"q": "Does FSC already maintain households"},
    )
    assert [i["si_id"] for i in r.json()["items"]] == ["SI-DC-037"]


def test_search_treats_like_wildcards_as_literals(client):
    # exactly two items contain a literal '%' in their searchable text; a bare
    # '%' must match those two, not all 387
    assert client.get("/api/scope-items", headers=TESTER, params={"q": "%"}).json()["total"] == 2
    assert client.get("/api/scope-items", headers=TESTER, params={"q": "___"}).json()["total"] == 0


def test_capability_rail_is_empty_before_approval(client):
    r = client.get("/api/scope-items", headers=TESTER, params={"l1": "P4C1.4"})
    assert r.json()["total"] == 0


def test_platform_rail_tree_counts_are_distinct_items(client):
    r = client.get("/api/scope-items/platforms", headers=TESTER)
    platforms = {p["platform_name"]: p for p in r.json()["platforms"]}
    assert len(platforms) == 10
    assert sum(p["item_count"] for p in platforms.values()) == 387
    groups = {g["group_name"]: g["item_count"] for g in platforms["Data Cloud"]["groups"]}
    assert groups["Identity Resolution"] == 4


def test_unknown_item_is_404(client):
    r = client.get("/api/scope-items/SI-XX-999", headers=TESTER)
    assert r.status_code == 404


# ---------------- delivery and service activities ----------------
#
# Product owner, v1.4.0: an item with no capability link is a delivery or
# service activity. It is not obliged to reach a capability or an offering, and
# the capability rail names it rather than dropping it — because an item that
# quietly vanished would read as a mapping gap, and one filed under a capability
# it does not deliver is worse than either.

def test_the_seed_classifies_service_activities_as_what_they_are(client, conn):
    """The defect this replaces: the loader recorded the prototype's svc=1
    evidence as NO_CAPABILITY_LINK, a value migration 0004's suppression does not
    read — so fifteen delivery activities inherited their Group's whole bridge."""
    rows = conn.execute(
        "SELECT classification, count(*) AS n FROM mapping.scope_item_classification "
        "WHERE domain = 'CAPABILITY' GROUP BY 1"
    ).fetchall()
    assert {r["classification"]: r["n"] for r in rows} == {"SERVICE_ACTIVITY": 27}


def test_a_service_activity_reaches_no_capability_and_no_offering(client, conn, approved):
    conn.execute("UPDATE mapping.scope_item_classification SET mapping_status = 'APPROVED'")
    # SI-AGF-011 is "Executive Readout" — it sits in a bridged Group and would
    # otherwise inherit nine sub-capabilities across five L1 capabilities
    assert client.get("/api/scope-items/SI-AGF-011/capabilities", headers=TESTER).json()["capabilities"] == []
    # The OFFERING half of this rule is superseded by the direct link (migration
    # 0016, PLAN.md §31.2): the reviewed workbook makes the Executive Readout a
    # capability Agentic Workforce sells (C01, AI Strategy & Use Case Discovery),
    # so the item carries that decision while still carrying no catalogue
    # capability — the two rails answer different questions.
    offs = client.get("/api/scope-items/SI-AGF-011/offerings", headers=TESTER).json()
    assert [o["offering_id"] for o in offs["offerings"]] == ["OFF-AGW"]
    assert offs["decision"]["capability_id"] == "OFF-AGW.C01" and offs["catalogue_alignment"]["catalogue_reaches"] == []


def test_every_published_item_is_either_mapped_or_named_as_delivery(client, conn, approved):
    conn.execute("UPDATE mapping.scope_item_classification SET mapping_status = 'APPROVED'")
    conn.execute("UPDATE mapping.scope_item_feature_link SET mapping_status = 'APPROVED', "
                 "reviewed_by = 'test', reviewed_at = now()")
    mapped = conn.execute(
        "SELECT count(DISTINCT si_id) AS n FROM mapping.v_scope_item_capability").fetchone()["n"]
    service = conn.execute("SELECT count(*) AS n FROM mapping.filter_delivery_service()").fetchone()["n"]
    total = conn.execute(
        "SELECT count(*) AS n FROM gsim.scope_item WHERE lifecycle_status = 'PUBLISHED'").fetchone()["n"]
    assert mapped == 360 and service == 27
    assert mapped + service == total == 387          # nothing is unexplained


def test_the_capability_rail_names_the_delivery_activities(client, conn):
    rail = client.get("/api/capabilities/l1", headers=TESTER).json()
    ds = rail["delivery_service"]
    assert ds["label"] == "Delivery & Service Activities"
    assert ds["item_count"] == 0 and ds["awaiting_review"] == 27      # nothing approved yet
    conn.execute("UPDATE mapping.scope_item_classification SET mapping_status = 'APPROVED'")
    ds = client.get("/api/capabilities/l1", headers=TESTER).json()["delivery_service"]
    assert ds["item_count"] == 27 and ds["awaiting_review"] == 0


def test_the_delivery_service_rail_returns_exactly_those_items(client, conn):
    assert client.get("/api/scope-items", headers=TESTER,
                      params={"delivery_service": "true"}).json()["total"] == 0
    conn.execute("UPDATE mapping.scope_item_classification SET mapping_status = 'APPROVED'")
    r = client.get("/api/scope-items", headers=TESTER,
                   params={"delivery_service": "true", "limit": 500}).json()
    assert r["total"] == 27 and r["rail"] == "delivery_service"
    # the rail is the capability side's classification; the card calls an item a delivery service only when the
    # offering side agrees — the four the reference keeps productised (ruling R3 KEEP) print the disagreement
    by = {i["si_id"]: i for i in r["items"]}
    assert {si for si, i in by.items() if i["linkage_status"] == "SERVICE_ACTIVITY"} == {"SI-AGF-010", "SI-AGF-011", "SI-AGF-014", "SI-CHM-003"}
    assert {i["linkage_status"] for si, i in by.items() if si not in ("SI-AGF-010", "SI-AGF-011", "SI-AGF-014", "SI-CHM-003")} == {"DELIVERY_SERVICE"}
    assert by["SI-AGF-011"]["delivery_service_agreement"] == "CAPABILITY_ONLY" and by["SI-AGF-009"]["delivery_service_agreement"] == "BOTH"


def test_delivery_service_is_a_rail_of_its_own(client):
    r = client.get("/api/scope-items", headers=TESTER,
                   params={"delivery_service": "true", "l1": "P4C1.4"})
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "ONE_RAIL_AT_A_TIME"


def test_every_rail_lists_scope_items_alphabetically(client, approved):
    """PLAN.md §44: Template name first, SI_ID as the tie-break, on every rail and in search."""
    for params in ({}, {"platform": "Data Cloud"}, {"l1": "P4C1.4"}, {"offering": "OFF-DMOD"}, {"q": "data"}):
        items = client.get("/api/scope-items", headers=TESTER, params={**params, "limit": 500}).json()["items"]
        assert items, params
        keys = [(i["template_name"].lower(), i["si_id"]) for i in items]   # case-insensitive, code-point order: the same on every locale
        assert keys == sorted(keys), params


def test_the_card_names_the_sub_capability_aligned_with_the_primary_offering(client, conn, approved):
    """PLAN.md §47: the card's face carries the primary productised offering and ONE
    sub-capability — the item's sub-capability that the primary offering's effective
    matrix lists; the rest stay in the pane. Read from the views that exist."""
    item = client.get("/api/scope-items/SI-DC-037", headers=TESTER).json()
    assert item["sub_cap_names"] == ["Identity Resolution & Unified Customer Profile"]
    assert item["aligned_sub_cap_id"] == "P4C1.4.2"
    assert item["aligned_sub_cap_name"] == "Identity Resolution & Unified Customer Profile"
    # an item with no approved capability names none, and says nothing invented
    conn.execute("UPDATE mapping.scope_item_classification SET mapping_status = 'APPROVED'")
    none = client.get("/api/scope-items/SI-AGF-011", headers=TESTER).json()
    assert none["sub_cap_names"] is None and none["aligned_sub_cap_name"] is None
