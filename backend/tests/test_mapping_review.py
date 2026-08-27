"""Flow F11 — bridge review: queue, structural rules, approval order, audit."""
import pytest
from conftest import grant


@pytest.fixture
def reviewer(conn):
    """The person who decides these rows. The admin layer is the Administrator's,
    so that is what opens it; the specialist code is recorded alongside."""
    grant(conn, "reviewer@zennify.com", "CAPABILITY_MAPPING_REVIEWER", "ADMIN")
    return {"X-Dev-User": "reviewer@zennify.com"}


def _dc_group_row(client, reviewer):
    links = client.get("/api/mapping/group-links", headers=reviewer,
                       params={"platform": "Data Cloud", "group": "Identity Resolution"}).json()["links"]
    return links[0]


def test_queue_lists_the_seeded_proposals(client, reviewer):
    pending = client.get("/api/mapping/pending", headers=reviewer).json()["pending"]
    kinds = {}
    for row in pending:
        kinds[row["kind"]] = kinds.get(row["kind"], 0) + 1
    assert kinds["PLATFORM_L3"] == 61
    assert kinds["GROUP_L4"] == 191
    assert kinds["ITEM_FEATURE"] == 637
    assert kinds["CLASSIFICATION"] == 27


def test_group_row_cannot_be_approved_before_its_platform_bridge(client, reviewer):
    row = _dc_group_row(client, reviewer)
    assert row["approvable"] is False and row["platform_bridge_status"] == "PROPOSED"
    r = client.post(
        f"/api/mapping/group-links/Data Cloud/Identity Resolution/{row['l4_key']}/decision",
        headers=reviewer, json={"decision": "APPROVE"},
    )
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "PLATFORM_BRIDGE_NOT_APPROVED"  # PRD-AC-004, named by the trigger


def test_approval_order_platform_then_group_updates_filters_instantly(client, conn, reviewer):
    for l3 in [r["l3_id"] for r in client.get("/api/mapping/platform-links", headers=reviewer,
                                              params={"platform": "Data Cloud"}).json()["links"]]:
        assert client.post(f"/api/mapping/platform-links/Data Cloud/{l3}/decision",
                           headers=reviewer, json={"decision": "APPROVE"}).json()["mapping_status"] == "APPROVED"
    row = _dc_group_row(client, reviewer)
    approved = client.post(
        f"/api/mapping/group-links/Data Cloud/Identity Resolution/{row['l4_key']}/decision",
        headers=reviewer, json={"decision": "APPROVE"},
    ).json()
    assert approved["mapping_status"] == "APPROVED" and approved["reviewed_by"] == "reviewer@zennify.com"
    found = client.get("/api/scope-items", headers=reviewer, params={"l2": "P4C1.4.2", "limit": 500}).json()
    assert {"SI-DC-037", "SI-DC-038", "SI-DC-039", "SI-DC-040"} <= {i["si_id"] for i in found["items"]}
    audited = conn.execute(
        "SELECT count(*) AS n FROM audit.audit_event WHERE action IN ('PLATFORM_LINK_APPROVE','GROUP_LINK_APPROVE')"
    ).fetchone()["n"]
    assert audited >= 7  # every decision audited


def test_item_cannot_be_linked_wider_than_its_group(client, conn, reviewer):
    outside = conn.execute(
        """
        SELECT f.l4_key FROM capref.l4_feature f
         WHERE f.release_id = 1 AND f.l3_id = 'L3-SF-DC-CORE'
           AND NOT EXISTS (SELECT 1 FROM mapping.group_l4_link g WHERE g.l4_key = f.l4_key)
         LIMIT 1
        """
    ).fetchone()
    r = client.post("/api/mapping/item-links", headers=reviewer,
                    json={"si_id": "SI-DC-037", "l4_key": outside["l4_key"]})
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "ITEM_LINK_WIDENS_GROUP"  # PRD-AC-005


def test_item_narrowing_takes_effect_after_group_approval(client, approved, conn, reviewer):
    conn.execute("UPDATE mapping.scope_item_feature_link SET mapping_status='PROPOSED' WHERE si_id='SI-DC-037'")
    for link in client.get("/api/mapping/item-links", headers=reviewer,
                           params={"si_id": "SI-DC-037", "status": "PROPOSED"}).json()["links"]:
        assert link["approvable"] is True
        client.post(f"/api/mapping/item-links/SI-DC-037/{link['l4_key']}/decision",
                    headers=reviewer, json={"decision": "APPROVE"})
    caps = client.get("/api/scope-items/SI-DC-037/capabilities", headers=reviewer).json()["capabilities"]
    assert all(c["basis"] == "ITEM_SUBSET" for c in caps)
    sibling = client.get("/api/scope-items/SI-DC-038/capabilities", headers=reviewer).json()["capabilities"]
    assert all(c["basis"] == "GROUP_INHERITED" for c in sibling)


def test_propose_platform_link_is_idempotent_and_steward_can_propose(client, conn, steward):
    body = {"platform_name": "Data Cloud", "l3_id": "L3-SF-DATA-CLOUD", "rationale": "already seeded"}
    first = client.post("/api/mapping/platform-links", headers=steward, json=body).json()
    second = client.post("/api/mapping/platform-links", headers=steward, json=body).json()
    assert first["l3_id"] == second["l3_id"] == "L3-SF-DATA-CLOUD"
    count = conn.execute(
        "SELECT count(*) AS n FROM mapping.platform_l3_link WHERE platform_name='Data Cloud' AND l3_id='L3-SF-DATA-CLOUD'"
    ).fetchone()["n"]
    assert count == 1


def test_a_specialist_role_alone_opens_nothing(client, steward_only, conn):
    """The admin-layer rule. A GSIM Steward, and a Capability Mapping Reviewer,
    who are not Administrators reach none of this — not the queue, not a
    decision. Only ADMIN opens the layer, and an Administrator grants it."""
    for headers in (steward_only, _specialist(conn, "CAPABILITY_MAPPING_REVIEWER")):
        assert client.get("/api/mapping/pending", headers=headers).status_code == 403
        assert client.get("/api/mapping/platform-links", headers=headers).status_code == 403
        r = client.post("/api/mapping/platform-links/Data Cloud/L3-SF-DATA-CLOUD/decision",
                        headers=headers, json={"decision": "APPROVE"})
        assert r.status_code == 403 and r.json()["detail"]["code"] == "FORBIDDEN"


def _specialist(conn, role):
    email = f"{role.lower()}@zennify.com"
    grant(conn, email, role)
    return {"X-Dev-User": email}
