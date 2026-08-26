"""Adding a Scope Item to the shared library (the interface's "Add to
library"): it creates a candidate, never a GSIM row — publication stays the
GSIM Steward's decision, and so does the proposal. The library belongs to the
admin layer: an Estimator builds estimates and adds custom lines to their own,
and nothing they do reaches the shared master."""
NEW = {
    "platform_name": "Data Cloud", "group_name": "Identity Resolution",
    "template_name": "Household Reconciliation Ruleset",
    "description": "Reconcile household membership across sources.",
    "role_name": "Consultant", "level_1_hours": 8, "level_2_hours": 16, "level_3_hours": 24,
}


def test_a_proposal_creates_a_candidate_not_a_scope_item(client, conn, steward):
    before = conn.execute("SELECT count(*) AS n FROM gsim.scope_item").fetchone()["n"]
    r = client.post("/api/candidates", headers=steward, json=NEW)
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "SUBMITTED" and body["origin_line_id"] is None
    assert body["is_new_group"] is False and body["published_si_id"] is None
    assert conn.execute("SELECT count(*) AS n FROM gsim.scope_item").fetchone()["n"] == before


def test_blank_optional_fields_stay_blank(client, steward):
    body = client.post("/api/candidates", headers=steward, json=NEW).json()
    assert body["assumptions"] is None and body["estimating_factor"] is None
    assert body["scoping_guidance"] is None and body["scoping_questions"] is None


def test_a_platform_outside_the_gsim_is_refused(client, steward):
    r = client.post("/api/candidates", headers=steward, json={**NEW, "platform_name": "Invented Cloud"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "UNKNOWN_PLATFORM"


def test_a_duplicate_natural_key_is_flagged_for_the_steward(client, steward):
    body = client.post("/api/candidates", headers=steward, json={
        **NEW, "template_name": "Identity Resolution Ruleset - Accounts & Households"}).json()
    assert body["duplicate_natural_key"] is True


def test_hours_must_not_break_the_tier_order(client, steward):
    r = client.post("/api/candidates", headers=steward, json={**NEW, "level_1_hours": 40})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "HOURS_NOT_MONOTONIC"


def test_an_estimator_cannot_add_to_the_shared_library(client, writer):
    """The security rule, at the API: holding the Estimator role is not enough to
    put anything into the Global Scope Item Master."""
    r = client.post("/api/candidates", headers=writer, json=NEW)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "FORBIDDEN"


def test_an_estimator_cannot_promote_their_custom_line_either(client, writer):
    from conftest import TESTER, make_estimate
    _, rev = make_estimate(client)
    custom = client.post(f"/api/revisions/{rev}/lines/custom", headers=TESTER, json={
        "template_name": "Something of my own", "platform": "Data Cloud", "group": "Identity Resolution",
        "description": "a custom line on my own estimate", "role": "Consultant",
        "level_1_hours": 1, "level_2_hours": 2, "level_3_hours": 3,
    }).json()
    r = client.post(f"/api/lines/{custom['line_id']}/promote", headers=writer, json={})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "FORBIDDEN"
