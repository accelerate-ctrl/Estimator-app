"""Offering Mapping Review on the direct link (migration 0016, PLAN.md §31.2.5
and §31.2.8; acceptance AC-B09, AC-B12).

The 387 reference decisions arrive PROPOSED and reach nothing. A person
approves them — in bulk by confidence band, or one at a time — and from that
moment the Offering rail, the cards and new estimate lines carry them. An
automatic decision is confirmed by a person; a reviewer's own decision
replaces whatever stood, with a reason, and the database refuses what the
contract forbids.
"""
from conftest import TESTER, grant, make_estimate

REVIEWER = {"X-Dev-User": "offering.reviewer@zennify.com"}


def _reviewer(conn):
    grant(conn, REVIEWER["X-Dev-User"], "OFFERING_MAPPING_REVIEWER", "ADMIN")
    return REVIEWER


def test_the_offering_reviewer_role_alone_opens_nothing(client, conn):
    grant(conn, "offering.only@zennify.com", "OFFERING_MAPPING_REVIEWER")
    assert client.get("/api/offering-review/items", headers={"X-Dev-User": "offering.only@zennify.com"}).status_code == 403
    assert client.get("/api/offering-review/items", headers=TESTER).status_code == 403


def test_nothing_reaches_the_rail_until_a_person_approves(client, conn):
    reviewer = _reviewer(conn)
    counts = client.get("/api/offering-review/items", headers=reviewer, params={"limit": 1}).json()["counts"]
    assert counts["proposed"] == 387 and counts["approved"] == 0 and counts["undecided"] == 0
    assert counts["proposed_h"] == 194 and counts["proposed_m"] == 183 and counts["proposed_l"] == 10
    offerings = client.get("/api/offerings", headers=TESTER).json()["offerings"]
    assert len(offerings) == 8 and all(o["item_count"] == 0 for o in offerings)
    card = client.get("/api/scope-items/SI-DC-037", headers=TESTER).json()
    assert card["offering_ids"] is None and card["offering_link_state"] == "PROPOSED"
    body = client.get("/api/scope-items/SI-DC-037/offerings", headers=TESTER).json()
    assert body["offerings"] == []
    assert body["decision"]["label"] == "Offering decision awaiting review · suggested Data Modernization · Customer 360 Golden Record"


def test_bulk_approval_by_confidence_takes_the_reference_on_in_three_steps(client, conn):
    reviewer = _reviewer(conn)
    first = client.post("/api/offering-review/bulk-approve", headers=reviewer, json={"confidence": ["H"]}).json()
    assert first["approved"] == 194
    rail = client.get("/api/offerings", headers=TESTER).json()["offerings"]
    assert sum(o["item_count"] for o in rail) > 0
    second = client.post("/api/offering-review/bulk-approve", headers=reviewer, json={"confidence": ["M"]}).json()
    assert second["approved"] == 183
    counts = client.get("/api/offering-review/items", headers=reviewer, params={"limit": 1}).json()["counts"]
    assert counts["proposed"] == 10 and counts["approved"] == 377
    # the Low rows are decided singly, with the workbook's reason in front of the person
    low = client.get("/api/offering-review/items", headers=reviewer, params={"state": "PROPOSED"}).json()
    assert low["total"] == 10 and all(i["confidence"] == "L" and i["rationale"] for i in low["items"])
    # one audit row per decision, under the person's address
    n = conn.execute("SELECT count(*) AS n FROM audit.audit_event WHERE action = 'OFFERING_LINK_APPROVE' AND actor = %s",
                     (REVIEWER["X-Dev-User"],)).fetchone()["n"]
    assert n == 377
    # a second bulk approval of the same band approves nothing twice
    assert client.post("/api/offering-review/bulk-approve", headers=reviewer, json={"confidence": ["H"]}).json()["approved"] == 0


def test_approving_an_item_approves_its_secondary_links_with_it(client, conn):
    reviewer = _reviewer(conn)
    before = client.get("/api/scope-items/SI-FSC-013/offerings", headers=TESTER).json()
    assert before["offerings"] == []
    r = client.post("/api/offering-review/items/SI-FSC-013/decision", headers=reviewer, json={"decision": "APPROVE"})
    assert r.status_code == 200, r.text
    after = client.get("/api/scope-items/SI-FSC-013/offerings", headers=TESTER).json()["offerings"]
    # Case Management: Contact Center primary (Agent Desktop), also DAO and DLP
    assert [(o["offering_id"], o["is_primary"]) for o in after] == [("OFF-CCM", True), ("OFF-DAO", False), ("OFF-DLP", False)]
    assert "SI-FSC-013" in client.get("/api/offerings/OFF-DAO/scope-items", headers=TESTER).json()["si_ids"]
    # and the rail agrees with the card for the item (AC-B09)
    card = client.get("/api/scope-items/SI-FSC-013", headers=TESTER).json()
    assert card["offering_ids"] == ["OFF-CCM", "OFF-DAO", "OFF-DLP"] and card["primary_offering_id"] == "OFF-CCM"


def test_an_enabling_item_carries_its_status_and_no_offering(client, conn):
    reviewer = _reviewer(conn)
    client.post("/api/offering-review/items/SI-FSC-130/decision", headers=reviewer, json={"decision": "APPROVE"})
    body = client.get("/api/scope-items/SI-FSC-130/offerings", headers=TESTER).json()
    assert body["offerings"] == []
    assert body["decision"]["link_status"] == "ENABLING"
    assert sorted(body["decision"]["enables_offering_ids"]) == ["OFF-CCM", "OFF-DAO", "OFF-DLP", "OFF-FSCP"]
    assert body["decision"]["label"].startswith("Enabling · set-up for ")
    assert "SI-FSC-130" not in client.get("/api/offerings/OFF-FSCP/scope-items", headers=TESTER).json()["si_ids"]


def test_a_gap_item_names_its_cluster(client, conn):
    reviewer = _reviewer(conn)
    client.post("/api/offering-review/items/SI-FSC-087/decision", headers=reviewer, json={"decision": "APPROVE"})
    body = client.get("/api/scope-items/SI-FSC-087/offerings", headers=TESTER).json()
    assert body["offerings"] == [] and body["decision"]["gap_cluster_id"] == "GC-FBK"
    assert body["decision"]["label"] == "Offering gap (IP signal): Customer Feedback & Voice of Customer"


def test_a_delivery_service_carries_its_type_and_reaches_no_rail(client, conn):
    reviewer = _reviewer(conn)
    r = client.post("/api/offering-review/items/SI-CHM-001/decision", headers=reviewer, json={"decision": "APPROVE"})
    assert r.status_code == 200 and r.json()["link_status"] == "DELIVERY_SERVICE" and r.json()["service_type"] == "CHANGE_MANAGEMENT"
    body = client.get("/api/scope-items/SI-CHM-001/offerings", headers=TESTER).json()
    assert body["offerings"] == [] and body["decision"]["label"] == "Delivery service · Change management"
    for o in client.get("/api/offerings", headers=TESTER).json()["offerings"]:
        assert "SI-CHM-001" not in client.get(f"/api/offerings/{o['offering_id']}/scope-items", headers=TESTER).json()["si_ids"]
    page = client.get("/api/offering-review/items", headers=reviewer, params={"link_status": "DELIVERY_SERVICE"}).json()
    assert page["total"] == 35 and all(i["service_type"] for i in page["items"])


def test_a_rejected_decision_is_kept_and_cannot_be_decided_twice(client, conn):
    reviewer = _reviewer(conn)
    r = client.post("/api/offering-review/items/SI-DC-037/decision", headers=reviewer, json={"decision": "REJECT", "comment": "SME disagrees"})
    assert r.status_code == 200 and r.json()["mapping_status"] == "REJECTED"
    assert r.json()["label"] == "Offering decision rejected · awaiting a replacement"
    again = client.post("/api/offering-review/items/SI-DC-037/decision", headers=reviewer, json={"decision": "APPROVE"})
    assert again.status_code == 409 and again.json()["detail"]["code"] == "DECISION_NOT_PENDING"
    assert client.get("/api/scope-items/SI-DC-037/offerings", headers=TESTER).json()["offerings"] == []


def test_the_reviewer_s_own_decision_replaces_the_reference_with_a_reason(client, conn):
    reviewer = _reviewer(conn)
    # Financial Accounts (FSC default, FSCP) → the reviewer says Contact Center
    # Agent Desktop: allowed for the Platform, but it disagrees with rule R12,
    # so the database wants an override reason (contract AC-24)
    body = {"link_status": "PRODUCTISED", "gtm_offering_id": "OFF-CCM", "capability_id": "OFF-CCM.C02",
            "confidence": "H", "reason": "financial accounts surface on the agent desktop first"}
    r = client.put("/api/offering-review/items/SI-FSC-069", headers=reviewer, json=body)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "OFFERING_DISAGREES_WITH_RULE", r.text
    assert "R12" in r.json()["detail"]["rule"]
    r = client.put("/api/offering-review/items/SI-FSC-069", headers=reviewer, json={**body, "override_reason": "SME ruling 2026-10-06"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["method"] == "SME" and d["origin"] == "USER" and d["mapping_status"] == "APPROVED"
    assert d["gtm_offering_id"] == "OFF-CCM" and d["offering_id"] == "OFF-CCM" and d["override_reason"] == "SME ruling 2026-10-06"
    assert d["data_product_offering_id"] is None and d["capability_id"] == "OFF-CCM.C02" and d["integrity"] == []
    assert d["reviewed_by"] == REVIEWER["X-Dev-User"]
    audit = conn.execute(
        "SELECT detail FROM audit.audit_event WHERE action = 'OFFERING_LINK_SME' AND entity_id = 'SI-FSC-069'").fetchone()["detail"]
    assert audit["before"]["offering_id"] == "OFF-FSCP" and audit["after"]["offering_id"] == "OFF-CCM"


def test_the_database_refuses_what_the_platform_guard_forbids(client, conn):
    reviewer = _reviewer(conn)
    # a Data Cloud item as Financial Services Customer Platform: never, whatever the reason
    r = client.put("/api/offering-review/items/SI-DC-018", headers=reviewer, json={
        "link_status": "PRODUCTISED", "gtm_offering_id": "OFF-FSCP", "capability_id": "OFF-FSCP.C01",
        "reason": "trying", "override_reason": "trying harder"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "OFFERING_NOT_ALLOWED_FOR_PLATFORM", r.text
    # a capability of another offering (R3)
    r = client.put("/api/offering-review/items/SI-DC-018", headers=reviewer, json={
        "link_status": "PRODUCTISED", "gtm_offering_id": "OFF-DMOD", "data_product_offering_id": "OFF-DMOD-D20", "capability_id": "OFF-FSCP.C01", "reason": "wrong capability"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "CAPABILITY_NOT_OF_OFFERING", r.text
    # a Data Modernization decision without its data product, and a data product under another offering (R2)
    r = client.put("/api/offering-review/items/SI-DC-018", headers=reviewer, json={
        "link_status": "PRODUCTISED", "gtm_offering_id": "OFF-DMOD", "reason": "no data product"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "DATA_PRODUCT_REQUIRED", r.text
    r = client.put("/api/offering-review/items/SI-DC-018", headers=reviewer, json={
        "link_status": "PRODUCTISED", "gtm_offering_id": "OFF-PCE", "data_product_offering_id": "OFF-DMOD-D20", "capability_id": "OFF-PCE.C01", "reason": "wrong home", "override_reason": "x"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "DATA_PRODUCT_NOT_OF_OFFERING", r.text
    # a gap row with an offering
    r = client.put("/api/offering-review/items/SI-DC-018", headers=reviewer, json={
        "link_status": "GAP", "gtm_offering_id": "OFF-DMOD", "gap_cluster_id": "GC-SEC", "reason": "shape"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "OFFERING_LINK_SHAPE", r.text
    # the reference row is untouched by three refusals
    d = client.get("/api/offering-review/items/SI-DC-018", headers=reviewer).json()
    assert (d["gtm_offering_id"], d["data_product_offering_id"], d["capability_id"]) == ("OFF-DMOD", "OFF-DMOD-D20", "OFF-DMOD.C01")


def test_an_automatic_decision_is_confirmed_by_a_person(client, conn):
    reviewer = _reviewer(conn)
    conn.execute("""UPDATE offering.scope_item_mapping
                       SET mapping_status = 'APPROVED', reviewed_by = 'autolink', reviewed_at = now(), origin = 'AUTOLINK',
                           method = 'AUTO_OFFERING_CONFIRM_CAPABILITY', capability_confirmed = false
                     WHERE si_id = 'SI-DC-050'""")
    listed = client.get("/api/offering-review/items", headers=reviewer, params={"state": "CAPABILITY_TO_CONFIRM"}).json()
    assert [i["si_id"] for i in listed["items"]] == ["SI-DC-050"]
    # for Data Modernization the thing to confirm is the data product
    assert listed["items"][0]["label"].endswith("(data product to confirm)")
    assert client.get("/api/offering-review/items", headers=reviewer, params={"state": "UNCONFIRMED"}).json()["total"] == 1
    r = client.post("/api/offering-review/items/SI-DC-050/confirm", headers=reviewer)
    assert r.status_code == 200 and r.json()["reviewed_by"] == REVIEWER["X-Dev-User"] and r.json()["capability_confirmed"] is True
    assert r.json()["method"] == "AUTO_OFFERING_CONFIRM_CAPABILITY"   # the history says it was automatic
    assert client.post("/api/offering-review/items/SI-DC-050/confirm", headers=reviewer).status_code == 409


def test_the_detail_shows_the_rule_the_secondary_links_and_the_catalogue_s_evidence(client, conn, approved):
    reviewer = _reviewer(conn)
    d = client.get("/api/offering-review/items/SI-DC-037", headers=reviewer).json()
    assert d["routed_offering_id"] == "OFF-DMOD" and d["routed_rule_id"] == "R06" and d["rule_id"] == "R06"
    assert [(x["gtm_offering_id"], x["link_type"], x["is_primary"]) for x in d["secondary"]] == [("OFF-FSCP", "DELIVERS", False)]
    assert (d["data_product_offering_id"], d["data_product_offering_name"], d["capability_id"]) == ("OFF-DMOD-D01", "Customer 360 Golden Record", "OFF-DMOD.C01")
    # the catalogue derivation: five contracted offerings tied at overlap 1/1, none of them a decision (0024)
    assert len(d["catalogue_evidence"]) == 5 and {e["alignment_status"] for e in d["catalogue_evidence"]} == {"MULTIPLE_CANDIDATES"}
    assert d["rationale"].startswith("Data Cloud rule: primary = Data Modernization")


def test_the_worklist_filters_and_pages(client, conn, approved):
    reviewer = _reviewer(conn)
    page = client.get("/api/offering-review/items", headers=reviewer, params={"link_status": "GAP", "limit": 10}).json()
    assert page["total"] == 25 and len(page["items"]) == 10
    page = client.get("/api/offering-review/items", headers=reviewer, params={"offering": "OFF-SPOG"}).json()
    assert page["total"] == 4
    page = client.get("/api/offering-review/items", headers=reviewer, params={"offering": "OFF-DMOD", "data_product": "OFF-DMOD-D06"}).json()
    assert page["total"] >= 1 and all(i["data_product_offering_id"] == "OFF-DMOD-D06" for i in page["items"])
    page = client.get("/api/offering-review/items", headers=reviewer, params={"platform": "Change Management", "state": "APPROVED"}).json()
    assert page["total"] == 11
    page = client.get("/api/offering-review/items", headers=reviewer, params={"q": "identity resolution ruleset"}).json()
    assert {i["si_id"] for i in page["items"]} >= {"SI-DC-037", "SI-DC-038"}
    assert client.get("/api/offering-review/items", headers=reviewer, params={"state": "NOPE"}).status_code == 422


def test_the_rules_and_the_route_are_readable(client, conn):
    reviewer = _reviewer(conn)
    rules = client.get("/api/offering-review/rules", headers=reviewer).json()["rules"]
    assert len(rules) == 20 and [r["rule_id"] for r in rules][:3] == ["R01", "R02", "R03"]
    assert all(r["is_active"] for r in rules)
    routed = client.get("/api/offering-review/route", headers=reviewer,
                        params={"platform": "Financial Services Cloud", "group": "FSC", "template": "Mortgage Application Document Checklist"}).json()
    assert routed["gtm_offering_id"] == "OFF-DLP" and routed["rule_id"] == "R11"


def test_a_frozen_revision_keeps_the_decision_as_it_stood_and_a_draft_follows_the_new_one(client, conn, writer, approved):
    reviewer = _reviewer(conn)
    est, rev = make_estimate(client)
    client.post(f"/api/revisions/{rev}/lines", headers=TESTER, json={"si_id": "SI-FSC-069"})
    client.post(f"/api/revisions/{rev}/calculate", headers=TESTER)
    rev2 = client.post(f"/api/estimates/{est}/revisions", headers=TESTER, json={}).json()["revision_id"]   # rev is SUPERSEDED now
    # the reviewer then moves SI-FSC-069 to Contact Center: the frozen revision keeps FSCP in its resolution
    # and its attribution; the draft copy follows the mapping of record in both (PLAN.md §41 E5, E7)
    client.put("/api/offering-review/items/SI-FSC-069", headers=reviewer, json={
        "link_status": "PRODUCTISED", "gtm_offering_id": "OFF-CCM", "capability_id": "OFF-CCM.C02",
        "reason": "moved", "override_reason": "SME ruling"})
    frozen = client.get(f"/api/revisions/{rev}", headers=TESTER).json()["lines"][0]
    assert [o["offering_id"] for o in frozen["offering_attribution"]] == ["OFF-FSCP"]
    assert frozen["offering_resolution"]["gtm_offering_id"] == "OFF-FSCP"
    draft = client.get(f"/api/revisions/{rev2}", headers=TESTER).json()["lines"][0]
    assert [o["offering_id"] for o in draft["offering_attribution"]] == ["OFF-CCM"]
    assert draft["offering_resolution"]["gtm_offering_id"] == "OFF-CCM"
    # a line added now carries the new decision
    _, rev2 = make_estimate(client, name="later")
    client.post(f"/api/revisions/{rev2}/lines", headers=TESTER, json={"si_id": "SI-FSC-069"})
    line2 = client.get(f"/api/revisions/{rev2}", headers=TESTER).json()["lines"][0]
    assert [o["offering_id"] for o in line2["offering_attribution"]] == ["OFF-CCM"]


def test_the_secondary_links_follow_a_decision_that_changes_kind(client, conn):
    reviewer = _reviewer(conn)
    # a productised item becomes enabling: its DELIVERS rows go to the link history (never silently) and leave the rail;
    # the reviewer names what it enables, or the database says an enabling item must enable something
    r = client.put("/api/offering-review/items/SI-FSC-013", headers=reviewer,
                   json={"link_status": "ENABLING", "confidence": "H", "reason": "case management here is set-up work"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "ENABLES_REQUIRED", r.text
    r = client.put("/api/offering-review/items/SI-FSC-013", headers=reviewer,
                   json={"link_status": "ENABLING", "enables_offering_ids": ["OFF-CCM"], "confidence": "H", "reason": "case management here is set-up work"})
    assert r.status_code == 200, r.text
    assert r.json()["also_delivers"] in (None, []) and r.json()["link_status"] == "ENABLING" and r.json()["enables_offering_ids"] == ["OFF-CCM"]
    assert conn.execute("SELECT count(*) AS n FROM offering.scope_item_link WHERE si_id = 'SI-FSC-013' AND link_type = 'DELIVERS'").fetchone()["n"] == 0
    hist = conn.execute("SELECT count(*) AS n, min(removed_by) AS by FROM offering.scope_item_link_history WHERE si_id = 'SI-FSC-013'").fetchone()
    assert hist["n"] == 3 and hist["by"] == REVIEWER["X-Dev-User"]
    assert "SI-FSC-013" not in client.get("/api/offerings/OFF-DAO/scope-items", headers=TESTER).json()["si_ids"]
    # an enabling item becomes productised (FSCP, as rule R12 says): its ENABLES rows stay (a productised item may enable
    # other offerings), its primary link is written through
    r = client.put("/api/offering-review/items/SI-FSC-130", headers=reviewer,
                   json={"link_status": "PRODUCTISED", "gtm_offering_id": "OFF-FSCP", "capability_id": "OFF-FSCP.C03",
                         "confidence": "M", "reason": "profiles are advisor workflow configuration"})
    assert r.status_code == 200, r.text
    assert r.json()["gtm_offering_id"] == "OFF-FSCP" and r.json()["capability_id"] == "OFF-FSCP.C03"
    prim = conn.execute("SELECT offering_id, capability_id, mapping_status FROM offering.scope_item_link WHERE si_id = 'SI-FSC-130' AND is_primary").fetchone()
    assert (prim["offering_id"], prim["capability_id"], prim["mapping_status"]) == ("OFF-FSCP", "OFF-FSCP.C03", "APPROVED")
    assert conn.execute("SELECT count(*) AS n FROM offering.v_relationship_violations").fetchone()["n"] == 0
