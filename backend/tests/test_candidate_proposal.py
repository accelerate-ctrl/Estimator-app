"""Adding a Scope Item to the shared library (the interface's "Add to
library"): it creates a candidate, never a GSIM row — publication stays the
GSIM Steward's decision."""
NEW = {
    "platform_name": "Data Cloud", "group_name": "Identity Resolution",
    "template_name": "Household Reconciliation Ruleset",
    "description": "Reconcile household membership across sources.",
    "role_name": "Consultant", "level_1_hours": 8, "level_2_hours": 16, "level_3_hours": 24,
}


def test_a_proposal_creates_a_candidate_not_a_scope_item(client, conn, writer):
    before = conn.execute("SELECT count(*) AS n FROM gsim.scope_item").fetchone()["n"]
    r = client.post("/api/candidates", headers=writer, json=NEW)
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "SUBMITTED" and body["origin_line_id"] is None
    assert body["is_new_group"] is False and body["published_si_id"] is None
    assert conn.execute("SELECT count(*) AS n FROM gsim.scope_item").fetchone()["n"] == before


def test_blank_optional_fields_stay_blank(client, writer):
    body = client.post("/api/candidates", headers=writer, json=NEW).json()
    assert body["assumptions"] is None and body["estimating_factor"] is None
    assert body["scoping_guidance"] is None and body["scoping_questions"] is None


def test_a_platform_outside_the_gsim_is_refused(client, writer):
    r = client.post("/api/candidates", headers=writer, json={**NEW, "platform_name": "Invented Cloud"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "UNKNOWN_PLATFORM"


def test_a_duplicate_natural_key_is_flagged_for_the_steward(client, writer):
    body = client.post("/api/candidates", headers=writer, json={
        **NEW, "template_name": "Identity Resolution Ruleset - Accounts & Households"}).json()
    assert body["duplicate_natural_key"] is True


def test_hours_must_not_break_the_tier_order(client, writer):
    r = client.post("/api/candidates", headers=writer, json={**NEW, "level_1_hours": 40})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "HOURS_NOT_MONOTONIC"
