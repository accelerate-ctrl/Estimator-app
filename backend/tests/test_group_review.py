"""Stage D — reviewing the seeded linkage a Group at a time.

The bulk approval put 889 rows onto the rails in one act, and it stamps
`reviewed_by` on every one of them. So that field cannot answer the question
Stage D is accepted on — "has every Group been looked at once?" — because it
says yes the moment the bulk pass runs. `mapping.group_review` can, because only
a person opening a Group writes to it.
"""
from conftest import TESTER, grant


def test_the_worklist_starts_with_every_group_and_nothing_reviewed(client, steward, approved):
    body = client.get("/api/mapping/groups", headers=steward).json()
    assert body["total"] == 72                      # the GSIM's Platform+Group combinations
    assert body["awaiting_review"] == 72            # the bulk approval looked at none of them
    assert all(g["reviewed_at"] is None for g in body["groups"])


def test_the_worklist_carries_what_a_reviewer_needs_to_decide(client, steward, approved):
    groups = client.get("/api/mapping/groups?platform=Data Cloud", headers=steward).json()["groups"]
    ir = next(g for g in groups if g["group_name"] == "Identity Resolution")
    assert ir["items"] == 4                         # four items in the Group
    assert ir["approved_l4_rows"] >= 1
    assert ir["sub_capabilities"] == 1              # the Group is bridged onto exactly one L2
    assert ir["platform_bridge_status"] == "APPROVED"


def test_the_detail_shows_the_justification_the_evidence_and_the_items(client, steward, approved):
    d = client.get("/api/mapping/groups/Data Cloud/Identity Resolution", headers=steward).json()
    # the justification: the Platform's bridged catalogue L3s
    assert any(p["l3_id"] == "L3-SF-DATA-CLOUD" and p["mapping_status"] == "APPROVED" for p in d["platform_links"])
    # the evidence: the L4 rows, each carrying the catalogue's own words
    row = d["l4_rows"][0]
    assert row["sub_cap_id"] == "P4C1.4.2"
    assert row["l1_name"] == "Master & Reference Data Management"
    assert "Identity Resolution" in row["feature_name"]
    assert row["reference_url"]                     # the catalogue reference, not our paraphrase
    # and what each item ends up carrying
    item = next(i for i in d["items"] if i["si_id"] == "SI-DC-037")
    assert item["effective_sub_cap_ids"] == ["P4C1.4.2"]


def test_a_correction_without_a_note_is_refused(client, steward, approved):
    r = client.post("/api/mapping/groups/Data Cloud/Identity Resolution/review",
                    headers=steward, json={"verdict": "CORRECTED"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "CORRECTION_REQUIRES_A_NOTE"


def test_reviewing_a_group_shrinks_the_worklist_and_is_audited(client, conn, steward, approved):
    before = client.get("/api/mapping/groups", headers=steward).json()["awaiting_review"]
    r = client.post("/api/mapping/groups/Data Cloud/Identity Resolution/review",
                    headers=steward, json={"verdict": "CONFIRMED"})
    assert r.status_code == 200 and r.json()["verdict"] == "CONFIRMED"
    assert r.json()["reviewed_by"] == "steward@zennify.com"
    after = client.get("/api/mapping/groups", headers=steward).json()
    assert after["awaiting_review"] == before - 1
    reviewed = next(g for g in after["groups"] if g["group_name"] == "Identity Resolution")
    assert reviewed["verdict"] == "CONFIRMED" and reviewed["reviewed_by"] == "steward@zennify.com"
    assert conn.execute(
        "SELECT count(*) AS n FROM audit.audit_event WHERE action = 'REVIEW_GROUP_LINKAGE'",
    ).fetchone()["n"] == 1


def test_reviewing_again_replaces_the_verdict_rather_than_stacking(client, steward, approved):
    client.post("/api/mapping/groups/Data Cloud/Identity Resolution/review",
                headers=steward, json={"verdict": "CONFIRMED"})
    r = client.post("/api/mapping/groups/Data Cloud/Identity Resolution/review",
                    headers=steward, json={"verdict": "CORRECTED", "note": "dropped a row that named the wrong L2"})
    assert r.status_code == 200 and r.json()["verdict"] == "CORRECTED"
    assert r.json()["note"] == "dropped a row that named the wrong L2"
    body = client.get("/api/mapping/groups", headers=steward).json()
    assert sum(1 for g in body["groups"] if g["group_name"] == "Identity Resolution") == 1


def test_the_bulk_approval_does_not_count_as_looking(client, conn, steward, approved):
    """The Stage D rule, stated as a test: approving every row — which is what
    the `approved` fixture and infra/scripts/approve_seeded_bridges.sh both do —
    leaves every Group still awaiting review."""
    assert conn.execute(
        "SELECT count(*) AS n FROM mapping.group_l4_link WHERE mapping_status = 'APPROVED'",
    ).fetchone()["n"] == 191
    assert client.get("/api/mapping/groups", headers=steward).json()["awaiting_review"] == 72


def test_an_unknown_group_is_404(client, steward, approved):
    assert client.get("/api/mapping/groups/Data Cloud/Not A Group", headers=steward).status_code == 404
    assert client.post("/api/mapping/groups/Data Cloud/Not A Group/review",
                       headers=steward, json={"verdict": "CONFIRMED"}).status_code == 404


def test_group_review_is_the_administrator_s(client, conn, writer, steward_only):
    assert client.get("/api/mapping/groups", headers=TESTER).status_code == 403
    assert client.get("/api/mapping/groups", headers=steward_only).status_code == 403
    r = client.post("/api/mapping/groups/Data Cloud/Identity Resolution/review",
                    headers=steward_only, json={"verdict": "CONFIRMED"})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "FORBIDDEN"
