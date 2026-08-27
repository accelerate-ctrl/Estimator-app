"""Flow F12 — offering review: derived membership, exceptions, classifications."""
import pytest
from conftest import grant


@pytest.fixture
def owner(conn):
    """As in capability review: the admin layer is the Administrator's."""
    grant(conn, "offowner@zennify.com", "OFFERING_MAPPING_REVIEWER", "ADMIN")
    return {"X-Dev-User": "offowner@zennify.com"}


def test_the_offering_reviewer_role_alone_opens_nothing(client, conn):
    grant(conn, "offering.only@zennify.com", "OFFERING_MAPPING_REVIEWER")
    headers = {"X-Dev-User": "offering.only@zennify.com"}
    r = client.get("/api/offering-review/items", headers=headers, params={"si_id": "SI-DC-037"})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "FORBIDDEN"


def test_derived_offerings_show_overlap_and_display_order(client, approved, owner):
    rows = client.get("/api/offering-review/items", headers=owner,
                      params={"si_id": "SI-DC-037"}).json()["derived"]
    assert len(rows) == 7
    assert rows[0]["is_primary"] is True and rows[0]["offering_id"] == "OFF-AGENTIC-WORKFORCE"
    assert all(r["overlap_sub_cap_ids"] == ["P4C1.4.2"] for r in rows)


def test_approved_exclude_removes_the_offering_everywhere(client, approved, owner):
    client.post("/api/mapping/offering-exceptions", headers=owner, json={
        "si_id": "SI-DC-037", "offering_id": "OFF-DATA-MOD",
        "exception_type": "EXCLUDE", "rationale": "not sold under this offering"})
    before = client.get("/api/scope-items/SI-DC-037/offerings", headers=owner).json()["offerings"]
    assert "OFF-DATA-MOD" in {o["offering_id"] for o in before}  # proposed exception changes nothing yet
    client.post("/api/mapping/offering-exceptions/SI-DC-037/OFF-DATA-MOD/decision",
                headers=owner, json={"decision": "APPROVE"})
    after = client.get("/api/scope-items/SI-DC-037/offerings", headers=owner).json()["offerings"]
    assert "OFF-DATA-MOD" not in {o["offering_id"] for o in after} and len(after) == 6
    filtered = client.get("/api/offerings/OFF-DATA-MOD/scope-items", headers=owner).json()["si_ids"]
    assert "SI-DC-037" not in filtered  # the rail agrees with the trace


def test_approved_include_adds_a_commercial_exception(client, approved, owner):
    derived = {o["offering_id"] for o in
               client.get("/api/scope-items/SI-DC-037/offerings", headers=owner).json()["offerings"]}
    assert "OFF-LOYALTY" not in derived
    client.post("/api/mapping/offering-exceptions", headers=owner, json={
        "si_id": "SI-DC-037", "offering_id": "OFF-LOYALTY",
        "exception_type": "INCLUDE", "rationale": "bundled commercially"})
    client.post("/api/mapping/offering-exceptions/SI-DC-037/OFF-LOYALTY/decision",
                headers=owner, json={"decision": "APPROVE"})
    after = {o["offering_id"]: o for o in
             client.get("/api/scope-items/SI-DC-037/offerings", headers=owner).json()["offerings"]}
    assert after["OFF-LOYALTY"]["mapping_basis"] == "COMMERCIAL_EXCEPTION"
    assert "SI-DC-037" in client.get("/api/offerings/OFF-LOYALTY/scope-items", headers=owner).json()["si_ids"]


def test_no_linked_item_is_left_without_an_offering(client, conn, approved):
    """The corrected derivation closes the gap the classification exists for:
    an item with a capability always reaches an offering, by its sub-capabilities
    or by the platforms the offering declares."""
    assert conn.execute("SELECT count(*) AS n FROM dq.v_items_without_offering").fetchone()["n"] == 0


def test_classification_clears_the_data_quality_gap(client, conn, approved, owner):
    # make one item offering-less on purpose, so the classification path is
    # exercised on real data rather than on a gap that no longer exists
    victim = conn.execute("SELECT si_id FROM mapping.v_scope_item_offering ORDER BY si_id LIMIT 1").fetchone()["si_id"]
    conn.execute(
        """
        INSERT INTO mapping.scope_item_offering_exception
          (si_id, release_id, offering_id, exception_type, rationale, mapping_status, proposed_by)
        SELECT si_id, release_id, offering_id, 'EXCLUDE', 'test: force the gap', 'APPROVED', 'test'
          FROM mapping.v_scope_item_offering WHERE si_id = %s
        """,
        (victim,),
    )
    item = conn.execute(
        "SELECT si_id FROM dq.v_items_without_offering WHERE si_id = %s", (victim,)).fetchone()
    client.post("/api/mapping/offering-classifications", headers=owner, json={
        "si_id": item["si_id"], "classification": "NO_CURRENT_OFFERING", "rationale": "no offering covers it"})
    still_there = conn.execute(
        "SELECT 1 FROM dq.v_items_without_offering WHERE si_id = %s", (item["si_id"],)).fetchone()
    assert still_there  # proposed is not enough
    client.post(f"/api/mapping/offering-classifications/{item['si_id']}/decision",
                headers=owner, json={"decision": "APPROVE"})
    gone = conn.execute(
        "SELECT 1 FROM dq.v_items_without_offering WHERE si_id = %s", (item["si_id"],)).fetchone()
    assert gone is None  # absence is now a reviewed state, not a gap


def test_invalid_offering_classification_is_refused(client, owner):
    r = client.post("/api/mapping/offering-classifications", headers=owner,
                    json={"si_id": "SI-DC-037", "classification": "NO_CAPABILITY_LINK"})
    assert r.status_code == 422


def test_exception_requires_rationale(client, owner):
    r = client.post("/api/mapping/offering-exceptions", headers=owner, json={
        "si_id": "SI-DC-037", "offering_id": "OFF-DATA-MOD", "exception_type": "EXCLUDE", "rationale": ""})
    assert r.status_code == 422
