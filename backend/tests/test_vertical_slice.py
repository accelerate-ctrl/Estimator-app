"""The vertical slice (build prompt §6): the end-to-end proof of the
foundation, on the seeded database with bridges approved in the test fixture.
Every step runs in one rolled-back transaction."""
from conftest import TESTER, make_estimate


def test_vertical_slice_end_to_end(client, conn, writer, steward, approved):
    # The estimate is built by the Steward, who promotes a line from it in step
    # 6: promoting is the line's builder's, and an estimate is visible only to
    # the person who built it (PLAN.md §28). The catalogue reads are an
    # estimator's, who needs no role for them.
    # 1. SI-DC-037 found through each of the three filters with the same trace
    by_platform = client.get("/api/scope-items", headers=TESTER,
                             params={"platform": "Data Cloud", "group": "Identity Resolution"}).json()["items"]
    by_capability = client.get("/api/scope-items", headers=TESTER,
                               params={"l2": "P4C1.4.2", "limit": 500}).json()["items"]
    by_offering = client.get("/api/scope-items", headers=TESTER,
                             params={"offering": "OFF-DMOD", "limit": 500}).json()["items"]

    def trace(items):
        (i,) = [x for x in items if x["si_id"] == "SI-DC-037"]
        return (i["sub_cap_ids"], i["l1_keys"], i["l3_ids"], i["offering_ids"])

    assert trace(by_platform) == trace(by_capability) == trace(by_offering)
    assert trace(by_platform)[0] == ["P4C1.4.2"]

    # 2. added to an estimate: 13 fields snapshotted, attribution frozen,
    #    Medium tier, quantity 3 -> resolved hours = Level 2 Hours x 3
    est, rev1 = make_estimate(client, name="Slice estimate", client_name="Slice client", headers=steward)
    line = client.post(f"/api/revisions/{rev1}/lines", headers=steward,
                       json={"si_id": "SI-DC-037", "selected_complexity": 2, "quantity": 3}).json()
    assert line["snap_level_2_hours"] == 16

    # 3. calculated with v1-hours-only; run recorded with input hash; hours by role and platform
    run1 = client.post(f"/api/revisions/{rev1}/calculate", headers=steward).json()
    assert run1["rule_version"] == "v2.0.0"      # the active rule set (version 2, PLAN.md §49; handoff_v2/docs/13 §11)
    assert len(run1["input_hash"]) == 64
    assert run1["scope_hours"] == 48
    assert run1["hours_by_role"] == {"Consultant": 48}
    assert run1["hours_by_platform"] == {"Data Cloud": 48}

    # 4. saved as revision 1; a GSIM value changed underneath; reopened identically
    conn.execute("UPDATE gsim.scope_item SET description = 'MOVED', level_2_hours = 20 WHERE si_id = 'SI-DC-037'")
    reopened = client.get(f"/api/revisions/{rev1}", headers=steward).json()
    assert reopened["lines"][0]["snap_level_2_hours"] == 16
    assert reopened["lines"][0]["snap_description"].startswith("Create Account-based")

    # 5. revision 2 created; revision 1 superseded; recalculated; both retained
    rev2 = client.post(f"/api/estimates/{est}/revisions", headers=steward).json()
    run2 = client.post(f"/api/revisions/{rev2['revision_id']}/calculate", headers=steward).json()
    assert run2["scope_hours"] == 48  # still from the snapshot
    revs = client.get(f"/api/estimates/{est}", headers=steward).json()["revisions"]
    assert [(r["revision_no"], r["status"]) for r in revs] == [(1, "SUPERSEDED"), (2, "CALCULATED")]
    assert client.get(f"/api/revisions/{rev1}", headers=steward).json()["lines"]  # revision 1 retained

    # 6. a custom line promoted under Data Cloud / Identity Resolution, approved,
    #    published as the next Data Cloud identifier, inheriting L1, L2, L3 and
    #    offerings with no mapping step
    custom = client.post(f"/api/revisions/{rev2['revision_id']}/lines/custom", headers=steward, json={
        "template_name": "Identity Resolution Ruleset - Slice Test",
        "platform": "Data Cloud", "group": "Identity Resolution",
        "description": "Vertical-slice candidate", "role": "Consultant",
        "level_1_hours": 2, "level_2_hours": 4, "level_3_hours": 8,
    }).json()
    candidate = client.post(f"/api/lines/{custom['line_id']}/promote", headers=steward, json={}).json()
    assert candidate["status"] == "SUBMITTED"
    assert candidate["is_new_group"] is False and candidate["duplicate_natural_key"] is False
    assert client.post(f"/api/candidates/{candidate['candidate_id']}/review", headers=steward,
                       json={"decision": "APPROVE"}).json()["status"] == "APPROVED"
    published = client.post(f"/api/candidates/{candidate['candidate_id']}/publish", headers=steward).json()
    assert published["si_id"] == "SI-DC-058"  # the next Data Cloud identifier
    assert published["inherited_l4_rows"] >= 1 and published["classified_no_capability"] is False

    item = client.get("/api/scope-items/SI-DC-058", headers=TESTER).json()
    assert item["l1_keys"] == ["P4C1.4"]
    assert item["sub_cap_ids"] == ["P4C1.4.2"]
    assert item["l3_ids"] == ["L3-SF-DATA-CLOUD"]
    # the offering decision is made at publication (PLAN.md §31.2.8 d): the
    # rule routes Data Cloud to Data Modernization and the linker places the
    # item from its approved precedent — automatically, for a person to confirm
    assert published["offering_link"]["offering_id"] == "OFF-DMOD" and published["offering_link"]["rule_id"] == "R06"
    assert published["offering_link"]["written"] is True
    assert item["offering_ids"] == ["OFF-DMOD"]
    # the originating line now carries the identifier; its snapshot is untouched
    line_after = client.get(f"/api/revisions/{rev2['revision_id']}", headers=steward).json()["lines"][-1]
    assert line_after["si_id"] == "SI-DC-058"
    assert line_after["snap_template_name"] == "Identity Resolution Ruleset - Slice Test"

    # publish is idempotent on retry
    again = client.post(f"/api/candidates/{candidate['candidate_id']}/publish", headers=steward).json()
    assert again["si_id"] == "SI-DC-058"
