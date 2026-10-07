"""Flow F10 completed: new-Group candidates, bridge proposals, the unbridged
path (PRD-AC-009), and the audit screen (F14 routing target)."""
from conftest import TESTER, grant, make_estimate


def test_candidate_under_new_group_is_classified_on_publication(client, conn, writer, steward, approved):
    _, rev = make_estimate(client, headers=steward)   # promoting is the builder's (§28)
    custom = client.post(f"/api/revisions/{rev}/lines/custom", headers=steward, json={
        "template_name": "Streaming Telemetry Setup", "platform": "Data Cloud",
        "group": "Brand New Group", "description": "new group candidate",
        "role": "Consultant", "level_1_hours": 4, "level_2_hours": 8, "level_3_hours": 16,
    }).json()
    candidate = client.post(f"/api/lines/{custom['line_id']}/promote", headers=steward, json={}).json()
    assert candidate["is_new_group"] is True

    suggestions = client.get(f"/api/candidates/{candidate['candidate_id']}/group-suggestions",
                             headers=steward).json()["suggestions"]
    assert suggestions and all(s["sibling_items_carrying"] >= 1 for s in suggestions)

    client.post(f"/api/candidates/{candidate['candidate_id']}/review", headers=steward,
                json={"decision": "APPROVE"})
    published = client.post(f"/api/candidates/{candidate['candidate_id']}/publish", headers=steward).json()
    assert published["si_id"] == "SI-DC-058"
    assert published["classified_no_capability"] is True  # PRD-AC-009: the gap is visible
    classification = conn.execute(
        "SELECT classification, mapping_status FROM mapping.scope_item_classification WHERE si_id = %s AND domain = 'CAPABILITY'",
        (published["si_id"],),
    ).fetchone()
    assert classification == {"classification": "NO_CAPABILITY_LINK", "mapping_status": "PROPOSED"}
    item = client.get("/api/scope-items/SI-DC-058", headers=TESTER).json()
    assert item["sub_cap_ids"] is None  # honest: no linkage until the new Group's bridge is approved


def test_new_group_bridge_proposals_become_proposed_rows_on_publication(client, conn, writer, steward, approved):
    _, rev = make_estimate(client, headers=steward)   # promoting is the builder's (§28)
    custom = client.post(f"/api/revisions/{rev}/lines/custom", headers=steward, json={
        "template_name": "Another Newcomer", "platform": "Data Cloud",
        "group": "Second New Group", "description": "with bridge proposals",
        "role": "Consultant", "level_1_hours": 1, "level_2_hours": 2, "level_3_hours": 3,
    }).json()
    candidate = client.post(f"/api/lines/{custom['line_id']}/promote", headers=steward, json={}).json()
    suggestion = client.get(f"/api/candidates/{candidate['candidate_id']}/group-suggestions",
                            headers=steward).json()["suggestions"][0]
    proposals = client.post(f"/api/candidates/{candidate['candidate_id']}/group-proposals", headers=steward,
                            json={"proposals": [{"l4_key": suggestion["l4_key"],
                                                 "rationale": "same feature as siblings"}]}).json()
    assert len(proposals["proposals"]) == 1
    client.post(f"/api/candidates/{candidate['candidate_id']}/review", headers=steward, json={"decision": "APPROVE"})
    published = client.post(f"/api/candidates/{candidate['candidate_id']}/publish", headers=steward).json()
    bridge = conn.execute(
        "SELECT mapping_status, origin FROM mapping.group_l4_link WHERE platform_name = 'Data Cloud' AND group_name = 'Second New Group'",
    ).fetchall()
    assert bridge and all(b == {"mapping_status": "PROPOSED", "origin": "PUBLICATION"} for b in bridge)
    # proposed is not approved: the item is still classified until review approves the bridge
    assert published["classified_no_capability"] is True


def test_group_proposals_refused_for_existing_group(client, writer, steward, approved):
    _, rev = make_estimate(client, headers=steward)   # promoting is the builder's (§28)
    custom = client.post(f"/api/revisions/{rev}/lines/custom", headers=steward, json={
        "template_name": "Existing Group Candidate", "platform": "Data Cloud",
        "group": "Identity Resolution", "description": "existing group",
        "role": "Consultant", "level_1_hours": 1, "level_2_hours": 2, "level_3_hours": 3,
    }).json()
    candidate = client.post(f"/api/lines/{custom['line_id']}/promote", headers=steward, json={}).json()
    r = client.post(f"/api/candidates/{candidate['candidate_id']}/group-proposals", headers=steward,
                    json={"proposals": [{"l4_key": "whatever"}]})
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "GROUP_NOT_NEW"


def test_audit_screen_is_role_gated_and_filterable(client, conn, writer, steward, approved):
    _, rev = make_estimate(client)
    assert client.get("/api/audit", headers=TESTER).status_code == 403
    # AUDITOR alone opens nothing: the admin layer is the Administrator's
    grant(conn, "auditor.only@zennify.com", "AUDITOR")
    assert client.get("/api/audit", headers={"X-Dev-User": "auditor.only@zennify.com"}).status_code == 403
    grant(conn, "auditor@zennify.com", "AUDITOR", "ADMIN")
    auditor = {"X-Dev-User": "auditor@zennify.com"}
    # an estimate's events are the workspace owner's to read (PLAN.md §28, §41 E6): an Administrator who is
    # not the owner sees estimate events only where they are the actor; the builder sees their own
    log = client.get("/api/audit", headers=auditor, params={"action": "CREATE_ESTIMATE"}).json()
    assert log["total"] == 0
    mine = client.get("/api/audit", headers={**TESTER}, params={"action": "CREATE_ESTIMATE"})
    assert mine.status_code == 403   # the builder is not an Administrator here; the ledger is the console's
    import os
    os.environ["ESTIMATOR_OWNER_EMAIL"] = "auditor@zennify.com"
    try:
        log = client.get("/api/audit", headers=auditor, params={"action": "CREATE_ESTIMATE"}).json()
        assert log["total"] >= 1
        assert all(e["action"] == "CREATE_ESTIMATE" for e in log["events"])
    finally:
        os.environ.pop("ESTIMATOR_OWNER_EMAIL", None)
    log = client.get("/api/audit", headers=auditor, params={"action": "PROPOSE_PLATFORM_LINK"}).json()
    assert all(e["action"] == "PROPOSE_PLATFORM_LINK" for e in log["events"])
