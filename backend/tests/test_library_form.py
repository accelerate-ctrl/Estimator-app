"""The "+ Add to library" form the prototype specifies, end to end.

Two controls make it more than a form, and both are enforced by the database
rather than by the interface: the DESIGNATION decides whether the published item
binds to capabilities at all, and the CAPABILITY BINDING is offered only from
the set that is legal for the item's Platform and Group — because an item is
never linked wider than its Group.
"""
import time

from conftest import TESTER, grant, make_estimate

NEW = {
    "platform_name": "Data Cloud", "group_name": "Identity Resolution",
    "template_name": "Household Reconciliation Ruleset",
    "description": "Reconcile household membership across sources.",
    "role_name": "Consultant", "level_1_hours": 8, "level_2_hours": 16, "level_3_hours": 24,
}


def publish(client, conn, steward, body):
    """Propose, approve and publish in one go — the Steward's whole path."""
    candidate = client.post("/api/candidates", headers=steward, json=body).json()
    client.post(f"/api/candidates/{candidate['candidate_id']}/review", headers=steward, json={"decision": "APPROVE"})
    published = client.post(f"/api/candidates/{candidate['candidate_id']}/publish", headers=steward).json()
    return candidate, published


def test_the_legal_set_of_a_bridged_group_is_that_group_s_bridge(client, steward, approved):
    r = client.get("/api/capabilities/legal-set?platform=Data Cloud&group=Identity Resolution", headers=steward)
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "GROUP_BRIDGE" and body["is_new_group"] is False
    # the Identity Resolution group is bridged entirely onto one sub-capability
    assert [s["sub_cap_id"] for s in body["sub_capabilities"]] == ["P4C1.4.2"]
    only = body["sub_capabilities"][0]
    assert only["in_group_default"] is True                 # "Use group defaults" would pick it
    assert only["l3_id"] == "L3-SF-DATA-CLOUD"              # the justification
    assert "Identity Resolution" in only["witness_feature"]  # the evidence


def test_a_group_nobody_has_bridged_falls_back_to_the_platform(client, steward, approved):
    body = client.get("/api/capabilities/legal-set?platform=Data Cloud&group=Brand New Group",
                      headers=steward).json()
    assert body["source"] == "PLATFORM_L3" and body["is_new_group"] is True
    # wider than one Group, but still only what the Platform's approved L3s reach
    assert len(body["sub_capabilities"]) > 1
    assert all(not s["in_group_default"] for s in body["sub_capabilities"])


def test_the_offering_is_previewed_from_the_rule_not_tagged(client, steward, conn, approved):
    """The Add-to-library form shows what the words imply before anyone decides
    (PLAN.md §31.2.8 d): the routing rule's offering and the linker's status and
    capability, and nothing is written."""
    before = conn.execute("SELECT count(*) AS n FROM offering.scope_item_mapping").fetchone()["n"]
    preview = client.post("/api/offerings/preview-link", headers=steward, json={
        "platform": "Data Cloud", "group": "Identity Resolution", "template_name": "Member 360 Household Roll-up",
        "description": "Build a household roll-up of member accounts across cores with match rules on address and shared account ownership"}).json()
    assert preview["routed_offering_id"] == "OFF-DMOD" and preview["rule_id"] == "R06"
    assert preview["status"] == "PRODUCTISED" and preview["offering_id"] == "OFF-DMOD"
    assert preview["capability_id"] == "OFF-DMOD.C01" and preview["offering_name"] == "Data Modernization"
    assert preview["data_product_offering_id"].startswith("OFF-DMOD-D") and preview["data_product_offering_name"]
    assert preview["action"] in ("AUTO_LINK", "AUTO_OFFERING_CONFIRM_CAPABILITY", "REVIEW")
    assert conn.execute("SELECT count(*) AS n FROM offering.scope_item_mapping").fetchone()["n"] == before


def test_a_binding_outside_the_legal_set_is_refused_by_name(client, steward, approved):
    r = client.post("/api/candidates", headers=steward, json={**NEW, "sub_cap_ids": ["P4C2.7.4"]})
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "BINDING_OUTSIDE_LEGAL_SET"
    assert "never linked wider than its Group" in r.json()["detail"]["rule"]


def test_the_chosen_binding_becomes_the_published_item_s_own_narrowing(client, conn, steward, approved):
    candidate, published = publish(client, conn, steward, {**NEW, "sub_cap_ids": ["P4C1.4.2"]})
    assert candidate["designation"] == "PLATFORM_BUILD" and candidate["bound_features"] == 1
    rows = conn.execute(
        "SELECT l4_key, mapping_status, origin FROM mapping.scope_item_feature_link WHERE si_id = %s",
        (published["si_id"],),
    ).fetchall()
    assert len(rows) == 1
    # PROPOSED, never approved by the act of publishing: a reviewer approves
    # every linkage row that reaches a rail
    assert rows[0]["mapping_status"] == "PROPOSED" and rows[0]["origin"] == "PUBLICATION"


def test_a_service_activity_publishes_bound_to_nothing(client, conn, steward, approved):
    candidate, published = publish(client, conn, steward, {
        **NEW, "template_name": "Household Reconciliation Workshop", "designation": "SERVICE_ACTIVITY"})
    assert candidate["designation"] == "SERVICE_ACTIVITY" and candidate["bound_features"] == 0
    classification = conn.execute(
        "SELECT classification, mapping_status FROM mapping.scope_item_classification WHERE si_id = %s AND domain = 'CAPABILITY'",
        (published["si_id"],),
    ).fetchone()
    assert classification == {"classification": "SERVICE_ACTIVITY", "mapping_status": "APPROVED"}
    # and it reaches nothing, in spite of sitting in a bridged Group
    assert conn.execute(
        "SELECT count(*) AS n FROM mapping.v_scope_item_capability WHERE si_id = %s", (published["si_id"],),
    ).fetchone()["n"] == 0
    assert conn.execute(
        "SELECT count(*) AS n FROM mapping.v_scope_item_offering WHERE si_id = %s", (published["si_id"],),
    ).fetchone()["n"] == 0


def test_a_service_activity_may_not_also_claim_a_binding(client, steward, approved):
    r = client.post("/api/candidates", headers=steward,
                    json={**NEW, "designation": "SERVICE_ACTIVITY", "sub_cap_ids": ["P4C1.4.2"]})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "SERVICE_ACTIVITY_BINDS_NOTHING"


def test_an_item_that_names_no_binding_still_inherits_its_group(client, conn, steward, approved):
    """The inheritance AC-008 depends on: proposing without choosing bindings
    leaves the item carrying its whole Group, exactly as before."""
    _, published = publish(client, conn, steward, {**NEW, "template_name": "Household Reconciliation Report"})
    assert published["inherited_l4_rows"] >= 1 and published["classified_no_capability"] is False
    assert conn.execute(
        "SELECT count(*) AS n FROM mapping.scope_item_feature_link WHERE si_id = %s", (published["si_id"],),
    ).fetchone()["n"] == 0
    assert conn.execute(
        "SELECT count(*) AS n FROM mapping.v_scope_item_capability WHERE si_id = %s", (published["si_id"],),
    ).fetchone()["n"] >= 1


def test_the_build_bar_renames_the_estimate_without_touching_its_revisions(client, conn, writer):
    estimate_id, revision_id = make_estimate(client, name="Before", client_name="Old client")
    renamed = client.patch(f"/api/estimates/{estimate_id}", headers=TESTER,
                           json={"estimate_name": "After", "client_name": "New client"}).json()
    assert renamed["estimate_name"] == "After" and renamed["client_name"] == "New client"
    assert client.get(f"/api/revisions/{revision_id}", headers=TESTER).json()["revision_no"] == 1
    assert conn.execute(
        "SELECT count(*) AS n FROM audit.audit_event WHERE action = 'RENAME_ESTIMATE'",
    ).fetchone()["n"] == 1


def test_an_estimate_cannot_be_renamed_to_nothing(client, writer):
    estimate_id, _ = make_estimate(client)
    r = client.patch(f"/api/estimates/{estimate_id}", headers=TESTER, json={"estimate_name": "   "})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "ESTIMATE_NAME_REQUIRED"


def test_another_account_cannot_rename_your_estimate(client, conn, writer):
    estimate_id, _ = make_estimate(client)
    grant(conn, "someone.else@zennify.com", "ESTIMATOR")
    r = client.patch(f"/api/estimates/{estimate_id}", headers={"X-Dev-User": "someone.else@zennify.com"},
                     json={"estimate_name": "Mine now"})
    assert r.status_code in (403, 404)


def test_the_legal_set_answers_inside_the_interface_budget(client, steward, approved):
    """TRD-PRF-001. The picker asks for this set as the proposer types, and the
    fallback path spans every sub-capability the Platform's L3s reach — reading
    the catalogue's L2-to-L3 pairs rather than its 12,201 features is what keeps
    that answerable. Guarded because the first version was not."""
    for group in ("Identity Resolution", "", "Brand New Group"):
        started = time.perf_counter()
        r = client.get(f"/api/capabilities/legal-set?platform=Data Cloud&group={group}", headers=steward)
        elapsed = time.perf_counter() - started
        assert r.status_code == 200
        assert elapsed < 1.0, f"legal-set for group={group!r} took {elapsed:.2f}s"


def test_every_offered_sub_capability_is_actually_bindable(client, steward, approved):
    """What the picker offers, the proposal accepts: the two resolve the legal
    set the same way, so nothing on screen is refused when it is chosen."""
    offered = client.get("/api/capabilities/legal-set?platform=Data Cloud&group=Identity Resolution",
                         headers=steward).json()["sub_capabilities"]
    r = client.post("/api/candidates", headers=steward, json={
        **NEW, "template_name": "Offered and accepted",
        "sub_cap_ids": [s["sub_cap_id"] for s in offered][:6],
    })
    assert r.status_code == 201 and r.json()["bound_features"] >= len(offered[:6])
